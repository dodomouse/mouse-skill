#!/usr/bin/env python3
"""Operation-count benchmark for deterministic runtime hot paths.

Wall time is diagnostic.  Stable regression assertions use Git subprocess,
workspace observation, repository walk, file hash, and candidate-state-load
counts so CI variance cannot hide architectural regressions.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCOPE_ROOT = ROOT / "wuyong-task-wizard/internal-runtime/scope-lock"
CONTEXT_RUNTIME = (
    ROOT
    / "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/"
    "project_context_snapshot.py"
)


def _run(argv: list[str], cwd: Path) -> None:
    completed = subprocess.run(
        argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False
    )
    if completed.returncode:
        raise RuntimeError(
            f"command failed ({completed.returncode}): {argv!r}\n"
            + completed.stderr.decode("utf-8", "replace")
        )


def _write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def _synthetic_repository(root: Path) -> None:
    root.mkdir(parents=True)
    _run(["git", "init", "-q"], root)
    _run(["git", "config", "user.email", "runtime-perf@example.invalid"], root)
    _run(["git", "config", "user.name", "Runtime Perf Selftest"], root)
    _run(["git", "config", "core.autocrlf", "false"], root)
    # Git may detach automatic housekeeping from commit and keep writing .git
    # after the benchmark reaches TemporaryDirectory cleanup. Keep maintenance
    # synchronous in this owned fixture, including older Git's gc fallback.
    _run(["git", "config", "maintenance.autoDetach", "false"], root)
    _run(["git", "config", "gc.autoDetach", "false"], root)
    _write(
        root / ".gitignore",
        "volatile/\n__pycache__/\nbuild/\ncoverage/\nprotected-ignored/\n",
    )
    for index in range(1_050):
        _write(root / "src" / f"file_{index:04d}.txt", f"tracked-{index}\n")
    _run(["git", "add", "."], root)
    _run(["git", "commit", "-qm", "synthetic baseline"], root)

    for index in range(20):
        _write(root / "src" / f"file_{index:04d}.txt", f"dirty-{index}\n")
    for index in range(50):
        _write(root / "scratch" / f"new_{index:03d}.txt", f"untracked-{index}\n")
    for index in range(550):
        _write(root / "volatile" / f"cache_{index:04d}.bin", "v" * 32)
    _write(root / "protected-ignored" / "boundary.txt", "protected\n")


def _load_context_runtime() -> Any:
    spec = importlib.util.spec_from_file_location("runtime_perf_context", CONTEXT_RUNTIME)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load Task Context runtime")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _profiled(profile_context: Any, callback: Any) -> tuple[Any, dict[str, Any], float]:
    started = time.perf_counter_ns()
    with profile_context() as profile:
        result = callback()
    elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
    return result, dict(profile), elapsed_ms


def benchmark() -> dict[str, Any]:
    sys.path.insert(0, str(SCOPE_ROOT))
    import git_scope  # type: ignore
    import scope_guard  # type: ignore

    with tempfile.TemporaryDirectory(prefix="wuyong-runtime-perf-") as temp_value:
        temp = Path(temp_value)
        repository = temp / "repository"
        sessions = temp / "scope-sessions"
        _synthetic_repository(repository)
        contract = {
            "scope_semantics_version": 3,
            "primary_goal": "synthetic deterministic runtime performance benchmark",
            "primary_output": "operation counts",
            "acceptance": ["supporting and generated changes are classified"],
            "expected_write_paths": ["src/file_0020.txt"],
            "expected_write_roots": [],
            "no_touch": ["protected-ignored"],
        }

        profile_runtime = scope_guard.git_scope
        created, create_profile, create_ms = _profiled(
            profile_runtime.runtime_profile,
            lambda: scope_guard.create_session(repository, contract, session_root=sessions),
        )
        session_id = created["scope_session_id"]
        _write(repository / "src/file_0020.txt", "required support\n")
        mapping = [
            {
                "file": "src/file_0020.txt",
                "reason": "requested_change",
                "rationale": "fixed synthetic target",
            }
        ]
        audit, final_profile, final_ms = _profiled(
            profile_runtime.runtime_profile,
            lambda: scope_guard.audit_diff(
                session_id,
                change_scope_map=mapping,
                session_root=sessions,
            ),
        )
        if audit["status"] != "in_scope":
            raise AssertionError(f"synthetic final audit failed: {audit}")

        _write(repository / "runtime-result.bin", "verification tool output\n")
        generated_audit, generated_profile, generated_ms = _profiled(
            profile_runtime.runtime_profile,
            lambda: scope_guard.audit_diff(
                session_id,
                change_scope_map=mapping,
                session_root=sessions,
            ),
        )
        if generated_audit["status"] != "blocked" or "runtime-result.bin" not in generated_audit.get(
            "blocked_files", []
        ):
            raise AssertionError("generated source did not begin as an unrelated blocked change")
        generated_map = mapping + [
            {
                "file": "runtime-result.bin",
                "reason": "generated_or_tool_output",
                "rationale": "synthetic verification snapshot",
            }
        ]
        reclassified, reclassify_profile, reclassify_ms = _profiled(
            profile_runtime.runtime_profile,
            lambda: scope_guard.reclassify_audit(
                session_id,
                generated_audit,
                change_scope_map=generated_map,
                session_root=sessions,
            ),
        )
        if reclassified["status"] != "in_scope":
            raise AssertionError(f"generated reclassification failed: {reclassified}")

        second = scope_guard.create_session(repository, contract, session_root=sessions)
        first_lease = scope_guard.register_active_writes(
            session_id,
            {"owner_identity": "perf-first", "write_paths": ["src/file_0020.txt"]},
            session_root=sessions,
        )
        second_lease = scope_guard.register_active_writes(
            second["scope_session_id"],
            {"owner_identity": "perf-second", "write_paths": ["src/file_0021.txt"]},
            session_root=sessions,
        )
        conflict = scope_guard.register_active_writes(
            second["scope_session_id"],
            {"owner_identity": "perf-second", "write_paths": ["src/file_0020.txt"]},
            session_root=sessions,
        )
        if first_lease["path_conflict"] or second_lease["path_conflict"]:
            raise AssertionError("non-overlapping Scope sessions conflicted")
        if not conflict.get("path_conflict") and conflict.get("status") != "path_conflict":
            raise AssertionError("overlapping Scope sessions escaped conflict protection")

        context_runtime = _load_context_runtime()
        candidates = [
            {
                "task_id": "task-a",
                "goal": "business goal a",
                "unfinished": True,
                "saved_at": "2026-08-01T00:00:00Z",
                "active_lease": False,
                "workspace_branch": "main",
                "workspace_worktree": str(repository),
            },
            {
                "task_id": "task-b",
                "goal": "business goal b",
                "unfinished": True,
                "saved_at": "2026-08-09T00:00:00Z",
                "active_lease": False,
                "workspace_branch": "other",
                "workspace_worktree": "C:/unrelated",
            },
        ]
        state_load_calls = 0
        original_state_loader = context_runtime._verify_managed_workflow_state

        def counted_state_loader(*args: Any, **kwargs: Any) -> Any:
            nonlocal state_load_calls
            state_load_calls += 1
            return original_state_loader(*args, **kwargs)

        context_runtime._verify_managed_workflow_state = counted_state_loader
        selection_started = time.perf_counter_ns()
        try:
            selection = context_runtime._select_resume_candidate(
                candidates,
                {
                    "available": True,
                    "branch": "main",
                    "worktree": str(repository),
                    "repo_root": str(repository),
                },
            )
        finally:
            context_runtime._verify_managed_workflow_state = original_state_loader
        selection_ms = (time.perf_counter_ns() - selection_started) / 1_000_000
        if selection["status"] != "selected" or selection["selected"]["task_id"] != "task-a":
            raise AssertionError("resume shortlist selected latest semantic mismatch")
        ambiguity = context_runtime._select_resume_candidate(
            [
                {**candidates[0], "workspace_branch": "main", "workspace_worktree": str(repository)},
                {**candidates[1], "workspace_branch": "main", "workspace_worktree": str(repository)},
            ],
            {"available": True, "branch": "main", "worktree": str(repository)},
        )
        if ambiguity["status"] != "ambiguous":
            raise AssertionError("different equally credible goals were not ambiguous")

        _write(repository / "protected-ignored/boundary.txt", "tampered\n")
        hard_boundary, boundary_profile, boundary_ms = _profiled(
            profile_runtime.runtime_profile,
            lambda: scope_guard.audit_diff(
                session_id,
                change_scope_map=generated_map,
                session_root=sessions,
            ),
        )
        if hard_boundary["status"] != "blocked" or "protected-ignored/boundary.txt" not in hard_boundary.get(
            "blocked_files", []
        ):
            raise AssertionError("ignored no_touch mutation escaped final audit")

    maximums = {
        "create_git_process_count": 6,
        "final_audit_git_process_count": 6,
        "generated_audit_git_process_count": 6,
        "no_touch_audit_git_process_count": 6,
    }
    exact = {
        "repository_walk_count": 0,
        "reclassification_git_process_count": 0,
        "reclassification_full_observation_count": 0,
        "create_files_hashed": 71,
        "final_audit_files_hashed": 72,
        "generated_audit_files_hashed": 73,
        "create_full_observation_count": 1,
        "final_full_observation_count": 1,
        "generated_full_observation_count": 1,
        "no_touch_full_observation_count": 1,
        "no_touch_audit_files_hashed": 73,
        "resume_shortlist_workflow_state_loads": 0,
    }
    actual = {
        "create_git_process_count": create_profile["git_process_count"],
        "final_audit_git_process_count": final_profile["git_process_count"],
        "repository_walk_count": create_profile["filesystem_walk_count"]
        + final_profile["filesystem_walk_count"]
        + generated_profile["filesystem_walk_count"]
        + boundary_profile["filesystem_walk_count"],
        "reclassification_git_process_count": reclassify_profile["git_process_count"],
        "reclassification_full_observation_count": reclassify_profile["full_observation_count"],
        "create_files_hashed": create_profile["files_hashed"],
        "final_audit_files_hashed": final_profile["files_hashed"],
        "generated_audit_files_hashed": generated_profile["files_hashed"],
        "create_full_observation_count": create_profile["full_observation_count"],
        "final_full_observation_count": final_profile["full_observation_count"],
        "generated_audit_git_process_count": generated_profile["git_process_count"],
        "generated_full_observation_count": generated_profile["full_observation_count"],
        "no_touch_audit_git_process_count": boundary_profile["git_process_count"],
        "no_touch_full_observation_count": boundary_profile["full_observation_count"],
        "no_touch_audit_files_hashed": boundary_profile["files_hashed"],
        "resume_shortlist_workflow_state_loads": state_load_calls,
    }
    failures = [name for name, limit in maximums.items() if actual[name] > limit]
    failures.extend(name for name, expected in exact.items() if actual[name] != expected)
    baseline_reference = {
        "create_git_process_count": 12,
        "final_audit_git_process_count": 13,
        "create_files_hashed": 621,
        "final_audit_files_hashed": 622,
    }
    improvements = {
        name: round((before - actual[name]) * 100.0 / before, 1)
        for name, before in baseline_reference.items()
    }
    return {
        "status": "pass" if not failures else "fail",
        "fixture": {
            "tracked_files": 1_050,
            "dirty_files": 20,
            "untracked_files": 50,
            "ignored_volatile_files": 550,
            "no_touch_ignored_files": 1,
        },
        "scope": {
            "baseline": {"elapsed_ms": create_ms, **create_profile},
            "final_audit": {"elapsed_ms": final_ms, **final_profile},
            "scope_generated_diff_reclassification": {
                "audit_elapsed_ms": generated_ms,
                "audit": generated_profile,
                "reclassify_elapsed_ms": reclassify_ms,
                "reclassify": reclassify_profile,
            },
            "no_touch_audit": {"elapsed_ms": boundary_ms, **boundary_profile},
            "multiple_sessions": {
                "non_overlapping_allowed": True,
                "overlap_conflict_preserved": True,
            },
        },
        "resume": {
            "candidate_count": len(candidates),
            "candidate_selection_ms": selection_ms,
            "full_workflow_state_loads_during_shortlist_selection": state_load_calls,
            "semantic_mismatch_not_selected": True,
            "equal_distinct_goals_ambiguous": True,
        },
        "maximums": maximums,
        "exact": exact,
        "actual": actual,
        "baseline_reference": baseline_reference,
        "baseline_reference_provenance": (
            "reference-commit implementation measured on the same synthetic fixture: "
            "full create 12 Git; final audit = session load 2 + actual-diff observation 9 + "
            "final close 2; current fast load/close add 0 Git"
        ),
        "improvement_percent": improvements,
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args()
    result = benchmark()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(result["status"])
        print(json.dumps(result["actual"], ensure_ascii=False, sort_keys=True))
        if result["failures"]:
            print("operation-count regressions: " + ", ".join(result["failures"]))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
