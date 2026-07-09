#!/usr/bin/env python3
"""Run synthetic profile validation and prompt rendering selftests."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PROFILES_ROOT = ROOT / "profiles"
SELFTEST_ROOT = ROOT / "selftests" / "profiles"
REQUIRED_PROFILES_PATH = SELFTEST_ROOT / "required-profiles.txt"
FORBIDDEN_PATTERNS_PATH = SELFTEST_ROOT / "forbidden-patterns.txt"
VALIDATE_SCRIPT = ROOT / "scripts" / "validate_profile.py"
RENDER_SCRIPT = ROOT / "scripts" / "render_prompt_pack.py"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def configure_output_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")


def read_lines(path: Path) -> list[str]:
    return [
        line.strip()
        for line in read_text(path).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def run_command(args: list[str]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8:replace"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def forbidden_pattern_found(pattern: str, text: str) -> bool:
    if pattern == "sk-":
        return re.search(r"(?<![A-Za-z0-9_])sk-[A-Za-z0-9][A-Za-z0-9_-]+", text) is not None
    if pattern == "ghp_":
        return re.search(r"(?<![A-Za-z0-9_])ghp_[A-Za-z0-9][A-Za-z0-9_]+", text) is not None
    return pattern in text


def check_forbidden(label: str, text: str, forbidden_patterns: list[str], problems: list[str]) -> None:
    for pattern in forbidden_patterns:
        if forbidden_pattern_found(pattern, text):
            problems.append(f"{label}: forbidden pattern found: {pattern}")


def validate_profile(relative: str, problems: list[str]) -> bool:
    result = run_command([sys.executable, str(VALIDATE_SCRIPT), relative, "--format", "json"])
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip()
        problems.append(f"{relative}: validate_profile failed: {message}")
        return False
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        problems.append(f"{relative}: validate_profile returned invalid JSON: {exc}")
        return False
    if payload.get("status") != "PASS":
        problems.append(f"{relative}: validate_profile status is {payload.get('status')}")
        return False
    return True


def render_prompt(args: list[str], label: str, forbidden_patterns: list[str], problems: list[str]) -> bool:
    result = run_command([sys.executable, str(RENDER_SCRIPT), *args])
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip()
        problems.append(f"{label}: render failed: {message}")
        return False
    if "{{" in result.stdout or "}}" in result.stdout:
        problems.append(f"{label}: rendered prompt still contains unresolved placeholders")
    check_forbidden(label, result.stdout, forbidden_patterns, problems)
    return True


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    checked_profiles = 0
    checked_renders = 0

    for path in (
        PROFILES_ROOT / "README.md",
        PROFILES_ROOT / "schema.md",
        REQUIRED_PROFILES_PATH,
        FORBIDDEN_PATTERNS_PATH,
        VALIDATE_SCRIPT,
        RENDER_SCRIPT,
    ):
        if not path.exists():
            problems.append(f"missing required file: {path.relative_to(ROOT).as_posix()}")

    required_profiles = read_lines(REQUIRED_PROFILES_PATH) if REQUIRED_PROFILES_PATH.exists() else []
    forbidden_patterns = read_lines(FORBIDDEN_PATTERNS_PATH) if FORBIDDEN_PATTERNS_PATH.exists() else []

    for relative in required_profiles:
        path = ROOT / relative
        if not path.exists():
            problems.append(f"missing required profile: {relative}")
            continue
        checked_profiles += 1
        check_forbidden(relative, read_text(path), forbidden_patterns, problems)
        validate_profile(relative, problems)

    renders = [
        (
            "playdown-plan-only local profile",
            [
                "--name",
                "playdown-plan-only",
                "--profile",
                "profiles/examples/local-dry-run.example.json",
                "--var",
                "BIG_TASK=Synthetic plan-only task",
            ],
        ),
        (
            "closeout-sync local profile",
            [
                "--name",
                "closeout-sync",
                "--profile",
                "profiles/examples/local-dry-run.example.json",
                "--var",
                "COMPLETED_WORK=Synthetic feature completed",
                "--var",
                "CHANGED_FILES=README.md, src/example.py",
                "--var",
                "EVIDENCE_MANIFEST=/tmp/wuyong-synthetic/context/evidence-manifest.md",
                "--var",
                "SYNC_SCOPE=read-only proposal",
            ],
        ),
    ]
    for label, args in renders:
        checked_renders += 1
        render_prompt(args, label, forbidden_patterns, problems)

    return {
        "status": "FAIL" if problems else "PASS",
        "checked_profiles": checked_profiles,
        "checked_renders": checked_renders,
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"checked_profiles: {result['checked_profiles']}")
    print(f"checked_renders: {result['checked_renders']}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Wuyong profile selftests")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    result = run_selftest()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=True, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    configure_output_streams()
    raise SystemExit(main())
