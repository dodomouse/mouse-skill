#!/usr/bin/env python3
"""Release readiness checks for the current workflow runtime contract.

Marker: workflow-runtime-release-readiness.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_DIR = ROOT / "wuyong-workflow-runtime"
EXPECTED_VERSION = "1.5"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(read_text(path))


def parse_version_registry(path: Path) -> dict[str, Any]:
    text = read_text(path)
    match = re.search(r"```json\n(.*?)\n```", text, re.S)
    if not match:
        raise ValueError("version registry fenced JSON block missing")
    payload = json.loads(match.group(1))
    if not isinstance(payload, dict):
        raise ValueError("version registry JSON must be an object")
    return payload


def add_check(checks: list[dict[str, Any]], problems: list[str], name: str, passed: bool, detail: str = "") -> None:
    checks.append({"name": name, "status": "PASS" if passed else "FAIL", "detail": detail})
    if not passed:
        problems.append(f"{name}: {detail or 'failed'}")


def command_help_ok(script: Path, command: str) -> tuple[bool, str]:
    proc = subprocess.run(
        [sys.executable, str(script), command, "--help"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode == 0:
        return True, ""
    return False, proc.stderr.strip()


def forbidden_project_name_matches(root: Path) -> list[str]:
    terms = ("Open" + "Test", "open" + "test", "OPEN" + "_TEST", "open" + "-test")
    pattern = re.compile("|".join(re.escape(term) for term in terms))
    excluded_dirs = {".git", "__pycache__", "codex_artifact", "codex_context"}
    matches: list[str] = []
    for path in root.rglob("*"):
        if any(part in excluded_dirs for part in path.relative_to(root).parts):
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if pattern.search(text):
            matches.append(rel)
    return matches


def generated_context_artifacts(root: Path) -> list[str]:
    context_root = root / "codex_context"
    if not context_root.exists():
        return []
    foundation_code_root = context_root / "wuyong-runtime-foundation"
    foundation_source_root = root / "wuyong-task-wizard" / "internal-modules" / "wuyong-runtime-foundation"
    generated_markers = (
        "wizard_workflow_route_packet",
        "workflow-contract",
        "workflow-state",
        "host_delegation_packet",
        "result_intake_manifest",
        "worker-result",
        "verifier-result",
        "raw",
        "transcript",
    )
    matches: list[str] = []
    for path in context_root.rglob("*"):
        try:
            foundation_relative = path.relative_to(foundation_code_root)
        except ValueError:
            foundation_relative = None
        is_static_foundation_source = (
            foundation_relative is not None
            and foundation_relative.parts
            and foundation_relative.parts[0] in {"schemas", "selftests", "templates"}
            and (foundation_source_root / foundation_relative).is_file()
            and path.is_file()
            and path.read_text(encoding="utf-8") == (foundation_source_root / foundation_relative).read_text(encoding="utf-8")
        )
        if is_static_foundation_source:
            continue
        if path.is_file() and any(marker in path.name for marker in generated_markers):
            matches.append(path.relative_to(root).as_posix())
    return matches


def verified_completion_fixtures(root: Path) -> list[str]:
    matches: list[str] = []
    for path in (root / "wuyong-workflow-runtime" / "selftests").glob("*.json"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if '"verified_completion": true' in text:
            matches.append(path.relative_to(root).as_posix())
    return matches


def run_release_readiness(root: Path = ROOT) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    problems: list[str] = []
    warnings: list[str] = []

    version = read_text(root / "wuyong-workflow-runtime" / "VERSION").strip()
    version_detail = f"expected={EXPECTED_VERSION} actual={version}"
    add_check(checks, problems, "version-file-current", version == EXPECTED_VERSION, version_detail)

    registry = parse_version_registry(root / "wuyong-skill-versions.md")
    registry_version = ""
    for skill_item in registry.get("skills", []):
        if isinstance(skill_item, dict) and skill_item.get("name") == "wuyong-workflow-runtime":
            registry_version = str(skill_item.get("version", ""))
            break
    registry_detail = f"expected={EXPECTED_VERSION} actual={registry_version}"
    add_check(checks, problems, "version-registry-current", registry_version == EXPECTED_VERSION, registry_detail)

    capability_path = root / "wuyong-workflow-runtime" / "skill.capability.json"
    capability = load_json(capability_path)
    runtime = capability.get("runtime", {})
    routing = capability.get("routing", {})
    skill = capability.get("skill", {})
    direct_activation = routing.get("direct_activation", {})
    capability_version = str(skill.get("version", ""))
    capability_detail = f"expected={EXPECTED_VERSION} actual={capability_version}"
    add_check(checks, problems, "capability-skill-version-current", capability_version == EXPECTED_VERSION, capability_detail)
    add_check(checks, problems, "capability-discoverable-true", skill.get("discoverable") is True, str(skill.get("discoverable")))
    add_check(checks, problems, "capability-public-entry-false", skill.get("public_entry") is False, str(skill.get("public_entry")))
    add_check(checks, problems, "capability-public-menu-hidden", routing.get("public_menu_visible") is False, str(routing.get("public_menu_visible")))
    add_check(checks, problems, "capability-public-modifier-true", routing.get("public_modifier") is True, str(routing.get("public_modifier")))
    add_check(checks, problems, "capability-direct-activation-allowed", direct_activation.get("allowed") is True, str(direct_activation.get("allowed")))
    add_check(
        checks,
        problems,
        "capability-normalization-target-current",
        direct_activation.get("normalization_target") == "task-wizard+route_modifier=workflow-runtime",
        str(direct_activation.get("normalization_target", "")),
    )

    helper_fields = {
        "workflow_wizard_bridge": runtime.get("workflow_wizard_bridge", ""),
        "workflow_pattern_compiler": runtime.get("workflow_pattern_compiler", ""),
        "workflow_orchestrator": runtime.get("workflow_orchestrator", ""),
        "workflowd": runtime.get("workflowd", ""),
        "auto_agent_driver": runtime.get("auto_agent_driver", ""),
    }
    helper_paths: dict[str, Path] = {}
    for field, value in helper_fields.items():
        path = root / str(value)
        helper_paths[field] = path
        add_check(checks, problems, f"{field}-path-exists", bool(value) and path.exists(), str(value))

    command_groups = (
        ("compiler", helper_paths["workflow_pattern_compiler"], runtime.get("supported_compiler_commands", [])),
        ("orchestrator", helper_paths["workflow_orchestrator"], runtime.get("supported_orchestration_commands", [])),
        ("wizard-bridge", helper_paths["workflow_wizard_bridge"], runtime.get("supported_wizard_bridge_commands", [])),
    )
    for group, script, commands in command_groups:
        for command in commands:
            ok, detail = command_help_ok(script, str(command))
            add_check(checks, problems, f"{group}-{command}-help", ok, detail)
    for command in ("start", "run-once", "status", "stop", "tick", "attach"):
        ok, detail = command_help_ok(helper_paths["workflowd"], command)
        add_check(checks, problems, f"workflowd-{command}-help", ok, detail)
    ok, detail = command_help_ok(helper_paths["auto_agent_driver"], "run-prompt")
    add_check(checks, problems, "auto-agent-driver-run-prompt-help", ok, detail)

    orchestrator_commands = set(runtime.get("supported_orchestration_commands", []))
    required_orchestrator = {"auto-run", "start-background-runtime", "stop-background-runtime", "background-runtime-status"}
    add_check(checks, problems, "capability-orchestrator-commands", required_orchestrator <= orchestrator_commands, ", ".join(sorted(required_orchestrator - orchestrator_commands)))
    bridge_commands = set(runtime.get("supported_wizard_bridge_commands", []))
    required_bridge = {"admit-route", "compile-from-wizard", "resume-from-wizard"}
    add_check(checks, problems, "capability-bridge-commands", required_bridge <= bridge_commands, ", ".join(sorted(required_bridge - bridge_commands)))
    required_current_features = {
        "admission-before-artifact",
        "control-only-no-runtime-artifact",
        "direct-execution-bypasses-workflow-admission",
        "public-workflow-modifier",
        "canonical-habit-profile-authority",
        "implicit-auto-profile-resolution",
        "artifact-root-only",
        "verification-gate-completion-authority",
    }
    features = set(runtime.get("current_features", []))
    add_check(checks, problems, "capability-current-features", required_current_features <= features, ", ".join(sorted(required_current_features - features)))

    wizard_text = read_text(root / "wuyong-task-wizard" / "SKILL.md")
    required_wizard_markers = (
        "## Direct Execution：默认路径",
        "## Managed Workflow：按需路径",
        "不要求 Workflow Admission",
        "Managed Workflow 才运行 Workflow Admission / Control",
        "completion_authority: Verification Gate",
    )
    missing_wizard_markers = [marker for marker in required_wizard_markers if marker not in wizard_text]
    add_check(checks, problems, "wizard-current-workflow-admission-contract", not missing_wizard_markers, ", ".join(missing_wizard_markers))
    add_check(
        checks,
        problems,
        "wizard-no-menu-routing-record",
        "selected_route_source" in wizard_text and "not_applicable_menu_removed" in wizard_text,
        "",
    )
    legacy_menu_markers = (
        "\u5065\u5eb7\u68c0\u67e5",
        "\u4fee bug",
        "\u5206\u6790\u4ee3\u7801",
        "\u5f00\u53d1\u5c0f\u9879\u76ee",
        "\u5f00\u53d1\u5927\u9879\u76ee",
        "\u627f\u63a5",
    )
    legacy_menu_rows = [
        marker
        for marker in legacy_menu_markers
        if re.search(rf"^[1-6]\. {re.escape(marker)}", wizard_text, re.M)
    ]
    add_check(checks, problems, "wizard-no-public-menu-items", not legacy_menu_rows and "public_menu_count: 0" in wizard_text, ",".join(legacy_menu_rows))

    workflow_text = read_text(root / "wuyong-workflow-runtime" / "SKILL.md")
    required_modifier_markers = (
        "normalization_target: task-wizard+route_modifier=workflow-runtime",
        "public_entry: false",
        "public_modifier: true",
        "no-runtime-artifact",
        "habit_profile_authority: wuyong-habit",
        "artifact-root-only",
        "completion_authority: Verification Gate",
    )
    missing_modifier_markers = [marker for marker in required_modifier_markers if marker not in workflow_text]
    add_check(checks, problems, "workflow-public-modifier-current-contract", not missing_modifier_markers, ", ".join(missing_modifier_markers))

    semantics_proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "run_forced_workflow_semantics_selftest.py")],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    semantics_detail = semantics_proc.stderr.strip() or semantics_proc.stdout[-1000:].strip()
    add_check(checks, problems, "workflow-admission-behavior-matrix", semantics_proc.returncode == 0, semantics_detail)

    cluster_text = read_text(root / "WUYONG_SKILL_CLUSTER.md")
    required_cluster_markers = (
        "普通任务使用 native Codex Direct Execution",
        "Direct Execution does not load it",
        "Verification Gate",
    )
    missing_cluster = [marker for marker in required_cluster_markers if marker not in cluster_text]
    add_check(checks, problems, "cluster-current-workflow-boundary", not missing_cluster, ", ".join(missing_cluster))

    workflowd_text = read_text(helper_paths["workflowd"])
    workflowd_required = ("runtime_root / \"workflowd\"", "workflowd-state.json", "artifact-root-only")
    missing_workflowd = [marker for marker in workflowd_required if marker not in workflowd_text]
    add_check(checks, problems, "workflowd-project-local-state", not missing_workflowd, ", ".join(missing_workflowd))
    forbidden_code_markers = ("http.server", "HTTPServer", "socketserver", "webbrowser", "tmux")
    code_marker_hits = [marker for marker in forbidden_code_markers if marker in workflowd_text]
    add_check(checks, problems, "workflowd-no-http-browser-tmux", not code_marker_hits, ", ".join(code_marker_hits))
    old_control_code_markers = ("broker console", "worker pool", "Supervisor Web UI")
    old_control_hits = [marker for marker in old_control_code_markers if marker in workflowd_text]
    add_check(checks, problems, "workflowd-no-old-supervisor-control-plane", not old_control_hits, ", ".join(old_control_hits))

    auto_driver_text = read_text(helper_paths["auto_agent_driver"])
    add_check(checks, problems, "auto-driver-no-fake-evidence", "host_capability_required" in auto_driver_text and "verified_completion" in auto_driver_text, "")
    compiler_text = read_text(helper_paths["workflow_pattern_compiler"])
    materializer_markers = (
        "materialize_executable_work_unit",
        "normalize_work_unit_bundle",
        "planner_work_units",
        "executable_work_units",
    )
    missing_materializer = [marker for marker in materializer_markers if marker not in compiler_text]
    add_check(checks, problems, "workflow-executable-materializer-markers", not missing_materializer, ", ".join(missing_materializer))
    orchestrator_text = read_text(helper_paths["workflow_orchestrator"])
    persistence_markers = (
        "executable_work_units_path",
        "planner_work_units_path",
        "runtime_execution_layer.executable_work_unit_count",
    )
    missing_persistence = [marker for marker in persistence_markers if marker not in orchestrator_text]
    add_check(checks, problems, "workflow-executable-persistence-markers", not missing_persistence, ", ".join(missing_persistence))

    forbidden_matches = forbidden_project_name_matches(root)
    add_check(checks, problems, "forbidden-project-name-grep", not forbidden_matches, ", ".join(forbidden_matches[:10]))

    context_artifacts = generated_context_artifacts(root)
    add_check(checks, problems, "no-generated-artifacts-in-codex-context", not context_artifacts, ", ".join(context_artifacts[:10]))

    verified_fixtures = verified_completion_fixtures(root)
    add_check(checks, problems, "no-verified-completion-fixtures", not verified_fixtures, ", ".join(verified_fixtures))

    return {
        "status": "FAIL" if problems else "PASS",
        "checks": checks,
        "problems": problems,
        "warnings": warnings,
    }


def main() -> int:
    result = run_release_readiness(ROOT)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
