#!/usr/bin/env python3
"""Read-only project detector for focused diagnostics."""

from __future__ import annotations

import argparse
import sys

from task_init_lib import (
    TaskInitError,
    detect_project,
    normalize_policy_list,
    normalize_project_root,
    stable_json,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--mode", choices=("existing-project", "greenfield-project"), default="existing-project")
    parser.add_argument("--allowed-path", action="append", default=[])
    parser.add_argument("--exclude-path", action="append", default=[])
    parser.add_argument("--no-touch-path", action="append", default=[])
    parser.add_argument("--unreadable-path", action="append", default=[])
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    try:
        result = detect_project(
            normalize_project_root(args.project_root),
            args.mode,
            normalize_policy_list(args.allowed_path, default=["."]),
            normalize_policy_list(args.exclude_path),
            normalize_policy_list(args.no_touch_path),
            normalize_policy_list(args.unreadable_path),
        )
        exit_code = 0
    except TaskInitError as exc:
        result = {"status": "blocked", "reasonCode": exc.code, "message": exc.message}
        exit_code = exc.exit_code
    sys.stdout.write(stable_json(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
