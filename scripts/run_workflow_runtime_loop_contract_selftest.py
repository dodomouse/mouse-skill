#!/usr/bin/env python3
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
COMPILER = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_pattern_compiler.py"
ORCH = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_orchestrator.py"
FOUNDATION_INIT = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-runtime-foundation" / "scripts" / "init_project_runtime.py"
SCHEMA_DIR = ROOT / "wuyong-workflow-runtime" / "templates"


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def run_json(args: list[str]) -> dict[str, Any]:
    proc = subprocess.run(args, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise AssertionError(f"command failed: {' '.join(args)}\nstdout={proc.stdout}\nstderr={proc.stderr}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"command did not return JSON: {' '.join(args)}\nstdout={proc.stdout}") from exc


def run_fail(args: list[str], error_code: str) -> dict[str, Any]:
    proc = subprocess.run(args, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode == 0:
        raise AssertionError(f"command unexpectedly passed: {' '.join(args)}\nstdout={proc.stdout}")
    data = json.loads(proc.stdout)
    assert data["status"] == "FAIL", data
    assert data["error_code"] == error_code, data
    return data


def read_json_if_text(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, FileNotFoundError):
        return None


def base_slice() -> dict[str, Any]:
    return {
        "slice_id": "slice-loop-contract",
        "primary_goal": "Exercise bounded loop contract behavior.",
        "primary_output": "Loop contract artifacts and decisions.",
        "allowed_reads": ["src"],
        "allowed_writes": [],
        "allowed_files": ["src"],
        "no_touch": [".git", "codex_context", "codex_artifact"],
        "max_change_budget": "docs-only",
        "verification_command": "python3 -m pytest tests",
        "done_when": "verification evidence proves the bounded loop target is satisfied",
        "stop_when": "stop evidence links prove the stop condition",
        "evidence_required": ["artifact_links", "exit_codes", "state_delta", "verification_result"],
        "status": "pending",
    }


def plan_workflow(tmp: Path, contract_path: Path) -> Path:
    impl = tmp / "project"
    context_root = impl / "codex_context"
    artifact_root = impl / "codex_artifact"
    runtime_root = artifact_root / "aiskill-runtime"
    impl.mkdir()
    run_json(
        [
            sys.executable,
            str(FOUNDATION_INIT),
            "--implementation-root",
            str(impl),
            "--context-root",
            str(context_root),
            "--artifact-root",
            str(artifact_root),
            "--format",
            "json",
        ]
    )
    planned = run_json(
        [
            sys.executable,
            str(ORCH),
            "plan",
            "--contract",
            str(contract_path),
            "--implementation-root",
            str(impl),
            "--runtime-root",
            str(runtime_root),
            "--format",
            "json",
        ]
    )
    return Path(planned.get("workflow_state_path") or planned["workflow_state"])


def result_payload(iteration_id: str, work_unit_id: str, *, stop: bool = False, evidence: str = "artifact://evidence/one") -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "runtime_agent_id": f"agent-{iteration_id}-{work_unit_id}",
        "spawn_call_id": "",
        "iteration_id": iteration_id,
        "work_unit_id": work_unit_id,
        "scope": "src",
        "status": "stop_condition_met" if stop else "done",
        "one_line_result": "bounded loop result",
        "findings": [
            {
                "finding_id": f"finding-{work_unit_id}",
                "title": "Loop evidence",
                "summary": "Worker produced artifact-linked evidence.",
                "scope": "src",
                "severity": "low",
                "confidence": "medium",
                "claim_type": "behavior",
                "evidence_links": [evidence],
                "source_refs": [],
                "affected_paths": ["src"],
                "requires_verifier": False,
                "dedupe_key": "",
                "status": "proposed",
            }
        ],
        "evidence_links": [evidence],
        "source_refs": [],
        "state_delta": [{"summary": evidence}],
        "stop_signal": stop,
        "confidence": "medium",
        "next_iteration_recommendation": "stop" if stop else "continue",
        "verified_completion": False,
    }


def prepare_state(tmp: Path, *, max_iterations: int = 3, loop_mode: str = "host-mediated") -> Path:
    slice_path = tmp / "slice.json"
    slice_payload = base_slice()
    slice_payload["loop_mode"] = loop_mode
    write_json(slice_path, slice_payload)
    contract_path = tmp / "contract.json"
    run_json(
        [
            sys.executable,
            str(COMPILER),
            "compile-from-slice",
            "--slice-contract",
            str(slice_path),
            "--pattern",
            "loop-until-done-skeleton",
            "--workflow-id",
            f"wf-{loop_mode}",
            "--output",
            str(contract_path),
            "--max-iterations",
            str(max_iterations),
            "--format",
            "json",
        ]
    )
    return plan_workflow(tmp, contract_path)


def load_state_path(state_path: Path) -> dict[str, Any]:
    return json.loads(state_path.read_text(encoding="utf-8"))


def load_loop_state_from_workflow(state_path: Path) -> tuple[dict[str, Any], Path, dict[str, Any]]:
    state = load_state_path(state_path)
    loop_state_path = Path(state["loop_state_path"])
    loop_state = json.loads(loop_state_path.read_text(encoding="utf-8"))
    return state, loop_state_path, loop_state


def set_wait_policy(state_path: Path, wait_policy: dict[str, Any]) -> Path:
    _, loop_state_path, loop_state = load_loop_state_from_workflow(state_path)
    loop_state["loop_policy"]["wait_policy"] = wait_policy
    write_json(loop_state_path, loop_state)
    return loop_state_path


def set_executable_work_units(state_path: Path, executable_work_units: list[dict[str, Any]]) -> None:
    state = load_state_path(state_path)
    state["executable_work_units"] = executable_work_units
    write_json(state_path, state)


def write_event(path: Path, event_id: str, event_type: str, *, summary: str = "event summary", artifact_links: list[Any] | None = None) -> None:
    write_json(
        path,
        {
            "schema_version": "1.0",
            "event_id": event_id,
            "event_type": event_type,
            "source": "selftest",
            "summary": summary,
            "artifact_links": [] if artifact_links is None else artifact_links,
            "created_at": "2026-07-06T00:00:00Z",
        },
    )


def main() -> int:
    for schema in ("loop-policy.schema.json", "loop-iteration-contract.schema.json", "loop-iteration-result.schema.json", "loop-event.schema.json"):
        schema_path = SCHEMA_DIR / schema
        assert schema_path.exists(), schema_path
        data = read_json_if_text(schema_path)
        if data is not None:
            assert data["$schema"].startswith("https://json-schema.org/"), data
            assert data["type"] == "object", data

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        initialized = run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        loop_state = json.loads(Path(initialized["loop_state_path"]).read_text(encoding="utf-8"))
        assert loop_state["execution_claim"] == "not_executed", loop_state
        assert loop_state["raw_evidence_policy"] == "artifact-root-only", loop_state
        assert loop_state["loop_policy"]["delegation_policy"]["host_mediated_only"] is True, loop_state
        assert loop_state["current_iteration"] == 0, loop_state
        assert loop_state["max_iterations"] == 3, loop_state

        planned = run_json([sys.executable, str(ORCH), "plan-next-iteration", "--workflow-state", str(state_path), "--format", "json"])
        assert Path(planned["iteration_plan_path"]).exists(), planned
        assert Path(planned["loop_iteration_contract_path"]).exists(), planned
        md_text = Path(planned["iteration_plan_md_path"]).read_text(encoding="utf-8")
        assert "raw results" in md_text and "shell output" in md_text, md_text
        assert "# Loop Iteration Worker Prompt" not in md_text, md_text
        assert "SECRET_RAW_PAYLOAD" not in md_text, md_text
        contract = json.loads(Path(planned["loop_iteration_contract_path"]).read_text(encoding="utf-8"))
        assert contract["automatic_execution"] is False, contract
        assert contract["host_mediated_only"] is True, contract
        assert contract["raw_evidence_policy"] == "artifact-root-only", contract

        delegation = run_json(
            [
                sys.executable,
                str(ORCH),
                "export-loop-delegation",
                "--workflow-state",
                str(state_path),
                "--iteration-id",
                "iter-001",
                "--format",
                "json",
            ]
        )
        delegation_md = Path(delegation["loop_delegation_packet_md_path"]).read_text(encoding="utf-8")
        assert "prompt bodies" in delegation_md and "raw evidence" in delegation_md, delegation_md
        assert "# Loop Iteration Worker Prompt" not in delegation_md, delegation_md
        assert "SECRET_RAW_PAYLOAD" not in delegation_md, delegation_md

        bad = tmp / "bad-iteration.json"
        write_json(bad, result_payload("iter-999", "wu-loop-policy"))
        run_fail([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--result", str(bad), "--format", "json"], "iteration_id_mismatch")
        write_json(bad, result_payload("iter-001", "unknown"))
        run_fail([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--result", str(bad), "--format", "json"], "unknown_iteration_work_unit")
        no_evidence = result_payload("iter-001", "wu-loop-policy")
        no_evidence["evidence_links"] = []
        no_evidence["findings"][0]["evidence_links"] = []
        no_evidence["state_delta"] = []
        write_json(bad, no_evidence)
        run_fail([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--result", str(bad), "--format", "json"], "empty_evidence")
        out_of_scope = result_payload("iter-001", "wu-loop-policy")
        out_of_scope["scope"] = "secrets"
        write_json(bad, out_of_scope)
        run_fail([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--result", str(bad), "--format", "json"], "scope_out_of_bounds")

        good = tmp / "good.json"
        write_json(good, result_payload("iter-001", "wu-loop-policy", evidence="artifact://evidence/new"))
        ingested = run_json([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--result", str(good), "--format", "json"])
        assert ingested["verified_completion"] is False, ingested
        evaluated = run_json([sys.executable, str(ORCH), "evaluate-loop-iteration", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--format", "json"])
        assert evaluated["decision"] == "continue", evaluated

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        run_json([sys.executable, str(ORCH), "plan-next-iteration", "--workflow-state", str(state_path), "--format", "json"])
        stop_result = tmp / "stop.json"
        write_json(stop_result, result_payload("iter-001", "wu-loop-policy", stop=True))
        run_json([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--result", str(stop_result), "--format", "json"])
        evaluated = run_json([sys.executable, str(ORCH), "evaluate-loop-iteration", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--format", "json"])
        assert evaluated["decision"] == "stop", evaluated

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        run_json([sys.executable, str(ORCH), "plan-next-iteration", "--workflow-state", str(state_path), "--format", "json"])
        plain_stop = result_payload("iter-001", "wu-loop-policy", stop=True)
        plain_stop["evidence_links"] = []
        plain_stop["findings"][0]["evidence_links"] = []
        plain_stop["source_refs"] = []
        plain_stop["findings"][0]["source_refs"] = []
        plain_stop["state_delta"] = [{"summary": "plain worker summary without artifact or source"}]
        stop_path = tmp / "plain-stop.json"
        write_json(stop_path, plain_stop)
        run_json([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--result", str(stop_path), "--format", "json"])
        evaluated = run_json([sys.executable, str(ORCH), "evaluate-loop-iteration", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--format", "json"])
        assert evaluated["decision"] == "blocked", evaluated

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        run_json([sys.executable, str(ORCH), "plan-next-iteration", "--workflow-state", str(state_path), "--format", "json"])
        structured_stop = result_payload("iter-001", "wu-loop-policy", stop=True)
        structured_stop["evidence_links"] = []
        structured_stop["findings"][0]["evidence_links"] = []
        structured_stop["source_refs"] = []
        structured_stop["findings"][0]["source_refs"] = []
        structured_stop["state_delta"] = [{"artifact": "artifact://state/stop-condition.json"}]
        stop_path = tmp / "structured-stop.json"
        write_json(stop_path, structured_stop)
        run_json([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--result", str(stop_path), "--format", "json"])
        evaluated = run_json([sys.executable, str(ORCH), "evaluate-loop-iteration", "--workflow-state", str(state_path), "--iteration-id", "iter-001", "--format", "json"])
        assert evaluated["decision"] == "stop", evaluated
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        initialized = run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        loop_state_path = Path(initialized["loop_state_path"])
        loop_state = json.loads(loop_state_path.read_text(encoding="utf-8"))
        loop_state["loop_policy"]["no_progress_policy"]["window"] = 1
        write_json(loop_state_path, loop_state)
        for idx in (1, 2):
            run_json([sys.executable, str(ORCH), "plan-next-iteration", "--workflow-state", str(state_path), "--format", "json"])
            iteration_id = f"iter-{idx:03d}"
            duplicate = tmp / f"dup-{idx}.json"
            write_json(duplicate, result_payload(iteration_id, "wu-loop-policy", evidence="artifact://same"))
            run_json([sys.executable, str(ORCH), "ingest-loop-result", "--workflow-state", str(state_path), "--iteration-id", iteration_id, "--result", str(duplicate), "--format", "json"])
            evaluated = run_json([sys.executable, str(ORCH), "evaluate-loop-iteration", "--workflow-state", str(state_path), "--iteration-id", iteration_id, "--format", "json"])
        assert evaluated["decision"] == "blocked", evaluated
        assert "no new evidence" in evaluated["decision_reason"], evaluated

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        initialized = run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        loop_state_path = Path(initialized["loop_state_path"])
        loop_state = json.loads(loop_state_path.read_text(encoding="utf-8"))
        loop_state["loop_policy"]["wait_policy"] = {
            "mode": "unsupported",
            "interval_seconds": 60,
            "max_wait_seconds": 600,
            "watch_targets": [],
            "wake_when": [],
            "monitor_artifact": "",
            "event_cursor": "",
        }
        write_json(loop_state_path, loop_state)
        wait = run_json([sys.executable, str(ORCH), "plan-loop-wait", "--workflow-state", str(state_path), "--format", "json"])
        assert wait["status"] == "loop_wait_blocked", wait
        assert wait["error_code"] == "unsupported_wait_mode", wait
        assert wait["next_action"] == "operator-review", wait

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        set_wait_policy(state_path, {"mode": "fixed_interval", "interval_seconds": "abc", "max_wait_seconds": 600})
        wait = run_json([sys.executable, str(ORCH), "plan-loop-wait", "--workflow-state", str(state_path), "--format", "json"])
        assert wait["status"] == "loop_wait_blocked", wait
        assert wait["error_code"] == "invalid_wait_interval_seconds", wait

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        set_wait_policy(state_path, {"mode": "fixed_interval", "interval_seconds": 60, "max_wait_seconds": "abc"})
        wait = run_json([sys.executable, str(ORCH), "plan-loop-wait", "--workflow-state", str(state_path), "--format", "json"])
        assert wait["status"] == "loop_wait_blocked", wait
        assert wait["error_code"] == "invalid_max_wait_seconds", wait
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        initialized = run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        loop_state_path = Path(initialized["loop_state_path"])
        loop_state = json.loads(loop_state_path.read_text(encoding="utf-8"))
        loop_state["loop_policy"]["wait_policy"] = {
            "mode": "event_or_poll",
            "interval_seconds": 60,
            "max_wait_seconds": 600,
            "watch_targets": ["ci"],
            "wake_when": ["ci_passed", "ci_failed"],
            "monitor_artifact": "",
            "event_cursor": "",
        }
        write_json(loop_state_path, loop_state)
        run_json([sys.executable, str(ORCH), "plan-next-iteration", "--workflow-state", str(state_path), "--format", "json"])
        wait = run_json([sys.executable, str(ORCH), "plan-loop-wait", "--workflow-state", str(state_path), "--format", "json"])
        assert wait["status"] == "loop_wait_planned", wait
        assert wait["effective_interval_seconds"] == 60, wait
        assert Path(wait["loop_wait_plan_path"]).exists(), wait
        wait_md = Path(wait["loop_wait_plan_md_path"]).read_text(encoding="utf-8")
        assert "effective_interval_seconds" in wait_md, wait_md
        assert "SECRET_RAW_PAYLOAD" not in wait_md, wait_md
        event_path = tmp / "event.json"
        write_json(event_path, {"event_id": "event-1", "event_type": "ci_passed", "source": "selftest", "summary": "CI passed", "artifact_links": ["artifact://ci"], "created_at": "2026-07-06T00:00:00Z"})
        event = run_json([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(event_path), "--format", "json"])
        assert event["workflow_done"] is False, event
        loop_state = json.loads(loop_state_path.read_text(encoding="utf-8"))
        assert loop_state["wait_state"]["event_cursor"] == "event-1", loop_state

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        set_wait_policy(state_path, {"mode": "fixed_interval", "interval_seconds": 900, "max_wait_seconds": 300})
        wait = run_json([sys.executable, str(ORCH), "plan-loop-wait", "--workflow-state", str(state_path), "--format", "json"])
        assert wait["effective_interval_seconds"] == 300, wait
        _, _, loop_state = load_loop_state_from_workflow(state_path)
        assert loop_state["wait_state"]["effective_interval_seconds"] == 300, loop_state

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        initialized = run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        loop_state_path = Path(initialized["loop_state_path"])
        event_path = tmp / "event.json"
        write_event(event_path, "event-dup", "manual_signal", artifact_links=[])
        first = run_json([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(event_path), "--format", "json"])
        assert first["status"] == "loop_event_ingested", first
        before = json.loads(loop_state_path.read_text(encoding="utf-8"))["wait_state"]["last_observed_event_count"]
        duplicate = run_json([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(event_path), "--format", "json"])
        assert duplicate["status"] == "loop_event_duplicate", duplicate
        after_state = json.loads(loop_state_path.read_text(encoding="utf-8"))
        assert after_state["wait_state"]["last_observed_event_count"] == before, after_state
        conflict_path = tmp / "event-conflict.json"
        write_event(conflict_path, "event-dup", "manual_signal", summary="different", artifact_links=[])
        run_fail([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(conflict_path), "--format", "json"], "loop_event_id_conflict")

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp)
        run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        missing_evidence = tmp / "ci-no-evidence.json"
        write_event(missing_evidence, "ci-no-evidence", "ci_passed", artifact_links=[])
        run_fail([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(missing_evidence), "--format", "json"], "invalid_loop_event")
        timeout_event = tmp / "timeout.json"
        write_event(timeout_event, "timeout-1", "timeout", artifact_links=[])
        timeout = run_json([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(timeout_event), "--format", "json"])
        assert timeout["status"] == "loop_event_ingested", timeout
        raw_payload_like = tmp / "ci-raw-payload-like.json"
        write_event(raw_payload_like, "ci-raw-payload", "ci_failed", artifact_links=["artifact://ci\nraw-output"])
        run_fail([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(raw_payload_like), "--format", "json"], "invalid_loop_event")
        too_long = tmp / "ci-too-long.json"
        write_event(too_long, "ci-too-long", "ci_failed", artifact_links=["a" * 2049])
        run_fail([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(too_long), "--format", "json"], "invalid_loop_event")
        non_string = tmp / "ci-non-string.json"
        write_event(non_string, "ci-non-string", "ci_failed", artifact_links=[{"raw": "payload"}])
        run_fail([sys.executable, str(ORCH), "ingest-loop-event", "--workflow-state", str(state_path), "--event", str(non_string), "--format", "json"], "invalid_loop_event")
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        state_path = prepare_state(tmp, loop_mode="managed-auto-readonly")
        initialized = run_json([sys.executable, str(ORCH), "initialize-loop", "--workflow-state", str(state_path), "--format", "json"])
        loop_state = json.loads(Path(initialized["loop_state_path"]).read_text(encoding="utf-8"))
        assert loop_state["loop_mode"] == "managed-auto-readonly", loop_state
        set_executable_work_units(
            state_path,
            [
                {"id": "exec-default-get", "work_unit_id": "exec-default-get", "action": "call_api", "target": "https://example.test/health", "params": {}},
                {"id": "exec-explicit-get", "work_unit_id": "exec-explicit-get", "action": "call_api", "target": "https://example.test/status", "params": {"method": "GET"}},
                {"id": "exec-head", "work_unit_id": "exec-head", "action": "call_api", "target": "https://example.test/head", "params": {"method": "HEAD"}},
                {"id": "exec-post", "work_unit_id": "exec-post", "action": "call_api", "target": "https://example.test/post", "params": {"method": "POST"}},
                {"id": "exec-get-body", "work_unit_id": "exec-get-body", "action": "call_api", "target": "https://example.test/body", "params": {"method": "GET", "body": {"unsafe": True}}},
                {"id": "exec-file-analysis", "work_unit_id": "exec-file-analysis", "action": "file_analysis", "target": "src", "params": {}},
            ],
        )
        planned = run_json([sys.executable, str(ORCH), "plan-next-iteration", "--workflow-state", str(state_path), "--format", "json"])
        contract = json.loads(Path(planned["loop_iteration_contract_path"]).read_text(encoding="utf-8"))
        assert contract["automatic_execution"] is False, contract
        assert contract["execution_claim"] == "not_executed", contract
        assert contract["managed_auto_readonly_status"] == "contract_only", contract
        assert contract["auto_runtime_execution_allowed"] is False, contract
        executable_ids = {unit["id"] for unit in contract["executable_work_units"]}
        assert executable_ids == {"exec-default-get", "exec-explicit-get", "exec-head"}, contract
        assert contract["readonly_executable_work_unit_count"] == 3, contract
    print("PASS: workflow runtime loop contract selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
