from __future__ import annotations

import json
from pathlib import Path


PRIMITIVES = [
    "sequential_pipeline",
    "fan_out",
    "barrier_join",
    "adversarial_verify",
    "generate_and_filter",
    "tournament",
    "loop_until_done",
    "retry_failed",
    "commit_range_scan",
    "branch_matrix_scan",
    "cache_lookup",
    "cache_store",
    "cache_invalidate",
    "worktree_prepare",
    "synthesize",
    "closeout",
]


def list_primitives() -> dict:
    return {"status": "OK", "primitives": [{"name": name, "fixed": True} for name in PRIMITIVES]}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(contract_path: Path) -> dict:
    contract = _load(contract_path)
    name = contract.get("name")
    if name not in PRIMITIVES:
        return {"status": "FAIL", "error_code": "unsupported_workflow_primitive", "message": str(name), "recoverability": "choose-fixed-primitive"}
    return {"status": "OK", "primitive": name}


def plan(contract_path: Path) -> dict:
    valid = validate(contract_path)
    if valid["status"] != "OK":
        return valid
    contract = _load(contract_path)
    name = contract["name"]
    return {
        "status": "planned",
        "primitive": name,
        "state_transition": f"{name}:planned",
        "required_policy_decision": contract.get("policy_decision", "needs_user_decision"),
        "forbidden_operations": ["force push", "worker agents commit", "worker agents push", "AI-generated arbitrary script execution without sandbox and approval"],
        "evidence_requirement": "artifact links and Verification Gate required before completion",
        "failure_status": "partial",
    }
