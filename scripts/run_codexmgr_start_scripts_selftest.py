#!/usr/bin/env python3
"""Selftest codexmgr cross-platform local-only start scripts."""

from __future__ import annotations

import json
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "codexmgr" / "scripts" / "start_codexmgr.py"
STOPPER = ROOT / "codexmgr" / "scripts" / "stop_codexmgr.py"
POSIX_WRAPPER = ROOT / "codexmgr" / "scripts" / "start_codexmgr.sh"
MACOS_WRAPPER = ROOT / "codexmgr" / "scripts" / "start_codexmgr_macos.sh"
MACOS_COMMAND_WRAPPER = ROOT / "codexmgr" / "scripts" / "start_codexmgr.command"
POWERSHELL_WRAPPER = ROOT / "codexmgr" / "scripts" / "start_codexmgr.ps1"
BAT_WRAPPER = ROOT / "codexmgr" / "scripts" / "start_codexmgr.bat"
STOP_POSIX_WRAPPER = ROOT / "codexmgr" / "scripts" / "stop_codexmgr.sh"
STOP_MACOS_COMMAND_WRAPPER = ROOT / "codexmgr" / "scripts" / "stop_codexmgr.command"
STOP_POWERSHELL_WRAPPER = ROOT / "codexmgr" / "scripts" / "stop_codexmgr.ps1"
STOP_BAT_WRAPPER = ROOT / "codexmgr" / "scripts" / "stop_codexmgr.bat"


def load_stop_module():
    spec = importlib.util.spec_from_file_location("stop_codexmgr_selftest", STOPPER)
    if spec is None or spec.loader is None:
        raise AssertionError("failed to load stop_codexmgr.py module spec")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def run_command(command: list[str], *, expect_ok: bool = True) -> tuple[dict, str]:
    completed = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    output = (completed.stdout or "") + (completed.stderr or "")
    data: dict = {}
    if completed.stdout.strip().startswith("{"):
        data = json.loads(completed.stdout.strip().splitlines()[-1])
    if expect_ok and completed.returncode != 0:
        raise AssertionError(f"command failed: {command}\nstdout={completed.stdout}\nstderr={completed.stderr}")
    if not expect_ok and completed.returncode == 0:
        raise AssertionError(f"command unexpectedly succeeded: {command}\nstdout={completed.stdout}")
    return data, output


def powershell_file_command(powershell: str, script: Path, *args: str) -> list[str]:
    command = [powershell, "-NoProfile"]
    if sys.platform == "win32":
        command.extend(["-ExecutionPolicy", "Bypass"])
    command.extend(["-File", str(script), *args])
    return command


def assert_no_token_leak(problems: list[str], text: str, label: str) -> None:
    if "?token=" in text:
        problems.append(f"{label} leaked token query URL")
    if '"token":' in text:
        problems.append(f"{label} printed token field")


def fake_process_kwargs() -> dict[str, object]:
    kwargs: dict[str, object] = {
        "cwd": ROOT,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    return kwargs


def main() -> int:
    problems: list[str] = []
    for path in (
        LAUNCHER,
        STOPPER,
        POSIX_WRAPPER,
        MACOS_WRAPPER,
        MACOS_COMMAND_WRAPPER,
        POWERSHELL_WRAPPER,
        BAT_WRAPPER,
        STOP_POSIX_WRAPPER,
        STOP_MACOS_COMMAND_WRAPPER,
        STOP_POWERSHELL_WRAPPER,
        STOP_BAT_WRAPPER,
    ):
        if not path.exists():
            problems.append(f"missing file: {path.relative_to(ROOT)}")

    help_completed = subprocess.run(
        [sys.executable, str(LAUNCHER), "--help"],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    help_text = (help_completed.stdout or "") + (help_completed.stderr or "")
    if help_completed.returncode != 0:
        problems.append("start_codexmgr.py --help failed")
    assert_no_token_leak(problems, help_text, "help")

    stop_help_completed = subprocess.run(
        [sys.executable, str(STOPPER), "--help"],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    stop_help_text = (stop_help_completed.stdout or "") + (stop_help_completed.stderr or "")
    if stop_help_completed.returncode != 0:
        problems.append("stop_codexmgr.py --help failed")
    assert_no_token_leak(problems, stop_help_text, "stop help")

    stop_module = load_stop_module()
    resolver = getattr(stop_module, "resolve_windows_powershell", None)
    if resolver is None:
        problems.append("stop_codexmgr.py is missing resolve_windows_powershell")
    else:
        original_which = stop_module.shutil.which
        try:
            calls: list[str] = []

            def fake_which(name: str) -> str | None:
                calls.append(name)
                return None

            stop_module.shutil.which = fake_which
            if resolver() is not None:
                problems.append("PowerShell resolver should return None when no shell is found")
            if calls != ["pwsh", "powershell", "powershell.exe"]:
                problems.append(f"PowerShell resolver fallback order mismatch: {calls}")

            def fake_pwsh(name: str) -> str | None:
                return "C:\\Tools\\pwsh.exe" if name == "pwsh" else None

            stop_module.shutil.which = fake_pwsh
            if resolver() != "C:\\Tools\\pwsh.exe":
                problems.append("PowerShell resolver should prefer pwsh")
        finally:
            stop_module.shutil.which = original_which

    with tempfile.TemporaryDirectory(prefix="codexmgr-start-") as raw:
        root = Path(raw) / "root"
        static_plan, static_text = run_command(
            [sys.executable, str(LAUNCHER), "--mode", "static", "--dry-run", "--task-context-root", str(root)]
        )
        if static_plan.get("status") != "planned":
            problems.append(f"static dry-run status mismatch: {static_plan}")
        if static_plan.get("host") != "127.0.0.1":
            problems.append(f"static dry-run host mismatch: {static_plan.get('host')}")
        if static_plan.get("would_open_browser") is not False:
            problems.append("static dry-run would_open_browser is not false")
        if static_plan.get("would_install_frontend_deps") is not False:
            problems.append("static dry-run would_install_frontend_deps default is not false")
        if static_plan.get("would_install_backend_deps") is not False:
            problems.append("static dry-run would_install_backend_deps default is not false")
        assert_no_token_leak(problems, static_text, "static dry-run")

        dev_plan, dev_text = run_command([sys.executable, str(LAUNCHER), "--mode", "dev", "--dry-run", "--frontend-port", "5173"])
        frontend_command = dev_plan.get("frontend_command") or []
        if not any("npm" in str(part) for part in frontend_command):
            problems.append(f"dev dry-run frontend_command does not contain npm: {frontend_command}")
        if dev_plan.get("frontend_env", {}).get("VITE_CODEXMGR_API") != f"http://127.0.0.1:{dev_plan.get('port')}":
            problems.append(f"dev dry-run VITE_CODEXMGR_API mismatch: {dev_plan.get('frontend_env')}")
        assert_no_token_leak(problems, dev_text, "dev dry-run")

        fail_plan, fail_text = run_command([sys.executable, str(LAUNCHER), "--host", "0.0.0.0", "--dry-run"], expect_ok=False)
        if fail_plan.get("status") != "FAIL":
            problems.append(f"0.0.0.0 dry-run did not fail with JSON status: {fail_plan}")
        assert_no_token_leak(problems, fail_text, "failed dry-run")

        stop_plan, stop_text = run_command([sys.executable, str(STOPPER), "--dry-run", "--json", "--port", "9876"])
        if stop_plan.get("status") not in {"planned", "not_found"}:
            problems.append(f"stop dry-run status mismatch: {stop_plan}")
        if stop_plan.get("sqlite_touched") is not False or stop_plan.get("database_mutation") is not False:
            problems.append(f"stop dry-run must not touch sqlite: {stop_plan}")
        if stop_plan.get("force_kill_used") is not False:
            problems.append(f"stop dry-run unexpectedly force-kills: {stop_plan}")
        assert_no_token_leak(problems, stop_text, "stop dry-run")

        fake_port = "19876"
        fake = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import time; time.sleep(60)",
                "codexmgr/scripts/run_codexmgr.py",
                "--port",
                fake_port,
            ],
            **fake_process_kwargs(),
        )
        try:
            stop_fake_args = [sys.executable, str(STOPPER), "--json", "--port", fake_port, "--pid", str(fake.pid)]
            time_to_start = subprocess.run(
                [*stop_fake_args, "--dry-run"],
                cwd=ROOT,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            dry_payload = json.loads(time_to_start.stdout)
            scan_restricted = (
                sys.platform == "win32"
                and dry_payload.get("status") == "blocked"
                and any(item.get("reason") == "pid-not-visible-in-codexmgr-process-scan" for item in dry_payload.get("rejected_pids", []))
            )
            if scan_restricted:
                if dry_payload.get("sqlite_touched") is not False or dry_payload.get("database_mutation") is not False:
                    problems.append(f"restricted stop scan touched sqlite metadata unexpectedly: {dry_payload}")
                if dry_payload.get("force_kill_used") is not False:
                    problems.append(f"restricted stop scan used force kill unexpectedly: {dry_payload}")
            else:
                if dry_payload.get("status") != "planned" or dry_payload.get("matched_count") != 1:
                    problems.append(f"stop dry-run did not detect fake codexmgr process: {dry_payload}")
                if any(item.get("kind") == "explicit-pid" for item in dry_payload.get("matched_processes", [])):
                    problems.append(f"stop dry-run used unsafe explicit-pid fallback: {dry_payload}")
                stop_completed = subprocess.run(
                    [*stop_fake_args, "--timeout", "5"],
                    cwd=ROOT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    capture_output=True,
                    check=False,
                )
                stop_payload = json.loads(stop_completed.stdout)
                if stop_completed.returncode != 0 or stop_payload.get("status") != "ok":
                    problems.append(f"stop did not gracefully terminate fake codexmgr process: {stop_payload}")
                if stop_payload.get("sqlite_touched") is not False or stop_payload.get("database_mutation") is not False:
                    problems.append(f"stop touched sqlite metadata unexpectedly: {stop_payload}")
                if stop_payload.get("force_kill_used") is not False:
                    problems.append(f"stop used force kill unexpectedly: {stop_payload}")
                if stop_payload.get("windows_ctrl_break_event_used") is not False:
                    problems.append(f"stop used Windows CTRL_BREAK_EVENT unexpectedly: {stop_payload}")
        finally:
            if fake.poll() is None:
                fake.terminate()
                try:
                    fake.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    fake.kill()
                    fake.wait(timeout=5)

        plain = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            **fake_process_kwargs(),
        )
        try:
            blocked_completed = subprocess.run(
                [sys.executable, str(STOPPER), "--json", "--pid", str(plain.pid), "--dry-run"],
                cwd=ROOT,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            blocked_payload = json.loads(blocked_completed.stdout)
            if blocked_completed.returncode == 0 or blocked_payload.get("status") != "blocked":
                problems.append(f"stop allowed non-codexmgr explicit PID: {blocked_payload}")
            if plain.poll() is not None:
                problems.append("stop dry-run for non-codexmgr explicit PID terminated the process")
        finally:
            if plain.poll() is None:
                plain.terminate()
                try:
                    plain.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    plain.kill()
                    plain.wait(timeout=5)

        bash = shutil.which("bash")
        if bash and sys.platform != "win32":
            posix_plan, posix_text = run_command([bash, str(POSIX_WRAPPER), "--dry-run", "--mode", "api", "--task-context-root", str(root)])
            if posix_plan.get("status") != "planned" or posix_plan.get("mode") != "api":
                problems.append(f"POSIX wrapper dry-run mismatch: {posix_plan}")
            assert_no_token_leak(problems, posix_text, "POSIX wrapper")
            if sys.platform == "darwin":
                stop_posix_plan, stop_posix_text = run_command([bash, str(STOP_POSIX_WRAPPER), "--dry-run", "--json", "--port", "9876"])
                if stop_posix_plan.get("status") not in {"planned", "not_found"}:
                    problems.append(f"stop POSIX wrapper dry-run mismatch: {stop_posix_plan}")
                assert_no_token_leak(problems, stop_posix_text, "stop POSIX wrapper")
                macos_plan, macos_text = run_command([bash, str(MACOS_WRAPPER), "--dry-run", "--mode", "api", "--task-context-root", str(root)])
                if macos_plan.get("status") != "planned" or macos_plan.get("mode") != "api":
                    problems.append(f"macOS wrapper dry-run mismatch: {macos_plan}")
                assert_no_token_leak(problems, macos_text, "macOS wrapper")
                macos_command_plan, macos_command_text = run_command([bash, str(MACOS_COMMAND_WRAPPER), "--dry-run", "--mode", "api", "--task-context-root", str(root)])
                if macos_command_plan.get("status") != "planned" or macos_command_plan.get("mode") != "api":
                    problems.append(f"macOS command wrapper dry-run mismatch: {macos_command_plan}")
                assert_no_token_leak(problems, macos_command_text, "macOS command wrapper")
                stop_macos_command_plan, stop_macos_command_text = run_command([bash, str(STOP_MACOS_COMMAND_WRAPPER), "--dry-run", "--json", "--port", "9876"])
                if stop_macos_command_plan.get("status") not in {"planned", "not_found"}:
                    problems.append(f"stop macOS command wrapper dry-run mismatch: {stop_macos_command_plan}")
                assert_no_token_leak(problems, stop_macos_command_text, "stop macOS command wrapper")

        powershell = shutil.which("pwsh") or shutil.which("powershell")
        if powershell:
            ps_plan, ps_text = run_command(powershell_file_command(powershell, POWERSHELL_WRAPPER, "--dry-run", "--mode", "api", "--task-context-root", str(root)))
            if ps_plan.get("status") != "planned" or ps_plan.get("mode") != "api":
                problems.append(f"PowerShell wrapper dry-run mismatch: {ps_plan}")
            assert_no_token_leak(problems, ps_text, "PowerShell wrapper")
            stop_ps_plan, stop_ps_text = run_command(powershell_file_command(powershell, STOP_POWERSHELL_WRAPPER, "--dry-run", "--json", "--port", "9876"))
            if stop_ps_plan.get("status") not in {"planned", "not_found"}:
                problems.append(f"stop PowerShell wrapper dry-run mismatch: {stop_ps_plan}")
            assert_no_token_leak(problems, stop_ps_text, "stop PowerShell wrapper")

        cmd = shutil.which("cmd") or shutil.which("cmd.exe")
        if cmd and BAT_WRAPPER.exists():
            bat_plan, bat_text = run_command([cmd, "/c", str(BAT_WRAPPER), "--dry-run", "--mode", "api", "--task-context-root", str(root)])
            if bat_plan.get("status") != "planned" or bat_plan.get("mode") != "api":
                problems.append(f"BAT wrapper dry-run mismatch: {bat_plan}")
            assert_no_token_leak(problems, bat_text, "BAT wrapper")

            bat_fail_plan, bat_fail_text = run_command([cmd, "/c", str(BAT_WRAPPER), "--host", "0.0.0.0", "--dry-run"], expect_ok=False)
            if bat_fail_plan.get("status") != "FAIL":
                problems.append(f"BAT wrapper failure exit mismatch: {bat_fail_plan}")
            assert_no_token_leak(problems, bat_fail_text, "BAT wrapper failed dry-run")
            stop_bat_plan, stop_bat_text = run_command([cmd, "/c", str(STOP_BAT_WRAPPER), "--dry-run", "--json", "--port", "9876"])
            if stop_bat_plan.get("status") not in {"planned", "not_found"}:
                problems.append(f"stop BAT wrapper dry-run mismatch: {stop_bat_plan}")
            assert_no_token_leak(problems, stop_bat_text, "stop BAT wrapper")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
