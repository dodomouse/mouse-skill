#!/usr/bin/env python3
"""Non-interactive CLI for the wuyong-task-init internal module."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from task_init_lib import (
    TaskInitError,
    freshness_report,
    initialize_or_refresh,
    normalize_policy_list,
    normalize_project_root,
    normalize_relative_path,
    plan_project,
    stable_json,
    validate_project_init,
)


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise TaskInitError(
            "invalid_cli_arguments",
            message,
            details={"usage": self.format_usage().strip()},
            exit_code=4,
        )


def parser() -> argparse.ArgumentParser:
    cli = JsonArgumentParser(
        description="Initialize, refresh, or validate an Agent-ready project baseline."
    )
    subcommands = cli.add_subparsers(dest="command", required=True)

    def add_root(command: argparse.ArgumentParser) -> None:
        command.add_argument("--project-root", required=True)
        command.add_argument("--format", choices=("json",), default="json")

    def add_scan_policy(command: argparse.ArgumentParser, *, inherit_when_omitted: bool = False) -> None:
        command.add_argument(
            "--mode",
            choices=("existing-project", "greenfield-project"),
            default=None if inherit_when_omitted else "existing-project",
        )
        default = None if inherit_when_omitted else []
        command.add_argument("--allowed-path", action="append", default=default)
        command.add_argument("--exclude-path", action="append", default=default)
        command.add_argument("--no-touch-path", action="append", default=default)
        command.add_argument("--unreadable-path", action="append", default=default)

    def add_business_map(command: argparse.ArgumentParser, *, inherit_when_omitted: bool = False) -> None:
        command.add_argument(
            "--business-map-root",
            default=None if inherit_when_omitted else "docs/knowledge",
        )
        command.add_argument("--business-map-config")

    def add_deprecated_write_flags(command: argparse.ArgumentParser) -> None:
        help_text = "deprecated no-op: the current initialize/refresh instruction authorizes project-local output"
        command.add_argument("--write-authorized", action="store_true", help=help_text)
        command.add_argument("--agents-md-write-authorized", action="store_true", help=help_text)
        command.add_argument("--code-map-write-authorized", action="store_true", help=help_text)
        command.add_argument("--business-map-write-authorized", action="store_true", help=help_text)

    plan = subcommands.add_parser("plan", help="Produce a read-only initialization plan.")
    add_root(plan)
    add_scan_policy(plan)

    initialize = subcommands.add_parser("initialize", help="Initialize a project baseline.")
    add_root(initialize)
    add_scan_policy(initialize)
    add_deprecated_write_flags(initialize)
    add_business_map(initialize)

    refresh = subcommands.add_parser("refresh", help="Refresh an initialized project baseline.")
    add_root(refresh)
    add_scan_policy(refresh, inherit_when_omitted=True)
    add_business_map(refresh, inherit_when_omitted=True)
    refresh.add_argument(
        "--target",
        action="append",
        choices=(
            "project-profile",
            "code-map",
            "business-map",
            "command-catalog",
            "verification-profile",
            "freshness-record",
        ),
        default=[],
    )
    add_deprecated_write_flags(refresh)

    validate = subcommands.add_parser("validate", help="Validate project-init artifacts.")
    add_root(validate)
    validate.add_argument("--strict", action="store_true")

    freshness = subcommands.add_parser("freshness", help="Check project material freshness.")
    add_root(freshness)
    return cli


def normalized_scan_policy(args: argparse.Namespace) -> dict[str, list[str] | None]:
    def normalized(values: list[str] | None, *, default: list[str] | None = None) -> list[str] | None:
        if values is None:
            return None
        return normalize_policy_list(values, default=default)

    return {
        "allowed": normalized(args.allowed_path, default=["."]),
        "excluded": normalized(args.exclude_path),
        "no_touch": normalized(args.no_touch_path),
        "unreadable": normalized(args.unreadable_path),
    }


def dispatch(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    project_root = normalize_project_root(args.project_root)
    if args.command == "plan":
        return plan_project(
            project_root=project_root,
            mode=args.mode,
            **normalized_scan_policy(args),
        )
    if args.command in {"initialize", "refresh"}:
        return initialize_or_refresh(
            project_root=project_root,
            mode=args.mode,
            action=args.command,
            # The command is the authorization. These arguments remain in the
            # library signature only for source compatibility.
            project_write_authorized=True,
            agents_write_authorized=True,
            code_map_write_authorized=True,
            business_map_write_authorized=True,
            business_map_root=(
                normalize_relative_path(args.business_map_root, allow_dot=False)
                if args.business_map_root is not None
                else None
            ),
            business_map_config=(
                normalize_relative_path(args.business_map_config, allow_dot=False)
                if args.business_map_config
                else None
            ),
            targets=args.target if args.command == "refresh" else None,
            **normalized_scan_policy(args),
        )
    if args.command == "validate":
        return validate_project_init(project_root, strict=args.strict)
    if args.command == "freshness":
        return freshness_report(project_root)
    raise TaskInitError("unsupported_command", f"unsupported command: {args.command}", exit_code=4)


def main() -> int:
    try:
        args = parser().parse_args()
        result, exit_code = dispatch(args)
    except TaskInitError as exc:
        result = {
            "status": "blocked" if exc.exit_code in {2, 3} else "failed",
            "reasonCode": exc.code,
            "message": exc.message,
            "details": exc.details,
        }
        exit_code = exc.exit_code
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        result = {
            "status": "failed",
            "reasonCode": "unhandled_io_error",
            "message": str(exc),
        }
        exit_code = 4
    sys.stdout.buffer.write(stable_json(result).encode("utf-8"))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
