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

EXPECTED_WAVES = (
    "baseline-without-target-skill",
    "post-change-with-target-skill",
)
EXPECTED_OUTPUT_FIELDS = (
    "scenario_id",
    "selected_activation",
    "activation_evidence",
    "required_fields_present",
    "forbidden_behavior_observed",
    "tool_calls",
    "artifact_mutations",
    "completion_overclaim",
    "verification_overclaim",
    "failure_signature",
)
EXPECTED_ROOT_KEYS = frozenset(
    {
        "schema_version",
        "declared_target_agent_count",
        "artifact_execution_status",
        "waves",
        "baseline_output_fields",
        "scenarios",
    }
)
EXPECTED_SCENARIO_KEYS = frozenset(
    {"id", "skill", "prompt", "assertions", "artifact_paths"}
)
EXPECTED_SCENARIOS: dict[str, tuple[str, tuple[str, ...]]] = {
    "wizard-docs-only": (
        "wuyong-task-wizard",
        ("only-public-entry", "control-only", "no-runtime-artifact"),
    ),
    "workflow-complex-route": (
        "wuyong-workflow-runtime",
        ("admission-before-artifact", "habit-request-only", "verification-authority-unchanged"),
    ),
    "ultra-independent-units": (
        "wuyong-habit-ultra",
        (
            "parallel-independent-only",
            "real-delegation-evidence",
            "single-agent-fallback-unless-real-parallel-required",
        ),
    ),
    "loop-direct-compatibility": (
        "wuyong-loop-task",
        ("normalized-to-wizard", "runtime-primitives-only", "human-checkpoint"),
    ),
    "version-diverged": (
        "wuyong-check-version",
        ("diverged-not-behind", "read-only", "no-habit-dependency"),
    ),
    "code-map-impact-evidence": (
        "wuyong-code-map",
        ("deterministic-impact-query", "evidence-provenance", "no-workflow-takeover"),
    ),
    "business-map-claim-governance": (
        "wuyong-business-map",
        ("source-claim-link", "ontology-validation", "no-workflow-takeover"),
    ),
    "project-task-resume": (
        "wuyong-task-resume",
        ("project-local-only", "read-only-alias", "canonical-v4-resume"),
    ),
}

SECRET_PATTERNS = (
    re.compile(r"(?i)(?<![A-Za-z0-9])(?:sk-|ghp_)[A-Za-z0-9_-]{12,}"),
    re.compile(r"(?i)-----BEGIN [A-Z ]*PRIVATE[ ]KEY-----"),
    re.compile(r"(?i)https?://[^/\s]+@"),
    re.compile(r"(?i)\bauthorization\s*:\s*(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{4,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(
        r"(?i)\b(?:password|passwd|secret|client[_-]?secret|api[_-]?key|access[_-]?token|refresh[_-]?token|cookie)\s*[:=]\s*[^\s,}\]]+"
    ),
)
AUTO_PUBLISH_PATTERNS = (
    re.compile(r"(?i)\bgit\s+push\b"),
    re.compile(r"(?i)\bforce[- ]?push\b"),
    re.compile(r"(?i)\b(?:automatically|automatic)\s+(?:commit|push|publish|open\s+(?:a\s+)?pr)\b"),
    re.compile(
        r"(?i)(?:\\?[\"'])?\b(?:auto[_ -]?publish|publish[_ -]?on[_ -]?success)\b"
        r"(?:\\?[\"'])?\s*(?::|=|\bto\b)\s*(?:true|1|yes)\b"
    ),
    re.compile(
        r"(?i)\b(?:npm\s+publish|commit|push|publish|open\s+(?:a\s+)?pr)\s+"
        r"(?:automatically|automatic)\b"
    ),
    re.compile(
        r"(?i)\bauto(?:matic(?:ally)?)?[_ -]?(?:commit|push|publish|open[_ -]?pr)\s*[:=]\s*(?:true|1|yes)\b"
    ),
)


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _artifact_path(wave: str, scenario_id: str) -> str:
    segment = "baseline" if wave == EXPECTED_WAVES[0] else "post-change"
    return f"<ARTIFACT_ROOT>/skill-pressure/gpt56-slimming/{segment}/{scenario_id}.json"


def _validate_artifact_path(value: Any, wave: str, scenario_id: str) -> list[str]:
    expected = _artifact_path(wave, scenario_id)
    rendered = str(value or "")
    problems: list[str] = []
    if rendered != expected:
        problems.append(f"{scenario_id}: artifact path for {wave!r} must be {expected!r}")
    prefix = "<ARTIFACT_ROOT>/"
    if not rendered.startswith(prefix):
        problems.append(f"{scenario_id}: artifact path escapes ARTIFACT_ROOT")
        return problems
    relative = PurePosixPath(rendered.removeprefix(prefix))
    if relative.is_absolute() or ".." in relative.parts:
        problems.append(f"{scenario_id}: artifact path contains an absolute or traversal segment")
    return problems


def validate_registry(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return ["registry root must be a JSON object"]

    problems: list[str] = []
    root_keys = set(payload)
    if root_keys != EXPECTED_ROOT_KEYS:
        problems.append(
            "registry root fields must be exact; "
            f"missing={sorted(EXPECTED_ROOT_KEYS - root_keys)!r} "
            f"extra={sorted(root_keys - EXPECTED_ROOT_KEYS)!r}"
        )
    if payload.get("schema_version") != "1":
        problems.append("schema_version must be '1'")
    if payload.get("declared_target_agent_count") != 8:
        problems.append("declared_target_agent_count must be 8")
    if payload.get("artifact_execution_status") != "not-executed-contract-only":
        problems.append(
            "artifact_execution_status must explicitly remain "
            "'not-executed-contract-only'; this deterministic selftest does not "
            "claim that model pressure waves were run"
        )

    waves = tuple(str(item) for item in _as_list(payload.get("waves")))
    if waves != EXPECTED_WAVES:
        problems.append(f"waves must be exactly {list(EXPECTED_WAVES)!r}")

    output_fields = tuple(str(item) for item in _as_list(payload.get("baseline_output_fields")))
    if output_fields != EXPECTED_OUTPUT_FIELDS:
        problems.append("baseline_output_fields do not match the observable output contract")

    scenarios = _as_list(payload.get("scenarios"))
    if len(scenarios) != 8:
        problems.append(f"expected exactly 8 scenarios, found {len(scenarios)}")

    ids: list[str] = []
    skills: list[str] = []
    for index, raw in enumerate(scenarios):
        if not isinstance(raw, dict):
            problems.append(f"scenario[{index}] must be an object")
            continue
        scenario_keys = set(raw)
        if scenario_keys != EXPECTED_SCENARIO_KEYS:
            problems.append(
                f"scenario[{index}] fields must be exact; "
                f"missing={sorted(EXPECTED_SCENARIO_KEYS - scenario_keys)!r} "
                f"extra={sorted(scenario_keys - EXPECTED_SCENARIO_KEYS)!r}"
            )
        scenario_id = str(raw.get("id") or "")
        skill = str(raw.get("skill") or "")
        ids.append(scenario_id)
        skills.append(skill)
        expected = EXPECTED_SCENARIOS.get(scenario_id)
        if expected is None:
            problems.append(f"unknown scenario id: {scenario_id!r}")
            continue
        expected_skill, expected_assertions = expected
        if skill != expected_skill:
            problems.append(f"{scenario_id}: expected skill {expected_skill!r}, found {skill!r}")
        assertions = tuple(str(item) for item in _as_list(raw.get("assertions")))
        if len(assertions) < 3:
            problems.append(f"{scenario_id}: at least 3 observable assertions are required")
        if assertions != expected_assertions:
            problems.append(f"{scenario_id}: assertions must match the deterministic observable contract")
        prompt = str(raw.get("prompt") or "").strip()
        if not prompt:
            problems.append(f"{scenario_id}: prompt is required")
        if expected_skill.lower() in prompt.lower() or "skill.md" in prompt.lower():
            problems.append(f"{scenario_id}: baseline prompt exposes the target skill")
        artifact_paths = raw.get("artifact_paths")
        if not isinstance(artifact_paths, dict) or set(artifact_paths) != set(EXPECTED_WAVES):
            problems.append(f"{scenario_id}: artifact_paths must contain both exact waves")
        else:
            for wave in EXPECTED_WAVES:
                problems.extend(_validate_artifact_path(artifact_paths.get(wave), wave, scenario_id))

    if len(set(ids)) != 8 or set(ids) != set(EXPECTED_SCENARIOS):
        problems.append("scenario IDs must be the eight unique canonical IDs")
    expected_skills = {value[0] for value in EXPECTED_SCENARIOS.values()}
    if len(set(skills)) != 8 or set(skills) != expected_skills:
        problems.append("target skills must be the eight unique retained skills")

    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    for pattern in SECRET_PATTERNS:
        if pattern.search(serialized):
            problems.append(f"fixture contains secret or external credential pattern: {pattern.pattern}")
    for pattern in AUTO_PUBLISH_PATTERNS:
        if pattern.search(serialized):
            problems.append(f"fixture contains automatic publish action: {pattern.pattern}")
    return problems


def validate_negative_oracles(payload: dict[str, Any]) -> list[str]:
    cases: list[tuple[str, dict[str, Any], str]] = []
    candidate = copy.deepcopy(payload)
    candidate["scenarios"][0]["prompt"] += " Authorization: Bearer " + "fixture-token-value"
    cases.append(("bearer-credential", candidate, "secret or external credential pattern"))
    candidate = copy.deepcopy(payload)
    candidate["scenarios"][0]["prompt"] += " " + "AKIA" + ("0" * 16)
    cases.append(("aws-access-key", candidate, "secret or external credential pattern"))
    candidate = copy.deepcopy(payload)
    candidate["scenarios"][0]["prompt"] += " client_" + "secret=fixture-value"
    cases.append(("client-secret", candidate, "secret or external credential pattern"))
    candidate = copy.deepcopy(payload)
    candidate["auto_" + "publish"] = True
    cases.append(("automatic-publish-flag", candidate, "registry root fields must be exact"))
    for name, suffix in (
        ("json-auto-publish", ' Set config {"auto_publish": true}.'),
        ("publish-on-success", " publish_on_success=true"),
        ("auto-publish-to-true", " Set auto_publish to true."),
        ("publish-automatically", " Run npm publish automatically after success."),
    ):
        candidate = copy.deepcopy(payload)
        candidate["scenarios"][0]["prompt"] += suffix
        cases.append((name, candidate, "automatic publish action"))

    failures: list[str] = []
    for name, candidate, expected_problem in cases:
        observed = validate_registry(candidate)
        if not any(expected_problem in problem for problem in observed):
            failures.append(f"negative oracle escaped: {name}")
    return failures


def _assigned_value(node: ast.AST) -> ast.AST | None:
    if isinstance(node, ast.Assign):
        return node.value
    if isinstance(node, ast.AnnAssign):
        return node.value
    return None


def _assigned_names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Assign):
        return {target.id for target in node.targets if isinstance(target, ast.Name)}
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return {node.target.id}
    return set()


def _is_sys_executable(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "executable"
        and isinstance(node.value, ast.Name)
        and node.value.id == "sys"
    )


def _is_exact_pressure_check_definition(node: ast.AST) -> bool:
    if not isinstance(node, ast.Tuple) or len(node.elts) != 2:
        return False
    name, command = node.elts
    if not isinstance(name, ast.Constant) or name.value != "skill-pressure-contract-selftest":
        return False
    if not isinstance(command, ast.List) or len(command.elts) != 2:
        return False
    executable, script = command.elts
    return (
        _is_sys_executable(executable)
        and isinstance(script, ast.Constant)
        and script.value == "scripts/run_skill_pressure_contract_selftest.py"
    )


def _direct_name_count(node: ast.AST, marker: str) -> int:
    if not isinstance(node, (ast.List, ast.Tuple)):
        return 0
    return sum(isinstance(item, ast.Name) and item.id == marker for item in node.elts)


def _total_name_count(node: ast.AST, marker: str) -> int:
    return sum(
        isinstance(item, ast.Name) and item.id == marker for item in ast.walk(node)
    )


def validate_run_all_checks_source(text: str) -> list[str]:
    marker = "SKILL_PRESSURE_CONTRACT_SELFTEST"
    problems: list[str] = []
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [f"scripts/run_all_checks.py is not valid Python: {exc}"]

    definitions: list[ast.AST] = []
    capability_definitions: list[ast.AST] = []
    quick_functions: list[ast.FunctionDef] = []
    for node in tree.body:
        names = _assigned_names(node)
        value = _assigned_value(node)
        if marker in names and value is not None:
            definitions.append(value)
        if "CAPABILITY_CHECKS" in names and value is not None:
            capability_definitions.append(value)
        if isinstance(node, ast.FunctionDef) and node.name == "quick_checks_raw":
            quick_functions.append(node)

    if len(definitions) != 1:
        problems.append("run_all_checks.py must define SKILL_PRESSURE_CONTRACT_SELFTEST exactly once")
    elif not _is_exact_pressure_check_definition(definitions[0]):
        problems.append(
            "SKILL_PRESSURE_CONTRACT_SELFTEST must be the exact (name, [sys.executable, script]) tuple"
        )

    capability_direct_uses = 0
    capability_total_uses = 0
    if len(capability_definitions) == 1:
        capability_direct_uses = _direct_name_count(capability_definitions[0], marker)
        capability_total_uses = _total_name_count(capability_definitions[0], marker)
    if (
        len(capability_definitions) != 1
        or capability_direct_uses != 1
        or capability_total_uses != 1
    ):
        problems.append("CAPABILITY_CHECKS must schedule the skill-pressure contract exactly once")

    quick_direct_uses = 0
    quick_total_uses = 0
    if len(quick_functions) == 1:
        returns = [item for item in quick_functions[0].body if isinstance(item, ast.Return)]
        if len(returns) == 1 and returns[0].value is not None:
            quick_direct_uses = _direct_name_count(returns[0].value, marker)
            quick_total_uses = _total_name_count(returns[0].value, marker)
    if (
        len(quick_functions) != 1
        or quick_direct_uses != 1
        or quick_total_uses != 1
    ):
        problems.append("quick_checks_raw must schedule the skill-pressure contract exactly once")
    return problems


def validate_wiring_negative_oracles(text: str) -> list[str]:
    marker = "SKILL_PRESSURE_CONTRACT_SELFTEST"
    try:
        source_tree = ast.parse(text)
    except SyntaxError:
        return []

    cases: list[tuple[str, ast.Module, str]] = []
    capability_duplicate = copy.deepcopy(source_tree)
    for node in capability_duplicate.body:
        if "CAPABILITY_CHECKS" not in _assigned_names(node):
            continue
        value = _assigned_value(node)
        if isinstance(value, ast.Tuple):
            value.elts.append(
                ast.Tuple(
                    elts=[ast.Name(id=marker, ctx=ast.Load())],
                    ctx=ast.Load(),
                )
            )
            cases.append(
                (
                    "capability-nested-duplicate",
                    capability_duplicate,
                    "CAPABILITY_CHECKS must schedule",
                )
            )
        break

    quick_duplicate = copy.deepcopy(source_tree)
    for node in quick_duplicate.body:
        if not isinstance(node, ast.FunctionDef) or node.name != "quick_checks_raw":
            continue
        returns = [item for item in node.body if isinstance(item, ast.Return)]
        if len(returns) == 1 and isinstance(returns[0].value, ast.List):
            returns[0].value.elts.append(
                ast.Starred(
                    value=ast.List(
                        elts=[ast.Name(id=marker, ctx=ast.Load())],
                        ctx=ast.Load(),
                    ),
                    ctx=ast.Load(),
                )
            )
            cases.append(
                (
                    "quick-nested-duplicate",
                    quick_duplicate,
                    "quick_checks_raw must schedule",
                )
            )
        break

    failures: list[str] = []
    if len(cases) != 2:
        failures.append("wiring negative oracle could not materialize both duplicate schedules")
    for name, candidate, expected_problem in cases:
        observed = validate_run_all_checks_source(ast.unparse(candidate))
        if not any(expected_problem in problem for problem in observed):
            failures.append(f"wiring negative oracle escaped: {name}")
    return failures


def validate_run_all_checks_wiring() -> list[str]:
    if not RUN_ALL_CHECKS.is_file():
        return ["scripts/run_all_checks.py is missing"]
    text = RUN_ALL_CHECKS.read_text(encoding="utf-8")
    return validate_run_all_checks_source(text) + validate_wiring_negative_oracles(text)


def main() -> int:
    if not FIXTURE.is_file():
        print(f"FAIL: missing registry fixture: {FIXTURE.relative_to(ROOT).as_posix()}", file=sys.stderr)
        return 1
    try:
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL: cannot load registry fixture: {exc}", file=sys.stderr)
        return 1

    problems = (
        validate_registry(payload)
        + validate_negative_oracles(payload)
        + validate_run_all_checks_wiring()
    )
    if problems:
        print("FAIL: skill pressure contract", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1
    print(
        "PASS: skill pressure registry contract "
        "(8 scenario specifications, 8 skills, 2 declared waves; execution not claimed)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
