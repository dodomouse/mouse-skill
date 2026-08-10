#!/usr/bin/env python3
"""Selftest for run_all_checks CheckSpec compatibility."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import threading
import time

import run_all_checks
from run_all_checks import CheckSpec, normalize_check_spec, run_named_checks


def main() -> int:
    problems: list[str] = []

    try:
        normalize_check_spec(
            CheckSpec("invalid-resource", [sys.executable, "-c", "pass"], resource_class=("unknown",))
        )
    except ValueError:
        pass
    else:
        problems.append("CheckSpec must reject unknown resource_class values")

    quick_check_names = {
        normalize_check_spec(check).name for check in run_all_checks.quick_checks()
    }
    required_smoke_checks = {
        "policy-decision-engine-selftest",
        "test-oracle-contract-selftest",
        "internal-module-routing-selftest",
        "strong-model-wizard-residual-selftest",
        "git-policy-scope-selftest",
        "internal-module-route-scope-selftest",
        "parallelism-activation-selftest",
    }
    missing_smoke_checks = sorted(required_smoke_checks - quick_check_names)
    if missing_smoke_checks:
        problems.append(
            "Quick plan must keep runtime, boundary, oracle, registry, and residual smoke checks: "
            + ", ".join(missing_smoke_checks)
        )

    full_check_names = {
        normalize_check_spec(check).name
        for check in run_all_checks.default_checks_raw(
            include_composite_audit=False,
            include_current_install=False,
        )
    }
    if "git-policy-scope-selftest" not in full_check_names:
        problems.append("Full plan must keep the Git policy scope contract")
    if "internal-module-route-scope-selftest" not in full_check_names:
        problems.append("Full plan must keep the internal-module route scope contract")
    moved_to_full = {
        "validate-skills",
        "wizard-scope-lock-selftest",
        "verification-gate-selftest",
        "workflow-runtime-selftest",
        "task-context-selftest",
        "task-resume-selftest",
        "autonomy-pressure-selftest",
    }
    missing_full = sorted(moved_to_full - full_check_names)
    if missing_full:
        problems.append("Full plan lost targeted runtime coverage: " + ", ".join(missing_full))
    leaked_quick = sorted(moved_to_full & quick_check_names)
    if leaked_quick:
        problems.append("Quick plan reruns targeted/full runtime suites: " + ", ".join(leaked_quick))
    regression_checks = {"runtime-perf-selftest", "runtime-complexity-guard"}
    if not regression_checks <= full_check_names:
        problems.append("Full plan lost runtime regression guards")
    verification_gate_checks = [
        normalize_check_spec(check)
        for check in run_all_checks.default_checks_raw(
            include_composite_audit=True,
            include_current_install=False,
        )
        if normalize_check_spec(check).name == "verification-gate-selftest"
    ]
    if len(verification_gate_checks) != 1:
        problems.append("Default/full plan must contain exactly one verification-gate-selftest")
    elif verification_gate_checks[0].parallel_safe:
        problems.append("verification-gate-selftest must run outside parallel segments")
    elif "git_repo" not in verification_gate_checks[0].resource_class:
        problems.append("verification-gate-selftest must declare its git_repo resource")
    planned = [
        ("tuple-ok", [sys.executable, "-c", "print('tuple ok')"]),
        CheckSpec("spec-ok", [sys.executable, "-c", "print('spec ok')"], timeout_seconds=5),
    ]
    results = run_named_checks(planned, timeout_seconds=5, workers=2)
    if [item["name"] for item in results] != ["tuple-ok", "spec-ok"]:
        problems.append("run_named_checks must preserve planned check order")
    if any(item["status"] != "PASS" for item in results):
        problems.append("tuple and CheckSpec commands should pass")

    override = run_named_checks(
        [
            CheckSpec(
                "timeout-override",
                [sys.executable, "-c", "import time; time.sleep(0.05); print('override ok')"],
                timeout_seconds=5,
            )
        ],
        timeout_seconds=0.001,
        workers=1,
    )
    if override[0]["status"] != "PASS":
        problems.append("CheckSpec timeout_seconds should override global timeout")

    serial = run_named_checks(
        [
            CheckSpec("serial-a", [sys.executable, "-c", "print('a')"], parallel_safe=False),
            CheckSpec("serial-b", [sys.executable, "-c", "print('b')"]),
        ],
        timeout_seconds=5,
        workers=2,
    )
    if [item["name"] for item in serial] != ["serial-a", "serial-b"] or any(item["status"] != "PASS" for item in serial):
        problems.append("parallel_safe=False should still run checks sequentially and preserve order")

    before_verification_done = threading.Event()
    verification_done = threading.Event()
    barrier_violations: list[str] = []
    original_run_subprocess = run_all_checks.run_subprocess

    def barrier_run_subprocess(name, command, env=None, timeout_seconds=5):
        del command, env, timeout_seconds
        if name == "parallel-before-verification":
            time.sleep(0.05)
            before_verification_done.set()
        elif name == "verification-gate-selftest":
            if not before_verification_done.is_set():
                barrier_violations.append("verification gate started before the preceding parallel segment completed")
            verification_done.set()
        elif name == "parallel-after-verification" and not verification_done.is_set():
            barrier_violations.append("following parallel segment started before the verification gate completed")
        return {
            "name": name,
            "command": name,
            "status": "PASS",
            "returncode": 0,
            "stdout_tail": "",
            "stderr_tail": "",
        }

    try:
        run_all_checks.run_subprocess = barrier_run_subprocess
        barrier_results = run_named_checks(
            [
                CheckSpec("parallel-before-verification", [sys.executable, "-c", "pass"]),
                CheckSpec(
                    "verification-gate-selftest",
                    [sys.executable, "-c", "pass"],
                    parallel_safe=False,
                ),
                CheckSpec("parallel-after-verification", [sys.executable, "-c", "pass"]),
            ],
            timeout_seconds=5,
            workers=3,
        )
    finally:
        run_all_checks.run_subprocess = original_run_subprocess
    if barrier_violations or any(item["status"] != "PASS" for item in barrier_results):
        problems.append(
            "verification-gate-selftest scheduling barrier failed: "
            + "; ".join(barrier_violations or ["synthetic barrier check did not pass"])
        )

    active_resources: set[str] = set()
    resource_conflicts: list[str] = []

    def resource_run_subprocess(name, command, env=None, timeout_seconds=5):
        del command, env, timeout_seconds
        resource = "git_repo" if name.startswith("git-") else "process_registry"
        if resource in active_resources:
            resource_conflicts.append(resource)
        active_resources.add(resource)
        time.sleep(0.03)
        active_resources.remove(resource)
        return {
            "name": name, "command": name, "status": "PASS", "returncode": 0,
            "stdout_tail": "", "stderr_tail": "",
        }

    try:
        run_all_checks.run_subprocess = resource_run_subprocess
        resource_results = run_named_checks(
            [
                CheckSpec("git-a", [sys.executable, "-c", "pass"], resource_class=("git_repo",)),
                CheckSpec("git-b", [sys.executable, "-c", "pass"], resource_class=("git_repo",)),
                CheckSpec("process-a", [sys.executable, "-c", "pass"], resource_class=("process_registry",)),
            ],
            timeout_seconds=5,
            workers=3,
        )
    finally:
        run_all_checks.run_subprocess = original_run_subprocess
    if resource_conflicts or any(item["status"] != "PASS" for item in resource_results):
        problems.append("checks sharing an exclusive resource_class overlapped")

    composite_audits = [
        normalize_check_spec(check)
        for check in run_all_checks.default_checks_raw(
            include_composite_audit=True,
            include_current_install=False,
        )
        if normalize_check_spec(check).name == "audit-with-all-selftests"
    ]
    if len(composite_audits) != 1:
        problems.append("Full plan must contain exactly one audit-with-all-selftests composite check")
    else:
        composite_audit = composite_audits[0]
        if composite_audit.parallel_safe:
            problems.append("audit-with-all-selftests must run outside parallel segments")
        composite_command = composite_audit.command
        if not isinstance(composite_command, list):
            problems.append("audit-with-all-selftests command must use argv form")
        else:
            retired_flags = {
                "--include-task-wizard-supervisor-flag-selftest",
                "--include-task-wizard-supervisor-worker-mode-selftest",
            }
            leaked_flags = sorted(retired_flags & set(composite_command))
            if leaked_flags:
                problems.append(f"audit-with-all-selftests retains retired Supervisor flags: {leaked_flags}")

    filtered = [
        check
        for check in [
            CheckSpec("version-verify-current-install", [sys.executable, "-c", "print('skip')"], uses_global_codex_home=True),
            ("keep", [sys.executable, "-c", "print('keep')"]),
        ]
        if normalize_check_spec(check).name != "version-verify-current-install"
    ]
    if len(filtered) != 1 or normalize_check_spec(filtered[0]).name != "keep":
        problems.append("current-install filtering must work for CheckSpec and tuple checks")

    with tempfile.TemporaryDirectory(dir=run_all_checks.ROOT) as tmp:
        unittest_script = Path(tmp) / "synthetic_unittest_script.py"
        unittest_script.write_text(
            "\n".join(
                [
                    "import unittest",
                    "",
                    "class SyntheticTrackedPython(unittest.TestCase):",
                    "    def test_runs(self):",
                    "        self.assertTrue(True)",
                    "",
                    "if __name__ == '__main__':",
                    "    unittest.main(verbosity=2)",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        rel_unittest_script = unittest_script.relative_to(run_all_checks.ROOT).as_posix()
        tracked_unittest = run_named_checks(
            [CheckSpec("tracked-python-unittest", [sys.executable, rel_unittest_script])],
            timeout_seconds=5,
            workers=1,
        )[0]
    if tracked_unittest.get("status") != "PASS":
        problems.append("run_tracked_python wrapper must execute unittest scripts successfully")
    if "Ran 1 test" not in tracked_unittest.get("stderr_tail", ""):
        problems.append("run_tracked_python wrapper must expose tests to unittest.main")

    original_is_windows = run_all_checks.is_windows
    try:
        run_all_checks.is_windows = lambda: False
        non_windows_current = [normalize_check_spec(check).name for check in run_all_checks.current_install_checks()]
        if "codex-tui-keymap-current-install" in non_windows_current:
            problems.append("non-Windows current-install must not run the Windows Codex TUI keymap guard")
        if "version-verify-current-install" not in non_windows_current:
            problems.append("non-Windows current-install must still verify installed skill versions")

        run_all_checks.is_windows = lambda: True
        windows_current = [normalize_check_spec(check).name for check in run_all_checks.current_install_checks()]
        if "codex-tui-keymap-current-install" not in windows_current:
            problems.append("Windows current-install must include the Codex TUI keymap guard")
    finally:
        run_all_checks.is_windows = original_is_windows

    original_quick_checks = run_all_checks.quick_checks
    original_run_all_skill_selftests = run_all_checks.run_all_skill_selftests
    original_run_temp_install_check = run_all_checks.run_temp_install_check
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec("synthetic-skip", [sys.executable, "-c", "print('SKIP synthetic healthcheck not applicable')"]),
            CheckSpec("synthetic-pass", [sys.executable, "-c", "print('PASS synthetic ok')"]),
        ]
        run_all_checks.run_all_skill_selftests = lambda **_: {
            "name": "unused-selftests",
            "command": "unused",
            "status": "FAIL",
            "returncode": 1,
            "stdout_tail": "",
            "stderr_tail": "quick mode should not run skill selftests",
        }
        run_all_checks.run_temp_install_check = lambda **_: {
            "name": "unused-install",
            "command": "unused",
            "status": "FAIL",
            "returncode": 1,
            "stdout_tail": "",
            "stderr_tail": "quick mode should not run temp install",
        }
        skip_result = run_all_checks.run_checks(mode="quick", check_timeout_seconds=5, check_workers=1)
    finally:
        run_all_checks.quick_checks = original_quick_checks
        run_all_checks.run_all_skill_selftests = original_run_all_skill_selftests
        run_all_checks.run_temp_install_check = original_run_temp_install_check

    skip_checks = {item["name"]: item for item in skip_result.get("checks", [])}
    if skip_result.get("status") != "PASS":
        problems.append("SKIP healthcheck should not make overall run_checks status FAIL")
    if skip_checks.get("synthetic-skip", {}).get("status") != "SKIP":
        problems.append("exit-0 output starting with SKIP should be classified as SKIP")
    if skip_result.get("summary", {}).get("skipped") != 1:
        problems.append("summary.skipped should count SKIP checks")
    summary_only = run_all_checks.summarize_result(skip_result)
    non_pass_skip = any(
        item.get("name") == "synthetic-skip" and item.get("status") == "SKIP"
        for item in summary_only.get("non_pass_checks", [])
    )
    if "synthetic-skip" not in summary_only.get("skipped_checks", []) and not non_pass_skip:
        problems.append("summary-only JSON should retain skipped checks")
    text_buffer = io.StringIO()
    with redirect_stdout(text_buffer):
        run_all_checks.print_text(skip_result)
    if "skipped=1" not in text_buffer.getvalue():
        problems.append("print_text should display skipped count")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} healthcheck CheckSpec selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
