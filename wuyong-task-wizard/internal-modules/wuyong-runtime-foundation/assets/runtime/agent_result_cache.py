from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from pathlib import Path

import runtime_core


def lookup(cache_key: str, runtime_root=None) -> dict:
    db = runtime_core.init_db(runtime_root)
    with contextlib.closing(sqlite3.connect(db)) as con, con:
        row = con.execute("select status,result_json,invalidated,reason from cache where cache_key=?", (cache_key,)).fetchone()
    if not row or row[2]:
        return {
            "status": "not_found",
            "cache_key": cache_key,
            "evidence_input": False,
            "verified_completion": False,
        }
    return {
        "status": "found",
        "cache_key": cache_key,
        "result_status": row[0],
        "result": json.loads(row[1]),
        "evidence_input": True,
        "verified_completion": False,
        "completion_authority": "Verification Gate",
    }


def store(result_path: Path, runtime_root=None) -> dict:
    result = json.loads(result_path.read_text(encoding="utf-8"))
    required = ("run_id", "work_unit_id", "assignment_id", "status", "result_reference")
    missing = [field for field in required if not result.get(field)]
    if missing:
        return {
            "status": "FAIL",
            "error_code": "cache_result_binding_incomplete",
            "message": ", ".join(missing),
            "recoverability": "store-bound-result",
            "verified_completion": False,
        }
    agent_identity = result.get("runtime_agent_id") or result.get("spawn_call_id")
    if not agent_identity:
        return {
            "status": "FAIL",
            "error_code": "cache_result_agent_identity_missing",
            "message": "runtime_agent_id or spawn_call_id is required",
            "recoverability": "store-bound-result",
            "verified_completion": False,
        }
    cache_key = result.get("cache_key") or ":".join(
        (
            result["run_id"],
            result["work_unit_id"],
            result["assignment_id"],
            agent_identity,
        )
    )
    db = runtime_core.init_db(runtime_root)
    with contextlib.closing(sqlite3.connect(db)) as con, con:
        con.execute(
            "insert or replace into cache(cache_key,scope,status,result_json,invalidated,reason,created_at) values(?,?,?,?,0,'',?)",
            (cache_key, result.get("scope", ""), result.get("status", "unverified"), json.dumps(result, ensure_ascii=False), time.time()),
        )
    return {
        "status": "stored",
        "cache_key": cache_key,
        "evidence_input": True,
        "verified_completion": False,
        "completion_authority": "Verification Gate",
    }


def invalidate(scope: str, reason: str, runtime_root=None) -> dict:
    db = runtime_core.init_db(runtime_root)
    with contextlib.closing(sqlite3.connect(db)) as con, con:
        cur = con.execute("update cache set invalidated=1, reason=? where scope=? or ?='all'", (reason, scope, scope))
    return {
        "status": "invalidated",
        "scope": scope,
        "reason": reason,
        "count": cur.rowcount,
        "evidence_input": False,
        "verified_completion": False,
    }
