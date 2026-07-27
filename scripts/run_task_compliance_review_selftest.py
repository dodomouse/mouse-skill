#!/usr/bin/env python3
"""Fixture-driven selftest for deterministic task/scope compliance review."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
MODULE_ROOT = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-codereview"
)
HELPER = MODULE_ROOT / "scripts" / "task_scope_review.py"
SCHEMA = MODULE_ROOT / "templates" / "task-scope-review.schema.json"
FIXTURE_ROOT = MODULE_ROOT / "selftests" / "fixtures" / "task-scope-review"
EXPECTED_FIXTURE_COUNT = 12
EXPECTED_FIXTURE_IDS = {
    "all-acceptance-no-extra",
    "acceptance-missing",
    "implementation-mismatch",
    "unrequested-config",
    "unrequested-dependency",
    "same-file-unrequested-refactor",
    "changed-file-without-acceptance-mapping",
    "missing-task-contract",
    "global-pass-task-fail",
    "empty-acceptance-contract",
    "incomplete-acceptance-contract",
    "global-fail-task-pass",
}
FIXTURE_CONTRACTS = {
    "all-acceptance-no-extra": ("compliant", set(), "pass"),
    "acceptance-missing": ("non_compliant", {"acceptance_missing"}, "fail"),
    "implementation-mismatch": (
        "non_compliant",
        {"implementation_mismatch"},
        "fail",
    ),
    "unrequested-config": (
        "non_compliant",
        {"unrequested_build_or_config_change"},
        "fail",
    ),
    "unrequested-dependency": (
        "non_compliant",
        {"unrequested_dependency_change"},
        "fail",
    ),
    "same-file-unrequested-refactor": (
        "non_compliant",
        {"unrequested_refactor"},
        "fail",
    ),
    "changed-file-without-acceptance-mapping": (
        "non_compliant",
        {
            "changed_file_without_acceptance_mapping",
            "scope_audit_incomplete",
        },
        "fail",
    ),
    "missing-task-contract": (
        "inconclusive",
        {"task_contract_unavailable"},
        "inconclusive",
    ),
    "global-pass-task-fail": (
        "non_compliant",
        {"acceptance_partial", "unrequested_behavior", "out_of_scope_change"},
        "fail",
    ),
    "empty-acceptance-contract": (
        "inconclusive",
        {"task_contract_incomplete"},
        "inconclusive",
    ),
    "incomplete-acceptance-contract": (
        "inconclusive",
        {"task_contract_incomplete"},
        "inconclusive",
    ),
    "global-fail-task-pass": (
        "compliant",
        set(),
        "fail",
    ),
}
PLANNER_ROOT = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-vertical-slice-planner"
)
SLICE_ROOT = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-slice-contract"
)
EXPECTED_GLOBAL_REVIEW_POLICY = {
    "relationship": "independent",
    "merge_policy": "union_without_suppression",
    "completion_authority": "verification_gate",
}
SLICE_CONTRACT_MARKERS = {
    "blocked_by",
    "business_value",
    "demo_or_verify",
    "dependency_status",
    "integration_owner",
    "vertical_path",
}
REQUIRED_FINDING_FIELDS = {
    "id",
    "rule_id",
    "finding_type",
    "category",
    "severity",
    "verdict",
    "title",
    "changed_files",
    "evidence",
    "how_to_verify",
    "confidence",
}
REQUIRED_FINDING_TYPES = {
    "acceptance_missing",
    "acceptance_partial",
    "implementation_mismatch",
    "unrequested_behavior",
    "unrequested_refactor",
    "unrequested_dependency_change",
    "unrequested_build_or_config_change",
    "changed_file_without_acceptance_mapping",
    "out_of_scope_change",
}
EXPECTED_RESULT_FIELDS = {
    "schema_version",
    "status",
    "review_type",
    "fixture_id",
    "compliance_status",
    "global_review_policy",
    "source_status",
    "findings",
    "semantic_hunks",
    "gaps",
    "combined_review",
}


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise AssertionError(f"JSON root must be object: {path}")
    return payload


def run_helper(path: Path) -> dict[str, Any]:
    completed = subprocess.run(
        [
            sys.executable,
            str(HELPER),
            "--input",
            str(path),
            "--format",
            "json",
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(
            f"helper failed for {path.name} ({completed.returncode})\n"
            f"stdout={completed.stdout}\nstderr={completed.stderr}"
        )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"helper returned invalid JSON for {path.name}: {completed.stdout}"
        ) from exc
    if not isinstance(payload, dict):
        raise AssertionError(f"helper result must be object for {path.name}")
    return payload


def run_helper_payload(
    fixture_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="wuyong-task-scope-review-") as raw:
        path = Path(raw) / "input.json"
        path.write_text(
            json.dumps(
                {"fixture_id": fixture_id, "input": payload},
                ensure_ascii=False,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        return run_helper(path)


def validate_schema_contract(schema: dict[str, Any]) -> None:
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        raise AssertionError("task-scope schema must use JSON Schema draft 2020-12")
    if schema.get("additionalProperties") is not False:
        raise AssertionError("task-scope result schema must reject unknown top-level fields")
    required = set(schema.get("required", []))
    expected = {
        "schema_version",
        "status",
        "review_type",
        "fixture_id",
        "compliance_status",
        "global_review_policy",
        "source_status",
        "findings",
        "semantic_hunks",
        "gaps",
        "combined_review",
    }
    if not expected <= required:
        raise AssertionError(
            f"task-scope schema missing required fields: {sorted(expected - required)}"
        )
    finding_schema = schema.get("$defs", {}).get("finding", {})
    finding_required = set(finding_schema.get("required", []))
    if not REQUIRED_FINDING_FIELDS <= finding_required:
        raise AssertionError(
            "task-scope finding schema missing fields: "
            f"{sorted(REQUIRED_FINDING_FIELDS - finding_required)}"
        )
    finding_type_enum = set(
        finding_schema.get("properties", {}).get("finding_type", {}).get("enum", [])
    )
    if not REQUIRED_FINDING_TYPES <= finding_type_enum:
        raise AssertionError(
            "task-scope finding_type enum missing values: "
            f"{sorted(REQUIRED_FINDING_TYPES - finding_type_enum)}"
        )
    combined_schema = schema.get("properties", {}).get("combined_review", {})
    combined_required = set(combined_schema.get("required", []))
    expected_combined = {
        "global_review_status",
        "task_scope_status",
        "final_status",
        "pass_eligible",
        "merge_policy",
    }
    if not expected_combined <= combined_required:
        raise AssertionError(
            "combined review schema missing fields: "
            f"{sorted(expected_combined - combined_required)}"
        )
    source_required = set(
        schema.get("properties", {})
        .get("source_status", {})
        .get("required", [])
    )
    if "global_review_result" not in source_required:
        raise AssertionError(
            "source_status must disclose whether global review was provided"
        )


def validate_result(
    fixture: dict[str, Any],
    result: dict[str, Any],
) -> None:
    fixture_id = str(fixture["fixture_id"])
    expected = fixture["expected"]
    if set(result) != EXPECTED_RESULT_FIELDS:
        raise AssertionError(
            f"{fixture_id}: result fields differ from strict schema contract: "
            f"{sorted(set(result) ^ EXPECTED_RESULT_FIELDS)}"
        )
    if result.get("schema_version") != "wuyong-task-scope-review/v2":
        raise AssertionError(f"{fixture_id}: unexpected schema_version")
    if result.get("status") != "reviewed":
        raise AssertionError(f"{fixture_id}: helper status must be reviewed")
    if result.get("review_type") != "task_scope_compliance":
        raise AssertionError(f"{fixture_id}: wrong review_type")
    if result.get("fixture_id") != fixture_id:
        raise AssertionError(f"{fixture_id}: fixture identity was not preserved")
    if result.get("global_review_policy") != EXPECTED_GLOBAL_REVIEW_POLICY:
        raise AssertionError(
            f"{fixture_id}: task/scope review may not suppress or replace global review"
        )
    source_status = result.get("source_status")
    if not isinstance(source_status, dict):
        raise AssertionError(f"{fixture_id}: source_status must be an object")
    expected_global_source = (
        "provided"
        if isinstance(fixture.get("input", {}).get("global_review_result"), dict)
        else "not_provided"
    )
    if source_status.get("global_review_result") != expected_global_source:
        raise AssertionError(
            f"{fixture_id}: global review source disclosure is incorrect"
        )
    if result.get("compliance_status") != expected["compliance_status"]:
        raise AssertionError(
            f"{fixture_id}: expected compliance_status="
            f"{expected['compliance_status']}, got {result.get('compliance_status')}"
        )
    combined_review = result.get("combined_review")
    if not isinstance(combined_review, dict):
        raise AssertionError(f"{fixture_id}: combined_review must be an object")
    if combined_review.get("task_scope_status") != expected["compliance_status"]:
        raise AssertionError(
            f"{fixture_id}: combined review lost the task/scope conclusion"
        )
    raw_global_status = str(
        fixture.get("input", {}).get("global_review_result", {}).get("status") or ""
    )
    expected_global_status = raw_global_status or "not_provided"
    if combined_review.get("global_review_status") != expected_global_status:
        raise AssertionError(
            f"{fixture_id}: combined review rewrote the global conclusion"
        )
    if combined_review.get("final_status") != expected["combined_status"]:
        raise AssertionError(
            f"{fixture_id}: expected combined final_status="
            f"{expected['combined_status']}, got {combined_review.get('final_status')}"
        )
    if combined_review.get("merge_policy") != "union_without_suppression":
        raise AssertionError(f"{fixture_id}: combined review weakened merge policy")
    if combined_review.get("pass_eligible") != (
        expected["combined_status"] == "pass"
    ):
        raise AssertionError(
            f"{fixture_id}: pass_eligible disagrees with combined final status"
        )
    if (
        combined_review.get("global_review_status") == "fail"
        or combined_review.get("task_scope_status") == "non_compliant"
    ) and (
        combined_review.get("final_status") == "pass"
        or combined_review.get("pass_eligible") is not False
    ):
        raise AssertionError(
            f"{fixture_id}: one failed review direction was masked as pass"
        )

    findings = result.get("findings")
    if not isinstance(findings, list):
        raise AssertionError(f"{fixture_id}: findings must be an array")
    actual_rule_ids: list[str] = []
    actual_finding_types: list[str] = []
    for finding in findings:
        if not isinstance(finding, dict):
            raise AssertionError(f"{fixture_id}: each finding must be an object")
        missing = REQUIRED_FINDING_FIELDS - set(finding)
        if missing:
            raise AssertionError(
                f"{fixture_id}: finding missing fields: {sorted(missing)}"
            )
        if finding.get("category") != "TASK_SCOPE_COMPLIANCE":
            raise AssertionError(f"{fixture_id}: finding category is not isolated")
        actual_rule_ids.append(str(finding["rule_id"]))
        actual_finding_types.append(str(finding["finding_type"]))
    if sorted(actual_rule_ids) != sorted(expected["rule_ids"]):
        raise AssertionError(
            f"{fixture_id}: expected rule ids {expected['rule_ids']}, "
            f"got {actual_rule_ids}"
        )
    if sorted(actual_finding_types) != sorted(expected["finding_types"]):
        raise AssertionError(
            f"{fixture_id}: expected finding types {expected['finding_types']}, "
            f"got {actual_finding_types}"
        )

    semantic_markers = [
        str(item.get("marker"))
        for item in result.get("semantic_hunks", [])
        if isinstance(item, dict)
    ]
    if sorted(semantic_markers) != sorted(expected.get("semantic_markers", [])):
        raise AssertionError(
            f"{fixture_id}: expected semantic markers "
            f"{expected.get('semantic_markers', [])}, got {semantic_markers}"
        )
    if "global_review_findings" in result or "global_review_status" in result:
        raise AssertionError(
            f"{fixture_id}: task/scope helper must not rewrite global review conclusions"
        )


def require_markers(paths: list[Path], markers: set[str], label: str) -> None:
    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    missing = sorted(marker for marker in markers if marker not in text)
    if missing:
        raise AssertionError(f"{label} missing static contract markers: {missing}")


def validate_static_contracts() -> None:
    codereview_capability = load_json(MODULE_ROOT / "module.capability.json")
    planner_capability = load_json(PLANNER_ROOT / "module.capability.json")
    slice_capability = load_json(SLICE_ROOT / "module.capability.json")
    versions = {
        "codereview": (MODULE_ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "planner": (PLANNER_ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "slice": (SLICE_ROOT / "VERSION").read_text(encoding="utf-8").strip(),
    }
    expected_versions = {
        "codereview": "0.7",
        "planner": "0.7",
        "slice": "0.4",
    }
    if versions != expected_versions:
        raise AssertionError(
            f"module versions must match task/scope contract release: "
            f"expected {expected_versions}, got {versions}"
        )
    capability_versions = {
        "codereview": str(codereview_capability["module"]["version"]),
        "planner": str(planner_capability["module"]["version"]),
        "slice": str(slice_capability["module"]["version"]),
    }
    if capability_versions != expected_versions:
        raise AssertionError(
            f"capability versions out of sync: {capability_versions}"
        )

    require_markers(
        [
            MODULE_ROOT / "MODULE.md",
            MODULE_ROOT / "README.md",
            MODULE_ROOT / "references" / "senior-global-code-review.md",
        ],
        {
            "Task/Scope Compliance",
            "task_scope_review.py",
            "union_without_suppression",
            "Verification Gate",
        },
        "codereview",
    )
    templates = set(codereview_capability["routing"].get("templates", []))
    expected_schema = (
        "wuyong-task-wizard/internal-modules/wuyong-codereview/"
        "templates/task-scope-review.schema.json"
    )
    if expected_schema not in templates:
        raise AssertionError("codereview capability must register task/scope schema")
    covered_by = set(codereview_capability["validation"].get("covered_by", []))
    if "python3 scripts/run_task_compliance_review_selftest.py" not in covered_by:
        raise AssertionError("codereview capability missing task/scope selftest")

    require_markers(
        [
            PLANNER_ROOT / "MODULE.md",
            PLANNER_ROOT / "README.md",
            PLANNER_ROOT / "templates" / "vertical-slice-plan-template.md",
        ],
        SLICE_CONTRACT_MARKERS
        | {
            "dependency_status: ready | blocked",
            "expand → bounded batches → contract",
            "普通任务不加载",
        },
        "vertical-slice planner",
    )
    require_markers(
        [
            SLICE_ROOT / "MODULE.md",
            SLICE_ROOT / "README.md",
            SLICE_ROOT / "templates" / "slice-contract-template.md",
        ],
        SLICE_CONTRACT_MARKERS
        | {
            "dependency_status: ready | blocked",
            "普通任务不加载",
        },
        "slice contract",
    )
    for label, capability in (
        ("vertical-slice planner", planner_capability),
        ("slice contract", slice_capability),
    ):
        required_markers = set(capability["validation"].get("required_markers", []))
        missing = SLICE_CONTRACT_MARKERS - required_markers
        if missing:
            raise AssertionError(
                f"{label} capability missing required markers: {sorted(missing)}"
            )


def validate_adversarial_contracts() -> None:
    base_payload: dict[str, Any] = {
        "task_contract": {
            "primary_goal": "Fix login retry",
            "acceptance": [
                {
                    "id": "A1",
                    "criterion": "Login retry succeeds once",
                    "status": "met",
                }
            ],
        },
        "scope_audit": {
            "status": "in_scope",
            "actual_changed_files": ["config/runtime.toml"],
            "claimed_changed_files": ["config/runtime.toml"],
            "changed_file_claim_matches": True,
            "file_results": [
                {
                    "file": "config/runtime.toml",
                    "acceptance_id": "A1",
                    "status": "in_scope",
                    "reason": "initial_scope",
                }
            ],
        },
        "global_review_result": {"status": "pass", "findings": []},
    }

    explicit_out_of_scope = json.loads(json.dumps(base_payload))
    explicit_out_of_scope["task_contract"]["out_of_scope"] = ["config/**"]
    explicit_out_of_scope["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": "Changes an explicitly excluded config path",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-explicit-out-of-scope",
        explicit_out_of_scope,
    )
    if result["compliance_status"] != "non_compliant" or not any(
        finding["finding_type"] == "out_of_scope_change"
        for finding in result["findings"]
    ):
        raise AssertionError(
            "explicit task_contract.out_of_scope path must block compliance"
        )

    missing_hunk_evidence = json.loads(json.dumps(base_payload))
    result = run_helper_payload(
        "adversarial-missing-hunk-evidence",
        missing_hunk_evidence,
    )
    if result["compliance_status"] != "inconclusive" or result[
        "combined_review"
    ]["pass_eligible"]:
        raise AssertionError(
            "changed files without semantic hunk evidence must be INCONCLUSIVE"
        )

    incomplete_live_audit = json.loads(json.dumps(base_payload))
    incomplete_live_audit["scope_audit"] = {"status": "in_scope"}
    incomplete_live_audit["semantic_hunks"] = []
    result = run_helper_payload(
        "adversarial-incomplete-live-audit",
        incomplete_live_audit,
    )
    if (
        result["compliance_status"] != "inconclusive"
        or result["combined_review"]["pass_eligible"]
        or not any(
            finding["finding_type"] == "scope_audit_incomplete"
            and finding["verdict"] == "INCONCLUSIVE"
            for finding in result["findings"]
        )
    ):
        raise AssertionError(
            "a non-empty but incomplete live Scope audit must be INCONCLUSIVE"
        )

    incomplete_file_result = json.loads(json.dumps(base_payload))
    incomplete_file_result["scope_audit"]["file_results"][0].pop("status")
    incomplete_file_result["scope_audit"]["file_results"][0].pop("reason")
    incomplete_file_result["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": "A valid hunk must not hide an incomplete live audit row",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-incomplete-live-audit-file-result",
        incomplete_file_result,
    )
    if (
        result["compliance_status"] != "inconclusive"
        or result["combined_review"]["pass_eligible"]
        or not any(
            finding["finding_type"] == "scope_audit_incomplete"
            and finding["verdict"] == "INCONCLUSIVE"
            for finding in result["findings"]
        )
    ):
        raise AssertionError(
            "file_results without non-empty status/reason must not produce PASS"
        )

    for fixture_id, status, reason in (
        (
            "adversarial-unknown-live-audit-file-status",
            "invented",
            "initial_scope",
        ),
        (
            "adversarial-unknown-live-audit-file-reason",
            "in_scope",
            "invented",
        ),
        (
            "adversarial-invalid-live-audit-status-reason-pair",
            "in_scope",
            "no_touch",
        ),
    ):
        invalid_live_row = json.loads(json.dumps(base_payload))
        invalid_live_row["scope_audit"]["file_results"][0].update(
            {"status": status, "reason": reason}
        )
        invalid_live_row["semantic_hunks"] = [
            {
                "file": "config/runtime.toml",
                "hunk_id": "hunk-config",
                "marker": "mapped",
                "authorized_path": True,
                "acceptance_id": "A1",
                "summary": "A valid hunk must not hide an invalid live audit row",
                "tags": [],
            }
        ]
        result = run_helper_payload(fixture_id, invalid_live_row)
        if (
            result["compliance_status"] != "inconclusive"
            or result["combined_review"]["pass_eligible"]
            or not any(
                finding["finding_type"] == "scope_audit_incomplete"
                and finding["verdict"] == "INCONCLUSIVE"
                for finding in result["findings"]
            )
        ):
            raise AssertionError(
                f"{fixture_id}: invalid live Scope status/reason must be "
                "INCONCLUSIVE"
            )

    empty_hunk_shell = json.loads(json.dumps(base_payload))
    empty_hunk_shell["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "",
            "marker": "mapped",
            "authorized_path": False,
            "acceptance_id": "A1",
            "summary": "",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-empty-hunk-shell",
        empty_hunk_shell,
    )
    if (
        result["compliance_status"] != "inconclusive"
        or result["combined_review"]["pass_eligible"]
        or not any(
            finding["finding_type"] == "semantic_hunk_evidence_incomplete"
            and finding["verdict"] == "INCONCLUSIVE"
            for finding in result["findings"]
        )
    ):
        raise AssertionError(
            "an empty mapped hunk shell must not count as semantic coverage"
        )

    non_object_hunk = json.loads(json.dumps(base_payload))
    non_object_hunk["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": "Valid hunk alongside malformed evidence",
            "tags": [],
        },
        "malformed-hunk",
    ]
    result = run_helper_payload(
        "adversarial-non-object-semantic-hunk",
        non_object_hunk,
    )
    if (
        result["compliance_status"] != "inconclusive"
        or result["combined_review"]["pass_eligible"]
        or not any(
            finding["finding_type"] == "semantic_hunk_evidence_incomplete"
            and finding["verdict"] == "INCONCLUSIVE"
            for finding in result["findings"]
        )
    ):
        raise AssertionError(
            "a non-object semantic_hunks item must not be silently discarded"
        )

    wrong_type_hunk = json.loads(json.dumps(base_payload))
    wrong_type_hunk["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": {"invented": "identity"},
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": ["invented", "summary"],
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-wrong-type-semantic-hunk",
        wrong_type_hunk,
    )
    if (
        result["compliance_status"] != "inconclusive"
        or result["combined_review"]["pass_eligible"]
        or not any(
            finding["finding_type"] == "semantic_hunk_evidence_incomplete"
            and finding["verdict"] == "INCONCLUSIVE"
            for finding in result["findings"]
        )
    ):
        raise AssertionError(
            "wrong-type semantic hunk evidence must not be string-coerced into PASS"
        )

    unknown_file_mapping = json.loads(json.dumps(base_payload))
    unknown_file_mapping["scope_audit"]["file_results"][0][
        "acceptance_id"
    ] = "A999"
    unknown_file_mapping["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": "Maps to a known Acceptance only at hunk level",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-unknown-file-acceptance",
        unknown_file_mapping,
    )
    if result["compliance_status"] != "non_compliant" or not any(
        finding["finding_type"] == "changed_file_without_acceptance_mapping"
        for finding in result["findings"]
    ):
        raise AssertionError(
            "file_result acceptance_id must belong to the task contract"
        )

    empty_hunk_mapping = json.loads(json.dumps(base_payload))
    empty_hunk_mapping["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "",
            "summary": "Claims mapped without an Acceptance identity",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-empty-hunk-acceptance",
        empty_hunk_mapping,
    )
    if result["compliance_status"] != "non_compliant" or not any(
        finding["finding_type"] == "changed_file_without_acceptance_mapping"
        for finding in result["findings"]
    ):
        raise AssertionError(
            "mapped hunk acceptance_id must be non-empty and known"
        )

    unsupported_not_applicable = json.loads(json.dumps(base_payload))
    unsupported_not_applicable["task_contract"]["acceptance"][0][
        "status"
    ] = "not_applicable"
    unsupported_not_applicable["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": "Maps the changed hunk",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-unsupported-not-applicable",
        unsupported_not_applicable,
    )
    if result["compliance_status"] != "inconclusive" or result[
        "combined_review"
    ]["pass_eligible"]:
        raise AssertionError(
            "not_applicable without reason and evidence must be INCONCLUSIVE"
        )

    whitespace_not_applicable = json.loads(json.dumps(base_payload))
    whitespace_not_applicable["task_contract"]["acceptance"][0].update(
        {
            "status": "not_applicable",
            "not_applicable_reason": "not relevant to this platform",
            "evidence": ["   "],
        }
    )
    whitespace_not_applicable["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": "Maps the changed hunk",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-whitespace-not-applicable-evidence",
        whitespace_not_applicable,
    )
    if result["compliance_status"] != "inconclusive" or result[
        "combined_review"
    ]["pass_eligible"]:
        raise AssertionError(
            "whitespace-only not_applicable evidence must be INCONCLUSIVE"
        )

    missing_contract_with_changes = json.loads(json.dumps(base_payload))
    missing_contract_with_changes.pop("task_contract")
    missing_contract_with_changes["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": "Cannot be mapped without the original task contract",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-missing-contract-with-changes",
        missing_contract_with_changes,
    )
    if (
        result["compliance_status"] != "inconclusive"
        or result["combined_review"]["pass_eligible"]
        or any(
            finding["verdict"] in {"CONFIRMED", "LIKELY_RISK"}
            and finding["finding_type"]
            == "changed_file_without_acceptance_mapping"
            for finding in result["findings"]
        )
    ):
        raise AssertionError(
            "missing task contract with actual changes must remain INCONCLUSIVE "
            "and may not fabricate a confirmed Acceptance-mapping failure"
        )

    incomplete_contract_with_changes = json.loads(json.dumps(base_payload))
    incomplete_contract_with_changes["task_contract"] = {
        "primary_goal": "",
        "acceptance": [],
    }
    incomplete_contract_with_changes["semantic_hunks"] = [
        {
            "file": "config/runtime.toml",
            "hunk_id": "hunk-config",
            "marker": "mapped",
            "authorized_path": True,
            "acceptance_id": "A1",
            "summary": "Cannot be mapped against an incomplete contract",
            "tags": [],
        }
    ]
    result = run_helper_payload(
        "adversarial-incomplete-contract-with-changes",
        incomplete_contract_with_changes,
    )
    if (
        result["compliance_status"] != "inconclusive"
        or result["combined_review"]["pass_eligible"]
        or any(
            finding["verdict"] in {"CONFIRMED", "LIKELY_RISK"}
            and finding["finding_type"]
            == "changed_file_without_acceptance_mapping"
            for finding in result["findings"]
        )
    ):
        raise AssertionError(
            "incomplete task contract with actual changes must remain INCONCLUSIVE "
            "and may not fabricate a confirmed Acceptance-mapping failure"
        )

    def payload_for_path(path: str, boundary: str) -> dict[str, Any]:
        payload = json.loads(json.dumps(base_payload))
        payload["task_contract"]["out_of_scope"] = [boundary]
        payload["scope_audit"]["actual_changed_files"] = [path]
        payload["scope_audit"]["claimed_changed_files"] = [path]
        payload["scope_audit"]["file_results"][0]["file"] = path
        payload["semantic_hunks"] = [
            {
                "file": path,
                "hunk_id": "hunk-path",
                "marker": "mapped",
                "authorized_path": True,
                "acceptance_id": "A1",
                "summary": "Path-glob dialect probe",
                "tags": [],
            }
        ]
        return payload

    for fixture_id, path, boundary, expected_status in (
        (
            "adversarial-directory-boundary",
            "config/nested/runtime.toml",
            "config",
            "non_compliant",
        ),
        (
            "adversarial-single-star-does-not-cross-separator",
            "src/nested/login.py",
            "src/*",
            "compliant",
        ),
        (
            "adversarial-double-star-zero-level",
            "src/test_login.py",
            "src/**/test*.py",
            "non_compliant",
        ),
        (
            "adversarial-double-star-multiple-levels",
            "src/unit/auth/test_login.py",
            "src/**/test*.py",
            "non_compliant",
        ),
    ):
        result = run_helper_payload(
            fixture_id,
            payload_for_path(path, boundary),
        )
        if result["compliance_status"] != expected_status:
            raise AssertionError(
                f"{fixture_id}: expected {expected_status}, "
                f"got {result['compliance_status']}"
            )

    for fixture_id, boundary in (
        ("adversarial-absolute-out-of-scope-boundary", "/config/**"),
        ("adversarial-parent-out-of-scope-boundary", "../config/**"),
        ("adversarial-embedded-parent-out-of-scope-boundary", "config/../secret/**"),
        ("adversarial-drive-relative-out-of-scope-boundary", "C:secret/**"),
    ):
        result = run_helper_payload(
            fixture_id,
            payload_for_path("config/runtime.toml", boundary),
        )
        if (
            result["compliance_status"] != "inconclusive"
            or result["combined_review"]["pass_eligible"]
            or not any(
                finding["finding_type"] == "task_contract_incomplete"
                and finding["verdict"] == "INCONCLUSIVE"
                for finding in result["findings"]
            )
        ):
            raise AssertionError(
                f"{fixture_id}: unsafe repository path glob must be rejected "
                "as an INCONCLUSIVE task contract"
            )


def validate_v2_evidence_contracts() -> None:
    task_diff = "a" * 64
    scope_session = "scope-session-v2"
    before = "b" * 64
    after = "c" * 64
    content = "d" * 64
    base: dict[str, Any] = {
        "task_contract": {
            "scope_semantics_version": 2,
            "primary_goal": "修复重试行为",
            "primary_output": "可验证的重试修复",
            "in_scope": ["登录失败后的单次有界重试"],
            "out_of_scope": ["不得改变认证协议"],
            "acceptance": [
                {
                    "id": "A1",
                    "criterion": "单次重试通过真实验证",
                    "status": "pass",
                }
            ],
        },
        "scope_audit": {
            "status": "in_scope",
            "scope_session_id": scope_session,
            "task_diff_sha256": task_diff,
            "actual_changed_files": ["src/login.py"],
            "claimed_changed_files": ["src/login.py"],
            "changed_file_claim_matches": True,
            "file_results": [
                {
                    "file": "src/login.py",
                    "acceptance_id": "A1",
                    "status": "in_scope",
                    "reason": "initial_scope",
                }
            ],
        },
        "verification_audit": {
            "completion_decision": "pass",
            "verification_context_sha256": "e" * 64,
            "scope_session_id": scope_session,
            "task_diff_sha256": task_diff,
            "acceptance_matrix": [
                {
                    "id": "A1",
                    "status": "pass",
                    "command_ids": ["command-1"],
                    "evidence_ids": ["evidence-1"],
                }
            ],
            "command_results": [
                {"command_id": "command-1", "result": "pass"}
            ],
            "accepted_evidence": [
                {
                    "evidence_id": "evidence-1",
                    "command_id": "command-1",
                }
            ],
        },
        "semantic_diff_evidence": {
            "task_diff_sha256": task_diff,
            "hunks": [
                {
                    "file": "src/login.py",
                    "hunk_id": "hunk-1",
                    "task_diff_sha256": task_diff,
                    "file_before_fingerprint": before,
                    "file_after_fingerprint": after,
                    "hunk_content_sha256": content,
                }
            ],
        },
        "semantic_hunks": [
            {
                "file": "src/login.py",
                "hunk_id": "hunk-1",
                "task_diff_sha256": task_diff,
                "file_before_fingerprint": before,
                "file_after_fingerprint": after,
                "hunk_content_sha256": content,
                "acceptance_id": "A1",
                "marker": "mapped",
                "authorized_path": True,
                "summary": "只实现单次重试",
                "tags": [],
                "review_source": "fresh_minimal_reviewer",
                "out_of_scope_reference": "",
            }
        ],
        "global_review_result": {"status": "pass"},
    }

    result = run_helper_payload("v2-valid-evidence", base)
    if result["compliance_status"] != "compliant":
        raise AssertionError(
            f"valid v2 Verification/Diff binding should pass: {result['findings']}"
        )

    no_verification = json.loads(json.dumps(base))
    no_verification.pop("verification_audit")
    result = run_helper_payload("v2-self-reported-pass", no_verification)
    if result["compliance_status"] != "inconclusive" or not any(
        item["finding_type"] == "acceptance_evidence_incomplete"
        for item in result["findings"]
    ):
        raise AssertionError(
            "caller-reported Acceptance pass without Verification must be INCONCLUSIVE"
        )

    for fixture_id, field, value in (
        ("v2-wrong-scope-session", "scope_session_id", "other-session"),
        ("v2-old-task-diff", "task_diff_sha256", "f" * 64),
    ):
        invalid = json.loads(json.dumps(base))
        invalid["verification_audit"][field] = value
        result = run_helper_payload(fixture_id, invalid)
        if result["compliance_status"] != "inconclusive":
            raise AssertionError(
                f"{fixture_id}: cross-session or stale Verification must be INCONCLUSIVE"
            )

    missing_binding = json.loads(json.dumps(base))
    missing_binding["semantic_hunks"][0].pop("hunk_content_sha256")
    result = run_helper_payload("v2-hunk-missing-binding", missing_binding)
    if result["compliance_status"] != "inconclusive":
        raise AssertionError("semantic hunk without real Diff binding must be INCONCLUSIVE")

    mismatched_content = json.loads(json.dumps(base))
    mismatched_content["semantic_hunks"][0]["hunk_content_sha256"] = "f" * 64
    result = run_helper_payload("v2-hunk-content-mismatch", mismatched_content)
    if result["compliance_status"] != "inconclusive":
        raise AssertionError("semantic hunk content mismatch must be INCONCLUSIVE")

    unrequested_refactor = json.loads(json.dumps(base))
    unrequested_refactor["semantic_hunks"][0]["tags"] = ["unrequested_refactor"]
    result = run_helper_payload("v2-authorized-file-extra-refactor", unrequested_refactor)
    if result["compliance_status"] != "non_compliant":
        raise AssertionError(
            "authorized path may not hide an unrequested same-file refactor"
        )

    semantic_violation = json.loads(json.dumps(base))
    semantic_violation["semantic_hunks"][0].update(
        {
            "marker": "out_of_scope",
            "acceptance_id": "",
            "out_of_scope_reference": "不得改变认证协议",
        }
    )
    result = run_helper_payload("v2-semantic-out-of-scope", semantic_violation)
    if result["compliance_status"] != "non_compliant":
        raise AssertionError("semantic out_of_scope violation must be non-compliant")

    path_violation = json.loads(json.dumps(base))
    path_violation["scope_audit"]["status"] = "blocked"
    path_violation["scope_audit"]["file_results"][0].update(
        {"status": "blocked", "reason": "no_touch"}
    )
    result = run_helper_payload("v2-path-scope-violation", path_violation)
    if result["compliance_status"] != "non_compliant":
        raise AssertionError("Scope Guard path violation must remain independently fatal")

    semantic_text_is_not_path = json.loads(json.dumps(base))
    semantic_text_is_not_path["task_contract"]["out_of_scope"] = [
        "src/login.py 不是路径规则，而是业务语义说明"
    ]
    result = run_helper_payload("v2-semantic-not-path-glob", semantic_text_is_not_path)
    if result["compliance_status"] != "compliant":
        raise AssertionError(
            "v2 semantic out_of_scope text must not be evaluated as a path glob"
        )


def run_selftest() -> list[str]:
    problems: list[str] = []
    try:
        if not HELPER.is_file():
            raise AssertionError(f"missing task/scope review helper: {HELPER}")
        if not SCHEMA.is_file():
            raise AssertionError(f"missing task/scope review schema: {SCHEMA}")
        schema = load_json(SCHEMA)
        validate_schema_contract(schema)
        fixtures = sorted(FIXTURE_ROOT.glob("*.json"))
        if len(fixtures) != EXPECTED_FIXTURE_COUNT:
            raise AssertionError(
                f"expected exactly {EXPECTED_FIXTURE_COUNT} task/scope fixtures, "
                f"found {len(fixtures)}"
            )
        fixture_ids: set[str] = set()
        observed_finding_types: set[str] = set()
        for path in fixtures:
            fixture = load_json(path)
            fixture_id = str(fixture.get("fixture_id") or "")
            if not fixture_id:
                raise AssertionError(f"fixture_id missing: {path}")
            if fixture_id in fixture_ids:
                raise AssertionError(f"duplicate fixture_id: {fixture_id}")
            fixture_ids.add(fixture_id)
            expected_status, expected_types, expected_combined = FIXTURE_CONTRACTS.get(
                fixture_id, ("", set(), "")
            )
            fixture_expected = fixture.get("expected", {})
            if (
                fixture_expected.get("compliance_status") != expected_status
                or set(fixture_expected.get("finding_types", [])) != expected_types
                or fixture_expected.get("combined_status") != expected_combined
            ):
                raise AssertionError(
                    f"{fixture_id}: fixture expectation differs from fixed contract"
                )
            if fixture_id == "missing-task-contract" and "task_contract" in fixture.get(
                "input", {}
            ):
                raise AssertionError(
                    "missing-task-contract fixture may not provide task_contract"
                )
            if fixture_id in {"global-pass-task-fail", "global-fail-task-pass"}:
                global_result = fixture.get("input", {}).get(
                    "global_review_result", {}
                )
                expected_global_status = (
                    "pass" if fixture_id == "global-pass-task-fail" else "fail"
                )
                if global_result.get("status") != expected_global_status:
                    raise AssertionError(
                        f"{fixture_id} fixture must provide global "
                        f"{expected_global_status}"
                    )
            first_result = run_helper(path)
            second_result = run_helper(path)
            if first_result != second_result:
                raise AssertionError(
                    f"{fixture_id}: helper output is not deterministic"
                )
            validate_result(fixture, first_result)
            observed_finding_types.update(
                str(finding["finding_type"])
                for finding in first_result.get("findings", [])
                if isinstance(finding, dict) and "finding_type" in finding
            )
        if fixture_ids != EXPECTED_FIXTURE_IDS:
            raise AssertionError(
                "fixed fixture scenarios differ: "
                f"missing={sorted(EXPECTED_FIXTURE_IDS - fixture_ids)}, "
                f"extra={sorted(fixture_ids - EXPECTED_FIXTURE_IDS)}"
            )
        if not REQUIRED_FINDING_TYPES <= observed_finding_types:
            raise AssertionError(
                "fixed fixtures do not exercise finding types: "
                f"{sorted(REQUIRED_FINDING_TYPES - observed_finding_types)}"
            )
        validate_adversarial_contracts()
        validate_v2_evidence_contracts()
        validate_static_contracts()
    except AssertionError as exc:
        problems.append(str(exc))
    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL task/scope compliance review selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(
        "PASS task/scope compliance review selftest "
        f"({EXPECTED_FIXTURE_COUNT} fixtures)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
