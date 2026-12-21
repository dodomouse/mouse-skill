#!/usr/bin/env python3
"""Validate consolidated public trigger metadata and legacy normalization."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

from skill_capability_lib import ROOT, iter_capabilities, stable_json


PUBLIC_INSTALLABLE_SKILLS = {
    "wuyong-image",
    "wuyong-vedio",
    "wuyong-voice",
    "wuyong-less-ai-tone",
    "wuyong-simplified-technical-chinese",
    "wuyong-task-wizard",
    "wuyong-task-resume",
    "wuyong-code-map",
    "wuyong-code-review",
    "wuyong-architecture",
    "wuyong-business-map",
    "wuyong-business-knowledge",
    "wuyong-workflow-runtime",
}
LEGACY_CASES = {
    "wuyong-habit-ultra": {
        "execution_preference": "parallel-independent",
        "parallelize_only_independent_work": True,
        "runtime": None,
    },
    "wuyong-habit-full": {
        "execution_preference": "managed-when-needed",
        "runtime": None,
    },
    "wuyong-habit-lite": {
        "execution_preference": "direct",
        "runtime": None,
    },
    "wuyong-loop-task": {
        "requested_modifiers": ["bounded-recovery"],
        "runtime": "wuyong-workflow-runtime",
        "runtime_admission_required": True,
    },
}
SELF_REFERENTIAL_PATTERNS = (
    "use wuyong-",
    "activate wuyong-",
    "使用 wuyong-",
    "使用 $wuyong-",
)


def load_activation_parser(root: Path) -> ModuleType:
    path = root / "scripts" / "parse_task_wizard_activation.py"
    spec = importlib.util.spec_from_file_location("trigger_eval_activation_parser", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load activation parser: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_route_engine(root: Path) -> ModuleType:
    path = root / "scripts" / "wuyong_route_engine.py"
    spec = importlib.util.spec_from_file_location("trigger_eval_route_engine", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load route engine: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def case_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(str(item) for item in value.values())
    return str(value)


def natural_cases(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    result: list[str] = []
    for value in values:
        text = case_text(value)
        lowered = text.lower()
        if not any(marker.lower() in lowered for marker in SELF_REFERENTIAL_PATTERNS):
            result.append(text)
    return result


def check_legacy_normalization(root: Path, problems: list[str]) -> None:
    parser = load_activation_parser(root)
    for alias, expected in LEGACY_CASES.items():
        result = parser.parse_activation_text(f"${alias}")
        if result.get("canonical_entry") != "wuyong-task-wizard":
            problems.append(f"{alias}: must normalize to the Wizard")
        if result.get("legacy_aliases") != [alias]:
            problems.append(f"{alias}: legacy_aliases mismatch")
        if result.get("requested_skills") != []:
            problems.append(f"{alias}: retired public skill must not be loaded")
        if result.get("runtime_artifact_created") is not False:
            problems.append(f"{alias}: normalization must not create runtime artifacts")
        records = result.get("normalization_records")
        if not isinstance(records, list) or len(records) != 1:
            problems.append(f"{alias}: expected one normalization record")
        elif records[0].get("loaded_components") != []:
            problems.append(f"{alias}: normalization record loaded a retired component")
        for key, value in expected.items():
            if result.get(key) != value:
                problems.append(f"{alias}: {key} expected {value!r}, got {result.get(key)!r}")

    combined = parser.parse_activation_text(
        "$wuyong-workflow-runtime $wuyong-habit-ultra"
    )
    if combined.get("requested_skills") != ["wuyong-workflow-runtime"]:
        problems.append("workflow+legacy alias must load only the retained workflow skill")
    if combined.get("legacy_aliases") != ["wuyong-habit-ultra"]:
        problems.append("workflow+legacy alias must retain the normalization-only alias")
    if combined.get("execution_preference") != "parallel-independent":
        problems.append("workflow+legacy alias lost its internal execution preference")

    unknown = parser.parse_activation_text("$wuyong-unknown-skill")
    if unknown.get("canonical_entry") is not None or unknown.get("normalization_records") != []:
        problems.append("unknown skill token must fail closed")


def check_domain_route_cases(
    route_engine: ModuleType,
    name: str,
    trigger_cases: dict[str, Any],
    problems: list[str],
) -> None:
    if name not in {"wuyong-image", "wuyong-vedio", "wuyong-voice", "wuyong-code-map", "wuyong-business-map", "wuyong-simplified-technical-chinese", "wuyong-less-ai-tone"}:
        return
    for expected_match, case_key in ((True, "should_trigger"), (False, "should_not_trigger")):
        values = trigger_cases.get(case_key)
        if not isinstance(values, list):
            continue
        for index, value in enumerate(values):
            text = case_text(value)
            result = route_engine.decide_route(user_text=text)
            selected = result.get("optional_discoverable_skills")
            label = f"{name} {case_key}[{index}]"
            if not isinstance(selected, list):
                problems.append(f"{label}: optional_discoverable_skills must be a list")
                continue
            allowed_sets = [{name}]
            if name == "wuyong-simplified-technical-chinese":
                allowed_sets.append({name, "wuyong-less-ai-tone"})
            if expected_match and (set(selected) not in allowed_sets or len(selected) != len(set(selected))):
                problems.append(f"{label}: expected domain capability with optional prose support, got {selected!r}")
            if not expected_match and name in selected:
                problems.append(f"{label}: negative case selected {name}")
            if result.get("execution_mode") != "direct-execution":
                problems.append(f"{label}: capability trigger must remain Direct Execution")
            if result.get("workflow_control_required") is not False:
                problems.append(f"{label}: capability trigger loaded workflow control")
            if result.get("task_persistence_required") is not False:
                problems.append(f"{label}: capability trigger loaded task persistence")
            if result.get("runtime_artifacts") != "none":
                problems.append(f"{label}: capability trigger created runtime artifacts")
            if result.get("startup_references_loaded") != 0:
                problems.append(f"{label}: capability trigger loaded startup references")


def run_selftest(root: Path = ROOT) -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    checked: list[str] = []
    check_legacy_normalization(root, problems)
    route_engine = load_route_engine(root)

    capabilities = list(iter_capabilities(root))
    actual = {str(item.get("name") or "") for item, _, _ in capabilities}
    if actual != PUBLIC_INSTALLABLE_SKILLS:
        problems.append(f"public/installable capability set mismatch: {sorted(actual)}")

    for item, cap_path, capability in capabilities:
        name = str(item.get("name") or "")
        checked.append(name)
        if capability is None:
            problems.append(f"{name}: missing {cap_path.relative_to(root).as_posix()}")
            continue
        validation = capability.get("validation")
        trigger_cases = validation.get("trigger_eval_cases") if isinstance(validation, dict) else None
        if not isinstance(trigger_cases, dict):
            problems.append(f"{name}: trigger_eval_cases must be an object")
            continue
        should_trigger = trigger_cases.get("should_trigger")
        should_not_trigger = trigger_cases.get("should_not_trigger")
        minimum = 3 if name == "wuyong-task-wizard" else 1
        if not isinstance(should_trigger, list) or len(should_trigger) < minimum:
            problems.append(f"{name}: expected at least {minimum} should_trigger cases")
        if not isinstance(should_not_trigger, list) or len(should_not_trigger) < minimum:
            problems.append(f"{name}: expected at least {minimum} should_not_trigger cases")
        if not natural_cases(should_trigger):
            problems.append(f"{name}: must include natural-language trigger coverage")
        for value in should_not_trigger if isinstance(should_not_trigger, list) else []:
            text = case_text(value)
            if "选择内部 skill" in text or "请选择 wuyong-" in text:
                problems.append(f"{name}: exposes an internal route choice: {text}")
        check_domain_route_cases(route_engine, name, trigger_cases, problems)

    return {
        "status": "FAIL" if problems else "PASS",
        "checked_skills_count": len(checked),
        "checked_skills": checked,
        "problems": problems,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = parser.parse_args()
    result = run_selftest(Path(args.root))
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
        print(f"checked_skills_count: {result['checked_skills_count']}")
        for problem in result["problems"]:
            print(f"- {problem}")
        for warning in result["warnings"]:
            print(f"warning: {warning}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
