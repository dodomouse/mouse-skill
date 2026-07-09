#!/usr/bin/env python3
"""Selftest for local Supervisor project profiles."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "wuyong-task-wizard"))

from supervisor.profile import ProfileManager  # noqa: E402


def test_profile_init_writes_local_profile(tmpdir: Path) -> None:
    manager = ProfileManager(tmpdir)
    result = manager.init_profile("default")
    path = Path(result["path"])
    assert path.exists()
    assert path.resolve().relative_to((tmpdir / ".wuyong" / "profiles").resolve())
    assert result["profile"]["local_only"] is True


def test_profile_list(tmpdir: Path) -> None:
    manager = ProfileManager(tmpdir)
    manager.init_profile("default")
    profiles = manager.list_profiles()
    assert profiles["profile_count"] == 1
    assert profiles["profiles"][0]["profile_name"] == "default"


def test_profile_show(tmpdir: Path) -> None:
    manager = ProfileManager(tmpdir)
    manager.init_profile("default")
    shown = manager.show_profile("default")
    assert shown["profile"]["profile_name"] == "default"


def test_profile_does_not_use_saas_terms(tmpdir: Path) -> None:
    manager = ProfileManager(tmpdir)
    result = manager.init_profile("default")
    profile = dict(result["profile"])
    profile.pop("repo_root", None)
    profile.pop("session_root", None)
    rendered = json.dumps(profile, ensure_ascii=False).lower()
    assert "saas" not in rendered
    assert "oauth" not in rendered
    assert "tenant" not in rendered


def test_profile_paths_are_local(tmpdir: Path) -> None:
    manager = ProfileManager(tmpdir)
    result = manager.init_profile("default")
    profile = result["profile"]
    assert profile["repo_root"] == str(tmpdir.resolve())
    assert profile["session_root"].startswith(".wuyong/")


def test_cli_profile_init_list_show(tmpdir: Path) -> None:
    script = ROOT / "scripts" / "wuyong_task_wizard.py"
    init = subprocess.run(
        [sys.executable, str(script), "supervisor", "profile", "init", "--profile", "default", "--json"],
        cwd=tmpdir,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stdout + init.stderr
    listing = subprocess.run(
        [sys.executable, str(script), "supervisor", "profile", "list", "--json"],
        cwd=tmpdir,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    assert listing.returncode == 0, listing.stdout + listing.stderr
    assert json.loads(listing.stdout)["profile_count"] == 1
    shown = subprocess.run(
        [sys.executable, str(script), "supervisor", "profile", "show", "--profile", "default", "--json"],
        cwd=tmpdir,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    assert shown.returncode == 0, shown.stdout + shown.stderr
    assert json.loads(shown.stdout)["profile"]["profile_name"] == "default"


TESTS: tuple[tuple[str, Callable[[Path], None]], ...] = (
    ("test_profile_init_writes_local_profile", test_profile_init_writes_local_profile),
    ("test_profile_list", test_profile_list),
    ("test_profile_show", test_profile_show),
    ("test_profile_does_not_use_saas_terms", test_profile_does_not_use_saas_terms),
    ("test_profile_paths_are_local", test_profile_paths_are_local),
    ("test_cli_profile_init_list_show", test_cli_profile_init_list_show),
)


def main() -> int:
    checked: list[str] = []
    problems: list[str] = []
    tmpdir = Path(tempfile.mkdtemp(prefix="supervisor-profile-"))
    try:
        for name, func in TESTS:
            case_dir = tmpdir / name
            case_dir.mkdir()
            try:
                func(case_dir)
                checked.append(name)
            except Exception as exc:  # noqa: BLE001 - deterministic selftest report.
                problems.append(f"{name}: {type(exc).__name__}: {exc}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    status = "PASS" if not problems else "FAIL"
    print(f"{status} supervisor profile selftest: {len(checked)} cases")
    print("problems:")
    print("\n".join(f"- {problem}" for problem in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
