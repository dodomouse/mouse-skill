#!/usr/bin/env python3
"""Foreground producer for bounded autonomous verification telemetry.

This process owns only the runner telemetry authority.  It executes the exact
verification command admitted in one running loop state, enforces the earlier
of the relative timeout and absolute UTC deadline, and writes signed receipts
under ARTIFACT_ROOT.  It never mutates autonomous loop state.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

STATE_AUTHORITY_KEY_ENV = "WUYONG_AUTONOMOUS_AUTHORITY_KEY"
RUNNER_AUTHORITY_KEY_ENV = "WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY"
RUNNER_PUBLIC_KEY_ENV = "WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY"
RUNNER_SIGNATURE_DOMAIN = b"wuyong-autonomous-runner-receipt\0"
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
RSA_SCHEME = "rsa-pkcs1v15-sha256"
HARD_MAX_RAW_OUTPUT_BYTES = 8 * 1024 * 1024
DEADLINE_CANCELLATION_GRACE_SECONDS = 0.5
SAFE_COMMAND_ENVIRONMENT_KEYS = {
    "COMSPEC",
    "LANG",
    "LC_ALL",
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "WINDIR",
}


def _load_process_containment() -> Any:
    module_path = (
        Path(__file__).resolve().parents[2]
        / "wuyong-task-wizard"
        / "scripts"
        / "wuyong_process_containment.py"
    )
    module_name = "_wuyong_process_containment"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(str(getattr(existing, "__file__", ""))).resolve(strict=False)
        if existing_path == module_path.resolve(strict=False):
            return existing
        raise RuntimeError(f"canonical process containment module collision: {existing_path}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical process containment module: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_PROCESS_CONTAINMENT = _load_process_containment()
SHA256_DIGEST_INFO_PREFIX = bytes.fromhex(
    "3031300d060960864801650304020105000420"
)

# Runner authority is a process-start capability.  It is consumed at import so
# later environment mutation cannot turn a state process into a receipt signer,
# and it is absent from every verification subprocess environment.
_PROCESS_ROLE_PID = os.getpid()
_PROCESS_START_STATE_AUTHORITY_PRESENT = bool(os.environ.get(STATE_AUTHORITY_KEY_ENV))
_PROCESS_START_RUNNER_AUTHORITY = os.environ.pop(RUNNER_AUTHORITY_KEY_ENV, "")


def canonical_json_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_sha256(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_private_key(value: str | bytes) -> tuple[int, int, int, str]:
    text = value.decode("ascii") if isinstance(value, bytes) else str(value)
    parts = text.split(":")
    if len(parts) != 4 or parts[0] != "rsa-v1":
        raise ValueError(
            "runner private key must use rsa-v1:<n-hex>:<e-hex>:<d-hex>"
        )
    try:
        n, e, d = (int(part, 16) for part in parts[1:])
    except ValueError as exc:
        raise ValueError("runner private key contains invalid hexadecimal integers") from exc
    if (
        n.bit_length() < 2048
        or n % 2 == 0
        or e < 65537
        or e % 2 == 0
        or e >= n
        or d <= 1
        or d >= n
    ):
        raise ValueError("runner RSA private key must be at least 2048-bit with a valid exponent")
    canonical = f"rsa-v1:{n:x}:{e:x}:{d:x}"
    if text != canonical:
        raise ValueError("runner private key is not in canonical lowercase form")
    return n, e, d, canonical


def _runner_secret() -> tuple[int, int, int, str]:
    if (
        os.getpid() != _PROCESS_ROLE_PID
        or _PROCESS_START_STATE_AUTHORITY_PRESENT
        or not _PROCESS_START_RUNNER_AUTHORITY
    ):
        raise ValueError(
            "runner authority requires a dedicated runner process with the private key "
            "present at process start and no state authority"
        )
    if os.environ.get(STATE_AUTHORITY_KEY_ENV):
        raise ValueError(
            f"{STATE_AUTHORITY_KEY_ENV} must be absent from the runner producer process"
        )
    try:
        return _parse_private_key(_PROCESS_START_RUNNER_AUTHORITY)
    except ValueError as exc:
        raise ValueError(
            f"{RUNNER_AUTHORITY_KEY_ENV} must contain a canonical RSA private key"
        ) from exc


def derive_runner_public_key(value: str | bytes) -> str:
    n, e, _, _ = _parse_private_key(value)
    return f"rsa-v1:{n:x}:{e:x}"


def _key_id(public_key: str) -> str:
    return hashlib.sha256(public_key.encode("ascii")).hexdigest()[:24]


def _emsa_pkcs1_v1_5_sha256(message: bytes, modulus_bytes: int) -> bytes:
    digest_info = SHA256_DIGEST_INFO_PREFIX + hashlib.sha256(message).digest()
    padding_length = modulus_bytes - len(digest_info) - 3
    if padding_length < 8:
        raise ValueError("runner RSA modulus is too short for SHA-256 signature encoding")
    return b"\x00\x01" + (b"\xff" * padding_length) + b"\x00" + digest_info


def _signature(
    payload: Mapping[str, Any], private_key: str | bytes | tuple[int, int, int, str]
) -> str:
    material = copy.deepcopy(dict(payload))
    material.pop("authority_signature", None)
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    if isinstance(private_key, tuple):
        n, _, d, _ = private_key
    else:
        n, _, d, _ = _parse_private_key(private_key)
    modulus_bytes = (n.bit_length() + 7) // 8
    encoded_message = _emsa_pkcs1_v1_5_sha256(
        RUNNER_SIGNATURE_DOMAIN + encoded, modulus_bytes
    )
    signature = pow(int.from_bytes(encoded_message, "big"), d, n)
    return signature.to_bytes(modulus_bytes, "big").hex()


def _safe_component(value: Any) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "")).strip("-.")
    if not normalized:
        raise ValueError("runner artifact identifier is empty")
    return normalized


def _bounded_path(path: Path | str, artifact_root: Path | str, field: str) -> Path:
    root = Path(artifact_root).resolve(strict=False)
    candidate = Path(path)
    resolved = (candidate if candidate.is_absolute() else root / candidate).resolve(
        strict=False
    )
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{field} must stay under ARTIFACT_ROOT") from exc
    return resolved


def _write_json(path: Path, payload: Mapping[str, Any], artifact_root: Path | str) -> Path:
    resolved = _bounded_path(path, artifact_root, "runner receipt path")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(
        prefix=f".{resolved.name}.", suffix=".tmp", dir=str(resolved.parent)
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(dict(payload), stream, ensure_ascii=False, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, resolved)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return resolved


def _utc(value: Any, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 UTC timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(f"{field} must be an ISO-8601 UTC timestamp")
    return parsed


def _command_argv(command: Any) -> list[str]:
    if isinstance(command, str):
        raise ValueError(
            "admitted verification_command must already be a canonical argv array"
        )
    if isinstance(command, Sequence) and not isinstance(command, (bytes, bytearray)):
        argv = list(command)
    else:
        raise ValueError("admitted verification_command must be an argv array")
    if not argv or any(not isinstance(item, str) or not item for item in argv):
        raise ValueError("admitted verification_command argv is invalid")
    return argv


def _command_environment(private_temp: Path | None = None) -> dict[str, str]:
    environment = {
        key: str(os.environ[key])
        for key in sorted(SAFE_COMMAND_ENVIRONMENT_KEYS)
        if key in os.environ
    }
    environment["PYTHONUTF8"] = "1"
    if private_temp is not None:
        for key in ("TEMP", "TMP", "TMPDIR"):
            environment[key] = str(private_temp)
    return environment


def _bound_execution_context(
    binding: Mapping[str, Any], caller_cwd: Path | str | None
) -> tuple[Path, Path, str]:
    root_text = str(binding.get("implementation_root") or "")
    cwd_text = str(binding.get("execution_cwd") or "")
    executable_text = str(binding.get("verification_executable_path") or "")
    executable_sha256 = str(binding.get("verification_executable_sha256") or "")
    if not root_text or not cwd_text or not executable_text:
        raise ValueError("runner admission is missing its bound execution context")
    root_input = Path(root_text)
    cwd_input = Path(cwd_text)
    executable_input = Path(executable_text)
    if not root_input.is_absolute() or not cwd_input.is_absolute() or not executable_input.is_absolute():
        raise ValueError("runner execution context paths must be absolute")
    implementation_root = root_input.resolve(strict=True)
    execution_cwd = cwd_input.resolve(strict=True)
    executable = executable_input.resolve(strict=True)
    if (
        str(implementation_root) != root_text
        or str(execution_cwd) != cwd_text
        or str(executable) != executable_text
    ):
        raise ValueError("runner execution context must already use canonical real paths")
    if not implementation_root.is_dir() or not execution_cwd.is_dir():
        raise ValueError("runner execution_cwd and implementation_root must be directories")
    try:
        execution_cwd.relative_to(implementation_root)
    except ValueError as exc:
        raise ValueError("runner execution_cwd escapes implementation_root") from exc
    if caller_cwd is not None and Path(caller_cwd).resolve(strict=True) != execution_cwd:
        raise ValueError("caller cwd does not match the admitted execution_cwd")
    if not executable.is_file() or not SHA256_PATTERN.fullmatch(executable_sha256):
        raise ValueError("runner verification executable identity is invalid")
    if file_sha256(executable) != executable_sha256:
        raise ValueError("runner verification executable digest changed after admission")
    return execution_cwd, executable, executable_sha256


def _fixed_windows_taskkill() -> tuple[Path, dict[str, str]]:
    system_root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR")
    if not system_root:
        raise RuntimeError("cannot derive the fixed Windows system root for cancellation")
    candidate = (Path(system_root) / "System32" / "taskkill.exe").absolute()
    cursor = candidate
    while True:
        if os.path.lexists(cursor):
            indirect = cursor.is_symlink()
            is_junction = getattr(os.path, "isjunction", None)
            if is_junction and is_junction(cursor):
                indirect = True
            try:
                attributes = cursor.lstat().st_file_attributes
            except (AttributeError, OSError):
                attributes = 0
            if attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
                indirect = True
            if indirect:
                raise RuntimeError(
                    f"fixed Windows taskkill path contains indirection: {cursor}"
                )
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    resolved = candidate.resolve(strict=True)
    if not resolved.is_file():
        raise RuntimeError("fixed Windows taskkill executable is not a regular file")
    return resolved, {"SYSTEMROOT": system_root, "WINDIR": system_root}


def _cancel_process(process: subprocess.Popen[bytes]) -> None:
    if isinstance(process, _PROCESS_CONTAINMENT.ContainedProcess):
        process.terminate_tree()
        return
    if process.poll() is not None:
        return
    if os.name == "nt":
        taskkill, environment = _fixed_windows_taskkill()
        subprocess.run(
            [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            env=environment,
            timeout=2.0,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()


def _drain_bounded_output(
    pipe: Any,
    output_path: Path,
    limit: int,
    metrics: dict[str, Any],
) -> None:
    total = 0
    captured = 0
    try:
        with output_path.open("wb") as output:
            while True:
                chunk = pipe.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if captured < limit:
                    retained = chunk[: limit - captured]
                    output.write(retained)
                    captured += len(retained)
        metrics.update(
            {
                "raw_output_total_bytes": total,
                "raw_output_bytes": captured,
                "raw_output_truncated": total > captured,
            }
        )
    except BaseException as exc:  # propagated on the foreground thread after join
        metrics["error"] = exc
    finally:
        pipe.close()


def _actual_diff_binding(
    state: Mapping[str, Any],
    attempt_result: Mapping[str, Any],
    artifact_root: Path | str,
) -> dict[str, Any]:
    binding = state.get("admission_binding") or {}
    change_set = attempt_result.get("change_set") or []
    if not isinstance(change_set, list) or any(not isinstance(item, str) for item in change_set):
        raise ValueError("attempt_result change_set must be a string array")
    if binding.get("behavior_write") is not True:
        if change_set:
            raise ValueError("readonly runner attempt cannot declare changed files")
        return {
            "changed_files": [],
            "changed_file_count": 0,
            "diff_artifact_path": "",
            "diff_sha256": "",
            "diff_bytes": 0,
        }
    diff_path = _bounded_path(
        attempt_result.get("diff_artifact_path") or "",
        artifact_root,
        "diff_artifact_path",
    )
    if not diff_path.is_file():
        raise ValueError("behavior-write runner telemetry requires the actual diff artifact")
    supplied = str(attempt_result.get("diff_sha256") or "")
    actual = file_sha256(diff_path)
    if supplied != actual:
        raise ValueError("attempt_result diff_sha256 does not match the actual diff artifact")
    return {
        "changed_files": list(change_set),
        "changed_file_count": len(change_set),
        "diff_artifact_path": str(diff_path),
        "diff_sha256": actual,
        "diff_bytes": diff_path.stat().st_size,
    }


def execute_bound_verification(
    state: Mapping[str, Any],
    artifact_root: Path | str,
    *,
    timeout_seconds: float,
    max_output_bytes: int = HARD_MAX_RAW_OUTPUT_BYTES,
    cwd: Path | str | None = None,
    attempt_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute one admitted verification command and emit runner-only receipts."""

    private_key = _runner_secret()
    public_key = derive_runner_public_key(private_key[3])
    attempts = state.get("attempts") or []
    if not attempts or not isinstance(attempts[-1], Mapping):
        raise ValueError("runner producer requires a bound running attempt")
    attempt = attempts[-1]
    if attempt.get("status") != "running":
        raise ValueError("runner producer requires a bound running attempt")
    binding = state.get("admission_binding") or {}
    admission = state.get("admission_receipt") or {}
    if not isinstance(binding, Mapping) or not isinstance(admission, Mapping):
        raise ValueError("runner producer requires the admitted state binding")
    admission_signature = str(admission.get("authority_signature") or "")
    if not SHA256_PATTERN.fullmatch(admission_signature):
        raise ValueError("runner producer requires the admission authority signature")
    expected_runner_key_id = str(admission.get("runner_authority_key_id") or "")
    expected_public_key = str(admission.get("runner_authority_public_key") or "")
    if expected_public_key != public_key or expected_runner_key_id != _key_id(public_key):
        raise ValueError("runner producer key does not match the admitted runner authority")

    try:
        requested_timeout = float(timeout_seconds)
    except (TypeError, ValueError) as exc:
        raise ValueError("timeout_seconds must be a positive number") from exc
    if requested_timeout <= 0:
        raise ValueError("timeout_seconds must be a positive number")
    if (
        isinstance(max_output_bytes, bool)
        or not isinstance(max_output_bytes, int)
        or max_output_bytes < 1
        or max_output_bytes > HARD_MAX_RAW_OUTPUT_BYTES
    ):
        raise ValueError(
            f"max_output_bytes must be between 1 and {HARD_MAX_RAW_OUTPUT_BYTES}"
        )
    deadline_text = str((binding.get("budget_envelope") or {}).get("deadline_utc") or "")
    deadline = _utc(deadline_text, "execution_deadline_utc")
    remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
    effective_timeout = min(
        requested_timeout,
        max(0.0, remaining - DEADLINE_CANCELLATION_GRACE_SECONDS),
    )
    if effective_timeout <= 0:
        raise ValueError("runner deadline expired before command start")

    if binding.get("behavior_write") is True:
        raise ValueError(
            "behavior-write execution requires a trusted workspace diff provider; "
            "the verification-only host runner cannot sign caller-authored diff evidence"
        )

    command = copy.deepcopy(binding.get("verification_command"))
    argv = _command_argv(command)
    execution_cwd, executable, executable_sha256 = _bound_execution_context(
        binding, cwd
    )
    if argv[0] != str(executable):
        raise ValueError(
            "runner verification command executable does not match its admitted identity"
        )
    normalized_result = dict(attempt_result or {})
    if normalized_result.get("attempt_id") != attempt.get("attempt_id"):
        raise ValueError("runner attempt_result attempt_id mismatch")
    if normalized_result.get("action_hash") != attempt.get("action_hash"):
        raise ValueError("runner attempt_result action_hash mismatch")
    diff_binding = _actual_diff_binding(state, normalized_result, artifact_root)

    receipt_dir = (
        Path(artifact_root).resolve(strict=False)
        / "aiskill-runtime"
        / "autonomous-runner"
        / _safe_component(state.get("loop_id"))
        / _safe_component(attempt.get("attempt_id"))
    )
    raw_output_path = _bounded_path(
        receipt_dir / "command-output.bin", artifact_root, "raw command output"
    )
    raw_output_path.parent.mkdir(parents=True, exist_ok=True)
    private_temp = receipt_dir / "private-temp"
    private_temp.mkdir(mode=0o700, exist_ok=True)

    started = datetime.now(timezone.utc)
    process = _PROCESS_CONTAINMENT.spawn_contained(
        argv,
        cwd=execution_cwd,
        env=_command_environment(private_temp),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if process.stdout is None:
        process.kill()
        raise RuntimeError("runner command stdout pipe was not created")
    output_metrics: dict[str, Any] = {}
    reader = threading.Thread(
        target=_drain_bounded_output,
        args=(process.stdout, raw_output_path, max_output_bytes, output_metrics),
        name=f"autonomous-runner-output-{process.pid}",
        daemon=False,
    )
    reader.start()
    timed_out = False
    cancellation_requested: datetime | None = None
    try:
        process.wait(timeout=effective_timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        cancellation_requested = datetime.now(timezone.utc)
        _cancel_process(process)
        try:
            process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    else:
        _cancel_process(process)
    process_terminated = datetime.now(timezone.utc)
    reader.join(timeout=2.0)
    if reader.is_alive():
        _cancel_process(process)
        reader.join(timeout=1.0)
    if reader.is_alive():
        raise RuntimeError("runner output reader did not terminate after command cancellation")
    if output_metrics.get("error") is not None:
        raise RuntimeError("runner could not persist bounded command output") from output_metrics[
            "error"
        ]
    evidence_completed = datetime.now(timezone.utc)
    deadline_overrun = process_terminated > deadline
    if deadline_overrun and (
        not timed_out
        or cancellation_requested is None
        or cancellation_requested > deadline
    ):
        raise RuntimeError(
            "runner command crossed the hard deadline without a pre-deadline "
            "cancellation request"
        )
    returncode = process.returncode
    if isinstance(returncode, bool) or not isinstance(returncode, int):
        raise RuntimeError("runner command did not produce an actual integer returncode")
    if file_sha256(executable) != executable_sha256:
        raise RuntimeError("runner verification executable changed during execution")

    if timed_out:
        status = "timeout"
    elif returncode == 0:
        status = "pass"
    else:
        status = "fail"
    failed_count = 0 if status == "pass" else 1
    passed_count = 1 if status == "pass" else 0
    common = {
        "schema_version": "1.0",
        "signature_scheme": RSA_SCHEME,
        "authority_key_id": _key_id(public_key),
        "admission_authority_signature": admission_signature,
        "producer": "wuyong-autonomous-host-runner",
        "producer_engine_sha256": file_sha256(Path(__file__).resolve()),
        "loop_id": state.get("loop_id"),
        "attempt_id": attempt.get("attempt_id"),
        "action_hash": attempt.get("action_hash"),
        "oracle_id": binding.get("oracle_id"),
        "verification_command_sha256": canonical_json_sha256(command),
        "command_argv_sha256": canonical_json_sha256(argv),
        "implementation_root": str(binding.get("implementation_root")),
        "execution_cwd": str(execution_cwd),
        "verification_executable_path": str(executable),
        "verification_executable_sha256": executable_sha256,
        "command_started_at": started.isoformat(),
        "cancellation_requested_at": (
            cancellation_requested.isoformat() if cancellation_requested else ""
        ),
        "process_terminated_at": process_terminated.isoformat(),
        "command_finished_at": process_terminated.isoformat(),
        "evidence_completed_at": evidence_completed.isoformat(),
        "execution_deadline_utc": deadline_text,
        "execution_timeout_seconds": effective_timeout,
        "deadline_overrun": deadline_overrun,
        "timed_out": timed_out,
        "returncode": returncode,
        "status": status,
        "raw_output_artifact_path": str(raw_output_path),
        "raw_output_artifact_sha256": file_sha256(raw_output_path),
        "raw_output_bytes": output_metrics["raw_output_bytes"],
        "raw_output_total_bytes": output_metrics["raw_output_total_bytes"],
        "raw_output_truncated": output_metrics["raw_output_truncated"],
        "raw_output_limit_bytes": max_output_bytes,
    }
    test_receipt = {
        **common,
        "receipt_type": "autonomous-test-result",
        "count_semantics": "command-exit-status",
        "failed_count": failed_count,
        "passed_count": passed_count,
    }
    test_receipt["authority_signature"] = _signature(test_receipt, private_key)
    test_path = _write_json(receipt_dir / "test-result.json", test_receipt, artifact_root)

    usage_receipt = {
        **common,
        "receipt_type": "autonomous-runner-usage-telemetry",
        "telemetry_source": "wuyong-autonomous-host-runner",
        "test_result_receipt_path": str(test_path),
        "test_result_receipt_sha256": file_sha256(test_path),
        "test_result_authority_signature": test_receipt["authority_signature"],
        "tokens_measurement_status": "unavailable",
        "tokens_used": None,
        "tokens_measurement_reason": "provider token telemetry is not exposed to the subprocess runner",
        "cost_measurement_status": "unavailable",
        "cost_microunits": None,
        "cost_measurement_reason": "provider cost telemetry is not exposed to the subprocess runner",
        "tool_calls_measurement_status": "available",
        "tool_calls_used": 1,
        "tool_calls_measurement_reason": "one subprocess launch observed by the runner",
        **diff_binding,
    }
    usage_receipt["authority_signature"] = _signature(usage_receipt, private_key)
    usage_path = _write_json(
        receipt_dir / "usage-telemetry.json", usage_receipt, artifact_root
    )
    return {
        "schema_version": "1.0",
        "producer": "wuyong-autonomous-host-runner",
        "execution_model": "foreground",
        "process_role": "runner-only",
        "producer_pid": os.getpid(),
        "status": status,
        "timed_out": timed_out,
        "returncode": returncode,
        "test_result_receipt_path": str(test_path),
        "test_result_receipt_sha256": file_sha256(test_path),
        "usage_telemetry_receipt_path": str(usage_path),
        "usage_telemetry_receipt_sha256": file_sha256(usage_path),
    }


def _read_bound_json(path: Path | str, artifact_root: Path | str, field: str) -> dict[str, Any]:
    resolved = _bounded_path(path, artifact_root, field)
    payload = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError(f"{field} must contain a JSON object")
    return dict(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True)
    parser.add_argument("--artifact-root", required=True)
    parser.add_argument("--attempt-result", required=True)
    parser.add_argument("--timeout-seconds", required=True, type=float)
    parser.add_argument(
        "--max-output-bytes", type=int, default=HARD_MAX_RAW_OUTPUT_BYTES
    )
    parser.add_argument("--cwd")
    args = parser.parse_args(argv)
    try:
        state = _read_bound_json(args.state, args.artifact_root, "state path")
        result = _read_bound_json(
            args.attempt_result, args.artifact_root, "attempt result path"
        )
        produced = execute_bound_verification(
            state,
            args.artifact_root,
            timeout_seconds=args.timeout_seconds,
            max_output_bytes=args.max_output_bytes,
            cwd=args.cwd,
            attempt_result=result,
        )
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(
            json.dumps(
                {"schema_version": "1.0", "status": "blocked", "error": str(exc)},
                ensure_ascii=False,
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(produced, ensure_ascii=False, sort_keys=True))
    if produced["status"] == "pass":
        return 0
    return 124 if produced["status"] == "timeout" else 1


if __name__ == "__main__":
    raise SystemExit(main())
