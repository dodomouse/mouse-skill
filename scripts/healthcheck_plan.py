#!/usr/bin/env python3
"""Deterministic healthcheck command planner for wuyong-task-wizard."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


HEALTHCHECK_MODES = ("quick", "current-install", "full", "full-install")
SUPPORTED_PLATFORMS = ("macos", "linux", "windows")
FORBIDDEN_FRAGMENTS = ("git push", "git commit", "git reset", "git clean", "rm -rf")


def python_argv(platform_name: str) -> list[str]:
    if platform_name == "windows":
        return ["py", "-3"]
    return ["python3"]


def detect_platform(value: str | None = None) -> str:
    if value:
        normalized = value.strip().lower()
        if normalized in SUPPORTED_PLATFORMS:
            return normalized
        raise ValueError(f"unsupported platform: {value}")
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform.startswith("win"):
        return "windows"
    raise ValueError(f"unsupported platform: {sys.platform}")


def validate_healthcheck_mode(mode: str | None) -> str | None:
    if mode is None:
        return None
    if mode not in HEALTHCHECK_MODES:
        raise ValueError(f"invalid healthcheck mode: {mode}")
    return mode


def command_safe(argv: list[str]) -> bool:
    rendered = " ".join(argv).lower()
    return not any(fragment in rendered for fragment in FORBIDDEN_FRAGMENTS)


def plan_healthcheck(mode: str, platform_name: str | None = None, format_json: bool = True) -> dict[str, Any]:
    validate_healthcheck_mode(mode)
    platform_value = detect_platform(platform_name)
    py = python_argv(platform_value)
    argv = [*py, "scripts/run_all_checks.py", "--mode", mode]
    if format_json:
        argv.extend(["--format", "json", "--summary-only"])
    commands = [{"name": f"run-all-checks-{mode}", "argv": argv, "safe": command_safe(argv)}]
    return {
        "mode": mode,
        "platform": platform_value,
        "commands": commands,
        "forbidden_fragments": list(FORBIDDEN_FRAGMENTS),
    }


def assert_plan_safe(plan: dict[str, Any]) -> None:
    for command in plan.get("commands", []):
        argv = [str(item) for item in command.get("argv", [])]
        if not command_safe(argv) or command.get("safe") is not True:
            raise ValueError(f"unsafe healthcheck command: {' '.join(argv)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan deterministic Wuyong healthcheck commands")
    parser.add_argument("--mode", choices=HEALTHCHECK_MODES, required=True)
    parser.add_argument("--platform", choices=SUPPORTED_PLATFORMS, default=None)
    parser.add_argument("--no-json", action="store_true")
    args = parser.parse_args()
    plan = plan_healthcheck(args.mode, args.platform, format_json=not args.no_json)
    print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
