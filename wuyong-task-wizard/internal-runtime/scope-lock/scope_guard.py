#!/usr/bin/env python3
"""Deterministic Changed File scope audit for wuyong-task-wizard."""

from __future__ import annotations

import argparse
import json
from pathlib import PurePosixPath
from typing import Any, Mapping


ALLOWED_REASONS = {
    "requested_change",
    "required_support",
    "test_for_requested_behavior",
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
FINAL_STATUSES = {
    "in_scope",
    "scope_expansion_required",
    "out_of_scope",
    "blocked",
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
    "release",
    "releases",
}
STATUS_PRIORITY = {
    "in_scope": 0,
    "out_of_scope": 1,
    "scope_expansion_required": 2,
    "blocked": 3,
}


class ScopeGuardError(ValueError):
    """Raised for a malformed Scope Lock contract."""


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


def normalize_path(value: Any) -> str:
    raw = _text(value).replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    if not raw:
        raise ScopeGuardError("path must be a non-empty string")
    if "\x00" in raw:
        raise ScopeGuardError("path must not contain NUL")
    drive = ""
    remainder = raw
    if len(raw) >= 2 and raw[1] == ":":
        drive = raw[:2].casefold()
        remainder = raw[2:]
    absolute = remainder.startswith("/")
    parts: list[str] = []
    for part in remainder.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            if not parts:
                raise ScopeGuardError(f"path escapes its root: {raw}")
            parts.pop()
            continue
        parts.append(part)
    if not parts:
        raise ScopeGuardError(f"path has no file component: {raw}")
    prefix = f"{drive}/" if drive else ("/" if absolute else "")
    return prefix + "/".join(parts)


def path_key(value: Any) -> str:
    return normalize_path(value).casefold()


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


def _path_set(payload: Mapping[str, Any], field: str) -> set[str]:
    return {path_key(item) for item in _list(payload.get(field), field)}


def _scope_map(payload: Mapping[str, Any]) -> tuple[dict[str, dict[str, str]], set[str]]:
    records: dict[str, dict[str, str]] = {}
    duplicates: set[str] = set()
    for index, raw in enumerate(
        _list(payload.get("change_scope_map"), "change_scope_map"), start=1
    ):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(f"change_scope_map[{index}] must be an object")
        unexpected = set(raw) - {"file", "acceptance_id", "reason"}
        if unexpected:
            raise ScopeGuardError(
                f"change_scope_map[{index}] has unknown fields: {sorted(unexpected)}"
            )
        file = normalize_path(raw.get("file"))
        record = {
            "file": file,
            "acceptance_id": _text(raw.get("acceptance_id")),
            "reason": _text(raw.get("reason")),
        }
        key = path_key(file)
        if key in records:
            duplicates.add(key)
        else:
            records[key] = record
    return records, duplicates


def _material_path(path: str) -> bool:
    normalized = normalize_path(path)
    folded = normalized.casefold()
    pure = PurePosixPath(folded)
    if pure.name in MATERIAL_PATH_NAMES:
        return True
    joined = "/".join(pure.parts)
    if any(
        joined == part or joined.startswith(f"{part}/") or f"/{part}/" in f"/{joined}/"
        for part in MATERIAL_PATH_PARTS
    ):
        return True
    if pure.suffix.casefold() == ".sql" and any(
        token in pure.name for token in ("migration", "schema")
    ):
        return True
    return False


def _material_signals(payload: Mapping[str, Any]) -> list[str]:
    budget = payload.get("change_budget")
    if budget is None:
        return []
    if not isinstance(budget, Mapping):
        raise ScopeGuardError("change_budget must be an object")
    signals = _list(
        budget.get("material_expansion_signals"), "change_budget.material_expansion_signals"
    )
    return [str(item).strip() for item in signals if str(item).strip()]


def _result_for_file(
    file: str,
    *,
    acceptance_ids: set[str],
    expected: set[str],
    no_touch: set[str],
    dirty: set[str],
    scope_map: Mapping[str, dict[str, str]],
    duplicate_maps: set[str],
    material_signals: list[str],
) -> dict[str, Any]:
    key = path_key(file)
    base = {"file": normalize_path(file)}
    if key in no_touch:
        return {**base, "status": "blocked", "reason": "no_touch"}
    if key in dirty:
        return {
            **base,
            "status": "blocked",
            "reason": "unauthorized_preexisting_dirty_file",
        }
    mapping = scope_map.get(key)
    if mapping is None:
        return {**base, "status": "out_of_scope", "reason": "missing_acceptance_mapping"}
    if key in duplicate_maps:
        return {**base, "status": "out_of_scope", "reason": "duplicate_scope_mapping"}
    acceptance_id = mapping["acceptance_id"]
    reason = mapping["reason"]
    mapped = {
        **base,
        "acceptance_id": acceptance_id,
        "change_reason": reason,
    }
    if not acceptance_id or acceptance_id not in acceptance_ids:
        return {**mapped, "status": "out_of_scope", "reason": "unknown_acceptance_id"}
    if reason not in ALLOWED_REASONS:
        return {**mapped, "status": "out_of_scope", "reason": "disallowed_change_reason"}
    if key in expected:
        return {**mapped, "status": "in_scope", "reason": "expected_write_path"}
    if reason != "required_support":
        return {
            **mapped,
            "status": "scope_expansion_required",
            "reason": "unexpected_requested_or_test_path",
        }
    if material_signals or _material_path(file):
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
        "reason": "non_material_required_support_expansion",
        "scope_expansion": {
            "file": normalize_path(file),
            "acceptance_id": acceptance_id,
            "reason": "direct causal support outside initial expected paths",
            "classification": "required_support",
        },
    }


def evaluate_scope_lock(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate every Changed File against a lightweight Scope Lock."""

    if not isinstance(payload, Mapping):
        raise ScopeGuardError("scope lock must be an object")
    acceptance_ids = _acceptance_ids(payload)
    expected = _path_set(payload, "expected_write_paths")
    no_touch = _path_set(payload, "no_touch")
    dirty = _path_set(payload, "preexisting_dirty_files")
    changed = [
        normalize_path(item) for item in _list(payload.get("changed_files"), "changed_files")
    ]
    if len({path_key(item) for item in changed}) != len(changed):
        raise ScopeGuardError("changed_files must not contain duplicates")
    scope_map, duplicate_maps = _scope_map(payload)
    signals = _material_signals(payload)
    rows = [
        _result_for_file(
            file,
            acceptance_ids=acceptance_ids,
            expected=expected,
            no_touch=no_touch,
            dirty=dirty,
            scope_map=scope_map,
            duplicate_maps=duplicate_maps,
            material_signals=signals,
        )
        for file in changed
    ]
    status = max(
        (str(row["status"]) for row in rows),
        key=lambda item: STATUS_PRIORITY[item],
        default="in_scope",
    )
    by_status = {
        candidate: [
            str(row["file"]) for row in rows if row["status"] == candidate
        ]
        for candidate in FINAL_STATUSES
    }
    expansions = [
        row["scope_expansion"] for row in rows if "scope_expansion" in row
    ]
    unmapped = [
        str(row["file"])
        for row in rows
        if row.get("reason") == "missing_acceptance_mapping"
    ]
    return {
        "status": status,
        "changed_file_count": len(changed),
        "file_results": rows,
        "in_scope_files": by_status["in_scope"],
        "scope_expansion_required_files": by_status["scope_expansion_required"],
        "out_of_scope_files": by_status["out_of_scope"],
        "blocked_files": by_status["blocked"],
        "unmapped_changed_files": unmapped,
        "scope_expansions": expansions,
        "allowed_reasons": sorted(ALLOWED_REASONS),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input-file")
    source.add_argument("--input-json")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args(argv)
    try:
        if args.input_file:
            with open(args.input_file, encoding="utf-8-sig") as handle:
                payload = json.load(handle)
        else:
            payload = json.loads(args.input_json)
        result = evaluate_scope_lock(payload)
    except (OSError, json.JSONDecodeError, ScopeGuardError) as exc:
        result = {"status": "blocked", "reason": "invalid_scope_lock", "detail": str(exc)}
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
    return 0 if result.get("status") == "in_scope" else 1


if __name__ == "__main__":
    raise SystemExit(main())
