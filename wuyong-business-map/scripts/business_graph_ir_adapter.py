#!/usr/bin/env python3
"""Evidence-preserving Business Map adapter for the canonical Unified Graph IR."""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping, Sequence

from _business_kb_common import load_jsonl, sources_from_registry, stable_json


NAMESPACE = "business"
CORE_RELATIVE = Path(
    "wuyong-task-wizard/internal-runtime/graph-ir/unified_graph_ir.py"
)
EVIDENCE_REQUIRED_EDGE_KINDS = frozenset(
    {
        "same_as",
        "identity_conflict",
        "implements",
        "exposed_by",
        "persisted_in",
        "verified_by",
        "triggers",
        "implemented_by",
        "represented_by",
    }
)
CROSS_DOMAIN_EDGE_KINDS = frozenset(
    {
        "implements",
        "exposed_by",
        "persisted_in",
        "verified_by",
        "triggers",
        "implemented_by",
        "represented_by",
    }
)


class BusinessGraphAdapterError(ValueError):
    pass


def _load_graph_ir() -> Any:
    repository_root = Path(__file__).resolve().parents[2]
    owner_root = (repository_root / CORE_RELATIVE.parent).resolve(strict=True)
    candidate = repository_root / CORE_RELATIVE
    resolved = candidate.resolve(strict=True)
    if resolved.parent != owner_root or candidate.is_symlink() or not resolved.is_file():
        raise BusinessGraphAdapterError("canonical Unified Graph IR path is not anchored")
    module_name = "_wuyong_business_unified_graph_ir"
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, resolved)
    if spec is None or spec.loader is None:
        raise BusinessGraphAdapterError("canonical Unified Graph IR cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    if getattr(module, "SCHEMA_VERSION", "") != "wuyong-graph-ir/v1":
        raise BusinessGraphAdapterError("unsupported canonical Unified Graph IR version")
    return module


def _text(value: Any) -> str:
    return str(value or "").strip()


def _strings(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return sorted({_text(item) for item in value if _text(item)})


def _normalize_identity(value: Any) -> str:
    return " ".join(_text(value).casefold().split())


def _parse_time(value: str, field: str) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise BusinessGraphAdapterError(f"{field} must be an ISO-8601 datetime") from exc
    return result if result.tzinfo else result.replace(tzinfo=timezone.utc)


def _validate_interval(record: Mapping[str, Any], field: str) -> None:
    start = _parse_time(_text(record.get("valid_from")), f"{field}.valid_from")
    end = _parse_time(_text(record.get("valid_to")), f"{field}.valid_to")
    if start and end and start > end:
        raise BusinessGraphAdapterError(f"{field}: valid_from must not follow valid_to")


def _active(record: Any, as_of: str) -> bool:
    point = _parse_time(as_of, "as_of") if as_of else datetime.now(timezone.utc)
    start = _parse_time(_text(getattr(record, "valid_from", "")), "valid_from")
    end = _parse_time(_text(getattr(record, "valid_to", "")), "valid_to")
    return (start is None or start <= point) and (end is None or point < end)


def _fact_state(record: Mapping[str, Any]) -> tuple[str, str, str]:
    review = _text(record.get("review_status"))
    evidence = _text(record.get("evidence_status") or record.get("evidence_level"))
    if review == "conflict":
        return "contradicted", "high", "current"
    if review == "deprecated":
        return "superseded", "high", "stale"
    if review == "reviewed" and evidence in {
        "sourced",
        "official",
        "primary",
        "runtime_verified",
        "business_verified",
        "hardware_verified",
    }:
        return "verified", "high", "current"
    if review in {"reviewed", "review_required", "draft"}:
        return "candidate", "medium", "current"
    return "unverified", "low", "unknown"


def _content_digest(value: Mapping[str, Any]) -> str:
    import hashlib

    material = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def _build_evidence(
    ir: Any,
    sources: Sequence[Mapping[str, Any]],
    claims: Sequence[Mapping[str, Any]],
) -> tuple[tuple[Any, ...], dict[str, str], dict[str, str]]:
    evidence: list[Any] = []
    source_evidence: dict[str, str] = {}
    claim_evidence: dict[str, str] = {}
    seen_sources: set[str] = set()
    for source in sources:
        source_id = _text(source.get("source_id"))
        if not source_id or source_id in seen_sources:
            raise BusinessGraphAdapterError(f"missing or duplicate source_id: {source_id!r}")
        seen_sources.add(source_id)
        source_uri = _text(source.get("url") or f"business-source:{source_id}")
        source_path = _text(source.get("local_path"))
        capture_method = _text(source.get("fetch_status") or source.get("source_type"))
        evidence_id = ir.stable_evidence_id(
            NAMESPACE, source_uri, source_path, capture_method
        )
        source_evidence[source_id] = evidence_id
        evidence.append(
            ir.Evidence(
                id=evidence_id,
                kind="business_source",
                source_uri=source_uri,
                source_path=source_path,
                source_digest=_content_digest(source),
                source_version=_text(source.get("version")),
                source_commit=_text(source.get("source_commit")),
                capture_method=capture_method,
                captured_at=_text(source.get("captured_at")),
                extractor="wuyong-business-map",
                extractor_version="business-graph-ir-adapter/v1",
                summary=_text(source.get("title")),
            )
        )
    seen_claims: set[str] = set()
    for claim in claims:
        claim_id = _text(claim.get("claim_id"))
        if not claim_id or claim_id in seen_claims:
            raise BusinessGraphAdapterError(f"missing or duplicate claim_id: {claim_id!r}")
        seen_claims.add(claim_id)
        source_ids = _strings(claim.get("source_ids"))
        missing = sorted(set(source_ids) - set(source_evidence))
        if missing:
            raise BusinessGraphAdapterError(f"{claim_id}: unknown source_ids {missing}")
        source_uri = f"business-claim:{claim_id}"
        source_path = "claim-source-map.jsonl"
        evidence_id = ir.stable_evidence_id(
            NAMESPACE, source_uri, source_path, "claim_source_map"
        )
        claim_evidence[claim_id] = evidence_id
        evidence.append(
            ir.Evidence(
                id=evidence_id,
                kind="business_claim",
                source_uri=source_uri,
                source_path=source_path,
                source_digest=_content_digest(claim),
                capture_method="claim_source_map",
                extractor="wuyong-business-map",
                extractor_version="business-graph-ir-adapter/v1",
                summary=_text(claim.get("claim_text")),
            )
        )
    return tuple(evidence), source_evidence, claim_evidence


def _evidence_ids(
    record: Mapping[str, Any],
    source_evidence: Mapping[str, str],
    claim_evidence: Mapping[str, str],
    field: str,
    *,
    required: bool,
) -> tuple[str, ...]:
    source_ids = _strings(record.get("source_ids"))
    claim_ids = _strings(record.get("claim_ids"))
    missing_sources = sorted(set(source_ids) - set(source_evidence))
    missing_claims = sorted(set(claim_ids) - set(claim_evidence))
    if missing_sources or missing_claims:
        raise BusinessGraphAdapterError(
            f"{field}: unresolved evidence refs sources={missing_sources} claims={missing_claims}"
        )
    result = tuple(
        sorted(
            {source_evidence[item] for item in source_ids}
            | {claim_evidence[item] for item in claim_ids}
        )
    )
    if required and (not source_ids or not claim_ids or len(result) < 2):
        raise BusinessGraphAdapterError(
            f"{field}: relation requires both source and claim evidence"
        )
    return result


def _external_node_lookup(graphs: Sequence[Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    ir = _load_graph_ir()
    lookup: dict[str, Any] = {}
    evidence: dict[str, Any] = {}
    for graph in graphs:
        ir.validate_graph(graph)
        for item in graph.evidence:
            prior = evidence.get(item.id)
            if prior is not None and prior.to_dict() != item.to_dict():
                raise BusinessGraphAdapterError(f"external evidence id conflict: {item.id}")
            evidence[item.id] = item
        for node in graph.nodes:
            keys = {
                node.id,
                node.label,
                *node.aliases,
                _text(node.properties.get("legacy_id")),
                _text(node.properties.get("source_id")),
            }
            for key in keys - {""}:
                prior = lookup.get(key)
                if prior is not None and prior.id != node.id:
                    raise BusinessGraphAdapterError(f"ambiguous external node key: {key}")
                lookup[key] = node
    return lookup, evidence


def legacy_to_graph(
    legacy_nodes: Sequence[Mapping[str, Any]],
    legacy_edges: Sequence[Mapping[str, Any]],
    sources: Sequence[Mapping[str, Any]],
    claims: Sequence[Mapping[str, Any]],
    *,
    graph_id: str = "business-map",
    external_graphs: Sequence[Any] = (),
) -> Any:
    ir = _load_graph_ir()
    evidence, source_evidence, claim_evidence = _build_evidence(ir, sources, claims)
    evidence_by_id = {item.id: item for item in evidence}
    external_lookup, external_evidence = _external_node_lookup(external_graphs)
    nodes: list[Any] = []
    edges: list[Any] = []
    legacy_to_ir: dict[str, str] = {}
    canonical_owners: dict[str, str] = {}
    generated_node_ids: set[str] = set()
    generated_edge_ids: set[str] = set()
    for index, raw in enumerate(legacy_nodes):
        record = dict(raw)
        legacy_id = _text(record.get("id"))
        if not legacy_id or legacy_id in legacy_to_ir:
            raise BusinessGraphAdapterError(f"legacy node {index}: missing or duplicate id")
        _validate_interval(record, f"legacy node {legacy_id}")
        identity = record.get("business_identity")
        identity = dict(identity) if isinstance(identity, Mapping) else {}
        canonical_key = _text(identity.get("canonical_key") or legacy_id)
        identity_namespace = _text(
            identity.get("namespace") or record.get("namespace") or NAMESPACE
        )
        node_kind = _text(record.get("type") or "BusinessObject")
        stable_identity_key = json.dumps(
            [identity_namespace, canonical_key], ensure_ascii=False, separators=(",", ":")
        )
        node_id = ir.stable_node_id(NAMESPACE, node_kind, stable_identity_key)
        prior_owner = canonical_owners.get(node_id)
        if prior_owner is not None:
            raise BusinessGraphAdapterError(
                "canonical identity collision: "
                f"{prior_owner!r} and {legacy_id!r} share "
                f"namespace={identity_namespace!r}, type={node_kind!r}, "
                f"canonical_key={canonical_key!r}"
            )
        canonical_owners[node_id] = legacy_id
        generated_node_ids.add(node_id)
        refs = _evidence_ids(
            record, source_evidence, claim_evidence, f"legacy node {legacy_id}", required=False
        )
        verification_status, confidence, freshness = _fact_state(record)
        alias_values = identity.get("aliases")
        alias_values = alias_values if isinstance(alias_values, list) else record.get("aliases") or []
        node = ir.Node(
            id=node_id,
            namespace=NAMESPACE,
            type=node_kind,
            label=_text(record.get("label") or legacy_id),
            graph_kind="business",
            aliases=tuple(
                _text(item.get("value")) for item in alias_values
                if isinstance(item, Mapping) and _text(item.get("value"))
            ),
            locator=f"legacy-business-node:{legacy_id}",
            properties={
                "adapter_kind": "legacy_business_node",
                "domain": "business",
                "legacy_id": legacy_id,
                "canonical_identity": canonical_key,
                "identity_namespace": identity_namespace,
                "legacy_payload": copy.deepcopy(record),
            },
            verification_status=verification_status,
            confidence=confidence,
            freshness=freshness,
            evidence_refs=refs,
            source_refs=tuple(_strings(record.get("source_ids"))),
            claim_refs=tuple(_strings(record.get("claim_ids"))),
            observed_at=_text(record.get("observed_at") or record.get("updated_at")),
            valid_from=_text(record.get("valid_from")),
            valid_to=_text(record.get("valid_to")),
            superseded_by=_text(record.get("superseded_by")),
        )
        nodes.append(node)
        legacy_to_ir[legacy_id] = node_id
        aliases = identity.get("aliases")
        if aliases is None:
            aliases = record.get("aliases") or []
        if not isinstance(aliases, list):
            raise BusinessGraphAdapterError(f"legacy node {legacy_id}: aliases must be a list")
        for alias_index, alias_raw in enumerate(aliases):
            if not isinstance(alias_raw, Mapping):
                raise BusinessGraphAdapterError(
                    f"legacy node {legacy_id}: alias {alias_index} must be an object"
                )
            alias = dict(alias_raw)
            alias_value = _text(alias.get("value"))
            if not alias_value:
                raise BusinessGraphAdapterError(f"legacy node {legacy_id}: alias value is required")
            _validate_interval(alias, f"legacy node {legacy_id} alias {alias_value}")
            alias_kind = _text(alias.get("kind") or "business_term")
            alias_key = f"{node_id}\x1f{alias_kind}\x1f{alias_value}"
            alias_id = ir.stable_node_id(NAMESPACE, "alias", alias_key)
            if alias_id in generated_node_ids:
                raise BusinessGraphAdapterError(
                    f"legacy node {legacy_id}: duplicate alias identity "
                    f"kind={alias_kind!r}, value={alias_value!r}"
                )
            generated_node_ids.add(alias_id)
            alias_refs = _evidence_ids(
                alias,
                source_evidence,
                claim_evidence,
                f"legacy node {legacy_id} alias {alias_value}",
                required=True,
            )
            alias_status, alias_confidence, alias_freshness = _fact_state(alias)
            nodes.append(
                ir.Node(
                    id=alias_id,
                    namespace=NAMESPACE,
                    type="alias",
                    label=alias_value,
                    graph_kind="business",
                    aliases=(alias_value,),
                    locator=f"legacy-business-node:{legacy_id}:alias:{alias_index}",
                    properties={
                        "adapter_kind": "business_alias",
                        "domain": "business",
                        "canonical_node_id": node_id,
                        "alias_kind": alias_kind,
                        "normalized_value": _normalize_identity(alias_value),
                        "legacy_payload": copy.deepcopy(alias),
                    },
                    verification_status=alias_status,
                    confidence=alias_confidence,
                    freshness=alias_freshness,
                    evidence_refs=alias_refs,
                    source_refs=tuple(_strings(alias.get("source_ids"))),
                    claim_refs=tuple(_strings(alias.get("claim_ids"))),
                    observed_at=_text(alias.get("observed_at")),
                    valid_from=_text(alias.get("valid_from")),
                    valid_to=_text(alias.get("valid_to")),
                )
            )
            edge_id = ir.stable_edge_id(NAMESPACE, "alias_of", alias_id, node_id, alias_key)
            if edge_id in generated_edge_ids:
                raise BusinessGraphAdapterError(
                    f"legacy node {legacy_id}: duplicate generated alias edge"
                )
            generated_edge_ids.add(edge_id)
            edges.append(
                ir.Edge(
                    id=edge_id,
                    namespace=NAMESPACE,
                    type="alias_of",
                    source_id=alias_id,
                    target_id=node_id,
                    label="alias of",
                    graph_kind="business",
                    properties={"adapter_kind": "generated_alias_edge", "domain": "business"},
                    verification_status=alias_status,
                    confidence=alias_confidence,
                    freshness=alias_freshness,
                    evidence_refs=alias_refs,
                    source_refs=tuple(_strings(alias.get("source_ids"))),
                    claim_refs=tuple(_strings(alias.get("claim_ids"))),
                    observed_at=_text(alias.get("observed_at")),
                    valid_from=_text(alias.get("valid_from")),
                    valid_to=_text(alias.get("valid_to")),
                )
            )
    imported_nodes: dict[str, Any] = {}
    for index, raw in enumerate(legacy_edges):
        record = dict(raw)
        kind = _text(record.get("type"))
        source_key = _text(record.get("source"))
        target_key = _text(record.get("target"))
        if not kind or not source_key or not target_key:
            raise BusinessGraphAdapterError(f"legacy edge {index}: source, target, and type are required")
        _validate_interval(record, f"legacy edge {index}")
        cross_domain = bool(record.get("cross_domain")) or kind in CROSS_DOMAIN_EDGE_KINDS

        def endpoint(key: str) -> str:
            if key in legacy_to_ir:
                return legacy_to_ir[key]
            external = external_lookup.get(key)
            if external is None or not cross_domain:
                raise BusinessGraphAdapterError(f"legacy edge {index}: missing endpoint {key}")
            proxy_id = ir.stable_node_id(NAMESPACE, external.type, f"external:{external.id}")
            if proxy_id not in imported_nodes:
                imported_nodes[proxy_id] = ir.Node(
                    id=proxy_id,
                    namespace=NAMESPACE,
                    type=external.type,
                    label=external.label,
                    graph_kind="cross_domain",
                    aliases=external.aliases,
                    locator=external.locator,
                    properties={
                        "adapter_kind": "external_graph_node",
                        "origin_namespace": external.namespace,
                        "origin_node_id": external.id,
                        "legacy_id": _text(external.properties.get("legacy_id")),
                    },
                    verification_status=external.verification_status,
                    confidence=external.confidence,
                    freshness=external.freshness,
                    evidence_refs=external.evidence_refs,
                    source_refs=external.source_refs,
                    claim_refs=external.claim_refs,
                    observed_at=external.observed_at,
                    valid_from=external.valid_from,
                    valid_to=external.valid_to,
                    superseded_by=external.superseded_by,
                    revision=external.revision,
                )
            for evidence_id in external.evidence_refs:
                external_item = external_evidence.get(evidence_id)
                if external_item is None:
                    raise BusinessGraphAdapterError(
                        f"legacy edge {index}: external node has missing evidence {evidence_id}"
                    )
                evidence_by_id[evidence_id] = external_item
            return proxy_id

        from_id = endpoint(source_key)
        to_id = endpoint(target_key)
        refs = _evidence_ids(
            record,
            source_evidence,
            claim_evidence,
            f"legacy edge {index} {kind}",
            required=kind in EVIDENCE_REQUIRED_EDGE_KINDS or cross_domain,
        )
        explicit_edge_key = _text(record.get("id"))
        edge_key = explicit_edge_key or f"{from_id}\x1f{kind}\x1f{to_id}"
        edge_id = ir.stable_edge_id(NAMESPACE, kind, from_id, to_id, edge_key)
        if edge_id in generated_edge_ids:
            raise BusinessGraphAdapterError(
                f"legacy edge {index}: duplicate canonical relation identity "
                f"type={kind!r}, source={source_key!r}, target={target_key!r}"
            )
        generated_edge_ids.add(edge_id)
        edge_status, edge_confidence, edge_freshness = _fact_state(record)
        edges.append(
            ir.Edge(
                id=edge_id,
                namespace=NAMESPACE,
                type=kind,
                source_id=from_id,
                target_id=to_id,
                label=_text(record.get("label") or kind.replace("_", " ")),
                graph_kind="cross_domain" if cross_domain else "business",
                locator=f"legacy-business-edge:{edge_key}",
                properties={
                    "adapter_kind": "legacy_business_edge",
                    "domain": "cross-domain" if cross_domain else "business",
                    "legacy_payload": copy.deepcopy(record),
                },
                verification_status=edge_status,
                confidence=edge_confidence,
                freshness=edge_freshness,
                evidence_refs=refs,
                source_refs=tuple(_strings(record.get("source_ids"))),
                claim_refs=tuple(_strings(record.get("claim_ids"))),
                observed_at=_text(record.get("observed_at")),
                valid_from=_text(record.get("valid_from")),
                valid_to=_text(record.get("valid_to")),
            )
        )
    graph = ir.GraphDocument(
        graph_id=graph_id,
        namespace=NAMESPACE,
        graph_kind="business",
        revision=0,
        created_at="",
        updated_at="",
        evidence=tuple(evidence_by_id.values()),
        nodes=tuple([*nodes, *imported_nodes.values()]),
        edges=tuple(edges),
    )
    ir.validate_graph(graph)
    return graph


def graph_to_legacy(graph: Any) -> dict[str, list[dict[str, Any]]]:
    ir = _load_graph_ir()
    ir.validate_graph(graph)
    nodes = [
        copy.deepcopy(dict(node.properties["legacy_payload"]))
        for node in graph.nodes
        if node.properties.get("adapter_kind") == "legacy_business_node"
    ]
    edges = [
        copy.deepcopy(dict(edge.properties["legacy_payload"]))
        for edge in graph.edges
        if edge.properties.get("adapter_kind") == "legacy_business_edge"
    ]
    nodes.sort(key=lambda item: _text(item.get("id")))
    edges.sort(
        key=lambda item: (
            _text(item.get("source")),
            _text(item.get("type")),
            _text(item.get("target")),
            _text(item.get("id")),
        )
    )
    return {"nodes": nodes, "edges": edges}


def resolve_identity(graph: Any, token: str, *, as_of: str = "") -> dict[str, Any]:
    ir = _load_graph_ir()
    ir.validate_graph(graph)
    normalized = _normalize_identity(token)
    entities = {
        node.id: node
        for node in graph.nodes
        if node.properties.get("adapter_kind") == "legacy_business_node"
    }
    matched_entities = {
        node.id
        for node in entities.values()
        if _active(node, as_of)
        and normalized
        in {
            _normalize_identity(node.label),
            _normalize_identity(node.properties.get("canonical_identity")),
            _normalize_identity(node.properties.get("legacy_id")),
        }
    }
    matched_aliases: set[str] = set()
    for node in graph.nodes:
        if node.type != "alias" or not _active(node, as_of):
            continue
        if _text(node.properties.get("normalized_value")) == normalized:
            canonical_id = _text(node.properties.get("canonical_node_id"))
            if canonical_id in entities:
                matched_aliases.add(node.id)
                matched_entities.add(canonical_id)
    same_as: dict[str, set[str]] = {node_id: set() for node_id in entities}
    conflicts: list[Any] = []
    for edge in graph.edges:
        if not _active(edge, as_of):
            continue
        if edge.type == "same_as" and edge.source_id in entities and edge.target_id in entities:
            same_as[edge.source_id].add(edge.target_id)
            same_as[edge.target_id].add(edge.source_id)
        elif edge.type == "identity_conflict":
            conflicts.append(edge)
    groups: list[set[str]] = []
    remaining = set(matched_entities)
    while remaining:
        seed = remaining.pop()
        group = {seed}
        frontier = [seed]
        while frontier:
            current = frontier.pop()
            for related in same_as.get(current, ()):
                if related not in group:
                    group.add(related)
                    frontier.append(related)
        remaining.difference_update(group)
        groups.append(group)
    conflict_ids = sorted(
        edge.id
        for edge in conflicts
        if edge.source_id in set().union(*groups or [set()])
        or edge.target_id in set().union(*groups or [set()])
    )
    if not groups:
        status = "not_found"
        canonical_ids: list[str] = []
    elif len(groups) == 1:
        status = "resolved"
        canonical_ids = sorted(groups[0])
    else:
        status = "ambiguous"
        canonical_ids = sorted(set().union(*groups))
    return {
        "status": status,
        "query": token,
        "as_of": as_of,
        "canonical_node_ids": canonical_ids,
        "matched_entity_ids": sorted(matched_entities),
        "matched_alias_ids": sorted(matched_aliases),
        "conflict_edge_ids": conflict_ids,
    }


def _read_graph(path: Path) -> Any:
    ir = _load_graph_ir()
    payload = json.loads(path.read_text(encoding="utf-8"))
    graph = ir.GraphDocument.from_dict(payload)
    ir.validate_graph(graph)
    return graph


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stable_json(value), encoding="utf-8")


def _write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("to-ir", "to-legacy", "resolve"), required=True)
    parser.add_argument("--nodes")
    parser.add_argument("--edges")
    parser.add_argument("--source-registry")
    parser.add_argument("--claims")
    parser.add_argument("--external-graph", action="append", default=[])
    parser.add_argument("--graph")
    parser.add_argument("--graph-id", default="business-map")
    parser.add_argument("--output")
    parser.add_argument("--nodes-output")
    parser.add_argument("--edges-output")
    parser.add_argument("--identity")
    parser.add_argument("--as-of", default="")
    args = parser.parse_args()
    try:
        if args.mode == "to-ir":
            required = (args.nodes, args.edges, args.source_registry, args.claims, args.output)
            if not all(required):
                raise BusinessGraphAdapterError(
                    "to-ir requires --nodes --edges --source-registry --claims --output"
                )
            nodes, node_errors = load_jsonl(Path(args.nodes))
            edges, edge_errors = load_jsonl(Path(args.edges))
            claims, claim_errors = load_jsonl(Path(args.claims))
            sources, source_errors = sources_from_registry(Path(args.source_registry))
            errors = [*node_errors, *edge_errors, *claim_errors, *source_errors]
            if errors:
                raise BusinessGraphAdapterError("; ".join(errors))
            external = [_read_graph(Path(path)) for path in args.external_graph]
            graph = legacy_to_graph(
                nodes, edges, sources, claims, graph_id=args.graph_id, external_graphs=external
            )
            _write_json(Path(args.output), graph.to_dict())
            result = {
                "status": "passed",
                "graph_id": graph.graph_id,
                "node_count": len(graph.nodes),
                "edge_count": len(graph.edges),
                "evidence_count": len(graph.evidence),
                "output": str(Path(args.output)),
            }
        elif args.mode == "to-legacy":
            if not args.graph or not args.nodes_output or not args.edges_output:
                raise BusinessGraphAdapterError(
                    "to-legacy requires --graph --nodes-output --edges-output"
                )
            legacy = graph_to_legacy(_read_graph(Path(args.graph)))
            _write_jsonl(Path(args.nodes_output), legacy["nodes"])
            _write_jsonl(Path(args.edges_output), legacy["edges"])
            result = {
                "status": "passed",
                "node_count": len(legacy["nodes"]),
                "edge_count": len(legacy["edges"]),
            }
        else:
            if not args.graph or not args.identity:
                raise BusinessGraphAdapterError("resolve requires --graph --identity")
            result = {
                "status": "passed",
                "resolution": resolve_identity(
                    _read_graph(Path(args.graph)), args.identity, as_of=args.as_of
                ),
            }
    except (BusinessGraphAdapterError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(stable_json({"status": "failed", "errors": [str(exc)]}), end="")
        return 1
    print(stable_json(result), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
