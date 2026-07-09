#!/usr/bin/env python3
"""SQLite-backed Task Queue Gate wrapper for wuyong-task-wizard.

This wrapper only reserves metadata from codexmgr SQLite. It never executes the
reserved task and never grants shell/git/browser/write/test/commit/push authority.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.services import runtime_db  # noqa: E402


def emit(data: dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--task-context-root", default=argparse.SUPPRESS)
    parser.add_argument("--codexmgr-db", "--database", dest="database_path", default=argparse.SUPPRESS)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Reserve codexmgr SQLite queued task for wizard Task Queue Gate")
    add_common(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db")
    p = sub.add_parser("reserve-next")
    add_common(p)
    p.add_argument("--process-id", required=True)
    p.add_argument("--role", default="worker")
    p.add_argument("--run-id", required=True)
    p.add_argument("--lease-ttl-seconds", type=int, default=1800)
    p = sub.add_parser("append")
    add_common(p)
    p.add_argument("--title", default="")
    p.add_argument("--description", required=True)
    p.add_argument("--priority", type=int, default=50)
    p.add_argument("--source", default="codexmgr")
    p.add_argument("--target-process-id", default="")
    p.add_argument("--target-role", default="")
    p.add_argument("--target-habit-mode", default="")
    p.add_argument("--task-no", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not hasattr(args, "task_context_root"):
        args.task_context_root = None
    if not hasattr(args, "database_path"):
        args.database_path = None
    common = {"task_context_root": args.task_context_root, "database_path": args.database_path}
    try:
        if args.command == "init-db":
            emit(runtime_db.init_db(**common))
        elif args.command == "reserve-next":
            emit(
                runtime_db.reserve_next(
                    **common,
                    process_id=args.process_id,
                    role=args.role,
                    run_id=args.run_id,
                    lease_ttl_seconds=args.lease_ttl_seconds,
                )
            )
        elif args.command == "append":
            emit(
                runtime_db.append_task(
                    **common,
                    title=args.title or args.description.splitlines()[0][:80],
                    description=args.description,
                    priority=args.priority,
                    source=args.source,
                    target_process_id=args.target_process_id or None,
                    target_role=args.target_role or None,
                    target_habit_mode=args.target_habit_mode or None,
                    task_no=args.task_no or None,
                )
            )
        else:
            raise ValueError(f"unknown command: {args.command}")
    except Exception as exc:  # noqa: BLE001
        emit({"status": "FAIL", "error_code": type(exc).__name__, "error": str(exc)})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
