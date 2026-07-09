from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import runtime_core


def lookup(cache_key: str, runtime_root=None) -> dict:
    db = runtime_core.init_db(runtime_root)
    with sqlite3.connect(db) as con:
        row = con.execute("select status,result_json,invalidated,reason from cache where cache_key=?", (cache_key,)).fetchone()
    if not row or row[2]:
        return {"status": "not_found", "cache_key": cache_key, "verified_completion": False}
    return {"status": "found", "cache_key": cache_key, "result_status": row[0], "result": json.loads(row[1]), "verified_completion": False}


def store(result_path: Path, runtime_root=None) -> dict:
    result = json.loads(result_path.read_text(encoding="utf-8"))
    cache_key = result.get("cache_key") or f"{result.get('work_unit_id','unknown')}:{result.get('runtime_agent_id') or result.get('spawn_call_id','unknown')}"
    db = runtime_core.init_db(runtime_root)
    with sqlite3.connect(db) as con:
        con.execute(
            "insert or replace into cache(cache_key,scope,status,result_json,invalidated,reason,created_at) values(?,?,?,?,0,'',?)",
            (cache_key, result.get("scope", ""), result.get("status", "unverified"), json.dumps(result, ensure_ascii=False), time.time()),
        )
    return {"status": "stored", "cache_key": cache_key, "verified_completion": False}


def invalidate(scope: str, reason: str, runtime_root=None) -> dict:
    db = runtime_core.init_db(runtime_root)
    with sqlite3.connect(db) as con:
        cur = con.execute("update cache set invalidated=1, reason=? where scope=? or ?='all'", (reason, scope, scope))
    return {"status": "invalidated", "scope": scope, "reason": reason, "count": cur.rowcount, "verified_completion": False}
