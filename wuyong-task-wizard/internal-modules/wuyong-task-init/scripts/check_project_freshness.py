#!/usr/bin/env python3
"""Focused project-init freshness checker wrapper."""

from __future__ import annotations

import argparse
import sys

from task_init_lib import TaskInitError, freshness_report, normalize_project_root, stable_json


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    try:
        result, exit_code = freshness_report(normalize_project_root(args.project_root))
    except TaskInitError as exc:
        result = {"status": "blocked", "reasonCode": exc.code, "message": exc.message}
        exit_code = exc.exit_code
    sys.stdout.write(stable_json(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
