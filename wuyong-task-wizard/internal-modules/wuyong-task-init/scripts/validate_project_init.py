#!/usr/bin/env python3
"""Focused project-init validator wrapper."""

from __future__ import annotations

import argparse
import sys

from task_init_lib import TaskInitError, normalize_project_root, stable_json, validate_project_init


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    try:
        result, exit_code = validate_project_init(
            normalize_project_root(args.project_root),
            strict=args.strict,
        )
    except TaskInitError as exc:
        result = {"status": "blocked", "reasonCode": exc.code, "message": exc.message}
        exit_code = exc.exit_code
    sys.stdout.write(stable_json(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
