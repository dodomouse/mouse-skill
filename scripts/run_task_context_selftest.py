#!/usr/bin/env python3
"""Smoke-only task-context helper check after slice-first migration.

This is smoke-only. It does not validate full runtime behavior; behavior
coverage is handled by separate task-context tests when present.
"""

from __future__ import annotations

import json
import os
import py_compile
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TASK_CONTEXT_DIR = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context"
TOOL = TASK_CONTEXT_DIR / "scripts" / "tool.py"


REQUIRED_MARKERS = (
    "init-project-runtime-roots",
    "resolve-runtime-roots",
    "project-local-only-no-context-artifact-fallback",
    "allocate",
    "resume",
    "SUPERVISED_LEGACY_BLOCKED_COMMANDS",
    "YONGCODEX_SUPERVISED",
    "supervised-legacy-disabled",
    "WUYONG_TASK_CONTEXT_LEGACY_COMPAT",
    "preflight",
    "release-lease",
    "not legacy_task_context_compat_requested(args)",
)


def run_tool(args: list[str], *, env: dict[str, str] | None = None) -> dict[str, object]:
    command = [sys.executable, str(TOOL), *args]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        check=True,
        text=True,
        capture_output=True,
    )
    return json.loads(completed.stdout)


def assert_equal(actual: object, expected: object, message: str) -> None:
    if actual != expected:
        raise AssertionError(f"{message}: expected {expected!r}, got {actual!r}")


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_project_runtime_roots_prefer_implementation_root() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-task-context-selftest-") as tmp:
        base = Path(tmp)
        task_context_parent = base / "task-context-parent"
        implementation_root = base / "workspace" / "product"
        implementation_root.mkdir(parents=True)
        env = os.environ.copy()
        legacy_env_context = base / "legacy-env-context"
        legacy_env_artifact = base / "legacy-env-artifact"
        env["CONTEXT_ROOT"] = str(legacy_env_context)
        env["ARTIFACT_ROOT"] = str(legacy_env_artifact)

        resolved = run_tool(
            [
                "--root",
                str(task_context_parent),
                "resolve-runtime-roots",
                "--implementation-root",
                str(implementation_root),
                "--no-ensure-project-roots",
                "--format",
                "json",
            ],
            env=env,
        )

        roots = resolved["roots"]
        sources = resolved["root_sources"]
        root_defaults = resolved["root_defaults"]
        assert_equal(roots["context_root"], str(implementation_root / "codex_context"), "context root default")
        assert_equal(roots["artifact_root"], str(implementation_root / "codex_artifact"), "artifact root default")
        assert_equal(sources["context_root"], "project-default:implementation_root/codex_context", "context source")
        assert_equal(sources["artifact_root"], "project-default:implementation_root/codex_artifact", "artifact source")
        assert_equal(
            root_defaults["env_context_artifact_policy"],
            "project-local-only-no-context-artifact-fallback",
            "env context/artifact policy",
        )

        initialized = run_tool(
            [
                "--root",
                str(task_context_parent),
                "init-project-runtime-roots",
                "--implementation-root",
                str(implementation_root),
                "--project-slug",
                "product",
                "--task-id",
                "task-123456",
                "--run-id",
                "run-selftest",
                "--format",
                "json",
            ],
            env=env,
        )

        assert_equal(initialized["status"], "ready", "init-project-runtime-roots status")
        assert_equal(
            initialized["roots"]["context_root"],
            str(implementation_root / "codex_context"),
            "initialized context root",
        )
        assert_equal(
            initialized["roots"]["artifact_root"],
            str(implementation_root / "codex_artifact"),
            "initialized artifact root",
        )
        assert_true((implementation_root / "codex_context").is_dir(), "codex_context was not created")
        assert_true((implementation_root / "codex_artifact").is_dir(), "codex_artifact was not created")
        assert_true(not (implementation_root / "codex_knowledge").exists(), "codex_knowledge must not be created")
        assert_true(not legacy_env_context.exists(), "env CONTEXT_ROOT should not be created")
        assert_true(not legacy_env_artifact.exists(), "env ARTIFACT_ROOT should not be created")
        assert_equal(initialized["codex_knowledge_created"], False, "codex knowledge creation flag")


def test_context_artifact_env_never_fallback_without_implementation_root() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-task-context-no-global-fallback-") as tmp:
        base = Path(tmp)
        task_context_parent = base / "task-context-parent"
        legacy_env_context = base / "legacy-env-context"
        legacy_env_artifact = base / "legacy-env-artifact"
        env = os.environ.copy()
        env["CONTEXT_ROOT"] = str(legacy_env_context)
        env["ARTIFACT_ROOT"] = str(legacy_env_artifact)

        resolved = run_tool(
            [
                "--root",
                str(task_context_parent),
                "resolve-runtime-roots",
                "--no-ensure-project-roots",
                "--format",
                "json",
            ],
            env=env,
        )

        roots = resolved["roots"]
        sources = resolved["root_sources"]
        assert_equal(resolved["status"], "blocked", "missing implementation root must block runtime roots")
        assert_equal(roots["context_root"], "", "env context root must not be used without implementation root")
        assert_equal(roots["artifact_root"], "", "env artifact root must not be used without implementation root")
        assert_equal(sources["context_root"], "env:CONTEXT_ROOT:ignored-project-local-only", "context env ignored")
        assert_equal(sources["artifact_root"], "env:ARTIFACT_ROOT:ignored-project-local-only", "artifact env ignored")
        assert_equal(
            resolved["root_defaults"]["env_context_artifact_policy"],
            "project-local-only-no-context-artifact-fallback",
            "env context/artifact fallback must be disabled",
        )
        assert_true(not legacy_env_context.exists(), "env CONTEXT_ROOT should not be created")
        assert_true(not legacy_env_artifact.exists(), "env ARTIFACT_ROOT should not be created")

        initialized = run_tool(
            [
                "--root",
                str(task_context_parent),
                "init-project-runtime-roots",
                "--project-slug",
                "product",
                "--format",
                "json",
            ],
            env=env,
        )
        assert_equal(initialized["status"], "blocked", "init without implementation root must be blocked")
        assert_true(not legacy_env_context.exists(), "blocked init must not create env CONTEXT_ROOT")
        assert_true(not legacy_env_artifact.exists(), "blocked init must not create env ARTIFACT_ROOT")


def test_explicit_context_artifact_overrides_stay_project_local() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-task-context-explicit-project-local-") as tmp:
        base = Path(tmp)
        task_context_parent = base / "task-context-parent"
        implementation_root = base / "workspace" / "product"
        external_context = base / "external-context"
        external_artifact = base / "external-artifact"
        implementation_root.mkdir(parents=True)

        resolved = run_tool(
            [
                "--root",
                str(task_context_parent),
                "resolve-runtime-roots",
                "--implementation-root",
                str(implementation_root),
                "--context-root",
                str(external_context),
                "--artifact-root",
                str(external_artifact),
                "--no-ensure-project-roots",
                "--format",
                "json",
            ]
        )

        roots = resolved["roots"]
        assert_equal(roots["context_root"], str(implementation_root / "codex_context"), "explicit context override ignored")
        assert_equal(roots["artifact_root"], str(implementation_root / "codex_artifact"), "explicit artifact override ignored")
        ignored = resolved.get("ignored_context_artifact_overrides", {})
        assert_equal(ignored.get("context_root_explicit"), str(external_context), "explicit context tracked as ignored")
        assert_equal(ignored.get("artifact_root_explicit"), str(external_artifact), "explicit artifact tracked as ignored")
        assert_true(not external_context.exists(), "external explicit context should not be created")
        assert_true(not external_artifact.exists(), "external explicit artifact should not be created")


def test_legacy_global_context_artifact_do_not_override_project_defaults() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-task-context-legacy-selftest-") as tmp:
        base = Path(tmp)
        task_context_parent = base / "task-context-parent"
        implementation_root = base / "workspace" / "product"
        implementation_root.mkdir(parents=True)
        legacy_context = base / "legacy-default-context"
        legacy_artifact = base / "legacy-default-artifact"
        knowledge_root = base / "knowledge"

        run_tool(
            [
                "--root",
                str(task_context_parent),
                "set-root-defaults",
                "--knowledge-root",
                str(knowledge_root),
                "--context-root",
                str(legacy_context),
                "--artifact-root",
                str(legacy_artifact),
            ]
        )
        resolved = run_tool(
            [
                "--root",
                str(task_context_parent),
                "resolve-runtime-roots",
                "--implementation-root",
                str(implementation_root),
                "--no-ensure-project-roots",
                "--format",
                "json",
            ]
        )

        roots = resolved["roots"]
        sources = resolved["root_sources"]
        assert_equal(roots["context_root"], str(implementation_root / "codex_context"), "legacy context ignored")
        assert_equal(roots["artifact_root"], str(implementation_root / "codex_artifact"), "legacy artifact ignored")
        assert_equal(roots["knowledge_root"], str(knowledge_root), "knowledge root remains global default")
        assert_equal(sources["context_root"], "project-default:implementation_root/codex_context", "context source")
        assert_equal(sources["artifact_root"], "project-default:implementation_root/codex_artifact", "artifact source")
        assert_equal(sources["knowledge_root"], "global-root-defaults", "knowledge source")
        assert_equal(
            resolved["legacy_global_context_artifact_policy"],
            "ignored-for-new-tasks",
            "legacy context/artifact policy",
        )


def main() -> int:
    py_compile.compile(str(TOOL), doraise=True)
    text = TOOL.read_text(encoding="utf-8")
    problems = [needle for needle in REQUIRED_MARKERS if needle not in text]
    if problems:
        print("FAIL task-context selftest")
        print("scope: smoke-only; full runtime behavior is covered by separate tests when present")
        for needle in problems:
            print(f"- missing {needle}")
        return 1
    try:
        test_project_runtime_roots_prefer_implementation_root()
        test_context_artifact_env_never_fallback_without_implementation_root()
        test_explicit_context_artifact_overrides_stay_project_local()
        test_legacy_global_context_artifact_do_not_override_project_defaults()
    except Exception as exc:
        print("FAIL task-context selftest")
        print(f"- {exc}")
        return 1
    print("PASS task-context selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
