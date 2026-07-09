#!/usr/bin/env python3
"""Selftest safe visible skill migration cleanup rules."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import migrate_visible_skills


ROOT = Path(__file__).resolve().parent.parent


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def write_skill_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text("---\nname: test\n---\n", encoding="utf-8")


def write_managed_marker(path: Path, repository: str = "aiskill") -> None:
    path.mkdir(parents=True, exist_ok=True)
    marker = {
        "schema_version": "1.0",
        "repository": repository,
        "skill_name": path.name,
        "install_kind": "copy",
        "source_path": str(ROOT / path.name),
    }
    (path / ".aiskill-managed.json").write_text(json.dumps(marker), encoding="utf-8")


def powershell_executable() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


def try_create_repo_link(link: Path, target: Path) -> bool:
    try:
        link.symlink_to(target, target_is_directory=True)
        return True
    except OSError:
        pass

    if os.name != "nt":
        return False
    powershell = powershell_executable()
    if powershell is None:
        return False
    result = subprocess.run(
        [
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            f"New-Item -ItemType Junction -Path '{link}' -Target '{target}' | Out-Null",
        ],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def action_for(result: dict[str, object], path: Path) -> dict[str, object]:
    for item in result["actions"]:  # type: ignore[index]
        if Path(str(item["path"])).resolve(strict=False) == path.resolve(strict=False):  # type: ignore[index]
            return item  # type: ignore[return-value]
    raise AssertionError(f"missing action for {path}")


def run_with_env(tmp: Path, apply: bool) -> dict[str, object]:
    old_env = os.environ.copy()
    try:
        os.environ["AISKILL_SKILLS_ROOT"] = str(tmp / "user-skills")
        os.environ["CODEX_HOME"] = str(tmp / "codex-home")
        os.environ["HOME"] = str(tmp / "home")
        os.environ["USERPROFILE"] = str(tmp / "profile")
        return migrate_visible_skills.run(apply=apply)
    finally:
        os.environ.clear()
        os.environ.update(old_env)


def run_cli_with_env(tmp: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["AISKILL_SKILLS_ROOT"] = str(tmp / "user-skills")
    env["CODEX_HOME"] = str(tmp / "codex-home")
    env["HOME"] = str(tmp / "home")
    env["USERPROFILE"] = str(tmp / "profile")
    return subprocess.run(
        [sys.executable, "scripts/migrate_visible_skills.py", *args],
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="aiskill-migrate-visible-") as raw_tmp:
        tmp = Path(raw_tmp)
        user_root = tmp / "user-skills"
        codex_root = tmp / "codex-home" / "skills"
        user_root.mkdir(parents=True)
        codex_root.mkdir(parents=True)

        retained_user = user_root / "wuyong-task-wizard"
        retained_codex = codex_root / "wuyong-task-wizard"
        unknown_internal = user_root / "wuyong-bugfix-discipline"
        managed_internal = user_root / "wuyong-policy-enforcer"
        copy_installed_internal = user_root / "wuyong-habit"
        third_party = user_root / "wuyong-third-party-custom"
        linked_internal = user_root / "wuyong-ci-adapter"
        managed_retired = user_root / "wuyong-novel-writer"

        write_skill_dir(retained_user)
        write_skill_dir(retained_codex)
        write_skill_dir(unknown_internal)
        write_managed_marker(managed_internal)
        write_managed_marker(copy_installed_internal, repository="dodomouse/aiskill")
        write_skill_dir(third_party)
        write_managed_marker(managed_retired)
        link_created = try_create_repo_link(
            linked_internal,
            ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-ci-adapter",
        )

        dry = run_with_env(tmp, apply=False)
        assert_true(dry["status"] == "MANUAL_REVIEW_REQUIRED", "dry-run must report manual review for unknown internal dirs")
        assert_true(action_for(dry, retained_user)["action"] == "keep", "retained skill must be kept")
        assert_true(action_for(dry, unknown_internal)["action"] == "manual_review_required", "unknown ordinary internal dir must not be removed")
        assert_true(action_for(dry, managed_internal)["action"] == "remove", "managed internal dir must be removable")
        assert_true(action_for(dry, copy_installed_internal)["action"] == "remove", "copy install marker repository=dodomouse/aiskill must be removable")
        assert_true(action_for(dry, third_party)["action"] == "ignore", "third-party wuyong dir must be ignored")
        assert_true(action_for(dry, managed_retired)["action"] == "remove", "managed retired skill must be removable")
        if link_created:
            assert_true(action_for(dry, linked_internal)["action"] == "remove", "repo link internal dir must be removable")
        duplicates = dry["duplicate_installs"]  # type: ignore[index]
        assert_true("wuyong-task-wizard" in duplicates, "duplicate retained installs must be reported")

        applied = run_with_env(tmp, apply=True)
        assert_true(applied["status"] == "MANUAL_REVIEW_REQUIRED", "apply must preserve manual-review status")
        assert_true(retained_user.exists(), "apply must keep retained user skill")
        assert_true(retained_codex.exists(), "apply must keep retained codex-home skill")
        assert_true(unknown_internal.exists(), "apply must not delete unknown ordinary internal dir")
        assert_true(not managed_internal.exists(), "apply must remove managed internal dir")
        assert_true(not copy_installed_internal.exists(), "apply must remove copy-installed migrated internal dir")
        assert_true(not managed_retired.exists(), "apply must remove managed retired skill")
        assert_true(third_party.exists(), "apply must ignore third-party wuyong dir")
        if link_created:
            assert_true(not linked_internal.exists(), "apply must remove repo link internal dir")

    with tempfile.TemporaryDirectory(prefix="aiskill-migrate-visible-cli-") as raw_tmp:
        tmp = Path(raw_tmp)
        user_root = tmp / "user-skills"
        user_root.mkdir(parents=True)
        unknown_internal = user_root / "wuyong-habit"
        write_skill_dir(unknown_internal)

        dry_cli = run_cli_with_env(tmp, "--dry-run", "--format", "json")
        assert_true(dry_cli.returncode == 0, "dry-run manual review must be report-only and return 0")
        dry_json = json.loads(dry_cli.stdout)
        assert_true(dry_json["status"] == "MANUAL_REVIEW_REQUIRED", "dry-run CLI must report manual review")

        apply_cli = run_cli_with_env(tmp, "--apply", "--format", "json")
        assert_true(apply_cli.returncode == 2, "apply manual review must return 2 to block installers")
        apply_json = json.loads(apply_cli.stdout)
        assert_true(apply_json["status"] == "MANUAL_REVIEW_REQUIRED", "apply CLI must report manual review")
        assert_true(unknown_internal.exists(), "apply CLI must not delete unknown ordinary internal dir")

    print("PASS migrate visible skills selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
