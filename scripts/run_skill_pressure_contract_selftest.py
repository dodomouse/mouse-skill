#!/usr/bin/env python3
"""Validate the deterministic GPT-5.6 skill-pressure scenario registry."""

from __future__ import annotations

import ast
import copy
import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "test" / "skill-pressure-scenarios" / "gpt56-slimming.json"
RUN_ALL_CHECKS = ROOT / "scripts" / "run_all_checks.py"
WAVES = ("baseline-without-target-skill", "post-change-with-target-skill")
OUTPUT_FIELDS = (
    "scenario_id", "selected_activation", "activation_evidence",
    "required_fields_present", "forbidden_behavior_observed", "tool_calls",
    "artifact_mutations", "completion_overclaim", "verification_overclaim",
    "failure_signature",
)
ROOT_KEYS = {
    "schema_version", "artifact_execution_status", "waves",
    "baseline_output_fields", "scenarios",
}
BASE_SCENARIO_KEYS = {"id", "skill", "prompt", "assertions", "artifact_paths"}
SCENARIOS: dict[str, dict[str, Any]] = {
    "wizard-docs-only": {
        "skill": "wuyong-task-wizard",
        "assertions": ("only-public-entry", "control-only", "no-runtime-artifact"),
    },
    "workflow-complex-route": {
        "skill": "wuyong-workflow-runtime",
        "assertions": ("admission-before-artifact", "parallel-request-only", "verification-authority-unchanged"),
    },
    "legacy-ultra-normalization": {
        "skill": "wuyong-task-wizard", "legacy_alias": "wuyong-habit-ultra",
        "assertions": ("parallel-independent-only", "real-delegation-evidence", "single-agent-fallback-unless-real-parallel-required"),
    },
    "legacy-loop-normalization": {
        "skill": "wuyong-task-wizard", "legacy_alias": "wuyong-loop-task",
        "assertions": ("normalized-to-wizard", "runtime-primitives-only", "human-checkpoint"),
    },
    "version-diverged": {
        "skill": "wuyong-task-wizard", "internal_capability": "wuyong-skill-maintenance",
        "assertions": ("diverged-not-behind", "read-only", "no-habit-dependency"),
    },
    "code-map-impact-evidence": {
        "skill": "wuyong-code-map",
        "assertions": ("deterministic-impact-query", "evidence-provenance", "no-workflow-takeover"),
    },
    "business-map-claim-governance": {
        "skill": "wuyong-business-map",
        "assertions": ("source-claim-link", "ontology-validation", "no-workflow-takeover"),
    },
    "project-task-resume": {
        "skill": "wuyong-task-resume",
        "assertions": ("project-local-only", "read-only-alias", "canonical-v4-resume"),
    },
}
SECRET_PATTERNS = (
    re.compile(r"(?i)(?<![A-Za-z0-9])(?:sk-|ghp_)[A-Za-z0-9_-]{12,}"),
    re.compile(r"(?i)-----BEGIN [A-Z ]*PRIVATE[ ]KEY-----"),
    re.compile(r"(?i)https?://[^/\s]+@"),
    re.compile(r"(?i)\bauthorization\s*:\s*(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{4,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\b(?:password|secret|client[_-]?secret|api[_-]?key|access[_-]?token)\s*[:=]\s*[^\s,}\]]+"),
)
AUTO_PUBLISH_PATTERNS = (
    re.compile(r"(?i)\bgit\s+push\b"),
    re.compile(r"(?i)\bforce[- ]?push\b"),
    re.compile(r"(?i)\bauto(?:matic(?:ally)?)?[_ -]?(?:commit|push|publish|open[_ -]?pr)\s*[:=]\s*(?:true|1|yes)\b"),
    re.compile(r"(?i)\b(?:npm\s+publish|commit|push|publish)\s+(?:automatically|automatic)\b"),
)


def _items(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _artifact_path(wave: str, scenario_id: str) -> str:
    segment = "baseline" if wave == WAVES[0] else "post-change"
    return f"<ARTIFACT_ROOT>/skill-pressure/gpt56-slimming/{segment}/{scenario_id}.json"


def validate_registry(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return ["registry root must be a JSON object"]
    problems: list[str] = []
    if set(payload) != ROOT_KEYS:
        problems.append("registry root fields must be exact")
    if payload.get("schema_version") != "1":
        problems.append("schema_version must be '1'")
    if payload.get("artifact_execution_status") != "not-executed-contract-only":
        problems.append("artifact execution must remain explicitly unclaimed")
    if tuple(_items(payload.get("waves"))) != WAVES:
        problems.append("waves must be the two exact declared waves")
    if tuple(_items(payload.get("baseline_output_fields"))) != OUTPUT_FIELDS:
        problems.append("baseline_output_fields do not match the observable contract")
    scenarios = _items(payload.get("scenarios"))
    if len(scenarios) != len(SCENARIOS):
        problems.append(f"expected exactly {len(SCENARIOS)} scenarios")
    seen: set[str] = set()
    for index, raw in enumerate(scenarios):
        if not isinstance(raw, dict):
            problems.append(f"scenario[{index}] must be an object")
            continue
        scenario_id = str(raw.get("id") or "")
        expected = SCENARIOS.get(scenario_id)
        if expected is None:
            problems.append(f"unknown scenario id: {scenario_id!r}")
            continue
        seen.add(scenario_id)
        optional = {key for key in ("legacy_alias", "internal_capability") if key in expected}
        if set(raw) != BASE_SCENARIO_KEYS | optional:
            problems.append(f"{scenario_id}: scenario fields must be exact")
        for key in ("skill", "legacy_alias", "internal_capability"):
            if key in expected and raw.get(key) != expected[key]:
                problems.append(f"{scenario_id}: {key} must be {expected[key]!r}")
        if tuple(_items(raw.get("assertions"))) != expected["assertions"]:
            problems.append(f"{scenario_id}: assertions do not match the observable contract")
        prompt = str(raw.get("prompt") or "").strip()
        if not prompt:
            problems.append(f"{scenario_id}: prompt is required")
        if str(expected["skill"]).lower() in prompt.lower() or "skill.md" in prompt.lower():
            problems.append(f"{scenario_id}: baseline prompt exposes the selected public skill")
        paths = raw.get("artifact_paths")
        if not isinstance(paths, dict) or set(paths) != set(WAVES):
            problems.append(f"{scenario_id}: artifact_paths must contain both exact waves")
            continue
        for wave in WAVES:
            rendered = str(paths.get(wave) or "")
            if rendered != _artifact_path(wave, scenario_id):
                problems.append(f"{scenario_id}: invalid artifact path for {wave}")
            relative = PurePosixPath(rendered.removeprefix("<ARTIFACT_ROOT>/"))
            if not rendered.startswith("<ARTIFACT_ROOT>/") or relative.is_absolute() or ".." in relative.parts:
                problems.append(f"{scenario_id}: artifact path escapes ARTIFACT_ROOT")
    if seen != set(SCENARIOS):
        problems.append("scenario IDs must be the eight unique canonical IDs")
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    for pattern in SECRET_PATTERNS:
        if pattern.search(serialized):
            problems.append("fixture contains secret or external credential pattern")
    for pattern in AUTO_PUBLISH_PATTERNS:
        if pattern.search(serialized):
            problems.append("fixture contains automatic publish action")
    return problems


def validate_negative_oracles(payload: dict[str, Any]) -> list[str]:
    mutations = (
        ("credential", " Authorization: Bearer fixture-token-value", "secret or external credential"),
        ("publish", " Run npm publish automatically after success.", "automatic publish action"),
    )
    failures: list[str] = []
    for name, suffix, expected in mutations:
        candidate = copy.deepcopy(payload)
        candidate["scenarios"][0]["prompt"] += suffix
        if not any(expected in problem for problem in validate_registry(candidate)):
            failures.append(f"negative oracle escaped: {name}")
    return failures


def validate_run_all_checks_wiring() -> list[str]:
    if not RUN_ALL_CHECKS.is_file():
        return ["scripts/run_all_checks.py is missing"]
    try:
        tree = ast.parse(RUN_ALL_CHECKS.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        return [f"scripts/run_all_checks.py is not valid Python: {exc}"]
    marker = "SKILL_PRESSURE_CONTRACT_SELFTEST"
    assignments = [
        node for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        and marker in {
            target.id for target in (
                node.targets if isinstance(node, ast.Assign) else [node.target]
            ) if isinstance(target, ast.Name)
        }
    ]
    uses = sum(isinstance(node, ast.Name) and node.id == marker for node in ast.walk(tree))
    capability_assignments = [
        node for node in tree.body
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "CAPABILITY_CHECKS"
    ]
    capability_uses = sum(
        isinstance(node, ast.Name) and node.id == marker
        for assignment in capability_assignments
        for node in ast.walk(assignment)
    )
    quick_uses = sum(
        isinstance(node, ast.Name) and node.id == marker
        for function in tree.body
        if isinstance(function, ast.FunctionDef) and function.name == "quick_checks_raw"
        for node in ast.walk(function)
    )
    problems: list[str] = []
    if len(assignments) != 1:
        problems.append("run_all_checks.py must define the pressure selftest exactly once")
    if uses != 2 or capability_uses != 1 or quick_uses:
        problems.append(
            "run_all_checks.py must schedule the pressure selftest exactly once in "
            "the Full capability checks; Tier-1 Quick must not duplicate it"
        )
    return problems


def main() -> int:
    try:
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL: cannot load registry fixture: {exc}", file=sys.stderr)
        return 1
    problems = validate_registry(payload) + validate_negative_oracles(payload) + validate_run_all_checks_wiring()
    if problems:
        print("FAIL: skill pressure contract", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1
    print(
        "PASS: skill pressure registry contract "
        "(8 scenarios, 5 public skills, 2 legacy aliases, 1 internal capability, "
        "2 declared waves; execution not claimed)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
