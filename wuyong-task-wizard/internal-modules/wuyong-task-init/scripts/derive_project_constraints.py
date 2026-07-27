#!/usr/bin/env python3
"""Preview project scope and verification suggestions without granting authority."""

from __future__ import annotations

import argparse
import sys

from task_init_lib import (
    TaskInitError,
    build_command_catalog,
    build_scope_policy,
    build_verification_profile,
    collect_project_files,
    detect_boundary_paths,
    normalize_policy_list,
    normalize_project_root,
    stable_json,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--allowed-path", action="append", default=[])
    parser.add_argument("--exclude-path", action="append", default=[])
    parser.add_argument("--no-touch-path", action="append", default=[])
    parser.add_argument("--unreadable-path", action="append", default=[])
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    try:
        root = normalize_project_root(args.project_root)
        allowed = normalize_policy_list(args.allowed_path, default=["."])
        excluded = normalize_policy_list(args.exclude_path)
        no_touch = normalize_policy_list(args.no_touch_path)
        unreadable = normalize_policy_list(args.unreadable_path)
        files = collect_project_files(root, allowed, excluded, no_touch, unreadable)
        catalog = build_command_catalog(root, files)
        boundaries = detect_boundary_paths(root, files, excluded)
        result = {
            "status": "proposal",
            "scopePolicy": build_scope_policy(boundaries, no_touch),
            "verificationProfile": build_verification_profile(root, files, catalog),
            "authority": "current task Scope Lock remains required",
        }
        exit_code = 0
    except TaskInitError as exc:
        result = {"status": "blocked", "reasonCode": exc.code, "message": exc.message}
        exit_code = exc.exit_code
    sys.stdout.write(stable_json(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
