#!/usr/bin/env python3
"""Check no-menu routing matrix, coverage docs, and capability registry consistency."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from skill_capability_lib import CAPABILITY_REGISTRY, ROOT, read_text, registered_name_set, scan_skill_names_in_text, stable_json


ROUTE_TEMPLATES = (
    "healthcheck",
    "bugfix",
    "code-analysis",
    "small-task",
    "large-playdown",
    "takeover",
)
LEGACY_BRANCH_LABELS = (
    "\u5065\u5eb7\u68c0\u67e5",
    "\u4fee bug",
    "\u5206\u6790\u4ee3\u7801",
    "\u5f00\u53d1\u5c0f\u9879\u76ee / \u5c0f\u4efb\u52a1",
    "\u5f00\u53d1\u5927\u9879\u76ee / \u957f\u4efb\u52a1",
    "\u627f\u63a5\u5df2\u6709 Codex / \u65e0\u4e0a\u4e0b\u6587\u4efb\u52a1",
)
REMOVED_BRANCHES = (
    "\u521b\u5efa agent \u53cb\u597d\u7684\u65b0\u9879\u76ee",
    "\u63d0\u4ea4\u5e76 push \u5f53\u524d\u5de5\u7a0b\u4e0e\u77e5\u8bc6\u5e93",
)
INTERNAL_MODULE_REGISTRY = Path("wuyong-task-wizard/internal-modules/registry.json")
ROOT_ROUTING_DOCS = (
    Path("README.md"),
    Path("AGENTS.md"),
    Path("WUYONG_SKILL_CLUSTER.md"),
)
FORBIDDEN_ROOT_MENU_MARKERS = (
    "\u0036 \u9879\u4e3b\u83dc\u5355",
    "\u516d\u9879\u4e3b\u83dc\u5355",
    "fixed at six items",
    "public main menu has six items",
    "public main menu is fixed at six items",
    "default public menu exactly 6",
    "public menu exactly 6",
)


def load_capability_registry(root: Path) -> dict[str, Any]:
    return json.loads(read_text(root / CAPABILITY_REGISTRY))


def load_internal_module_names(root: Path) -> set[str]:
    path = root / INTERNAL_MODULE_REGISTRY
    if not path.exists():
        return set()
    try:
        registry = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return set()
    modules = registry.get("modules", [])
    if not isinstance(modules, list):
        return set()
    return {
        str(module.get("module_id"))
        for module in modules
        if isinstance(module, dict) and module.get("module_id")
    }


def route_template_rows(routing_text: str) -> dict[str, str]:
    rows: dict[str, str] = {}
    for line in routing_text.splitlines():
        for route in ROUTE_TEMPLATES:
            if line.startswith(f"| `{route}` |"):
                rows[route] = line
    return rows


def run_selftest(root: Path = ROOT) -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    registry_path = root / CAPABILITY_REGISTRY
    if not registry_path.exists():
        problems.append(f"{CAPABILITY_REGISTRY} is missing; run build_skill_capability_registry.py first")
        capability_registry: dict[str, Any] = {"skills": []}
    else:
        try:
            capability_registry = load_capability_registry(root)
        except Exception as exc:  # noqa: BLE001 - selftest boundary.
            problems.append(f"{CAPABILITY_REGISTRY} is not parseable JSON: {exc}")
            capability_registry = {"skills": []}
    registry_names = {str(item.get("name") or "") for item in capability_registry.get("skills", [])}
    if not registry_names:
        registry_names = registered_name_set(root)
    allowed_internal_module_names = load_internal_module_names(root)

    routing_path = root / "wuyong-task-wizard" / "references" / "routing-matrix.md"
    coverage_path = root / "wuyong-task-wizard" / "references" / "internal-skill-coverage.md"
    wizard_path = root / "wuyong-task-wizard" / "SKILL.md"
    prompt_path = root / "prompt-packs" / "task-wizard.md"
    template_path = root / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md"
    workflow_capability_path = root / "wuyong-workflow-runtime" / "skill.capability.json"
    workflow_integration_path = root / "wuyong-workflow-runtime" / "references" / "wizard-integration.md"
    runtime_contract_path = root / "wuyong-workflow-runtime" / "references" / "runtime-contract.md"

    required_paths = (
        routing_path,
        coverage_path,
        wizard_path,
        prompt_path,
        template_path,
        workflow_capability_path,
        workflow_integration_path,
        runtime_contract_path,
    )
    for path in (*required_paths, *(root / rel for rel in ROOT_ROUTING_DOCS)):
        if not path.exists():
            problems.append(f"missing file: {path.relative_to(root).as_posix()}")
    if problems:
        return {"status": "FAIL", "problems": problems, "warnings": warnings}

    routing = read_text(routing_path)
    coverage = read_text(coverage_path)
    wizard = read_text(wizard_path)
    prompt = read_text(prompt_path)
    template = read_text(template_path)
    workflow_integration = read_text(workflow_integration_path)
    runtime_contract = read_text(runtime_contract_path)
    root_doc_texts = {
        rel.as_posix(): read_text(root / rel)
        for rel in ROOT_ROUTING_DOCS
    }
    try:
        workflow_capability = json.loads(read_text(workflow_capability_path))
    except Exception as exc:  # noqa: BLE001 - selftest boundary.
        problems.append(f"wuyong-workflow-runtime/skill.capability.json is not parseable JSON: {exc}")
        workflow_capability = {}

    for name in sorted(scan_skill_names_in_text(routing) - registry_names - allowed_internal_module_names):
        problems.append(f"routing matrix references unregistered skill: {name}")

    rows = route_template_rows(routing)
    for route in ROUTE_TEMPLATES:
        row = rows.get(route)
        if not row:
            problems.append(f"routing matrix missing route template row: {route}")
            continue
        if "slice" not in row.lower():
            problems.append(f"{route}: route template row must include slice template")
    for branch in LEGACY_BRANCH_LABELS + REMOVED_BRANCHES:
        if any(line.startswith(f"| {branch} |") for line in routing.splitlines()):
            problems.append(f"routing matrix must not expose public menu branch row: {branch}")

    combined = routing + wizard + prompt + template + workflow_integration + runtime_contract
    for marker in (
        "public menu removed",
        "public_menu_count: 0",
        "Instruction Analysis",
        "Playdown Decomposition Gate",
        "required_route_skills",
        "Workflow Admission / Control",
        "continuous_refill",
        "wuyong-workflow-runtime",
        "wuyong-task-playdown",
        "wuyong-habit",
        "superpowers",
    ):
        if marker not in combined:
            problems.append(f"task wizard docs missing no-menu marker: {marker}")
    if "Default Workflow Runtime / Playdown Decomposition Gate" not in routing:
        problems.append("routing matrix must define Default Workflow Runtime / Playdown Decomposition Gate")
    expected_default_fields = (
        "instruction_summary",
        "route",
        "workflow_control_decision",
        "current_slice",
        "delegation_summary",
        "verification_decision",
        "result_or_next_decision",
    )
    default_field_lines = tuple(
        match.group(1)
        for line in template.splitlines()
        if (match := re.fullmatch(r"([a-z][a-z0-9_]*):", line))
    )
    if default_field_lines != expected_default_fields:
        problems.append(
            "task wizard template must expose the exact seven-field default envelope in order: "
            f"expected={expected_default_fields!r}, actual={default_field_lines!r}"
        )
    if "`workflow_control_gate_status=pending-admission`" not in template:
        problems.append("task wizard template must expose workflow_control_gate_status=pending-admission")
    legacy_default_fields = {
        "default_workflow_playdown_decomposition_gate",
        "default_concurrency_controller",
    }
    if legacy_default_fields & set(default_field_lines):
        problems.append("legacy workflow/concurrency controls must not remain default top-level fields")
    if "嵌套内容" not in template or "Habit/Delegation" not in template:
        problems.append("detailed workflow and concurrency controls must be described as nested ledger content")
    for forbidden in (
        "default public menu exactly 6",
        "public menu exactly 6",
        "selected_menu_item: one of 1-6",
        "six-menu-preserving-workflow-route",
    ):
        if forbidden in combined:
            problems.append(f"task wizard docs retain forbidden legacy menu marker: {forbidden}")
    if "explicit optional gate" not in combined:
        problems.append("task wizard docs must describe scaffold/publish as explicit optional gate")
    root_doc_combined = "\n".join(root_doc_texts.values())
    if "\u4e0d\u663e\u793a\u56fa\u5b9a\u83dc\u5355" not in root_doc_combined and "no-menu" not in root_doc_combined:
        problems.append("root docs must describe no-menu task-wizard behavior")
    for rel, doc_text in root_doc_texts.items():
        for lineno, line in enumerate(doc_text.splitlines(), start=1):
            for marker in FORBIDDEN_ROOT_MENU_MARKERS:
                if marker in line:
                    problems.append(f"{rel}:{lineno}: root docs retain active legacy menu marker: {marker}")

    workflow_runtime_routing = workflow_capability.get("routing", {}) if isinstance(workflow_capability, dict) else {}
    workflow_runtime_runtime = workflow_capability.get("runtime", {}) if isinstance(workflow_capability, dict) else {}
    if workflow_runtime_routing.get("public_menu_visible") is not False:
        problems.append("wuyong-workflow-runtime must not become a public task-wizard menu item")
    if "workflow-runtime" not in wizard:
        problems.append("task wizard docs must include workflow-runtime route control")
    if "selected_route_source" not in combined or "not_applicable_menu_removed" not in combined:
        problems.append("task wizard docs must replace selected_menu_branch routing with selected_route_source/no-menu status")
    declared_bridge_commands = set(workflow_runtime_runtime.get("supported_wizard_bridge_commands", []))
    required_bridge_commands = {
        "classify-route",
        "recommend-pattern",
        "build-wizard-route-packet",
        "compile-from-wizard",
        "resume-from-wizard",
    }
    if not required_bridge_commands <= declared_bridge_commands:
        problems.append(f"workflow runtime capability missing wizard bridge commands: {sorted(required_bridge_commands - declared_bridge_commands)}")
    if "workflow_wizard_bridge.py" not in workflow_integration:
        problems.append("task wizard docs must describe workflow_wizard_bridge.py route helper")
    if "branch_inference_status" not in workflow_integration:
        problems.append("task wizard docs must describe workflow route branch_inference_status")
    if "\u53ea\u6709 active Slice Contract \u53ef\u7528\u540e\u624d\u542f\u7528" not in workflow_integration:
        problems.append("workflow route skills must be lazy-loaded only after active Slice Contract exists")
    required_current_features = {
        "admission-before-artifact",
        "control-only-no-runtime-artifact",
        "required-executable-route-admission-control",
        "public-workflow-modifier",
        "canonical-habit-profile-authority",
        "implicit-auto-profile-resolution",
        "artifact-root-only",
        "verification-gate-completion-authority",
    }
    declared_current_features = set(workflow_runtime_runtime.get("current_features", []))
    if not required_current_features <= declared_current_features:
        problems.append(f"workflow runtime capability missing current feature markers: {sorted(required_current_features - declared_current_features)}")
    completion_boundary = workflow_integration + runtime_contract
    if "route packet" not in completion_boundary or "\u4e0d\u80fd\u66ff\u4ee3 Verification Gate" not in completion_boundary:
        problems.append("task wizard docs must state route/resume/checkpoint packets are not Verification Gate")

    large_row = rows.get("large-playdown", "")
    if "plan-only" not in large_row or "formal execution before approval" not in large_row:
        problems.append("large/playdown route must default to plan-only and block formal execution before approval")
    large_section = re.search(r"## Large Playdown Route([\s\S]*?)(?:\n## |\Z)", routing)
    if not large_section or "plan-only" not in large_section.group(1) or "current active slice" not in large_section.group(1):
        problems.append("large/playdown route must mention plan-only plus active-slice parallel work")

    coverage_names = scan_skill_names_in_text(coverage)
    for name in sorted(coverage_names - registry_names - allowed_internal_module_names):
        problems.append(f"internal skill coverage references unregistered skill: {name}")
    if "wuyong-habit" not in coverage + wizard + prompt:
        problems.append("internal skill coverage or wizard docs must include canonical wuyong-habit")
    if "wuyong-workflow-runtime" not in combined:
        problems.append("wizard docs must include required workflow runtime control")
    if "wuyong-task-playdown" not in combined:
        problems.append("wizard docs must include playdown serialization route")

    return {"status": "PASS" if not problems else "FAIL", "problems": problems, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run routing consistency selftest")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
        for problem in result["problems"]:
            print(f"- {problem}")
        if result["warnings"]:
            print("warnings:")
            for warning in result["warnings"]:
                print(f"- {warning}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
