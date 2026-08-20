#!/usr/bin/env python3
"""Static guard for Windows healthcheck and platform boundary assumptions."""

from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BARE_PY_LAUNCHER = re.compile(r"^\s*py\s+-3(?:\s|$)")
BARE_PYTHON3 = re.compile(r"^\s*&?\s*python3(?:\s|\(|$)")
BARE_POWERSHELL = re.compile(r"^\s*&?\s*powershell(?:\.exe)?(?:\s|$)", re.IGNORECASE)
UNSAFE_PID_PROBE = re.compile(r"os\.kill\s*\([^,\n]+,\s*0\s*\)")
PID_PROBE_ALLOWLIST = {
    "scripts/run_windows_platform_boundary_selftest.py",
    "wuyong-task-wizard/internal-runtime/foundation/selftests/test_bounded_subprocess.py",
    "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/process_liveness.py",
}


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def main() -> int:
    problems: list[str] = []

    platform_installer = ROOT / "platform" / "windows" / "install.ps1"
    installer_text = platform_installer.read_text(encoding="utf-8-sig", errors="replace")
    if "--fix-codex-tui-keymap" not in installer_text or "$fixCodexTuiKeymap" not in installer_text:
        problems.append("platform/windows/install.ps1: missing explicit --fix-codex-tui-keymap opt-in switch")
    if not re.search(r"(?m)^\$fixCodexTuiKeymap\s*=\s*\$false", installer_text):
        problems.append("platform/windows/install.ps1: Codex TUI keymap guard must default to check-only")
    if re.search(r"(?m)^\$fixCodexTuiKeymap\s*=\s*\$true", installer_text):
        problems.append("platform/windows/install.ps1: Codex TUI keymap guard must not default to fix mode")
    if "--skip-codex-tui-keymap-check" not in installer_text or "$skipCodexTuiKeymapCheck" not in installer_text:
        problems.append("platform/windows/install.ps1: missing --skip-codex-tui-keymap-check escape hatch")
    if "$installerArgs" not in installer_text or "& $install @args" in installer_text:
        problems.append("platform/windows/install.ps1: wrapper-only keymap args must be stripped before invoking child installers")
    if "codex_tui_keymap_guard.py" not in installer_text or '"--format", "json"' not in installer_text:
        problems.append("platform/windows/install.ps1: must run codex_tui_keymap_guard.py in JSON check mode")
    if '"--fix"' not in installer_text or "if ($Fix)" not in installer_text:
        problems.append("platform/windows/install.ps1: --fix must be gated inside Invoke-CodexTuiKeymapGuard")
    if "Invoke-CodexTuiKeymapGuard -Fix:$fixCodexTuiKeymap" not in installer_text:
        problems.append("platform/windows/install.ps1: installer must pass only the explicit fix switch to the keymap guard")
    if "Write-Warning" not in installer_text or "--fix-codex-tui-keymap" not in installer_text:
        problems.append("platform/windows/install.ps1: check-only failure must tell users the explicit fix command")
    if "without --no-fix-codex-tui-keymap" in installer_text:
        problems.append("platform/windows/install.ps1: check-only warning must not imply fix is the default installer mode")

    selftest_paths = sorted(
        {
            *ROOT.glob("wuyong-*/scripts/windows/self-test.ps1"),
            *ROOT.glob("wuyong-*/scripts/self-test.ps1"),
            *ROOT.glob("wuyong-*/selftests/*.ps1"),
        }
    )
    for path in selftest_paths:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if BARE_PY_LAUNCHER.search(line):
                problems.append(f"{rel(path)}:{lineno}: use Invoke-Python3 instead of bare py -3")
            if BARE_PYTHON3.search(line):
                problems.append(f"{rel(path)}:{lineno}: use Invoke-Python3 instead of bare python3")
            if BARE_POWERSHELL.search(line):
                problems.append(f"{rel(path)}:{lineno}: avoid bare powershell; call the target script in the current PowerShell or probe pwsh/powershell fallback")
        if "$repoSelftest" in text and "Test-Path -LiteralPath $repoSelftest" not in text:
            problems.append(f"{rel(path)}: repo-level selftest must be optional after installation")
        if "function Invoke-Python3" in text and "Python command failed with exit code" not in text:
            problems.append(f"{rel(path)}: Invoke-Python3 must fail on non-zero Python exit codes")

    for path in sorted(ROOT.glob("scripts/run_worktree_*_selftest.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        body = "\n".join(text.splitlines()[1:])
        if '"python3"' in body or "'python3'" in body:
            problems.append(f"{rel(path)}: use sys.executable for subprocess Python calls")
        if "python3 -c" in body:
            problems.append(f"{rel(path)}: build inline Python validation commands from sys.executable")

    python_paths = sorted(list(ROOT.glob("scripts/**/*.py")) + list(ROOT.glob("wuyong-*/**/*.py")))
    for path in python_paths:
        relative = rel(path)
        text = path.read_text(encoding="utf-8", errors="replace")
        if relative in PID_PROBE_ALLOWLIST:
            if "OpenProcess" not in text or "GetExitCodeProcess" not in text:
                problems.append(f"{relative}: Windows pid liveness helper must use non-terminating OpenProcess/GetExitCodeProcess")
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if UNSAFE_PID_PROBE.search(line):
                problems.append(f"{relative}:{lineno}: do not use os.kill(pid, 0) for pid liveness; unsafe on Windows")

    if problems:
        print("FAIL windows platform boundary selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1

    print("PASS windows platform boundary selftest")
    print("checked: Windows installer Codex TUI keymap guard, self-test Python launcher fallback, worktree selftest Python command portability, safe pid liveness probes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
