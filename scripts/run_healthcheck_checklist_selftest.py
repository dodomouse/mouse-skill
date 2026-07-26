#!/usr/bin/env python3
"""Selftest healthcheck check grouping and deduplication."""

from __future__ import annotations

import sys
from typing import Any

import run_all_checks
from run_all_checks import (
    CheckSpec,
    assert_no_duplicate_check_names,
    check_names,
    duplicate_check_names,
    normalize_check_spec,
    unique_checks,
)


def names(checks: list[run_all_checks.CheckLike]) -> list[str]:
    return check_names(checks)


def command_for(checks: list[run_all_checks.CheckLike], name: str) -> list[str] | str | None:
    for check in checks:
        spec = normalize_check_spec(check)
        if spec.name == name:
            return spec.command
    return None


def assert_unique(label: str, checks: list[run_all_checks.CheckLike], problems: list[str]) -> None:
    duplicates = duplicate_check_names(checks)
    if duplicates:
        problems.append(f"{label} must not contain duplicate check names: {duplicates}")


def run_selftest() -> list[str]:
    problems: list[str] = []

    synthetic = [
        ("alpha", [sys.executable, "-c", "print('first')"]),
        CheckSpec("beta", [sys.executable, "-c", "print('beta')"]),
        CheckSpec("alpha", [sys.executable, "-c", "print('second')"]),
    ]
    deduped = unique_checks(synthetic)
    deduped_names = names(deduped)
    if deduped_names != ["alpha", "beta"]:
        problems.append(f"unique_checks must keep first occurrence order, got {deduped_names}")
    first_alpha = normalize_check_spec(deduped[0]).command
    if first_alpha != [sys.executable, "-c", "print('first')"]:
        problems.append("unique_checks must retain the first duplicate's command")

    grouped_checks: dict[str, tuple[run_all_checks.CheckLike, ...]] = {
        "CORE_REGISTRY_CHECKS": run_all_checks.CORE_REGISTRY_CHECKS,
        "CORE_SKILL_CHECKS": run_all_checks.CORE_SKILL_CHECKS,
        "CORE_RULE_SELFTESTS": run_all_checks.CORE_RULE_SELFTESTS,
        "CAPABILITY_CHECKS": run_all_checks.CAPABILITY_CHECKS,
        "INTERNAL_MODULE_CHECKS": run_all_checks.INTERNAL_MODULE_CHECKS,
        "RUNTIME_CHECKS": run_all_checks.RUNTIME_CHECKS,
        "CODE_MAP_CHECKS": run_all_checks.CODE_MAP_CHECKS,
        "CODEXMGR_CHECKS": run_all_checks.CODEXMGR_CHECKS,
        "OBSERVATION_CHECKS": run_all_checks.OBSERVATION_CHECKS,
        "LEGACY_COMPAT_CHECKS": run_all_checks.LEGACY_COMPAT_CHECKS,
        "FULL_ONLY_CHECKS": run_all_checks.FULL_ONLY_CHECKS,
        "INSTALL_CHECKS": run_all_checks.INSTALL_CHECKS,
        "PROMPT_RENDER_CHECKS": run_all_checks.PROMPT_RENDER_CHECKS,
    }
    for label, group in grouped_checks.items():
        assert_unique(label, list(group), problems)

    raw_quick = run_all_checks.quick_checks_raw()
    raw_default_without_current = run_all_checks.default_checks_raw(
        include_composite_audit=False,
        include_current_install=False,
    )
    raw_default_with_composite = run_all_checks.default_checks_raw(
        include_composite_audit=True,
        include_current_install=False,
    )
    raw_default_with_frontend = run_all_checks.default_checks_raw(
        include_composite_audit=False,
        include_current_install=False,
        include_frontend_build=True,
    )
    raw_default_require_frontend = run_all_checks.default_checks_raw(
        include_composite_audit=False,
        include_current_install=False,
        require_frontend_build=True,
    )
    policy_scope_check = "git-policy-scope-selftest"
    if policy_scope_check not in names(raw_quick):
        problems.append("quick_checks_raw must include the Git policy scope contract")
    if policy_scope_check not in names(raw_default_without_current):
        problems.append("default Full plan must include the Git policy scope contract")
    internal_route_scope_check = "internal-module-route-scope-selftest"
    if internal_route_scope_check not in names(raw_quick):
        problems.append("quick_checks_raw must include the internal-module route scope contract")
    if internal_route_scope_check not in names(raw_default_without_current):
        problems.append("default Full plan must include the internal-module route scope contract")
    delegation_retirement_check = "delegation-retirement-contract-selftest"
    if delegation_retirement_check in names(raw_quick):
        problems.append("quick_checks_raw must not include the Full-only delegation retirement contract")
    if delegation_retirement_check not in names(raw_default_without_current):
        problems.append("default Full plan must include the delegation retirement contract")
    for label, checks in (
        ("quick_checks_raw", raw_quick),
        ("default_checks_raw(include_composite_audit=False)", raw_default_without_current),
        ("default_checks_raw(include_composite_audit=True)", raw_default_with_composite),
        ("default_checks_raw(include_frontend_build=True)", raw_default_with_frontend),
        ("default_checks_raw(require_frontend_build=True)", raw_default_require_frontend),
    ):
        assert_unique(label, checks, problems)
        try:
            assert_no_duplicate_check_names(label, checks)
        except ValueError as exc:
            problems.append(str(exc))

    retired_supervisor_checks = {
        "task-wizard-session-renewal-selftest",
        "task-wizard-supervisor-flag-selftest",
        "task-wizard-supervisor-worker-mode-selftest",
        "yongcodex-supervised-marker-selftest",
    }
    for label, checks in (
        ("default Full plan", raw_default_without_current),
        ("Full composite plan", raw_default_with_composite),
    ):
        plan_names = set(names(checks))
        leaked = sorted(retired_supervisor_checks & plan_names)
        if leaked:
            problems.append(f"{label} retains retired Supervisor control-plane checks: {leaked}")
        if "supervisor-removed-contract" not in plan_names:
            problems.append(f"{label} must keep supervisor-removed-contract")

    composite_command = command_for(raw_default_with_composite, "audit-with-all-selftests")
    if not isinstance(composite_command, list):
        problems.append("Full composite plan must contain audit-with-all-selftests argv")
    else:
        if "--include-supervisor-removed-contract-selftest" not in composite_command:
            problems.append("Full composite audit must keep supervisor-removed-contract coverage")
        retired_flags = {
            "--include-task-wizard-supervisor-flag-selftest",
            "--include-task-wizard-supervisor-worker-mode-selftest",
        }
        leaked_flags = sorted(retired_flags & set(composite_command))
        if leaked_flags:
            problems.append(f"Full composite audit retains retired Supervisor flags: {leaked_flags}")

    frontend_check_name = run_all_checks.normalize_check_spec(run_all_checks.CODEXMGR_FRONTEND_BUILD_SELFTEST).name
    if frontend_check_name in names(raw_quick):
        problems.append("quick_checks_raw must not include codexmgr frontend build")
    if frontend_check_name in names(raw_default_without_current):
        problems.append("default full checks must not include codexmgr frontend build unless requested")
    if frontend_check_name not in names(raw_default_with_frontend):
        problems.append("include_frontend_build=True must include codexmgr frontend build")
    include_command = command_for(raw_default_with_frontend, frontend_check_name)
    if not isinstance(include_command, list) or "--run" not in include_command:
        problems.append("include_frontend_build=True must run codexmgr frontend build selftest with --run")
    require_command = command_for(raw_default_require_frontend, frontend_check_name)
    if not isinstance(require_command, list) or "--require" not in require_command:
        problems.append("require_frontend_build=True must run codexmgr frontend build selftest with --require")

    quick = run_all_checks.quick_checks()
    default_without_current = run_all_checks.default_checks(include_composite_audit=False, include_current_install=False)
    default_with_current = run_all_checks.default_checks(include_composite_audit=True, include_current_install=False)
    default_with_frontend = run_all_checks.default_checks(
        include_composite_audit=False,
        include_current_install=False,
        include_frontend_build=True,
    )
    default_require_frontend = run_all_checks.default_checks(
        include_composite_audit=False,
        include_current_install=False,
        require_frontend_build=True,
    )
    assert_unique("quick_checks", quick, problems)
    assert_unique("default_checks(include_composite_audit=False)", default_without_current, problems)
    assert_unique("default_checks(include_composite_audit=True)", default_with_current, problems)
    assert_unique("default_checks(include_frontend_build=True)", default_with_frontend, problems)
    assert_unique("default_checks(require_frontend_build=True)", default_require_frontend, problems)
    if len(quick) >= len(default_without_current):
        problems.append("quick_checks must be smaller than default_checks")
    if len(quick) > max(1, int(len(default_without_current) * 0.75)):
        problems.append(f"quick_checks should be materially lighter than full checks: quick={len(quick)} full={len(default_without_current)}")

    captured: dict[str, list[str]] = {}
    original_run_named_checks = run_all_checks.run_named_checks
    original_run_all_skill_selftests = run_all_checks.run_all_skill_selftests
    original_run_temp_install_check = run_all_checks.run_temp_install_check

    def fake_run_named_checks(planned_checks: list[run_all_checks.CheckLike], **_: Any) -> list[dict[str, Any]]:
        planned_names = names(planned_checks)
        captured.setdefault("runs", []).append(",".join(planned_names))
        for check in planned_checks:
            spec = normalize_check_spec(check)
            command = spec.command if isinstance(spec.command, str) else " ".join(spec.command)
            captured.setdefault("commands", []).append(command)
        return [
            {
                "name": name,
                "command": "synthetic",
                "status": "PASS",
                "returncode": 0,
                "stdout_tail": "",
                "stderr_tail": "",
            }
            for name in planned_names
        ]

    try:
        run_all_checks.run_named_checks = fake_run_named_checks
        run_all_checks.run_all_skill_selftests = lambda **_: {
            "name": "all-skill-selftests",
            "command": "synthetic",
            "status": "PASS",
            "returncode": 0,
            "stdout_tail": "",
            "stderr_tail": "",
        }
        run_all_checks.run_temp_install_check = lambda **_: {
            "name": "temp-install",
            "command": "synthetic",
            "status": "PASS",
            "returncode": 0,
            "stdout_tail": "",
            "stderr_tail": "",
        }
        quick_result = run_all_checks.run_checks(mode="quick", check_workers=1, progress_stream=None)
        full_result = run_all_checks.run_checks(mode="full", include_composite_audit=False, check_workers=1, progress_stream=None)
        frontend_result = run_all_checks.run_checks(
            mode="full",
            include_composite_audit=False,
            include_frontend_build=True,
            check_workers=1,
            progress_stream=None,
        )
        require_frontend_result = run_all_checks.run_checks(
            mode="full",
            include_composite_audit=False,
            require_frontend_build=True,
            check_workers=1,
            progress_stream=None,
        )
    finally:
        run_all_checks.run_named_checks = original_run_named_checks
        run_all_checks.run_all_skill_selftests = original_run_all_skill_selftests
        run_all_checks.run_temp_install_check = original_run_temp_install_check

    for label, result in (
        ("run_checks quick", quick_result),
        ("run_checks full", full_result),
        ("run_checks full include frontend", frontend_result),
        ("run_checks full require frontend", require_frontend_result),
    ):
        result_names = [item["name"] for item in result.get("checks", [])]
        duplicates = sorted({name for name in result_names if result_names.count(name) > 1})
        if duplicates:
            problems.append(f"{label} planned checks must not duplicate names: {duplicates}")
    full_names = [item["name"] for item in full_result.get("checks", [])]
    if frontend_check_name in full_names:
        problems.append("run_checks full must not include frontend build unless requested")
    frontend_names = [item["name"] for item in frontend_result.get("checks", [])]
    if frontend_check_name not in frontend_names:
        problems.append("run_checks full include frontend must include frontend build")
    require_frontend_names = [item["name"] for item in require_frontend_result.get("checks", [])]
    if frontend_check_name not in require_frontend_names:
        problems.append("run_checks full require frontend must include frontend build")
    captured_commands = captured.get("commands", [])
    if captured_commands:
        include_frontend_commands = [command for command in captured_commands if "run_codexmgr_frontend_build_selftest.py" in command]
        if "--run" not in "\n".join(include_frontend_commands) or "--require" not in "\n".join(include_frontend_commands):
            problems.append("run_checks must pass --run and --require to explicit frontend build checks")

    summary = run_all_checks.summarize_result(
        {
            "status": "FAIL",
            "summary": {"passed": 1, "failed": 1, "skipped": 0, "partial": 0, "blocked": 0, "timeout": 0, "unverified": 0},
            "metadata": {"repo_root": "synthetic"},
            "execution": {"check_workers": 1},
            "checks": [
                {"name": "ok", "status": "PASS", "returncode": 0},
                {"name": "bad", "status": "FAIL", "returncode": 1},
            ],
        }
    )
    for key in ("non_pass_checks", "summary", "metadata", "execution"):
        if key not in summary:
            problems.append(f"summary-only output missing {key}")
    if summary.get("non_pass_checks", [{}])[0].get("name") != "bad":
        problems.append("summary-only output must include non-PASS check names")

    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL healthcheck checklist selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS healthcheck checklist selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
