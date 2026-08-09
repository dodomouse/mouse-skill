#!/usr/bin/env python3
"""Scope drift detector backed by an authoritative Git baseline.

Expected paths are planning hints, never write ACLs.  The detector records the
workspace at task start, recomputes the final Git delta, enforces explicit
``no_touch``/repository boundaries, and classifies actual changes against the
user goal.  It never asks for dirty-file, path, or expansion authorization.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Mapping
import unicodedata


ALLOWED_REASONS = {
    "requested_change",
    "required_support",
    "test_or_verification_support",
    "generated_or_tool_output",
    "unrelated_change",
}
LEGACY_REASON_MAP = {
    "test_for_requested_behavior": "test_or_verification_support",
}


class ScopeGuardError(ValueError):
    """Raised when a scope contract is structurally unsafe."""


def _load_git_scope() -> Any:
    path = Path(__file__).resolve().with_name("git_scope.py")
    name = "wuyong_git_scope"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ScopeGuardError("cannot load Git Scope runtime")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


git_scope = _load_git_scope()


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _list(value: Any, field: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ScopeGuardError(f"{field} must be an array")
    return list(value)


def normalize_path(value: Any, *, allow_directory: bool = False) -> str:
    return git_scope.normalize_repo_path(value, allow_directory=allow_directory)


def _path_key(path: str, *, case_sensitive: bool) -> str:
    normalized = unicodedata.normalize("NFC", path)
    return normalized if case_sensitive else normalized.casefold()


def _normalize_paths(value: Any, field: str, *, case_sensitive: bool) -> list[str]:
    paths: list[str] = []
    seen: set[str] = set()
    for item in _list(value, field):
        path = normalize_path(item, allow_directory=True)
        key = _path_key(path.rstrip("/"), case_sensitive=case_sensitive)
        if key in seen:
            raise ScopeGuardError(f"{field} must not contain duplicates")
        seen.add(key)
        paths.append(path)
    return paths


def _normalize_roots(value: Any, *, case_sensitive: bool) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(_list(value, "expected_write_roots")):
        if not isinstance(item, Mapping) or set(item) != {"path", "recursive"}:
            raise ScopeGuardError(f"expected_write_roots[{index}] is invalid")
        if item.get("recursive") is not True:
            raise ScopeGuardError("expected_write_roots entries must be recursive")
        path = normalize_path(item.get("path"), allow_directory=True).rstrip("/")
        key = _path_key(path, case_sensitive=case_sensitive)
        if key in seen:
            raise ScopeGuardError("expected_write_roots must not contain duplicates")
        seen.add(key)
        result.append({"path": path, "recursive": True})
    return result


def _normalize_acceptance(value: Any) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(_list(value, "acceptance")):
        if isinstance(item, str):
            identifier = f"A{index + 1}"
            text = item.strip()
        elif isinstance(item, Mapping):
            identifier = _text(item.get("id")) or f"A{index + 1}"
            text = _text(item.get("criterion")) or _text(item.get("text")) or identifier
        else:
            raise ScopeGuardError(f"acceptance[{index}] is invalid")
        if not text or identifier in seen:
            raise ScopeGuardError("acceptance must contain unique non-empty items")
        seen.add(identifier)
        result.append({"id": identifier, "criterion": text})
    return result


def _normalize_contract(
    repository_root: Path,
    contract: Mapping[str, Any],
    *,
    case_sensitive: bool | None = None,
) -> dict[str, Any]:
    if not isinstance(contract, Mapping):
        raise ScopeGuardError("scope contract must be an object")
    goal = _text(contract.get("primary_goal"))
    if not goal:
        raise ScopeGuardError("primary_goal is required")
    sensitive = (
        git_scope.repository_case_sensitive(repository_root)
        if case_sensitive is None
        else case_sensitive
    )
    normalized: dict[str, Any] = {
        "scope_semantics_version": 3,
        "primary_goal": goal,
        "acceptance": _normalize_acceptance(contract.get("acceptance") or []),
        "expected_write_paths": _normalize_paths(
            contract.get("expected_write_paths") or [],
            "expected_write_paths",
            case_sensitive=sensitive,
        ),
        "expected_write_roots": _normalize_roots(
            contract.get("expected_write_roots") or [],
            case_sensitive=sensitive,
        ),
        "no_touch": _normalize_paths(
            contract.get("no_touch") or [], "no_touch", case_sensitive=sensitive
        ),
        "excluded_write_paths": _normalize_paths(
            contract.get("excluded_write_paths") or [],
            "excluded_write_paths",
            case_sensitive=sensitive,
        ),
    }
    for field in ("primary_output", "in_scope", "out_of_scope", "constraints", "assumptions"):
        if field == "primary_output":
            text = _text(contract.get(field))
            if text:
                normalized[field] = text
        elif field in contract:
            values = [_text(item) for item in _list(contract.get(field), field)]
            normalized[field] = [item for item in values if item]
    advisory = contract.get("advisory_metrics")
    if isinstance(advisory, Mapping):
        normalized["advisory_metrics"] = dict(advisory)
    return normalized


def _inside(path: str, root: str, *, case_sensitive: bool) -> bool:
    path_key = _path_key(path.rstrip("/"), case_sensitive=case_sensitive)
    root_key = _path_key(root.rstrip("/"), case_sensitive=case_sensitive)
    return path_key == root_key or path_key.startswith(root_key + "/")


def _matches(path: str, patterns: list[str], *, case_sensitive: bool) -> bool:
    for item in patterns:
        target = item.rstrip("/")
        # Hard-boundary entries are roots whether or not callers include a
        # cosmetic trailing slash. Exact-file entries still match themselves.
        if _inside(path, target, case_sensitive=case_sensitive):
            return True
    return False


def _mapping_by_file(value: Any, *, case_sensitive: bool) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for index, raw in enumerate(_list(value, "change_scope_map")):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(f"change_scope_map[{index}] must be an object")
        file = normalize_path(raw.get("file"))
        reason = LEGACY_REASON_MAP.get(_text(raw.get("reason")), _text(raw.get("reason")))
        if reason not in ALLOWED_REASONS:
            raise ScopeGuardError(f"change_scope_map[{index}] has invalid reason")
        rationale = _text(raw.get("rationale")) or _text(raw.get("reference"))
        if reason == "required_support" and not rationale:
            raise ScopeGuardError(
                f"change_scope_map[{index}] required_support needs a final-audit rationale"
            )
        key = _path_key(file, case_sensitive=case_sensitive)
        if key in result:
            raise ScopeGuardError(f"duplicate change_scope_map entry: {file}")
        entry = {
            "file": file,
            "reason": reason,
            "rationale": rationale,
            "mapping_source": "final_audit",
        }
        acceptance_id = _text(raw.get("acceptance_id"))
        if acceptance_id:
            entry["acceptance_id"] = acceptance_id
        result[key] = entry
    return result


def _looks_like_test(path: str) -> bool:
    lowered = path.casefold()
    parts = PurePathParts(lowered)
    return (
        "test" in parts
        or "tests" in parts
        or lowered.startswith("test/")
        or lowered.endswith(("_test.py", ".test.js", ".test.ts", ".spec.js", ".spec.ts"))
    )


def PurePathParts(path: str) -> set[str]:
    return set(part for part in path.replace("\\", "/").split("/") if part)


def _looks_generated(path: str) -> bool:
    lowered = path.casefold()
    parts = PurePathParts(lowered)
    return bool(parts & {"generated", "snapshots", "__snapshots__", "golden"}) or lowered.endswith(
        (".snap", ".generated.json", ".generated.ts", ".generated.py")
    )


def _classify(
    file: str,
    *,
    contract: Mapping[str, Any],
    mapping: Mapping[str, Mapping[str, Any]],
    case_sensitive: bool,
) -> dict[str, Any]:
    key = _path_key(file, case_sensitive=case_sensitive)
    explicit = mapping.get(key)
    if explicit is not None:
        return dict(explicit)
    expected = contract.get("expected_write_paths") or []
    if any(
        _path_key(file, case_sensitive=case_sensitive)
        == _path_key(item.rstrip("/"), case_sensitive=case_sensitive)
        for item in expected
    ):
        reason = "requested_change"
    elif _looks_like_test(file):
        reason = "test_or_verification_support"
    elif _looks_generated(file):
        reason = "generated_or_tool_output"
    else:
        reason = "unrelated_change"
    return {
        "file": file,
        "reason": reason,
        "rationale": (
            "deterministic file category from final authoritative Git diff"
            if reason != "unrelated_change"
            else "no explicit final-audit rationale maps this source/configuration change to the user goal"
        ),
        "mapping_source": "automatic_final_audit",
    }


def evaluate_scope_lock(
    payload: Mapping[str, Any],
    *,
    trusted_preexisting_ignored_files: list[str] | None = None,
) -> dict[str, Any]:
    del trusted_preexisting_ignored_files
    if not isinstance(payload, Mapping):
        raise ScopeGuardError("scope lock must be an object")
    case_sensitive = payload.get("case_sensitive", True) is not False
    repository = Path(_text(payload.get("repository_root")) or ".")
    contract = _normalize_contract(repository, payload, case_sensitive=case_sensitive)
    actual = _normalize_paths(
        payload.get("actual_changed_files") or [],
        "actual_changed_files",
        case_sensitive=case_sensitive,
    )
    claims = _normalize_paths(
        payload.get("claimed_changed_files") or [],
        "claimed_changed_files",
        case_sensitive=case_sensitive,
    )
    actual_by_key = {_path_key(item, case_sensitive=case_sensitive): item for item in actual}
    claim_by_key = {_path_key(item, case_sensitive=case_sensitive): item for item in claims}
    mapping = _mapping_by_file(payload.get("change_scope_map") or [], case_sensitive=case_sensitive)
    final_map = [
        _classify(
            file,
            contract=contract,
            mapping=mapping,
            case_sensitive=case_sensitive,
        )
        for file in actual
    ]
    no_touch_files = [
        file
        for file in actual
        if _matches(file, contract["no_touch"], case_sensitive=case_sensitive)
    ]
    excluded_files = [
        file
        for file in actual
        if _matches(file, contract["excluded_write_paths"], case_sensitive=case_sensitive)
    ]
    unrelated = [item["file"] for item in final_map if item["reason"] == "unrelated_change"]
    blocked = sorted(set(no_touch_files + excluded_files + unrelated))
    unreported = sorted(actual_by_key[key] for key in actual_by_key.keys() - claim_by_key.keys())
    overclaimed = sorted(claim_by_key[key] for key in claim_by_key.keys() - actual_by_key.keys())
    status = "blocked" if blocked else "in_scope"
    reason = ""
    if no_touch_files:
        reason = "no_touch_violation"
    elif excluded_files:
        reason = "explicit_excluded_path_violation"
    elif unrelated:
        reason = "unrelated_change"
    return {
        "status": status,
        "reason": reason,
        "actual_changed_files": actual,
        "changed_file_count": len(actual),
        "change_scope_map": final_map,
        "blocked_files": blocked,
        "no_touch_files": sorted(no_touch_files),
        "out_of_scope_files": sorted(unrelated),
        "unrelated_change_files": sorted(unrelated),
        "in_scope_files": sorted(set(actual) - set(blocked)),
        "claimed_changed_files": claims,
        "changed_file_claim_matches": not unreported and not overclaimed,
        "unreported_actual_files": unreported,
        "claimed_but_unchanged_files": overclaimed,
        "claim_mismatch_is_diagnostic": True,
        "unmapped_changed_files": [],
        "case_sensitive": case_sensitive,
    }


def create_session(
    repository_root: Path,
    contract: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    repository = git_scope.repository_root(repository_root)
    case_sensitive = git_scope.repository_case_sensitive(
        repository, root_is_verified=True
    )
    normalized = _normalize_contract(
        repository, contract, case_sensitive=case_sensitive
    )
    return git_scope.create_scope_session(
        repository,
        normalized,
        session_root,
        repository_verified=True,
        case_sensitive=case_sensitive,
    )


def update_session(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    """Update task expectations as repository facts become clearer."""
    session = git_scope.load_scope_session(scope_session_id, session_root)
    raw_contract = request.get("updated_scope_contract", request)
    if not isinstance(raw_contract, Mapping):
        raise ScopeGuardError("updated scope contract must be an object")
    normalized = _normalize_contract(Path(session["repository_root"]), raw_contract)
    reconciled_branch = _text(request.get("reconciled_baseline_branch"))
    session["scope_contract"] = normalized
    session["scope_contract_sha256"] = git_scope.sha256_value(normalized)
    git_scope.update_scope_session(
        session,
        session_root,
        reconciled_baseline_branch=reconciled_branch,
    )
    persisted = git_scope.load_scope_session(scope_session_id, session_root)
    return {
        "status": "scope_session_updated",
        "scope_session_id": scope_session_id,
        "scope_contract": normalized,
        "scope_contract_sha256": git_scope.sha256_value(normalized),
        "baseline_branch": persisted.get("baseline_branch", ""),
        "baseline_branch_reconciled": bool(reconciled_branch),
    }


def register_active_writes(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    """Register concrete active writes for deterministic path serialization."""

    raw_paths = request.get("write_paths", request.get("paths", []))
    paths = _normalize_paths(raw_paths, "write_paths", case_sensitive=True)
    return git_scope.register_active_write_paths(
        scope_session_id,
        paths,
        session_root,
        owner_identity=_text(request.get("owner_identity")) or None,
        lease_seconds=request.get("lease_seconds"),
    )


def unregister_active_writes(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    """Release the caller's bounded active-write lease."""

    return git_scope.unregister_active_write_paths(
        scope_session_id,
        session_root,
        owner_identity=_text(request.get("owner_identity")) or None,
    )


def audit_diff(
    scope_session_id: str,
    *,
    claimed_changed_files: list[str] | None = None,
    change_scope_map: list[Mapping[str, Any]] | None = None,
    scope_contract_sha256: str = "",
    phase: str = "pre_verification",
    session_root: Path | None = None,
) -> dict[str, Any]:
    session = git_scope.load_scope_session(scope_session_id, session_root)
    actual_diff = git_scope.calculate_actual_diff(session)
    return _build_scope_audit(
        session,
        actual_diff,
        claimed_changed_files=claimed_changed_files,
        change_scope_map=change_scope_map,
        scope_contract_sha256=scope_contract_sha256,
        phase=phase,
        session_root=session_root,
    )


def reclassify_audit(
    scope_session_id: str,
    prior_audit: Mapping[str, Any],
    *,
    claimed_changed_files: list[str] | None = None,
    change_scope_map: list[Mapping[str, Any]] | None = None,
    scope_contract_sha256: str = "",
    phase: str = "pre_verification",
    session_root: Path | None = None,
) -> dict[str, Any]:
    """Reclassify one canonical observation without sampling Git again."""

    session = git_scope.load_scope_session(scope_session_id, session_root)
    if prior_audit.get("scope_session_id") != scope_session_id:
        raise ScopeGuardError("prior audit Scope Session identity mismatch")
    if prior_audit.get("scope_contract_sha256") != session.get("scope_contract_sha256"):
        raise ScopeGuardError("prior audit Scope contract mismatch")
    actual_diff = prior_audit.get("actual_diff")
    if not isinstance(actual_diff, Mapping):
        raise ScopeGuardError("prior audit actual diff is missing")
    task_diff_sha256 = str(actual_diff.get("task_diff_sha256") or "")
    if not task_diff_sha256 or task_diff_sha256 != prior_audit.get("task_diff_sha256"):
        raise ScopeGuardError("prior audit diff identity mismatch")
    return _build_scope_audit(
        session,
        actual_diff,
        claimed_changed_files=claimed_changed_files,
        change_scope_map=change_scope_map,
        scope_contract_sha256=scope_contract_sha256,
        phase=phase,
        session_root=session_root,
    )


def _build_scope_audit(
    session: Mapping[str, Any],
    actual_diff: Mapping[str, Any],
    *,
    claimed_changed_files: list[str] | None,
    change_scope_map: list[Mapping[str, Any]] | None,
    scope_contract_sha256: str,
    phase: str,
    session_root: Path | None,
) -> dict[str, Any]:
    contract = dict(session["scope_contract"])
    payload = {
        **contract,
        "repository_root": session["repository_root"],
        "case_sensitive": session["scope_baseline"].get("case_sensitive", True),
        "actual_changed_files": actual_diff.get("actual_changed_files", []),
        "claimed_changed_files": claimed_changed_files or [],
        "change_scope_map": change_scope_map or [],
    }
    result = evaluate_scope_lock(payload)
    result.update(
        {
            "scope_session_id": session["scope_session_id"],
            "scope_contract": contract,
            "scope_contract_sha256": session["scope_contract_sha256"],
            "provided_scope_contract_sha256": scope_contract_sha256,
            "scope_contract_hash_matches": not scope_contract_sha256 or scope_contract_sha256 == session["scope_contract_sha256"],
            "baseline_head_sha": session["baseline_head_sha"],
            "baseline_dirty_snapshot_hash": session["baseline_dirty_snapshot_hash"],
            "preexisting_dirty_files": actual_diff.get("preexisting_dirty_files", []),
            "preexisting_ignored_files": actual_diff.get("preexisting_ignored_files", []),
            "baseline_file_states": actual_diff.get("baseline_file_states", {}),
            "task_changed_files": actual_diff.get("actual_changed_files", []),
            "actual_diff": actual_diff,
            "task_diff_sha256": actual_diff.get("task_diff_sha256", ""),
            "audit_phase": phase,
            "head_reconciled": actual_diff.get("head_reconciled", False),
            "head_reconciliation": actual_diff.get("head_reconciliation", "not_needed"),
        }
    )
    if actual_diff.get("head_reconciliation") in {
        "branch_changed",
        "divergent_history",
        "legacy_branch_unknown",
    }:
        retained_map = [
            item
            for item in result.get("change_scope_map", [])
            if item.get("mapping_source") != "automatic_final_audit"
        ]
        retained_files = {item.get("file") for item in retained_map}
        suspicious_files = [
            item
            for item in result.get("actual_changed_files", [])
            if item not in retained_files
        ]
        result.update(
            {
                "status": "unverified",
                "reason": "workspace_drift_requires_reconciliation",
                "workspace_drift_suspicious": True,
                "automatic_support_classification_allowed": False,
                "reconciliation_required": True,
                "change_scope_map": retained_map,
                "suspicious_changed_files": suspicious_files,
                "unmapped_changed_files": suspicious_files,
            }
        )
    if phase == "final" and result.get("status") == "in_scope":
        git_scope.close_scope_session(dict(session), session_root)
        result["session_closed"] = True
    elif phase == "final":
        result["session_closed"] = False
    return result


def _read_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.input_file:
        value = json.loads(Path(args.input_file).read_text(encoding="utf-8"))
    else:
        value = json.loads(args.input_json)
    if not isinstance(value, dict):
        raise ScopeGuardError("input must be an object")
    return value


def _add_input(parser: argparse.ArgumentParser) -> None:
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input-file")
    source.add_argument("--input-json")
    parser.add_argument("--session-root")
    parser.add_argument("--format", choices=("json", "text"), default="json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Record a Git baseline and audit final task scope drift."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    evaluate_parser = subparsers.add_parser("evaluate")
    _add_input(evaluate_parser)
    create_parser = subparsers.add_parser("create-session")
    _add_input(create_parser)
    create_parser.add_argument("--repository-root", required=True)
    update_parser = subparsers.add_parser("update-session")
    _add_input(update_parser)
    update_parser.add_argument("--scope-session-id", required=True)
    writes_parser = subparsers.add_parser("register-active-writes")
    _add_input(writes_parser)
    writes_parser.add_argument("--scope-session-id", required=True)
    release_parser = subparsers.add_parser("unregister-active-writes")
    _add_input(release_parser)
    release_parser.add_argument("--scope-session-id", required=True)
    audit_parser = subparsers.add_parser("audit-diff")
    _add_input(audit_parser)
    audit_parser.add_argument("--scope-session-id", required=True)
    args = parser.parse_args(argv)
    try:
        payload = _read_payload(args)
        root = Path(args.session_root) if args.session_root else None
        if args.command == "evaluate":
            result = evaluate_scope_lock(payload)
        elif args.command == "create-session":
            result = create_session(Path(args.repository_root), payload, session_root=root)
        elif args.command == "update-session":
            result = update_session(args.scope_session_id, payload, session_root=root)
        elif args.command == "register-active-writes":
            result = register_active_writes(args.scope_session_id, payload, session_root=root)
        elif args.command == "unregister-active-writes":
            result = unregister_active_writes(args.scope_session_id, payload, session_root=root)
        else:
            result = audit_diff(
                args.scope_session_id,
                claimed_changed_files=payload.get("claimed_changed_files") or [],
                change_scope_map=payload.get("change_scope_map") or [],
                scope_contract_sha256=_text(payload.get("scope_contract_sha256")),
                phase=_text(payload.get("phase")) or "pre_verification",
                session_root=root,
            )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"status": "blocked", "reason": "invalid_scope_lock", "detail": str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.format == "json" else None))
    return 0 if result.get("status") in {
        "in_scope",
        "scope_session_updated",
        "write_set_registered",
        "write_set_released",
        "active",
    } or result.get("scope_baseline_status") == "available" else 2


if __name__ == "__main__":
    raise SystemExit(main())
