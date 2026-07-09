from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path


def resolve_runtime_root(runtime_root: str | Path | None = None, artifact_root: str | Path | None = None) -> Path:
    if runtime_root:
        return Path(runtime_root).resolve()
    if artifact_root:
        return (Path(artifact_root).resolve() / "aiskill-runtime").resolve()
    env_root = os.environ.get("WUYONG_RUNTIME_FOUNDATION_ARTIFACT_ROOT", "")
    if env_root:
        return Path(env_root).resolve()
    return (Path.cwd() / "codex_artifact" / "aiskill-runtime").resolve()


def runtime_root_from_env() -> Path:
    return resolve_runtime_root()


def db_path(root: Path | None = None) -> Path:
    runtime_root = root or runtime_root_from_env()
    runtime_root.mkdir(parents=True, exist_ok=True)
    return runtime_root / "runtime.sqlite"


def init_db(root: Path | None = None) -> Path:
    path = db_path(root)
    with sqlite3.connect(path) as con:
        con.execute("create table if not exists runs(run_id text primary key, state_json text not null, created_at real not null)")
        con.execute("create table if not exists cache(cache_key text primary key, scope text, status text, result_json text, invalidated integer default 0, reason text, created_at real not null)")
        con.execute("create table if not exists agent_ids(run_id text, agent_id text, primary key(run_id, agent_id))")
        con.execute("create table if not exists worktrees(worktree_id text primary key, source_repo text, source_ref text, commit_sha text, worktree_path text, mode text, status text, created_at real not null)")
    return path


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def status(implementation_root: str = "") -> dict:
    impl = Path(implementation_root).resolve() if implementation_root else Path.cwd().resolve()
    context_root = impl / "codex_context" / "wuyong-runtime-foundation"
    artifact_root = impl / "codex_artifact" / "aiskill-runtime"
    return {
        "status": "OK",
        "implementation_root": str(impl),
        "runtime_code_root": str(context_root),
        "runtime_artifact_root": str(artifact_root),
        "runtime_sqlite": str(artifact_root / "runtime.sqlite"),
        "raw_evidence_policy": "artifact-root-only",
    }


def init_run(slice_contract: Path, artifact_root: Path | None = None, runtime_root: Path | None = None) -> dict:
    contract = load_json(slice_contract)
    resolved_runtime_root = resolve_runtime_root(runtime_root, artifact_root)
    init_db(resolved_runtime_root)
    run_id = contract.get("run_id") or f"run-{uuid.uuid4().hex[:12]}"
    run_dir = resolved_runtime_root / "runs" / run_id
    state = {
        "run_id": run_id,
        "slice_id": contract.get("slice_id", ""),
        "status": "initialized",
        "artifact_root": str(resolved_runtime_root),
        "runtime_root": str(resolved_runtime_root),
        "run_dir": str(run_dir),
        "events": [{"type": "init-run", "time": time.time()}],
        "completion_decision": "unverified",
    }
    write_json(run_dir / "state.json", state)
    with sqlite3.connect(init_db(resolved_runtime_root)) as con:
        con.execute("insert or replace into runs(run_id,state_json,created_at) values(?,?,?)", (run_id, json.dumps(state, ensure_ascii=False), time.time()))
    return {"status": "OK", "run_id": run_id, "state_path": str(run_dir / "state.json"), "runtime_root": str(resolved_runtime_root), "runtime_sqlite": str(resolved_runtime_root / "runtime.sqlite")}


def show(run_id: str, runtime_root: Path | None = None) -> dict:
    path = db_path(runtime_root)
    if not path.exists():
        return {"status": "FAIL", "error_code": "runtime_db_missing", "message": str(path), "recoverability": "init-run"}
    with sqlite3.connect(path) as con:
        row = con.execute("select state_json from runs where run_id=?", (run_id,)).fetchone()
    if not row:
        return {"status": "FAIL", "error_code": "run_not_found", "message": run_id, "recoverability": "check-run-id"}
    return {"status": "OK", "run": json.loads(row[0])}


def record_worktree(worktree: dict, runtime_root: Path | None = None) -> None:
    with sqlite3.connect(init_db(runtime_root)) as con:
        con.execute(
            "insert or replace into worktrees(worktree_id,source_repo,source_ref,commit_sha,worktree_path,mode,status,created_at) values(?,?,?,?,?,?,?,?)",
            (
                worktree["worktree_id"],
                worktree["source_repo"],
                worktree["source_ref"],
                worktree["commit_sha"],
                worktree["worktree_path"],
                worktree.get("mode", "read-only"),
                worktree.get("status", "active"),
                time.time(),
            ),
        )


def load_worktree(worktree_id: str, runtime_root: Path | None = None) -> dict | None:
    with sqlite3.connect(init_db(runtime_root)) as con:
        row = con.execute("select worktree_id,source_repo,source_ref,commit_sha,worktree_path,mode,status from worktrees where worktree_id=?", (worktree_id,)).fetchone()
    if not row:
        return None
    return {
        "worktree_id": row[0],
        "source_repo": row[1],
        "source_ref": row[2],
        "commit_sha": row[3],
        "worktree_path": row[4],
        "mode": row[5],
        "status": row[6],
    }


def update_worktree_status(worktree_id: str, status: str, runtime_root: Path | None = None) -> None:
    with sqlite3.connect(init_db(runtime_root)) as con:
        con.execute("update worktrees set status=? where worktree_id=?", (status, worktree_id))
