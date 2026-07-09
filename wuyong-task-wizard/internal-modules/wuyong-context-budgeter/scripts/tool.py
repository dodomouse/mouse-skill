#!/usr/bin/env python3
"""Create and validate Wuyong minimal resume load plans."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


MINIMAL_FILES = ["task-record.json", "resume-card.md", "latest-run.json", "lease.json", "context-links.json"]
SESSION_RENEWAL_HANDOFF_FILE = "session-renewal-handoff.md"
DEFERRED_FILES = ["task-kb/facts.md", "task-kb/code-map.md", "task-kb/open-questions.md", "evidence-manifest.md", "artifact-links.md"]
FORBIDDEN_LOADS = [
    "raw logs",
    "screenshots",
    "trace payloads",
    "terminal transcript",
    "secret material",
    "large binary artifacts",
    "all skill docs",
]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def emit(payload: dict[str, Any], code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def pick_nested_value(data: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def pick_run_id_from_value(value: Any) -> str:
    if isinstance(value, dict):
        return pick_nested_value(value, "run_id", "latest_run_id", "current_run_id", "id")
    if isinstance(value, str) and value.strip():
        path = Path(value)
        if path.exists() and path.is_file():
            try:
                payload = read_json(path)
            except Exception:  # noqa: BLE001 - optional link must not break plan creation.
                return ""
            if isinstance(payload, dict):
                return pick_run_id_from_value(payload)
        if value.startswith("run-"):
            return value
    return ""


def infer_run_id(task_record: dict[str, Any], links: dict[str, Any]) -> str:
    for container in (
        task_record,
        task_record.get("resume") if isinstance(task_record.get("resume"), dict) else {},
        task_record.get("latest_run") if isinstance(task_record.get("latest_run"), dict) else {},
        links,
    ):
        if isinstance(container, dict):
            candidate = pick_run_id_from_value(container)
            if candidate:
                return candidate
    for key in ("latest_run", "latest_run_json", "latest_run_path", "latest_run_file"):
        candidate = pick_run_id_from_value(links.get(key))
        if candidate:
            return candidate
    return ""


def build_plan(task_record: dict[str, Any], links: dict[str, Any]) -> dict[str, Any]:
    policy = task_record.get("resume_policy") or {}
    max_files = int(policy.get("max_bootstrap_files", 12))
    loaded = list(MINIMAL_FILES[:max_files])
    deferred = list(DEFERRED_FILES)
    session_renewal = task_record.get("session_renewal") if isinstance(task_record.get("session_renewal"), dict) else {}
    has_session_handoff = bool(
        session_renewal
        and session_renewal.get("status") == "handoff-written"
        and session_renewal.get("handoff_path")
    )
    if has_session_handoff and len(loaded) < max_files and SESSION_RENEWAL_HANDOFF_FILE not in loaded:
        loaded.append(SESSION_RENEWAL_HANDOFF_FILE)
    if len(MINIMAL_FILES) > max_files:
        deferred = MINIMAL_FILES[max_files:] + deferred
    return {
        "schema_version": "0.1",
        "global_task_no": str(task_record.get("global_task_no", "") or ""),
        "run_id": infer_run_id(task_record, links),
        "mode": "minimal+handoff" if has_session_handoff else "minimal",
        "max_bootstrap_files": max_files,
        "max_bootstrap_bytes": int(policy.get("max_bootstrap_bytes", 30000)),
        "loaded_files": loaded,
        "deferred_files": deferred,
        "forbidden_loads": FORBIDDEN_LOADS,
        "raw_evidence_loaded": False,
        "task_kb_full_loaded": False,
        "history_runs_loaded": False,
        "all_skill_docs_loaded": False,
        "session_renewal_handoff_loaded": has_session_handoff,
        "session_renewal_handoff": str(session_renewal.get("handoff_path", "")) if has_session_handoff else "",
        "estimated_bootstrap_bytes": 0,
        "next_on_demand_reads": [],
    }


def validate_plan(plan: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for key in (
        "schema_version",
        "global_task_no",
        "run_id",
        "estimated_bootstrap_bytes",
        "next_on_demand_reads",
    ):
        if key not in plan:
            problems.append(f"missing plan field: {key}")
    if plan.get("schema_version") != "0.1":
        problems.append("schema_version must be 0.1")
    if plan.get("mode") not in {"minimal", "minimal+handoff"}:
        problems.append("mode must be minimal or minimal+handoff")
    if "next_on_demand_reads" in plan and not isinstance(plan.get("next_on_demand_reads"), list):
        problems.append("next_on_demand_reads must be a list")
    loaded = plan.get("loaded_files", [])
    if not isinstance(loaded, list):
        problems.append("loaded_files must be a list")
        loaded = []
    allowed_loaded = [*MINIMAL_FILES, SESSION_RENEWAL_HANDOFF_FILE]
    extras = [item for item in loaded if item not in allowed_loaded]
    if extras:
        problems.append(f"loaded_files contains non-minimal files: {extras}")
    if plan.get("mode") == "minimal+handoff":
        if SESSION_RENEWAL_HANDOFF_FILE not in loaded:
            problems.append("minimal+handoff must load session-renewal-handoff.md")
        if plan.get("session_renewal_handoff_loaded") is not True:
            problems.append("minimal+handoff must set session_renewal_handoff_loaded")
    elif plan.get("session_renewal_handoff_loaded") not in {False, None}:
        problems.append("minimal mode must not set session_renewal_handoff_loaded")
    if len(loaded) > int(plan.get("max_bootstrap_files", 12)):
        problems.append("loaded_files exceeds max_bootstrap_files")
    for flag in ("raw_evidence_loaded", "task_kb_full_loaded", "history_runs_loaded", "all_skill_docs_loaded"):
        if plan.get(flag) is not False:
            problems.append(f"{flag} must be false")
    deferred = plan.get("deferred_files", [])
    for item in ("task-kb/facts.md", "evidence-manifest.md", "artifact-links.md"):
        if item not in deferred:
            problems.append(f"{item} must be deferred")
    forbidden = " ".join(str(item) for item in plan.get("forbidden_loads", []))
    for marker in ("raw logs", "screenshots", "trace payloads", "terminal transcript", "secret material"):
        if marker not in forbidden:
            problems.append(f"forbidden_loads missing {marker}")
    return problems


def cmd_plan(args: argparse.Namespace) -> int:
    task_record = read_json(Path(args.task_record))
    links = read_json(Path(args.links))
    return emit({"status": "PASS", "resume_load_plan": build_plan(task_record, links)})


def cmd_validate_plan(args: argparse.Namespace) -> int:
    plan = read_json(Path(args.plan))
    if "resume_load_plan" in plan:
        plan = plan["resume_load_plan"]
    problems = validate_plan(plan)
    return emit({"status": "FAIL" if problems else "PASS", "problems": problems}, 1 if problems else 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Context budgeter JSON tool")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--task-record", required=True)
    plan.add_argument("--links", required=True)
    plan.set_defaults(func=cmd_plan)
    validate = sub.add_parser("validate-plan")
    validate.add_argument("--plan", required=True)
    validate.set_defaults(func=cmd_validate_plan)
    try:
        args = parser.parse_args()
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return emit({"status": "FAIL", "reason": f"{type(exc).__name__}: {exc}"}, 1)


if __name__ == "__main__":
    raise SystemExit(main())
