#!/usr/bin/env python3

"""Selftest for user-scope skill installation defaults."""



from __future__ import annotations



import json

import os

import shutil

import subprocess

import sys

import tempfile

from pathlib import Path

from wuyong_skill_sets import DISCOVERABLE_SKILLS





ROOT = Path(__file__).resolve().parent.parent

REGISTRY_PATH = ROOT / "wuyong-skill-versions.md"





def extract_json_document(text: str) -> str:

    fence = "```json"

    start = text.find(fence)

    if start == -1:

        raise ValueError(f"{REGISTRY_PATH.name} must contain a ```json fenced block")

    json_start = text.find("\n", start)

    if json_start == -1:

        raise ValueError(f"{REGISTRY_PATH.name} has an unterminated ```json fence")

    end = text.find("```", json_start + 1)

    if end == -1:

        raise ValueError(f"{REGISTRY_PATH.name} has an unterminated ```json fenced block")

    return text[json_start + 1 : end].strip()





def expected_skill_names() -> list[str]:
    registry = json.loads(extract_json_document(REGISTRY_PATH.read_text(encoding="utf-8")))
    names = sorted(item["name"] for item in registry["skills"])
    assert_true(names == sorted(DISCOVERABLE_SKILLS), f"registry must list exactly discoverable skills: {names}")
    return names


def installed_skill_names(root: Path) -> list[str]:

    if not root.exists():

        return []

    return sorted(path.name for path in root.glob("wuyong-*") if path.is_dir())





def run_install(tmpdir: Path, *args: str, explicit_user_root: bool = False) -> None:

    env = os.environ.copy()

    env["HOME"] = str(tmpdir / "home")

    env["CODEX_HOME"] = str(tmpdir / "codex-home")

    if explicit_user_root:

        env["AISKILL_SKILLS_ROOT"] = str(tmpdir / "explicit-user-skills")

    else:

        env.pop("AISKILL_SKILLS_ROOT", None)

    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)

    command = ["bash", str(ROOT / "install.sh"), *args]

    result = subprocess.run(

        command,

        cwd=ROOT,

        env=env,

        text=True,

        encoding="utf-8",

        errors="replace",

        capture_output=True,

        check=False,

    )

    if result.returncode != 0:

        raise AssertionError(f"install failed: {command}\nstdout={result.stdout}\nstderr={result.stderr}")





def assert_true(condition: bool, message: str) -> None:

    if not condition:

        raise AssertionError(message)





def assert_installed_exact(root: Path, expected: list[str], context: str) -> None:

    actual = installed_skill_names(root)

    assert_true(

        actual == expected,

        f"{context} must install every registered skill exactly once\nexpected={expected}\nactual={actual}",

    )





def assert_no_wuyong_skills(root: Path, context: str) -> None:

    actual = installed_skill_names(root)

    assert_true(not actual, f"{context} must not contain wuyong-* skills, got {actual}")





def case_static_all_installers_have_scope_contract() -> None:
    installers = sorted(
        ROOT / name / "scripts" / platform_name / "install.sh"
        for platform_name in ("macos", "linux")
        for name in DISCOVERABLE_SKILLS
    )
    assert_true(installers, "expected at least one POSIX child installer")
    problems: list[str] = []
    required_patterns = (
        'scope="user"',
        'mode="link"',
        "--scope",
        "--scope=*",
        "AISKILL_SKILLS_ROOT",
        "codex-home",
        "Repo-scope install is intentionally not automatic.",
    )
    for installer in installers:
        text = installer.read_text(encoding="utf-8")
        for pattern in required_patterns:
            if pattern not in text:
                problems.append(f"{installer.relative_to(ROOT).as_posix()}: missing {pattern}")
    assert_true(not problems, "\n".join(problems))


def case_default_user_scope() -> None:

    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:

        tmpdir = Path(tmp)

        expected = expected_skill_names()

        run_install(tmpdir)

        assert_installed_exact(tmpdir / "home" / ".agents" / "skills", expected, "default install")

        assert_no_wuyong_skills(tmpdir / "codex-home" / "skills", "default install CODEX_HOME/skills")





def case_scope_user_ignores_codex_home() -> None:

    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:

        tmpdir = Path(tmp)

        expected = expected_skill_names()

        run_install(tmpdir, "--scope", "user", explicit_user_root=True)

        assert_installed_exact(tmpdir / "explicit-user-skills", expected, "--scope user install")

        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope user fallback root")

        assert_no_wuyong_skills(tmpdir / "codex-home" / "skills", "--scope user CODEX_HOME/skills")





def case_scope_codex_home() -> None:

    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:

        tmpdir = Path(tmp)

        expected = expected_skill_names()

        run_install(tmpdir, "--scope", "codex-home")

        assert_installed_exact(tmpdir / "codex-home" / "skills", expected, "--scope codex-home install")

        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope codex-home user root")





def case_scope_repo_is_readonly() -> None:

    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:

        tmpdir = Path(tmp)

        run_install(tmpdir, "--scope", "repo")

        assert_no_wuyong_skills(tmpdir / "home" / ".agents" / "skills", "--scope repo user root")

        assert_no_wuyong_skills(tmpdir / "codex-home" / "skills", "--scope repo CODEX_HOME/skills")





def main() -> int:

    if sys.platform.startswith("win"):

        print("install scope selftest skipped on Windows POSIX runner")

        return 0

    if not shutil.which("bash"):

        raise AssertionError("bash is required for POSIX install scope selftest")

    case_static_all_installers_have_scope_contract()

    case_default_user_scope()

    case_scope_user_ignores_codex_home()

    case_scope_codex_home()

    case_scope_repo_is_readonly()

    print("install scope selftest passed")

    return 0





if __name__ == "__main__":

    raise SystemExit(main())
