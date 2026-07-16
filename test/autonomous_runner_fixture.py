"""Test-only RSA producer fixtures for autonomous runtime budget tests."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
KEY = json.loads(
    (ROOT / "test" / "fixtures" / "autonomous-runner-rsa-key.json").read_text(
        encoding="utf-8"
    )
)
PRIVATE_KEY = f"rsa-v1:{KEY['n']}:{KEY['e']}:{KEY['d']}"
PUBLIC_KEY = f"rsa-v1:{KEY['n']}:{KEY['e']}"


def configure_state_environment(loop: Any, state_key: str) -> None:
    os.environ[loop.AUTHORITY_KEY_ENV] = state_key
    os.environ[loop.RUNNER_PUBLIC_KEY_ENV] = PUBLIC_KEY
    os.environ.pop(loop.RUNNER_AUTHORITY_KEY_ENV, None)


def _sign(producer: Any, payload: dict[str, Any]) -> None:
    payload["authority_signature"] = producer._signature(payload, PRIVATE_KEY)


def write_test_receipt(
    loop: Any,
    producer: Any,
    state: dict[str, Any],
    artifact_root: Path,
    *,
    name: str,
    passed: bool,
) -> dict[str, Any]:
    artifact_root = artifact_root.resolve()
    attempt = state["attempts"][-1]
    binding = state["admission_binding"]
    raw_path = artifact_root / "trusted-runner-fixtures" / f"{name}.txt"
    receipt_path = raw_path.with_suffix(".receipt.json")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text("fixture pass\n" if passed else "fixture fail\n", encoding="utf-8")
    now = datetime.now(timezone.utc).isoformat()
    receipt = {
        "schema_version": "1.0",
        "signature_scheme": loop.RUNNER_SIGNATURE_SCHEME,
        "authority_key_id": hashlib.sha256(PUBLIC_KEY.encode("ascii")).hexdigest()[:24],
        "admission_authority_signature": state["admission_receipt"]["authority_signature"],
        "producer": "wuyong-autonomous-host-runner",
        "producer_engine_sha256": loop.file_sha256(loop.RUNNER_PRODUCER_PATH),
        "loop_id": state["loop_id"],
        "attempt_id": attempt["attempt_id"],
        "action_hash": attempt["action_hash"],
        "oracle_id": binding["oracle_id"],
        "verification_command_sha256": loop.canonical_json_sha256(
            binding["verification_command"]
        ),
        "command_argv_sha256": loop.canonical_json_sha256(
            loop._verification_argv(binding["verification_command"])
        ),
        "implementation_root": binding["implementation_root"],
        "execution_cwd": binding["execution_cwd"],
        "verification_executable_path": binding["verification_executable_path"],
        "verification_executable_sha256": binding[
            "verification_executable_sha256"
        ],
        "command_started_at": now,
        "cancellation_requested_at": "",
        "process_terminated_at": now,
        "command_finished_at": now,
        "evidence_completed_at": now,
        "execution_deadline_utc": binding["budget_envelope"]["deadline_utc"],
        "execution_timeout_seconds": 1.0,
        "deadline_overrun": False,
        "timed_out": False,
        "returncode": 0 if passed else 1,
        "status": "pass" if passed else "fail",
        "raw_output_artifact_path": str(raw_path),
        "raw_output_artifact_sha256": loop.file_sha256(raw_path),
        "raw_output_bytes": raw_path.stat().st_size,
        "raw_output_total_bytes": raw_path.stat().st_size,
        "raw_output_truncated": False,
        "raw_output_limit_bytes": loop.HARD_MAX_RAW_OUTPUT_BYTES,
        "receipt_type": "autonomous-test-result",
        "count_semantics": "command-exit-status",
        "failed_count": 0 if passed else 1,
        "passed_count": 1 if passed else 0,
    }
    _sign(producer, receipt)
    receipt_path.write_text(json.dumps(receipt, sort_keys=True), encoding="utf-8")
    return {
        "receipt_path": str(receipt_path),
        "receipt_file_sha256": loop.file_sha256(receipt_path),
        **receipt,
    }


def issue_usage(
    loop: Any,
    producer: Any,
    state: dict[str, Any],
    attempt_result: dict[str, Any],
    artifact_root: Path,
    *,
    tokens_used: int,
    cost_microunits: int,
    tool_calls_used: int,
) -> dict[str, Any]:
    artifact_root = artifact_root.resolve()
    attempt = state["attempts"][-1]
    test_result = write_test_receipt(
        loop,
        producer,
        state,
        artifact_root,
        name=f"{attempt['attempt_id']}-usage",
        passed=attempt_result.get("oracle_status") == "pass",
    )
    normalized = loop.validate_attempt_artifacts(state, attempt_result, artifact_root)
    binding = state["admission_binding"]
    change_set = list(normalized.get("change_set") or [])
    if binding.get("behavior_write") is True:
        diff_path = Path(normalized["diff_artifact_path"])
        diff_artifact_path = str(diff_path)
        diff_sha256 = loop.file_sha256(diff_path)
        diff_bytes = diff_path.stat().st_size
    else:
        diff_artifact_path = ""
        diff_sha256 = ""
        diff_bytes = 0
    telemetry_path = artifact_root / "trusted-runner-fixtures" / f"{attempt['attempt_id']}-usage.json"
    telemetry = {
        "schema_version": "1.0",
        "signature_scheme": loop.RUNNER_SIGNATURE_SCHEME,
        "authority_key_id": hashlib.sha256(PUBLIC_KEY.encode("ascii")).hexdigest()[:24],
        "admission_authority_signature": state["admission_receipt"]["authority_signature"],
        "producer": "wuyong-autonomous-host-runner",
        "producer_engine_sha256": loop.file_sha256(loop.RUNNER_PRODUCER_PATH),
        "loop_id": state["loop_id"],
        "attempt_id": attempt["attempt_id"],
        "action_hash": attempt["action_hash"],
        "oracle_id": binding["oracle_id"],
        "verification_command_sha256": loop.canonical_json_sha256(
            binding["verification_command"]
        ),
        "command_argv_sha256": loop.canonical_json_sha256(
            loop._verification_argv(binding["verification_command"])
        ),
        "implementation_root": binding["implementation_root"],
        "execution_cwd": binding["execution_cwd"],
        "verification_executable_path": binding["verification_executable_path"],
        "verification_executable_sha256": binding[
            "verification_executable_sha256"
        ],
        "command_started_at": test_result["command_started_at"],
        "cancellation_requested_at": test_result["cancellation_requested_at"],
        "process_terminated_at": test_result["process_terminated_at"],
        "command_finished_at": test_result["command_finished_at"],
        "evidence_completed_at": test_result["evidence_completed_at"],
        "execution_deadline_utc": binding["budget_envelope"]["deadline_utc"],
        "execution_timeout_seconds": test_result["execution_timeout_seconds"],
        "deadline_overrun": test_result["deadline_overrun"],
        "timed_out": test_result["timed_out"],
        "returncode": test_result["returncode"],
        "status": test_result["status"],
        "raw_output_artifact_path": test_result["raw_output_artifact_path"],
        "raw_output_artifact_sha256": test_result["raw_output_artifact_sha256"],
        "raw_output_bytes": test_result["raw_output_bytes"],
        "raw_output_total_bytes": test_result["raw_output_total_bytes"],
        "raw_output_truncated": test_result["raw_output_truncated"],
        "raw_output_limit_bytes": test_result["raw_output_limit_bytes"],
        "receipt_type": "autonomous-runner-usage-telemetry",
        "telemetry_source": "wuyong-autonomous-host-runner",
        "test_result_receipt_path": test_result["receipt_path"],
        "test_result_receipt_sha256": test_result["receipt_file_sha256"],
        "test_result_authority_signature": test_result["authority_signature"],
        "tokens_measurement_status": "available",
        "tokens_used": tokens_used,
        "tokens_measurement_reason": "trusted provider fixture counter",
        "cost_measurement_status": "available",
        "cost_microunits": cost_microunits,
        "cost_measurement_reason": "trusted provider fixture counter",
        "tool_calls_measurement_status": "available",
        "tool_calls_used": tool_calls_used,
        "tool_calls_measurement_reason": "trusted provider fixture counter",
        "changed_files": change_set,
        "changed_file_count": len(change_set),
        "diff_artifact_path": diff_artifact_path,
        "diff_sha256": diff_sha256,
        "diff_bytes": diff_bytes,
    }
    _sign(producer, telemetry)
    telemetry_path.write_text(json.dumps(telemetry, sort_keys=True), encoding="utf-8")
    return loop.issue_usage_receipt(
        state,
        attempt_result,
        artifact_root,
        runner_telemetry_artifact_path=telemetry_path,
        tokens_used=tokens_used,
        cost_microunits=cost_microunits,
        tool_calls_used=tool_calls_used,
    )
