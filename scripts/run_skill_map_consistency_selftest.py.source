#!/usr/bin/env python3

"""Verify skill-map.md stays aligned with registry sources of truth."""

from __future__ import annotations

import json
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SKILL_MAP = ROOT / "skill-map.md"
SKILL_VERSION_REGISTRY = ROOT / "wuyong-skill-versions.md"
INTERNAL_MODULE_REGISTRY = ROOT / "wuyong-task-wizard/internal-modules/registry.json"
LEGACY_SKILL = "wuyong-technical-writer"

REQUIRED_SOURCE_OF_TRUTH_MARKERS = (
    "source_of_truth: wuyong-skill-versions.md",
    "source_of_truth: wuyong-task-wizard/internal-modules/registry.json",
)

FORBIDDEN_MENU_PATTERNS = (
    re.compile(r"\bmenu item\s+[1-6]\b", re.I),
    re.compile(r"\bUser-facing route\b", re.I),
    re.compile(r"\bPublic route\b", re.I),
    re.compile(r"\bfixed menu\b", re.I),
    re.compile(r"启动\s*6\s*项主菜单"),
    re.compile(r"固定公开菜单"),
    re.compile(r"六项公开菜单"),
)


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_version_registry() -> dict[str, Any]:
    text = read_text(SKILL_VERSION_REGISTRY)
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not match:
        fail("wuyong-skill-versions.md does not contain a fenced JSON registry")
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        fail(f"wuyong-skill-versions.md registry JSON is invalid: {exc}")


def section(text: str, heading: str) -> str:
    marker = f"## {heading}"
    start = text.find(marker)
    if start < 0:
        fail(f"skill-map.md missing section: {heading}")
    content_start = text.find("\n", start)
    if content_start < 0:
        return ""
    next_heading = re.search(r"^##\s+", text[content_start + 1 :], re.M)
    if not next_heading:
        return text[content_start + 1 :]
    return text[content_start + 1 : content_start + 1 + next_heading.start()]


def clean_cell(value: str) -> str:
    value = value.strip()
    if value.startswith("`") and value.endswith("`") and len(value) >= 2:
        value = value[1:-1]
    return value.strip()


def is_separator_row(cells: list[str]) -> bool:
    return all(set(cell.replace(" ", "")) <= {"-", ":"} for cell in cells)


def table_rows(section_text: str, expected_columns: int) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in section_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [clean_cell(cell) for cell in stripped.strip("|").split("|")]
        if len(cells) < expected_columns:
            continue
        cells = cells[:expected_columns]
        if is_separator_row(cells):
            continue
        if cells[0].lower() in {"skill", "module", "internal route template"}:
            continue
        rows.append(cells)
    return rows


def expected_skill_versions() -> tuple[list[str], dict[str, str]]:
    registry = load_version_registry()
    skills = registry.get("skills")
    if not isinstance(skills, list):
        fail("wuyong-skill-versions.md registry missing skills list")
    declared_count = registry.get("installable_skill_count")
    if declared_count != len(skills):
        fail(
            "installable_skill_count mismatch: "
            f"declared={declared_count!r}, actual={len(skills)}"
        )
    names: list[str] = []
    versions: dict[str, str] = {}
    for item in skills:
        if not isinstance(item, dict):
            fail("wuyong-skill-versions.md registry has a non-object skill entry")
        name = item.get("name")
        version = item.get("version")
        if not isinstance(name, str) or not isinstance(version, str):
            fail("wuyong-skill-versions.md registry skill entries require name/version")
        names.append(name)
        versions[name] = version
    return names, versions


def expected_internal_modules() -> tuple[list[str], dict[str, dict[str, str]]]:
    registry = json.loads(read_text(INTERNAL_MODULE_REGISTRY))
    modules = registry.get("modules")
    if not isinstance(modules, list):
        fail("internal module registry missing modules list")
    declared_count = registry.get("internal_module_count")
    if declared_count != len(modules):
        fail(
            "internal_module_count mismatch: "
            f"declared={declared_count!r}, actual={len(modules)}"
        )
    names: list[str] = []
    expected: dict[str, dict[str, str]] = {}
    for module in modules:
        if not isinstance(module, dict):
            fail("internal module registry has a non-object module entry")
        module_id = module.get("module_id")
        version = module.get("version")
        role = module.get("role")
        entry = module.get("entry")
        if not all(isinstance(value, str) for value in (module_id, version, role, entry)):
            fail("internal module registry entries require module_id/version/role/entry")
        names.append(module_id)
        expected[module_id] = {
            "version": version,
            "role": role,
            "entry": entry,
        }
    return names, expected


def assert_source_of_truth_markers(text: str) -> None:
    for marker in REQUIRED_SOURCE_OF_TRUTH_MARKERS:
        if marker not in text:
            fail(f"skill-map.md missing source marker: {marker}")


def assert_generated_projection(text: str) -> None:
    generator_path = ROOT / "scripts" / "build_skill_map.py"
    spec = importlib.util.spec_from_file_location("_wuyong_skill_map_generator", generator_path)
    if spec is None or spec.loader is None:
        fail("skill-map generator is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.render() != text:
        fail("skill-map.md differs from scripts/build_skill_map.py output")


def assert_no_legacy_or_menu_drift(text: str) -> None:
    if LEGACY_SKILL in text:
        fail(f"skill-map.md must not contain retired discoverable skill: {LEGACY_SKILL}")
    for pattern in FORBIDDEN_MENU_PATTERNS:
        match = pattern.search(text)
        if match:
            fail(f"skill-map.md contains retired menu wording: {match.group(0)!r}")


def assert_public_installable_skill_inventory(text: str) -> None:
    expected_order, _expected_versions = expected_skill_versions()
    rows = table_rows(section(text, f"Public/installable Skills ({len(expected_order)})"), 2)
    actual_order = [row[0] for row in rows]
    if actual_order != expected_order:
        fail(
            "Public/installable order/names mismatch: "
            f"expected={expected_order!r}, actual={actual_order!r}"
        )


def assert_internal_module_inventory(text: str) -> None:
    expected_order, _expected_modules = expected_internal_modules()
    rows = table_rows(section(text, f"Registered internal modules ({len(expected_order)})"), 2)
    actual_order = [row[0] for row in rows]
    if actual_order != expected_order:
        fail(
            "Registered internal module order/names mismatch: "
            f"expected={expected_order!r}, actual={actual_order!r}"
        )


def main() -> int:
    text = read_text(SKILL_MAP)
    assert_source_of_truth_markers(text)
    assert_generated_projection(text)
    assert_no_legacy_or_menu_drift(text)
    assert_public_installable_skill_inventory(text)
    assert_internal_module_inventory(text)
    print("PASS: skill-map consistency selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
