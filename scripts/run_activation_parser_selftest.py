#!/usr/bin/env python3
# Generated working copy: scripts/run_activation_parser_selftest.py
"""Source of truth for the generated activation-parser selftest working copy."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType


ROOT = Path(__file__).resolve().parent.parent
ROOT_PARSER = ROOT / "scripts" / "parse_task_wizard_activation.py"
WIZARD_PARSER = ROOT / "wuyong-task-wizard" / "scripts" / "parse_task_wizard_activation.py"

CANONICAL_TARGETS = {
    "wuyong-simplified-technical-chinese": ("task-wizard+route_modifier=simplified-technical-chinese", ["simplified-technical-chinese"]),
    "wuyong-answer-html": ("task-wizard+route_modifier=answer-html", ["answer-html"]),
    "wuyong-task-wizard": ("task-wizard", []),
    "wuyong-code-map": ("task-wizard+route_modifier=code-map", ["code-map"]),
    "wuyong-architecture": ("task-wizard+route_modifier=architecture", ["architecture"]),
    "wuyong-business-map": (
        "task-wizard+route_modifier=business-map",
        ["business-map"],
    ),
    "wuyong-business-knowledge": (
        "task-wizard+route_modifier=business-knowledge",
        ["business-knowledge"],
    ),
    "wuyong-task-resume": (
        "task-wizard+route_modifier=project-resume",
        ["project-resume"],
    ),
    "wuyong-workflow-runtime": (
        "task-wizard+route_modifier=workflow-runtime",
        ["workflow-runtime"],
    ),
}
LEGACY_ALIASES = {
    "wuyong-habit-ultra": {
        "execution_preference": "parallel-independent",
        "parallelize_only_independent_work": True,
    },
    "wuyong-habit-full": {
        "execution_preference": "managed-when-needed",
        "parallelize_only_independent_work": False,
    },
    "wuyong-habit-lite": {
        "execution_preference": "direct",
        "parallelize_only_independent_work": False,
    },
    "wuyong-loop-task": {
        "requested_modifiers": ["bounded-recovery"],
        "runtime": "wuyong-workflow-runtime",
        "runtime_admission_required": True,
    },
    "wuyong-check-version": {
        "requested_modifiers": ["skill-maintenance.version-audit"],
        "runtime": "wuyong-skill-maintenance",
    },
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
    root_source = ROOT_PARSER.read_text(encoding="utf-8")
    packaged_source = WIZARD_PARSER.read_text(encoding="utf-8")
    if "_CANONICAL_PARSER" not in root_source or "spec_from_file_location" not in root_source:
        problems.append("repository activation parser must delegate to the installable canonical parser")
    if "legacy-invocation-map.json" not in packaged_source or "internal-modules" not in packaged_source:
        problems.append("installable canonical parser must resolve its skill-local legacy map")
    if "_ROOT_PARSER" in packaged_source:
        problems.append("installable canonical parser must not depend on repository-root scripts")

    for name, (target, modifiers) in CANONICAL_TARGETS.items():
        result = root.parse_activation_text(f"${name}")
        if result.get("canonical_entry") != "wuyong-task-wizard":
            problems.append(f"{name}: canonical entry mismatch")
        records = result.get("normalization_records", [])
        if len(records) != 1 or records[0].get("normalization_target") != target:
            problems.append(f"{name}: normalization target mismatch")
        if result.get("requested_modifiers") != modifiers:
            problems.append(f"{name}: modifier mismatch")

    for name, expected in LEGACY_ALIASES.items():
        result = root.parse_activation_text(f"${name}")
        if result.get("canonical_entry") != "wuyong-task-wizard":
            problems.append(f"{name}: legacy alias must normalize to Wizard")
        if result.get("legacy_aliases") != [name]:
            problems.append(f"{name}: legacy alias identity mismatch")
        if result.get("normalization_status") != "legacy-normalized":
            problems.append(f"{name}: legacy alias status mismatch")
        if result.get("runtime_artifact_created") is not False:
            problems.append(f"{name}: normalization must not create runtime artifacts")
        records = result.get("normalization_records", [])
        if len(records) != 1 or records[0].get("loaded_components") != []:
            problems.append(f"{name}: normalization must load no removed component")
        if records and records[0].get("normalization_target") != "wuyong-task-wizard":
            problems.append(f"{name}: legacy target must be Wizard")
        for key, expected_value in expected.items():
            if result.get(key) != expected_value:
                problems.append(
                    f"{name}: expected {key}={expected_value!r}, "
                    f"got {result.get(key)!r}"
                )

    combined = root.parse_activation_text(
        "$wuyong-workflow-runtime $wuyong-habit-ultra"
    )
    if combined.get("requested_modifiers") != ["workflow-runtime"]:
        problems.append("combined workflow call must retain workflow-runtime modifier")
    if combined.get("execution_preference") != "parallel-independent":
        problems.append("combined workflow call must retain normalized parallel preference")
    if any(
        record.get("loaded_components")
        for record in combined.get("normalization_records", [])
    ):
        problems.append("combined workflow call must not load a legacy component")

    project_resume = root.parse_activation_text("$wuyong-task-resume task-alpha")
    if project_resume.get("task_id") != "task-alpha":
        problems.append("project resume alias must retain its explicit safe task_id")
    if project_resume.get("task_id_source") != "project-resume-positional":
        problems.append("project resume task_id must identify its alias source")
    if project_resume.get("activation_error") is not None:
        problems.append("valid project resume syntax must remain accepted")

    numeric_resume = root.parse_activation_text("$wuyong-task-resume 123456")
    if numeric_resume.get("task_id") != "123456":
        problems.append("numeric project resume id must remain project-local")
    for legacy_field in ("task_no", "task_no_source", "yongcodex_task_no", "aiskill_task_no"):
        if legacy_field in numeric_resume:
            problems.append(f"project resume must not expose legacy field {legacy_field}")

    invalid_resumes = {
        "$wuyong-task-resume ../task-alpha": "project-resume-invalid-task-id",
        "$wuyong-task-resume task-alpha.": "project-resume-invalid-task-id",
        "$wuyong-task-resume CON": "project-resume-invalid-task-id",
        "$wuyong-task-resume --project-slug project-alpha": (
            "project-resume-unexpected-arguments"
        ),
        "$wuyong-task-resume task-alpha extra": "project-resume-unexpected-arguments",
    }
    for text, expected_error in invalid_resumes.items():
        result = root.parse_activation_text(text)
        if result.get("activation_error") != expected_error:
            problems.append(f"{text!r}: activation error mismatch")
        if result.get("canonical_entry") is not None:
            problems.append(f"{text!r}: invalid resume must fail closed")
        if result.get("normalization_status") != "blocked":
            problems.append(f"{text!r}: invalid resume must report blocked")

    legacy = root.parse_activation_text("使用 Superpowers 完成任务")
    for key, expected in {
        "legacy_request": "superpowers",
        "normalized_to": "wizard-strict-execution",
        "external_provider_called": False,
        "canonical_entry": "wuyong-task-wizard",
    }.items():
        if legacy.get(key) != expected:
            problems.append(f"legacy request {key} mismatch")
    if root.parse_activation_text("不要使用 Superpowers，直接修复").get(
        "legacy_request"
    ) is not None:
        problems.append("negative Superpowers wording must not activate legacy handling")

    for removed in ("wuyong-optimize-test", "wuyong-unknown-skill"):
        if root.parse_activation_text(f"${removed}").get("canonical_entry") is not None:
            problems.append(f"{removed}: unknown/retired skill must not activate Wizard")

    representative = (
        "$wuyong-loop-task $wuyong-habit-lite verify bounded recovery"
    )
    if packaged.parse_activation_text(representative) != root.parse_activation_text(
        representative
    ):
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
