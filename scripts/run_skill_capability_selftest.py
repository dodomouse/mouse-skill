#!/usr/bin/env python3
"""Negative and drift selftests for capability metadata tooling."""

from __future__ import annotations

import copy
import importlib.machinery
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def _load_canonical_capability_library():
    source = Path(__file__).resolve().with_name("skill_capability_lib.py.source")
    loader = importlib.machinery.SourceFileLoader("skill_capability_lib", str(source))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise RuntimeError(f"cannot load canonical capability library: {source}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


skill_capability_lib = _load_canonical_capability_library()
from build_skill_capability_registry import run as run_build_registry
from run_trigger_eval_selftest import run_selftest as run_trigger_selftest
from skill_capability_lib import CAPABILITY_FILENAME, stable_json, sync_capabilities, validate_capabilities


def base_capability(name: str, version: str, path: str, public_entry: bool = False) -> dict[str, Any]:
    return {
        "context": {
            "pointer_manifest": "registry/context-pointers.json",
            "token_estimate_divisor": 4,
        },
        "governance": {
            "behavior_delta": {"evidence": [], "measurement_status": "not_measured"},
            "deterministic_value": "medium",
            "native_capability_overlap": "unknown",
            **(
                {
                    "knowledge_site_views": {
                        "fact_model": "shared-normalized-fact-model",
                        "default_view": "reader",
                        "entrypoints": {
                            "reader": "index.html",
                            "reviewer": "review/index.html",
                        },
                        "internal_review_fields": {
                            "reader": False,
                            "reviewer": True,
                        },
                        "search_indexes": {
                            "reader": "reader-search-index.json",
                            "reviewer": "review/search-index.json",
                            "isolation": "separate-projections",
                        },
                    }
                }
                if name == "wuyong-business-knowledge"
                else {}
            ),
        },
        "invocation": {
            "internal_only": False,
            "model_discoverable": name != "wuyong-task-resume",
            "user_entry": name in skill_capability_lib.DIRECT_ACTIVATION_ALLOWED,
        },
        "notes": {
            "human_summary": f"Synthetic capability for {name}.",
            "manual_review_required": False,
            "unknowns": [],
        },
        "metadata_sync": {
            "generated_fields": [
                "skill",
                "routing.references",
                "routing.templates",
                "routing.selftests",
                "validation.required_files",
                "validation.commands",
            ],
            "last_synced_at": "2026-05-09T00:00:00Z",
            "manual_fields": [
                "scheduling",
                "risk",
                "notes",
                "validation.trigger_eval_cases",
            ],
            "mode": "hybrid",
            "source_hashes": {},
            "sync_tool": "scripts/sync_skill_capabilities_source_adapter.py.source",
        },
        "risk": {
            "forbidden_operations": ["no destructive operation in synthetic fixture"],
            "may_access_credentials": False,
            "may_access_network": False,
            "may_commit": False,
            "may_push": False,
            "raw_evidence_policy": "none",
            "reads": ["synthetic-docs"],
            "requires_user_confirmation": [],
            "risk_level": "low",
            "runs_commands": False,
            "uses_git": False,
            "writes": [],
        },
        "routing": {
            "canonical_internal_name": name,
            "direct_activation": {
                "allowed": public_entry,
                "syntax": ["$wuyong-task-wizard <instruction>"] if public_entry else [],
                "reason": "synthetic public entry" if public_entry else "not directly activated; routed by wuyong-task-wizard",
            },
            "public_menu_visible": False,
            "references": [],
            "selftests": [],
            "templates": [],
            "wizard_branches": [],
        },
        "scheduling": {
            "activation_priority": "required" if public_entry else "internal-only",
            "compatible_skills": [],
            "conflicting_skills": [],
            "intent_signatures": [f"synthetic trigger for {name}"],
            "menu_branches": [],
            "when_not_to_use": [f"unrelated request for {name}"],
            "when_to_use": [f"use {name} in synthetic fixture"],
            **(
                {
                    "solution_discussion": {
                        "agreement_requires_evidence": True,
                        "challenge_user_assumptions": True,
                        "epistemic_status_of_user_judgment": "claim_to_verify_not_default_truth",
                        "preferred_response": "evidence_tradeoffs_counterexamples_and_better_alternatives",
                        "prohibited_behaviors": [
                            "sycophancy",
                            "flattery",
                            "agreement_for_user_appeasement",
                            "unsupported_praise",
                        ],
                        "uncertainty_must_be_explicit": True,
                        "user_goal_boundary": "preserve_requested_outcome_unless_ambiguous_unsafe_or_unauthorized",
                    },
                    "scope_session_diagnostics": {
                        "operation": "diagnose-session",
                        "classifications": [
                            "active",
                            "stale",
                            "closed",
                            "legacy",
                            "corrupt",
                            "foreign-task",
                            "same-task-resume",
                        ],
                        "read_only": True,
                        "auto_delete": False,
                        "silent_migration": False,
                        "legacy_upgrade_trigger": "explicit-load-only",
                        "new_task_blocking_condition": "live-active-write-lease-only",
                    },
                }
                if name == "wuyong-task-wizard"
                else {}
            ),
        },
        "schema_version": "1.0",
        "skill": {
            "name": name,
            "path": path,
            "public_entry": public_entry,
            "role": "public-entry" if public_entry else "internal-support",
            "source_of_truth": {
                "skill_md": f"{path}/SKILL.md",
                "version_file": f"{path}/VERSION",
                "version_registry": "wuyong-skill-versions.md",
            },
            "version": version,
        },
        "validation": {
            "commands": [
                "python3 scripts/validate_skill_capabilities_source_adapter.py.source"
            ],
            "covered_by": ["synthetic capability selftest"],
            "required_files": ["SKILL.md", "VERSION", CAPABILITY_FILENAME],
            "required_markers": [name],
            "trigger_eval_cases": {
                "should_not_trigger": [f"unrelated request for {name}"],
                "should_trigger": [f"synthetic user intent for {name}"],
            },
        },
    }


def write_skill(root: Path, name: str, version: str, public_entry: bool = False) -> None:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_dir.joinpath("SKILL.md").write_text(
        f"---\nname: {name}\ndescription: synthetic fixture for {name}\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    skill_dir.joinpath("VERSION").write_text(version + "\n", encoding="utf-8")
    skill_dir.joinpath(CAPABILITY_FILENAME).write_text(
        stable_json(base_capability(name, version, name, public_entry=public_entry)),
        encoding="utf-8",
    )


def write_registry(root: Path, skills: list[tuple[str, str]]) -> None:
    data = {
        "skills": [
            {
                "description": f"synthetic fixture for {name}",
                "name": name,
                "path": name,
                "version": version,
            }
            for name, version in skills
        ],
        "updated_at": "2026-05-09",
    }
    root.joinpath("wuyong-skill-versions.md").write_text(
        "# Wuyong Skill Versions\n\n```json\n" + stable_json(data) + "```\n",
        encoding="utf-8",
    )


def write_routing_docs(root: Path) -> None:
    legacy_provider_label = "super" + "powers"
    routing_dir = root / "wuyong-task-wizard" / "references"
    template_dir = root / "wuyong-task-wizard" / "templates"
    internal_registry_dir = root / "wuyong-task-wizard" / "internal-modules"
    routing_dir.mkdir(parents=True, exist_ok=True)
    template_dir.mkdir(parents=True, exist_ok=True)
    internal_registry_dir.mkdir(parents=True, exist_ok=True)
    routing_dir.joinpath("routing-matrix.md").write_text(
        f"""# Routing Matrix

public menu removed
public_menu_count: 0
Instruction Analysis
Risk Classification
Authorization Boundary
Optional Runtime Admission
Verification Gate
Final Reporting
wuyong-workflow-runtime
wuyong-business-map
wuyong-task-resume
{legacy_provider_label}
default_execution: direct
managed_runtime_only_when_needed: true
publish_requires_explicit_authorization: true
""",
        encoding="utf-8",
    )
    routing_dir.joinpath("internal-skill-coverage.md").write_text(
        "# Internal Skill Coverage\n\n- wuyong-task-resume\n- wuyong-code-map\n- wuyong-business-map\n- wuyong-business-map\n- wuyong-workflow-runtime\n",
        encoding="utf-8",
    )
    (root / "wuyong-task-wizard" / "SKILL.md").write_text(
        "---\nname: wuyong-task-wizard\ndescription: synthetic wizard\n---\n\n"
        "public menu removed\npublic_menu_count: 0\nInstruction Analysis\nRisk Classification\n"
        "Authorization Boundary\nOptional Runtime Admission\nVerification Gate\nFinal Reporting\n"
        "wuyong-workflow-runtime\nwuyong-business-map\nwuyong-task-resume\n"
        + legacy_provider_label
        + "\n"
        "default_execution: direct\nmanaged_runtime_only_when_needed: true\n"
        "publish_requires_explicit_authorization: true\n"
        "worker result \u4e0d\u80fd\u66ff\u4ee3 Verification Gate\n",
        encoding="utf-8",
    )
    template_dir.joinpath("task-wizard-output-template.md").write_text(
        "Final Reporting\nchanged_files\nverification_status\nresidual_risks\n",
        encoding="utf-8",
    )
    internal_registry_dir.joinpath("registry.json").write_text(
        stable_json({"modules": [{"module_id": "wuyong-business-map"}]}),
        encoding="utf-8",
    )


def write_schema(root: Path) -> None:
    schema_src = Path(__file__).resolve().parent.parent / "schemas" / "wuyong-skill-capability.schema.json"
    schema_dest = root / "schemas" / "wuyong-skill-capability.schema.json"
    schema_dest.parent.mkdir(parents=True, exist_ok=True)
    schema_dest.write_text(schema_src.read_text(encoding="utf-8"), encoding="utf-8")


def make_root() -> Path:
    root = Path(tempfile.mkdtemp(prefix="wuyong-capability-selftest-"))
    write_registry(
        root,
        [
            ("wuyong-task-wizard", "1.0"),
            ("wuyong-task-resume", "1.0"),
            ("wuyong-code-map", "1.0"),
            ("wuyong-business-map", "1.0"),
            ("wuyong-workflow-runtime", "1.0"),
        ],
    )
    write_skill(root, "wuyong-task-wizard", "1.0", public_entry=True)
    write_skill(root, "wuyong-task-resume", "1.0", public_entry=False)
    write_skill(root, "wuyong-code-map", "1.0", public_entry=False)
    write_skill(root, "wuyong-business-map", "1.0", public_entry=False)
    write_skill(root, "wuyong-workflow-runtime", "1.0", public_entry=False)
    workflow_path = root / "wuyong-workflow-runtime" / CAPABILITY_FILENAME
    workflow_data = json.loads(workflow_path.read_text(encoding="utf-8"))
    workflow_data["runtime"] = {
        "supported_wizard_bridge_commands": [
            "classify-route",
            "recommend-pattern",
            "build-wizard-route-packet",
            "compile-from-wizard",
            "resume-from-wizard",
        ],
        "v1_0_features": [
            "wizard-route-packet",
            "wizard-pattern-recommendation",
            "wizard-compile-bridge",
            "wizard-resume-bridge",
            "context-safe-wizard-summary",
            "no-menu-instruction-analysis-route",
            "wizard-foundation-preflight",
            "wizard-route-provided-inputs",
            "branch-inference-status",
            "wizard-bridge-cli-consistency-guard",
            "artifact-root-output-guard",
            "route-id-input-hash",
            "wizard-next-action-record",
            "helper-cli-consistency-guard",
            "workflow-runtime-admission-contracts",
        ],
    }
    workflow_path.write_text(stable_json(workflow_data), encoding="utf-8")
    write_routing_docs(root)
    write_schema(root)
    source_root = Path(__file__).resolve().parent.parent
    parser_source = source_root / "scripts" / "parse_task_wizard_activation.py"
    parser_target = root / "scripts" / "parse_task_wizard_activation.py"
    parser_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(parser_source, parser_target)
    route_engine_source = source_root / "scripts" / "wuyong_route_engine.py"
    route_engine_target = root / "scripts" / "wuyong_route_engine.py"
    shutil.copyfile(route_engine_source, route_engine_target)
    canonical_parser_source = (
        source_root
        / "wuyong-task-wizard"
        / "scripts"
        / "parse_task_wizard_activation.py"
    )
    canonical_parser_target = (
        root
        / "wuyong-task-wizard"
        / "scripts"
        / "parse_task_wizard_activation.py"
    )
    canonical_parser_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(canonical_parser_source, canonical_parser_target)
    legacy_source = (
        source_root
        / "wuyong-task-wizard"
        / "internal-modules"
        / "legacy-invocation-map.json"
    )
    legacy_target = (
        root
        / "wuyong-task-wizard"
        / "internal-modules"
        / "legacy-invocation-map.json"
    )
    shutil.copyfile(legacy_source, legacy_target)
    return root


def run_case(name: str, mutate: Any, expect_pass: bool) -> tuple[str, bool, str]:
    root = make_root()
    try:
        mutate(root)
        result = validate_capabilities(root)
        passed = result["status"] == "PASS"
        ok = passed is expect_pass
        return name, ok, result["status"]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_schema_case(name: str, mutate: Any, expect_pass: bool) -> tuple[str, bool, str]:
    root = make_root()
    try:
        mutate(root)
        result = validate_capabilities(root, use_schema=True)
        passed = result["status"] == "PASS"
        ok = passed is expect_pass
        return name, ok, result["status"]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_builtin_conditional_schema_case() -> tuple[str, bool, str]:
    root = make_root()
    try:
        schema = skill_capability_lib.load_capability_schema(root)
        path = root / "wuyong-task-wizard" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["scheduling"]["solution_discussion"]
        problems = skill_capability_lib.minimal_json_schema_validate(data, schema)
        ok = bool(problems)
        return (
            "builtin minimal schema requires Wizard solution discussion",
            ok,
            "PASS" if ok else "FAIL",
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def prepare_business_knowledge_fixture(root: Path) -> Path:
    write_registry(
        root,
        [
            ("wuyong-task-wizard", "1.0"),
            ("wuyong-task-resume", "1.0"),
            ("wuyong-code-map", "1.0"),
            ("wuyong-business-map", "1.0"),
            ("wuyong-business-knowledge", "1.0"),
            ("wuyong-workflow-runtime", "1.0"),
        ],
    )
    write_skill(root, "wuyong-business-knowledge", "1.0", public_entry=False)
    return root / "wuyong-business-knowledge" / CAPABILITY_FILENAME


def prepare_non_wizard_public_entry_fixture(root: Path) -> Path:
    write_registry(
        root,
        [
            ("wuyong-task-wizard", "1.0"),
            ("wuyong-task-resume", "1.0"),
            ("wuyong-code-map", "1.0"),
            ("wuyong-business-map", "1.0"),
            ("wuyong-workflow-runtime", "1.0"),
        ],
    )
    code_map_path = root / "wuyong-code-map" / CAPABILITY_FILENAME
    code_map_data = json.loads(code_map_path.read_text(encoding="utf-8"))
    code_map_data["skill"]["public_entry"] = True
    code_map_data["skill"]["role"] = "public-entry"
    code_map_data["routing"]["direct_activation"] = {
        "allowed": True,
        "reason": "synthetic invalid second public entry",
        "syntax": ["$wuyong-code-map <instruction>"],
    }
    code_map_path.write_text(stable_json(code_map_data), encoding="utf-8")
    wizard_path = root / "wuyong-task-wizard" / CAPABILITY_FILENAME
    wizard_data = json.loads(wizard_path.read_text(encoding="utf-8"))
    wizard_data["skill"]["public_entry"] = False
    wizard_data["skill"]["role"] = "internal-support"
    wizard_data["routing"]["direct_activation"] = {
        "allowed": False,
        "reason": "disabled in non-wizard public entry fixture",
        "syntax": [],
    }
    wizard_data["scheduling"]["activation_priority"] = "internal-only"
    wizard_path.write_text(stable_json(wizard_data), encoding="utf-8")
    return code_map_path


def run_schema_contract_case(name: str, schema_case: dict[str, Any]) -> tuple[str, bool, str]:
    root = make_root()
    try:
        path = (
            prepare_non_wizard_public_entry_fixture(root)
            if name == "non_wizard_public_entry_rejected"
            else root / "wuyong-task-wizard" / CAPABILITY_FILENAME
        )
        data = json.loads(path.read_text(encoding="utf-8"))
        for dotted_path, value in schema_case.items():
            if dotted_path == "expected_error":
                continue
            target = data
            parts = dotted_path.split(".")
            for part in parts[:-1]:
                target = target[part]
            target[parts[-1]] = value
        path.write_text(stable_json(data), encoding="utf-8")
        result = validate_capabilities(root, use_schema=True)
        expected_error = schema_case["expected_error"]
        messages = [problem["message"] for problem in result["problems"]]
        fixture_mismatches = [
            message
            for message in messages
            if "does not match registry" in message or "does not match SKILL.md frontmatter" in message
        ]
        if fixture_mismatches:
            ok = False
            status = f"fixture mismatch errors present: {fixture_mismatches!r}"
        else:
            ok = expected_error in messages
            status = "PASS" if ok else f"missing expected error {expected_error!r}; got {messages!r}"
        return name, ok, status
    finally:
        shutil.rmtree(root, ignore_errors=True)


def update_capability(root: Path, name: str, values: dict[str, Any]) -> dict[str, Any]:
    path = root / name / CAPABILITY_FILENAME
    data = json.loads(path.read_text(encoding="utf-8"))
    for dotted_path, value in values.items():
        target = data
        parts = dotted_path.split(".")
        for part in parts[:-1]:
            target = target[part]
        target[parts[-1]] = value
    path.write_text(stable_json(data), encoding="utf-8")
    return data


def run_generated_skill_metadata_cases() -> list[tuple[str, bool, str]]:
    root = make_root()
    try:
        item = {"name": "wuyong-task-wizard", "path": "wuyong-task-wizard", "version": "1.0"}
        path = root / "wuyong-task-wizard" / CAPABILITY_FILENAME
        legacy = json.loads(path.read_text(encoding="utf-8"))
        current = copy.deepcopy(legacy)
        current["schema_version"] = skill_capability_lib.CURRENT_SCHEMA_VERSION
        legacy_metadata = skill_capability_lib.generated_skill_metadata(root, item, legacy)
        current_metadata = skill_capability_lib.generated_skill_metadata(root, item, current)
        new_metadata = skill_capability_lib.generated_skill_metadata(root, item, None)
        observations = [
            (
                "generated metadata preserves legacy 1.0 discoverable omission",
                "discoverable" not in legacy_metadata,
                legacy_metadata.get("discoverable", "missing"),
            ),
            (
                "generated metadata adds discoverable to current target",
                current_metadata.get("discoverable") is True,
                current_metadata.get("discoverable"),
            ),
            (
                "generated metadata adds discoverable to new target",
                new_metadata.get("discoverable") is True,
                new_metadata.get("discoverable"),
            ),
        ]
        return [
            (name, ok, "PASS" if ok else f"unexpected discoverable projection: {actual!r}")
            for name, ok, actual in observations
        ]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_architecture_validation_command_case() -> tuple[str, bool, str]:
    root = Path(__file__).resolve().parent.parent
    item = {
        "name": "wuyong-architecture",
        "path": "wuyong-architecture",
    }
    expected = [
        "python3 -X utf8 -B "
        "wuyong-architecture/selftests/platform_validation_selftest.py.source"
    ]
    actual = skill_capability_lib.skill_validation_commands(root, item)
    entry = root / "wuyong-architecture" / "selftests" / "platform_validation_selftest.py.source"
    ok = actual == expected and entry.is_file()
    return (
        "Architecture capability uses one platform-neutral Python validation entry",
        ok,
        "PASS" if ok else f"expected={expected!r} actual={actual!r} entry_exists={entry.is_file()!r}",
    )


def run_constant_contract_case() -> tuple[str, bool, str]:
    expected_contracts = {
        "wuyong-image": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=image"},
        "wuyong-vedio": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=video"},
        "wuyong-voice": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=voice"},
        "wuyong-less-ai-tone": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=less-ai-tone"},
        "wuyong-simplified-technical-chinese": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=simplified-technical-chinese"},
        "wuyong-task-wizard": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard"},
        "wuyong-task-resume": {"model_discoverable": False, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=project-resume"},
        "wuyong-code-map": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=code-map"},
        "wuyong-architecture": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=architecture"},
        "wuyong-business-map": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=business-map"},
        "wuyong-business-knowledge": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=business-knowledge"},
        "wuyong-code-review": {"model_discoverable": True, "public_modifier": False, "normalization_target": "task-wizard+route_modifier=code-review"},
        "wuyong-workflow-runtime": {"model_discoverable": True, "public_modifier": True, "normalization_target": "task-wizard+route_modifier=workflow-runtime"},
    }
    expected = {
        "CURRENT_SCHEMA_VERSION": "1.2",
        "SUPPORTED_SCHEMA_VERSIONS": ["1.0", "1.1", "1.2"],
        "SCHEMA_VERSION": "1.2",
        "DISCOVERABLE_CONTRACTS": expected_contracts,
        "DIRECT_ACTIVATION_ALLOWED": sorted(expected_contracts),
        "PROMPT_PACKS_ROUTING_FIELD_PRESENT": False,
        "WUYONG_PROMPT_PACK_TOKEN_PRESENT": False,
        "SUPERVISOR_SOURCE_SCAN_PRESENT": False,
        "SYNTHETIC_PROMPT_PACK_FIXTURE_PRESENT": False,
    }
    actual = {
        "CURRENT_SCHEMA_VERSION": skill_capability_lib.CURRENT_SCHEMA_VERSION,
        "SUPPORTED_SCHEMA_VERSIONS": sorted(skill_capability_lib.SUPPORTED_SCHEMA_VERSIONS),
        "SCHEMA_VERSION": skill_capability_lib.SCHEMA_VERSION,
        "DISCOVERABLE_CONTRACTS": skill_capability_lib.DISCOVERABLE_CONTRACTS,
        "DIRECT_ACTIVATION_ALLOWED": sorted(skill_capability_lib.DIRECT_ACTIVATION_ALLOWED),
        "PROMPT_PACKS_ROUTING_FIELD_PRESENT": "prompt_packs" in skill_capability_lib.REQUIRED_ROUTING_FIELDS,
        "WUYONG_PROMPT_PACK_TOKEN_PRESENT": "wuyong-prompt-pack" in skill_capability_lib.NON_SKILL_WUYONG_TOKENS,
        "SUPERVISOR_SOURCE_SCAN_PRESENT": "supervisor" in repr(skill_capability_lib.skill_source_files.__code__.co_consts),
        "SYNTHETIC_PROMPT_PACK_FIXTURE_PRESENT": "prompt-packs" in repr(write_routing_docs.__code__.co_consts),
    }
    ok = actual == expected
    return (
        "schema and discoverability constants are exact",
        ok,
        "PASS" if ok else f"expected={expected!r} actual={actual!r}",
    )


def run_required_user_entry_case() -> tuple[str, bool, str]:
    root = make_root()
    try:
        path = root / "wuyong-workflow-runtime" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        contract = skill_capability_lib.DISCOVERABLE_CONTRACTS[
            "wuyong-workflow-runtime"
        ]
        data["schema_version"] = skill_capability_lib.CURRENT_SCHEMA_VERSION
        data["skill"]["discoverable"] = contract["model_discoverable"]
        data["invocation"] = {
            "internal_only": False,
            "model_discoverable": contract["model_discoverable"],
            "user_entry": False,
        }
        data["routing"]["public_modifier"] = contract["public_modifier"]
        data["routing"]["direct_activation"].update(
            {
                "allowed": True,
                "normalization_target": contract["normalization_target"],
            }
        )
        path.write_text(stable_json(data), encoding="utf-8")
        result = validate_capabilities(root)
        expected = (
            "explicitly activatable capability must set "
            "invocation.user_entry=true"
        )
        messages = [problem["message"] for problem in result["problems"]]
        ok = result["status"] == "FAIL" and expected in messages
        return (
            "explicitly activatable capability rejects user_entry=false",
            ok,
            "PASS" if ok else f"status={result['status']!r} messages={messages!r}",
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_workflow_identity_reference_contract_case() -> tuple[str, bool, str]:
    root = Path(__file__).resolve().parent.parent
    paths = (root / "wuyong-workflow-runtime" / CAPABILITY_FILENAME,)
    problems: list[str] = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        gate = data.get("scheduling", {}).get("delegation_decision_gate", {})
        bridge = data.get("runtime", {}).get("wizard_bridge", {})
        if gate.get("worker_identity_reference_fields") != ["runtime_agent_id", "spawn_call_id"]:
            problems.append(f"{path.name}: worker identity reference fields are missing")
        if gate.get("one_inflight_assignment_per_worker_identity") is not True:
            problems.append(f"{path.name}: per-worker inflight assignment limit is missing")
        if "one_inflight_assignment_per_runtime" in gate:
            problems.append(f"{path.name}: ambiguous runtime-wide inflight assignment field remains")
        if "real_identity_fields" in gate:
            problems.append(f"{path.name}: real_identity_fields remains")
        if bridge.get("assignment_identity_reference_fields") != [
            "assignment_id",
            "runtime_agent_id|spawn_call_id",
        ]:
            problems.append(f"{path.name}: assignment identity reference fields are missing")
        if "real_assignment_identity_fields" in bridge:
            problems.append(f"{path.name}: real_assignment_identity_fields remains")
        if "prompt_packs" in data.get("routing", {}):
            problems.append(f"{path.name}: retired routing.prompt_packs remains")
    return (
        "workflow capability uses honest identity reference metadata",
        not problems,
        "PASS" if not problems else "; ".join(problems),
    )


def run_registry_projection_case() -> tuple[str, bool, str]:
    root = make_root()
    try:
        update_capability(
            root,
            "wuyong-task-wizard",
            {
                "schema_version": skill_capability_lib.CURRENT_SCHEMA_VERSION,
                # The compatibility projection is intentionally contradictory:
                # schema 1.2 invocation metadata must remain authoritative.
                "skill.discoverable": False,
                "invocation.model_discoverable": True,
                "routing.public_modifier": False,
                "routing.direct_activation.normalization_target": "task-wizard",
            },
        )
        legacy = json.loads(
            (root / "wuyong-workflow-runtime" / CAPABILITY_FILENAME).read_text(encoding="utf-8")
        )
        legacy_allowed = bool(legacy["routing"]["direct_activation"]["allowed"])
        registry = skill_capability_lib.build_registry_data(root, generated_at="2026-07-13T00:00:00Z")
        by_name = {item["name"]: item for item in registry["skills"]}
        current_item = by_name["wuyong-task-wizard"]
        legacy_item = by_name["wuyong-workflow-runtime"]
        actual = {
            "schema_version": registry["schema_version"],
            "current": (
                current_item["discoverable"],
                current_item["invocation"],
                current_item["public_modifier"],
                current_item["direct_activation_allowed"],
                current_item["normalization_target"],
            ),
            "legacy": (
                legacy_item["discoverable"],
                legacy_item["public_modifier"],
                legacy_item["direct_activation_allowed"],
                legacy_item["normalization_target"],
            ),
        }
        expected = {
            "schema_version": skill_capability_lib.CURRENT_SCHEMA_VERSION,
            "current": (
                True,
                {
                    "internal_only": False,
                    "model_discoverable": True,
                    "user_entry": True,
                },
                False,
                True,
                "task-wizard",
            ),
            "legacy": (False, False, legacy_allowed, ""),
        }
        ok = actual == expected
        return (
            "registry keeps install inventory and invocation axes independent",
            ok,
            "PASS" if ok else f"expected={expected!r} actual={actual!r}",
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_sync_discoverability_ownership_case() -> tuple[str, bool, str]:
    root = make_root()
    try:
        name = "wuyong-task-wizard"
        path = root / name / CAPABILITY_FILENAME
        expected_values = {
            "skill.discoverable": True,
            "routing.public_modifier": False,
            "routing.direct_activation.normalization_target": "task-wizard",
        }
        manual_paths = tuple(expected_values)
        update_capability(
            root,
            name,
            {
                "schema_version": "1.1",
                **expected_values,
            },
        )

        def ownership_snapshot(capability: dict[str, Any]) -> dict[str, Any]:
            metadata_sync = capability["metadata_sync"]
            return {
                "values": {
                    "skill.discoverable": capability["skill"].get("discoverable"),
                    "routing.public_modifier": capability["routing"].get("public_modifier"),
                    "routing.direct_activation.normalization_target": capability["routing"][
                        "direct_activation"
                    ].get("normalization_target"),
                },
                "manual_paths": {
                    field: field in metadata_sync["manual_fields"] for field in manual_paths
                },
                "generated_paths": {
                    field: field in metadata_sync["generated_fields"] for field in manual_paths
                },
            }

        original_now_iso8601 = skill_capability_lib.now_iso8601
        clock_call_count = 0

        def deterministic_now_iso8601() -> str:
            nonlocal clock_call_count
            clock_call_count += 1
            return f"2026-07-13T00:00:{clock_call_count:02d}Z"

        skill_capability_lib.now_iso8601 = deterministic_now_iso8601
        try:
            skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
            first_result = sync_capabilities(root, skill_name=name, write=True)
            first_text = path.read_text(encoding="utf-8")
            first = json.loads(first_text)
            clock_calls_after_first = clock_call_count

            skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
            second_result = sync_capabilities(root, skill_name=name, write=True)
            second_text = path.read_text(encoding="utf-8")
            second = json.loads(second_text)

            skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
            check_result = sync_capabilities(root, skill_name=name, write=False)
        finally:
            skill_capability_lib.now_iso8601 = original_now_iso8601

        actual = {
            "first_status": first_result["status"],
            "first": ownership_snapshot(first),
            "second_status": second_result["status"],
            "second": ownership_snapshot(second),
            "check_status": check_result["status"],
            "idempotent": first_text == second_text,
            "clock_called_on_first_write": clock_calls_after_first > 0,
            "clock_calls_after_first": clock_calls_after_first,
            "clock_calls_after_second_and_check": clock_call_count,
        }
        expected_snapshot = {
            "values": expected_values,
            "manual_paths": {field: True for field in manual_paths},
            "generated_paths": {field: False for field in manual_paths},
        }
        expected = {
            "first_status": "PASS",
            "first": expected_snapshot,
            "second_status": "PASS",
            "second": expected_snapshot,
            "check_status": "PASS",
            "idempotent": True,
            "clock_called_on_first_write": True,
            "clock_calls_after_first": clock_calls_after_first,
            "clock_calls_after_second_and_check": clock_calls_after_first,
        }
        ok = actual == expected
        return (
            "sync write preserves discoverability fields as manual ownership and is idempotent",
            ok,
            "PASS" if ok else f"expected={expected!r} actual={actual!r}",
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_sync_case(name: str, mutate: Any, expect_pass: bool, write_first: bool = True) -> tuple[str, bool, str]:
    root = make_root()
    try:
        if write_first:
            skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
            sync_capabilities(root, write=True)
        mutate(root)
        skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
        result = sync_capabilities(root, write=False)
        passed = result["status"] == "PASS"
        ok = passed is expect_pass
        return name, ok, result["status"]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_verification_runtime_source_adapter_case() -> tuple[str, bool, str]:
    script = Path(__file__).resolve().with_name(
        "run_verification_runtime_source_adapter_selftest.py.source"
    )
    completed = subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(script)],
        cwd=script.parent.parent,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        timeout=90,
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        payload = {}
    ok = (
        completed.returncode == 0
        and payload.get("status") == "PASS"
        and payload.get("problems") == []
    )
    detail = "PASS" if ok else (
        f"rc={completed.returncode} stdout={completed.stdout!r} "
        f"stderr={completed.stderr!r}"
    )
    return "verification runtime keeps capability source adapters read-only", ok, detail


def main() -> int:
    cases: list[tuple[str, bool, str]] = []
    cases.append(run_builtin_conditional_schema_case())

    def wizard_missing_scope_diagnostics(root: Path) -> None:
        path = root / "wuyong-task-wizard" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["scheduling"]["scope_session_diagnostics"]
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "builtin schema requires Wizard Scope Session diagnostics",
            wizard_missing_scope_diagnostics,
            False,
        )
    )
    cases.append(run_case("valid metadata passes", lambda root: None, True))
    cases.append(run_case("missing capability fails", lambda root: (root / "wuyong-code-map" / CAPABILITY_FILENAME).unlink(), False))

    def mismatch(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["skill"]["version"] = "9.9"
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("capability version mismatch fails", mismatch, False))

    def stale_required_marker(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["validation"]["required_markers"].append("marker-that-is-not-in-skill-md")
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("required marker absent from source SKILL.md fails", stale_required_marker, False))
    def duplicate_required_marker(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["validation"]["required_markers"].append(data["validation"]["required_markers"][0])
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("duplicate required marker fails", duplicate_required_marker, False))

    def marker_only_in_reference(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["validation"]["required_markers"].append("retired-marker-only-in-reference")
        path.write_text(stable_json(data), encoding="utf-8")
        reference = root / "wuyong-code-map" / "references" / "retired-marker.md"
        reference.parent.mkdir(parents=True, exist_ok=True)
        reference.write_text("retired-marker-only-in-reference\n", encoding="utf-8")

    cases.append(run_case("marker present only in reference still fails", marker_only_in_reference, False))

    def absolute_skill_md_source(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["skill"]["source_of_truth"]["skill_md"] = str((root / "wuyong-code-map" / "SKILL.md").resolve())
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("absolute skill_md source fails", absolute_skill_md_source, False))


    def two_public(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["skill"]["public_entry"] = True
        data["routing"]["public_menu_visible"] = False
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("multiple public entries fail", two_public, False))

    def wrong_public(root: Path) -> None:
        wizard = root / "wuyong-task-wizard" / CAPABILITY_FILENAME
        habit = root / "wuyong-code-map" / CAPABILITY_FILENAME
        wizard_data = json.loads(wizard.read_text(encoding="utf-8"))
        habit_data = json.loads(habit.read_text(encoding="utf-8"))
        wizard_data["skill"]["public_entry"] = False
        wizard_data["routing"]["public_menu_visible"] = False
        habit_data["skill"]["public_entry"] = True
        habit_data["routing"]["public_menu_visible"] = False
        wizard.write_text(stable_json(wizard_data), encoding="utf-8")
        habit.write_text(stable_json(habit_data), encoding="utf-8")

    cases.append(run_case("public entry not wizard fails", wrong_public, False))

    def internal_visible(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["routing"]["public_menu_visible"] = True
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("internal public menu visible fails", internal_visible, False))

    def public_entry_visible(root: Path) -> None:
        path = root / "wuyong-task-wizard" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["routing"]["public_menu_visible"] = True
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_case("public entry public menu visible fails", public_entry_visible, False))

    def schema_extra_field(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["unexpected_extra_field"] = True
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_schema_case("schema validation rejects extra field", schema_extra_field, False))

    def retired_prompt_packs_field(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["routing"]["prompt_packs"] = []
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "schema validation rejects retired prompt_packs field",
            retired_prompt_packs_field,
            False,
        )
    )

    def schema_enum_error(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["risk"]["raw_evidence_policy"] = "raw-everywhere"
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_schema_case("schema validation rejects enum error", schema_enum_error, False))

    def schema_required_missing(root: Path) -> None:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["routing"]["direct_activation"]
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(run_schema_case("schema validation rejects missing required field", schema_required_missing, False))

    def write_bounded_recovery_fixture(root: Path) -> Path:
        path = root / "wuyong-workflow-runtime" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scheduling"]["bounded_recovery"] = {
            "admission_bound_budget": {
                "binding": "managed-admission",
                "default_binding_time_authority": "runtime-utc-now",
                "caller_supplied_host_time_allowed": False,
                "unbound_caller_envelope_semantics": "downgrade-to-host-safety-default",
                "replay_semantics": "reuse-materialized-envelope",
                "direct_execution_materialized": False,
                "origin_semantics": {
                    "user_explicit": "hard_stop",
                    "host_safety_default": "pause_replan",
                },
                "exhaustion_status": {
                    "user_explicit": "budget_exhausted",
                    "host_safety_default": "replan_required",
                },
            },
            "evidence_links_required": True,
            "failure_fingerprint_required": True,
            "hard_stop_conditions": [
                "unknown-non-idempotent-external-outcome",
                "production",
                "payment-or-external-cost",
                "credential-mutation",
                "irreversible-external-action",
                "user-defined-budget-exhausted",
            ],
            "independent_review_fallback": "self-review-with-targeted-tests",
            "lease_reacquire": "separate-cas-bound-operation",
            "max_iterations": 10,
            "no_progress_limit": 2,
            "same_failure_limit": 3,
            "threshold_semantics": "advisory-recovery-signals",
            "unknown_outcome_reconciliation_required": True,
        }
        path.write_text(stable_json(data), encoding="utf-8")
        return path

    def valid_bounded_recovery_contract(root: Path) -> None:
        write_bounded_recovery_fixture(root)

    cases.append(
        run_schema_case(
            "schema validation accepts exact bounded recovery contract",
            valid_bounded_recovery_contract,
            True,
        )
    )

    def bounded_recovery_extra_field(root: Path) -> None:
        path = write_bounded_recovery_fixture(root)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scheduling"]["bounded_recovery"]["unexpected_gate"] = True
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "schema validation rejects bounded recovery extra field",
            bounded_recovery_extra_field,
            False,
        )
    )

    def bounded_recovery_missing_semantics(root: Path) -> None:
        path = write_bounded_recovery_fixture(root)
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["scheduling"]["bounded_recovery"]["threshold_semantics"]
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "schema validation requires bounded recovery semantics",
            bounded_recovery_missing_semantics,
            False,
        )
    )

    def bounded_recovery_missing_budget(root: Path) -> None:
        path = write_bounded_recovery_fixture(root)
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["scheduling"]["bounded_recovery"]["admission_bound_budget"]
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "schema validation requires admission-bound recovery budget",
            bounded_recovery_missing_budget,
            False,
        )
    )

    def bounded_recovery_direct_budget(root: Path) -> None:
        path = write_bounded_recovery_fixture(root)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scheduling"]["bounded_recovery"]["admission_bound_budget"][
            "direct_execution_materialized"
        ] = True
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "schema validation forbids Direct recovery budget materialization",
            bounded_recovery_direct_budget,
            False,
        )
    )

    def business_knowledge_missing_views(root: Path) -> None:
        path = prepare_business_knowledge_fixture(root)
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["governance"]["knowledge_site_views"]
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "schema requires Business Knowledge dual views",
            business_knowledge_missing_views,
            False,
        )
    )

    def business_knowledge_wrong_default(root: Path) -> None:
        path = prepare_business_knowledge_fixture(root)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["governance"]["knowledge_site_views"]["default_view"] = "reviewer"
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "schema keeps Reader as the default knowledge view",
            business_knowledge_wrong_default,
            False,
        )
    )

    def business_knowledge_shared_index(root: Path) -> None:
        path = prepare_business_knowledge_fixture(root)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["governance"]["knowledge_site_views"]["search_indexes"][
            "reviewer"
        ] = "reader-search-index.json"
        path.write_text(stable_json(data), encoding="utf-8")

    cases.append(
        run_schema_case(
            "schema requires isolated knowledge view indexes",
            business_knowledge_shared_index,
            False,
        )
    )

    schema_cases = {
        "modifier_requires_discoverable": {
            "skill.discoverable": False,
            "routing.public_modifier": True,
            "expected_error": "public_modifier=true requires discoverable=true",
        },
        "modifier_requires_target": {
            "skill.discoverable": True,
            "routing.public_modifier": True,
            "routing.direct_activation.normalization_target": "",
            "expected_error": "allowed direct activation requires normalization_target",
        },
        "non_wizard_public_entry_rejected": {
            "skill.name": "wuyong-code-map",
            "skill.public_entry": True,
            "expected_error": "only wuyong-task-wizard may set public_entry=true",
        },
    }
    for name, schema_case in schema_cases.items():
        cases.append(run_schema_contract_case(name, schema_case))

    for numeric_schema_version in (1.0, 1.1):
        cases.append(
            run_case(
                f"numeric schema_version {numeric_schema_version} fails default validator",
                lambda root, value=numeric_schema_version: update_capability(
                    root, "wuyong-code-map", {"schema_version": value}
                ),
                False,
            )
        )

    def valid_current_discoverable_target(root: Path) -> None:
        update_capability(
            root,
            "wuyong-task-wizard",
            {
                "schema_version": "1.1",
                "skill.discoverable": True,
                "routing.public_modifier": False,
                "routing.direct_activation.normalization_target": "task-wizard",
            },
        )

    cases.append(
        run_schema_case("valid 1.1 discoverable target passes", valid_current_discoverable_target, True)
    )

    legacy_field_cases = {
        "legacy discoverable field triggers full contract guard": {"skill.discoverable": True},
        "legacy public_modifier field triggers full contract guard": {"routing.public_modifier": False},
        "legacy normalization_target field triggers full contract guard": {
            "routing.direct_activation.normalization_target": "task-wizard"
        },
    }
    for name, values in legacy_field_cases.items():
        cases.append(
            run_schema_contract_case(
                name,
                {
                    **values,
                    "expected_error": "discoverable target must use schema_version 1.1 or 1.2",
                },
            )
        )

    invalid_current_contract_cases = {
        "1.1 wrong public_modifier fails": {
            "schema_version": "1.1",
            "skill.discoverable": True,
            "routing.public_modifier": True,
            "routing.direct_activation.normalization_target": "task-wizard",
            "expected_error": "routing.public_modifier does not match discoverable contract",
        },
        "1.1 wrong normalization_target fails": {
            "schema_version": "1.1",
            "skill.discoverable": True,
            "routing.public_modifier": False,
            "routing.direct_activation.normalization_target": "task-wizard+wrong",
            "expected_error": "normalization_target does not match discoverable contract",
        },
    }
    for name, schema_case in invalid_current_contract_cases.items():
        cases.append(run_schema_contract_case(name, schema_case))

    cases.extend(run_generated_skill_metadata_cases())
    cases.append(run_architecture_validation_command_case())
    cases.append(run_constant_contract_case())
    cases.append(run_required_user_entry_case())
    cases.append(run_workflow_identity_reference_contract_case())
    cases.append(run_registry_projection_case())
    cases.append(run_sync_discoverability_ownership_case())
    cases.append(run_verification_runtime_source_adapter_case())

    def skill_md_changed(root: Path) -> None:
        path = root / "wuyong-code-map" / "SKILL.md"
        path.write_text(path.read_text(encoding="utf-8") + "\nChanged source text.\n", encoding="utf-8")

    cases.append(run_sync_case("sync detects SKILL.md hash drift", skill_md_changed, False))

    def reference_added(root: Path) -> None:
        ref = root / "wuyong-code-map" / "references" / "new-rule.md"
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_text("# New rule\n", encoding="utf-8")

    cases.append(run_sync_case("sync detects new reference file drift", reference_added, False))

    def write_after_reference_added(root: Path) -> None:
        reference_added(root)
        sync_capabilities(root, write=True)

    cases.append(run_sync_case("sync write repairs reference drift", write_after_reference_added, True))

    root = make_root()
    try:
        skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
        sync_capabilities(root, write=True)
        build_result = run_build_registry(root, check=False)
        check_result = run_build_registry(root, check=True)
        cases.append(("registry check passes after build", build_result["status"] == "PASS" and check_result["status"] == "PASS", check_result["status"]))
        mismatch(root)
        drift_result = run_build_registry(root, check=True)
        cases.append(("registry check detects capability drift", drift_result["status"] == "FAIL", drift_result["status"]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = make_root()
    try:
        skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
        sync_capabilities(root, write=True)
        run_build_registry(root, check=False)
        skill_md_changed(root)
        skill_capability_lib._SOURCE_HASH_BYTES_CACHE.clear()
        stale_result = run_build_registry(root, check=True)
        cases.append(("registry check detects sync stale skill", stale_result["status"] == "FAIL", stale_result["status"]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = make_root()
    try:
        path = root / "wuyong-code-map" / CAPABILITY_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        data["validation"]["trigger_eval_cases"]["should_trigger"] = []
        path.write_text(stable_json(data), encoding="utf-8")
        trigger_result = run_trigger_selftest(root)
        cases.append(("trigger eval missing should_trigger fails", trigger_result["status"] == "FAIL", trigger_result["status"]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = make_root()
    try:
        routing_path = root / "wuyong-task-wizard" / "references" / "routing-matrix.md"
        routing_path.write_text(routing_path.read_text(encoding="utf-8") + "\n`wuyong-missing-skill`\n", encoding="utf-8")
        routing_problems = skill_capability_lib.compute_drift_items(root)
        expected_message = "routing matrix references unregistered skill wuyong-missing-skill"
        messages = {
            item.get("message")
            for item in routing_problems
            if isinstance(item, dict)
        }
        cases.append(
            (
                "routing unknown skill fails with exact capability error",
                expected_message in messages,
                "FAIL" if routing_problems else "PASS",
            )
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)

    problems = [f"{name}: got {status}" for name, ok, status in cases if not ok]
    result = {
        "status": "FAIL" if problems else "PASS",
        "checked_cases": len(cases),
        "problems": problems,
        "cases": [{"name": name, "ok": ok, "status": status} for name, ok, status in cases],
    }
    print(stable_json(result), end="")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
