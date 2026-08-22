#!/usr/bin/env python3
"""Regression checks for consolidated internal modules and safe visible-skill cleanup."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from wuyong_skill_sets import DISCOVERABLE_SKILLS, INTERNAL_MODULES


ROOT = Path(__file__).resolve().parent.parent
PUBLIC_SKILLS = {
    "wuyong-task-wizard",
    "wuyong-task-resume",
    "wuyong-code-map",
    "wuyong-architecture",
    "wuyong-business-map",
    "wuyong-business-knowledge",
    "wuyong-workflow-runtime",
}
INTERNAL_MODULE_SET = {
    "wuyong-chrome-access",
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


def assert_registry_topology() -> None:
    if set(DISCOVERABLE_SKILLS) != PUBLIC_SKILLS:
        fail(f"discoverable skills mismatch: {sorted(DISCOVERABLE_SKILLS)}")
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


def assert_top_level_install_runs_migration_guard() -> None:
    for relative in (
        "install.sh",
        "platform/macos/install.sh",
        "platform/linux/install.sh",
        "install.ps1",
        "platform/windows/install.ps1",
    ):
        if "migrate_visible_skills.py" not in read(relative):
            fail(f"{relative} must run the visible-skill migration guard")


def assert_cleanup_sets_are_current() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    import migrate_visible_skills as migration

    if set(migration.RETIRED_VISIBLE_SKILLS) != RETIRED_VISIBLE_SKILLS:
        fail("retired visible skill cleanup set does not match the consolidated topology")
    if not INTERNALIZED_VISIBLE_SKILLS <= set(migration.INTERNALIZED_VISIBLE_SKILLS):
        missing = INTERNALIZED_VISIBLE_SKILLS - set(migration.INTERNALIZED_VISIBLE_SKILLS)
        fail(f"internalized visible cleanup set is missing: {sorted(missing)}")
    if PUBLIC_SKILLS & (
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
    assert_top_level_install_runs_migration_guard()
    assert_cleanup_sets_are_current()
    assert_migration_guard_real_scenarios()
    assert_legacy_aliases_are_data_only()
    assert_internal_module_load_policy()
    assert_runtime_packages_are_internal()
    print("PASS: internal module migration hardening selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
