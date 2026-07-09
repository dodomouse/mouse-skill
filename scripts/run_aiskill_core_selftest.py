#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

from aiskill_core.execution import command_to_string, run_check_command
from aiskill_core.results import ResultRecord, tail_text
from aiskill_core.skill_registry import SkillRegistry, load_version_registry_document
from aiskill_core.validation import ValidationFinding, extract_frontmatter, required_file_findings


ROOT = Path(__file__).resolve().parent.parent


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    passed = run_check_command(
        "synthetic-pass",
        [sys.executable, "-c", "print('ok')"],
        cwd=ROOT,
        timeout_seconds=20,
    )
    assert_true(passed.status == "PASS", "execution pass status must be PASS")
    assert_true(passed.returncode == 0, "execution pass returncode must be 0")
    assert_true("ok" in passed.stdout_tail, "execution stdout tail must be captured")

    failed = run_check_command(
        "synthetic-fail",
        [sys.executable, "-c", "import sys; print('bad'); sys.exit(7)"],
        cwd=ROOT,
        timeout_seconds=20,
    )
    assert_true(failed.status == "FAIL", "execution failure status must be FAIL")
    assert_true(failed.returncode == 7, "execution failure returncode must be preserved")

    record = ResultRecord.blocked("blocked", "cmd", "policy")
    payload = record.to_dict()
    assert_true(payload["status"] == "BLOCKED", "blocked result status must be BLOCKED")
    assert_true(payload["returncode"] == 2, "blocked result returncode must be 2")
    assert_true(tail_text("abcdef", 3) == "def", "tail_text must keep suffix")
    assert_true(command_to_string(["python3", "script.py"]) == "python3 script.py", "command rendering must be stable")

    frontmatter, error = extract_frontmatter("---\nname: demo\ntags:\n  - one\n---\nbody\n")
    assert_true(error is None, "frontmatter parse must not error")
    assert_true(frontmatter == {"name": "demo", "tags": ["one"]}, "frontmatter values must parse")
    finding = ValidationFinding("error", "x", "y")
    assert_true(finding.to_dict() == {"severity": "error", "path": "x", "message": "y"}, "finding schema must be stable")
    missing = required_file_findings(ROOT, [ROOT / "__missing_aiskill_core_selftest__"])
    assert_true(missing and missing[0].message == "required file is missing", "required file validator must report missing")

    document = load_version_registry_document(ROOT)
    registry = SkillRegistry(ROOT, document)
    assert_true("wuyong-task-wizard" in registry.names(), "registry must include task wizard")
    wizard = registry.get("wuyong-task-wizard")
    assert_true(wizard is not None and wizard.path == "wuyong-task-wizard", "registry get must return wizard record")
    assert_true(registry.entries()[0]["name"] == registry.names()[0], "registry entries must preserve order")
    assert_true("wuyong-task-wizard" in registry.entry_map(), "registry entry_map must index by name")
    assert_true(registry.skill_dir("wuyong-task-wizard").name == "wuyong-task-wizard", "registry skill_dir must resolve by name")
    assert_true(registry.version_at("wuyong-task-wizard") == wizard.version, "registry version_at must read VERSION")
    capability = registry.capability("wuyong-task-wizard")
    assert_true(capability is not None and capability.get("skill", {}).get("name") == wizard.name, "registry capability must load metadata")
    source_files = [path.name for path in registry.source_files(wizard)]
    assert_true(
        "SKILL.md" in source_files and "VERSION" in source_files and "skill.capability.json" in source_files,
        "registry source files must include skill core files",
    )

    print("PASS aiskill_core selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
