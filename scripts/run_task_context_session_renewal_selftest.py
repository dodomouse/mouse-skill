#!/usr/bin/env python3
"""Deterministic selftests for task-context session renewal handoff."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "tool.py"
CUSTOM_TASK_CONTEXT_DIRNAME = "wuyong-context-task"


def configured_task_context_parent(tmpdir: Path) -> Path:
    return tmpdir / "task-context-root"


def resolved_task_context_root(tmpdir: Path) -> Path:
    return configured_task_context_parent(tmpdir) / CUSTOM_TASK_CONTEXT_DIRNAME


def run_tool(tmpdir: Path, *args: str, check: bool = True) -> dict[str, Any]:
    env = os.environ.copy()
    for name in (
        "TASK_CONTEXT_ROOT",
        "IMPLEMENTATION_ROOT",
        "CONTEXT_ROOT",
        "ARTIFACT_ROOT",
        "KNOWLEDGE_ROOT",
        "YONGCODEX_SUPERVISED",
        "WUYONG_TASK_CONTEXT_LEGACY_COMPAT",
    ):
        env.pop(name, None)
    env["WUYONG_TASK_CONTEXT_ROOT"] = str(configured_task_context_parent(tmpdir))
    env["CODEX_HOME"] = str(tmpdir / "codex-home")
    result = subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise AssertionError(f"tool failed: {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    if not check:
        return {"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"tool returned invalid JSON for {' '.join(args)}: {result.stdout}") from exc


def write_contract(tmpdir: Path) -> Path:
    path = tmpdir / "contract.json"
    data: dict[str, Any] = {
        "task_context_root_authorized": True,
        "identity": {
            "project_slug": "synthetic",
            "task_title": "Synthetic Session Renewal",
            "task_goal": "Validate session renewal checkpoint handoff.",
        },
        "safety_boundary": {
            "raw_evidence_policy": "artifact-root-only",
            "write_policy": "authorized-roots-only",
        },
        "roots": {
            "implementation_root": str(tmpdir / "impl"),
            "context_root": str(tmpdir / "context"),
            "artifact_root": str(tmpdir / "artifacts"),
            "knowledge_root": str(tmpdir / "knowledge"),
        },
        "path_contract": {
            "allowed_paths": [str(tmpdir / "impl")],
            "no_touch_paths": [str(tmpdir / "impl" / "no-touch")],
        },
        "wizard_state": {
            "active_route_id": "small-task",
            "habit_mode": "wuyong-habit-lite",
            "active_route_skills": [
                "wuyong-task-context",
                "wuyong-context-budgeter",
                "wuyong-habit-lite",
            ],
        },
        "acceptance": {
            "criteria": ["handoff is checkpoint", "resume uses minimal+handoff"],
        },
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def assert_true(problems: list[str], condition: Any, message: str) -> None:
    if not condition:
        problems.append(message)


def assert_no_complex_resume_prompt(problems: list[str], text: str, location: str) -> None:
    assert_true(problems, "## Minimal Resume Command" in text, f"{location} must contain Minimal Resume Command section")
    assert_true(
        problems,
        "## New Session Resume Prompt" not in text,
        f"{location} must not contain complex New Session Resume Prompt section",
    )
    for complex_marker in (
        "这是 session renewal 恢复",
        "先执行 Resume Execution Gate",
        "只加载 task-record",
        "先输出 Task Context Status",
        "如发现 active lease",
    ):
        assert_true(problems, complex_marker not in text, f"{location} must not contain complex prompt marker: {complex_marker}")


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="session-renewal-task-context-") as raw_tmp:
        tmpdir = Path(raw_tmp)
        created = run_tool(tmpdir, "create", "--contract", str(write_contract(tmpdir)))
        task_no = str(created["global_task_no"])
        run_id = str(created["run_id"])
        assert_true(problems, bool(re.fullmatch(r"\d{6}", task_no)), "create must allocate 6-digit task_no")

        handoff = run_tool(
            tmpdir,
            "session-renewal",
            task_no,
            "--run-id",
            run_id,
            "--reason",
            "context-compressed-twice",
            "--context-epoch",
            "epoch-2",
            "--observed-count",
            "2",
            "--wizard-count",
            "2",
        )
        assert_true(problems, handoff["status"] == "handoff-written", "session-renewal command must write handoff")
        assert_true(problems, handoff["handoff_is_completion"] is False, "handoff must not be completion")
        assert_true(problems, handoff["lease_transition"] == "paused-for-session-renewal", "lease must pause by default")
        assert_true(
            problems,
            handoff["new_session_resume_command"] == f"使用 $wuyong-task-wizard {task_no}",
            "session renewal response must expose the minimal task_no resume command",
        )
        if "new_session_required_prompt" in handoff:
            prompt = str(handoff["new_session_required_prompt"])
            assert_true(
                problems,
                f"使用 $wuyong-task-wizard {task_no}" in prompt,
                "legacy short prompt must include task_no resume command while compatibility field exists",
            )
            assert_true(
                problems,
                "这是 session renewal 恢复" not in prompt and "先执行 Resume Execution Gate" not in prompt,
                "legacy compatibility prompt must not become a complex resume prompt",
            )
            assert_true(
                problems,
                len([line for line in prompt.splitlines() if line.strip()]) <= 6,
                "legacy compatibility prompt must stay short",
            )
        load_plan = handoff["resume_load_plan"]
        assert_true(problems, load_plan["mode"] == "minimal+handoff", "handoff must switch resume_load_plan to minimal+handoff")
        assert_true(problems, "session-renewal-handoff.md" in load_plan["loaded_files"], "load plan must include handoff summary")
        for blocked_field in ("raw_evidence_loaded", "task_kb_full_loaded", "history_runs_loaded", "all_skill_docs_loaded"):
            assert_true(problems, load_plan[blocked_field] is False, f"minimal+handoff must not load {blocked_field}")

        handoff_path = Path(handoff["handoff_path"])
        run_handoff_path = Path(handoff["run_handoff_path"])
        assert_true(problems, handoff_path.exists(), "task handoff path must exist")
        assert_true(problems, run_handoff_path.exists(), "run handoff path must exist")
        handoff_text = handoff_path.read_text(encoding="utf-8")
        assert_true(problems, "# Session Renewal Handoff" in handoff_text, "handoff must have expected title")
        assert_true(problems, f"使用 $wuyong-task-wizard {task_no}" in handoff_text, "handoff must include resume command")
        assert_no_complex_resume_prompt(problems, handoff_text, "task handoff")
        assert_no_complex_resume_prompt(problems, run_handoff_path.read_text(encoding="utf-8"), "run handoff")
        assert_true(problems, "不是 completed / PASS / verified" in handoff_text, "handoff must disclaim completion evidence")
        for forbidden in ("BEGIN RAW LOG", "BEGIN RAW JSON", "password:", "private key", "cookie:", "token:"):
            assert_true(problems, forbidden not in handoff_text.lower(), f"handoff contains forbidden raw/secret marker: {forbidden}")

        record_path = resolved_task_context_root(tmpdir) / "tasks" / task_no / "task-record.json"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        session_renewal = record["session_renewal"]
        assert_true(problems, session_renewal["status"] == "handoff-written", "task record must store session renewal status")
        assert_true(problems, session_renewal["previous_run_id"] == run_id, "task record must store previous run")
        assert_true(
            problems,
            session_renewal["new_session_resume_command"] == f"使用 $wuyong-task-wizard {task_no}",
            "task record must store resume command",
        )

        resume = run_tool(tmpdir, "resume", task_no)
        resume_plan = resume["resume_load_plan"]
        assert_true(problems, resume_plan["mode"] == "minimal+handoff", "resume must keep minimal+handoff after handoff")
        renewal_resume = resume["session_renewal_resume_status"]
        assert_true(
            problems,
            renewal_resume["section_title"] == "Session Renewal Resume Status",
            "resume must return Session Renewal Resume Status structure",
        )
        assert_true(problems, renewal_resume["requires_extra_parameters"] is False, "resume must not require extra parameters")
        assert_true(problems, renewal_resume["resume_load_mode"] == "minimal+handoff", "resume status must expose minimal+handoff")
        assert_true(
            problems,
            "session-renewal-handoff.md" in renewal_resume["minimal_handoff_load_plan"]["loaded_files"],
            "resume status load plan must include session renewal handoff",
        )
        for action in ("shell", "git", "browser", "tmux", "write", "test", "typecheck", "build", "commit", "push"):
            assert_true(problems, action in renewal_resume["blocked_actions"], f"resume must block {action}")
        assert_true(problems, resume["continuation_allowed"] is False, "paused renewal lease must block direct continuation")
        assert_true(problems, resume["recommended_mode"] == "needs-user-decision", "paused renewal lease requires decision")
        assert_true(problems, resume["lease_status"] == "paused-for-session-renewal", "resume must expose paused lease")
        assert_true(problems, resume["loaded_context"]["handoff"] is True, "resume loaded_context must mark handoff loaded")

        invalid = run_tool(tmpdir, "session-renewal", "abc123", check=False)
        assert_true(problems, invalid["returncode"] != 0, "invalid task_no must not create stable handoff")

    if problems:
        print("FAIL task-context-session-renewal-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS task-context-session-renewal-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
