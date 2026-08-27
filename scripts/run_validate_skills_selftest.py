#!/usr/bin/env python3
"""Selftest for scripts/validate_skills.py."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

import validate_skills


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_skill(root: Path, name: str, description: str = "short trigger") -> None:
    skill = root / "skills" / name
    write(
        skill / "SKILL.md",
        f"---\nname: {name}\ndescription: \"{description}\"\n---\n\n# {name}\n",
    )
    write(skill / "scripts" / "ok.py", "print('ok')\n")
    write(skill / "scripts" / "ok.sh", "#!/usr/bin/env bash\nset -euo pipefail\necho ok\n")
    write(
        skill / "agents" / "openai.yaml",
        "interface:\n  display_name: Example\n  short_description: Short\n"
        "default_prompt: Review the local task.\n",
    )


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def run_selftest() -> list[str]:
    problems: list[str] = []
    root = Path(tempfile.mkdtemp(prefix="validate-skills-selftest-"))
    original_run_command = validate_skills.run_command
    try:
        make_skill(root, "example-one")
        make_skill(root, "example-two")
        result = validate_skills.run(root)
        assert_true(result["status"] in {"PASS", "WARN"} and not result["errors"], f"expected no errors, got {result}", problems)
        assert_true(result["layout"] == "skills", "expected skills layout", problems)
        assert_true(result["checked_skills_count"] == 2, "expected two checked skills", problems)

        make_skill(root, "warning-only", description="x" * 101)
        result = validate_skills.run(root)
        assert_true(
            result["status"] == "PASS"
            and result["required_checks_complete"] is True
            and bool(result["warnings"]),
            f"diagnostic warnings must preserve the structured PASS contract: {result}",
            problems,
        )

        dup = root / "skills" / "duplicate"
        write(
            dup / "SKILL.md",
            "---\nname: example-one\ndescription: duplicate\n---\n\n# duplicate\n",
        )
        result = validate_skills.run(root)
        assert_true(result["status"] == "FAIL", "duplicate name should fail", problems)
        assert_true(
            any("duplicate skill name" in item["message"] for item in result["errors"]),
            "duplicate error missing",
            problems,
        )

        shutil.rmtree(root, ignore_errors=True)
        root = Path(tempfile.mkdtemp(prefix="validate-skills-root-wuyong-"))
        write(
            root / "wuyong-example" / "SKILL.md",
            "---\nname: wuyong-example\ndescription: 中文根目录 skill 描述\n---\n\n# wuyong-example\n",
        )
        result = validate_skills.run(root)
        assert_true(result["layout"] == "root-wuyong", "expected root-wuyong layout", problems)
        assert_true(result["status"] == "PASS", f"root wuyong skill should pass: {result}", problems)

        shutil.rmtree(root, ignore_errors=True)
        root = Path(tempfile.mkdtemp(prefix="validate-skills-wuyong-mojibake-"))
        write(
            root / "wuyong-bad" / "SKILL.md",
            "---\nname: wuyong-bad\ndescription: 中文??乱码描述\n---\n\n# wuyong-bad\n",
        )
        result = validate_skills.run(root)
        assert_true(result["status"] == "FAIL", "question-mark mojibake wuyong description should fail", problems)
        assert_true(
            any("question-mark mojibake" in item["message"] for item in result["errors"]),
            f"mojibake description error missing: {result}",
            problems,
        )

        shutil.rmtree(root, ignore_errors=True)
        root = Path(tempfile.mkdtemp(prefix="validate-skills-wuyong-ascii-"))
        write(
            root / "wuyong-ascii" / "SKILL.md",
            "---\nname: wuyong-ascii\ndescription: ascii only trigger\n---\n\n# wuyong-ascii\n",
        )
        result = validate_skills.run(root)
        assert_true(result["status"] == "FAIL", "ascii-only wuyong description should fail", problems)
        assert_true(
            any("readable Chinese text" in item["message"] for item in result["errors"]),
            f"ascii-only description error missing: {result}",
            problems,
        )

        if shutil.which("git"):
            shutil.rmtree(root, ignore_errors=True)
            root = Path(tempfile.mkdtemp(prefix="validate-skills-protected-bytes-"))
            make_skill(root, "example-protected")
            assert_true(git(root, "init").returncode == 0, "git init failed", problems)
            git(root, "config", "user.email", "selftest@example.invalid")
            git(root, "config", "user.name", "Selftest")
            assert_true(git(root, "add", ".").returncode == 0, "git add failed", problems)
            assert_true(git(root, "commit", "-m", "initial").returncode == 0, "git commit failed", problems)
            protected = root / "skills" / "example-protected" / "scripts" / "ok.py"
            assert_true(git(root, "update-index", "--assume-unchanged", protected.relative_to(root).as_posix()).returncode == 0, "assume-unchanged failed", problems)
            protected.write_bytes(b"\x00\x00protected-local-bytes")
            validate_skills._GIT_DIRTY_PATHS_CACHE.clear()
            result = validate_skills.run(root)
            assert_true(
                result["status"] in {"PASS", "WARN"} and not result["errors"],
                f"protected tracked text should pass through git fallback: {result}",
                problems,
            )

        shutil.rmtree(root, ignore_errors=True)
        root = Path(tempfile.mkdtemp(prefix="validate-skills-shell-unavailable-"))
        make_skill(root, "example-shell-unavailable")

        def unavailable_shell(command: list[str], cwd: Path) -> tuple[int, str]:
            if len(command) >= 2 and command[1] == "-n":
                return 127, "OSError: [WinError 1312] specified logon session does not exist"
            return original_run_command(command, cwd)

        validate_skills.run_command = unavailable_shell
        result = validate_skills.run(root, platform_name="darwin")
        assert_true(result["status"] == "UNVERIFIED", f"unavailable native shell should be unverified, got {result}", problems)
        assert_true(not result["errors"], f"unavailable shell must not produce errors: {result}", problems)
        assert_true(
            result["coverage_complete"] is False
            and result["required_checks_complete"] is False
            and result["skipped_checks"] == ["shell-syntax:current-platform-required"],
            f"unavailable native shell coverage missing: {result}",
            problems,
        )

        validate_skills.run_command = original_run_command
        write(
            root / "skills" / "example-shell-unavailable" / "scripts" / "ok.ps1",
            "Write-Output 'ok'\n",
        )
        original_which = shutil.which

        def no_powershell(executable: str) -> str | None:
            if executable in {"pwsh", "powershell"}:
                return None
            return original_which(executable)

        with mock.patch.object(validate_skills.shutil, "which", side_effect=no_powershell):
            result = validate_skills.run(root, platform_name="darwin")
        assert_true(result["status"] == "PASS", f"non-native PowerShell gap should preserve PASS: {result}", problems)
        assert_true(validate_skills.result_exit_code(result) == 0, "optional non-native coverage should keep CLI success", problems)
        assert_true(
            result["coverage_complete"] is False
            and result["required_checks_complete"] is True
            and result["skipped_checks"] == ["powershell-syntax:non-native-optional"],
            f"non-native PowerShell gap should be structured optional coverage: {result}",
            problems,
        )
        assert_true(not result["warnings"], f"optional platform gap must not be a generic warning: {result}", problems)

        with mock.patch.object(validate_skills.shutil, "which", side_effect=no_powershell):
            result = validate_skills.run(root, platform_name="win32")
        assert_true(result["status"] == "UNVERIFIED", f"native PowerShell gap should be unverified: {result}", problems)
        assert_true(
            result["coverage_complete"] is False
            and result["required_checks_complete"] is False
            and result["skipped_checks"] == ["powershell-syntax:current-platform-required"],
            f"native PowerShell gap should block required completeness: {result}",
            problems,
        )
        assert_true(
            validate_skills.result_exit_code(result) == 1,
            f"native required coverage gap must produce a failing CLI exit: {result}",
            problems,
        )
    finally:
        validate_skills.run_command = original_run_command
        shutil.rmtree(root, ignore_errors=True)
    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL validate-skills selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS validate-skills selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
