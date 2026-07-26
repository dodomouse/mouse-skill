#!/usr/bin/env python3
"""Register habit-enabled Codex processes with local codexmgr SQLite."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.services import runtime_db  # noqa: E402


HABIT_PROFILE_BY_MODE = {
    "wuyong-habit": "lite",
    "lite": "lite",
    "full": "full",
    "ultra": "ultra",
    "wuyong-habit-lite": "lite",
    "wuyong-habit-full": "full",
    "wuyong-habit-ultra": "ultra",
}


def resolve_habit_request(mode: str, profile: str = "") -> dict[str, Any]:
    requested = str(mode or "").strip().lower().removeprefix("$")
    resolved_profile = str(profile or "").strip().lower() or HABIT_PROFILE_BY_MODE.get(requested, "")
    if resolved_profile not in {"lite", "full", "ultra"}:
        raise ValueError(f"unknown habit mode: {mode}")
    return {
        "canonical_habit_skill": "wuyong-habit",
        "habit_profile": resolved_profile,
        "requested_skill": requested,
        "habit_mode": f"wuyong-habit-{resolved_profile}",
        "legacy_alias_used": requested != "wuyong-habit",
    }


def emit(data: dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Best-effort codexmgr registration for habit runtime")
    parser.add_argument("--task-context-root", default=None)
    parser.add_argument("--codexmgr-db", "--database", dest="database_path", default=None)
    parser.add_argument(
        "--habit-mode",
        choices=("wuyong-habit", "lite", "full", "ultra", "wuyong-habit-lite", "wuyong-habit-full", "wuyong-habit-ultra"),
        required=True,
    )
    parser.add_argument("--habit-profile", choices=("lite", "full", "ultra"), default="")
    parser.add_argument("--role", default="worker")
    parser.add_argument("--cwd", default="")
    parser.add_argument("--process-name", "--display-name", dest="process_name", default=os.environ.get("WUYONG_CODEX_PROCESS_NAME", ""))
    parser.add_argument("--wizard-enabled", type=int, default=0)
    parser.add_argument("--supervisor-enabled", type=int, default=0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    resolution = resolve_habit_request(args.habit_mode, args.habit_profile)
    normalized_mode = resolution["habit_mode"]
    process_name = str(args.process_name or "").strip()
    try:
        registered = runtime_db.register_process(
            task_context_root=args.task_context_root,
            database_path=args.database_path,
            role=args.role,
            wizard_enabled=bool(args.wizard_enabled),
            habit_enabled=True,
            habit_mode=normalized_mode,
            supervisor_enabled=bool(args.supervisor_enabled),
            cwd=args.cwd or None,
            display_name=process_name or None,
        )
        emit(
            {
                "codexmgr_connection_required": True,
                "codexmgr_connection_status": "connected",
                "codex_process_name_status": "confirmed" if process_name else "not_required",
                "codex_process_name": process_name,
                "canonical_habit_skill": resolution["canonical_habit_skill"],
                "habit_profile": resolution["habit_profile"],
                "requested_skill": resolution["requested_skill"],
                "legacy_alias_used": resolution["legacy_alias_used"],
                "habit_mode": normalized_mode,
                "process_id": registered["process_id"],
                "process_no": registered["process_no"],
                "agent_floor": None,
                "delegation_mode": "single_agent_fallback",
                "fixed_agent_target_status": "not_applicable",
                "database": registered["database"],
            }
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        emit(
            {
                "codexmgr_connection_required": True,
                "codexmgr_connection_status": "blocked",
                "codex_process_name_status": "confirmed" if process_name else "not_required",
                "codex_process_name": process_name,
                "canonical_habit_skill": resolution["canonical_habit_skill"],
                "habit_profile": resolution["habit_profile"],
                "requested_skill": resolution["requested_skill"],
                "legacy_alias_used": resolution["legacy_alias_used"],
                "habit_mode": normalized_mode,
                "process_id": "",
                "agent_floor": None,
                "delegation_mode": "single_agent_fallback",
                "fixed_agent_target_status": "not_applicable",
                "blocked_reason": f"{type(exc).__name__}: {exc}",
            }
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
