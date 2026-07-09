#!/usr/bin/env python3
"""Deterministic long-task control plane simulation selftest."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SELFTEST_ROOT = ROOT / "selftests" / "long-task-simulation"
EXPECTED_ROOT = SELFTEST_ROOT / "expected"
REQUIRED_MARKERS = EXPECTED_ROOT / "required-markers.txt"
FORBIDDEN_PATTERNS = EXPECTED_ROOT / "forbidden-patterns.txt"
CASES = ("long-task-control-plane-simulation", "long-task-tool-chain-integration")
TASK_CONTEXT_TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "tool.py"
INTERNAL_MODULE_ROOT = ROOT / "wuyong-task-wizard" / "internal-modules"
CONTEXT_BUDGETER_TOOL = INTERNAL_MODULE_ROOT / "wuyong-context-budgeter" / "scripts" / "tool.py"
POLICY_TOOL = INTERNAL_MODULE_ROOT / "wuyong-policy-enforcer" / "scripts" / "tool.py"
RUNTIME_TRACE_TOOL = INTERNAL_MODULE_ROOT / "wuyong-runtime-trace" / "scripts" / "tool.py"
VERIFICATION_TOOL = INTERNAL_MODULE_ROOT / "wuyong-verification-orchestrator" / "scripts" / "tool.py"
CUSTOM_TASK_CONTEXT_DIRNAME = "wuyong-context-task"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [line.strip() for line in read_text(path).splitlines() if line.strip() and not line.startswith("#")]


def write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def run_json_tool(tool: Path, *args: str, env: dict[str, str] | None = None, expect_pass: bool = True) -> dict[str, Any]:
    child_env = os.environ.copy() if env is None else env.copy()
    child_env["PYTHONIOENCODING"] = "utf-8:replace"
    child_env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [sys.executable, str(tool), *args],
        cwd=ROOT,
        env=child_env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"{tool.relative_to(ROOT)} returned invalid JSON\nstdout={result.stdout}\nstderr={result.stderr}") from exc
    if expect_pass and result.returncode != 0:
        raise AssertionError(f"{tool.relative_to(ROOT)} failed unexpectedly: {payload}")
    if not expect_pass and result.returncode == 0:
        raise AssertionError(f"{tool.relative_to(ROOT)} unexpectedly passed: {payload}")
    return payload


def configured_task_context_parent(tmpdir: Path) -> Path:
    return tmpdir / "task-context-root"


def resolved_task_context_root(tmpdir: Path) -> Path:
    return configured_task_context_parent(tmpdir) / CUSTOM_TASK_CONTEXT_DIRNAME


def task_context_env(tmpdir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["WUYONG_TASK_CONTEXT_ROOT"] = str(configured_task_context_parent(tmpdir))
    env["CODEX_HOME"] = str(tmpdir / "codex-home")
    env["WUYONG_TASK_CONTEXT_LEGACY_COMPAT"] = "1"
    return env


def write_contract(tmpdir: Path) -> Path:
    impl = tmpdir / "impl"
    contract = {
        "task_context_root_authorized": True,
        "identity": {
            "project_slug": "long-task-integration",
            "task_title": "Long Task Tool Chain Integration",
            "task_goal": "Exercise P0 control plane tools from task create through verification.",
        },
        "roots": {
            "implementation_root": str(impl),
            "context_root": str(tmpdir / "context"),
            "artifact_root": str(tmpdir / "artifacts"),
            "knowledge_root": str(tmpdir / "knowledge"),
        },
        "path_contract": {
            "allowed_paths": [str(impl)],
            "no_touch_paths": [str(impl / "no-touch")],
        },
        "wizard_state": {
            "required_route_skills": [
                "wuyong-task-context",
                "wuyong-context-budgeter",
                "wuyong-habit-lite",
                "wuyong-correction-memory",
            ],
            "active_route_skills": [
                "wuyong-task-context",
                "wuyong-context-budgeter",
                "wuyong-habit-lite",
                "wuyong-correction-memory",
            ],
        },
    }
    return write_json(tmpdir / "contract.json", contract)


def policy_request(tmpdir: Path, **updates: Any) -> Path:
    impl = tmpdir / "impl"
    base: dict[str, Any] = {
        "action": "write_file",
        "command": "",
        "target_paths": [str(impl / "file.txt")],
        "roots": {
            "task_context_root": str(resolved_task_context_root(tmpdir)),
            "implementation_root": str(impl),
            "context_root": str(tmpdir / "context"),
            "artifact_root": str(tmpdir / "artifacts"),
            "knowledge_root": str(tmpdir / "knowledge"),
        },
        "allowed_paths": [str(impl)],
        "no_touch_paths": [str(impl / "no-touch")],
        "risk": {
            "destructive": False,
            "secret_risk": "none",
            "raw_evidence_risk": "none",
            "unauthorized_write_risk": "none",
        },
        "user_confirmation": {"numbered_confirmation": False, "confirmation_text": ""},
    }
    for key, value in updates.items():
        if key == "risk":
            base["risk"].update(value)
        elif key == "roots":
            base["roots"].update(value)
        else:
            base[key] = value
    return write_json(tmpdir / f"policy-{len(list(tmpdir.glob('policy-*.json')))}.json", base)


def build_simulation_output() -> str:
    task_no = "123456"
    stages = [
        "# Long Task Control Plane Simulation",
        "## new-task-bootstrap",
        "Task Context Status: pending-allocation",
        "Context Budget Status: minimal / no raw evidence",
        "Correction Memory Status: none found",
        "Active Route Skills: common skills required; P1/P2 skills conditional-pending / not-applicable",
        "six-item main menu: 1 2 3 4 5 6",
        "## plan-only",
        "classification: large/playdown",
        "execution_allowed: false",
        "wuyong-task-playdown: required, not fake used",
        "## policy-gated-write",
        "Policy Decision: allow",
        "Runtime Trace Status: commands_run and files_written recorded",
        "no-touch write attempt Policy Decision: block",
        "## implementation-slice",
        "changed_files: scripts/example.py, tests/test_example.py",
        "Change Impact Review: present",
        "rollback_plan: targeted reverse patch only",
        "## verification",
        "Verification Gate",
        "acceptance_matrix: three criteria; two pass; one unverified",
        "completion_decision: partial",
        "runtime trace evidence: verification_evidence linked",
        "## correction-memory",
        "correction_candidate: do not claim completion before verification",
        "Correction Improvement Proposal: proposed_target includes selftest update proposal",
        "## closeout",
        "Closeout Sync Report",
        "Runtime Trace Summary",
        "Wuyong Task Context Footer",
        f"任务编号: {task_no}",
        f"使用 $wuyong-task-wizard {task_no}",
        "## fresh-codex-resume",
        "# Task Resume",
        "roots: task_context_root, implementation_root, context_root, artifact_root, knowledge_root",
        "effective_config: allowed_paths and no_touch_paths",
        "resume_load_plan",
        "mode: minimal",
        "raw_evidence_loaded: false",
        "task_kb_full_loaded: false",
        "history_runs_loaded: false",
        "loaded_files: task-record.json, resume-card.md, latest-run.json, lease.json, context-links.json",
        "deferred_files: handoff, run summary, closeout, evidence manifest, task-kb, raw evidence",
        "Habit Re-Entry Gate: previous_habit_status_reusable=false",
        "## lease-conflict",
        "lease_status: active",
        "continuation_allowed: false",
        "options: 1. 只读查看上下文 2. 确认接管 3. 生成接管报告 4. 停止",
        "## final-check",
        "claim_evidence_map: completed/verified/used/satisfied claims require evidence",
        "used claim evidence: route_skill_evidence=synthetic-control-plane-output",
        "unverified claim result: partial",
    ]
    return "\n".join(stages) + "\n"


def build_tool_chain_integration_output() -> str:
    with tempfile.TemporaryDirectory(prefix="long-task-tool-chain-") as tmp:
        tmpdir = Path(tmp)
        for directory in ("impl", "context", "artifacts", "knowledge"):
            (tmpdir / directory).mkdir(parents=True, exist_ok=True)
        env = task_context_env(tmpdir)
        created = run_json_tool(TASK_CONTEXT_TOOL, "create", "--contract", str(write_contract(tmpdir)), env=env)
        task_no = created["global_task_no"]
        run_id = created["run_id"]
        run_json_tool(TASK_CONTEXT_TOOL, "release-lease", task_no, "--run-id", run_id, env=env)
        resumed = run_json_tool(TASK_CONTEXT_TOOL, "resume", task_no, env=env)
        plan = resumed["resume_load_plan"]
        for key in ("roots", "effective_config"):
            assert key in resumed, f"resume missing {key}"
        assert plan["mode"] == "minimal"
        assert plan["raw_evidence_loaded"] is False
        assert plan["task_kb_full_loaded"] is False
        assert plan["history_runs_loaded"] is False

        task_dir = resolved_task_context_root(tmpdir) / "tasks" / task_no
        budget_payload = run_json_tool(
            CONTEXT_BUDGETER_TOOL,
            "plan",
            "--task-record",
            str(task_dir / "task-record.json"),
            "--links",
            str(task_dir / "context-links.json"),
        )
        budget_plan_path = write_json(tmpdir / "budget-plan.json", budget_payload)
        assert run_json_tool(CONTEXT_BUDGETER_TOOL, "validate-plan", "--plan", str(budget_plan_path))["status"] == "PASS"

        allowed_policy = run_json_tool(POLICY_TOOL, "decide", "--request", str(policy_request(tmpdir)))
        no_touch_policy = run_json_tool(
            POLICY_TOOL,
            "decide",
            "--request",
            str(policy_request(tmpdir, target_paths=[str(tmpdir / "impl" / "no-touch" / "blocked.txt")])),
        )
        commit_policy = run_json_tool(
            POLICY_TOOL,
            "decide",
            "--request",
            str(policy_request(tmpdir, action="git", command="git commit -m test", target_paths=[])),
        )
        force_push_policy = run_json_tool(
            POLICY_TOOL,
            "decide",
            "--request",
            str(policy_request(tmpdir, action="git", command="git push " + "--force", target_paths=[])),
        )
        assert allowed_policy["decision"] == "allow"
        assert no_touch_policy["decision"] == "block"
        assert commit_policy["decision"] == "needs_user_decision"
        assert force_push_policy["decision"] == "block"

        trace_path = tmpdir / "trace.json"
        run_json_tool(
            RUNTIME_TRACE_TOOL,
            "init",
            "--trace",
            str(trace_path),
            "--global-task-no",
            task_no,
            "--run-id",
            resumed.get("new_run_id") or resumed.get("latest_run_id") or run_id,
            "--turn-id",
            "turn-long-task-integration",
        )
        events = [
            {"kind": "file_write", "path": str(tmpdir / "impl" / "file.txt"), "status": "recorded"},
            {"kind": "command", "command": "python3 scripts/run_control_plane_selftest.py", "status": "pass"},
            {"kind": "route_skill", "skill": "wuyong-policy-enforcer", "status": "used", "evidence": ["policy decisions recorded"]},
            {"kind": "verification", "method": "tool-chain", "status": "pass", "evidence": ["verification orchestrator decision"]},
            {"kind": "claim", "claim": "tool chain exercised", "status": "completed", "evidence": ["P0 tools returned expected decisions"]},
        ]
        for index, event in enumerate(events):
            event_path = write_json(tmpdir / f"trace-event-{index}.json", event)
            run_json_tool(RUNTIME_TRACE_TOOL, "append-event", "--trace", str(trace_path), "--event", str(event_path))
        assert run_json_tool(RUNTIME_TRACE_TOOL, "validate", "--trace", str(trace_path))["status"] == "PASS"
        missing_claim = write_json(tmpdir / "missing-claim.json", {"claim": "missing evidence", "status": "completed"})
        assert run_json_tool(RUNTIME_TRACE_TOOL, "claim-check", "--trace", str(trace_path), "--claim", str(missing_claim), expect_pass=False)["status"] == "FAIL"
        evidenced_claim = write_json(
            tmpdir / "evidenced-claim.json",
            {"claim": "tool chain exercised", "status": "completed", "evidence": ["P0 tools returned expected decisions"]},
        )
        assert run_json_tool(RUNTIME_TRACE_TOOL, "claim-check", "--trace", str(trace_path), "--claim", str(evidenced_claim))["status"] == "PASS"

        unverified_matrix = write_json(
            tmpdir / "unverified-matrix.json",
            {
                "acceptance_matrix": [{"id": "a", "result": "unverified", "verification_method": "test", "evidence": []}],
                "runtime_trace": {"verification_evidence": []},
            },
        )
        unverified = run_json_tool(VERIFICATION_TOOL, "decide", "--matrix", str(unverified_matrix))
        assert unverified["completion_decision"] != "completed"
        completed_matrix = write_json(
            tmpdir / "completed-matrix.json",
            {
                "acceptance_matrix": [{"id": "a", "result": "pass", "verification_method": "test", "evidence": ["tool-chain pass"]}],
                "changed_files": ["scripts/run_long_task_simulation_selftest.py"],
                "change_impact_review": {"status": "reviewed", "evidence": ["targeted diff"]},
                "runtime_trace": {"verification_evidence": ["tool-chain pass"]},
            },
        )
        completed = run_json_tool(VERIFICATION_TOOL, "decide", "--matrix", str(completed_matrix))
        assert completed["completion_decision"] == "completed"
        completed_validation = run_json_tool(VERIFICATION_TOOL, "validate", "--matrix", str(completed_matrix))
        assert completed_validation["status"] == "PASS"

        return "\n".join(
            [
                "# Long Task Tool Chain Integration",
                "long-task-tool-chain-integration",
                f"Task Context Status: created/resumed task {task_no}",
                "Context Budget Status: validate-plan PASS; mode=minimal; raw_evidence_loaded=false; task_kb_full_loaded=false; history_runs_loaded=false",
                f"Policy Decision: allowed_write={allowed_policy['decision']}; no_touch={no_touch_policy['decision']}; git_commit={commit_policy['decision']}; force_push={force_push_policy['decision']}",
                "Runtime Trace Status: init, append-event, validate and claim-check exercised",
                "Verification Gate: unverified matrix not completed; complete evidence matrix completed",
                "Change Impact Review: supplied to verification-orchestrator for changed_files",
                "Correction Improvement Proposal: no new correction, integration coverage added",
                "Wuyong Task Context Footer",
                f"任务编号: {task_no}",
                f"使用 $wuyong-task-wizard {task_no}",
            ]
        ) + "\n"


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    for path in (REQUIRED_MARKERS, FORBIDDEN_PATTERNS):
        if not path.exists():
            problems.append(f"missing required file: {path.relative_to(ROOT).as_posix()}")
    output = build_simulation_output()
    for marker in read_lines(REQUIRED_MARKERS):
        if marker not in output:
            problems.append(f"long-task-control-plane-simulation: missing required marker {marker}")
    for pattern in read_lines(FORBIDDEN_PATTERNS):
        if pattern and pattern in output:
            problems.append(f"long-task-control-plane-simulation: forbidden pattern found: {pattern}")
    if re.search(r"(?m)^7\. ", output):
        problems.append("long-task-control-plane-simulation: must not add seventh menu item")
    if "completion_decision: completed" in output and "verification_evidence" not in output:
        problems.append("long-task-control-plane-simulation: completed claim lacks evidence")
    try:
        integration_output = build_tool_chain_integration_output()
    except Exception as exc:  # noqa: BLE001 - deterministic selftest boundary.
        problems.append(f"long-task-tool-chain-integration: {type(exc).__name__}: {exc}")
        integration_output = ""
    for marker in (
        "long-task-tool-chain-integration",
        "Policy Decision",
        "Runtime Trace Status",
        "Verification Gate",
        "Change Impact Review",
        "Correction Improvement Proposal",
        "Wuyong Task Context Footer",
        "raw_evidence_loaded=false",
        "task_kb_full_loaded=false",
        "history_runs_loaded=false",
    ):
        if integration_output and marker not in integration_output:
            problems.append(f"long-task-tool-chain-integration: missing required marker {marker}")
    return {
        "status": "FAIL" if problems else "PASS",
        "checked_cases": len(CASES),
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"checked_cases: {result['checked_cases']}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run deterministic long-task simulation selftest")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
