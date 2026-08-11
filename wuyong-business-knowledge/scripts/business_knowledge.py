#!/usr/bin/env python3
"""Public CLI for evidence-backed Business Knowledge."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import business_knowledge_core as core


ACTIONS = ("discover", "status", "plan", "next-research", "research", "update", "update-research", "render", "validate", "run")
SUCCESSFUL_EXECUTION_STATUSES = frozenset({"pass", "research_required", "partial"})


def exit_code_for_status(status: object) -> int:
    """Map knowledge lifecycle status to command execution success."""
    return 0 if isinstance(status, str) and status in SUCCESSFUL_EXECUTION_STATUSES else 2


class JsonParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        print(json.dumps({"status": "blocked", "reason": "invalid_arguments", "message": message}, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)


def parser() -> argparse.ArgumentParser:
    result = JsonParser(description="Build evidence-backed Business Knowledge from an existing Business Map")
    result.add_argument("action", choices=ACTIONS, nargs="?", default="run")
    result.add_argument("--business-map-root", type=Path)
    result.add_argument("--output-root", type=Path)
    result.add_argument("--format", choices=("json",), default="json")
    result.add_argument("--topic")
    result.add_argument("--refresh", action="store_true")
    result.add_argument(
        "--no-touch", action="append", type=Path, default=[],
        help="Repository-relative or absolute protected path supplied by the Wizard/caller; the output root must not be inside it.",
    )
    result.add_argument(
        "--web-evidence-file", type=Path,
        help="Host-produced JSON containing opened/fetched source records and source-linked claims; search snippets are rejected.",
    )
    return result


def execute(args: argparse.Namespace, *, project_root: Path | None = None) -> dict[str, Any]:
    # Path.cwd() is intentionally evaluated at execution time, never relative to
    # the installed skill or mouse-skill repository.
    resolution = core.resolve_all(
        project_root or Path.cwd(), args.business_map_root, args.output_root,
        no_touch_paths=args.no_touch,
    )
    action = args.action
    if action == "discover":
        return {**resolution.json(), "action": action}
    if action == "status":
        return core.status(resolution)
    if action == "plan":
        return core.plan(resolution, topic_filter=args.topic)
    if action == "next-research":
        return core.next_research(resolution, topic_filter=args.topic)
    if action == "research":
        return core.research(resolution, args.web_evidence_file, refresh=args.refresh, topic_filter=args.topic)
    if action in {"update", "update-research"}:
        return core.update(resolution, args.web_evidence_file, refresh=args.refresh, topic_filter=args.topic)
    if action == "render":
        return core.render(resolution)
    if action == "validate":
        return core.validate(resolution)
    if action == "run":
        return core.update(resolution, args.web_evidence_file, refresh=args.refresh, topic_filter=args.topic)
    raise AssertionError(action)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        result = execute(args)
    except core.KnowledgeError as exc:
        result = exc.result()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"status": "blocked", "reason": "invalid_data", "message": str(exc)}
    print(core.stable_json(result), end="")
    return exit_code_for_status(result.get("status"))


if __name__ == "__main__":
    raise SystemExit(main())
