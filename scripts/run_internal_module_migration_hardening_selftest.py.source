#!/usr/bin/env python3
"""Regression checks for consolidated internal modules and safe visible-skill cleanup."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from wuyong_skill_sets import (
    DISCOVERABLE_SKILLS as LEGACY_PUBLIC_INSTALLABLE_SKILLS,
    INTERNAL_MODULES,
)


ROOT = Path(__file__).resolve().parent.parent
VERSION_REGISTRY = ROOT / "wuyong-skill-versions.md"
INTERNAL_MODULE_SET = {
    "wuyong-diagram-designer",
    "wuyong-policy-enforcer",
    "wuyong-verification-gate",
    "wuyong-task-context",
    "wuyong-task-init",
    "wuyong-artifact-provenance",
    "wuyong-skill-maintenance",
}
NORMALIZATION_ALIASES = {
    "wuyong-habit-ultra",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-loop-task",
}
RETIRED_VISIBLE_SKILLS = {
    "wuyong-answer-html",
    "wuyong-check-version",
    "wuyong-habit-ultra",
    "wuyong-loop-task",
    "wuyong-novel-writer",
}
INTERNALIZED_VISIBLE_SKILLS = {
    "wuyong-ci-adapter",
    "wuyong-closeout-sync",
    "wuyong-codereview",
    "wuyong-context-budgeter",
    "wuyong-correction-memory",
    "wuyong-environment-doctor",
    "wuyong-evidence-guardian",
    "wuyong-external-reference-intake",
    "wuyong-frontend-business-map",
    "wuyong-habit",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-hmex-intake",
    "wuyong-interface-designer",
    "wuyong-knowledge-distiller",
    "wuyong-knowledge-router",
    "wuyong-operation-guardrails",
    "wuyong-runtime-execution",
    "wuyong-runtime-foundation",
    "wuyong-runtime-trace",
    "wuyong-skill-auditor",
    "wuyong-slice-contract",
    "wuyong-task-playdown",
    "wuyong-testcase-normalizer",
    "wuyong-vertical-slice-planner",
}


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8", errors="replace")


def public_installable_skills() -> set[str]:
    text = VERSION_REGISTRY.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match is None:
        fail("wuyong-skill-versions.md missing fenced JSON registry")
    registry = json.loads(match.group(1))
    rows = registry.get("skills")
    if (
        registry.get("registry_scope") != "public_installable_skills"
        or not isinstance(rows, list)
    ):
        fail("public/installable skill registry contract is invalid")
    names = {
        str(item.get("name") or "")
        for item in rows
        if isinstance(item, dict)
    }
    if "" in names or len(names) != len(rows):
        fail("public/installable skill names must be non-empty and unique")
    if registry.get("installable_skill_count") != len(names):
        fail("installable_skill_count does not match the canonical rows")
    return names


def assert_registry_topology() -> None:
    expected_public = public_installable_skills()
    if set(LEGACY_PUBLIC_INSTALLABLE_SKILLS) != expected_public:
        fail(
            "legacy public/installable projection mismatch: "
            f"expected={sorted(expected_public)}, "
            f"actual={sorted(LEGACY_PUBLIC_INSTALLABLE_SKILLS)}"
        )
    if set(INTERNAL_MODULES) != INTERNAL_MODULE_SET:
        fail(f"internal modules mismatch: {sorted(INTERNAL_MODULES)}")


def assert_default_run_all_checks_imports() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/run_all_checks.py", "--help"],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        fail(f"run_all_checks.py --help failed: {result.stderr.strip()}")


def assert_install_transaction_owns_migration_guard() -> None:
    for relative, platform_markers in (
        ("install.sh", ("platform/linux/install.sh", "platform/macos/install.sh")),
        ("install.ps1", ('"platform"', '"windows"', '"install.ps1"')),
    ):
        installer = read(relative).replace("\\", "/")
        if not all(marker in installer for marker in platform_markers):
            fail(f"{relative} must delegate to a platform installer before repository writes")

    for relative in (
        "platform/macos/install.sh",
        "platform/linux/install.sh",
        "platform/windows/install.ps1",
    ):
        installer = read(relative)
        if "provider_manager.py" not in installer or "migrate_visible_skills.py" not in installer:
            fail(f"{relative} must route standard installation and compatibility cleanup through canonical owners")

    manager = read("scripts/provider_manager.py")
    for marker in ("_load_visible_skill_migration", ".migration-plan.json", "migrated_visible_skills"):
        if marker not in manager:
            fail("provider_manager.py must include visible-Skill migration in its Skill transaction")


def assert_cleanup_sets_are_current() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    import migrate_visible_skills as migration

    if set(migration.RETIRED_VISIBLE_SKILLS) != RETIRED_VISIBLE_SKILLS:
        fail("retired visible skill cleanup set does not match the consolidated topology")
    if not INTERNALIZED_VISIBLE_SKILLS <= set(migration.INTERNALIZED_VISIBLE_SKILLS):
        missing = INTERNALIZED_VISIBLE_SKILLS - set(migration.INTERNALIZED_VISIBLE_SKILLS)
        fail(f"internalized visible cleanup set is missing: {sorted(missing)}")
    if public_installable_skills() & (
        set(migration.RETIRED_VISIBLE_SKILLS) | set(migration.INTERNALIZED_VISIBLE_SKILLS)
    ):
        fail("retained public skills must not be cleanup targets")


def _migration_env(tmp: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["AISKILL_SKILLS_ROOT"] = str(tmp / "user-skills")
    env["CODEX_HOME"] = str(tmp / "codex-home")
    env["HOME"] = str(tmp / "home")
    env["USERPROFILE"] = str(tmp / "profile")
    return env


def _write_minimal_skill(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text("---\nname: fixture\n---\n", encoding="utf-8")


def _write_managed_marker(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    marker = {
        "schema_version": "1.0",
        "repository": "dodomouse/aiskill",
        "skill_name": path.name,
        "install_kind": "copy",
    }
    (path / ".aiskill-managed.json").write_text(
        json.dumps(marker, ensure_ascii=False), encoding="utf-8"
    )


def _run_migration(tmp: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/migrate_visible_skills.py", *args],
        cwd=ROOT,
        env=_migration_env(tmp),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def assert_migration_guard_real_scenarios() -> None:
    with tempfile.TemporaryDirectory(prefix="skill-cleanup-unknown-") as raw:
        tmp = Path(raw)
        unknown = tmp / "user-skills" / "wuyong-habit-ultra"
        _write_minimal_skill(unknown)
        result = _run_migration(tmp, "--apply", "--format", "json")
        if result.returncode != 2 or not unknown.exists():
            fail("unowned retired skill must require manual review without deletion")

    with tempfile.TemporaryDirectory(prefix="skill-cleanup-managed-") as raw:
        tmp = Path(raw)
        managed_alias = tmp / "user-skills" / "wuyong-loop-task"
        managed_module = tmp / "user-skills" / "wuyong-context-budgeter"
        _write_managed_marker(managed_alias)
        _write_managed_marker(managed_module)
        result = _run_migration(tmp, "--apply", "--format", "json")
        if result.returncode != 0:
            fail(f"repo-managed retired skills were not removable: {result.stderr.strip()}")
        if managed_alias.exists() or managed_module.exists():
            fail("repo-managed retired visible skill was not removed")


def assert_legacy_aliases_are_data_only() -> None:
    path = ROOT / "wuyong-task-wizard" / "internal-modules" / "legacy-invocation-map.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    aliases = data.get("legacy_aliases", {})
    if not NORMALIZATION_ALIASES <= set(aliases):
        fail("legacy alias map does not cover the four supported aliases")
    if data.get("telemetry") != "none":
        fail("legacy aliases must be telemetry-free")
    if not data.get("deprecation", {}).get("review_after"):
        fail("legacy aliases need a review/removal date")
    for name in NORMALIZATION_ALIASES:
        record = aliases[name]
        if record.get("normalized_to") != "wuyong-task-wizard":
            fail(f"{name}: alias must normalize to the Wizard")
        if record.get("load_components") != []:
            fail(f"{name}: alias must not load an old module")
        if record.get("create_runtime_artifact") is not False:
            fail(f"{name}: alias must not create runtime state while normalizing")


def assert_internal_module_load_policy() -> None:
    registry_path = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    modules = {
        item.get("module_id"): item
        for item in registry.get("modules", [])
        if isinstance(item, dict)
    }
    for module_id in INTERNAL_MODULE_SET:
        record = modules.get(module_id)
        if record is None:
            fail(f"internal module registry missing {module_id}")
        if record.get("public_discoverable") is not False:
            fail(f"{module_id} must stay internal")
        if not any(isinstance(item, str) and item for item in record.get("when_to_load", [])):
            fail(f"{module_id} must define a nonblank lazy-load policy")
        if not any(isinstance(item, str) and item for item in record.get("when_not_to_load", [])):
            fail(f"{module_id} must define a nonblank negative load policy")


def assert_runtime_packages_are_internal() -> None:
    foundation = ROOT / "wuyong-task-wizard" / "internal-runtime" / "foundation"
    execution = ROOT / "wuyong-task-wizard" / "internal-runtime" / "execution-adapter"
    for path in (foundation, execution):
        if not path.is_dir():
            fail(f"missing deterministic internal runtime package: {path.relative_to(ROOT)}")
        if path.name in INTERNAL_MODULES:
            fail(f"internal runtime package became a routed module: {path.name}")


def main() -> int:
    assert_registry_topology()
    assert_default_run_all_checks_imports()
    assert_install_transaction_owns_migration_guard()
    assert_cleanup_sets_are_current()
    assert_migration_guard_real_scenarios()
    assert_legacy_aliases_are_data_only()
    assert_internal_module_load_policy()
    assert_runtime_packages_are_internal()
    print("PASS: internal module migration hardening selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
