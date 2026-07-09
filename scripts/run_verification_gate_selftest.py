#!/usr/bin/env python3
"""Selftest for deterministic verification gate."""

from __future__ import annotations

from verification_gate import evaluate_verification_gate


def base_payload() -> dict:
    return {
        "acceptance_criteria": [{"criterion": "feature works", "status": "satisfied"}],
        "command_results": [{"cmd": "test", "status": "pass"}],
        "evidence": [{"path": "artifacts/test.log", "kind": "log"}],
        "changed_files": ["src/app.py"],
        "allowed_paths": ["src"],
    }


def main() -> int:
    problems: list[str] = []

    if evaluate_verification_gate(base_payload())["completion_decision"] != "completed":
        problems.append("all pass case must be completed")

    no_evidence = base_payload()
    no_evidence["evidence"] = []
    if evaluate_verification_gate(no_evidence)["completion_decision"] != "unverified":
        problems.append("no evidence must be unverified")

    failed = base_payload()
    failed["command_results"] = [{"cmd": "test", "status": "fail"}]
    if evaluate_verification_gate(failed)["completion_decision"] != "partial":
        problems.append("failed command must be partial")

    no_acceptance = base_payload()
    no_acceptance["acceptance_criteria"] = []
    if evaluate_verification_gate(no_acceptance)["completion_decision"] != "unverified":
        problems.append("missing acceptance criteria must be unverified")

    path_violation = base_payload()
    path_violation["changed_files"] = ["../outside.py"]
    if evaluate_verification_gate(path_violation)["completion_decision"] != "blocked":
        problems.append("changed file outside allowed_paths must block")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} verification gate selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
