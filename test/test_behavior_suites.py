#!/usr/bin/env python3
"""Behavior-level repository regression suites.

This file makes the root ``test`` directory execute the repository's existing
behavior selftests and healthchecks through ``unittest``. It deliberately wraps
curated commands instead of re-implementing each skill's behavior assertions.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import textwrap
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


ROOT = Path(__file__).resolve().parents[1]
CHILD_GUARD_ENV = "AISKILL_BEHAVIOR_SUITE_CHILD"


@dataclass(frozen=True)
class BehaviorSuite:
    suite_id: str
    argv: tuple[str, ...]
    timeout_seconds: int = 240
    required_executable: str | None = None
    required_output: tuple[str, ...] = ()


SUITES = (
    BehaviorSuite(
        suite_id="root_quick_healthcheck",
        argv=(sys.executable, "scripts/run_all_checks.py", "--mode", "quick", "--format", "json", "--summary-only"),
        timeout_seconds=420,
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="task_wizard_selftest",
        argv=("bash", "wuyong-task-wizard/scripts/self-test.sh"),
        timeout_seconds=180,
        required_executable="bash",
    ),
    BehaviorSuite(
        suite_id="habit_ultra_selftest",
        argv=("bash", "wuyong-habit-ultra/scripts/self-test.sh"),
        timeout_seconds=180,
        required_executable="bash",
    ),
    BehaviorSuite(
        suite_id="habit_adaptive_concurrency_selftest",
        argv=(sys.executable, "scripts/run_habit_adaptive_concurrency_selftest.py"),
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="habit_agent_pool_continuity_selftest",
        argv=(sys.executable, "scripts/run_habit_agent_pool_continuity_selftest.py"),
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="habit_continuous_refill_selftest",
        argv=(sys.executable, "scripts/run_habit_continuous_refill_selftest.py"),
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="habit_gate_selftest",
        argv=(sys.executable, "scripts/run_habit_gate_selftest.py"),
        required_output=("PASS habit gate selftest",),
    ),
    BehaviorSuite(
        suite_id="habit_profile_resolution_selftest",
        argv=(sys.executable, "scripts/run_habit_profile_resolution_selftest.py"),
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="habit_runtime_contract_selftest",
        argv=(sys.executable, "scripts/run_habit_runtime_contract_selftest.py"),
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="habit_ultra_gate_selftest",
        argv=(sys.executable, "scripts/run_habit_ultra_gate_selftest.py"),
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="task_wizard_delegation_continuity_selftest",
        argv=(sys.executable, "scripts/run_task_wizard_delegation_continuity_selftest.py"),
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="codexmgr_adaptive_habit_selftest",
        argv=(sys.executable, "scripts/run_codexmgr_adaptive_habit_selftest.py"),
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="workflow_runtime_release_readiness",
        argv=(sys.executable, "scripts/run_workflow_runtime_release_readiness.py"),
        timeout_seconds=240,
    ),
    BehaviorSuite(
        suite_id="workflow_runtime_selftest",
        argv=(sys.executable, "scripts/run_workflow_runtime_selftest.py"),
        timeout_seconds=360,
        required_output=("PASS: wuyong-workflow-runtime self-test",),
    ),
    BehaviorSuite(
        suite_id="workflow_runtime_continuous_refill_selftest",
        argv=(sys.executable, "scripts/run_workflow_runtime_continuous_refill_selftest.py"),
        timeout_seconds=240,
        required_output=('"status": "PASS"',),
    ),
    BehaviorSuite(
        suite_id="workflow_runtime_loop_contract_selftest",
        argv=(sys.executable, "scripts/run_workflow_runtime_loop_contract_selftest.py"),
        timeout_seconds=240,
    ),
    BehaviorSuite(
        suite_id="optimize_test_gate_selftest",
        argv=("bash", "wuyong-optimize-test/scripts/self-test.sh"),
        timeout_seconds=180,
        required_executable="bash",
    ),
    BehaviorSuite(
        suite_id="optimize_test_gate_table_selftest",
        argv=(sys.executable, "scripts/run_optimize_test_gate_selftest.py"),
        timeout_seconds=180,
        required_output=("PASS wuyong-optimize-test gate table selftest",),
    ),
    BehaviorSuite(
        suite_id="optimize_test_case_matrix_selftest",
        argv=(sys.executable, "wuyong-optimize-test/scripts/run_case_matrix.py"),
        timeout_seconds=180,
        required_output=("PASS wuyong-optimize-test case matrix",),
    ),
    BehaviorSuite(
        suite_id="check_version_skill_selftest",
        argv=(sys.executable, "test/test_check_version_skill.py"),
        timeout_seconds=180,
    ),
    BehaviorSuite(
        suite_id="skill_function_contracts_selftest",
        argv=(sys.executable, "test/test_skill_function_contracts.py"),
        timeout_seconds=180,
    ),
    BehaviorSuite(
        suite_id="business_map_function_contract_selftest",
        argv=(sys.executable, "scripts/run_business_map_function_contract_selftest.py"),
        timeout_seconds=180,
        required_output=("PASS business-map function contract selftest",),
    ),
    BehaviorSuite(
        suite_id="internal_module_migration_hardening_selftest",
        argv=(sys.executable, "scripts/run_internal_module_migration_hardening_selftest.py"),
        timeout_seconds=180,
        required_output=("PASS: internal module migration hardening selftest",),
    ),
    BehaviorSuite(
        suite_id="code_map_full_flow_selftest",
        argv=(sys.executable, "scripts/run_code_map_full_flow_selftest.py"),
        timeout_seconds=240,
    ),
    BehaviorSuite(
        suite_id="route_engine_selftest",
        argv=(sys.executable, "scripts/run_route_engine_selftest.py"),
        timeout_seconds=180,
    ),
    BehaviorSuite(
        suite_id="routing_consistency_selftest",
        argv=(sys.executable, "scripts/run_routing_consistency_selftest.py", "--format", "json"),
        timeout_seconds=180,
    ),
    BehaviorSuite(
        suite_id="install_scope_selftest",
        argv=(sys.executable, "scripts/run_install_scope_selftest.py"),
        timeout_seconds=180,
        required_output=("install scope selftest passed",),
    ),
    BehaviorSuite(
        suite_id="skill_cluster_audit",
        argv=(sys.executable, "scripts/audit_skill_cluster.py"),
        timeout_seconds=180,
        required_output=("PASS",),
    ),
    BehaviorSuite(
        suite_id="skill_capability_sync_check",
        argv=(sys.executable, "scripts/sync_skill_capabilities.py", "--check"),
        timeout_seconds=180,
        required_output=("PASS",),
    ),
    BehaviorSuite(
        suite_id="skill_capability_registry_check",
        argv=(sys.executable, "scripts/build_skill_capability_registry.py", "--check"),
        timeout_seconds=180,
    ),
    BehaviorSuite(
        suite_id="skill_versions_verify",
        argv=(sys.executable, "scripts/wuyong_skill_versions.py", "verify"),
        timeout_seconds=180,
    ),
)


def command_failure_message(suite: BehaviorSuite, completed: subprocess.CompletedProcess[str]) -> str:
    stdout_tail = completed.stdout[-4000:]
    stderr_tail = completed.stderr[-4000:]
    return textwrap.dedent(
        f"""
        suite: {suite.suite_id}
        command: {' '.join(suite.argv)}
        returncode: {completed.returncode}
        stdout_tail:
        {stdout_tail}
        stderr_tail:
        {stderr_tail}
        """
    ).strip()


def run_suite(suite: BehaviorSuite) -> None:
    if os.environ.get(CHILD_GUARD_ENV) == "1":
        raise unittest.SkipTest("behavior suite recursion guard is active")
    if suite.required_executable and shutil.which(suite.required_executable) is None:
        raise unittest.SkipTest(f"{suite.required_executable} is unavailable")

    env = dict(os.environ)
    env[CHILD_GUARD_ENV] = "1"
    env.setdefault("PYTHONUNBUFFERED", "1")
    completed = subprocess.run(
        suite.argv,
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=suite.timeout_seconds,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(command_failure_message(suite, completed))

    combined_output = f"{completed.stdout}\n{completed.stderr}"
    for required in suite.required_output:
        if required not in combined_output:
            raise AssertionError(
                f"{suite.suite_id} output did not contain required marker {required!r}\n"
                f"{command_failure_message(suite, completed)}"
            )


def make_test(suite: BehaviorSuite) -> Callable[[unittest.TestCase], None]:
    def test_method(self: unittest.TestCase) -> None:
        run_suite(suite)

    test_method.__name__ = f"test_{suite.suite_id}"
    test_method.__doc__ = f"{suite.suite_id}: {' '.join(suite.argv)}"
    return test_method


class RepositoryBehaviorSuites(unittest.TestCase):
    pass


for behavior_suite in SUITES:
    setattr(RepositoryBehaviorSuites, f"test_{behavior_suite.suite_id}", make_test(behavior_suite))


if __name__ == "__main__":
    unittest.main(verbosity=2)
