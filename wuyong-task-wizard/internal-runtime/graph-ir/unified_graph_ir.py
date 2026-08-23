"""Dependency-free canonical implementation of Wuyong Unified Graph IR v1.

The module owns deterministic identity, validation, revisioned changesets,
queries and rebuildable projections. Domain semantics stay in adapters.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata
from typing import Any, Iterable, Mapping, Protocol, Sequence

SCHEMA_VERSION = "wuyong-graph-ir/v1"
VERIFICATION_STATUSES = frozenset({"verified", "candidate", "unverified", "contradicted", "superseded"})
CONFIDENCE_LEVELS = frozenset({"high", "medium", "low"})
FRESHNESS_LEVELS = frozenset({"current", "stale", "unknown"})
GRAPH_KINDS = frozenset({"code", "business", "cross_domain", "task"})
QUERY_ASSURANCE_SCHEMA_VERSION = "wuyong-graph-ir.query-assurance/v1"
_ID_SAFE = re.compile(r"[^a-z0-9._-]+")
_SHA256_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


def _mapping(value: Mapping[str, Any] | None) -> dict[str, Any]:
    return dict(value or {})


def _strings(value: Iterable[str] | None) -> tuple[str, ...]:
    return tuple(str(item) for item in (value or ()))


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _canonical_part(value: str) -> str:
    value = unicodedata.normalize("NFC", str(value)).strip().replace("\\", "/")
    return re.sub(r"\s+", " ", value)


def _prefix(value: str) -> str:
    return _ID_SAFE.sub("-", _canonical_part(value).lower()).strip("-") or "item"


def _stable_id(category: str, namespace: str, type_name: str, parts: Sequence[str]) -> str:
    material = "\x1f".join((_canonical_part(namespace), _canonical_part(type_name),
                             *(_canonical_part(part) for part in parts)))
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
    return f"{_prefix(namespace)}:{category}:{_prefix(type_name)}:{digest}"


def stable_evidence_id(namespace: str, source_uri: str, source_path: str = "", capture_method: str = "") -> str:
    """Return the legacy evidence ID byte-for-byte; do not use for new source identity."""
    return _stable_id("evidence", namespace, capture_method or "source", (source_uri, source_path))


def stable_source_identity(namespace: str, source_uri: str, source_path: str = "") -> str:
    """Identify a source independently of its capture or observation metadata."""
    return _stable_id("source", namespace, "identity", (source_uri, source_path))


def stable_evidence_observation_id(
    namespace: str,
    source_uri: str,
    source_path: str = "",
    capture_method: str = "",
    *,
    source_digest: str = "",
    source_version: str = "",
    source_commit: str = "",
    extractor: str = "",
    extractor_version: str = "",
) -> str:
    """Return an observation ID with an empty-observation legacy fallback.

    An observation binds the stable source, content digest, source commit and
    capture/extractor semantics. Capture time, summary and the display-oriented
    ``source_version`` are intentionally excluded, so recapturing the same
    content at the same commit with the same extractor is idempotent.
    """
    del source_version  # accepted for call compatibility; deliberately not identity material
    if not any((source_digest, source_commit, capture_method, extractor, extractor_version)):
        return stable_evidence_id(namespace, source_uri, source_path, capture_method)
    source_identity = stable_source_identity(namespace, source_uri, source_path)
    observation = (source_identity, source_digest, source_commit, capture_method, extractor, extractor_version)
    return _stable_id("evidence", namespace, "observation", observation)


def stable_node_id(namespace: str, type: str, canonical_key: str) -> str:
    return _stable_id("node", namespace, type, (canonical_key,))


def stable_edge_id(namespace: str, type: str, source_id: str, target_id: str, canonical_key: str = "") -> str:
    return _stable_id("edge", namespace, type, (source_id, target_id, canonical_key))


@dataclass(frozen=True)
class Evidence:
    id: str
    kind: str
    source_uri: str
    source_path: str = ""
    source_digest: str = ""
    source_version: str = ""
    source_commit: str = ""
    capture_method: str = ""
    captured_at: str = ""
    extractor: str = ""
    extractor_version: str = ""
    summary: str = ""
    source_identity: str = ""

    def __post_init__(self) -> None:
        # Old v1 producers used the observation ID as the source identity.  Keep
        # those payloads readable while new producers distinguish the two.
        if not self.source_identity:
            object.__setattr__(self, "source_identity", self.id)

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in (
            "id", "kind", "source_uri", "source_path", "source_digest", "source_version",
            "source_commit", "capture_method", "captured_at", "extractor", "extractor_version", "summary",
            "source_identity")}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "Evidence":
        return cls(**{name: str(value.get(name, "")) for name in cls.__dataclass_fields__})


@dataclass(frozen=True)
class Node:
    id: str
    namespace: str
    type: str
    label: str
    graph_kind: str = "code"
    aliases: tuple[str, ...] = ()
    locator: str = ""
    properties: Mapping[str, Any] = field(default_factory=dict)
    verification_status: str = "unverified"
    confidence: str = "low"
    freshness: str = "unknown"
    evidence_refs: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()
    claim_refs: tuple[str, ...] = ()
    observed_at: str = ""
    valid_from: str = ""
    valid_to: str = ""
    superseded_by: str = ""
    revision: int = 0
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version, "graph_kind": self.graph_kind, "id": self.id,
            "namespace": self.namespace, "type": self.type, "label": self.label,
            "aliases": list(self.aliases), "locator": self.locator, "properties": _mapping(self.properties),
            "verification_status": self.verification_status, "confidence": self.confidence,
            "freshness": self.freshness, "evidence_refs": list(self.evidence_refs),
            "source_refs": list(self.source_refs), "claim_refs": list(self.claim_refs),
            "observed_at": self.observed_at, "valid_from": self.valid_from, "valid_to": self.valid_to,
            "superseded_by": self.superseded_by, "revision": self.revision,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "Node":
        return cls(
            id=str(value.get("id", "")), namespace=str(value.get("namespace", "")),
            type=str(value.get("type", "")), label=str(value.get("label", "")),
            graph_kind=str(value.get("graph_kind", "")), aliases=_strings(value.get("aliases")),
            locator=str(value.get("locator", "")), properties=_mapping(value.get("properties")),
            verification_status=str(value.get("verification_status", "unverified")),
            confidence=str(value.get("confidence", "low")), freshness=str(value.get("freshness", "unknown")),
            evidence_refs=_strings(value.get("evidence_refs")), source_refs=_strings(value.get("source_refs")),
            claim_refs=_strings(value.get("claim_refs")), observed_at=str(value.get("observed_at", "")),
            valid_from=str(value.get("valid_from", "")), valid_to=str(value.get("valid_to", "")),
            superseded_by=str(value.get("superseded_by", "")), revision=int(value.get("revision", 0)),
            schema_version=str(value.get("schema_version", "")),
        )


@dataclass(frozen=True)
class Edge:
    id: str
    namespace: str
    type: str
    source_id: str
    target_id: str
    label: str = ""
    graph_kind: str = "code"
    aliases: tuple[str, ...] = ()
    locator: str = ""
    properties: Mapping[str, Any] = field(default_factory=dict)
    verification_status: str = "unverified"
    confidence: str = "low"
    freshness: str = "unknown"
    evidence_refs: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()
    claim_refs: tuple[str, ...] = ()
    observed_at: str = ""
    valid_from: str = ""
    valid_to: str = ""
    superseded_by: str = ""
    revision: int = 0
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version, "graph_kind": self.graph_kind, "id": self.id,
            "namespace": self.namespace, "type": self.type, "label": self.label,
            "aliases": list(self.aliases), "locator": self.locator, "properties": _mapping(self.properties),
            "verification_status": self.verification_status, "confidence": self.confidence,
            "freshness": self.freshness, "evidence_refs": list(self.evidence_refs),
            "source_refs": list(self.source_refs), "claim_refs": list(self.claim_refs),
            "observed_at": self.observed_at, "valid_from": self.valid_from, "valid_to": self.valid_to,
            "superseded_by": self.superseded_by, "revision": self.revision,
            "source_id": self.source_id, "target_id": self.target_id,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "Edge":
        return cls(
            id=str(value.get("id", "")), namespace=str(value.get("namespace", "")),
            type=str(value.get("type", "")), source_id=str(value.get("source_id", "")),
            target_id=str(value.get("target_id", "")), label=str(value.get("label", "")),
            graph_kind=str(value.get("graph_kind", "")), aliases=_strings(value.get("aliases")),
            locator=str(value.get("locator", "")), properties=_mapping(value.get("properties")),
            verification_status=str(value.get("verification_status", "unverified")),
            confidence=str(value.get("confidence", "low")), freshness=str(value.get("freshness", "unknown")),
            evidence_refs=_strings(value.get("evidence_refs")), source_refs=_strings(value.get("source_refs")),
            claim_refs=_strings(value.get("claim_refs")), observed_at=str(value.get("observed_at", "")),
            valid_from=str(value.get("valid_from", "")), valid_to=str(value.get("valid_to", "")),
            superseded_by=str(value.get("superseded_by", "")), revision=int(value.get("revision", 0)),
            schema_version=str(value.get("schema_version", "")),
        )


@dataclass(frozen=True)
class GraphDocument:
    graph_id: str
    namespace: str
    graph_kind: str = "code"
    revision: int = 0
    parent_revision: int | None = None
    created_at: str = ""
    updated_at: str = ""
    evidence: tuple[Evidence, ...] = ()
    nodes: tuple[Node, ...] = ()
    edges: tuple[Edge, ...] = ()
    applied_changesets: Mapping[str, str] = field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version, "graph_kind": self.graph_kind,
            "graph_id": self.graph_id, "namespace": self.namespace, "revision": self.revision,
            "parent_revision": self.parent_revision, "created_at": self.created_at, "updated_at": self.updated_at,
            "evidence": [item.to_dict() for item in sorted(self.evidence, key=lambda x: x.id)],
            "nodes": [item.to_dict() for item in sorted(self.nodes, key=lambda x: x.id)],
            "edges": [item.to_dict() for item in sorted(self.edges, key=lambda x: x.id)],
            "applied_changesets": dict(sorted(self.applied_changesets.items())),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "GraphDocument":
        return cls(
            graph_id=str(value.get("graph_id", "")), namespace=str(value.get("namespace", "")),
            graph_kind=str(value.get("graph_kind", "")), revision=int(value.get("revision", 0)),
            parent_revision=value.get("parent_revision"), created_at=str(value.get("created_at", "")),
            updated_at=str(value.get("updated_at", "")),
            evidence=tuple(Evidence.from_dict(item) for item in value.get("evidence", ())),
            nodes=tuple(Node.from_dict(item) for item in value.get("nodes", ())),
            edges=tuple(Edge.from_dict(item) for item in value.get("edges", ())),
            applied_changesets={str(k): str(v) for k, v in _mapping(value.get("applied_changesets")).items()},
            schema_version=str(value.get("schema_version", "")),
        )


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    path: str
    message: str
    def to_dict(self) -> dict[str, str]: return {"code": self.code, "path": self.path, "message": self.message}


class GraphValidationError(ValueError):
    def __init__(self, issues: Sequence[ValidationIssue]):
        self.issues = tuple(issues)
        super().__init__("; ".join(f"{item.path}: {item.message}" for item in issues))


class StaleRevisionError(ValueError): pass
class ChangeSetConflictError(ValueError): pass


def _parse_time(value: str, path: str, issues: list[ValidationIssue]) -> datetime | None:
    if not value: return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        issues.append(ValidationIssue("invalid_datetime", path, "must be ISO-8601")); return None


def _validate_fact(item: Node | Edge, path: str, evidence_ids: set[str], issues: list[ValidationIssue]) -> None:
    if item.schema_version != SCHEMA_VERSION: issues.append(ValidationIssue("schema_version", f"{path}.schema_version", SCHEMA_VERSION))
    if not item.id or not item.namespace or not item.type: issues.append(ValidationIssue("required", path, "id, namespace and type are required"))
    if item.graph_kind not in GRAPH_KINDS: issues.append(ValidationIssue("graph_kind", f"{path}.graph_kind", item.graph_kind))
    if item.verification_status not in VERIFICATION_STATUSES: issues.append(ValidationIssue("verification_status", f"{path}.verification_status", item.verification_status))
    if item.confidence not in CONFIDENCE_LEVELS: issues.append(ValidationIssue("confidence", f"{path}.confidence", item.confidence))
    if item.freshness not in FRESHNESS_LEVELS: issues.append(ValidationIssue("freshness", f"{path}.freshness", item.freshness))
    missing = sorted(set(item.evidence_refs) - evidence_ids)
    if missing: issues.append(ValidationIssue("missing_evidence", f"{path}.evidence_refs", ",".join(missing)))
    if item.verification_status == "verified" and not item.evidence_refs: issues.append(ValidationIssue("verified_without_evidence", path, "verified facts require evidence"))
    observed = _parse_time(item.observed_at, f"{path}.observed_at", issues)
    start = _parse_time(item.valid_from, f"{path}.valid_from", issues)
    end = _parse_time(item.valid_to, f"{path}.valid_to", issues)
    if start and end and start > end: issues.append(ValidationIssue("temporal_conflict", path, "valid_from follows valid_to"))
    if item.revision < 0: issues.append(ValidationIssue("range", f"{path}.revision", "must be non-negative"))


def validate_graph(graph: GraphDocument | Mapping[str, Any], *, strict: bool = True) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    if isinstance(graph, Mapping):
        graph_fields = set(GraphDocument.__dataclass_fields__)
        shapes = (("$", graph, graph_fields, graph_fields),)
        nested = []
        for collection, cls in (("evidence", Evidence), ("nodes", Node), ("edges", Edge)):
            allowed = set(cls.__dataclass_fields__); required = set(allowed)
            if cls is Evidence:
                required.remove("source_identity")  # accepted legacy v1 input; current output always includes it
            nested.extend((f"{collection}[{i}]", value, required, allowed) for i, value in enumerate(graph.get(collection, ())) if isinstance(value, Mapping))
        for path, value, required, allowed in (*shapes, *nested):
            actual = set(value); missing = sorted(required-actual); extra = sorted(actual-allowed)
            if missing: issues.append(ValidationIssue("missing_fields",path,",".join(missing)))
            if extra: issues.append(ValidationIssue("unknown_fields",path,",".join(extra)))
    document = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph)
    if document.schema_version != SCHEMA_VERSION: issues.append(ValidationIssue("schema_version", "schema_version", SCHEMA_VERSION))
    if not document.graph_id or not document.namespace: issues.append(ValidationIssue("required", "$", "graph_id and namespace are required"))
    if document.graph_kind not in GRAPH_KINDS: issues.append(ValidationIssue("graph_kind", "graph_kind", document.graph_kind))
    if document.revision < 0: issues.append(ValidationIssue("range", "revision", "must be non-negative"))
    evidence_ids: set[str] = set(); node_ids: set[str] = set(); edge_ids: set[str] = set()
    for i, item in enumerate(document.evidence):
        path = f"evidence[{i}]"
        if not item.id or not item.kind or not item.source_uri or not item.source_identity: issues.append(ValidationIssue("required", path, "id, kind, source_uri and source_identity are required"))
        if item.id in evidence_ids: issues.append(ValidationIssue("duplicate_id", f"{path}.id", item.id))
        evidence_ids.add(item.id); _parse_time(item.captured_at, f"{path}.captured_at", issues)
    for label, collection, identifiers in (("nodes", document.nodes, node_ids), ("edges", document.edges, edge_ids)):
        for i, item in enumerate(collection):
            path = f"{label}[{i}]"; _validate_fact(item, path, evidence_ids, issues)
            if item.namespace != document.namespace: issues.append(ValidationIssue("namespace", f"{path}.namespace", "must match graph namespace"))
            if item.revision > document.revision: issues.append(ValidationIssue("future_revision", f"{path}.revision", "must not exceed graph revision"))
            if item.id in identifiers: issues.append(ValidationIssue("duplicate_id", f"{path}.id", item.id))
            identifiers.add(item.id)
    for i, edge in enumerate(document.edges):
        if edge.source_id not in node_ids: issues.append(ValidationIssue("dangling_edge", f"edges[{i}].source_id", edge.source_id))
        if edge.target_id not in node_ids: issues.append(ValidationIssue("dangling_edge", f"edges[{i}].target_id", edge.target_id))
    for i, node in enumerate(document.nodes):
        if node.superseded_by and node.superseded_by not in node_ids: issues.append(ValidationIssue("dangling_supersession", f"nodes[{i}].superseded_by", node.superseded_by))
        if node.superseded_by == node.id: issues.append(ValidationIssue("self_supersession", f"nodes[{i}].superseded_by", node.id))
    for i, edge in enumerate(document.edges):
        if edge.superseded_by and edge.superseded_by not in edge_ids: issues.append(ValidationIssue("dangling_supersession", f"edges[{i}].superseded_by", edge.superseded_by))
        if edge.superseded_by == edge.id: issues.append(ValidationIssue("self_supersession", f"edges[{i}].superseded_by", edge.id))
    result = tuple(issues)
    if strict and result: raise GraphValidationError(result)
    return result


def graph_digest(graph: GraphDocument | Mapping[str, Any]) -> str:
    document = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph)
    return "sha256:" + hashlib.sha256(_canonical_json(document.to_dict()).encode()).hexdigest()


def query_assurance_receipt_digest(receipt: Mapping[str, Any]) -> str:
    material = {str(key): value for key, value in receipt.items() if str(key) != "receipt_digest"}
    return "sha256:" + hashlib.sha256(_canonical_json(material).encode()).hexdigest()


def validate_query_assurance_receipt(
    graph: GraphDocument | Mapping[str, Any],
    receipt: Mapping[str, Any] | None,
    *,
    coverage_status: str,
    graph_freshness: str,
    blind_spots: Iterable[str] = (),
) -> tuple[str, ...]:
    """Validate a graph-bound machine receipt for confirmed-absence queries."""
    if not isinstance(receipt, Mapping) or not receipt:
        return ("receipt_missing",)
    required = {
        "schema_version", "graph_id", "graph_revision", "graph_digest",
        "coverage_status", "graph_freshness", "blind_spots", "checks", "receipt_digest",
    }
    actual = {str(key) for key in receipt}
    problems: list[str] = []
    if required - actual:
        problems.append("missing_fields:" + ",".join(sorted(required - actual)))
    if actual - required:
        problems.append("unknown_fields:" + ",".join(sorted(actual - required)))
    document = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph)
    if receipt.get("schema_version") != QUERY_ASSURANCE_SCHEMA_VERSION:
        problems.append("schema_version")
    if receipt.get("graph_id") != document.graph_id:
        problems.append("graph_id")
    revision = receipt.get("graph_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision != document.revision:
        problems.append("graph_revision")
    if receipt.get("graph_digest") != graph_digest(document):
        problems.append("graph_digest")
    if receipt.get("coverage_status") != coverage_status or coverage_status != "full":
        problems.append("coverage_status")
    if receipt.get("graph_freshness") != graph_freshness or graph_freshness != "current":
        problems.append("graph_freshness")
    receipt_blind_spots = receipt.get("blind_spots")
    expected_blind_spots = sorted(set(str(item) for item in blind_spots))
    if (
        not isinstance(receipt_blind_spots, list)
        or any(not isinstance(item, str) or not item for item in receipt_blind_spots)
        or receipt_blind_spots != expected_blind_spots
        or receipt_blind_spots
    ):
        problems.append("blind_spots")
    checks = receipt.get("checks")
    if not isinstance(checks, Mapping) or set(checks) != {"coverage", "freshness"}:
        problems.append("checks")
    else:
        for check_name in ("coverage", "freshness"):
            check = checks.get(check_name)
            if not isinstance(check, Mapping) or set(check) != {"status", "evidence_digest"}:
                problems.append(f"checks.{check_name}")
                continue
            if check.get("status") != "pass":
                problems.append(f"checks.{check_name}.status")
            evidence_digest = check.get("evidence_digest")
            if not isinstance(evidence_digest, str) or _SHA256_DIGEST.fullmatch(evidence_digest) is None:
                problems.append(f"checks.{check_name}.evidence_digest")
    receipt_digest = receipt.get("receipt_digest")
    if not isinstance(receipt_digest, str) or receipt_digest != query_assurance_receipt_digest(receipt):
        problems.append("receipt_digest")
    return tuple(sorted(set(problems)))


@dataclass(frozen=True)
class GraphChangeSet:
    changeset_id: str
    graph_id: str
    base_revision: int
    new_revision: int
    add_evidence: tuple[Evidence, ...] = ()
    add_nodes: tuple[Node, ...] = ()
    update_nodes: tuple[Node, ...] = ()
    supersede_nodes: tuple[Mapping[str, str], ...] = ()
    remove_nodes: tuple[str, ...] = ()
    add_edges: tuple[Edge, ...] = ()
    update_edges: tuple[Edge, ...] = ()
    supersede_edges: tuple[Mapping[str, str], ...] = ()
    remove_edges: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    created_at: str = ""
    author: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "changeset_id": self.changeset_id, "graph_id": self.graph_id,
            "base_revision": self.base_revision, "new_revision": self.new_revision,
            "add_evidence": [x.to_dict() for x in self.add_evidence],
            "add_nodes": [x.to_dict() for x in self.add_nodes],
            "update_nodes": [x.to_dict() for x in self.update_nodes],
            "supersede_nodes": [dict(x) for x in self.supersede_nodes],
            "remove_nodes": list(self.remove_nodes),
            "add_edges": [x.to_dict() for x in self.add_edges],
            "update_edges": [x.to_dict() for x in self.update_edges],
            "supersede_edges": [dict(x) for x in self.supersede_edges],
            "remove_edges": list(self.remove_edges), "evidence_refs": list(self.evidence_refs),
            "created_at": self.created_at, "author": self.author,
        }
    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "GraphChangeSet":
        return cls(
            changeset_id=str(value.get("changeset_id", "")), graph_id=str(value.get("graph_id", "")),
            base_revision=int(value.get("base_revision", 0)), new_revision=int(value.get("new_revision", 0)),
            add_evidence=tuple(Evidence.from_dict(x) for x in value.get("add_evidence", ())),
            add_nodes=tuple(Node.from_dict(x) for x in value.get("add_nodes", ())),
            update_nodes=tuple(Node.from_dict(x) for x in value.get("update_nodes", ())),
            supersede_nodes=tuple(_mapping(x) for x in value.get("supersede_nodes", ())),
            remove_nodes=_strings(value.get("remove_nodes")),
            add_edges=tuple(Edge.from_dict(x) for x in value.get("add_edges", ())),
            update_edges=tuple(Edge.from_dict(x) for x in value.get("update_edges", ())),
            supersede_edges=tuple(_mapping(x) for x in value.get("supersede_edges", ())),
            remove_edges=_strings(value.get("remove_edges")), evidence_refs=_strings(value.get("evidence_refs")),
            created_at=str(value.get("created_at", "")), author=str(value.get("author", "")),
        )
    @property
    def digest(self) -> str: return "sha256:" + hashlib.sha256(_canonical_json(self.to_dict()).encode()).hexdigest()


@dataclass(frozen=True)
class ChangeSetResult:
    graph: GraphDocument
    applied: bool
    idempotent_replay: bool
    previous_revision: int
    revision: int


def validate_changeset(changeset: GraphChangeSet | Mapping[str, Any], graph: GraphDocument | Mapping[str, Any] | None = None, *, strict: bool = True) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    if isinstance(changeset, Mapping):
        required=set(GraphChangeSet.__dataclass_fields__); actual=set(changeset)
        if required-actual: issues.append(ValidationIssue("missing_fields","$",",".join(sorted(required-actual))))
        if actual-required: issues.append(ValidationIssue("unknown_fields","$",",".join(sorted(actual-required))))
    change = changeset if isinstance(changeset, GraphChangeSet) else GraphChangeSet.from_dict(changeset)
    if not change.changeset_id or not change.graph_id: issues.append(ValidationIssue("required", "$", "changeset_id and graph_id are required"))
    if change.new_revision != change.base_revision + 1: issues.append(ValidationIssue("revision", "new_revision", "must equal base_revision + 1"))
    added_evidence_ids: set[str] = set()
    for i, item in enumerate(change.add_evidence):
        path = f"add_evidence[{i}]"
        if not item.id or not item.kind or not item.source_uri or not item.source_identity:
            issues.append(ValidationIssue("required", path, "id, kind, source_uri and source_identity are required"))
        if item.id in added_evidence_ids:
            issues.append(ValidationIssue("duplicate_change_target", f"{path}.id", item.id))
        added_evidence_ids.add(item.id)
        _parse_time(item.captured_at, f"{path}.captured_at", issues)
    buckets = (("add_nodes",change.add_nodes),("update_nodes",change.update_nodes),("add_edges",change.add_edges),("update_edges",change.update_edges))
    changed_evidence: set[str] = set()
    seen: set[str] = set()
    for name, values in buckets:
        for i,item in enumerate(values):
            if item.id in seen: issues.append(ValidationIssue("duplicate_change_target",f"{name}[{i}].id",item.id))
            seen.add(item.id)
            changed_evidence.update(item.evidence_refs)
            if item.revision != change.new_revision: issues.append(ValidationIssue("fact_revision",f"{name}[{i}].revision","must equal new_revision"))
    undeclared = (changed_evidence | added_evidence_ids) - set(change.evidence_refs)
    if undeclared: issues.append(ValidationIssue("undeclared_evidence","evidence_refs",",".join(sorted(undeclared))))
    for name, values in (("remove_nodes",change.remove_nodes),("remove_edges",change.remove_edges)):
        for i,item in enumerate(values):
            if item in seen: issues.append(ValidationIssue("duplicate_change_target",f"{name}[{i}]",item))
            seen.add(item)
    if graph is not None:
        document = graph if isinstance(graph,GraphDocument) else GraphDocument.from_dict(graph)
        if change.graph_id != document.graph_id: issues.append(ValidationIssue("graph_id","graph_id","does not match graph"))
        if change.base_revision != document.revision: issues.append(ValidationIssue("stale_revision","base_revision","does not match graph"))
        existing_evidence = {x.id for x in document.evidence}
        existing_evidence_by_id = {x.id: x for x in document.evidence}
        for item in change.add_evidence:
            prior_evidence = existing_evidence_by_id.get(item.id)
            if prior_evidence is not None and prior_evidence.to_dict() != item.to_dict():
                issues.append(ValidationIssue("evidence_conflict", "add_evidence", item.id))
        missing = set(change.evidence_refs) - (existing_evidence | added_evidence_ids)
        if missing: issues.append(ValidationIssue("missing_evidence","evidence_refs",",".join(sorted(missing))))
        explicit_edge_removals = set(change.remove_edges)
        for node_id in change.remove_nodes:
            incident = {edge.id for edge in document.edges if node_id in {edge.source_id, edge.target_id}}
            implicit = incident - explicit_edge_removals
            if implicit:
                issues.append(ValidationIssue("incident_edges_not_removed", "remove_nodes", f"{node_id}: {','.join(sorted(implicit))}"))
    result=tuple(issues)
    if strict and result: raise GraphValidationError(result)
    return result


def apply_changeset(graph: GraphDocument | Mapping[str, Any], changeset: GraphChangeSet | Mapping[str, Any]) -> ChangeSetResult:
    validate_graph(graph)
    document = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph)
    if isinstance(changeset, Mapping):
        try: validate_changeset(changeset)
        except GraphValidationError as error: raise ChangeSetConflictError(str(error)) from error
    change = changeset if isinstance(changeset, GraphChangeSet) else GraphChangeSet.from_dict(changeset)
    if not change.changeset_id or change.graph_id != document.graph_id: raise ChangeSetConflictError("invalid changeset identity")
    prior = document.applied_changesets.get(change.changeset_id)
    if prior:
        if prior != change.digest: raise ChangeSetConflictError("changeset id reused with different content")
        return ChangeSetResult(document, False, True, document.revision, document.revision)
    if change.base_revision != document.revision: raise StaleRevisionError(f"base revision {change.base_revision} != {document.revision}")
    try: validate_changeset(change,document)
    except GraphValidationError as error: raise ChangeSetConflictError(str(error)) from error
    evidence = {x.id: x for x in document.evidence}; nodes = {x.id: x for x in document.nodes}; edges = {x.id: x for x in document.edges}
    missing_evidence = set(change.evidence_refs) - set(evidence)
    missing_evidence -= {x.id for x in change.add_evidence}
    if missing_evidence: raise ChangeSetConflictError("changeset references unknown evidence")
    for item in change.add_evidence:
        if item.id in evidence:
            if evidence[item.id].to_dict() != item.to_dict():
                raise ChangeSetConflictError(f"add_evidence conflicts: {item.id}")
            continue
        evidence[item.id] = item
    for item in change.add_nodes:
        if item.id in nodes: raise ChangeSetConflictError(f"add_nodes already exists: {item.id}")
        nodes[item.id] = item
    for item in change.update_nodes:
        if item.id not in nodes: raise ChangeSetConflictError(f"update_nodes missing: {item.id}")
        nodes[item.id] = item
    for item in change.supersede_nodes:
        target_id = str(item.get("id", "")); successor = str(item.get("superseded_by", ""))
        if target_id not in nodes: raise ChangeSetConflictError(f"supersede_nodes missing: {target_id}")
        if successor and (successor not in nodes or successor == target_id): raise ChangeSetConflictError(f"invalid node supersession: {target_id}")
        nodes[target_id] = replace(nodes[target_id], verification_status="superseded", freshness="stale", superseded_by=successor, revision=change.new_revision)
    for target_id in change.remove_nodes:
        if target_id not in nodes: raise ChangeSetConflictError(f"remove_nodes missing: {target_id}")
        nodes.pop(target_id)
    for item in change.add_edges:
        if item.id in edges: raise ChangeSetConflictError(f"add_edges already exists: {item.id}")
        edges[item.id] = item
    for item in change.update_edges:
        if item.id not in edges: raise ChangeSetConflictError(f"update_edges missing: {item.id}")
        edges[item.id] = item
    for item in change.supersede_edges:
        target_id = str(item.get("id", "")); successor = str(item.get("superseded_by", ""))
        if target_id not in edges: raise ChangeSetConflictError(f"supersede_edges missing: {target_id}")
        if successor and (successor not in edges or successor == target_id): raise ChangeSetConflictError(f"invalid edge supersession: {target_id}")
        edges[target_id] = replace(edges[target_id], verification_status="superseded", freshness="stale", superseded_by=successor, revision=change.new_revision)
    for target_id in change.remove_edges:
        if target_id not in edges: raise ChangeSetConflictError(f"remove_edges missing: {target_id}")
        edges.pop(target_id)
    applied = dict(document.applied_changesets); applied[change.changeset_id] = change.digest
    updated = GraphDocument(document.graph_id, document.namespace, document.graph_kind, change.new_revision,
        document.revision, document.created_at, change.created_at or document.updated_at, tuple(evidence.values()),
        tuple(nodes.values()), tuple(edges.values()), applied)
    validate_graph(updated)
    return ChangeSetResult(updated, True, False, document.revision, updated.revision)


def _active(item: Node | Edge, as_of: str) -> bool:
    if not as_of: return item.freshness != "stale" and item.verification_status != "superseded"
    issues: list[ValidationIssue] = []; point = _parse_time(as_of, "as_of", issues)
    start = _parse_time(item.valid_from, "valid_from", issues); end = _parse_time(item.valid_to, "valid_to", issues)
    return bool(not issues and point and (not start or start <= point) and (not end or point < end))


@dataclass(frozen=True)
class QuerySpec:
    text: str = ""
    types: tuple[str, ...] = ()
    start_ids: tuple[str, ...] = ()
    direction: str = "both"
    edge_types: tuple[str, ...] = ()
    max_depth: int = 0
    limit: int = 100
    as_of: str = ""
    include_inactive: bool = False
    edge_limit: int = 0
    evidence_limit: int = 0
    token_budget: int = 0
    coverage_status: str = "unknown"
    graph_freshness: str = "unknown"
    blind_spots: tuple[str, ...] = ()
    assurance_receipt: Mapping[str, Any] = field(default_factory=dict)
    # Deprecated compatibility input.  A bare boolean never authorizes
    # confirmed_absence; diagnostics expose whether a validated receipt did.
    assurance_verified: bool = False


@dataclass(frozen=True)
class QueryResult:
    node_ids: tuple[str, ...]
    edge_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    truncated: bool = False
    shown: Mapping[str, int] = field(default_factory=dict)
    total: Mapping[str, int] = field(default_factory=dict)
    budget: Mapping[str, int] = field(default_factory=dict)
    truncation_reasons: tuple[str, ...] = ()
    result_status: str = ""
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        counts = {"nodes": len(self.node_ids), "edges": len(self.edge_ids), "evidence": len(self.evidence_ids)}
        if not self.shown: object.__setattr__(self, "shown", counts)
        if not self.total: object.__setattr__(self, "total", counts)
        if not self.result_status:
            object.__setattr__(self, "result_status", "complete" if self.node_ids or self.edge_ids or self.evidence_ids else "not_indexed")

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_ids": list(self.node_ids), "edge_ids": list(self.edge_ids), "evidence_ids": list(self.evidence_ids),
            "shown": dict(self.shown), "total": dict(self.total), "budget": dict(self.budget),
            "truncated": self.truncated, "truncation_reasons": list(self.truncation_reasons),
            "result_status": self.result_status, "diagnostics": dict(self.diagnostics),
        }


class Retriever(Protocol):
    def retrieve(self, spec: QuerySpec) -> QueryResult: ...


GraphRetriever = Retriever


class GraphIndex:
    def __init__(self, graph: GraphDocument | Mapping[str, Any]):
        self.graph = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph); validate_graph(self.graph)
        self.nodes = {x.id: x for x in self.graph.nodes}; self.edges = {x.id: x for x in self.graph.edges}
        self.outgoing: dict[str, list[Edge]] = {}; self.incoming: dict[str, list[Edge]] = {}
        for edge in sorted(self.graph.edges, key=lambda x: x.id):
            self.outgoing.setdefault(edge.source_id, []).append(edge); self.incoming.setdefault(edge.target_id, []).append(edge)

    def get_node(self, node_id: str) -> Node | None: return self.nodes.get(node_id)

    @staticmethod
    def _estimated_tokens(value: Mapping[str, Any]) -> int:
        # Deterministic comparison estimate, not a tokenizer oracle.  The
        # surrounding projection envelope is intentionally excluded.
        return max(1, (len(_canonical_json(value)) + 3) // 4)

    def _bounded_result(
        self,
        node_ids: Iterable[str],
        edge_ids: Iterable[str],
        spec: QuerySpec,
        *,
        missing_start_ids: Iterable[str] = (),
        stale_start_ids: Iterable[str] = (),
        inactive_match_count: int = 0,
    ) -> QueryResult:
        requested = tuple(dict.fromkeys(str(item) for item in spec.start_ids))
        requested_rank = {item: index for index, item in enumerate(requested)}
        all_nodes = sorted(
            set(node_ids) & set(self.nodes),
            key=lambda item: (0, requested_rank[item]) if item in requested_rank else (1, item),
        )
        all_node_set = set(all_nodes)
        all_edges = sorted(
            edge_id for edge_id in set(edge_ids) & set(self.edges)
            if self.edges[edge_id].source_id in all_node_set and self.edges[edge_id].target_id in all_node_set
        )
        all_evidence = sorted(
            {ref for node_id in all_nodes for ref in self.nodes[node_id].evidence_refs}
            | {ref for edge_id in all_edges for ref in self.edges[edge_id].evidence_refs}
        )
        evidence_by_id = {item.id: item for item in self.graph.evidence}
        shown_nodes: list[str] = []
        shown_edges: list[str] = []
        shown_evidence: set[str] = set()
        estimated_tokens = 0
        reasons: set[str] = set()

        def fits(item: Node | Edge) -> bool:
            nonlocal estimated_tokens
            new_refs = sorted(set(item.evidence_refs) - shown_evidence)
            if spec.evidence_limit and len(shown_evidence) + len(new_refs) > spec.evidence_limit:
                reasons.add("evidence_limit")
                return False
            added_tokens = self._estimated_tokens(item.to_dict())
            added_tokens += sum(self._estimated_tokens(evidence_by_id[ref].to_dict()) for ref in new_refs if ref in evidence_by_id)
            if spec.token_budget and estimated_tokens + added_tokens > spec.token_budget:
                reasons.add("token_budget")
                return False
            shown_evidence.update(new_refs)
            estimated_tokens += added_tokens
            return True

        for node_id in all_nodes:
            if len(shown_nodes) >= spec.limit:
                reasons.add("node_limit")
                continue
            if fits(self.nodes[node_id]): shown_nodes.append(node_id)
        allowed = set(shown_nodes)
        eligible_edges = [edge_id for edge_id in all_edges if self.edges[edge_id].source_id in allowed and self.edges[edge_id].target_id in allowed]
        for edge_id in eligible_edges:
            if spec.edge_limit and len(shown_edges) >= spec.edge_limit:
                reasons.add("edge_limit")
                continue
            if fits(self.edges[edge_id]): shown_edges.append(edge_id)

        missing = tuple(sorted(set(str(item) for item in missing_start_ids)))
        stale = tuple(sorted(set(str(item) for item in stale_start_ids)))
        truncated = bool(reasons)
        assurance_problems = validate_query_assurance_receipt(
            self.graph,
            spec.assurance_receipt,
            coverage_status=spec.coverage_status,
            graph_freshness=spec.graph_freshness,
            blind_spots=spec.blind_spots,
        )
        assurance_valid = not assurance_problems
        if truncated:
            status = "truncated"
        elif missing:
            status = "not_indexed"
        elif stale or spec.graph_freshness == "stale":
            status = "stale"
        elif shown_nodes or shown_edges:
            status = "complete"
        elif inactive_match_count:
            status = "stale"
        elif spec.blind_spots:
            status = "blind_spot"
        elif not assurance_valid:
            status = "not_indexed"
        elif spec.coverage_status != "full" or spec.graph_freshness != "current":
            status = "not_indexed"
        elif not shown_nodes and not shown_edges:
            status = "confirmed_absence"
        else: status = "complete"
        shown = {"nodes": len(shown_nodes), "edges": len(shown_edges), "evidence": len(shown_evidence), "estimated_tokens": estimated_tokens}
        total = {"nodes": len(all_nodes), "edges": len(all_edges), "evidence": len(all_evidence)}
        budget = {
            "nodes": spec.limit, "edges": spec.edge_limit, "evidence": spec.evidence_limit,
            "estimated_tokens": spec.token_budget, "token_estimate_divisor": 4,
        }
        diagnostics = {
            "missing_start_ids": list(missing), "stale_start_ids": list(stale),
            "inactive_match_count": inactive_match_count, "coverage_status": spec.coverage_status,
            "graph_freshness": spec.graph_freshness, "blind_spots": list(spec.blind_spots),
            "assurance_verified": assurance_valid,
            "assurance_status": "pass" if assurance_valid else ("missing" if assurance_problems == ("receipt_missing",) else "invalid"),
            "assurance_problems": list(assurance_problems),
            "legacy_assurance_claim_ignored": bool(spec.assurance_verified and not assurance_valid),
        }
        return QueryResult(
            tuple(shown_nodes), tuple(shown_edges), tuple(sorted(shown_evidence)), truncated,
            shown, total, budget, tuple(sorted(reasons)), status, diagnostics,
        )

    def retrieve(self, spec: QuerySpec) -> QueryResult:
        if spec.direction not in {"upstream", "downstream", "both"}: raise ValueError("invalid direction")
        if spec.max_depth < 0 or spec.limit < 1 or spec.edge_limit < 0 or spec.evidence_limit < 0 or spec.token_budget < 0: raise ValueError("invalid bounds")
        if spec.coverage_status not in {"full", "partial", "unknown"}: raise ValueError("invalid coverage_status")
        if spec.graph_freshness not in FRESHNESS_LEVELS: raise ValueError("invalid graph_freshness")
        needle = unicodedata.normalize("NFC", spec.text).casefold().strip(); types = set(spec.types); edge_types = set(spec.edge_types)
        def matches(node: Node, *, active_only: bool = True) -> bool:
            if types and node.type not in types: return False
            if active_only and not spec.include_inactive and not _active(node, spec.as_of): return False
            return not needle or needle in _canonical_json({"label": node.label, "aliases": node.aliases, "locator": node.locator, "properties": node.properties}).casefold()
        missing_start_ids = {x for x in spec.start_ids if x not in self.nodes}
        stale_start_ids = {x for x in spec.start_ids if x in self.nodes and not spec.include_inactive and not _active(self.nodes[x], spec.as_of)}
        selected = {x for x in spec.start_ids if x in self.nodes and x not in stale_start_ids}
        inactive_match_count = 0
        if not spec.start_ids:
            selected.update(x.id for x in self.graph.nodes if matches(x))
            inactive_match_count = sum(matches(x, active_only=False) and not matches(x) for x in self.graph.nodes)
        frontier = sorted(selected); selected_edges: set[str] = set()
        for _ in range(spec.max_depth):
            following: set[str] = set()
            for node_id in frontier:
                pairs: list[tuple[Edge, str]] = []
                if spec.direction in {"downstream", "both"}: pairs.extend((e, e.target_id) for e in self.outgoing.get(node_id, ()))
                if spec.direction in {"upstream", "both"}: pairs.extend((e, e.source_id) for e in self.incoming.get(node_id, ()))
                for edge, target in sorted(pairs, key=lambda x: (x[0].id, x[1])):
                    if edge_types and edge.type not in edge_types: continue
                    if not spec.include_inactive and not _active(edge, spec.as_of): continue
                    if not spec.include_inactive and target in self.nodes and not _active(self.nodes[target], spec.as_of): continue
                    selected_edges.add(edge.id)
                    if target not in selected: following.add(target)
            selected.update(following); frontier = sorted(following)
            if not frontier: break
        return self._bounded_result(
            selected, selected_edges, spec, missing_start_ids=missing_start_ids,
            stale_start_ids=stale_start_ids, inactive_match_count=inactive_match_count,
        )

    def neighbors(self, node_id: str, *, direction: str = "both", edge_types: Iterable[str] = (), as_of: str = "") -> QueryResult:
        return self.retrieve(QuerySpec(start_ids=(node_id,), direction=direction, edge_types=tuple(edge_types), max_depth=1, as_of=as_of))
    def impact(self, node_ids: Iterable[str], *, direction: str = "downstream", max_depth: int = 3) -> QueryResult:
        return self.retrieve(QuerySpec(start_ids=tuple(node_ids), direction=direction, max_depth=max_depth))
    def shortest_path(self, source_id: str, target_id: str, *, direction: str = "both", max_depth: int = 8) -> tuple[str, ...]:
        if source_id not in self.nodes or target_id not in self.nodes: return ()
        queue = [(source_id, (source_id,))]; seen = {source_id}
        for _ in range(max_depth + 1):
            following = []
            for current, path in queue:
                if current == target_id: return path
                for candidate in sorted(set(self.neighbors(current, direction=direction).node_ids) - {current}):
                    if candidate not in seen: seen.add(candidate); following.append((candidate, (*path, candidate)))
            queue = following
        return ()
    def paths(self, source_id: str, target_id: str, *, direction: str = "both", max_depth: int = 5, limit: int = 20) -> tuple[tuple[str, ...], ...]:
        results = []; stack = [(source_id, (source_id,))]
        while stack and len(results) < limit:
            current, path = stack.pop()
            if len(path) - 1 >= max_depth: continue
            for candidate in sorted(set(self.neighbors(current, direction=direction).node_ids) - {current}, reverse=True):
                if candidate in path: continue
                new_path = (*path, candidate)
                if candidate == target_id: results.append(new_path)
                else: stack.append((candidate, new_path))
        return tuple(sorted(results, key=lambda x: (len(x), x)))
    def subgraph(
        self,
        node_ids: Iterable[str],
        *,
        edge_ids: Iterable[str] | None = None,
        evidence_ids: Iterable[str] | None = None,
        include_applied_changesets: bool = True,
    ) -> GraphDocument:
        selected = set(node_ids) & set(self.nodes)
        if edge_ids is None:
            edges = tuple(x for x in self.graph.edges if x.source_id in selected and x.target_id in selected)
        else:
            requested_edges = set(edge_ids)
            edges = tuple(x for x in self.graph.edges if x.id in requested_edges and x.source_id in selected and x.target_id in selected)
        required_refs = {r for i in selected for r in self.nodes[i].evidence_refs} | {r for x in edges for r in x.evidence_refs}
        refs = required_refs if evidence_ids is None else set(evidence_ids)
        if required_refs - refs: raise ValueError("subgraph evidence_ids omit required fact evidence")
        return GraphDocument(self.graph.graph_id, self.graph.namespace, self.graph.graph_kind, self.graph.revision,
            self.graph.parent_revision, self.graph.created_at, self.graph.updated_at,
            tuple(x for x in self.graph.evidence if x.id in refs), tuple(self.nodes[x] for x in sorted(selected)), tuple(sorted(edges,key=lambda x:x.id)),
            self.graph.applied_changesets if include_applied_changesets else {})
    def provenance(self, *, node_ids: Iterable[str] = (), edge_ids: Iterable[str] = ()) -> tuple[Evidence, ...]:
        refs = {r for i in node_ids if i in self.nodes for r in self.nodes[i].evidence_refs} | {r for i in edge_ids if i in self.edges for r in self.edges[i].evidence_refs}
        index = {x.id: x for x in self.graph.evidence}; return tuple(index[x] for x in sorted(refs) if x in index)
    def temporal(self, as_of: str, *, types: Iterable[str] = ()) -> QueryResult:
        return self.retrieve(QuerySpec(types=tuple(types), as_of=as_of))
    def cross_domain(
        self, node_ids: Iterable[str], *, max_depth: int = 2, limit: int = 100,
        edge_limit: int = 0, evidence_limit: int = 0, token_budget: int = 0,
        coverage_status: str = "unknown", graph_freshness: str = "unknown",
        blind_spots: Iterable[str] = (), assurance_receipt: Mapping[str, Any] | None = None,
        assurance_verified: bool = False,
    ) -> QueryResult:
        starts = tuple(node_ids)
        raw_spec = QuerySpec(
            start_ids=starts, direction="both", max_depth=max_depth,
            limit=max(1, len(self.nodes)), coverage_status=coverage_status,
            graph_freshness=graph_freshness, blind_spots=tuple(blind_spots),
            assurance_receipt=dict(assurance_receipt or {}),
            assurance_verified=assurance_verified,
        )
        result = self.retrieve(raw_spec)
        edges = tuple(x for x in result.edge_ids if self.edges[x].graph_kind == "cross_domain"
                      or self.edges[x].properties.get("domain") == "cross-domain"
                      or self.edges[x].properties.get("cross_map_bridge") is True)
        nodes = sorted({i for e in edges for i in (self.edges[e].source_id, self.edges[e].target_id)} | {i for i in starts if i in result.node_ids})
        spec = QuerySpec(
            start_ids=starts, direction="both", max_depth=max_depth, limit=limit,
            edge_limit=edge_limit, evidence_limit=evidence_limit, token_budget=token_budget,
            coverage_status=coverage_status, graph_freshness=graph_freshness,
            blind_spots=tuple(blind_spots), assurance_receipt=dict(assurance_receipt or {}),
            assurance_verified=assurance_verified,
        )
        return self._bounded_result(
            nodes, edges, spec,
            missing_start_ids=result.diagnostics.get("missing_start_ids", ()),
            stale_start_ids=result.diagnostics.get("stale_start_ids", ()),
            inactive_match_count=int(result.diagnostics.get("inactive_match_count", 0)),
        )


@dataclass(frozen=True)
class ProjectionContract:
    projection_kind: str
    source_graph_id: str
    source_revision: int
    source_digest: str
    generated_at: str = ""
    non_authoritative: bool = True
    def to_dict(self) -> dict[str, Any]: return {"projection_kind": self.projection_kind, "source_graph_id": self.source_graph_id, "source_revision": self.source_revision, "source_digest": self.source_digest, "generated_at": self.generated_at, "non_authoritative": self.non_authoritative}


def validate_projection(contract: ProjectionContract | Mapping[str, Any], graph: GraphDocument | Mapping[str, Any]) -> bool:
    value = contract if isinstance(contract, ProjectionContract) else ProjectionContract(**dict(contract)); document = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph)
    if not value.non_authoritative: raise ValueError("projection must be non_authoritative")
    if value.source_graph_id != document.graph_id or value.source_revision != document.revision or value.source_digest != graph_digest(document): raise StaleRevisionError("stale projection")
    return True


def graph_to_json(graph: GraphDocument | Mapping[str, Any]) -> str:
    document = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph); validate_graph(document); return _canonical_json(document.to_dict())


def graph_from_json(payload: str) -> GraphDocument:
    document = GraphDocument.from_dict(json.loads(payload)); validate_graph(document); return document


def graph_to_jsonl(graph: GraphDocument | Mapping[str, Any]) -> str:
    document = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph); validate_graph(document)
    header = document.to_dict(); evidence, nodes, edges = header.pop("evidence"), header.pop("nodes"), header.pop("edges")
    records = [{"record_type": "graph", "value": header}]
    records += [{"record_type": "evidence", "value": x} for x in evidence]
    records += [{"record_type": "node", "value": x} for x in nodes]
    records += [{"record_type": "edge", "value": x} for x in edges]
    return "\n".join(_canonical_json(x) for x in records) + "\n"


def graph_from_jsonl(payload: str) -> GraphDocument:
    header = None; evidence = []; nodes = []; edges = []
    for number, line in enumerate(payload.splitlines(), 1):
        if not line.strip(): continue
        record = json.loads(line); kind = record.get("record_type"); value = record.get("value")
        if not isinstance(value, Mapping): raise ValueError(f"line {number}: value must be object")
        if kind == "graph":
            if header is not None: raise ValueError("multiple graph headers")
            header = dict(value)
        elif kind == "evidence": evidence.append(value)
        elif kind == "node": nodes.append(value)
        elif kind == "edge": edges.append(value)
        else: raise ValueError(f"line {number}: unknown record type")
    if header is None: raise ValueError("graph header required")
    header.update(evidence=evidence, nodes=nodes, edges=edges); result = GraphDocument.from_dict(header); validate_graph(result); return result


def build_sqlite_index(graph: GraphDocument | Mapping[str, Any], path: str | Path, *, replace: bool = False) -> None:
    document = graph if isinstance(graph, GraphDocument) else GraphDocument.from_dict(graph); validate_graph(document)
    target = Path(path)
    if target.exists() and not replace: raise FileExistsError(f"SQLite index already exists: {target}")
    if not target.parent.is_dir(): raise FileNotFoundError(f"SQLite index parent does not exist: {target.parent}")
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(descriptor); temporary = Path(temporary_name)
    connection = sqlite3.connect(temporary)
    try:
        connection.executescript("PRAGMA journal_mode=DELETE; DROP TABLE IF EXISTS graph_meta; DROP TABLE IF EXISTS evidence; DROP TABLE IF EXISTS nodes; DROP TABLE IF EXISTS edges; CREATE TABLE graph_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL); CREATE TABLE evidence(id TEXT PRIMARY KEY,kind TEXT,source_uri TEXT,payload TEXT); CREATE TABLE nodes(id TEXT PRIMARY KEY,type TEXT,label TEXT,locator TEXT,payload TEXT); CREATE TABLE edges(id TEXT PRIMARY KEY,type TEXT,source_id TEXT,target_id TEXT,payload TEXT); CREATE INDEX edges_source ON edges(source_id,type,target_id); CREATE INDEX edges_target ON edges(target_id,type,source_id); CREATE INDEX nodes_type_label ON nodes(type,label,id);")
        connection.executemany("INSERT INTO graph_meta VALUES (?,?)", (("graph_id", document.graph_id), ("revision", str(document.revision)), ("digest", graph_digest(document))))
        connection.executemany("INSERT INTO evidence VALUES (?,?,?,?)", ((x.id,x.kind,x.source_uri,_canonical_json(x.to_dict())) for x in sorted(document.evidence,key=lambda x:x.id)))
        connection.executemany("INSERT INTO nodes VALUES (?,?,?,?,?)", ((x.id,x.type,x.label,x.locator,_canonical_json(x.to_dict())) for x in sorted(document.nodes,key=lambda x:x.id)))
        connection.executemany("INSERT INTO edges VALUES (?,?,?,?,?)", ((x.id,x.type,x.source_id,x.target_id,_canonical_json(x.to_dict())) for x in sorted(document.edges,key=lambda x:x.id)))
        connection.commit()
    finally: connection.close()
    try:
        if replace:
            os.replace(temporary, target)
        else:
            reservation = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(reservation)
            try: os.replace(temporary, target)
            except BaseException:
                try: target.unlink()
                finally: raise
    finally:
        if temporary.exists(): temporary.unlink()


def _communities(document: GraphDocument) -> list[dict[str, Any]]:
    index = GraphIndex(document); remaining = set(index.nodes); result = []
    while remaining:
        seed = min(remaining); nodes = set(index.impact((seed,), direction="both", max_depth=max(1,len(index.nodes))).node_ids) & remaining; remaining -= nodes
        edges = sorted(x.id for x in document.edges if x.source_id in nodes and x.target_id in nodes)
        refs = sorted({r for n in nodes for r in index.nodes[n].evidence_refs} | {r for e in edges for r in index.edges[e].evidence_refs})
        counts: dict[str,int] = {}
        for n in nodes: counts[index.nodes[n].type] = counts.get(index.nodes[n].type,0)+1
        result.append({"community_id": _stable_id("community",document.namespace,"component",tuple(sorted(nodes))), "node_ids":sorted(nodes), "edge_ids":edges, "evidence_ids":refs, "summary":{"node_types":dict(sorted(counts.items()))}})
    return sorted(result,key=lambda x:x["community_id"])


def build_community_projection(graph: GraphDocument | Mapping[str, Any], *, generated_at: str = "") -> dict[str, Any]:
    document = graph if isinstance(graph,GraphDocument) else GraphDocument.from_dict(graph); validate_graph(document)
    contract = ProjectionContract("community",document.graph_id,document.revision,graph_digest(document),generated_at)
    return {"contract":contract.to_dict(),"communities":_communities(document)}


def build_community_summary_projection(graph: GraphDocument | Mapping[str, Any], *, generated_at: str = "") -> dict[str, Any]:
    document = graph if isinstance(graph,GraphDocument) else GraphDocument.from_dict(graph); validate_graph(document)
    contract = ProjectionContract("community-summary",document.graph_id,document.revision,graph_digest(document),generated_at)
    summaries = [{"community_id": item["community_id"], "node_ids": item["node_ids"], "edge_ids": item["edge_ids"],
                  "evidence_ids": item["evidence_ids"], "summary": item["summary"]} for item in _communities(document)]
    return {"contract":contract.to_dict(),"community_summaries":summaries}


def build_context_bundle(graph: GraphDocument | Mapping[str, Any], result: QueryResult, *, generated_at: str = "") -> dict[str, Any]:
    document = graph if isinstance(graph,GraphDocument) else GraphDocument.from_dict(graph)
    subgraph = GraphIndex(document).subgraph(
        result.node_ids,
        edge_ids=result.edge_ids,
        evidence_ids=result.evidence_ids,
        include_applied_changesets=False,
    )
    contract = ProjectionContract("context-bundle",document.graph_id,document.revision,graph_digest(document),generated_at)
    item_estimated_tokens = int(result.shown.get("estimated_tokens", 0))
    declared_item_budget = int(result.budget.get("estimated_tokens", 0))
    receipt: dict[str, Any] = {
        "schema_version": "wuyong-graph-ir.context-bundle-budget/v1",
        "token_budget_scope": "node_edge_evidence_items",
        "declared_item_token_budget": declared_item_budget,
        "item_estimated_tokens": item_estimated_tokens,
        "envelope_estimated_tokens": 0,
        "bundle_estimated_tokens": 0,
        "bundle_within_declared_item_token_budget": None,
        "source_applied_changesets_total": len(document.applied_changesets),
        "source_applied_changesets_shown": 0,
        "source_applied_changesets_omitted": len(document.applied_changesets),
    }
    bundle = {
        "contract":contract.to_dict(),
        **result.to_dict(),
        "graph":subgraph.to_dict(),
        "bundle_budget_receipt": receipt,
    }
    # The item budget deliberately excludes the mandatory projection envelope.
    # Report the complete deterministic size, while keeping that envelope
    # independent of unbounded source revision history.
    for _ in range(8):
        bundle_estimated_tokens = max(1, (len(_canonical_json(bundle)) + 3) // 4)
        next_values = {
            "envelope_estimated_tokens": max(0, bundle_estimated_tokens - item_estimated_tokens),
            "bundle_estimated_tokens": bundle_estimated_tokens,
            "bundle_within_declared_item_token_budget": (
                bundle_estimated_tokens <= declared_item_budget
                if declared_item_budget
                else None
            ),
        }
        if all(receipt[key] == value for key, value in next_values.items()):
            break
        receipt.update(next_values)
    return bundle


def quality_metrics(graph: GraphDocument | Mapping[str, Any], *, known_types: Iterable[str] = ()) -> dict[str, Any]:
    document = graph if isinstance(graph,GraphDocument) else GraphDocument.from_dict(graph); issues = validate_graph(document,strict=False)
    facts = [*document.nodes,*document.edges]; known = set(known_types); endpoints = {x.source_id for x in document.edges}|{x.target_id for x in document.edges}
    duplicates: dict[tuple[str,str],int] = {}
    for node in document.nodes:
        key=(node.type,_canonical_part(str(node.properties.get("canonical_key",node.label))).casefold()); duplicates[key]=duplicates.get(key,0)+1
    bridges=[x for x in document.edges if x.graph_kind=="cross_domain" or x.properties.get("domain")=="cross-domain" or x.properties.get("cross_map_bridge") is True]
    stale=[x for x in facts if x.freshness=="stale"]
    superseded=[x for x in facts if x.verification_status=="superseded" or bool(x.superseded_by)]
    return {
        "node_count":len(document.nodes),"edge_count":len(document.edges),"evidence_count":len(document.evidence),
        "orphan_rate":(sum(x.id not in endpoints for x in document.nodes)/len(document.nodes)) if document.nodes else 0.0,
        "dangling_edge_count":sum(x.code=="dangling_edge" for x in issues),
        "unknown_type_count":sum(bool(known) and x.type not in known or x.type in {"","unknown"} for x in facts),
        "evidence_coverage":(sum(bool(x.evidence_refs) for x in facts)/len(facts)) if facts else 1.0,
        "verified_ratio":(sum(x.verification_status=="verified" for x in facts)/len(facts)) if facts else 0.0,
        "candidate_ratio":(sum(x.verification_status=="candidate" for x in facts)/len(facts)) if facts else 0.0,
        "duplicate_entity_candidates":sum(count-1 for count in duplicates.values() if count>1),
        "unresolved_same_as":sum(x.type=="same_as" and x.verification_status!="verified" for x in document.edges),
        "stale_ratio":(len(stale)/len(facts)) if facts else 0.0,
        "superseded_fact_count":len(superseded),
        "temporal_conflict_count":sum(x.code=="temporal_conflict" for x in issues)+sum(x.properties.get("temporal_conflict") is True for x in facts),
        "cross_map_bridge_count":len(bridges),
        "bridge_evidence_coverage":(sum(bool(x.evidence_refs) for x in bridges)/len(bridges)) if bridges else 1.0,
        "validation_issue_count":len(issues),"issues":[x.to_dict() for x in issues],
    }


__all__ = ["SCHEMA_VERSION","QUERY_ASSURANCE_SCHEMA_VERSION","Evidence","Node","Edge","GraphDocument","ValidationIssue","GraphValidationError","StaleRevisionError","ChangeSetConflictError","GraphChangeSet","ChangeSetResult","QuerySpec","QueryResult","Retriever","GraphRetriever","GraphIndex","ProjectionContract","stable_evidence_id","stable_source_identity","stable_evidence_observation_id","stable_node_id","stable_edge_id","graph_digest","query_assurance_receipt_digest","validate_query_assurance_receipt","validate_graph","validate_changeset","apply_changeset","validate_projection","graph_to_json","graph_from_json","graph_to_jsonl","graph_from_jsonl","build_sqlite_index","build_community_projection","build_community_summary_projection","build_context_bundle","quality_metrics"]
