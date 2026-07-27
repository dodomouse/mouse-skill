#!/usr/bin/env python3
"""Safely merge only the task-init managed section in AGENTS.md."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from task_init_lib import (
    TaskInitError,
    apply_transaction,
    merge_agents_content,
    normalize_policy_list,
    normalize_project_root,
    read_utf8_preserving_bytes,
    stable_json,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--high-risk-path", action="append", default=[])
    parser.add_argument("--write-authorized", action="store_true")
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    try:
        root = normalize_project_root(args.project_root)
        agents_path = root / "AGENTS.md"
        existing = read_utf8_preserving_bytes(agents_path) if agents_path.exists() else ""
        merged, details = merge_agents_content(existing, normalize_policy_list(args.high_risk_path))
        changed = merged != existing
        if changed and not args.write_authorized:
            raise TaskInitError("agents_write_authorization_required", "AGENTS.md merge requires --write-authorized")
        written = apply_transaction(root, {"AGENTS.md": merged.encode("utf-8")}) if changed else []
        result = {
            "status": "pass" if written else "unchanged",
            "reasonCode": "managed_section_merged" if written else "already_current",
            "writtenFiles": written,
            "merge": details,
        }
        exit_code = 0
    except (TaskInitError, OSError, UnicodeError) as exc:
        if isinstance(exc, TaskInitError):
            code, message, exit_code = exc.code, exc.message, exc.exit_code
        else:
            code, message, exit_code = "agents_read_failed", str(exc), 4
        result = {"status": "blocked", "reasonCode": code, "message": message}
    sys.stdout.write(stable_json(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
