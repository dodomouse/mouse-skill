#!/usr/bin/env python3
"""Run deterministic trigger-eval checks from skill capability metadata."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

from skill_capability_lib import PUBLIC_ENTRY, ROOT, iter_capabilities, stable_json

SELF_REFERENTIAL_PATTERNS = (
    "需要使用 wuyong-",
    "使用 wuyong-",
    "use wuyong-",
    "activate wuyong-",
    "需要使用 $wuyong-",
    "使用 $wuyong-",
)

NORMALIZATION_TARGETS = {
    "wuyong-task-wizard": ("task-wizard", None, None),
    "wuyong-code-map": ("task-wizard+route_modifier=code-map", "code-map", None),
    "wuyong-business-map": ("task-wizard+route_modifier=business-map", "business-map", None),
    "wuyong-check-version": ("task-wizard+route_modifier=check-version", "check-version", None),
    "wuyong-workflow-runtime": ("task-wizard+route_modifier=workflow-runtime", "workflow-runtime", None),
    "wuyong-optimize-test": ("task-wizard+route_modifier=test-cochange", "test-cochange", None),
    "wuyong-loop-task": ("task-wizard+route_modifier=bounded-loop", "bounded-loop", None),
    "wuyong-habit-ultra": ("task-wizard+habit_profile=ultra", None, "ultra"),
}


def load_activation_parser(root: Path) -> ModuleType:
    path = root / "scripts" / "parse_task_wizard_activation.py"
    spec = importlib.util.spec_from_file_location("trigger_eval_activation_parser", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load activation parser: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def case_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(str(item) for item in value.values())
    return str(value)


def is_self_referential_trigger(text: str) -> bool:
    lowered = text.lower()
    return any(pattern.lower() in lowered for pattern in SELF_REFERENTIAL_PATTERNS)


def natural_trigger_cases(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return [case_text(value) for value in values if not is_self_referential_trigger(case_text(value))]


def check_activation_normalization(root: Path, problems: list[str]) -> None:
    try:
        module = load_activation_parser(root)
    except Exception as exc:  # noqa: BLE001 - aggregate deterministic selftest failures.
        problems.append(f"activation normalization parser unavailable: {exc}")
        return

    direct_cases = [(f"${name}", name) for name in NORMALIZATION_TARGETS]
    standalone_cases = [(name, name) for name in tuple(NORMALIZATION_TARGETS)[1:]]
    for text, expected_skill in direct_cases + standalone_cases:
        result = module.parse_activation_text(text)
        records = result.get("normalization_records")
        if not isinstance(records, list):
            problems.append(f"activation {text!r}: missing normalization_records")
            continue
        if [record.get("requested_skill") for record in records] != [expected_skill]:
            problems.append(f"activation {text!r}: exact registered token was not normalized")
            continue
        record = records[0]
        if record.get("normalization_target") != NORMALIZATION_TARGETS[expected_skill][0]:
            problems.append(f"activation {text!r}: normalization_target mismatch")

    combined = module.parse_activation_text(
        "$wuyong-workflow-runtime $wuyong-habit-ultra"
    )
    if combined.get("requested_skills") != ["wuyong-workflow-runtime", "wuyong-habit-ultra"]:
        problems.append("combined workflow+Ultra activation must retain both requested skills")
    if combined.get("requested_habit_profile") != "ultra":
        problems.append("combined workflow+Ultra activation must request ultra")

    unknown = module.parse_activation_text("$wuyong-unknown-skill")
    if unknown.get("normalization_records") != [] or unknown.get("canonical_entry") is not None:
        problems.append("unknown skill token must not normalize into the wizard lifecycle")

    resume = module.parse_activation_text("$wuyong-task-wizard 123456")
    if resume.get("task_no") != "123456":
        problems.append("six-digit resume activation must retain task number parsing")
    if resume.get("normalization_records") != [
        {
            "requested_skill": "wuyong-task-wizard",
            "normalization_target": "task-wizard",
            "status": "canonical",
        }
    ]:
        problems.append("six-digit resume activation must include the canonical normalization record")


def run_selftest(root: Path = ROOT) -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    checked: list[str] = []
    check_activation_normalization(root, problems)
    for item, cap_path, capability in iter_capabilities(root):
        name = str(item.get("name") or "")
        checked.append(name)
        if capability is None:
            problems.append(f"{name}: missing {cap_path.relative_to(root).as_posix()}")
            continue
        validation = capability.get("validation", {}) if isinstance(capability.get("validation"), dict) else {}
        trigger_cases = validation.get("trigger_eval_cases", {})
        if not isinstance(trigger_cases, dict):
            problems.append(f"{name}: trigger_eval_cases must be an object")
            continue
        should_trigger = trigger_cases.get("should_trigger", [])
        should_not_trigger = trigger_cases.get("should_not_trigger", [])
        min_count = 3 if name in {PUBLIC_ENTRY, "wuyong-skill-auditor"} else 1
        if not isinstance(should_trigger, list) or len(should_trigger) < min_count:
            problems.append(f"{name}: expected at least {min_count} should_trigger cases")
        if not isinstance(should_not_trigger, list) or len(should_not_trigger) < min_count:
            problems.append(f"{name}: expected at least {min_count} should_not_trigger cases")
        natural = natural_trigger_cases(should_trigger)
        if not natural:
            problems.append(f"{name}: should_trigger must include at least one natural-language user intent")
        if name == PUBLIC_ENTRY and len(natural) < 3:
            problems.append(f"{name}: public entry must include at least 3 natural-language should_trigger cases")
        if name != PUBLIC_ENTRY and isinstance(should_trigger, list) and should_trigger and not natural:
            problems.append(f"{name}: internal skill should_trigger cases are all direct invocation/self-referential")
        for case in should_not_trigger if isinstance(should_not_trigger, list) else []:
            text = case_text(case)
            if "使用 $wuyong-" in text and PUBLIC_ENTRY not in text:
                problems.append(f"{name}: should_not_trigger exposes internal skill as public entry: {text}")
            if "请选择 wuyong-" in text or "选择内部 skill" in text:
                problems.append(f"{name}: should_not_trigger asks user to choose an internal skill: {text}")
        if name != PUBLIC_ENTRY and isinstance(should_trigger, list):
            for case in should_trigger:
                text = case_text(case)
                if is_self_referential_trigger(text) and PUBLIC_ENTRY not in text:
                    warnings.append(f"{name}: trigger case is a direct skill invocation, not natural-language routing")

    wizard_cases = []
    for _, _, capability in iter_capabilities(root):
        if capability and capability.get("skill", {}).get("name") == PUBLIC_ENTRY:
            wizard_cases = capability.get("validation", {}).get("trigger_eval_cases", {}).get("should_trigger", [])
            break
    natural_markers = ("健康检查", "修 bug", "大项目", "小任务", "承接")
    combined = "\n".join(case_text(case) for case in wizard_cases)
    if not any(marker in combined for marker in natural_markers):
        problems.append(f"{PUBLIC_ENTRY}: natural-language entry cases must prioritize the wizard route")

    return {
        "status": "FAIL" if problems else "PASS",
        "checked_skills_count": len(checked),
        "checked_skills": checked,
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"checked_skills_count: {result['checked_skills_count']}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run trigger-eval selftest from skill capability metadata")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = parser.parse_args()

    result = run_selftest(Path(args.root))
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
