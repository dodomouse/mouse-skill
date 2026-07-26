#!/usr/bin/env python3
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets" / "runtime"


def copy_tree(src: Path, dst: Path, force: bool, copied: list[str], skipped: list[str]) -> None:
    for item in src.rglob("*"):
        rel = item.relative_to(src)
        target = dst / rel
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and not force:
            skipped.append(str(target))
            continue
        shutil.copy2(item, target)
        copied.append(str(target))


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as con, con:
        con.execute("create table if not exists runs(run_id text primary key, state_json text not null, created_at real not null)")
        con.execute("create table if not exists cache(cache_key text primary key, scope text, status text, result_json text, invalidated integer default 0, reason text, created_at real not null)")
        con.execute("create table if not exists agent_ids(run_id text, agent_id text, primary key(run_id, agent_id))")
        con.execute(
            """
            create table if not exists assignments(
                assignment_id text primary key,
                spawn_request_id text not null unique,
                run_id text not null,
                work_unit_id text not null,
                runtime_agent_id text not null default '',
                spawn_call_id text not null default '',
                status text not null,
                request_json text not null,
                result_reference text not null default '',
                result_json text not null default '',
                created_at real not null,
                updated_at real not null
            )
            """
        )
        con.execute(
            """
            create unique index if not exists assignments_one_inflight_runtime_agent
            on assignments(runtime_agent_id)
            where runtime_agent_id <> '' and status = 'inflight'
            """
        )
        con.execute(
            """
            create unique index if not exists assignments_unique_spawn_call
            on assignments(spawn_call_id)
            where spawn_call_id <> ''
            """
        )
        con.execute("create table if not exists worktrees(worktree_id text primary key, source_repo text, source_ref text, commit_sha text, worktree_path text, mode text, status text, created_at real not null)")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--implementation-root", required=True)
    parser.add_argument("--context-root", required=True)
    parser.add_argument("--artifact-root", required=True)
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    implementation_root = Path(args.implementation_root).resolve()
    context_root = Path(args.context_root).resolve()
    artifact_root = Path(args.artifact_root).resolve()
    code_root = context_root / "wuyong-runtime-foundation"
    runtime_artifact_root = artifact_root / "aiskill-runtime"
    copied: list[str] = []
    skipped: list[str] = []

    code_root.mkdir(parents=True, exist_ok=True)
    runtime_artifact_root.mkdir(parents=True, exist_ok=True)
    for sub in ("runs", "worktrees", "cache", "agent-results", "spawn-logs", "primitive-plans", "validation"):
        (runtime_artifact_root / sub).mkdir(parents=True, exist_ok=True)
    copy_tree(ASSETS, code_root, args.force, copied, skipped)
    init_db(runtime_artifact_root / "runtime.sqlite")
    scope_guard = code_root / "scope_guard.py"
    git_scope = code_root / "git_scope.py"
    if not scope_guard.is_file() or not git_scope.is_file():
        raise RuntimeError("deployed runtime is missing Scope Guard Git audit files")

    manifest = {
        "status": "PASS",
        "implementation_root": str(implementation_root),
        "runtime_code_root": str(code_root),
        "runtime_artifact_root": str(runtime_artifact_root),
        "runtime_sqlite": str(runtime_artifact_root / "runtime.sqlite"),
        "copied_count": len(copied),
        "skipped_count": len(skipped),
        "force": args.force,
        "raw_evidence_policy": "artifact-root-only",
        "scope_guard_sha256": hashlib.sha256(scope_guard.read_bytes()).hexdigest(),
        "git_scope_sha256": hashlib.sha256(git_scope.read_bytes()).hexdigest(),
    }
    if args.format == "json":
        print(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(manifest["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
