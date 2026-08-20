#!/usr/bin/env python3
"""Check consolidated Wizard routing against executable registries."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wuyong_route_engine as route_engine  # noqa: E402
from wuyong_skill_sets import DISCOVERABLE_SKILLS, INTERNAL_MODULES  # noqa: E402


PUBLIC_SKILLS = {
    "wuyong-task-wizard",
    "wuyong-task-resume",
    "wuyong-code-map",
    "wuyong-business-map",
    "wuyong-business-knowledge",
    "wuyong-workflow-runtime",
}
INTERNAL_ROUTES = {
    "wuyong-chrome-access": {"explicit-chrome-access"},
    "wuyong-diagram-designer": {"diagram"},
    "wuyong-policy-enforcer": {"high-risk-policy", "publish"},
    "wuyong-verification-gate": {"verification", "high-risk-review", "publish"},
    "wuyong-task-context": {"managed-workflow", "project-resume", "resume"},
    "wuyong-task-init": {"project-init"},
    "wuyong-artifact-provenance": {
        "managed-artifact",
        "explicit-knowledge-proposal",
        "explicit-correction",
    },
    "wuyong-skill-maintenance": {"skill-maintenance", "version-audit"},
}
LEGACY_ALIASES = {
    "wuyong-habit-ultra",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-loop-task",
}
RETIRED_CONTROL_COMPONENTS = {
    "wuyong-operation-guardrails",
    "wuyong-ci-adapter",
    "wuyong-codereview",
    "wuyong-closeout-sync",
    "wuyong-context-budgeter",
    "wuyong-evidence-guardian",
    "wuyong-runtime-trace",
    "wuyong-task-playdown",
    "wuyong-slice-contract",
}


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def load_module(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_selftest(root: Path = ROOT) -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    wizard = root / "wuyong-task-wizard"
    registry_path = wizard / "internal-modules" / "registry.json"
    legacy_path = wizard / "internal-modules" / "legacy-invocation-map.json"
    root_parser = root / "scripts" / "parse_task_wizard_activation.py"
    packaged_parser = wizard / "scripts" / "parse_task_wizard_activation.py"
    root_route_source = root / "scripts" / "wuyong_route_engine.py.source"
    packaged_route_engine = wizard / "scripts" / "wuyong_route_engine.py"
    diagram_bridge = wizard / "scripts" / "diagram_activation_bridge.py"
    required = (
        wizard / "SKILL.md",
        registry_path,
        legacy_path,
        root_parser,
        packaged_parser,
        root / "scripts" / "wuyong_route_engine.py",
        root_route_source,
        packaged_route_engine,
        diagram_bridge,
    )
    for path in required:
        if not path.is_file():
            problems.append(f"missing routing source: {path.relative_to(root).as_posix()}")
    if problems:
        return {"status": "FAIL", "problems": problems, "warnings": warnings}

    if set(DISCOVERABLE_SKILLS) != PUBLIC_SKILLS:
        problems.append(f"discoverable skills mismatch: {sorted(DISCOVERABLE_SKILLS)}")
    if set(INTERNAL_MODULES) != set(INTERNAL_ROUTES):
        problems.append(f"internal modules mismatch: {sorted(INTERNAL_MODULES)}")

    registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    modules = {
        item.get("module_id"): item
        for item in registry.get("modules", [])
        if isinstance(item, dict)
    }
    if registry.get("internal_module_count") != len(INTERNAL_ROUTES):
        problems.append("internal_module_count does not match consolidated registry")
    for module_id, expected_routes in INTERNAL_ROUTES.items():
        record = modules.get(module_id)
        if record is None:
            problems.append(f"missing internal module: {module_id}")
            continue
        if set(record.get("routes", [])) != expected_routes:
            problems.append(f"{module_id}: route set mismatch")
        if record.get("public_discoverable") is not False:
            problems.append(f"{module_id}: internal module became publicly discoverable")
        for key in ("path", "entry", "capability"):
            relative = record.get(key)
            if not isinstance(relative, str) or not (root / relative).exists():
                problems.append(f"{module_id}: invalid {key}")

    retired = (LEGACY_ALIASES | RETIRED_CONTROL_COMPONENTS) & (
        set(DISCOVERABLE_SKILLS) | set(INTERNAL_MODULES)
    )
    if retired:
        problems.append(f"retired components remain routable: {sorted(retired)}")

    legacy = json.loads(legacy_path.read_text(encoding="utf-8-sig"))
    aliases = legacy.get("legacy_aliases", {})
    if not LEGACY_ALIASES <= set(aliases):
        problems.append("legacy alias map does not cover the four normalization aliases")
    if legacy.get("telemetry") != "none":
        problems.append("legacy normalization must be telemetry-free")
    if not legacy.get("deprecation", {}).get("review_after"):
        problems.append("legacy normalization lacks a removal review date")
    for alias in LEGACY_ALIASES:
        record = aliases.get(alias, {})
        if record.get("load_components") != []:
            problems.append(f"{alias}: alias must not load a retired component")
        if record.get("create_runtime_artifact") is not False:
            problems.append(f"{alias}: alias must not create an artifact during normalization")

    root_parser_source = root_parser.read_text(encoding="utf-8")
    packaged_source = packaged_parser.read_text(encoding="utf-8")
    if "_CANONICAL_PARSER" not in root_parser_source or "spec_from_file_location" not in root_parser_source:
        problems.append("repository activation parser does not delegate to the installable canonical parser")
    if "legacy-invocation-map.json" not in packaged_source or "internal-modules" not in packaged_source:
        problems.append("installable canonical parser does not resolve its skill-local legacy map")
    if "_ROOT_PARSER" in packaged_source:
        problems.append("installable canonical parser depends on repository-root scripts")
    if packaged_route_engine.read_bytes() != root_route_source.read_bytes():
        problems.append("installable route engine is not a byte-identical canonical projection")
    bridge_source = diagram_bridge.read_text(encoding="utf-8")
    if 'SCRIPT_ROOT / "wuyong_route_engine.py"' not in bridge_source:
        problems.append("diagram activation bridge does not use the installable route engine")
    if 'TARGET_MODULE_ID not in optional_modules' not in bridge_source:
        problems.append("diagram activation bridge does not consume route optional_modules")

    direct = route_engine.decide_route(task_intent="direct-task")
    if direct.get("execution_mode") != "direct-execution":
        problems.append("ordinary task did not use Direct Execution")
    if direct.get("required_route_skills") != [] or direct.get("optional_modules") != []:
        problems.append("ordinary task loaded runtime or optional modules")
    if direct.get("task_persistence_required") is not False:
        problems.append("ordinary task unexpectedly requires persistence")
    if direct.get("runtime_artifacts") != "none":
        problems.append("ordinary task unexpectedly creates runtime artifacts")
    if direct.get("startup_references_loaded") != 0:
        problems.append("ordinary task loads startup references")

    direct_parallel = route_engine.decide_route(
        user_text="分析登录问题，检查 API、service、数据库访问和对应测试。",
        real_subagent_available=True,
    )
    if direct_parallel.get("parallelization_preference") != "opportunistic-safe-fanout":
        problems.append("direct delegation did not select opportunistic fan-out")
    if direct_parallel.get("direct_temporary_delegation") is not True:
        problems.append("direct delegation was not exposed as temporary")
    if direct_parallel.get("workflow_control_required") is not False:
        problems.append("direct temporary delegation loaded workflow control")
    if direct_parallel.get("task_persistence_required") is not False:
        problems.append("direct temporary delegation loaded persistence")
    if direct_parallel.get("runtime_artifacts") != "none":
        problems.append("direct temporary delegation created runtime artifacts")

    managed = route_engine.decide_route(
        user_text="$wuyong-workflow-runtime",
        task_intent="workflow-runtime",
    )
    if managed.get("execution_mode") != "managed-workflow":
        problems.append("explicit workflow request was not admitted")
    if managed.get("required_route_skills") != ["wuyong-workflow-runtime"]:
        problems.append("explicit workflow request did not select the canonical runtime")
    if managed.get("runtime_artifacts") != "project-local-on-admission":
        problems.append("managed state must be created only after admission")

    return {
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
        for problem in result["problems"]:
            print(f"- {problem}")
        for warning in result["warnings"]:
            print(f"warning: {warning}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
