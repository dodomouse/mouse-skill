"""Execute bounded verification commands and capture integrity-bound evidence.

The serialized command result and evidence digest are the Verification Gate inputs.
"""

from __future__ import annotations

import codecs
import hashlib
import json
import locale
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import bounded_subprocess
import secure_evidence_file


PRODUCER = "wuyong-runtime-foundation-trusted-runner"
SHA256_HEX_LENGTH = 64
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
MAX_TIMEOUT_SECONDS = 3600.0


class TrustedRunnerError(ValueError):
    """Base trusted runner error."""


@dataclass(frozen=True)
class TrustedRunResult:
    """Serializable command result and digest-bound evidence."""

    command_result: dict[str, Any]
    evidence: dict[str, str]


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


def verification_context_material(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Return the normalized material bound to a verification execution.

    Initial path guesses and pre-write authorization artifacts are deliberately not
    part of this digest.  Verification binds to the final actual diff, no-touch
    boundary, baseline record, post-execution change classification, and any
    canonical execution subjects supplied by the Managed Workflow adapter.
    """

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
                        "subject_ids": list(raw.get("subject_ids") or []),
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
                        "subject_ids": [],
                        "waiver": {},
                    }
                )
    return {
        "primary_goal": str(payload.get("primary_goal") or ""),
        "acceptance_criteria": criteria,
        "verification_subjects": list(payload.get("verification_subjects") or []),
        "verification_command_specs": list(
            payload.get("verification_command_specs") or []
        ),
        "repository_root": str(payload.get("repository_root") or ""),
        "scope_session_id": str(payload.get("scope_session_id") or ""),
        "scope_contract_sha256": str(payload.get("scope_contract_sha256") or ""),
        "baseline_head_sha": str(payload.get("baseline_head_sha") or ""),
        "baseline_dirty_snapshot_hash": str(
            payload.get("baseline_dirty_snapshot_hash") or ""
        ),
        "actual_diff_source": str(payload.get("actual_diff_source") or ""),
        "task_diff_sha256": str(payload.get("task_diff_sha256") or ""),
        "actual_changed_files": list(payload.get("actual_changed_files") or []),
        "no_touch": list(payload.get("no_touch") or []),
        "preexisting_dirty_files": list(
            payload.get("preexisting_dirty_files") or []
        ),
        "change_scope_map": list(payload.get("change_scope_map") or []),
        "renamed_files": list(payload.get("renamed_files") or []),
        "case_sensitive": payload.get("case_sensitive", True),
    }


def verification_context_sha256(payload: Mapping[str, Any]) -> str:
    """Hash normalized verification context material."""

    return canonical_json_sha256(verification_context_material(payload))


def command_spec_material(
    *,
    command_id: str,
    command: Sequence[str],
    cwd: Path | str,
    evidence_id: str,
    oracle: Mapping[str, Any] | None,
    timeout_seconds: float,
) -> dict[str, Any]:
    """Return the exact deterministic command plan bound to its output."""

    return {
        "command_id": str(command_id),
        "argv": list(command),
        "cwd": str(Path(cwd).resolve(strict=True)),
        "evidence_id": str(evidence_id),
        "oracle": dict(oracle or {"type": "exit_code"}),
        "timeout_seconds": float(timeout_seconds),
    }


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
    output: bytes,
    oracle: Mapping[str, Any] | None,
    *,
    returncode: int,
) -> tuple[str, str, str | None]:
    if not isinstance(oracle, Mapping):
        return "unverified", "", None
    oracle_type = str(oracle.get("type") or "").strip()
    if oracle_type == "exit_code":
        expected = oracle.get("expected", 0)
        if isinstance(expected, bool) or not isinstance(expected, int):
            return "unverified", oracle_type, None
        return ("pass" if returncode == expected else "fail", oracle_type, None)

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
        required_values = [item.casefold() for item in required] if ignore_case else required
        forbidden_values = [item.casefold() for item in forbidden] if ignore_case else forbidden
        passed = all(item in haystack for item in required_values) and not any(
            item in haystack for item in forbidden_values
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
    """Execute argv and return deterministic command/evidence records."""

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
    command_spec = command_spec_material(
        command_id=normalized_command_id,
        command=argv,
        cwd=resolved_cwd,
        evidence_id=normalized_evidence_id,
        oracle=oracle,
        timeout_seconds=float(timeout_seconds),
    )
    command_spec_sha256 = canonical_json_sha256(command_spec)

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
            stored_output = stored_output[: -len(marker)] + marker

    oracle_status, oracle_type, detected_encoding = _oracle_result(
        complete_output,
        oracle,
        returncode=returncode,
    )
    output_encoding = detected_encoding or "undetermined"
    if timed_out or returncode != 0:
        oracle_status = "fail"
    elif truncated and oracle_type != "exit_code":
        # Output-dependent conclusions must be rerun when their evidence was cut.
        oracle_status = "unverified"

    evidence_path = _write_unique_evidence(
        resolved_evidence_root,
        context_sha256,
        normalized_command_id,
        stored_output,
    )
    # The Gate performs the single authoritative read-back from the secured
    # evidence path.  Hash the bytes already held by this request here instead
    # of reading a potentially large output file twice in the same run.
    evidence_sha256 = hashlib.sha256(stored_output).hexdigest()
    return TrustedRunResult(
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
            "diagnostics": (
                ["output_truncated_but_exit_code_oracle_authoritative"]
                if truncated and oracle_status == "pass" and oracle_type == "exit_code"
                else []
            ),
            "verification_context_sha256": context_sha256,
            "command_spec_sha256": command_spec_sha256,
        },
        evidence={
            "id": normalized_evidence_id,
            "source_type": "command_output",
            "command_id": normalized_command_id,
            "reference": str(evidence_path),
            "sha256": evidence_sha256,
            "verification_context_sha256": context_sha256,
            "command_spec_sha256": command_spec_sha256,
        },
    )
