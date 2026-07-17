from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import runtime_core


def _load(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        units = data.get("work_units", [])
        return units if isinstance(units, list) else []
    return []


def plan(run_id: str, work_units_path: Path, driver: str) -> dict:
    work_units = _load(work_units_path)
    if driver == "external-agent-driver-gated":
        return {"status": "blocked_by_default", "error_code": "external_agent_driver_blocked", "message": "external-agent-driver-gated requires explicit policy decision", "recoverability": "request-policy-decision"}
    if driver == "auto-host-readonly":
        non_readonly = [u.get("work_unit_id") for u in work_units if u.get("resource_class", "readonly") != "readonly"]
        if non_readonly:
            return {"status": "FAIL", "error_code": "non_readonly_auto_host", "message": "auto-host-readonly only accepts readonly work units", "recoverability": "use-host-mediated-gated"}
        return {"status": "host_capability_required", "run_id": run_id, "driver": driver, "spawn_requests": _requests(run_id, work_units, driver)}
    return {"status": "planned", "run_id": run_id, "driver": driver, "spawn_requests": _requests(run_id, work_units, driver)}


def _requests(run_id: str, work_units: list[dict], driver: str) -> list[dict]:
    return [{"spawn_request_id": f"spawn-{run_id}-{i+1}", "run_id": run_id, "driver": driver, "work_unit": unit, "prompt_packet_required": True} for i, unit in enumerate(work_units)]


def emit_prompts(run_id: str, output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    prompt = output_dir / f"{run_id}-prompt-1.md"
    prompt.write_text("# Worker Prompt\n\nUse fresh-minimal context and return structured worker result with evidence links.\n", encoding="utf-8")
    return {"status": "OK", "run_id": run_id, "prompt_packets": [str(prompt)]}


def ingest_result(run_id: str, result_path: Path, runtime_root: Path | None = None) -> dict:
    result = json.loads(result_path.read_text(encoding="utf-8"))
    agent_id = result.get("runtime_agent_id") or result.get("spawn_call_id")
    delegation_id = result.get("assignment_id") or result.get("spawn_call_id") or result.get("runtime_agent_id")
    if not agent_id:
        return {"status": "FAIL", "error_code": "missing_agent_id", "message": "runtime_agent_id or spawn_call_id is required; assignment_id is delegation uniqueness only", "recoverability": "fix-result"}
    if result.get("status") == "done" and not result.get("evidence_links"):
        return {"status": "FAIL", "error_code": "empty_evidence", "message": "done worker result requires evidence_links", "recoverability": "add-evidence"}
    db = runtime_core.init_db(runtime_root)
    try:
        with sqlite3.connect(db) as con:
            con.execute("insert into agent_ids(run_id,agent_id) values(?,?)", (run_id, delegation_id))
    except sqlite3.IntegrityError:
        return {"status": "FAIL", "error_code": "duplicate_delegation_identity", "message": delegation_id, "recoverability": "use-unique-assignment-id"}
    return {"status": "OK", "run_id": run_id, "agent_id": agent_id, "delegation_id": delegation_id, "worker_status": result.get("status", "unverified")}
