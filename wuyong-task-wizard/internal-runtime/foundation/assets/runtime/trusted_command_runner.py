"""Execute verification commands and mint same-process opaque capabilities."""

from __future__ import annotations

import codecs
import hashlib
import json
import locale
import os
import bounded_subprocess
import secure_evidence_file
import uuid
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence


PRODUCER = "wuyong-runtime-foundation-trusted-runner"
SHA256_HEX_LENGTH = 64
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
MAX_TIMEOUT_SECONDS = 3600.0
_CONSTRUCTOR_SENTINEL = object()


class TrustedRunnerError(ValueError):
    """Base trusted runner error."""


class CapabilityUnavailableError(TrustedRunnerError):
    """The live host capability is missing or belongs to another session."""


class CapabilitySecurityError(TrustedRunnerError):
    """The live result or its evidence was changed after execution."""


class _TrustedRunCapability:
    __slots__ = ("__weakref__",)

    def __new__(cls, sentinel: object = None) -> "_TrustedRunCapability":
        if sentinel is not _CONSTRUCTOR_SENTINEL:
            raise TypeError("trusted run capabilities are created only by the host runner")
        return super().__new__(cls)

    def __reduce__(self) -> Any:
        raise TypeError("trusted run capabilities cannot be serialized")

    def __repr__(self) -> str:
        return "<opaque trusted-run capability>"


@dataclass(frozen=True)
class _RunRecord:
    verification_context_sha256: str
    command_id: str
    command: tuple[str, ...]
    returncode: int
    output_captured: bool
    output_truncated: bool
    output_encoding: str | None
    oracle_status: str
    oracle_type: str
    evidence_id: str
    evidence_reference: str
    evidence_sha256: str


@dataclass(frozen=True)
class TrustedRunResult:
    """Serializable result fragments plus a non-serializable live capability."""

    capability: object
    command_result: dict[str, Any]
    evidence: dict[str, str]


_LIVE_RUNS: weakref.WeakKeyDictionary[object, _RunRecord] = (
    weakref.WeakKeyDictionary()
)


def canonical_json_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_sha256(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verification_context_sha256(payload: Mapping[str, Any]) -> str:
    """Bind a live execution to acceptance and the audited Scope Lock context."""

    criteria: list[dict[str, Any]] = []
    raw_criteria = payload.get("acceptance_criteria")
    if isinstance(raw_criteria, list):
        for index, raw in enumerate(raw_criteria, start=1):
            if isinstance(raw, Mapping):
                criteria.append(
                    {
                        "id": str(raw.get("id") or f"criterion-{index}"),
                        "criterion": str(
                            raw.get("criterion")
                            or raw.get("text")
                            or raw.get("id")
                            or f"criterion-{index}"
                        ),
                        "status": str(raw.get("status") or ""),
                        "command_ids": list(raw.get("command_ids") or []),
                        "evidence_ids": list(raw.get("evidence_ids") or []),
                        "waiver": (
                            dict(raw["waiver"])
                            if isinstance(raw.get("waiver"), Mapping)
                            else {}
                        ),
                    }
                )
            else:
                criteria.append(
                    {
                        "id": f"criterion-{index}",
                        "criterion": str(raw),
                        "status": "",
                        "command_ids": [],
                        "evidence_ids": [],
                        "waiver": {},
                    }
                )
    return canonical_json_sha256(
        {
            "primary_goal": str(payload.get("primary_goal") or ""),
            "acceptance_criteria": criteria,
            "repository_root": str(payload.get("repository_root") or ""),
            "scope_session_id": str(payload.get("scope_session_id") or ""),
            "scope_contract_sha256": str(
                payload.get("scope_contract_sha256") or ""
            ),
            "baseline_head_sha": str(payload.get("baseline_head_sha") or ""),
            "baseline_dirty_snapshot_hash": str(
                payload.get("baseline_dirty_snapshot_hash") or ""
            ),
            "actual_diff_source": str(payload.get("actual_diff_source") or ""),
            "task_diff_sha256": str(payload.get("task_diff_sha256") or ""),
            "actual_changed_files": list(
                payload.get("actual_changed_files") or []
            ),
            "claimed_changed_files": list(
                payload.get("claimed_changed_files") or []
            ),
            "allowed_paths": list(payload.get("allowed_paths") or []),
            "expected_write_paths": list(
                payload.get("expected_write_paths") or []
            ),
            "expected_write_roots": list(
                payload.get("expected_write_roots") or []
            ),
            "no_touch": list(payload.get("no_touch") or []),
            "preexisting_dirty_files": list(
                payload.get("preexisting_dirty_files") or []
            ),
            "authorized_dirty_files": list(
                payload.get("authorized_dirty_files") or []
            ),
            "authorized_dirty_file_reason": payload.get(
                "authorized_dirty_file_reason"
            )
            or {},
            "authorized_scope_expansions": list(
                payload.get("authorized_scope_expansions") or []
            ),
            "scope_expansion_authorizations": list(
                payload.get("scope_expansion_authorizations") or []
            ),
            "change_scope_map": list(payload.get("change_scope_map") or []),
            "change_budget": payload.get("change_budget") or {},
            "path_authorizations": list(
                payload.get("path_authorizations") or []
            ),
            "path_authorization_records": list(
                payload.get("path_authorization_records") or []
            ),
            "dirty_patch_preservation": payload.get(
                "dirty_patch_preservation"
            )
            or {},
            "renamed_files": list(payload.get("renamed_files") or []),
            "case_sensitive": payload.get("case_sensitive", True),
        }
    )


def _sha256(value: Any, field: str) -> str:
    text = str(value or "").lower()
    if len(text) != SHA256_HEX_LENGTH:
        raise TrustedRunnerError(f"{field} must be a SHA-256 hex digest")
    try:
        int(text, 16)
    except ValueError as exc:
        raise TrustedRunnerError(f"{field} must be a SHA-256 hex digest") from exc
    return text


def _argv(command: Sequence[str]) -> list[str]:
    if isinstance(command, (str, bytes)) or not isinstance(command, Sequence):
        raise TrustedRunnerError("trusted command must be a non-empty argv sequence")
    argv = list(command)
    if not argv or not all(isinstance(item, str) and item for item in argv):
        raise TrustedRunnerError("trusted command must be a non-empty argv sequence")
    return argv


def _safe_environment() -> dict[str, str]:
    denied_fragments = (
        "AUTHORITY",
        "COOKIE",
        "CREDENTIAL",
        "PASSWORD",
        "PRIVATE_KEY",
        "SECRET",
        "SESSION",
        "TOKEN",
    )
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
        and not any(fragment in key.upper() for fragment in denied_fragments)
    }
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    if os.name != "nt":
        environment["LANG"] = "C.UTF-8"
        environment["LC_ALL"] = "C.UTF-8"
    return environment


def _write_unique_evidence(
    evidence_root: Path,
    context_sha256: str,
    command_id: str,
    payload: bytes,
) -> Path:
    """Create a context-bound evidence file without overwriting prior runs."""

    command_hash = hashlib.sha256(command_id.encode("utf-8")).hexdigest()[:16]
    for _ in range(10):
        name = f"{context_sha256[:16]}-{command_hash}-{uuid.uuid4().hex}.log"
        path = evidence_root / name
        try:
            descriptor = secure_evidence_file.open_private_exclusive(path)
        except FileExistsError:
            continue
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            return path
        except BaseException:
            try:
                os.close(descriptor)
            except OSError:
                pass
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            raise
    raise TrustedRunnerError("cannot allocate a unique evidence path")


def _decode_output(output: bytes) -> tuple[str | None, str | None]:
    """Strictly decode UTF-8, then the single bounded host-codepage fallback."""

    try:
        return output.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        host_encoding = codecs.lookup(locale.getpreferredencoding(False)).name
    except LookupError:
        return None, None
    if host_encoding == "utf-8":
        return None, None
    try:
        return output.decode(host_encoding), host_encoding
    except UnicodeDecodeError:
        return None, None


def _oracle_result(
    output: bytes, oracle: Mapping[str, Any] | None
) -> tuple[str, str, str | None]:
    """Evaluate an explicit deterministic oracle against strictly decoded output."""

    if not isinstance(oracle, Mapping):
        return "unverified", "", None
    oracle_type = str(oracle.get("type") or "").strip()
    text, output_encoding = _decode_output(output)
    if text is None:
        return "unverified", oracle_type, None

    if oracle_type == "output_contains":
        raw_required = oracle.get("all")
        required = [raw_required] if isinstance(raw_required, str) else list(raw_required or [])
        raw_forbidden = oracle.get("none")
        forbidden = [raw_forbidden] if isinstance(raw_forbidden, str) else list(raw_forbidden or [])
        ignore_case = oracle.get("ignore_case") is True
        if (
            not required
            or not all(isinstance(item, str) and item for item in required)
            or not all(isinstance(item, str) and item for item in forbidden)
        ):
            return "unverified", oracle_type, output_encoding
        haystack = text.casefold() if ignore_case else text
        required_comparands = [item.casefold() for item in required] if ignore_case else required
        forbidden_comparands = [item.casefold() for item in forbidden] if ignore_case else forbidden
        passed = all(item in haystack for item in required_comparands) and not any(
            item in haystack for item in forbidden_comparands
        )
        return ("pass" if passed else "fail", oracle_type, output_encoding)


    if oracle_type == "json_equals":
        field = str(oracle.get("field") or "").strip()
        if not field or "expected" not in oracle:
            return "unverified", oracle_type, output_encoding
        try:
            value: Any = json.loads(text)
            for segment in field.split("."):
                if not isinstance(value, Mapping) or segment not in value:
                    return "fail", oracle_type, output_encoding
                value = value[segment]
        except (json.JSONDecodeError, TypeError):
            return "fail", oracle_type, output_encoding
        return (
            "pass" if value == oracle.get("expected") else "fail",
            oracle_type,
            output_encoding,
        )

    return "unverified", oracle_type, output_encoding


def run_trusted_command(
    *,
    verification_context_sha256_value: str,
    command_id: str,
    command: Sequence[str],
    cwd: Path | str,
    evidence_root: Path | str,
    evidence_id: str,
    oracle: Mapping[str, Any] | None = None,
    timeout_seconds: float = 300.0,
) -> TrustedRunResult:
    """Execute argv and return a same-process Verification Gate capability."""

    context_sha256 = _sha256(
        verification_context_sha256_value, "verification_context_sha256"
    )
    normalized_command_id = str(command_id or "").strip()
    normalized_evidence_id = str(evidence_id or "").strip()
    if not normalized_command_id:
        raise TrustedRunnerError("command_id is required")
    if not normalized_evidence_id:
        raise TrustedRunnerError("evidence_id is required")
    argv = _argv(command)
    resolved_cwd = Path(cwd).resolve(strict=True)
    if not resolved_cwd.is_dir():
        raise TrustedRunnerError("cwd must be an existing directory")
    resolved_evidence_root = Path(evidence_root).resolve(strict=False)
    resolved_evidence_root.mkdir(parents=True, exist_ok=True)
    if not resolved_evidence_root.is_dir():
        raise TrustedRunnerError("evidence_root must be a directory")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not (0 < float(timeout_seconds) <= MAX_TIMEOUT_SECONDS)
    ):
        raise TrustedRunnerError("timeout_seconds must be positive and <= 3600")

    try:
        completed = bounded_subprocess.run_bounded(
            argv,
            cwd=resolved_cwd,
            env=_safe_environment(),
            timeout_seconds=float(timeout_seconds),
            max_output_bytes=MAX_OUTPUT_BYTES,
        )
    except bounded_subprocess.BoundedSubprocessError as exc:
        raise TrustedRunnerError(str(exc)) from exc
    complete_output = completed.output
    timed_out = completed.timed_out
    truncated = completed.truncated
    returncode = 124 if timed_out else completed.returncode
    stored_output = complete_output
    if timed_out:
        marker = b"\ntrusted runner: command timed out and process tree terminated\n"
        remaining = MAX_OUTPUT_BYTES - len(stored_output)
        if remaining > 0:
            stored_output += marker[:remaining]
        if len(marker) > remaining:
            truncated = True
    elif truncated:
        marker = b"\ntrusted runner: output truncated\n"
        if len(stored_output) >= len(marker):
            stored_output = stored_output[:-len(marker)] + marker
    if truncated:
        oracle_status = "unverified"
        oracle_type = str((oracle or {}).get("type") or "").strip()
        output_encoding = "undetermined"
    else:
        oracle_status, oracle_type, detected_encoding = _oracle_result(complete_output, oracle)
        output_encoding = detected_encoding or "undetermined"
    if timed_out or returncode != 0:
        oracle_status = "fail"

    evidence_path = _write_unique_evidence(
        resolved_evidence_root,
        context_sha256,
        normalized_command_id,
        stored_output,
    )
    evidence_sha256 = file_sha256(evidence_path)

    capability = _TrustedRunCapability(_CONSTRUCTOR_SENTINEL)
    record = _RunRecord(
        verification_context_sha256=context_sha256,
        command_id=normalized_command_id,
        command=tuple(argv),
        returncode=returncode,
        output_captured=not truncated,
        output_truncated=truncated,
        output_encoding=output_encoding,
        oracle_status=oracle_status,
        oracle_type=oracle_type,
        evidence_id=normalized_evidence_id,
        evidence_reference=str(evidence_path),
        evidence_sha256=evidence_sha256,
    )
    _LIVE_RUNS[capability] = record
    return TrustedRunResult(
        capability=capability,
        command_result={
            "id": normalized_command_id,
            "command": argv,
            "returncode": returncode,
            "output_captured": not truncated,
            "output_truncated": truncated,
            "output_encoding": output_encoding,
            "oracle_status": oracle_status,
            "oracle_type": oracle_type,
            "timed_out": timed_out,
        },
        evidence={
            "id": normalized_evidence_id,
            "source_type": "command_output",
            "command_id": normalized_command_id,
            "reference": str(evidence_path),
            "sha256": evidence_sha256,
        },
    )


def verify_trusted_run_capability(
    capability: object,
    *,
    expected_verification_context_sha256: str,
    command_id: str,
    command: Any,
    returncode: Any,
    output_captured: Any,
    output_truncated: Any,
    output_encoding: Any,
    oracle_status: Any,
    oracle_type: Any,
    evidence_items: list[Mapping[str, Any]],
) -> dict[str, Any]:
    """Consume only a live capability registered by this module instance."""

    try:
        record = _LIVE_RUNS.get(capability)
    except TypeError as exc:
        raise CapabilityUnavailableError(
            "trusted host capability is unavailable; rerun verification"
        ) from exc
    if record is None:
        raise CapabilityUnavailableError(
            "trusted host capability is unavailable; rerun verification"
        )
    expected_context = _sha256(
        expected_verification_context_sha256,
        "expected_verification_context_sha256",
    )
    supplied_command = _argv(command)
    supplied_evidence = [item for item in evidence_items if isinstance(item, Mapping)]
    expected_evidence = {
        "id": record.evidence_id,
        "source_type": "command_output",
        "command_id": record.command_id,
        "reference": record.evidence_reference,
        "sha256": record.evidence_sha256,
    }
    mismatches: list[str] = []
    if record.verification_context_sha256 != expected_context:
        mismatches.append("verification context")
    if record.command_id != command_id:
        mismatches.append("command_id")
    if list(record.command) != supplied_command:
        mismatches.append("command")
    if record.returncode != returncode:
        mismatches.append("returncode")
    if record.output_captured is not output_captured:
        mismatches.append("output_captured")
    if record.output_truncated is not output_truncated:
        mismatches.append("output_truncated")
    if record.output_encoding != output_encoding:
        mismatches.append("output_encoding")
    if record.oracle_status != oracle_status:
        mismatches.append("oracle_status")
    if record.oracle_type != oracle_type:
        mismatches.append("oracle_type")
    if supplied_evidence != [expected_evidence]:
        mismatches.append("evidence")
    evidence_path = Path(record.evidence_reference)
    if not evidence_path.is_file() or file_sha256(evidence_path) != record.evidence_sha256:
        mismatches.append("evidence content")
    if mismatches:
        raise CapabilitySecurityError(
            f"trusted run capability mismatch: {', '.join(mismatches)}"
        )
    return {
        "producer": PRODUCER,
        "command_id": record.command_id,
        "command": list(record.command),
        "returncode": record.returncode,
        "output_captured": record.output_captured,
        "output_truncated": record.output_truncated,
        "output_encoding": record.output_encoding,
        "oracle_status": record.oracle_status,
        "oracle_type": record.oracle_type,
        "evidence": [
            {
                "evidence_id": record.evidence_id,
                "reference": record.evidence_reference,
                "sha256": record.evidence_sha256,
            }
        ],
    }
