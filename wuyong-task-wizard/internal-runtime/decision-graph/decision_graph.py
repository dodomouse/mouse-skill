#!/usr/bin/env python3
"""Deterministic Decision / Execution Graph for admitted Managed Workflows.

This package owns immutable engineering Decision records and relationship
semantics. Canonical workflow, business, artifact, policy and verification data
remain with their existing owners; graph nodes contain references only.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import unicodedata
from typing import Any, Callable, Iterable, Mapping, Sequence


STORE_SCHEMA_VERSION = "wuyong-decision-graph-store/v1"
DECISION_SCHEMA_VERSION = "wuyong-decision/v1"
NODE_SCHEMA_VERSION = "wuyong-decision-graph-node/v1"
RELATIONSHIP_SCHEMA_VERSION = "wuyong-decision-graph-relationship/v1"
PROJECTION_SCHEMA_VERSION = "wuyong-decision-graph-projection/v1"
MAX_STORE_BYTES = 16 * 1024 * 1024
MAX_PROJECTION_BYTES = 32 * 1024 * 1024

NODE_TYPES = frozenset(
    {"Task", "Decision", "Claim", "Source", "Policy", "WorkUnit", "Artifact", "Verification"}
)
EDGE_TYPES = frozenset(
    {
        "BASED_ON",
        "DERIVED_FROM",
        "CAUSES",
        "DEPENDS_ON",
        "PRODUCED",
        "VERIFIED_BY",
        "GOVERNED_BY",
        "INVALIDATED_BY",
        "SUPERSEDES",
        "BLOCKED_BY",
        "AFFECTS",
        "SATISFIES",
        "VIOLATES",
    }
)
VERIFICATION_RESULTS = frozenset(
    {"pass", "partial", "blocked", "unverified", "waived_by_user"}
)
AUTHORITY_LEVELS = frozenset({"observed", "proposed", "accepted"})
FORBIDDEN_REASONING_FIELDS = frozenset(
    {
        "chain_of_thought",
        "hidden_reasoning",
        "internal_reasoning",
        "thinking_trace",
        "model_scratchpad",
        "raw_reasoning_tokens",
        "reasoning_tokens",
        "model_confidence",
    }
)
FORBIDDEN_REASONING_FIELD_KEYS = frozenset(
    re.sub(r"[^a-z0-9]", "", item) for item in FORBIDDEN_REASONING_FIELDS
)
SAFE_KEY = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,126}[A-Za-z0-9])?\Z")
CATEGORY = re.compile(r"[a-z](?:[a-z0-9_]{0,62}[a-z0-9])?\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
RFC3339_UTC = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\Z"
)

CANONICAL_OWNER = {
    "Task": "wuyong-workflow-runtime",
    "Decision": "wuyong-decision-graph",
    "Claim": "wuyong-business-map",
    "Source": "wuyong-business-map",
    "Policy": "wuyong-policy-enforcer",
    "WorkUnit": "wuyong-workflow-runtime",
    "Artifact": "wuyong-artifact-provenance",
    "Verification": "wuyong-verification-gate",
}

EDGE_ENDPOINTS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "BASED_ON": (frozenset({"Decision"}), frozenset({"Task", "Claim", "Source", "Policy", "Artifact"})),
    "DERIVED_FROM": (frozenset({"Claim"}), frozenset({"Source"})),
    "CAUSES": (frozenset({"Task", "Decision"}), frozenset({"Decision", "WorkUnit"})),
    "DEPENDS_ON": (frozenset({"Decision", "WorkUnit"}), frozenset({"Decision", "WorkUnit"})),
    "PRODUCED": (frozenset({"WorkUnit"}), frozenset({"Artifact"})),
    "VERIFIED_BY": (frozenset({"Decision", "WorkUnit", "Artifact"}), frozenset({"Verification"})),
    "GOVERNED_BY": (frozenset({"Decision", "WorkUnit"}), frozenset({"Policy"})),
    "INVALIDATED_BY": (
        frozenset({"Decision", "Claim", "Source", "Policy", "Artifact", "Verification"}),
        frozenset({"Decision", "Claim", "Source", "Policy", "Artifact", "Verification"}),
    ),
    "SUPERSEDES": (frozenset({"Decision"}), frozenset({"Decision"})),
    "BLOCKED_BY": (
        frozenset({"Decision", "WorkUnit"}),
        frozenset({"Claim", "Policy", "Artifact", "Verification"}),
    ),
    "AFFECTS": (
        frozenset({"Decision", "Claim", "Policy", "Artifact", "WorkUnit"}),
        frozenset({"Decision", "WorkUnit", "Artifact", "Verification"}),
    ),
    "SATISFIES": (frozenset({"Decision", "WorkUnit", "Verification"}), frozenset({"Policy"})),
    "VIOLATES": (frozenset({"Decision", "WorkUnit", "Verification"}), frozenset({"Policy"})),
}
EXACT_EDGE_ENDPOINT_PAIRS: dict[str, frozenset[tuple[str, str]]] = {
    "CAUSES": frozenset({("Task", "Decision"), ("Decision", "WorkUnit")}),
    "DEPENDS_ON": frozenset({("Decision", "Decision"), ("WorkUnit", "WorkUnit")}),
}

# Stored grammar follows human-readable predicates. Traversal normalizes each
# edge to cause -> affected object. SUPERSEDES is a separate Decision DAG.
CAUSAL_ORIENTATION = {
    "BASED_ON": "target_to_source",
    "DERIVED_FROM": "target_to_source",
    "CAUSES": "source_to_target",
    "DEPENDS_ON": "target_to_source",
    "PRODUCED": "source_to_target",
    "VERIFIED_BY": "source_to_target",
    "GOVERNED_BY": "target_to_source",
    "BLOCKED_BY": "target_to_source",
    "AFFECTS": "source_to_target",
    "SATISFIES": "target_to_source",
    "VIOLATES": "target_to_source",
}
CAUSAL_DAG_EDGE_TYPES = frozenset(set(CAUSAL_ORIENTATION) - {"AFFECTS"})


class DecisionGraphError(ValueError):
    """A Decision Graph contract or integrity invariant was violated."""


class ProjectionCommitError(DecisionGraphError):
    """Canonical records committed but their rebuildable projection did not."""

    def __init__(self, message: str, *, store_digest: str):
        self.store_digest = store_digest
        super().__init__(message)


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise DecisionGraphError(f"cannot load required runtime: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_PACKAGE_ROOT = Path(__file__).resolve().parent
_TASK_WIZARD_ROOT = _PACKAGE_ROOT.parents[1]
_REPOSITORY_ROOT = _TASK_WIZARD_ROOT.parent
_GRAPH_IR: Any | None = None
_SECURE_IO: Any | None = None
_WORKFLOW_RUNTIME: Any | None = None
_MANAGED_INTEGRATION: Any | None = None


def graph_ir() -> Any:
    global _GRAPH_IR
    if _GRAPH_IR is None:
        _GRAPH_IR = _load_module(
            "wuyong_decision_graph_ir",
            _PACKAGE_ROOT.parent / "graph-ir" / "unified_graph_ir.py",
        )
    return _GRAPH_IR


def secure_io() -> Any:
    global _SECURE_IO
    if _SECURE_IO is None:
        _SECURE_IO = _load_module(
            "wuyong_decision_graph_secure_io",
            _TASK_WIZARD_ROOT
            / "internal-modules"
            / "wuyong-task-context"
            / "scripts"
            / "secure_control_file.py",
        )
    return _SECURE_IO


def workflow_runtime() -> Any:
    global _WORKFLOW_RUNTIME
    if _WORKFLOW_RUNTIME is None:
        _WORKFLOW_RUNTIME = _load_module(
            "wuyong_decision_graph_workflow_runtime",
            _REPOSITORY_ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_orchestrator.py",
        )
    return _WORKFLOW_RUNTIME


def managed_integration() -> Any:
    global _MANAGED_INTEGRATION
    if _MANAGED_INTEGRATION is None:
        _MANAGED_INTEGRATION = _load_module(
            "wuyong_decision_graph_managed_integration",
            _PACKAGE_ROOT / "managed_integration.py",
        )
    return _MANAGED_INTEGRATION


def managed_task_ref(workflow_state: Mapping[str, Any]) -> dict[str, Any]:
    return managed_integration().managed_task_ref(
        sys.modules[__name__], workflow_state
    )


def managed_work_unit_ref(
    workflow_state: Mapping[str, Any], work_unit_id: str
) -> dict[str, Any]:
    return managed_integration().managed_work_unit_ref(
        sys.modules[__name__], workflow_state, work_unit_id
    )


def activate_managed_decision_trace(
    workflow_state_path: str | os.PathLike[str], **kwargs: Any
) -> dict[str, Any]:
    return managed_integration().activate_managed_decision_trace(
        sys.modules[__name__], workflow_state_path, **kwargs
    )


def capture_managed_decision(
    workflow_state_path: str | os.PathLike[str], **kwargs: Any
) -> dict[str, Any]:
    return managed_integration().capture_managed_decision(
        sys.modules[__name__], workflow_state_path, **kwargs
    )


def sync_managed_decision_graph(
    workflow_state_path: str | os.PathLike[str], **kwargs: Any
) -> dict[str, Any]:
    return managed_integration().sync_managed_decision_graph(
        sys.modules[__name__], workflow_state_path, **kwargs
    )


def build_managed_verification_subjects(
    workflow_state_path: str | os.PathLike[str], **kwargs: Any
) -> list[dict[str, Any]]:
    return managed_integration().build_managed_verification_subjects(
        sys.modules[__name__], workflow_state_path, **kwargs
    )


def validate_managed_graph(
    workflow_state_path: str | os.PathLike[str], **kwargs: Any
) -> dict[str, Any]:
    return managed_integration().validate_managed_graph(
        sys.modules[__name__], workflow_state_path, **kwargs
    )


def validate_canonical_closure(
    store: Mapping[str, Any],
    indexes: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> list[dict[str, str]]:
    return managed_integration().validate_canonical_closure(
        sys.modules[__name__], store, indexes
    )


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_payload(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _normalize_namespace(value: Any) -> str:
    if not isinstance(value, str):
        raise DecisionGraphError("namespace must be text")
    normalized = unicodedata.normalize("NFC", value).strip().replace("\\", "/")
    return re.sub(r"\s+", " ", normalized)


def _record_material(record: Mapping[str, Any]) -> dict[str, Any]:
    material = deepcopy(dict(record))
    material.pop("record_id", None)
    material.pop("record_digest", None)
    return material


def _seal_record(record: Mapping[str, Any]) -> dict[str, Any]:
    sealed = deepcopy(dict(record))
    digest = sha256_payload(_record_material(sealed))
    sealed["record_id"] = f"record:{digest}"
    sealed["record_digest"] = digest
    return sealed


def _store_material(store: Mapping[str, Any]) -> dict[str, Any]:
    material = deepcopy(dict(store))
    material.pop("store_digest", None)
    material["records"] = sorted(
        (deepcopy(item) for item in material.get("records", [])),
        key=lambda item: str(item.get("record_id", "")),
    )
    return material


def _seal_store(store: Mapping[str, Any]) -> dict[str, Any]:
    sealed = _store_material(store)
    sealed["store_digest"] = sha256_payload(sealed)
    return sealed


def _projection_material(projection: Mapping[str, Any]) -> dict[str, Any]:
    material = deepcopy(dict(projection))
    material.pop("projection_digest", None)
    return material


def _parse_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not RFC3339_UTC.fullmatch(value):
        raise DecisionGraphError(
            f"{field} timestamp must use canonical RFC 3339 UTC syntax ending in Z"
        )
    try:
        result = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise DecisionGraphError(f"{field} is not a valid timestamp") from exc
    if result.tzinfo != timezone.utc:
        raise DecisionGraphError(f"{field} must use UTC")
    return result


def _require_exact_fields(
    value: Mapping[str, Any], required: Iterable[str], allowed: Iterable[str], field: str
) -> None:
    actual = set(value)
    missing = sorted(set(required) - actual)
    extra = sorted(actual - set(allowed))
    if missing:
        raise DecisionGraphError(f"{field} is missing fields: {', '.join(missing)}")
    if extra:
        raise DecisionGraphError(f"{field} contains unknown fields: {', '.join(extra)}")


def _check_forbidden_reasoning(value: Any, path: str = "$") -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            normalized = str(key).strip().casefold()
            collapsed = re.sub(r"[^a-z0-9]", "", normalized)
            if normalized in FORBIDDEN_REASONING_FIELDS or collapsed in FORBIDDEN_REASONING_FIELD_KEYS:
                raise DecisionGraphError(f"forbidden reasoning field at {path}.{key}")
            _check_forbidden_reasoning(nested, f"{path}.{key}")
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            _check_forbidden_reasoning(nested, f"{path}[{index}]")


def _validate_summary(value: Any, field: str, *, required: bool = True) -> str:
    if not isinstance(value, str):
        raise DecisionGraphError(f"{field} must be text")
    rendered = value.strip()
    if required and not rendered:
        raise DecisionGraphError(f"{field} must not be empty")
    if len(rendered) > 2000:
        raise DecisionGraphError(f"{field} exceeds 2000 characters")
    return rendered


def _validate_relative_path(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise DecisionGraphError(f"{field} must be a canonical POSIX-style relative path")
    if len(value) > 1024:
        raise DecisionGraphError(f"{field} exceeds 1024 characters")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise DecisionGraphError(f"{field} escapes the repository-relative path boundary")
    if re.match(r"^[A-Za-z]:", value):
        raise DecisionGraphError(f"{field} must not be an absolute Windows path")
    if value != path.as_posix():
        raise DecisionGraphError(f"{field} must use canonical relative syntax")
    return value


def validate_canonical_ref(node_type: str, value: Any) -> dict[str, Any]:
    if not isinstance(node_type, str) or node_type not in NODE_TYPES:
        raise DecisionGraphError(f"unknown node type: {node_type}")
    if not isinstance(value, Mapping):
        raise DecisionGraphError(f"{node_type} canonical_ref must be an object")
    allowed = {
        "owner", "canonical_id", "sha256", "status", "completion_status", "ref_kind"
    }
    _require_exact_fields(value, {"owner", "canonical_id"}, allowed, f"{node_type}.canonical_ref")
    result = deepcopy(dict(value))
    if result["owner"] != CANONICAL_OWNER[node_type]:
        raise DecisionGraphError(
            f"{node_type} canonical_ref owner must be {CANONICAL_OWNER[node_type]}"
        )
    canonical_id = result.get("canonical_id")
    if not isinstance(canonical_id, str) or not canonical_id or len(canonical_id) > 256:
        raise DecisionGraphError(f"{node_type}.canonical_ref.canonical_id is invalid")
    digest = result.get("sha256")
    if digest is not None and (not isinstance(digest, str) or not DIGEST.fullmatch(digest)):
        raise DecisionGraphError(f"{node_type}.canonical_ref.sha256 is invalid")
    status = result.get("status")
    if status is not None and (
        not isinstance(status, str) or status not in VERIFICATION_RESULTS
    ):
        raise DecisionGraphError(f"{node_type}.canonical_ref.status is invalid")
    completion_status = result.get("completion_status")
    if completion_status is not None and (
        not isinstance(completion_status, str)
        or completion_status not in VERIFICATION_RESULTS
    ):
        raise DecisionGraphError(
            f"{node_type}.canonical_ref.completion_status is invalid"
        )
    ref_kind = result.get("ref_kind")
    if ref_kind is not None and (
        not isinstance(ref_kind, str) or not ref_kind or len(ref_kind) > 64
    ):
        raise DecisionGraphError(f"{node_type}.canonical_ref.ref_kind is invalid")
    if node_type in {"Artifact", "Verification", "Policy", "Decision"} and digest is None:
        raise DecisionGraphError(f"{node_type} canonical_ref requires sha256")
    if node_type == "Verification":
        if status is None or ref_kind != "acceptance_criterion":
            raise DecisionGraphError(
                "Verification canonical_ref requires an exact acceptance-criterion status"
            )
    elif status is not None or completion_status is not None:
        raise DecisionGraphError(
            "only Verification canonical_ref may contain verification statuses"
        )
    return result


def stable_node_ref_id(namespace: str, node_type: str, canonical_ref: Mapping[str, Any]) -> str:
    validated = validate_canonical_ref(node_type, canonical_ref)
    return graph_ir().stable_node_id(namespace, node_type.lower(), canonical_json(validated))


def stable_decision_id(namespace: str, task_ref: Mapping[str, Any], decision_key: str) -> str:
    validated = validate_canonical_ref("Task", task_ref)
    if not isinstance(decision_key, str) or not SAFE_KEY.fullmatch(decision_key):
        raise DecisionGraphError("decision_key must be a stable safe identifier")
    canonical_key = f"{validated['owner']}:{validated['canonical_id']}:{decision_key}"
    return graph_ir().stable_node_id(namespace, "decision", canonical_key)


def empty_store(
    namespace: str,
    workflow_ref: Mapping[str, Any],
    *,
    created_at: str,
) -> dict[str, Any]:
    normalized_namespace = _normalize_namespace(namespace)
    if not normalized_namespace or len(normalized_namespace) > 256:
        raise DecisionGraphError("namespace must be non-empty text")
    if not isinstance(workflow_ref, Mapping):
        raise DecisionGraphError("workflow_ref must be an object")
    _require_exact_fields(
        workflow_ref, {"workflow_id", "run_id"}, {"workflow_id", "run_id"}, "workflow_ref"
    )
    for key in ("workflow_id", "run_id"):
        if not isinstance(workflow_ref[key], str) or not SAFE_KEY.fullmatch(workflow_ref[key]):
            raise DecisionGraphError(f"workflow_ref.{key} must be a safe identifier")
    _parse_timestamp(created_at, "created_at")
    return _seal_store(
        {
            "schema_version": STORE_SCHEMA_VERSION,
            "namespace": normalized_namespace,
            "workflow_ref": deepcopy(dict(workflow_ref)),
            "revision": 0,
            "created_at": created_at,
            "updated_at": created_at,
            "records": [],
        }
    )


def _node_record(
    store: Mapping[str, Any],
    node_type: str,
    canonical_ref: Mapping[str, Any],
    created_at: str,
    *,
    node_id: str | None = None,
) -> dict[str, Any]:
    reference = validate_canonical_ref(node_type, canonical_ref)
    _parse_timestamp(created_at, "node.created_at")
    expected_id = stable_node_ref_id(str(store["namespace"]), node_type, reference)
    if node_id is not None and node_id != expected_id and node_type != "Decision":
        raise DecisionGraphError("node_id does not match stable canonical reference identity")
    return _seal_record(
        {
            "schema_version": NODE_SCHEMA_VERSION,
            "record_type": "node",
            "node_id": node_id or expected_id,
            "node_type": node_type,
            "canonical_ref": reference,
            "created_at": created_at,
        }
    )


def _relationship_record(
    store: Mapping[str, Any],
    edge_type: str,
    source_id: str,
    target_id: str,
    created_at: str,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(edge_type, str) or edge_type not in EDGE_TYPES:
        raise DecisionGraphError(f"unknown edge type: {edge_type}")
    if source_id == target_id:
        raise DecisionGraphError(f"{edge_type} self-reference is forbidden")
    _parse_timestamp(created_at, "relationship.created_at")
    details = deepcopy(dict(metadata or {}))
    _require_exact_fields(details, set(), {"reason_summary"}, "relationship.metadata")
    if "reason_summary" in details:
        details["reason_summary"] = _validate_summary(
            details["reason_summary"], "relationship.metadata.reason_summary", required=False
        )
    relationship_id = graph_ir().stable_edge_id(
        str(store["namespace"]), edge_type.lower(), source_id, target_id
    )
    return _seal_record(
        {
            "schema_version": RELATIONSHIP_SCHEMA_VERSION,
            "record_type": "relationship",
            "relationship_id": relationship_id,
            "edge_type": edge_type,
            "source_id": source_id,
            "target_id": target_id,
            "created_at": created_at,
            "metadata": details,
        }
    )


def _record_indexes(store: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    nodes: dict[str, Any] = {}
    decisions: dict[str, Any] = {}
    relationships: dict[str, Any] = {}
    for record in store.get("records", []):
        if record.get("record_type") == "node":
            nodes[str(record.get("node_id", ""))] = record
        elif record.get("record_type") == "decision":
            decisions[str(record.get("decision_id", ""))] = record
        elif record.get("record_type") == "relationship":
            relationships[str(record.get("relationship_id", ""))] = record
    return nodes, decisions, relationships


def _append_records(
    store: Mapping[str, Any], records: Sequence[Mapping[str, Any]], *, updated_at: str
) -> dict[str, Any]:
    validate_store(store)
    update_moment = _parse_timestamp(updated_at, "updated_at")
    if update_moment < _parse_timestamp(store["updated_at"], "store.updated_at"):
        raise DecisionGraphError("append-only record time cannot precede store.updated_at")
    candidate = deepcopy(dict(store))
    existing = {item["record_id"]: item for item in candidate["records"]}
    added = False
    for raw in records:
        item = deepcopy(dict(raw))
        prior = existing.get(item.get("record_id"))
        if prior is not None:
            if prior != item:
                raise DecisionGraphError(f"record id collision: {item.get('record_id')}")
            continue
        candidate["records"].append(item)
        existing[item["record_id"]] = item
        added = True
    if not added:
        return candidate
    candidate["revision"] = int(candidate["revision"]) + 1
    candidate["updated_at"] = updated_at
    candidate = _seal_store(candidate)
    validate_store(candidate)
    return candidate


def register_node(
    store: Mapping[str, Any],
    *,
    node_type: str,
    canonical_ref: Mapping[str, Any],
    created_at: str,
) -> tuple[dict[str, Any], str]:
    if node_type == "Decision":
        raise DecisionGraphError("Decision nodes must be created by record_decision")
    record = _node_record(store, node_type, canonical_ref, created_at)
    nodes, _, _ = _record_indexes(store)
    existing = nodes.get(record["node_id"])
    if existing is not None:
        if existing["canonical_ref"] != record["canonical_ref"] or existing["node_type"] != node_type:
            raise DecisionGraphError(f"duplicate node id with conflicting canonical ref: {record['node_id']}")
        return deepcopy(dict(store)), record["node_id"]
    return _append_records(store, [record], updated_at=created_at), record["node_id"]


def _normalize_metadata(value: Mapping[str, Any] | None) -> dict[str, Any]:
    metadata = deepcopy(dict(value or {}))
    allowed = {"task_type", "affected_paths", "tags", "context_summary"}
    _require_exact_fields(metadata, set(), allowed, "decision.metadata")
    if "task_type" in metadata:
        task_type = metadata["task_type"]
        if not isinstance(task_type, str) or len(task_type) > 128:
            raise DecisionGraphError("decision.metadata.task_type is invalid")
        metadata["task_type"] = task_type.strip()
    if "affected_paths" in metadata:
        values = metadata["affected_paths"]
        if not isinstance(values, list):
            raise DecisionGraphError("decision.metadata.affected_paths must be an array")
        metadata["affected_paths"] = sorted(
            {_validate_relative_path(item, "decision.metadata.affected_paths") for item in values}
        )
    if "tags" in metadata:
        values = metadata["tags"]
        if not isinstance(values, list) or any(
            not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", item)
            for item in values
        ):
            raise DecisionGraphError("decision.metadata.tags contains an invalid tag")
        metadata["tags"] = sorted(set(values))
    if "context_summary" in metadata:
        metadata["context_summary"] = _validate_summary(
            metadata["context_summary"], "decision.metadata.context_summary", required=False
        )
    return metadata


def _normalize_outcome(value: Mapping[str, Any]) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise DecisionGraphError("decision.outcome must be an object")
    _require_exact_fields(value, {"kind", "summary"}, {"kind", "summary"}, "decision.outcome")
    kind = value.get("kind")
    if not isinstance(kind, str) or not CATEGORY.fullmatch(kind):
        raise DecisionGraphError("decision.outcome.kind is invalid")
    return {
        "kind": kind,
        "summary": _validate_summary(value.get("summary"), "decision.outcome.summary"),
    }


def record_decision(
    store: Mapping[str, Any],
    *,
    decision_key: str,
    category: str,
    authority: str,
    task_ref: Mapping[str, Any],
    created_at: str,
    rationale_summary: str,
    basis_refs: Sequence[str | Mapping[str, Any]],
    outcome: Mapping[str, Any],
    supersedes: Sequence[str] = (),
    metadata: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    validate_store(store)
    _check_forbidden_reasoning(
        {
            "rationale_summary": rationale_summary,
            "outcome": outcome,
            "metadata": metadata or {},
        }
    )
    if not isinstance(category, str) or not CATEGORY.fullmatch(category):
        raise DecisionGraphError("decision.category is invalid")
    if not isinstance(authority, str) or authority not in AUTHORITY_LEVELS:
        raise DecisionGraphError("decision.authority is invalid")
    task_reference = validate_canonical_ref("Task", task_ref)
    _parse_timestamp(created_at, "decision.created_at")
    rationale = _validate_summary(rationale_summary, "decision.rationale_summary")
    planned_outcome = _normalize_outcome(outcome)
    decision_metadata = _normalize_metadata(metadata)
    if not isinstance(basis_refs, Sequence) or isinstance(basis_refs, (str, bytes)) or not basis_refs:
        raise DecisionGraphError("decision.basis_refs must contain at least one real basis")

    nodes, decisions, _ = _record_indexes(store)
    new_records: list[dict[str, Any]] = []

    def ensure_node(node_type: str, reference: Mapping[str, Any]) -> str:
        record = _node_record(store, node_type, reference, created_at)
        existing = nodes.get(record["node_id"])
        if existing is not None:
            if existing["node_type"] != node_type or existing["canonical_ref"] != record["canonical_ref"]:
                raise DecisionGraphError(f"conflicting canonical node: {record['node_id']}")
            return record["node_id"]
        nodes[record["node_id"]] = record
        new_records.append(record)
        return record["node_id"]

    task_node_id = ensure_node("Task", task_reference)
    basis_node_ids: list[str] = []
    for index, basis in enumerate(basis_refs):
        if isinstance(basis, str):
            if basis not in nodes:
                raise DecisionGraphError(f"decision basis_refs[{index}] is an unknown node")
            if nodes[basis]["node_type"] == "Decision":
                raise DecisionGraphError("Decision basis must use DEPENDS_ON, not BASED_ON")
            basis_node_ids.append(basis)
            continue
        if not isinstance(basis, Mapping):
            raise DecisionGraphError(f"decision basis_refs[{index}] is invalid")
        _require_exact_fields(basis, {"node_type", "canonical_ref"}, {"node_type", "canonical_ref"}, f"basis_refs[{index}]")
        node_type = str(basis["node_type"])
        if node_type not in EDGE_ENDPOINTS["BASED_ON"][1]:
            raise DecisionGraphError(f"{node_type} is not an allowed Decision basis")
        basis_node_ids.append(ensure_node(node_type, basis["canonical_ref"]))

    decision_id = stable_decision_id(str(store["namespace"]), task_reference, decision_key)
    if not isinstance(supersedes, Sequence) or isinstance(supersedes, (str, bytes)):
        raise DecisionGraphError("supersedes must be an array of Decision ids")
    if any(not isinstance(item, str) or not item for item in supersedes):
        raise DecisionGraphError("supersedes contains an invalid Decision id")
    superseded_ids = sorted(set(supersedes))
    for old_id in superseded_ids:
        if old_id not in decisions:
            raise DecisionGraphError(f"supersedes references unknown Decision: {old_id}")
        if old_id == decision_id:
            raise DecisionGraphError("Decision cannot supersede itself")
    decision_record = _seal_record(
        {
            "schema_version": DECISION_SCHEMA_VERSION,
            "record_type": "decision",
            "decision_id": decision_id,
            "decision_key": decision_key,
            "category": category,
            "authority": authority,
            "task_ref": task_reference,
            "created_at": created_at,
            "rationale_summary": rationale,
            "basis_refs": sorted(set(basis_node_ids)),
            "outcome": planned_outcome,
            "metadata": decision_metadata,
        }
    )
    if decision_id in decisions:
        if decisions[decision_id] != decision_record:
            raise DecisionGraphError(
                f"decision identity conflicts with different immutable content: {decision_id}"
            )
        for old_id in superseded_ids:
            new_records.append(
                _relationship_record(store, "SUPERSEDES", decision_id, old_id, created_at)
            )
        return _append_records(store, new_records, updated_at=created_at), decision_id
    decision_ref = {
        "owner": CANONICAL_OWNER["Decision"],
        "canonical_id": decision_id,
        "sha256": decision_record["record_digest"],
    }
    decision_node = _node_record(
        store, "Decision", decision_ref, created_at, node_id=decision_id
    )
    new_records.extend((decision_record, decision_node))
    nodes[decision_id] = decision_node
    new_records.append(
        _relationship_record(store, "CAUSES", task_node_id, decision_id, created_at)
    )
    for basis_id in sorted(set(basis_node_ids)):
        new_records.append(
            _relationship_record(store, "BASED_ON", decision_id, basis_id, created_at)
        )
    for old_id in superseded_ids:
        new_records.append(
            _relationship_record(store, "SUPERSEDES", decision_id, old_id, created_at)
        )
    return _append_records(store, new_records, updated_at=created_at), decision_id


def add_relationship(
    store: Mapping[str, Any],
    *,
    edge_type: str,
    source_id: str,
    target_id: str,
    created_at: str,
    metadata: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    nodes, _, relationships = _record_indexes(store)
    if not isinstance(source_id, str) or not source_id:
        raise DecisionGraphError("source node id must be non-empty text")
    if not isinstance(target_id, str) or not target_id:
        raise DecisionGraphError("target node id must be non-empty text")
    if source_id not in nodes:
        raise DecisionGraphError(f"unknown source node: {source_id}")
    if target_id not in nodes:
        raise DecisionGraphError(f"unknown target node: {target_id}")
    record = _relationship_record(
        store, edge_type, source_id, target_id, created_at, metadata
    )
    existing = relationships.get(record["relationship_id"])
    if existing is not None:
        if existing != record:
            raise DecisionGraphError(
                f"relationship already exists with different immutable content: {record['relationship_id']}"
            )
        return deepcopy(dict(store)), record["relationship_id"]
    return _append_records(store, [record], updated_at=created_at), record["relationship_id"]


def record_invalidation(
    store: Mapping[str, Any],
    *,
    target_node_id: str,
    invalidator_node_id: str,
    created_at: str,
    reason_summary: str,
) -> tuple[dict[str, Any], str]:
    return add_relationship(
        store,
        edge_type="INVALIDATED_BY",
        source_id=target_node_id,
        target_id=invalidator_node_id,
        created_at=created_at,
        metadata={"reason_summary": reason_summary},
    )


def _check_record_seal(record: Mapping[str, Any], field: str) -> None:
    expected_digest = sha256_payload(_record_material(record))
    if record.get("record_digest") != expected_digest:
        raise DecisionGraphError(f"{field}.record_digest does not bind the immutable record")
    if record.get("record_id") != f"record:{expected_digest}":
        raise DecisionGraphError(f"{field}.record_id does not bind the immutable record")


def _validate_node_record(record: Mapping[str, Any], field: str, namespace: str) -> None:
    required = {
        "schema_version", "record_type", "record_id", "record_digest",
        "node_id", "node_type", "canonical_ref", "created_at",
    }
    _require_exact_fields(record, required, required, field)
    if record["schema_version"] != NODE_SCHEMA_VERSION or record["record_type"] != "node":
        raise DecisionGraphError(f"{field} has an invalid node schema version or record type")
    node_type = record["node_type"]
    reference = validate_canonical_ref(node_type, record["canonical_ref"])
    if not isinstance(record["node_id"], str) or not record["node_id"]:
        raise DecisionGraphError(f"{field}.node_id is invalid")
    _parse_timestamp(record["created_at"], f"{field}.created_at")
    expected_id = stable_node_ref_id(namespace, node_type, reference)
    if node_type != "Decision" and record["node_id"] != expected_id:
        raise DecisionGraphError(f"{field}.node_id is not stable for its canonical reference")
    if node_type == "Decision" and reference["canonical_id"] != record["node_id"]:
        raise DecisionGraphError(f"{field} Decision canonical_id does not match node_id")
    _check_record_seal(record, field)


def _validate_decision_record(record: Mapping[str, Any], field: str, namespace: str) -> None:
    required = {
        "schema_version", "record_type", "record_id", "record_digest",
        "decision_id", "decision_key", "category", "authority", "task_ref",
        "created_at", "rationale_summary", "basis_refs", "outcome", "metadata",
    }
    _require_exact_fields(record, required, required, field)
    if record["schema_version"] != DECISION_SCHEMA_VERSION or record["record_type"] != "decision":
        raise DecisionGraphError(f"{field} has an invalid Decision schema version or record type")
    _check_forbidden_reasoning(record, field)
    if not isinstance(record["decision_key"], str) or not SAFE_KEY.fullmatch(record["decision_key"]):
        raise DecisionGraphError(f"{field}.decision_key is invalid")
    if not isinstance(record["category"], str) or not CATEGORY.fullmatch(record["category"]):
        raise DecisionGraphError(f"{field}.category is invalid")
    if not isinstance(record["authority"], str) or record["authority"] not in AUTHORITY_LEVELS:
        raise DecisionGraphError(f"{field}.authority is invalid")
    task_ref = validate_canonical_ref("Task", record["task_ref"])
    expected_id = stable_decision_id(namespace, task_ref, record["decision_key"])
    if record["decision_id"] != expected_id:
        raise DecisionGraphError(f"{field}.decision_id is not stable")
    _parse_timestamp(record["created_at"], f"{field}.created_at")
    if _validate_summary(record["rationale_summary"], f"{field}.rationale_summary") != record[
        "rationale_summary"
    ]:
        raise DecisionGraphError(f"{field}.rationale_summary is not normalized")
    if not isinstance(record["basis_refs"], list) or not record["basis_refs"]:
        raise DecisionGraphError(f"{field}.basis_refs must not be empty")
    if any(not isinstance(item, str) or not item for item in record["basis_refs"]):
        raise DecisionGraphError(f"{field}.basis_refs contains an invalid node id")
    if record["basis_refs"] != sorted(set(record["basis_refs"])):
        raise DecisionGraphError(f"{field}.basis_refs must be unique and sorted")
    if _normalize_outcome(record["outcome"]) != record["outcome"]:
        raise DecisionGraphError(f"{field}.outcome is not normalized")
    if _normalize_metadata(record["metadata"]) != record["metadata"]:
        raise DecisionGraphError(f"{field}.metadata is not normalized")
    _check_record_seal(record, field)


def _validate_relationship_record(record: Mapping[str, Any], field: str, namespace: str) -> None:
    required = {
        "schema_version", "record_type", "record_id", "record_digest",
        "relationship_id", "edge_type", "source_id", "target_id", "created_at", "metadata",
    }
    _require_exact_fields(record, required, required, field)
    if (
        record["schema_version"] != RELATIONSHIP_SCHEMA_VERSION
        or record["record_type"] != "relationship"
    ):
        raise DecisionGraphError(f"{field} has an invalid relationship schema or record type")
    edge_type = record["edge_type"]
    if not isinstance(edge_type, str) or edge_type not in EDGE_TYPES:
        raise DecisionGraphError(f"{field}.edge_type is unknown")
    if not isinstance(record["source_id"], str) or not record["source_id"]:
        raise DecisionGraphError(f"{field}.source_id is invalid")
    if not isinstance(record["target_id"], str) or not record["target_id"]:
        raise DecisionGraphError(f"{field}.target_id is invalid")
    if record["source_id"] == record["target_id"]:
        raise DecisionGraphError(f"{field} self-reference is forbidden")
    expected_id = graph_ir().stable_edge_id(
        namespace, edge_type.lower(), record["source_id"], record["target_id"]
    )
    if record["relationship_id"] != expected_id:
        raise DecisionGraphError(f"{field}.relationship_id is not stable")
    _parse_timestamp(record["created_at"], f"{field}.created_at")
    _require_exact_fields(record["metadata"], set(), {"reason_summary"}, f"{field}.metadata")
    if "reason_summary" in record["metadata"]:
        normalized = _validate_summary(
            record["metadata"]["reason_summary"],
            f"{field}.metadata.reason_summary",
            required=False,
        )
        if normalized != record["metadata"]["reason_summary"]:
            raise DecisionGraphError(f"{field}.metadata.reason_summary is not normalized")
    _check_record_seal(record, field)


def _dag_cycle(adjacency: Mapping[str, set[str]]) -> tuple[str, ...]:
    visiting: set[str] = set()
    visited: set[str] = set()
    path: list[str] = []

    def visit(node_id: str) -> tuple[str, ...]:
        if node_id in visiting:
            index = path.index(node_id)
            return tuple(path[index:] + [node_id])
        if node_id in visited:
            return ()
        visiting.add(node_id)
        path.append(node_id)
        for target_id in sorted(adjacency.get(node_id, set())):
            cycle = visit(target_id)
            if cycle:
                return cycle
        path.pop()
        visiting.remove(node_id)
        visited.add(node_id)
        return ()

    for node_id in sorted(adjacency):
        cycle = visit(node_id)
        if cycle:
            return cycle
    return ()


def _causal_pair(relationship: Mapping[str, Any]) -> tuple[str, str] | None:
    orientation = CAUSAL_ORIENTATION.get(str(relationship["edge_type"]))
    if orientation == "source_to_target":
        return str(relationship["source_id"]), str(relationship["target_id"])
    if orientation == "target_to_source":
        return str(relationship["target_id"]), str(relationship["source_id"])
    return None


def validate_store(store: Mapping[str, Any]) -> bool:
    if not isinstance(store, Mapping):
        raise DecisionGraphError("Decision Graph store must be an object")
    _check_forbidden_reasoning(store)
    required = {
        "schema_version", "namespace", "workflow_ref", "revision", "created_at",
        "updated_at", "records", "store_digest",
    }
    _require_exact_fields(store, required, required, "store")
    if store["schema_version"] != STORE_SCHEMA_VERSION:
        raise DecisionGraphError("store.schema_version is invalid")
    namespace = store["namespace"]
    if not isinstance(namespace, str) or not namespace or len(namespace) > 256:
        raise DecisionGraphError("store.namespace is invalid")
    if _normalize_namespace(namespace) != namespace:
        raise DecisionGraphError("store.namespace is not normalized for stable identity")
    _require_exact_fields(
        store["workflow_ref"],
        {"workflow_id", "run_id"},
        {"workflow_id", "run_id"},
        "store.workflow_ref",
    )
    for key in ("workflow_id", "run_id"):
        if not isinstance(store["workflow_ref"][key], str) or not SAFE_KEY.fullmatch(store["workflow_ref"][key]):
            raise DecisionGraphError(f"store.workflow_ref.{key} is invalid")
    if isinstance(store["revision"], bool) or not isinstance(store["revision"], int) or store["revision"] < 0:
        raise DecisionGraphError("store.revision must be a non-negative integer")
    created = _parse_timestamp(store["created_at"], "store.created_at")
    updated = _parse_timestamp(store["updated_at"], "store.updated_at")
    if updated < created:
        raise DecisionGraphError("store.updated_at precedes created_at")
    if not isinstance(store["records"], list):
        raise DecisionGraphError("store.records must be an array")
    record_ids: set[str] = set()
    node_ids: set[str] = set()
    decision_ids: set[str] = set()
    relationship_ids: set[str] = set()
    for index, record in enumerate(store["records"]):
        field = f"store.records[{index}]"
        if not isinstance(record, Mapping):
            raise DecisionGraphError(f"{field} must be an object")
        record_type = record.get("record_type")
        if record_type == "node":
            _validate_node_record(record, field, namespace)
            identifier = record["node_id"]
            if identifier in node_ids:
                raise DecisionGraphError(f"duplicate node id: {identifier}")
            node_ids.add(identifier)
        elif record_type == "decision":
            _validate_decision_record(record, field, namespace)
            identifier = record["decision_id"]
            if identifier in decision_ids:
                raise DecisionGraphError(f"duplicate Decision id: {identifier}")
            decision_ids.add(identifier)
        elif record_type == "relationship":
            _validate_relationship_record(record, field, namespace)
            identifier = record["relationship_id"]
            if identifier in relationship_ids:
                raise DecisionGraphError(f"duplicate relationship id: {identifier}")
            relationship_ids.add(identifier)
        else:
            raise DecisionGraphError(f"{field}.record_type is unknown")
        if record["record_id"] in record_ids:
            raise DecisionGraphError(f"duplicate immutable record id: {record['record_id']}")
        record_ids.add(record["record_id"])
        moment = _parse_timestamp(record["created_at"], f"{field}.created_at")
        if moment < created or moment > updated:
            raise DecisionGraphError(f"{field}.created_at is outside the store interval")
    if [item["record_id"] for item in store["records"]] != sorted(record_ids):
        raise DecisionGraphError("store.records must use deterministic record_id ordering")
    if store.get("store_digest") != sha256_payload(_store_material(store)):
        raise DecisionGraphError("store.store_digest does not bind canonical records")

    nodes, decisions, relationships = _record_indexes(store)
    decision_node_ids = {
        node_id for node_id, node in nodes.items() if node["node_type"] == "Decision"
    }
    if set(decisions) != decision_node_ids:
        missing_nodes = sorted(set(decisions) - decision_node_ids)
        orphan_nodes = sorted(decision_node_ids - set(decisions))
        raise DecisionGraphError(
            "Decision record/node identity mismatch: "
            f"missing_nodes={missing_nodes} orphan_nodes={orphan_nodes}"
        )
    for decision_id, decision in decisions.items():
        node = nodes.get(decision_id)
        if node["canonical_ref"].get("sha256") != decision["record_digest"]:
            raise DecisionGraphError(f"Decision node digest does not bind record: {decision_id}")
        task_causes = [
            relationship
            for relationship in relationships.values()
            if relationship["edge_type"] == "CAUSES"
            and relationship["target_id"] == decision_id
            and nodes.get(relationship["source_id"], {}).get("node_type") == "Task"
        ]
        if len(task_causes) != 1:
            raise DecisionGraphError(
                "Decision Task binding requires exactly one Task CAUSES Decision "
                f"relationship: {decision_id}"
            )
        task_node = nodes[task_causes[0]["source_id"]]
        if task_node["canonical_ref"] != decision["task_ref"]:
            raise DecisionGraphError(
                f"Decision task_ref does not bind its Task CAUSES source: {decision_id}"
            )
        for basis_id in decision["basis_refs"]:
            if basis_id not in nodes:
                raise DecisionGraphError(f"Decision has unknown basis: {basis_id}")
            expected = graph_ir().stable_edge_id(namespace, "based_on", decision_id, basis_id)
            if expected not in relationships:
                raise DecisionGraphError(f"Decision basis lacks BASED_ON relationship: {basis_id}")

    causal: dict[str, set[str]] = {}
    supersedes_graph: dict[str, set[str]] = {}
    for relationship in relationships.values():
        source_id = relationship["source_id"]
        target_id = relationship["target_id"]
        if source_id not in nodes or target_id not in nodes:
            raise DecisionGraphError(
                f"dangling relationship {relationship['relationship_id']}: {source_id} -> {target_id}"
            )
        source_type = nodes[source_id]["node_type"]
        target_type = nodes[target_id]["node_type"]
        relationship_time = _parse_timestamp(
            relationship["created_at"], "relationship.created_at"
        )
        if relationship_time < _parse_timestamp(nodes[source_id]["created_at"], "source.created_at"):
            raise DecisionGraphError(
                f"relationship precedes source node: {relationship['relationship_id']}"
            )
        if relationship_time < _parse_timestamp(nodes[target_id]["created_at"], "target.created_at"):
            raise DecisionGraphError(
                f"relationship precedes target node: {relationship['relationship_id']}"
            )
        allowed_sources, allowed_targets = EDGE_ENDPOINTS[relationship["edge_type"]]
        if source_type not in allowed_sources or target_type not in allowed_targets:
            raise DecisionGraphError(
                f"invalid {relationship['edge_type']} endpoints: {source_type} -> {target_type}"
            )
        allowed_pairs = EXACT_EDGE_ENDPOINT_PAIRS.get(relationship["edge_type"])
        if allowed_pairs is not None and (source_type, target_type) not in allowed_pairs:
            raise DecisionGraphError(
                f"invalid {relationship['edge_type']} endpoint pair: "
                f"{source_type} -> {target_type}"
            )
        if relationship["edge_type"] == "SUPERSEDES":
            supersedes_graph.setdefault(source_id, set()).add(target_id)
        elif relationship["edge_type"] in CAUSAL_DAG_EDGE_TYPES:
            cause, affected = _causal_pair(relationship) or ("", "")
            causal.setdefault(cause, set()).add(affected)
    supersedes_cycle = _dag_cycle(supersedes_graph)
    if supersedes_cycle:
        raise DecisionGraphError(f"SUPERSEDES cycle: {' -> '.join(supersedes_cycle)}")
    causal_cycle = _dag_cycle(causal)
    if causal_cycle:
        raise DecisionGraphError(f"causal cycle: {' -> '.join(causal_cycle)}")
    for relationship in relationships.values():
        if relationship["edge_type"] == "BASED_ON":
            decision = decisions.get(relationship["source_id"])
            if decision is None or relationship["target_id"] not in decision["basis_refs"]:
                raise DecisionGraphError(
                    "BASED_ON relationships must be declared by the immutable Decision record"
                )

    # Reuse Graph IR validation for stable graph shape, dangling references and
    # deterministic projection compatibility. Domain rules above remain stricter.
    graph_ir().validate_graph(_rebuild_projection_unchecked(store)["graph"])
    return True


def store_to_json(store: Mapping[str, Any]) -> str:
    validate_store(store)
    return canonical_json(_seal_store(store))


def store_from_json(payload: str) -> dict[str, Any]:
    try:
        store = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise DecisionGraphError("Decision Graph store contains invalid JSON") from exc
    validate_store(store)
    return deepcopy(store)


def _rebuild_projection_unchecked(
    store: Mapping[str, Any], *, as_of: str = ""
) -> dict[str, Any]:
    # Avoid recursive validate_store -> rebuild_projection -> validate_store.
    if not isinstance(store, Mapping) or store.get("schema_version") != STORE_SCHEMA_VERSION:
        raise DecisionGraphError("cannot rebuild projection from an invalid store envelope")
    point = _parse_timestamp(as_of, "as_of") if as_of else None
    records = [
        item
        for item in store.get("records", [])
        if point is None or _parse_timestamp(item.get("created_at"), "record.created_at") <= point
    ]
    nodes_by_id = {
        item["node_id"]: item for item in records if item.get("record_type") == "node"
    }
    relationships = [
        item
        for item in records
        if item.get("record_type") == "relationship"
        and item.get("source_id") in nodes_by_id
        and item.get("target_id") in nodes_by_id
    ]
    ir = graph_ir()
    revision = int(store.get("revision", 0))
    ir_nodes = []
    for node_id in sorted(nodes_by_id):
        record = nodes_by_id[node_id]
        canonical_ref = deepcopy(record["canonical_ref"])
        ir_nodes.append(
            ir.Node(
                id=node_id,
                namespace=str(store["namespace"]),
                type=record["node_type"],
                label=f"{record['node_type']}:{canonical_ref['canonical_id']}",
                graph_kind="task",
                properties={
                    "canonical_ref": canonical_ref,
                    "record_digest": record["record_digest"],
                },
                verification_status="unverified",
                confidence="low",
                freshness="unknown",
                observed_at=record["created_at"],
                valid_from=record["created_at"],
                revision=revision,
            )
        )
    ir_edges = []
    for record in sorted(relationships, key=lambda item: item["relationship_id"]):
        ir_edges.append(
            ir.Edge(
                id=record["relationship_id"],
                namespace=str(store["namespace"]),
                type=record["edge_type"],
                source_id=record["source_id"],
                target_id=record["target_id"],
                label=record["edge_type"],
                graph_kind="task",
                properties={
                    "relationship_record_digest": record["record_digest"],
                    **deepcopy(record["metadata"]),
                },
                verification_status="unverified",
                confidence="low",
                freshness="unknown",
                observed_at=record["created_at"],
                valid_from=record["created_at"],
                revision=revision,
            )
        )
    included_times = [item["created_at"] for item in records]
    generated_at = max(
        included_times,
        key=lambda item: (_parse_timestamp(item, "record.created_at"), item),
        default=str(store["created_at"]),
    )
    document = ir.GraphDocument(
        graph_id=ir.stable_node_id(str(store["namespace"]), "decision_execution_graph", "v1"),
        namespace=str(store["namespace"]),
        graph_kind="task",
        revision=revision,
        parent_revision=(revision - 1 if revision else None),
        created_at=str(store["created_at"]),
        updated_at=generated_at,
        nodes=tuple(ir_nodes),
        edges=tuple(ir_edges),
    )
    ir.validate_graph(document)
    projection = {
        "schema_version": PROJECTION_SCHEMA_VERSION,
        "non_authoritative": True,
        "source_store_digest": str(store["store_digest"]),
        "source_revision": revision,
        "generated_at": generated_at,
        "graph": document.to_dict(),
    }
    projection["projection_digest"] = sha256_payload(projection)
    return projection


def rebuild_projection(store: Mapping[str, Any], *, as_of: str = "") -> dict[str, Any]:
    validate_store(store)
    return _rebuild_projection_unchecked(store, as_of=as_of)


def validate_projection(projection: Mapping[str, Any], store: Mapping[str, Any]) -> bool:
    validate_store(store)
    required = {
        "schema_version", "non_authoritative", "source_store_digest",
        "source_revision", "generated_at", "graph", "projection_digest",
    }
    _require_exact_fields(projection, required, required, "projection")
    if projection["schema_version"] != PROJECTION_SCHEMA_VERSION:
        raise DecisionGraphError("projection.schema_version is invalid")
    if projection["non_authoritative"] is not True:
        raise DecisionGraphError("projection must be explicitly non-authoritative")
    if projection["source_store_digest"] != store.get("store_digest"):
        raise DecisionGraphError("projection source store digest is stale")
    if projection["source_revision"] != store.get("revision"):
        raise DecisionGraphError("projection source revision is stale")
    if projection["projection_digest"] != sha256_payload(_projection_material(projection)):
        raise DecisionGraphError("projection digest mismatch")
    graph_ir().validate_graph(projection["graph"])
    expected = _rebuild_projection_unchecked(store)
    if projection != expected:
        raise DecisionGraphError("projection differs from deterministic rebuild")
    return True


def _causal_adjacency(
    store: Mapping[str, Any], *, as_of: str = "", include_affects: bool = True
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, list[tuple[str, str]]]]:
    point = _parse_timestamp(as_of, "as_of") if as_of else None
    outgoing: dict[str, list[tuple[str, str]]] = {}
    incoming: dict[str, list[tuple[str, str]]] = {}
    for record in store.get("records", []):
        if record.get("record_type") != "relationship":
            continue
        if point is not None and _parse_timestamp(record["created_at"], "relationship.created_at") > point:
            continue
        if record["edge_type"] == "AFFECTS" and not include_affects:
            continue
        pair = _causal_pair(record)
        if pair is None:
            continue
        cause, affected = pair
        outgoing.setdefault(cause, []).append((affected, record["relationship_id"]))
        incoming.setdefault(affected, []).append((cause, record["relationship_id"]))
    for table in (outgoing, incoming):
        for key in table:
            table[key] = sorted(set(table[key]))
    return outgoing, incoming


def _trace(
    store: Mapping[str, Any],
    node_id: str,
    *,
    direction: str,
    max_depth: int = 0,
    as_of: str = "",
) -> dict[str, Any]:
    validate_store(store)
    nodes, _, _ = _record_indexes(store)
    if node_id not in nodes:
        raise DecisionGraphError(f"unknown trace node: {node_id}")
    if as_of and _parse_timestamp(nodes[node_id]["created_at"], "node.created_at") > _parse_timestamp(as_of, "as_of"):
        raise DecisionGraphError(f"trace node did not exist at as_of: {node_id}")
    if direction not in {"ancestors", "descendants"}:
        raise DecisionGraphError("trace direction must be ancestors or descendants")
    if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth < 0:
        raise DecisionGraphError("max_depth must be a non-negative integer")
    outgoing, incoming = _causal_adjacency(store, as_of=as_of)
    adjacency = outgoing if direction == "descendants" else incoming
    depth_limit = max_depth or max(1, len(nodes))
    depths = {node_id: 0}
    selected_edges: set[str] = set()
    frontier = [node_id]
    for depth in range(1, depth_limit + 1):
        following: set[str] = set()
        for current in sorted(frontier):
            for target, edge_id in adjacency.get(current, []):
                selected_edges.add(edge_id)
                if target not in depths:
                    depths[target] = depth
                    following.add(target)
        frontier = sorted(following)
        if not frontier:
            break
    ordered = sorted(depths, key=lambda item: (depths[item], item))
    return {
        "node_id": node_id,
        "direction": direction,
        "as_of": as_of,
        "nodes": [
            {
                "node_id": item,
                "node_type": nodes[item]["node_type"],
                "depth": depths[item],
                "direct": depths[item] == 1,
            }
            for item in ordered
        ],
        "relationship_ids": sorted(selected_edges),
    }


def trace_descendants(
    store: Mapping[str, Any], node_id: str, *, max_depth: int = 0, as_of: str = ""
) -> dict[str, Any]:
    return _trace(store, node_id, direction="descendants", max_depth=max_depth, as_of=as_of)


def trace_ancestors(
    store: Mapping[str, Any], node_id: str, *, max_depth: int = 0, as_of: str = ""
) -> dict[str, Any]:
    return _trace(store, node_id, direction="ancestors", max_depth=max_depth, as_of=as_of)


def trace_causal_chain(
    store: Mapping[str, Any], node_id: str, *, max_depth: int = 0, as_of: str = ""
) -> dict[str, Any]:
    return {
        "node_id": node_id,
        "ancestors": trace_ancestors(store, node_id, max_depth=max_depth, as_of=as_of),
        "descendants": trace_descendants(store, node_id, max_depth=max_depth, as_of=as_of),
    }


def current_validity(store: Mapping[str, Any], node_id: str, *, as_of: str = "") -> str:
    point = _parse_timestamp(as_of, "as_of") if as_of else None
    nodes, _, _ = _record_indexes(store)
    if node_id not in nodes:
        raise DecisionGraphError(f"unknown node: {node_id}")
    if point is not None and _parse_timestamp(nodes[node_id]["created_at"], "node.created_at") > point:
        raise DecisionGraphError(f"node did not exist at as_of: {node_id}")
    superseded = False
    invalidated = False
    for record in store.get("records", []):
        if record.get("record_type") != "relationship":
            continue
        if point is not None and _parse_timestamp(record["created_at"], "relationship.created_at") > point:
            continue
        if record["edge_type"] == "SUPERSEDES" and record["target_id"] == node_id:
            superseded = True
        if record["edge_type"] == "INVALIDATED_BY" and record["source_id"] == node_id:
            invalidated = True
    if invalidated:
        return "invalidated"
    if superseded:
        return "superseded"
    return "active"


def analyze_impact(
    store: Mapping[str, Any], node_id: str, *, max_depth: int = 0, as_of: str = ""
) -> dict[str, Any]:
    trace = trace_descendants(store, node_id, max_depth=max_depth, as_of=as_of)
    affected = [item for item in trace["nodes"] if item["depth"] > 0]
    return {
        "node_id": node_id,
        "current_validity": current_validity(store, node_id, as_of=as_of),
        "direct_impact": [item for item in affected if item["depth"] == 1],
        "transitive_impact": [item for item in affected if item["depth"] > 1],
        "relationship_ids": trace["relationship_ids"],
        "projection_status": "review_required" if affected else "current",
        "canonical_objects_mutated": False,
    }


def _decision_relationships(
    store: Mapping[str, Any], decision_id: str
) -> tuple[list[Mapping[str, Any]], dict[str, Mapping[str, Any]]]:
    nodes, _, _ = _record_indexes(store)
    relationships = [
        item
        for item in store["records"]
        if item.get("record_type") == "relationship"
        and (item.get("source_id") == decision_id or item.get("target_id") == decision_id)
    ]
    return relationships, nodes


def find_precedents(
    store: Mapping[str, Any],
    *,
    category: str,
    current_decision_id: str = "",
    task_type: str = "",
    affected_path: str = "",
    policy_id: str = "",
    basis_type: str = "",
    outcome_kind: str = "",
    verification_result: str = "",
    tags: Sequence[str] = (),
    created_after: str = "",
    created_before: str = "",
    limit: int = 50,
) -> list[dict[str, Any]]:
    validate_store(store)
    if not isinstance(category, str) or not CATEGORY.fullmatch(category):
        raise DecisionGraphError("precedent category is invalid")
    if affected_path:
        _validate_relative_path(affected_path, "affected_path")
    if basis_type and basis_type not in NODE_TYPES:
        raise DecisionGraphError("basis_type is unknown")
    if verification_result and verification_result not in VERIFICATION_RESULTS:
        raise DecisionGraphError("verification_result is invalid")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 1000:
        raise DecisionGraphError("limit must be between 1 and 1000")
    after = _parse_timestamp(created_after, "created_after") if created_after else None
    before = _parse_timestamp(created_before, "created_before") if created_before else None
    required_tags = set(tags)
    nodes, decisions, _ = _record_indexes(store)
    results: list[dict[str, Any]] = []
    for decision_id, decision in decisions.items():
        if decision_id == current_decision_id or decision["category"] != category:
            continue
        moment = _parse_timestamp(decision["created_at"], "decision.created_at")
        if after and moment < after:
            continue
        if before and moment > before:
            continue
        metadata = decision["metadata"]
        if task_type and metadata.get("task_type") != task_type:
            continue
        if affected_path and affected_path not in metadata.get("affected_paths", []):
            continue
        if required_tags and not required_tags.issubset(set(metadata.get("tags", []))):
            continue
        if outcome_kind and decision["outcome"]["kind"] != outcome_kind:
            continue
        basis_records = [nodes[item] for item in decision["basis_refs"]]
        if basis_type and not any(item["node_type"] == basis_type for item in basis_records):
            continue
        relations, _ = _decision_relationships(store, decision_id)
        policy_refs = [
            nodes[item["target_id"]]["canonical_ref"]
            for item in relations
            if item["source_id"] == decision_id
            and item["edge_type"] in {"BASED_ON", "GOVERNED_BY"}
            and nodes[item["target_id"]]["node_type"] == "Policy"
        ]
        if policy_id and not any(item["canonical_id"] == policy_id for item in policy_refs):
            continue
        descendants = trace_descendants(store, decision_id)
        descendant_ids = {item["node_id"] for item in descendants["nodes"] if item["depth"] > 0}
        work_unit_refs = sorted(
            (
                deepcopy(nodes[item]["canonical_ref"])
                for item in descendant_ids
                if nodes[item]["node_type"] == "WorkUnit"
            ),
            key=lambda item: (
                item["owner"], item["canonical_id"], item.get("sha256", "")
            ),
        )
        artifact_refs = sorted(
            (deepcopy(nodes[item]["canonical_ref"]) for item in descendant_ids if nodes[item]["node_type"] == "Artifact"),
            key=lambda item: (item["owner"], item["canonical_id"], item.get("sha256", "")),
        )
        verification_refs = sorted(
            (deepcopy(nodes[item]["canonical_ref"]) for item in descendant_ids if nodes[item]["node_type"] == "Verification"),
            key=lambda item: (item["owner"], item["canonical_id"], item.get("sha256", "")),
        )
        if verification_result and not any(
            item.get("completion_status", item.get("status")) == verification_result
            for item in verification_refs
        ):
            continue
        validity = current_validity(store, decision_id)
        basis_ref_values = [deepcopy(item["canonical_ref"]) for item in basis_records]
        planned_outcome = deepcopy(decision["outcome"])
        verification_results = sorted(
            {
                item.get("completion_status", item["status"])
                for item in verification_refs
            }
        )
        results.append(
            {
                "decision_id": decision_id,
                "category": decision["category"],
                "authority": decision["authority"],
                "created_at": decision["created_at"],
                "context_summary": metadata.get("context_summary", ""),
                "basis_refs": basis_ref_values,
                "planned_outcome": planned_outcome,
                "work_unit_refs": work_unit_refs,
                "artifact_refs": artifact_refs,
                "verification_refs": verification_refs,
                "verification_results": verification_results,
                "current_validity": validity,
                "superseded": validity == "superseded",
                # Stable compatibility aliases remain query-only. They do not
                # duplicate any canonical owner state in the append-only store.
                "basis": deepcopy(basis_ref_values),
                "work_units": [item["canonical_id"] for item in work_unit_refs],
                "artifacts": deepcopy(artifact_refs),
                "verification": deepcopy(verification_refs),
                "outcome": {
                    "planned": deepcopy(planned_outcome),
                    "actual_verification_results": list(verification_results),
                },
            }
        )
    results.sort(key=lambda item: (item["created_at"], item["decision_id"]), reverse=True)
    return results[:limit]


def find_precedents_across_stores(
    stores: Sequence[Mapping[str, Any]],
    *,
    category: str,
    limit: int = 50,
    **filters: Any,
) -> list[dict[str, Any]]:
    if not stores:
        return []
    combined: dict[str, dict[str, Any]] = {}
    for store in stores:
        for item in find_precedents(
            store,
            category=category,
            limit=1000,
            **filters,
        ):
            existing = combined.get(item["decision_id"])
            if existing is not None and existing != item:
                raise DecisionGraphError(
                    f"precedent Decision id conflicts across stores: {item['decision_id']}"
                )
            combined[item["decision_id"]] = item
    results = sorted(
        combined.values(),
        key=lambda item: (item["created_at"], item["decision_id"]),
        reverse=True,
    )
    return results[:limit]


def build_canonical_indexes(
    *,
    workflow_state: Mapping[str, Any] | None = None,
    business_map: Mapping[str, Any] | None = None,
    artifact_manifests: Sequence[Mapping[str, Any]] = (),
    verification_evidence: Sequence[Mapping[str, Any]] = (),
    policy_decisions: Sequence[Mapping[str, Any]] = (),
) -> dict[str, dict[str, dict[str, Any]]]:
    indexes: dict[str, dict[str, dict[str, Any]]] = {}
    if workflow_state is not None:
        work_units = workflow_state.get("work_units", [])
        if workflow_state.get("workflow_id") and workflow_state.get("run_id"):
            task_reference = managed_task_ref(workflow_state)
            indexes["Task"] = {
                task_reference["canonical_id"]: {
                    "ref_kind": task_reference["ref_kind"]
                }
            }
            indexes["WorkUnit"] = {}
            for item in work_units:
                if not isinstance(item, Mapping) or not item.get("work_unit_id"):
                    continue
                reference = managed_work_unit_ref(
                    workflow_state, str(item["work_unit_id"])
                )
                indexes["WorkUnit"][reference["canonical_id"]] = {
                    "ref_kind": reference["ref_kind"]
                }
        else:
            # Preserve the Phase 1 pure-helper input used by existing callers;
            # Managed capture never uses these unscoped identities.
            indexes["WorkUnit"] = {
                str(item["work_unit_id"]): {}
                for item in work_units
                if isinstance(item, Mapping) and item.get("work_unit_id")
            }
    if business_map is not None:
        indexes["Claim"] = {
            str(item["claim_id"]): {}
            for item in business_map.get("claims", [])
            if isinstance(item, Mapping) and item.get("claim_id")
        }
        indexes["Source"] = {
            str(item["source_id"]): {}
            for item in business_map.get("sources", [])
            if isinstance(item, Mapping) and item.get("source_id")
        }
    if artifact_manifests:
        artifact_index: dict[str, dict[str, Any]] = {}
        for manifest in artifact_manifests:
            for item in manifest.get("artifacts", []):
                if isinstance(item, Mapping) and item.get("artifact_id"):
                    artifact_index[str(item["artifact_id"])] = {"sha256": item.get("sha256")}
        indexes["Artifact"] = artifact_index
    if verification_evidence:
        verification_index: dict[str, dict[str, Any]] = {}
        for evidence in verification_evidence:
            digest = sha256_payload(evidence)
            for criterion in evidence.get("acceptance_criteria", []):
                if isinstance(criterion, Mapping) and criterion.get("id"):
                    status = criterion.get("status")
                    if status not in VERIFICATION_RESULTS:
                        raise DecisionGraphError(
                            "Verification acceptance criterion status is invalid"
                        )
                    verification_index[str(criterion["id"])] = {
                        "sha256": digest,
                        "status": status,
                        "ref_kind": "acceptance_criterion",
                    }
        indexes["Verification"] = verification_index
    if policy_decisions:
        policy_index: dict[str, dict[str, Any]] = {}
        for envelope in policy_decisions:
            digest = sha256_payload(envelope)
            policy_index[f"policy-decision:{digest}"] = {"sha256": digest}
        indexes["Policy"] = policy_index
    return indexes


def validate_canonical_references(
    store: Mapping[str, Any], indexes: Mapping[str, Mapping[str, Mapping[str, Any]]]
) -> list[dict[str, str]]:
    validate_store(store)
    issues: list[dict[str, str]] = []
    nodes, _, _ = _record_indexes(store)
    for node_id in sorted(nodes):
        record = nodes[node_id]
        node_type = record["node_type"]
        if node_type not in indexes:
            continue
        reference = record["canonical_ref"]
        authoritative = indexes[node_type].get(reference["canonical_id"])
        if authoritative is None:
            issues.append(
                {"code": "canonical_ref_missing", "node_id": node_id, "node_type": node_type}
            )
            continue
        for field in ("sha256", "status", "completion_status", "ref_kind"):
            if field in reference and authoritative.get(field) != reference[field]:
                issues.append(
                    {
                        "code": f"canonical_ref_{field}_mismatch",
                        "node_id": node_id,
                        "node_type": node_type,
                    }
                )
    return issues


class DecisionGraphRepository:
    """Secure JSON persistence below one already-authorized ARTIFACT_ROOT."""

    STORE_NAME = "decision-records.json"
    PROJECTION_NAME = "graph-index.json"

    def __init__(self, artifact_root: str | os.PathLike[str], relative_directory: str):
        root = Path(artifact_root)
        if not root.is_absolute():
            raise DecisionGraphError("artifact_root must be absolute")
        self.artifact_root = Path(os.path.normpath(str(root)))
        self.relative_directory = _validate_relative_path(
            relative_directory, "decision graph relative directory"
        )
        self.store_relative = f"{self.relative_directory}/{self.STORE_NAME}"
        self.projection_relative = f"{self.relative_directory}/{self.PROJECTION_NAME}"

    @property
    def store_path(self) -> Path:
        return self.artifact_root.joinpath(*PurePosixPath(self.store_relative).parts)

    @property
    def projection_path(self) -> Path:
        return self.artifact_root.joinpath(*PurePosixPath(self.projection_relative).parts)

    def _read_text(self, path: Path, *, limit: int, label: str) -> str:
        return secure_io().read_secure_text(path, limit=limit, label=label)

    def load_store(self) -> dict[str, Any]:
        return store_from_json(
            self._read_text(self.store_path, limit=MAX_STORE_BYTES, label="Decision Graph canonical store")
        )

    def load_projection(self, store: Mapping[str, Any], *, rebuild_if_needed: bool = True) -> dict[str, Any]:
        try:
            projection = json.loads(
                self._read_text(
                    self.projection_path,
                    limit=MAX_PROJECTION_BYTES,
                    label="Decision Graph projection",
                )
            )
            validate_projection(projection, store)
            return projection
        except (FileNotFoundError, json.JSONDecodeError, DecisionGraphError, secure_io().SecureControlFileError):
            if not rebuild_if_needed:
                raise
            return self.write_projection(store)

    def write_store(
        self,
        store: Mapping[str, Any],
        *,
        create: bool,
        expected_store_digest: str | None = None,
    ) -> dict[str, Any]:
        payload = store_to_json(store)
        expected_file_digest: str | None = None
        if not create:
            current = self._read_text(
                self.store_path, limit=MAX_STORE_BYTES, label="Decision Graph canonical store"
            )
            current_store = store_from_json(current)
            if current_store["store_digest"] != expected_store_digest:
                raise DecisionGraphError("Decision Graph store revision/digest CAS conflict")
            if store["store_digest"] != current_store["store_digest"]:
                for field in ("namespace", "workflow_ref", "created_at"):
                    if store[field] != current_store[field]:
                        raise DecisionGraphError(
                            f"append-only store update cannot change {field}"
                        )
                if int(store["revision"]) <= int(current_store["revision"]):
                    raise DecisionGraphError(
                        "append-only store update must advance revision"
                    )
                current_records = {
                    item["record_id"]: item for item in current_store["records"]
                }
                candidate_records = {item["record_id"]: item for item in store["records"]}
                if len(candidate_records) <= len(current_records) or any(
                    candidate_records.get(record_id) != record
                    for record_id, record in current_records.items()
                ):
                    raise DecisionGraphError(
                        "append-only store update must preserve every immutable record"
                    )
                if _parse_timestamp(
                    store["updated_at"], "store.updated_at"
                ) < _parse_timestamp(
                    current_store["updated_at"], "current_store.updated_at"
                ):
                    raise DecisionGraphError(
                        "append-only store update cannot move updated_at backwards"
                    )
            expected_file_digest = hashlib.sha256(current.encode("utf-8")).hexdigest()
        result = secure_io().atomic_write_secure_text(
            self.artifact_root,
            self.store_relative.replace("/", os.sep),
            payload,
            limit=MAX_STORE_BYTES,
            label="Decision Graph canonical store",
            create=create,
            expected_sha256=expected_file_digest,
            create_parents=True,
        )
        return {**result, "store_digest": store["store_digest"]}

    def write_projection(self, store: Mapping[str, Any]) -> dict[str, Any]:
        source = deepcopy(dict(store))
        validate_store(source)
        requested_digest = str(source["store_digest"])
        current_store = self.load_store()
        if current_store["store_digest"] != requested_digest:
            raise DecisionGraphError(
                "projection source store is stale before rebuild; reload canonical records"
            )

        source_advanced = False
        control_files = secure_io()
        for _attempt in range(8):
            projection = rebuild_projection(source)
            payload = canonical_json(projection)
            create = True
            expected: str | None = None
            try:
                current = self._read_text(
                    self.projection_path,
                    limit=MAX_PROJECTION_BYTES,
                    label="Decision Graph projection",
                )
                create = False
                expected = hashlib.sha256(current.encode("utf-8")).hexdigest()
            except (FileNotFoundError, control_files.SecureControlFileError) as exc:
                if (
                    isinstance(exc, control_files.SecureControlFileError)
                    and "cannot securely read" not in str(exc)
                ):
                    raise
            try:
                control_files.atomic_write_secure_text(
                    self.artifact_root,
                    self.projection_relative.replace("/", os.sep),
                    payload,
                    limit=MAX_PROJECTION_BYTES,
                    label="Decision Graph projection",
                    create=create,
                    expected_sha256=expected,
                    create_parents=True,
                )
            except control_files.SecureControlFileError as exc:
                conflict = (
                    "exclusive create failed" in str(exc)
                    or "compare-and-swap conflict" in str(exc)
                )
                if not conflict:
                    raise
                latest = self.load_store()
                if latest["store_digest"] != source["store_digest"]:
                    source = latest
                    source_advanced = True
                continue

            latest = self.load_store()
            if latest["store_digest"] != source["store_digest"]:
                source = latest
                source_advanced = True
                continue
            if source_advanced:
                raise DecisionGraphError(
                    "projection source store changed during rebuild; "
                    "latest projection was rebuilt, retry with canonical records"
                )
            return projection
        raise DecisionGraphError(
            "projection rebuild could not converge on a stable canonical store"
        )

    def commit(
        self,
        store: Mapping[str, Any],
        *,
        create: bool,
        expected_store_digest: str | None = None,
    ) -> dict[str, Any]:
        result = self.write_store(
            store, create=create, expected_store_digest=expected_store_digest
        )
        try:
            projection = self.write_projection(store)
        except Exception as exc:
            raise ProjectionCommitError(
                "canonical Decision records committed; projection rebuild is required",
                store_digest=str(store["store_digest"]),
            ) from exc
        return {"store": result, "projection_digest": projection["projection_digest"]}


def managed_repository(
    workflow_state_path: str | os.PathLike[str], *, require_active: bool
) -> tuple[DecisionGraphRepository, dict[str, Any]]:
    runtime = workflow_runtime()
    state_path = Path(workflow_state_path)
    state = runtime.load_state(
        state_path, validate_artifacts=False, allow_inactive_lease=not require_active
    )
    implementation_root = Path(state["implementation_root"])
    artifact_root = implementation_root / "codex_artifact"
    state_parent = state_path.parent.resolve()
    relative = state_parent.relative_to(artifact_root.resolve()).as_posix()
    repository = DecisionGraphRepository(artifact_root, f"{relative}/decision-graph")
    return repository, state


def _mutate_managed_graph(
    workflow_state_path: str | os.PathLike[str],
    *,
    expected_revision: int,
    created_at: str,
    mutation: Callable[[dict[str, Any]], tuple[dict[str, Any], Any]],
    additional_artifact_links: Sequence[str] = (),
    prepare_artifact_links: Callable[[Mapping[str, Any]], Sequence[str]] | None = None,
) -> dict[str, Any]:
    runtime = workflow_runtime()
    state_path = Path(workflow_state_path)
    baseline = runtime.load_state(state_path, validate_artifacts=False)
    if int(baseline["revision"]) != expected_revision:
        raise DecisionGraphError(
            f"workflow CAS revision mismatch: expected={expected_revision} actual={baseline['revision']}"
        )
    with runtime.state_lock(state_path):
        state = runtime.load_state(state_path, validate_artifacts=False)
        if int(state["revision"]) != expected_revision:
            raise DecisionGraphError(
                f"workflow CAS revision mismatch: expected={expected_revision} actual={state['revision']}"
            )
        repository, _ = managed_repository(state_path, require_active=True)
        try:
            current = repository.load_store()
            create = False
            expected_store_digest = current["store_digest"]
            if current["workflow_ref"] != {
                "workflow_id": state["workflow_id"], "run_id": state["run_id"]
            }:
                raise DecisionGraphError("Decision Graph store is bound to another workflow")
        except (FileNotFoundError, secure_io().SecureControlFileError) as exc:
            if isinstance(exc, secure_io().SecureControlFileError) and not isinstance(
                exc.__cause__, FileNotFoundError
            ):
                raise
            create = True
            expected_store_digest = None
            current = empty_store(
                f"workflow:{state['workflow_id']}:{state['run_id']}",
                {"workflow_id": state["workflow_id"], "run_id": state["run_id"]},
                created_at=created_at,
            )
        updated, mutation_result = mutation(current)
        links = set(runtime.string_list(state.get("artifact_links")))
        required_links = {str(repository.store_path), str(repository.projection_path)}
        prepared_links = (
            prepare_artifact_links(state) if prepare_artifact_links is not None else ()
        )
        for raw_link in (*additional_artifact_links, *prepared_links):
            link = str(raw_link)
            try:
                runtime.local_artifact_path(link, Path(str(state["runtime_root"])))
            except ValueError as exc:
                raise DecisionGraphError(
                    f"Decision Graph additional artifact link is out of bounds: {link}"
                ) from exc
            required_links.add(link)
        graph_changed = updated["store_digest"] != current["store_digest"] or create
        projection_valid = False
        if not graph_changed:
            try:
                repository.load_projection(updated, rebuild_if_needed=False)
                projection_valid = True
            except (DecisionGraphError, FileNotFoundError, secure_io().SecureControlFileError):
                projection_valid = False
        if not graph_changed and projection_valid and required_links.issubset(links):
            return {
                "status": "unchanged",
                "workflow_revision": expected_revision,
                "store_revision": updated["revision"],
                "store_digest": updated["store_digest"],
                "result": mutation_result,
                "persistence": {"status": "already_synchronized"},
            }
        commit = repository.commit(
            updated, create=create, expected_store_digest=expected_store_digest
        )
        links.update(required_links)
        if not graph_changed and links == set(runtime.string_list(state.get("artifact_links"))):
            return {
                "status": "recorded" if graph_changed else "unchanged",
                "workflow_revision": expected_revision,
                "store_revision": updated["revision"],
                "store_digest": updated["store_digest"],
                "result": mutation_result,
                "persistence": commit,
            }
        state["artifact_links"] = sorted(links)
        runtime.save_state(state_path, state, expected_revision=expected_revision)
        return {
            "status": "recorded",
            "workflow_revision": expected_revision + 1,
            "store_revision": updated["revision"],
            "store_digest": updated["store_digest"],
            "result": mutation_result,
            "persistence": commit,
        }


def _read_json_argument(
    path_value: str, label: str, *, allowed_root: str | os.PathLike[str]
) -> dict[str, Any]:
    control_files = secure_io()
    root = control_files._canonical_directory(allowed_root, f"{label} allowed root")
    raw = os.fspath(path_value)
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise DecisionGraphError(f"{label} path must be non-empty")
    if os.path.isabs(raw):
        path = control_files._canonical_path(raw, label)
    else:
        parts = control_files._relative_parts(raw, label)
        path = control_files._canonical_path(root.joinpath(*parts), label)
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise DecisionGraphError(
            f"{label} must be contained by the Managed Workflow implementation_root"
        ) from exc
    payload = control_files.read_secure_text(path, limit=MAX_STORE_BYTES, label=label)
    try:
        value = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise DecisionGraphError(f"{label} contains invalid JSON") from exc
    if not isinstance(value, dict):
        raise DecisionGraphError(f"{label} must contain one JSON object")
    return value


def _load_managed_store(path_value: str) -> tuple[DecisionGraphRepository, dict[str, Any]]:
    repository, _ = managed_repository(path_value, require_active=False)
    return repository, repository.load_store()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    register = commands.add_parser("register-node")
    register.add_argument("--workflow-state", required=True)
    register.add_argument("--expected-revision", required=True, type=int)
    register.add_argument("--input", required=True)

    capture = commands.add_parser("record-decision")
    capture.add_argument("--workflow-state", required=True)
    capture.add_argument("--expected-revision", required=True, type=int)
    capture.add_argument("--input", required=True)

    synchronize = commands.add_parser("sync")
    synchronize.add_argument("--workflow-state", required=True)
    synchronize.add_argument("--expected-revision", required=True, type=int)
    synchronize.add_argument("--input", required=True)

    link = commands.add_parser("link")
    link.add_argument("--workflow-state", required=True)
    link.add_argument("--expected-revision", required=True, type=int)
    link.add_argument("--edge-type", required=True, choices=sorted(EDGE_TYPES))
    link.add_argument("--source-id", required=True)
    link.add_argument("--target-id", required=True)
    link.add_argument("--created-at", required=True)
    link.add_argument("--reason-summary", default="")

    invalidate = commands.add_parser("invalidate")
    invalidate.add_argument("--workflow-state", required=True)
    invalidate.add_argument("--expected-revision", required=True, type=int)
    invalidate.add_argument("--target-node-id", required=True)
    invalidate.add_argument("--invalidator-node-id", required=True)
    invalidate.add_argument("--created-at", required=True)
    invalidate.add_argument("--reason-summary", required=True)

    trace = commands.add_parser("trace")
    trace.add_argument("--workflow-state", required=True)
    trace.add_argument("--node-id", required=True)
    trace.add_argument("--direction", choices=("ancestors", "descendants", "both"), default="both")
    trace.add_argument("--max-depth", type=int, default=0)
    trace.add_argument("--as-of", default="")

    precedents = commands.add_parser("precedents")
    precedents.add_argument("--workflow-state", required=True)
    precedents.add_argument("--related-workflow-state", action="append", default=[])
    precedents.add_argument("--category", required=True)
    precedents.add_argument("--current-decision-id", default="")
    precedents.add_argument("--task-type", default="")
    precedents.add_argument("--affected-path", default="")
    precedents.add_argument("--policy-id", default="")
    precedents.add_argument("--basis-type", default="")
    precedents.add_argument("--outcome-kind", default="")
    precedents.add_argument("--verification-result", default="")
    precedents.add_argument("--tag", action="append", default=[])
    precedents.add_argument("--created-after", default="")
    precedents.add_argument("--created-before", default="")
    precedents.add_argument("--limit", type=int, default=50)

    impact = commands.add_parser("impact")
    impact.add_argument("--workflow-state", required=True)
    impact.add_argument("--node-id", required=True)
    impact.add_argument("--max-depth", type=int, default=0)
    impact.add_argument("--as-of", default="")

    validate = commands.add_parser("validate")
    validate.add_argument("--workflow-state", required=True)
    validate.add_argument("--input", default="")

    rebuild = commands.add_parser("rebuild")
    rebuild.add_argument("--workflow-state", required=True)
    return parser


def _record_decision_from_input(
    store: Mapping[str, Any], value: Mapping[str, Any]
) -> tuple[dict[str, Any], str]:
    allowed = {
        "decision_key", "category", "authority", "task_ref", "created_at",
        "rationale_summary", "basis_refs", "outcome", "supersedes", "metadata",
    }
    _require_exact_fields(
        value,
        {"decision_key", "category", "authority", "task_ref", "created_at", "rationale_summary", "basis_refs", "outcome"},
        allowed,
        "record-decision input",
    )
    return record_decision(
        store,
        decision_key=value["decision_key"],
        category=value["category"],
        authority=value["authority"],
        task_ref=value["task_ref"],
        created_at=value["created_at"],
        rationale_summary=value["rationale_summary"],
        basis_refs=value["basis_refs"],
        outcome=value["outcome"],
        supersedes=value.get("supersedes", []),
        metadata=value.get("metadata", {}),
    )


CANONICAL_INPUT_FIELDS = frozenset(
    {
        "business_map_root",
        "policy_decisions",
        "artifact_manifest_paths",
        "verification_results",
    }
)


def _managed_capture_input(value: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    canonical = {
        key: deepcopy(value[key]) for key in CANONICAL_INPUT_FIELDS if key in value
    }
    candidate = {
        key: deepcopy(item)
        for key, item in value.items()
        if key not in CANONICAL_INPUT_FIELDS
    }
    return candidate, canonical


def _managed_sync_input(value: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    allowed = {
        "created_at",
        "business_map_root",
        "policy_decisions",
        "verification_bindings",
    }
    _require_exact_fields(
        value, {"created_at"}, allowed, "Decision Graph sync input"
    )
    created_at = str(value["created_at"])
    _parse_timestamp(created_at, "sync.created_at")
    return created_at, {
        key: deepcopy(value[key])
        for key in allowed - {"created_at"}
        if key in value
    }


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command in {"register-node", "link"}:
            raise DecisionGraphError(
                f"{args.command} is a low-level library/selftest primitive and cannot mutate Managed Workflow storage"
            )
        if args.command in {"record-decision", "sync"}:
            _, workflow_state = managed_repository(args.workflow_state, require_active=True)
            value = _read_json_argument(
                args.input,
                f"{args.command} input",
                allowed_root=workflow_state["implementation_root"],
            )
            created_at = str(value.get("created_at", ""))
            if args.command == "record-decision":
                candidate, canonical = _managed_capture_input(value)
                result = activate_managed_decision_trace(
                    args.workflow_state,
                    material_decision=True,
                    expected_revision=args.expected_revision,
                    candidate=candidate,
                    **canonical,
                )
            else:
                created_at, canonical = _managed_sync_input(value)
                result = sync_managed_decision_graph(
                    args.workflow_state,
                    expected_revision=args.expected_revision,
                    created_at=created_at,
                    **canonical,
                )
        elif args.command == "invalidate":
            result = _mutate_managed_graph(
                args.workflow_state,
                expected_revision=args.expected_revision,
                created_at=args.created_at,
                mutation=lambda store: record_invalidation(
                    store,
                    target_node_id=args.target_node_id,
                    invalidator_node_id=args.invalidator_node_id,
                    created_at=args.created_at,
                    reason_summary=args.reason_summary,
                ),
            )
        elif args.command == "trace":
            _, store = _load_managed_store(args.workflow_state)
            if args.direction == "ancestors":
                result = trace_ancestors(store, args.node_id, max_depth=args.max_depth, as_of=args.as_of)
            elif args.direction == "descendants":
                result = trace_descendants(store, args.node_id, max_depth=args.max_depth, as_of=args.as_of)
            else:
                result = trace_causal_chain(store, args.node_id, max_depth=args.max_depth, as_of=args.as_of)
        elif args.command == "precedents":
            _, store = _load_managed_store(args.workflow_state)
            stores = [store]
            for related in args.related_workflow_state:
                _, related_store = _load_managed_store(related)
                stores.append(related_store)
            result = find_precedents_across_stores(
                stores,
                category=args.category,
                current_decision_id=args.current_decision_id,
                task_type=args.task_type,
                affected_path=args.affected_path,
                policy_id=args.policy_id,
                basis_type=args.basis_type,
                outcome_kind=args.outcome_kind,
                verification_result=args.verification_result,
                tags=args.tag,
                created_after=args.created_after,
                created_before=args.created_before,
                limit=args.limit,
            )
        elif args.command == "impact":
            _, store = _load_managed_store(args.workflow_state)
            result = analyze_impact(store, args.node_id, max_depth=args.max_depth, as_of=args.as_of)
        elif args.command == "validate":
            canonical: dict[str, Any] = {}
            if args.input:
                _, workflow_state = managed_repository(
                    args.workflow_state, require_active=False
                )
                value = _read_json_argument(
                    args.input,
                    "validate input",
                    allowed_root=workflow_state["implementation_root"],
                )
                _require_exact_fields(
                    value, set(), set(CANONICAL_INPUT_FIELDS), "validate input"
                )
                canonical = deepcopy(value)
            result = validate_managed_graph(
                args.workflow_state, **canonical
            )
        elif args.command == "rebuild":
            state_path = Path(args.workflow_state)
            with workflow_runtime().state_lock(state_path):
                repository, _ = managed_repository(state_path, require_active=False)
                store = repository.load_store()
                projection = repository.write_projection(store)
            result = {
                "status": "rebuilt",
                "store_digest": store["store_digest"],
                "projection_digest": projection["projection_digest"],
            }
        else:  # pragma: no cover - argparse owns the command enum
            raise DecisionGraphError(f"unknown command: {args.command}")
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    except (DecisionGraphError, secure_io().SecureControlFileError, ValueError, OSError) as exc:
        print(
            json.dumps(
                {"status": "error", "error": str(exc)},
                ensure_ascii=False,
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DecisionGraphError",
    "ProjectionCommitError",
    "NODE_TYPES",
    "EDGE_TYPES",
    "empty_store",
    "register_node",
    "record_decision",
    "add_relationship",
    "record_invalidation",
    "trace_ancestors",
    "trace_descendants",
    "trace_causal_chain",
    "find_precedents",
    "find_precedents_across_stores",
    "analyze_impact",
    "current_validity",
    "validate_store",
    "rebuild_projection",
    "validate_projection",
    "store_to_json",
    "store_from_json",
    "build_canonical_indexes",
    "validate_canonical_references",
    "validate_canonical_closure",
    "activate_managed_decision_trace",
    "capture_managed_decision",
    "sync_managed_decision_graph",
    "build_managed_verification_subjects",
    "validate_managed_graph",
    "stable_node_ref_id",
    "stable_decision_id",
]
