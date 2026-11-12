#!/usr/bin/env python3

"""Run the one-command deterministic Wuyong Skill Cluster healthcheck."""



from __future__ import annotations



import argparse

import concurrent.futures

from dataclasses import dataclass

import hashlib

import json

import os

import platform

import re

import shutil

import subprocess

import sys

import tempfile

import threading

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

CHECK_RESOURCE_CLASSES = frozenset(
    {
        "cpu",
        "git_repo",
        "scope_repository_index",
        "process_registry",
        "browser",
        "filesystem_global",
    }
)

SKIP_OUTPUT_MARKERS = (

    "[SKIP]",

    "[HEALTHCHECK][SKIP]",

    "STATUS=SKIP",

    "STATUS: SKIP",

    '"STATUS":"SKIP"',

    '"STATUS": "SKIP"',

)





@dataclass(frozen=True)
class PlatformCommand:
    windows: tuple[str, ...]
    linux: tuple[str, ...]
    macos: tuple[str, ...]

    def resolve(self, target_platform: str) -> list[str]:
        if target_platform not in {"windows", "linux", "macos"}:
            raise ValueError(f"unsupported command platform: {target_platform}")
        return list(getattr(self, target_platform))


@dataclass(frozen=True)
class CheckSpec:

    name: str

    command: list[str] | str | PlatformCommand

    timeout_seconds: float | None = None

    parallel_safe: bool = True

    writes_repo: bool = False

    uses_global_codex_home: bool = False

    resource_class: tuple[str, ...] = ("cpu",)

    required: bool = True

    platforms: tuple[str, ...] = ("windows", "linux", "macos")

    warning_policy: str = "diagnostic"





CheckLike = Union[CheckSpec, tuple[str, Union[list[str], str]]]





def auto_worker_count(limit: int) -> int:

    return max(1, min(limit, os.cpu_count() or 1))





def first_effective_line(text: str) -> str:

    for line in text.splitlines():

        stripped = line.strip().lstrip("\ufeff")

        if stripped:

            return stripped

    return ""





def top_level_json_object(text: str) -> dict[str, Any] | None:

    stripped = text.strip().lstrip("\ufeff")

    if not stripped:

        return None

    try:

        payload = json.loads(stripped)

    except (json.JSONDecodeError, TypeError):

        return None

    return payload if isinstance(payload, dict) else None


def top_level_json_objects(text: str) -> list[dict[str, Any]]:

    candidates: list[dict[str, Any]] = []

    whole = top_level_json_object(text)

    if whole is not None:

        candidates.append(whole)

    for line in text.splitlines():

        stripped = line.strip().lstrip("\ufeff")

        if not (stripped.startswith("{") and stripped.endswith("}")):

            continue

        candidate = top_level_json_object(stripped)

        if candidate is not None and candidate not in candidates:

            candidates.append(candidate)

    return candidates


def nonnegative_int(value: Any) -> int | None:

    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:

        return value

    return None


SUITE_SUMMARY_PATTERN = re.compile(
    r"^SUMMARY\s+total=(\d+)\s+passed=(\d+)\s+failed=(\d+)\s+skipped=(\d+)\s*$",
    re.IGNORECASE,
)


INLINE_SKIP_PATTERN = re.compile(
    r"(?:^|[\s;(,])"
    r"(?:(?P<requirement>required|optional):)?"
    r"(?P<name>[A-Za-z][A-Za-z0-9_.-]*)"
    r"=SKIP\((?P<reason>[^()\r\n]+)\)"
    r"(?=$|[\s;),.])",
    re.IGNORECASE,
)


def inline_skip_records(stdout: str, stderr: str) -> list[dict[str, str]]:
    """Parse explicit ``name=SKIP(reason)`` child-coverage records.

    Bare records are optional by contract. A child may mark required coverage
    explicitly with ``required:name=SKIP(reason)``; ordinary prose containing
    the word ``skip`` is intentionally outside this narrow grammar.
    """

    records: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for text in (stdout, stderr):
        for line in text.splitlines():
            for match in INLINE_SKIP_PATTERN.finditer(line):
                requirement = (match.group("requirement") or "optional").lower()
                name = match.group("name")
                reason = match.group("reason").strip()
                if not reason:
                    continue
                identity = (requirement, name, reason)
                if identity in seen:
                    continue
                seen.add(identity)
                records.append(
                    {
                        "requirement": requirement,
                        "name": name,
                        "reason": reason,
                    }
                )
    return records


def merge_inline_skip_coverage(
    child_coverage: dict[str, Any],
    child_contract_problems: list[str],
    records: list[dict[str, str]],
) -> list[str]:
    """Merge narrow inline skip records into structured child coverage."""

    if not records:
        return []

    names = list(dict.fromkeys(record["name"] for record in records))
    existing_names = child_coverage.get("skipped_checks")
    if not isinstance(existing_names, list):
        existing_names = []
    child_coverage["skipped_checks"] = list(
        dict.fromkeys([*existing_names, *names])
    )

    if child_coverage.get("coverage_complete") is True:
        child_contract_problems.append(
            "structured child coverage_complete=true conflicts with inline skipped checks"
        )
    child_coverage["coverage_complete"] = False

    required_records = [
        record for record in records if record["requirement"] == "required"
    ]
    if required_records:
        if child_coverage.get("required_checks_complete") is True:
            child_contract_problems.append(
                "structured child required completeness conflicts with required inline skip"
            )
        child_coverage["required_checks_complete"] = False
    else:
        child_coverage.setdefault("required_checks_complete", True)

    return [
        f"{record['requirement']} inline skip: {record['name']} ({record['reason']})"
        for record in records
    ]


def classify_skip_output(
    stdout: str,
    stderr: str,
    *,
    returncode: int | None = None,
) -> tuple[bool, int, bool]:
    """Return whole-check skip, nested skip count, and output ambiguity.

    A terminal structured result outranks a suite summary, and a valid suite
    summary outranks legacy per-case ``SKIP`` lines.  This prevents one skipped
    subtest from being mistaken for a check that never ran.
    """

    inline_records = inline_skip_records(stdout, stderr)
    inline_count = len({record["name"] for record in inline_records})
    payloads = [
        payload
        for stream in (stdout, stderr)
        for payload in top_level_json_objects(stream)
    ]
    terminal_statuses = [
        str(payload.get("status") or "").strip().upper()
        for payload in payloads
        if str(payload.get("status") or "").strip()
    ]
    recognized_statuses = {
        "PASS", "SKIP", "FAIL", "PARTIAL", "BLOCKED", "TIMEOUT", "UNVERIFIED",
    }
    terminal_statuses = [
        status for status in terminal_statuses if status in recognized_statuses
    ]
    nested_counts = [
        value
        for payload in payloads
        for value in (nonnegative_int(payload.get("skipped")),)
        if value is not None
    ]
    if terminal_statuses:
        distinct = set(terminal_statuses)
        if len(distinct) != 1:
            return False, max([*nested_counts, inline_count], default=0), True
        terminal = terminal_statuses[-1]
        if terminal == "SKIP":
            return True, max([*nested_counts, inline_count], default=0), False
        if terminal == "PASS":
            return False, max([*nested_counts, inline_count], default=0), False
        # A zero-exit command reporting a non-pass terminal state conflicts
        # with its process result. A matching nonzero exit is an ordinary
        # failed check and needs no additional ambiguity warning.
        return False, max([*nested_counts, inline_count], default=0), returncode in {None, 0}

    summaries: list[tuple[int, int, int, int]] = []
    for stream in (stdout, stderr):
        for line in stream.splitlines():
            match = SUITE_SUMMARY_PATTERN.fullmatch(line.strip())
            if match:
                summaries.append(tuple(int(value) for value in match.groups()))
    if summaries:
        invalid = any(
            total != passed + failed + skipped or failed != 0
            for total, passed, failed, skipped in summaries
        )
        return False, max([*(item[3] for item in summaries), inline_count]), invalid

    text = "\n".join((stdout, stderr))
    for match in re.finditer(
        r"OK\s*\([^)]*\bskipped\s*=\s*(\d+)|\b(\d+)\s+skipped\b",
        text,
        re.IGNORECASE,
    ):
        nested_counts.append(int(match.group(1) or match.group(2)))
    if nested_counts:
        return False, max([*nested_counts, inline_count]), False

    normalized_lines = [
        line.strip().lstrip("\ufeff").upper()
        for text in (stdout, stderr)
        for line in text.splitlines()
        if line.strip().lstrip("\ufeff")
    ]
    if any(
        "[HEALTHCHECK][SKIP]" in line
        or re.search(r"(?:^|\s)STATUS\s*[:=]\s*SKIP(?:\b|$)", line)
        for line in normalized_lines
    ):
        return True, inline_count, False
    bare_skip_count = sum(
        1 for line in normalized_lines if re.match(r"^SKIP(?:\b|:)", line)
    )
    bare_pass_present = any(
        re.match(r"^PASS(?:\b|:)", line) for line in normalized_lines
    )
    if bare_skip_count and bare_pass_present:
        return False, max(bare_skip_count, inline_count), False
    if bare_skip_count:
        return True, inline_count, False
    for first_line in (first_effective_line(stdout), first_effective_line(stderr)):
        if first_line and any(
            marker in first_line.upper() for marker in SKIP_OUTPUT_MARKERS
        ):
            return True, inline_count, False
    if inline_count:
        return False, inline_count, False
    return False, 0, False


def is_skip_output(stdout: str, stderr: str) -> bool:
    return classify_skip_output(stdout, stderr)[0]


def output_warnings(stdout: str, stderr: str) -> list[str]:
    warnings: list[str] = []
    for text in (stdout, stderr):
        for payload in top_level_json_objects(text):
            if str(payload.get("status") or "").upper() in {"WARN", "WARNING"}:
                warnings.append("structured result status is WARN")
            for key in ("warnings", "diagnostic_warnings"):
                raw_warnings = payload.get(key)
                if not isinstance(raw_warnings, list):
                    continue
                for item in raw_warnings:
                    if isinstance(item, dict):
                        message = str(item.get("message") or "").strip()
                        path = str(item.get("path") or "").strip()
                        rendered = f"{path}: {message}" if path and message else message or path
                    else:
                        rendered = str(item).strip()
                    if rendered:
                        warnings.append(rendered)
        for line in text.splitlines():
            stripped = line.strip()
            if (
                re.match(r"^\[?WARN(?:ING)?\]?(?:\b|:)", stripped, re.IGNORECASE)
                or re.search(r"\b(?:UserWarning|RuntimeWarning|DeprecationWarning):", stripped)
            ):
                warnings.append(stripped)
    return list(dict.fromkeys(warnings))


def nested_test_skip_count(stdout: str, stderr: str) -> int:
    return classify_skip_output(stdout, stderr)[1]


def structured_child_coverage(
    stdout: str,
    stderr: str,
) -> tuple[dict[str, Any], list[str]]:
    """Return validated coverage fields from a structured child result."""

    recognized_statuses = {
        "PASS", "SKIP", "FAIL", "PARTIAL", "BLOCKED", "TIMEOUT", "UNVERIFIED",
    }
    payloads = [
        payload
        for stream in (stdout, stderr)
        for payload in top_level_json_objects(stream)
        if str(payload.get("status") or "").strip().upper() in recognized_statuses
    ]
    if not payloads:
        return {}, []

    problems: list[str] = []
    result: dict[str, Any] = {}

    def one_value(field: str) -> Any:
        values = [payload[field] for payload in payloads if field in payload]
        if not values:
            return None
        canonical = {
            json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
            for value in values
        }
        if len(canonical) != 1:
            problems.append(f"conflicting structured child field: {field}")
            return None
        return values[-1]

    for field in ("coverage_complete", "required_checks_complete"):
        value = one_value(field)
        if value is None:
            continue
        if type(value) is not bool:
            problems.append(f"structured child {field} must be boolean")
        else:
            result[field] = value

    raw_skipped = one_value("skipped_checks")
    if raw_skipped is not None:
        if not isinstance(raw_skipped, list) or not all(
            isinstance(item, str) and item.strip() for item in raw_skipped
        ):
            problems.append("structured child skipped_checks must be a string array")
        elif len(set(raw_skipped)) != len(raw_skipped):
            problems.append("structured child skipped_checks must be unique")
        else:
            result["skipped_checks"] = list(raw_skipped)

    raw_coverage = one_value("coverage")
    if raw_coverage is not None:
        if not isinstance(raw_coverage, dict):
            problems.append("structured child coverage must be an object")
        else:
            result["child_coverage"] = dict(raw_coverage)
            complete = raw_coverage.get("complete")
            if complete is not None and type(complete) is not bool:
                problems.append("structured child coverage.complete must be boolean")
            elif type(complete) is bool:
                if (
                    "coverage_complete" in result
                    and result["coverage_complete"] is not complete
                ):
                    problems.append(
                        "structured child coverage.complete conflicts with coverage_complete"
                    )
                result.setdefault("coverage_complete", complete)
            required = raw_coverage.get("required")
            if required is not None and not isinstance(required, dict):
                problems.append("structured child coverage.required must be an object")
            elif isinstance(required, dict):
                required_complete = required.get("complete")
                if required_complete is not None and type(required_complete) is not bool:
                    problems.append(
                        "structured child coverage.required.complete must be boolean"
                    )
                elif type(required_complete) is bool:
                    if (
                        "required_checks_complete" in result
                        and result["required_checks_complete"] is not required_complete
                    ):
                        problems.append(
                            "structured child coverage.required.complete conflicts with required_checks_complete"
                        )
                    result.setdefault(
                        "required_checks_complete", required_complete
                    )

    if result.get("skipped_checks") and result.get("coverage_complete") is True:
        problems.append(
            "structured child skipped_checks conflict with coverage_complete=true"
        )
    if (
        result.get("required_checks_complete") is False
        and result.get("coverage_complete") is True
    ):
        problems.append(
            "structured child required_checks_complete=false conflicts with coverage_complete=true"
        )
    return result, problems





DEFAULT_CHECK_WORKERS = auto_worker_count(4)

DEFAULT_SELFTEST_WORKERS = auto_worker_count(8)

DISALLOWED_COMMAND_FRAGMENTS = FORBIDDEN_FRAGMENTS





POLICY_DECISION_ENGINE_SELFTEST = (

    "policy-decision-engine-selftest",

    [sys.executable, "scripts/run_policy_decision_engine_selftest.py"],

)

CODEX_TUI_KEYMAP_GUARD_SELFTEST = (

    "codex-tui-keymap-guard-selftest",

    [sys.executable, "scripts/run_codex_tui_keymap_guard_selftest.py"],

)

PATH_BOUNDARY_SELFTEST = CheckSpec(

    "path-boundary-selftest",

    [sys.executable, "scripts/run_path_boundary_coverage_adapter.py.source"],

)

VERIFICATION_GATE_SELFTEST = CheckSpec(

    "verification-gate-selftest",

    [sys.executable, "scripts/run_verification_gate_selftest.py"],

    parallel_safe=False,

    resource_class=("git_repo",),

)

WIZARD_SCOPE_LOCK_SELFTEST = CheckSpec(

    "wizard-scope-lock-selftest",

    [sys.executable, "scripts/run_wizard_scope_lock_selftest.py"],

    timeout_seconds=1200,

    parallel_safe=False,

    resource_class=("git_repo", "scope_repository_index"),

)

SCOPE_GUARD_RUNTIME_SYNC_CHECK = (

    "scope-guard-runtime-sync-check",

    [sys.executable, "scripts/sync_scope_guard_runtime.py", "--check"],

)

AUTONOMY_PRESSURE_SELFTEST = (
    "autonomy-pressure-selftest",
    [sys.executable, "scripts/run_autonomy_pressure_selftest.py.source"],
)

RUNTIME_PERF_SELFTEST = CheckSpec(
    "runtime-perf-selftest",
    [sys.executable, "scripts/runtime_perf_selftest.py"],
    resource_class=("git_repo", "scope_repository_index"),
)

PARALLELISM_SPEED_SELFTEST = CheckSpec(
    "parallelism-speed-selftest",
    [sys.executable, "scripts/parallelism_speed_selftest.py"],
    resource_class=("cpu",),
)

PARALLELISM_ACTIVATION_SELFTEST = CheckSpec(
    "parallelism-activation-selftest",
    [sys.executable, "scripts/parallelism_activation_selftest.py"],
    resource_class=("cpu",),
)

RUNTIME_COMPLEXITY_GUARD = (
    "runtime-complexity-guard",
    [sys.executable, "scripts/runtime_complexity_guard.py"],
)

CONSERVATIVE_GATE_METRICS_CHECK = CheckSpec(
    "conservative-gate-metrics-check",
    [
        sys.executable,
        "scripts/conservative_gate_metrics.py",
        "--starting-commit",
        "815eadd004171af41220b8a63c3f71cb6cd8f1e2",
        "--json-out",
        "reports/conservative-gate-removal/before-after.json",
        "--markdown-out",
        "reports/conservative-gate-removal/before-after.md",
        "--check",
    ],
)


CODEXMGR_SCHEMA_SELFTEST = (

    "codexmgr-schema-selftest",

    [sys.executable, "scripts/run_codexmgr_schema_selftest.py"],

)

CODEXMGR_QUEUE_SELFTEST = (

    "codexmgr-queue-selftest",

    [sys.executable, "scripts/run_codexmgr_queue_selftest.py"],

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
    required=False,
)
CODEXMGR_FRONTEND_BUILD_REQUIRE_SELFTEST = CheckSpec(
    "codexmgr-frontend-build-selftest",
    [sys.executable, "scripts/run_codexmgr_frontend_build_selftest.py", "--require"],
    parallel_safe=False,
)

WINDOWS_PLATFORM_BOUNDARY_SELFTEST = (

    "windows-platform-boundary-selftest",

    [sys.executable, "scripts/run_windows_platform_boundary_selftest.py"],

)

INSTALL_SCOPE_WINDOWS_SELFTEST = CheckSpec(

    "install-scope-windows-selftest",

    [sys.executable, "scripts/run_install_scope_windows_selftest.py"],

    platforms=("windows",),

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

    [sys.executable, "scripts/run_healthcheck_checkspec_selftest.py.source"],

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


CHECK_VERSION_SKILL_SELFTEST = CheckSpec(

    "check-version-skill-selftest",

    [sys.executable, "test/test_check_version_skill.py"],

)

SKILL_FUNCTION_CONTRACTS_SELFTEST = CheckSpec(

    "skill-function-contracts-selftest",

    [sys.executable, "test/test_skill_function_contracts.py.source"],

)

BUSINESS_MAP_FUNCTION_CONTRACT_SELFTEST = CheckSpec(

    "business-map-function-contract-selftest",

    [sys.executable, "scripts/run_business_map_function_contract_selftest.py.source"],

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

    [sys.executable, "scripts/run_internal_module_migration_hardening_selftest.py.source"],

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

    [
        sys.executable,
        "scripts/sync_skill_capabilities_source_adapter.py.source",
        "--check",
    ],

)

CAPABILITY_SCHEMA_SELFTEST = (
    "skill-capability-selftest",
    [sys.executable, "scripts/run_skill_capability_selftest.py.source"],
)

DISCOVERABILITY_CONTRACT_SELFTEST = (
    "discoverability-contract-selftest",
    [sys.executable, "scripts/run_discoverability_contract_selftest.py.source"],
)

SKILL_SLIMMING_SELFTEST = (
    "skill-slimming-selftest",
    [sys.executable, "scripts/run_skill_slimming_selftest.py.source"],
)
SKILL_PRESSURE_CONTRACT_SELFTEST = (
    "skill-pressure-contract-selftest",
    [sys.executable, "scripts/run_skill_pressure_contract_selftest.py"],
)
STRONG_MODEL_WIZARD_RESIDUAL_SELFTEST = (
    "strong-model-wizard-residual-selftest",
    [sys.executable, "scripts/run_strong_model_wizard_residual_selftest.py.source"],
)

GIT_POLICY_SCOPE_SELFTEST = (
    "git-policy-scope-selftest",
    [sys.executable, "scripts/run_git_policy_scope_selftest.py"],
)
INTERNAL_MODULE_ROUTE_SCOPE_SELFTEST = (
    "internal-module-route-scope-selftest",
    [sys.executable, "scripts/run_internal_module_route_scope_selftest.py"],
)
CAPABILITY_REGISTRY_CHECK = (

    "capability-registry-check",

    [
        sys.executable,
        "scripts/build_skill_capability_registry_source_adapter.py.source",
        "--check",
    ],

)

EXTERNAL_PROJECT_REGISTRY_SELFTEST = CheckSpec(
    "external-project-registry-selftest",
    [sys.executable, "external-projects/validate_registry.py", "--selftest"],
    # This aggregate includes the complete, serialized Provider transaction suite.
    # Give it its own budget; ordinary checks retain their existing defaults.
    timeout_seconds=3000,
    parallel_safe=False,
    resource_class=("filesystem_global", "process_registry"),
)

EXTERNAL_PROJECT_REGISTRY_CHECK = (
    "external-project-registry-check",
    [sys.executable, "external-projects/validate_registry.py"],
)

SOURCE_PAIR_CONSISTENCY_CHECK = (
    "source-pair-consistency-check",
    [sys.executable, "scripts/source_pair_consistency.py"],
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
    [sys.executable, "scripts/run_internal_module_routing_selftest.py.source"],
)
PROJECT_INIT_ROUTING_SELFTEST = (
    "project-init-routing-selftest",
    [sys.executable, "scripts/run_project_init_routing_selftest.py"],
)
TASK_INIT_SELFTEST = (
    "task-init-selftest",
    [
        sys.executable,
        "wuyong-task-wizard/internal-modules/wuyong-task-init/selftests/test_task_init.py.source",
    ],
)
DIAGRAM_DESIGNER_SELFTEST = CheckSpec(
    "diagram-designer-selftest",
    PlatformCommand(
        windows=(
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/self-test.ps1",
        ),
        linux=(
            "bash",
            "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/self-test.sh",
        ),
        macos=(
            "bash",
            "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/self-test.sh",
        ),
    ),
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
    [sys.executable, "scripts/run_skill_map_consistency_selftest.py.source"],
)
ARCHITECTURE_PROJECTION_SELFTEST = (
    "architecture-projection-selftest",
    [sys.executable, "scripts/run_architecture_projection_selftest.py"],
)
ARCHITECTURE_PROJECTION_CHECK = (
    "architecture-projection-check",
    [sys.executable, "scripts/build_architecture_projections.py", "--check"],
)
CONTEXT_GOVERNANCE_SELFTEST = (
    "context-governance-selftest",
    [sys.executable, "scripts/run_context_governance_selftest.py"],
)
BUSINESS_KNOWLEDGE_SELFTEST = CheckSpec(
    "business-knowledge-selftest",
    [
        sys.executable,
        "wuyong-business-knowledge/scripts/business_knowledge_selftest.py",
    ],
    resource_class=("cpu",),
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
    [sys.executable, "scripts/run_workflow_runtime_selftest.py.source"],
)
PROTECTED_PLAN_PROJECTION = {
    "schema_version": "wuyong-protected-healthcheck-plan-projection/v3",
    "required_checks": (
        {
            "name": "decision-graph-selftest",
            "command": ("<python>", "scripts/run_decision_graph_selftest.py"),
            "timeout_seconds": 600,
            "parallel_safe": True,
            "writes_repo": False,
            "uses_global_codex_home": False,
            "resource_class": ("cpu",),
            "required": True,
            "platforms": ("windows", "linux", "macos"),
            "warning_policy": "diagnostic",
            "quick_after": "runtime-foundation-selftest",
            "full_after": "workflow-runtime-selftest",
        },
    ),
    "plans": (
        {
            "key": "quick",
            "mode": "quick",
            "source_count": 33,
            "protected_base_count": 32,
            "protected_base_digest": "sha256:4e2d6d014ad4e6b2edda14cf4e2f83930b4dec167be97284e8629bbab8f53b5b",
            "source_plan_digest": "sha256:6b2b29d727d26f9b331d4ebf9ff0235689c7a4a1c97acd7234e8547f8f059674",
        },
        {
            "key": "full-c0-i0-fnone", "mode": "full", "source_count": 114,
            "protected_base_count": 113,
            "protected_base_digest": "sha256:1a6ce2ebf2a0f034bb9313e517e8d7d0c2e067810ad42911667ce2c0b0cf1d0c",
            "source_plan_digest": "sha256:319d4419fe3a4dd6174db1529c7d8360573b39e2f5c12ad73ef7ddfa203fbdfb",
        },
        {
            "key": "full-c0-i0-frun", "mode": "full", "source_count": 115,
            "protected_base_count": 114, "include_frontend_build": True,
            "protected_base_digest": "sha256:c832541357e29bcf321e71eca4eb19287c3914c8c8857db1b6fb91c75c908e42",
            "source_plan_digest": "sha256:b687fb1b62cc953ea044ff9d8c5d3690a05813fd35f48042738975cb8f4eefe1",
        },
        {
            "key": "full-c0-i0-frequire", "mode": "full", "source_count": 115,
            "protected_base_count": 114, "require_frontend_build": True,
            "protected_base_digest": "sha256:06f2e2fa8848b117fa8c51797fa516df2702cc79d301c33309ad12df2ac2c400",
            "source_plan_digest": "sha256:91e023b62370f3e88a7b9e6432c1ad974e247043c82a8bae0fa3e1bfd46a47a2",
        },
        {
            "key": "full-c0-i1-fnone", "mode": "full", "source_count": 116,
            "protected_base_count": 114, "include_current_install": True,
            "protected_base_digest": "sha256:9bac37cb830211754300b061b7ce223ea58e01a8e48918c27e8a55eebed06ab5",
            "source_plan_digest": "sha256:eeaab1636850e159f71a2274f951e0383eca92247db6a8435cceda89e0eee7d1",
        },
        {
            "key": "full-c0-i1-frun", "mode": "full", "source_count": 117,
            "protected_base_count": 115, "include_current_install": True,
            "include_frontend_build": True,
            "protected_base_digest": "sha256:8c7a22b1ce3250579a639891c969180ee17abfc59c1138bac821de36af4bf5f9",
            "source_plan_digest": "sha256:474b720f956b9f669b18f5cf430216b248ee5ea757057fa5a0e6109eff444367",
        },
        {
            "key": "full-c0-i1-frequire", "mode": "full", "source_count": 117,
            "protected_base_count": 115, "include_current_install": True,
            "require_frontend_build": True,
            "protected_base_digest": "sha256:e64ae592cecdfcfe5ee71c1411455c640415a910ca196ee0e399481aa18d1bc1",
            "source_plan_digest": "sha256:714136edb8b3f00ecf7c1b0d1e5509e16b5109044fd1e8103c008e1e7849f742",
        },
        {
            "key": "full-c1-i0-fnone", "mode": "full", "source_count": 115,
            "protected_base_count": 114, "include_composite_audit": True,
            "protected_base_digest": "sha256:ee4b3c308ef599e36ecd7567956429fd8d247bae938d1bface30294d1abfd37a",
            "source_plan_digest": "sha256:f1c7ac301c5fb3195bcf7d0bcc207d735383df89d2508f2851cd46ed17755d29",
        },
        {
            "key": "full-c1-i0-frun", "mode": "full", "source_count": 116,
            "protected_base_count": 115, "include_composite_audit": True,
            "include_frontend_build": True,
            "protected_base_digest": "sha256:40446f2f6c7039e4436f5444e1f5cbb0614c3c319985084644109c1c7c58d4d2",
            "source_plan_digest": "sha256:4fa93d66af4fb5bfad1efe31090e3acf1f6bc88364696b1528cccce802442f30",
        },
        {
            "key": "full-c1-i0-frequire", "mode": "full", "source_count": 116,
            "protected_base_count": 115, "include_composite_audit": True,
            "require_frontend_build": True,
            "protected_base_digest": "sha256:a0376c19fb717262d7dc1a47e77c5b928904cd991bf5e399f6d689329760bac9",
            "source_plan_digest": "sha256:7b5eb95abd73a23a6d5b5c87dcc4a9c8afc637318447672accf5021718b580d2",
        },
        {
            "key": "full-c1-i1-fnone", "mode": "full", "source_count": 117,
            "protected_base_count": 115, "include_composite_audit": True,
            "include_current_install": True,
            "protected_base_digest": "sha256:7d2441d310b894d5a61e0a8a72780552e86c1ce148726a137a6638b5e5d01d2a",
            "source_plan_digest": "sha256:4610256cfaf1dddb874ad61f49e7943a808f59407bcd5d867ee7027bab76d78c",
        },
        {
            "key": "full-c1-i1-frun", "mode": "full", "source_count": 118,
            "protected_base_count": 116, "include_composite_audit": True,
            "include_current_install": True, "include_frontend_build": True,
            "protected_base_digest": "sha256:500c0eaa38c46fea7cbb43f261ccab7e74f8ec4a2cd0cffcd5072e6831e849f7",
            "source_plan_digest": "sha256:06eb20614d99f972db9c37b228c3998dd640a61c1154caebe8554be1e0413bef",
        },
        {
            "key": "full-c1-i1-frequire", "mode": "full", "source_count": 118,
            "protected_base_count": 116, "include_composite_audit": True,
            "include_current_install": True, "require_frontend_build": True,
            "protected_base_digest": "sha256:1e797cc05a6245d5e155441c93277bea19a409357165ffd425f3a008daae6790",
            "source_plan_digest": "sha256:4bd1fa50998d0f0f1e19fd2cabd5ed57ffa093e3a683f7b915349c3646f0adf6",
        },
        {
            "key": "current-install", "mode": "current-install", "source_count": 2,
            "protected_base_count": 1,
            "protected_base_digest": "sha256:ecabea54f8d7fc45a6e4213cde0d058882bba7da3fc93515d86376c77be1fbf1",
            "source_plan_digest": "sha256:e789f14016718cfd5785522c98c5be125653736a68daa94ad9af153e03c63081",
        },
    ),
}
_DECISION_GRAPH_CONTRACT = PROTECTED_PLAN_PROJECTION["required_checks"][0]
DECISION_GRAPH_SELFTEST = CheckSpec(
    _DECISION_GRAPH_CONTRACT["name"],
    [sys.executable, *_DECISION_GRAPH_CONTRACT["command"][1:]],
    timeout_seconds=_DECISION_GRAPH_CONTRACT["timeout_seconds"],
    parallel_safe=_DECISION_GRAPH_CONTRACT["parallel_safe"],
    writes_repo=_DECISION_GRAPH_CONTRACT["writes_repo"],
    uses_global_codex_home=_DECISION_GRAPH_CONTRACT["uses_global_codex_home"],
    resource_class=_DECISION_GRAPH_CONTRACT["resource_class"],
    required=_DECISION_GRAPH_CONTRACT["required"],
    platforms=_DECISION_GRAPH_CONTRACT["platforms"],
    warning_policy=_DECISION_GRAPH_CONTRACT["warning_policy"],
)
RUNTIME_EXECUTION_SELFTEST = CheckSpec(
    "runtime-execution-selftest",
    [sys.executable, "scripts/run_runtime_execution_selftest.py.source"],
    parallel_safe=False,

    resource_class=("process_registry", "filesystem_global"),
)
VALIDATE_SKILLS_CHECK = CheckSpec(

    "validate-skills",

    [sys.executable, "scripts/validate_skills_shell_adapter.py.source", "--json"],

    warning_policy="diagnostic",

)

DOCS_LIST_SMOKE = (

    "docs-list-smoke",

    [sys.executable, "scripts/docs_list.py", "--match", "skill", "--json"],

)

SAFE_COMMIT_SELFTEST = (

    "safe-commit-selftest",

    [sys.executable, "scripts/run_safe_commit_selftest.py"],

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


_PYTHON_FLAGS_WITHOUT_VALUE = {"-B", "-E", "-I", "-O", "-OO"}


def _python_script_index(command: list[str]) -> int | None:

    index = 1

    executable = Path(str(command[0])).name.lower()

    if executable in {"py", "py.exe"} and index < len(command):

        launcher_option = str(command[index])

        if launcher_option == "-3" or launcher_option.startswith("-3."):

            index += 1

    while index < len(command):

        argument = str(command[index])

        if argument in {"-c", "-m"}:

            return None

        if argument == "--":

            index += 1

            break

        if argument in _PYTHON_FLAGS_WITHOUT_VALUE:

            index += 1

            continue

        if argument == "-X":

            if index + 1 >= len(command):

                return None

            index += 2

            continue

        if argument.startswith("-X") and len(argument) > 2:

            index += 1

            continue

        if argument.startswith("-"):

            return None

        break

    return index if index < len(command) else None





def command_with_tracked_python_runner(command: list[str] | str) -> list[str] | str:

    if isinstance(command, str) or len(command) < 2:

        return command

    if not _is_python_executable(command[0]):

        return command

    script_index = _python_script_index(command)

    if script_index is None:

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

    whole_skip, nested_skipped, skip_output_ambiguous = classify_skip_output(
        execution.stdout,
        execution.stderr,
        returncode=execution.returncode,
    )
    child_coverage, child_contract_problems = structured_child_coverage(
        execution.stdout,
        execution.stderr,
    )
    inline_warnings = merge_inline_skip_coverage(
        child_coverage,
        child_contract_problems,
        inline_skip_records(execution.stdout, execution.stderr),
    )
    if (
        child_coverage.get("required_checks_complete") is False
        and execution.returncode == 0
    ):
        child_contract_problems.append(
            "structured child reports incomplete required checks"
        )
    if execution.timed_out:

        status = "TIMEOUT"

    elif execution.os_error:

        status = "FAIL"

    elif execution.returncode == 0:

        status = (
            "UNVERIFIED"
            if skip_output_ambiguous or child_contract_problems
            else "SKIP"
            if whole_skip
            else "PASS"
        )

    else:

        status = "FAIL"

    result = execution.to_result(name=name, status=status).to_dict()
    detected_warnings = list(dict.fromkeys(
        [
            *output_warnings(execution.stdout, execution.stderr),
            *inline_warnings,
        ]
    ))
    result["warning_count"] = len(detected_warnings)
    result["warnings_truncated"] = len(detected_warnings) > 20
    result["diagnostic_warnings"] = detected_warnings[:20]
    if result["warnings_truncated"]:
        result["diagnostic_warnings"].append(
            f"warning details truncated: showing 20 of {len(detected_warnings)}"
        )
    result["nested_skipped_test_count"] = nested_skipped
    result["coverage_complete"] = bool(
        not execution.timed_out
        and not execution.os_error
        and status != "SKIP"
        and nested_skipped == 0
    )
    if child_coverage.get("coverage_complete") is False:
        result["coverage_complete"] = False
    if child_coverage.get("skipped_checks"):
        result["coverage_complete"] = False
    for field in (
        "required_checks_complete",
        "skipped_checks",
        "child_coverage",
    ):
        if field in child_coverage:
            result[field] = child_coverage[field]
    if nested_skipped:
        if child_coverage.get("required_checks_complete") is True:
            result["diagnostic_warnings"].append(
                f"{nested_skipped} nested optional test(s) skipped; required checks remain complete"
            )
        else:
            result["diagnostic_warnings"].append(
                f"{nested_skipped} nested test(s) skipped without structured optionality"
            )
    elif (
        child_coverage.get("coverage_complete") is False
        and child_coverage.get("required_checks_complete") is True
    ):
        result["diagnostic_warnings"].append(
            "child reports incomplete optional coverage; required checks remain complete"
        )
    if skip_output_ambiguous:
        result["diagnostic_warnings"].append(
            "conflicting or invalid terminal test summary; result is unverified"
        )
    result["diagnostic_warnings"].extend(child_contract_problems)
    return result





def blocked_check(name: str, command: str, reason: str) -> dict[str, Any]:
    result = ResultRecord.blocked(name, command, reason).to_dict(include_timeout=False)
    result["coverage_complete"] = False
    result["diagnostic_warnings"] = [reason]
    return result





def failed_check_from_exception(name: str, command: list[str] | str, exc: BaseException) -> dict[str, Any]:
    result = ResultRecord.failed_exception(
        name,
        command_to_string(command),
        exc,
    ).to_dict(include_timeout=False)
    result["coverage_complete"] = False
    result["diagnostic_warnings"] = [
        f"check runner failed before coverage could be established: {type(exc).__name__}: {exc}"
    ]
    return result





def normalize_check_spec(check: CheckLike) -> CheckSpec:

    if isinstance(check, CheckSpec):

        spec = check

    else:

        name, command = check

        spec = CheckSpec(name=str(name), command=command)

    if isinstance(spec.command, PlatformCommand):
        for target_platform in ("windows", "linux", "macos"):
            platform_command = spec.command.resolve(target_platform)
            if not platform_command or any(
                not isinstance(item, str) or not item for item in platform_command
            ):
                raise ValueError(
                    f"check {spec.name} has invalid {target_platform} platform command"
                )

    unknown_resources = sorted(set(spec.resource_class) - CHECK_RESOURCE_CLASSES)

    if unknown_resources:

        raise ValueError(
            f"check {spec.name} declares unknown resource classes: {', '.join(unknown_resources)}"
        )

    unknown_platforms = sorted(
        set(spec.platforms) - {"windows", "linux", "macos"}
    )
    if not spec.platforms or unknown_platforms:
        raise ValueError(
            f"check {spec.name} declares invalid platforms: "
            + ", ".join(unknown_platforms or ["<empty>"])
        )

    if spec.warning_policy not in {"diagnostic", "coverage_partial"}:
        raise ValueError(
            f"check {spec.name} declares invalid warning_policy: {spec.warning_policy}"
        )

    return spec


def derive_platform_checks(
    checks: Iterable[CheckLike],
    target_platform: str,
) -> list[CheckLike]:
    if target_platform not in {"windows", "linux", "macos"}:
        raise ValueError(f"unsupported check platform: {target_platform}")
    return [
        check
        for check in checks
        if target_platform in normalize_check_spec(check).platforms
    ]


def resolve_check_command(spec: CheckSpec, target_platform: str) -> list[str] | str:
    if isinstance(spec.command, PlatformCommand):
        return spec.command.resolve(target_platform)
    return spec.command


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

    resource_locks = {
        resource: threading.Lock()
        for spec in specs
        for resource in spec.resource_class
        if resource != "cpu"
    }

    total = len(specs)

    worker_count = effective_worker_count(workers, default=DEFAULT_CHECK_WORKERS, job_count=total)

    _emit_progress(progress_stream, f"running {total} checks with check_workers={worker_count} timeout_seconds={timeout_seconds}")



    def run_one(index: int, spec: CheckSpec) -> dict[str, Any]:

        effective_timeout = spec.timeout_seconds if spec.timeout_seconds is not None else timeout_seconds

        target_platform = platform_dir_name()

        if target_platform is None:
            return blocked_check(
                spec.name,
                "resolve platform command",
                f"unsupported platform: {sys.platform}",
            )

        resolved_command = resolve_check_command(spec, target_platform)

        started = time.monotonic()

        _emit_progress(progress_stream, f"{index + 1}/{total} start {spec.name}")

        held_locks = [resource_locks[name] for name in sorted(set(spec.resource_class) - {"cpu"})]

        acquired_locks: list[threading.Lock] = []

        try:

            for lock in held_locks:
                lock.acquire()
                acquired_locks.append(lock)

            result = run_subprocess(spec.name, resolved_command, timeout_seconds=effective_timeout)

        except BaseException as exc:  # noqa: BLE001 - healthcheck should report all failures.

            result = failed_check_from_exception(spec.name, resolved_command, exc)

        finally:

            for lock in reversed(acquired_locks):
                lock.release()

        elapsed = time.monotonic() - started

        result["required"] = spec.required

        result["platforms"] = list(spec.platforms)

        result["warning_policy"] = spec.warning_policy

        if (
            spec.warning_policy == "coverage_partial"
            and result.get("diagnostic_warnings")
        ):
            result["coverage_complete"] = False
            result["coverage_status"] = "partial"

        if (
            result.get("nested_skipped_test_count")
            and spec.required
            and result.get("required_checks_complete") is not True
        ):
            result["status"] = "UNVERIFIED"
            result["coverage_complete"] = False

        _emit_progress(

            progress_stream,

            f"{index + 1}/{total} done {spec.name}: {result.get('status')} rc={result.get('returncode')} elapsed={elapsed:.2f}s",

        )

        if result.get("status") != "PASS":
            for field in ("stdout_tail", "stderr_tail"):
                value = result.get(field)
                if value:
                    _emit_progress(progress_stream, f"{spec.name} {field}={json.dumps(tail(str(value)), ensure_ascii=True)}")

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

                "coverage_complete": False,

                "diagnostic_warnings": [f"{tool} was not found on PATH"],

                "stdout_tail": "",

                "stderr_tail": f"{tool} was not found on PATH",

            }

        install = run_subprocess("temp-install", install_command, env=env, timeout_seconds=timeout_seconds)

        install_evidence = {
            key: install[key]
            for key in (
                "coverage_complete",
                "diagnostic_warnings",
                "warning_count",
                "warnings_truncated",
                "nested_skipped_test_count",
            )
            if key in install
        }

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

                **install_evidence,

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

            **install_evidence,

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

    exclude_skill_names: set[str] | None = None,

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

    child_warnings: list[str] = []

    child_coverage_gaps: list[str] = []

    child_required_coverage_gaps: list[str] = []



    if platform_dir is None:

        return {

            "name": "all-skill-selftests",

            "command": f"{tool} platform self-test for each wuyong-* skill",

            "status": "FAIL",

            "returncode": 127,

            "coverage_complete": False,

            "diagnostic_warnings": [f"unsupported platform: {sys.platform}"],

            "stdout_tail": "",

            "stderr_tail": f"unsupported platform: {sys.platform}",

        }



    if platform_selftest_command(Path(script_name)) is None:

        return {

            "name": "all-skill-selftests",

            "command": f"{tool} {script_name} for each wuyong-* skill",

            "status": "FAIL",

            "returncode": 127,

            "coverage_complete": False,

            "diagnostic_warnings": [f"{tool} was not found on PATH"],

            "stdout_tail": "",

            "stderr_tail": f"{tool} was not found on PATH",

        }



    jobs: list[tuple[str, list[str]]] = []

    excluded = set(exclude_skill_names or set())

    for skill_dir in sorted(path for path in ROOT.glob("wuyong-*") if (path / "SKILL.md").exists()):

        if skill_dir.name in excluded:

            continue

        script = platform_selftest_script(skill_dir)

        if script is None:

            failed += 1

            child_coverage_gaps.append(skill_dir.name)

            errors.append(f"{skill_dir.name}: unsupported platform {sys.platform}")

            continue

        if not script.exists():

            missing += 1

            errors.append(f"{skill_dir.name}: missing {script.relative_to(skill_dir).as_posix()}")

            continue

        command = platform_selftest_command(script)

        if command is None:

            failed += 1

            child_coverage_gaps.append(skill_dir.name)

            errors.append(f"{skill_dir.name}: {tool} was not found on PATH")

            continue

        jobs.append((skill_dir.name, command))



    worker_count = effective_worker_count(selftest_workers, default=DEFAULT_SELFTEST_WORKERS, job_count=len(jobs))

    outputs.append(f"selftest_workers={worker_count}")

    outputs.append(f"selftest_jobs={len(jobs)}")

    outputs.append(f"selftest_excluded={','.join(sorted(excluded))}")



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

        for warning in result.get("diagnostic_warnings", []):

            child_warnings.append(f"{skill_name}: {warning}")

        if result.get("coverage_complete") is False:

            child_coverage_gaps.append(skill_name)

            if result.get("required_checks_complete") is not True:

                child_required_coverage_gaps.append(skill_name)

        if result["status"] == "TIMEOUT":

            timed_out += 1

        elif result["status"] == "SKIP" and int(result.get("returncode") or 0) == 0:

            skipped += 1

            child_required_coverage_gaps.append(skill_name)

        elif (nonnegative_int(result.get("nested_skipped_test_count")) or 0) > 0:

            skipped += 1

            if result.get("required_checks_complete") is not True:

                child_required_coverage_gaps.append(skill_name)

        elif result["status"] != "PASS":

            failed += 1

            errors.append(f"{skill_name}: returncode={result['returncode']}")

            if stderr:

                errors.append(stderr)



    status = "PASS"

    if timed_out and not failed and not missing:

        status = "TIMEOUT"

    elif failed or missing:

        status = "FAIL"

    elif child_required_coverage_gaps:

        status = "UNVERIFIED"

    outputs.append(f"selftest_skipped={skipped}")

    return {

        "name": "all-skill-selftests",

        "command": (

            f"{tool} {script_name} for each wuyong-* skill (workers={worker_count})"

            if is_windows()

            else f"{tool} {script_name} for each wuyong-* skill (workers={worker_count})"

        ),

        "status": status,

        "returncode": 124 if status == "TIMEOUT" else (1 if status in {"FAIL", "UNVERIFIED"} else 0),

        "coverage_complete": not (
            skipped or timed_out or missing or child_coverage_gaps
        ),

        "required_checks_complete": not (
            failed or missing or timed_out or child_required_coverage_gaps
        ),

        "skipped_checks": [
            skill_name
            for skill_name, result in results
            if result.get("status") == "SKIP"
            or (nonnegative_int(result.get("nested_skipped_test_count")) or 0) > 0
        ],

        "nested_skipped_test_count": sum(
            nonnegative_int(result.get("nested_skipped_test_count")) or 0
            for _, result in results
        ),

        "diagnostic_warnings": list(dict.fromkeys(child_warnings)),

        "stdout_tail": tail("\n".join(outputs)),

        "stderr_tail": tail("\n".join(errors)),

        "timeout_seconds": timeout_seconds,

    }





CORE_REGISTRY_CHECKS: tuple[CheckLike, ...] = (
    PYTHON_ENCODING_INTEGRITY_SELFTEST,
    ("version-verify", [sys.executable, "scripts/wuyong_skill_versions.py", "verify"]),
    ("wuyong-skill-versions-selftest", [sys.executable, "scripts/run_wuyong_skill_versions_selftest.py"]),
    EXTERNAL_PROJECT_REGISTRY_SELFTEST,
    EXTERNAL_PROJECT_REGISTRY_CHECK,
    SOURCE_PAIR_CONSISTENCY_CHECK,
    DISCOVERABLE_SKILL_SOURCE_SELFTEST,
    WRITER_SYSTEM_MIGRATION_SELFTEST,
    SKILL_MAP_CONSISTENCY_SELFTEST,
    ARCHITECTURE_PROJECTION_SELFTEST,
    ARCHITECTURE_PROJECTION_CHECK,
)

CORE_SKILL_CHECKS: tuple[CheckLike, ...] = (
    ("aiskill-core-selftest", [sys.executable, "scripts/run_aiskill_core_selftest.py"]),
    VALIDATE_SKILLS_CHECK,
    ("validate-skills-selftest", [sys.executable, "scripts/run_validate_skills_selftest.py"]),
    DOCS_LIST_SMOKE,
    ("docs-list-selftest", [sys.executable, "scripts/run_docs_list_selftest.py"]),
    ("source-pair-consistency-selftest", [sys.executable, "scripts/run_source_pair_consistency_selftest.py"]),
    SAFE_COMMIT_SELFTEST,
    CODEX_SKILL_BUDGET_AUDIT,
    CONTEXT_GOVERNANCE_SELFTEST,
    ("gpt56-skill-consolidation-selftest", [sys.executable, "scripts/run_gpt56_skill_consolidation_selftest.py"]),
    (
        "skill-maintenance-selftest",
        [sys.executable, "wuyong-task-wizard/internal-modules/wuyong-skill-maintenance/scripts/selftest.py"],
    ),
)

CORE_RULE_SELFTESTS: tuple[CheckLike, ...] = (
    POLICY_DECISION_ENGINE_SELFTEST,
    CODEX_TUI_KEYMAP_GUARD_SELFTEST,
    PATH_BOUNDARY_SELFTEST,
    VERIFICATION_GATE_SELFTEST,
    WIZARD_SCOPE_LOCK_SELFTEST,
    SCOPE_GUARD_RUNTIME_SYNC_CHECK,
    AUTONOMY_PRESSURE_SELFTEST,
    CONSERVATIVE_GATE_METRICS_CHECK,
    (
        "artifact-provenance-selftest",
        [sys.executable, "wuyong-task-wizard/internal-modules/wuyong-artifact-provenance/scripts/selftest.py"],
    ),
    (
        "policy-enforcer-selftest",
        [sys.executable, "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/scripts/policy_selftest.py"],
    ),
    HUMAN_OWNERSHIP_GATE_SELFTEST,
    SECURITY_REVIEW_TRIGGER_SELFTEST,
    TEST_ORACLE_CONTRACT_SELFTEST,
    RUNTIME_OBSERVATION_CONTRACT_SELFTEST,
    CHECK_VERSION_SKILL_SELFTEST,
    SKILL_FUNCTION_CONTRACTS_SELFTEST,
    BUSINESS_MAP_FUNCTION_CONTRACT_SELFTEST,
    AISKILL_EFFECTIVENESS_METRICS_SELFTEST,
    INTERNAL_MODULE_MIGRATION_HARDENING_SELFTEST,
    ("route-engine-selftest", [sys.executable, "scripts/run_route_engine_selftest.py.source"]),
    ("healthcheck-plan-selftest", [sys.executable, "scripts/run_healthcheck_plan_selftest.py"]),
    HEALTHCHECK_TIMEOUT_SELFTEST,
    HEALTHCHECK_PARALLEL_SELFTEST,
    HEALTHCHECK_CHECKSPEC_SELFTEST,
    HEALTHCHECK_CHECKLIST_SELFTEST,
)

CAPABILITY_VALIDATOR_SOURCE_ADAPTER = (
    "scripts/validate_skill_capabilities_source_adapter.py.source"
)

CAPABILITY_CHECKS: tuple[CheckLike, ...] = (
    ("capability-validate", [sys.executable, CAPABILITY_VALIDATOR_SOURCE_ADAPTER]),
    CAPABILITY_SYNC_CHECK,
    (
        "capability-schema-validate",
        [sys.executable, CAPABILITY_VALIDATOR_SOURCE_ADAPTER, "--schema"],
    ),
    (
        "capability-sync-validate",
        [sys.executable, CAPABILITY_VALIDATOR_SOURCE_ADAPTER, "--sync"],
    ),
    CAPABILITY_SCHEMA_SELFTEST,
    DISCOVERABILITY_CONTRACT_SELFTEST,
    SKILL_SLIMMING_SELFTEST,
    SKILL_PRESSURE_CONTRACT_SELFTEST,
    STRONG_MODEL_WIZARD_RESIDUAL_SELFTEST,
    GIT_POLICY_SCOPE_SELFTEST,
    CAPABILITY_REGISTRY_CHECK,
    ("trigger-eval-selftest", [sys.executable, "scripts/run_trigger_eval_selftest.py.source"]),
    ("routing-consistency-selftest", [sys.executable, "scripts/run_routing_consistency_selftest.py.source"]),
)

INTERNAL_MODULE_CHECKS: tuple[CheckLike, ...] = (
    INTERNAL_MODULE_VALIDATE_CHECK,
    INTERNAL_MODULE_REGISTRY_CHECK,
    INTERNAL_MODULE_ROUTING_SELFTEST,
    PROJECT_INIT_ROUTING_SELFTEST,
    TASK_INIT_SELFTEST,
    INTERNAL_MODULE_ROUTE_SCOPE_SELFTEST,
    DIAGRAM_DESIGNER_SELFTEST,
)

RUNTIME_CHECKS: tuple[CheckLike, ...] = (
    RUNTIME_FOUNDATION_SELFTEST,
    PARALLELISM_SPEED_SELFTEST,
    PARALLELISM_ACTIVATION_SELFTEST,
    RUNTIME_PERF_SELFTEST,
    RUNTIME_COMPLEXITY_GUARD,
    WORKFLOW_RUNTIME_SELFTEST,
    DECISION_GRAPH_SELFTEST,
    RUNTIME_EXECUTION_SELFTEST,
    ("task-wizard-selftest", [sys.executable, "scripts/run_task_wizard_selftest.py"]),
    ("task-wizard-root-init-selftest", [sys.executable, "scripts/run_task_wizard_root_init_selftest.py"]),
    ("activation-parser-selftest", [sys.executable, "scripts/run_activation_parser_selftest.py"]),
    ("task-context-selftest", [sys.executable, "scripts/run_task_context_selftest.py.source"]),
    ("task-resume-selftest", [sys.executable, "wuyong-task-resume/scripts/resume_task_selftest.py"]),
)

CODE_MAP_CHECKS: tuple[CheckLike, ...] = (
    CODE_MAP_SELFTEST,
    CODE_MAP_PROJECT_SCAN_PLAN_SELFTEST,
    CODE_MAP_PROJECT_SCAN_RESULT_SELFTEST,
    CODE_MAP_STATIC_GRAPH_BUILDER_SELFTEST,
    CODE_MAP_REVIEW_UPDATE_DIFF_SELFTEST,
    CODE_MAP_FULL_FLOW_SELFTEST,
    BUSINESS_KNOWLEDGE_SELFTEST,
    (
        "business-map-consolidated-intake-selftest",
        [sys.executable, "wuyong-business-map/scripts/consolidated_intake_selftest.py"],
    ),
)

CODEXMGR_CHECKS: tuple[CheckLike, ...] = (
    CODEXMGR_SCHEMA_SELFTEST,
    CODEXMGR_QUEUE_SELFTEST,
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
    ("context-observation-compressor-selftest", [sys.executable, "scripts/run_context_observation_compressor_selftest.py"]),
    ("observation-parser-taxonomy-selftest", [sys.executable, "scripts/run_observation_parser_taxonomy_selftest.py"]),
    ("context-observation-intake-selftest", [sys.executable, "scripts/run_context_observation_intake_selftest.py"]),
    ("context-observation-gain-selftest", [sys.executable, "scripts/run_context_observation_gain_selftest.py"]),
    TOKEN_ECONOMY_GATE_SELFTEST,
    ("observation-rewrite-plan-selftest", [sys.executable, "scripts/run_observation_rewrite_plan_selftest.py"]),
    ("wuyong-observe-selftest", [sys.executable, "scripts/run_wuyong_observe_selftest.py"]),
)

FULL_ONLY_CHECKS: tuple[CheckLike, ...] = (
    ("subprocess-output-decoding", [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'utf8:\\xe4\\xb8\\xad\\xe6\\x96\\x87\\ninvalid:\\xff\\n')"]),
    ("cluster-audit", [sys.executable, "scripts/audit_skill_cluster.py"]),
    WINDOWS_PLATFORM_BOUNDARY_SELFTEST,
    INSTALL_SCOPE_WINDOWS_SELFTEST,
    ("install-scope-selftest", [sys.executable, "scripts/run_install_scope_selftest.py"]),
    CODEXMGR_PACKAGE_WHEEL_SELFTEST,
)

INSTALL_CHECKS: tuple[CheckLike, ...] = (
    CURRENT_INSTALL_DUPLICATE_SELFTEST,
    MIGRATE_VISIBLE_SKILLS_SELFTEST,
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
        *CAPABILITY_CHECKS,
    ]

    if include_current_install:

        checks.extend(current_install_check_specs())

    if include_composite_audit:

        checks.append(

            CheckSpec(

                "audit-with-all-selftests",

                [

                    sys.executable,

                    "scripts/audit_skill_cluster.py",

                    "--include-task-wizard-selftest",

                    "--include-task-context-selftest",

                    "--include-capability-metadata",

                    "--include-trigger-eval",

                    "--include-routing-consistency",

                    "--include-consolidation",

                ],

                parallel_safe=False,

            )

        )

    if require_frontend_build:
        checks.append(CODEXMGR_FRONTEND_BUILD_REQUIRE_SELFTEST)
    elif include_frontend_build:
        checks.append(CODEXMGR_FRONTEND_BUILD_SELFTEST)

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
        # The serialized Provider transaction suite runs for minutes; quick keeps
        # only the static registry check and full mode owns the aggregate.
        *(
            check
            for check in CORE_REGISTRY_CHECKS
            if check is not EXTERNAL_PROJECT_REGISTRY_SELFTEST
        ),
        DOCS_LIST_SMOKE,
        CODEX_SKILL_BUDGET_AUDIT,
        INTERNAL_MODULE_VALIDATE_CHECK,
        INTERNAL_MODULE_REGISTRY_CHECK,
        INTERNAL_MODULE_ROUTING_SELFTEST,
        CAPABILITY_REGISTRY_CHECK,
        (
            "capability-validate",
            [sys.executable, CAPABILITY_VALIDATOR_SOURCE_ADAPTER],
        ),
        RUNTIME_FOUNDATION_SELFTEST,
        DECISION_GRAPH_SELFTEST,
        ("task-wizard-selftest", [sys.executable, "scripts/run_task_wizard_selftest.py"]),
        POLICY_DECISION_ENGINE_SELFTEST,
        PATH_BOUNDARY_SELFTEST,
        TEST_ORACLE_CONTRACT_SELFTEST,
        SCOPE_GUARD_RUNTIME_SYNC_CHECK,
        PARALLELISM_SPEED_SELFTEST,
        PARALLELISM_ACTIVATION_SELFTEST,
        RUNTIME_PERF_SELFTEST,
        RUNTIME_COMPLEXITY_GUARD,
        STRONG_MODEL_WIZARD_RESIDUAL_SELFTEST,
        GIT_POLICY_SCOPE_SELFTEST,
        INTERNAL_MODULE_ROUTE_SCOPE_SELFTEST,
        HEALTHCHECK_CHECKSPEC_SELFTEST,
        HEALTHCHECK_CHECKLIST_SELFTEST,
    ]


def quick_checks() -> list[CheckLike]:

    checks = quick_checks_raw()
    assert_no_duplicate_check_names("quick_checks", checks)
    return unique_checks(checks)





def current_install_check_specs() -> list[CheckLike]:
    """Return the canonical current-install plan before platform derivation."""

    return [
        CheckSpec(
            "version-verify-current-install",
            [sys.executable, "scripts/wuyong_skill_versions.py", "verify", "--check-installed"],
            uses_global_codex_home=True,
        ),
        CheckSpec(
            "codex-tui-keymap-current-install",
            [sys.executable, "scripts/codex_tui_keymap_guard.py", "--format", "json"],
            uses_global_codex_home=True,
            platforms=("windows",),
        ),
    ]


def current_install_checks(target_platform: str | None = None) -> list[CheckLike]:
    selected_platform = target_platform or platform_dir_name()
    if selected_platform is None:
        return []
    return derive_platform_checks(current_install_check_specs(), selected_platform)





def _protected_projection_plan_digest(checks: Iterable[CheckLike]) -> str:

    projected: list[dict[str, Any]] = []

    for check in checks:

        spec = normalize_check_spec(check)

        if isinstance(spec.command, PlatformCommand):

            command_kind = "platform"

            command = {
                target_platform: spec.command.resolve(target_platform)
                for target_platform in ("windows", "linux", "macos")
            }

        elif isinstance(spec.command, str):

            command_kind = "shell"

            command = spec.command

        else:

            command_kind = "argv"

            command = list(spec.command)

            if command and Path(command[0]).resolve() == Path(sys.executable).resolve():

                command[0] = "<python>"

        projected.append(

            {

                "name": spec.name,

                "command_kind": command_kind,

                "command": command,

                "timeout_seconds": spec.timeout_seconds,

                "parallel_safe": spec.parallel_safe,

                "writes_repo": spec.writes_repo,

                "uses_global_codex_home": spec.uses_global_codex_home,

                "resource_class": list(spec.resource_class),

                "required": spec.required,

                "platforms": list(spec.platforms),

                "warning_policy": spec.warning_policy,

            }

        )

    material = json.dumps(

        projected,

        ensure_ascii=False,

        sort_keys=True,

        separators=(",", ":"),

    ).encode("utf-8")

    return "sha256:" + hashlib.sha256(material).hexdigest()



def validate_protected_plan_projection() -> list[str]:

    """Recompute the authored plans against their literal protected projection."""

    problems: list[str] = []

    value = PROTECTED_PLAN_PROJECTION

    if set(value) != {"schema_version", "required_checks", "plans"}:

        return ["protected plan projection top-level fields are invalid"]

    if value.get("schema_version") != "wuyong-protected-healthcheck-plan-projection/v3":

        return ["protected plan projection schema_version is invalid"]

    required_checks = value.get("required_checks")

    required_fields = {

        "name", "command", "timeout_seconds", "parallel_safe", "writes_repo",

        "uses_global_codex_home", "resource_class", "quick_after", "full_after",

        "required", "platforms",

        "warning_policy",

    }

    if not isinstance(required_checks, tuple) or len(required_checks) != 1:

        return ["protected plan projection must declare exactly one required check"]

    required = required_checks[0]

    if not isinstance(required, dict) or set(required) != required_fields:

        problems.append("protected plan projection required check fields are invalid")

    else:

        timeout = required.get("timeout_seconds")

        if required.get("name") != "decision-graph-selftest":

            problems.append("protected plan projection required check name is invalid")

        if required.get("command") != (

            "<python>", "scripts/run_decision_graph_selftest.py",

        ):

            problems.append("protected plan projection required check command is invalid")

        if (

            not isinstance(timeout, (int, float))

            or isinstance(timeout, bool)

            or timeout <= 0

            or timeout > 3600

        ):

            problems.append("protected plan projection required check timeout is invalid")

        if not all(

            isinstance(required.get(field), bool)

            for field in ("parallel_safe", "writes_repo", "uses_global_codex_home", "required")

        ):

            problems.append("protected plan projection required check flags are invalid")

        resources = required.get("resource_class")

        if not isinstance(resources, tuple) or not resources or not all(

            isinstance(item, str) and item for item in resources

        ):

            problems.append("protected plan projection required check resource classes are invalid")

        platforms = required.get("platforms")

        if platforms != ("windows", "linux", "macos"):

            problems.append("protected plan projection required check platforms are invalid")

        if required.get("warning_policy") != "diagnostic":

            problems.append("protected plan projection required check warning policy is invalid")

        if not all(

            isinstance(required.get(field), str) and required.get(field)

            for field in ("quick_after", "full_after")

        ):

            problems.append("protected plan projection required check anchors are invalid")

        spec = normalize_check_spec(DECISION_GRAPH_SELFTEST)

        command = list(spec.command) if not isinstance(spec.command, str) else spec.command

        if isinstance(command, list) and command:

            command[0] = "<python>"

        observed_required = {

            "name": spec.name,

            "command": tuple(command) if isinstance(command, list) else command,

            "timeout_seconds": spec.timeout_seconds,

            "parallel_safe": spec.parallel_safe,

            "writes_repo": spec.writes_repo,

            "uses_global_codex_home": spec.uses_global_codex_home,

            "resource_class": tuple(spec.resource_class),

            "required": spec.required,

            "platforms": tuple(spec.platforms),

            "warning_policy": spec.warning_policy,

            "quick_after": required.get("quick_after"),

            "full_after": required.get("full_after"),

        }

        if observed_required != required:

            problems.append("authored Decision Graph CheckSpec does not match required projection")

        for mode, checks, anchor_field in (

            ("quick", quick_checks_raw(), "quick_after"),

            ("full", default_checks_raw(False, False), "full_after"),

        ):

            names = [normalize_check_spec(check).name for check in checks]

            anchor = required.get(anchor_field)

            if names.count("decision-graph-selftest") != 1 or names.count(anchor) != 1:

                problems.append(f"authored {mode} plan required check or anchor is not unique")

            elif names.index("decision-graph-selftest") != names.index(anchor) + 1:

                problems.append(f"authored {mode} plan required check anchor is invalid")

    rows = value.get("plans")

    if not isinstance(rows, tuple):

        return ["protected plan projection plans must be a literal tuple"]

    expected_keys = {"quick", "current-install"}

    expected_keys.update(

        f"full-c{int(composite)}-i{int(current)}-f{frontend}"

        for composite in (False, True)

        for current in (False, True)

        for frontend in ("none", "run", "require")

    )

    observed_keys: list[str] = []

    allowed_fields = {

        "key", "mode", "source_count", "protected_base_count",

        "protected_base_digest", "source_plan_digest", "include_composite_audit",

        "include_current_install", "include_frontend_build", "require_frontend_build",

    }

    for index, row in enumerate(rows):

        if not isinstance(row, dict) or set(row) - allowed_fields:

            problems.append(f"protected plan projection row {index} has invalid fields")

            continue

        key = row.get("key")

        mode = row.get("mode")

        if not isinstance(key, str) or mode not in {"quick", "full", "current-install"}:

            problems.append(f"protected plan projection row {index} has invalid identity")

            continue

        observed_keys.append(key)

        if mode == "quick":

            checks = quick_checks_raw()

            expected_key = "quick"

        elif mode == "current-install":

            checks = current_install_check_specs()

            expected_key = "current-install"

        else:

            composite = bool(row.get("include_composite_audit", False))

            current = bool(row.get("include_current_install", False))

            include_frontend = bool(row.get("include_frontend_build", False))

            require_frontend = bool(row.get("require_frontend_build", False))

            if include_frontend and require_frontend:

                problems.append(f"protected plan projection {key} selects two frontend modes")

                continue

            frontend = "require" if require_frontend else "run" if include_frontend else "none"

            expected_key = f"full-c{int(composite)}-i{int(current)}-f{frontend}"

            checks = default_checks_raw(

                include_composite_audit=composite,

                include_current_install=current,

                include_frontend_build=include_frontend,

                require_frontend_build=require_frontend,

            )

        if key != expected_key:

            problems.append(f"protected plan projection key does not match its options: {key}")

        digest = row.get("source_plan_digest")

        count = row.get("source_count")

        if count != len(checks) or digest != _protected_projection_plan_digest(checks):

            problems.append(f"authored healthcheck plan does not match projection: {key}")

        names = check_names(checks)

        expected_decision_graph_count = 0 if mode == "current-install" else 1

        if names.count("decision-graph-selftest") != expected_decision_graph_count:

            problems.append(f"authored Decision Graph coverage is invalid: {key}")

        for digest_field in ("protected_base_digest", "source_plan_digest"):

            digest_value = row.get(digest_field)

            if (

                not isinstance(digest_value, str)

                or not digest_value.startswith("sha256:")

                or len(digest_value) != 71

            ):

                problems.append(f"protected plan projection {key} has invalid {digest_field}")

        base_count = row.get("protected_base_count")

        if not isinstance(base_count, int) or isinstance(base_count, bool) or base_count < 0:

            problems.append(f"protected plan projection {key} has invalid protected_base_count")

    duplicate_keys = sorted({key for key in observed_keys if observed_keys.count(key) > 1})

    if duplicate_keys:

        problems.append(f"protected plan projection has duplicate keys: {duplicate_keys}")

    if set(observed_keys) != expected_keys:

        problems.append("protected plan projection does not cover every signed plan variant")

    return problems



def run_checks(

    include_install: bool = False,

    include_composite_audit: bool = False,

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

        planned_checks = current_install_check_specs()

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

    canonical_planned_checks = list(planned_checks)
    selected_platform = platform_dir_name()
    if selected_platform is None:
        checks.append(
            blocked_check(
                "platform-plan-derivation",
                "derive canonical check plan for current platform",
                f"unsupported platform: {sys.platform}",
            )
        )
        planned_checks = []
    else:
        planned_checks = derive_platform_checks(
            canonical_planned_checks,
            selected_platform,
        )
    not_applicable_checks = [
        normalize_check_spec(check).name
        for check in canonical_planned_checks
        if check not in planned_checks
    ]

    expected_result_requirements = {
        normalize_check_spec(check).name: normalize_check_spec(check).required
        for check in planned_checks
    }
    if run_skill_selftests:
        expected_result_requirements["all-skill-selftests"] = True
    if run_temp_install:
        expected_result_requirements["temp-install"] = True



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

                exclude_skill_names={

                    "wuyong-task-wizard",

                    "wuyong-task-resume",

                    "wuyong-workflow-runtime",

                },

            )

        )

    if run_temp_install:

        checks.append(run_temp_install_check(timeout_seconds=check_timeout_seconds))

    valid_result_statuses = {
        "PASS", "SKIP", "FAIL", "PARTIAL", "BLOCKED", "TIMEOUT", "UNVERIFIED",
    }
    invalid_result_checks: list[dict[str, Any]] = []
    for check in checks:
        name = str(check.get("name") or "")
        expected_required = expected_result_requirements.get(name, True)
        contract_problems: list[str] = []
        if "required" in check and check.get("required") is not expected_required:
            contract_problems.append(
                "child result required flag does not match the canonical CheckSpec"
            )
        # Requiredness is owned by the canonical plan, never by child output.
        check["required"] = expected_required
        reported_status = str(check.get("status") or "").upper()
        if reported_status not in valid_result_statuses:
            contract_problems.append(
                f"unknown or missing result status: {reported_status or '<missing>'}"
            )
        returncode = check.get("returncode")
        if not isinstance(returncode, int) or isinstance(returncode, bool):
            contract_problems.append("result returncode must be a non-boolean integer")
        if (
            reported_status in {"PASS", "SKIP"}
            and isinstance(returncode, int)
            and not isinstance(returncode, bool)
            and returncode != 0
        ):
            contract_problems.append(
                f"{reported_status} result has nonzero returncode={returncode}"
            )
        if reported_status == "PASS" and check.get("required_checks_complete") is False:
            contract_problems.append(
                "PASS result reports incomplete nested required checks"
            )
        if (
            reported_status == "PASS"
            and expected_required
            and check.get("coverage_complete") is False
            and check.get("required_checks_complete") is not True
            and check.get("coverage_status") != "partial"
        ):
            contract_problems.append(
                "PASS result reports incomplete required coverage"
            )
        if (
            "nested_skipped_test_count" in check
            and nonnegative_int(check.get("nested_skipped_test_count")) is None
        ):
            contract_problems.append(
                "nested_skipped_test_count must be a nonnegative integer"
            )
        reported_skipped_coverage = bool(
            reported_status == "SKIP"
            or (nonnegative_int(check.get("nested_skipped_test_count")) or 0) > 0
            or check.get("skipped_checks")
        )
        if not isinstance(check.get("coverage_complete"), bool):
            if reported_skipped_coverage:
                # A concrete skip fact is sufficient to derive incomplete
                # coverage even when an older child omits the aggregate field.
                check["coverage_complete"] = False
                warnings = check.get("diagnostic_warnings")
                if not isinstance(warnings, list):
                    warnings = []
                    check["diagnostic_warnings"] = warnings
                warnings.append(
                    "coverage_complete=false derived from reported skipped coverage"
                )
            else:
                contract_problems.append(
                    "result coverage_complete must be a boolean"
                )
        if contract_problems:
            check["reported_status"] = reported_status or None
            check["status"] = "UNVERIFIED"
            check["coverage_complete"] = False
            warnings = check.get("diagnostic_warnings")
            if not isinstance(warnings, list):
                warnings = []
                check["diagnostic_warnings"] = warnings
            warnings.extend(contract_problems)
            invalid_result_checks.append(
                {"name": name or "<unnamed>", "problems": contract_problems}
            )
        else:
            check["status"] = reported_status

    result_names = [str(check.get("name") or "") for check in checks]
    missing_result_checks = sorted(
        set(expected_result_requirements) - set(result_names)
    )
    duplicate_result_checks = sorted(
        {name for name in result_names if result_names.count(name) > 1}
    )
    unexpected_result_checks = sorted(
        set(result_names) - set(expected_result_requirements)
    )



    def check_has_skipped_coverage(check: dict[str, Any]) -> bool:
        return bool(
            check.get("status") == "SKIP"
            or (nonnegative_int(check.get("nested_skipped_test_count")) or 0) > 0
            or check.get("skipped_checks")
        )

    def check_has_incomplete_required_coverage(check: dict[str, Any]) -> bool:
        if check.get("status") == "SKIP":
            return True
        if check.get("required_checks_complete") is True:
            return False
        return bool(
            check.get("coverage_complete") is False
            or check_has_skipped_coverage(check)
        )

    passed = sum(1 for check in checks if check["status"] == "PASS")

    skipped = sum(1 for check in checks if check["status"] == "SKIP")

    failed = sum(1 for check in checks if check["status"] == "FAIL")

    partial = sum(1 for check in checks if check["status"] == "PARTIAL")

    blocked = sum(1 for check in checks if check["status"] == "BLOCKED")

    timeout = sum(1 for check in checks if check["status"] == "TIMEOUT")

    unverified = sum(1 for check in checks if check["status"] == "UNVERIFIED")

    required_skipped_checks = [
        str(check.get("name") or "")
        for check in checks
        if check_has_skipped_coverage(check)
        and check.get("required") is True
        and check_has_incomplete_required_coverage(check)
    ]
    optional_skipped_checks = [
        str(check.get("name") or "")
        for check in checks
        if check_has_skipped_coverage(check) and check.get("required") is False
    ]
    required_incomplete_checks = [
        str(check.get("name") or "")
        for check in checks
        if check.get("required") is True
        and (
            check.get("status") != "PASS"
            or check_has_incomplete_required_coverage(check)
        )
    ]
    required_incomplete_checks.extend(
        name
        for name in missing_result_checks
        if expected_result_requirements.get(name) is True
    )
    required_incomplete_checks.extend(
        name
        for name in duplicate_result_checks
        if expected_result_requirements.get(name) is True
    )
    required_incomplete_checks = list(dict.fromkeys(required_incomplete_checks))
    coverage_partial_checks = [
        str(check.get("name") or "")
        for check in checks
        if check.get("coverage_status") == "partial"
    ]
    diagnostic_warnings: list[str] = []
    if required_skipped_checks:
        diagnostic_warnings.append(
            "required checks skipped: " + ", ".join(required_skipped_checks)
        )
    if optional_skipped_checks:
        diagnostic_warnings.append(
            "optional checks skipped: " + ", ".join(optional_skipped_checks)
        )
    if missing_result_checks:
        diagnostic_warnings.append(
            "planned checks missing results: " + ", ".join(missing_result_checks)
        )
    if duplicate_result_checks:
        diagnostic_warnings.append(
            "duplicate check results: " + ", ".join(duplicate_result_checks)
        )
    if unexpected_result_checks:
        diagnostic_warnings.append(
            "unexpected check results: " + ", ".join(unexpected_result_checks)
        )
    if invalid_result_checks:
        diagnostic_warnings.append(
            "invalid check result contracts: "
            + ", ".join(item["name"] for item in invalid_result_checks)
        )
    for check in checks:
        for warning in check.get("diagnostic_warnings", []):
            diagnostic_warnings.append(
                f"{check.get('name', '<unnamed>')}: {warning}"
            )
    diagnostic_warnings = list(dict.fromkeys(diagnostic_warnings))
    if failed or blocked or timeout:
        completion_decision = "blocked"
    elif partial or coverage_partial_checks:
        completion_decision = "partial"
    elif (
        unverified
        or required_skipped_checks
        or required_incomplete_checks
        or missing_result_checks
        or duplicate_result_checks
        or unexpected_result_checks
        or invalid_result_checks
    ):
        completion_decision = "unverified"
    else:
        completion_decision = "pass"
    status = (
        "FAIL"
        if failed or blocked or timeout
        else "PARTIAL"
        if partial or coverage_partial_checks
        else "UNVERIFIED"
        if (
            unverified
            or required_skipped_checks
            or required_incomplete_checks
            or missing_result_checks
            or duplicate_result_checks
            or unexpected_result_checks
            or invalid_result_checks
        )
        else "PASS"
    )
    coverage_complete = not any(
        check_has_skipped_coverage(check) for check in checks
    ) and all(
        check.get("coverage_complete", True) is not False for check in checks
    ) and not (
        missing_result_checks
        or duplicate_result_checks
        or unexpected_result_checks
        or invalid_result_checks
    )
    required_checks_complete = not required_incomplete_checks
    required_expected_names = [
        name for name, required in expected_result_requirements.items() if required
    ]
    optional_expected_names = [
        name for name, required in expected_result_requirements.items() if not required
    ]
    results_by_name = {
        name: [check for check in checks if str(check.get("name") or "") == name]
        for name in expected_result_requirements
    }
    required_passed_count = sum(
        1
        for name in required_expected_names
        if len(results_by_name[name]) == 1
        and results_by_name[name][0].get("status") == "PASS"
    )
    optional_passed_count = sum(
        1
        for name in optional_expected_names
        if len(results_by_name[name]) == 1
        and results_by_name[name][0].get("status") == "PASS"
    )
    optional_incomplete_checks = list(dict.fromkeys([
        str(check.get("name") or "")
        for check in checks
        if check.get("required") is False
        and (
            check.get("status") != "PASS"
            or check.get("coverage_complete") is False
            or check_has_skipped_coverage(check)
        )
    ] + [
        name
        for name in (*missing_result_checks, *duplicate_result_checks)
        if expected_result_requirements.get(name) is False
    ]))
    selected_platform_name = platform_dir_name() or "unsupported"

    return {

        "status": status,

        "completion_decision": completion_decision,

        "coverage_complete": coverage_complete,

        "required_checks_complete": required_checks_complete,

        "required_incomplete_checks": required_incomplete_checks,

        "coverage": {
            "scope": "current-platform",
            "platform": selected_platform_name,
            "complete": coverage_complete,
            "required": {
                "applicable": len(required_expected_names),
                "passed": required_passed_count,
                "incomplete": required_incomplete_checks,
                "complete": required_checks_complete,
            },
            "optional": {
                "applicable": len(optional_expected_names),
                "passed": optional_passed_count,
                "skipped": optional_skipped_checks,
                "incomplete": optional_incomplete_checks,
                "complete": not optional_incomplete_checks,
            },
            "not_applicable": not_applicable_checks,
            "partial_warnings": coverage_partial_checks,
            "reconciliation": {
                "missing": missing_result_checks,
                "duplicate": duplicate_result_checks,
                "unexpected": unexpected_result_checks,
                "invalid": invalid_result_checks,
                "complete": not (
                    missing_result_checks
                    or duplicate_result_checks
                    or unexpected_result_checks
                    or invalid_result_checks
                ),
            },
        },

        "diagnostic_warnings": diagnostic_warnings,

        "platform_coverage": {
            "scope": "current-platform",
            "current_platform": selected_platform_name,
            "observed_platforms": [selected_platform_name],
            "executed": True,
            "coverage_complete": coverage_complete,
            "planned_check_count": len(planned_checks),
            "reported_check_count": len(checks),
            "not_applicable_checks": not_applicable_checks,
            "not_observed_platforms": [
                name
                for name in ("windows", "linux", "macos")
                if name != selected_platform_name
            ],
        },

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

            "skipped_coverage": len(
                [check for check in checks if check_has_skipped_coverage(check)]
            ),

            "failed": failed,

            "partial": partial,

            "blocked": blocked,

            "timeout": timeout,

            "unverified": unverified,

            "coverage_partial": len(coverage_partial_checks),

        },

    }





def print_text(result: dict[str, Any]) -> None:

    print(result["status"])

    print(
        "completion: "
        f"decision={result.get('completion_decision', 'unverified')} "
        f"coverage_complete={str(bool(result.get('coverage_complete'))).lower()} "
        f"required_checks_complete={str(bool(result.get('required_checks_complete'))).lower()}"
    )

    summary = result["summary"]

    print(

        "summary: "

        f"passed={summary['passed']} "

        f"skipped={summary.get('skipped', 0)} "

        f"skipped_coverage={summary.get('skipped_coverage', 0)} "

        f"failed={summary['failed']} "

        f"partial={summary['partial']} "

        f"blocked={summary['blocked']} "

        f"timeout={summary.get('timeout', 0)} "

        f"unverified={summary['unverified']} "

        f"coverage_partial={summary.get('coverage_partial', 0)}"

    )

    platform_coverage = result.get("platform_coverage", {})
    print(
        "platform_coverage: "
        f"current={platform_coverage.get('current_platform', 'unknown')} "
        f"observed={','.join(platform_coverage.get('observed_platforms', [])) or '<none>'} "
        f"not_observed={','.join(platform_coverage.get('not_observed_platforms', [])) or '<none>'} "
        f"coverage_complete={str(bool(platform_coverage.get('coverage_complete'))).lower()}"
    )

    for warning in result.get("diagnostic_warnings", []):
        print(f"warning: {warning}")

    for check in result["checks"]:

        print(
            f"- {check.get('name', '<unnamed>')}: "
            f"{check.get('status', 'UNVERIFIED')} ({check.get('returncode')})"
        )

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





def decision_graph_evidence(checks: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for check in checks:
        if check.get("name") != "decision-graph-selftest":
            continue
        projected: dict[str, Any] = {
            "name": "decision-graph-selftest",
            "status": str(check.get("status", "")),
            "returncode": check.get("returncode"),
        }
        for line in reversed(str(check.get("stdout_tail", "")).splitlines()):
            try:
                payload = json.loads(line)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(payload, dict):
                continue
            tests = payload.get("tests")
            if isinstance(tests, int) and not isinstance(tests, bool) and tests >= 0:
                projected.update(
                    {
                        "selftest_status": payload.get("status"),
                        "tests": tests,
                        "failures": payload.get("failures"),
                        "errors": payload.get("errors"),
                        "skipped": payload.get("skipped"),
                    }
                )
            break
        evidence.append(projected)
    return evidence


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

        if (
            check.get("status") == "SKIP"
            or (nonnegative_int(check.get("nested_skipped_test_count")) or 0) > 0
            or check.get("skipped_checks")
        )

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

        "completion_decision": result.get("completion_decision"),

        "coverage_complete": result.get("coverage_complete"),

        "required_checks_complete": result.get("required_checks_complete"),

        "required_incomplete_checks": result.get("required_incomplete_checks", []),

        "coverage": result.get("coverage", {}),

        "diagnostic_warnings": result.get("diagnostic_warnings", []),

        "platform_coverage": result.get("platform_coverage", {}),

        "summary": result.get("summary", {}),

        "metadata": result.get("metadata", {}),

        "execution": result.get("execution", {}),

        "failed_checks": failed_checks,

        "skipped_checks": skipped_checks,

        "non_pass_checks": non_pass_checks,

        "check_count": len(checks),

        "evidence_checks": decision_graph_evidence(checks),
        "output_policy": {

            "summary_only": True,

            "omitted_fields": ["checks.stdout_tail", "checks.stderr_tail"],

            "full_output_guidance": "Run without --summary-only and redirect stdout to an artifact/log file.",

        },

    }





def main() -> int:

    preliminary_parser = argparse.ArgumentParser(add_help=False)
    preliminary_parser.add_argument("--format", choices=("text", "json"), default="text")
    preliminary_parser.add_argument("--summary-only", action="store_true")
    preliminary_args, _ = preliminary_parser.parse_known_args()

    projection_problems = validate_protected_plan_projection()

    if projection_problems:

        platform_name = platform_dir_name() or "unsupported"
        projection_result = {
            "status": "FAIL",
            "completion_decision": "blocked",
            "coverage_complete": False,
            "required_checks_complete": False,
            "required_incomplete_checks": ["protected-plan-projection"],
            "coverage": {
                "scope": "current-platform",
                "platform": platform_name,
                "complete": False,
                "required": {
                    "applicable": 1,
                    "passed": 0,
                    "incomplete": ["protected-plan-projection"],
                    "complete": False,
                },
                "optional": {"applicable": 0, "passed": 0, "skipped": [], "incomplete": [], "complete": True},
                "not_applicable": [],
                "partial_warnings": [],
                "reconciliation": {"missing": [], "duplicate": [], "unexpected": [], "invalid": [], "complete": True},
            },
            "diagnostic_warnings": [
                "protected plan projection mismatch: " + problem
                for problem in projection_problems
            ],
            "platform_coverage": {
                "scope": "current-platform",
                "current_platform": platform_name,
                "observed_platforms": [],
                "executed": False,
                "coverage_complete": False,
                "planned_check_count": 0,
                "reported_check_count": 1,
                "not_applicable_checks": [],
                "not_observed_platforms": ["windows", "linux", "macos"],
            },
            "metadata": result_metadata(),
            "execution": {},
            "checks": [
                {
                    "name": "protected-plan-projection",
                    "status": "BLOCKED",
                    "returncode": 2,
                    "required": True,
                    "coverage_complete": False,
                    "diagnostic_warnings": projection_problems,
                }
            ],
            "summary": {
                "passed": 0,
                "skipped": 0,
                "skipped_coverage": 0,
                "failed": 0,
                "partial": 0,
                "blocked": 1,
                "timeout": 0,
                "unverified": 0,
                "coverage_partial": 0,
            },
        }
        if preliminary_args.format == "json":
            payload = summarize_result(projection_result) if preliminary_args.summary_only else projection_result
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print_text(projection_result)

        return 2

    # Child security fixtures reject symlinked control roots by design.  macOS
    # advertises /var/... as its temp directory even though the canonical path
    # is /private/var/....  Normalize only this runner's child environment so
    # parallel checks share a real external temp root without weakening any
    # path-boundary contract or creating transient files in the repository.
    resolved_temp_root = str(Path(tempfile.gettempdir()).resolve())
    os.environ.update(
        {"TMPDIR": resolved_temp_root, "TEMP": resolved_temp_root, "TMP": resolved_temp_root}
    )

    parser = argparse.ArgumentParser(description="Run all deterministic Wuyong skill cluster checks")

    parser.add_argument("--format", choices=("text", "json"), default="text")

    parser.add_argument(

        "--summary-only",

        action="store_true",

        help=(

            "With --format json, print bounded status metadata, non-PASS check names, and named required evidence. "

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

        help="Explicitly include the legacy nested composite audit; omitted by default to avoid rerunning leaf checks.",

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



    include_composite_audit = (

        args.include_composite_audit

        and not args.no_composite_audit

        and os.environ.get("WUYONG_AUDIT_NESTED") != "1"

    )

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
