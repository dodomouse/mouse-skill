#!/usr/bin/env python3
"""Selftest explicit delegation intent and no_spawn downshift contracts."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from skill_capability_lib import ROOT, read_text, stable_json


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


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


def check_docs(problems: list[str]) -> None:
    wizard = read_text(ROOT / "wuyong-task-wizard" / "SKILL.md")
    template = read_text(ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md")
    routing = read_text(ROOT / "wuyong-task-wizard" / "references" / "routing-matrix.md")
    habit = read_text(ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit" / "MODULE.md")
    ultra = read_text(ROOT / "wuyong-habit-ultra" / "SKILL.md")
    workflow = read_text(ROOT / "wuyong-workflow-runtime" / "SKILL.md")
    workflow_ref = read_text(ROOT / "wuyong-workflow-runtime" / "references" / "wizard-integration.md")
    cluster = read_text(ROOT / "WUYONG_SKILL_CLUSTER.md")

    for label, text in (
        ("wuyong-task-wizard/SKILL.md", wizard),
        ("wuyong-task-wizard/references/routing-matrix.md", routing),
    ):
        expect("Delegation Decision Gate" in text, f"{label} missing Delegation Decision Gate", problems)
        expect("silent no_spawn" in text, f"{label} must forbid silent no_spawn", problems)
        expect("runtime_agent_id" in text and "spawn_call_id" in text, f"{label} must require real delegation ids", problems)

    expect("Parallelizable Deliverable Heuristic" in wizard, "wizard skill missing Parallelizable Deliverable Heuristic", problems)
    expect("delegation_decision" in template, "task-wizard output template missing delegation_decision", problems)
    expect("materialized_ready_work_units" in template, "task-wizard output template missing materialized_ready_work_units", problems)
    expect("downshift_reasons" in template, "task-wizard output template missing downshift_reasons", problems)
    expect(
        "Default Workflow Runtime / Playdown Decomposition Gate" in wizard,
        "wizard skill missing default workflow/playdown decomposition gate",
        problems,
    )
    expect(
        "Default Workflow Runtime / Playdown Decomposition Gate" in routing,
        "routing matrix missing default workflow/playdown decomposition gate",
        problems,
    )
    expect(
        "default_workflow_playdown_decomposition_gate" in template,
        "task-wizard output template missing default workflow/playdown decomposition gate fields",
        problems,
    )
    expect("default_decomposition_controller: wuyong-workflow-runtime" in template, "template must name workflow runtime as default decomposition controller", problems)
    expect("default_playdown_controller: wuyong-task-playdown" in template, "template must name playdown as default serialization controller", problems)
    expect("default_concurrency_controller: wuyong-habit" in template, "template must name habit as default concurrency controller", problems)
    expect("Habit-ultra hard rule" in routing, "routing matrix missing habit-ultra hard rule", problems)
    expect("执行硬规则" in ultra and "允许降级原因" in ultra, "habit-ultra skill must state execution hard rule and allowed downshift reasons", problems)
    expect("habit_ultra_activation_contract" in template, "template missing habit_ultra_activation_contract", problems)
    expect("multi_agent_activation_required" in template, "template missing multi_agent_activation_required field", problems)
    expect("Role-only checklist is not agent evidence" in template, "task-wizard output template must reject role-only checklist evidence", problems)
    expect(
        "Explicit Full / Ultra Delegation Planning" in habit or "Built-In Wizard Delegation Planning" in habit,
        "habit skill missing explicit full/ultra delegation planning",
        problems,
    )
    expect("delegation_decision_hint" in workflow, "workflow skill missing delegation_decision_hint", problems)
    expect("v1.1 Delegation Decision Hint" in workflow_ref, "workflow wizard integration missing v1.1 Delegation Decision Hint", problems)
    expect(
        "Explicit Delegation Intent and Downshift Transparency" in cluster,
        "cluster doc missing explicit delegation intent section",
        problems,
    )


def check_capability_markers(problems: list[str]) -> None:
    task = load_json(ROOT / "wuyong-task-wizard" / "skill.capability.json")
    workflow = load_json(ROOT / "wuyong-workflow-runtime" / "skill.capability.json")
    habit = load_json(ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit" / "module.capability.json")

    gate = task.get("scheduling", {}).get("delegation_decision_gate", {})
    expect(gate.get("enabled") is True, "task-wizard capability missing delegation_decision_gate.enabled", problems)
    expect(gate.get("silent_no_spawn_for_explicit_workflow_forbidden") is True, "task-wizard capability must forbid silent no_spawn", problems)
    bridge = workflow.get("runtime", {}).get("wizard_bridge", {})
    expect(bridge.get("delegation_decision_hint") is True, "workflow capability missing wizard_bridge.delegation_decision_hint", problems)
    adaptive = habit.get("scheduling", {}).get("adaptive_concurrency_contract", {})
    expect(
        adaptive.get("explicit_full_ultra_requires_materialization_attempt") is True,
        "habit capability missing explicit full/ultra materialization marker",
        problems,
    )


def check_bridge(problems: list[str]) -> None:
    bridge = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
    slice_contract = ROOT / "wuyong-workflow-runtime" / "selftests" / "sample-slice-contract.json"
    intent = ROOT / "wuyong-workflow-runtime" / "selftests" / "sample-wizard-intent-multideliverable.json"
    wizard_intent = load_json(ROOT / "wuyong-task-wizard" / "selftests" / "sample-explicit-workflow-multideliverable-intent.json")

    expect("wuyong-habit-full" in wizard_intent.get("explicit_skill_calls", []), "wizard fixture missing explicit habit-full call", problems)
    expect("wuyong-workflow-runtime" in wizard_intent.get("explicit_skill_calls", []), "wizard fixture missing explicit workflow call", problems)
    expect(len(wizard_intent.get("expected_deliverables", [])) >= 3, "wizard fixture must be multi-deliverable", problems)

    classify_cmd = [
        sys.executable,
        str(bridge),
        "classify-route",
        "--slice-contract",
        str(slice_contract),
        "--intent",
        str(intent),
        "--format",
        "json",
    ]
    rc, classified = run_json(classify_cmd)
    expect(rc == 0 and classified.get("status") == "workflow_route_classified", f"classify-route failed: {classified}", problems)
    hint = classified.get("delegation_decision_hint", {})
    expect(classified.get("route_recommendation") == "use-workflow", "explicit workflow multi-deliverable must recommend use-workflow", problems)
    expect(hint.get("explicit_delegation_intent") is True, "classify-route missing explicit_delegation_intent=true", problems)
    expect(hint.get("explicit_workflow_intent") is True, "classify-route missing explicit_workflow_intent=true", problems)
    expect(hint.get("requested_habit_profile") == "full", "classify-route must normalize requested habit profile to full", problems)
    expect(hint.get("should_materialize_work_units") is True, "classify-route must require work unit materialization", problems)
    expect(hint.get("silent_no_spawn_allowed") is False, "classify-route must forbid silent no_spawn", problems)
    expect(len(classified.get("suggested_work_units", [])) >= 3, "classify-route must suggest at least three work units", problems)

    recommend_cmd = [
        sys.executable,
        str(bridge),
        "recommend-pattern",
        "--slice-contract",
        str(slice_contract),
        "--intent",
        str(intent),
        "--format",
        "json",
    ]
    rc, recommended = run_json(recommend_cmd)
    expect(rc == 0 and recommended.get("status") == "workflow_pattern_recommended", f"recommend-pattern failed: {recommended}", problems)
    expect(
        recommended.get("pattern") in {"fan-out-and-synthesize", "adversarial-verification"},
        f"unexpected pattern for multi-deliverable workflow: {recommended.get('pattern')}",
        problems,
    )
    expect(len(recommended.get("suggested_work_units", [])) >= 3, "recommend-pattern must suggest at least three work units", problems)
    expect(recommended.get("delegation_decision_hint", {}).get("silent_no_spawn_allowed") is False, "recommend-pattern must forbid silent no_spawn", problems)

    with tempfile.TemporaryDirectory() as tmp:
        runtime_root = Path(tmp) / "aiskill-runtime"
        packet_cmd = [
            sys.executable,
            str(bridge),
            "build-wizard-route-packet",
            "--slice-contract",
            str(slice_contract),
            "--intent",
            str(intent),
            "--implementation-root",
            str(ROOT),
            "--runtime-root",
            str(runtime_root),
            "--output-root",
            str(runtime_root / "routes"),
            "--format",
            "json",
        ]
        rc, packet = run_json(packet_cmd)
    expect(rc == 0 and packet.get("status") == "wizard_workflow_route_packet_ready", f"build-wizard-route-packet failed: {packet}", problems)
    packet_hint = packet.get("delegation_decision_hint", {})
    expect(packet_hint.get("explicit_delegation_intent") is True, "route packet missing explicit_delegation_intent=true", problems)
    expect(packet_hint.get("explicit_workflow_intent") is True, "route packet missing explicit_workflow_intent=true", problems)
    expect(packet_hint.get("silent_no_spawn_allowed") is False, "route packet must forbid silent no_spawn", problems)
    expect(packet.get("no_spawn_requires_downshift_record") is True, "route packet must require no_spawn downshift record", problems)
    expect(len(packet.get("suggested_work_units", [])) >= 3, "route packet must include suggested work units", problems)


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    check_docs(problems)
    check_capability_markers(problems)
    check_bridge(problems)
    return {
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")


def main() -> int:
    fmt = "text"
    if "--format" in sys.argv:
        index = sys.argv.index("--format")
        if index + 1 < len(sys.argv):
            fmt = sys.argv[index + 1]
    result = run_selftest()
    if fmt == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
