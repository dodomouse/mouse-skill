#!/usr/bin/env python3
"""Selftest task-wizard multi-agent continuous refill propagation."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from skill_capability_lib import ROOT, read_text


BRIDGE = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
REQUIRED_WORK_UNIT_FIELDS = {
    "work_unit_id",
    "scope_key",
    "resource_class",
    "state",
    "depends_on",
    "allowed_paths",
    "no_touch_paths",
    "risk_level",
    "verification_hint",
}


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def run_json(cmd: list[str]) -> tuple[int, dict[str, Any]]:
    proc = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if proc.returncode != 0:
        payload.setdefault("status", "FAIL")
        payload.setdefault("stderr", proc.stderr.strip())
    return proc.returncode, payload


def expect(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def check_canonical_work_units(units: list[dict[str, Any]], problems: list[str]) -> None:
    for index, unit in enumerate(units):
        missing = sorted(field for field in REQUIRED_WORK_UNIT_FIELDS if field not in unit)
        expect(not missing, f"suggested_work_units[{index}] missing canonical fields: {missing}", problems)
        expect(unit.get("state") == "ready", f"suggested_work_units[{index}] state must be ready", problems)
        expect(isinstance(unit.get("depends_on"), list), f"suggested_work_units[{index}] depends_on must be list", problems)
        expect(isinstance(unit.get("allowed_paths"), list), f"suggested_work_units[{index}] allowed_paths must be list", problems)
        expect(isinstance(unit.get("no_touch_paths"), list), f"suggested_work_units[{index}] no_touch_paths must be list", problems)


def check_dependency_semantics(units: list[dict[str, Any]], problems: list[str]) -> None:
    by_id = {str(unit.get("work_unit_id") or ""): unit for unit in units}
    expect("implementation-worker" in by_id, "packet must include implementation-worker for fix deliverable", problems)
    expect("integration-worker" in by_id, "packet must include integration-worker for report deliverable", problems)
    expect("verifier-worker" in by_id, "packet must include verifier-worker for verification deliverable", problems)
    if {"implementation-worker", "integration-worker"} <= set(by_id):
        expect(
            "implementation-worker" in by_id["integration-worker"].get("depends_on", []),
            "integration-worker must depend on implementation-worker when present",
            problems,
        )
    if {"implementation-worker", "verifier-worker"} <= set(by_id):
        expect(
            "implementation-worker" in by_id["verifier-worker"].get("depends_on", []),
            "verifier-worker must depend on implementation-worker when present",
            problems,
        )
    if {"integration-worker", "verifier-worker"} <= set(by_id):
        expect(
            "integration-worker" in by_id["verifier-worker"].get("depends_on", []),
            "verifier-worker must retain integration dependency when present",
            problems,
        )


def slice_contract() -> dict[str, Any]:
    return {
        "slice_id": "slice-task-wizard-refill",
        "primary_goal": "执行多 agent refill route packet selftest",
        "primary_output": "analysis, fix, verification, report",
        "allowed_reads": ["src", "docs"],
        "allowed_writes": ["src"],
        "allowed_files": ["src"],
        "no_touch": [".git", "codex_context", "codex_artifact"],
        "max_change_budget": "small",
        "verification_command": "python3 scripts/run_all_checks.py --mode quick --format json --summary-only",
        "done_when": "verification passes",
        "stop_when": "host delegation unavailable or boundary violation",
        "evidence_required": ["runtime_agent_id or spawn_call_id for delegated work"],
        "status": "pending",
    }


def intent() -> dict[str, Any]:
    return {
        "selected_menu_branch": "5",
        "task_kind": "large-playdown",
        "explicit_skill_calls": ["wuyong-task-wizard", "wuyong-workflow-runtime"],
        "user_text": "启用多 agents，尽可能并发执行，agent 结束后继续启动新的 agent",
        "expected_deliverables": ["analysis", "fix", "verification", "report"],
        "multi_deliverable_task": True,
        "user_requested_multi_agent": True,
        "user_requested_workflow_runtime": True,
        "workflow_route_requested": True,
        "policy_decision": {"decision": "allow"},
        "test_oracle_contract": {"status": "pass"},
    }


def check_docs(problems: list[str]) -> None:
    wizard = read_text(ROOT / "wuyong-task-wizard" / "SKILL.md")
    template = read_text(ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md")
    for marker in ("continuous_refill", "no_refill_requires_downshift_record", "host_capability_required"):
        expect(marker in wizard, f"wuyong-task-wizard/SKILL.md must expose {marker}", problems)
    expect("Default Workflow Runtime / Playdown Decomposition Gate" in wizard, "wizard must define default workflow/playdown decomposition gate", problems)
    expect("wuyong-workflow-runtime" in wizard and "wuyong-task-playdown" in wizard and "wuyong-habit" in wizard, "wizard must keep workflow/playdown/habit default controllers", problems)
    expected_sections = [
        "instruction_summary:",
        "route:",
        "workflow_control_decision:",
        "current_slice:",
        "delegation_summary:",
        "verification_decision:",
        "result_or_next_decision:",
    ]
    try:
        default_block = template.split("```yaml\n", 1)[1].split("\n```", 1)[0]
    except IndexError:
        problems.append("task-wizard-output-template.md must contain the default YAML output block")
    else:
        actual_sections = [line.strip() for line in default_block.splitlines() if line.strip()]
        expect(actual_sections == expected_sections, f"template seven-field envelope mismatch: {actual_sections!r}", problems)
    expect("详细 ledger 只在" in template and "嵌套内容" in template, "template must keep detailed control data conditional and nested", problems)
    expect("Habit/Delegation" in template and "Runtime/Foundation" in template, "template must name nested delegation/runtime ledgers", problems)


def check_route_packet(problems: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        slice_path = root / "slice.json"
        intent_path = root / "intent.json"
        write_json(slice_path, slice_contract())
        write_json(intent_path, intent())
        runtime_root = root / "runtime"
        cmd = [
            sys.executable,
            str(BRIDGE),
            "build-wizard-route-packet",
            "--slice-contract",
            str(slice_path),
            "--intent",
            str(intent_path),
            "--implementation-root",
            str(ROOT),
            "--runtime-root",
            str(runtime_root),
            "--output-root",
            str(runtime_root / "routes"),
            "--format",
            "json",
        ]
        rc, packet = run_json(cmd)
    expect(rc == 0 and packet.get("status") == "wizard_workflow_route_packet_ready", f"route packet failed: {packet}", problems)
    hint = packet.get("delegation_decision_hint", {})
    expect(hint.get("explicit_workflow_intent") is True, "packet must set explicit workflow intent", problems)
    expect(hint.get("explicit_delegation_intent") is True, "packet must set explicit delegation intent", problems)
    expect(hint.get("continuous_refill_required") is True, "packet must require continuous refill", problems)
    expect(hint.get("silent_no_spawn_allowed") is False, "packet must forbid silent no_spawn", problems)
    expect(hint.get("no_refill_requires_downshift_record") is True, "packet must require downshift when no refill", problems)
    refill = packet.get("continuous_refill", {})
    expect(refill.get("enabled") is True, "packet must include continuous_refill.enabled", problems)
    expect(refill.get("target_profile") == "auto", "implicit workflow profile must remain auto until canonical habit resolves it", problems)
    expect(refill.get("baseline_refill_target") is None, "implicit auto profile must not prefill a concrete refill baseline", problems)
    suggested_units = packet.get("suggested_work_units", [])
    expect(len(suggested_units) >= 4, "packet must suggest at least four work units", problems)
    check_canonical_work_units(suggested_units, problems)
    check_dependency_semantics(suggested_units, problems)


def main() -> int:
    problems: list[str] = []
    check_docs(problems)
    check_route_packet(problems)
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
