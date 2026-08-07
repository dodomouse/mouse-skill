#!/usr/bin/env python3
"""Deterministic pre-write authorization and real Git diff scope audit."""

from __future__ import annotations

import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path, PurePosixPath
import sys
from typing import Any, Mapping
import unicodedata
import uuid


ALLOWED_REASONS = {
    "requested_change",
    "required_support",
    "test_for_requested_behavior",
}
ALLOWED_AUTHORIZATION_SOURCES = {
    "explicit_user_scope",
    "initial_scope_lock",
    "deterministic_test_companion",
    "authorized_scope_expansion",
}
FORBIDDEN_AUTHORIZATION_SOURCES = {
    "model_judgment_only",
    "best_practice",
    "cleanup",
    "future_proofing",
    "related_change",
}
FORBIDDEN_REASONS = {
    "cleanup",
    "refactor",
    "quality",
    "best_practice",
    "consistency",
    "future_proofing",
    "adjacent_fix",
    "opportunistic_improvement",
}
TRUSTED_CAUSAL_EVIDENCE_TYPES = {
    "compiler_or_test_dependency",
    "deterministic_test_companion",
    "authorized_scope_expansion",
    "rename_pair",
}
FINAL_STATUSES = {
    "in_scope",
    "scope_expansion_required",
    "out_of_scope",
    "blocked",
    "unverified",
    "needs_user_decision",
}
MATERIAL_PATH_NAMES = {
    "build.gradle",
    "build.gradle.kts",
    "cargo.lock",
    "cargo.toml",
    "changelog",
    "changelog.md",
    "dockerfile",
    "go.mod",
    "go.sum",
    "package-lock.json",
    "package.json",
    "pnpm-lock.yaml",
    "pom.xml",
    "pyproject.toml",
    "release-notes.md",
    "uv.lock",
    "yarn.lock",
}
MATERIAL_PATH_PARTS = {
    ".github/workflows",
    "ci",
    "migrations",
    "migration",
    "protocol",
    "release",
    "releases",
    "schema",
}
STATUS_PRIORITY = {
    "in_scope": 0,
    "out_of_scope": 1,
    "scope_expansion_required": 2,
    "unverified": 3,
    "needs_user_decision": 4,
    "blocked": 5,
}
DIRTY_PATCH_WAIVER_DECISION = "accept_current_content_as_authoritative"
DIRTY_PATCH_WAIVER_FIELDS = {
    "file",
    "acceptance_id",
    "authorization_reference",
    "decision",
    "baseline_fingerprint",
    "current_fingerprint",
    "task_diff_sha256",
    "authorized_at",
}


class ScopeGuardError(ValueError):
    """Raised for a malformed or untrusted Scope Lock contract."""


SCOPE_CONTRACT_FIELDS = {
    "scope_semantics_version",
    "primary_goal",
    "primary_output",
    "acceptance",
    "expected_write_paths",
    "expected_write_roots",
    "no_touch",
    "excluded_write_paths",
    "in_scope",
    "out_of_scope",
    "constraints",
    "assumptions",
    "authorized_dirty_files",
    "authorized_dirty_file_reason",
    "authorized_scope_expansions",
    "resolved_decisions",
    "change_budget",
}
REQUIRED_SCOPE_CONTRACT_FIELDS = {
    "primary_goal",
    "acceptance",
    "expected_write_paths",
    "no_touch",
}
REQUIRED_CHANGE_BUDGET_FIELDS = {
    "expected_files",
    "expected_module_roots",
    "expected_module_count",
    "material_expansion_signals",
}
RESOLVED_DECISION_REQUEST_FIELDS = {
    "decision_id",
    "category",
    "selected_option",
    "dedupe_key",
    "authorization_reference",
}
PERSISTED_RESOLVED_DECISION_FIELDS = {
    "decision_session_id",
    "task_interaction_id",
    "repository_identity_sha256",
    "decision_id_sha256",
    "category",
    "selected_option_sha256",
    "dedupe_key_sha256",
    "interaction_index",
    "receipt_sha256",
    "applies_to",
    "scope_session_id",
    "resolved_at",
}
LEGACY_PERSISTED_RESOLVED_DECISION_FIELDS = {
    "decision_id",
    "category",
    "selected_option_sha256",
    "dedupe_key_sha256",
    "authorization_reference",
    "scope_session_id",
    "resolved_at",
}
DECISION_CATEGORY_FIELDS = {
    "goal_clarification": {
        "primary_goal",
        "primary_output",
        "acceptance",
        "constraints",
        "assumptions",
    },
    "acceptance_conflict": {
        "primary_output",
        "acceptance",
        "constraints",
        "assumptions",
    },
    "scope_boundary": {
        "in_scope",
        "out_of_scope",
        "constraints",
        "assumptions",
        "expected_write_paths",
        "expected_write_roots",
        "excluded_write_paths",
        "change_budget",
    },
}


def _load_git_scope() -> Any:
    name = "wuyong_git_scope"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    module_path = Path(__file__).resolve().with_name("git_scope.py")
    spec = importlib.util.spec_from_file_location(name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load Git Scope runtime: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


git_scope = _load_git_scope()


def _load_decision_gate() -> Any:
    name = "wuyong_scope_decision_gate"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    runtime_path = Path(__file__).resolve()
    gate_roots = [
        runtime_path.parent.parent / "decision-gate",
    ]
    if len(runtime_path.parents) > 4:
        gate_roots.append(
            runtime_path.parents[4]
            / "internal-runtime"
            / "decision-gate"
        )
    gate_root = next(
        (
            candidate
            for candidate in gate_roots
            if (candidate / "decision_gate.py").is_file()
        ),
        gate_roots[0],
    )
    if str(gate_root) not in sys.path:
        sys.path.insert(0, str(gate_root))
    module_path = gate_root / "decision_gate.py"
    spec = importlib.util.spec_from_file_location(name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load Decision Gate runtime: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _LazyDecisionGate:
    """Preserve the legacy import surface without eager runtime coupling."""

    def __getattr__(self, name: str) -> Any:
        return getattr(_load_decision_gate(), name)


decision_gate = _LazyDecisionGate()


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _list(value: Any, field: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ScopeGuardError(f"{field} must be an array")
    return value


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def normalize_path(value: Any, *, allow_directory: bool = False) -> str:
    try:
        return unicodedata.normalize(
            "NFC",
            git_scope.normalize_repo_path(
                value,
                allow_directory=allow_directory,
            ),
        )
    except git_scope.GitScopeError as exc:
        raise ScopeGuardError(str(exc)) from exc


def _path_key(value: Any, *, case_sensitive: bool) -> str:
    normalized = normalize_path(value)
    return normalized if case_sensitive else normalized.casefold()


def _acceptance_ids(payload: Mapping[str, Any]) -> set[str]:
    ids: set[str] = set()
    for index, raw in enumerate(_list(payload.get("acceptance"), "acceptance"), start=1):
        if isinstance(raw, str):
            acceptance_id = raw.strip()
        elif isinstance(raw, Mapping):
            acceptance_id = _text(raw.get("id") or raw.get("acceptance_id"))
        else:
            raise ScopeGuardError(f"acceptance[{index}] must be a string or object")
        if not acceptance_id:
            raise ScopeGuardError(f"acceptance[{index}] is missing id")
        if acceptance_id in ids:
            raise ScopeGuardError(f"duplicate acceptance id: {acceptance_id}")
        ids.add(acceptance_id)
    return ids


def _paths(
    payload: Mapping[str, Any],
    field: str,
    *,
    case_sensitive: bool,
) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in _list(payload.get(field), field):
        path = normalize_path(item)
        key = path if case_sensitive else path.casefold()
        if key in result:
            raise ScopeGuardError(f"{field} contains duplicate path: {path}")
        result[key] = path
    return result


def _no_touch_entries(
    payload: Mapping[str, Any],
    *,
    case_sensitive: bool,
) -> list[tuple[str, bool]]:
    entries: list[tuple[str, bool]] = []
    for raw in _list(payload.get("no_touch"), "no_touch"):
        is_directory = isinstance(raw, str) and raw.replace("\\", "/").endswith("/")
        normalized = normalize_path(raw, allow_directory=is_directory)
        value = normalized if case_sensitive else normalized.casefold()
        entries.append((value, is_directory))
    return entries


def _matches_no_touch(
    path: str,
    entries: list[tuple[str, bool]],
    *,
    case_sensitive: bool,
) -> bool:
    key = path if case_sensitive else path.casefold()
    for entry, is_directory in entries:
        if is_directory:
            prefix = entry.rstrip("/") + "/"
            if key.startswith(prefix):
                return True
        elif key == entry:
            return True
    return False


def _scope_map(
    payload: Mapping[str, Any],
    *,
    case_sensitive: bool,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    records: dict[str, dict[str, Any]] = {}
    duplicates: set[str] = set()
    allowed_fields = {
        "file",
        "acceptance_id",
        "reason",
        "authorization_source",
        "causal_evidence",
    }
    for index, raw in enumerate(
        _list(payload.get("change_scope_map"), "change_scope_map"), start=1
    ):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(f"change_scope_map[{index}] must be an object")
        unexpected = set(raw) - allowed_fields
        if unexpected:
            raise ScopeGuardError(
                f"change_scope_map[{index}] has unknown fields: {sorted(unexpected)}"
            )
        file = normalize_path(raw.get("file"))
        key = file if case_sensitive else file.casefold()
        record = {
            "file": file,
            "acceptance_id": _text(raw.get("acceptance_id")),
            "reason": _text(raw.get("reason")),
            "authorization_source": _text(raw.get("authorization_source")),
            "causal_evidence": raw.get("causal_evidence"),
        }
        if key in records:
            duplicates.add(key)
        else:
            records[key] = record
    return records, duplicates


def _causal_evidence_valid(value: Any) -> bool:
    if not isinstance(value, Mapping):
        return False
    evidence_type = _text(value.get("type"))
    reference = _text(value.get("reference"))
    return evidence_type in TRUSTED_CAUSAL_EVIDENCE_TYPES and bool(reference)


def _material_path(path: str) -> bool:
    pure = PurePosixPath(path.casefold())
    if pure.name in MATERIAL_PATH_NAMES:
        return True
    joined = "/".join(pure.parts)
    if any(
        joined == part or joined.startswith(f"{part}/") or f"/{part}/" in f"/{joined}/"
        for part in MATERIAL_PATH_PARTS
    ):
        return True
    if pure.suffix == ".sql" and any(
        token in pure.name for token in ("migration", "schema")
    ):
        return True
    return False


def _change_budget(payload: Mapping[str, Any]) -> dict[str, Any]:
    value = payload.get("change_budget")
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ScopeGuardError("change_budget must be an object")
    allowed = {
        "expected_files",
        "expected_module_roots",
        "expected_module_count",
        "material_expansion_signals",
    }
    unexpected = set(value) - allowed
    if unexpected:
        raise ScopeGuardError(
            f"change_budget has unknown fields: {sorted(unexpected)}"
        )
    return dict(value)


def _path_inside(path: str, root: str, *, case_sensitive: bool) -> bool:
    left = path if case_sensitive else path.casefold()
    right = root if case_sensitive else root.casefold()
    return left == right or left.startswith(right.rstrip("/") + "/")


def _expected_write_roots(payload: Mapping[str, Any]) -> list[str]:
    roots: list[str] = []
    for index, raw in enumerate(
        _list(payload.get("expected_write_roots"), "expected_write_roots"),
        start=1,
    ):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(f"expected_write_roots[{index}] must be an object")
        if set(raw) != {"path", "recursive"} or raw.get("recursive") is not True:
            raise ScopeGuardError(
                "expected_write_roots entries require path and recursive=true"
            )
        roots.append(normalize_path(raw.get("path"), allow_directory=True).rstrip("/"))
    return roots


def _inferred_module_roots(expected_paths: list[str]) -> list[str]:
    if not expected_paths:
        return []
    parents = [PurePosixPath(path).parent.parts for path in expected_paths]
    common: list[str] = []
    for columns in zip(*parents):
        if len(set(columns)) != 1:
            break
        common.append(columns[0])
    if common:
        return [PurePosixPath(*common).as_posix()]
    return []


def _initial_expected_target(
    file: str,
    *,
    expected_paths: list[str],
    expected_write_roots: list[str],
    case_sensitive: bool,
) -> bool:
    key = _path_key(file, case_sensitive=case_sensitive)
    if key in {
        _path_key(item, case_sensitive=case_sensitive) for item in expected_paths
    }:
        return True
    return any(
        _path_inside(file, root, case_sensitive=case_sensitive)
        for root in expected_write_roots
    )


def _test_companion(
    file: str,
    expected_paths: list[str],
    evidence: Any,
    *,
    case_sensitive: bool,
) -> bool:
    if not isinstance(evidence, Mapping):
        return False
    if _text(evidence.get("type")) not in {
        "deterministic_test_companion",
        "compiler_or_test_dependency",
    }:
        return False
    try:
        target = normalize_path(evidence.get("reference"))
    except ScopeGuardError:
        return False
    target_key = target if case_sensitive else target.casefold()
    expected_keys = {
        item if case_sensitive else item.casefold() for item in expected_paths
    }
    if target_key not in expected_keys:
        return False
    candidate = file if case_sensitive else file.casefold()
    target_path = PurePosixPath(target)
    suffix = "".join(target_path.suffixes) or target_path.suffix
    stem = target_path.name[: -len(suffix)] if suffix else target_path.name
    relative_parts = list(target_path.parts)
    if relative_parts and relative_parts[0].casefold() in {"src", "lib", "app"}:
        relative_parts = relative_parts[1:]
    parent = PurePosixPath(*relative_parts[:-1]) if len(relative_parts) > 1 else PurePosixPath()
    possibilities = {
        (PurePosixPath("test") / parent / f"test_{stem}{suffix}").as_posix(),
        (PurePosixPath("tests") / parent / f"test_{stem}{suffix}").as_posix(),
        target_path.with_name(f"{stem}_test{suffix}").as_posix(),
        target_path.with_name(f"{stem}.test{suffix}").as_posix(),
        target_path.with_name(f"{stem}.spec{suffix}").as_posix(),
        (target_path.parent / "__tests__" / f"{stem}{suffix}").as_posix(),
    }
    if not case_sensitive:
        possibilities = {item.casefold() for item in possibilities}
    return candidate in possibilities


def _rename_companion(
    file: str,
    expected_paths: list[str],
    renamed_files: list[Any],
    *,
    case_sensitive: bool,
) -> bool:
    expected = {
        item if case_sensitive else item.casefold() for item in expected_paths
    }
    key = file if case_sensitive else file.casefold()
    for raw in renamed_files:
        if not isinstance(raw, Mapping):
            continue
        try:
            old = normalize_path(raw.get("old"))
            new = normalize_path(raw.get("new"))
        except ScopeGuardError:
            continue
        old_key = old if case_sensitive else old.casefold()
        new_key = new if case_sensitive else new.casefold()
        if key in {old_key, new_key} and {old_key, new_key} & expected:
            return True
    return False


def _scope_expansion_authorizations(
    payload: Mapping[str, Any],
    *,
    case_sensitive: bool,
) -> dict[str, dict[str, str]]:
    records: dict[str, dict[str, str]] = {}
    for index, raw in enumerate(
        _list(
            payload.get("scope_expansion_authorizations"),
            "scope_expansion_authorizations",
        ),
        start=1,
    ):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(
                f"scope_expansion_authorizations[{index}] must be an object"
            )
        allowed_fields = {
            "file",
            "acceptance_id",
            "authorization_reference",
            "authorized_at",
            "prewrite_fingerprint",
        }
        unexpected = set(raw) - allowed_fields
        if unexpected:
            raise ScopeGuardError(
                "scope_expansion_authorizations"
                f"[{index}] has unknown fields: {sorted(unexpected)}"
            )
        file = normalize_path(raw.get("file"))
        key = _path_key(file, case_sensitive=case_sensitive)
        acceptance_id = _text(raw.get("acceptance_id"))
        authorization_reference = _text(raw.get("authorization_reference"))
        if not acceptance_id or not authorization_reference:
            raise ScopeGuardError(
                "scope expansion authorization requires acceptance_id "
                "and authorization_reference"
            )
        if key in records:
            raise ScopeGuardError(
                f"duplicate scope expansion authorization: {file}"
            )
        records[key] = {
            "file": file,
            "acceptance_id": acceptance_id,
            "authorization_reference": authorization_reference,
        }
    return records


def _authorized_expansion(
    file: str,
    mapping: Mapping[str, Any],
    payload: Mapping[str, Any],
    *,
    case_sensitive: bool,
) -> bool:
    allowed = _paths(
        payload,
        "authorized_scope_expansions",
        case_sensitive=case_sensitive,
    )
    key = _path_key(file, case_sensitive=case_sensitive)
    if key not in allowed:
        return False
    records = _scope_expansion_authorizations(
        payload, case_sensitive=case_sensitive
    )
    record = records.get(key)
    evidence = mapping.get("causal_evidence")
    if record is None or not isinstance(evidence, Mapping):
        return False
    return (
        record["acceptance_id"] == _text(mapping.get("acceptance_id"))
        and _text(evidence.get("type")) == "authorized_scope_expansion"
        and record["authorization_reference"] == _text(evidence.get("reference"))
    )


def _dirty_patch_waivers(
    payload: Mapping[str, Any],
    *,
    case_sensitive: bool,
) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for index, raw in enumerate(
        _list(payload.get("dirty_patch_waivers"), "dirty_patch_waivers"),
        start=1,
    ):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(
                f"dirty_patch_waivers[{index}] must be an object"
            )
        if set(raw) != DIRTY_PATCH_WAIVER_FIELDS:
            raise ScopeGuardError(
                "dirty_patch_waivers"
                f"[{index}] requires exactly {sorted(DIRTY_PATCH_WAIVER_FIELDS)}"
            )
        file = normalize_path(raw.get("file"))
        key = _path_key(file, case_sensitive=case_sensitive)
        record = {
            "file": file,
            "acceptance_id": _text(raw.get("acceptance_id")),
            "authorization_reference": _text(
                raw.get("authorization_reference")
            ),
            "decision": _text(raw.get("decision")),
            "baseline_fingerprint": _text(raw.get("baseline_fingerprint")),
            "current_fingerprint": _text(raw.get("current_fingerprint")),
            "task_diff_sha256": _text(raw.get("task_diff_sha256")),
            "authorized_at": _text(raw.get("authorized_at")),
        }
        if (
            not record["acceptance_id"]
            or not record["authorization_reference"]
            or record["decision"] != DIRTY_PATCH_WAIVER_DECISION
            or not record["baseline_fingerprint"]
            or not record["current_fingerprint"]
            or not record["task_diff_sha256"]
            or not record["authorized_at"]
        ):
            raise ScopeGuardError(
                f"dirty_patch_waivers[{index}] has invalid receipt fields"
            )
        if key in records:
            raise ScopeGuardError(f"duplicate dirty patch waiver: {file}")
        records[key] = record
    return records


def _file_fingerprints(
    payload: Mapping[str, Any],
    field: str,
    *,
    case_sensitive: bool,
) -> dict[str, str]:
    raw = payload.get(field)
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ScopeGuardError(f"{field} must be an object")
    result: dict[str, str] = {}
    for raw_path, raw_fingerprint in raw.items():
        path = normalize_path(raw_path)
        key = _path_key(path, case_sensitive=case_sensitive)
        fingerprint = _text(raw_fingerprint)
        if not fingerprint:
            raise ScopeGuardError(f"{field} fingerprints must be non-empty strings")
        if key in result:
            raise ScopeGuardError(f"{field} contains duplicate path: {path}")
        result[key] = fingerprint
    return result


def _dirty_patch_waiver_valid(
    file: str,
    acceptance_id: str,
    *,
    dirty_patch_waivers: Mapping[str, Mapping[str, Any]],
    baseline_file_fingerprints: Mapping[str, str],
    current_file_fingerprints: Mapping[str, str],
    case_sensitive: bool,
) -> bool:
    key = _path_key(file, case_sensitive=case_sensitive)
    record = dirty_patch_waivers.get(key)
    if not isinstance(record, Mapping):
        return False
    return bool(
        record.get("acceptance_id") == acceptance_id
        and record.get("decision") == DIRTY_PATCH_WAIVER_DECISION
        and record.get("baseline_fingerprint")
        == baseline_file_fingerprints.get(key)
        and record.get("current_fingerprint")
        == current_file_fingerprints.get(key)
    )


def _mapping_authorized(
    file: str,
    mapping: Mapping[str, Any],
    *,
    expected_paths: list[str],
    expected_write_roots: list[str],
    payload: Mapping[str, Any],
    case_sensitive: bool,
) -> tuple[bool, str]:
    source = str(mapping["authorization_source"])
    evidence = mapping.get("causal_evidence")
    expansion_records = _scope_expansion_authorizations(
        payload,
        case_sensitive=case_sensitive,
    )
    key = _path_key(file, case_sensitive=case_sensitive)
    if key in expansion_records:
        if (
            source == "authorized_scope_expansion"
            and _authorized_expansion(
                file,
                mapping,
                payload,
                case_sensitive=case_sensitive,
            )
        ):
            return True, "authorized_scope_expansion"
        return False, "authorization_source_does_not_match_scope_expansion"
    if _initial_expected_target(
        file,
        expected_paths=expected_paths,
        expected_write_roots=expected_write_roots,
        case_sensitive=case_sensitive,
    ):
        if source not in {"explicit_user_scope", "initial_scope_lock"}:
            return False, "authorization_source_does_not_match_initial_scope"
        return True, "initial_scope"
    if source == "deterministic_test_companion" and _test_companion(
        file, expected_paths, evidence, case_sensitive=case_sensitive
    ):
        return True, "deterministic_test_companion"
    if _rename_companion(
        file,
        expected_paths,
        _list(payload.get("renamed_files"), "renamed_files"),
        case_sensitive=case_sensitive,
    ):
        return True, "authorized_rename_pair"
    return False, "untrusted_scope_expansion"


def _result_for_file(
    file: str,
    *,
    acceptance_ids: set[str],
    expected_paths: list[str],
    expected_write_roots: list[str],
    no_touch: list[tuple[str, bool]],
    excluded_write_paths: list[tuple[str, bool]],
    dirty: dict[str, str],
    preexisting_ignored: dict[str, str],
    authorized_dirty: dict[str, str],
    authorized_dirty_reasons: Mapping[str, Any],
    dirty_preservation: Mapping[str, Any],
    scope_map: Mapping[str, dict[str, Any]],
    duplicate_maps: set[str],
    payload: Mapping[str, Any],
    material_signals: list[str],
    path_authorizations: set[str],
    dirty_patch_waivers: Mapping[str, Mapping[str, Any]],
    baseline_file_fingerprints: Mapping[str, str],
    current_file_fingerprints: Mapping[str, str],
    case_sensitive: bool,
) -> dict[str, Any]:
    key = _path_key(file, case_sensitive=case_sensitive)
    base = {"file": file}
    if _matches_no_touch(file, no_touch, case_sensitive=case_sensitive):
        return {**base, "status": "blocked", "reason": "no_touch"}
    if _matches_no_touch(
        file,
        excluded_write_paths,
        case_sensitive=case_sensitive,
    ):
        return {
            **base,
            "status": "out_of_scope",
            "reason": "excluded_write_path",
        }
    mapping = scope_map.get(key)
    if mapping is None:
        return {**base, "status": "out_of_scope", "reason": "missing_acceptance_mapping"}
    if key in duplicate_maps:
        return {**base, "status": "out_of_scope", "reason": "duplicate_scope_mapping"}
    acceptance_id = str(mapping["acceptance_id"])
    reason = str(mapping["reason"])
    source = str(mapping["authorization_source"])
    mapped = {
        **base,
        "acceptance_id": acceptance_id,
        "change_reason": reason,
        "authorization_source": source,
    }
    if not acceptance_id or acceptance_id not in acceptance_ids:
        return {**mapped, "status": "out_of_scope", "reason": "unknown_acceptance_id"}
    if reason not in ALLOWED_REASONS:
        return {**mapped, "status": "out_of_scope", "reason": "disallowed_change_reason"}
    if source not in ALLOWED_AUTHORIZATION_SOURCES:
        return {
            **mapped,
            "status": "out_of_scope",
            "reason": "disallowed_authorization_source",
        }
    if reason == "required_support" and not _causal_evidence_valid(
        mapping.get("causal_evidence")
    ):
        return {
            **mapped,
            "status": "out_of_scope",
            "reason": "required_support_missing_trusted_causal_evidence",
        }
    if key in dirty:
        initial_dirty_target = _initial_expected_target(
            file,
            expected_paths=expected_paths,
            expected_write_roots=expected_write_roots,
            case_sensitive=case_sensitive,
        )
        waiver_valid = _dirty_patch_waiver_valid(
            file,
            acceptance_id,
            dirty_patch_waivers=dirty_patch_waivers,
            baseline_file_fingerprints=baseline_file_fingerprints,
            current_file_fingerprints=current_file_fingerprints,
            case_sensitive=case_sensitive,
        )
        implicitly_waivable_ignored = (
            key in preexisting_ignored
            and initial_dirty_target
            and source == "explicit_user_scope"
            and waiver_valid
        )
        if key not in authorized_dirty and not implicitly_waivable_ignored:
            return {
                **mapped,
                "status": "blocked",
                "reason": "unauthorized_preexisting_dirty_file",
            }
        if key in authorized_dirty:
            dirty_reason = ""
            for raw_path, raw_reason in authorized_dirty_reasons.items():
                try:
                    reason_key = _path_key(
                        raw_path, case_sensitive=case_sensitive
                    )
                except ScopeGuardError:
                    continue
                if reason_key == key:
                    dirty_reason = _text(raw_reason)
                    break
            if not dirty_reason:
                return {
                    **mapped,
                    "status": "blocked",
                    "reason": "authorized_dirty_file_reason_missing",
                }
        if (
            not initial_dirty_target
            or source != "explicit_user_scope"
        ):
            return {
                **mapped,
                "status": "blocked",
                "reason": "dirty_file_not_explicit_user_target",
            }
        preserved = dirty_preservation.get(file)
        if preserved is not True:
            if not waiver_valid:
                return {
                    **mapped,
                    "status": "needs_user_decision",
                    "reason": "dirty_patch_preservation_unproven",
                }
            dirty_patch_waived = True
        else:
            dirty_patch_waived = False
    else:
        dirty_patch_waived = False
    authorized, authorization_reason = _mapping_authorized(
        file,
        mapping,
        expected_paths=expected_paths,
        expected_write_roots=expected_write_roots,
        payload=payload,
        case_sensitive=case_sensitive,
    )
    decision_expanded = (
        key
        in _scope_expansion_authorizations(
            payload,
            case_sensitive=case_sensitive,
        )
    )
    initial_expected = not decision_expanded and _initial_expected_target(
        file,
        expected_paths=expected_paths,
        expected_write_roots=expected_write_roots,
        case_sensitive=case_sensitive,
    )
    if not authorized:
        if reason == "required_support":
            return {
                **mapped,
                "status": "scope_expansion_required",
                "reason": "required_support_requires_scope_authorization",
            }
        return {
            **mapped,
            "status": "scope_expansion_required",
            "reason": authorization_reason,
        }
    if not initial_expected and key not in path_authorizations:
        return {
            **mapped,
            "status": "blocked",
            "reason": "missing_prewrite_path_authorization",
        }
    if not initial_expected and (material_signals or _material_path(file)):
        if source != "authorized_scope_expansion":
            return {
                **mapped,
                "status": "scope_expansion_required",
                "reason": "material_scope_expansion",
                "material_expansion_signals": material_signals
                or ["material_path_classification"],
            }
    return {
        **mapped,
        "status": "in_scope",
        "reason": (
            "dirty_patch_waived_by_user"
            if dirty_patch_waived
            else authorization_reason
        ),
    }


def evaluate_scope_lock(
    payload: Mapping[str, Any],
    *,
    trusted_preexisting_ignored_files: list[str] | None = None,
) -> dict[str, Any]:
    """Evaluate actual Git Changed Files against a Scope Lock."""

    if not isinstance(payload, Mapping):
        raise ScopeGuardError("scope lock must be an object")
    case_sensitive = payload.get("case_sensitive")
    if type(case_sensitive) is not bool:
        case_sensitive = True
    acceptance_ids = _acceptance_ids(payload)
    expected = _paths(
        payload, "expected_write_paths", case_sensitive=case_sensitive
    )
    expected_paths = list(expected.values())
    expected_write_roots = _expected_write_roots(payload)
    no_touch = _no_touch_entries(payload, case_sensitive=case_sensitive)
    excluded_write_paths = _no_touch_entries(
        {"no_touch": payload.get("excluded_write_paths") or []},
        case_sensitive=case_sensitive,
    )
    dirty = _paths(
        payload, "preexisting_dirty_files", case_sensitive=case_sensitive
    )
    preexisting_ignored = _paths(
        {
            "preexisting_ignored_files": (
                trusted_preexisting_ignored_files or []
            )
        },
        "preexisting_ignored_files",
        case_sensitive=case_sensitive,
    )
    authorized_dirty = _paths(
        payload, "authorized_dirty_files", case_sensitive=case_sensitive
    )
    authorized_dirty_reasons = payload.get("authorized_dirty_file_reason")
    if not isinstance(authorized_dirty_reasons, Mapping):
        authorized_dirty_reasons = {}
    actual = [
        normalize_path(item)
        for item in _list(payload.get("actual_changed_files"), "actual_changed_files")
    ]
    claimed = [
        normalize_path(item)
        for item in _list(
            payload.get("claimed_changed_files"), "claimed_changed_files"
        )
    ]
    actual_keys = [_path_key(item, case_sensitive=case_sensitive) for item in actual]
    claimed_keys = [_path_key(item, case_sensitive=case_sensitive) for item in claimed]
    if len(set(actual_keys)) != len(actual_keys):
        raise ScopeGuardError("actual_changed_files must not contain duplicates")
    if len(set(claimed_keys)) != len(claimed_keys):
        raise ScopeGuardError("claimed_changed_files must not contain duplicates")
    scope_map, duplicate_maps = _scope_map(
        payload, case_sensitive=case_sensitive
    )
    budget = _change_budget(payload)
    budget_expected = [
        normalize_path(item)
        for item in _list(
            budget.get("expected_files"), "change_budget.expected_files"
        )
    ]
    if payload.get("change_budget") is not None:
        budget_keys = {
            _path_key(item, case_sensitive=case_sensitive)
            for item in budget_expected
        }
        if budget_keys != set(expected):
            return {
                "status": "blocked",
                "reason": "change_budget_expected_files_mismatch",
                "actual_changed_files": actual,
            }
    material_signals = [
        _text(item)
        for item in _list(
            budget.get("material_expansion_signals"),
            "change_budget.material_expansion_signals",
        )
        if _text(item)
    ]
    path_authorizations = {
        _path_key(item, case_sensitive=case_sensitive)
        for item in _list(payload.get("path_authorizations"), "path_authorizations")
    }
    dirty_preservation = payload.get("dirty_patch_preservation")
    if not isinstance(dirty_preservation, Mapping):
        dirty_preservation = {}
    dirty_patch_waivers = _dirty_patch_waivers(
        payload, case_sensitive=case_sensitive
    )
    baseline_file_fingerprints = _file_fingerprints(
        payload,
        "baseline_file_fingerprints",
        case_sensitive=case_sensitive,
    )
    current_file_fingerprints = _file_fingerprints(
        payload,
        "current_file_fingerprints",
        case_sensitive=case_sensitive,
    )
    rows = [
        _result_for_file(
            file,
            acceptance_ids=acceptance_ids,
            expected_paths=expected_paths,
            expected_write_roots=expected_write_roots,
            no_touch=no_touch,
            excluded_write_paths=excluded_write_paths,
            dirty=dirty,
            preexisting_ignored=preexisting_ignored,
            authorized_dirty=authorized_dirty,
            authorized_dirty_reasons=authorized_dirty_reasons,
            dirty_preservation=dirty_preservation,
            scope_map=scope_map,
            duplicate_maps=duplicate_maps,
            payload=payload,
            material_signals=material_signals,
            path_authorizations=path_authorizations,
            dirty_patch_waivers=dirty_patch_waivers,
            baseline_file_fingerprints=baseline_file_fingerprints,
            current_file_fingerprints=current_file_fingerprints,
            case_sensitive=case_sensitive,
        )
        for file in actual
    ]
    roots = [
        normalize_path(item, allow_directory=True).rstrip("/")
        for item in _list(
            budget.get("expected_module_roots"),
            "change_budget.expected_module_roots",
        )
    ] or _inferred_module_roots(expected_paths)
    expected_module_count = budget.get("expected_module_count")
    if expected_module_count is not None and (
        isinstance(expected_module_count, bool)
        or not isinstance(expected_module_count, int)
        or expected_module_count < 0
    ):
        raise ScopeGuardError("change_budget.expected_module_count must be >= 0")
    touched_modules: set[str] = set()
    budget_counted_modules: set[str] = set()
    for row in rows:
        file = str(row["file"])
        initial_expected = _initial_expected_target(
            file,
            expected_paths=expected_paths,
            expected_write_roots=expected_write_roots,
            case_sensitive=case_sensitive,
        )
        matching = [
            root
            for root in roots
            if _path_inside(file, root, case_sensitive=case_sensitive)
        ]
        if matching:
            module_root = max(matching, key=len)
            touched_modules.add(module_root)
            budget_counted_modules.add(module_root)
        else:
            module_root = PurePosixPath(file).parts[0]
            touched_modules.add(module_root)
        if not matching and not initial_expected and row.get("reason") not in {
            "deterministic_test_companion",
            "authorized_rename_pair",
        } and row.get("authorization_source") != "authorized_scope_expansion":
            budget_counted_modules.add(module_root)
            if row["status"] == "in_scope":
                row["status"] = "scope_expansion_required"
                row["reason"] = "outside_expected_module_roots"
    if (
        expected_module_count is not None
        and len(budget_counted_modules) > expected_module_count
    ):
        for row in rows:
            if row["status"] == "in_scope":
                row["status"] = "scope_expansion_required"
                row["reason"] = "expected_module_count_exceeded"
    actual_set = set(actual_keys)
    claimed_set = set(claimed_keys)
    actual_by_key = dict(zip(actual_keys, actual))
    claimed_by_key = dict(zip(claimed_keys, claimed))
    unreported = [actual_by_key[key] for key in sorted(actual_set - claimed_set)]
    claimed_unchanged = [
        claimed_by_key[key] for key in sorted(claimed_set - actual_set)
    ]
    mismatch = bool(unreported or claimed_unchanged)
    status = max(
        (str(row["status"]) for row in rows),
        key=lambda item: STATUS_PRIORITY[item],
        default="in_scope",
    )
    if mismatch:
        status = "blocked"
    by_status = {
        candidate: [
            str(row["file"]) for row in rows if row["status"] == candidate
        ]
        for candidate in FINAL_STATUSES
    }
    unmapped = [
        str(row["file"])
        for row in rows
        if row.get("reason") == "missing_acceptance_mapping"
    ]
    result = {
        "status": status,
        "actual_changed_files": actual,
        "claimed_changed_files": claimed,
        "changed_file_count": len(actual),
        "file_results": rows,
        "in_scope_files": by_status["in_scope"],
        "scope_expansion_required_files": by_status["scope_expansion_required"],
        "out_of_scope_files": by_status["out_of_scope"],
        "blocked_files": by_status["blocked"],
        "needs_user_decision_files": by_status["needs_user_decision"],
        "waived_dirty_files": [
            str(row["file"])
            for row in rows
            if row.get("reason") == "dirty_patch_waived_by_user"
        ],
        "scope_audit_dirty_patch_waivers": list(
            dirty_patch_waivers.values()
        ),
        "unmapped_changed_files": unmapped,
        "unreported_actual_files": unreported,
        "claimed_but_unchanged_files": claimed_unchanged,
        "changed_file_claim_matches": not mismatch,
        "expected_module_roots": roots,
        "actual_module_roots": sorted(touched_modules),
        "allowed_reasons": sorted(ALLOWED_REASONS),
        "allowed_authorization_sources": sorted(ALLOWED_AUTHORIZATION_SOURCES),
    }
    if mismatch:
        result["reason"] = "changed_file_claim_mismatch"
    return result


def _validate_persisted_resolved_decisions(
    value: Any,
    *,
    scope_session_id: str,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(
        _list(value, "resolved_decisions"),
        start=1,
    ):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(
                f"resolved_decisions[{index}] must be an object"
            )
        fields = set(raw)
        legacy = fields == LEGACY_PERSISTED_RESOLVED_DECISION_FIELDS
        current = fields == PERSISTED_RESOLVED_DECISION_FIELDS
        if not legacy and not current:
            raise ScopeGuardError(
                f"resolved_decisions[{index}] has invalid fields"
            )
        record = dict(raw)
        text_fields = ["category", "resolved_at"]
        if legacy:
            text_fields.extend(["decision_id", "authorization_reference"])
        else:
            text_fields.append("decision_session_id")
        for field in text_fields:
            record[field] = _text(record.get(field))
            if not record[field]:
                raise ScopeGuardError(
                    f"resolved_decisions[{index}].{field} "
                    "must be a non-empty string"
                )
        fingerprint_fields = [
            "selected_option_sha256",
            "dedupe_key_sha256",
        ]
        if not legacy:
            fingerprint_fields.extend(
                [
                    "repository_identity_sha256",
                    "decision_id_sha256",
                    "receipt_sha256",
                ]
            )
        for field in fingerprint_fields:
            fingerprint = _text(record.get(field))
            if (
                len(fingerprint) != 64
                or any(
                    character not in "0123456789abcdef"
                    for character in fingerprint
                )
            ):
                raise ScopeGuardError(
                    f"resolved_decisions[{index}].{field} "
                    "must be a lowercase SHA-256"
                )
            record[field] = fingerprint
        if record.get("scope_session_id") != scope_session_id:
            raise ScopeGuardError(
                f"resolved_decisions[{index}] is not bound to this Session"
            )
        if not legacy:
            if (
                len(_text(record.get("task_interaction_id"))) != 32
                or any(
                    character not in "0123456789abcdef"
                    for character in _text(
                        record.get("task_interaction_id")
                    )
                )
                or isinstance(record.get("interaction_index"), bool)
                or not isinstance(record.get("interaction_index"), int)
                or not 1 <= record["interaction_index"] <= 10
            ):
                raise ScopeGuardError(
                    f"resolved_decisions[{index}] has invalid task binding"
                )
            applies_to = _list(
                record.get("applies_to"),
                f"resolved_decisions[{index}].applies_to",
            )
            if (
                not applies_to
                or any(not _text(item) for item in applies_to)
                or len(applies_to) != len(set(applies_to))
            ):
                raise ScopeGuardError(
                    f"resolved_decisions[{index}].applies_to is invalid"
                )
            record["applies_to"] = list(applies_to)
        dedupe = record["dedupe_key_sha256"]
        if dedupe in seen:
            raise ScopeGuardError(
                "resolved_decisions contains duplicate dedupe keys"
            )
        seen.add(dedupe)
        records.append(record)
    return records


def _normalize_scope_contract(
    repository_root: Path,
    contract: Mapping[str, Any],
    *,
    case_sensitive: bool | None = None,
    allow_resolved_decisions: bool = False,
    scope_session_id: str = "",
) -> dict[str, Any]:
    if not isinstance(contract, Mapping):
        raise ScopeGuardError("scope contract must be an object")
    unexpected = set(contract) - SCOPE_CONTRACT_FIELDS
    if unexpected:
        raise ScopeGuardError(
            f"scope contract has unknown fields: {sorted(unexpected)}"
        )
    missing = REQUIRED_SCOPE_CONTRACT_FIELDS - set(contract)
    if missing:
        raise ScopeGuardError(
            f"scope contract is missing required fields: {sorted(missing)}"
        )
    if not _text(contract.get("primary_goal")):
        raise ScopeGuardError("primary_goal must be a non-empty string")
    normalized = dict(contract)
    if "scope_semantics_version" in normalized:
        if normalized.get("scope_semantics_version") != 2:
            raise ScopeGuardError(
                "scope_semantics_version must be 2 when present"
            )
    if "primary_output" in normalized:
        normalized["primary_output"] = _text(
            normalized.get("primary_output")
        )
        if not normalized["primary_output"]:
            raise ScopeGuardError(
                "primary_output must be a non-empty string"
            )
    for field in (
        "in_scope",
        "out_of_scope",
        "constraints",
        "assumptions",
    ):
        if field not in normalized:
            continue
        values = [
            _text(item)
            for item in _list(normalized.get(field), field)
        ]
        if any(not item for item in values):
            raise ScopeGuardError(
                f"{field} must contain non-empty strings"
            )
        if len(values) != len(set(values)):
            raise ScopeGuardError(
                f"{field} must not contain duplicates"
            )
        normalized[field] = values
    if case_sensitive is None:
        case_sensitive = git_scope.repository_case_sensitive(repository_root)
    normalized["case_sensitive"] = case_sensitive
    for index, raw_acceptance in enumerate(
        _list(normalized.get("acceptance"), "acceptance"),
        start=1,
    ):
        if isinstance(raw_acceptance, Mapping) and "id" not in raw_acceptance:
            raise ScopeGuardError(
                f"acceptance[{index}] object must contain id"
            )
    if not _acceptance_ids(normalized):
        raise ScopeGuardError("acceptance must contain at least one item")
    _paths(normalized, "expected_write_paths", case_sensitive=case_sensitive)
    _paths(normalized, "excluded_write_paths", case_sensitive=case_sensitive)
    _no_touch_entries(normalized, case_sensitive=case_sensitive)
    _paths(normalized, "authorized_dirty_files", case_sensitive=case_sensitive)
    dirty_reasons = normalized.get("authorized_dirty_file_reason")
    if dirty_reasons is not None:
        if not isinstance(dirty_reasons, Mapping):
            raise ScopeGuardError(
                "authorized_dirty_file_reason must be an object"
            )
        for raw_path, raw_reason in dirty_reasons.items():
            normalize_path(raw_path)
            if not _text(raw_reason):
                raise ScopeGuardError(
                    "authorized_dirty_file_reason values must be non-empty strings"
                )
    initial_expansions = _paths(
        normalized, "authorized_scope_expansions", case_sensitive=case_sensitive
    )
    if initial_expansions:
        raise ScopeGuardError(
            "authorized_scope_expansions cannot be preloaded at create-session; "
            "use authorize-expansion after explicit user authorization"
        )
    raw_resolved = _list(
        normalized.get("resolved_decisions"),
        "resolved_decisions",
    )
    if raw_resolved and not allow_resolved_decisions:
        raise ScopeGuardError(
            "resolved_decisions cannot be preloaded at create-session; "
            "use update-existing-session"
        )
    if allow_resolved_decisions:
        if not scope_session_id:
            raise ScopeGuardError(
                "resolved_decisions require an existing Scope Session"
            )
        if "resolved_decisions" in normalized:
            normalized["resolved_decisions"] = (
                _validate_persisted_resolved_decisions(
                    raw_resolved,
                    scope_session_id=scope_session_id,
                )
            )
    _expected_write_roots(normalized)
    budget = _change_budget(normalized)
    if "change_budget" in normalized:
        missing_budget = REQUIRED_CHANGE_BUDGET_FIELDS - set(budget)
        if missing_budget:
            raise ScopeGuardError(
                "change_budget is missing required fields: "
                f"{sorted(missing_budget)}"
            )
        for field in ("expected_files", "expected_module_roots"):
            seen: set[str] = set()
            for item in _list(budget.get(field), f"change_budget.{field}"):
                path = normalize_path(
                    item, allow_directory=field == "expected_module_roots"
                )
                key = path if case_sensitive else path.casefold()
                if key in seen:
                    raise ScopeGuardError(
                        f"change_budget.{field} contains duplicate path: {path}"
                    )
                seen.add(key)
        expected_module_count = budget.get("expected_module_count")
        if (
            isinstance(expected_module_count, bool)
            or not isinstance(expected_module_count, int)
            or expected_module_count < 0
        ):
            raise ScopeGuardError(
                "change_budget.expected_module_count must be >= 0"
            )
        material_signals = _list(
            budget.get("material_expansion_signals"),
            "change_budget.material_expansion_signals",
        )
        if any(not _text(item) for item in material_signals):
            raise ScopeGuardError(
                "change_budget.material_expansion_signals "
                "must contain non-empty strings"
            )
        if len(material_signals) != len(set(material_signals)):
            raise ScopeGuardError(
                "change_budget.material_expansion_signals "
                "must not contain duplicates"
            )
    normalized.pop("case_sensitive", None)
    return normalized


def _trusted_task_state(
    repository_root: Path,
    task_interaction_id: str,
) -> dict[str, Any]:
    decision_gate = _load_decision_gate()
    state = decision_gate.get_interaction_state(
        repository_root=repository_root,
        task_interaction_id=task_interaction_id,
    )
    if state.get("task_interaction_id_bound") is not True:
        raise ScopeGuardError(
            "trusted task interaction identity is required"
        )
    return dict(state)


def _trusted_decision_binding(
    receipt: Any,
    *,
    repository_root: Path,
    task_interaction_id: str,
    scope_session_id: str,
    applies_to: Any,
) -> dict[str, Any]:
    decision_gate = _load_decision_gate()
    verified = decision_gate.validate_resolution_receipt(
        receipt,
        repository_root=repository_root,
        task_interaction_id=task_interaction_id,
    )
    if verified.get("status") != "valid":
        raise ScopeGuardError(
            "trusted Decision resolution receipt is required"
        )
    category = _text(verified.get("category"))
    allowed_fields = DECISION_CATEGORY_FIELDS.get(category)
    if not allowed_fields:
        raise ScopeGuardError(
            "Decision category cannot update Scope Contract"
        )
    normalized_applies_to = [
        _text(item) for item in _list(applies_to, "applies_to")
    ]
    if (
        not normalized_applies_to
        or any(not item for item in normalized_applies_to)
        or len(normalized_applies_to) != len(set(normalized_applies_to))
        or not set(normalized_applies_to) <= allowed_fields
    ):
        raise ScopeGuardError(
            "Decision receipt applies_to is not allowed for category"
        )
    trusted_receipt = dict(verified["resolution_receipt"])
    return {
        **{
            field: trusted_receipt[field]
            for field in (
                "decision_session_id",
                "task_interaction_id",
                "repository_identity_sha256",
                "decision_id_sha256",
                "dedupe_key_sha256",
                "selected_option_sha256",
                "interaction_index",
                "resolved_at",
                "receipt_sha256",
            )
        },
        "category": category,
        "applies_to": normalized_applies_to,
        "scope_session_id": scope_session_id,
    }


def create_session(
    repository_root: Path,
    contract: Mapping[str, Any],
    *,
    session_root: Path | None = None,
    task_interaction_id: str | None = None,
    decision_bindings: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    normalized = _normalize_scope_contract(repository_root, contract)
    if normalized.get("resolved_decisions"):
        raise ScopeGuardError(
            "resolved_decisions cannot be caller-preloaded"
        )
    scope_session_id = uuid.uuid4().hex
    runtime_bindings: dict[str, Any] = {
        "task_interaction_id": None,
        "repository_identity_sha256": None,
        "consumed_decision_receipt_sha256s": [],
    }
    bound_decisions: list[dict[str, Any]] = []
    if task_interaction_id is not None:
        task_state = _trusted_task_state(
            repository_root,
            task_interaction_id,
        )
        runtime_bindings.update(
            {
                "task_interaction_id": task_interaction_id,
                "repository_identity_sha256": task_state[
                    "repository_identity_sha256"
                ],
            }
        )
    if decision_bindings:
        if task_interaction_id is None:
            raise ScopeGuardError(
                "decision bindings require trusted task interaction identity"
            )
        for index, binding in enumerate(decision_bindings):
            if not isinstance(binding, Mapping) or set(binding) != {
                "receipt",
                "applies_to",
            }:
                raise ScopeGuardError(
                    f"decision_bindings[{index}] is invalid"
                )
            bound_decisions.append(
                _trusted_decision_binding(
                    binding.get("receipt"),
                    repository_root=repository_root,
                    task_interaction_id=task_interaction_id,
                    scope_session_id=scope_session_id,
                    applies_to=binding.get("applies_to"),
                )
            )
        receipt_hashes = [
            item["receipt_sha256"] for item in bound_decisions
        ]
        if len(receipt_hashes) != len(set(receipt_hashes)):
            raise ScopeGuardError(
                "decision_bindings reuses a resolution receipt"
            )
        runtime_bindings[
            "consumed_decision_receipt_sha256s"
        ] = receipt_hashes
        normalized["resolved_decisions"] = bound_decisions
        normalized = _normalize_scope_contract(
            repository_root,
            normalized,
            allow_resolved_decisions=True,
            scope_session_id=scope_session_id,
        )
    return git_scope.create_scope_session(
        repository_root,
        normalized,
        session_root,
        session_id=scope_session_id,
        runtime_bindings=runtime_bindings,
    )


def _session_scope_expansion_records(
    session: Mapping[str, Any],
) -> list[dict[str, Any]]:
    raw = session.get("scope_expansion_authorizations")
    if not isinstance(raw, Mapping):
        return []
    return [dict(item) for item in raw.values() if isinstance(item, Mapping)]


def _session_dirty_patch_waiver_records(
    session: Mapping[str, Any],
) -> list[dict[str, Any]]:
    raw = session.get("dirty_patch_waivers")
    if not isinstance(raw, Mapping):
        return []
    return [dict(item) for item in raw.values() if isinstance(item, Mapping)]


def _state_fingerprint(
    states: Mapping[str, Any],
    file: str,
    *,
    case_sensitive: bool,
) -> str:
    wanted = _path_key(file, case_sensitive=case_sensitive)
    for raw_path, raw_state in states.items():
        try:
            key = _path_key(raw_path, case_sensitive=case_sensitive)
        except ScopeGuardError:
            continue
        if key == wanted and isinstance(raw_state, Mapping):
            return _text(raw_state.get("fingerprint"))
    return ""


def _legacy_ignored_baseline(actual_diff: Mapping[str, Any]) -> bool:
    audit_coverage = actual_diff.get("audit_coverage")
    return bool(
        isinstance(audit_coverage, Mapping)
        and audit_coverage.get("ignored_nonvolatile")
        == "legacy_baseline_unavailable"
    )


def _legacy_ignored_block(actual_diff: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "status": "blocked",
        "reason": "ignored_baseline_unavailable",
        "actual_changed_files": list(
            actual_diff.get("actual_changed_files") or []
        ),
        "audit_coverage": dict(actual_diff.get("audit_coverage") or {}),
    }


def authorize_dirty_waiver(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    allowed_fields = {
        "file",
        "acceptance_id",
        "authorization_reference",
        "decision",
    }
    unexpected = set(request) - allowed_fields
    if unexpected:
        raise ScopeGuardError(
            f"authorize-dirty-waiver has unknown fields: {sorted(unexpected)}"
        )
    try:
        session = git_scope.load_scope_session(scope_session_id, session_root)
        contract = dict(session["scope_contract"])
        actual_diff = git_scope.calculate_actual_diff(session)
    except git_scope.GitScopeError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_session",
            "detail": str(exc),
        }
    if actual_diff.get("status") != "available":
        return dict(actual_diff)
    if _legacy_ignored_baseline(actual_diff):
        return _legacy_ignored_block(actual_diff)
    file = normalize_path(request.get("file"))
    acceptance_id = _text(request.get("acceptance_id"))
    authorization_reference = _text(request.get("authorization_reference"))
    decision = _text(request.get("decision"))
    if decision != DIRTY_PATCH_WAIVER_DECISION:
        return {
            "status": "blocked",
            "reason": "invalid_dirty_patch_waiver_decision",
            "file": file,
        }
    if not authorization_reference:
        return {
            "status": "blocked",
            "reason": "authorization_reference_required",
            "file": file,
        }
    if acceptance_id not in _acceptance_ids(contract):
        return {
            "status": "blocked",
            "reason": "unknown_acceptance_id",
            "file": file,
        }
    case_sensitive = bool(session["scope_baseline"].get("case_sensitive", True))
    key = _path_key(file, case_sensitive=case_sensitive)
    no_touch = _no_touch_entries(contract, case_sensitive=case_sensitive)
    if _matches_no_touch(file, no_touch, case_sensitive=case_sensitive):
        return {"status": "blocked", "reason": "no_touch", "file": file}
    expected_paths = list(
        _paths(
            contract,
            "expected_write_paths",
            case_sensitive=case_sensitive,
        ).values()
    )
    expected_write_roots = _expected_write_roots(contract)
    if not _initial_expected_target(
        file,
        expected_paths=expected_paths,
        expected_write_roots=expected_write_roots,
        case_sensitive=case_sensitive,
    ):
        return {
            "status": "blocked",
            "reason": "dirty_file_not_initial_expected_target",
            "file": file,
        }
    baseline_dirty = _paths(
        {
            "preexisting_dirty_files": session["scope_baseline"].get(
                "preexisting_dirty_files", []
            )
        },
        "preexisting_dirty_files",
        case_sensitive=case_sensitive,
    )
    if key not in baseline_dirty:
        return {
            "status": "blocked",
            "reason": "file_not_preexisting_dirty",
            "file": file,
        }
    authorized_dirty = _paths(
        contract,
        "authorized_dirty_files",
        case_sensitive=case_sensitive,
    )
    dirty_reasons = contract.get("authorized_dirty_file_reason")
    dirty_reason = ""
    if isinstance(dirty_reasons, Mapping):
        for raw_path, raw_reason in dirty_reasons.items():
            try:
                reason_key = _path_key(
                    raw_path, case_sensitive=case_sensitive
                )
            except ScopeGuardError:
                continue
            if reason_key == key:
                dirty_reason = _text(raw_reason)
                break
    baseline_state = session["scope_baseline"].get("file_states", {}).get(file)
    if not isinstance(baseline_state, Mapping):
        baseline_state = next(
            (
                raw_state
                for raw_path, raw_state in session["scope_baseline"]
                .get("file_states", {})
                .items()
                if _path_key(raw_path, case_sensitive=case_sensitive) == key
                and isinstance(raw_state, Mapping)
            ),
            None,
        )
    baseline_is_ignored = bool(
        isinstance(baseline_state, Mapping)
        and baseline_state.get("kind") == "ignored"
    )
    if key in authorized_dirty and not dirty_reason:
        return {
            "status": "blocked",
            "reason": "authorized_dirty_file_reason_missing",
            "file": file,
        }
    if key not in authorized_dirty and not baseline_is_ignored:
        return {
            "status": "blocked",
            "reason": "dirty_file_not_explicit_user_target",
            "file": file,
        }
    actual_keys = {
        _path_key(item, case_sensitive=case_sensitive)
        for item in actual_diff.get("actual_changed_files", [])
    }
    if key not in actual_keys:
        return {
            "status": "blocked",
            "reason": "dirty_file_has_no_current_task_change",
            "file": file,
        }
    baseline_fingerprint = _state_fingerprint(
        session["scope_baseline"].get("file_states", {}),
        file,
        case_sensitive=case_sensitive,
    )
    current_fingerprint = _state_fingerprint(
        actual_diff.get("task_changed_file_states", {}),
        file,
        case_sensitive=case_sensitive,
    )
    task_diff_sha256 = _text(actual_diff.get("task_diff_sha256"))
    if (
        not baseline_fingerprint
        or not current_fingerprint
        or not task_diff_sha256
    ):
        return {
            "status": "blocked",
            "reason": "dirty_patch_waiver_fingerprint_unavailable",
            "file": file,
        }
    record = {
        "file": file,
        "acceptance_id": acceptance_id,
        "authorization_reference": authorization_reference,
        "decision": decision,
        "baseline_fingerprint": baseline_fingerprint,
        "current_fingerprint": current_fingerprint,
        "task_diff_sha256": task_diff_sha256,
        "authorized_at": git_scope._now(),
    }
    records = session.setdefault("dirty_patch_waivers", {})
    existing = records.get(key)
    if isinstance(existing, Mapping):
        request_fields = {
            "file",
            "acceptance_id",
            "authorization_reference",
            "decision",
        }
        if any(existing.get(field) != record[field] for field in request_fields):
            return {
                "status": "blocked",
                "reason": "conflicting_dirty_patch_waiver",
                "file": file,
            }
        fingerprint_fields = {"baseline_fingerprint", "current_fingerprint"}
        if any(
            existing.get(field) != record[field]
            for field in fingerprint_fields
        ):
            return {
                "status": "blocked",
                "reason": "dirty_patch_waiver_stale",
                "file": file,
            }
        return {
            "status": "in_scope",
            "reason": "dirty_patch_waiver_already_authorized",
            **dict(existing),
        }
    records[key] = record
    git_scope.update_scope_session(session, session_root)
    return {
        "status": "in_scope",
        "reason": "dirty_patch_waiver_authorized",
        **record,
    }


def authorize_expansion(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    allowed_fields = {"file", "acceptance_id", "authorization_reference"}
    unexpected = set(request) - allowed_fields
    if unexpected:
        raise ScopeGuardError(
            f"authorize-expansion has unknown fields: {sorted(unexpected)}"
        )
    try:
        session = git_scope.load_scope_session(scope_session_id, session_root)
        contract = dict(session["scope_contract"])
        file = normalize_path(request.get("file"))
        actual_diff = git_scope.calculate_target_path_diff(session, file)
    except git_scope.GitScopeError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_session",
            "detail": str(exc),
        }
    if actual_diff.get("status") != "available":
        return dict(actual_diff)
    if _legacy_ignored_baseline(actual_diff):
        return _legacy_ignored_block(actual_diff)
    acceptance_id = _text(request.get("acceptance_id"))
    authorization_reference = _text(request.get("authorization_reference"))
    if not authorization_reference:
        return {
            "status": "blocked",
            "reason": "authorization_reference_required",
            "file": file,
        }
    acceptance_ids = _acceptance_ids(contract)
    if acceptance_id not in acceptance_ids:
        return {
            "status": "blocked",
            "reason": "unknown_acceptance_id",
            "file": file,
        }
    case_sensitive = bool(session["scope_baseline"].get("case_sensitive", True))
    key = _path_key(file, case_sensitive=case_sensitive)
    records = session.setdefault("scope_expansion_authorizations", {})
    existing = records.get(key)
    if isinstance(existing, Mapping):
        if (
            _text(existing.get("acceptance_id")) == acceptance_id
            and _text(existing.get("authorization_reference"))
            == authorization_reference
        ):
            return {
                "status": "in_scope",
                "reason": "scope_expansion_already_authorized",
                **dict(existing),
            }
        return {
            "status": "blocked",
            "reason": "conflicting_scope_expansion_authorization",
            "file": file,
        }
    expected = _paths(
        contract, "expected_write_paths", case_sensitive=case_sensitive
    )
    if key in expected:
        return {
            "status": "blocked",
            "reason": "path_is_already_in_initial_scope",
            "file": file,
        }
    no_touch = _no_touch_entries(contract, case_sensitive=case_sensitive)
    if _matches_no_touch(file, no_touch, case_sensitive=case_sensitive):
        return {"status": "blocked", "reason": "no_touch", "file": file}
    actual_keys = {
        _path_key(item, case_sensitive=case_sensitive)
        for item in actual_diff["actual_changed_files"]
    }
    if key in actual_keys:
        return {
            "status": "blocked",
            "reason": "path_already_changed_before_scope_expansion_authorization",
            "file": file,
        }
    record = {
        "file": file,
        "acceptance_id": acceptance_id,
        "authorization_reference": authorization_reference,
        "authorized_at": git_scope._now(),
        "prewrite_fingerprint": (
            actual_diff.get("current_file_states", {})
            .get(file, {})
            .get("fingerprint", "clean")
        ),
    }
    records[key] = record
    git_scope.update_scope_session(session, session_root)
    return {
        "status": "in_scope",
        "reason": "scope_expansion_authorized",
        **record,
    }


def _normalize_resolved_decision_request(
    value: Any,
    *,
    scope_session_id: str,
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ScopeGuardError("resolved_decision must be an object")
    unexpected = set(value) - RESOLVED_DECISION_REQUEST_FIELDS
    missing = RESOLVED_DECISION_REQUEST_FIELDS - set(value)
    if unexpected or missing:
        raise ScopeGuardError("resolved_decision has invalid fields")
    normalized = {
        field: _text(value.get(field))
        for field in RESOLVED_DECISION_REQUEST_FIELDS
    }
    if any(not item for item in normalized.values()):
        raise ScopeGuardError(
            "resolved_decision fields must be non-empty strings"
        )
    return {
        "decision_id": normalized["decision_id"],
        "category": normalized["category"],
        "selected_option_sha256": git_scope.sha256_value(
            normalized["selected_option"]
        ),
        "dedupe_key_sha256": git_scope.sha256_value(
            normalized["dedupe_key"]
        ),
        "authorization_reference": normalized[
            "authorization_reference"
        ],
        "scope_session_id": scope_session_id,
    }


def _contract_default(contract: Mapping[str, Any], field: str) -> Any:
    if field in {
        "acceptance",
        "expected_write_paths",
        "expected_write_roots",
        "no_touch",
        "excluded_write_paths",
        "in_scope",
        "out_of_scope",
        "constraints",
        "assumptions",
        "authorized_dirty_files",
        "authorized_scope_expansions",
        "resolved_decisions",
    }:
        return list(contract.get(field) or [])
    if field in {
        "authorized_dirty_file_reason",
        "change_budget",
    }:
        return dict(contract.get(field) or {})
    return contract.get(field)


def update_existing_session(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    """Apply a decision-bound contract revision to one existing Session."""

    if not isinstance(request, Mapping):
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
        }
    required = {
        "scope_contract_sha256",
        "updated_scope_contract",
        "resolved_decision",
    }
    if set(request) != required:
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
        }
    try:
        session = git_scope.load_scope_session(
            scope_session_id,
            session_root,
        )
    except git_scope.GitScopeError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_session",
            "detail": str(exc),
        }
    expected_hash = _text(request.get("scope_contract_sha256"))
    current_hash = _text(session.get("scope_contract_sha256"))
    if expected_hash != current_hash:
        return {
            "status": "blocked",
            "reason": "scope_contract_hash_mismatch",
            "scope_contract_sha256": current_hash,
        }
    raw_updated = request.get("updated_scope_contract")
    if not isinstance(raw_updated, Mapping):
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
        }
    current = dict(session["scope_contract"])
    case_sensitive = bool(
        session["scope_baseline"].get("case_sensitive", True)
    )
    try:
        resolved = _normalize_resolved_decision_request(
            request.get("resolved_decision"),
            scope_session_id=scope_session_id,
        )
        updated = _normalize_scope_contract(
            Path(session["repository_root"]),
            raw_updated,
            case_sensitive=case_sensitive,
            allow_resolved_decisions=True,
            scope_session_id=scope_session_id,
        )
    except ScopeGuardError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
            "detail": str(exc),
        }

    current_decisions = list(current.get("resolved_decisions") or [])
    updated_decisions = list(updated.get("resolved_decisions") or [])
    if updated_decisions != current_decisions:
        return {
            "status": "blocked",
            "reason": "resolved_decision_history_mismatch",
        }
    for existing in current_decisions:
        if (
            isinstance(existing, Mapping)
            and existing.get("dedupe_key_sha256")
            == resolved["dedupe_key_sha256"]
        ):
            comparable = dict(existing)
            comparable.pop("resolved_at", None)
            if comparable == resolved:
                return {
                    "status": "in_scope",
                    "reason": "scope_session_update_already_applied",
                    "scope_session_id": scope_session_id,
                    "scope_contract_sha256": current_hash,
                    "resolved_decision": dict(existing),
                }
            return {
                "status": "blocked",
                "reason": "conflicting_resolved_decision",
            }

    for field in (
        "primary_goal",
        "primary_output",
        "acceptance",
        "expected_write_roots",
        "no_touch",
        "constraints",
        "assumptions",
        "authorized_dirty_files",
        "authorized_dirty_file_reason",
        "authorized_scope_expansions",
    ):
        if _contract_default(updated, field) != _contract_default(
            current,
            field,
        ):
            return {
                "status": "blocked",
                "reason": "immutable_scope_contract_field_changed",
                "field": field,
            }

    current_paths = _paths(
        current,
        "expected_write_paths",
        case_sensitive=case_sensitive,
    )
    updated_paths = _paths(
        updated,
        "expected_write_paths",
        case_sensitive=case_sensitive,
    )
    removed_keys = set(current_paths) - set(updated_paths)
    if removed_keys:
        return {
            "status": "blocked",
            "reason": "existing_scope_removed",
            "files": sorted(current_paths[key] for key in removed_keys),
        }
    added_keys = set(updated_paths) - set(current_paths)
    expansion_records = session.get("scope_expansion_authorizations")
    if not isinstance(expansion_records, Mapping):
        expansion_records = {}
    for key in sorted(added_keys):
        record = expansion_records.get(key)
        if (
            not isinstance(record, Mapping)
            or _text(record.get("authorization_reference"))
            != resolved["authorization_reference"]
        ):
            return {
                "status": "blocked",
                "reason": "scope_expansion_not_authorized",
                "file": updated_paths[key],
            }

    added_files = {updated_paths[key] for key in added_keys}
    if (
        "in_scope" in current
        or "out_of_scope" in current
        or "in_scope" in updated
        or "out_of_scope" in updated
    ):
        current_in_scope = set(current.get("in_scope") or [])
        updated_in_scope = set(updated.get("in_scope") or [])
        current_out_of_scope = set(current.get("out_of_scope") or [])
        updated_out_of_scope = set(updated.get("out_of_scope") or [])
        if (
            not current_in_scope <= updated_in_scope
            or not added_files <= updated_in_scope
            or bool((updated_in_scope - current_in_scope) - added_files)
            or bool(updated_out_of_scope - current_out_of_scope)
            or bool(
                (current_out_of_scope - updated_out_of_scope)
                - added_files
            )
            or bool(added_files & updated_out_of_scope)
        ):
            return {
                "status": "blocked",
                "reason": "semantic_scope_transition_mismatch",
            }

    current_budget = _change_budget(current)
    updated_budget = _change_budget(updated)
    if current_budget and not updated_budget:
        return {
            "status": "blocked",
            "reason": "existing_change_budget_removed",
        }
    if updated_budget:
        budget_files = _paths(
            {"files": updated_budget.get("expected_files")},
            "files",
            case_sensitive=case_sensitive,
        )
        if set(budget_files) != set(updated_paths):
            return {
                "status": "blocked",
                "reason": "change_budget_expected_files_mismatch",
            }
        current_roots = set(
            _list(
                current_budget.get("expected_module_roots"),
                "change_budget.expected_module_roots",
            )
        )
        updated_roots = set(
            _list(
                updated_budget.get("expected_module_roots"),
                "change_budget.expected_module_roots",
            )
        )
        current_signals = set(
            _list(
                current_budget.get("material_expansion_signals"),
                "change_budget.material_expansion_signals",
            )
        )
        updated_signals = set(
            _list(
                updated_budget.get("material_expansion_signals"),
                "change_budget.material_expansion_signals",
            )
        )
        if (
            not current_roots <= updated_roots
            or not current_signals <= updated_signals
            or int(updated_budget.get("expected_module_count", 0))
            < int(current_budget.get("expected_module_count", 0))
        ):
            return {
                "status": "blocked",
                "reason": "change_budget_weakened",
            }

    try:
        actual_diff = git_scope.calculate_actual_diff(session)
    except git_scope.GitScopeError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_session",
            "detail": str(exc),
        }
    if actual_diff.get("status") != "available":
        return dict(actual_diff)
    actual_keys = {
        _path_key(path, case_sensitive=case_sensitive)
        for path in actual_diff.get("actual_changed_files", [])
    }
    changed_added = added_keys & actual_keys
    if changed_added:
        return {
            "status": "blocked",
            "reason": "path_already_changed_before_scope_contract_update",
            "files": sorted(updated_paths[key] for key in changed_added),
        }

    bound = {
        **resolved,
        "resolved_at": git_scope._now(),
    }
    updated["resolved_decisions"] = [*current_decisions, bound]
    try:
        updated = _normalize_scope_contract(
            Path(session["repository_root"]),
            updated,
            case_sensitive=case_sensitive,
            allow_resolved_decisions=True,
            scope_session_id=scope_session_id,
        )
        session["scope_contract"] = updated
        session["scope_contract_sha256"] = git_scope.sha256_value(updated)
        git_scope.update_scope_session(session, session_root)
    except ScopeGuardError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
            "detail": str(exc),
        }
    except git_scope.GitScopeError as exc:
        return {
            "status": "blocked",
            "reason": "scope_session_concurrent_update",
            "detail": str(exc),
        }
    return {
        "status": "in_scope",
        "reason": "scope_session_updated",
        "scope_session_id": scope_session_id,
        "previous_scope_contract_sha256": current_hash,
        "scope_contract_sha256": session["scope_contract_sha256"],
        "resolved_decision": bound,
    }


def _scope_contract_changed_fields(
    current: Mapping[str, Any],
    updated: Mapping[str, Any],
) -> list[str]:
    fields = (set(current) | set(updated)) - {"resolved_decisions"}
    return sorted(
        field
        for field in fields
        if _contract_default(current, field)
        != _contract_default(updated, field)
    )


def update_existing_session(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    """Update one v2 Scope Session from a trusted Decision receipt."""

    if not isinstance(request, Mapping):
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
        }
    allowed_request_fields = {
        "scope_contract_sha256",
        "updated_scope_contract",
        "decision_receipt",
        "path_acceptance_map",
    }
    if (
        set(request) - allowed_request_fields
        or not {
            "scope_contract_sha256",
            "updated_scope_contract",
            "decision_receipt",
        }
        <= set(request)
    ):
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
        }
    try:
        session = git_scope.load_scope_session(
            scope_session_id,
            session_root,
        )
    except git_scope.GitScopeError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_session",
            "detail": str(exc),
        }
    current_hash = _text(session.get("scope_contract_sha256"))
    if _text(request.get("scope_contract_sha256")) != current_hash:
        return {
            "status": "blocked",
            "reason": "scope_contract_hash_mismatch",
            "scope_contract_sha256": current_hash,
        }
    task_interaction_id = _text(session.get("task_interaction_id"))
    repository_identity_sha256 = _text(
        session.get("repository_identity_sha256")
    )
    if not task_interaction_id or not repository_identity_sha256:
        return {
            "status": "blocked",
            "reason": "scope_session_not_bound_to_trusted_task",
        }
    raw_updated = request.get("updated_scope_contract")
    if not isinstance(raw_updated, Mapping):
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
        }
    current = dict(session["scope_contract"])
    case_sensitive = bool(
        session["scope_baseline"].get("case_sensitive", True)
    )
    try:
        updated = _normalize_scope_contract(
            Path(session["repository_root"]),
            raw_updated,
            case_sensitive=case_sensitive,
            allow_resolved_decisions=True,
            scope_session_id=scope_session_id,
        )
    except ScopeGuardError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_contract_update",
            "detail": str(exc),
        }
    current_decisions = list(current.get("resolved_decisions") or [])
    if list(updated.get("resolved_decisions") or []) != current_decisions:
        return {
            "status": "blocked",
            "reason": "resolved_decision_history_mismatch",
        }
    changed_fields = _scope_contract_changed_fields(current, updated)
    if not changed_fields:
        return {
            "status": "blocked",
            "reason": "scope_contract_update_has_no_change",
        }
    try:
        bound = _trusted_decision_binding(
            request.get("decision_receipt"),
            repository_root=Path(session["repository_root"]),
            task_interaction_id=task_interaction_id,
            scope_session_id=scope_session_id,
            applies_to=changed_fields,
        )
    except ScopeGuardError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_decision_resolution_receipt",
            "detail": str(exc),
        }
    if (
        bound["repository_identity_sha256"]
        != repository_identity_sha256
    ):
        return {
            "status": "blocked",
            "reason": "decision_receipt_repository_mismatch",
        }
    consumed = list(
        session.get("consumed_decision_receipt_sha256s") or []
    )
    if bound["receipt_sha256"] in consumed:
        return {
            "status": "blocked",
            "reason": "decision_resolution_receipt_already_used",
        }
    try:
        actual_diff = git_scope.calculate_actual_diff(session)
    except git_scope.GitScopeError as exc:
        return {
            "status": "blocked",
            "reason": "invalid_scope_session",
            "detail": str(exc),
        }
    if actual_diff.get("status") != "available":
        return dict(actual_diff)
    if actual_diff.get("actual_changed_files"):
        return {
            "status": "blocked",
            "reason": "scope_contract_frozen_after_write",
            "changed_fields": changed_fields,
            "actual_changed_files": list(
                actual_diff.get("actual_changed_files") or []
            ),
        }
    if current.get("scope_semantics_version") != 2:
        return {
            "status": "blocked",
            "reason": "legacy_scope_contract_is_read_only",
        }
    if updated.get("scope_semantics_version") != 2:
        return {
            "status": "blocked",
            "reason": "scope_semantics_version_changed",
        }
    current_paths = _paths(
        current,
        "expected_write_paths",
        case_sensitive=case_sensitive,
    )
    updated_paths = _paths(
        updated,
        "expected_write_paths",
        case_sensitive=case_sensitive,
    )
    removed_path_keys = set(current_paths) - set(updated_paths)
    if removed_path_keys:
        return {
            "status": "blocked",
            "reason": "existing_path_scope_removed",
            "files": sorted(
                current_paths[key] for key in removed_path_keys
            ),
        }
    current_roots = _expected_write_roots(current)
    updated_roots = _expected_write_roots(updated)
    if not set(current_roots) <= set(updated_roots):
        return {
            "status": "blocked",
            "reason": "existing_path_scope_removed",
        }
    if (
        _contract_default(updated, "no_touch")
        != _contract_default(current, "no_touch")
        or _contract_default(updated, "authorized_dirty_files")
        != _contract_default(current, "authorized_dirty_files")
        or _contract_default(
            updated,
            "authorized_dirty_file_reason",
        )
        != _contract_default(
            current,
            "authorized_dirty_file_reason",
        )
        or _contract_default(
            updated,
            "authorized_scope_expansions",
        )
        != _contract_default(
            current,
            "authorized_scope_expansions",
        )
    ):
        return {
            "status": "blocked",
            "reason": "immutable_scope_contract_field_changed",
        }
    updated_budget = _change_budget(updated)
    if updated_budget:
        budget_paths = _paths(
            {"files": updated_budget.get("expected_files")},
            "files",
            case_sensitive=case_sensitive,
        )
        if set(budget_paths) != set(updated_paths):
            return {
                "status": "blocked",
                "reason": "change_budget_expected_files_mismatch",
            }
    added_keys = set(updated_paths) - set(current_paths)
    acceptance_ids = _acceptance_ids(updated)
    path_acceptance_map = request.get("path_acceptance_map")
    if path_acceptance_map is None:
        path_acceptance_map = {}
    if not isinstance(path_acceptance_map, Mapping):
        return {
            "status": "blocked",
            "reason": "invalid_path_acceptance_map",
        }
    expansion_records = session.setdefault(
        "scope_expansion_authorizations",
        {},
    )
    for key in sorted(added_keys):
        file = updated_paths[key]
        acceptance_id = _text(path_acceptance_map.get(file))
        if not acceptance_id and len(acceptance_ids) == 1:
            acceptance_id = next(iter(acceptance_ids))
        if acceptance_id not in acceptance_ids:
            return {
                "status": "blocked",
                "reason": "path_acceptance_mapping_required",
                "file": file,
            }
        if key in expansion_records:
            return {
                "status": "blocked",
                "reason": "conflicting_scope_expansion_authorization",
                "file": file,
            }
        expansion_records[key] = {
            "file": file,
            "acceptance_id": acceptance_id,
            "authorization_reference": bound["receipt_sha256"],
            "authorized_at": git_scope._now(),
            "prewrite_fingerprint": (
                actual_diff.get("current_file_states", {})
                .get(file, {})
                .get("fingerprint", "clean")
            ),
        }
    updated["resolved_decisions"] = [*current_decisions, bound]
    try:
        updated = _normalize_scope_contract(
            Path(session["repository_root"]),
            updated,
            case_sensitive=case_sensitive,
            allow_resolved_decisions=True,
            scope_session_id=scope_session_id,
        )
        session["scope_contract"] = updated
        session["scope_contract_sha256"] = git_scope.sha256_value(updated)
        session["consumed_decision_receipt_sha256s"] = [
            *consumed,
            bound["receipt_sha256"],
        ]
        git_scope.update_scope_session(session, session_root)
    except (ScopeGuardError, git_scope.GitScopeError) as exc:
        return {
            "status": "blocked",
            "reason": "scope_session_concurrent_update",
            "detail": str(exc),
        }
    return {
        "status": "in_scope",
        "reason": "scope_session_updated",
        "scope_session_id": scope_session_id,
        "previous_scope_contract_sha256": current_hash,
        "scope_contract_sha256": session["scope_contract_sha256"],
        "resolved_decision": bound,
    }


def authorize_path(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    try:
        session = git_scope.load_scope_session(scope_session_id, session_root)
        contract = dict(session["scope_contract"])
        file = normalize_path(request.get("file"))
        case_sensitive = bool(session["scope_baseline"].get("case_sensitive", True))
        key = _path_key(file, case_sensitive=case_sensitive)
        decision_expanded = any(
            _path_key(record.get("file"), case_sensitive=case_sensitive) == key
            for record in _session_scope_expansion_records(session)
        )
        actual_diff = (
            git_scope.calculate_target_path_diff(session, file)
            if decision_expanded
            else git_scope.calculate_actual_diff(session)
        )
    except git_scope.GitScopeError as exc:
        return {"status": "blocked", "reason": "invalid_scope_session", "detail": str(exc)}
    if actual_diff.get("status") != "available":
        return dict(actual_diff)
    if _legacy_ignored_baseline(actual_diff):
        return _legacy_ignored_block(actual_diff)
    actual_keys = {
        _path_key(item, case_sensitive=case_sensitive)
        for item in actual_diff["actual_changed_files"]
    }
    expected = _paths(
        contract, "expected_write_paths", case_sensitive=case_sensitive
    )
    if key in actual_keys and (
        key not in expected or decision_expanded
    ):
        return {
            "status": "blocked",
            "reason": "path_already_changed_before_authorization",
            "file": file,
        }
    payload = {
        **contract,
        "authorized_scope_expansions": [
            item["file"] for item in _session_scope_expansion_records(session)
        ],
        "scope_expansion_authorizations": _session_scope_expansion_records(
            session
        ),
        "actual_changed_files": [file],
        "claimed_changed_files": [file],
        "change_scope_map": [dict(request)],
        "preexisting_dirty_files": session["scope_baseline"][
            "preexisting_dirty_files"
        ],
        "preexisting_ignored_files": session["scope_baseline"].get(
            "ignored_files", []
        ),
        "dirty_patch_preservation": actual_diff.get("dirty_patch_preservation", {}),
        "renamed_files": actual_diff.get("renamed_files", []),
        "path_authorizations": [file],
        "case_sensitive": case_sensitive,
    }
    result = evaluate_scope_lock(
        payload,
        trusted_preexisting_ignored_files=session["scope_baseline"].get(
            "ignored_files", []
        ),
    )
    if result["status"] == "in_scope":
        session["path_authorizations"][key] = {
            "file": file,
            "acceptance_id": _text(request.get("acceptance_id")),
            "reason": _text(request.get("reason")),
            "authorization_source": _text(request.get("authorization_source")),
            "authorized_at": git_scope._now(),
            "prewrite_fingerprint": (
                actual_diff.get("current_file_states", {})
                .get(file, {})
                .get("fingerprint", "clean")
            ),
        }
        git_scope.update_scope_session(session, session_root)
    return result


def audit_diff(
    scope_session_id: str,
    *,
    claimed_changed_files: list[str],
    change_scope_map: list[Mapping[str, Any]],
    scope_contract_sha256: str = "",
    phase: str = "pre_verification",
    session_root: Path | None = None,
) -> dict[str, Any]:
    if phase not in {"pre_verification", "post_verification", "final"}:
        raise ScopeGuardError("invalid audit phase")
    try:
        session = git_scope.load_scope_session(scope_session_id, session_root)
        if (
            scope_contract_sha256
            and scope_contract_sha256 != session.get("scope_contract_sha256")
        ):
            return {
                "status": "blocked",
                "reason": "scope_contract_hash_mismatch",
            }
        actual_diff = git_scope.calculate_actual_diff(session)
    except git_scope.GitScopeError as exc:
        return {"status": "blocked", "reason": "invalid_scope_session", "detail": str(exc)}
    if actual_diff.get("status") != "available":
        return dict(actual_diff)
    contract = dict(session["scope_contract"])
    case_sensitive = bool(session["scope_baseline"].get("case_sensitive", True))
    payload = {
        **contract,
        "authorized_scope_expansions": [
            item["file"] for item in _session_scope_expansion_records(session)
        ],
        "scope_expansion_authorizations": _session_scope_expansion_records(
            session
        ),
        "dirty_patch_waivers": _session_dirty_patch_waiver_records(session),
        "baseline_file_fingerprints": {
            path: _text(state.get("fingerprint"))
            for path, state in (
                session["scope_baseline"].get("file_states", {})
            ).items()
            if isinstance(state, Mapping) and _text(state.get("fingerprint"))
        },
        "current_file_fingerprints": {
            path: _text(state.get("fingerprint"))
            for path, state in (
                actual_diff.get("task_changed_file_states", {})
            ).items()
            if isinstance(state, Mapping) and _text(state.get("fingerprint"))
        },
        "task_diff_sha256": _text(actual_diff.get("task_diff_sha256")),
        "actual_changed_files": actual_diff["actual_changed_files"],
        "claimed_changed_files": claimed_changed_files,
        "change_scope_map": change_scope_map,
        "preexisting_dirty_files": session["scope_baseline"][
            "preexisting_dirty_files"
        ],
        "preexisting_ignored_files": session["scope_baseline"].get(
            "ignored_files", []
        ),
        "dirty_patch_preservation": actual_diff.get("dirty_patch_preservation", {}),
        "renamed_files": actual_diff.get("renamed_files", []),
        "path_authorizations": [
            item["file"] for item in session["path_authorizations"].values()
        ],
        "case_sensitive": case_sensitive,
    }
    result = evaluate_scope_lock(
        payload,
        trusted_preexisting_ignored_files=session["scope_baseline"].get(
            "ignored_files", []
        ),
    )
    result.update(
        {
            "scope_session_id": scope_session_id,
            "baseline_head_sha": session["baseline_head_sha"],
            "baseline_dirty_snapshot_hash": session[
                "baseline_dirty_snapshot_hash"
            ],
            "preexisting_dirty_files": session["scope_baseline"][
                "preexisting_dirty_files"
            ],
            "preexisting_ignored_files": session["scope_baseline"].get(
                "ignored_files", []
            ),
            "scope_contract_sha256": session["scope_contract_sha256"],
            "scope_contract": contract,
            "case_sensitive": case_sensitive,
            "scope_audit_path_authorizations": list(
                session["path_authorizations"].values()
            ),
            "scope_audit_expansion_authorizations": (
                _session_scope_expansion_records(session)
            ),
            "scope_audit_dirty_patch_waivers": (
                _session_dirty_patch_waiver_records(session)
            ),
            "actual_diff": actual_diff,
            "audit_phase": phase,
        }
    )
    if _legacy_ignored_baseline(actual_diff):
        result["status"] = "blocked"
        result["reason"] = "ignored_baseline_unavailable"
    if phase in {"post_verification", "final"}:
        try:
            git_scope.close_scope_session(session, session_root)
        except git_scope.GitScopeError as exc:
            result["status"] = "blocked"
            result["reason"] = "scope_session_concurrent_close"
            result["detail"] = str(exc)
    return result


def _read_payload(args: argparse.Namespace) -> dict[str, Any]:
    if getattr(args, "input_file", None):
        with open(args.input_file, encoding="utf-8-sig") as handle:
            payload = json.load(handle)
    else:
        payload = json.loads(args.input_json)
    if not isinstance(payload, dict):
        raise ScopeGuardError("input must be a JSON object")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in (
        "evaluate",
        "create-session",
        "authorize-dirty-waiver",
        "authorize-expansion",
        "update-existing-session",
        "authorize-path",
        "audit-diff",
    ):
        command = sub.add_parser(name)
        source = command.add_mutually_exclusive_group(required=True)
        source.add_argument("--input-file")
        source.add_argument("--input-json")
        command.add_argument("--session-root")
        command.add_argument("--format", choices=("json", "text"), default="json")
        if name == "create-session":
            command.add_argument("--repository-root", required=True)
            command.add_argument("--task-interaction-id")
            command.add_argument("--decision-bindings-file")
        elif name in {
            "authorize-dirty-waiver",
            "authorize-expansion",
            "update-existing-session",
            "authorize-path",
            "audit-diff",
        }:
            command.add_argument("--scope-session-id", required=True)
    args = parser.parse_args(argv)
    try:
        payload = _read_payload(args)
        root = Path(args.session_root) if args.session_root else None
        if args.command == "evaluate":
            result = evaluate_scope_lock(payload)
        elif args.command == "create-session":
            decision_bindings = None
            if args.decision_bindings_file:
                with open(
                    args.decision_bindings_file,
                    encoding="utf-8-sig",
                ) as handle:
                    decision_bindings = json.load(handle)
                if not isinstance(decision_bindings, list):
                    raise ScopeGuardError(
                        "decision bindings input must be an array"
                    )
            result = create_session(
                Path(args.repository_root),
                payload,
                session_root=root,
                task_interaction_id=args.task_interaction_id,
                decision_bindings=decision_bindings,
            )
        elif args.command == "authorize-dirty-waiver":
            result = authorize_dirty_waiver(
                args.scope_session_id,
                payload,
                session_root=root,
            )
        elif args.command == "authorize-expansion":
            result = authorize_expansion(
                args.scope_session_id,
                payload,
                session_root=root,
            )
        elif args.command == "update-existing-session":
            result = update_existing_session(
                args.scope_session_id,
                payload,
                session_root=root,
            )
        elif args.command == "authorize-path":
            result = authorize_path(
                args.scope_session_id,
                payload,
                session_root=root,
            )
        else:
            result = audit_diff(
                args.scope_session_id,
                claimed_changed_files=list(
                    payload.get("claimed_changed_files") or []
                ),
                change_scope_map=list(payload.get("change_scope_map") or []),
                scope_contract_sha256=_text(
                    payload.get("scope_contract_sha256")
                ),
                phase=_text(payload.get("phase")) or "pre_verification",
                session_root=root,
            )
    except (
        OSError,
        json.JSONDecodeError,
        ScopeGuardError,
        git_scope.GitScopeError,
    ) as exc:
        result = {"status": "blocked", "reason": "invalid_scope_lock", "detail": str(exc)}
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
    return 0 if result.get("status") == "in_scope" else 1


if __name__ == "__main__":
    raise SystemExit(main())
