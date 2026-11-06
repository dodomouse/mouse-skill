#!/usr/bin/env python3
# Generated working copy: scripts/run_strong_model_wizard_residual_selftest.py
"""Reject active GPT-5.6 consolidation residue without scanning history/tests."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
WIZARD_ROOT = ROOT / "wuyong-task-wizard"
LEGACY_MAP = WIZARD_ROOT / "internal-modules" / "legacy-invocation-map.json"
RETIRED_PUBLIC = {
    "wuyong-check-version",
    "wuyong-habit-ultra",
    "wuyong-loop-task",
}
RETIRED_MODULES = {
    "wuyong-ci-adapter",
    "wuyong-closeout-sync",
    "wuyong-codereview",
    "wuyong-context-budgeter",
    "wuyong-correction-memory",
    "wuyong-environment-doctor",
    "wuyong-evidence-guardian",
    "wuyong-external-reference-intake",
    "wuyong-frontend-business-map",
    "wuyong-habit",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-hmex-intake",
    "wuyong-interface-designer",
    "wuyong-knowledge-distiller",
    "wuyong-knowledge-router",
    "wuyong-operation-guardrails",
    "wuyong-runtime-execution",
    "wuyong-runtime-foundation",
    "wuyong-runtime-trace",
    "wuyong-skill-auditor",
    "wuyong-slice-contract",
    "wuyong-task-playdown",
    "wuyong-testcase-normalizer",
    "wuyong-vertical-slice-planner",
}
EXPECTED_PUBLIC = {
    "wuyong-image",
    "wuyong-less-ai-tone",
    "wuyong-simplified-technical-chinese",
    "wuyong-answer-html",
    "wuyong-architecture",
    "wuyong-business-knowledge",
    "wuyong-business-map",
    "wuyong-code-map",
    "wuyong-code-review",
    "wuyong-task-resume",
    "wuyong-task-wizard",
    "wuyong-workflow-runtime",
}
EXPECTED_MODULES = {
    "wuyong-artifact-provenance",
    "wuyong-chrome-access",
    "wuyong-diagram-designer",
    "wuyong-policy-enforcer",
    "wuyong-skill-maintenance",
    "wuyong-task-context",
    "wuyong-task-init",
    "wuyong-verification-gate",
}
ACTIVE_ROOT_FILES = (
    "README.md",
    "AGENTS.md",
    "CUSTOM_SKILL_SPEC.md",
    "WUYONG_SKILL_CLUSTER.md",
    "skill-map.md",
    "wuyong-skill-versions.md",
    "install.ps1",
    "install.sh",
    "registry/wuyong-skill-capabilities.json",
    "registry/wuyong-internal-module-capabilities.json",
    "registry/wuyong-internal-module-capabilities.json.source",
)
WIZARD_METHOD_TOKENS = (
    "supervisor prompt",
    "worker one-shot prompt",
    "maker/checker",
    "habit profile",
    "固定 Agent cohort",
    "必须先输出完整计划",
)
LEGACY_NARRATIVE_FILES = {
    "README.md",
    "AGENTS.md",
    "WUYONG_SKILL_CLUSTER.md",
    "wuyong-task-wizard/README.md",
}
LEGACY_NARRATIVE_MARKERS = (
    "旧",
    "遗留",
    "removed",
    "facade",
    "归一化",
    "不推荐",
)
RETIRED_SCRIPT_PATHS = {
    "test/autonomous_runner_fixture.py",
    "test/test_autonomous_dispatcher.py",
    "scripts/habit_runtime_registry.py",
    "scripts/run_agent_friendly_project_starter_selftest.py",
    "scripts/run_delegation_retirement_contract_selftest.py",
    "scripts/run_session_summary_selftest.py",
    "scripts/run_task_context_unique_id_selftest.py",
    "scripts/run_task_wizard_delegation_continuity_selftest.py",
    "scripts/run_wizard_delegation_decision_selftest.py",
    "scripts/session_renewal_gate.py",
    "scripts/sync_codex_prompts.py",
    "scripts/run_sync_codex_prompts_selftest.py",
    "scripts/wizard_task_queue.py",
    "wuyong-workflow-runtime/scripts/autonomous_dispatcher.py",
}
RETIRED_TEMPLATE_PATHS = {
    "docs/slash-commands",
    "prompt-packs",
    "templates/agent-friendly-project",
}
RETIRED_TEST_FIXTURE_PATHS = {
    "selftests/task-wizard",
}
RETIRED_TEST_WIRING_MARKERS = (
    "selftests/task-wizard",
    "task-wizard/fixtures",
    "task-wizard/expected",
)


@dataclass(frozen=True)
class Violation:
    path: str
    rule: str
    line: int | None = None

    def render(self) -> str:
        suffix = f":{self.line}" if self.line is not None else ""
        return f"{self.path}{suffix}: {self.rule}"


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def active_contract_files() -> list[Path]:
    result = [ROOT / item for item in ACTIVE_ROOT_FILES]
    for skill in EXPECTED_PUBLIC:
        base = ROOT / skill
        result.extend(
            path
            for path in (
                base / "SKILL.md",
                base / "README.md",
                base / "skill.capability.json",
            )
            if path.is_file()
        )
    for module in EXPECTED_MODULES:
        base = WIZARD_ROOT / "internal-modules" / module
        result.extend(
            path
            for path in (
                base / "MODULE.md",
                base / "README.md",
                base / "module.capability.json",
            )
            if path.is_file()
        )
    result.extend(
        path for path in (ROOT / "prompt-packs").rglob("*") if path.is_file()
    )
    result.extend(
        (
            ROOT / "scripts" / "wuyong_route_engine.py",
            WIZARD_ROOT / "scripts" / "internal_module_loader.py",
        )
    )
    unique = {path.resolve(): path for path in result}
    return sorted(unique.values(), key=lambda item: item.as_posix().casefold())


def scan_repository(root: Path = ROOT) -> tuple[list[Violation], int]:
    del root
    violations: list[Violation] = []
    for name in RETIRED_PUBLIC:
        path = ROOT / name
        if path.exists():
            violations.append(Violation(relative(path), "retired public directory exists"))
    for name in RETIRED_MODULES:
        path = WIZARD_ROOT / "internal-modules" / name
        if path.exists():
            violations.append(Violation(relative(path), "retired routed Module exists"))
    for name in RETIRED_SCRIPT_PATHS:
        path = ROOT / name
        if path.exists():
            violations.append(Violation(relative(path), "retired compatibility runner exists"))
    for name in RETIRED_TEMPLATE_PATHS:
        path = ROOT / name
        if path.exists():
            violations.append(Violation(relative(path), "retired methodology template path exists"))
    for name in RETIRED_TEST_FIXTURE_PATHS:
        path = ROOT / name
        if path.exists():
            violations.append(Violation(relative(path), "retired methodology selftest fixture path exists"))

    wizard_runner = ROOT / "scripts" / "run_task_wizard_selftest.py"
    wizard_runner_text = wizard_runner.read_text(encoding="utf-8-sig").replace("\\", "/")
    for marker in RETIRED_TEST_WIRING_MARKERS:
        if marker in wizard_runner_text:
            violations.append(
                Violation(relative(wizard_runner), f"retired methodology selftest fixture is wired: {marker}")
            )

    public_dirs = {
        path.name
        for path in ROOT.glob("wuyong-*")
        if path.is_dir() and (path / "SKILL.md").is_file()
    }
    if public_dirs != EXPECTED_PUBLIC:
        violations.append(
            Violation(
                "wuyong-skill-versions.md",
                f"public topology mismatch: {sorted(public_dirs)!r}",
            )
        )
    registry = json.loads(
        (WIZARD_ROOT / "internal-modules" / "registry.json").read_text(
            encoding="utf-8"
        )
    )
    modules = {
        str(item.get("module_id") or "")
        for item in registry.get("modules", [])
        if isinstance(item, dict)
    }
    if modules != EXPECTED_MODULES:
        violations.append(
            Violation(
                "wuyong-task-wizard/internal-modules/registry.json",
                f"internal topology mismatch: {sorted(modules)!r}",
            )
        )

    inspected = 0
    retired_names = RETIRED_PUBLIC | RETIRED_MODULES
    for path in active_contract_files():
        rel = relative(path)
        if not path.is_file():
            violations.append(Violation(rel, "active contract file is missing"))
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        inspected += 1
        for line_number, line in enumerate(text.splitlines(), 1):
            for name in retired_names:
                if name in line:
                    if (
                        name in RETIRED_PUBLIC
                        and rel in LEGACY_NARRATIVE_FILES
                        and any(marker.casefold() in line.casefold() for marker in LEGACY_NARRATIVE_MARKERS)
                    ):
                        continue
                    violations.append(
                        Violation(rel, f"active contract references retired component {name}", line_number)
                    )

    legacy = json.loads(LEGACY_MAP.read_text(encoding="utf-8"))
    aliases = legacy.get("legacy_aliases", {})
    required_aliases = {
        "wuyong-habit-ultra",
        "wuyong-habit-full",
        "wuyong-habit-lite",
        "wuyong-loop-task",
    }
    if not required_aliases <= set(aliases):
        violations.append(Violation(relative(LEGACY_MAP), "required legacy aliases are missing"))
    for name, record in aliases.items():
        if record.get("load_components") != []:
            violations.append(Violation(relative(LEGACY_MAP), f"{name} loads a component"))
        if record.get("create_runtime_artifact") is not False:
            violations.append(Violation(relative(LEGACY_MAP), f"{name} creates an artifact"))
    if legacy.get("telemetry") != "none":
        violations.append(Violation(relative(LEGACY_MAP), "legacy normalization must be telemetry-free"))
    if not legacy.get("deprecation", {}).get("review_after"):
        violations.append(Violation(relative(LEGACY_MAP), "legacy aliases need a removal review date"))

    wizard_path = WIZARD_ROOT / "SKILL.md"
    wizard = wizard_path.read_text(encoding="utf-8")
    if len(wizard.splitlines()) > 160:
        violations.append(Violation(relative(wizard_path), "Wizard exceeds 160 lines"))
    folded = wizard.casefold()
    for token in WIZARD_METHOD_TOKENS:
        if token.casefold() in folded:
            violations.append(Violation(relative(wizard_path), f"retired methodology remains: {token}"))

    unique = {(item.path, item.rule, item.line): item for item in violations}
    return sorted(unique.values(), key=lambda item: (item.path, item.line or 0, item.rule)), inspected


def run_internal_selftest() -> int:
    legacy = json.loads(LEGACY_MAP.read_text(encoding="utf-8"))
    if legacy.get("telemetry") != "none":
        print("FAIL: legacy map fixture is not telemetry-free")
        return 1
    if not (WIZARD_ROOT / "internal-runtime" / "foundation").is_dir():
        print("FAIL: deterministic foundation package missing")
        return 1
    if (WIZARD_ROOT / "internal-runtime" / "foundation" / "MODULE.md").exists():
        print("FAIL: foundation package remains a routed Module")
        return 1
    print("PASS: strong-model residual guard internal selftest")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return run_internal_selftest()
    try:
        violations, inspected = scan_repository(args.root.resolve())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL: residual guard could not scan active contracts: {exc}")
        return 2
    if violations:
        print(
            f"FAIL: strong-model residual guard found {len(violations)} "
            f"violation(s) across {inspected} active files"
        )
        for violation in violations:
            print(f"- {violation.render()}")
        return 1
    print(f"PASS: strong-model residual guard inspected {inspected} active files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
