#!/usr/bin/env python3
"""Create and validate the stable Wuyong code-review run contract.

This module deliberately does not invoke providers or create a Wizard session.  It
only materializes and checks data owned by the existing Wizard lifecycle.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any


RUN_SCHEMA_VERSION = "wuyong-review-run/v1"
REVIEW_MODES = ("DELTA", "FULL", "TARGETED")
VERIFICATION_STATUSES = ("pass", "partial", "blocked", "unverified", "waived_by_user")
COVERAGE_STATUSES = ("complete", "partial", "not_run", "unavailable")
RUN_ID_RE = re.compile(r"^review:[A-Za-z0-9._:-]+$")


class ContractError(ValueError):
    """Raised when a review contract is malformed or semantically dishonest."""


def _object_pairs_no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ContractError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_json(path: str) -> dict[str, Any]:
    if path == "-":
        payload = sys.stdin.read()
    else:
        with open(path, "r", encoding="utf-8") as handle:
            payload = handle.read()
    try:
        value = json.loads(payload, object_pairs_hook=_object_pairs_no_duplicates)
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"cannot read JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ContractError("JSON root must be an object")
    return value


def _require_exact_keys(value: dict[str, Any], required: set[str], allowed: set[str], label: str) -> None:
    missing = sorted(required - set(value))
    unknown = sorted(set(value) - allowed)
    if missing:
        raise ContractError(f"{label} missing fields: {', '.join(missing)}")
    if unknown:
        raise ContractError(f"{label} has unknown fields: {', '.join(unknown)}")


def _string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ContractError(f"{label} must be an array of strings")
    if len(value) != len(set(value)):
        raise ContractError(f"{label} must not contain duplicates")
    return value


def _nullable_string(value: Any, label: str) -> str | None:
    if value is not None and (not isinstance(value, str) or not value):
        raise ContractError(f"{label} must be null or a non-empty string")
    return value


def _absolute_path(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ContractError(f"{label} must be a non-empty string")
    if not (PurePosixPath(value).is_absolute() or PureWindowsPath(value).is_absolute()):
        raise ContractError(f"{label} must be absolute")
    return value


def _relative_selector(value: str, label: str) -> str:
    if "\x00" in value:
        raise ContractError(f"{label} contains a null byte")
    normalized = value.replace("\\", "/")
    if PurePosixPath(normalized).is_absolute() or PureWindowsPath(value).is_absolute():
        raise ContractError(f"{label} must be workspace-relative")
    if ".." in PurePosixPath(normalized).parts:
        raise ContractError(f"{label} must not traverse outside the workspace")
    return value


def _validate_scope(scope: Any) -> None:
    if not isinstance(scope, dict):
        raise ContractError("scope must be an object")
    keys = {"include", "exclude", "no_touch"}
    _require_exact_keys(scope, keys, keys, "scope")
    include = _string_list(scope["include"], "scope.include")
    exclude = _string_list(scope["exclude"], "scope.exclude")
    no_touch = _string_list(scope["no_touch"], "scope.no_touch")
    for key, values in (("include", include), ("exclude", exclude), ("no_touch", no_touch)):
        for index, value in enumerate(values):
            _relative_selector(value, f"scope.{key}[{index}]")
    if set(include) & set(no_touch):
        raise ContractError("scope.include and scope.no_touch must not overlap exactly")


def _validate_target(target: Any, mode: str) -> None:
    if target is None:
        if mode == "TARGETED":
            raise ContractError("TARGETED review requires target")
        return
    if not isinstance(target, dict):
        raise ContractError("target must be null or an object")
    allowed = {"paths", "symbols", "business_entities", "problem_statement"}
    _require_exact_keys(target, set(), allowed, "target")
    useful = False
    for key in ("paths", "symbols", "business_entities"):
        if key in target:
            values = _string_list(target[key], f"target.{key}")
            if key == "paths":
                for index, value in enumerate(values):
                    _relative_selector(value, f"target.paths[{index}]")
            useful = bool(values) or useful
    if "problem_statement" in target:
        if not isinstance(target["problem_statement"], str):
            raise ContractError("target.problem_statement must be a string")
        useful = bool(target["problem_statement"].strip()) or useful
    if mode == "TARGETED" and not useful:
        raise ContractError("TARGETED review requires at least one non-empty target selector")


def _validate_diff(actual_diff: Any, mode: str) -> None:
    if not isinstance(actual_diff, dict):
        raise ContractError("actual_diff must be an object")
    keys = {"status", "files", "shown", "total", "truncated"}
    _require_exact_keys(actual_diff, keys, keys, "actual_diff")
    if actual_diff["status"] not in ("captured", "not_applicable", "unavailable"):
        raise ContractError("actual_diff.status is invalid")
    if mode == "DELTA" and actual_diff["status"] == "not_applicable":
        raise ContractError("DELTA review cannot use actual_diff.status=not_applicable")
    files = _string_list(actual_diff["files"], "actual_diff.files")
    for index, value in enumerate(files):
        _relative_selector(value, f"actual_diff.files[{index}]")
    shown = actual_diff["shown"]
    total = actual_diff["total"]
    truncated = actual_diff["truncated"]
    if not isinstance(shown, int) or isinstance(shown, bool) or shown < 0:
        raise ContractError("actual_diff.shown must be a non-negative integer")
    if total is not None and (not isinstance(total, int) or isinstance(total, bool) or total < 0):
        raise ContractError("actual_diff.total must be null or a non-negative integer")
    if not isinstance(truncated, bool):
        raise ContractError("actual_diff.truncated must be a boolean")
    if shown != len(files):
        raise ContractError("actual_diff.shown must equal the number of listed files")
    if total is not None and total < shown:
        raise ContractError("actual_diff.total must be greater than or equal to shown")
    if truncated and total is None:
        raise ContractError("truncated actual_diff must report total")
    if not truncated and total != shown:
        raise ContractError("non-truncated actual_diff.total must equal shown")
    if actual_diff["status"] != "captured" and (files or shown or total not in (0, None) or truncated):
        raise ContractError("non-captured actual_diff cannot claim file coverage")


def _validate_provider_selection(selection: Any) -> None:
    if not isinstance(selection, dict):
        raise ContractError("provider_selection must be an object")
    keys = {"primary", "secondary", "unavailable_capabilities"}
    _require_exact_keys(selection, keys, keys, "provider_selection")
    primary = _nullable_string(selection["primary"], "provider_selection.primary")
    secondary = _nullable_string(selection["secondary"], "provider_selection.secondary")
    _string_list(selection["unavailable_capabilities"], "provider_selection.unavailable_capabilities")
    if primary is not None and primary == secondary:
        raise ContractError("primary and secondary providers must be different")


def _validate_coverage(coverage: Any, scope: dict[str, Any]) -> None:
    if not isinstance(coverage, dict):
        raise ContractError("review_coverage must be an object")
    keys = {
        "static_scan_coverage",
        "graph_extraction_coverage",
        "semantic_review_coverage",
        "supported_languages",
        "unsupported_languages",
        "excluded_paths",
        "no_touch_paths",
        "truncated_results",
        "reviewed_partitions",
        "unreviewed_partitions",
    }
    _require_exact_keys(coverage, keys, keys, "review_coverage")
    for key in ("static_scan_coverage", "graph_extraction_coverage", "semantic_review_coverage"):
        if coverage[key] not in COVERAGE_STATUSES:
            raise ContractError(f"review_coverage.{key} is invalid")
    for key in (
        "supported_languages",
        "unsupported_languages",
        "excluded_paths",
        "no_touch_paths",
        "reviewed_partitions",
        "unreviewed_partitions",
    ):
        _string_list(coverage[key], f"review_coverage.{key}")
    if not isinstance(coverage["truncated_results"], bool):
        raise ContractError("review_coverage.truncated_results must be a boolean")
    if set(coverage["reviewed_partitions"]) & set(coverage["unreviewed_partitions"]):
        raise ContractError("reviewed_partitions and unreviewed_partitions must not overlap")
    if sorted(coverage["excluded_paths"]) != sorted(scope["exclude"]):
        raise ContractError("review_coverage.excluded_paths must match scope.exclude")
    if sorted(coverage["no_touch_paths"]) != sorted(scope["no_touch"]):
        raise ContractError("review_coverage.no_touch_paths must match scope.no_touch")
    if coverage["semantic_review_coverage"] == "complete" and (
        coverage["truncated_results"] or coverage["unreviewed_partitions"]
    ):
        raise ContractError("semantic review cannot be complete with truncation or unreviewed partitions")
    if coverage["graph_extraction_coverage"] == "complete" and coverage["truncated_results"]:
        raise ContractError("graph extraction cannot be complete when results were truncated")


def validate_review_run(data: dict[str, Any]) -> dict[str, Any]:
    required = {
        "schema_version",
        "review_run_id",
        "route_modifier",
        "review_mode",
        "workspace_root",
        "revision",
        "scope",
        "target",
        "actual_diff",
        "provider_selection",
        "code_map_revision",
        "business_map_revision",
        "architecture_revision",
        "review_coverage",
        "finding_ids",
        "verification_status",
        "verification_evidence_ids",
        "uncovered_areas",
        "residual_risks",
    }
    _require_exact_keys(data, required, required, "review run")
    if data["schema_version"] != RUN_SCHEMA_VERSION:
        raise ContractError(f"schema_version must be {RUN_SCHEMA_VERSION}")
    if not isinstance(data["review_run_id"], str) or not RUN_ID_RE.fullmatch(data["review_run_id"]):
        raise ContractError("review_run_id is invalid")
    if data["route_modifier"] != "code-review":
        raise ContractError("route_modifier must be code-review")
    mode = data["review_mode"]
    if mode not in REVIEW_MODES:
        raise ContractError("review_mode is invalid")
    _absolute_path(data["workspace_root"], "workspace_root")

    revision = data["revision"]
    if not isinstance(revision, dict):
        raise ContractError("revision must be an object")
    revision_keys = {"base", "head", "working_tree_state"}
    _require_exact_keys(revision, revision_keys, revision_keys, "revision")
    base = _nullable_string(revision["base"], "revision.base")
    head = _nullable_string(revision["head"], "revision.head")
    if revision["working_tree_state"] not in ("clean", "dirty", "unknown"):
        raise ContractError("revision.working_tree_state is invalid")
    if mode == "DELTA" and (base is None or head is None):
        raise ContractError("DELTA review requires revision.base and revision.head")

    _validate_scope(data["scope"])
    _validate_target(data["target"], mode)
    _validate_diff(data["actual_diff"], mode)
    _validate_provider_selection(data["provider_selection"])
    for key in ("code_map_revision", "business_map_revision", "architecture_revision"):
        _nullable_string(data[key], key)
    _validate_coverage(data["review_coverage"], data["scope"])
    for key in ("finding_ids", "verification_evidence_ids", "uncovered_areas", "residual_risks"):
        _string_list(data[key], key)
    if data["verification_status"] not in VERIFICATION_STATUSES:
        raise ContractError("verification_status is invalid")
    if data["verification_status"] == "pass" and not data["verification_evidence_ids"]:
        raise ContractError("verification_status=pass requires verification_evidence_ids")
    if (
        data["verification_status"] == "pass"
        and data["review_coverage"]["semantic_review_coverage"] != "complete"
        and not data["uncovered_areas"]
    ):
        raise ContractError("pass with incomplete semantic coverage must name uncovered_areas")
    return data


def new_review_run(mode: str, workspace_root: str, review_run_id: str) -> dict[str, Any]:
    if mode not in REVIEW_MODES:
        raise ContractError("review_mode is invalid")
    _absolute_path(workspace_root, "workspace_root")
    if not RUN_ID_RE.fullmatch(review_run_id):
        raise ContractError("review_run_id is invalid")
    return {
        "schema_version": RUN_SCHEMA_VERSION,
        "review_run_id": review_run_id,
        "route_modifier": "code-review",
        "review_mode": mode,
        "workspace_root": workspace_root,
        "revision": {
            "base": "UNRESOLVED" if mode == "DELTA" else None,
            "head": "UNRESOLVED" if mode == "DELTA" else None,
            "working_tree_state": "unknown",
        },
        "scope": {"include": [], "exclude": [], "no_touch": []},
        "target": {
            "paths": [],
            "symbols": [],
            "business_entities": [],
            "problem_statement": "UNRESOLVED",
        }
        if mode == "TARGETED"
        else None,
        "actual_diff": {
            "status": "unavailable" if mode == "DELTA" else "not_applicable",
            "files": [],
            "shown": 0,
            "total": 0,
            "truncated": False,
        },
        "provider_selection": {
            "primary": None,
            "secondary": None,
            "unavailable_capabilities": [],
        },
        "code_map_revision": None,
        "business_map_revision": None,
        "architecture_revision": None,
        "review_coverage": {
            "static_scan_coverage": "not_run",
            "graph_extraction_coverage": "not_run",
            "semantic_review_coverage": "not_run",
            "supported_languages": [],
            "unsupported_languages": [],
            "excluded_paths": [],
            "no_touch_paths": [],
            "truncated_results": False,
            "reviewed_partitions": [],
            "unreviewed_partitions": [],
        },
        "finding_ids": [],
        "verification_status": "unverified",
        "verification_evidence_ids": [],
        "uncovered_areas": [],
        "residual_risks": [],
    }


def _write_json(data: dict[str, Any], output: str | None) -> None:
    rendered = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if output:
        with open(output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
    else:
        sys.stdout.write(rendered)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create or validate a Wuyong code-review run contract")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="validate an existing review-run JSON file")
    validate.add_argument("--input", required=True, help="input JSON path, or - for stdin")
    validate.add_argument("--format", choices=("json", "text"), default="text")
    create = subparsers.add_parser("create", help="create an unverified review-run skeleton")
    create.add_argument("--mode", choices=REVIEW_MODES, required=True)
    create.add_argument("--workspace-root", default=os.getcwd())
    create.add_argument("--review-run-id", required=True)
    create.add_argument("--output")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "validate":
            data = validate_review_run(load_json(args.input))
            result = {
                "status": "pass",
                "schema_version": data["schema_version"],
                "review_run_id": data["review_run_id"],
                "review_mode": data["review_mode"],
            }
            if args.format == "json":
                sys.stdout.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
            else:
                sys.stdout.write(f"PASS {data['review_run_id']} {data['review_mode']}\n")
            return 0
        data = new_review_run(args.mode, args.workspace_root, args.review_run_id)
        validate_review_run(data)
        _write_json(data, args.output)
        return 0
    except (ContractError, OSError) as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
