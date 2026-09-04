#!/usr/bin/env python3
"""Normalize candidate findings without granting them unearned verification state."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from typing import Any

from review_run import ContractError, REVIEW_MODES, _object_pairs_no_duplicates, _relative_selector, _string_list


FINDING_SCHEMA_VERSION = "wuyong-review-finding/v1"
FINDING_STATUSES = (
    "candidate",
    "likely",
    "reproduced",
    "verified",
    "dismissed",
    "needs_runtime_evidence",
)
ORIGINS = ("provider", "deterministic_rule", "model", "runtime")
SEVERITIES = ("critical", "high", "medium", "low", "info")
CONFIDENCES = ("certain", "likely", "possible", "unknown")
TEST_STATUSES = ("not_run", "pass", "fail", "partial", "unverified")
FRESHNESS_VALUES = ("current", "stale", "unknown")


def _as_string(value: Any, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ContractError(f"{label} must be a {'string' if allow_empty else 'non-empty string'}")
    return value


def _optional_string_list(raw: dict[str, Any], key: str) -> list[str]:
    value = raw.get(key, [])
    return _string_list(value, key)


def _normalize_locations(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ContractError("locations must be an array")
    result: list[dict[str, Any]] = []
    for index, location in enumerate(value):
        label = f"locations[{index}]"
        if isinstance(location, str):
            path = _as_string(location, label)
            _relative_selector(path, label)
            result.append({"path": path, "line": None, "end_line": None, "symbol": None})
            continue
        if not isinstance(location, dict):
            raise ContractError(f"{label} must be a path string or object")
        unknown = sorted(set(location) - {"path", "line", "end_line", "symbol"})
        if unknown:
            raise ContractError(f"{label} has unknown fields: {', '.join(unknown)}")
        path = _as_string(location.get("path"), f"{label}.path")
        _relative_selector(path, f"{label}.path")
        line = location.get("line")
        end_line = location.get("end_line")
        symbol = location.get("symbol")
        for name, number in (("line", line), ("end_line", end_line)):
            if number is not None and (not isinstance(number, int) or isinstance(number, bool) or number < 1):
                raise ContractError(f"{label}.{name} must be null or a positive integer")
        if line is not None and end_line is not None and end_line < line:
            raise ContractError(f"{label}.end_line cannot precede line")
        if symbol is not None and (not isinstance(symbol, str) or not symbol):
            raise ContractError(f"{label}.symbol must be null or a non-empty string")
        result.append({"path": path, "line": line, "end_line": end_line, "symbol": symbol})
    return result


def _stable_finding_id(raw: dict[str, Any], review_run_id: str) -> str:
    existing = raw.get("finding_id")
    if existing is not None:
        value = _as_string(existing, "finding_id")
        if not value.startswith("finding:"):
            raise ContractError("finding_id must start with finding:")
        return value
    identity = {
        "review_run_id": review_run_id,
        "category": raw.get("category"),
        "problem_summary": raw.get("problem_summary"),
        "locations": raw.get("locations", []),
    }
    digest = hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:20]
    return f"finding:{digest}"


def _bounded_status(
    requested: str,
    origin: str,
    confidence: str,
    freshness: str,
    runtime_evidence_ids: list[str],
    reproduction_observed: bool,
    verification_contract_satisfied: bool,
    warnings: list[str],
) -> str:
    if requested not in FINDING_STATUSES:
        raise ContractError("status is invalid")
    if freshness != "current":
        if requested != "candidate":
            warnings.append("非当前数据不能支撑高于 candidate 的状态，已降级。")
        return "candidate"
    # Provider output is candidate material.  In particular, fields carried in
    # provider JSON cannot attest that Wuyong runtime evidence was observed or
    # that the Finding verification contract was satisfied.
    if origin == "provider":
        bounded = "likely" if confidence in ("certain", "likely") else "candidate"
        if requested != bounded:
            warnings.append("Provider 输出最多进入 candidate 或 likely，自报运行证据和验证状态不能越级。")
        return bounded
    if requested == "dismissed":
        return requested
    if requested == "verified":
        if (
            origin == "runtime"
            and runtime_evidence_ids
            and reproduction_observed
            and verification_contract_satisfied
        ):
            return "verified"
        warnings.append("verified 需要 Wuyong 运行时证据、可复现观察和 Finding 验证合同，已降级。")
        if origin == "runtime" and runtime_evidence_ids and reproduction_observed:
            return "reproduced"
        return "needs_runtime_evidence"
    if requested == "reproduced":
        if origin == "runtime" and runtime_evidence_ids and reproduction_observed:
            return "reproduced"
        warnings.append("reproduced 需要 Wuyong 运行时证据和可复现观察，已降级。")
        return "needs_runtime_evidence"
    return requested


def normalize_finding(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ContractError("finding input must be an object")
    review_run_id = _as_string(raw.get("review_run_id"), "review_run_id")
    if not review_run_id.startswith("review:"):
        raise ContractError("review_run_id must start with review:")
    review_mode = raw.get("review_mode")
    if review_mode not in REVIEW_MODES:
        raise ContractError("review_mode is invalid")
    origin = raw.get("finding_origin", "provider")
    if origin not in ORIGINS:
        raise ContractError("finding_origin is invalid")
    severity = raw.get("severity", "medium")
    confidence = raw.get("confidence", "unknown")
    test_status = raw.get("test_status", "not_run")
    freshness = raw.get("freshness", "unknown")
    if severity not in SEVERITIES:
        raise ContractError("severity is invalid")
    if confidence not in CONFIDENCES:
        raise ContractError("confidence is invalid")
    if test_status not in TEST_STATUSES:
        raise ContractError("test_status is invalid")
    if freshness not in FRESHNESS_VALUES:
        raise ContractError("freshness is invalid")

    evidence_ids = _optional_string_list(raw, "evidence_ids")
    provider_receipt_ids = _optional_string_list(raw, "provider_receipt_ids")
    runtime_evidence_ids = _optional_string_list(raw, "runtime_evidence_ids")
    deterministic_rule_ids = _optional_string_list(raw, "deterministic_rule_ids")
    if origin == "provider" and not provider_receipt_ids:
        raise ContractError("provider finding requires provider_receipt_ids")
    if origin == "deterministic_rule" and (not deterministic_rule_ids or not evidence_ids):
        raise ContractError("deterministic_rule finding requires deterministic_rule_ids and evidence_ids")
    reproduction_observed = raw.get("reproduction_observed", False)
    verification_contract_satisfied = raw.get("verification_contract_satisfied", False)
    if not isinstance(reproduction_observed, bool):
        raise ContractError("reproduction_observed must be a boolean")
    if not isinstance(verification_contract_satisfied, bool):
        raise ContractError("verification_contract_satisfied must be a boolean")
    if reproduction_observed and not runtime_evidence_ids:
        raise ContractError("reproduction_observed requires runtime_evidence_ids")
    if verification_contract_satisfied and not runtime_evidence_ids:
        raise ContractError("verification_contract_satisfied requires runtime_evidence_ids")

    warnings = _optional_string_list(raw, "normalization_warnings")
    requested_status = raw.get("status", "candidate")
    status = _bounded_status(
        requested_status,
        origin,
        confidence,
        freshness,
        runtime_evidence_ids,
        reproduction_observed,
        verification_contract_satisfied,
        warnings,
    )
    result = {
        "schema_version": FINDING_SCHEMA_VERSION,
        "finding_id": _stable_finding_id(raw, review_run_id),
        "review_run_id": review_run_id,
        "review_mode": review_mode,
        "finding_origin": origin,
        "category": _as_string(raw.get("category"), "category"),
        "severity": severity,
        "confidence": confidence,
        "status": status,
        "locations": _normalize_locations(raw.get("locations", [])),
        "affected_code_nodes": _optional_string_list(raw, "affected_code_nodes"),
        "affected_business_entities": _optional_string_list(raw, "affected_business_entities"),
        "affected_architecture_components": _optional_string_list(raw, "affected_architecture_components"),
        "evidence_ids": evidence_ids,
        "provider_receipt_ids": provider_receipt_ids,
        "runtime_evidence_ids": runtime_evidence_ids,
        "deterministic_rule_ids": deterministic_rule_ids,
        "problem_summary": _as_string(raw.get("problem_summary"), "problem_summary"),
        "failure_scenario": _as_string(raw.get("failure_scenario", ""), "failure_scenario", allow_empty=True),
        "impact_reasoning_summary": _as_string(
            raw.get("impact_reasoning_summary", ""), "impact_reasoning_summary", allow_empty=True
        ),
        "recommended_verification": _optional_string_list(raw, "recommended_verification"),
        "false_positive_conditions": _optional_string_list(raw, "false_positive_conditions"),
        "test_status": test_status,
        "freshness": freshness,
        "reproduction_observed": reproduction_observed,
        "verification_contract_satisfied": verification_contract_satisfied,
        "normalization_warnings": warnings,
    }
    return result


def validate_finding(data: dict[str, Any]) -> dict[str, Any]:
    required = {
        "schema_version",
        "finding_id",
        "review_run_id",
        "review_mode",
        "finding_origin",
        "category",
        "severity",
        "confidence",
        "status",
        "locations",
        "affected_code_nodes",
        "affected_business_entities",
        "affected_architecture_components",
        "evidence_ids",
        "provider_receipt_ids",
        "runtime_evidence_ids",
        "deterministic_rule_ids",
        "problem_summary",
        "failure_scenario",
        "impact_reasoning_summary",
        "recommended_verification",
        "false_positive_conditions",
        "test_status",
        "freshness",
        "reproduction_observed",
        "verification_contract_satisfied",
        "normalization_warnings",
    }
    missing = sorted(required - set(data))
    unknown = sorted(set(data) - required)
    if missing:
        raise ContractError(f"finding missing fields: {', '.join(missing)}")
    if unknown:
        raise ContractError(f"finding has unknown fields: {', '.join(unknown)}")
    if data["schema_version"] != FINDING_SCHEMA_VERSION:
        raise ContractError(f"schema_version must be {FINDING_SCHEMA_VERSION}")
    normalized = normalize_finding({key: value for key, value in data.items() if key != "schema_version"})
    material_fields = required - {"schema_version", "normalization_warnings"}
    for key in material_fields:
        if normalized[key] != data[key]:
            raise ContractError(f"finding violates normalization policy at {key}")
    return data


def load_json(path: str) -> dict[str, Any]:
    try:
        if path == "-":
            value = json.loads(sys.stdin.read(), object_pairs_hook=_object_pairs_no_duplicates)
        else:
            with open(path, "r", encoding="utf-8") as handle:
                value = json.load(handle, object_pairs_hook=_object_pairs_no_duplicates)
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"cannot read JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ContractError("JSON root must be an object")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Normalize or validate a Wuyong review finding")
    subparsers = parser.add_subparsers(dest="command", required=True)
    normalize = subparsers.add_parser("normalize", help="normalize a candidate finding")
    normalize.add_argument("--input", required=True, help="input JSON path, or - for stdin")
    normalize.add_argument("--output")
    validate = subparsers.add_parser("validate", help="validate an already normalized finding")
    validate.add_argument("--input", required=True, help="input JSON path, or - for stdin")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        data = load_json(args.input)
        if args.command == "normalize":
            result = normalize_finding(data)
            rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            if args.output:
                with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(rendered)
            else:
                sys.stdout.write(rendered)
        else:
            result = validate_finding(data)
            sys.stdout.write(
                json.dumps(
                    {"status": "pass", "finding_id": result["finding_id"], "finding_status": result["status"]},
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
        return 0
    except (ContractError, OSError) as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
