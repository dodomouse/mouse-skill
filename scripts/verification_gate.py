#!/usr/bin/env python3
"""Deterministic verification evidence and completion gate."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Mapping


TRUSTED_RUNNER_MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-runtime-foundation"
    / "assets"
    / "runtime"
    / "trusted_command_runner.py"
)


def _load_trusted_runner_module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "wuyong_trusted_command_runner",
        TRUSTED_RUNNER_MODULE_PATH,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(
            f"cannot load trusted command runner: {TRUSTED_RUNNER_MODULE_PATH}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


trusted_runner = _load_trusted_runner_module()
FINAL_STATUSES = {"pass", "partial", "blocked", "unverified", "waived_by_user"}
COMMAND_EVIDENCE_SOURCE = "command_output"
REJECTED_EVIDENCE_SOURCES = {
    "agent_report",
    "cache",
    "model_report",
    "self_report",
    "worker",
    "worker_report",
}


def _inside(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _path_violations(changed_files: list[str], allowed_paths: list[str]) -> list[str]:
    if not allowed_paths:
        return []
    allowed = [Path(path) for path in allowed_paths]
    violations: list[str] = []
    for raw in changed_files:
        path = Path(raw)
        if not any(path.resolve() == base.resolve() or _inside(path, base) for base in allowed):
            violations.append(raw)
    return violations


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _command(value: Any) -> str | list[str]:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list) and value and all(
        isinstance(item, str) and item.strip() for item in value
    ):
        return [item.strip() for item in value]
    return ""


def _string_ids(value: Any) -> list[str]:
    if isinstance(value, str):
        item = value.strip()
        return [item] if item else []
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _command_records(
    items: list[Any],
    verification_context_sha256: str,
    evidence_items: list[Any],
    trusted_capabilities: Mapping[str, object],
) -> tuple[
    dict[str, dict[str, Any]],
    list[dict[str, Any]],
    list[str],
    list[str],
    dict[str, dict[str, dict[str, str]]],
]:
    records: dict[str, dict[str, Any]] = {}
    failed: list[dict[str, Any]] = []
    invalid: list[str] = []
    security_violations: list[str] = []
    trusted_evidence: dict[str, dict[str, dict[str, str]]] = {}
    for index, raw in enumerate(items, start=1):
        if not isinstance(raw, dict):
            invalid.append(f"command_results[{index}] must be an object")
            continue
        command_id = _text(raw.get("id") or raw.get("command_id"))
        command = _command(raw.get("command"))
        if not command:
            command = _command(raw.get("cmd"))
        returncode = raw.get("returncode")
        output_checked = raw.get("output_checked")
        reasons: list[str] = []
        if not command_id:
            reasons.append("command_id missing")
        elif command_id in records:
            reasons.append("duplicate command_id")
        if not command:
            reasons.append("command missing")
        # bool is an int subclass. Exact type checking prevents True/1 equivalence.
        if type(returncode) is not int:
            reasons.append("returncode must be an integer and not a boolean")
        if output_checked is not True:
            reasons.append("output_checked must be true")
        verified_run: dict[str, Any] | None = None
        if "trusted_receipt" in raw:
            security_violations.append(
                f"{command_id or f'<command-{index}>'}: serialized trusted receipts are not accepted"
            )
        capability = trusted_capabilities.get(command_id) if command_id else None
        if capability is None:
            reasons.append(
                "trusted host capability is unavailable; rerun verification"
            )
        else:
            command_evidence = [
                item
                for item in evidence_items
                if isinstance(item, Mapping)
                and _text(item.get("command_id")) == command_id
            ]
            try:
                verified_run = trusted_runner.verify_trusted_run_capability(
                    capability,
                    expected_verification_context_sha256=verification_context_sha256,
                    command_id=command_id,
                    command=command,
                    returncode=returncode,
                    output_checked=output_checked,
                    evidence_items=command_evidence,
                )
            except trusted_runner.CapabilityUnavailableError as exc:
                reasons.append(str(exc))
            except trusted_runner.CapabilitySecurityError as exc:
                security_violations.append(
                    f"{command_id or f'<command-{index}>'}: {exc}"
                )
            except trusted_runner.TrustedRunnerError as exc:
                reasons.append(str(exc))
        command_security_violations = [
            item
            for item in security_violations
            if item.startswith(f"{command_id or f'<command-{index}>'}:")
        ]
        result = (
            "unverified"
            if reasons or command_security_violations
            else ("pass" if returncode == 0 else "partial")
        )
        record = {
            "command_id": command_id or f"<command-{index}>",
            "command": command,
            "returncode": returncode,
            "output_checked": output_checked is True,
            "result": result,
        }
        if reasons:
            record["reasons"] = reasons
            invalid.extend(f"{record['command_id']}: {reason}" for reason in reasons)
        if not reasons and not command_security_violations and verified_run is not None:
            trusted_evidence[command_id] = {
                item["evidence_id"]: dict(item)
                for item in verified_run["evidence"]
            }
        if result == "partial":
            failed.append(record)
        if command_id and command_id not in records:
            records[command_id] = record
    return records, failed, invalid, security_violations, trusted_evidence


def _evidence_records(
    items: list[Any],
    commands: dict[str, dict[str, Any]],
    trusted_evidence: dict[str, dict[str, dict[str, str]]],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[str]]:
    records: dict[str, dict[str, Any]] = {}
    rejected: list[dict[str, Any]] = []
    invalid: list[str] = []
    for index, raw in enumerate(items, start=1):
        if not isinstance(raw, dict):
            invalid.append(f"evidence[{index}] must be an object")
            continue
        evidence_id = _text(raw.get("id") or raw.get("evidence_id"))
        source_type = _text(raw.get("source_type") or raw.get("provenance")).lower().replace("-", "_")
        command_id = _text(raw.get("command_id"))
        reference = _text(
            raw.get("reference")
            or raw.get("output_ref")
            or raw.get("path")
            or raw.get("artifact_path")
            or raw.get("uri")
        )
        sha256 = _text(raw.get("sha256")).lower()
        reasons: list[str] = []
        if not evidence_id:
            reasons.append("evidence_id missing")
        elif evidence_id in records:
            reasons.append("duplicate evidence_id")
        if source_type in REJECTED_EVIDENCE_SOURCES:
            reasons.append(f"{source_type} is not verification evidence")
        elif source_type != COMMAND_EVIDENCE_SOURCE:
            reasons.append(f"source_type must be {COMMAND_EVIDENCE_SOURCE}")
        if not command_id:
            reasons.append("command_id missing")
        elif command_id not in commands:
            reasons.append("command_id does not reference command_results")
        if not reference:
            reasons.append("evidence reference missing")
        if not sha256:
            reasons.append("evidence sha256 missing")
        expected_evidence = trusted_evidence.get(command_id, {}).get(evidence_id)
        if expected_evidence is None:
            reasons.append("evidence is not bound by a live trusted command run")
        else:
            if reference != expected_evidence["reference"]:
                reasons.append("evidence reference does not match trusted run")
            if sha256 != expected_evidence["sha256"]:
                reasons.append("evidence sha256 does not match trusted run")
        record = {
            "evidence_id": evidence_id or f"<evidence-{index}>",
            "source_type": source_type,
            "command_id": command_id,
            "reference": reference,
            "sha256": sha256,
            "valid": not reasons,
        }
        if reasons:
            record["reasons"] = reasons
            rejected.append(record)
            invalid.extend(f"{record['evidence_id']}: {reason}" for reason in reasons)
        elif evidence_id:
            records[evidence_id] = record
    return records, rejected, invalid


def _waiver_valid(criterion: dict[str, Any]) -> tuple[bool, str]:
    waiver = criterion.get("waiver")
    if not isinstance(waiver, dict):
        return False, "waiver object missing"
    scope = _text(waiver.get("scope"))
    reason = _text(waiver.get("reason"))
    authorized_by = _text(waiver.get("authorized_by")).lower()
    if not scope:
        return False, "waiver scope missing"
    if not reason:
        return False, "waiver reason missing"
    if authorized_by != "user":
        return False, "waiver must be explicitly authorized_by=user"
    return True, ""


def _criterion_row(
    raw: Any,
    index: int,
    commands: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], list[str]]:
    if not isinstance(raw, dict):
        text = str(raw)
        return {
            "id": f"criterion-{index}",
            "criterion": text,
            "status": "unverified",
            "command_ids": [],
            "evidence_ids": [],
        }, [f"criterion-{index}: criterion must be an object"]

    criterion_id = _text(raw.get("id")) or f"criterion-{index}"
    text = _text(raw.get("criterion") or raw.get("text")) or criterion_id
    declared_status = _text(raw.get("status") or raw.get("result"))
    command_ids = _string_ids(raw.get("command_ids") or raw.get("command_id"))
    evidence_ids = _string_ids(raw.get("evidence_ids") or raw.get("evidence_id"))
    reasons: list[str] = []

    if declared_status not in FINAL_STATUSES:
        status = "unverified"
        reasons.append(f"status must be one of {sorted(FINAL_STATUSES)}")
    elif declared_status == "waived_by_user":
        valid, reason = _waiver_valid(raw)
        status = "waived_by_user" if valid else "unverified"
        if reason:
            reasons.append(reason)
    elif declared_status in {"blocked", "partial", "unverified"}:
        status = declared_status
        reasons.append(f"criterion declared {declared_status}")
    else:
        if not command_ids:
            reasons.append("pass criterion has no command_ids")
        if not evidence_ids:
            reasons.append("pass criterion has no evidence_ids")
        missing_commands = [item for item in command_ids if item not in commands]
        missing_evidence = [item for item in evidence_ids if item not in evidence]
        if missing_commands:
            reasons.append(f"unknown command_ids: {', '.join(missing_commands)}")
        if missing_evidence:
            reasons.append(f"unknown or rejected evidence_ids: {', '.join(missing_evidence)}")

        bound_evidence = [evidence[item] for item in evidence_ids if item in evidence]
        evidenced_commands = {item["command_id"] for item in bound_evidence}
        commands_without_evidence = [item for item in command_ids if item not in evidenced_commands]
        if commands_without_evidence:
            reasons.append(f"command_ids without bound command_output evidence: {', '.join(commands_without_evidence)}")

        bound_commands = [commands[item] for item in command_ids if item in commands]
        if any(item["result"] == "partial" for item in bound_commands):
            status = "partial"
            reasons.append("bound verification command failed")
        elif any(item["result"] != "pass" for item in bound_commands):
            status = "unverified"
            reasons.append("bound verification command is not verified")
        elif reasons:
            status = "unverified"
        else:
            status = "pass"

    row = {
        "id": criterion_id,
        "criterion": text,
        "status": status,
        "command_ids": command_ids,
        "evidence_ids": evidence_ids,
    }
    if declared_status == "waived_by_user" and isinstance(raw.get("waiver"), dict):
        row["waiver"] = raw["waiver"]
    return row, [f"{criterion_id}: {reason}" for reason in reasons]


def evaluate_verification_gate(
    payload: dict[str, Any],
    *,
    trusted_capabilities: Mapping[str, object] | None = None,
) -> dict[str, Any]:
    criteria = _list(payload.get("acceptance_criteria"))
    command_items = _list(payload.get("command_results"))
    evidence_items = _list(payload.get("evidence"))
    changed_files = [str(item) for item in _list(payload.get("changed_files"))]
    allowed_paths = [str(item) for item in _list(payload.get("allowed_paths"))]

    verification_context_sha256 = trusted_runner.verification_context_sha256(
        payload
    )
    (
        commands,
        failed_commands,
        invalid_commands,
        security_violations,
        trusted_evidence,
    ) = _command_records(
        command_items,
        verification_context_sha256,
        evidence_items,
        trusted_capabilities or {},
    )
    evidence, rejected_evidence, invalid_evidence = _evidence_records(
        evidence_items,
        commands,
        trusted_evidence,
    )
    acceptance_matrix: list[dict[str, Any]] = []
    cannot_claim: list[str] = []

    for index, criterion in enumerate(criteria, start=1):
        row, reasons = _criterion_row(criterion, index, commands, evidence)
        acceptance_matrix.append(row)
        cannot_claim.extend(reasons)

    if not criteria:
        cannot_claim.append("acceptance_matrix missing")
    if not command_items and any(item["status"] != "waived_by_user" for item in acceptance_matrix):
        cannot_claim.append("command_results missing")
    if invalid_commands:
        cannot_claim.extend(f"invalid command evidence: {item}" for item in invalid_commands)
    if invalid_evidence:
        cannot_claim.extend(f"invalid evidence: {item}" for item in invalid_evidence)

    path_violations = _path_violations(changed_files, allowed_paths)
    if path_violations:
        cannot_claim.append("changed_files outside allowed_paths")

    statuses = {item["status"] for item in acceptance_matrix}
    all_criteria_waived = bool(statuses) and statuses == {"waived_by_user"}
    if path_violations or security_violations or "blocked" in statuses:
        decision = "blocked"
    elif not command_items and not all_criteria_waived:
        # A reported partial/pass result is not execution evidence. With no
        # actual command record the only truthful result is unverified.
        decision = "unverified"
    elif failed_commands or "partial" in statuses:
        decision = "partial"
    elif not criteria or invalid_commands or invalid_evidence or "unverified" in statuses:
        decision = "unverified"
    elif "waived_by_user" in statuses:
        decision = "waived_by_user"
    elif statuses == {"pass"}:
        decision = "pass"
    else:
        decision = "unverified"

    return {
        "completion_decision": decision,
        "verification_status": decision,
        "verification_context_sha256": verification_context_sha256,
        "acceptance_matrix": acceptance_matrix,
        "command_results": list(commands.values()),
        "failed_commands": failed_commands,
        "invalid_commands": invalid_commands,
        "security_violations": security_violations,
        "accepted_evidence": list(evidence.values()),
        "rejected_evidence": rejected_evidence,
        "missing_evidence": [
            reason
            for reason in cannot_claim
            if "missing" in reason or "no command_ids" in reason or "no evidence_ids" in reason
        ],
        "cannot_claim_done_reasons": cannot_claim,
        "path_violations": path_violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate verification gate JSON")
    parser.add_argument("--payload-json", required=True)
    args = parser.parse_args(argv)
    print(json.dumps(evaluate_verification_gate(json.loads(args.payload_json)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
