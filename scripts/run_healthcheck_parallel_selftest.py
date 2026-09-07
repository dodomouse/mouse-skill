#!/usr/bin/env python3
"""Selftest bounded parallel healthcheck execution and stable ordering."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import time
from io import StringIO
from pathlib import Path

import run_all_checks


def _write_platform_selftest(skill_dir: Path, message: str) -> None:
    platform_dir = run_all_checks.platform_dir_name()
    if platform_dir is None:
        raise RuntimeError(f"unsupported platform: {sys.platform}")
    script_dir = skill_dir / "scripts" / platform_dir
    script_dir.mkdir(parents=True, exist_ok=True)
    if platform_dir == "windows":
        script = script_dir / "self-test.ps1"
        script.write_text(f"Write-Output '{message}'\nexit 0\n", encoding="utf-8")
    else:
        script = script_dir / "self-test.sh"
        script.write_text(f"#!/usr/bin/env bash\nset -euo pipefail\necho '{message}'\n", encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)


def _make_skill(root: Path, name: str, message: str) -> None:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(f"# {name}\n", encoding="utf-8")
    _write_platform_selftest(skill_dir, message)


def _check_failure_progress(problems: list[str]) -> None:
    import contextlib
    import json
    import threading
    from unittest.mock import patch

    command = [sys.executable, "-c", "import sys; print('x' * 4500 + '\\n\\x1b[31m' + chr(20013)); print('failure detail', file=sys.stderr); sys.exit(7)"]
    checks = [("progress-fail", command), ("progress-later", [sys.executable, "-c", "print('later')"])]
    stream = StringIO()
    visible = run_all_checks.run_named_checks(checks, timeout_seconds=5, workers=1, progress_stream=stream)
    stdout, stderr = StringIO(), StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        quiet = run_all_checks.run_named_checks(checks, timeout_seconds=5, workers=1, progress_stream=None)
    if visible != quiet or [row["returncode"] for row in visible] != [7, 0]:
        problems.append("failure progress must preserve real child results and execute later checks")
    if stdout.getvalue() or stderr.getvalue():
        problems.append("failure progress must remain silent without a progress stream")
    output = stream.getvalue()
    for field in ("stdout_tail", "stderr_tail"):
        prefix = f"[healthcheck] progress-fail {field}="
        lines = [line[len(prefix):] for line in output.splitlines() if line.startswith(prefix)]
        if len(lines) != 1 or json.loads(lines[0]) != run_all_checks.tail(visible[0][field]):
            problems.append(f"failure progress must emit the bounded JSON-escaped {field}")
    if "progress-later stdout_tail=" in output or "\x1b" in output or chr(20013) in output:
        problems.append("progress must omit PASS output and escape non-ASCII/control text")

    emitted = threading.Event()
    late_observations: list[bool] = []

    class FailureProgress(StringIO):
        def write(self, text: str) -> int:
            count = super().write(text)
            if "parallel-fail stderr_tail=" in text:
                emitted.set()
            return count

    def parallel_result(name, command, env=None, timeout_seconds=None):  # noqa: ANN001
        failed = name == "parallel-fail"
        if not failed:
            late_observations.append(emitted.wait(3))
        return {
            "name": name, "command": run_all_checks.command_to_string(command),
            "status": "FAIL" if failed else "PASS", "returncode": 9 if failed else 0,
            "stdout_tail": "", "stderr_tail": "immediate failure" if failed else "",
            "timeout_seconds": timeout_seconds,
        }

    with patch.object(run_all_checks, "run_subprocess", parallel_result):
        rows = run_all_checks.run_named_checks(
            [("parallel-later", ["unused"]), ("parallel-fail", ["unused"])],
            timeout_seconds=5, workers=2, progress_stream=FailureProgress(),
        )
    if late_observations != [True]:
        problems.append("parallel failure output must arrive before an unrelated check completes")
    if [row["name"] for row in rows] != ["parallel-later", "parallel-fail"] or [row["returncode"] for row in rows] != [0, 9]:
        problems.append("immediate parallel failure progress must retain plan order and exit codes")


def main() -> int:
    problems: list[str] = []

    quick_check_names = {run_all_checks.normalize_check_spec(check).name for check in run_all_checks.quick_checks()}
    if "capability-registry-check" not in quick_check_names:
        problems.append("Tier-1 Quick healthcheck must include capability-registry-check")
    full_check_names = {
        run_all_checks.normalize_check_spec(check).name
        for check in run_all_checks.default_checks_raw(
            include_composite_audit=False,
            include_current_install=False,
        )
    }
    if "capability-sync-check" not in full_check_names:
        problems.append("Full healthcheck must retain capability-sync-check")

    original_run_subprocess = run_all_checks.run_subprocess
    try:
        def fake_run_subprocess(name, command, env=None, timeout_seconds=None):  # noqa: ANN001
            if name == "slow-first":
                time.sleep(0.05)
            return {
                "name": name,
                "command": run_all_checks.command_to_string(command),
                "status": "PASS",
                "returncode": 0,
                "stdout_tail": name,
                "stderr_tail": "",
                "timeout_seconds": timeout_seconds,
            }

        run_all_checks.run_subprocess = fake_run_subprocess
        ordered = run_all_checks.run_named_checks(
            [
                ("slow-first", [sys.executable, "-c", "print('slow')"]),
                ("fast-second", [sys.executable, "-c", "print('fast')"]),
            ],
            timeout_seconds=5,
            workers=2,
        )
    finally:
        run_all_checks.run_subprocess = original_run_subprocess

    if [check.get("name") for check in ordered] != ["slow-first", "fast-second"]:
        problems.append(f"parallel planned checks must preserve plan order, got {ordered}")

    original_run_subprocess = run_all_checks.run_subprocess
    try:
        def fake_progress_subprocess(name, command, env=None, timeout_seconds=None):  # noqa: ANN001
            return {
                "name": name,
                "command": run_all_checks.command_to_string(command),
                "status": "PASS",
                "returncode": 0,
                "stdout_tail": name,
                "stderr_tail": "",
                "timeout_seconds": timeout_seconds,
            }

        run_all_checks.run_subprocess = fake_progress_subprocess
        progress_stream = StringIO()
        progress_results = run_all_checks.run_named_checks(
            [
                ("progress-one", [sys.executable, "-c", "print('one')"]),
                ("progress-two", [sys.executable, "-c", "print('two')"]),
            ],
            timeout_seconds=5,
            workers=1,
            progress_stream=progress_stream,
        )
    finally:
        run_all_checks.run_subprocess = original_run_subprocess

    progress_output = progress_stream.getvalue()
    if [check.get("name") for check in progress_results] != ["progress-one", "progress-two"]:
        problems.append("progress-enabled run_named_checks must preserve planned check order")
    for expected in (
        "[healthcheck] 1/2 start progress-one",
        "[healthcheck] 1/2 done progress-one: PASS",
        "[healthcheck] 2/2 start progress-two",
        "[healthcheck] 2/2 done progress-two: PASS",
    ):
        if expected not in progress_output:
            problems.append(f"healthcheck progress stream missing: {expected}")

    _check_failure_progress(problems)

    with tempfile.TemporaryDirectory(prefix="aiskill-parallel-selftest-") as tmp:
        original_root = run_all_checks.ROOT
        try:
            temp_root = Path(tmp)
            _make_skill(temp_root, "wuyong-a", "ok-a")
            _make_skill(temp_root, "wuyong-b", "ok-b")
            run_all_checks.ROOT = temp_root
            result = run_all_checks.run_all_skill_selftests(timeout_seconds=5, selftest_workers=2)
        finally:
            run_all_checks.ROOT = original_root

    stdout_tail = str(result.get("stdout_tail") or "")
    if result.get("status") != "PASS":
        problems.append(f"expected all-skill-selftests PASS, got {result}")
    if "selftest_workers=2" not in stdout_tail:
        problems.append("all-skill-selftests must report the effective worker count")
    if "wuyong-a: PASS" not in stdout_tail or "wuyong-b: PASS" not in stdout_tail:
        problems.append("all-skill-selftests must keep per-skill PASS results in output")
    if stdout_tail.find("wuyong-a: PASS") > stdout_tail.find("wuyong-b: PASS"):
        problems.append("all-skill-selftests must preserve sorted skill order")

    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            ("one", [sys.executable, "-c", "print('one')"]),
            ("two", [sys.executable, "-c", "print('two')"]),
        ]
        result = run_all_checks.run_checks(
            mode="quick",
            check_timeout_seconds=5,
            check_workers=2,
            selftest_workers=2,
        )
    finally:
        run_all_checks.quick_checks = original_quick_checks

    if result.get("execution", {}).get("check_workers") != 2:
        problems.append(f"run_checks must report check_workers=2, got {result.get('execution')}")
    if [check.get("name") for check in result.get("checks", [])] != ["one", "two"]:
        problems.append("run_checks must preserve planned check order with parallel workers")
    compact = run_all_checks.summarize_result(
        {
            "status": "FAIL",
            "summary": {"passed": 1, "failed": 1, "partial": 0, "blocked": 0, "timeout": 0, "unverified": 0},
            "metadata": {"repo_root": "/tmp/example"},
            "execution": {"check_workers": 2},
            "checks": [
                {
                    "name": "ok",
                    "status": "PASS",
                    "returncode": 0,
                    "stdout_tail": "large output must not appear",
                    "stderr_tail": "",
                },
                {
                    "name": "bad",
                    "status": "FAIL",
                    "returncode": 1,
                    "stdout_tail": "large failing output must not appear",
                    "stderr_tail": "stack trace must not appear",
                },
            ],
        }
    )
    compact_text = str(compact)
    if compact.get("failed_checks") != ["bad"]:
        problems.append(f"summary-only output must list failed check names, got {compact.get('failed_checks')}")
    if "checks" in compact:
        problems.append("summary-only output must omit detailed checks")
    if "large output must not appear" in compact_text or "stack trace must not appear" in compact_text:
        problems.append("summary-only output must not leak raw tail content")

    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            ("serial-one", [sys.executable, "-c", "print('serial-one')"]),
            ("serial-two", [sys.executable, "-c", "print('serial-two')"]),
        ]
        serial = run_all_checks.run_checks(
            mode="quick",
            check_timeout_seconds=5,
            check_workers=1,
            selftest_workers=1,
        )
    finally:
        run_all_checks.quick_checks = original_quick_checks
    if serial.get("execution", {}).get("check_workers") != 1:
        problems.append(f"serial fallback must report check_workers=1, got {serial.get('execution')}")

    for env_name, env_value in (
        ("WUYONG_HEALTHCHECK_CHECK_WORKERS", "not-an-int"),
        ("WUYONG_HEALTHCHECK_SELFTEST_WORKERS", "-1"),
    ):
        invalid_env = subprocess.run(
            [sys.executable, "scripts/run_all_checks.py", "--mode", "quick", "--format", "json"],
            cwd=run_all_checks.ROOT,
            env={**os.environ, env_name: env_value},
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        invalid_output = f"{invalid_env.stdout}\n{invalid_env.stderr}"
        if invalid_env.returncode != 2:
            problems.append(f"invalid {env_name} must exit 2, got {invalid_env.returncode}")
        if f"invalid {env_name}" not in invalid_output:
            problems.append(f"invalid {env_name} must produce an argparse error")
        if "Traceback" in invalid_output:
            problems.append(f"invalid {env_name} must not emit a traceback")

    with tempfile.TemporaryDirectory(prefix="healthcheck-cli-progress-") as raw:
        # An existing empty root schedules the real version check even on a
        # clean CI host. Its failure still emits progress; no install is needed.
        progress_root = Path(raw).resolve(strict=True) / "skills"
        progress_root.mkdir()
        progress_env = {**os.environ, "AISKILL_SKILLS_ROOT": str(progress_root)}
        json_progress = subprocess.run(
            [
                sys.executable,
                "scripts/run_all_checks.py",
                "--mode",
                "current-install",
                "--format",
                "json",
                "--summary-only",
            ],
            cwd=run_all_checks.ROOT,
            env=progress_env,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        try:
            import json

            json.loads(json_progress.stdout)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"json summary stdout must remain parseable when progress is enabled: {exc}")
        if "[healthcheck]" in json_progress.stdout:
            problems.append("healthcheck progress must not be written to JSON stdout")
        if "[healthcheck]" not in json_progress.stderr:
            problems.append("healthcheck progress should be written to stderr by default")

        quiet_progress = subprocess.run(
            [
                sys.executable,
                "scripts/run_all_checks.py",
                "--mode",
                "current-install",
                "--format",
                "json",
                "--summary-only",
                "--progress",
                "never",
            ],
            cwd=run_all_checks.ROOT,
            env=progress_env,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if "[healthcheck]" in quiet_progress.stdout or "[healthcheck]" in quiet_progress.stderr:
            problems.append("--progress never must suppress healthcheck progress output")

    if problems:
        print("FAIL healthcheck parallel selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1

    print("PASS healthcheck parallel selftest")
    print("checked: planned-check order, capability quick coverage, all-skill worker reporting, serial fallback, invalid worker env")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
