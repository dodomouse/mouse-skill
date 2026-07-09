#!/usr/bin/env python3
"""Deterministic Test Co-change Gate helper."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"
TEST_ROOT_NAME = "test"

BEHAVIOR_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".vue",
    ".java",
    ".kt",
    ".go",
    ".rs",
    ".cpp",
    ".c",
    ".h",
    ".hpp",
    ".cs",
    ".sql",
}

BEHAVIOR_DIRS = {
    "src",
    "app",
    "backend",
    "frontend",
    "electron",
    "server",
    "client",
    "core",
    "runtime",
}

DOC_EXTENSIONS = {".md", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
DOC_DIRS = {"docs", "codex_context", "codex_artifact", "output"}
LEGACY_TEST_ROOTS = {"tests"}
SENSITIVE_PATH_TERMS = {
    "auth",
    "authentication",
    "security",
    "parser",
    "parsing",
    "migration",
    "migrations",
    "permission",
    "permissions",
    "validation",
    "validator",
}
NEGATIVE_CASE_TERMS = {
    "negative",
    "invalid",
    "unauthorized",
    "forbidden",
    "malformed",
    "regression-negative",
}

AMBIGUOUS_FILENAMES = {
    "package.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "vite.config.ts",
    "vite.config.js",
    "webpack.config.js",
    "webpack.config.ts",
    "docker-compose.yml",
    "docker-compose.yaml",
    "dockerfile",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
    "go.sum",
    "go.mod",
    "cargo.lock",
}

PROJECT_MARKERS = (
    ".git",
    "AGENTS.md",
    "README.md",
    "package.json",
    "pyproject.toml",
    "pom.xml",
    "go.mod",
    "Cargo.toml",
)


class GateError(Exception):
    """A deterministic gate failure with JSON payload."""

    def __init__(self, payload: dict[str, Any], exit_code: int = 1) -> None:
        super().__init__(str(payload))
        self.payload = payload
        self.exit_code = exit_code


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def emit(data: Any, output_format: str) -> None:
    if output_format == "json":
        print(stable_json(data), end="")
    else:
        print(data.get("status", "unknown") if isinstance(data, dict) else str(data))


def normalize_rel_path(value: str) -> str:
    path = value.replace("\\", "/").strip()
    if Path(path).is_absolute():
        raise GateError({"status": "blocked", "field": "path", "path": value, "reason": "absolute_path_not_allowed"}, 2)
    while path.startswith("./"):
        path = path[2:]
    normalized = path.strip("/")
    parts = [part for part in normalized.split("/") if part and part != "."]
    if any(part == ".." for part in parts):
        raise GateError({"status": "blocked", "field": "path", "path": value, "reason": "parent_path_segment_not_allowed"}, 2)
    return "/".join(parts)


def parse_json_list(raw: str, field_name: str) -> list[str]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GateError({"status": "blocked", "field": field_name, "reason": f"invalid_json: {exc}"}, 2) from exc
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise GateError({"status": "blocked", "field": field_name, "reason": "expected_json_string_array"}, 2)
    return [normalize_rel_path(item) for item in value]


def project_paths(implementation_root: str) -> tuple[Path, Path, Path]:
    root = Path(implementation_root).resolve()
    test_root = root / TEST_ROOT_NAME
    manifest_path = test_root / "test-manifest.json"
    return root, test_root, manifest_path


def validate_project_root(root: Path, *, allow_create_root: bool = False) -> None:
    if not root.exists():
        if allow_create_root:
            root.mkdir(parents=True, exist_ok=True)
        else:
            raise GateError(
                {
                    "status": "blocked",
                    "implementation_root": str(root),
                    "reason": "implementation_root_missing",
                },
                2,
            )
    if not root.is_dir():
        raise GateError(
            {
                "status": "blocked",
                "implementation_root": str(root),
                "reason": "implementation_root_not_directory",
            },
            2,
        )
    if not allow_create_root and not any((root / marker).exists() for marker in PROJECT_MARKERS):
        raise GateError(
            {
                "status": "blocked",
                "implementation_root": str(root),
                "reason": "project_marker_missing",
                "expected_markers": list(PROJECT_MARKERS),
            },
            2,
        )


def ensure_manifest(root: Path, project_slug: str | None = None) -> tuple[dict[str, Any], str]:
    test_root = root / TEST_ROOT_NAME
    manifest_path = test_root / "test-manifest.json"
    status = "exists" if test_root.exists() else "created"
    test_root.mkdir(parents=True, exist_ok=True)
    for child in ("cases", "fixtures", "unit", "integration", "regression", "e2e", "reports"):
        (test_root / child).mkdir(exist_ok=True)

    readme_path = test_root / "README.md"
    if not readme_path.exists():
        readme_path.write_text(
            "# Project Test Root\n\n"
            "This directory is managed by the Test Co-change Gate. Keep behavior tests, fixtures, reports, and the test manifest here.\n",
            encoding="utf-8",
        )

    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise GateError(
                {
                    "status": "blocked",
                    "test_manifest": rel_to(root, manifest_path),
                    "reason": f"manifest_invalid_json: {exc}",
                },
                2,
            ) from exc
        if not isinstance(manifest, dict):
            raise GateError({"status": "blocked", "test_manifest": rel_to(root, manifest_path), "reason": "manifest_not_object"}, 2)
        schema_version = manifest.get("schema_version")
        if schema_version not in (None, SCHEMA_VERSION):
            raise GateError(
                {
                    "status": "blocked",
                    "test_manifest": rel_to(root, manifest_path),
                    "reason": "manifest_schema_version_mismatch",
                    "expected_schema_version": SCHEMA_VERSION,
                    "actual_schema_version": schema_version,
                },
                2,
            )
        test_root_value = manifest.get("test_root")
        if test_root_value not in (None, TEST_ROOT_NAME):
            raise GateError(
                {
                    "status": "blocked",
                    "test_manifest": rel_to(root, manifest_path),
                    "reason": "manifest_test_root_mismatch",
                    "expected_test_root": TEST_ROOT_NAME,
                    "actual_test_root": test_root_value,
                },
                2,
            )
        cases_value = manifest.get("cases")
        if cases_value is not None and not isinstance(cases_value, list):
            raise GateError({"status": "blocked", "test_manifest": rel_to(root, manifest_path), "reason": "manifest_cases_not_array"}, 2)
        manifest.setdefault("schema_version", SCHEMA_VERSION)
        manifest.setdefault("project", project_slug or root.name)
        manifest.setdefault("test_root", TEST_ROOT_NAME)
        manifest.setdefault("cases", [])
    else:
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "project": project_slug or root.name,
            "test_root": TEST_ROOT_NAME,
            "cases": [],
        }
    manifest_path.write_text(stable_json(manifest), encoding="utf-8")
    return manifest, status


def rel_to(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def classify_file(path_value: str) -> str:
    path = normalize_rel_path(path_value)
    lower = path.lower()
    parts = [part.lower() for part in lower.split("/") if part]
    name = parts[-1] if parts else lower
    suffix = Path(lower).suffix

    if parts and parts[0] == TEST_ROOT_NAME:
        return "test"
    if parts and (parts[0] in LEGACY_TEST_ROOTS or parts[:2] == ["src", "test"]):
        return "legacy_test"
    if name in AMBIGUOUS_FILENAMES or "migration" in parts or "migrations" in parts:
        return "needs_classification"
    if parts and parts[0] in DOC_DIRS:
        return "not_applicable"
    if suffix in DOC_EXTENSIONS:
        return "not_applicable"
    if suffix in BEHAVIOR_EXTENSIONS:
        return "behavior"
    if any(part in BEHAVIOR_DIRS for part in parts):
        return "behavior"
    return "not_applicable"


def unique_values(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def test_files_outside_test_root(root: Path, test_files: list[str]) -> list[str]:
    test_root = (root / TEST_ROOT_NAME).resolve()
    outside: list[str] = []
    for path in test_files:
        if not path:
            continue
        candidate = (root / path).resolve()
        try:
            candidate.relative_to(test_root)
        except ValueError:
            outside.append(path)
    return outside


def test_files_not_found(root: Path, test_files: list[str]) -> list[str]:
    test_root = (root / TEST_ROOT_NAME).resolve()
    missing: list[str] = []
    for path in test_files:
        if not path:
            continue
        candidate = (root / path).resolve()
        try:
            candidate.relative_to(test_root)
        except ValueError:
            continue
        if not candidate.is_file():
            missing.append(path)
    return missing


def infer_source_test_mappings(behavior_files: list[str], test_files: list[str]) -> list[dict[str, Any]]:
    mappings: list[dict[str, Any]] = []
    for source in behavior_files:
        source_stem = Path(source).stem.lower()
        matched = [
            test
            for test in test_files
            if source_stem and source_stem in Path(test).stem.lower()
        ]
        mappings.append(
            {
                "source_file": source,
                "test_files": matched,
                "mapping_source": "heuristic-stem-match",
            }
        )
    return mappings


def parse_test_mapping(raw: str | None, behavior_files: list[str]) -> list[dict[str, Any]] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GateError({"status": "blocked", "field": "test_mapping_json", "reason": f"invalid_json: {exc}"}, 2) from exc
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise GateError({"status": "blocked", "field": "test_mapping_json", "reason": "expected_json_object_array"}, 2)
    behavior_set = set(behavior_files)
    mappings: list[dict[str, Any]] = []
    for item in value:
        source_file = normalize_rel_path(str(item.get("source_file") or ""))
        raw_tests = item.get("test_files") or []
        if not isinstance(raw_tests, list) or not all(isinstance(path, str) for path in raw_tests):
            raise GateError({"status": "blocked", "field": "test_mapping_json", "reason": "test_files_must_be_string_array"}, 2)
        raw_acceptance = item.get("acceptance") or []
        if isinstance(raw_acceptance, str):
            acceptance = [raw_acceptance]
        elif isinstance(raw_acceptance, list) and all(isinstance(value, str) for value in raw_acceptance):
            acceptance = raw_acceptance
        else:
            raise GateError({"status": "blocked", "field": "test_mapping_json", "reason": "acceptance_must_be_string_array"}, 2)
        mappings.append(
            {
                "source_file": source_file,
                "test_files": [normalize_rel_path(path) for path in raw_tests],
                "acceptance": acceptance,
                "case_type": str(item.get("case_type") or ""),
                "verification_command": str(item.get("verification_command") or ""),
                "evidence": str(item.get("evidence") or ""),
                "mapping_source": "explicit",
            }
        )
    mapped_sources = {item["source_file"] for item in mappings}
    unknown_sources = sorted(mapped_sources - behavior_set)
    if unknown_sources:
        raise GateError(
            {
                "status": "blocked",
                "field": "test_mapping_json",
                "reason": "mapping_source_outside_behavior_files",
                "unknown_sources": unknown_sources,
            },
            2,
        )
    return mappings


def evidence_is_artifact_link(root: Path, evidence: str) -> bool:
    value = evidence.strip().replace("\\", "/")
    if not value:
        return False
    if value == "codex_artifact" or value.startswith("codex_artifact/"):
        return True
    path = Path(value)
    if path.is_absolute():
        try:
            path.resolve().relative_to((root / "codex_artifact").resolve())
            return True
        except ValueError:
            return False
    return value.startswith("./codex_artifact/")


def evidence_path(root: Path, evidence: str) -> Path | None:
    value = evidence.strip().replace("\\", "/")
    if not value:
        return None
    path = Path(value)
    if path.is_absolute():
        try:
            path.resolve().relative_to((root / "codex_artifact").resolve())
        except ValueError:
            return None
        return path.resolve()
    if value.startswith("./"):
        value = value[2:]
    if value == "codex_artifact" or value.startswith("codex_artifact/"):
        return (root / value).resolve()
    return None


def path_requires_negative_case(path: str) -> bool:
    parts = [part for part in re.split(r"[/_.\\-]+", path.lower()) if part]
    return any(part in SENSITIVE_PATH_TERMS for part in parts)


def mapping_has_negative_case(mapping: dict[str, Any]) -> bool:
    values: list[str] = [
        str(mapping.get("case_type") or ""),
        str(mapping.get("verification_command") or ""),
    ]
    for test_file in mapping.get("test_files", []) or []:
        values.append(str(test_file))
    acceptance = mapping.get("acceptance") or []
    if isinstance(acceptance, str):
        values.append(acceptance)
    elif isinstance(acceptance, list):
        values.extend(str(item) for item in acceptance)
    material = " ".join(values).lower()
    return any(term in material for term in NEGATIVE_CASE_TERMS)


def analyze_delta(
    changed_files: list[str],
    test_files: list[str],
    *,
    root: Path,
    test_mapping: list[dict[str, Any]] | None = None,
    require_tests: bool = True,
    require_test_file_exists: bool = False,
    require_regression_case: bool = False,
) -> dict[str, Any]:
    changed = [normalize_rel_path(path) for path in changed_files]
    classifications = {path: classify_file(path) for path in changed}
    behavior_files = [path for path, kind in classifications.items() if kind == "behavior"]
    needs_classification = [path for path, kind in classifications.items() if kind == "needs_classification"]
    changed_test_files = [path for path, kind in classifications.items() if kind == "test"]
    legacy_test_files = [path for path, kind in classifications.items() if kind == "legacy_test"]
    tests = unique_values([*[normalize_rel_path(path) for path in test_files], *changed_test_files])
    outside_tests = test_files_outside_test_root(root, tests)
    missing_test_files = test_files_not_found(root, tests) if require_test_file_exists else []
    heuristic_mapping_used = test_mapping is None and bool(behavior_files)
    source_test_mappings = test_mapping if test_mapping is not None else infer_source_test_mappings(behavior_files, tests)
    mapped_test_files = sorted({test for mapping in source_test_mappings for test in mapping.get("test_files", [])})
    outside_mapped_tests = test_files_outside_test_root(root, mapped_test_files)
    mapped_tests_not_actual = sorted(set(mapped_test_files) - set(tests))
    mapped_sources = {mapping["source_file"] for mapping in source_test_mappings}
    unmapped_behavior_sources = sorted(set(behavior_files) - mapped_sources)
    missing_source_mappings = unique_values(
        [
            *unmapped_behavior_sources,
            *[
                mapping["source_file"]
                for mapping in source_test_mappings
                if mapping["source_file"] in behavior_files and not mapping.get("test_files")
            ],
        ]
    )
    has_regression_case = any(
        mapping.get("source_file") in behavior_files
        and str(mapping.get("case_type") or "").lower() in {"regression", "regression-negative"}
        for mapping in source_test_mappings
    )
    missing_negative_case_files = [
        source
        for source in [*behavior_files, *needs_classification]
        if path_requires_negative_case(source)
        and not any(mapping.get("source_file") == source and mapping_has_negative_case(mapping) for mapping in source_test_mappings)
    ]

    gaps: list[str] = []
    if outside_tests:
        gaps.append("test_outside_project_test_root")
    if outside_mapped_tests:
        gaps.append("mapped_test_outside_project_test_root")
    if mapped_tests_not_actual:
        gaps.append("mapped_test_not_in_actual_test_updates")
    if missing_test_files:
        gaps.append("test_file_not_found")
    if require_tests and behavior_files and not tests:
        gaps.append("missing_test_cochange")
    if require_tests and missing_source_mappings:
        gaps.append("missing_source_test_mapping")
    if require_regression_case and behavior_files and not has_regression_case:
        gaps.append("missing_regression_case")
    if heuristic_mapping_used and behavior_files and tests and not missing_source_mappings:
        gaps.append("heuristic_mapping_requires_confirmation")
    if missing_negative_case_files:
        gaps.append("missing_negative_case")
    if needs_classification:
        gaps.append("needs_classification")

    blocking_gaps = {
        "test_outside_project_test_root",
        "mapped_test_outside_project_test_root",
        "mapped_test_not_in_actual_test_updates",
        "test_file_not_found",
        "missing_test_cochange",
        "missing_source_test_mapping",
        "missing_regression_case",
    }
    if any(gap in blocking_gaps for gap in gaps):
        status = "fail"
    elif needs_classification and behavior_files:
        status = "conditional-pending"
    elif needs_classification:
        status = "partial" if not tests else "conditional-pending"
    elif heuristic_mapping_used and behavior_files:
        status = "conditional-pending"
    elif missing_negative_case_files and behavior_files:
        status = "conditional-pending"
    elif behavior_files:
        status = "cochange_present"
    else:
        status = "not-applicable"

    return {
        "status": status,
        "behavior_change_detected": bool(behavior_files),
        "changed_code_files": behavior_files,
        "needs_classification": needs_classification,
        "changed_test_files": changed_test_files,
        "legacy_test_updates": legacy_test_files,
        "actual_test_updates": tests,
        "source_test_mappings": source_test_mappings,
        "mapped_test_files": mapped_test_files,
        "mapped_tests_not_in_actual_test_updates": mapped_tests_not_actual,
        "missing_test_files": missing_test_files,
        "mapping_confirmation_required": "heuristic_mapping_requires_confirmation" in gaps,
        "missing_source_mappings": missing_source_mappings,
        "regression_case_required": require_regression_case,
        "has_regression_case": has_regression_case,
        "missing_negative_case_files": missing_negative_case_files,
        "verification_status": "needs_verification" if status == "cochange_present" else "not_applicable",
        "test_root": TEST_ROOT_NAME,
        "gaps": gaps,
        "classifications": classifications,
    }


def command_init(args: argparse.Namespace) -> int:
    root, test_root, manifest_path = project_paths(args.implementation_root)
    validate_project_root(root, allow_create_root=args.allow_create_root)
    _, root_status = ensure_manifest(root, args.project_slug)
    payload = {
        "status": "pass",
        "implementation_root": str(root),
        "test_root": rel_to(root, test_root),
        "test_root_status": root_status,
        "test_manifest": rel_to(root, manifest_path),
    }
    emit(payload, args.format)
    return 0


def command_check(args: argparse.Namespace) -> int:
    root, test_root, manifest_path = project_paths(args.implementation_root)
    validate_project_root(root)
    ensure_manifest(root)
    changed_files = parse_json_list(args.changed_files_json, "changed_files_json")
    test_files = parse_json_list(args.test_files_json, "test_files_json")
    classifications = {normalize_rel_path(path): classify_file(path) for path in changed_files}
    mapping_source_files = [
        path
        for path, kind in classifications.items()
        if kind in {"behavior", "needs_classification"}
    ]
    test_mapping = parse_test_mapping(args.test_mapping_json, mapping_source_files)
    analysis = analyze_delta(
        changed_files,
        test_files,
        root=root,
        test_mapping=test_mapping,
        require_test_file_exists=args.require_test_file_exists or args.strict,
        require_regression_case=args.require_regression_case or args.slice_type == "bugfix",
    )
    payload = {
        "implementation_root": str(root),
        "test_root": rel_to(root, test_root),
        "test_manifest": rel_to(root, manifest_path),
        **analysis,
    }
    emit(payload, args.format)
    if analysis["status"] in {"cochange_present", "not-applicable"}:
        return 0
    if analysis["status"] == "conditional-pending":
        return 2 if args.strict else 0
    if analysis["status"] in {"partial", "unverified"}:
        return 2
    return 1


def load_slice_contract(path_value: str | None) -> dict[str, Any] | None:
    if not path_value:
        return None
    path = Path(path_value)
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        raise GateError({"status": "blocked", "slice_contract": str(path), "reason": f"cannot_read_slice_contract: {exc}"}, 2) from exc
    if not isinstance(value, dict):
        raise GateError({"status": "blocked", "slice_contract": str(path), "reason": "slice_contract_not_object"}, 2)
    return value


def command_plan(args: argparse.Namespace) -> int:
    root, test_root, manifest_path = project_paths(args.implementation_root)
    validate_project_root(root)
    ensure_manifest(root)
    changed_files = parse_json_list(args.changed_files_json, "changed_files_json")
    slice_contract = load_slice_contract(args.slice_contract)
    analysis = analyze_delta(changed_files, [], root=root, require_tests=False)
    expected_tests = [f"{TEST_ROOT_NAME}/regression/{Path(path).stem}_test{Path(path).suffix}" for path in analysis["changed_code_files"]]
    plan_status = "planned_with_gaps" if analysis["gaps"] else "planned"
    contract = {
        "schema_version": SCHEMA_VERSION,
        "status": plan_status,
        "generated_at": now_iso(),
        "implementation_root": str(root),
        "test_root": rel_to(root, test_root),
        "test_manifest": rel_to(root, manifest_path),
        "changed_files": changed_files,
        "behavior_change_detected": analysis["behavior_change_detected"],
        "changed_code_files": analysis["changed_code_files"],
        "needs_classification": analysis["needs_classification"],
        "expected_test_updates": expected_tests,
        "slice_id": (slice_contract or {}).get("slice_id"),
        "verification_command": (slice_contract or {}).get("verification_command"),
        "gaps": analysis["gaps"],
    }
    output_path = test_root / "test-change-contract.json"
    output_path.write_text(stable_json(contract), encoding="utf-8")
    emit({"status": plan_status, "contract_path": rel_to(root, output_path), **contract}, args.format)
    return 0


def command_record(args: argparse.Namespace) -> int:
    root, _, manifest_path = project_paths(args.implementation_root)
    validate_project_root(root)
    manifest, _ = ensure_manifest(root)
    source_files = [normalize_rel_path(path) for path in args.source_files]
    test_files = [normalize_rel_path(path) for path in args.test_files]
    outside_tests = test_files_outside_test_root(root, test_files)
    if outside_tests:
        payload = {
            "status": "fail",
            "case_id": args.case_id,
            "gaps": ["test_outside_project_test_root"],
            "actual_test_updates": test_files,
        }
        emit(payload, args.format)
        return 1
    waived_scope = [normalize_rel_path(path) for path in args.waived_scope]
    if args.result == "waived_by_user":
        gaps: list[str] = []
        if not waived_scope:
            gaps.append("missing_waived_scope")
        if not args.waiver_reason.strip():
            gaps.append("missing_waiver_reason")
        if not args.user_waiver_confirmed:
            gaps.append("missing_user_waiver_confirmation")
        if gaps:
            payload = {
                "status": "blocked",
                "case_id": args.case_id,
                "gaps": gaps,
                "required_fields": ["waived_scope", "waiver_reason", "user_waiver_confirmed"],
            }
            emit(payload, args.format)
            return 2
    if args.result == "pass":
        gaps: list[str] = []
        if not args.command.strip():
            gaps.append("missing_verification_command")
        if not evidence_is_artifact_link(root, args.evidence):
            gaps.append("missing_or_invalid_artifact_evidence")
        if args.require_test_file_exists:
            missing_test_files = test_files_not_found(root, test_files)
            if missing_test_files:
                gaps.append("test_file_not_found")
        if args.require_evidence_file_exists:
            local_evidence_path = evidence_path(root, args.evidence)
            if local_evidence_path is None or not local_evidence_path.is_file():
                gaps.append("evidence_file_not_found")
        if gaps:
            payload = {
                "status": "unverified",
                "case_id": args.case_id,
                "gaps": gaps,
                "command": args.command,
                "evidence": args.evidence,
                "missing_test_files": test_files_not_found(root, test_files) if args.require_test_file_exists else [],
                "required_evidence_root": "codex_artifact",
            }
            emit(payload, args.format)
            return 1

    case = {
        "case_id": args.case_id,
        "type": args.case_type,
        "source_change": source_files,
        "test_files": test_files,
        "acceptance": args.acceptance or [],
        "command": args.command,
        "last_result": args.result,
        "evidence": args.evidence,
        "updated_at": now_iso(),
    }
    if args.result == "waived_by_user":
        case.update(
            {
                "waived_scope": waived_scope,
                "waiver_reason": args.waiver_reason,
                "user_waiver_confirmed": True,
                "fully_verified": False,
            }
        )
    cases = manifest.setdefault("cases", [])
    if not isinstance(cases, list):
        raise GateError({"status": "blocked", "test_manifest": rel_to(root, manifest_path), "reason": "manifest_cases_not_array"}, 2)
    replacement_index = next((index for index, item in enumerate(cases) if isinstance(item, dict) and item.get("case_id") == args.case_id), None)
    if replacement_index is None:
        cases.append(case)
    else:
        cases[replacement_index] = case
    manifest_path.write_text(stable_json(manifest), encoding="utf-8")
    emit(
        {
            "status": "recorded",
            "case_result": args.result,
            "case": case,
            "test_manifest": rel_to(root, manifest_path),
        },
        args.format,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Test Co-change Gate helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init")
    init.add_argument("--implementation-root", required=True)
    init.add_argument("--project-slug", required=True)
    init.add_argument("--allow-create-root", action="store_true")
    init.add_argument("--format", choices=("json", "text"), default="text")
    init.set_defaults(func=command_init)

    plan = subparsers.add_parser("plan")
    plan.add_argument("--implementation-root", required=True)
    plan.add_argument("--changed-files-json", required=True)
    plan.add_argument("--slice-contract")
    plan.add_argument("--format", choices=("json", "text"), default="text")
    plan.set_defaults(func=command_plan)

    check = subparsers.add_parser("check")
    check.add_argument("--implementation-root", required=True)
    check.add_argument("--changed-files-json", required=True)
    check.add_argument("--test-files-json", default="[]")
    check.add_argument("--test-mapping-json")
    check.add_argument("--require-test-file-exists", action="store_true")
    check.add_argument("--require-regression-case", action="store_true")
    check.add_argument("--slice-type", choices=("bugfix", "small-task", "vertical-slice", "test-complement", "publish", "other"), default="other")
    check.add_argument("--strict", action="store_true")
    check.add_argument("--format", choices=("json", "text"), default="text")
    check.set_defaults(func=command_check)

    record = subparsers.add_parser("record")
    record.add_argument("--implementation-root", required=True)
    record.add_argument("--case-id", required=True)
    record.add_argument("--case-type", default="regression")
    record.add_argument("--source-files", nargs="+", required=True)
    record.add_argument("--test-files", nargs="+", required=True)
    record.add_argument("--acceptance", nargs="*", default=[])
    record.add_argument("--command", required=True)
    record.add_argument("--result", choices=("pass", "fail", "partial", "blocked", "unverified", "waived_by_user"), required=True)
    record.add_argument("--evidence", default="")
    record.add_argument("--require-evidence-file-exists", action="store_true")
    record.add_argument("--require-test-file-exists", action="store_true")
    record.add_argument("--waived-scope", nargs="*", default=[])
    record.add_argument("--waiver-reason", default="")
    record.add_argument("--user-waiver-confirmed", action="store_true")
    record.add_argument("--format", choices=("json", "text"), default="text")
    record.set_defaults(func=command_record)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except GateError as exc:
        output_format = getattr(args, "format", "json")
        emit(exc.payload, output_format)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
