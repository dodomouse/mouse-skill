#!/usr/bin/env python3
"""Selftest Windows child installer scope root resolution."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from wuyong_skill_sets import DISCOVERABLE_SKILLS as PUBLIC_INSTALLABLE_SKILLS


ROOT = Path(__file__).resolve().parent.parent
ARCHIFY_INSTALLER_SOURCE = (
    ROOT / "wuyong-task-wizard" / "scripts" / "install_archify_companion.py.source"
)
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
EXPECTED_CLAUDE_FUNCTION = """function Claude-Home-Skills-Root {
    if ($env:CLAUDE_CONFIG_DIR) { return (Join-Path $env:CLAUDE_CONFIG_DIR "skills") }
    if ($env:USERPROFILE) { return (Join-Path (Join-Path $env:USERPROFILE ".claude") "skills") }
    if ($HOME) { return (Join-Path (Join-Path $HOME ".claude") "skills") }
    throw "CLAUDE_CONFIG_DIR or a user home directory must be set"
}"""
EXPECTED_GEMINI_FUNCTION = """function Gemini-Home-Skills-Root {
    if ($env:GEMINI_CLI_HOME) { return (Join-Path $env:GEMINI_CLI_HOME "skills") }
    if ($env:USERPROFILE) { return (Join-Path (Join-Path $env:USERPROFILE ".gemini") "skills") }
    if ($HOME) { return (Join-Path (Join-Path $HOME ".gemini") "skills") }
    throw "GEMINI_CLI_HOME or a user home directory must be set"
}"""
EXPECTED_CHILD_SCOPES = ("user", "codex-home", "claude-home", "gemini-home", "repo")
GRAPH_IR_CONSUMERS = (
    "wuyong-code-map",
    "wuyong-business-map",
    "wuyong-business-knowledge",
)


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def load_archify_installer_source() -> object:
    name = "archify_installer_safenet_selftest"
    loader = importlib.machinery.SourceFileLoader(name, str(ARCHIFY_INSTALLER_SOURCE))
    spec = importlib.util.spec_from_loader(name, loader)
    if spec is None:
        raise RuntimeError("cannot load Archify installer source")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


def simulated_windows_rename_error(winerror: int) -> PermissionError:
    error = PermissionError(13, "simulated Windows rename failure")
    error.winerror = winerror  # type: ignore[attr-defined]
    return error


def child_installers() -> list[Path]:
    return sorted(
        ROOT / name / "scripts" / "windows" / "install.ps1"
        for name in PUBLIC_INSTALLABLE_SKILLS
    )


def repo_skill_count() -> int:
    return len(PUBLIC_INSTALLABLE_SKILLS)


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
    env.pop("CLAUDE_CONFIG_DIR", None)
    env.pop("GEMINI_CLI_HOME", None)
    return env, explicit_user, codex_home, fallback_user_root, fallback_codex_root, home


def install_graph_ir_fixture(skills_root: Path) -> Path:
    source = (
        ROOT
        / "wuyong-task-wizard"
        / "internal-runtime"
        / "graph-ir"
        / "unified_graph_ir.py"
    )
    target = (
        skills_root
        / "wuyong-task-wizard"
        / "internal-runtime"
        / "graph-ir"
        / "unified_graph_ir.py"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target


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


def prepend_sync_failure_shims(env: dict[str, str], tmpdir: Path) -> Path:
    shim_dir = tmpdir / "sync-failure-shims"
    shim_dir.mkdir(parents=True)
    log_path = shim_dir / "calls.log"
    (shim_dir / "py.cmd").write_text(
        f'@echo off\r\necho py %*>>"{log_path}"\r\nexit /b 7\r\n',
        encoding="utf-8",
    )
    (shim_dir / "python3.cmd").write_text(
        (
            f'@echo off\r\necho python3 %*>>"{log_path}"\r\n'
            'echo %* | %SystemRoot%\\System32\\findstr.exe '
            '/C:"sync_wizard_routing_runtime.py.source" >nul\r\n'
            'if not errorlevel 1 exit /b 79\r\n'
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
        if EXPECTED_CLAUDE_FUNCTION not in text:
            problems.append(f"{installer.relative_to(ROOT).as_posix()}: claude-home scope root order is not canonical")
        if EXPECTED_GEMINI_FUNCTION not in text:
            problems.append(f"{installer.relative_to(ROOT).as_posix()}: gemini-home scope root order is not canonical")
        if "[--scope user|codex-home|claude-home|gemini-home|repo]" not in text:
            problems.append(f"{installer.relative_to(ROOT).as_posix()}: usage scope set is not canonical")
        if "--scope requires user, codex-home, claude-home, gemini-home, or repo" not in text:
            problems.append(f"{installer.relative_to(ROOT).as_posix()}: --scope error message is not canonical")
        for scope_name in EXPECTED_CHILD_SCOPES:
            if f'$scope -eq "{scope_name}"' not in text:
                problems.append(f"{installer.relative_to(ROOT).as_posix()}: missing scope branch {scope_name}")
        if "Codex, Claude Code, or Gemini" not in text:
            problems.append(f"{installer.relative_to(ROOT).as_posix()}: missing multi-host completion/guidance message")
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
        combined = "\n".join(part for part in (result.stdout, result.stderr) if part)
        assert_true(
            result.returncode != 0,
            "standalone Wizard install must block until the root installer commits the Provider group",
        )
        assert_true(
            "complete managed Provider group" in combined,
            "standalone Wizard install must explain the required Provider-first ordering; "
            f"output={combined[:2000]!r}",
        )
        assert_true(
            not (codex_home / "skills" / "wuyong-task-wizard").exists(),
            "blocked standalone Wizard install must not write the public Skill",
        )

        env.pop("CODEX_HOME", None)
        install_graph_ir_fixture(fallback_codex_root)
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


def case_claude_home_scope_prefers_claude_config_dir_then_userprofile(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-claude-scope-") as tmp:
        tmpdir = Path(tmp)
        env, _explicit_user, _codex_home, fallback_user_root, fallback_codex_root, home = base_env(tmpdir)
        claude_config_dir = tmpdir / "claude-config-dir"
        fallback_claude_root = Path(env["USERPROFILE"]) / ".claude" / "skills"
        env["CLAUDE_CONFIG_DIR"] = str(claude_config_dir)
        install_graph_ir_fixture(claude_config_dir / "skills")
        installer = ROOT / "wuyong-code-map" / "scripts" / "windows" / "install.ps1"
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(installer),
                "--scope",
                "claude-home",
                "--copy",
            ],
            env,
        )
        assert_result_ok(result, "--scope claude-home install with CLAUDE_CONFIG_DIR")
        assert_true(
            (claude_config_dir / "skills" / "wuyong-code-map").is_dir(),
            "claude-home must prefer CLAUDE_CONFIG_DIR/skills",
        )
        assert_true(
            not (fallback_claude_root / "wuyong-code-map").exists(),
            "claude-home must not write USERPROFILE/.claude/skills when CLAUDE_CONFIG_DIR is set",
        )
        assert_true(
            not (fallback_user_root / "wuyong-code-map").exists()
            and not (fallback_codex_root / "wuyong-code-map").exists(),
            "claude-home must not write user or codex roots",
        )

        env.pop("CLAUDE_CONFIG_DIR", None)
        install_graph_ir_fixture(fallback_claude_root)
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(installer),
                "--scope=claude-home",
                "--copy",
            ],
            env,
        )
        assert_result_ok(result, "--scope=claude-home install without CLAUDE_CONFIG_DIR")
        assert_true((fallback_claude_root / "wuyong-code-map").is_dir(), "claude-home fallback must use USERPROFILE")
        assert_true(
            not (home / ".claude" / "skills" / "wuyong-code-map").exists(),
            "claude-home fallback must not use HOME when USERPROFILE is set",
        )


def case_gemini_home_scope_prefers_gemini_cli_home_then_userprofile(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-gemini-scope-") as tmp:
        tmpdir = Path(tmp)
        env, _explicit_user, _codex_home, fallback_user_root, fallback_codex_root, home = base_env(tmpdir)
        gemini_cli_home = tmpdir / "gemini-cli-home"
        fallback_gemini_root = Path(env["USERPROFILE"]) / ".gemini" / "skills"
        env["GEMINI_CLI_HOME"] = str(gemini_cli_home)
        install_graph_ir_fixture(gemini_cli_home / "skills")
        installer = ROOT / "wuyong-code-map" / "scripts" / "windows" / "install.ps1"
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(installer),
                "--scope",
                "gemini-home",
                "--copy",
            ],
            env,
        )
        assert_result_ok(result, "--scope gemini-home install with GEMINI_CLI_HOME")
        assert_true(
            (gemini_cli_home / "skills" / "wuyong-code-map").is_dir(),
            "gemini-home must prefer GEMINI_CLI_HOME/skills",
        )
        assert_true(
            not (fallback_gemini_root / "wuyong-code-map").exists(),
            "gemini-home must not write USERPROFILE/.gemini/skills when GEMINI_CLI_HOME is set",
        )
        assert_true(
            not (fallback_user_root / "wuyong-code-map").exists()
            and not (fallback_codex_root / "wuyong-code-map").exists(),
            "gemini-home must not write user or codex roots",
        )

        env.pop("GEMINI_CLI_HOME", None)
        install_graph_ir_fixture(fallback_gemini_root)
        result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(installer),
                "--scope=gemini-home",
                "--copy",
            ],
            env,
        )
        assert_result_ok(result, "--scope=gemini-home install without GEMINI_CLI_HOME")
        assert_true((fallback_gemini_root / "wuyong-code-map").is_dir(), "gemini-home fallback must use USERPROFILE")
        assert_true(
            not (home / ".gemini" / "skills" / "wuyong-code-map").exists(),
            "gemini-home fallback must not use HOME when USERPROFILE is set",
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
        combined = "\n".join(part for part in (result.stdout, result.stderr) if part)
        assert_true(
            result.returncode != 0,
            "standalone Wizard link install must block until the root installer commits Providers",
        )
        assert_true(
            "complete managed Provider group" in combined,
            "standalone Wizard link install must explain the required Provider-first ordering",
        )
        installed = explicit_user / "wuyong-task-wizard"
        assert_true(
            not installed.exists() and not installed.is_symlink(),
            "blocked standalone Wizard link install must not create a Skill link",
        )


def _case_link_fallback_copies_when_symlink_creation_fails(
    powershell: str, skill_name: str
) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-install-scope-") as tmp:
        env, explicit_user, _codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(Path(tmp))
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        install_graph_ir_fixture(explicit_user)
        installer = ROOT / skill_name / "scripts" / "windows" / "install.ps1"
        ps_command = (
            "function New-Item { throw 'forced symlink failure' }; "
            f"& '{installer}' --scope user --link"
        )
        result = run_powershell(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_command],
            env,
        )
        assert_result_ok(result, "link fallback install")
        assert_true((explicit_user / skill_name).is_dir(), "link fallback must copy the skill")
        assert_true(
            installed_kind(result.stdout, skill_name) == "copy-fallback",
            "link fallback output must report copy-fallback",
        )


def case_link_fallback_copies_when_symlink_creation_fails(powershell: str) -> None:
    for skill_name in GRAPH_IR_CONSUMERS:
        _case_link_fallback_copies_when_symlink_creation_fails(powershell, skill_name)


def _case_consumer_link_without_graph_ir_does_not_require_copy_dependency(
    powershell: str, skill_name: str
) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-consumer-link-") as tmp:
        env, explicit_user, _codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(Path(tmp))
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        installed = explicit_user / skill_name
        installed.mkdir(parents=True)
        (installed / "old-install.sentinel").write_text("replace after link succeeds", encoding="utf-8")
        installer = ROOT / skill_name / "scripts" / "windows" / "install.ps1"
        result = run_powershell(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(installer), "--scope", "user", "--link"],
            env,
        )
        assert_result_ok(result, "consumer link without installed Graph IR")
        kind = installed_kind(result.stdout, skill_name)
        assert_true(kind in {"symlink", "junction"}, f"consumer link must stay a link, got {kind!r}")
        assert_true(installed.is_symlink() or is_junction(installed), "consumer link must replace the old install")


def case_consumer_link_without_graph_ir_does_not_require_copy_dependency(powershell: str) -> None:
    for skill_name in GRAPH_IR_CONSUMERS:
        _case_consumer_link_without_graph_ir_does_not_require_copy_dependency(powershell, skill_name)


def _case_link_fallback_missing_graph_ir_preserves_existing_install(
    powershell: str, skill_name: str
) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-link-fallback-dependency-") as tmp:
        env, explicit_user, _codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(Path(tmp))
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
        installed = explicit_user / skill_name
        installed.mkdir(parents=True)
        sentinel = installed / "old-install.sentinel"
        sentinel.write_text("must survive failed fallback", encoding="utf-8")
        installer = ROOT / skill_name / "scripts" / "windows" / "install.ps1"
        ps_command = (
            "function New-Item { throw 'forced link failure' }; "
            "try { "
            f"& '{installer}' --scope user --link"
            " } catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }"
        )
        result = run_powershell(
            [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_command],
            env,
        )
        assert_true(result.returncode != 0, "missing-owner fallback must fail closed")
        combined = result.stdout + "\n" + result.stderr
        assert_true(
            "requires wuyong-task-wizard in the same skills root" in combined,
            f"missing-owner fallback must explain the dependency: {combined}",
        )
        assert_true(
            sentinel.read_text(encoding="utf-8") == "must survive failed fallback",
            "missing-owner fallback must preserve the previous install",
        )
        assert_true(
            not list(explicit_user.glob(f".{skill_name}.install.*")),
            "missing-owner fallback must clean its staging directory",
        )


def case_link_fallback_missing_graph_ir_preserves_existing_install(powershell: str) -> None:
    for skill_name in GRAPH_IR_CONSUMERS:
        _case_link_fallback_missing_graph_ir_preserves_existing_install(powershell, skill_name)


def case_install_transaction_rolls_back_and_stale_state_fails_closed(powershell: str) -> None:
    for skill_name in GRAPH_IR_CONSUMERS:
        installer = ROOT / skill_name / "scripts" / "windows" / "install.ps1"
        with tempfile.TemporaryDirectory(prefix="aiskill-install-rollback-") as tmp:
            env, explicit_user, *_ = base_env(Path(tmp))
            env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
            installed = explicit_user / skill_name
            installed.mkdir(parents=True)
            sentinel = installed / "old-install.sentinel"
            sentinel.write_text("must survive promotion failure", encoding="utf-8")
            ps_command = (
                "$script:moveCount = 0; "
                "function Move-Item { [CmdletBinding()] param([string]$LiteralPath, [string]$Destination); "
                "$script:moveCount++; if ($script:moveCount -eq 2) { throw 'forced promotion failure' }; "
                "Microsoft.PowerShell.Management\\Move-Item -LiteralPath $LiteralPath -Destination $Destination -ErrorAction Stop }; "
                f"& '{installer}' --scope user --link"
            )
            result = run_powershell(
                [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_command], env
            )
            assert_true(result.returncode != 0, f"{skill_name} must expose promotion failure")
            assert_true(
                sentinel.read_text(encoding="utf-8") == "must survive promotion failure",
                f"{skill_name} must restore the previous install after promotion failure",
            )
            assert_true(not list(explicit_user.glob(f".{skill_name}.*")), f"{skill_name} transaction debris remains")

        for state_name, message in (
            (f".{skill_name}.install.lock", "Active or stale installer lock"),
            (f".{skill_name}.install.backup", "Previous installer backup"),
            (f".{skill_name}.staging.orphan", "Previous installer staging"),
        ):
            with tempfile.TemporaryDirectory(prefix="aiskill-install-stale-") as tmp:
                env, explicit_user, *_ = base_env(Path(tmp))
                env["AISKILL_SKILLS_ROOT"] = str(explicit_user)
                installed = explicit_user / skill_name
                installed.mkdir(parents=True)
                sentinel = installed / "old-install.sentinel"
                sentinel.write_text("preserve on stale state", encoding="utf-8")
                state_path = explicit_user / state_name
                if state_name.endswith(".lock"):
                    state_path.write_text("stale", encoding="utf-8")
                else:
                    state_path.mkdir()
                result = run_powershell(
                    [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(installer), "--scope", "user", "--link"], env
                )
                assert_true(result.returncode != 0, f"{skill_name} must reject {state_name}")
                combined = result.stdout + "\n" + result.stderr
                assert_true(message in combined, f"{skill_name} must explain {state_name}: {combined}")
                assert_true(sentinel.is_file(), f"{skill_name} stale state must preserve the existing install")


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
        reported = {
            name: installed_kind(result.stdout, name)
            for name in PUBLIC_INSTALLABLE_SKILLS
        }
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
        reported = {
            name: installed_kind(result.stdout, name)
            for name in PUBLIC_INSTALLABLE_SKILLS
        }
        assert_true(
            all(kind == "copy-fallback" for kind in reported.values()),
            f"root installer link fallback must report copy-fallback for every skill, got {reported!r}",
        )


def case_archify_safenet_filesystem_adapters() -> None:
    installer = load_archify_installer_source()
    assert_true(
        installer.WINDOWS_RETRYABLE_RENAME_ERRORS == {5, 32, 33},
        "Windows rename retry set must stay limited to delete/share/lock conflicts",
    )

    with tempfile.TemporaryDirectory(prefix="archify-rename-retry-") as directory:
        root = Path(directory)
        source = root / "stage"
        destination = root / "archify"
        source.mkdir()
        attempts: list[int] = []
        delays: list[float] = []

        def transient(current: Path, target: Path) -> object:
            attempts.append(len(attempts) + 1)
            if len(attempts) < 3:
                raise simulated_windows_rename_error((5, 32)[len(attempts) - 1])
            return current.rename(target)

        identity = installer._rename_managed_directory(
            source,
            destination,
            rename_operation=transient,
            sleep_operation=delays.append,
        )
        installer._assert_managed_directory_rename_result(
            source,
            destination,
            identity,
        )
        assert_true(attempts == [1, 2, 3], f"unexpected retry attempts: {attempts}")
        assert_true(
            delays == list(installer.WINDOWS_DIRECTORY_RENAME_DELAYS[:2]),
            f"unexpected retry delays: {delays}",
        )

    with tempfile.TemporaryDirectory(prefix="archify-rename-exhausted-") as directory:
        root = Path(directory)
        source = root / "stage"
        destination = root / "archify"
        source.mkdir()
        attempts = []

        def permanent(_current: Path, _target: Path) -> object:
            attempts.append(len(attempts) + 1)
            raise simulated_windows_rename_error(33)

        try:
            installer._rename_managed_directory(
                source,
                destination,
                rename_operation=permanent,
                sleep_operation=lambda _delay: None,
            )
        except PermissionError:
            pass
        else:
            raise AssertionError("persistent sharing violation did not exhaust the retry budget")
        assert_true(
            len(attempts) == len(installer.WINDOWS_DIRECTORY_RENAME_DELAYS) + 1,
            f"persistent failure used an unexpected attempt count: {attempts}",
        )
        assert_true(source.is_dir() and not destination.exists(), "failed retry changed paths")

    with tempfile.TemporaryDirectory(prefix="archify-rename-target-race-") as directory:
        root = Path(directory)
        source = root / "stage"
        destination = root / "archify"
        source.mkdir()
        calls = 0

        def target_appears(_current: Path, target: Path) -> object:
            nonlocal calls
            calls += 1
            target.mkdir()
            raise simulated_windows_rename_error(5)

        try:
            installer._rename_managed_directory(
                source,
                destination,
                rename_operation=target_appears,
                sleep_operation=lambda _delay: None,
            )
        except installer.InstallError:
            pass
        else:
            raise AssertionError("rename retry did not block a newly appeared destination")
        assert_true(calls == 1, "destination race was retried")
        assert_true(
            source.is_dir() and destination.is_dir(),
            "destination race handling changed either participant",
        )

    with tempfile.TemporaryDirectory(prefix="archify-rename-identity-race-") as directory:
        root = Path(directory)
        source = root / "stage"
        destination = root / "archify"
        displaced = root / "displaced"
        source.mkdir()
        calls = 0

        def source_replaced(current: Path, _target: Path) -> object:
            nonlocal calls
            calls += 1
            current.rename(displaced)
            current.mkdir()
            raise simulated_windows_rename_error(5)

        try:
            installer._rename_managed_directory(
                source,
                destination,
                rename_operation=source_replaced,
                sleep_operation=lambda _delay: None,
            )
        except installer.InstallError:
            pass
        else:
            raise AssertionError("rename retry accepted a replaced staging directory")
        assert_true(calls == 1, "staging identity race was retried")
        assert_true(
            source.is_dir() and displaced.is_dir(),
            "staging identity race handling removed a participant",
        )

    with tempfile.TemporaryDirectory(prefix="archify-rename-other-error-") as directory:
        root = Path(directory)
        source = root / "stage"
        destination = root / "archify"
        source.mkdir()
        calls = 0

        def non_retryable(_current: Path, _target: Path) -> object:
            nonlocal calls
            calls += 1
            raise simulated_windows_rename_error(183)

        try:
            installer._rename_managed_directory(
                source,
                destination,
                rename_operation=non_retryable,
                sleep_operation=lambda _delay: None,
            )
        except PermissionError:
            pass
        else:
            raise AssertionError("non-retryable rename failure was retried or swallowed")
        assert_true(calls == 1, "non-retryable rename failure used multiple attempts")

    with tempfile.TemporaryDirectory(prefix="archify-readonly-cleanup-") as directory:
        root = Path(directory)
        managed = root / "managed"
        managed.mkdir()
        readonly = managed / "readonly.txt"
        readonly.write_text("readonly", encoding="utf-8")
        os.chmod(readonly, stat.S_IREAD)
        installer._remove_path(managed)
        assert_true(not managed.exists(), "managed read-only tree was not removed")

    with tempfile.TemporaryDirectory(prefix="archify-nested-link-cleanup-") as directory:
        root = Path(directory)
        managed = root / "managed"
        nested = managed / "nested-link"
        managed.mkdir()
        nested.write_text("fixture", encoding="utf-8")
        original_rmtree = installer.shutil.rmtree
        original_is_reparse = installer._is_reparse_point
        original_chmod = installer.os.chmod
        chmod_calls: list[str] = []
        retry_calls: list[str] = []
        permission_error = PermissionError(13, "simulated nested reparse denial")

        def trigger_nested_error(_path: Path, *, onerror: object) -> None:
            def retry(current: str) -> None:
                retry_calls.append(current)

            onerror(retry, str(nested), (PermissionError, permission_error, None))

        installer.shutil.rmtree = trigger_nested_error
        installer._is_reparse_point = lambda path: Path(path) == nested
        installer.os.chmod = lambda path, _mode: chmod_calls.append(str(path))
        try:
            try:
                installer._remove_path(managed)
            except PermissionError as error:
                assert_true(error is permission_error, "nested reparse error identity changed")
            else:
                raise AssertionError("nested reparse cleanup did not fail closed")
        finally:
            installer.shutil.rmtree = original_rmtree
            installer._is_reparse_point = original_is_reparse
            installer.os.chmod = original_chmod
        assert_true(not chmod_calls, "nested reparse cleanup changed path attributes")
        assert_true(not retry_calls, "nested reparse cleanup retried a deleting operation")
        assert_true(managed.is_dir(), "nested reparse cleanup changed the managed root")

    with tempfile.TemporaryDirectory(prefix="archify-copy-mode-") as directory:
        root = Path(directory)
        source = root / "source"
        destination = root / "destination"
        source.mkdir()
        source_file = source / "payload.txt"
        payload = b"payload"
        source_file.write_bytes(payload)
        os.chmod(source_file, stat.S_IREAD)
        digest = hashlib.sha1(
            f"blob {len(payload)}\0".encode("ascii") + payload,
            usedforsecurity=False,
        ).hexdigest()
        manifest = {
            "snapshot": {
                "files": [
                    {
                        "path": "payload.txt",
                        "mode": "100644",
                        "sha1": digest,
                        "bytes": len(payload),
                    }
                ]
            }
        }
        original_verify = installer.verify_tree
        installer.verify_tree = lambda _root, _manifest: {}
        try:
            installer._copy_manifest_tree(source, destination, manifest)
        finally:
            installer.verify_tree = original_verify
            os.chmod(source_file, stat.S_IWRITE | stat.S_IREAD)
        readonly_flag = getattr(stat, "FILE_ATTRIBUTE_READONLY", 1)
        attributes = int(getattr((destination / "payload.txt").stat(), "st_file_attributes", 0))
        assert_true(
            not attributes & readonly_flag,
            "managed copy inherited the Windows read-only attribute",
        )

    with tempfile.TemporaryDirectory(prefix="archify-manifest-identity-race-") as directory:
        root = Path(directory)
        staging_manifest = root / "staging.json"
        destination_manifest = root / "archify.upstream.json"
        displaced_manifest = root / "published-original.json"
        payload = b'{"fixture":true}\n'
        staging_manifest.write_bytes(payload)
        original_path_identity = installer._path_identity
        injected = False

        def replace_published_manifest(current: Path) -> tuple[int, int, int, int]:
            nonlocal injected
            if current == destination_manifest and current.exists() and not injected:
                destination_manifest.rename(displaced_manifest)
                destination_manifest.write_bytes(payload)
                injected = True
            return original_path_identity(current)

        installer._path_identity = replace_published_manifest
        try:
            try:
                installer._publish_manifest_without_overwrite(
                    staging_manifest,
                    destination_manifest,
                    payload,
                )
            except installer.InstallError as error:
                message = str(error)
            else:
                raise AssertionError("same-byte manifest occupant was accepted")
        finally:
            installer._path_identity = original_path_identity
        assert_true(injected, "post-publish manifest race was not injected")
        assert_true(
            "identity changed during publish" in message,
            f"post-publish manifest race reported the wrong failure: {message}",
        )
        assert_true(
            destination_manifest.read_bytes() == payload
            and displaced_manifest.read_bytes() == payload,
            "post-publish manifest race changed either participant",
        )

    for link_case in ("identity", "indirect-manifest", "manifest-occupant"):
        with tempfile.TemporaryDirectory(prefix=f"archify-link-{link_case}-") as directory:
            root = Path(directory)
            companion_root = root / ".wuyong-third-party"
            companion_root.mkdir()
            destination = companion_root / "archify"
            destination.mkdir()
            (destination / "link-fixture.txt").write_text("fixture", encoding="utf-8")
            destination_manifest = companion_root / "archify.upstream.json"
            source_root = ROOT / "3rd-project" / "archify"
            manifest_path = ROOT / "3rd-project" / "archify.upstream.json"
            manifest, manifest_bytes = installer._load_manifest_bytes(manifest_path)
            destination_manifest.write_bytes(manifest_bytes)
            identity = installer.verify_tree(source_root, manifest)
            original_resolve = Path.resolve
            original_is_reparse = installer._is_reparse_point
            original_verify = installer.verify_tree
            original_read_bytes = installer._read_regular_bytes
            original_chmod = installer.os.chmod
            displaced = companion_root / f"displaced-{link_case}"
            placeholder = b"concurrent-link-participant"
            injected = False
            chmod_calls: list[str] = []

            def synthetic_resolve(
                current: Path,
                *args: object,
                **kwargs: object,
            ) -> Path:
                if current == destination:
                    return source_root
                return original_resolve(current, *args, **kwargs)

            def synthetic_reparse(current: Path) -> bool:
                if current == destination:
                    return True
                if link_case == "indirect-manifest" and current == destination_manifest:
                    return True
                return original_is_reparse(current)

            def replace_link_during_verification(
                current: Path,
                current_manifest: dict[str, object],
            ) -> dict[str, object]:
                nonlocal injected
                observed = original_verify(current, current_manifest)
                if link_case == "identity" and current == source_root and not injected:
                    destination.rename(displaced)
                    destination.mkdir()
                    (destination / "intruder.txt").write_bytes(placeholder)
                    injected = True
                return observed

            def replace_manifest_after_read(current: Path) -> bytes:
                nonlocal injected
                observed = original_read_bytes(current)
                if (
                    link_case == "manifest-occupant"
                    and current == destination_manifest
                    and not injected
                ):
                    destination_manifest.rename(displaced)
                    destination_manifest.write_bytes(placeholder)
                    injected = True
                return observed

            def record_chmod(current: object, mode: int) -> None:
                if Path(current) == destination_manifest:
                    chmod_calls.append(str(current))
                    return
                original_chmod(current, mode)

            Path.resolve = synthetic_resolve
            installer._is_reparse_point = synthetic_reparse
            installer.verify_tree = replace_link_during_verification
            installer._read_regular_bytes = replace_manifest_after_read
            installer.os.chmod = record_chmod
            try:
                try:
                    installer._install_companion_locked(
                        companion_root=companion_root,
                        source=source_root,
                        manifest=manifest,
                        manifest_bytes=manifest_bytes,
                        identity=identity,
                        mode="link",
                    )
                except installer.InstallError as error:
                    message = str(error)
                else:
                    raise AssertionError(f"unsafe link {link_case} case was accepted")
            finally:
                Path.resolve = original_resolve
                installer._is_reparse_point = original_is_reparse
                installer.verify_tree = original_verify
                installer._read_regular_bytes = original_read_bytes
                installer.os.chmod = original_chmod
            if link_case == "identity":
                assert_true(injected, "link identity race was not injected")
                assert_true(
                    "link identity changed" in message,
                    f"link identity race reported the wrong failure: {message}",
                )
                assert_true(
                    (destination / "intruder.txt").read_bytes() == placeholder
                    and displaced.is_dir(),
                    "link identity race changed either participant",
                )
            elif link_case == "indirect-manifest":
                assert_true(
                    "manifest is missing or indirect" in message,
                    f"indirect link manifest reported the wrong failure: {message}",
                )
                assert_true(not chmod_calls, "indirect link manifest was chmodded")
                assert_true(
                    destination_manifest.read_bytes() == manifest_bytes,
                    "indirect link manifest was overwritten",
                )
            else:
                assert_true(injected, "link manifest race was not injected")
                assert_true(
                    "manifest changed during link verification" in message,
                    f"link manifest race reported the wrong failure: {message}",
                )
                assert_true(
                    destination_manifest.read_bytes() == placeholder
                    and displaced.read_bytes() == manifest_bytes,
                    "link manifest race changed either participant",
                )
            assert_true(
                not list(companion_root.glob(".archify-stage-*"))
                and not list(companion_root.glob(".archify-manifest-*"))
                and not list(companion_root.glob(".archify-backup-*")),
                f"link {link_case} case left transaction artifacts",
            )

    for replacement_kind in ("directory", "manifest"):
        with tempfile.TemporaryDirectory(
            prefix=f"archify-verified-{replacement_kind}-race-"
        ) as directory:
            root = Path(directory)
            companion_root = root / ".wuyong-third-party"
            companion_root.mkdir()
            source_root = ROOT / "3rd-project" / "archify"
            manifest_path = ROOT / "3rd-project" / "archify.upstream.json"
            manifest, manifest_bytes = installer._load_manifest_bytes(manifest_path)
            identity = installer.verify_tree(source_root, manifest)
            installer._install_companion_locked(
                companion_root=companion_root,
                source=source_root,
                manifest=manifest,
                manifest_bytes=manifest_bytes,
                identity=identity,
                mode="copy",
            )
            destination = companion_root / "archify"
            destination_manifest = companion_root / "archify.upstream.json"
            displaced = companion_root / f"displaced-{replacement_kind}"
            placeholder = (
                b"replacement-directory" if replacement_kind == "directory"
                else b"replacement-manifest"
            )
            original_verify = installer.verify_tree
            original_write_manifest = installer._write_manifest_staging
            destination_checks = 0
            race_injected = False

            def force_upgrade(
                current: Path,
                current_manifest: dict[str, object],
            ) -> dict[str, object]:
                nonlocal destination_checks
                observed = original_verify(current, current_manifest)
                if current == destination:
                    destination_checks += 1
                    if destination_checks == 1:
                        changed = dict(observed)
                        changed["tree"] = "forced-upgrade"
                        return changed
                return observed

            def replace_verified_old_object(current: Path, content: bytes) -> None:
                nonlocal race_injected
                original_write_manifest(current, content)
                if race_injected:
                    return
                race_injected = True
                if replacement_kind == "directory":
                    destination.rename(displaced)
                    destination.mkdir()
                    (destination / "intruder.txt").write_bytes(placeholder)
                else:
                    destination_manifest.rename(displaced)
                    destination_manifest.write_bytes(placeholder)

            installer.verify_tree = force_upgrade
            installer._write_manifest_staging = replace_verified_old_object
            try:
                try:
                    installer._install_companion_locked(
                        companion_root=companion_root,
                        source=source_root,
                        manifest=manifest,
                        manifest_bytes=manifest_bytes,
                        identity=identity,
                        mode="copy",
                    )
                except installer.InstallError:
                    pass
                else:
                    raise AssertionError(
                        f"verified {replacement_kind} replacement was accepted"
                    )
            finally:
                installer.verify_tree = original_verify
                installer._write_manifest_staging = original_write_manifest
            assert_true(race_injected, f"{replacement_kind} race was not injected")
            if replacement_kind == "directory":
                assert_true(
                    (destination / "intruder.txt").read_bytes() == placeholder,
                    "replacement directory was changed or moved",
                )
                assert_true(displaced.is_dir(), "verified original directory was removed")
                assert_true(
                    destination_manifest.read_bytes() == manifest_bytes,
                    "directory race changed the verified manifest",
                )
            else:
                assert_true(
                    destination_manifest.read_bytes() == placeholder,
                    "replacement manifest was changed or moved",
                )
                assert_true(
                    displaced.read_bytes() == manifest_bytes,
                    "verified original manifest was removed",
                )
                assert_true(
                    original_verify(destination, manifest) == identity,
                    "manifest race changed the managed directory",
                )
            assert_true(
                not list(companion_root.glob(".archify-backup-*"))
                and not list(companion_root.glob(".archify-manifest-backup-*.json")),
                f"{replacement_kind} race created a managed backup",
            )

    with tempfile.TemporaryDirectory(prefix="archify-recovery-occupancy-") as directory:
        root = Path(directory)
        companion_root = root / ".wuyong-third-party"
        companion_root.mkdir()
        source_root = ROOT / "3rd-project" / "archify"
        manifest_path = ROOT / "3rd-project" / "archify.upstream.json"
        manifest, manifest_bytes = installer._load_manifest_bytes(manifest_path)
        identity = installer.verify_tree(source_root, manifest)
        first = installer._install_companion_locked(
            companion_root=companion_root,
            source=source_root,
            manifest=manifest,
            manifest_bytes=manifest_bytes,
            identity=identity,
            mode="copy",
        )
        assert_true(first["status"] == "installed", "recovery fixture install failed")
        destination = companion_root / "archify"
        original_verify = installer.verify_tree
        original_rename = installer._rename_managed_directory
        destination_checks = 0
        rename_calls = 0

        def force_upgrade(current: Path, current_manifest: dict[str, object]) -> dict[str, object]:
            nonlocal destination_checks
            observed = original_verify(current, current_manifest)
            if current == destination:
                destination_checks += 1
                if destination_checks == 1:
                    changed = dict(observed)
                    changed["tree"] = "forced-upgrade"
                    return changed
            return observed

        def occupy_publish_target(
            current: Path,
            target: Path,
            **kwargs: object,
        ) -> tuple[int, int, int, int]:
            nonlocal rename_calls
            rename_calls += 1
            if rename_calls == 2:
                target.mkdir()
                (target / "intruder.txt").write_text("intruder", encoding="utf-8")
                raise installer.InstallError("simulated destination appearance")
            return original_rename(current, target, **kwargs)

        installer.verify_tree = force_upgrade
        installer._rename_managed_directory = occupy_publish_target
        try:
            try:
                installer._install_companion_locked(
                    companion_root=companion_root,
                    source=source_root,
                    manifest=manifest,
                    manifest_bytes=manifest_bytes,
                    identity=identity,
                    mode="copy",
                )
            except installer.InstallError as error:
                message = str(error)
            else:
                raise AssertionError("occupied publish target did not block installation")
        finally:
            installer.verify_tree = original_verify
            installer._rename_managed_directory = original_rename
        assert_true(
            "automatic recovery was incomplete" in message,
            f"occupied target did not report incomplete recovery: {message}",
        )
        assert_true(
            (destination / "intruder.txt").read_text(encoding="utf-8") == "intruder",
            "recovery changed the newly appeared destination",
        )
        assert_true(
            not (companion_root / "archify.upstream.json").exists(),
            "old manifest was restored beside a newly appeared destination",
        )
        backups = list(companion_root.glob(".archify-backup-*"))
        manifest_backups = list(companion_root.glob(".archify-manifest-backup-*.json"))
        assert_true(
            len(backups) == 1 and len(manifest_backups) == 1,
            "occupied target recovery did not retain exactly one managed backup pair",
        )
        assert_true(
            original_verify(backups[0], manifest) == identity
            and manifest_backups[0].read_bytes() == manifest_bytes,
            "retained backup pair does not match the original managed installation",
        )

    with tempfile.TemporaryDirectory(prefix="archify-manifest-occupancy-") as directory:
        root = Path(directory)
        companion_root = root / ".wuyong-third-party"
        companion_root.mkdir()
        source_root = ROOT / "3rd-project" / "archify"
        manifest_path = ROOT / "3rd-project" / "archify.upstream.json"
        manifest, manifest_bytes = installer._load_manifest_bytes(manifest_path)
        identity = installer.verify_tree(source_root, manifest)
        installer._install_companion_locked(
            companion_root=companion_root,
            source=source_root,
            manifest=manifest,
            manifest_bytes=manifest_bytes,
            identity=identity,
            mode="copy",
        )
        destination = companion_root / "archify"
        destination_manifest = companion_root / "archify.upstream.json"
        placeholder = b"concurrent-manifest-occupant"
        original_verify = installer.verify_tree
        original_rename = installer._rename_managed_directory
        destination_checks = 0
        rename_calls = 0

        def force_manifest_upgrade(
            current: Path,
            current_manifest: dict[str, object],
        ) -> dict[str, object]:
            nonlocal destination_checks
            observed = original_verify(current, current_manifest)
            if current == destination:
                destination_checks += 1
                if destination_checks == 1:
                    changed = dict(observed)
                    changed["tree"] = "forced-upgrade"
                    return changed
            return observed

        def occupy_manifest_target(
            current: Path,
            target: Path,
            **kwargs: object,
        ) -> tuple[int, int, int, int]:
            nonlocal rename_calls
            rename_calls += 1
            renamed_identity = original_rename(current, target, **kwargs)
            if rename_calls == 2:
                destination_manifest.write_bytes(placeholder)
            return renamed_identity

        installer.verify_tree = force_manifest_upgrade
        installer._rename_managed_directory = occupy_manifest_target
        try:
            try:
                installer._install_companion_locked(
                    companion_root=companion_root,
                    source=source_root,
                    manifest=manifest,
                    manifest_bytes=manifest_bytes,
                    identity=identity,
                    mode="copy",
                )
            except installer.InstallError as error:
                message = str(error)
            else:
                raise AssertionError("manifest occupant was silently overwritten")
        finally:
            installer.verify_tree = original_verify
            installer._rename_managed_directory = original_rename
        assert_true(
            "automatic recovery was incomplete" in message,
            f"manifest occupant did not report incomplete recovery: {message}",
        )
        assert_true(
            destination_manifest.read_bytes() == placeholder,
            "manifest occupant content was changed",
        )
        assert_true(
            original_verify(destination, manifest) == identity,
            "old managed directory was not restored after manifest occupancy",
        )
        manifest_backups = list(
            companion_root.glob(".archify-manifest-backup-*.json")
        )
        assert_true(
            len(manifest_backups) == 1
            and manifest_backups[0].read_bytes() == manifest_bytes,
            "old manifest backup was not retained after manifest occupancy",
        )


def case_archify_provider_facade() -> None:
    installer = load_archify_installer_source()
    source_text = ARCHIFY_INSTALLER_SOURCE.read_text(encoding="utf-8")
    for retired_name in (
        "def verify_tree(",
        "def _install_companion_locked(",
        "def _copy_manifest_tree(",
        "archify-install.lock",
    ):
        assert_true(
            retired_name not in source_text,
            f"Archify compatibility facade retained old install state: {retired_name}",
        )

    with tempfile.TemporaryDirectory(prefix="archify-provider-facade-") as directory:
        root = Path(directory)
        calls: list[str] = []

        class FakeResolver:
            @staticmethod
            def resolve_provider(_root: Path, provider_id: str) -> dict[str, object]:
                calls.append(provider_id)
                return {
                    "id": provider_id,
                    "installation_id": "installation-fixture",
                    "runtime_root": str(root / ".wuyong-third-party" / provider_id),
                    "active_version": "2.15.0" if provider_id == "archify" else "fixture",
                    "provider_source_revision": (
                        "98648ce928d2bda5516ec85b699e0b1ae8530885"
                        if provider_id == "archify"
                        else "fixture"
                    ),
                }

        original_loader = installer._load_provider_resolver
        installer._load_provider_resolver = lambda: FakeResolver
        before = sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))
        try:
            result = installer.install_companion(root)
        finally:
            installer._load_provider_resolver = original_loader
        after = sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))
        assert_true(before == after, "Archify compatibility facade wrote to the install root")
        assert_true(
            calls == list(installer.PROVIDER_IDS),
            f"Archify facade did not resolve the complete Provider group: {calls!r}",
        )
        assert_true(
            result["status"] == "ready"
            and result["provider_id"] == "archify"
            and result["install_kind"] == "managed-provider"
            and result["writes"] == [],
            f"Archify facade result is invalid: {result!r}",
        )

        class MissingResolver:
            @staticmethod
            def resolve_provider(_root: Path, provider_id: str) -> dict[str, object]:
                if provider_id == "xerj":
                    raise ValueError("fixture unavailable")
                return {
                    "id": provider_id,
                    "installation_id": "installation-fixture",
                    "runtime_root": str(root),
                }

        installer._load_provider_resolver = lambda: MissingResolver
        try:
            try:
                installer.install_companion(root)
            except installer.InstallError as error:
                assert_true(
                    "complete managed Provider group" in str(error)
                    and "xerj" in str(error),
                    f"missing Provider reported the wrong error: {error}",
                )
            else:
                raise AssertionError("Archify facade accepted an incomplete Provider group")
        finally:
            installer._load_provider_resolver = original_loader

        try:
            installer.install_companion(root, source=root / "custom-archify")
        except installer.InstallError as error:
            assert_true(
                "custom Archify snapshot installation is retired" in str(error),
                f"custom snapshot reported the wrong error: {error}",
            )
        else:
            raise AssertionError("Archify facade accepted a custom snapshot")


def case_routing_sync_failure_blocks_installation_writes(powershell: str) -> None:
    with tempfile.TemporaryDirectory(prefix="aiskill-routing-sync-failure-") as tmp:
        tmpdir = Path(tmp)
        env, explicit_user, _codex_home, _fallback_user_root, _fallback_codex_root, _home = base_env(tmpdir)
        log_path = prepend_sync_failure_shims(env, tmpdir)
        env["AISKILL_SKILLS_ROOT"] = str(explicit_user)

        root_result = run_powershell(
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
                "--skip-codex-tui-keymap-check",
            ],
            env,
        )
        assert_true(root_result.returncode != 0, "root installer must stop on routing sync failure")
        assert_true(
            not any(explicit_user.glob("wuyong-*")),
            "root routing sync failure must occur before any Skill installation",
        )

        existing = explicit_user / "wuyong-task-wizard"
        existing.mkdir(parents=True)
        sentinel = existing / "keep.txt"
        sentinel.write_text("keep", encoding="utf-8")
        wizard_result = run_powershell(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT / "wuyong-task-wizard" / "scripts" / "windows" / "install.ps1"),
                "--scope",
                "user",
                "--copy",
            ],
            env,
        )
        assert_true(wizard_result.returncode != 0, "Wizard installer must stop on routing sync failure")
        assert_true(
            sentinel.read_text(encoding="utf-8") == "keep",
            "sync failure must not remove an existing Wizard install",
        )
        assert_true(
            not (explicit_user / ".wuyong-third-party" / "archify").exists(),
            "sync failure must occur before Archify companion installation",
        )
        sync_calls = [
            line
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if "sync_wizard_routing_runtime.py.source" in line
        ]
        assert_true(len(sync_calls) == 2, f"expected root and Wizard sync checks, got {sync_calls!r}")
        assert_true(
            all(
                "--check" in line and "--format json" in line and "--write" not in line
                for line in sync_calls
            ),
            f"installers must invoke only the fixed read-only sync check, got {sync_calls!r}",
        )


def case_root_platform_provider_first_and_legacy_skip_contract() -> None:
    windows = (ROOT / "platform" / "windows" / "install.ps1").read_text(
        encoding="utf-8"
    )
    posix = {
        name: (ROOT / "platform" / name / "install.sh").read_text(encoding="utf-8")
        for name in ("linux", "macos")
    }

    manager_position = windows.index('"provider_manager.py"')
    registry_install_position = windows.index("$publicInstallableSkills =")
    assert_true(
        manager_position < registry_install_position,
        "Windows standard install must call Provider Manager before the legacy Registry loop",
    )
    assert_true(
        '"--install-skills"' in windows[manager_position:registry_install_position],
        "Windows Provider Manager invocation must own Registry-based Skill installation",
    )
    assert_true(
        'elseif ($arg -eq "--skip-legacy-providers")' in windows
        and '$bootstrapArgs += "--skip-legacy-providers"' in windows,
        "Windows must explicitly forward --skip-legacy-providers only to Provider Manager",
    )

    for name, text in posix.items():
        manager_position = text.index('"$repo_dir/scripts/provider_manager.py"')
        registry_install_position = text.index("public_installable_skills=")
        assert_true(
            manager_position < registry_install_position,
            f"{name} standard install must call Provider Manager before the legacy Registry loop",
        )
        assert_true(
            "--install-skills" in text[manager_position:registry_install_position],
            f"{name} Provider Manager invocation must own Registry-based Skill installation",
        )
        assert_true(
            "--skip-legacy-providers)" in text
            and "bootstrap_args+=(--skip-legacy-providers)" in text,
            f"{name} must explicitly forward --skip-legacy-providers only to Provider Manager",
        )

    execution_sources = [
        (ROOT / "install.ps1").read_text(encoding="utf-8"),
        (ROOT / "install.sh").read_text(encoding="utf-8"),
        windows,
        *posix.values(),
        (ROOT / "scripts" / "provider_manager.py").read_text(encoding="utf-8"),
    ]
    forbidden_patterns = (
        r"\bgraphify\s+install\b",
        r"\bcode-review-graph\s+install\b",
        r"\bcodegraph\s+install\b",
        r"\bcodegraph\s+upgrade\b",
        r"\bcodegraph\s+daemon\s+start\b",
        r"\bnpx\s+skills\s+(?:add|use)\b[^\n]*archify",
        r"\bnpm\s+install\s+-g\b",
    )
    import re

    for pattern in forbidden_patterns:
        assert_true(
            not any(re.search(pattern, text, re.IGNORECASE) for text in execution_sources),
            f"installer execution source contains a forbidden upstream install path: {pattern}",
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
    case_archify_provider_facade()
    case_missing_parent_localappdata_uses_external_temp(powershell)
    case_static_all_installers_have_same_scope_functions()
    case_internal_module_default_user_scope_is_blocked(powershell)
    case_internal_module_explicit_user_scope_is_blocked(powershell)
    case_codex_home_scope_prefers_codex_home_then_userprofile(powershell)
    case_claude_home_scope_prefers_claude_config_dir_then_userprofile(powershell)
    case_gemini_home_scope_prefers_gemini_cli_home_then_userprofile(powershell)
    case_task_wizard_link_install_contains_internal_modules(powershell)
    case_link_fallback_copies_when_symlink_creation_fails(powershell)
    case_consumer_link_without_graph_ir_does_not_require_copy_dependency(powershell)
    case_link_fallback_missing_graph_ir_preserves_existing_install(powershell)
    case_install_transaction_rolls_back_and_stale_state_fails_closed(powershell)
    case_root_installer_default_check_only_does_not_write_codex_config(powershell)
    case_root_installer_link_installs_all_skills_as_links(powershell)
    case_root_installer_link_fallback_copies_all_skills(powershell)
    case_routing_sync_failure_blocks_installation_writes(powershell)
    case_root_platform_provider_first_and_legacy_skip_contract()
    assert_no_cwd_module_analysis_cache("after Windows install-scope selftest")
    print("PASS install scope Windows selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
