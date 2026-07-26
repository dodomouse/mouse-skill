"""Execute verification commands and mint same-process opaque capabilities.

Trust boundary: this module is intended to run inside the trusted host process.
It prevents a JSON payload, environment variable, command subprocess, or a
different process/session from manufacturing Verification Gate authority.  It
does not attempt to defend against arbitrary Python code execution inside the
same trusted host process.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence


PRODUCER = "wuyong-runtime-foundation-trusted-runner"
SHA256_HEX_LENGTH = 64
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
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
    output_checked: bool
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
    """Bind a live execution to criteria and path scope, not caller results."""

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
                        "command_ids": list(raw.get("command_ids") or []),
                        "evidence_ids": list(raw.get("evidence_ids") or []),
                    }
                )
            else:
                criteria.append(
                    {
                        "id": f"criterion-{index}",
                        "criterion": str(raw),
                        "command_ids": [],
                        "evidence_ids": [],
                    }
                )
    return canonical_json_sha256(
        {
            "acceptance_criteria": criteria,
            "changed_files": list(payload.get("changed_files") or []),
            "allowed_paths": list(payload.get("allowed_paths") or []),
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
    argv = [item for item in command]
    if not argv or not all(isinstance(item, str) and item for item in argv):
        raise TrustedRunnerError("trusted command must be a non-empty argv sequence")
    return argv


def _safe_environment() -> dict[str, str]:
    """Do not leak host authority, credentials, or capability material."""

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
    return {
        key: value
        for key, value in os.environ.items()
        if not any(fragment in key.upper() for fragment in denied_fragments)
    }


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def run_trusted_command(
    *,
    verification_context_sha256_value: str,
    command_id: str,
    command: Sequence[str],
    cwd: Path | str,
    evidence_root: Path | str,
    evidence_id: str,
    timeout_seconds: float = 300.0,
) -> TrustedRunResult:
    """Actually execute argv and return a same-session Verification Gate capability."""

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
    if isinstance(timeout_seconds, bool) or timeout_seconds <= 0:
        raise TrustedRunnerError("timeout_seconds must be positive")

    timed_out = False
    try:
        completed = subprocess.run(
            argv,
            cwd=resolved_cwd,
            env=_safe_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=float(timeout_seconds),
        )
        output = completed.stdout or b""
        returncode = completed.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        output = (exc.stdout or b"") + b"\ntrusted runner: command timed out\n"
        returncode = 124

    if type(returncode) is not int:
        raise TrustedRunnerError("subprocess returned a non-integer returncode")
    truncated = len(output) > MAX_OUTPUT_BYTES
    if truncated:
        output = output[:MAX_OUTPUT_BYTES] + b"\ntrusted runner: output truncated\n"
    evidence_path = (
        resolved_evidence_root
        / f"{hashlib.sha256(normalized_command_id.encode('utf-8')).hexdigest()[:24]}.log"
    )
    _atomic_write(evidence_path, output)
    evidence_sha256 = file_sha256(evidence_path)

    capability = _TrustedRunCapability(_CONSTRUCTOR_SENTINEL)
    record = _RunRecord(
        verification_context_sha256=context_sha256,
        command_id=normalized_command_id,
        command=tuple(argv),
        returncode=returncode,
        output_checked=True,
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
            "output_checked": True,
            "timed_out": timed_out,
            "output_truncated": truncated,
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
    output_checked: Any,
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
    supplied_evidence = [
        item for item in evidence_items if isinstance(item, Mapping)
    ]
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
    if record.output_checked is not output_checked:
        mismatches.append("output_checked")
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
        "output_checked": record.output_checked,
        "evidence": [
            {
                "evidence_id": record.evidence_id,
                "reference": record.evidence_reference,
                "sha256": record.evidence_sha256,
            }
        ],
    }
