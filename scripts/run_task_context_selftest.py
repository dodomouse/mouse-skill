#!/usr/bin/env python3
"""Verify the minimal project-local Task Context adapter and snapshot suite."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context"
TOOL = MODULE / "scripts" / "tool.py"
SNAPSHOT_TEST = ROOT / "test" / "test_project_context_snapshot.py"
FORBIDDEN_LIFECYCLE_MARKERS = (
    "allocate_task_no",
    "global_task_no",
    "open_task_queue",
    "yongcodex_task_no",
    "aiskill_task_no",
    "session_renewal_handoff",
    "set-root-defaults",
    "release-lease",
    "delete-task",
    "restore-task",
)


def run_tool(args: list[str], *, env: dict[str, str] | None = None) -> tuple[int, dict[str, object]]:
    child_env = dict(os.environ if env is None else env)
    child_env["PYTHONIOENCODING"] = "utf-8"
    child_env["PYTHONUTF8"] = "1"
    completed = subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=ROOT,
        env=child_env,
        text=True,
        encoding="utf-8",
        errors="strict",
        capture_output=True,
    )
    return completed.returncode, json.loads(completed.stdout)


def test_resolve_and_init() -> None:
    with tempfile.TemporaryDirectory(prefix="task-context-minimal-") as raw:
        # Resolve macOS's /var -> /private/var alias before exercising the
        # runtime's intentional symlink boundary.
        base = Path(raw).resolve()
        implementation = base / "workspace"
        implementation.mkdir()
        (implementation / "README.md").write_text("keep-readme", encoding="utf-8")
        (implementation / "AGENTS.md").write_text("keep-agents", encoding="utf-8")
        external_context = base / "outside-context"
        external_artifact = base / "outside-artifact"
        env = os.environ.copy()
        env["CONTEXT_ROOT"] = str(external_context)
        env["ARTIFACT_ROOT"] = str(external_artifact)

        code, resolved = run_tool(
            [
                "resolve-runtime-roots",
                "--implementation-root", str(implementation),
                "--context-root", str(external_context),
                "--artifact-root", str(external_artifact),
                "--no-ensure-project-roots",
            ],
            env=env,
        )
        assert code == 0 and resolved["status"] == "ready"
        assert resolved["writes_performed"] is False
        assert resolved["task_id_allocated"] is False
        assert resolved["roots"]["context_root"] == str(implementation / "codex_context")
        assert resolved["roots"]["artifact_root"] == str(implementation / "codex_artifact")
        assert not external_context.exists() and not external_artifact.exists()

        code, initialized = run_tool(
            [
                "init-project-runtime-roots",
                "--implementation-root", str(implementation),
                "--project-slug", "project-alpha",
            ],
            env=env,
        )
        assert code == 0 and initialized["status"] == "ready"
        assert initialized["task_id_allocated"] is False
        assert initialized["runtime_artifacts_created"] is False
        assert (implementation / "codex_context").is_dir()
        assert (implementation / "codex_artifact").is_dir()
        assert not (implementation / "codex_knowledge").exists()
        assert (implementation / "README.md").read_text(encoding="utf-8") == "keep-readme"
        assert (implementation / "AGENTS.md").read_text(encoding="utf-8") == "keep-agents"


def test_fail_closed_boundaries() -> int:
    skips = 0
    with tempfile.TemporaryDirectory(prefix="task-context-boundary-") as raw:
        base = Path(raw).resolve()
        env = os.environ.copy()
        env["CONTEXT_ROOT"] = str(base / "outside-context")
        env["ARTIFACT_ROOT"] = str(base / "outside-artifact")
        code, missing = run_tool(["resolve-runtime-roots"], env=env)
        assert code == 1 and missing["status"] == "blocked"
        assert missing["roots"]["context_root"] == ""
        assert missing["roots"]["artifact_root"] == ""

        implementation = base / "workspace"
        implementation.mkdir()
        code, unsafe_slug = run_tool(
            [
                "init-project-runtime-roots",
                "--implementation-root", str(implementation),
                "--project-slug", "../escape",
            ]
        )
        assert code == 1 and unsafe_slug["status"] == "blocked"

        link = base / "linked-workspace"
        try:
            link.symlink_to(implementation, target_is_directory=True)
        except OSError:
            skips += 1
        else:
            code, linked = run_tool(
                [
                    "init-project-runtime-roots",
                    "--implementation-root", str(link),
                    "--project-slug", "project-alpha",
                ]
            )
            assert code == 1 and linked["status"] == "blocked"
    return skips


def test_removed_commands_are_absent() -> None:
    help_result = subprocess.run(
        [sys.executable, str(TOOL), "--help"],
        cwd=ROOT,
        check=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
        capture_output=True,
    ).stdout
    assert "resolve-runtime-roots" in help_result
    assert "init-project-runtime-roots" in help_result
    for marker in FORBIDDEN_LIFECYCLE_MARKERS:
        assert marker not in help_result
    source = TOOL.read_text(encoding="utf-8")
    for marker in FORBIDDEN_LIFECYCLE_MARKERS:
        assert marker not in source


def main() -> int:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    snapshot = subprocess.run([sys.executable, str(SNAPSHOT_TEST)], cwd=ROOT, env=env)
    if snapshot.returncode:
        return snapshot.returncode
    try:
        test_resolve_and_init()
        skips = test_fail_closed_boundaries()
        test_removed_commands_are_absent()
    except Exception as exc:
        print(f"FAIL task-context selftest: {type(exc).__name__}: {exc}")
        return 1
    print(json.dumps({"status": "PASS", "task_context_cases": 3, "platform_skips": skips}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
