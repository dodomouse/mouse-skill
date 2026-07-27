#!/usr/bin/env python3
"""Validate activation normalization for the strong-model wizard."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType


ROOT = Path(__file__).resolve().parent.parent
ROOT_PARSER = ROOT / "scripts" / "parse_task_wizard_activation.py"
WIZARD_PARSER = ROOT / "wuyong-task-wizard" / "scripts" / "parse_task_wizard_activation.py"
ACTIVATION_TARGETS = {
    "wuyong-task-wizard": ("task-wizard", None, None),
    "wuyong-code-map": ("task-wizard+route_modifier=code-map", "code-map", None),
    "wuyong-business-map": ("task-wizard+route_modifier=business-map", "business-map", None),
    "wuyong-check-version": ("task-wizard+route_modifier=check-version", "check-version", None),
    "wuyong-task-resume": (
        "task-wizard+route_modifier=project-resume",
        "project-resume",
        None,
    ),
    "wuyong-workflow-runtime": (
        "task-wizard+route_modifier=workflow-runtime",
        "workflow-runtime",
        None,
    ),
    "wuyong-loop-task": ("task-wizard+route_modifier=bounded-loop", "bounded-loop", None),
    "wuyong-habit-ultra": ("task-wizard+habit_profile=ultra", None, "ultra"),
}


def load_parser(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    problems: list[str] = []
    root = load_parser(ROOT_PARSER, "root_activation_parser")
    packaged = load_parser(WIZARD_PARSER, "packaged_activation_parser")
    if ROOT_PARSER.read_bytes() != WIZARD_PARSER.read_bytes():
        problems.append("root and packaged activation parsers must be byte-identical")

    for name, (target, _, _) in ACTIVATION_TARGETS.items():
        result = root.parse_activation_text(f"${name}")
        if result.get("canonical_entry") != "wuyong-task-wizard":
            problems.append(f"{name}: canonical entry mismatch")
        records = result.get("normalization_records", [])
        if not records or records[0].get("normalization_target") != target:
            problems.append(f"{name}: normalization target mismatch")

    combined = root.parse_activation_text("$wuyong-workflow-runtime $wuyong-habit-ultra")
    if combined.get("requested_modifiers") != ["workflow-runtime"]:
        problems.append("combined workflow call must retain workflow-runtime modifier")
    if combined.get("requested_habit_profile") != "ultra":
        problems.append("combined workflow call must retain ultra profile")

    resume = root.parse_activation_text("$wuyong-task-wizard 123456")
    if resume.get("task_no") != "123456" or resume.get("task_no_source") != "positional":
        problems.append("six-digit resume task number was not retained")

    project_resume = root.parse_activation_text("$wuyong-task-resume task-alpha")
    if project_resume.get("requested_modifiers") != ["project-resume"]:
        problems.append("project resume alias must normalize to project-resume")
    if project_resume.get("canonical_entry") != "wuyong-task-wizard":
        problems.append("project resume alias must return to the canonical wizard")
    if project_resume.get("task_id") != "task-alpha":
        problems.append("project resume alias must retain its explicit safe task_id")
    if project_resume.get("task_id_source") != "project-resume-positional":
        problems.append("project resume task_id must identify its public alias source")
    if project_resume.get("activation_error") is not None:
        problems.append("valid project resume syntax must not report an activation error")
    if project_resume.get("unknown_flags") != []:
        problems.append("public project resume alias must not require wrapper implementation flags")

    numeric_project_resume = root.parse_activation_text("$wuyong-task-resume 123456")
    if numeric_project_resume.get("task_id") != "123456":
        problems.append("numeric project resume task_id must remain project-local")
    for legacy_field in (
        "task_no",
        "task_no_source",
        "yongcodex_task_no",
        "aiskill_task_no",
    ):
        if numeric_project_resume.get(legacy_field) is not None:
            problems.append(
                f"numeric project resume must clear legacy field {legacy_field}"
            )
    if numeric_project_resume.get("requested_modifiers") != ["project-resume"]:
        problems.append("numeric project resume must retain only project-resume routing")

    implicit_project_resume = root.parse_activation_text("$wuyong-task-resume")
    if implicit_project_resume.get("task_id") is not None:
        problems.append("project resume alias without task_id must retain canonical selection")
    if implicit_project_resume.get("activation_error") is not None:
        problems.append("project resume alias without task_id must remain valid")

    longest_task_id = "t" + ("a" * 79)
    longest_project_resume = root.parse_activation_text(
        f"$wuyong-task-resume {longest_task_id}"
    )
    if longest_project_resume.get("task_id") != longest_task_id:
        problems.append("project resume alias must accept the canonical 80-character task_id")

    invalid_project_resumes = {
        "$wuyong-task-resume ../task-alpha": "project-resume-invalid-task-id",
        "$wuyong-task-resume task-alpha.": "project-resume-invalid-task-id",
        "$wuyong-task-resume CON": "project-resume-invalid-task-id",
        "$wuyong-task-resume --project-slug project-alpha": (
            "project-resume-unexpected-arguments"
        ),
        "$wuyong-task-resume task-alpha extra": "project-resume-unexpected-arguments",
        "$wuyong-task-resume task-alpha $wuyong-workflow-runtime": (
            "project-resume-unexpected-arguments"
        ),
    }
    for text, expected_error in invalid_project_resumes.items():
        invalid = root.parse_activation_text(text)
        if invalid.get("activation_error") != expected_error:
            problems.append(
                f"{text!r}: expected activation_error={expected_error!r}, "
                f"got {invalid.get('activation_error')!r}"
            )
        if invalid.get("canonical_entry") is not None:
            problems.append(f"{text!r}: invalid project resume syntax must fail closed")
        if invalid.get("task_id") is not None:
            problems.append(f"{text!r}: invalid project resume syntax must not retain task_id")
        if invalid.get("requested_modifiers"):
            problems.append(f"{text!r}: invalid project resume syntax must not route a modifier")
        if invalid.get("normalization_status") != "blocked":
            problems.append(f"{text!r}: invalid project resume syntax must report blocked")

    legacy = root.parse_activation_text("使用 Superpowers 完成任务")
    expected_legacy = {
        "legacy_request": "superpowers",
        "normalized_to": "wizard-strict-execution",
        "external_provider_called": False,
    }
    for key, expected in expected_legacy.items():
        if legacy.get(key) != expected:
            problems.append(f"legacy normalization {key}: expected {expected!r}")
    if legacy.get("canonical_entry") != "wuyong-task-wizard":
        problems.append("legacy request must enter the canonical wizard")
    if "支持已移除" not in str(legacy.get("legacy_notice") or ""):
        problems.append("legacy request must expose the removal notice")

    negative = root.parse_activation_text("不要使用 Superpowers，直接修复")
    if negative.get("legacy_request") is not None:
        problems.append("negative Superpowers wording must not create a legacy request")

    removed_test_skill = root.parse_activation_text("$wuyong-optimize-test")
    if removed_test_skill.get("canonical_entry") is not None:
        problems.append("removed test skill must not remain a public activation target")

    unknown = root.parse_activation_text("$wuyong-unknown-skill")
    if unknown.get("canonical_entry") is not None:
        problems.append("unknown skill must not enter the wizard")
    if packaged.parse_activation_text("使用 Superpowers 完成任务") != legacy:
        problems.append("packaged parser result differs from root parser")

    if problems:
        print("FAIL activation-parser-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS activation-parser-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
