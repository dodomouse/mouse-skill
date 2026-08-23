#!/usr/bin/env python3
"""Validate external graph output and emit candidate-only Unified Graph IR.

The provider executable is never invoked and its artifact is never parsed as
code.  This adapter verifies exact artifact bytes against a pinned revision
manifest, validates declared coverage/capabilities/gaps, and emits only
unverified candidate facts.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

from unified_graph_adapter import IR


SCHEMA_VERSION = "wuyong-external-graph-provider-intake/v1"
REVISION_RE = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


class ProviderIntakeError(ValueError):
    pass


def dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


def canonical_json(value: Any) -> str:
    """Return the single byte representation used by intake identities."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def canonical_digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _object(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ProviderIntakeError(f"{path} must be an object")
    return value


def _keys(value: dict[str, Any], path: str, required: set[str], optional: set[str] = frozenset()) -> None:
    actual = set(value)
    missing = sorted(required - actual)
    unknown = sorted(actual - required - optional)
    if missing:
        raise ProviderIntakeError(f"{path} missing fields: {missing}")
    if unknown:
        raise ProviderIntakeError(f"{path} unknown fields: {unknown}")


def _text(value: Any, path: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value):
        raise ProviderIntakeError(f"{path} must be a {'string' if allow_empty else 'non-empty string'}")
    return value


def _string_list(value: Any, path: str, *, nonempty: bool = False) -> list[str]:
    if not isinstance(value, list) or (nonempty and not value):
        raise ProviderIntakeError(f"{path} must be a{' non-empty' if nonempty else ''} string array")
    result = [_text(item, f"{path}[{index}]") for index, item in enumerate(value)]
    if len(result) != len(set(result)):
        raise ProviderIntakeError(f"{path} must not contain duplicates")
    return result


def _normalized_path(value: str, path: str) -> str:
    normalized = value.replace("\\", "/").strip("/")
    if not normalized or normalized.startswith("../") or "/../" in f"/{normalized}/" or Path(value).is_absolute():
        raise ProviderIntakeError(f"{path} must be a safe relative path")
    return normalized


def _covered(source_path: str, scopes: list[str]) -> bool:
    return any(scope == "." or source_path == scope or source_path.startswith(scope + "/") for scope in scopes)


def _captured_at(value: Any) -> str:
    captured = _text(value, "provider.captured_at")
    try:
        parsed = datetime.fromisoformat(captured.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProviderIntakeError("provider.captured_at must be ISO-8601") from exc
    if parsed.tzinfo is None:
        raise ProviderIntakeError("provider.captured_at must include a timezone")
    return captured


def load_manifest(path: str | Path) -> dict[str, Any]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProviderIntakeError(f"cannot read intake manifest: {exc}") from exc
    return _object(value, "$")


def validate_manifest(manifest: dict[str, Any], artifact_path: str | Path) -> dict[str, Any]:
    _keys(manifest, "$", {"schema_version", "provider", "coverage", "capabilities", "gaps", "target", "candidates"})
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ProviderIntakeError(f"schema_version must be {SCHEMA_VERSION}")

    provider = _object(manifest["provider"], "provider")
    _keys(provider, "provider", {"id", "upstream_url", "source_revision", "artifact_digest", "captured_at", "extractor_version"})
    provider_id = _text(provider["id"], "provider.id")
    upstream_url = _text(provider["upstream_url"], "provider.upstream_url")
    if not upstream_url.startswith("https://"):
        raise ProviderIntakeError("provider.upstream_url must use https")
    revision = _text(provider["source_revision"], "provider.source_revision")
    if REVISION_RE.fullmatch(revision) is None:
        raise ProviderIntakeError("provider.source_revision must be a fixed 40- or 64-hex revision")
    declared_digest = _text(provider["artifact_digest"], "provider.artifact_digest")
    if DIGEST_RE.fullmatch(declared_digest) is None:
        raise ProviderIntakeError("provider.artifact_digest must be sha256:<64 lowercase hex>")
    captured_at = _captured_at(provider["captured_at"])
    extractor_version = _text(provider["extractor_version"], "provider.extractor_version")
    artifact = Path(artifact_path)
    if not artifact.is_file():
        raise ProviderIntakeError("provider artifact must be an existing regular file")
    actual_digest = "sha256:" + hashlib.sha256(artifact.read_bytes()).hexdigest()
    if actual_digest != declared_digest:
        raise ProviderIntakeError(
            f"provider artifact digest mismatch: declared={declared_digest} actual={actual_digest}"
        )

    coverage = _object(manifest["coverage"], "coverage")
    _keys(coverage, "coverage", {"path_scope", "languages", "node_types", "edge_types"})
    scopes = sorted(_normalized_path(value, f"coverage.path_scope[{index}]") if value != "." else "." for index, value in enumerate(_string_list(coverage["path_scope"], "coverage.path_scope", nonempty=True)))
    languages = sorted(_string_list(coverage["languages"], "coverage.languages"))
    node_types = sorted(_string_list(coverage["node_types"], "coverage.node_types"))
    edge_types = sorted(_string_list(coverage["edge_types"], "coverage.edge_types"))

    capabilities_value = manifest["capabilities"]
    if not isinstance(capabilities_value, list) or not capabilities_value:
        raise ProviderIntakeError("capabilities must be a non-empty array")
    capabilities: list[dict[str, str]] = []
    for index, raw in enumerate(capabilities_value):
        capability = _object(raw, f"capabilities[{index}]")
        _keys(capability, f"capabilities[{index}]", {"name", "status", "summary"})
        status = _text(capability["status"], f"capabilities[{index}].status")
        if status not in {"supported", "partial", "unsupported"}:
            raise ProviderIntakeError(f"capabilities[{index}].status is invalid")
        capabilities.append({
            "name": _text(capability["name"], f"capabilities[{index}].name"),
            "status": status,
            "summary": _text(capability["summary"], f"capabilities[{index}].summary"),
        })
    if len({item["name"] for item in capabilities}) != len(capabilities):
        raise ProviderIntakeError("capability names must be unique")
    capabilities.sort(key=lambda item: item["name"])

    gaps_value = manifest["gaps"]
    if not isinstance(gaps_value, list):
        raise ProviderIntakeError("gaps must be an array")
    gaps: list[dict[str, str]] = []
    for index, raw in enumerate(gaps_value):
        gap = _object(raw, f"gaps[{index}]")
        _keys(gap, f"gaps[{index}]", {"id", "summary", "impact"})
        impact = _text(gap["impact"], f"gaps[{index}].impact")
        if impact not in {"low", "medium", "high"}:
            raise ProviderIntakeError(f"gaps[{index}].impact is invalid")
        gaps.append({
            "id": _text(gap["id"], f"gaps[{index}].id"),
            "summary": _text(gap["summary"], f"gaps[{index}].summary"),
            "impact": impact,
        })
    if len({item["id"] for item in gaps}) != len(gaps):
        raise ProviderIntakeError("gap ids must be unique")
    gaps.sort(key=lambda item: item["id"])

    target = _object(manifest["target"], "target")
    _keys(target, "target", {"graph_id", "namespace", "base_revision"})
    graph_id = _text(target["graph_id"], "target.graph_id")
    namespace = _text(target["namespace"], "target.namespace")
    if not isinstance(target["base_revision"], int) or isinstance(target["base_revision"], bool) or target["base_revision"] < 0:
        raise ProviderIntakeError("target.base_revision must be a non-negative integer")
    base_revision = int(target["base_revision"])

    candidates = _object(manifest["candidates"], "candidates")
    _keys(candidates, "candidates", {"nodes", "edges"})
    if not isinstance(candidates["nodes"], list) or not isinstance(candidates["edges"], list):
        raise ProviderIntakeError("candidates.nodes and candidates.edges must be arrays")
    nodes: list[dict[str, Any]] = []
    node_by_key: dict[str, dict[str, Any]] = {}
    for index, raw in enumerate(candidates["nodes"]):
        node = _object(raw, f"candidates.nodes[{index}]")
        _keys(node, f"candidates.nodes[{index}]", {"canonical_key", "type", "label", "source_path"}, {"locator", "properties"})
        canonical_key = _text(node["canonical_key"], f"candidates.nodes[{index}].canonical_key")
        if canonical_key in node_by_key:
            raise ProviderIntakeError(f"duplicate candidate node canonical_key: {canonical_key}")
        node_type = _text(node["type"], f"candidates.nodes[{index}].type")
        if node_type not in node_types:
            raise ProviderIntakeError(f"candidate node type is outside declared coverage: {node_type}")
        source_path = _normalized_path(_text(node["source_path"], f"candidates.nodes[{index}].source_path"), f"candidates.nodes[{index}].source_path")
        if not _covered(source_path, scopes):
            raise ProviderIntakeError(f"candidate node source_path is outside declared coverage: {source_path}")
        properties = node.get("properties", {})
        if not isinstance(properties, dict):
            raise ProviderIntakeError(f"candidates.nodes[{index}].properties must be an object")
        normalized = {
            "canonical_key": canonical_key,
            "type": node_type,
            "label": _text(node["label"], f"candidates.nodes[{index}].label", allow_empty=True),
            "source_path": source_path,
            "locator": _text(node.get("locator", ""), f"candidates.nodes[{index}].locator", allow_empty=True),
            "properties": dict(properties),
        }
        nodes.append(normalized)
        node_by_key[canonical_key] = normalized

    edges: list[dict[str, Any]] = []
    edge_keys: set[str] = set()
    for index, raw in enumerate(candidates["edges"]):
        edge = _object(raw, f"candidates.edges[{index}]")
        _keys(edge, f"candidates.edges[{index}]", {"canonical_key", "type", "source_key", "target_key", "source_path"}, {"locator", "properties"})
        canonical_key = _text(edge["canonical_key"], f"candidates.edges[{index}].canonical_key")
        if canonical_key in edge_keys:
            raise ProviderIntakeError(f"duplicate candidate edge canonical_key: {canonical_key}")
        edge_keys.add(canonical_key)
        edge_type = _text(edge["type"], f"candidates.edges[{index}].type")
        if edge_type not in edge_types:
            raise ProviderIntakeError(f"candidate edge type is outside declared coverage: {edge_type}")
        source_key = _text(edge["source_key"], f"candidates.edges[{index}].source_key")
        target_key = _text(edge["target_key"], f"candidates.edges[{index}].target_key")
        if source_key not in node_by_key or target_key not in node_by_key:
            raise ProviderIntakeError(f"candidate edge endpoints must be declared candidate nodes: {canonical_key}")
        source_path = _normalized_path(_text(edge["source_path"], f"candidates.edges[{index}].source_path"), f"candidates.edges[{index}].source_path")
        if not _covered(source_path, scopes):
            raise ProviderIntakeError(f"candidate edge source_path is outside declared coverage: {source_path}")
        properties = edge.get("properties", {})
        if not isinstance(properties, dict):
            raise ProviderIntakeError(f"candidates.edges[{index}].properties must be an object")
        edges.append({
            "canonical_key": canonical_key,
            "type": edge_type,
            "source_key": source_key,
            "target_key": target_key,
            "source_path": source_path,
            "locator": _text(edge.get("locator", ""), f"candidates.edges[{index}].locator", allow_empty=True),
            "properties": dict(properties),
        })

    nodes.sort(key=lambda item: item["canonical_key"])
    edges.sort(key=lambda item: item["canonical_key"])
    normalized_candidates = {"nodes": nodes, "edges": edges}
    normalized_manifest = {
        "schema_version": SCHEMA_VERSION,
        "provider": {
            "id": provider_id,
            "upstream_url": upstream_url,
            "source_revision": revision,
            "artifact_digest": actual_digest,
            "captured_at": captured_at,
            "extractor_version": extractor_version,
        },
        "coverage": {
            "path_scope": scopes,
            "languages": languages,
            "node_types": node_types,
            "edge_types": edge_types,
        },
        "capabilities": capabilities,
        "gaps": gaps,
        "target": {
            "graph_id": graph_id,
            "namespace": namespace,
            "base_revision": base_revision,
        },
        "candidates": normalized_candidates,
    }
    manifest_digest = canonical_digest(normalized_manifest)
    candidate_digest = canonical_digest(normalized_candidates)
    intake_digest = canonical_digest({
        "artifact_digest": actual_digest,
        "manifest_digest": manifest_digest,
        "candidate_digest": candidate_digest,
        "provider_extractor_version": extractor_version,
    })
    return {
        "provider_id": provider_id,
        "upstream_url": upstream_url,
        "source_revision": revision,
        "artifact_digest": actual_digest,
        "manifest_digest": manifest_digest,
        "candidate_digest": candidate_digest,
        "intake_digest": intake_digest,
        "captured_at": captured_at,
        "extractor_version": extractor_version,
        "coverage": {
            "path_scope": scopes,
            "languages": languages,
            "node_types": node_types,
            "edge_types": edge_types,
        },
        "capabilities": capabilities,
        "gaps": gaps,
        "graph_id": graph_id,
        "namespace": namespace,
        "base_revision": base_revision,
        "nodes": nodes,
        "edges": edges,
    }


def build_candidate_changeset(
    value: dict[str, Any],
    base_graph: Any | None = None,
) -> dict[str, Any]:
    namespace = value["namespace"]
    new_revision = int(value["base_revision"]) + 1
    base_document = None
    base_graph_digest = ""
    if base_graph is None:
        if value["base_revision"] != 0:
            raise ProviderIntakeError("target.base_revision > 0 requires --base-graph for an applicable delta")
    else:
        base_document = base_graph if isinstance(base_graph, IR.GraphDocument) else IR.GraphDocument.from_dict(base_graph)
        IR.validate_graph(base_document)
        if base_document.graph_id != value["graph_id"] or base_document.namespace != namespace:
            raise ProviderIntakeError("base graph identity does not match target graph_id/namespace")
        if base_document.revision != value["base_revision"]:
            raise ProviderIntakeError("base graph revision does not match target.base_revision")
        base_graph_digest = IR.graph_digest(base_document)
    source_uri = f"{value['upstream_url']}@{value['source_revision']}"
    source_path = f"provider-export:{value['provider_id']}"
    source_identity = IR.stable_source_identity(namespace, source_uri, source_path)
    observation_extractor_version = f"intake-v1/provider:{value['extractor_version']}"
    evidence_id = IR.stable_evidence_observation_id(
        namespace,
        source_uri,
        source_path,
        "external-provider-intake",
        source_digest=value["intake_digest"],
        source_commit=value["source_revision"],
        extractor="wuyong-code-map/external_graph_provider_intake",
        extractor_version=observation_extractor_version,
    )
    evidence = IR.Evidence(
        id=evidence_id,
        kind="external_graph_provider_candidate",
        source_uri=source_uri,
        source_path=source_path,
        source_digest=value["intake_digest"],
        source_version=value["extractor_version"],
        source_commit=value["source_revision"],
        capture_method="provider-neutral-manifest+artifact-digest",
        captured_at=value["captured_at"],
        extractor="wuyong-code-map/external_graph_provider_intake",
        extractor_version=observation_extractor_version,
        summary=(
            "External graph provider output admitted as unverified candidates only; "
            f"artifact={value['artifact_digest']} manifest={value['manifest_digest']} "
            f"candidates={value['candidate_digest']}."
        ),
        source_identity=source_identity,
    )
    node_ids = {
        item["canonical_key"]: IR.stable_node_id(namespace, item["type"], item["canonical_key"])
        for item in value["nodes"]
    }
    nodes = tuple(
        IR.Node(
            id=node_ids[item["canonical_key"]],
            namespace=namespace,
            type=item["type"],
            label=item["label"],
            locator=item["locator"] or item["source_path"],
            properties={
                **item["properties"],
                "canonical_key": item["canonical_key"],
                "provider_id": value["provider_id"],
                "provider_source_path": item["source_path"],
                "candidate_only": True,
                "review_blocking_allowed": False,
            },
            verification_status="unverified",
            confidence="low",
            freshness="unknown",
            evidence_refs=(evidence_id,),
            source_refs=(source_identity,),
            observed_at=value["captured_at"],
            revision=new_revision,
        )
        for item in sorted(value["nodes"], key=lambda item: item["canonical_key"])
    )
    edges = tuple(
        IR.Edge(
            id=IR.stable_edge_id(
                namespace,
                item["type"],
                node_ids[item["source_key"]],
                node_ids[item["target_key"]],
                item["canonical_key"],
            ),
            namespace=namespace,
            type=item["type"],
            source_id=node_ids[item["source_key"]],
            target_id=node_ids[item["target_key"]],
            label=item["type"],
            locator=item["locator"] or item["source_path"],
            properties={
                **item["properties"],
                "canonical_key": item["canonical_key"],
                "provider_id": value["provider_id"],
                "provider_source_path": item["source_path"],
                "candidate_only": True,
                "review_blocking_allowed": False,
            },
            verification_status="unverified",
            confidence="low",
            freshness="unknown",
            evidence_refs=(evidence_id,),
            source_refs=(source_identity,),
            observed_at=value["captured_at"],
            revision=new_revision,
        )
        for item in sorted(value["edges"], key=lambda item: item["canonical_key"])
    )
    add_nodes = nodes
    update_nodes: tuple[Any, ...] = ()
    remove_nodes: tuple[str, ...] = ()
    add_edges = edges
    update_edges: tuple[Any, ...] = ()
    remove_edges: tuple[str, ...] = ()
    changeset_semantics = "initial_add"
    if base_document is not None:
        changeset_semantics = "delta_against_base_graph"
        base_nodes = {item.id: item for item in base_document.nodes}
        base_edges = {item.id: item for item in base_document.edges}
        next_nodes = {item.id: item for item in nodes}
        next_edges = {item.id: item for item in edges}
        for item_id in sorted(set(next_nodes) & set(base_nodes)):
            if base_nodes[item_id].properties.get("provider_id") != value["provider_id"]:
                raise ProviderIntakeError(f"candidate node conflicts with non-provider base fact: {item_id}")
        for item_id in sorted(set(next_edges) & set(base_edges)):
            if base_edges[item_id].properties.get("provider_id") != value["provider_id"]:
                raise ProviderIntakeError(f"candidate edge conflicts with non-provider base fact: {item_id}")
        prior_provider_node_ids = {
            item.id for item in base_document.nodes
            if item.properties.get("provider_id") == value["provider_id"]
        }
        prior_provider_edge_ids = {
            item.id for item in base_document.edges
            if item.properties.get("provider_id") == value["provider_id"]
        }
        remove_nodes = tuple(sorted(prior_provider_node_ids - set(next_nodes)))
        remove_edges = tuple(sorted(prior_provider_edge_ids - set(next_edges)))
        for node_id in remove_nodes:
            incident = {
                item.id for item in base_document.edges
                if node_id in {item.source_id, item.target_id}
            }
            unowned_incident = sorted(incident - set(remove_edges))
            if unowned_incident:
                raise ProviderIntakeError(
                    f"provider delta cannot remove a node with retained/non-provider incident edges: {node_id}: {unowned_incident}"
                )
        add_nodes = tuple(item for item in nodes if item.id not in base_nodes)
        update_nodes = tuple(item for item in nodes if item.id in base_nodes)
        add_edges = tuple(item for item in edges if item.id not in base_edges)
        update_edges = tuple(item for item in edges if item.id in base_edges)
    change_identity = canonical_digest({
        "provider_id": value["provider_id"],
        "source_revision": value["source_revision"],
        "artifact_digest": value["artifact_digest"],
        "manifest_digest": value["manifest_digest"],
        "candidate_digest": value["candidate_digest"],
        "provider_extractor_version": value["extractor_version"],
        "graph_id": value["graph_id"],
        "base_revision": value["base_revision"],
        "base_graph_digest": base_graph_digest,
        "changeset_semantics": changeset_semantics,
    }).removeprefix("sha256:")
    changeset = IR.GraphChangeSet(
        changeset_id=f"external-provider-intake:{change_identity}",
        graph_id=value["graph_id"],
        base_revision=value["base_revision"],
        new_revision=new_revision,
        add_evidence=(evidence,),
        add_nodes=add_nodes,
        update_nodes=update_nodes,
        remove_nodes=remove_nodes,
        add_edges=add_edges,
        update_edges=update_edges,
        remove_edges=remove_edges,
        evidence_refs=(evidence_id,),
        created_at=value["captured_at"],
        author="wuyong-code-map/external-provider-intake",
    )
    IR.validate_changeset(changeset, base_document) if base_document is not None else IR.validate_changeset(changeset)
    return {
        "changeset_semantics": changeset_semantics,
        "base_graph_digest": base_graph_digest,
        "changeset": changeset.to_dict(),
    }


def intake(
    manifest_path: str | Path,
    artifact_path: str | Path,
    base_graph_path: str | Path | None = None,
) -> dict[str, Any]:
    normalized = validate_manifest(load_manifest(manifest_path), artifact_path)
    base_graph = None
    if base_graph_path:
        try:
            base_graph = json.loads(Path(base_graph_path).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ProviderIntakeError(f"cannot read base graph: {exc}") from exc
    delta = build_candidate_changeset(normalized, base_graph)
    return {
        "schema_version": "wuyong-external-graph-provider-intake-result/v1",
        "status": "pass",
        "provider_id": normalized["provider_id"],
        "source_revision": normalized["source_revision"],
        "artifact_digest": normalized["artifact_digest"],
        "manifest_digest": normalized["manifest_digest"],
        "candidate_digest": normalized["candidate_digest"],
        "intake_digest": normalized["intake_digest"],
        "provider_extractor_version": normalized["extractor_version"],
        "coverage": normalized["coverage"],
        "capabilities": normalized["capabilities"],
        "gaps": normalized["gaps"],
        "candidate_status": "unverified",
        "review_blocking_allowed": False,
        "upstream_executed": False,
        "upstream_vendored": False,
        "changeset_semantics": delta["changeset_semantics"],
        "base_graph_digest": delta["base_graph_digest"],
        "graph_changeset": delta["changeset"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--base-graph")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        result = intake(args.manifest, args.artifact, args.base_graph)
    except Exception as exc:
        result = {
            "schema_version": "wuyong-external-graph-provider-intake-result/v1",
            "status": "failed",
            "problems": [f"{type(exc).__name__}: {exc}"],
            "candidate_status": "unverified",
            "review_blocking_allowed": False,
            "upstream_executed": False,
            "upstream_vendored": False,
            "graph_changeset": None,
        }
    print(dump_json(result))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
