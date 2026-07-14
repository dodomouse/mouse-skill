#!/usr/bin/env python3
"""Deterministic Test Co-change Gate helper."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any


LEGACY_SCHEMA_VERSION = "1.0"
SCHEMA_VERSION = "1.1"
TEST_ROOT_NAME = "test"
CANONICAL_TEST_LOCATION = {
    "path": TEST_ROOT_NAME,
    "kind": "directory",
    "status": "canonical",
    "source": "fixed-policy",
}
CONFIRMATION_SOURCES = {
    "user",
    "project-config",
    "build-config",
    "ci-config",
    "existing-manifest",
}
LOCATION_KINDS = {"directory", "colocated-pattern", "inline-pattern"}
BEHAVIOR_WRITE_SLICE_TYPES = {
    "bugfix",
    "small-task",
    "vertical-slice",
    "test-complement",
    "publish-package",
}
EXCLUDED_TEST_LOCATION_PARTS = {
    ".git",
    "node_modules",
    "vendor",
    "vendored",
    "dist",
    "build",
    "generated",
    "codex_artifact",
    "codex_context",
}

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
    if not normalized:
        raise GateError({"status": "blocked", "field": "path", "path": value, "reason": "empty_path_not_allowed"}, 2)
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


def is_link_like(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(callable(is_junction) and is_junction())


def canonical_test_location() -> dict[str, str]:
    return dict(CANONICAL_TEST_LOCATION)


def resolve_under_root(root: Path, candidate: str) -> tuple[Path, str]:
    """Resolve a relative candidate through existing links without leaving root."""
    if candidate.strip().replace("\\", "/") == ".":
        root_real = root.resolve(strict=False)
        return root_real, "inside"
    normalized = normalize_rel_path(candidate)
    root_real = root.resolve(strict=False)
    candidate_real = (root_real / normalized).resolve(strict=False)
    try:
        candidate_real.relative_to(root_real)
    except ValueError:
        return candidate_real, "outside"
    return candidate_real, "inside"


def pattern_boundary_path(pattern: str) -> str:
    parts = normalize_rel_path(pattern).split("/")
    prefix: list[str] = []
    for part in parts:
        if any(token in part for token in ("*", "?", "[")):
            break
        prefix.append(part)
    if len(prefix) == len(parts):
        prefix = prefix[:-1]
    return "/".join(prefix) or "."


def parse_execution_test_locations(root: Path, raw: str | None, field_name: str = "execution_test_locations_json") -> list[dict[str, Any]]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GateError({"status": "blocked", "field": field_name, "reason": f"invalid_json: {exc}"}, 2) from exc
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise GateError({"status": "blocked", "field": field_name, "reason": "expected_json_object_array"}, 2)
    result: list[dict[str, Any]] = []
    for item in value:
        raw_path = item.get("path")
        if not isinstance(raw_path, str):
            raise GateError({"status": "blocked", "field": field_name, "reason": "location_path_must_be_string"}, 2)
        path = normalize_rel_path(raw_path)
        kind = str(item.get("kind") or "")
        status = str(item.get("status") or "")
        source = str(item.get("source") or "")
        evidence = str(item.get("confirmation_evidence") or "")
        if kind not in LOCATION_KINDS:
            raise GateError({"status": "blocked", "field": field_name, "path": path, "reason": "unsupported_test_location_kind"}, 2)
        if kind == "directory" and any(token in path for token in ("*", "?", "[")):
            raise GateError({"status": "blocked", "field": field_name, "path": path, "reason": "directory_location_cannot_be_pattern"}, 2)
        if status == "canonical":
            if path != TEST_ROOT_NAME or kind != "directory" or source != "fixed-policy":
                raise GateError({"status": "blocked", "field": field_name, "path": path, "reason": "invalid_canonical_test_location"}, 2)
        elif status == "confirmed":
            if source not in CONFIRMATION_SOURCES or not evidence.strip():
                raise GateError(
                    {
                        "status": "blocked",
                        "field": field_name,
                        "path": path,
                        "reason": "confirmed_location_requires_source_and_evidence",
                    },
                    2,
                )
        else:
            raise GateError({"status": "blocked", "field": field_name, "path": path, "reason": "location_status_not_accepted"}, 2)
        boundary_candidate = path if kind == "directory" else pattern_boundary_path(path)
        _, boundary = resolve_under_root(root, boundary_candidate)
        if boundary != "inside":
            raise GateError(
                {
                    "status": "blocked",
                    "field": field_name,
                    "path": path,
                    "reason": "confirmed_test_location_outside_root",
                    "boundary_status": "outside",
                },
                2,
            )
        normalized_entry: dict[str, Any] = {"path": path, "kind": kind, "status": status, "source": source}
        if evidence:
            normalized_entry["confirmation_evidence"] = evidence
        result.append(normalized_entry)
    return result


def _validate_existing_path_boundary(root: Path, path: Path, reason: str) -> None:
    if not path.exists() and not is_link_like(path):
        return
    try:
        relative = path.relative_to(root)
    except ValueError:
        raise GateError({"status": "blocked", "path": str(path), "reason": reason, "boundary_status": "outside"}, 2)
    _, boundary = resolve_under_root(root, relative.as_posix())
    if boundary != "inside":
        raise GateError(
            {"status": "blocked", "path": relative.as_posix(), "reason": reason, "boundary_status": "outside"},
            2,
        )


def _validate_existing_path_type(
    root: Path,
    path: Path,
    *,
    expected_kind: str,
    reason: str,
) -> None:
    """Reject deterministic path-type collisions before any initialization write."""
    _validate_existing_path_boundary(root, path, f"{reason}_outside_implementation_root")
    if not path.exists() and not is_link_like(path):
        return
    if expected_kind == "directory":
        matches = path.is_dir()
    elif expected_kind == "file":
        matches = path.is_file()
    else:  # pragma: no cover - internal invariant.
        raise ValueError(f"unsupported expected path kind: {expected_kind}")
    if not matches:
        raise GateError(
            {
                "status": "blocked",
                "path": rel_to(root, path),
                "reason": reason,
                "boundary_status": "inside",
            },
            2,
        )


def _validate_detected_locations(root: Path, value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise GateError({"status": "blocked", "field": "detected_test_locations", "reason": "expected_json_object_array"}, 2)
    result: list[dict[str, Any]] = []
    for item in value:
        path = normalize_rel_path(str(item.get("path") or ""))
        _, boundary = resolve_under_root(root, path)
        if boundary != "inside" or item.get("status") != "detected":
            raise GateError({"status": "blocked", "field": "detected_test_locations", "path": path, "reason": "invalid_detected_location"}, 2)
        result.append(
            {
                "path": path,
                "kind": str(item.get("kind") or "directory"),
                "status": "detected",
                "source": str(item.get("source") or "filesystem-scan"),
            }
        )
    return result


def _manifest_schema(manifest: dict[str, Any] | None) -> str:
    if manifest is None:
        return SCHEMA_VERSION
    return str(manifest.get("schema_version") or LEGACY_SCHEMA_VERSION)


def _validate_manifest(root: Path, manifest: Any, manifest_path: Path) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        raise GateError({"status": "blocked", "test_manifest": rel_to(root, manifest_path), "reason": "manifest_not_object"}, 2)
    schema_version = _manifest_schema(manifest)
    if schema_version not in {LEGACY_SCHEMA_VERSION, SCHEMA_VERSION}:
        raise GateError(
            {
                "status": "blocked",
                "test_manifest": rel_to(root, manifest_path),
                "reason": "manifest_schema_version_mismatch",
                "expected_schema_version": [LEGACY_SCHEMA_VERSION, SCHEMA_VERSION],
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
    if manifest.get("canonical_test_root") not in (None, TEST_ROOT_NAME):
        raise GateError({"status": "blocked", "test_manifest": rel_to(root, manifest_path), "reason": "manifest_canonical_test_root_mismatch"}, 2)
    if manifest.get("cases") is not None and not isinstance(manifest.get("cases"), list):
        raise GateError({"status": "blocked", "test_manifest": rel_to(root, manifest_path), "reason": "manifest_cases_not_array"}, 2)
    normalized = dict(manifest)
    normalized.setdefault("schema_version", LEGACY_SCHEMA_VERSION)
    normalized.setdefault("project", root.name)
    normalized.setdefault("test_root", TEST_ROOT_NAME)
    normalized.setdefault("cases", [])
    if schema_version == SCHEMA_VERSION:
        raw_execution = normalized.get("execution_test_locations")
        entries = parse_execution_test_locations(root, json.dumps(raw_execution if raw_execution is not None else []), "manifest.execution_test_locations")
        if not any(entry == CANONICAL_TEST_LOCATION for entry in entries):
            raise GateError({"status": "blocked", "test_manifest": rel_to(root, manifest_path), "reason": "manifest_missing_canonical_test_location"}, 2)
        for field_name, required_kind in (
            ("colocated_test_patterns", "colocated-pattern"),
            ("inline_test_patterns", "inline-pattern"),
        ):
            raw_patterns = normalized.get(field_name)
            patterns = parse_execution_test_locations(root, json.dumps(raw_patterns if raw_patterns is not None else []), f"manifest.{field_name}")
            if any(entry.get("kind") != required_kind for entry in patterns):
                raise GateError({"status": "blocked", "test_manifest": rel_to(root, manifest_path), "reason": f"manifest_{field_name}_kind_mismatch"}, 2)
        _validate_detected_locations(root, normalized.get("detected_test_locations"))
    return normalized


def load_manifest(implementation_root: Path) -> tuple[dict[str, Any] | None, Path]:
    """Read and validate an existing manifest without creating any content."""
    test_root = implementation_root / TEST_ROOT_NAME
    manifest_path = test_root / "test-manifest.json"
    contract_path = test_root / "test-change-contract.json"
    _validate_existing_path_type(
        implementation_root,
        test_root,
        expected_kind="directory",
        reason="test_root_not_directory",
    )
    _validate_existing_path_type(
        implementation_root,
        manifest_path,
        expected_kind="file",
        reason="test_manifest_not_file",
    )
    _validate_existing_path_type(
        implementation_root,
        contract_path,
        expected_kind="file",
        reason="test_change_contract_not_file",
    )
    if not manifest_path.is_file():
        return None, manifest_path
    try:
        manifest_value = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GateError(
            {"status": "blocked", "test_manifest": rel_to(implementation_root, manifest_path), "reason": f"manifest_invalid_json: {exc}"},
            2,
        ) from exc
    manifest = _validate_manifest(implementation_root, manifest_value, manifest_path)
    return manifest, manifest_path


def initialize_test_root(
    implementation_root: Path,
    *,
    policy_decision: str,
    behavior_write_slice: bool,
    project_slug: str | None = None,
) -> tuple[dict[str, Any], Path, Path]:
    """Create canonical test governance files only after an explicit allow."""
    if policy_decision != "allow" or not behavior_write_slice:
        raise GateError(
            {
                "status": "blocked",
                "reason": "test_root_initialization_not_authorized",
                "policy_decision": policy_decision or "missing",
                "behavior_write_slice": behavior_write_slice,
            },
            2,
        )
    existing, manifest_path = load_manifest(implementation_root)
    test_root = implementation_root / TEST_ROOT_NAME
    contract_path = test_root / "test-change-contract.json"
    child_paths = [
        test_root / child
        for child in ("cases", "fixtures", "unit", "integration", "regression", "e2e", "reports")
    ]
    readme_path = test_root / "README.md"
    for child_path in child_paths:
        _validate_existing_path_type(
            implementation_root,
            child_path,
            expected_kind="directory",
            reason="test_root_child_not_directory",
        )
    _validate_existing_path_type(
        implementation_root,
        readme_path,
        expected_kind="file",
        reason="test_readme_not_file",
    )

    test_root.mkdir(parents=True, exist_ok=True)
    for child_path in child_paths:
        child_path.mkdir(exist_ok=True)
    if not readme_path.exists():
        readme_path.write_text(
            "# Project Test Root\n\n"
            "This directory is managed by the Test Co-change Gate. Keep behavior tests, fixtures, reports, and the test manifest here.\n",
            encoding="utf-8",
        )
    manifest = existing
    if manifest is None:
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "project": project_slug or implementation_root.name,
            "test_root": TEST_ROOT_NAME,
            "canonical_test_root": TEST_ROOT_NAME,
            "canonical_test_root_role": "governance-and-default-test-root",
            "execution_test_locations": [canonical_test_location()],
            "colocated_test_patterns": [],
            "inline_test_patterns": [],
            "detected_test_locations": [],
            "cases": [],
        }
        manifest_path.write_text(stable_json(manifest), encoding="utf-8")
    if not contract_path.exists():
        contract_path.write_text(
            stable_json(
                {
                    "schema_version": SCHEMA_VERSION,
                    "status": "planned",
                    "implementation_root": str(implementation_root),
                    "canonical_test_root": TEST_ROOT_NAME,
                    "test_root": TEST_ROOT_NAME,
                    "test_manifest": "test/test-manifest.json",
                    "execution_test_locations": [canonical_test_location()],
                    "detected_test_locations": [],
                    "colocated_test_patterns": [],
                    "inline_test_patterns": [],
                    "changed_files": [],
                    "behavior_change_detected": False,
                    "changed_code_files": [],
                    "needs_classification": [],
                    "expected_test_updates": [],
                    "verification_command": "",
                    "gaps": [],
                }
            ),
            encoding="utf-8",
        )
    return manifest, manifest_path, contract_path


def _merge_location_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for entry in entries:
        existing_index = next((index for index, item in enumerate(result) if item.get("path") == entry.get("path")), None)
        if existing_index is None:
            result.append(dict(entry))
        elif result[existing_index].get("status") != "canonical":
            result[existing_index] = dict(entry)
    return result


def scan_detected_test_locations(root: Path, confirmed_directories: set[str]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for path in ("tests", "src/test"):
        if path in confirmed_directories:
            continue
        candidate, boundary = resolve_under_root(root, path)
        if boundary == "inside" and candidate.is_dir():
            result.append({"path": path, "kind": "directory", "status": "detected", "source": "filesystem-scan"})
    return result


def location_state(root: Path, manifest: dict[str, Any] | None, cli_entries: list[dict[str, Any]]) -> dict[str, Any]:
    execution: list[dict[str, Any]] = [canonical_test_location()]
    colocated: list[dict[str, Any]] = []
    inline: list[dict[str, Any]] = []
    stored_detected: list[dict[str, Any]] = []
    schema_version = _manifest_schema(manifest)
    if manifest is not None and schema_version == SCHEMA_VERSION:
        execution.extend(parse_execution_test_locations(root, json.dumps(manifest.get("execution_test_locations") or []), "manifest.execution_test_locations"))
        colocated.extend(parse_execution_test_locations(root, json.dumps(manifest.get("colocated_test_patterns") or []), "manifest.colocated_test_patterns"))
        inline.extend(parse_execution_test_locations(root, json.dumps(manifest.get("inline_test_patterns") or []), "manifest.inline_test_patterns"))
        stored_detected.extend(_validate_detected_locations(root, manifest.get("detected_test_locations")))
    for entry in cli_entries:
        if entry["kind"] == "colocated-pattern":
            colocated.append(entry)
        elif entry["kind"] == "inline-pattern":
            inline.append(entry)
        else:
            execution.append(entry)
        if entry["status"] == "confirmed":
            schema_version = SCHEMA_VERSION
    execution = _merge_location_entries(execution)
    colocated = _merge_location_entries(colocated)
    inline = _merge_location_entries(inline)
    confirmed_directories = {entry["path"] for entry in execution if entry.get("status") == "confirmed"}
    detected = _merge_location_entries([*stored_detected, *scan_detected_test_locations(root, confirmed_directories)])
    return {
        "execution_test_locations": execution,
        "detected_test_locations": detected,
        "colocated_test_patterns": colocated,
        "inline_test_patterns": inline,
        "manifest_schema_version": schema_version,
    }


def adapter_contract(
    root: Path,
    manifest: dict[str, Any] | None,
    cli_entries: list[dict[str, Any]],
    *,
    decision: str,
    boundary_status: str,
    fully_verified: bool,
    root_status_override: str | None = None,
) -> dict[str, Any]:
    state = location_state(root, manifest, cli_entries)
    return {
        "canonical_test_root": TEST_ROOT_NAME,
        "test_root_status": root_status_override or ("existing" if (root / TEST_ROOT_NAME).exists() else "missing"),
        "test_location_decision": decision,
        **state,
        "boundary_status": boundary_status,
        "fully_verified": fully_verified,
    }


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


def _is_under_location(path: str, location: str) -> bool:
    return path == location or path.startswith(f"{location}/")


def test_location_decision(
    *,
    implementation_root: Path,
    test_file: str,
    execution_test_locations: list[dict[str, Any]],
    colocated_test_patterns: list[dict[str, Any]],
    inline_test_patterns: list[dict[str, Any]],
) -> dict[str, Any]:
    """Classify one candidate as canonical, confirmed, detected-only or blocked."""
    normalized = normalize_rel_path(test_file)
    resolved, boundary = resolve_under_root(implementation_root, normalized)
    if boundary != "inside":
        return {
            "test_file": normalized,
            "decision": "blocked",
            "boundary_status": "outside",
            "resolved_path": str(resolved),
            "reason": "test_file_resolves_outside_implementation_root",
        }
    parts = {part.lower() for part in normalized.split("/")}
    if parts & EXCLUDED_TEST_LOCATION_PARTS:
        return {
            "test_file": normalized,
            "decision": "detected-only",
            "boundary_status": "inside",
            "resolved_path": str(resolved),
            "reason": "excluded_generated_vendor_or_artifact_path",
        }
    if _is_under_location(normalized, TEST_ROOT_NAME):
        return {
            "test_file": normalized,
            "decision": "canonical",
            "boundary_status": "inside",
            "resolved_path": str(resolved),
            "matched_location": TEST_ROOT_NAME,
        }
    for entry in execution_test_locations:
        if entry.get("status") == "confirmed" and entry.get("kind") == "directory":
            location = str(entry.get("path") or "")
            if location and _is_under_location(normalized, location):
                return {
                    "test_file": normalized,
                    "decision": "confirmed",
                    "boundary_status": "inside",
                    "resolved_path": str(resolved),
                    "matched_location": location,
                }
    for field_name, patterns in (
        ("colocated_test_patterns", colocated_test_patterns),
        ("inline_test_patterns", inline_test_patterns),
    ):
        for entry in patterns:
            pattern = str(entry.get("path") or "")
            if entry.get("status") == "confirmed" and pattern and fnmatchcase(normalized, pattern):
                return {
                    "test_file": normalized,
                    "decision": "confirmed",
                    "boundary_status": "inside",
                    "resolved_path": str(resolved),
                    "matched_location": pattern,
                    "matched_field": field_name,
                }
    if _is_under_location(normalized, "tests") or _is_under_location(normalized, "src/test"):
        reason = "native_test_location_detected_but_not_confirmed"
    else:
        reason = "path_is_not_an_accepted_test_location"
    return {
        "test_file": normalized,
        "decision": "detected-only",
        "boundary_status": "inside",
        "resolved_path": str(resolved),
        "reason": reason,
    }


def location_decisions_for_files(root: Path, paths: list[str], state: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        test_location_decision(
            implementation_root=root,
            test_file=path,
            execution_test_locations=state["execution_test_locations"],
            colocated_test_patterns=state["colocated_test_patterns"],
            inline_test_patterns=state["inline_test_patterns"],
        )
        for path in paths
    ]


def accepted_test_updates(root: Path, paths: list[str], state: dict[str, Any]) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    decisions = location_decisions_for_files(root, unique_values(paths), state)
    blocked = [item for item in decisions if item["decision"] == "blocked"]
    if blocked:
        first = blocked[0]
        raise GateError(
            {
                "status": "blocked",
                "path": first["test_file"],
                "reason": first["reason"],
                "boundary_status": "outside",
            },
            2,
        )
    accepted = [item["test_file"] for item in decisions if item["decision"] in {"canonical", "confirmed"}]
    rejected = [item["test_file"] for item in decisions if item["decision"] == "detected-only"]
    return accepted, rejected, decisions


def strongest_location_decision(decisions: list[dict[str, Any]]) -> str:
    values = {str(item.get("decision") or "") for item in decisions}
    if "blocked" in values:
        return "blocked"
    if "confirmed" in values:
        return "confirmed"
    if "canonical" in values:
        return "canonical"
    return "detected-only"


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
    missing: list[str] = []
    for path in test_files:
        if not path:
            continue
        candidate, boundary = resolve_under_root(root, path)
        if boundary != "inside":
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
    return evidence_path(root, evidence) is not None


def evidence_path(root: Path, evidence: str) -> Path | None:
    value = evidence.strip().replace("\\", "/")
    if not value:
        return None
    path = Path(value)
    root_real = root.resolve(strict=False)
    artifact_root = (root_real / "codex_artifact").resolve(strict=False)
    try:
        artifact_root.relative_to(root_real)
    except ValueError:
        return None
    if path.is_absolute():
        candidate = path.resolve(strict=False)
    else:
        if value.startswith("./"):
            value = value[2:]
        if value != "codex_artifact" and not value.startswith("codex_artifact/"):
            return None
        candidate = (root_real / value).resolve(strict=False)
    try:
        candidate.relative_to(artifact_root)
    except ValueError:
        return None
    try:
        candidate.relative_to(root_real)
    except ValueError:
        return None
    return candidate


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
    classifications: dict[str, str] | None = None,
    unaccepted_test_files: list[str] | None = None,
    test_location_state: dict[str, Any] | None = None,
    detected_location_pending: bool = False,
) -> dict[str, Any]:
    changed = [normalize_rel_path(path) for path in changed_files]
    classifications = classifications or {path: classify_file(path) for path in changed}
    behavior_files = [path for path, kind in classifications.items() if kind == "behavior"]
    needs_classification = [path for path, kind in classifications.items() if kind == "needs_classification"]
    changed_test_files = [path for path, kind in classifications.items() if kind == "test"]
    legacy_test_files = [path for path, kind in classifications.items() if kind == "legacy_test"]
    tests = unique_values([*[normalize_rel_path(path) for path in test_files], *changed_test_files])
    outside_tests = unique_values(unaccepted_test_files or [])
    reported_tests = unique_values([*tests, *outside_tests])
    missing_test_files = test_files_not_found(root, tests) if require_test_file_exists else []
    heuristic_mapping_used = test_mapping is None and bool(behavior_files)
    source_test_mappings = test_mapping if test_mapping is not None else infer_source_test_mappings(behavior_files, tests)
    mapped_test_files = sorted({test for mapping in source_test_mappings for test in mapping.get("test_files", [])})
    if test_location_state is None:
        outside_mapped_tests = test_files_outside_test_root(root, mapped_test_files)
    else:
        _, outside_mapped_tests, _ = accepted_test_updates(root, mapped_test_files, test_location_state)
    mapped_tests_not_actual = sorted(set(mapped_test_files) - set(reported_tests))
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
    if detected_location_pending and behavior_files and not tests:
        status = "conditional-pending"
    elif any(gap in blocking_gaps for gap in gaps):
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
        "actual_test_updates": reported_tests,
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
        "detected_location_pending": detected_location_pending,
    }


def classify_changed_files_with_locations(
    root: Path,
    changed_files: list[str],
    state: dict[str, Any],
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    classifications: dict[str, str] = {}
    candidate_decisions: list[dict[str, Any]] = []
    for path in changed_files:
        normalized = normalize_rel_path(path)
        static_kind = classify_file(normalized)
        decision = location_decisions_for_files(root, [normalized], state)[0]
        if decision["decision"] in {"canonical", "confirmed"}:
            if decision.get("matched_field") == "inline_test_patterns":
                classifications[normalized] = static_kind
            else:
                classifications[normalized] = "test"
            candidate_decisions.append(decision)
        else:
            classifications[normalized] = static_kind
            if static_kind in {"test", "legacy_test"} or (
                static_kind == "behavior" and decision["decision"] == "blocked"
            ):
                candidate_decisions.append(decision)
    return classifications, candidate_decisions


def decision_boundary(
    root: Path,
    state: dict[str, Any],
    decisions: list[dict[str, Any]],
) -> tuple[str, str]:
    decision = strongest_location_decision(decisions)
    outside_decision = next(
        (item for item in decisions if item.get("boundary_status") == "outside"),
        None,
    )
    if outside_decision is not None:
        raise GateError(
            {
                "status": "blocked",
                "path": outside_decision.get("test_file"),
                "resolved_path": outside_decision.get("resolved_path"),
                "reason": "changed_file_resolves_outside_implementation_root",
                "location_reason": outside_decision.get("reason"),
                "boundary_status": "outside",
            },
            2,
        )
    has_confirmed_adapter = any(entry.get("status") == "confirmed" for entry in state["execution_test_locations"])
    has_confirmed_adapter = has_confirmed_adapter or bool(state["colocated_test_patterns"] or state["inline_test_patterns"])
    boundary = "inside" if decisions or (root / TEST_ROOT_NAME).exists() or state["detected_test_locations"] or has_confirmed_adapter else "unresolved"
    return decision, boundary


def command_init(args: argparse.Namespace) -> int:
    root, test_root, manifest_path = project_paths(args.implementation_root)
    if not args.initialize_test_root:
        raise GateError({"status": "blocked", "reason": "initialize_test_root_flag_required"}, 2)
    behavior_write_slice = args.slice_type in BEHAVIOR_WRITE_SLICE_TYPES
    if args.policy_decision != "allow" or not behavior_write_slice:
        raise GateError(
            {
                "status": "blocked",
                "reason": "test_root_initialization_not_authorized",
                "policy_decision": args.policy_decision,
                "behavior_write_slice": behavior_write_slice,
            },
            2,
        )
    validate_project_root(root, allow_create_root=args.allow_create_root)
    test_root_existed = test_root.exists()
    manifest, manifest_path, contract_path = initialize_test_root(
        root,
        policy_decision=args.policy_decision,
        behavior_write_slice=behavior_write_slice,
        project_slug=args.project_slug,
    )
    root_status = "existing" if test_root_existed else "initialized"
    payload = {
        "status": "pass",
        "implementation_root": str(root),
        "test_root": rel_to(root, test_root),
        "test_manifest": rel_to(root, manifest_path),
        "test_change_contract": rel_to(root, contract_path),
        **adapter_contract(
            root,
            manifest,
            [],
            decision="canonical",
            boundary_status="inside",
            fully_verified=False,
            root_status_override=root_status,
        ),
    }
    emit(payload, args.format)
    return 0


def command_check(args: argparse.Namespace) -> int:
    root, test_root, manifest_path = project_paths(args.implementation_root)
    validate_project_root(root)
    manifest, manifest_path = load_manifest(root)
    cli_entries = parse_execution_test_locations(root, args.execution_test_locations_json)
    state = location_state(root, manifest, cli_entries)
    changed_files = parse_json_list(args.changed_files_json, "changed_files_json")
    test_files = parse_json_list(args.test_files_json, "test_files_json")
    classifications, changed_candidate_decisions = classify_changed_files_with_locations(root, changed_files, state)
    accepted_explicit, rejected_explicit, explicit_decisions = accepted_test_updates(root, test_files, state)
    accepted_inline_changes = [
        item["test_file"]
        for item in changed_candidate_decisions
        if item.get("decision") == "confirmed" and item.get("matched_field") == "inline_test_patterns"
    ]
    accepted_tests = unique_values([*accepted_explicit, *accepted_inline_changes])
    mapping_source_files = [
        path
        for path, kind in classifications.items()
        if kind in {"behavior", "needs_classification"}
    ]
    test_mapping = parse_test_mapping(args.test_mapping_json, mapping_source_files)
    all_candidate_decisions = [*changed_candidate_decisions, *explicit_decisions]
    decision, boundary = decision_boundary(root, state, all_candidate_decisions)
    detected_paths = {entry["path"] for entry in state["detected_test_locations"]}
    detected_pending = any(
        item["decision"] == "detected-only"
        and any(_is_under_location(item["test_file"], detected_path) for detected_path in detected_paths)
        for item in all_candidate_decisions
    )
    analysis = analyze_delta(
        changed_files,
        accepted_tests,
        root=root,
        test_mapping=test_mapping,
        require_test_file_exists=args.require_test_file_exists or args.strict,
        require_regression_case=args.require_regression_case or args.slice_type == "bugfix",
        classifications=classifications,
        unaccepted_test_files=rejected_explicit,
        test_location_state=state,
        detected_location_pending=detected_pending,
    )
    payload = {
        "implementation_root": str(root),
        "test_root": rel_to(root, test_root),
        "test_manifest": rel_to(root, manifest_path),
        **analysis,
        **adapter_contract(
            root,
            manifest,
            cli_entries,
            decision=decision,
            boundary_status=boundary,
            fully_verified=False,
        ),
    }
    emit(payload, args.format)
    if analysis["status"] in {"cochange_present", "not-applicable"}:
        return 0
    if analysis["status"] == "conditional-pending":
        if detected_pending:
            return 1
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
    manifest, manifest_path = load_manifest(root)
    cli_entries = parse_execution_test_locations(root, args.execution_test_locations_json)
    state = location_state(root, manifest, cli_entries)
    changed_files = parse_json_list(args.changed_files_json, "changed_files_json")
    slice_contract = load_slice_contract(args.slice_contract)
    classifications, candidate_decisions = classify_changed_files_with_locations(root, changed_files, state)
    analysis = analyze_delta(
        changed_files,
        [],
        root=root,
        require_tests=False,
        classifications=classifications,
        test_location_state=state,
    )
    decision, boundary = decision_boundary(root, state, candidate_decisions)
    expected_tests = [f"{TEST_ROOT_NAME}/regression/{Path(path).stem}_test{Path(path).suffix}" for path in analysis["changed_code_files"]]
    plan_status = "planned_with_gaps" if analysis["gaps"] else "planned"
    contract = {
        "schema_version": SCHEMA_VERSION,
        "status": plan_status,
        "generated_at": now_iso(),
        "implementation_root": str(root),
        "test_root": rel_to(root, test_root),
        "test_manifest": rel_to(root, manifest_path),
        "canonical_test_root": TEST_ROOT_NAME,
        "execution_test_locations": state["execution_test_locations"],
        "detected_test_locations": state["detected_test_locations"],
        "colocated_test_patterns": state["colocated_test_patterns"],
        "inline_test_patterns": state["inline_test_patterns"],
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
    emit(
        {
            "contract_path": rel_to(root, output_path),
            **contract,
            **adapter_contract(
                root,
                manifest,
                cli_entries,
                decision=decision,
                boundary_status=boundary,
                fully_verified=False,
            ),
        },
        args.format,
    )
    return 0


def command_record(args: argparse.Namespace) -> int:
    root, test_root, manifest_path = project_paths(args.implementation_root)
    validate_project_root(root)
    manifest, manifest_path = load_manifest(root)
    cli_entries = parse_execution_test_locations(root, args.execution_test_locations_json)
    state = location_state(root, manifest, cli_entries)
    source_files = [normalize_rel_path(path) for path in args.source_files]
    test_files = [normalize_rel_path(path) for path in args.test_files]
    source_classifications: dict[str, str] = {}
    for source_file in source_files:
        resolved_source, source_boundary = resolve_under_root(root, source_file)
        if source_boundary != "inside":
            raise GateError(
                {
                    "status": "blocked",
                    "path": source_file,
                    "resolved_path": str(resolved_source),
                    "reason": "source_file_resolves_outside_implementation_root",
                    "boundary_status": "outside",
                },
                2,
            )
        source_classifications[source_file] = classify_file(source_file)
    accepted_tests, rejected_tests, test_decisions = accepted_test_updates(root, test_files, state)
    decision, boundary = decision_boundary(root, state, test_decisions)
    if rejected_tests:
        payload = {
            "status": "fail",
            "case_id": args.case_id,
            "gaps": ["test_outside_project_test_root"],
            "actual_test_updates": test_files,
            **adapter_contract(
                root,
                manifest,
                cli_entries,
                decision=decision,
                boundary_status=boundary,
                fully_verified=False,
            ),
        }
        emit(payload, args.format)
        return 1
    waived_scope = [normalize_rel_path(path) for path in args.waived_scope]
    if args.result == "waived_by_user":
        waiver_gaps: list[str] = []
        if not waived_scope:
            waiver_gaps.append("missing_waived_scope")
        if not args.waiver_reason.strip():
            waiver_gaps.append("missing_waiver_reason")
        if not args.user_waiver_confirmed:
            waiver_gaps.append("missing_user_waiver_confirmation")
        if waiver_gaps:
            payload = {
                "status": "blocked",
                "case_id": args.case_id,
                "gaps": waiver_gaps,
                "required_fields": ["waived_scope", "waiver_reason", "user_waiver_confirmed"],
                **adapter_contract(
                    root,
                    manifest,
                    cli_entries,
                    decision=decision,
                    boundary_status=boundary,
                    fully_verified=False,
                ),
            }
            emit(payload, args.format)
            return 2

    missing_test_files = test_files_not_found(root, accepted_tests)
    local_evidence_path = evidence_path(root, args.evidence)
    if args.result == "pass":
        verification_gaps: list[str] = []
        if not args.command.strip():
            verification_gaps.append("missing_verification_command")
        if local_evidence_path is None:
            verification_gaps.append("missing_or_invalid_artifact_evidence")
        if args.require_test_file_exists and missing_test_files:
            verification_gaps.append("test_file_not_found")
        if args.require_evidence_file_exists:
            if local_evidence_path is None or not local_evidence_path.is_file():
                verification_gaps.append("evidence_file_not_found")
        if verification_gaps:
            payload = {
                "status": "unverified",
                "case_id": args.case_id,
                "gaps": verification_gaps,
                "command": args.command,
                "evidence": args.evidence,
                "missing_test_files": missing_test_files if args.require_test_file_exists else [],
                "required_evidence_root": "codex_artifact",
                **adapter_contract(
                    root,
                    manifest,
                    cli_entries,
                    decision=decision,
                    boundary_status=boundary,
                    fully_verified=False,
                ),
            }
            emit(payload, args.format)
            return 1

    test_root_existed = test_root.exists()
    if manifest is None:
        if not args.initialize_test_root:
            raise GateError({"status": "blocked", "reason": "initialize_test_root_flag_required"}, 2)
        policy_decision = args.policy_decision or "needs_user_decision"
        behavior_write_slice = args.slice_type in BEHAVIOR_WRITE_SLICE_TYPES
        manifest, manifest_path, _ = initialize_test_root(
            root,
            policy_decision=policy_decision,
            behavior_write_slice=behavior_write_slice,
            project_slug=root.name,
        )
        state = location_state(root, manifest, cli_entries)

    has_confirmed_locations = any(
        entry.get("status") == "confirmed"
        for field_name in ("execution_test_locations", "colocated_test_patterns", "inline_test_patterns")
        for entry in state[field_name]
    )
    if has_confirmed_locations:
        manifest.update(
            {
                "schema_version": SCHEMA_VERSION,
                "canonical_test_root": TEST_ROOT_NAME,
                "canonical_test_root_role": "governance-and-default-test-root",
                "execution_test_locations": state["execution_test_locations"],
                "detected_test_locations": state["detected_test_locations"],
                "colocated_test_patterns": state["colocated_test_patterns"],
                "inline_test_patterns": state["inline_test_patterns"],
            }
        )

    fully_verified = bool(
        args.result == "pass"
        and args.command.strip()
        and source_files
        and all(source_classifications.get(path) == "behavior" for path in source_files)
        and accepted_tests
        and not missing_test_files
        and local_evidence_path is not None
        and local_evidence_path.is_file()
    )
    case = {
        "case_id": args.case_id,
        "type": args.case_type,
        "source_change": source_files,
        "test_files": accepted_tests,
        "acceptance": args.acceptance or [],
        "command": args.command,
        "last_result": args.result,
        "evidence": args.evidence,
        "updated_at": now_iso(),
        "fully_verified": fully_verified,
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
    try:
        manifest_path.write_text(stable_json(manifest), encoding="utf-8")
    except OSError as exc:
        raise GateError(
            {
                "status": "blocked",
                "test_manifest": rel_to(root, manifest_path),
                "reason": "test_manifest_write_failed",
                "error_type": type(exc).__name__,
                "mutation_status": "unverified",
            },
            2,
        ) from exc
    root_status = "existing" if test_root_existed else "initialized"
    emit(
        {
            "status": "recorded",
            "case_result": args.result,
            "case": case,
            "test_manifest": rel_to(root, manifest_path),
            **adapter_contract(
                root,
                manifest,
                cli_entries,
                decision=decision,
                boundary_status=boundary,
                fully_verified=fully_verified,
                root_status_override=root_status,
            ),
        },
        args.format,
    )
    return 0


def enrich_gate_error(args: argparse.Namespace, payload: dict[str, Any]) -> dict[str, Any]:
    """Attach the Test Root Adapter contract without masking the original error."""
    try:
        root, test_root, manifest_path = project_paths(str(getattr(args, "implementation_root", ".")))
    except Exception:  # noqa: BLE001 - last-resort error reporting boundary.
        return payload

    manifest: dict[str, Any] | None = None
    root_real = root.resolve(strict=False)
    try:
        test_root.resolve(strict=False).relative_to(root_real)
        manifest_path.resolve(strict=False).relative_to(root_real)
        if manifest_path.is_file():
            raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest = _validate_manifest(root, raw_manifest, manifest_path)
    except (GateError, OSError, ValueError, json.JSONDecodeError):
        manifest = None

    cli_entries: list[dict[str, Any]] = []
    try:
        cli_entries = parse_execution_test_locations(
            root,
            str(getattr(args, "execution_test_locations_json", "[]")),
        )
    except GateError:
        cli_entries = []

    reason = str(payload.get("reason") or "").lower()
    boundary_status = str(payload.get("boundary_status") or "")
    if not boundary_status:
        outside_markers = ("outside", "absolute_path", "parent_path", "link_outside", "junction")
        if any(marker in reason for marker in outside_markers):
            boundary_status = "outside"
        elif root.exists():
            boundary_status = "inside"
        else:
            boundary_status = "unresolved"
    root_status = "existing" if test_root.exists() or is_link_like(test_root) else "missing"
    enriched = {
        "implementation_root": str(root),
        "test_root": TEST_ROOT_NAME,
        "test_manifest": f"{TEST_ROOT_NAME}/test-manifest.json",
        **adapter_contract(
            root,
            manifest,
            cli_entries,
            decision="blocked",
            boundary_status=boundary_status,
            fully_verified=False,
            root_status_override=root_status,
        ),
        **payload,
    }
    enriched["test_location_decision"] = "blocked"
    enriched["boundary_status"] = boundary_status
    enriched["fully_verified"] = False
    return enriched


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Test Co-change Gate helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init")
    init.add_argument("--implementation-root", required=True)
    init.add_argument("--project-slug", required=True)
    init.add_argument("--initialize-test-root", action="store_true")
    init.add_argument("--policy-decision", choices=("allow", "block", "needs_user_decision"), default="needs_user_decision")
    init.add_argument("--slice-type", choices=tuple(sorted(BEHAVIOR_WRITE_SLICE_TYPES | {"publish", "other"})), default="other")
    init.add_argument("--allow-create-root", action="store_true")
    init.add_argument("--format", choices=("json", "text"), default="text")
    init.set_defaults(func=command_init)

    plan = subparsers.add_parser("plan")
    plan.add_argument("--implementation-root", required=True)
    plan.add_argument("--changed-files-json", required=True)
    plan.add_argument("--execution-test-locations-json", default="[]")
    plan.add_argument("--slice-contract")
    plan.add_argument("--format", choices=("json", "text"), default="text")
    plan.set_defaults(func=command_plan)

    check = subparsers.add_parser("check")
    check.add_argument("--implementation-root", required=True)
    check.add_argument("--changed-files-json", required=True)
    check.add_argument("--test-files-json", default="[]")
    check.add_argument("--execution-test-locations-json", default="[]")
    check.add_argument("--test-mapping-json")
    check.add_argument("--require-test-file-exists", action="store_true")
    check.add_argument("--require-regression-case", action="store_true")
    check.add_argument("--initialize-test-root", action="store_true")
    check.add_argument("--policy-decision", choices=("allow", "block", "needs_user_decision"), default="needs_user_decision")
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
    record.add_argument("--execution-test-locations-json", default="[]")
    record.add_argument("--initialize-test-root", action="store_true")
    record.add_argument("--policy-decision", choices=("allow", "block", "needs_user_decision"))
    record.add_argument("--slice-type", choices=tuple(sorted(BEHAVIOR_WRITE_SLICE_TYPES | {"publish", "other"})), default="other")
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
        emit(enrich_gate_error(args, exc.payload), output_format)
        return exc.exit_code
    except OSError as exc:
        output_format = getattr(args, "format", "json")
        payload = {
            "status": "blocked",
            "reason": "filesystem_operation_failed",
            "error_type": type(exc).__name__,
            "mutation_status": "unverified",
        }
        emit(enrich_gate_error(args, payload), output_format)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
