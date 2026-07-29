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
PROJECT_CONTEXT_SNAPSHOT_TEST = ROOT / "test" / "test_project_context_snapshot.py"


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
FORBIDDEN_DELEGATION_MARKERS = (
    "from habit_concurrency import",
    "habit_agent_floor",
    "next_agent_floor",
    "respawn-required",
)


def run_tool(args: list[str], *, env: dict[str, str] | None = None) -> dict[str, object]:
    command = [sys.executable, str(TOOL), *args]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        check=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    return json.loads(completed.stdout)


def run_project_context_snapshot_tests() -> int:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(PROJECT_CONTEXT_SNAPSHOT_TEST)],
        cwd=ROOT,
        env=env,
    ).returncode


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


def write_delegation_contract(
    base: Path,
    *,
    real_parallel_required: bool = False,
    delegation_evidence: list[dict[str, str]] | None = None,
) -> Path:
    implementation_root = base / "workspace" / "product"
    implementation_root.mkdir(parents=True, exist_ok=True)
    contract = {
        "task_context_root_authorized": True,
        "identity": {
            "project_slug": "delegation-contract",
            "task_title": "Task Context delegation contract",
            "task_goal": "Exercise fallback and real-parallel boundaries.",
        },
        "safety_boundary": {
            "raw_evidence_policy": "artifact-root-only",
            "write_policy": "authorized-roots-only",
        },
        "roots": {
            "implementation_root": str(implementation_root),
            "knowledge_root": str(base / "knowledge"),
        },
        "path_contract": {
            "allowed_paths": [str(implementation_root)],
            "no_touch_paths": [],
        },
        "wizard_state": {
            "active_route_id": "small-task",
            "real_parallel_required": real_parallel_required,
            "delegation_evidence": delegation_evidence or [],
        },
        "acceptance": {"criteria": ["delegation decision is evidence-backed"]},
    }
    path = base / "delegation-contract.json"
    path.write_text(json.dumps(contract), encoding="utf-8")
    return path


def create_release_resume(
    base: Path,
    *,
    real_parallel_required: bool = False,
    delegation_evidence: list[dict[str, str]] | None = None,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    task_context_parent = base / "task-context-parent"
    created = run_tool(
        [
            "--root",
            str(task_context_parent),
            "create",
            "--contract",
            str(
                write_delegation_contract(
                    base,
                    real_parallel_required=real_parallel_required,
                    delegation_evidence=delegation_evidence,
                )
            ),
        ]
    )
    task_no = str(created["global_task_no"])
    run_id = str(created["run_id"])
    task_record = Path(str(created["task_record"]))
    run_record_path = task_record.parent / "runs" / run_id / "run-record.json"
    run_record = json.loads(run_record_path.read_text(encoding="utf-8"))
    run_tool(
        [
            "--root",
            str(task_context_parent),
            "release-lease",
            task_no,
            "--run-id",
            run_id,
        ]
    )
    resumed = run_tool(["--root", str(task_context_parent), "resume", task_no])
    return created, run_record, resumed


def test_delegation_reentry_is_evidence_based() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-task-context-delegation-fallback-") as tmp:
        _created, run_record, resumed = create_release_resume(Path(tmp))
        gate = run_record["habit_reentry_gate"]
        assert_equal(gate["delegation_decision"], "single_agent_fallback", "new run fallback")
        assert_equal(gate["compatibility_agent_count"], 0, "legacy agent count")
        assert_equal(gate["compatibility_agent_target"], "not_applicable", "legacy agent target")
        assert_equal(gate["continuation_allowed"], True, "fallback run continuation")
        assert_equal(resumed["continuation_allowed"], True, "fallback resume continuation")
        assert_true(bool(resumed["new_run_id"]), "fallback resume must materialize a new run")

    with tempfile.TemporaryDirectory(prefix="wuyong-task-context-delegation-required-") as tmp:
        _created, run_record, resumed = create_release_resume(
            Path(tmp),
            real_parallel_required=True,
        )
        gate = run_record["habit_reentry_gate"]
        assert_equal(gate["delegation_decision"], "blocked", "required parallel without identity")
        assert_equal(gate["continuation_allowed"], False, "required parallel run continuation")
        assert_equal(resumed["continuation_allowed"], False, "required parallel resume continuation")
        assert_equal(resumed["new_run_id"], "", "blocked resume must not materialize a run")

    with tempfile.TemporaryDirectory(prefix="wuyong-task-context-delegation-evidence-") as tmp:
        evidence = [
            {
                "assignment_id": "assignment-1",
                "runtime_agent_id": "runtime-agent-1",
                "work_unit_id": "unit-1",
                "status": "completed",
                "result_reference": "artifact://unit-1",
            }
        ]
        _created, run_record, resumed = create_release_resume(
            Path(tmp),
            real_parallel_required=True,
            delegation_evidence=evidence,
        )
        gate = run_record["habit_reentry_gate"]
        assert_equal(gate["delegation_decision"], "real_delegation", "real delegation decision")
        assert_equal(gate["delegation_evidence"], evidence, "real delegation evidence")
        assert_equal(resumed["continuation_allowed"], True, "evidence-backed resume continuation")


def main() -> int:
    snapshot_test_returncode = run_project_context_snapshot_tests()
    if snapshot_test_returncode != 0:
        return snapshot_test_returncode

    py_compile.compile(str(TOOL), doraise=True)
    text = TOOL.read_text(encoding="utf-8")
    problems = [needle for needle in REQUIRED_MARKERS if needle not in text]
    forbidden = [needle for needle in FORBIDDEN_DELEGATION_MARKERS if needle in text]
    if problems:
        print("FAIL task-context selftest")
        print("scope: smoke-only; full runtime behavior is covered by separate tests when present")
        for needle in problems:
            print(f"- missing {needle}")
        return 1
    if forbidden:
        print("FAIL task-context selftest")
        for needle in forbidden:
            print(f"- retired delegation marker remains: {needle}")
        return 1
    try:
        test_project_runtime_roots_prefer_implementation_root()
        test_context_artifact_env_never_fallback_without_implementation_root()
        test_explicit_context_artifact_overrides_stay_project_local()
        test_legacy_global_context_artifact_do_not_override_project_defaults()
        test_delegation_reentry_is_evidence_based()
    except Exception as exc:
        print("FAIL task-context selftest")
        print(f"- {exc}")
        return 1
    print("PASS task-context selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
