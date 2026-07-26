#!/usr/bin/env python3
"""Regression checks for migrated internal modules and retired fiction routes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from wuyong_skill_sets import INTERNAL_MODULES


ROOT = Path(__file__).resolve().parent.parent
MIGRATED_INTERNAL_MODULES = INTERNAL_MODULES
RECENT_MIGRATED_OR_RETIRED_NAMES = (
    "wuyong-task-context",
    "wuyong-habit",
    "wuyong-habit-lite",
    "wuyong-habit-full",
    "wuyong-chrome-access",
    "wuyong-runtime-execution",
    "wuyong-novel-writer",
)
INTERNALIZED_VISIBLE_NAMES = (
    "wuyong-bugfix-discipline",
    "wuyong-change-impact-reviewer",
    "wuyong-diagnose-loop",
    "wuyong-external-capability-adapter",
    "wuyong-optimize-test",
    "wuyong-tdd-slice",
    "wuyong-verification-orchestrator",
)
MODULES_REQUIRING_LOAD_POLICY = (
    "wuyong-chrome-access",
    "wuyong-habit",
    "wuyong-habit-lite",
    "wuyong-habit-full",
    "wuyong-runtime-execution",
    "wuyong-task-context",
)


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8", errors="replace")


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
        fail(f"run_all_checks.py --help must import on default interpreter: {result.stderr.strip()}")


def assert_internal_module_installers_block_visible_install() -> None:
    for module in MIGRATED_INTERNAL_MODULES:
        module_dir = ROOT / "wuyong-task-wizard" / "internal-modules" / module
        if not module_dir.is_dir():
            fail(f"missing internal module directory: {module_dir}")
        for relative in (
            "scripts/install.sh",
            "scripts/linux/install.sh",
            "scripts/macos/install.sh",
            "scripts/install.ps1",
            "scripts/windows/install.ps1",
        ):
            installer = module_dir / relative
            if not installer.exists():
                continue
            text = installer.read_text(encoding="utf-8", errors="replace")
            if "INTERNAL_MODULE_INSTALL_BLOCKED" not in text:
                fail(f"{installer.relative_to(ROOT).as_posix()} must block visible skill installation")
            forbidden_markers = (
                ".agents",
                "AISKILL_SKILLS_ROOT",
                "CODEX_HOME",
                "Installed ",
                "cp -R",
                "ln -s",
                "Copy-Item",
                "New-Item -ItemType",
            )
            if any(marker in text for marker in forbidden_markers):
                fail(f"{installer.relative_to(ROOT).as_posix()} must not install internal modules to visible skill roots")


def assert_top_level_install_runs_migration_guard() -> None:
    for relative in ("install.sh", "platform/macos/install.sh", "platform/linux/install.sh"):
        text = read(relative)
        if "migrate_visible_skills.py" not in text:
            fail(f"{relative} must run migrated visible skill guard before installing discoverable skills")
    for relative in ("install.ps1", "platform/windows/install.ps1"):
        ps_text = read(relative)
        if "migrate_visible_skills.py" not in ps_text:
            fail(f"{relative} must run migrated visible skill guard before installing discoverable skills")


def assert_check_installed_reports_migrated_visible_skills() -> None:
    text = read("scripts/wuyong_skill_versions.py")
    if "migrate_visible_skills" not in text or "migrated visible skill" not in text:
        fail("wuyong_skill_versions.py --check-installed must report migrated visible skill leftovers")


def assert_internalized_visible_names_are_cleanup_targets() -> None:
    text = read("scripts/migrate_visible_skills.py")
    for name in INTERNALIZED_VISIBLE_NAMES:
        if name not in text:
            fail(f"visible-skill migration must clean internalized name: {name}")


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


def _write_managed_marker(path: Path, repository: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    marker = {
        "schema_version": "1.0",
        "repository": repository,
        "skill_name": path.name,
        "install_kind": "copy",
    }
    (path / ".aiskill-managed.json").write_text(json.dumps(marker, ensure_ascii=False), encoding="utf-8")


def _run_migration_cli(tmp: Path, *args: str) -> subprocess.CompletedProcess[str]:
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
    with tempfile.TemporaryDirectory(prefix="aiskill-migration-hardening-") as raw_tmp:
        tmp = Path(raw_tmp)
        user_root = tmp / "user-skills"
        user_root.mkdir(parents=True)
        linked_habit = user_root / "wuyong-habit"
        try:
            linked_habit.symlink_to(ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit", target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
            print(f"SKIP: repo-linked symlink scenario requires Windows symlink privilege: {exc}", file=sys.stderr)
        else:
            result = _run_migration_cli(tmp, "--apply", "--format", "json")
            if result.returncode != 0:
                fail(f"repo-linked migrated visible skill must be auto-removable: {result.stderr.strip()}")
            if linked_habit.exists() or linked_habit.is_symlink():
                fail("repo-linked wuyong-habit visible skill was not removed")

    with tempfile.TemporaryDirectory(prefix="aiskill-migration-hardening-") as raw_tmp:
        tmp = Path(raw_tmp)
        user_root = tmp / "user-skills"
        unknown_habit = user_root / "wuyong-habit"
        _write_minimal_skill(unknown_habit)
        result = _run_migration_cli(tmp, "--apply", "--format", "json")
        if result.returncode == 0:
            fail("manual-review migrated visible skill must block --apply with non-zero exit")
        if result.returncode != 2:
            fail(f"manual-review migrated visible skill must return exit 2, got {result.returncode}")
        if not unknown_habit.exists():
            fail("manual-review migrated visible skill must not be deleted")

    with tempfile.TemporaryDirectory(prefix="aiskill-migration-hardening-") as raw_tmp:
        tmp = Path(raw_tmp)
        user_root = tmp / "user-skills"
        copy_habit = user_root / "wuyong-habit"
        copy_internalized = user_root / "wuyong-optimize-test"
        _write_managed_marker(copy_habit, "dodomouse/aiskill")
        _write_managed_marker(copy_internalized, "dodomouse/aiskill")
        result = _run_migration_cli(tmp, "--apply", "--format", "json")
        if result.returncode != 0:
            fail(f"copy-installed migrated visible skill marker must be auto-removable: {result.stderr.strip()}")
        if copy_habit.exists():
            fail("copy-installed wuyong-habit with repository=dodomouse/aiskill was not removed")
        if copy_internalized.exists():
            fail("copy-installed internalized wuyong-optimize-test was not removed")

    with tempfile.TemporaryDirectory(prefix="aiskill-install-hardening-") as raw_tmp:
        tmp = Path(raw_tmp)
        user_root = tmp / "user-skills"
        unknown_habit = user_root / "wuyong-habit"
        _write_minimal_skill(unknown_habit)
        if os.name == "nt":
            installer_cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "install.ps1"]
            installer_label = "install.ps1"
        else:
            installer_cmd = ["bash", "install.sh"]
            installer_label = "install.sh"
        result = subprocess.run(
            installer_cmd,
            cwd=ROOT,
            env=_migration_env(tmp),
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if result.returncode == 0:
            fail(f"{installer_label} must stop when migrated visible skill guard requires manual review")
        if "MANUAL_REVIEW_REQUIRED" not in f"{result.stdout}\n{result.stderr}":
            fail(f"{installer_label} blocked migration must surface MANUAL_REVIEW_REQUIRED")


def assert_legacy_invocation_map_covers_recent_migrations() -> None:
    import json

    path = ROOT / "wuyong-task-wizard" / "internal-modules" / "legacy-invocation-map.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    mappings = data.get("mappings", [])
    by_name = {item.get("old_skill_name"): item for item in mappings if isinstance(item, dict)}
    for name in RECENT_MIGRATED_OR_RETIRED_NAMES:
        if name not in by_name:
            fail(f"legacy invocation map must cover migrated or retired visible skill: {name}")
        status = by_name[name].get("migration_status")
        if name == "wuyong-novel-writer":
            if status != "retired":
                fail("legacy invocation map must mark wuyong-novel-writer as retired")
        elif status != "migrated_to_internal_module":
            fail(f"legacy invocation map must mark {name} as migrated_to_internal_module")


def assert_internal_module_load_policy_is_not_blank() -> None:
    import json

    registry_path = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    modules = {item.get("module_id"): item for item in registry.get("modules", []) if isinstance(item, dict)}
    for module_id in MODULES_REQUIRING_LOAD_POLICY:
        module = modules.get(module_id)
        if not module:
            fail(f"internal module registry missing {module_id}")
        if not module.get("when_to_load"):
            fail(f"{module_id} must define when_to_load")
        if not module.get("when_not_to_load"):
            fail(f"{module_id} must define when_not_to_load")


def assert_retired_fiction_route_is_blocked() -> None:
    blocked_targets = (
        "wuyong-task-wizard/SKILL.md",
        "wuyong-task-wizard/references/routing-matrix.md",
        "wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py",
        "wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/context_load_plan.py",
    )
    for relative in blocked_targets:
        text = read(relative)
        if "novel-writing" in text:
            fail(f"{relative} must not expose retired novel-writing profile or route")
    profile = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-context-budgeter" / "profiles" / "context-policy" / "novel-writing.json"
    if profile.exists():
        fail("retired novel-writing context policy file must be removed")


def assert_migrated_paths_are_canonical() -> None:
    compiler = read("wuyong-workflow-runtime/scripts/workflow_pattern_compiler.py")
    if '"executor": "wuyong-runtime-execution/scripts/executor.py"' in compiler:
        fail("workflow compiler must not emit old root runtime-execution executor path")
    if "wuyong-task-wizard/internal-modules/wuyong-runtime-execution/scripts/executor.py" not in compiler:
        fail("workflow compiler must emit internal runtime-execution executor path")

    assembler = read("wuyong-task-wizard/supervisor/context_assembler.py")
    for module in ("wuyong-habit-lite", "wuyong-habit-full", "wuyong-task-context", "wuyong-task-playdown"):
        old = f'"{module}" / "SKILL.md"'
        if old in assembler:
            fail(f"context assembler must not read old root path for {module}")
    if "internal-modules" not in assembler or "MODULE.md" not in assembler:
        fail("context assembler must load migrated internal MODULE.md files")

    wizard = read("wuyong-task-wizard/SKILL.md")
    if "调用 `wuyong-runtime-foundation/scripts/init_project_runtime.py`" in wizard:
        fail("task-wizard docs must not use old runtime-foundation root path")


def main() -> int:
    assert_default_run_all_checks_imports()
    assert_internal_module_installers_block_visible_install()
    assert_top_level_install_runs_migration_guard()
    assert_check_installed_reports_migrated_visible_skills()
    assert_internalized_visible_names_are_cleanup_targets()
    assert_migration_guard_real_scenarios()
    assert_legacy_invocation_map_covers_recent_migrations()
    assert_internal_module_load_policy_is_not_blank()
    assert_retired_fiction_route_is_blocked()
    assert_migrated_paths_are_canonical()
    print("PASS: internal module migration hardening selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
