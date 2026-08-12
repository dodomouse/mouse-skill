#!/usr/bin/env python3
"""Selftest that public/installable skill consumers use the registry source of truth."""

from __future__ import annotations

import re
from pathlib import Path

import wuyong_skill_sets
import wuyong_skill_versions


ROOT = Path(__file__).resolve().parent.parent


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def root_installer_paths() -> tuple[str, ...]:
    return (
        "platform/macos/install.sh",
        "platform/linux/install.sh",
        "platform/windows/install.ps1",
    )


def assert_not_hardcoded_registry_names_or_count(relative: str, text: str, registry_names: tuple[str, ...], problems: list[str]) -> None:
    hardcoded_counts = re.findall(r"Installed\s+\d+\s+repo-managed", text)
    assert_true(
        not hardcoded_counts,
        f"{relative} must not hard-code installed skill count: {hardcoded_counts}",
        problems,
    )
    hardcoded_names = [name for name in registry_names if re.search(rf"['\"]{re.escape(name)}['\"]", text)]
    assert_true(
        not hardcoded_names,
        f"{relative} must not hard-code registry skill names: {hardcoded_names}",
        problems,
    )


def run_selftest() -> list[str]:
    problems: list[str] = []
    registry_names = wuyong_skill_versions.skill_names()
    assert_true(registry_names, "registry names must not be empty", problems)
    assert_true(
        tuple(registry_names) == tuple(wuyong_skill_sets.PUBLIC_INSTALLABLE_SKILLS),
        "wuyong_skill_sets.PUBLIC_INSTALLABLE_SKILLS must come from registry order",
        problems,
    )
    skill_sets_text = read("scripts/wuyong_skill_sets.py")
    assert_true(
        "PUBLIC_INSTALLABLE_SKILLS = tuple(skill_names())" in skill_sets_text
        and "DISCOVERABLE_SKILLS = PUBLIC_INSTALLABLE_SKILLS" in skill_sets_text,
        "public/installable inventory must use wuyong_skill_versions.skill_names() with a compatibility alias",
        problems,
    )

    for relative in root_installer_paths():
        text = read(relative)
        assert_true(
            "wuyong_skill_versions.py" in text and "names" in text,
            f"{relative} must read discoverable names from wuyong_skill_versions.py",
            problems,
        )
        assert_not_hardcoded_registry_names_or_count(relative, text, registry_names, problems)

    posix_required = (
        "resolve_python3()",
        "for candidate in python3 python",
        'command -v "$candidate"',
        "sys.version_info.major >= 3",
        "return 127",
        'python_cmd="$(resolve_python3)" || exit $?',
        "names --format lines",
        "installed_count",
    )
    for relative in ("platform/macos/install.sh", "platform/linux/install.sh"):
        text = read(relative)
        for marker in posix_required:
            assert_true(marker in text, f"{relative} missing registry installer marker {marker}", problems)

    windows_text = read("platform/windows/install.ps1")
    for marker in (
        "function Resolve-Python3Command",
        "function Invoke-Python3",
        "function Invoke-Python3Output",
        "function Get-DiscoverableSkills",
        "sys.version_info.major >= 3",
        "names",
        "--format",
        "json",
        "-join [Environment]::NewLine",
        "$discoverableSkills.Count",
    ):
        assert_true(marker in windows_text, f"platform/windows/install.ps1 missing {marker}", problems)
    assert_true(
        windows_text.count("function Resolve-Python3Command") == 1,
        "platform/windows/install.ps1 must define exactly one Python 3 resolver",
        problems,
    )
    assert_true(
        windows_text.count("Resolve-Python3Command") == 3,
        "platform/windows/install.ps1 resolver must be used only by the two Python invoke helpers",
        problems,
    )
    resolver_text = windows_text.split("function Invoke-Python3", 1)[0]
    invoke_text = windows_text.split("function Invoke-Python3", 1)[1]
    assert_true(
        "Get-Command py" in resolver_text and "Get-Command $commandName" in resolver_text,
        "platform/windows/install.ps1 resolver must own Python command discovery",
        problems,
    )
    assert_true(
        "Get-Command py" not in invoke_text and "Get-Command python" not in invoke_text,
        "platform/windows/install.ps1 invoke helpers must not duplicate Python command discovery",
        problems,
    )
    assert_true(
        "2> $stderrPath" in windows_text and "2>&1" not in windows_text.split("function Invoke-Python3Output", 1)[1],
        "platform/windows/install.ps1 Invoke-Python3Output must keep stderr out of JSON stdout",
        problems,
    )
    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL discoverable skill source selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS discoverable skill source selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
