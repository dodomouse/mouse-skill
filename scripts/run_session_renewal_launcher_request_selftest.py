#!/usr/bin/env python3
"""Selftest for session renewal external launcher request metadata."""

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


def run_tool(
    tmpdir: Path,
    *args: str,
    check: bool = True,
    env_overrides: dict[str, str | None] | None = None,
) -> dict[str, Any]:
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
    for name, value in (env_overrides or {}).items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = str(value)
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
    if not check:
        return {"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    if result.returncode != 0:
        raise AssertionError(f"tool failed: {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"tool returned invalid JSON for {' '.join(args)}: {result.stdout}") from exc


def write_contract(tmpdir: Path) -> Path:
    path = tmpdir / "contract.json"
    impl = tmpdir / "impl"
    data: dict[str, Any] = {
        "task_context_root_authorized": True,
        "identity": {
            "project_slug": "synthetic",
            "task_title": "Synthetic Session Renewal Launch Request",
            "task_goal": "Validate session renewal launch request metadata.",
        },
        "safety_boundary": {
            "raw_evidence_policy": "artifact-root-only",
            "write_policy": "authorized-roots-only",
        },
        "roots": {
            "implementation_root": str(impl),
            "context_root": str(impl / "codex_context"),
            "artifact_root": str(impl / "codex_artifact"),
            "knowledge_root": str(tmpdir / "knowledge"),
        },
        "path_contract": {
            "allowed_paths": [str(impl)],
            "no_touch_paths": [str(impl / "no-touch")],
        },
        "wizard_state": {
            "active_route_id": "large-playdown.plan-only",
            "habit_mode": "wuyong-habit-full",
            "active_route_skills": [
                "wuyong-task-context",
                "wuyong-context-budgeter",
                "wuyong-habit-full",
            ],
        },
        "acceptance": {
            "criteria": ["handoff writes launch request", "resume uses minimal+handoff"],
        },
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def assert_true(problems: list[str], condition: Any, message: str) -> None:
    if not condition:
        problems.append(message)


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="session-renewal-launch-request-") as raw_tmp:
        tmpdir = Path(raw_tmp)
        contract = write_contract(tmpdir)
        supervised_env = {"YONGCODEX_SUPERVISED": "1"}
        blocked_create = run_tool(
            tmpdir,
            "create",
            "--contract",
            str(contract),
            check=False,
            env_overrides=supervised_env,
        )
        assert_true(problems, blocked_create["returncode"] != 0, "supervised create must be blocked without explicit legacy flag")
        blocked_create_body = json.loads(str(blocked_create["stdout"]))
        blocked_create_error = blocked_create_body.get("error", {}) if isinstance(blocked_create_body, dict) else {}
        assert_true(problems, blocked_create_error.get("code") == "supervised-legacy-disabled", "supervised create must return stable error code")

        created = run_tool(
            tmpdir,
            "--allow-legacy-task-context",
            "create",
            "--contract",
            str(contract),
            env_overrides=supervised_env,
        )
        task_no = str(created["global_task_no"])
        run_id = str(created["run_id"])
        assert_true(problems, bool(re.fullmatch(r"\d{6}", task_no)), "create must allocate 6-digit task_no")
        task_root = resolved_task_context_root(tmpdir) / "tasks" / task_no
        runs_before_resume_block = sorted((task_root / "runs").glob("*"))
        events_before_preflight = (task_root / "events.ndjson").read_text(encoding="utf-8") if (task_root / "events.ndjson").exists() else ""

        blocked_resume = run_tool(
            tmpdir,
            "resume",
            task_no,
            check=False,
            env_overrides=supervised_env,
        )
        assert_true(problems, blocked_resume["returncode"] != 0, "supervised resume must be blocked without explicit legacy flag")
        blocked_resume_body = json.loads(str(blocked_resume["stdout"]))
        blocked_resume_error = blocked_resume_body.get("error", {}) if isinstance(blocked_resume_body, dict) else {}
        assert_true(problems, blocked_resume_error.get("code") == "supervised-legacy-disabled", "supervised resume must return stable error code")
        assert_true(problems, blocked_resume_body.get("blocked_command") == "resume", "supervised resume block must name command")
        assert_true(problems, blocked_resume_body.get("authority") == "yongcodex", "supervised resume block must identify yongcodex authority")
        runs_after_resume_block = sorted((task_root / "runs").glob("*"))
        assert_true(problems, runs_after_resume_block == runs_before_resume_block, "blocked supervised resume must not create a new run")

        blocked_preflight = run_tool(
            tmpdir,
            "preflight",
            task_no,
            "--action",
            "restart autotest",
            check=False,
            env_overrides=supervised_env,
        )
        assert_true(problems, blocked_preflight["returncode"] != 0, "supervised preflight must be blocked without explicit legacy flag")
        blocked_preflight_body = json.loads(str(blocked_preflight["stdout"]))
        blocked_preflight_error = blocked_preflight_body.get("error", {}) if isinstance(blocked_preflight_body, dict) else {}
        assert_true(problems, blocked_preflight_error.get("code") == "supervised-legacy-disabled", "supervised preflight must return stable error code")
        events_after_preflight = (task_root / "events.ndjson").read_text(encoding="utf-8") if (task_root / "events.ndjson").exists() else ""
        assert_true(problems, events_after_preflight == events_before_preflight, "blocked supervised preflight must not append events")

        blocked_handoff = run_tool(
            tmpdir,
            "session-renewal",
            task_no,
            "--run-id",
            run_id,
            check=False,
            env_overrides=supervised_env,
        )
        assert_true(problems, blocked_handoff["returncode"] != 0, "supervised session-renewal must be blocked without explicit legacy flag")
        blocked_handoff_body = json.loads(str(blocked_handoff["stdout"]))
        blocked_handoff_error = blocked_handoff_body.get("error", {}) if isinstance(blocked_handoff_body, dict) else {}
        assert_true(problems, blocked_handoff_error.get("code") == "supervised-legacy-disabled", "supervised session-renewal must return stable error code")

        handoff = run_tool(
            tmpdir,
            "--allow-legacy-task-context",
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
            env_overrides=supervised_env,
        )
        assert_true(problems, Path(handoff["handoff_path"]).exists(), "handoff must be written")
        request_path = Path(handoff.get("session_launch_request_path", ""))
        assert_true(problems, request_path.exists(), "session-launch-request.json must be written")

        request = json.loads(request_path.read_text(encoding="utf-8"))
        expected_prompt = f"使用 $wuyong-task-wizard {task_no}"
        assert_true(problems, request["kind"] == "codex-session-renewal-launch-request", "launch request kind must be stable")
        assert_true(problems, request["task_no"] == task_no, "launch request must include task_no")
        assert_true(problems, request["previous_run_id"] == run_id, "launch request must include previous run id")
        assert_true(problems, request["resume_command"] == expected_prompt, "resume command must be minimal task_no resume command")
        assert_true(problems, request["prompt"] == expected_prompt, "prompt must be minimal task_no resume command")
        assert_true(problems, request["resume_load_mode_expected"] == "minimal+handoff", "expected resume mode must be minimal+handoff")
        assert_true(problems, request["safe_to_launch"] is True, "launch request must be marked safe_to_launch when cwd exists")
        assert_true(problems, request["launch_mode"] == "external-launcher-only", "launch request must be external-launcher-only")
        assert_true(problems, request["preferred_launcher"] == "yongcodex", "preferred launcher must be yongcodex")
        assert_true(problems, request["handoff_is_completion"] is False, "handoff must not be completion")
        assert_true(problems, request["launch_request_is_completion"] is False, "launch request must not be completion")
        assert_true(problems, request["task_context_authority"] == "delegated-to-yongcodex", "legacy launch request must mark yongcodex authority")
        assert_true(problems, request["legacy_aiskill_task_context_status"] == "explicitly-enabled", "legacy launch request must mark explicit compatibility")
        assert_true(problems, request["legacy_compatibility"] is True, "legacy launch request must carry compatibility audit flag")
        assert_true(problems, request["raw_evidence_included"] is False, "launch request must not include raw evidence")
        assert_true(problems, request["full_chat_history_included"] is False, "launch request must not include full chat history")
        assert_true(problems, request["terminal_transcript_included"] is False, "launch request must not include terminal transcript")
        for action in ("shell", "git", "browser", "tmux", "write", "test", "typecheck", "build", "commit", "push", "completed", "PASS"):
            assert_true(
                problems,
                any(action in item for item in request["blocked_actions_before_resume_gate"]),
                f"launch request blocked actions must include {action}",
            )
        request_text = json.dumps(request, ensure_ascii=False).lower()
        for forbidden in ("begin raw log", "begin raw json", "password:", "private key", "cookie:", "token:", "terminal transcript payload"):
            assert_true(problems, forbidden not in request_text, f"launch request contains forbidden marker: {forbidden}")

        resume = run_tool(tmpdir, "resume", task_no)
        assert_true(problems, resume["resume_load_plan"]["mode"] == "minimal+handoff", "resume must use minimal+handoff after handoff")

    if problems:
        print("FAIL session-renewal-launcher-request-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS session-renewal-launcher-request-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
