"""同进程 Host Delegation 的不可序列化 capability。

该模块只证明 capability 由当前进程中的真实 host adapter 签发并被单次消费。
它不提供 CLI、文件、环境变量或跨进程恢复入口。
"""

from __future__ import annotations

import copy
import importlib
import importlib.machinery
import os
import re
import threading
import weakref
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any, Mapping


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_RESULT_STATUSES = frozenset({"completed", "failed", "cancelled", "closed", "cleaned"})


class HostDelegationCapabilityError(ValueError):
    """Capability 无效、绑定不匹配、跨进程或已消费。"""


def probe_current_host_delegation() -> dict[str, str]:
    """Read and validate the current native Host binding without issuing authority.

    This probe is deliberately observation-only: it does not construct a
    ``HostDelegationAuthority``, consume attestations, access a database, or
    persist state.  Absence and an unobservable binding remain ``unknown``;
    a binding that is present but fails the native validator is rejected.
    """

    try:
        provider = importlib.import_module("_codex_host_delegation")
    except ImportError:
        return {"status": "unknown", "source": "native-provider-not-installed"}
    current_binding = getattr(provider, "current_binding", None)
    if not callable(current_binding):
        return {"status": "unknown", "source": "native-current-binding-unobservable"}
    try:
        host_binding = current_binding()
    except Exception:  # Native observation failure is not proof of unavailability.
        return {"status": "unknown", "source": "native-current-binding-unobservable"}
    if host_binding is None:
        return {"status": "unknown", "source": "native-current-binding-unobservable"}
    try:
        _validate_native_host_binding(host_binding)
    except HostDelegationCapabilityError:
        return {"status": "unavailable", "source": "rejected-native-binding"}
    return {"status": "available", "source": "validated-native-current-binding"}


@dataclass(frozen=True, slots=True)
class _CapabilityRecord:
    kind: str
    values: Mapping[str, Any]


class _HostDelegationCapability:
    __slots__ = ("__owner_ref", "__nonce", "__pid")

    def __init__(
        self,
        owner: "HostDelegationAuthority",
        nonce: object,
        pid: int,
    ) -> None:
        object.__setattr__(self, "_HostDelegationCapability__owner_ref", weakref.ref(owner))
        object.__setattr__(self, "_HostDelegationCapability__nonce", nonce)
        object.__setattr__(self, "_HostDelegationCapability__pid", pid)

    def __repr__(self) -> str:
        return "<opaque HostDelegationCapability>"

    def __copy__(self) -> "_HostDelegationCapability":
        raise TypeError("HostDelegationCapability cannot be copied")

    def __deepcopy__(self, memo: dict[int, Any]) -> "_HostDelegationCapability":
        del memo
        raise TypeError("HostDelegationCapability cannot be copied")

    def __reduce__(self) -> Any:
        raise TypeError("HostDelegationCapability cannot be serialized")

    def _owner(self) -> "HostDelegationAuthority | None":
        return self.__owner_ref()

    def _identity(self) -> tuple[object, int]:
        return self.__nonce, self.__pid


class HostDelegationAuthority:
    """由真实 host adapter 在调用链所在进程内持有的签发权。"""

    __slots__ = ("_pid", "_lock", "_records", "_host_binding", "__weakref__")

    def __init__(self) -> None:
        raise HostDelegationCapabilityError(
            "HostDelegationAuthority cannot be constructed by application code; "
            "a verified native Host binding is required"
        )

    @classmethod
    def _from_native_host_binding(cls, host_binding: object) -> "HostDelegationAuthority":
        _validate_native_host_binding(host_binding)
        self = object.__new__(cls)
        self._pid = os.getpid()
        self._lock = threading.Lock()
        self._records: dict[object, tuple[_HostDelegationCapability, _CapabilityRecord]] = {}
        self._host_binding = host_binding
        return self

    def issue_assignment(
        self,
        *,
        habit_run_id: str,
        assignment_id: str,
        work_unit_id: str,
        runtime_agent_id: str | None = None,
        spawn_call_id: str | None = None,
        owned_paths: list[str] | tuple[str, ...],
        dependencies: list[str] | tuple[str, ...],
        started_at: str,
        host_assignment_attestation: object,
    ) -> object:
        values = {
            "habit_run_id": _required_text("habit_run_id", habit_run_id),
            "assignment_id": _required_text("assignment_id", assignment_id),
            "work_unit_id": _required_text("work_unit_id", work_unit_id),
            **_runtime_identity(runtime_agent_id, spawn_call_id),
            "owned_paths": _string_tuple("owned_paths", owned_paths, nonempty=True),
            "dependencies": _string_tuple("dependencies", dependencies),
            "started_at": _iso_timestamp("started_at", started_at),
        }
        self._consume_native_attestation(
            "consume_assignment_attestation",
            host_assignment_attestation,
            values,
        )
        values["host_provider"] = "native:_codex_host_delegation:abi1"
        return self._issue("assignment", values)

    def issue_result(
        self,
        *,
        habit_agent_id: str,
        runtime_agent_id: str | None = None,
        spawn_call_id: str | None = None,
        result_reference: str,
        evidence_digest: str,
        status: str,
        host_result_attestation: object,
    ) -> object:
        status_value = _required_text("status", status).lower()
        if status_value not in _RESULT_STATUSES:
            raise HostDelegationCapabilityError(
                f"status must be one of {sorted(_RESULT_STATUSES)}"
            )
        digest = _required_text("evidence_digest", evidence_digest).lower()
        if not _SHA256_RE.fullmatch(digest):
            raise HostDelegationCapabilityError(
                "evidence_digest must be a 64-character SHA-256 hex digest"
            )
        values = {
            "habit_agent_id": _required_text("habit_agent_id", habit_agent_id),
            **_runtime_identity(runtime_agent_id, spawn_call_id),
            "result_reference": _required_text("result_reference", result_reference),
            "evidence_digest": digest,
            "status": status_value,
        }
        self._consume_native_attestation(
            "consume_result_attestation",
            host_result_attestation,
            values,
        )
        values["host_provider"] = "native:_codex_host_delegation:abi1"
        return self._issue("result", values)

    def _issue(self, kind: str, values: dict[str, Any]) -> object:
        self._require_current_process()
        nonce = object()
        capability = _HostDelegationCapability(self, nonce, self._pid)
        record = _CapabilityRecord(kind=kind, values=MappingProxyType(dict(values)))
        with self._lock:
            self._records[nonce] = (capability, record)
        return capability

    def _consume(
        self,
        capability: object,
        *,
        kind: str,
        expected: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_current_process()
        if not isinstance(capability, _HostDelegationCapability):
            raise HostDelegationCapabilityError("unknown Host Delegation capability")
        nonce, capability_pid = capability._identity()
        if capability_pid != self._pid:
            raise HostDelegationCapabilityError(
                "Host Delegation capability belongs to a different process"
            )
        with self._lock:
            entry = self._records.get(nonce)
            if entry is None or entry[0] is not capability:
                raise HostDelegationCapabilityError(
                    "Host Delegation capability is unknown or already consumed"
                )
            record = entry[1]
            if record.kind != kind:
                raise HostDelegationCapabilityError(
                    f"expected {kind} capability, got {record.kind}"
                )
            mismatches = [
                key
                for key, expected_value in expected.items()
                if expected_value is not None
                and record.values.get(key) != _normalize_expected(key, expected_value)
            ]
            if mismatches:
                raise HostDelegationCapabilityError(
                    f"Host Delegation capability binding mismatch: {', '.join(mismatches)}"
                )
            del self._records[nonce]
            return _plain_record(record.values)

    def _require_current_process(self) -> None:
        if os.getpid() != self._pid:
            raise HostDelegationCapabilityError(
                "HostDelegationAuthority is valid only in its creator process"
            )

    def _consume_native_attestation(
        self,
        method_name: str,
        attestation: object,
        values: Mapping[str, Any],
    ) -> None:
        self._require_current_process()
        consumer = getattr(self._host_binding, method_name, None)
        if not callable(consumer) or consumer(attestation, _plain_record(values)) is not True:
            raise HostDelegationCapabilityError(
                "native Host rejected delegation attestation"
            )


def consume_assignment_capability(
    capability: object,
    *,
    habit_run_id: str,
    assignment_id: str,
    work_unit_id: str,
    runtime_agent_id: str | None,
    spawn_call_id: str | None,
    owned_paths: list[str] | tuple[str, ...],
    dependencies: list[str] | tuple[str, ...],
) -> dict[str, Any]:
    """校验调用参数绑定后，单次消费 assignment capability。"""

    expected = {
        "habit_run_id": habit_run_id,
        "assignment_id": assignment_id,
        "work_unit_id": work_unit_id,
        "runtime_agent_id": runtime_agent_id,
        "spawn_call_id": spawn_call_id,
        "owned_paths": owned_paths,
        "dependencies": dependencies,
    }
    return _consume_from_owner(capability, kind="assignment", expected=expected)


def consume_result_capability(
    capability: object,
    *,
    habit_agent_id: str,
    runtime_agent_id: str | None,
    spawn_call_id: str | None,
    result_reference: str,
    status: str,
) -> dict[str, Any]:
    """校验调用参数绑定后，单次消费 result capability。"""

    expected = {
        "habit_agent_id": habit_agent_id,
        "runtime_agent_id": runtime_agent_id,
        "spawn_call_id": spawn_call_id,
        "result_reference": result_reference,
        "status": status,
    }
    return _consume_from_owner(capability, kind="result", expected=expected)


def _consume_from_owner(
    capability: object,
    *,
    kind: str,
    expected: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(capability, _HostDelegationCapability):
        raise HostDelegationCapabilityError("unknown Host Delegation capability")
    owner = capability._owner()
    if owner is None:
        raise HostDelegationCapabilityError(
            "Host Delegation authority is no longer available"
        )
    return owner._consume(capability, kind=kind, expected=expected)


def _required_text(name: str, value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise HostDelegationCapabilityError(f"{name} must be a non-empty string")
    return text


def _runtime_identity(
    runtime_agent_id: str | None,
    spawn_call_id: str | None,
) -> dict[str, str | None]:
    runtime_value = str(runtime_agent_id or "").strip() or None
    spawn_value = str(spawn_call_id or "").strip() or None
    if (runtime_value is None) == (spawn_value is None):
        raise HostDelegationCapabilityError(
            "exactly one of runtime_agent_id or spawn_call_id is required"
        )
    return {
        "runtime_agent_id": runtime_value,
        "spawn_call_id": spawn_value,
    }


def _string_tuple(
    name: str,
    values: list[str] | tuple[str, ...],
    *,
    nonempty: bool = False,
) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise HostDelegationCapabilityError(f"{name} must be a string list")
    normalized = tuple(str(value).strip() for value in values)
    if any(not value for value in normalized):
        raise HostDelegationCapabilityError(f"{name} must contain non-empty strings")
    if nonempty and not normalized:
        raise HostDelegationCapabilityError(f"{name} must not be empty")
    return normalized


def _iso_timestamp(name: str, value: Any) -> str:
    text = _required_text(name, value)
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HostDelegationCapabilityError(f"{name} must be an ISO-8601 timestamp") from exc
    return text


def _normalize_expected(name: str, value: Any) -> Any:
    if name in {"owned_paths", "dependencies"}:
        return _string_tuple(name, value, nonempty=name == "owned_paths")
    if name == "status":
        return _required_text(name, value).lower()
    return str(value).strip() if isinstance(value, str) else value


def _plain_record(values: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in values.items():
        result[key] = list(value) if isinstance(value, tuple) else copy.deepcopy(value)
    return result


def _validate_native_host_binding(host_binding: object) -> None:
    """只接受由可选 native Host 扩展实际创建的 binding 实例。"""

    module_name = type(host_binding).__module__
    if module_name != "_codex_host_delegation":
        raise HostDelegationCapabilityError(
            "Host binding must be issued by the native _codex_host_delegation provider"
        )
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise HostDelegationCapabilityError("native Host delegation provider is unavailable") from exc
    spec = getattr(module, "__spec__", None)
    loader = getattr(spec, "loader", None)
    if not isinstance(loader, importlib.machinery.ExtensionFileLoader):
        raise HostDelegationCapabilityError(
            "Host delegation provider must be a native extension module"
        )
    binding_type = getattr(module, "HostDelegationBinding", None)
    if not isinstance(binding_type, type) or not isinstance(host_binding, binding_type):
        raise HostDelegationCapabilityError("invalid native Host delegation binding")
    if getattr(module, "HOST_DELEGATION_ABI", None) != 1:
        raise HostDelegationCapabilityError("unsupported native Host delegation ABI")


__all__ = [
    "HostDelegationAuthority",
    "HostDelegationCapabilityError",
    "consume_assignment_capability",
    "consume_result_capability",
    "probe_current_host_delegation",
]
