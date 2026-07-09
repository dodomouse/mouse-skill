#!/usr/bin/env python3
"""Deterministic verification completion gate."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


PASS_STATUSES = {"pass", "passed", "success", "ok", "0", 0, True}
SATISFIED_STATUSES = {"satisfied", "pass", "passed", "done", "ok", True}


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


def evaluate_verification_gate(payload: dict[str, Any]) -> dict[str, Any]:
    criteria = payload.get("acceptance_criteria") or []
    command_results = payload.get("command_results") or []
    evidence = payload.get("evidence") or []
    changed_files = [str(item) for item in payload.get("changed_files") or []]
    allowed_paths = [str(item) for item in payload.get("allowed_paths") or []]
    acceptance_matrix: list[dict[str, Any]] = []
    cannot_claim: list[str] = []
    missing_evidence: list[str] = []

    for index, criterion in enumerate(criteria, start=1):
        if isinstance(criterion, dict):
            status = criterion.get("status") or criterion.get("result") or "unknown"
            text = str(criterion.get("criterion") or criterion.get("id") or f"criterion-{index}")
        else:
            status = "unknown"
            text = str(criterion)
        satisfied = status in SATISFIED_STATUSES
        acceptance_matrix.append({"criterion": text, "status": status, "satisfied": satisfied})
        if not satisfied:
            cannot_claim.append(f"acceptance criterion not satisfied: {text}")

    failed_commands = []
    for item in command_results:
        if not isinstance(item, dict):
            continue
        status = item.get("status")
        returncode = item.get("returncode")
        if status is not None:
            if status not in PASS_STATUSES:
                failed_commands.append(item)
        elif returncode is not None and returncode not in PASS_STATUSES:
            failed_commands.append(item)
    if failed_commands:
        cannot_claim.append("validation command failed")
    if not criteria:
        cannot_claim.append("acceptance_matrix missing")
    if not evidence:
        missing_evidence.append("evidence")
        cannot_claim.append("evidence missing")
    path_violations = _path_violations(changed_files, allowed_paths)
    if path_violations:
        cannot_claim.append("changed_files outside allowed_paths")

    if path_violations:
        decision = "blocked"
    elif not criteria:
        decision = "unverified"
    elif failed_commands:
        decision = "partial"
    elif not evidence:
        decision = "unverified"
    elif any(not item["satisfied"] for item in acceptance_matrix):
        decision = "partial"
    else:
        decision = "completed"

    return {
        "completion_decision": decision,
        "acceptance_matrix": acceptance_matrix,
        "missing_evidence": missing_evidence,
        "cannot_claim_done_reasons": cannot_claim,
        "failed_commands": failed_commands,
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
