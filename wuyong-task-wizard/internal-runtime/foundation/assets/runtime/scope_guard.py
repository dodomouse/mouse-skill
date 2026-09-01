#!/usr/bin/env python3
"""Scope drift detector backed by an authoritative workspace baseline.

Expected paths are planning hints, never write ACLs.  The detector records the
workspace at task start, recomputes the final Git/filesystem delta, enforces explicit
``no_touch``/repository boundaries, and classifies actual changes against the
user goal.  It never asks for dirty-file, path, or expansion authorization.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import re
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
SUPPORT_EVIDENCE_KINDS = {
    "code_reference",
    "compiler_error",
    "test_failure",
    "runtime_trace",
    "schema_dependency",
    "graph_edge",
    "generated_dependency",
}
COMMAND_EVIDENCE_KINDS = {"compiler_error", "test_failure", "runtime_trace"}
LIVE_SOURCE_EVIDENCE_KINDS = {
    "code_reference",
    "schema_dependency",
    "generated_dependency",
}
SHA256_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
CODE_MAP_GENERATORS = {
    "wuyong-code-map/project-scan",
    "wuyong-code-map/development-diff",
}
BUSINESS_MAP_GENERATORS = {
    "wuyong-business-map/bootstrap",
    "wuyong-business-map/knowledge-lifecycle",
}
BUSINESS_MAP_FIXED_ARTIFACTS = {
    "kb-config.yml",
    "README.md",
    "CHANGELOG.md",
    "sources/source-registry.yml",
    "graph/claim-source-map.jsonl",
    "graph/ontology.yml",
    "graph/nodes.jsonl",
    "graph/edges.jsonl",
    "graph/graph-manifest.json",
    "index/claims.md",
    "index/sources.md",
    "index/verification-gaps.md",
    "index/conflicts.md",
    "index/todo-or-questions.md",
    "index/knowledge-pages.md",
    "index/knowledge-coverage.json",
}
SOURCE_SPAN_PATTERN = re.compile(
    r"^(?P<path>.+?)(?:#L|:)(?P<start>[1-9][0-9]*)(?:-L?(?P<end>[1-9][0-9]*))?$"
)
CODE_REFERENCE_RELATIONS = {
    "calls",
    "imports",
    "inherits",
    "implements",
    "references",
    "reads",
    "writes",
    "uses",
    "includes",
    "schema_ref",
    "generated_from",
    "declares",
}


class ScopeGuardError(ValueError):
    """Raised when a scope contract is structurally unsafe."""


TRUSTED_SCOPE_PRECLOSE_RECEIPT_SCHEMA = "wuyong-scope-preclose-receipt/v1"
VERIFICATION_THEN_SCOPE_CLOSE_PROTOCOL = "verification_then_scope_close/v1"
MAX_LIVE_TRUSTED_SCOPE_PRECLOSE_RECEIPTS = 1024
SCOPE_SESSION_STALE_AFTER_SECONDS = 24 * 60 * 60


@dataclass(frozen=True, slots=True)
class TrustedScopePrecloseReceipt:
    """Opaque same-process proof that Verification is ready for Scope close."""

    schema_version: str
    completion_protocol: str
    phase: str
    scope_session_id: str
    scope_contract_sha256: str
    repository_identity_sha256: str
    task_kernel_sha256: str
    final_task_diff_sha256: str
    verification_context_sha256: str
    acceptance_sha256: str
    acceptance_result_sha256: str
    gate_result_sha256: str
    verification_status: str
    completion_result: str
    issued_at: str
    receipt_sha256: str


_ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS: dict[
    int, tuple[TrustedScopePrecloseReceipt, tuple[str, ...]]
] = {}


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


def _raw_sha256(value: Any) -> bool:
    text = _text(value)
    return bool(re.fullmatch(r"[0-9a-f]{64}", text))


def _scope_preclose_receipt_material(
    receipt: TrustedScopePrecloseReceipt,
) -> dict[str, str]:
    return {
        "schema_version": receipt.schema_version,
        "completion_protocol": receipt.completion_protocol,
        "phase": receipt.phase,
        "scope_session_id": receipt.scope_session_id,
        "scope_contract_sha256": receipt.scope_contract_sha256,
        "repository_identity_sha256": receipt.repository_identity_sha256,
        "task_kernel_sha256": receipt.task_kernel_sha256,
        "final_task_diff_sha256": receipt.final_task_diff_sha256,
        "verification_context_sha256": receipt.verification_context_sha256,
        "acceptance_sha256": receipt.acceptance_sha256,
        "acceptance_result_sha256": receipt.acceptance_result_sha256,
        "gate_result_sha256": receipt.gate_result_sha256,
        "verification_status": receipt.verification_status,
        "completion_result": receipt.completion_result,
        "issued_at": receipt.issued_at,
    }


def _scope_preclose_receipt_snapshot(
    receipt: TrustedScopePrecloseReceipt,
) -> tuple[str, ...]:
    material = _scope_preclose_receipt_material(receipt)
    return tuple(material[key] for key in sorted(material)) + (
        receipt.receipt_sha256,
    )


def _trusted_scope_preclose_receipt_problems(value: Any) -> list[str]:
    if type(value) is not TrustedScopePrecloseReceipt:
        return ["trusted Verification pre-close receipt is missing"]
    receipt = value
    problems: list[str] = []
    issued = _ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS.get(id(receipt))
    if issued is None or issued[0] is not receipt:
        problems.append("completion receipt was not issued by this runtime process")
    elif issued[1] != _scope_preclose_receipt_snapshot(receipt):
        problems.append("pre-close receipt changed after runtime issuance")
    if receipt.schema_version != TRUSTED_SCOPE_PRECLOSE_RECEIPT_SCHEMA:
        problems.append("pre-close receipt schema is invalid")
    if receipt.completion_protocol != VERIFICATION_THEN_SCOPE_CLOSE_PROTOCOL:
        problems.append("pre-close completion protocol is invalid")
    if receipt.phase != "pre_close":
        problems.append("pre-close receipt phase is invalid")
    if not re.fullmatch(r"[0-9a-f]{32}", receipt.scope_session_id):
        problems.append("completion receipt Scope session is invalid")
    for field in (
        "scope_contract_sha256",
        "repository_identity_sha256",
        "final_task_diff_sha256",
        "verification_context_sha256",
        "acceptance_sha256",
        "acceptance_result_sha256",
        "gate_result_sha256",
        "receipt_sha256",
    ):
        if not _raw_sha256(getattr(receipt, field)):
            problems.append(f"completion receipt {field} is invalid")
    if not SHA256_PATTERN.fullmatch(receipt.task_kernel_sha256):
        problems.append("completion receipt task kernel is invalid")
    if receipt.verification_status != "pass":
        problems.append("completion receipt Verification status is not pass")
    if not receipt.completion_result:
        problems.append("completion receipt result is missing")
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z",
        receipt.issued_at,
    ):
        problems.append("completion receipt timestamp is invalid")
    expected = git_scope.sha256_value(_scope_preclose_receipt_material(receipt))
    if receipt.receipt_sha256 != expected:
        problems.append("completion receipt digest mismatch")
    return problems


def _issue_trusted_scope_preclose_receipt(
    trusted_gate_result_receipt: Any,
    final_scope_audit: Mapping[str, Any],
    *,
    completion_result: str,
) -> TrustedScopePrecloseReceipt:
    """Issue non-serializable readiness authority used by Verification Runtime.

    This private factory deliberately has no CLI/JSON projection.  It binds the
    already evaluated Gate PASS to one live Scope session and one final Git diff.
    """

    if not isinstance(final_scope_audit, Mapping):
        raise ScopeGuardError("trusted Verification completion inputs are invalid")
    gate_module = sys.modules.get("wuyong_verification_gate")
    gate_consumer = getattr(
        gate_module, "_consume_trusted_scope_completion_gate_result", None
    )
    if not callable(gate_consumer):
        raise ScopeGuardError("trusted Verification Gate authority is unavailable")
    gate_result, gate_authority_problems = gate_consumer(
        trusted_gate_result_receipt
    )
    if gate_authority_problems:
        raise ScopeGuardError(str(gate_authority_problems[0]))
    if not isinstance(gate_result, Mapping):
        raise ScopeGuardError("trusted Verification Gate result is missing")
    if (
        gate_result.get("completion_decision") != "pass"
        or gate_result.get("verification_status") != "pass"
        or final_scope_audit.get("status") != "in_scope"
    ):
        raise ScopeGuardError("trusted Verification completion requires PASS")
    contract = final_scope_audit.get("scope_contract")
    if not isinstance(contract, Mapping):
        raise ScopeGuardError("trusted Verification completion Scope contract is missing")
    kernel = contract.get("task_scope_kernel")
    if not isinstance(kernel, Mapping):
        raise ScopeGuardError("trusted Verification completion task kernel is missing")
    matrix = gate_result.get("acceptance_matrix")
    if not isinstance(matrix, list) or not matrix:
        raise ScopeGuardError("trusted Verification completion acceptance is missing")
    acceptance: list[dict[str, str]] = []
    for row in matrix:
        if not isinstance(row, Mapping) or row.get("status") != "pass":
            raise ScopeGuardError("trusted Verification completion acceptance did not pass")
        identifier = _text(row.get("id"))
        criterion = _text(row.get("criterion"))
        if not identifier or not criterion:
            raise ScopeGuardError("trusted Verification completion acceptance is invalid")
        acceptance.append({"id": identifier, "criterion": criterion})
    canonical_acceptance = sorted(
        [dict(item) for item in kernel.get("user_acceptance") or []],
        key=lambda item: item.get("id", ""),
    )
    if sorted(acceptance, key=lambda item: item["id"]) != canonical_acceptance:
        raise ScopeGuardError(
            "trusted Verification completion acceptance does not match Scope"
        )
    material = {
        "schema_version": TRUSTED_SCOPE_PRECLOSE_RECEIPT_SCHEMA,
        "completion_protocol": VERIFICATION_THEN_SCOPE_CLOSE_PROTOCOL,
        "phase": "pre_close",
        "scope_session_id": _text(final_scope_audit.get("scope_session_id")),
        "scope_contract_sha256": _text(
            final_scope_audit.get("scope_contract_sha256")
        ),
        "repository_identity_sha256": _text(
            final_scope_audit.get("repository_identity_sha256")
        ),
        "task_kernel_sha256": _text(kernel.get("kernel_sha256")),
        "final_task_diff_sha256": _text(
            final_scope_audit.get("task_diff_sha256")
        ),
        "verification_context_sha256": _text(
            gate_result.get("verification_context_sha256")
        ),
        "acceptance_sha256": git_scope.sha256_value(canonical_acceptance),
        "acceptance_result_sha256": git_scope.sha256_value(matrix),
        "gate_result_sha256": git_scope.sha256_value(dict(gate_result)),
        "verification_status": "pass",
        "completion_result": _text(completion_result),
        "issued_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    if _text(gate_result.get("scope_session_id")) != material["scope_session_id"]:
        raise ScopeGuardError("trusted Verification completion Scope session mismatch")
    context_receipt = gate_result.get("verification_context_receipt")
    context_material = (
        context_receipt.get("material")
        if isinstance(context_receipt, Mapping)
        else None
    )
    if not isinstance(context_material, Mapping) or _text(
        context_material.get("task_diff_sha256")
    ) != material["final_task_diff_sha256"]:
        raise ScopeGuardError("trusted Verification completion final diff mismatch")
    receipt = TrustedScopePrecloseReceipt(
        **material,
        receipt_sha256=git_scope.sha256_value(material),
    )
    if (
        len(_ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS)
        >= MAX_LIVE_TRUSTED_SCOPE_PRECLOSE_RECEIPTS
    ):
        _ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS.pop(
            next(iter(_ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS))
        )
    _ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS[id(receipt)] = (
        receipt,
        _scope_preclose_receipt_snapshot(receipt),
    )
    problems = _trusted_scope_preclose_receipt_problems(receipt)
    if problems:
        _ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS.pop(id(receipt), None)
        raise ScopeGuardError(problems[0])
    return receipt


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


def _normalize_acceptance(value: Any, field: str) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(_list(value, field)):
        if isinstance(item, str):
            identifier = f"A{index + 1}"
            text = item.strip()
        elif isinstance(item, Mapping):
            identifier = _text(item.get("id")) or f"A{index + 1}"
            text = _text(item.get("criterion")) or _text(item.get("text")) or identifier
        else:
            raise ScopeGuardError(f"{field}[{index}] is invalid")
        if not text or identifier in seen:
            raise ScopeGuardError(f"{field} must contain unique non-empty items")
        seen.add(identifier)
        result.append({"id": identifier, "criterion": text})
    return result


def _normalize_derived_acceptance(value: Any) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(_list(value, "derived_acceptance")):
        if not isinstance(item, Mapping) or set(item) != {"id", "criterion", "derived_from"}:
            raise ScopeGuardError(
                f"derived_acceptance[{index}] must contain id, criterion, and derived_from"
            )
        identifier = _text(item.get("id"))
        criterion = _text(item.get("criterion"))
        derived_from = _text(item.get("derived_from"))
        if not identifier or not criterion or not derived_from or identifier in seen:
            raise ScopeGuardError("derived_acceptance must contain unique non-empty items")
        seen.add(identifier)
        result.append(
            {"id": identifier, "criterion": criterion, "derived_from": derived_from}
        )
    return result


def _normalize_follow_up_findings(value: Any) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(_list(value, "follow_up_findings")):
        if not isinstance(item, Mapping) or not {"id", "summary"} <= set(item) or set(item) - {
            "id", "summary", "evidence_ref"
        }:
            raise ScopeGuardError(f"follow_up_findings[{index}] is invalid")
        identifier = _text(item.get("id"))
        summary = _text(item.get("summary"))
        evidence_ref = _text(item.get("evidence_ref"))
        if not identifier or not summary or identifier in seen:
            raise ScopeGuardError("follow_up_findings must contain unique non-empty items")
        seen.add(identifier)
        normalized = {"id": identifier, "summary": summary}
        if evidence_ref:
            normalized["evidence_ref"] = evidence_ref
        result.append(normalized)
    return result


def _normalize_text_items(value: Any, field: str) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(_list(value, field)):
        text = _text(item)
        if not text or text in seen:
            raise ScopeGuardError(f"{field}[{index}] must be a unique non-empty string")
        seen.add(text)
        result.append(text)
    return result


def _kernel_payload(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "primary_goal": value["primary_goal"],
        "primary_output": value["primary_output"],
        "user_acceptance": value["user_acceptance"],
        "non_goals": value["non_goals"],
        "user_constraints": value["user_constraints"],
        "explicit_no_touch": value["explicit_no_touch"],
    }


def _with_kernel_hash(value: Mapping[str, Any]) -> dict[str, Any]:
    payload = _kernel_payload(value)
    return {**payload, "kernel_sha256": "sha256:" + hashlib.sha256(
        stable_json(payload).encode("utf-8")
    ).hexdigest()}


def _normalize_task_scope_kernel(
    contract: Mapping[str, Any],
    *,
    case_sensitive: bool,
    allow_legacy_input: bool,
) -> dict[str, Any]:
    raw = contract.get("task_scope_kernel")
    if isinstance(raw, Mapping):
        required = {
            "primary_goal",
            "primary_output",
            "user_acceptance",
            "non_goals",
            "user_constraints",
            "explicit_no_touch",
            "kernel_sha256",
        }
        if set(raw) != required:
            raise ScopeGuardError("task_scope_kernel must contain exactly the canonical fields")
        goal = _text(raw.get("primary_goal"))
        if not goal:
            raise ScopeGuardError("task_scope_kernel.primary_goal is required")
        primary_output = _text(raw.get("primary_output"))
        if not primary_output:
            raise ScopeGuardError("task_scope_kernel.primary_output is required")
        kernel = {
            "primary_goal": goal,
            "primary_output": primary_output,
            "user_acceptance": _normalize_acceptance(
                raw.get("user_acceptance"), "task_scope_kernel.user_acceptance"
            ),
            "non_goals": _normalize_text_items(
                raw.get("non_goals"), "task_scope_kernel.non_goals"
            ),
            "user_constraints": _normalize_text_items(
                raw.get("user_constraints"), "task_scope_kernel.user_constraints"
            ),
            "explicit_no_touch": _normalize_paths(
                raw.get("explicit_no_touch"),
                "task_scope_kernel.explicit_no_touch",
                case_sensitive=case_sensitive,
            ),
        }
        canonical = _with_kernel_hash(kernel)
        if raw.get("kernel_sha256") != canonical["kernel_sha256"]:
            raise ScopeGuardError("task_scope_kernel hash mismatch")
        return canonical
    if raw is not None:
        raise ScopeGuardError("task_scope_kernel must be an object")
    if not allow_legacy_input:
        raise ScopeGuardError("updated scope contract requires task_scope_kernel")

    goal = _text(contract.get("primary_goal"))
    if not goal:
        raise ScopeGuardError("primary_goal is required")
    non_goals = contract.get("non_goals")
    legacy_non_goals = contract.get("out_of_scope")
    if non_goals is not None and legacy_non_goals is not None:
        canonical_non_goals = _normalize_text_items(non_goals, "non_goals")
        compatibility_non_goals = _normalize_text_items(legacy_non_goals, "out_of_scope")
        if canonical_non_goals != compatibility_non_goals:
            raise ScopeGuardError("non_goals and out_of_scope compatibility input disagree")
    else:
        canonical_non_goals = _normalize_text_items(
            non_goals if non_goals is not None else legacy_non_goals,
            "non_goals",
        )
    kernel = {
        "primary_goal": goal,
        "primary_output": _text(contract.get("primary_output")) or goal,
        "user_acceptance": _normalize_acceptance(
            contract.get("user_acceptance", contract.get("acceptance")),
            "user_acceptance",
        ),
        "non_goals": canonical_non_goals,
        "user_constraints": _normalize_text_items(
            contract.get("user_constraints", contract.get("constraints")),
            "user_constraints",
        ),
        "explicit_no_touch": _normalize_paths(
            contract.get("explicit_no_touch", contract.get("no_touch")),
            "explicit_no_touch",
            case_sensitive=case_sensitive,
        ),
    }
    return _with_kernel_hash(kernel)


def _normalize_contract(
    repository_root: Path,
    contract: Mapping[str, Any],
    *,
    case_sensitive: bool | None = None,
    allow_legacy_input: bool = True,
    immutable_kernel: Mapping[str, Any] | None = None,
    immutable_derived_acceptance: list[Mapping[str, Any]] | None = None,
    immutable_follow_up_findings: list[Mapping[str, Any]] | None = None,
    evidence_catalog: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    if not isinstance(contract, Mapping):
        raise ScopeGuardError("scope contract must be an object")
    sensitive = (
        git_scope.repository_case_sensitive(repository_root)
        if case_sensitive is None
        else case_sensitive
    )
    kernel = _normalize_task_scope_kernel(
        contract, case_sensitive=sensitive, allow_legacy_input=allow_legacy_input
    )
    if immutable_kernel is not None and kernel != dict(immutable_kernel):
        raise ScopeGuardError("task_scope_kernel is immutable")
    user_acceptance = kernel["user_acceptance"]
    derived_acceptance = _normalize_derived_acceptance(contract.get("derived_acceptance"))
    user_ids = {item["id"] for item in user_acceptance}
    derived_ids = {item["id"] for item in derived_acceptance}
    if user_ids & derived_ids:
        raise ScopeGuardError("derived_acceptance ids must not shadow user_acceptance")
    prior_derived = [dict(item) for item in (immutable_derived_acceptance or [])]
    if derived_acceptance[: len(prior_derived)] != prior_derived:
        raise ScopeGuardError("derived_acceptance is append-only")
    if immutable_derived_acceptance is not None and len(derived_acceptance) < len(prior_derived):
        raise ScopeGuardError("derived_acceptance is append-only")
    catalog = evidence_catalog or {}
    for item in derived_acceptance[len(prior_derived) :]:
        source = item["derived_from"]
        if source.startswith("user_acceptance:"):
            if source.removeprefix("user_acceptance:") not in user_ids:
                raise ScopeGuardError("derived_acceptance references unknown user acceptance")
        elif source.startswith("evidence:"):
            digest = source.removeprefix("evidence:")
            entry = catalog.get(digest)
            if not SHA256_PATTERN.fullmatch(digest) or not isinstance(entry, Mapping):
                raise ScopeGuardError("derived_acceptance references unavailable live evidence")
            if _stable_digest(entry) != digest or entry.get("status") != "current":
                raise ScopeGuardError("derived_acceptance evidence is stale or corrupt")
            _live_source(repository_root, entry.get("source"), require_line=False)
        else:
            raise ScopeGuardError(
                "derived_acceptance.derived_from must reference user_acceptance:<id> or evidence:<digest>"
            )
    follow_up_findings = _normalize_follow_up_findings(contract.get("follow_up_findings"))
    prior_findings = [dict(item) for item in (immutable_follow_up_findings or [])]
    if follow_up_findings[: len(prior_findings)] != prior_findings or len(
        follow_up_findings
    ) < len(prior_findings):
        raise ScopeGuardError("follow_up_findings is append-only")
    normalized: dict[str, Any] = {
        "repository_root": str(repository_root),
        "scope_semantics_version": 4,
        "task_scope_kernel": kernel,
        "derived_acceptance": derived_acceptance,
        "follow_up_findings": follow_up_findings,
        "expected_write_paths": _normalize_paths(
            contract.get("expected_write_paths") or [],
            "expected_write_paths",
            case_sensitive=sensitive,
        ),
        "expected_write_roots": _normalize_roots(
            contract.get("expected_write_roots") or [],
            case_sensitive=sensitive,
        ),
        "excluded_write_paths": _normalize_paths(
            contract.get("excluded_write_paths") or [],
            "excluded_write_paths",
            case_sensitive=sensitive,
        ),
    }
    knowledge_artifacts = contract.get("knowledge_artifacts")
    if knowledge_artifacts is not None:
        if not isinstance(knowledge_artifacts, Mapping):
            raise ScopeGuardError("knowledge_artifacts must be an object")
        if knowledge_artifacts.get("mode") != "development_write":
            raise ScopeGuardError("knowledge_artifacts.mode must be development_write")
        owned = _normalize_paths(knowledge_artifacts.get("owned_files"), "knowledge_artifacts.owned_files", case_sensitive=sensitive)
        if not owned:
            raise ScopeGuardError("knowledge_artifacts.owned_files must not be empty")
        for path in owned:
            if not (path == ".code-map" or path.startswith(".code-map/") or path == ".business-map" or path.startswith(".business-map/")):
                raise ScopeGuardError("knowledge artifact is outside canonical map roots")
        normalized["knowledge_artifacts"] = {
            "mode": "development_write",
            "owned_files": owned,
            "code_map_manifest": normalize_path(knowledge_artifacts.get("code_map_manifest"), allow_directory=False) if knowledge_artifacts.get("code_map_manifest") else "",
            "business_map_manifest": normalize_path(knowledge_artifacts.get("business_map_manifest"), allow_directory=False) if knowledge_artifacts.get("business_map_manifest") else "",
        }
    for field in ("in_scope", "assumptions", "verification_plan", "supporting_change_hints"):
        if field in contract:
            normalized[field] = _normalize_text_items(contract.get(field), field)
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


def _stable_digest(value: Mapping[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def _normalize_source_locator(locator: Any, *, require_span: bool) -> dict[str, Any]:
    if isinstance(locator, Mapping):
        if set(locator) != {"path", "start_line", "end_line"}:
            raise ScopeGuardError(
                "structured source locator requires path, start_line, and end_line"
            )
        path = normalize_path(locator.get("path"))
        start = locator.get("start_line")
        end = locator.get("end_line")
    else:
        raw = _text(locator)
        matched = SOURCE_SPAN_PATTERN.fullmatch(raw)
        if matched:
            path = normalize_path(matched.group("path"))
            start = int(matched.group("start"))
            end = int(matched.group("end") or start)
        else:
            path = normalize_path(raw)
            start = end = None
    if require_span and (start is None or end is None):
        raise ScopeGuardError(
            "code_reference source requires path#Lx, path:x, path#Lx-Ly, or a structured span"
        )
    if start is not None and (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
        or start < 1
        or end < start
    ):
        raise ScopeGuardError("support evidence source span is invalid")
    return {"path": path, "start_line": start, "end_line": end}


def _live_source(
    repository: Path,
    locator: Any,
    *,
    require_line: bool,
) -> tuple[str, Path]:
    normalized = _normalize_source_locator(locator, require_span=require_line)
    path = normalized["path"]
    root = repository.resolve(strict=True)
    target = (root / path).resolve(strict=True)
    if not target.is_relative_to(root) or not target.is_file():
        raise ScopeGuardError("support evidence source is not a live repository file")
    if normalized["start_line"] is not None:
        line_count = 0
        with target.open("r", encoding="utf-8", errors="strict") as stream:
            for line_count, _ in enumerate(stream, 1):
                pass
        if normalized["end_line"] > line_count:
            raise ScopeGuardError("support evidence source span does not exist")
    return path, target


def _normalize_reference_target(value: Any, *, changed_file: str) -> dict[str, str]:
    if isinstance(value, Mapping):
        if not {"file"} <= set(value) or set(value) - {"file", "symbol"}:
            raise ScopeGuardError("structured support target requires file and optional symbol")
        file = normalize_path(value.get("file"))
        symbol = _text(value.get("symbol"))
    else:
        file = normalize_path(value)
        symbol = ""
    if file != changed_file:
        raise ScopeGuardError("support evidence target does not match the changed file")
    result = {"file": file}
    if symbol:
        result["symbol"] = symbol
    return result


def _reference_target_file(value: Any) -> str:
    return _text(value.get("file")) if isinstance(value, Mapping) else _text(value)


def _attribute_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _attribute_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _validate_live_target_symbol(target_file: Path, symbol: str) -> None:
    if not symbol or target_file.suffix.casefold() != ".py":
        return
    try:
        tree = ast.parse(target_file.read_text(encoding="utf-8", errors="strict"))
    except SyntaxError as exc:
        raise ScopeGuardError("Python support target cannot be parsed") from exc
    declared: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            declared.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            declared.update(
                target.id for target in targets if isinstance(target, ast.Name)
            )
    if symbol not in declared:
        raise ScopeGuardError("structured support target symbol is not live")


def _node_inside_span(node: ast.AST, start: int, end: int) -> bool:
    line = getattr(node, "lineno", 0)
    final = getattr(node, "end_lineno", line)
    return bool(line and start <= line and final <= end)


def _validate_python_reference(
    source_file: Path,
    *,
    start: int,
    end: int,
    relation: str,
    target: Mapping[str, str],
) -> bool:
    try:
        tree = ast.parse(source_file.read_text(encoding="utf-8", errors="strict"))
    except SyntaxError as exc:
        raise ScopeGuardError("Python code_reference source cannot be parsed") from exc
    target_file = target["file"]
    target_path = Path(target_file)
    module = target_file.removesuffix(".py").replace("/", ".")
    symbol = target.get("symbol") or target_path.stem
    wanted = {symbol, target_path.stem, module, target_file, target_path.name}
    bounded = [node for node in ast.walk(tree) if _node_inside_span(node, start, end)]
    if relation == "calls":
        return any(
            isinstance(node, ast.Call)
            and any(
                name == candidate or name.endswith("." + candidate)
                for name in {_attribute_name(node.func)}
                for candidate in wanted
                if candidate
            )
            for node in bounded
        )
    if relation in {"imports", "includes"}:
        for node in bounded:
            if isinstance(node, ast.Import):
                names = {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                names = {node.module or ""} | {
                    f"{node.module}.{alias.name}" if node.module else alias.name
                    for alias in node.names
                }
            else:
                continue
            if any(
                name == candidate or name.endswith("." + candidate)
                for name in names
                for candidate in wanted
                if candidate
            ):
                return True
        return False
    if relation in {"inherits", "implements"}:
        return any(
            isinstance(node, ast.ClassDef)
            and any(
                name == candidate or name.endswith("." + candidate)
                for name in (_attribute_name(base) for base in node.bases)
                for candidate in wanted
                if candidate
            )
            for node in bounded
        )
    for node in bounded:
        if not isinstance(node, (ast.Name, ast.Attribute)):
            continue
        if relation == "reads" and not isinstance(getattr(node, "ctx", None), ast.Load):
            continue
        if relation == "writes" and not isinstance(getattr(node, "ctx", None), ast.Store):
            continue
        name = _attribute_name(node)
        if any(name == candidate or name.endswith("." + candidate) for candidate in wanted if candidate):
            return True
    return False


def _validate_live_reference(
    source_file: Path,
    locator: Mapping[str, Any],
    target: Mapping[str, str],
    *,
    kind: str,
    relation: str,
) -> None:
    """Validate only the caller-bound source span; never search the whole file."""

    start = locator.get("start_line")
    end = locator.get("end_line")
    if not isinstance(start, int) or not isinstance(end, int):
        raise ScopeGuardError("live support reference requires an exact source span")
    lines = source_file.read_text(encoding="utf-8", errors="strict").splitlines()
    text = "\n".join(lines[start - 1 : end])
    normalized_target = target["file"].replace("\\", "/")
    target_path = Path(normalized_target)
    candidates = {
        normalized_target,
        target_path.name,
        target.get("symbol") or target_path.stem,
    }
    if kind == "schema_dependency":
        # Validate only a bounded JSON/YAML fragment containing a reference key.
        if re.search(r"(?:\$ref|\bref\b|\bschema\b|\btarget\b|\bpath\b)[\"']?\s*[:=]", text) and any(
            candidate and candidate in text.replace("\\", "/") for candidate in candidates
        ):
            return
    elif source_file.suffix.casefold() == ".py" and relation in CODE_REFERENCE_RELATIONS:
        if _validate_python_reference(
            source_file, start=start, end=end, relation=relation, target=target
        ):
            return
    else:
        bounded = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        bounded = re.sub(r"<!--.*?-->", "", bounded, flags=re.DOTALL)
        bounded = "\n".join(line.split("//", 1)[0] for line in bounded.splitlines())
        if relation == "includes":
            bounded = "\n".join(
                line if re.match(r"^\s*#\s*include\b", line) else line.split("#", 1)[0]
                for line in bounded.splitlines()
            )
        else:
            bounded = "\n".join(line.split("#", 1)[0] for line in bounded.splitlines())
        symbol = re.escape(target.get("symbol") or target_path.stem)
        candidate_pattern = "|".join(
            re.escape(candidate) for candidate in candidates if candidate
        )
        if relation == "calls" and re.search(rf"\b{symbol}\s*\(", bounded):
            return
        if relation == "imports" and re.search(
            rf"\b(?:import|from|require|use|using)\b[^\n]*(?:{candidate_pattern})",
            bounded,
        ):
            return
        if relation == "includes" and re.search(
            rf"#\s*include\s*[<\"][^>\"]*(?:{candidate_pattern})[^>\"]*[>\"]",
            bounded,
        ):
            return
        if relation in {"inherits", "implements"} and re.search(
            rf"\b(?:extends|inherits|implements)\b[^\n]*\b{symbol}\b", bounded
        ):
            return
        if relation == "writes" and re.search(rf"\b{symbol}\b\s*(?::=|=)", bounded):
            return
        if relation in {"reads", "references", "uses", "declares", "generated_from"} and re.search(
            rf"\b{symbol}\b", bounded
        ):
            return
    raise ScopeGuardError("exact support evidence span does not reference its target")


def _validate_legacy_live_reference(source_file: Path, target: str, *, kind: str) -> None:
    """Retain the pre-patch whole-document contract for non-code evidence kinds."""

    text = source_file.read_text(encoding="utf-8", errors="strict")
    normalized_target = target.replace("\\", "/")
    target_path = Path(normalized_target)
    candidates = {normalized_target, target_path.name, target_path.stem}
    if kind == "schema_dependency":
        if re.search(r"(?:\$ref|\bref\b|\bschema\b|\btarget\b|\bpath\b)[\"']?\s*[:=]", text) and any(
            candidate and candidate in text.replace("\\", "/") for candidate in candidates
        ):
            return
    elif any(candidate and candidate in text.replace("\\", "/") for candidate in candidates):
        return
    raise ScopeGuardError("live support evidence source does not reference its target")


def _normalize_catalog(value: Any) -> dict[str, Mapping[str, Any]]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ScopeGuardError("support_evidence_catalog must be an object")
    result: dict[str, Mapping[str, Any]] = {}
    for digest, entry in value.items():
        if not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest):
            raise ScopeGuardError("support evidence catalog digest is invalid")
        if not isinstance(entry, Mapping) or _stable_digest(entry) != digest:
            raise ScopeGuardError("support evidence catalog entry digest mismatch")
        result[digest] = entry
    return result


def _validated_acceptance_passes(
    value: Any,
    *,
    catalog: Mapping[str, Mapping[str, Any]],
    repository: Path,
    acceptance_ids: set[str],
) -> tuple[list[dict[str, str]], list[str], list[dict[str, str]]]:
    result: list[dict[str, str]] = []
    failed: list[dict[str, str]] = []
    passed: set[str] = set()
    for index, raw in enumerate(_list(value, "acceptance_evidence")):
        if not isinstance(raw, Mapping) or set(raw) != {"acceptance_id", "evidence_digest"}:
            raise ScopeGuardError(f"acceptance_evidence[{index}] is invalid")
        acceptance_id = _text(raw.get("acceptance_id"))
        digest = _text(raw.get("evidence_digest"))
        entry = catalog.get(digest)
        if acceptance_id not in acceptance_ids or entry is None:
            raise ScopeGuardError("acceptance evidence identity is invalid")
        if entry.get("status") != "current" or type(entry.get("returncode")) is not int:
            raise ScopeGuardError("acceptance evidence is stale or has no return code")
        command = entry.get("command")
        oracle = entry.get("oracle")
        if not (
            ((isinstance(command, str) and command.strip()) or (
                isinstance(command, list)
                and command
                and all(isinstance(item, str) and item for item in command)
            ))
            and isinstance(oracle, Mapping)
            and oracle.get("status") in {"pass", "fail"}
        ):
            raise ScopeGuardError("acceptance evidence requires a pass/fail command oracle")
        _live_source(repository, entry.get("source"), require_line=False)
        if acceptance_id in passed:
            raise ScopeGuardError("duplicate acceptance evidence")
        passed.add(acceptance_id)
        normalized = {"acceptance_id": acceptance_id, "evidence_digest": digest}
        if entry.get("returncode") == 0 and oracle.get("status") == "pass":
            result.append(normalized)
        elif entry.get("returncode") != 0 or oracle.get("status") == "fail":
            failed.append(normalized)
        else:
            raise ScopeGuardError("acceptance evidence oracle and return code disagree")
    resolved = {item["acceptance_id"] for item in result + failed}
    return result, sorted(acceptance_ids - resolved), failed


def _validate_command_evidence(
    evidence: Mapping[str, Any],
    catalog: Mapping[str, Mapping[str, Any]],
    repository: Path,
    file: str,
) -> dict[str, Any]:
    digest = _text(evidence.get("evidence_digest"))
    entry = catalog.get(digest)
    if entry is None:
        raise ScopeGuardError("command support evidence digest is not in the live catalog")
    kind = _text(evidence.get("kind"))
    if entry.get("kind") != kind or entry.get("status") != "current":
        raise ScopeGuardError("command support evidence is stale or has the wrong kind")
    if _text(entry.get("source")) != _text(evidence.get("source")):
        raise ScopeGuardError("command support evidence source does not match its catalog entry")
    if normalize_path(entry.get("target")) != file:
        raise ScopeGuardError("command support evidence is not bound to the changed file")
    command = entry.get("command")
    if not (
        (isinstance(command, str) and command.strip())
        or (isinstance(command, list) and command and all(isinstance(item, str) and item for item in command))
    ):
        raise ScopeGuardError("command support evidence requires a real command")
    if type(entry.get("returncode")) is not int or not isinstance(entry.get("oracle"), Mapping):
        raise ScopeGuardError("command support evidence requires returncode and oracle")
    oracle_status = _text(entry.get("oracle", {}).get("status"))
    if not oracle_status:
        raise ScopeGuardError("command support evidence oracle status is missing")
    _live_source(repository, entry.get("source"), require_line=False)
    if kind in {"compiler_error", "test_failure"} and entry.get("returncode") == 0:
        raise ScopeGuardError("failure support evidence must have a nonzero returncode")
    if kind == "runtime_trace":
        _live_source(repository, entry.get("trace_locator"), require_line=False)
    return {**dict(evidence), "evidence_digest": digest, "validation_status": "authoritative"}


def _catalog_has_verification_failure(
    catalog: Mapping[str, Mapping[str, Any]], repository: Path
) -> bool:
    """Recognize only current, live command evidence already carried by the Gate catalog."""

    for entry in catalog.values():
        if entry.get("kind") not in COMMAND_EVIDENCE_KINDS or entry.get("status") != "current":
            continue
        command = entry.get("command")
        if not (
            (isinstance(command, str) and command.strip())
            or (
                isinstance(command, list)
                and command
                and all(isinstance(item, str) and item for item in command)
            )
        ):
            continue
        oracle = entry.get("oracle")
        if (
            type(entry.get("returncode")) is not int
            or entry.get("returncode") == 0
            or not isinstance(oracle, Mapping)
            or oracle.get("status") != "fail"
        ):
            continue
        try:
            _live_source(repository, entry.get("source"), require_line=False)
            if entry.get("kind") == "runtime_trace":
                _live_source(repository, entry.get("trace_locator"), require_line=False)
        except (OSError, ScopeGuardError):
            continue
        return True
    return False


def _load_graph_artifact(repository: Path, graph_ref: Mapping[str, Any]) -> tuple[dict[str, Any], Path]:
    artifact_value = graph_ref.get("artifact_path")
    if not artifact_value:
        registry_path, registry_file = _live_source(
            repository, graph_ref.get("registry_path"), require_line=False
        )
        registry = json.loads(registry_file.read_text(encoding="utf-8"))
        if not isinstance(registry, Mapping):
            raise ScopeGuardError("Graph IR registry is invalid")
        artifact_value = registry.get(_text(graph_ref.get("graph_id")))
        if isinstance(artifact_value, Mapping):
            artifact_value = artifact_value.get("artifact_path")
        if not artifact_value:
            raise ScopeGuardError(f"Graph IR registry {registry_path} has no requested graph")
    artifact_path, artifact_file = _live_source(repository, artifact_value, require_line=False)
    payload = json.loads(artifact_file.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ScopeGuardError("Graph IR artifact is invalid")
    return payload, artifact_file


def _graph_ir_module_path() -> Path:
    """Resolve the one Graph IR owner from canonical or deployed layout."""

    runtime_file = Path(__file__).resolve()
    candidates = [runtime_file.parents[1]]
    if len(runtime_file.parents) > 3:
        candidates.append(runtime_file.parents[3])
    for internal_runtime in candidates:
        if internal_runtime.name == "internal-runtime":
            candidate = internal_runtime / "graph-ir" / "unified_graph_ir.py"
            if candidate.is_file():
                return candidate
    raise ScopeGuardError("shared Graph IR validator is unavailable")


def _validate_graph_evidence(
    evidence: Mapping[str, Any],
    repository: Path,
    kernel: Mapping[str, Any],
) -> dict[str, Any]:
    graph_ref = evidence.get("graph_ref")
    if not isinstance(graph_ref, Mapping):
        raise ScopeGuardError("graph_edge support evidence requires graph_ref")
    try:
        graph, _ = _load_graph_artifact(repository, graph_ref)
        module_path = _graph_ir_module_path()
        spec = importlib.util.spec_from_file_location("wuyong_unified_graph_ir", module_path)
        if spec is None or spec.loader is None:
            raise ScopeGuardError("shared Graph IR validator cannot be loaded")
        module = importlib.util.module_from_spec(spec)
        previous_module = sys.modules.get(spec.name)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            if previous_module is None:
                sys.modules.pop(spec.name, None)
            else:
                sys.modules[spec.name] = previous_module
        issues = module.validate_graph(graph, strict=True)
        if issues:
            raise ScopeGuardError("Graph IR validation returned issues")
        if graph.get("graph_id") != graph_ref.get("graph_id") or graph.get("revision") != graph_ref.get("graph_revision"):
            raise ScopeGuardError("Graph IR reference revision is stale")
        edge = next((item for item in graph.get("edges") or [] if item.get("id") == graph_ref.get("edge_id")), None)
        if not isinstance(edge, Mapping):
            raise ScopeGuardError("Graph IR edge is missing")
        source_id = _text(graph_ref.get("source_id"))
        target_id = _text(graph_ref.get("target_id"))
        if not source_id or not target_id:
            raise ScopeGuardError("Graph IR reference requires source_id and target_id")
        if edge.get("source_id") != source_id or edge.get("target_id") != target_id:
            raise ScopeGuardError("Graph IR edge endpoints do not match graph_ref")
        if edge.get("freshness") != "current" or edge.get("verification_status") != "verified":
            raise ScopeGuardError("Graph IR edge is stale or unverified")
        evidence_refs = graph_ref.get("evidence_refs")
        if not isinstance(evidence_refs, list) or not evidence_refs:
            raise ScopeGuardError("Graph IR reference requires evidence_refs")
        edge_refs = set(edge.get("evidence_refs") or [])
        graph_refs = {
            item.get("id") for item in graph.get("evidence") or [] if isinstance(item, Mapping)
        }
        if not set(evidence_refs) <= edge_refs or not set(evidence_refs) <= graph_refs:
            raise ScopeGuardError("Graph IR evidence references are stale")
        evidence_by_id = {
            item.get("id"): item
            for item in graph.get("evidence") or []
            if isinstance(item, Mapping)
        }
        live_head = ""
        for evidence_id in evidence_refs:
            graph_evidence = evidence_by_id[evidence_id]
            if not _text(graph_evidence.get("capture_method")) or not _text(
                graph_evidence.get("extractor")
            ):
                raise ScopeGuardError("Graph IR evidence has no capture provenance")
            _, source_file = _live_source(
                repository, graph_evidence.get("source_path"), require_line=False
            )
            live_digest = "sha256:" + hashlib.sha256(source_file.read_bytes()).hexdigest()
            if graph_evidence.get("source_digest") != live_digest:
                raise ScopeGuardError("Graph IR evidence source digest is stale")
            source_commit = _text(graph_evidence.get("source_commit"))
            if source_commit:
                if not live_head:
                    live_head, _ = git_scope._head_and_branch(repository)
                if source_commit != live_head:
                    raise ScopeGuardError("Graph IR evidence source commit is stale")
        nodes = {
            item.get("id"): item for item in graph.get("nodes") or [] if isinstance(item, Mapping)
        }
        source_node = nodes.get(source_id)
        target_node = nodes.get(target_id)
        target = _reference_target_file(evidence.get("target"))
        kernel_terms = {
            term.casefold()
            for value in (kernel["primary_goal"], kernel["primary_output"])
            for term in re.findall(r"[\w.-]{4,}", value, flags=re.UNICODE)
        }
        source_values = {
            _text(source_node.get(field)).casefold()
            for field in ("id", "label", "locator")
        } if isinstance(source_node, Mapping) else set()
        if isinstance(source_node, Mapping):
            source_values.update(
                _text(item).casefold() for item in source_node.get("aliases") or []
            )
        if not source_values or not any(
            term and any(term in value or value in term for value in source_values if value)
            for term in kernel_terms
        ):
            raise ScopeGuardError("Graph IR edge does not start at the task scope seed")
        target_values = {
            _text(target_node.get(field))
            for field in ("id", "label", "locator")
        } if isinstance(target_node, Mapping) else set()
        if isinstance(target_node, Mapping):
            target_values.update(_text(item) for item in target_node.get("aliases") or [])
        if target not in target_values:
            raise ScopeGuardError("Graph IR edge does not connect to the support target")
        return {**dict(evidence), "validation_status": "authoritative"}
    except (OSError, ValueError, json.JSONDecodeError, AttributeError) as exc:
        return {
            **dict(evidence),
            "validation_status": "candidate",
            "validation_detail": str(exc),
        }


def _normalize_support_evidence(
    value: Any,
    *,
    file: str,
    repository: Path,
    catalog: Mapping[str, Mapping[str, Any]],
    kernel: Mapping[str, Any],
) -> list[dict[str, Any]]:
    raw_items = value if isinstance(value, list) else [value]
    if not raw_items or raw_items == [None]:
        raise ScopeGuardError("required_support needs structured support_evidence")
    result: list[dict[str, Any]] = []
    authoritative = False
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(f"support_evidence[{index}] must be an object")
        allowed = {"kind", "source", "relation", "target", "evidence_digest", "graph_ref"}
        if set(raw) - allowed:
            raise ScopeGuardError(f"support_evidence[{index}] has unknown fields")
        kind = _text(raw.get("kind"))
        raw_source = raw.get("source")
        source = _text(raw_source) if not isinstance(raw_source, Mapping) else ""
        relation = _text(raw.get("relation"))
        raw_target = raw.get("target")
        target_ref = _normalize_reference_target(
            raw_target if raw_target is not None else file, changed_file=file
        )
        target = target_ref["file"]
        if kind in LIVE_SOURCE_EVIDENCE_KINDS:
            source_locator = _normalize_source_locator(
                raw_source, require_span=kind == "code_reference"
            )
            source_valid = bool(source_locator["path"])
        else:
            source_locator = None
            source_valid = bool(source)
        if kind not in SUPPORT_EVIDENCE_KINDS or not source_valid:
            raise ScopeGuardError(f"support_evidence[{index}] kind/source/target is invalid")
        if kind == "code_reference" and relation not in CODE_REFERENCE_RELATIONS:
            raise ScopeGuardError(f"support_evidence[{index}] live reference requires relation")
        if kind in {"schema_dependency", "generated_dependency"} and not relation:
            raise ScopeGuardError(f"support_evidence[{index}] live reference requires relation")
        normalized = {
            "kind": kind,
            "source": (
                source_locator
                if kind == "code_reference" or isinstance(raw_source, Mapping)
                else source
            ),
            "relation": relation or "references",
            "target": target_ref if isinstance(raw_target, Mapping) else target,
        }
        digest = _text(raw.get("evidence_digest"))
        if digest:
            if not SHA256_PATTERN.fullmatch(digest):
                raise ScopeGuardError("support evidence digest is invalid")
            normalized["evidence_digest"] = digest
        if kind in LIVE_SOURCE_EVIDENCE_KINDS:
            source_relative, source_path = _live_source(
                repository, source_locator, require_line=kind == "code_reference"
            )
            target_path = (repository.resolve(strict=True) / target).resolve(strict=True)
            if not target_path.is_relative_to(repository.resolve(strict=True)) or not target_path.is_file():
                raise ScopeGuardError("support evidence target is not live")
            _validate_live_target_symbol(target_path, target_ref.get("symbol", ""))
            if kind == "code_reference" and source_relative == target:
                raise ScopeGuardError("code_reference cannot cite the target as its own dependency")
            if kind == "code_reference":
                _validate_live_reference(
                    source_path,
                    source_locator,
                    target_ref,
                    kind=kind,
                    relation=relation,
                )
            else:
                _validate_legacy_live_reference(source_path, target, kind=kind)
            live_digest = "sha256:" + hashlib.sha256(source_path.read_bytes()).hexdigest()
            if digest and digest != live_digest:
                raise ScopeGuardError("live support evidence digest mismatch")
            normalized["evidence_digest"] = live_digest
            normalized["validation_status"] = "authoritative"
        elif kind in COMMAND_EVIDENCE_KINDS:
            normalized = _validate_command_evidence(
                {**normalized, "evidence_digest": digest}, catalog, repository, file
            )
        else:
            normalized["graph_ref"] = dict(raw.get("graph_ref") or {})
            normalized = _validate_graph_evidence(normalized, repository, kernel)
        authoritative = authoritative or normalized.get("validation_status") == "authoritative"
        result.append(normalized)
    if not authoritative:
        raise ScopeGuardError("required_support has no current authoritative evidence")
    return result


def _mapping_by_file(
    value: Any,
    *,
    case_sensitive: bool,
    repository: Path,
    contract: Mapping[str, Any],
    evidence_catalog: Mapping[str, Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    kernel = contract["task_scope_kernel"]
    acceptance_ids = {
        item["id"]
        for item in kernel["user_acceptance"] + list(contract.get("derived_acceptance") or [])
    }
    for index, raw in enumerate(_list(value, "change_scope_map")):
        if not isinstance(raw, Mapping):
            raise ScopeGuardError(f"change_scope_map[{index}] must be an object")
        file = normalize_path(raw.get("file"))
        reason = LEGACY_REASON_MAP.get(_text(raw.get("reason")), _text(raw.get("reason")))
        if reason not in ALLOWED_REASONS:
            raise ScopeGuardError(f"change_scope_map[{index}] has invalid reason")
        rationale = _text(raw.get("rationale")) or _text(raw.get("reference"))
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
            if acceptance_id not in acceptance_ids:
                raise ScopeGuardError(f"change_scope_map[{index}] acceptance_id is unknown")
            entry["acceptance_id"] = acceptance_id
        support_value = raw.get("support_evidence")
        if reason == "required_support":
            entry["support_evidence"] = _normalize_support_evidence(
                support_value,
                file=file,
                repository=repository,
                catalog=evidence_catalog,
                kernel=kernel,
            )
        elif support_value is not None:
            raise ScopeGuardError("support_evidence is only valid for required_support")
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


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_json_digest(value: Any) -> str:
    def canonical(item: Any) -> Any:
        if isinstance(item, Mapping):
            ignored = {"initialization_mode", "explicit_full_build_completed"}
            return {
                str(key): canonical(item[key])
                for key in sorted(item, key=str)
                if str(key) not in ignored
            }
        if isinstance(item, list):
            values = [canonical(entry) for entry in item]
            return sorted(values, key=lambda entry: stable_json(entry))
        return item

    return "sha256:" + hashlib.sha256(stable_json(canonical(value)).encode("utf-8")).hexdigest()


def _load_json_object(path: Path) -> Mapping[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, Mapping) else None


def _code_map_artifact_owned(repository: Path, file: str, manifest_path: Path, manifest: Mapping[str, Any]) -> bool:
    if manifest_path != repository / ".code-map/index/manifest.json":
        return False
    generator = str(manifest.get("generator") or "")
    if manifest.get("schema_version") != "wuyong-code-map-artifact-manifest/v1" or generator not in CODE_MAP_GENERATORS:
        return False
    role = manifest.get("artifact_role")
    if generator == "wuyong-code-map/development-diff" and role != "development_knowledge":
        return False
    if role not in {None, "development_knowledge"}:
        return False
    relative = file.removeprefix(".code-map/")
    if relative == "index/manifest.json":
        return True
    artifact_path = repository / file
    if not artifact_path.is_file():
        return False
    matches = [item for item in manifest.get("artifacts", []) if isinstance(item, Mapping) and item.get("path") == relative]
    if len(matches) != 1:
        return False
    record = matches[0]
    expected = str(record.get("sha256") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or _sha256_file(artifact_path) != expected:
        return False
    expected_bytes = record.get("bytes")
    return not isinstance(expected_bytes, int) or expected_bytes == artifact_path.stat().st_size


def _business_transaction_proves(repository: Path, relative: str) -> bool:
    parts = Path(relative).parts
    if len(parts) < 3 or parts[0] != "admission":
        return False
    pack_id = ""
    if parts[1] in {"candidates", "decisions"} and len(parts) == 3 and parts[2].endswith(".json"):
        pack_id = parts[2][:-5]
    elif parts[1] == "transactions" and len(parts) >= 4:
        pack_id = parts[2]
    if not pack_id or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", pack_id):
        return False
    root = repository / ".business-map"
    tx_path = root / "admission/transactions" / pack_id / "transaction.json"
    tx = _load_json_object(tx_path)
    if not tx or tx.get("schema_version") != "wuyong-business-map/admission-transaction/v1" or tx.get("status") != "committed" or tx.get("candidate_pack_id") != pack_id:
        return False
    current = root / relative
    if not current.is_file():
        return False
    if parts[1] == "candidates":
        candidate = _load_json_object(current)
        return bool(candidate and candidate.get("candidate_pack_id") == pack_id)
    if parts[1] == "decisions":
        decision = _load_json_object(current)
        return bool(
            decision
            and decision.get("candidate_pack_id") == pack_id
            and "sha256:" + _sha256_file(current) == tx.get("decision_digest")
        )
    suffix = Path(*parts[3:]).as_posix()
    if suffix == "transaction.json":
        return current == tx_path
    if suffix == "staging/decision.json":
        return "sha256:" + _sha256_file(current) == tx.get("decision_digest")
    if suffix.startswith("staging/"):
        owned_path = suffix.removeprefix("staging/")
        matches = [item for item in tx.get("owned_files", []) if isinstance(item, Mapping) and item.get("path") == owned_path]
        return len(matches) == 1 and "sha256:" + _sha256_file(current) == matches[0].get("after_digest")
    return False


def _business_projection_proves(repository: Path, relative: str, graph_manifest: Mapping[str, Any]) -> bool:
    root = repository / ".business-map"
    if relative == "projections/CONTEXT.md":
        path = root / relative
        if not path.is_file():
            return False
        text_value = path.read_text(encoding="utf-8")
        return (
            "owner: wuyong-business-map/context-projection" in text_value
            and f"source_manifest_digest: {_canonical_json_digest(graph_manifest)}" in text_value
        )
    page_manifest_path = root / "projections/knowledge-pages/manifest.json"
    page_manifest = _load_json_object(page_manifest_path)
    if not page_manifest or page_manifest.get("schema_version") != "wuyong-business-map/knowledge-page-manifest/v1" or page_manifest.get("owner") != "wuyong-business-map":
        return False
    if relative == "projections/knowledge-pages/manifest.json":
        return True
    matches = [item for item in page_manifest.get("pages", []) if isinstance(item, Mapping) and item.get("content_path") == relative]
    if len(matches) != 1:
        return False
    content_path = root / relative
    if not content_path.is_file():
        return False
    lines = content_path.read_text(encoding="utf-8").splitlines()
    expected_owner = f"<!-- GENERATED KNOWLEDGE PAGE; page_id: {matches[0].get('page_id')}; DO NOT EDIT MANIFEST -->"
    body = "\n".join(lines[1:]).strip() if lines and lines[0] == expected_owner else None
    return body is not None and _canonical_json_digest(body) == matches[0].get("content_digest")


def _business_map_artifact_owned(repository: Path, file: str, manifest_path: Path, manifest: Mapping[str, Any]) -> bool:
    if manifest_path != repository / ".business-map/graph/graph-manifest.json":
        return False
    generator = str(manifest.get("generator") or "")
    valid_schema = manifest.get("schema_version") == "wuyong-business-map-graph-manifest/v2" or manifest.get("bootstrap_version") == 1
    if not valid_schema or generator not in BUSINESS_MAP_GENERATORS:
        return False
    relative = file.removeprefix(".business-map/")
    if relative in BUSINESS_MAP_FIXED_ARTIFACTS:
        return (repository / file).is_file()
    if relative.startswith("admission/"):
        return _business_transaction_proves(repository, relative)
    if relative.startswith("projections/"):
        return _business_projection_proves(repository, relative, manifest)
    return False


def _is_owned_knowledge_artifact(file: str, contract: Mapping[str, Any], *, case_sensitive: bool) -> bool:
    metadata = contract.get("knowledge_artifacts")
    if not isinstance(metadata, Mapping):
        return False
    owned = metadata.get("owned_files") or []
    if not any(_path_key(file, case_sensitive=case_sensitive) == _path_key(item, case_sensitive=case_sensitive) for item in owned):
        return False
    repository = Path(_text(contract.get("repository_root")) or ".").resolve()
    root = ".code-map" if file == ".code-map" or file.startswith(".code-map/") else ".business-map"
    manifest_key = "code_map_manifest" if root == ".code-map" else "business_map_manifest"
    manifest_value = str(metadata.get(manifest_key) or "")
    canonical_manifest = ".code-map/index/manifest.json" if root == ".code-map" else ".business-map/graph/graph-manifest.json"
    if manifest_value != canonical_manifest:
        return False
    manifest_path = repository / manifest_value
    if not manifest_path.is_file():
        return False
    manifest = _load_json_object(manifest_path)
    if manifest is None:
        return False
    if root == ".code-map":
        return _code_map_artifact_owned(repository, file, manifest_path, manifest)
    return _business_map_artifact_owned(repository, file, manifest_path, manifest)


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
    if _is_owned_knowledge_artifact(file, contract, case_sensitive=case_sensitive):
        return {
            "file": file,
            "reason": "generated_or_tool_output",
            "rationale": "canonical development knowledge artifact owned by a validated map manifest",
            "mapping_source": "automatic_development_knowledge_accumulation",
            "artifact_role": "development_knowledge",
        }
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
    evidence_catalog = _normalize_catalog(payload.get("support_evidence_catalog"))
    contract = _normalize_contract(
        repository,
        payload,
        case_sensitive=case_sensitive,
        evidence_catalog=evidence_catalog,
    )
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
    mapping = _mapping_by_file(
        payload.get("change_scope_map") or [],
        case_sensitive=case_sensitive,
        repository=repository,
        contract=contract,
        evidence_catalog=evidence_catalog,
    )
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
        if _matches(
            file,
            contract["task_scope_kernel"]["explicit_no_touch"],
            case_sensitive=case_sensitive,
        )
    ]
    excluded_files = [
        file
        for file in actual
        if _matches(file, contract["excluded_write_paths"], case_sensitive=case_sensitive)
    ]
    derived_ids = {item["id"] for item in contract.get("derived_acceptance") or []}
    side_quest_files = sorted(
        item["file"] for item in final_map if item.get("acceptance_id") in derived_ids
    )
    for item in final_map:
        if item["file"] in side_quest_files:
            item["reason"] = "unrelated_change"
            item["rationale"] = (
                "derived acceptance cannot expand the immutable user task scope"
            )
    unrelated = [item["file"] for item in final_map if item["reason"] == "unrelated_change"]
    unreported = sorted(actual_by_key[key] for key in actual_by_key.keys() - claim_by_key.keys())
    overclaimed = sorted(claim_by_key[key] for key in claim_by_key.keys() - actual_by_key.keys())
    reason = ""
    if no_touch_files:
        reason = "no_touch_violation"
    elif excluded_files:
        reason = "explicit_excluded_path_violation"
    elif unrelated:
        reason = "unrelated_change"
    blocked = sorted(set(no_touch_files + excluded_files + unrelated + side_quest_files))
    status = "blocked" if blocked else "in_scope"
    counts = {
        category: sum(1 for item in final_map if item["reason"] == category)
        for category in sorted(ALLOWED_REASONS)
    }
    support_count = counts["required_support"]
    requested_count = counts["requested_change"]
    pressure_level = "high" if unrelated else (
        "elevated" if side_quest_files or support_count > max(2, requested_count * 2) else "low"
    )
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
        "side_quest_advisory": {
            "advisory_only": False,
            "detected": bool(side_quest_files),
            "files": side_quest_files,
            "action": "block_as_unrelated" if side_quest_files else "continue",
        },
        "scope_pressure_advisory": {
            "advisory_only": True,
            "level": pressure_level,
            "counts": counts,
        },
        "contraction_review_advisory": {
            "advisory_only": True,
            "recommended": pressure_level != "low",
            "derived_acceptance_ids": sorted(derived_ids),
        },
    }


def create_session(
    repository_root: Path,
    contract: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    repository, workspace_mode = git_scope.workspace_root(repository_root)
    case_sensitive = git_scope.workspace_case_sensitive(
        repository, workspace_mode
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
        workspace_mode=workspace_mode,
    )


def update_session(
    scope_session_id: str,
    request: Mapping[str, Any],
    *,
    session_root: Path | None = None,
) -> dict[str, Any]:
    """Update task expectations as repository facts become clearer."""
    session = git_scope.load_scope_session(
        scope_session_id, session_root, require_active=False
    )
    raw_contract = request.get("updated_scope_contract", request)
    if not isinstance(raw_contract, Mapping):
        raise ScopeGuardError("updated scope contract must be an object")
    existing_contract = session["scope_contract"]
    existing_normalized = _normalize_contract(
        Path(session["repository_root"]),
        existing_contract,
        case_sensitive=session["scope_baseline"].get("case_sensitive", True),
        allow_legacy_input=True,
        immutable_derived_acceptance=existing_contract.get("derived_acceptance") or [],
        immutable_follow_up_findings=existing_contract.get("follow_up_findings") or [],
    )
    evidence_catalog = _normalize_catalog(request.get("support_evidence_catalog"))
    normalized = _normalize_contract(
        Path(session["repository_root"]),
        raw_contract,
        case_sensitive=session["scope_baseline"].get("case_sensitive", True),
        allow_legacy_input=False,
        immutable_kernel=existing_normalized["task_scope_kernel"],
        immutable_derived_acceptance=existing_normalized["derived_acceptance"],
        immutable_follow_up_findings=existing_normalized["follow_up_findings"],
        evidence_catalog=evidence_catalog,
    )
    if session.get("status") == "closed":
        before = dict(existing_normalized)
        after = dict(normalized)
        before.pop("follow_up_findings", None)
        after.pop("follow_up_findings", None)
        if before != after or len(normalized["follow_up_findings"]) == len(
            existing_normalized["follow_up_findings"]
        ):
            raise ScopeGuardError(
                "closed Scope Session only accepts appended follow_up_findings"
            )
    reconciled_branch = _text(request.get("reconciled_baseline_branch"))
    session["scope_contract"] = normalized
    session["scope_contract_sha256"] = git_scope.sha256_value(normalized)
    git_scope.update_scope_session(
        session,
        session_root,
        reconciled_baseline_branch=reconciled_branch,
        allow_closed_follow_up=session.get("status") == "closed",
    )
    persisted = git_scope.load_scope_session(
        scope_session_id, session_root, require_active=session.get("status") != "closed"
    )
    return {
        "status": (
            "follow_up_recorded" if session.get("status") == "closed" else "scope_session_updated"
        ),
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


def _verification_session_binding(
    session: Mapping[str, Any],
    *,
    expected_repository_root: Path | str | None,
    expected_primary_goal: str,
    expected_acceptance_criteria: list[Mapping[str, Any]] | None,
    scope_contract_sha256: str,
    required: bool,
) -> dict[str, Any]:
    if not required:
        return {"status": "not_required", "matches": True, "reason": ""}
    recorded_repository = Path(_text(session.get("repository_root"))).resolve(
        strict=True
    )
    try:
        workspace_mode = _text(session.get("workspace_mode")) or "git"
        expected_repository, _ = git_scope.workspace_root(
            Path(expected_repository_root or ""),
            required_mode=workspace_mode,
        )
    except (OSError, ValueError) as exc:
        return {
            "status": "blocked",
            "matches": False,
            "reason": "scope_session_repository_unverified",
            "detail": str(exc),
            "recorded_repository_root": str(recorded_repository),
        }
    baseline = session.get("scope_baseline")
    case_sensitive = not (
        isinstance(baseline, Mapping)
        and baseline.get("case_sensitive") is False
    )
    expected_repository_identity = git_scope.workspace_identity_sha256(
        expected_repository,
        workspace_mode=workspace_mode,
        case_sensitive=case_sensitive,
    )
    repository_matches = expected_repository_identity == _text(
        session.get("repository_identity_sha256")
    )
    provided_hash = _text(scope_contract_sha256)
    contract_hash_matches = bool(
        _raw_sha256(provided_hash)
        and provided_hash == _text(session.get("scope_contract_sha256"))
    )
    contract = session.get("scope_contract")
    kernel = contract.get("task_scope_kernel") if isinstance(contract, Mapping) else None
    if not isinstance(kernel, Mapping):
        raise ScopeGuardError("Scope Session task kernel is missing")
    goal = _text(expected_primary_goal)
    primary_goal_matches = bool(goal and goal == _text(kernel.get("primary_goal")))
    try:
        expected_acceptance = _normalize_acceptance(
            expected_acceptance_criteria,
            "expected_acceptance_criteria",
        )
    except ScopeGuardError as exc:
        return {
            "status": "blocked",
            "matches": False,
            "reason": "scope_session_task_binding_invalid",
            "detail": str(exc),
            "recorded_repository_root": str(recorded_repository),
            "expected_repository_root": str(expected_repository),
        }
    recorded_acceptance = [
        dict(item) for item in kernel.get("user_acceptance") or []
    ]
    acceptance_matches = sorted(
        expected_acceptance, key=lambda item: item["id"]
    ) == sorted(recorded_acceptance, key=lambda item: item["id"])
    reason = ""
    if not repository_matches:
        reason = "scope_session_repository_mismatch"
    elif not contract_hash_matches:
        reason = "scope_session_contract_mismatch"
    elif not primary_goal_matches or not acceptance_matches:
        reason = "scope_session_task_mismatch"
    matches = not reason
    return {
        "status": "bound" if matches else "blocked",
        "matches": matches,
        "reason": reason,
        "recorded_repository_root": str(recorded_repository),
        "expected_repository_root": str(expected_repository),
        "recorded_repository_identity_sha256": _text(
            session.get("repository_identity_sha256")
        ),
        "expected_repository_identity_sha256": expected_repository_identity,
        "workspace_mode": workspace_mode,
        "repository_matches": repository_matches,
        "provided_scope_contract_sha256": provided_hash,
        "recorded_scope_contract_sha256": _text(
            session.get("scope_contract_sha256")
        ),
        "scope_contract_hash_matches": contract_hash_matches,
        "expected_primary_goal": goal,
        "recorded_primary_goal": _text(kernel.get("primary_goal")),
        "primary_goal_matches": primary_goal_matches,
        "expected_acceptance": expected_acceptance,
        "recorded_acceptance": recorded_acceptance,
        "acceptance_matches": acceptance_matches,
        "task_kernel_sha256": _text(kernel.get("kernel_sha256")),
    }


def _binding_failure_audit(
    session: Mapping[str, Any], binding: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "status": "blocked",
        "reason": _text(binding.get("reason")) or "scope_session_binding_failed",
        "scope_session_id": _text(session.get("scope_session_id")),
        "scope_contract_sha256": _text(session.get("scope_contract_sha256")),
        "repository_root": _text(session.get("repository_root")),
        "workspace_mode": _text(session.get("workspace_mode")) or "git",
        "repository_identity_sha256": _text(
            session.get("repository_identity_sha256")
        ),
        "actual_changed_files": [],
        "blocked_files": [],
        "out_of_scope_files": [],
        "unmapped_changed_files": [],
        "verification_session_binding": dict(binding),
    }


def diagnose_session(
    scope_session_id: str,
    *,
    session_root: Path | None = None,
    expected_repository_root: Path | str | None = None,
    expected_primary_goal: str = "",
    expected_acceptance_criteria: list[Mapping[str, Any]] | None = None,
    scope_contract_sha256: str = "",
) -> dict[str, Any]:
    """Classify one persisted Session without rewriting, deleting, or reopening it."""

    base = {
        "status": "diagnosed",
        "scope_session_id": scope_session_id,
        "mutated": False,
        "auto_deleted": False,
    }
    try:
        path = git_scope._session_path(scope_session_id, session_root)
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ScopeGuardError("scope session must be an object")
        integrity = raw.get("session_integrity_sha256")
        if git_scope._with_integrity(raw).get(
            "session_integrity_sha256"
        ) != integrity:
            raise ScopeGuardError("scope session integrity mismatch")
        if (
            raw.get("schema_version") == git_scope.SESSION_SCHEMA_VERSION
            and raw.get("scope_session_id") == scope_session_id
        ):
            session = git_scope._validate_session_invariants(raw, scope_session_id)
            record_kind = "current"
        elif (
            raw.get("session_id") == scope_session_id
            and "schema_version" not in raw
        ):
            session = git_scope._migrate_legacy_scope_session(raw, scope_session_id)
            record_kind = "legacy"
        else:
            raise ScopeGuardError("scope session identity or schema is invalid")
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        return {
            **base,
            "classification": "corrupt",
            "reason": str(exc),
            "safe_to_auto_upgrade": False,
            "blocks_new_task": False,
            "recommended_action": "isolate_and_inspect",
        }

    common = {
        **base,
        "record_kind": record_kind,
        "persisted_status": _text(session.get("status")),
        "repository_root": _text(session.get("repository_root")),
        "workspace_mode": _text(session.get("workspace_mode")) or "git",
        "repository_identity_sha256": _text(
            session.get("repository_identity_sha256")
        ),
        "scope_contract_sha256": _text(session.get("scope_contract_sha256")),
    }
    if record_kind == "legacy":
        return {
            **common,
            "classification": "legacy",
            "reason": "integrity_valid_legacy_session",
            "safe_to_auto_upgrade": True,
            "blocks_new_task": False,
            "recommended_action": "load_to_upgrade",
        }
    if session.get("status") == "closed":
        return {
            **common,
            "classification": "closed",
            "reason": "session_already_closed",
            "safe_to_auto_upgrade": False,
            "blocks_new_task": False,
            "recommended_action": "start_new_scope_session",
        }

    updated_at = git_scope._parse_utc(session.get("updated_at"))
    if updated_at is None:
        return {
            **common,
            "classification": "corrupt",
            "reason": "scope session updated_at is invalid",
            "safe_to_auto_upgrade": False,
            "blocks_new_task": False,
            "recommended_action": "isolate_and_inspect",
        }
    now = git_scope._utc_now()
    age_seconds = max(0, int((now - updated_at).total_seconds()))
    live_leases = git_scope._live_active_write_leases(session, now=now)

    binding_requested = any(
        (
            expected_repository_root is not None,
            bool(_text(expected_primary_goal)),
            expected_acceptance_criteria is not None,
            bool(_text(scope_contract_sha256)),
        )
    )
    if binding_requested and not all(
        (
            expected_repository_root is not None,
            bool(_text(expected_primary_goal)),
            expected_acceptance_criteria is not None,
            bool(_text(scope_contract_sha256)),
        )
    ):
        binding = {
            "status": "blocked",
            "matches": False,
            "reason": "scope_session_task_binding_incomplete",
        }
    else:
        binding = _verification_session_binding(
            session,
            expected_repository_root=expected_repository_root,
            expected_primary_goal=expected_primary_goal,
            expected_acceptance_criteria=expected_acceptance_criteria,
            scope_contract_sha256=scope_contract_sha256,
            required=binding_requested,
        )
    if binding_requested and binding.get("matches") is not True:
        return {
            **common,
            "classification": "foreign-task",
            "reason": _text(binding.get("reason"))
            or "scope_session_task_mismatch",
            "safe_to_auto_upgrade": False,
            "blocks_new_task": bool(live_leases)
            and binding.get("repository_matches") is True,
            "recommended_action": "start_new_scope_session",
            "age_seconds": age_seconds,
            "stale_after_seconds": SCOPE_SESSION_STALE_AFTER_SECONDS,
            "has_live_write_lease": bool(live_leases),
            "verification_session_binding": binding,
        }
    stale = (
        age_seconds > SCOPE_SESSION_STALE_AFTER_SECONDS and not live_leases
    )
    if stale:
        return {
            **common,
            "classification": "stale",
            "reason": "inactive_session_exceeded_stale_threshold",
            "safe_to_auto_upgrade": False,
            "blocks_new_task": False,
            "recommended_action": "resume_with_matching_task_or_isolate",
            "age_seconds": age_seconds,
            "stale_after_seconds": SCOPE_SESSION_STALE_AFTER_SECONDS,
            "has_live_write_lease": False,
            "verification_session_binding": binding,
        }
    classification = "same-task-resume" if binding_requested else "active"
    return {
        **common,
        "classification": classification,
        "reason": (
            "task_and_scope_binding_match"
            if binding_requested
            else "active_session"
        ),
        "safe_to_auto_upgrade": False,
        "blocks_new_task": bool(live_leases),
        "recommended_action": (
            "resume_existing_session" if binding_requested else "inspect_active_owner"
        ),
        "age_seconds": age_seconds,
        "stale_after_seconds": SCOPE_SESSION_STALE_AFTER_SECONDS,
        "has_live_write_lease": bool(live_leases),
        "verification_session_binding": binding,
    }


def audit_diff(
    scope_session_id: str,
    *,
    claimed_changed_files: list[str] | None = None,
    change_scope_map: list[Mapping[str, Any]] | None = None,
    support_evidence_catalog: Mapping[str, Mapping[str, Any]] | None = None,
    acceptance_evidence: list[Mapping[str, Any]] | None = None,
    verification_status: str = "",
    completion_result: str = "",
    scope_contract_sha256: str = "",
    phase: str = "pre_verification",
    session_root: Path | None = None,
    expected_repository_root: Path | str | None = None,
    expected_primary_goal: str = "",
    expected_acceptance_criteria: list[Mapping[str, Any]] | None = None,
    require_verification_binding: bool = False,
    trusted_completion_receipt: TrustedScopePrecloseReceipt | None = None,
) -> dict[str, Any]:
    try:
        session = git_scope.load_scope_session(scope_session_id, session_root)
        binding = _verification_session_binding(
            session,
            expected_repository_root=expected_repository_root,
            expected_primary_goal=expected_primary_goal,
            expected_acceptance_criteria=expected_acceptance_criteria,
            scope_contract_sha256=scope_contract_sha256,
            required=require_verification_binding,
        )
        if binding.get("matches") is not True:
            return _binding_failure_audit(session, binding)
        actual_diff = git_scope.calculate_actual_diff(session)
        if (
            actual_diff.get("status") != "in_scope"
            or actual_diff.get("scope_baseline_status") == "unavailable"
        ):
            unavailable = dict(actual_diff)
            unavailable.update(
                {
                    "status": "unverified",
                    "reason": _text(actual_diff.get("reason"))
                    or "scope_baseline_unavailable",
                    "scope_session_id": session["scope_session_id"],
                    "scope_contract_sha256": session[
                        "scope_contract_sha256"
                    ],
                    "repository_root": session["repository_root"],
                    "repository_identity_sha256": session[
                        "repository_identity_sha256"
                    ],
                    "workspace_mode": session.get("workspace_mode", "git"),
                    "actual_diff": dict(actual_diff),
                    "verification_session_binding": binding,
                }
            )
            return unavailable
        result = _build_scope_audit(
            session,
            actual_diff,
            claimed_changed_files=claimed_changed_files,
            change_scope_map=change_scope_map,
            support_evidence_catalog=support_evidence_catalog,
            acceptance_evidence=acceptance_evidence,
            verification_status=verification_status,
            completion_result=completion_result,
            scope_contract_sha256=scope_contract_sha256,
            phase=phase,
            session_root=session_root,
            trusted_completion_receipt=trusted_completion_receipt,
        )
        result["verification_session_binding"] = binding
        return result
    finally:
        if phase == "final" and type(
            trusted_completion_receipt
        ) is TrustedScopePrecloseReceipt:
            _ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS.pop(
                id(trusted_completion_receipt), None
            )


def reclassify_audit(
    scope_session_id: str,
    prior_audit: Mapping[str, Any],
    *,
    claimed_changed_files: list[str] | None = None,
    change_scope_map: list[Mapping[str, Any]] | None = None,
    support_evidence_catalog: Mapping[str, Mapping[str, Any]] | None = None,
    acceptance_evidence: list[Mapping[str, Any]] | None = None,
    verification_status: str = "",
    completion_result: str = "",
    scope_contract_sha256: str = "",
    phase: str = "pre_verification",
    session_root: Path | None = None,
    expected_repository_root: Path | str | None = None,
    expected_primary_goal: str = "",
    expected_acceptance_criteria: list[Mapping[str, Any]] | None = None,
    require_verification_binding: bool = False,
    trusted_completion_receipt: TrustedScopePrecloseReceipt | None = None,
) -> dict[str, Any]:
    """Reclassify one canonical observation without sampling Git again."""

    session = git_scope.load_scope_session(scope_session_id, session_root)
    binding = _verification_session_binding(
        session,
        expected_repository_root=expected_repository_root,
        expected_primary_goal=expected_primary_goal,
        expected_acceptance_criteria=expected_acceptance_criteria,
        scope_contract_sha256=scope_contract_sha256,
        required=require_verification_binding,
    )
    if binding.get("matches") is not True:
        return _binding_failure_audit(session, binding)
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
    result = _build_scope_audit(
        session,
        actual_diff,
        claimed_changed_files=claimed_changed_files,
        change_scope_map=change_scope_map,
        support_evidence_catalog=support_evidence_catalog,
        acceptance_evidence=acceptance_evidence,
        verification_status=verification_status,
        completion_result=completion_result,
        scope_contract_sha256=scope_contract_sha256,
        phase=phase,
        session_root=session_root,
        trusted_completion_receipt=trusted_completion_receipt,
    )
    result["verification_session_binding"] = binding
    return result


def _trusted_completion_binding_problems(
    receipt: Any,
    session: Mapping[str, Any],
    canonical_contract: Mapping[str, Any],
    actual_diff: Mapping[str, Any],
    *,
    verification_status: str,
    completion_result: str,
) -> list[str]:
    problems = _trusted_scope_preclose_receipt_problems(receipt)
    if type(receipt) is not TrustedScopePrecloseReceipt:
        return problems
    kernel = canonical_contract.get("task_scope_kernel")
    if not isinstance(kernel, Mapping):
        return [*problems, "current Scope task kernel is missing"]
    expected = {
        "scope_session_id": _text(session.get("scope_session_id")),
        "scope_contract_sha256": _text(session.get("scope_contract_sha256")),
        "repository_identity_sha256": _text(
            session.get("repository_identity_sha256")
        ),
        "task_kernel_sha256": _text(kernel.get("kernel_sha256")),
        "final_task_diff_sha256": _text(actual_diff.get("task_diff_sha256")),
        "acceptance_sha256": git_scope.sha256_value(
            sorted(
                [dict(item) for item in kernel.get("user_acceptance") or []],
                key=lambda item: item.get("id", ""),
            )
        ),
        "verification_status": _text(verification_status).casefold(),
        "completion_result": _text(completion_result),
    }
    for field, value in expected.items():
        if getattr(receipt, field) != value:
            problems.append(f"completion receipt {field} does not match final Scope")
    return problems


def _verified_completion_material(
    receipt: TrustedScopePrecloseReceipt,
) -> dict[str, str]:
    return {
        "scope_session_id": receipt.scope_session_id,
        "scope_contract_sha256": receipt.scope_contract_sha256,
        "repository_identity_sha256": receipt.repository_identity_sha256,
        "task_kernel_sha256": receipt.task_kernel_sha256,
        "final_task_diff_sha256": receipt.final_task_diff_sha256,
        "verification_context_sha256": receipt.verification_context_sha256,
        "gate_result_sha256": receipt.gate_result_sha256,
        "acceptance_result_sha256": receipt.acceptance_result_sha256,
        "preclose_receipt_sha256": receipt.receipt_sha256,
    }


def _verified_completion_record_problems(
    record: Any,
    receipt: TrustedScopePrecloseReceipt,
) -> list[str]:
    if not isinstance(record, Mapping):
        return ["verified completion record is missing"]
    problems: list[str] = []
    try:
        git_scope._validate_verified_completion_record(record)
    except (RuntimeError, ValueError) as exc:
        problems.append(str(exc))
        return problems
    for field, value in _verified_completion_material(receipt).items():
        if record.get(field) != value:
            problems.append(f"verified completion {field} does not match pre-close receipt")
    return problems


def _build_scope_audit(
    session: Mapping[str, Any],
    actual_diff: Mapping[str, Any],
    *,
    claimed_changed_files: list[str] | None,
    change_scope_map: list[Mapping[str, Any]] | None,
    support_evidence_catalog: Mapping[str, Mapping[str, Any]] | None,
    acceptance_evidence: list[Mapping[str, Any]] | None,
    verification_status: str,
    completion_result: str,
    scope_contract_sha256: str,
    phase: str,
    session_root: Path | None,
    trusted_completion_receipt: TrustedScopePrecloseReceipt | None,
) -> dict[str, Any]:
    contract = dict(session["scope_contract"])
    canonical_contract = _normalize_contract(
        Path(session["repository_root"]),
        contract,
        case_sensitive=session["scope_baseline"].get("case_sensitive", True),
        allow_legacy_input=True,
        immutable_derived_acceptance=contract.get("derived_acceptance") or [],
        immutable_follow_up_findings=contract.get("follow_up_findings") or [],
    )
    payload = {
        **canonical_contract,
        "repository_root": session["repository_root"],
        "case_sensitive": session["scope_baseline"].get("case_sensitive", True),
        "actual_changed_files": actual_diff.get("actual_changed_files", []),
        "claimed_changed_files": claimed_changed_files or [],
        "change_scope_map": change_scope_map or [],
        "support_evidence_catalog": dict(support_evidence_catalog or {}),
    }
    result = evaluate_scope_lock(payload)
    # Keep the already-validated, replayable inputs separate from the normalized
    # audit projection.  The latter intentionally contains derived authority
    # fields such as support_evidence.validation_status and must never be fed
    # back into the public audit input contract.
    scope_review_inputs = {
        "schema_version": "wuyong-scope-review-input/v1",
        "audit_phase": "pre_verification",
        "scope_session_id": session["scope_session_id"],
        "scope_contract_sha256": session["scope_contract_sha256"],
        "repository_identity_sha256": session["repository_identity_sha256"],
        "task_binding": {
            "task_kernel_sha256": canonical_contract["task_scope_kernel"][
                "kernel_sha256"
            ],
            "expected_primary_goal": canonical_contract["task_scope_kernel"][
                "primary_goal"
            ],
            "expected_acceptance_criteria": [
                dict(item)
                for item in canonical_contract["task_scope_kernel"][
                    "user_acceptance"
                ]
            ],
        },
        "claimed_changed_files": list(result.get("claimed_changed_files") or []),
        "change_scope_map": json.loads(
            stable_json(list(change_scope_map or []))
        ),
        "support_evidence_catalog": json.loads(
            stable_json(dict(support_evidence_catalog or {}))
        ),
    }
    result.update(
        {
            "scope_session_id": session["scope_session_id"],
            "scope_contract": canonical_contract,
            "scope_contract_sha256": session["scope_contract_sha256"],
            "repository_identity_sha256": session["repository_identity_sha256"],
            "workspace_mode": session.get("workspace_mode", "git"),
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
            "scope_review_inputs": scope_review_inputs,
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
    if phase == "final":
        modern_completion = contract.get("scope_semantics_version") == 4
        if modern_completion:
            catalog = _normalize_catalog(support_evidence_catalog)
            kernel = canonical_contract["task_scope_kernel"]
            user_ids = {item["id"] for item in kernel["user_acceptance"]}
            validated_acceptance, missing_acceptance, failed_acceptance = _validated_acceptance_passes(
                acceptance_evidence,
                catalog=catalog,
                repository=Path(session["repository_root"]),
                acceptance_ids=user_ids,
            )
            verification_state = _text(verification_status).casefold()
            completion_receipt_problems = _trusted_completion_binding_problems(
                trusted_completion_receipt,
                session,
                canonical_contract,
                actual_diff,
                verification_status=verification_status,
                completion_result=completion_result,
            )
            trusted_completion = not completion_receipt_problems
            result["trusted_completion_receipt_problems"] = (
                completion_receipt_problems
            )
            catalog_failure = _catalog_has_verification_failure(
                catalog, Path(session["repository_root"])
            )
            verified = verification_state == "pass"
            completed_result = _text(completion_result)
            completion_ready = (
                verified
                and bool(completed_result)
                and trusted_completion
            )
            if result.get("status") == "in_scope" and completion_ready:
                assert isinstance(
                    trusted_completion_receipt, TrustedScopePrecloseReceipt
                )
                try:
                    persisted_projection, completion_warnings = (
                        git_scope._close_scope_session_with_verified_completion(
                        dict(session),
                        session_root,
                        _verified_completion_material(
                            trusted_completion_receipt
                        ),
                    )
                    )
                finally:
                    _ISSUED_TRUSTED_SCOPE_PRECLOSE_RECEIPTS.pop(
                        id(trusted_completion_receipt), None
                    )
                try:
                    persisted = git_scope.load_scope_session(
                        _text(session.get("scope_session_id")),
                        session_root,
                        require_active=False,
                    )
                except git_scope.ScopeSessionUnavailableError as exc:
                    # The close helper validates the exact persisted projection
                    # before its atomic write. A later read failure must not turn
                    # a completed close into an unrecoverable ambiguous result.
                    persisted = persisted_projection
                    completion_warnings = [
                        *completion_warnings,
                        "closed Session reload failed; used atomically persisted projection: "
                        + str(exc),
                    ]
                completion_record = persisted.get("verified_completion_record")
                completion_record_problems = _verified_completion_record_problems(
                    completion_record,
                    trusted_completion_receipt,
                )
                if persisted.get("status") != "closed":
                    completion_record_problems.append(
                        "verified completion Session is not closed"
                    )
                if completion_record_problems:
                    raise ScopeGuardError(completion_record_problems[0])
                assert isinstance(completion_record, Mapping)
                validated_acceptance = [
                    {
                        "acceptance_id": item["id"],
                        "evidence_digest": (
                            "sha256:" + _text(completion_record.get("record_sha256"))
                        ),
                    }
                    for item in kernel["user_acceptance"]
                ]
                result.update(
                    {
                        "status": "in_scope",
                        "task_complete": True,
                        "session_closed": True,
                        "verified_completion_record": dict(completion_record),
                        "completion_warnings": completion_warnings,
                        "completion_stop": {
                            "status": "task_complete",
                            "action": "stop",
                            "stop_modifying": True,
                            "result": completed_result,
                            "verification_status": "pass",
                            "acceptance_evidence": validated_acceptance,
                            "missing_acceptance_ids": [],
                            "failed_acceptance_evidence": [],
                        },
                    }
                )
            elif result.get("status") == "in_scope" and verification_state in {
                "blocked",
                "timeout",
                "timed_out",
            }:
                timed_out = verification_state in {"timeout", "timed_out"}
                result.update(
                    {
                        "status": "blocked",
                        "reason": "verification_timeout" if timed_out else "verification_blocked",
                        "task_complete": False,
                        "session_closed": False,
                        "completion_stop": {
                            "status": "verification_timeout" if timed_out else "verification_blocked",
                            "action": "stop",
                            "stop_modifying": True,
                            "result": completed_result,
                            "verification_status": verification_state,
                            "acceptance_evidence": validated_acceptance,
                            "missing_acceptance_ids": missing_acceptance,
                            "failed_acceptance_evidence": failed_acceptance,
                        },
                    }
                )
            elif result.get("status") == "in_scope" and (
                verification_state in {
                    "fail",
                    "failed",
                }
                or (verification_state == "partial" and catalog_failure)
                or failed_acceptance
            ):
                failure_reason = (
                    "verification_failed"
                    if verification_state in {"fail", "failed"}
                    or (verification_state == "partial" and catalog_failure)
                    else "acceptance_failed"
                )
                result.update(
                    {
                        "status": "unverified",
                        "reason": failure_reason,
                        "task_complete": False,
                        "session_closed": False,
                        "completion_stop": {
                            "status": failure_reason,
                            "action": "fix_from_verification_evidence",
                            "stop_modifying": False,
                            "result": completed_result,
                            "verification_status": verification_state,
                            "acceptance_evidence": validated_acceptance,
                            "missing_acceptance_ids": missing_acceptance,
                            "failed_acceptance_evidence": failed_acceptance,
                        },
                    }
                )
            elif result.get("status") == "in_scope":
                trusted_reason = (
                    "trusted_verification_result_required"
                    if verification_state == "pass"
                    and trusted_completion_receipt is None
                    else "trusted_verification_result_invalid"
                    if verification_state == "pass"
                    else "completion_evidence_incomplete"
                )
                result.update(
                    {
                        "status": "unverified",
                        "reason": trusted_reason,
                        "task_complete": False,
                        "session_closed": False,
                        "completion_stop": {
                            "status": "verification_required",
                            "action": "verify",
                            "stop_modifying": True,
                            "result": completed_result,
                            "verification_status": _text(verification_status) or "missing",
                            "acceptance_evidence": validated_acceptance,
                            "missing_acceptance_ids": missing_acceptance,
                            "failed_acceptance_evidence": failed_acceptance,
                        },
                    }
                )
            else:
                result.update(
                    {
                        "task_complete": False,
                        "session_closed": False,
                        "completion_stop": {
                            "status": "scope_blocked",
                            "action": "stop",
                            "stop_modifying": True,
                            "result": completed_result,
                            "verification_status": _text(verification_status) or "missing",
                            "acceptance_evidence": validated_acceptance,
                            "missing_acceptance_ids": missing_acceptance,
                            "failed_acceptance_evidence": failed_acceptance,
                        },
                    }
                )
        elif result.get("status") == "in_scope":
            result.update(
                {
                    "status": "unverified",
                    "reason": "trusted_verification_result_required",
                    "task_complete": False,
                    "session_closed": False,
                }
            )
        else:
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
        description="Record a workspace baseline and audit final task scope drift."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    evaluate_parser = subparsers.add_parser("evaluate")
    _add_input(evaluate_parser)
    create_parser = subparsers.add_parser("create-session")
    _add_input(create_parser)
    create_root = create_parser.add_mutually_exclusive_group(required=True)
    create_root.add_argument("--workspace-root")
    create_root.add_argument(
        "--repository-root",
        help="Backward-compatible alias for --workspace-root.",
    )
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
    diagnose_parser = subparsers.add_parser("diagnose-session")
    _add_input(diagnose_parser)
    diagnose_parser.add_argument("--scope-session-id", required=True)
    args = parser.parse_args(argv)
    try:
        payload = _read_payload(args)
        root = Path(args.session_root) if args.session_root else None
        if args.command == "evaluate":
            result = evaluate_scope_lock(payload)
        elif args.command == "create-session":
            result = create_session(
                Path(args.workspace_root or args.repository_root),
                payload,
                session_root=root,
            )
        elif args.command == "update-session":
            result = update_session(args.scope_session_id, payload, session_root=root)
        elif args.command == "register-active-writes":
            result = register_active_writes(args.scope_session_id, payload, session_root=root)
        elif args.command == "unregister-active-writes":
            result = unregister_active_writes(args.scope_session_id, payload, session_root=root)
        elif args.command == "diagnose-session":
            result = diagnose_session(
                args.scope_session_id,
                session_root=root,
                expected_repository_root=payload.get("expected_repository_root"),
                expected_primary_goal=_text(payload.get("expected_primary_goal")),
                expected_acceptance_criteria=payload.get(
                    "expected_acceptance_criteria"
                ),
                scope_contract_sha256=_text(
                    payload.get("scope_contract_sha256")
                ),
            )
        else:
            result = audit_diff(
                args.scope_session_id,
                claimed_changed_files=payload.get("claimed_changed_files") or [],
                change_scope_map=payload.get("change_scope_map") or [],
                support_evidence_catalog=payload.get("support_evidence_catalog") or {},
                acceptance_evidence=payload.get("acceptance_evidence") or [],
                verification_status=_text(payload.get("verification_status")),
                completion_result=_text(payload.get("completion_result")),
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
        "follow_up_recorded",
        "write_set_registered",
        "write_set_released",
        "active",
        "diagnosed",
    } or result.get("scope_baseline_status") == "available" else 2


if __name__ == "__main__":
    raise SystemExit(main())
