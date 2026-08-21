#!/usr/bin/env python3
"""Selftest Windows child installer scope root resolution."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from wuyong_skill_sets import DISCOVERABLE_SKILLS


ROOT = Path(__file__).resolve().parent.parent
CWD_MODULE_ANALYSIS_CACHE = (
    ROOT / "Microsoft" / "Windows" / "PowerShell" / "ModuleAnalysisCache"
)
EXPECTED_USER_FUNCTION = """function User-Skills-Root {
    if ($env:AISKILL_SKILLS_ROOT) { return $env:AISKILL_SKILLS_ROOT }
    if ($env:USERPROFILE) { return (Join-Path (Join-Path $env:USERPROFILE ".agents") "skills") }
    if ($HOME) { return (Join-Path (Join-Path $HOME ".agents") "skills") }
    throw "AISKILL_SKILLS_ROOT or a user home directory must be set"
}"""
EXPECTED_CODEX_FUNCTION = """function Codex-Home-Skills-Root {
    if ($env:CODEX_HOME) { return (Join-Path $env:CODEX_HOME "skills") }
    if ($env:USERPROFILE) { return (Join-Path (Join-Path $env:USERPROFILE ".codex") "skills") }
    if ($HOME) { return (Join-Path (Join-Path $HOME ".codex") "skills") }
    throw "CODEX_HOME or a user home directory must be set"
}"""


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def child_installers() -> list[Path]:
    return sorted(ROOT / name / "scripts" / "windows" / "install.ps1" for name in DISCOVERABLE_SKILLS)


def repo_skill_count() -> int:
    return len(DISCOVERABLE_SKILLS)


def powershell_executable() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


def run_powershell(command: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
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


def base_env(tmpdir: Path) -> tuple[dict[str, str], Path, Path, Path, Path, Path]:
    user_profile = tmpdir / "userprofile-home"
    home = tmpdir / "home-home"
    local_app_data = tmpdir / "local-app-data"
    explicit_user = tmpdir / "explicit-user-skills"
    codex_home = tmpdir / "codex-home"
    fallback_user_root = user_profile / ".agents" / "skills"
    fallback_codex_root = user_profile / ".codex" / "skills"
    env = os.environ.copy()
    env["USERPROFILE"] = str(user_profile)
    env["HOME"] = str(home)
    env["LOCALAPPDATA"] = str(local_app_data)
    env["PSModuleAnalysisCachePath"] = str(
        local_app_data / "Microsoft" / "Windows" / "PowerShell" / "ModuleAnalysisCache"
    )
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("AISKILL_SKILLS_ROOT", None)
    env.pop("CODEX_HOME", None)
    return env, explicit_user, codex_home, fallback_user_root, fallback_codex_root, home


def prepend_python_fallback_shims(env: dict[str, str], tmpdir: Path) -> Path:
    shim_dir = tmpdir / "python-shims"
    shim_dir.mkdir(parents=True)
    log_path = shim_dir / "calls.log"
    (shim_dir / "py.cmd").write_text(
        f'@echo off\r\necho py>>"{log_path}"\r\nexit /b 7\r\n',
        encoding="utf-8",
    )
    (shim_dir / "python3.cmd").write_text(
        (
            f'@echo off\r\necho python3>>"{log_path}"\r\n'
            f'"{sys.executable}" %*\r\nexit /b %ERRORLEVEL%\r\n'
        ),
        encoding="utf-8",
    )
    env["PATH"] = str(shim_dir) + os.pathsep + env.get("PATH", "")
    return log_path


def assert_no_cwd_module_analysis_cache(context: str) -> None:
    assert_true(
        not CWD_MODULE_ANALYSIS_CACHE.exists(),
        (
            f"{context}: PowerShell ModuleAnalysisCache must not be written under the "
            f"repository cwd: {CWD_MODULE_ANALYSIS_CACHE}"
        ),
    )


def case_missing_parent_localappdata_uses_external_temp(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-localappdata-") as tmp:
        tmpdir = Path(tmp)
        env, *_ = base_env(tmpdir)
        local_app_data = Path(env["LOCALAPPDATA"]).resolve()
        cache_path = Path(env["PSModuleAnalysisCachePath"]).resolve()
        assert_true(local_app_data.is_relative_to(tmpdir.resolve()), "LOCALAPPDATA must stay in external temp")
        assert_true(cache_path.is_relative_to(local_app_data), "PowerShell cache must stay under LOCALAPPDATA")
        assert_true(not local_app_data.is_relative_to(ROOT.resolve()), "LOCALAPPDATA must not use repository cwd")
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-Command",
                "Get-Module -ListAvailable | Out-Null; Write-Output $env:PSModuleAnalysisCachePath",
            ],
            env,
        )
        assert_result_ok(result, "missing-parent-LOCALAPPDATA cache smoke")
        assert_true(str(cache_path) in result.stdout, "PowerShell child must receive the external cache path")
        assert_no_cwd_module_analysis_cache("after missing-parent-LOCALAPPDATA cache smoke")


def assert_result_ok(result: subprocess.CompletedProcess[str], context: str) -> None:
    assert_true(
        result.returncode == 0,
        f"{context} failed with exit {result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}",
    )


def installed_kind(output: str, skill_name: str) -> str:
    marker = f"Installed {skill_name} to: "
    for line in output.splitlines():
        if line.startswith(marker) and "(" in line and ")" in line:
            return line.rsplit("(", 1)[1].split(",", 1)[0]
    return ""


def case_static_all_installers_have_same_scope_functions() -> None:
    installers = child_installers()
    assert_true(installers, "expected at least one wuyong child Windows installer")
    problems: list[str] = []
    for installer in installers:
        text = installer.read_text(encoding="utf-8-sig", errors="replace")
        if EXPECTED_USER_FUNCTION not in text:
            problems.append(f"{installer.relative_to(ROOT).as_posix()}: user scope root order is not canonical")
        if EXPECTED_CODEX_FUNCTION not in text:
            problems.append(f"{installer.relative_to(ROOT).as_posix()}: codex-home scope root order is not canonical")
    assert_true(not problems, "\n".join(problems))


def assert_result_blocked_internal_module(result: subprocess.CompletedProcess[str], context: str) -> None:
    combined = "\n".join(part for part in (result.stdout, result.stderr) if part)
    assert_true(result.returncode != 0, f"{context} must block internal module installation")
    assert_true("INTERNAL_MODULE_INSTALL_BLOCKED" in combined, f"{context} must explain internal module installation is blocked")


def case_internal_module_default_user_scope_is_blocked(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:
        env, _explicit_user, _codex_home, fallback_user_root, _fallback_codex_root, home = base_env(Path(tmp))
        installer = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-policy-enforcer" / "scripts" / "windows" / "install.ps1"
        result = run_powershell(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(installer), "--copy"],
            env,
        )
        assert_result_blocked_internal_module(result, "default user-scope internal module install")
        assert_true(not (fallback_user_root / "wuyong-policy-enforcer").exists(), "internal module install must not write USERPROFILE visible skill root")
        assert_true(
            not (home / ".agents" / "skills" / "wuyong-policy-enforcer").exists(),
            "internal module install must not write HOME visible skill root",
        )


def case_internal_module_explicit_user_scope_is_blocked(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:
        env, explicit_user, _codex_home, fallback_user_root, _fallback_codex_root, _home = base_env(Path(tmp))
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        installer = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-policy-enforcer" / "scripts" / "windows" / "install.ps1"
        result = run_powershell(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(installer), "--scope", "user", "--copy"],
            env,
        )
        assert_result_blocked_internal_module(result, "--scope user internal module install")
        assert_true(not (explicit_user / "wuyong-policy-enforcer").exists(), "internal module install must not write AISKILL_SKILLS_ROOT")
        assert_true(not (fallback_user_root / "wuyong-policy-enforcer").exists(), "internal module install must not write fallback root")


def case_codex_home_scope_prefers_codex_home_then_userprofile(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:
        env, _explicit_user, codex_home, _fallback_user_root, fallback_codex_root, home = base_env(Path(tmp))
        env["CODEX_HOME"] = str(codex_home)
        installer = ROOT / "wuyong-task-wizard" / "scripts" / "windows" / "install.ps1"
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(installer),
                "--scope",
                "codex-home",
                "--copy",
            ],
            env,
        )
        assert_result_ok(result, "--scope codex-home install with CODEX_HOME")
        assert_true((codex_home / "skills" / "wuyong-task-wizard").is_dir(), "codex-home scope must use CODEX_HOME")

        env.pop("CODEX_HOME", None)
        installer = ROOT / "wuyong-code-map" / "scripts" / "windows" / "install.ps1"
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(installer),
                "--scope=codex-home",
                "--copy",
            ],
            env,
        )
        assert_result_ok(result, "--scope codex-home install without CODEX_HOME")
        assert_true((fallback_codex_root / "wuyong-code-map").is_dir(), "codex-home fallback must use USERPROFILE")
        assert_true(
            not (home / ".codex" / "skills" / "wuyong-code-map").exists(),
            "codex-home fallback must not use HOME when USERPROFILE is set",
        )


def is_junction(path: Path) -> bool:
    checker = getattr(path, "is_junction", None)
    if checker is None:
        return False
    return bool(checker())


def case_task_wizard_link_install_contains_internal_modules(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-link-") as tmp:
        env, explicit_user, _codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(Path(tmp))
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        installer = ROOT / "wuyong-task-wizard" / "scripts" / "windows" / "install.ps1"
        result = run_powershell(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(installer), "--scope", "user", "--link"],
            env,
        )
        assert_result_ok(result, "task-wizard link install")
        installed = explicit_user / "wuyong-task-wizard"
        kind = installed_kind(result.stdout, "wuyong-task-wizard")
        assert_true(kind in {"symlink", "junction"}, f"link install must create a filesystem link, got {kind!r}")
        assert_true(installed.is_symlink() or is_junction(installed), "link install path must be a symlink or junction")
        assert_true((installed / "internal-modules" / "registry.json").is_file(), "link install must expose internal modules")
        verification_gate = installed / "internal-modules" / "wuyong-verification-gate"
        assert_true(
            (verification_gate / "MODULE.md").is_file(),
            "link install must expose the retained Verification Gate module contract",
        )
        assert_true(
            not (verification_gate / "SKILL.md").exists(),
            "link install must not expose retained internal modules as SKILL.md",
        )


def case_link_fallback_copies_when_symlink_creation_fails(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:
        env, explicit_user, _codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(Path(tmp))
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        installer = ROOT / "wuyong-business-map" / "scripts" / "windows" / "install.ps1"
        ps_command = (
            "function New-Item { throw 'forced symlink failure' }; "
            f"& '{installer}' --scope user --link"
        )
        result = run_powershell(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_command],
            env,
        )
        assert_result_ok(result, "link fallback install")
        assert_true((explicit_user / "wuyong-business-map").is_dir(), "link fallback must copy the skill")
        assert_true(
            installed_kind(result.stdout, "wuyong-business-map") == "copy-fallback",
            "link fallback output must report copy-fallback",
        )


def case_root_installer_default_check_only_does_not_write_codex_config(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-root-install-") as tmp:
        tmpdir = Path(tmp)
        env, explicit_user, codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(tmpdir)
        shim_log = prepend_python_fallback_shims(env, tmpdir)
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        env["CODEX_HOME"] = str(codex_home)
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT / "install.ps1"),
                "--scope",
                "user",
                "--copy",
                "--skip-external-dependencies",
            ],
            env,
        )
        assert_result_ok(result, "root installer default check-only smoke")
        installed = len([path for path in explicit_user.glob("wuyong-*") if path.is_dir()])
        assert_true(installed == repo_skill_count(), f"root installer should install all repo skills, got {installed}")
        assert_true(not (codex_home / "config.toml").exists(), "root installer default must not write CODEX_HOME/config.toml")
        shim_calls = shim_log.read_text(encoding="utf-8").splitlines()
        assert_true("py" in shim_calls, "root install must probe the broken py launcher")
        assert_true("python3" in shim_calls, "root and Wizard installers must fall back to working python3")


def case_root_installer_link_installs_all_skills_as_links(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-root-link-") as tmp:
        env, explicit_user, codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(Path(tmp))
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        env["CODEX_HOME"] = str(codex_home)
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT / "install.ps1"),
                "--scope",
                "user",
                "--link",
                "--skip-external-dependencies",
                "--skip-codex-tui-keymap-check",
            ],
            env,
        )
        assert_result_ok(result, "root installer link smoke")
        installed = [path for path in explicit_user.glob("wuyong-*") if path.is_dir()]
        assert_true(len(installed) == repo_skill_count(), f"root installer link should install all repo skills, got {len(installed)}")
        assert_true(
            all(path.is_symlink() or is_junction(path) for path in installed),
            "root installer link should install retained skills as symlink or junction",
        )
        wizard = explicit_user / "wuyong-task-wizard"
        assert_true((wizard / "internal-modules" / "registry.json").is_file(), "root link install must expose wizard internal modules")
        reported = {name: installed_kind(result.stdout, name) for name in DISCOVERABLE_SKILLS}
        assert_true(
            all(kind in {"symlink", "junction"} for kind in reported.values()),
            f"root link install must report links for every skill, got {reported!r}",
        )


def case_root_installer_link_fallback_copies_all_skills(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-root-install-") as tmp:
        env, explicit_user, codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(Path(tmp))
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        env["CODEX_HOME"] = str(codex_home)
        ps_command = (
            "function New-Item { throw 'forced symlink failure' }; "
            f"& '{ROOT / 'install.ps1'}' --scope user --link "
            "--skip-external-dependencies --skip-codex-tui-keymap-check"
        )
        result = run_powershell(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_command],
            env,
        )
        assert_result_ok(result, "root installer link fallback smoke")
        installed = [path for path in explicit_user.glob("wuyong-*") if path.is_dir()]
        assert_true(len(installed) == repo_skill_count(), f"root installer link fallback should install all repo skills, got {len(installed)}")
        assert_true(
            all(not path.is_symlink() and not is_junction(path) for path in installed),
            "root installer link fallback must create real directories",
        )
        reported = {name: installed_kind(result.stdout, name) for name in DISCOVERABLE_SKILLS}
        assert_true(
            all(kind == "copy-fallback" for kind in reported.values()),
            f"root installer link fallback must report copy-fallback for every skill, got {reported!r}",
        )


def main() -> int:
    if os.name != "nt":
        print("SKIP install scope Windows selftest: non-Windows platform")
        return 0
    powershell = powershell_executable()
    if powershell is None:
        print("SKIP install scope Windows selftest: PowerShell not found")
        return 0
    assert_no_cwd_module_analysis_cache("before Windows install-scope selftest")
    case_missing_parent_localappdata_uses_external_temp(powershell)
    case_static_all_installers_have_same_scope_functions()
    case_internal_module_default_user_scope_is_blocked(powershell)
    case_internal_module_explicit_user_scope_is_blocked(powershell)
    case_codex_home_scope_prefers_codex_home_then_userprofile(powershell)
    case_task_wizard_link_install_contains_internal_modules(powershell)
    case_link_fallback_copies_when_symlink_creation_fails(powershell)
    case_root_installer_default_check_only_does_not_write_codex_config(powershell)
    case_root_installer_link_installs_all_skills_as_links(powershell)
    case_root_installer_link_fallback_copies_all_skills(powershell)
    assert_no_cwd_module_analysis_cache("after Windows install-scope selftest")
    print("PASS install scope Windows selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
