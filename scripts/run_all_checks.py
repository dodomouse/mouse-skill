#!/usr/bin/env python3

"""Run the one-command deterministic Wuyong Skill Cluster healthcheck."""



from __future__ import annotations



import argparse

import concurrent.futures

from dataclasses import dataclass

import json

import os

import platform

import shutil

import subprocess

import sys

import tempfile

import time

from pathlib import Path

from typing import Any, Iterable, Union



from aiskill_core.execution import command_to_string as shared_command_to_string
from aiskill_core.execution import run_command as execute_command
from aiskill_core.results import ResultRecord, tail_text as shared_tail_text
from healthcheck_plan import FORBIDDEN_FRAGMENTS, HEALTHCHECK_MODES, assert_plan_safe, plan_healthcheck





ROOT = Path(__file__).resolve().parent.parent

TAIL_LIMIT = 4000

DEFAULT_CHECK_TIMEOUT_SECONDS = 300.0

SKIP_OUTPUT_MARKERS = (

    "[SKIP]",

    "[HEALTHCHECK][SKIP]",

    "STATUS=SKIP",

    "STATUS: SKIP",

    '"STATUS":"SKIP"',

    '"STATUS": "SKIP"',

)





@dataclass(frozen=True)

class CheckSpec:

    name: str

    command: list[str] | str

    timeout_seconds: float | None = None

    parallel_safe: bool = True

    writes_repo: bool = False

    uses_global_codex_home: bool = False





CheckLike = Union[CheckSpec, tuple[str, Union[list[str], str]]]





def auto_worker_count(limit: int) -> int:

    return max(1, min(limit, os.cpu_count() or 1))





def first_effective_line(text: str) -> str:

    for line in text.splitlines():

        stripped = line.strip().lstrip("\ufeff")

        if stripped:

            return stripped

    return ""





def is_skip_output(stdout: str, stderr: str) -> bool:

    for first_line in (first_effective_line(stdout), first_effective_line(stderr)):

        if not first_line:

            continue

        normalized = first_line.upper()

        if normalized.startswith("SKIP"):

            return True

        if any(marker in normalized for marker in SKIP_OUTPUT_MARKERS):

            return True

    return False





DEFAULT_CHECK_WORKERS = auto_worker_count(4)

DEFAULT_SELFTEST_WORKERS = auto_worker_count(8)

DISALLOWED_COMMAND_FRAGMENTS = FORBIDDEN_FRAGMENTS

NO_WEB_SURFACE_SELFTEST = CheckSpec(

    "no-web-surface-selftest",

    [sys.executable, "scripts/run_no_web_surface_selftest.py"],

    parallel_safe=False,

)

HABIT_GATE_SELFTEST = (

    "habit-gate-selftest",

    [sys.executable, "scripts/run_habit_gate_selftest.py"],

)

HABIT_FULL_LOAD_GATE_SELFTEST = (

    "habit-full-load-gate-selftest",

    [sys.executable, "scripts/run_habit_full_load_gate_selftest.py"],

)

HABIT_SUBAGENT_REATTACH_GATE_SELFTEST = (

    "habit-subagent-reattach-gate-selftest",

    [sys.executable, "scripts/run_habit_subagent_reattach_gate_selftest.py"],

)

HABIT_AGENT_CLEANUP_GATE_SELFTEST = (

    "habit-agent-cleanup-gate-selftest",

    [sys.executable, "scripts/run_habit_agent_cleanup_gate_selftest.py"],

)

HABIT_RUNTIME_CONTRACT_SELFTEST = (

    "habit-runtime-contract-selftest",

    [sys.executable, "scripts/run_habit_runtime_contract_selftest.py"],

)

HABIT_ADAPTIVE_CONCURRENCY_SELFTEST = (

    "habit-adaptive-concurrency-selftest",

    [sys.executable, "scripts/run_habit_adaptive_concurrency_selftest.py"],

)

HABIT_PROFILE_RESOLUTION_SELFTEST = (

    "habit-profile-resolution-selftest",

    [sys.executable, "scripts/run_habit_profile_resolution_selftest.py"],

)

HABIT_ADAPTIVE_CONFLICT_SELFTEST = (

    "habit-adaptive-conflict-selftest",

    [sys.executable, "scripts/run_habit_adaptive_conflict_selftest.py"],

)

HABIT_ADAPTIVE_SCALING_SELFTEST = (

    "habit-adaptive-scaling-selftest",

    [sys.executable, "scripts/run_habit_adaptive_scaling_selftest.py"],

)

HABIT_CONTINUOUS_REFILL_SELFTEST = (

    "habit-continuous-refill-selftest",

    [sys.executable, "scripts/run_habit_continuous_refill_selftest.py"],

)

HABIT_MULTI_AGENT_INTENT_SELFTEST = (

    "habit-multi-agent-intent-selftest",

    [sys.executable, "scripts/run_habit_multi_agent_intent_selftest.py"],

)

HABIT_ULTRA_GATE_SELFTEST = (

    "habit-ultra-gate-selftest",

    [sys.executable, "scripts/run_habit_ultra_gate_selftest.py"],

)

HABIT_CLOSEOUT_CONTRACT_SELFTEST = (

    "habit-closeout-contract-selftest",

    [sys.executable, "scripts/run_habit_closeout_contract_selftest.py"],

)

HABIT_FULL_HARD_GATE_DOC_SELFTEST = (

    "habit-full-hard-gate-doc-selftest",

    [sys.executable, "scripts/run_habit_full_hard_gate_doc_selftest.py"],

)

CLOSEOUT_SYNC_SELFTEST = (

    "closeout-sync-selftest",

    [sys.executable, "scripts/run_closeout_sync_selftest.py"],

)

COMMAND_GUARD_ENGINE_SELFTEST = (

    "command-guard-engine-selftest",

    [sys.executable, "scripts/run_command_guard_engine_selftest.py"],

)

POLICY_DECISION_ENGINE_SELFTEST = (

    "policy-decision-engine-selftest",

    [sys.executable, "scripts/run_policy_decision_engine_selftest.py"],

)

CODEX_TUI_KEYMAP_GUARD_SELFTEST = (

    "codex-tui-keymap-guard-selftest",

    [sys.executable, "scripts/run_codex_tui_keymap_guard_selftest.py"],

)

PATH_BOUNDARY_SELFTEST = (

    "path-boundary-selftest",

    [sys.executable, "scripts/run_path_boundary_selftest.py"],

)

VERIFICATION_GATE_SELFTEST = (

    "verification-gate-selftest",

    [sys.executable, "scripts/run_verification_gate_selftest.py"],

)

TASK_WIZARD_SESSION_RENEWAL_SELFTEST = (

    "task-wizard-session-renewal-selftest",

    [sys.executable, "scripts/run_task_wizard_session_renewal_selftest.py"],

)

TASK_CONTEXT_SESSION_RENEWAL_SELFTEST = (

    "task-context-session-renewal-selftest",

    [sys.executable, "scripts/run_task_context_session_renewal_selftest.py"],

)

SESSION_RENEWAL_LAUNCHER_REQUEST_SELFTEST = (

    "session-renewal-launcher-request-selftest",

    [sys.executable, "scripts/run_session_renewal_launcher_request_selftest.py"],

)

YONGCODEX_SUPERVISED_MARKER_SELFTEST = (

    "yongcodex-supervised-marker-selftest",

    [sys.executable, "scripts/run_yongcodex_supervised_marker_selftest.py"],

)

TASK_CONTEXT_ROOT_DEFAULTS_PROFILE_SPLIT_SELFTEST = (

    "task-context-root-defaults-profile-split-selftest",

    [sys.executable, "scripts/run_task_context_root_defaults_profile_split_selftest.py"],

)

WIZARD_TASK_QUEUE_SELFTEST = (

    "wizard-task-queue-selftest",

    [sys.executable, "scripts/run_wizard_task_queue_selftest.py"],

)

CODEXMGR_SCHEMA_SELFTEST = (

    "codexmgr-schema-selftest",

    [sys.executable, "scripts/run_codexmgr_schema_selftest.py"],

)

CODEXMGR_QUEUE_SELFTEST = (

    "codexmgr-queue-selftest",

    [sys.executable, "scripts/run_codexmgr_queue_selftest.py"],

)

CODEXMGR_HABIT_CONNECTION_SELFTEST = (

    "codexmgr-habit-connection-selftest",

    [sys.executable, "scripts/run_codexmgr_habit_connection_selftest.py"],

)

CODEXMGR_ADAPTIVE_HABIT_SELFTEST = CheckSpec(
    "codexmgr-adaptive-habit-selftest",
    [sys.executable, "scripts/run_codexmgr_adaptive_habit_selftest.py"],
    parallel_safe=False,
)

CODEXMGR_PROCESS_MANAGEMENT_SELFTEST = (

    "codexmgr-process-management-selftest",

    [sys.executable, "scripts/run_codexmgr_process_management_selftest.py"],

)

CODEXMGR_WEB_LOCALONLY_SELFTEST = (

    "codexmgr-web-localonly-selftest",

    [sys.executable, "scripts/run_codexmgr_web_localonly_selftest.py"],

)

CODEXMGR_START_SCRIPTS_SELFTEST = (

    "codexmgr-start-scripts-selftest",

    [sys.executable, "scripts/run_codexmgr_start_scripts_selftest.py"],

)

CODEXMGR_CONTROL_COMMAND_SELFTEST = (

    "codexmgr-control-command-selftest",

    [sys.executable, "scripts/run_codexmgr_control_command_selftest.py"],

)
CODEXMGR_MIGRATION_SELFTEST = (
    "codexmgr-migration-selftest",
    [sys.executable, "scripts/run_codexmgr_migration_selftest.py"],
)
CODEXMGR_SCHEMA_SNAPSHOT_SELFTEST = (
    "codexmgr-schema-snapshot-selftest",
    [sys.executable, "scripts/run_codexmgr_schema_snapshot_selftest.py"],
)
CODEXMGR_PACKAGE_DATA_SELFTEST = (
    "codexmgr-package-data-selftest",
    [sys.executable, "scripts/run_codexmgr_package_data_selftest.py"],
)
CODEXMGR_PACKAGE_WHEEL_SELFTEST = (
    "codexmgr-package-wheel-selftest",
    [sys.executable, "scripts/run_codexmgr_package_wheel_selftest.py"],
)
CODEXMGR_API_SECURITY_SELFTEST = (
    "codexmgr-api-security-selftest",
    [sys.executable, "scripts/run_codexmgr_api_security_selftest.py"],
)
CODEXMGR_API_TEST_HELPERS_SELFTEST = (
    "codexmgr-api-test-helpers-selftest",
    [sys.executable, "scripts/run_codexmgr_api_test_helpers_selftest.py"],
)
CODEXMGR_FRONTEND_BUILD_SELFTEST = CheckSpec(
    "codexmgr-frontend-build-selftest",
    [sys.executable, "scripts/run_codexmgr_frontend_build_selftest.py", "--run"],
    parallel_safe=False,
)
CODEXMGR_FRONTEND_BUILD_REQUIRE_SELFTEST = CheckSpec(
    "codexmgr-frontend-build-selftest",
    [sys.executable, "scripts/run_codexmgr_frontend_build_selftest.py", "--require"],
    parallel_safe=False,
)

SUPERVISOR_RESULT_INGEST_SELFTEST = (

    "supervisor-result-ingest-selftest",

    [sys.executable, "scripts/run_supervisor_result_ingest_selftest.py"],

)

SUPERVISOR_REATTACH_SELFTEST = (

    "supervisor-reattach-selftest",

    [sys.executable, "scripts/run_supervisor_reattach_selftest.py"],

)

SUPERVISOR_PROFILE_SELFTEST = (

    "supervisor-profile-selftest",

    [sys.executable, "scripts/run_supervisor_profile_selftest.py"],

)

WINDOWS_PLATFORM_BOUNDARY_SELFTEST = (

    "windows-platform-boundary-selftest",

    [sys.executable, "scripts/run_windows_platform_boundary_selftest.py"],

)

INSTALL_SCOPE_WINDOWS_SELFTEST = (

    "install-scope-windows-selftest",

    [sys.executable, "scripts/run_install_scope_windows_selftest.py"],

)

HEALTHCHECK_TIMEOUT_SELFTEST = (

    "healthcheck-timeout-selftest",

    [sys.executable, "scripts/run_healthcheck_timeout_selftest.py"],

)

HEALTHCHECK_PARALLEL_SELFTEST = (

    "healthcheck-parallel-selftest",

    [sys.executable, "scripts/run_healthcheck_parallel_selftest.py"],

)

HEALTHCHECK_CHECKSPEC_SELFTEST = CheckSpec(

    "healthcheck-checkspec-selftest",

    [sys.executable, "scripts/run_healthcheck_checkspec_selftest.py"],

)

COMMUNICATION_ARTIFACT_GATE_SELFTEST = CheckSpec(

    "communication-artifact-gate-selftest",

    [sys.executable, "scripts/run_communication_artifact_gate_selftest.py"],

)

HUMAN_OWNERSHIP_GATE_SELFTEST = CheckSpec(

    "human-ownership-gate-selftest",

    [sys.executable, "scripts/run_human_ownership_gate_selftest.py"],

)

SECURITY_REVIEW_TRIGGER_SELFTEST = CheckSpec(

    "security-review-trigger-selftest",

    [sys.executable, "scripts/run_security_review_trigger_selftest.py"],

)

TEST_ORACLE_CONTRACT_SELFTEST = CheckSpec(

    "test-oracle-contract-selftest",

    [sys.executable, "scripts/run_test_oracle_contract_selftest.py"],

)

RUNTIME_OBSERVATION_CONTRACT_SELFTEST = CheckSpec(

    "runtime-observation-contract-selftest",

    [sys.executable, "scripts/run_runtime_observation_contract_selftest.py"],

)

OPTIMIZE_TEST_GATE_SELFTEST = CheckSpec(

    "optimize-test-gate-table-selftest",

    [sys.executable, "scripts/run_optimize_test_gate_selftest.py"],

)

OPTIMIZE_TEST_CASE_MATRIX_SELFTEST = CheckSpec(

    "optimize-test-case-matrix-selftest",

    [sys.executable, "wuyong-optimize-test/scripts/run_case_matrix.py"],

)

CHECK_VERSION_SKILL_SELFTEST = CheckSpec(

    "check-version-skill-selftest",

    [sys.executable, "test/test_check_version_skill.py"],

)

SKILL_FUNCTION_CONTRACTS_SELFTEST = CheckSpec(

    "skill-function-contracts-selftest",

    [sys.executable, "test/test_skill_function_contracts.py"],

)

BUSINESS_MAP_FUNCTION_CONTRACT_SELFTEST = CheckSpec(

    "business-map-function-contract-selftest",

    [sys.executable, "scripts/run_business_map_function_contract_selftest.py"],

)

AISKILL_EFFECTIVENESS_METRICS_SELFTEST = CheckSpec(

    "aiskill-effectiveness-metrics-selftest",

    [sys.executable, "scripts/run_aiskill_effectiveness_metrics_selftest.py"],

)

CURRENT_INSTALL_DUPLICATE_SELFTEST = (

    "current-install-duplicate-selftest",

    [sys.executable, "scripts/run_current_install_duplicate_selftest.py"],

)

MIGRATE_VISIBLE_SKILLS_SELFTEST = (

    "migrate-visible-skills-selftest",

    [sys.executable, "scripts/run_migrate_visible_skills_selftest.py"],

)

INTERNAL_MODULE_MIGRATION_HARDENING_SELFTEST = (

    "internal-module-migration-hardening-selftest",

    [sys.executable, "scripts/run_internal_module_migration_hardening_selftest.py"],

)

TOKEN_SAVINGS_CLOSEOUT_GATE_SELFTEST = CheckSpec(

    "token-savings-closeout-gate-selftest",

    [sys.executable, "scripts/run_token_savings_closeout_gate_selftest.py"],

)

TOKEN_ECONOMY_GATE_SELFTEST = CheckSpec(

    "token-economy-gate-selftest",

    [sys.executable, "scripts/run_token_economy_gate_selftest.py"],

)

PYTHON_ENCODING_INTEGRITY_SELFTEST = (
    "python-encoding-integrity-selftest",
    [sys.executable, "scripts/run_python_encoding_integrity_selftest.py"],
)

CAPABILITY_SYNC_CHECK = (

    "capability-sync-check",

    [sys.executable, "scripts/sync_skill_capabilities.py", "--check"],

)

CAPABILITY_SCHEMA_SELFTEST = (
    "skill-capability-selftest",
    [sys.executable, "scripts/run_skill_capability_selftest.py"],
)

DISCOVERABILITY_CONTRACT_SELFTEST = (
    "discoverability-contract-selftest",
    [sys.executable, "scripts/run_discoverability_contract_selftest.py"],
)

SKILL_PRESSURE_CONTRACT_SELFTEST = (
    "skill-pressure-contract-selftest",
    [sys.executable, "scripts/run_skill_pressure_contract_selftest.py"],
)

SKILL_SLIMMING_SELFTEST = (
    "skill-slimming-selftest",
    [sys.executable, "scripts/run_skill_slimming_selftest.py"],
)

CAPABILITY_REGISTRY_CHECK = (

    "capability-registry-check",

    [sys.executable, "scripts/build_skill_capability_registry.py", "--check"],

)

INTERNAL_MODULE_VALIDATE_CHECK = (
    "internal-module-validate",
    [sys.executable, "scripts/validate_internal_modules.py"],
)
INTERNAL_MODULE_REGISTRY_CHECK = (
    "internal-module-registry-check",
    [sys.executable, "scripts/build_internal_module_registry.py", "--check"],
)
INTERNAL_MODULE_ROUTING_SELFTEST = (
    "internal-module-routing-selftest",
    [sys.executable, "scripts/run_internal_module_routing_selftest.py"],
)
DIAGRAM_DESIGNER_SELFTEST = (
    "diagram-designer-selftest",
    [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/self-test.ps1",
    ]
    if platform.system() == "Windows"
    else ["bash", "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/self-test.sh"],
)
CODEX_SKILL_BUDGET_AUDIT = (
    "codex-skill-budget-audit",
    [sys.executable, "scripts/audit_codex_skill_budget.py"],
)
DISCOVERABLE_SKILL_SOURCE_SELFTEST = (
    "discoverable-skill-source-selftest",
    [sys.executable, "scripts/run_discoverable_skill_source_selftest.py"],
)
WRITER_SYSTEM_MIGRATION_SELFTEST = (
    "writer-system-migration-selftest",
    [sys.executable, "scripts/run_writer_system_migration_selftest.py"],
)
SKILL_MAP_CONSISTENCY_SELFTEST = (
    "skill-map-consistency-selftest",
    [sys.executable, "scripts/run_skill_map_consistency_selftest.py"],
)
HEALTHCHECK_CHECKLIST_SELFTEST = CheckSpec(
    "healthcheck-checklist-selftest",
    [sys.executable, "scripts/run_healthcheck_checklist_selftest.py"],
)
RUNTIME_FOUNDATION_SELFTEST = (
    "runtime-foundation-selftest",
    [sys.executable, "scripts/run_runtime_foundation_selftest.py"],
)
WORKFLOW_RUNTIME_SELFTEST = (
    "workflow-runtime-selftest",
    [sys.executable, "scripts/run_workflow_runtime_selftest.py"],
)
WORKFLOW_RUNTIME_RELEASE_READINESS = (
    "workflow-runtime-release-readiness",
    [sys.executable, "scripts/run_workflow_runtime_release_readiness.py"],
)
FORCED_WORKFLOW_SEMANTICS_SELFTEST = (
    "forced-workflow-semantics-selftest",
    [sys.executable, "scripts/run_forced_workflow_semantics_selftest.py"],
)
WORKFLOW_RUNTIME_CONTINUOUS_REFILL_SELFTEST = (
    "workflow-runtime-continuous-refill-selftest",
    [sys.executable, "scripts/run_workflow_runtime_continuous_refill_selftest.py"],
)
WORKFLOW_RUNTIME_LOOP_CONTRACT_SELFTEST = (
    "workflow-runtime-loop-contract-selftest",
    [sys.executable, "scripts/run_workflow_runtime_loop_contract_selftest.py"],
)
RUNTIME_EXECUTION_SELFTEST = (
    "runtime-execution-selftest",
    [sys.executable, "scripts/run_runtime_execution_selftest.py"],
)
CHROME_ACCESS_SELFTEST = (
    "chrome-access-selftest",
    [sys.executable, "scripts/run_chrome_access_selftest.py"],
)
WIZARD_DELEGATION_DECISION_SELFTEST = (
    "wizard-delegation-decision-selftest",
    [sys.executable, "scripts/run_wizard_delegation_decision_selftest.py"],
)
TASK_WIZARD_MULTI_AGENT_REFILL_SELFTEST = (
    "task-wizard-multi-agent-refill-selftest",
    [sys.executable, "scripts/run_task_wizard_multi_agent_refill_selftest.py"],
)
VALIDATE_SKILLS_CHECK = (

    "validate-skills",

    [sys.executable, "scripts/validate_skills.py"],

)

DOCS_LIST_SMOKE = (

    "docs-list-smoke",

    [sys.executable, "scripts/docs_list.py", "--match", "skill", "--json"],

)

SAFE_COMMIT_SELFTEST = (

    "safe-commit-selftest",

    [sys.executable, "scripts/run_safe_commit_selftest.py"],

)

CODEREVIEW_SELFTEST = (

    "codereview-selftest",

    [sys.executable, "scripts/run_codereview_selftest.py"],

)

CODE_MAP_SELFTEST = (

    "code-map-selftest",

    [sys.executable, "scripts/run_code_map_selftest.py"],

)

CODE_MAP_PROJECT_SCAN_PLAN_SELFTEST = (

    "code-map-project-scan-plan-selftest",

    [sys.executable, "scripts/run_code_map_project_scan_plan_selftest.py"],

)

CODE_MAP_PROJECT_SCAN_RESULT_SELFTEST = (

    "code-map-project-scan-result-selftest",

    [sys.executable, "scripts/run_code_map_project_scan_result_selftest.py"],

)

CODE_MAP_STATIC_GRAPH_BUILDER_SELFTEST = (

    "code-map-static-graph-builder-selftest",

    [sys.executable, "scripts/run_code_map_static_graph_builder_selftest.py"],

)

CODE_MAP_REVIEW_UPDATE_DIFF_SELFTEST = (

    "code-map-review-update-diff-selftest",

    [sys.executable, "scripts/run_code_map_review_update_diff_selftest.py"],

)

CODE_MAP_FULL_FLOW_SELFTEST = (

    "code-map-full-flow-selftest",

    [sys.executable, "scripts/run_code_map_full_flow_selftest.py"],

)

CODEREVIEW_CODE_MAP_INTEGRATION_SELFTEST = (

    "codereview-code-map-integration-selftest",

    [sys.executable, "scripts/run_codereview_code_map_integration_selftest.py"],

)

SYNC_CODEX_PROMPTS_SELFTEST = (

    "sync-codex-prompts-selftest",

    [sys.executable, "scripts/run_sync_codex_prompts_selftest.py"],

)



def is_windows() -> bool:

    return os.name == "nt"





def platform_dir_name() -> str | None:

    if is_windows():

        return "windows"

    if sys.platform == "darwin":

        return "macos"

    if sys.platform.startswith("linux"):

        return "linux"

    return None





def powershell_executable() -> str | None:

    return shutil.which("pwsh") or shutil.which("powershell")





def platform_install_command() -> list[str] | None:

    if is_windows():

        powershell = powershell_executable()

        if not powershell:

            return None

        return [

            powershell,

            "-NoProfile",

            "-ExecutionPolicy",

            "Bypass",

            "-File",

            str(Path("platform") / "windows" / "install.ps1"),

        ]

    platform_dir = platform_dir_name()

    if platform_dir is None:

        return None

    bash = shutil.which("bash")

    if not bash:

        return None

    return [bash, str(Path("platform") / platform_dir / "install.sh")]





def platform_selftest_command(script: Path) -> list[str] | None:

    if is_windows():

        powershell = powershell_executable()

        if not powershell:

            return None

        return [

            powershell,

            "-NoProfile",

            "-ExecutionPolicy",

            "Bypass",

            "-File",

            str(script),

        ]

    bash = shutil.which("bash")

    if not bash:

        return None

    return [bash, str(script)]





def platform_selftest_script(skill_dir: Path) -> Path | None:

    platform_dir = platform_dir_name()

    if platform_dir is None:

        return None

    if platform_dir == "windows":

        return skill_dir / "scripts" / "windows" / "self-test.ps1"

    return skill_dir / "scripts" / platform_dir / "self-test.sh"





def tail(text: str | bytes | None, limit: int = TAIL_LIMIT) -> str:
    return shared_tail_text(text, limit)





def configure_output_streams() -> None:

    for stream in (sys.stdout, sys.stderr):

        reconfigure = getattr(stream, "reconfigure", None)

        if reconfigure:

            reconfigure(errors="replace")





def command_to_string(command: list[str] | str) -> str:
    return shared_command_to_string(command)





def _is_python_executable(value: object) -> bool:

    name = Path(str(value)).name.lower()

    return name in {"python", "python3", "python.exe", "python3.exe", "py", "py.exe"} or str(value) == sys.executable





def _repo_relative_python_script(value: object) -> str | None:

    script = str(value)

    if script in {"-c", "-m"} or not script.endswith(".py"):

        return None

    candidate = Path(script)

    if not candidate.is_absolute():

        candidate = ROOT / candidate

    try:

        return candidate.resolve(strict=False).relative_to(ROOT).as_posix()

    except ValueError:

        return None





def command_with_tracked_python_runner(command: list[str] | str) -> list[str] | str:

    if isinstance(command, str) or len(command) < 2:

        return command

    if not _is_python_executable(command[0]):

        return command

    script_index = 1

    if Path(str(command[0])).name.lower() in {"py", "py.exe"} and len(command) >= 3 and str(command[1]).startswith("-"):

        script_index = 2

    if len(command) <= script_index:

        return command

    rel_script = _repo_relative_python_script(command[script_index])

    if rel_script is None:

        return command

    runner = ROOT / "scripts" / "run_tracked_python.py"

    if (ROOT / rel_script).resolve(strict=False) == runner.resolve(strict=False):

        return command

    return [*command[:script_index], str(runner), rel_script, *command[script_index + 1 :]]





def parse_timeout_seconds(value: str | float | int | None) -> float:

    if value is None or value == "":

        return DEFAULT_CHECK_TIMEOUT_SECONDS

    try:

        timeout = float(value)

    except (TypeError, ValueError) as exc:

        raise argparse.ArgumentTypeError("timeout seconds must be a number") from exc

    if timeout < 0:

        raise argparse.ArgumentTypeError("timeout seconds must be >= 0")

    return timeout





def parse_worker_count(value: str | int | None) -> int:

    if value is None or value == "":

        return 0

    try:

        workers = int(value)

    except (TypeError, ValueError) as exc:

        raise argparse.ArgumentTypeError("worker count must be an integer") from exc

    if workers < 0:

        raise argparse.ArgumentTypeError("worker count must be >= 0")

    return workers





def effective_worker_count(requested: int | None, *, default: int, job_count: int | None = None) -> int:

    workers = default if requested is None or requested == 0 else requested

    workers = max(1, workers)

    if job_count is not None:

        workers = min(workers, max(1, job_count))

    return workers





def assert_safe_command(command: list[str] | str) -> None:

    rendered = command_to_string(command).lower()

    for fragment in DISALLOWED_COMMAND_FRAGMENTS:

        if fragment in rendered:

            raise ValueError(f"disallowed command fragment in healthcheck command: {fragment}")





def run_subprocess(

    name: str,

    command: list[str] | str,

    env: dict[str, str] | None = None,

    timeout_seconds: float | None = DEFAULT_CHECK_TIMEOUT_SECONDS,

) -> dict[str, Any]:

    assert_safe_command(command)

    display_command = command_to_string(command)

    run_command = command_with_tracked_python_runner(command)

    execution = execute_command(
        run_command,
        cwd=ROOT,
        env=env,
        timeout_seconds=timeout_seconds,
        display_command=display_command,
        shell_executable=None if is_windows() else "/bin/bash",
    )

    if execution.timed_out:

        status = "TIMEOUT"

    elif execution.os_error:

        status = "FAIL"

    elif execution.returncode == 0:

        status = "SKIP" if is_skip_output(execution.stdout, execution.stderr) else "PASS"

    else:

        status = "FAIL"

    return execution.to_result(name=name, status=status).to_dict()





def blocked_check(name: str, command: str, reason: str) -> dict[str, Any]:
    return ResultRecord.blocked(name, command, reason).to_dict(include_timeout=False)





def failed_check_from_exception(name: str, command: list[str] | str, exc: BaseException) -> dict[str, Any]:
    return ResultRecord.failed_exception(name, command_to_string(command), exc).to_dict(include_timeout=False)





def normalize_check_spec(check: CheckLike) -> CheckSpec:

    if isinstance(check, CheckSpec):

        return check

    name, command = check

    return CheckSpec(name=str(name), command=command)


def check_names(checks: Iterable[CheckLike]) -> list[str]:
    return [normalize_check_spec(check).name for check in checks]


def duplicate_check_names(checks: Iterable[CheckLike]) -> list[str]:
    seen: set[str] = set()
    duplicates: list[str] = []
    for name in check_names(checks):
        if name in seen and name not in duplicates:
            duplicates.append(name)
        seen.add(name)
    return duplicates


def assert_no_duplicate_check_names(label: str, checks: Iterable[CheckLike]) -> None:
    duplicates = duplicate_check_names(checks)
    if duplicates:
        raise ValueError(f"{label} contains duplicate check names: {', '.join(duplicates)}")


def unique_checks(checks: list[CheckLike]) -> list[CheckLike]:

    """Deduplicate checks by normalized name while preserving first occurrence."""

    unique: list[CheckLike] = []
    seen: set[str] = set()
    for check in checks:
        name = normalize_check_spec(check).name
        if name in seen:
            continue
        seen.add(name)
        unique.append(check)
    return unique





def _emit_progress(progress_stream: Any | None, message: str) -> None:

    if progress_stream is None:

        return

    print(f"[healthcheck] {message}", file=progress_stream, flush=True)





def run_named_checks(

    planned_checks: list[CheckLike],

    *,

    timeout_seconds: float | None,

    workers: int,

    progress_stream: Any | None = None,

) -> list[dict[str, Any]]:

    if not planned_checks:

        return []

    specs = [normalize_check_spec(check) for check in planned_checks]

    total = len(specs)

    worker_count = effective_worker_count(workers, default=DEFAULT_CHECK_WORKERS, job_count=total)

    _emit_progress(progress_stream, f"running {total} checks with check_workers={worker_count} timeout_seconds={timeout_seconds}")



    def run_one(index: int, spec: CheckSpec) -> dict[str, Any]:

        effective_timeout = spec.timeout_seconds if spec.timeout_seconds is not None else timeout_seconds

        started = time.monotonic()

        _emit_progress(progress_stream, f"{index + 1}/{total} start {spec.name}")

        try:

            result = run_subprocess(spec.name, spec.command, timeout_seconds=effective_timeout)

        except BaseException as exc:  # noqa: BLE001 - healthcheck should report all failures.

            result = failed_check_from_exception(spec.name, spec.command, exc)

        elapsed = time.monotonic() - started

        _emit_progress(

            progress_stream,

            f"{index + 1}/{total} done {spec.name}: {result.get('status')} rc={result.get('returncode')} elapsed={elapsed:.2f}s",

        )

        return result



    if worker_count == 1:

        return [run_one(index, spec) for index, spec in enumerate(specs)]



    results_by_index: list[dict[str, Any] | None] = [None] * total



    def run_parallel_segment(segment: list[tuple[int, CheckSpec]]) -> None:

        if not segment:

            return

        executor = concurrent.futures.ThreadPoolExecutor(max_workers=min(worker_count, len(segment)))

        future_to_index = {

            executor.submit(run_one, index, spec): index

            for index, spec in segment

        }

        completed = 0

        interrupted = False

        try:

            for future in concurrent.futures.as_completed(future_to_index):

                index = future_to_index[future]

                spec = specs[index]

                try:

                    results_by_index[index] = future.result()

                except BaseException as exc:  # noqa: BLE001 - healthcheck should report all failures.

                    results_by_index[index] = failed_check_from_exception(spec.name, spec.command, exc)

                completed += 1

                _emit_progress(progress_stream, f"completed {completed}/{len(segment)} parallel checks")

        except KeyboardInterrupt as exc:

            interrupted = True

            _emit_progress(progress_stream, "interrupted while waiting for checks; cancelling unfinished checks")

            for future, index in future_to_index.items():

                if results_by_index[index] is None:

                    future.cancel()

                    spec = specs[index]

                    results_by_index[index] = failed_check_from_exception(spec.name, spec.command, exc)

        finally:

            executor.shutdown(wait=not interrupted, cancel_futures=interrupted)



    parallel_segment: list[tuple[int, CheckSpec]] = []

    for index, spec in enumerate(specs):

        if spec.parallel_safe:

            parallel_segment.append((index, spec))

            continue

        run_parallel_segment(parallel_segment)

        parallel_segment = []

        results_by_index[index] = run_one(index, spec)

    run_parallel_segment(parallel_segment)

    return [result for result in results_by_index if result is not None]





def load_registry_skill_names() -> set[str]:

    registry_path = ROOT / "wuyong-skill-versions.md"

    text = registry_path.read_text(encoding="utf-8")

    if not text.lstrip().startswith("{"):

        fence = "```json"

        start = text.find(fence)

        if start == -1:

            raise ValueError(f"{registry_path.name} must contain a ```json fenced block")

        json_start = text.find("\n", start)

        end = text.find("```", json_start + 1)

        if json_start == -1 or end == -1:

            raise ValueError(f"{registry_path.name} has an unterminated ```json fenced block")

        text = text[json_start + 1 : end].strip()

    data = json.loads(text)

    return {

        str(skill.get("name", ""))

        for skill in data.get("skills", [])

        if isinstance(skill, dict) and skill.get("name")

    }





def load_registry_count() -> int:

    return len(load_registry_skill_names())





def discovered_repo_skill_count() -> int:

    return len([path for path in ROOT.glob("wuyong-*") if path.is_dir() and (path / "SKILL.md").exists()])





def codex_home_path() -> Path:

    return Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))





def current_skills_root() -> Path:

    return Path(os.environ.get("AISKILL_SKILLS_ROOT", str(Path.home() / ".agents" / "skills"))).expanduser()





def installed_skill_count(skills_root: Path) -> int:

    if not skills_root.exists():

        return 0

    return len([path for path in skills_root.glob("wuyong-*") if path.is_dir()])





def installed_skill_names(skills_root: Path) -> set[str]:

    if not skills_root.exists():

        return set()

    return {path.name for path in skills_root.glob("wuyong-*") if path.is_dir()}





def git_output(args: list[str], unavailable_value: str) -> str:

    if shutil.which("git") is None:

        return unavailable_value

    try:

        completed = subprocess.run(

            ["git", *args],

            cwd=ROOT,

            text=True,

            encoding="utf-8",

            errors="replace",

            capture_output=True,

            check=False,

        )

    except OSError:

        return unavailable_value

    if completed.returncode != 0:

        return unavailable_value

    return (completed.stdout or "").strip()





def result_metadata() -> dict[str, Any]:

    codex_home = codex_home_path()

    try:

        registry_skill_names = load_registry_skill_names()

    except Exception:

        registry_skill_names = set()

    current_root = current_skills_root()

    installed_names = installed_skill_names(current_root)

    installed_repo_skill_names = installed_names.intersection(registry_skill_names)

    installed_extra_skill_names = installed_names.difference(registry_skill_names)

    installed_missing_repo_skill_names = registry_skill_names.difference(installed_names)

    if not installed_names:

        installed_skill_registry_status = "not-installed"

    elif installed_missing_repo_skill_names and installed_extra_skill_names:

        installed_skill_registry_status = "partial-repo-skills-plus-extra-local-skills"

    elif installed_missing_repo_skill_names:

        installed_skill_registry_status = "partial-repo-skills-installed"

    elif installed_extra_skill_names:

        installed_skill_registry_status = "extra-local-skills"

    else:

        installed_skill_registry_status = "repo-skills-installed"

    return {

        "repo_root": str(ROOT),

        "current_branch": git_output(["rev-parse", "--abbrev-ref", "HEAD"], "unavailable"),

        "platform": platform.platform(),

        "python_executable": sys.executable,

        "python_version": platform.python_version(),

        "codex_home": str(codex_home),

        "aiskill_skills_root": str(current_root),

        "registry_skill_count": len(registry_skill_names),

        "discovered_repo_skill_count": discovered_repo_skill_count(),

        "installed_skill_count": len(installed_names),

        "installed_repo_skill_count": len(installed_repo_skill_names),

        "installed_extra_skill_count": len(installed_extra_skill_names),

        "installed_missing_repo_skill_count": len(installed_missing_repo_skill_names),

        "installed_skill_registry_status": installed_skill_registry_status,

        "installed_skill_count_note": (

            "installed_skill_count may exceed registry_skill_count when the local skills root contains "

            "additional wuyong-* skills outside this repo registry; use --mode current-install for install validation"

        ),

        "git_status_short": git_output(["status", "--short"], "unavailable"),

    }





def run_temp_install_check(timeout_seconds: float | None = DEFAULT_CHECK_TIMEOUT_SECONDS) -> dict[str, Any]:

    tmpdir = Path(tempfile.mkdtemp(prefix="aiskill-install-"))

    codex_home = tmpdir / "codex-home"

    skills_root = tmpdir / "home" / ".agents" / "skills"

    env = os.environ.copy()

    env["HOME"] = str(tmpdir / "home")

    env["CODEX_HOME"] = str(codex_home)

    env["AISKILL_SKILLS_ROOT"] = str(skills_root)

    try:

        stale_skill = skills_root / "wuyong-task-wizard"

        stale_skill.mkdir(parents=True, exist_ok=True)

        stale_marker = stale_skill / "STALE-INSTALL-MARKER.txt"

        stale_marker.write_text("old same-name skill must be uninstalled before install\n", encoding="utf-8")

        install_command = platform_install_command()

        if install_command is None:

            tool = "PowerShell" if is_windows() else "bash"

            return {

                "name": "temp-install",

                "command": f"{tool} install entrypoint",

                "status": "FAIL",

                "returncode": 127,

                "stdout_tail": "",

                "stderr_tail": f"{tool} was not found on PATH",

            }

        install = run_subprocess("temp-install", install_command, env=env, timeout_seconds=timeout_seconds)

        installed = sorted(path.name for path in skills_root.glob("wuyong-*") if path.is_dir())

        backup_dirs = sorted(path.name for path in skills_root.glob("wuyong-*.backup.*") if path.is_dir())

        listing = "\n".join(str(skills_root / name) for name in installed)

        stdout = "\n".join(part for part in (install["stdout_tail"], listing) if part)

        status = install["status"]

        returncode = int(install["returncode"])

        stderr = install["stderr_tail"]

        if status == "TIMEOUT":

            return {

                "name": "temp-install",

                "command": command_to_string(install_command),

                "status": "TIMEOUT",

                "returncode": returncode,

                "stdout_tail": tail(stdout + f"\ninstalled_count={len(installed)}\ntmpdir={tmpdir}\n"),

                "stderr_tail": tail(stderr),

                "timeout_seconds": install.get("timeout_seconds"),

            }

        try:

            expected_count = load_registry_count()

        except Exception as exc:  # noqa: BLE001 - healthcheck should report all failures.

            status = "FAIL"

            returncode = returncode or 1

            expected_count = -1

            stderr = (stderr + "\n" if stderr else "") + f"registry_count_error={exc}"

        if len(installed) != expected_count:

            status = "FAIL"

            returncode = returncode or 1

            stderr = (stderr + "\n" if stderr else "") + (

                f"installed_count={len(installed)} expected_count={expected_count if expected_count >= 0 else 'unknown'}"

            )

        if stale_marker.exists():

            status = "FAIL"

            returncode = returncode or 1

            stderr = (stderr + "\n" if stderr else "") + "same-name skill was not uninstalled before install"

        if backup_dirs:

            status = "FAIL"

            returncode = returncode or 1

            stderr = (stderr + "\n" if stderr else "") + f"backup_dirs_created={backup_dirs}"

        return {

            "name": "temp-install",

            "command": command_to_string(install_command),

            "status": status,

            "returncode": returncode,

            "stdout_tail": tail(

                stdout

                + f"\ninstalled_count={len(installed)}"

                + f"\nsame_name_uninstall_marker_removed={not stale_marker.exists()}"

                + f"\nbackup_dirs_created={len(backup_dirs)}"

                + f"\ntmpdir={tmpdir}\n"

            ),

            "stderr_tail": tail(stderr),

            "timeout_seconds": install.get("timeout_seconds"),

        }

    finally:

        shutil.rmtree(tmpdir, ignore_errors=True)





def run_all_skill_selftests(

    timeout_seconds: float | None = DEFAULT_CHECK_TIMEOUT_SECONDS,

    selftest_workers: int = DEFAULT_SELFTEST_WORKERS,

) -> dict[str, Any]:

    platform_dir = platform_dir_name()

    script_name = str(Path("scripts") / "windows" / "self-test.ps1") if is_windows() else (

        str(Path("scripts") / str(platform_dir) / "self-test.sh") if platform_dir else "scripts/<unsupported>/self-test"

    )

    tool = "PowerShell" if is_windows() else "bash"

    outputs: list[str] = []

    errors: list[str] = []

    failed = 0

    missing = 0

    skipped = 0

    timed_out = 0



    if platform_dir is None:

        return {

            "name": "all-skill-selftests",

            "command": f"{tool} platform self-test for each wuyong-* skill",

            "status": "FAIL",

            "returncode": 127,

            "stdout_tail": "",

            "stderr_tail": f"unsupported platform: {sys.platform}",

        }



    if platform_selftest_command(Path(script_name)) is None:

        return {

            "name": "all-skill-selftests",

            "command": f"{tool} {script_name} for each wuyong-* skill",

            "status": "FAIL",

            "returncode": 127,

            "stdout_tail": "",

            "stderr_tail": f"{tool} was not found on PATH",

        }



    jobs: list[tuple[str, list[str]]] = []

    for skill_dir in sorted(path for path in ROOT.glob("wuyong-*") if (path / "SKILL.md").exists()):

        script = platform_selftest_script(skill_dir)

        if script is None:

            failed += 1

            errors.append(f"{skill_dir.name}: unsupported platform {sys.platform}")

            continue

        if not script.exists():

            missing += 1

            errors.append(f"{skill_dir.name}: missing {script.relative_to(skill_dir).as_posix()}")

            continue

        command = platform_selftest_command(script)

        if command is None:

            failed += 1

            errors.append(f"{skill_dir.name}: {tool} was not found on PATH")

            continue

        jobs.append((skill_dir.name, command))



    worker_count = effective_worker_count(selftest_workers, default=DEFAULT_SELFTEST_WORKERS, job_count=len(jobs))

    outputs.append(f"selftest_workers={worker_count}")

    outputs.append(f"selftest_jobs={len(jobs)}")



    if worker_count == 1:

        results = []

        for skill_name, command in jobs:

            try:

                result = run_subprocess(skill_name, command, timeout_seconds=timeout_seconds)

            except Exception as exc:  # noqa: BLE001 - healthcheck should report all failures.

                result = failed_check_from_exception(skill_name, command, exc)

            results.append((skill_name, result))

    else:

        result_slots: list[tuple[str, dict[str, Any]] | None] = [None] * len(jobs)

        with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as executor:

            future_to_index = {

                executor.submit(run_subprocess, skill_name, command, None, timeout_seconds): index

                for index, (skill_name, command) in enumerate(jobs)

            }

            for future in concurrent.futures.as_completed(future_to_index):

                index = future_to_index[future]

                skill_name, command = jobs[index]

                try:

                    result = future.result()

                except Exception as exc:  # noqa: BLE001 - healthcheck should report all failures.

                    result = failed_check_from_exception(skill_name, command, exc)

                result_slots[index] = (skill_name, result)

        results = [result for result in result_slots if result is not None]



    for skill_name, result in results:

        outputs.append(f"{skill_name}: {result['status']}")

        stdout = str(result.get("stdout_tail") or "").strip()

        stderr = str(result.get("stderr_tail") or "").strip()

        if stdout:

            outputs.append(stdout)

        if result["status"] == "TIMEOUT":

            timed_out += 1

        elif result["status"] == "SKIP" and int(result.get("returncode") or 0) == 0:

            skipped += 1

        elif result["status"] != "PASS":

            failed += 1

            errors.append(f"{skill_name}: returncode={result['returncode']}")

            if stderr:

                errors.append(stderr)



    status = "PASS"

    if timed_out and failed == timed_out and not missing:

        status = "TIMEOUT"

    elif failed or missing:

        status = "FAIL"

    outputs.append(f"selftest_skipped={skipped}")

    return {

        "name": "all-skill-selftests",

        "command": (

            f"{tool} {script_name} for each wuyong-* skill (workers={worker_count})"

            if is_windows()

            else f"{tool} {script_name} for each wuyong-* skill (workers={worker_count})"

        ),

        "status": status,

        "returncode": 124 if status == "TIMEOUT" else (1 if failed or missing else 0),

        "stdout_tail": tail("\n".join(outputs)),

        "stderr_tail": tail("\n".join(errors)),

        "timeout_seconds": timeout_seconds,

    }





CORE_REGISTRY_CHECKS: tuple[CheckLike, ...] = (
    PYTHON_ENCODING_INTEGRITY_SELFTEST,
    ("version-verify", [sys.executable, "scripts/wuyong_skill_versions.py", "verify"]),
    ("wuyong-skill-versions-selftest", [sys.executable, "scripts/run_wuyong_skill_versions_selftest.py"]),
    DISCOVERABLE_SKILL_SOURCE_SELFTEST,
    WRITER_SYSTEM_MIGRATION_SELFTEST,
    SKILL_MAP_CONSISTENCY_SELFTEST,
)

CORE_SKILL_CHECKS: tuple[CheckLike, ...] = (
    ("aiskill-core-selftest", [sys.executable, "scripts/run_aiskill_core_selftest.py"]),
    VALIDATE_SKILLS_CHECK,
    DOCS_LIST_SMOKE,
    SAFE_COMMIT_SELFTEST,
    SYNC_CODEX_PROMPTS_SELFTEST,
    CODEX_SKILL_BUDGET_AUDIT,
)

CORE_RULE_SELFTESTS: tuple[CheckLike, ...] = (
    COMMAND_GUARD_ENGINE_SELFTEST,
    POLICY_DECISION_ENGINE_SELFTEST,
    CODEX_TUI_KEYMAP_GUARD_SELFTEST,
    PATH_BOUNDARY_SELFTEST,
    VERIFICATION_GATE_SELFTEST,
    COMMUNICATION_ARTIFACT_GATE_SELFTEST,
    HUMAN_OWNERSHIP_GATE_SELFTEST,
    SECURITY_REVIEW_TRIGGER_SELFTEST,
    TEST_ORACLE_CONTRACT_SELFTEST,
    RUNTIME_OBSERVATION_CONTRACT_SELFTEST,
    OPTIMIZE_TEST_GATE_SELFTEST,
    OPTIMIZE_TEST_CASE_MATRIX_SELFTEST,
    CHECK_VERSION_SKILL_SELFTEST,
    SKILL_FUNCTION_CONTRACTS_SELFTEST,
    BUSINESS_MAP_FUNCTION_CONTRACT_SELFTEST,
    AISKILL_EFFECTIVENESS_METRICS_SELFTEST,
    INTERNAL_MODULE_MIGRATION_HARDENING_SELFTEST,
    ("route-engine-selftest", [sys.executable, "scripts/run_route_engine_selftest.py"]),
    ("healthcheck-plan-selftest", [sys.executable, "scripts/run_healthcheck_plan_selftest.py"]),
    HEALTHCHECK_TIMEOUT_SELFTEST,
    HEALTHCHECK_PARALLEL_SELFTEST,
    HEALTHCHECK_CHECKSPEC_SELFTEST,
    HEALTHCHECK_CHECKLIST_SELFTEST,
)

CAPABILITY_CHECKS: tuple[CheckLike, ...] = (
    ("capability-validate", [sys.executable, "scripts/validate_skill_capabilities.py"]),
    CAPABILITY_SYNC_CHECK,
    ("capability-schema-validate", [sys.executable, "scripts/validate_skill_capabilities.py", "--schema"]),
    ("capability-sync-validate", [sys.executable, "scripts/validate_skill_capabilities.py", "--sync"]),
    CAPABILITY_SCHEMA_SELFTEST,
    DISCOVERABILITY_CONTRACT_SELFTEST,
    SKILL_PRESSURE_CONTRACT_SELFTEST,
    SKILL_SLIMMING_SELFTEST,
    CAPABILITY_REGISTRY_CHECK,
    ("trigger-eval-selftest", [sys.executable, "scripts/run_trigger_eval_selftest.py"]),
    ("routing-consistency-selftest", [sys.executable, "scripts/run_routing_consistency_selftest.py"]),
)

INTERNAL_MODULE_CHECKS: tuple[CheckLike, ...] = (
    INTERNAL_MODULE_VALIDATE_CHECK,
    INTERNAL_MODULE_REGISTRY_CHECK,
    INTERNAL_MODULE_ROUTING_SELFTEST,
    DIAGRAM_DESIGNER_SELFTEST,
)

RUNTIME_CHECKS: tuple[CheckLike, ...] = (
    RUNTIME_FOUNDATION_SELFTEST,
    WORKFLOW_RUNTIME_SELFTEST,
    WORKFLOW_RUNTIME_RELEASE_READINESS,
    FORCED_WORKFLOW_SEMANTICS_SELFTEST,
    WORKFLOW_RUNTIME_CONTINUOUS_REFILL_SELFTEST,
    WORKFLOW_RUNTIME_LOOP_CONTRACT_SELFTEST,
    RUNTIME_EXECUTION_SELFTEST,
    CHROME_ACCESS_SELFTEST,
    WIZARD_DELEGATION_DECISION_SELFTEST,
    TASK_WIZARD_MULTI_AGENT_REFILL_SELFTEST,
    ("task-wizard-selftest", [sys.executable, "scripts/run_task_wizard_selftest.py"]),
    ("task-wizard-root-init-selftest", [sys.executable, "scripts/run_task_wizard_root_init_selftest.py"]),
    ("wizard-runtime-persistence-selftest", [sys.executable, "scripts/run_wizard_runtime_persistence_selftest.py"]),
    TASK_WIZARD_SESSION_RENEWAL_SELFTEST,
    NO_WEB_SURFACE_SELFTEST,
    HABIT_GATE_SELFTEST,
    HABIT_FULL_LOAD_GATE_SELFTEST,
    HABIT_SUBAGENT_REATTACH_GATE_SELFTEST,
    HABIT_AGENT_CLEANUP_GATE_SELFTEST,
    HABIT_RUNTIME_CONTRACT_SELFTEST,
    HABIT_ADAPTIVE_CONCURRENCY_SELFTEST,
    HABIT_PROFILE_RESOLUTION_SELFTEST,
    HABIT_ADAPTIVE_CONFLICT_SELFTEST,
    HABIT_ADAPTIVE_SCALING_SELFTEST,
    HABIT_CONTINUOUS_REFILL_SELFTEST,
    HABIT_MULTI_AGENT_INTENT_SELFTEST,
    HABIT_ULTRA_GATE_SELFTEST,
    HABIT_CLOSEOUT_CONTRACT_SELFTEST,
    HABIT_FULL_HARD_GATE_DOC_SELFTEST,
    ("task-wizard-supervisor-flag-selftest", [sys.executable, "scripts/run_task_wizard_supervisor_flag_selftest.py"]),
    ("activation-parser-selftest", [sys.executable, "scripts/run_activation_parser_selftest.py"]),
    ("supervisor-gate-protocol-selftest", [sys.executable, "scripts/run_supervisor_gate_protocol_selftest.py"]),
    ("session-summary-selftest", [sys.executable, "scripts/run_session_summary_selftest.py"]),
    ("task-wizard-supervisor-worker-mode-selftest", [sys.executable, "scripts/run_task_wizard_supervisor_worker_mode_selftest.py"]),
    ("task-context-selftest", [sys.executable, "scripts/run_task_context_selftest.py"]),
    TASK_CONTEXT_ROOT_DEFAULTS_PROFILE_SPLIT_SELFTEST,
    TASK_CONTEXT_SESSION_RENEWAL_SELFTEST,
    SESSION_RENEWAL_LAUNCHER_REQUEST_SELFTEST,
    YONGCODEX_SUPERVISED_MARKER_SELFTEST,
    WIZARD_TASK_QUEUE_SELFTEST,
    ("task-context-unique-id-selftest", [sys.executable, "scripts/run_task_context_unique_id_selftest.py"]),
)

CODE_MAP_CHECKS: tuple[CheckLike, ...] = (
    CODEREVIEW_SELFTEST,
    CODE_MAP_SELFTEST,
    CODE_MAP_PROJECT_SCAN_PLAN_SELFTEST,
    CODE_MAP_PROJECT_SCAN_RESULT_SELFTEST,
    CODE_MAP_STATIC_GRAPH_BUILDER_SELFTEST,
    CODE_MAP_REVIEW_UPDATE_DIFF_SELFTEST,
    CODE_MAP_FULL_FLOW_SELFTEST,
    CODEREVIEW_CODE_MAP_INTEGRATION_SELFTEST,
    ("frontend-business-map-selftest", [sys.executable, "scripts/run_frontend_business_map_selftest.py"]),
)

CODEXMGR_CHECKS: tuple[CheckLike, ...] = (
    CODEXMGR_SCHEMA_SELFTEST,
    CODEXMGR_QUEUE_SELFTEST,
    CODEXMGR_HABIT_CONNECTION_SELFTEST,
    CODEXMGR_ADAPTIVE_HABIT_SELFTEST,
    CODEXMGR_PROCESS_MANAGEMENT_SELFTEST,
    CODEXMGR_WEB_LOCALONLY_SELFTEST,
    CODEXMGR_START_SCRIPTS_SELFTEST,
    CODEXMGR_CONTROL_COMMAND_SELFTEST,
    CODEXMGR_PACKAGE_DATA_SELFTEST,
    CODEXMGR_MIGRATION_SELFTEST,
    CODEXMGR_SCHEMA_SNAPSHOT_SELFTEST,
    CODEXMGR_API_TEST_HELPERS_SELFTEST,
    CODEXMGR_API_SECURITY_SELFTEST,
)

OBSERVATION_CHECKS: tuple[CheckLike, ...] = (
    ("self-improving-selftest", [sys.executable, "scripts/run_self_improving_selftest.py"]),
    ("context-observation-compressor-selftest", [sys.executable, "scripts/run_context_observation_compressor_selftest.py"]),
    ("observation-parser-taxonomy-selftest", [sys.executable, "scripts/run_observation_parser_taxonomy_selftest.py"]),
    ("context-observation-intake-selftest", [sys.executable, "scripts/run_context_observation_intake_selftest.py"]),
    ("shared-memory-selftest", [sys.executable, "scripts/run_shared_memory_selftest.py"]),
    ("context-budgeter-selftest", [sys.executable, "scripts/run_context_budgeter_selftest.py"]),
    ("runtime-trace-context-events-selftest", [sys.executable, "scripts/run_runtime_trace_context_events_selftest.py"]),
    ("evidence-compression-gate-selftest", [sys.executable, "scripts/run_evidence_compression_gate_selftest.py"]),
    ("context-correction-proposal-selftest", [sys.executable, "scripts/run_context_correction_proposal_selftest.py"]),
    ("context-intelligence-e2e-selftest", [sys.executable, "scripts/run_context_intelligence_e2e_selftest.py"]),
    ("context-intelligence-rehearsal-selftest", [sys.executable, "scripts/run_context_intelligence_rehearsal_selftest.py"]),
    ("context-observation-gain-selftest", [sys.executable, "scripts/run_context_observation_gain_selftest.py"]),
    TOKEN_ECONOMY_GATE_SELFTEST,
    TOKEN_SAVINGS_CLOSEOUT_GATE_SELFTEST,
    ("observation-rewrite-plan-selftest", [sys.executable, "scripts/run_observation_rewrite_plan_selftest.py"]),
    ("wuyong-observe-selftest", [sys.executable, "scripts/run_wuyong_observe_selftest.py"]),
)

LEGACY_COMPAT_CHECKS: tuple[CheckLike, ...] = (
    SUPERVISOR_REATTACH_SELFTEST,
    ("supervisor-control-plane-selftest", [sys.executable, "scripts/run_supervisor_control_plane_selftest.py"]),
    ("supervisor-daemon-lite-selftest", [sys.executable, "scripts/run_supervisor_daemon_lite_selftest.py"]),
    SUPERVISOR_RESULT_INGEST_SELFTEST,
    SUPERVISOR_PROFILE_SELFTEST,
    ("supervisor-safety-selftest", [sys.executable, "scripts/run_supervisor_safety_selftest.py"]),
    ("supervisor-codex-protocol-selftest", [sys.executable, "scripts/run_supervisor_codex_protocol_selftest.py"]),
)

FULL_ONLY_CHECKS: tuple[CheckLike, ...] = (
    ("subprocess-output-decoding", [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'utf8:\\xe4\\xb8\\xad\\xe6\\x96\\x87\\ninvalid:\\xff\\n')"]),
    ("cluster-audit", [sys.executable, "scripts/audit_skill_cluster.py"]),
    ("cluster-flow-selftest", [sys.executable, "scripts/run_cluster_flow_selftest.py"]),
    ("execution-flow-selftest", [sys.executable, "scripts/run_execution_flow_selftest.py"]),
    ("prompt-pack-selftest", [sys.executable, "scripts/run_prompt_pack_selftest.py"]),
    ("profile-selftest", [sys.executable, "scripts/run_profile_selftest.py"]),
    ("forward-sync-selftest", [sys.executable, "scripts/run_forward_sync_selftest.py"]),
    ("control-plane-selftest", [sys.executable, "scripts/run_control_plane_selftest.py"]),
    ("long-task-simulation-selftest", [sys.executable, "scripts/run_long_task_simulation_selftest.py"]),
    ("bugfix-discipline-selftest", [sys.executable, "scripts/run_bugfix_discipline_selftest.py"]),
    CLOSEOUT_SYNC_SELFTEST,
    WINDOWS_PLATFORM_BOUNDARY_SELFTEST,
    INSTALL_SCOPE_WINDOWS_SELFTEST,
    ("install-scope-selftest", [sys.executable, "scripts/run_install_scope_selftest.py"]),
    CODEXMGR_PACKAGE_WHEEL_SELFTEST,
    ("agent-friendly-project-starter-selftest", [sys.executable, "scripts/run_agent_friendly_project_starter_selftest.py"]),
)

INSTALL_CHECKS: tuple[CheckLike, ...] = (
    CURRENT_INSTALL_DUPLICATE_SELFTEST,
    MIGRATE_VISIBLE_SKILLS_SELFTEST,
)

PROMPT_RENDER_CHECKS: tuple[CheckLike, ...] = (
    ("render-list", [sys.executable, "scripts/render_prompt_pack.py", "--list"]),
    ("render-healthcheck", [sys.executable, "scripts/render_prompt_pack.py", "--name", "healthcheck"]),
    ("render-task-wizard", [sys.executable, "scripts/render_prompt_pack.py", "--name", "task-wizard"]),
    (
        "render-task-context",
        [
            sys.executable,
            "scripts/render_prompt_pack.py",
            "--name",
            "task-context",
            "--var",
            "TASK_CONTEXT_ACTION=resume",
            "--var",
            "GLOBAL_TASK_NO=123456",
            "--var",
            "TASK_CONTEXT_ROOT=/tmp/wuyong-synthetic/task-context",
            "--var",
            "IMPLEMENTATION_ROOT=/tmp/wuyong-synthetic/impl",
            "--var",
            "CONTEXT_ROOT=/tmp/wuyong-synthetic/context",
            "--var",
            "ARTIFACT_ROOT=/tmp/wuyong-synthetic/artifacts",
            "--var",
            "KNOWLEDGE_ROOT=/tmp/wuyong-synthetic/knowledge",
            "--var",
            "ALLOWED_PATHS=/tmp/wuyong-synthetic/impl",
            "--var",
            "NO_TOUCH_PATHS=/tmp/wuyong-synthetic/no-touch",
            "--var",
            "SAFETY_BOUNDARY=none",
            "--var",
            "ACTIVE_ROUTE_SKILLS=wuyong-task-context,wuyong-context-budgeter,wuyong-habit-lite,wuyong-correction-memory",
            "--var",
            "CORRECTION_MEMORY_STATUS=none found",
            "--var",
            "SELF_IMPROVING_PREFLIGHT=HOT memory: 0 rules; project memory: 0 rules; recent corrections: 0; unresolved errors: 0",
        ],
    ),
    (
        "render-frontend-business-map",
        [
            sys.executable,
            "scripts/render_prompt_pack.py",
            "--name",
            "frontend-business-map",
            "--var",
            "PROJECT=Synthetic frontend map",
            "--var",
            "IMPLEMENTATION_ROOT=/tmp/wuyong-synthetic/frontend",
            "--var",
            "CONTEXT_ROOT=/tmp/wuyong-synthetic/context",
            "--var",
            "ARTIFACT_ROOT=/tmp/wuyong-synthetic/artifacts",
            "--var",
            "KNOWLEDGE_ROOT=/tmp/wuyong-synthetic/knowledge",
            "--var",
            "FRONTEND_STACK=React / Vite",
            "--var",
            "BUSINESS_DOMAIN=synthetic order management",
            "--var",
            "BUSINESS_KEYWORDS=orders, approvals, status flow",
            "--var",
            "ONLINE_RESEARCH_ALLOWED=no",
            "--var",
            "TESTCASE_PATHS=/tmp/wuyong-synthetic/tests",
            "--var",
            "MANUAL_PATHS=/tmp/wuyong-synthetic/manuals",
            "--var",
            "OUTPUT_GOAL=Control Semantics Table and Click Path Model",
            "--var",
            "ALLOWED_PATHS=/tmp/wuyong-synthetic",
            "--var",
            "NO_TOUCH_PATHS=/tmp/wuyong-synthetic/no-touch",
            "--var",
            "ACCEPTANCE=offline mode lists gaps and does not fabricate background",
        ],
    ),
    (
        "render-playdown-plan-only",
        [
            sys.executable,
            "scripts/render_prompt_pack.py",
            "--name",
            "playdown-plan-only",
            "--profile",
            "profiles/examples/local-dry-run.example.json",
            "--var",
            "BIG_TASK=Synthetic plan-only task",
        ],
    ),
    (
        "render-agent-friendly-project",
        [
            sys.executable,
            "scripts/render_prompt_pack.py",
            "--name",
            "agent-friendly-project",
            "--var",
            "PROJECT_GOAL=Start a synthetic agent-friendly project",
            "--var",
            "TARGET_DIR=/tmp/wuyong-synthetic/project",
            "--var",
            "TARGET_STACK=python",
            "--var",
            "INCLUDE_CLAUDE_MD=yes",
            "--var",
            "ALLOWED_PATHS=README.md, AGENTS.md, docs/**, src/**, tests/**",
            "--var",
            "NO_TOUCH_PATHS=.env, .env.*, secrets/**, credentials/**, .git/**",
            "--var",
            "VALIDATION_COMMANDS=python3 -m pytest",
            "--var",
            "CI_NEEDS=GitHub Actions",
            "--var",
            "START_MODE=plan-only",
            "--var",
            "STOP_CONDITIONS=stop before writes unless scaffold is confirmed",
        ],
    ),
    (
        "render-closeout-sync",
        [
            sys.executable,
            "scripts/render_prompt_pack.py",
            "--name",
            "closeout-sync",
            "--profile",
            "profiles/examples/local-dry-run.example.json",
            "--var",
            "COMPLETED_WORK=Synthetic feature completed",
            "--var",
            "CHANGED_FILES=README.md, src/example.py",
            "--var",
            "EVIDENCE_MANIFEST=/tmp/wuyong-synthetic/context/evidence-manifest.md",
            "--var",
            "SYNC_SCOPE=read-only proposal",
        ],
    ),
)


def default_checks_raw(

    include_composite_audit: bool,

    include_current_install: bool,

    include_frontend_build: bool = False,

    require_frontend_build: bool = False,

) -> list[CheckLike]:

    checks: list[CheckLike] = [
        *CORE_REGISTRY_CHECKS,
        *CORE_SKILL_CHECKS,
        *INTERNAL_MODULE_CHECKS,
        *RUNTIME_CHECKS,
        *CODE_MAP_CHECKS,
        *CODEXMGR_CHECKS,
        *OBSERVATION_CHECKS,
        *CORE_RULE_SELFTESTS,
        *INSTALL_CHECKS,
        *FULL_ONLY_CHECKS,
        *LEGACY_COMPAT_CHECKS,
        *CAPABILITY_CHECKS,
    ]

    if include_current_install:

        checks.append(

            (

                "version-verify-current-install",

                [sys.executable, "scripts/wuyong_skill_versions.py", "verify", "--check-installed"],

            )

        )

    if include_composite_audit:

        checks.append(

            (

                "audit-with-all-selftests",

                [

                    sys.executable,

                    "scripts/audit_skill_cluster.py",

                    "--include-flow-selftest",

                    "--include-prompt-pack-selftest",

                    "--include-profile-selftest",

                    "--include-execution-flow-selftest",

                    "--include-task-wizard-selftest",

                    "--include-task-wizard-supervisor-flag-selftest",

                    "--include-task-wizard-supervisor-worker-mode-selftest",

                    "--include-task-context-selftest",

                    "--include-control-plane-selftest",

                    "--include-long-task-simulation-selftest",

                    "--include-frontend-business-map-selftest",

                    "--include-bugfix-discipline-selftest",

                    "--include-closeout-sync-selftest",

                    "--include-agent-friendly-project-starter-selftest",

                    "--include-supervisor-codex-protocol-selftest",

                    "--include-v1-8",

                ],

            )

        )

    if require_frontend_build:
        checks.append(CODEXMGR_FRONTEND_BUILD_REQUIRE_SELFTEST)
    elif include_frontend_build:
        checks.append(CODEXMGR_FRONTEND_BUILD_SELFTEST)

    checks.extend(PROMPT_RENDER_CHECKS)

    return checks


def default_checks(

    include_composite_audit: bool,

    include_current_install: bool,

    include_frontend_build: bool = False,

    require_frontend_build: bool = False,

) -> list[CheckLike]:

    checks = default_checks_raw(
        include_composite_audit=include_composite_audit,
        include_current_install=include_current_install,
        include_frontend_build=include_frontend_build,
        require_frontend_build=require_frontend_build,
    )
    assert_no_duplicate_check_names("default_checks", checks)
    return unique_checks(checks)





def quick_checks_raw() -> list[CheckLike]:

    return [
        *CORE_REGISTRY_CHECKS,
        VALIDATE_SKILLS_CHECK,
        DOCS_LIST_SMOKE,
        SAFE_COMMIT_SELFTEST,
        CODEX_SKILL_BUDGET_AUDIT,
        *INTERNAL_MODULE_CHECKS,
        RUNTIME_FOUNDATION_SELFTEST,
        WORKFLOW_RUNTIME_RELEASE_READINESS,
        FORCED_WORKFLOW_SEMANTICS_SELFTEST,
        WORKFLOW_RUNTIME_CONTINUOUS_REFILL_SELFTEST,
        WORKFLOW_RUNTIME_LOOP_CONTRACT_SELFTEST,
        RUNTIME_EXECUTION_SELFTEST,
        WIZARD_DELEGATION_DECISION_SELFTEST,
        TASK_WIZARD_MULTI_AGENT_REFILL_SELFTEST,
        NO_WEB_SURFACE_SELFTEST,
        HABIT_GATE_SELFTEST,
        HABIT_FULL_LOAD_GATE_SELFTEST,
        HABIT_RUNTIME_CONTRACT_SELFTEST,
        HABIT_PROFILE_RESOLUTION_SELFTEST,
        HABIT_CONTINUOUS_REFILL_SELFTEST,
        HABIT_MULTI_AGENT_INTENT_SELFTEST,
        HABIT_ULTRA_GATE_SELFTEST,
        ("task-wizard-selftest", [sys.executable, "scripts/run_task_wizard_selftest.py"]),
        ("task-wizard-root-init-selftest", [sys.executable, "scripts/run_task_wizard_root_init_selftest.py"]),
        ("wizard-runtime-persistence-selftest", [sys.executable, "scripts/run_wizard_runtime_persistence_selftest.py"]),
        ("task-context-selftest", [sys.executable, "scripts/run_task_context_selftest.py"]),
        WIZARD_TASK_QUEUE_SELFTEST,
        CODEXMGR_SCHEMA_SELFTEST,
        CODEXMGR_WEB_LOCALONLY_SELFTEST,
        CODEXMGR_START_SCRIPTS_SELFTEST,
        CODEXMGR_CONTROL_COMMAND_SELFTEST,
        CODEXMGR_PACKAGE_DATA_SELFTEST,
        CODEXMGR_MIGRATION_SELFTEST,
        CODEXMGR_SCHEMA_SNAPSHOT_SELFTEST,
        CODEXMGR_API_TEST_HELPERS_SELFTEST,
        CODEXMGR_API_SECURITY_SELFTEST,
        ("context-observation-compressor-selftest", [sys.executable, "scripts/run_context_observation_compressor_selftest.py"]),
        ("context-observation-intake-selftest", [sys.executable, "scripts/run_context_observation_intake_selftest.py"]),
        ("evidence-compression-gate-selftest", [sys.executable, "scripts/run_evidence_compression_gate_selftest.py"]),
        TOKEN_ECONOMY_GATE_SELFTEST,
        CAPABILITY_SYNC_CHECK,
        CAPABILITY_SCHEMA_SELFTEST,
        DISCOVERABILITY_CONTRACT_SELFTEST,
        SKILL_PRESSURE_CONTRACT_SELFTEST,
        SKILL_SLIMMING_SELFTEST,
        CAPABILITY_REGISTRY_CHECK,
        *CORE_RULE_SELFTESTS,
    ]


def quick_checks() -> list[CheckLike]:

    checks = quick_checks_raw()
    assert_no_duplicate_check_names("quick_checks", checks)
    return unique_checks(checks)





def current_install_checks() -> list[CheckLike]:

    checks: list[CheckLike] = [

        CheckSpec(

            "version-verify-current-install",

            [sys.executable, "scripts/wuyong_skill_versions.py", "verify", "--check-installed"],

            uses_global_codex_home=True,

        )

    ]

    if is_windows():

        checks.append(CheckSpec(

            "codex-tui-keymap-current-install",

            [sys.executable, "scripts/codex_tui_keymap_guard.py", "--format", "json"],

            uses_global_codex_home=True,

        ))

    return checks





def run_checks(

    include_install: bool = False,

    include_composite_audit: bool = True,

    include_current_install: bool = False,

    include_frontend_build: bool = False,

    require_frontend_build: bool = False,

    mode: str | None = None,

    check_timeout_seconds: float | None = DEFAULT_CHECK_TIMEOUT_SECONDS,

    check_workers: int = DEFAULT_CHECK_WORKERS,

    selftest_workers: int = DEFAULT_SELFTEST_WORKERS,

    progress_stream: Any | None = None,

) -> dict[str, Any]:

    checks: list[dict[str, Any]] = []

    if mode:

        assert_plan_safe(plan_healthcheck(mode, platform_dir_name() or None, format_json=True))



    if mode == "quick":

        planned_checks = quick_checks()

        run_skill_selftests = False

        run_temp_install = False

        current_install_requested = False

    elif mode == "current-install":

        planned_checks = current_install_checks()

        run_skill_selftests = False

        run_temp_install = False

        current_install_requested = True

    else:

        planned_checks = default_checks(

            include_composite_audit=include_composite_audit,

            include_current_install=include_current_install,

            include_frontend_build=include_frontend_build,

            require_frontend_build=require_frontend_build,

        )

        run_skill_selftests = True

        run_temp_install = include_install

        current_install_requested = include_current_install



    if current_install_requested:

        skills_root = current_skills_root()

        if not skills_root.exists():

            checks.append(

                blocked_check(

                    "current-install-skills-root",

                    "AISKILL_SKILLS_ROOT skills directory check",

                    f"skills directory does not exist: {skills_root}",

                )

            )

            planned_checks = [

                check

                for check in planned_checks

                if normalize_check_spec(check).name != "version-verify-current-install"

            ]



    checks.extend(

        run_named_checks(

            planned_checks,

            timeout_seconds=check_timeout_seconds,

            workers=check_workers,

            progress_stream=progress_stream,

        )

    )

    if run_skill_selftests:

        checks.append(

            run_all_skill_selftests(

                timeout_seconds=check_timeout_seconds,

                selftest_workers=selftest_workers,

            )

        )

    if run_temp_install:

        checks.append(run_temp_install_check(timeout_seconds=check_timeout_seconds))



    passed = sum(1 for check in checks if check["status"] == "PASS")

    skipped = sum(1 for check in checks if check["status"] == "SKIP")

    failed = sum(1 for check in checks if check["status"] == "FAIL")

    partial = sum(1 for check in checks if check["status"] == "PARTIAL")

    blocked = sum(1 for check in checks if check["status"] == "BLOCKED")

    timeout = sum(1 for check in checks if check["status"] == "TIMEOUT")

    unverified = sum(1 for check in checks if check["status"] == "UNVERIFIED")

    return {

        "status": "FAIL" if failed or partial or blocked or timeout or unverified else "PASS",

        "metadata": result_metadata(),

        "execution": {

            "check_workers": effective_worker_count(

                check_workers,

                default=DEFAULT_CHECK_WORKERS,

                job_count=len(planned_checks),

            ),

            "selftest_workers": effective_worker_count(

                selftest_workers,

                default=DEFAULT_SELFTEST_WORKERS,

            ),

            "check_timeout_seconds": check_timeout_seconds,

        },

        "checks": checks,

        "summary": {

            "passed": passed,

            "skipped": skipped,

            "failed": failed,

            "partial": partial,

            "blocked": blocked,

            "timeout": timeout,

            "unverified": unverified,

        },

    }





def print_text(result: dict[str, Any]) -> None:

    print(result["status"])

    summary = result["summary"]

    print(

        "summary: "

        f"passed={summary['passed']} "

        f"skipped={summary.get('skipped', 0)} "

        f"failed={summary['failed']} "

        f"partial={summary['partial']} "

        f"blocked={summary['blocked']} "

        f"timeout={summary.get('timeout', 0)} "

        f"unverified={summary['unverified']}"

    )

    for check in result["checks"]:

        print(f"- {check['name']}: {check['status']} ({check['returncode']})")

        stdout = check.get("stdout_tail", "").strip()

        stderr = check.get("stderr_tail", "").strip()

        if stdout:

            print("  stdout_tail:")

            for line in stdout.splitlines()[-8:]:

                print(f"    {line}")

        if stderr:

            print("  stderr_tail:")

            for line in stderr.splitlines()[-8:]:

                print(f"    {line}")





def summarize_result(result: dict[str, Any]) -> dict[str, Any]:

    """Return bounded machine-readable evidence for chat/polling surfaces."""

    checks = result.get("checks", [])

    failed_checks = [

        check.get("name", "")

        for check in checks

        if check.get("status") == "FAIL"

    ]

    skipped_checks = [

        check.get("name", "")

        for check in checks

        if check.get("status") == "SKIP"

    ]

    non_pass_checks = [

        {

            "name": check.get("name", ""),

            "status": check.get("status", ""),

            "returncode": check.get("returncode"),

            "timeout_seconds": check.get("timeout_seconds"),

        }

        for check in checks

        if check.get("status") != "PASS"

    ]

    return {

        "status": result.get("status"),

        "summary": result.get("summary", {}),

        "metadata": result.get("metadata", {}),

        "execution": result.get("execution", {}),

        "failed_checks": failed_checks,

        "skipped_checks": skipped_checks,

        "non_pass_checks": non_pass_checks,

        "check_count": len(checks),

        "output_policy": {

            "summary_only": True,

            "omitted_fields": ["checks.stdout_tail", "checks.stderr_tail"],

            "full_output_guidance": "Run without --summary-only and redirect stdout to an artifact/log file.",

        },

    }





def main() -> int:

    parser = argparse.ArgumentParser(description="Run all deterministic Wuyong skill cluster checks")

    parser.add_argument("--format", choices=("text", "json"), default="text")

    parser.add_argument(

        "--summary-only",

        action="store_true",

        help=(

            "With --format json, print bounded status metadata and non-PASS check names only. "

            "Use this for polling/chat surfaces; redirect full JSON to a file when details are needed."

        ),

    )

    parser.add_argument("--mode", choices=HEALTHCHECK_MODES)

    parser.add_argument("--include-install", action="store_true")

    parser.add_argument(

        "--include-current-install",

        action="store_true",

        help=(

            "Also verify the current CODEX_HOME skill installation during the full/default check. "

            "Use --mode current-install for the lightweight post-install check."

        ),

    )

    parser.add_argument(
        "--include-frontend-build",
        action="store_true",
        help=(
            "Include the optional codexmgr frontend build selftest in full/default checks using --run. "
            "CI normally uses the dedicated frontend-build job instead."
        ),
    )
    parser.add_argument(
        "--require-frontend-build",
        action="store_true",
        help=(
            "Include the codexmgr frontend build selftest in strict --require mode. "
            "Equivalent to WUYONG_HEALTHCHECK_REQUIRE_FRONTEND_BUILD=1."
        ),
    )

    parser.add_argument(

        "--include-composite-audit",

        action="store_true",

        help="Compatibility flag; the nested composite audit is included by default outside nested audit runs.",

    )

    parser.add_argument(

        "--no-composite-audit",

        action="store_true",

        help="Skip the nested composite audit for faster local iteration.",

    )

    try:

        default_check_timeout_seconds = parse_timeout_seconds(

            os.environ.get("WUYONG_HEALTHCHECK_CHECK_TIMEOUT_SECONDS")

        )

    except argparse.ArgumentTypeError as exc:

        parser.error(f"invalid WUYONG_HEALTHCHECK_CHECK_TIMEOUT_SECONDS: {exc}")

    try:

        default_check_workers = parse_worker_count(os.environ.get("WUYONG_HEALTHCHECK_CHECK_WORKERS"))

    except argparse.ArgumentTypeError as exc:

        parser.error(f"invalid WUYONG_HEALTHCHECK_CHECK_WORKERS: {exc}")

    if default_check_workers == 0:

        default_check_workers = DEFAULT_CHECK_WORKERS

    try:

        default_selftest_workers = parse_worker_count(os.environ.get("WUYONG_HEALTHCHECK_SELFTEST_WORKERS"))

    except argparse.ArgumentTypeError as exc:

        parser.error(f"invalid WUYONG_HEALTHCHECK_SELFTEST_WORKERS: {exc}")

    if default_selftest_workers == 0:

        default_selftest_workers = DEFAULT_SELFTEST_WORKERS

    parser.add_argument(

        "--check-timeout-seconds",

        type=parse_timeout_seconds,

        default=default_check_timeout_seconds,

        help="Per child check timeout. Use 0 to disable. Defaults to WUYONG_HEALTHCHECK_CHECK_TIMEOUT_SECONDS or 300.",

    )

    parser.add_argument(

        "--check-workers",

        type=parse_worker_count,

        default=default_check_workers,

        help=(

            "Bounded parallelism for independent top-level checks. "

            "Use 1 for serial, 0 for auto. Defaults to WUYONG_HEALTHCHECK_CHECK_WORKERS or auto."

        ),

    )

    parser.add_argument(

        "--progress",

        choices=("always", "never"),

        default="always",

        help="Emit top-level healthcheck progress to stderr. Use never for completely quiet JSON stdout.",

    )

    parser.add_argument(

        "--selftest-workers",

        type=parse_worker_count,

        default=default_selftest_workers,

        help=(

            "Bounded parallelism for per-skill platform self-tests. "

            "Use 1 for serial, 0 for auto. Defaults to WUYONG_HEALTHCHECK_SELFTEST_WORKERS or auto."

        ),

    )

    args = parser.parse_args()

    if args.include_composite_audit and args.no_composite_audit:

        parser.error("--include-composite-audit and --no-composite-audit cannot be used together")

    if args.check_workers == 0:

        args.check_workers = DEFAULT_CHECK_WORKERS

    if args.selftest_workers == 0:

        args.selftest_workers = DEFAULT_SELFTEST_WORKERS



    include_composite_audit = not args.no_composite_audit and os.environ.get("WUYONG_AUDIT_NESTED") != "1"

    include_install = args.include_install

    include_current_install = args.include_current_install

    include_frontend_build = (
        args.include_frontend_build
        or os.environ.get("WUYONG_HEALTHCHECK_INCLUDE_FRONTEND_BUILD") == "1"
    )
    require_frontend_build = (
        args.require_frontend_build
        or os.environ.get("WUYONG_HEALTHCHECK_REQUIRE_FRONTEND_BUILD") == "1"
    )

    if args.mode == "current-install":

        include_current_install = True

    elif args.mode == "full-install":

        include_install = True

    result = run_checks(

        include_install=include_install,

        include_composite_audit=include_composite_audit,

        include_current_install=include_current_install,

        include_frontend_build=include_frontend_build,

        require_frontend_build=require_frontend_build,

        mode=args.mode,

        check_timeout_seconds=args.check_timeout_seconds,

        check_workers=args.check_workers,

        selftest_workers=args.selftest_workers,

        progress_stream=None if args.progress == "never" else sys.stderr,

    )

    if args.format == "json":

        payload = summarize_result(result) if args.summary_only else result

        print(json.dumps(payload, ensure_ascii=True, indent=2))

    else:

        print_text(result)

    return 0 if result["status"] == "PASS" else 1





if __name__ == "__main__":

    configure_output_streams()

    raise SystemExit(main())
