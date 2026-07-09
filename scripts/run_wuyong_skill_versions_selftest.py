#!/usr/bin/env python3
"""Selftest for scripts/wuyong_skill_versions.py."""

from __future__ import annotations

import json
import subprocess
import sys

import wuyong_skill_versions


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def run_selftest() -> list[str]:
    problems: list[str] = []
    ok = wuyong_skill_versions.description_text_errors("ok", "中文描述 with code-map")
    assert_true(ok == [], f"expected valid mixed Chinese description, got {ok}", problems)

    no_chinese = wuyong_skill_versions.description_text_errors("ascii", "???????? code-map")
    assert_true(
        any("readable Chinese text" in item for item in no_chinese),
        f"expected readable Chinese error, got {no_chinese}",
        problems,
    )

    mojibake = wuyong_skill_versions.description_text_errors("mojibake", "中文??乱码")
    assert_true(
        any("question-mark mojibake" in item for item in mojibake),
        f"expected question-mark mojibake error, got {mojibake}",
        problems,
    )

    empty = wuyong_skill_versions.description_text_errors("empty", "")
    assert_true(
        any("missing non-empty Chinese description" in item for item in empty),
        f"expected missing description error, got {empty}",
        problems,
    )
    registry_names = [entry["name"] for entry in wuyong_skill_versions.skill_entries()]
    assert_true(
        wuyong_skill_versions.skill_names() == registry_names,
        "skill_names must preserve registry order",
        problems,
    )
    lines = subprocess.run(
        [sys.executable, "scripts/wuyong_skill_versions.py", "names", "--format", "lines"],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert_true(lines.returncode == 0, f"names --format lines failed: {lines.stderr}", problems)
    assert_true(
        lines.stdout.splitlines() == registry_names,
        f"names --format lines must preserve registry order, got {lines.stdout!r}",
        problems,
    )
    as_json = subprocess.run(
        [sys.executable, "scripts/wuyong_skill_versions.py", "names", "--format", "json"],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert_true(as_json.returncode == 0, f"names --format json failed: {as_json.stderr}", problems)
    try:
        json_names = json.loads(as_json.stdout)
    except json.JSONDecodeError as exc:
        problems.append(f"names --format json output is invalid JSON: {exc}")
    else:
        assert_true(json_names == registry_names, f"names --format json mismatch: {json_names}", problems)
    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL wuyong-skill-versions selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS wuyong-skill-versions selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
