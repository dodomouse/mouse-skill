#!/usr/bin/env python3

"""Verify factual writing has migrated away from wuyong-technical-writer."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
LEGACY_SKILL = "wuyong-technical-writer"
FACTUAL_ENGINE = "Factual Writing Engine"
WRITER_SYSTEM = "writer-system"
RETIRED_FICTION_SKILL = "wuyong-" + "novel" + "-writer"

ACTIVE_FILES_WITHOUT_LEGACY_NAME = (
    Path("README.md"),
    Path("WUYONG_SKILL_CLUSTER.md"),
    Path("skill-map.md"),
    Path("wuyong-task-wizard/references/internal-skill-coverage.md"),
)

LEGACY_ALIAS_FILES = (
    Path("wuyong-task-wizard/SKILL.md"),
    Path("docs/legacy/wuyong-technical-writer-migration.md"),
)

LEGACY_ROUTE_FILES = (
    Path("wuyong-task-wizard/references/routing-matrix.md"),
)


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)


def read_text(relative_path: Path) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def load_skill_versions_registry() -> dict[str, Any]:
    text = read_text(Path("wuyong-skill-versions.md"))
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not match:
        fail("wuyong-skill-versions.md does not contain a fenced JSON registry")
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        fail(f"wuyong-skill-versions.md registry JSON is invalid: {exc}")


def load_capability_registry() -> dict[str, Any]:
    return json.loads(read_text(Path("registry/wuyong-skill-capabilities.json")))


def registry_skill_names(registry: dict[str, Any]) -> list[str]:
    skills = registry.get("skills")
    if not isinstance(skills, list):
        fail("wuyong-skill-versions.md registry missing skills list")
    names: list[str] = []
    for item in skills:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            fail("wuyong-skill-versions.md registry has an invalid skill entry")
        names.append(item["name"])
    return names


def capability_skill_names(registry: dict[str, Any]) -> list[str]:
    skills = registry.get("skills")
    if isinstance(skills, dict):
        return sorted(skills)
    if isinstance(skills, list):
        names = [item.get("name") for item in skills if isinstance(item, dict)]
        if all(isinstance(name, str) for name in names):
            return sorted(names)
    fail("capability registry has an unsupported skills shape")


def assert_no_discoverable_legacy_skill() -> None:
    root_dir = ROOT / LEGACY_SKILL
    if root_dir.exists():
        fail(f"legacy skill directory still exists: {root_dir}")
    if (root_dir / "SKILL.md").exists():
        fail(f"legacy skill entrypoint still exists: {root_dir / 'SKILL.md'}")

    registry = load_skill_versions_registry()
    names = registry_skill_names(registry)
    if LEGACY_SKILL in names:
        fail(f"{LEGACY_SKILL} still appears in wuyong-skill-versions.md")
    expected_count = len(names)
    declared_count = registry.get("discoverable_skill_count")
    if declared_count != expected_count:
        fail(
            "discoverable_skill_count mismatch: "
            f"declared={declared_count!r}, actual={expected_count}"
        )
    capability_names = capability_skill_names(load_capability_registry())
    if LEGACY_SKILL in capability_names:
        fail(f"{LEGACY_SKILL} still appears in capability registry")
    if sorted(names) != capability_names:
        fail("capability registry skill names do not match version registry")

    retired_dir = ROOT / RETIRED_FICTION_SKILL
    if retired_dir.exists():
        fail(f"retired fiction skill directory still exists: {retired_dir}")
    if RETIRED_FICTION_SKILL in names:
        fail("retired fiction skill still appears in version registry")
    if RETIRED_FICTION_SKILL in capability_names:
        fail("retired fiction skill still appears in capability registry")


def assert_active_docs_do_not_keep_legacy_skill() -> None:
    for relative_path in ACTIVE_FILES_WITHOUT_LEGACY_NAME:
        text = read_text(relative_path)
        if LEGACY_SKILL in text:
            fail(f"{relative_path} still contains {LEGACY_SKILL}")


def assert_alias_docs_are_migration_only() -> None:
    for relative_path in LEGACY_ALIAS_FILES:
        text = read_text(relative_path)
        if LEGACY_SKILL not in text:
            fail(f"{relative_path} should document the legacy alias migration")
        lowered = text.lower()
        if "legacy alias" not in lowered:
            fail(f"{relative_path} must label {LEGACY_SKILL} as a legacy alias")
        if "discoverable skill" not in lowered or (
            "不得加载" not in text and "not be loaded" not in lowered
        ):
            fail(f"{relative_path} must state the legacy alias is not loaded as a skill")
        if WRITER_SYSTEM not in text or FACTUAL_ENGINE not in text:
            fail(f"{relative_path} must route factual writing to writer-system")
    for relative_path in LEGACY_ROUTE_FILES:
        text = read_text(relative_path)
        if LEGACY_SKILL in text:
            fail(f"{relative_path} must not reference the retired skill name directly")
        lowered = text.lower()
        if "legacy alias" not in lowered:
            fail(f"{relative_path} must document the legacy alias route behavior")
        if "discoverable skill" not in lowered or (
            "不得加载" not in text and "not be loaded" not in lowered
        ):
            fail(f"{relative_path} must state the legacy alias is not loaded as a skill")
        if WRITER_SYSTEM not in text or FACTUAL_ENGINE not in text:
            fail(f"{relative_path} must route factual writing to writer-system")


def assert_factual_route_is_writer_system_only() -> None:
    matrix = read_text(Path("wuyong-task-wizard/references/routing-matrix.md"))
    factual_line = next(
        (line for line in matrix.splitlines() if line.startswith("| `writing.factual`")),
        "",
    )
    if not factual_line:
        fail("routing matrix missing writing.factual row")
    if WRITER_SYSTEM not in factual_line or FACTUAL_ENGINE not in factual_line:
        fail("writing.factual row must route to writer-system / Factual Writing Engine")
    if LEGACY_SKILL in factual_line:
        fail("writing.factual row must not route to wuyong-technical-writer")


def main() -> int:
    assert_no_discoverable_legacy_skill()
    assert_active_docs_do_not_keep_legacy_skill()
    assert_alias_docs_are_migration_only()
    assert_factual_route_is_writer_system_only()
    print("PASS: writer-system migration selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
