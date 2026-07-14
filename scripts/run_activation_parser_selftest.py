#!/usr/bin/env python3
"""Validate direct skill-call normalization into the wizard lifecycle."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
ROOT_PARSER = ROOT / "scripts" / "parse_task_wizard_activation.py"
WIZARD_PARSER = ROOT / "wuyong-task-wizard" / "scripts" / "parse_task_wizard_activation.py"
ACTIVATION_TARGETS = {
    "wuyong-task-wizard": ("task-wizard", None, None),
    "wuyong-code-map": ("task-wizard+route_modifier=code-map", "code-map", None),
    "wuyong-business-map": ("task-wizard+route_modifier=business-map", "business-map", None),
    "wuyong-check-version": ("task-wizard+route_modifier=check-version", "check-version", None),
    "wuyong-workflow-runtime": ("task-wizard+route_modifier=workflow-runtime", "workflow-runtime", None),
    "wuyong-optimize-test": ("task-wizard+route_modifier=test-cochange", "test-cochange", None),
    "wuyong-loop-task": ("task-wizard+route_modifier=bounded-loop", "bounded-loop", None),
    "wuyong-habit-ultra": ("task-wizard+habit_profile=ultra", None, "ultra"),
}


def load_parser(path: Path, module_name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"parser module cannot be loaded: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def expect_normalized(
    problems: list[str],
    module: ModuleType,
    text: str,
    expected_skills: list[str],
) -> dict[str, Any]:
    result = module.parse_activation_text(text)
    records = result.get("normalization_records")
    if not isinstance(records, list):
        problems.append(f"{text!r}: missing normalization_records")
        return result
    actual_skills = [record.get("requested_skill") for record in records]
    if actual_skills != expected_skills:
        problems.append(f"{text!r}: expected normalized skills {expected_skills!r}, got {actual_skills!r}")
    if result.get("requested_skills") != expected_skills:
        problems.append(f"{text!r}: requested_skills mismatch: {result.get('requested_skills')!r}")
    if result.get("canonical_entry") != "wuyong-task-wizard":
        problems.append(f"{text!r}: canonical_entry must be wuyong-task-wizard")
    expected_status = "canonical" if expected_skills == ["wuyong-task-wizard"] else "compatibility-normalized"
    if result.get("normalization_status") != expected_status:
        problems.append(f"{text!r}: expected normalization_status={expected_status!r}, got {result.get('normalization_status')!r}")
    if result.get("skill") != "wuyong-task-wizard":
        problems.append(f"{text!r}: normalized activation must enter wuyong-task-wizard")
    for record in records:
        skill = str(record.get("requested_skill") or "")
        expected = ACTIVATION_TARGETS.get(skill)
        if expected is None:
            problems.append(f"{text!r}: unexpected normalization record {record!r}")
            continue
        if record.get("normalization_target") != expected[0]:
            problems.append(f"{text!r}: normalization target mismatch for {skill}")
        record_status = "canonical" if skill == "wuyong-task-wizard" else "compatibility-normalized"
        if record.get("status") != record_status:
            problems.append(f"{text!r}: normalization record status mismatch for {skill}")
    return result


def main() -> int:
    problems: list[str] = []
    try:
        root_module = load_parser(ROOT_PARSER, "root_activation_parser")
        wizard_module = load_parser(WIZARD_PARSER, "wizard_activation_parser")
    except Exception as exc:  # noqa: BLE001 - selftest reports import failures.
        print("FAIL activation-parser-selftest")
        print(f"- {exc}")
        return 1

    if ROOT_PARSER.read_bytes() != WIZARD_PARSER.read_bytes():
        problems.append("root and wizard-pack activation parsers must be byte-identical")

    for name in ACTIVATION_TARGETS:
        expect_normalized(problems, root_module, f"${name}", [name])

    for name in tuple(ACTIVATION_TARGETS)[1:]:
        expect_normalized(problems, root_module, name, [name])

    combined = expect_normalized(
        problems,
        root_module,
        "$wuyong-workflow-runtime $wuyong-habit-ultra",
        ["wuyong-workflow-runtime", "wuyong-habit-ultra"],
    )
    if combined.get("requested_modifiers") != ["workflow-runtime"]:
        problems.append("combined workflow+Ultra call must request only the workflow-runtime modifier")
    if combined.get("requested_habit_profile") != "ultra":
        problems.append("combined workflow+Ultra call must request habit profile ultra")

    unknown = root_module.parse_activation_text("$wuyong-unknown-skill")
    if unknown.get("normalization_records") != []:
        problems.append("unknown skill token must not create normalization records")
    if unknown.get("skill") is not None or unknown.get("canonical_entry") is not None:
        problems.append("unknown skill token must not enter the wizard lifecycle")
    rejected_tokens = (
        "$$wuyong-task-wizard",
        "$wuyong-task-wizard-extra",
        "$WUYONG-TASK-WIZARD",
        "$wuyong-task-wizard;push",
    )
    for token in rejected_tokens:
        rejected = root_module.parse_activation_text(token)
        if rejected.get("normalization_records") != []:
            problems.append(f"{token!r}: non-exact token must not create normalization records")
        if rejected.get("requested_skills") != []:
            problems.append(f"{token!r}: non-exact token must not request registered skills")
        if rejected.get("skill") is not None or rejected.get("canonical_entry") is not None:
            problems.append(f"{token!r}: non-exact token must not enter the wizard lifecycle")
        if rejected.get("normalization_status") != "not-requested":
            problems.append(f"{token!r}: non-exact token must remain not-requested")

    expect_normalized(
        problems,
        root_module,
        "$wuyong-code-map $wuyong-task-wizard $wuyong-code-map $wuyong-habit-ultra $wuyong-task-wizard",
        ["wuyong-code-map", "wuyong-task-wizard", "wuyong-habit-ultra"],
    )



    resume = expect_normalized(
        problems,
        root_module,
        "$wuyong-task-wizard 123456",
        ["wuyong-task-wizard"],
    )
    if resume.get("task_no") != "123456" or resume.get("task_no_source") != "positional":
        problems.append("six-digit resume activation must retain positional task number compatibility")

    wizard_combined = wizard_module.parse_activation_text(
        "$wuyong-workflow-runtime $wuyong-habit-ultra"
    )
    if wizard_combined != combined:
        problems.append("root and wizard-pack parsers must return identical normalization payloads")

    if problems:
        print("FAIL activation-parser-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS activation-parser-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
