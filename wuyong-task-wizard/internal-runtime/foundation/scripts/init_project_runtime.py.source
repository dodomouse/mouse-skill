#!/usr/bin/env python3
"""Initialize admitted project-local state roots without copying executable code."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import sqlite3
from pathlib import Path


FOUNDATION_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_PACKAGE = FOUNDATION_ROOT / "assets" / "runtime"


def ensure_within(path: Path, root: Path, label: str) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"{label} must remain inside implementation root") from exc
    return resolved


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as con, con:
        con.execute("create table if not exists runs(run_id text primary key, state_json text not null, created_at real not null)")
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


def source_hashes() -> dict[str, str]:
    result: dict[str, str] = {}
    for name in ("foundationctl.py", "runtime_core.py", "spawn_driver.py", "trusted_command_runner.py"):
        path = RUNTIME_PACKAGE / name
        if path.is_file():
            result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--implementation-root", required=True)
    parser.add_argument("--context-root", required=True)
    parser.add_argument("--artifact-root", required=True)
    parser.add_argument("--execution-mode", choices=("direct", "managed"), default="managed")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args()

    if args.execution_mode == "direct":
        manifest = {
            "status": "direct_execution_noop",
            "writes_performed": False,
            "runtime_artifacts_created": 0,
            "foundation_loaded": False,
        }
    else:
        implementation_root = Path(args.implementation_root).resolve(strict=True)
        context_root = ensure_within(Path(args.context_root), implementation_root, "context root")
        artifact_root = ensure_within(Path(args.artifact_root), implementation_root, "artifact root")
        runtime_artifact_root = artifact_root / "aiskill-runtime"

        context_root.mkdir(parents=True, exist_ok=True)
        runtime_artifact_root.mkdir(parents=True, exist_ok=True)
        for sub in ("runs", "evidence", "reconciliations", "validation"):
            (runtime_artifact_root / sub).mkdir(parents=True, exist_ok=True)
        init_db(runtime_artifact_root / "runtime.sqlite")

        manifest = {
            "status": "PASS",
            "implementation_root": str(implementation_root),
            "context_root": str(context_root),
            "runtime_artifact_root": str(runtime_artifact_root),
            "runtime_sqlite": str(runtime_artifact_root / "runtime.sqlite"),
            "foundation_package": str(FOUNDATION_ROOT),
            "foundation_visibility": "repo-private-unregistered-package",
            "executable_code_copied": False,
            "raw_evidence_policy": "artifact-root-only",
            "source_hashes": source_hashes(),
        }

    if args.format == "json":
        print(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(manifest["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
