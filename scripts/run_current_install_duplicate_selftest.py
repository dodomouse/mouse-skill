#!/usr/bin/env python3
"""Selftest duplicate Wuyong skill installs across visible skill roots."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from wuyong_skill_sets import DISCOVERABLE_SKILLS


ROOT = Path(__file__).resolve().parent.parent
DUPLICATE_SKILL = "wuyong-task-wizard"
SKIP_PATTERNS = shutil.ignore_patterns("__pycache__", ".pytest_cache", "_artifacts", ".DS_Store")


def repo_skill_dirs() -> list[Path]:
    return sorted(ROOT / name for name in DISCOVERABLE_SKILLS)


def copy_skill(skill_dir: Path, dest_root: Path) -> None:
    shutil.copytree(skill_dir, dest_root / skill_dir.name, ignore=SKIP_PATTERNS)


def install_all_repo_skills(dest_root: Path) -> None:
    dest_root.mkdir(parents=True, exist_ok=True)
    for skill_dir in repo_skill_dirs():
        copy_skill(skill_dir, dest_root)


def run_verify(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "scripts/wuyong_skill_versions.py", "verify", "--check-installed"]
    return subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def base_env(tmpdir: Path) -> tuple[dict[str, str], Path, Path]:
    home = tmpdir / "home"
    codex_home = tmpdir / "codex-home"
    user_skills = home / ".agents" / "skills"
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["AISKILL_SKILLS_ROOT"] = str(user_skills)
    env["CODEX_HOME"] = str(codex_home)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env, user_skills, codex_home / "skills"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def case_single_visible_root_passes() -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-current-install-") as tmp:
        env, user_skills, _codex_skills = base_env(Path(tmp))
        install_all_repo_skills(user_skills)
        result = run_verify(env)
        assert_true(
            result.returncode == 0,
            f"single visible install root should pass\nstdout={result.stdout}\nstderr={result.stderr}",
        )


def case_duplicate_visible_roots_fail() -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-current-install-") as tmp:
        env, user_skills, codex_skills = base_env(Path(tmp))
        install_all_repo_skills(user_skills)
        codex_skills.mkdir(parents=True, exist_ok=True)
        copy_skill(ROOT / DUPLICATE_SKILL, codex_skills)

        result = run_verify(env)

        combined_output = "\n".join([result.stdout, result.stderr])
        assert_true(result.returncode != 0, "duplicate installed skill roots should fail")
        assert_true(DUPLICATE_SKILL in combined_output, "duplicate failure should name the skill")
        assert_true(
            "duplicate installed skill roots" in combined_output,
            f"duplicate failure should explain the root cause\nstdout={result.stdout}\nstderr={result.stderr}",
        )


def main() -> int:
    case_single_visible_root_passes()
    case_duplicate_visible_roots_fail()
    print("current install duplicate selftest passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
