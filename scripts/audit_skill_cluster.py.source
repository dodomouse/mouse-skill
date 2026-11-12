#!/usr/bin/env python3
"""Audit the strong-model Wuyong skill architecture and optional checks."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parent.parent
EXPECTED_INTERNAL_MODULES = 7
EXPECTED_PUBLIC_ENTRY = "wuyong-task-wizard"
EXPECTED_WIZARD_MAX_LINES = 300
REMOVED_COGNITIVE_MODULES = {
    "wuyong-bugfix-discipline",
    "wuyong-diagnose-loop",
    "wuyong-tdd-slice",
    "wuyong-change-impact-reviewer",
}
REQUIRED_WIZARD_RESPONSIBILITIES = (
    "Instruction Analysis",
    "Risk Classification",
    "Authorization Boundary",
    "Optional Runtime Admission",
    "Verification Gate",
    "Final Reporting",
)
DELEGATION_FIELDS = (
    "work_unit_id:",
    "owned_paths:",
    "dependencies:",
    "acceptance:",
    "assignment_id:",
    "runtime_agent_id_or_spawn_call_id:",
    "status:",
    "result_reference:",
)
VERIFICATION_STATUSES = (
    "pass",
    "partial",
    "blocked",
    "unverified",
    "waived_by_user",
)


def issue(severity: str, location: str, message: str) -> dict[str, str]:
    return {"severity": severity, "location": location, "message": message}


def add_problem(problems: list[dict[str, str]], location: str, message: str) -> None:
    problems.append(issue("error", location, message))


def add_warning(warnings: list[dict[str, str]], location: str, message: str) -> None:
    warnings.append(issue("warning", location, message))


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def load_json(path: Path, problems: list[dict[str, str]]) -> dict[str, Any]:
    try:
        value = json.loads(read_text(path))
    except FileNotFoundError:
        add_problem(problems, path.relative_to(ROOT).as_posix(), "required JSON file is missing")
        return {}
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        add_problem(problems, path.relative_to(ROOT).as_posix(), f"invalid JSON: {exc}")
        return {}
    if not isinstance(value, dict):
        add_problem(problems, path.relative_to(ROOT).as_posix(), "top-level JSON value must be an object")
        return {}
    return value


def load_public_registry(problems: list[dict[str, str]]) -> dict[str, Any]:
    path = ROOT / "wuyong-skill-versions.md"
    try:
        text = read_text(path)
    except (OSError, UnicodeError) as exc:
        add_problem(problems, "wuyong-skill-versions.md", f"cannot read public registry: {exc}")
        return {}
    matches = re.findall(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if len(matches) != 1:
        add_problem(problems, "wuyong-skill-versions.md", "expected exactly one fenced JSON registry")
        return {}
    try:
        registry = json.loads(matches[0])
    except json.JSONDecodeError as exc:
        add_problem(problems, "wuyong-skill-versions.md", f"invalid fenced registry JSON: {exc}")
        return {}
    if not isinstance(registry, dict):
        add_problem(problems, "wuyong-skill-versions.md", "fenced registry must be an object")
        return {}
    return registry


def canonical_public_skill_manifests(
    problems: list[dict[str, str]],
) -> set[str]:
    """Discover public Skills from their root-level canonical manifests."""

    names: set[str] = set()
    for skill_root in sorted(ROOT.glob("wuyong-*")):
        if not skill_root.is_dir() or not (skill_root / "SKILL.md").is_file():
            continue
        relative = skill_root.name
        version_path = skill_root / "VERSION"
        capability_path = skill_root / "skill.capability.json"
        if not version_path.is_file() or not capability_path.is_file():
            add_problem(
                problems,
                relative,
                "public Skill manifest requires SKILL.md, VERSION and skill.capability.json",
            )
            continue
        capability = load_json(capability_path, problems)
        invocation = capability.get("invocation")
        if not isinstance(invocation, dict):
            add_problem(problems, f"{relative}/skill.capability.json", "invocation must be an object")
            continue
        if invocation.get("user_entry") is not True or invocation.get("internal_only") is not False:
            add_problem(
                problems,
                f"{relative}/skill.capability.json",
                "root public Skill must be a user entry and must not be internal-only",
            )
            continue
        names.add(relative)
    return names


def audit_public_skills(
    registry: dict[str, Any],
    expected_names: set[str],
    problems: list[dict[str, str]],
    warnings: list[dict[str, str]],
) -> int:
    rows = registry.get("skills")
    if not isinstance(rows, list):
        add_problem(problems, "wuyong-skill-versions.md", "skills must be a list")
        return 0
    declared_count = registry.get("installable_skill_count")
    expected_count = len(expected_names)
    if declared_count != expected_count:
        add_problem(
            problems,
            "wuyong-skill-versions.md",
            f"installable_skill_count must match {expected_count} canonical manifests, got {declared_count!r}",
        )
    if registry.get("discoverable_skill_count") != declared_count:
        add_problem(
            problems,
            "wuyong-skill-versions.md",
            "legacy discoverable_skill_count compatibility alias must equal installable_skill_count",
        )
    if len(rows) != expected_count:
        add_problem(
            problems,
            "wuyong-skill-versions.md",
            f"public registry must match {expected_count} canonical manifests, got {len(rows)} rows",
        )
    if registry.get("public_entry") != EXPECTED_PUBLIC_ENTRY:
        add_problem(problems, "wuyong-skill-versions.md", "public_entry must be wuyong-task-wizard")

    seen_names: set[str] = set()
    registered_paths: set[str] = set()
    for index, row in enumerate(rows):
        location = f"wuyong-skill-versions.md:skills[{index}]"
        if not isinstance(row, dict):
            add_problem(problems, location, "skill row must be an object")
            continue
        name = str(row.get("name") or "")
        relative = str(row.get("path") or "")
        version = str(row.get("version") or "")
        if not name or name in seen_names:
            add_problem(problems, location, "skill name must be non-empty and unique")
            continue
        seen_names.add(name)
        if relative != name or "/" in relative or "\\" in relative:
            add_problem(problems, location, "public skill path must be its root-level skill name")
            continue
        registered_paths.add(relative)
        skill_root = ROOT / relative
        for filename in ("SKILL.md", "VERSION", "skill.capability.json"):
            if not (skill_root / filename).is_file():
                add_problem(problems, f"{relative}/{filename}", "required public skill file is missing")
        version_path = skill_root / "VERSION"
        if version_path.is_file():
            try:
                actual_version = read_text(version_path).strip()
            except (OSError, UnicodeError) as exc:
                add_problem(problems, f"{relative}/VERSION", f"cannot read version: {exc}")
            else:
                if actual_version != version:
                    add_problem(
                        problems,
                        f"{relative}/VERSION",
                        f"registry version {version!r} does not match file version {actual_version!r}",
                    )

    actual_public_paths = {
        path.name
        for path in ROOT.glob("wuyong-*")
        if path.is_dir() and (path / "SKILL.md").is_file()
    }
    if actual_public_paths != registered_paths:
        missing = sorted(registered_paths - actual_public_paths)
        extra = sorted(actual_public_paths - registered_paths)
        add_problem(
            problems,
            "wuyong-skill-versions.md",
            f"public skill path drift: missing={missing}, unregistered={extra}",
        )
    if seen_names != expected_names:
        add_problem(
            problems,
            "wuyong-skill-versions.md",
            "public registry names do not match canonical manifests: "
            f"missing={sorted(expected_names - seen_names)}, extra={sorted(seen_names - expected_names)}",
        )
    if "wuyong-optimize-test" in registered_paths or (ROOT / "wuyong-optimize-test" / "SKILL.md").exists():
        add_problem(problems, "wuyong-optimize-test", "Test Evidence must be internal, not a discoverable skill")
    return len(rows)


def audit_internal_modules(
    problems: list[dict[str, str]],
    warnings: list[dict[str, str]],
) -> int:
    registry_path = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"
    registry = load_json(registry_path, problems)
    rows = registry.get("modules")
    if not isinstance(rows, list):
        add_problem(problems, "wuyong-task-wizard/internal-modules/registry.json", "modules must be a list")
        return 0
    declared_count = registry.get("internal_module_count")
    if declared_count != EXPECTED_INTERNAL_MODULES:
        add_problem(
            problems,
            "wuyong-task-wizard/internal-modules/registry.json",
            f"internal_module_count must be {EXPECTED_INTERNAL_MODULES}, got {declared_count!r}",
        )
    if len(rows) != EXPECTED_INTERNAL_MODULES:
        add_problem(
            problems,
            "wuyong-task-wizard/internal-modules/registry.json",
            f"internal registry must contain {EXPECTED_INTERNAL_MODULES} modules, got {len(rows)}",
        )

    names: set[str] = set()
    for index, row in enumerate(rows):
        location = f"wuyong-task-wizard/internal-modules/registry.json:modules[{index}]"
        if not isinstance(row, dict):
            add_problem(problems, location, "module row must be an object")
            continue
        name = str(row.get("module_id") or "")
        if not name or name in names:
            add_problem(problems, location, "module_id must be non-empty and unique")
            continue
        names.add(name)
        if row.get("owner") != EXPECTED_PUBLIC_ENTRY:
            add_problem(problems, location, "module owner must be wuyong-task-wizard")
        if row.get("public_discoverable") is not False:
            add_problem(problems, location, "internal module must not be public discoverable")
        module_root = ROOT / "wuyong-task-wizard" / "internal-modules" / name
        for filename in ("MODULE.md", "VERSION", "module.capability.json"):
            if not (module_root / filename).is_file():
                add_problem(problems, f"{module_root.relative_to(ROOT).as_posix()}/{filename}", "required module file is missing")
        if (module_root / "SKILL.md").exists():
            add_problem(problems, module_root.relative_to(ROOT).as_posix(), "internal module must not contain SKILL.md")

    leaked = sorted(REMOVED_COGNITIVE_MODULES & names)
    if leaked:
        add_problem(problems, "wuyong-task-wizard/internal-modules/registry.json", f"removed modules remain registered: {leaked}")
    for name in sorted(REMOVED_COGNITIVE_MODULES):
        path = ROOT / "wuyong-task-wizard" / "internal-modules" / name
        if path.exists():
            add_problem(problems, path.relative_to(ROOT).as_posix(), "removed cognitive/provider module path still exists")
    return len(rows)


def require_markers(
    text: str,
    markers: Iterable[str],
    location: str,
    contract: str,
    problems: list[dict[str, str]],
    *,
    casefold: bool = False,
) -> None:
    haystack = text.casefold() if casefold else text
    for marker in markers:
        needle = marker.casefold() if casefold else marker
        if needle not in haystack:
            add_problem(problems, location, f"{contract} marker missing: {marker}")


def audit_wizard_contract(problems: list[dict[str, str]]) -> None:
    path = ROOT / "wuyong-task-wizard" / "SKILL.md"
    try:
        text = read_text(path)
    except (OSError, UnicodeError) as exc:
        add_problem(problems, "wuyong-task-wizard/SKILL.md", f"cannot read Wizard contract: {exc}")
        return
    line_count = len(text.splitlines())
    if line_count > EXPECTED_WIZARD_MAX_LINES:
        add_problem(
            problems,
            "wuyong-task-wizard/SKILL.md",
            f"Wizard exceeds {EXPECTED_WIZARD_MAX_LINES} lines: {line_count}",
        )
    require_markers(
        text,
        (
            "minimum_model_class: strong-agentic-coding-model",
            "gpt-5.6-sol",
            "stronger-successor-models",
            "default_execution: direct",
            "managed_runtime_only_when_needed: true",
            "default_user_interactions: 0",
            "scope_lock_required_for_writes: true",
            "high_risk_policy_gate: true",
            "completion_authority: verification_gate",
            "publish_requires_explicit_authorization: true",
            "startup_references_loaded: 0",
            "runtime_modules_loaded: 0",
            "runtime_artifacts_created: wizard-session-pair-if-available",
            "wizard_session_retention: 3",
        ),
        "wuyong-task-wizard/SKILL.md",
        "strong-model minimal contract",
        problems,
    )
    require_markers(
        text,
        REQUIRED_WIZARD_RESPONSIBILITIES,
        "wuyong-task-wizard/SKILL.md",
        "six-responsibility",
        problems,
    )
    delegation_path = ROOT / "wuyong-task-wizard" / "references" / "temporary-delegation.md"
    try:
        delegation_text = read_text(delegation_path)
    except (OSError, UnicodeError) as exc:
        add_problem(problems, "wuyong-task-wizard/references/temporary-delegation.md", f"cannot read delegation contract: {exc}")
        delegation_text = ""
    require_markers(
        delegation_text,
        (
            "不创建 task id、额外 session、Managed",
            "multi-agent",
            "Blocking readonly helper 也应尽早 spawn",
            "其他 Readonly helper 默认 non-blocking",
            "冲突只串行相关 writer",
            "Host unknown",
            "Worker 不写 Maps，不 commit/push/publish",
            "self-report 不是完成证据",
            "speedup 为 `unverified`",
        ),
        "wuyong-task-wizard/references/temporary-delegation.md",
        "conditional delegation boundary",
        problems,
    )
    for status in VERIFICATION_STATUSES:
        if status not in text:
            add_problem(problems, "wuyong-task-wizard/SKILL.md", f"verification status missing: {status}")

def audit_runtime_tools(problems: list[dict[str, str]]) -> None:
    test_evidence_root = ROOT / "wuyong-task-wizard" / "internal-runtime" / "test-evidence"
    for relative in ("test_evidence.py", "selftest.py"):
        if not (test_evidence_root / relative).is_file():
            add_problem(
                problems,
                f"wuyong-task-wizard/internal-runtime/test-evidence/{relative}",
                "internal Test Evidence tool is missing",
            )
    verification_root = ROOT / "wuyong-task-wizard" / "internal-runtime" / "verification"
    for relative in ("README.md", "verification-evidence.schema.json", "verification-evidence-template.json"):
        if not (verification_root / relative).is_file():
            add_problem(
                problems,
                f"wuyong-task-wizard/internal-runtime/verification/{relative}",
                "verification runtime contract is missing",
            )
    if not (ROOT / "scripts" / "verification_gate.py").is_file():
        add_problem(problems, "scripts/verification_gate.py", "deterministic Verification Gate is missing")

    foundation_root = ROOT / "wuyong-task-wizard" / "internal-runtime" / "foundation" / "assets" / "runtime"
    for relative in (
        "foundationctl.py",
        "runtime_core.py",
        "spawn_driver.py",
        "agent_result_cache.py",
        "runner_primitives.py",
        "worktree_adapter.py",
    ):
        if not (foundation_root / relative).is_file():
            add_problem(
                problems,
                f"wuyong-task-wizard/internal-runtime/foundation/assets/runtime/{relative}",
                "deterministic runtime foundation file is missing",
            )
    workflow_path = ROOT / "wuyong-workflow-runtime" / "SKILL.md"
    workflow_capability_path = ROOT / "wuyong-workflow-runtime" / "skill.capability.json"
    workflow_capability = load_json(workflow_capability_path, problems)
    delegation_gate = (
        workflow_capability.get("scheduling", {}).get("delegation_decision_gate", {})
        if isinstance(workflow_capability.get("scheduling"), dict)
        else {}
    )
    if not isinstance(delegation_gate, dict):
        delegation_gate = {}
    if delegation_gate.get("default_without_real_delegation") != "single_agent_fallback":
        add_problem(
            problems,
            workflow_capability_path.relative_to(ROOT).as_posix(),
            "delegation_decision_gate.default_without_real_delegation must be single_agent_fallback",
        )
    if delegation_gate.get("worker_result_is_completion_evidence") is not False:
        add_problem(
            problems,
            workflow_capability_path.relative_to(ROOT).as_posix(),
            "delegation_decision_gate.worker_result_is_completion_evidence must be false",
        )
    for path, markers, contract in (
        (
            workflow_path,
            (
                "Managed Workflow",
                "Direct Execution",
                "max_iterations: 10",
                "same_failure_limit: 3",
                "no_progress_limit: 2",
                "failure fingerprint",
                "unknown-outcome reconciliation",
                "artifact links",
                "Worker",
                "不是完成证据",
            ),
            "workflow recovery",
        ),
    ):
        location = path.relative_to(ROOT).as_posix()
        try:
            text = read_text(path)
        except (OSError, UnicodeError) as exc:
            add_problem(problems, location, f"cannot read {contract}: {exc}")
            continue
        require_markers(text, markers, location, contract, problems, casefold=True)


def compact_tail(text: str, limit: int = 1800) -> str:
    normalized = text.replace("\r\n", "\n").strip()
    return normalized[-limit:]


def run_command(name: str, argv: list[str], timeout: int = 180) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            argv,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "status": "FAIL",
            "name": name,
            "command": argv,
            "exit_code": None,
            "stdout_tail": compact_tail(exc.stdout or ""),
            "stderr_tail": f"timeout after {timeout}s",
        }
    return {
        "status": "PASS" if completed.returncode == 0 else "FAIL",
        "name": name,
        "command": argv,
        "exit_code": completed.returncode,
        "stdout_tail": compact_tail(completed.stdout),
        "stderr_tail": compact_tail(completed.stderr),
    }


def record_check(
    audit: dict[str, Any],
    key: str,
    result: dict[str, Any],
    location: str,
) -> None:
    audit[key] = result
    if result.get("status") != "PASS":
        detail = result.get("stderr_tail") or result.get("stdout_tail") or "check failed"
        add_problem(audit["problems"], location, f"{key} failed: {detail}")


def run_residual_guard(audit: dict[str, Any]) -> None:
    result = run_command(
        "strong_model_residual_guard",
        [sys.executable, "scripts/run_strong_model_wizard_residual_selftest.py.source"],
        timeout=120,
    )
    record_check(audit, "strong_model_residual_guard", result, "scripts/run_strong_model_wizard_residual_selftest.py.source")


def optional_check_specs(args: argparse.Namespace) -> list[tuple[str, list[str], str]]:
    specs: list[tuple[str, list[str], str]] = []
    mapping = (
        ("include_task_wizard_selftest", "task_wizard_selftest", ["scripts/run_task_wizard_selftest.py"]),
        ("include_task_context_selftest", "task_context_selftest", ["scripts/run_task_context_selftest.py"]),
        ("include_trigger_eval", "trigger_eval_selftest", ["scripts/run_trigger_eval_selftest.py"]),
        (
            "include_routing_consistency",
            "routing_consistency_selftest",
            ["scripts/run_routing_consistency_selftest.py.source"],
        ),
        ("include_consolidation", "gpt56_consolidation_selftest", ["scripts/run_gpt56_skill_consolidation_selftest.py"]),
    )
    for flag, key, argv in mapping:
        if getattr(args, flag):
            specs.append((key, [sys.executable, *argv], argv[0]))
    return specs


def run_capability_checks(audit: dict[str, Any]) -> None:
    for key, argv in (
        (
            "capability_validate",
            [
                sys.executable,
                "scripts/validate_skill_capabilities_source_adapter.py.source",
            ],
        ),
        (
            "capability_registry",
            [
                sys.executable,
                "scripts/build_skill_capability_registry_source_adapter.py.source",
                "--check",
            ],
        ),
    ):
        result = run_command(key, argv, timeout=180)
        record_check(audit, key, result, argv[1])


def run_all_checks_compat(audit: dict[str, Any]) -> None:
    scripts_dir = ROOT / "scripts"
    sys.path.insert(0, str(scripts_dir))
    try:
        from run_all_checks_effective_protected import effective_runner_session

        with effective_runner_session() as runner:
            result = runner.run_checks(
                include_install=False,
                include_composite_audit=False,
                mode="quick",
            )
    except Exception as exc:  # noqa: BLE001 - the optional aggregate must be evidence-backed.
        result = {
            "status": "FAIL",
            "summary": {"passed": 0, "failed": 1},
            "problems": [str(exc)],
        }
    finally:
        try:
            sys.path.remove(str(scripts_dir))
        except ValueError:
            pass
    audit["all_checks"] = result
    if result.get("status") != "PASS":
        add_problem(
            audit["problems"],
            "scripts/run_all_checks_effective_protected.py",
            "include-all-checks aggregate failed",
        )


def build_audit(args: argparse.Namespace) -> dict[str, Any]:
    problems: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    public_registry = load_public_registry(problems)
    public_manifests = canonical_public_skill_manifests(problems)
    checked_public = audit_public_skills(
        public_registry, public_manifests, problems, warnings
    )
    checked_modules = audit_internal_modules(problems, warnings)
    audit_wizard_contract(problems)
    audit_runtime_tools(problems)
    audit: dict[str, Any] = {
        "status": "PASS",
        "architecture": "strong-model-wizard-core",
        "checked_skills_count": checked_public,
        "checked_internal_module_count": checked_modules,
        "problems": problems,
        "warnings": warnings,
    }
    run_residual_guard(audit)
    if args.include_capability_metadata:
        run_capability_checks(audit)
    for key, argv, location in optional_check_specs(args):
        record_check(audit, key, run_command(key, argv), location)
    if args.include_all_checks:
        run_all_checks_compat(audit)
    audit["status"] = "FAIL" if audit["problems"] else "PASS"
    return audit


def print_text(audit: dict[str, Any]) -> None:
    print(audit["status"])
    print(f"architecture: {audit['architecture']}")
    print(f"checked public skills: {audit['checked_skills_count']}")
    print(f"checked internal modules: {audit['checked_internal_module_count']}")
    optional_keys = sorted(
        key
        for key, value in audit.items()
        if isinstance(value, dict) and "status" in value
    )
    for key in optional_keys:
        print(f"{key}: {audit[key].get('status')}")
    print("problems:")
    if audit["problems"]:
        for item in audit["problems"]:
            print(f"- [{item['severity']}] {item['location']}: {item['message']}")
    else:
        print("(none)")
    print("warnings:")
    if audit["warnings"]:
        for item in audit["warnings"]:
            print(f"- [{item['severity']}] {item['location']}: {item['message']}")
    else:
        print("(none)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit the local Wuyong strong-model skill architecture")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--include-task-wizard-selftest", action="store_true")
    parser.add_argument("--include-task-context-selftest", action="store_true")
    parser.add_argument("--include-capability-metadata", action="store_true")
    parser.add_argument("--include-trigger-eval", action="store_true")
    parser.add_argument("--include-routing-consistency", action="store_true")
    parser.add_argument("--include-consolidation", action="store_true")
    parser.add_argument("--include-all-checks", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    audit = build_audit(args)
    if args.format == "json":
        print(json.dumps(audit, ensure_ascii=False, indent=2))
    else:
        print_text(audit)
    return 0 if audit["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
