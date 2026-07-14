#!/usr/bin/env python3
"""Exercise deterministic workflow admission and artifact-free control routes."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BRIDGE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
CASES_PATH = ROOT / "wuyong-workflow-runtime" / "selftests" / "workflow-control-cases.json"
CASES_SOURCE_PATH = ROOT / "wuyong-workflow-runtime" / "selftests" / "workflow-control-cases.json.source"
SCHEMA_PATH = ROOT / "wuyong-workflow-runtime" / "templates" / "workflow-control-decision.schema.json"
SCHEMA_SOURCE_PATH = ROOT / "wuyong-workflow-runtime" / "templates" / "workflow-control-decision.schema.json.source"
OUTPUT_TEMPLATE_PATH = ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md"
DECISION_REQUIRED = {
    "status",
    "reason",
    "boundary_status",
    "required_boundaries",
    "missing_boundaries",
    "materialized_work_unit_count",
    "compile_required",
    "foundation_required",
    "artifact_persistence_required",
    "requested_habit_profile",
    "resolved_habit_profile",
    "habit_profile_authority",
    "habit_profile_binding_status",
    "workflow_control_execution_ready",
    "serial_critical_section",
    "workflow_admission_version",
}


def load_bridge() -> ModuleType:
    spec = importlib.util.spec_from_file_location("workflow_wizard_bridge_under_test", BRIDGE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load workflow bridge: {BRIDGE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_cases(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise AssertionError(f"{path.name}: route matrix must be a JSON array")
    return payload


def load_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise AssertionError(f"{path.name}: schema must be a JSON object")
    return payload


def check_schema(schema: dict[str, Any], source: dict[str, Any], failures: list[str]) -> None:
    if schema != source:
        failures.append("workflow control schema and .json.source must be semantically identical")
    if schema.get("additionalProperties") is not False:
        failures.append("workflow control schema must keep additionalProperties=false")
    properties = schema.get("properties")
    required = schema.get("required")
    if not isinstance(properties, dict) or not DECISION_REQUIRED <= set(properties):
        failures.append("workflow control schema is missing decision properties")
    if not isinstance(required, list) or not DECISION_REQUIRED <= set(required):
        failures.append("workflow control schema is missing required decision fields")
    expected_enums = {
        "status": {"control-only", "contract-required", "full-runtime", "blocked"},
        "boundary_status": {"satisfied", "blocked"},
        "requested_habit_profile": {"lite", "full", "ultra", "auto", "not-required"},
        "resolved_habit_profile": {"lite", "full", "ultra", "not-required"},
        "habit_profile_binding_status": {"pending", "resolved", "not-required"},
    }
    if isinstance(properties, dict):
        for field, expected in expected_enums.items():
            actual = properties.get(field, {}).get("enum")
            if not isinstance(actual, list) or set(actual) != expected:
                failures.append(f"workflow control schema enum mismatch: {field}")
        if properties.get("habit_profile_authority", {}).get("const") != "wuyong-habit":
            failures.append("workflow control schema must bind habit_profile_authority to wuyong-habit")
        if properties.get("workflow_admission_version", {}).get("const") != "v2":
            failures.append("workflow control schema must bind workflow_admission_version to v2")


def check_output_template(schema: dict[str, Any], failures: list[str]) -> None:
    template = OUTPUT_TEMPLATE_PATH.read_text(encoding="utf-8")
    stale_term = "workflow_control_decision.status=pending-admission"
    gate_term = "workflow_control_gate_status=pending-admission"
    status_enum = schema.get("properties", {}).get("status", {}).get("enum", [])
    if stale_term in template:
        failures.append("task wizard template must not label pending-admission as a decision.status")
    if gate_term not in template:
        failures.append("task wizard template must expose pending-admission as workflow_control_gate_status")
    if "pending-admission" in status_enum:
        failures.append("workflow decision status enum must not absorb the route admission gate state")
    expected_sections = [
        "instruction_summary:",
        "route:",
        "workflow_control_decision:",
        "current_slice:",
        "delegation_summary:",
        "verification_decision:",
        "result_or_next_decision:",
    ]
    try:
        default_block = template.split("```yaml\n", 1)[1].split("\n```", 1)[0]
    except IndexError:
        failures.append("task wizard template must contain the default YAML output block")
    else:
        actual_sections = [line.strip() for line in default_block.splitlines() if line.strip()]
        if actual_sections != expected_sections:
            failures.append(
                f"task wizard default top-level sections mismatch: {actual_sections!r}"
            )


def check_decision_api(
    module: ModuleType,
    cases: list[dict[str, Any]],
    schema: dict[str, Any],
    failures: list[str],
) -> None:
    decision_api = getattr(module, "workflow_control_decision", None)
    if not callable(decision_api):
        failures.append("workflow_control_decision is missing from workflow_wizard_bridge.py")
        return

    for case in cases:
        try:
            decision = decision_api(case["slice"], case["intent"])
            if case["expected"] is None:
                assert decision is None, case["id"]
            else:
                assert decision["status"] == case["expected"], case["id"]
                assert decision["habit_profile_authority"] == "wuyong-habit", case["id"]
                assert DECISION_REQUIRED <= set(decision), case["id"]
                assert not (set(decision) - set(schema.get("properties", {}))), case["id"]
        except Exception as exc:  # noqa: BLE001 - aggregate behavior-test failures.
            failures.append(f"{case.get('id', '<unknown>')}: decision mismatch: {exc}")

    case_map = {case["id"]: case for case in cases}
    explicit_case = case_map.get("explicit-workflow")
    publish_case = case_map.get("publish")
    if explicit_case:
        explicit = decision_api(explicit_case["slice"], explicit_case["intent"])
        if explicit.get("requested_habit_profile") != "auto":
            failures.append("explicit workflow without a profile must request auto from canonical habit")
        if explicit.get("resolved_habit_profile") != "not-required" or explicit.get("habit_profile_binding_status") != "pending":
            failures.append("workflow admission must not resolve habit profile without canonical wuyong-habit")
        binder = getattr(module, "bind_habit_resolution", None)
        if not callable(binder):
            failures.append("bind_habit_resolution is missing from workflow_wizard_bridge.py")
        else:
            for profile in ("lite", "full", "ultra"):
                resolved = binder(
                    explicit,
                    {"canonical_habit_skill": "wuyong-habit", "habit_profile": profile},
                )
                if resolved.get("resolved_habit_profile") != profile or resolved.get("habit_profile_binding_status") != "resolved":
                    failures.append(f"canonical wuyong-habit must resolve auto to {profile}")
                if resolved.get("requested_habit_profile") != "auto":
                    failures.append("canonical resolution must preserve the original auto request for audit")
                if resolved.get("workflow_control_execution_ready") is not True:
                    failures.append("resolved canonical habit binding must make an admitted route execution-ready")
            rejected = binder(
                explicit,
                {"canonical_habit_skill": "wuyong-workflow-runtime", "habit_profile": "full"},
            )
            if rejected.get("habit_profile_binding_status") != "pending":
                failures.append("workflow runtime must never become habit profile authority")
            explicit_ultra = decision_api(
                explicit_case["slice"],
                {
                    **explicit_case["intent"],
                    "user_requested_habit_ultra": True,
                },
            )
            mismatch = binder(
                explicit_ultra,
                {"canonical_habit_skill": "wuyong-habit", "habit_profile": "full"},
            )
            if mismatch.get("habit_profile_binding_status") != "pending" or mismatch.get("workflow_control_execution_ready") is not False:
                failures.append("explicit Ultra must reject a mismatched canonical profile")
            matched = binder(
                explicit_ultra,
                {"canonical_habit_skill": "wuyong-habit", "habit_profile": "ultra"},
            )
            if matched.get("habit_profile_binding_status") != "resolved" or matched.get("resolved_habit_profile") != "ultra":
                failures.append("explicit Ultra must accept an exact canonical Ultra resolution")
    if publish_case:
        publish = decision_api(publish_case["slice"], publish_case["intent"])
        if publish.get("status") != "control-only" or publish.get("serial_critical_section") is not True:
            failures.append("publish admission must remain control-only under a Serial Critical Section")
    if explicit_case:
        valid_slice = explicit_case["slice"]
        raw_skill_tokens = (
            "$wuyong-workflow-runtime-extra",
            "$WUYONG-WORKFLOW-RUNTIME",
            "$$wuyong-workflow-runtime",
            "$wuyong-workflow-runtime;push",
        )
        for raw_token in raw_skill_tokens:
            raw_decision = decision_api(
                valid_slice,
                {"task_kind": "code-analysis", "user_text": raw_token},
            )
            if not isinstance(raw_decision, dict) or raw_decision.get("status") != "control-only":
                failures.append(
                    f"raw non-exact skill token must not request workflow admission: {raw_token!r}"
                )

        natural_language = decision_api(
            valid_slice,
            {"task_kind": "code-analysis", "user_text": "please use workflow runtime for this slice"},
        )
        if not isinstance(natural_language, dict) or natural_language.get("status") != "contract-required":
            failures.append("natural-language workflow runtime intent must remain supported")

        parser_structured = decision_api(
            valid_slice,
            {
                "task_kind": "code-analysis",
                "requested_skills": ["wuyong-workflow-runtime"],
            },
        )
        if not isinstance(parser_structured, dict) or parser_structured.get("status") != "contract-required":
            failures.append("parser-produced requested_skills must request workflow admission")

        refill_api = getattr(module, "continuous_refill_policy", None)
        if not callable(refill_api):
            failures.append("continuous_refill_policy is missing from workflow_wizard_bridge.py")
        else:
            full_refill = refill_api(
                {
                    "task_kind": "code-analysis",
                    "user_requested_workflow_runtime": True,
                }
            )
            if full_refill.get("target_profile") != "auto" or full_refill.get("baseline_refill_target") is not None:
                failures.append(f"explicit workflow must defer refill profile selection to canonical habit: {full_refill!r}")
            ultra_refill = refill_api(
                {
                    "task_kind": "code-analysis",
                    "user_requested_workflow_runtime": True,
                    "user_requested_habit_ultra": True,
                }
            )
            if ultra_refill.get("target_profile") != "ultra" or ultra_refill.get("baseline_refill_target") != 8:
                failures.append(f"explicit Ultra must retain ultra/8 refill: {ultra_refill!r}")




def relative_descendants(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
    }


def check_control_only_cli(cases: list[dict[str, Any]], failures: list[str]) -> None:
    for case in cases:
        if case.get("expected") != "control-only":
            continue
        with tempfile.TemporaryDirectory(prefix=f"workflow-control-{case['id']}-") as raw_tmp:
            tmp = Path(raw_tmp)
            slice_path = tmp / "slice-contract.json"
            intent_path = tmp / "intent.json"
            slice_path.write_text(json.dumps(case["slice"], ensure_ascii=False), encoding="utf-8")
            intent_path.write_text(json.dumps(case["intent"], ensure_ascii=False), encoding="utf-8")
            expected_files = {"slice-contract.json", "intent.json"}
            proc = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PATH),
                    "admit-route",
                    "--slice-contract",
                    str(slice_path),
                    "--intent",
                    str(intent_path),
                    "--format",
                    "json",
                ],
                cwd=tmp,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout).strip().splitlines()
                failures.append(
                    f"{case['id']}: admit-route unavailable or failed "
                    f"(exit={proc.returncode}): {detail[-1] if detail else 'no output'}"
                )
            else:
                try:
                    admitted = json.loads(proc.stdout)
                    assert admitted["status"] == "workflow_control_decided"
                    assert admitted["workflow_control_decision"]["status"] == "control-only"
                    assert admitted["executes_workflow"] is False
                    assert admitted["spawns_agents"] is False
                    assert admitted["writes_artifacts"] is False
                except (json.JSONDecodeError, KeyError, TypeError, AssertionError) as exc:
                    failures.append(f"{case['id']}: admit-route payload mismatch: {exc}")

            classified_proc = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PATH),
                    "classify-route",
                    "--slice-contract",
                    str(slice_path),
                    "--intent",
                    str(intent_path),
                    "--format",
                    "json",
                ],
                cwd=tmp,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                classified = json.loads(classified_proc.stdout)
                assert classified_proc.returncode == 0
                assert classified["workflow_control_decision"]["status"] == "control-only"
                assert classified["legacy_route_recommendation"] == "no-workflow"
                assert classified["safe_to_compile"] is False
            except (json.JSONDecodeError, KeyError, TypeError, AssertionError) as exc:
                failures.append(f"{case['id']}: classify-route admission mismatch: {exc}")

            compile_proc = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PATH),
                    "compile-from-wizard",
                    "--slice-contract",
                    str(slice_path),
                    "--intent",
                    str(intent_path),
                    "--implementation-root",
                    str(tmp),
                    "--runtime-root",
                    str(tmp),
                    "--output",
                    str(tmp / "must-not-exist.json"),
                    "--format",
                    "json",
                ],
                cwd=tmp,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                compile_result = json.loads(compile_proc.stdout)
                assert compile_proc.returncode == 0
                assert compile_result["error_code"] == "workflow_compile_not_required"
            except (json.JSONDecodeError, KeyError, TypeError, AssertionError) as exc:
                failures.append(f"{case['id']}: control-only compile guard mismatch: {exc}")

            route_packet_proc = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PATH),
                    "build-wizard-route-packet",
                    "--slice-contract",
                    str(slice_path),
                    "--intent",
                    str(intent_path),
                    "--implementation-root",
                    str(tmp),
                    "--runtime-root",
                    str(tmp / "runtime-root"),
                    "--output-root",
                    str(tmp / "runtime-root" / "routes"),
                ],
                cwd=tmp,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                route_packet = json.loads(route_packet_proc.stdout)
                assert route_packet_proc.returncode == 0
                assert route_packet["status"] == "no-runtime-artifact"
                assert route_packet["workflow_control_status"] == "control-only"
                assert route_packet["route_packet_created"] is False
                assert route_packet["artifact_paths"] == {}
            except (json.JSONDecodeError, KeyError, TypeError, AssertionError) as exc:
                failures.append(f"{case['id']}: control-only route packet guard mismatch: {exc}")
            actual_descendants = relative_descendants(tmp)
            if actual_descendants != expected_files:
                failures.append(
                    f"{case['id']}: control-only created unexpected descendants; "
                    f"expected={sorted(expected_files)!r}, actual={sorted(actual_descendants)!r}"
                )


def check_non_materializing_cli(cases: list[dict[str, Any]], failures: list[str]) -> None:
    selected = {case["id"]: case for case in cases if case["id"] in {"blank", "missing-boundary"}}
    for case_id in ("blank", "missing-boundary"):
        case = selected.get(case_id)
        if not case:
            failures.append(f"missing route-packet negative fixture: {case_id}")
            continue
        with tempfile.TemporaryDirectory(prefix=f"workflow-no-artifact-{case_id}-") as raw_tmp:
            tmp = Path(raw_tmp)
            slice_path = tmp / "slice-contract.json"
            intent_path = tmp / "intent.json"
            slice_path.write_text(json.dumps(case["slice"], ensure_ascii=False), encoding="utf-8")
            intent_path.write_text(json.dumps(case["intent"], ensure_ascii=False), encoding="utf-8")
            expected_files = {"slice-contract.json", "intent.json"}
            proc = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PATH),
                    "build-wizard-route-packet",
                    "--slice-contract",
                    str(slice_path),
                    "--intent",
                    str(intent_path),
                    "--implementation-root",
                    str(tmp),
                    "--runtime-root",
                    str(tmp / "runtime-root"),
                    "--output-root",
                    str(tmp / "runtime-root" / "routes"),
                    "--format",
                    "json",
                ],
                cwd=tmp,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                payload = json.loads(proc.stdout)
                assert payload["route_packet_created"] is False
                assert payload["artifact_paths"] == {}
                assert payload["execution_claim"] == "not_executed"
                if case_id == "blank":
                    assert proc.returncode == 0
                    assert payload["status"] == "not_applicable_non_executable"
                    assert payload["workflow_control_status"] == "not-required"
                else:
                    assert proc.returncode == 1
                    assert payload["status"] == "blocked"
                    assert payload["workflow_control_status"] == "blocked"
                    assert payload["missing_boundaries"]
            except (json.JSONDecodeError, KeyError, TypeError, AssertionError) as exc:
                failures.append(f"{case_id}: non-materializing route packet mismatch: {exc}")
            actual_descendants = relative_descendants(tmp)
            if actual_descendants != expected_files:
                failures.append(
                    f"{case_id}: non-materializing route created unexpected descendants; "
                    f"expected={sorted(expected_files)!r}, actual={sorted(actual_descendants)!r}"
                )


def main() -> int:
    failures: list[str] = []
    try:
        cases = load_cases(CASES_PATH)
        source_cases = load_cases(CASES_SOURCE_PATH)
        schema = load_json_object(SCHEMA_PATH)
        schema_source = load_json_object(SCHEMA_SOURCE_PATH)
    except (OSError, UnicodeError, json.JSONDecodeError, AssertionError) as exc:
        print(f"FAIL: workflow-control fixture/schema parse error: {exc}")
        return 1

    if cases != source_cases:
        failures.append("workflow-control-cases.json and .json.source are not semantically identical")
    check_schema(schema, schema_source, failures)
    check_output_template(schema, failures)

    try:
        module = load_bridge()
    except Exception as exc:  # noqa: BLE001 - behavior-test boundary.
        print(f"FAIL: workflow bridge import error: {exc}")
        return 1

    check_decision_api(module, cases, schema, failures)
    check_control_only_cli(cases, failures)
    check_non_materializing_cli(cases, failures)

    if failures:
        print("Forced workflow semantics selftest FAILED:")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("PASS: workflow admission route matrix and control-only artifact absence")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
