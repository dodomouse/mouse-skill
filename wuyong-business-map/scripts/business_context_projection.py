#!/usr/bin/env python3
"""Generate and verify a lightweight agent context from a Business Map.

The Markdown file is a deterministic projection.  It never summarizes claim
text or node prose: emitted vocabulary, entities, aliases and relationships
come directly from evidence-backed graph records.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from _business_kb_common import (
    config_path,
    extract_json_from_markdown,
    load_config,
    load_jsonl,
    load_structured,
    sources_from_registry,
    stable_json,
)


SCHEMA_VERSION = "wuyong-business-context-projection/v1"
OWNER = "wuyong-business-map/context-projection"
DEFAULT_OUTPUT = "projections/CONTEXT.md"
EXCLUDED_NODE_TYPES = {
    "alias",
    "claim",
    "generateddocument",
    "knowledgepage",
    "reviewtask",
    "source",
    "verificationgap",
}
VERIFIED_EVIDENCE = {
    "business_verified",
    "hardware_verified",
    "official",
    "primary",
    "runtime_verified",
    "sourced",
}
FACT_SOURCE_EVIDENCE = (VERIFIED_EVIDENCE - {"sourced"}) | {
    "internal_claim", "official_public_page", "official_public_marketing",
}
MAX_SHORT_DEFINITION = 160
SOURCE_HASH_PATTERN = re.compile(r"^source_digest: (sha256:[0-9a-f]{64})$", re.MULTILINE)


class ProjectionError(ValueError):
    """The canonical Business Map cannot safely produce this projection."""


def _text(value: Any) -> str:
    return str(value or "").strip()


def _strings(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return sorted({_text(item) for item in value if _text(item)})


def _normalized_term(value: Any) -> str:
    return " ".join(_text(value).casefold().split())


def _time(value: Any) -> datetime | None:
    raw = _text(value)
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProjectionError(f"invalid alias temporal boundary: {raw}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _overlaps(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    left_start, left_end = _time(left.get("valid_from")), _time(left.get("valid_to"))
    right_start, right_end = _time(right.get("valid_from")), _time(right.get("valid_to"))
    if left_start and left_end and left_start > left_end:
        raise ProjectionError("alias valid_from must not follow valid_to")
    if right_start and right_end and right_start > right_end:
        raise ProjectionError("alias valid_from must not follow valid_to")
    separated = (
        left_end is not None and right_start is not None and left_end <= right_start
    ) or (
        right_end is not None and left_start is not None and right_end <= left_start
    )
    return not separated


def _canonical(value: Any) -> Any:
    """Normalize mappings and set-like source lists for order-independent hashing."""
    if isinstance(value, Mapping):
        # BUILD completion is operational history, not projected business
        # truth. Finalizing it after VALIDATE must not stale CONTEXT.
        ignored = {"initialization_mode", "explicit_full_build_completed"}
        return {
            str(key): _canonical(value[key])
            for key in sorted(value, key=str)
            if str(key) not in ignored
        }
    if isinstance(value, list):
        normalized = [_canonical(item) for item in value]
        return sorted(
            normalized,
            key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
    return value


def _digest(value: Any) -> str:
    material = json.dumps(
        _canonical(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(material).hexdigest()


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def _safe_path(root: Path, candidate: Path) -> Path:
    root = root.resolve(strict=True)
    unresolved = candidate if candidate.is_absolute() else root / candidate
    absolute = Path(os.path.abspath(unresolved))
    if not _inside(root, absolute):
        raise ProjectionError(f"projection path escapes Business Map root: {candidate}")
    current = root
    for part in absolute.relative_to(root).parts:
        current = current / part
        if current.exists() and current.is_symlink():
            raise ProjectionError(f"projection path contains symlink: {current}")
    resolved = absolute.resolve(strict=False)
    if not _inside(root, resolved):
        raise ProjectionError(f"projection path escapes Business Map root: {candidate}")
    return resolved


def _read_inputs(kb_root: Path, config_file: Path | None = None) -> dict[str, Any]:
    if not kb_root.is_dir():
        raise ProjectionError(f"Business Map root is missing: {kb_root}")
    kb_root = kb_root.resolve(strict=True)
    config_file = config_file or kb_root / "kb-config.yml"
    config_file = _safe_path(kb_root, config_file)
    if not config_file.is_file():
        raise ProjectionError(f"Business Map config is missing: {config_file}")
    config = load_config(kb_root, config_file)
    logical_paths = {
        "source_registry": config_path(kb_root, config, "source_registry_path", "sources/source-registry.yml"),
        "claim_map": config_path(kb_root, config, "claim_map_path", "graph/claim-source-map.jsonl"),
        "ontology": config_path(kb_root, config, "ontology_path", "graph/ontology.yml"),
        "nodes": config_path(kb_root, config, "nodes_path", "graph/nodes.jsonl"),
        "edges": config_path(kb_root, config, "edges_path", "graph/edges.jsonl"),
        "manifest": config_path(kb_root, config, "graph_manifest_path", "graph/graph-manifest.json"),
    }
    conflict_path = _safe_path(kb_root, config_path(kb_root, config, "conflict_log_path", "index/conflicts.md"))
    paths: dict[str, Path] = {}
    for name, path in logical_paths.items():
        safe = _safe_path(kb_root, path)
        if not safe.is_file():
            raise ProjectionError(f"canonical {name} file is missing: {safe}")
        paths[name] = safe
    paths["conflicts"] = conflict_path

    nodes, node_errors = load_jsonl(paths["nodes"])
    edges, edge_errors = load_jsonl(paths["edges"])
    claims, claim_errors = load_jsonl(paths["claim_map"])
    sources, source_errors = sources_from_registry(paths["source_registry"])
    conflicts, conflict_errors = extract_json_from_markdown(conflict_path) if conflict_path.is_file() else ([], [])
    errors = [*node_errors, *edge_errors, *claim_errors, *source_errors, *conflict_errors]
    if errors:
        raise ProjectionError("invalid Business Map input: " + "; ".join(errors))
    ontology = load_structured(paths["ontology"])
    manifest = load_structured(paths["manifest"])
    if not isinstance(ontology, dict) or not isinstance(manifest, dict):
        raise ProjectionError("ontology and graph manifest must be objects")

    projection_config = config.get("context_projection", {})
    if projection_config in (None, ""):
        projection_config = {}
    if not isinstance(projection_config, dict):
        raise ProjectionError("context_projection config must be an object")
    target = config.get("target_kb", {}) if isinstance(config, dict) else {}
    output_value = target.get("context_projection_path") if isinstance(target, dict) else None
    output_path = _safe_path(kb_root, kb_root / _text(output_value or DEFAULT_OUTPUT))
    relative_paths = {
        name: path.relative_to(kb_root).as_posix() for name, path in paths.items()
    }
    snapshot = {
        "logical_paths": relative_paths,
        "projection_config": projection_config,
        "ontology": ontology,
        "nodes": nodes,
        "edges": edges,
        "claims": claims,
        "sources": sources,
        "manifest": manifest,
        "conflicts": conflicts,
    }
    return {
        "kb_root": kb_root,
        "config": config,
        "projection_config": projection_config,
        "paths": paths,
        "relative_paths": relative_paths,
        "output_path": output_path,
        "nodes": nodes,
        "edges": edges,
        "claims": claims,
        "sources": sources,
        "ontology": ontology,
        "manifest": manifest,
        "conflicts": conflicts,
        "source_digest": _digest(snapshot),
        "manifest_digest": _digest(manifest),
    }


def _closed_refs(
    record: Mapping[str, Any], source_ids: set[str], claim_ids: set[str], *, required: bool
) -> bool:
    sources = _strings(record.get("source_ids"))
    claims = _strings(record.get("claim_ids"))
    if required and (not sources or not claims):
        return False
    return set(sources) <= source_ids and set(claims) <= claim_ids


def _max_items(config: Mapping[str, Any], key: str, default: int) -> int:
    raw = config.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ProjectionError(f"context_projection.{key} must be an integer") from exc
    if not 1 <= value <= 100:
        raise ProjectionError(f"context_projection.{key} must be between 1 and 100")
    return value


def _alias_rows(node: Mapping[str, Any]) -> list[dict[str, Any]]:
    identity = node.get("business_identity")
    identity = identity if isinstance(identity, Mapping) else {}
    raw_aliases = identity.get("aliases")
    if raw_aliases is None:
        raw_aliases = node.get("aliases", [])
    if not isinstance(raw_aliases, list):
        raise ProjectionError(f"{_text(node.get('id'))}: aliases must be a list")
    return [dict(item) for item in raw_aliases if isinstance(item, Mapping)]


def build_projection_model(inputs: Mapping[str, Any]) -> dict[str, Any]:
    config = inputs["projection_config"]
    if config.get("enabled") is False:
        return {"entities": [], "aliases": [], "avoid": [], "relationships": [], "ambiguities": []}
    source_ids: set[str] = set()
    fact_source_ids: set[str] = set()
    seen_source_ids: set[str] = set()
    for source in inputs["sources"]:
        source_id = _text(source.get("source_id"))
        if not source_id or source_id in seen_source_ids:
            raise ProjectionError(f"missing or duplicate source_id: {source_id!r}")
        seen_source_ids.add(source_id)
        if (
            _text(source.get("review_status")) == "reviewed"
            and _text(source.get("fetch_status")) not in {"failed", "partial", "unknown"}
        ):
            source_ids.add(source_id)
            if _text(source.get("evidence_level")) in FACT_SOURCE_EVIDENCE:
                fact_source_ids.add(source_id)
    fact_claim_ids: set[str] = set()
    ambiguity_claim_ids: set[str] = set()
    claims_by_id: dict[str, dict[str, Any]] = {}
    seen_claim_ids: set[str] = set()
    for claim in inputs["claims"]:
        claim_id = _text(claim.get("claim_id"))
        if not claim_id or claim_id in seen_claim_ids:
            raise ProjectionError(f"missing or duplicate claim_id: {claim_id!r}")
        seen_claim_ids.add(claim_id)
        claims_by_id[claim_id] = claim
        claim_sources = _strings(claim.get("source_ids"))
        if (
            _text(claim.get("review_status")) in {"reviewed", "conflict"}
            and claim_sources
            and set(claim_sources) <= source_ids
        ):
            ambiguity_claim_ids.add(claim_id)
        if (
            _text(claim.get("review_status")) == "reviewed"
            and _text(claim.get("knowledge_status") or "current") == "current"
            and claim_sources
            and set(claim_sources) <= fact_source_ids
        ):
            fact_claim_ids.add(claim_id)
    node_types = {_text(item) for item in inputs["ontology"].get("node_types", [])}
    edge_types = {_text(item) for item in inputs["ontology"].get("edge_types", [])}
    nodes_by_id: dict[str, dict[str, Any]] = {}
    for node in inputs["nodes"]:
        node_id = _text(node.get("id") or node.get("node_id"))
        if not node_id or node_id in nodes_by_id:
            raise ProjectionError(f"missing or duplicate node id: {node_id!r}")
        nodes_by_id[node_id] = node

    requested = _strings(config.get("core_entity_ids"))
    if requested:
        missing = sorted(set(requested) - set(nodes_by_id))
        if missing:
            raise ProjectionError(f"unknown context_projection.core_entity_ids: {missing}")
        selected_ids = requested
    else:
        selected_ids = sorted(
            node_id
            for node_id, node in nodes_by_id.items()
            if _text(node.get("context_priority")).casefold() == "core"
            or _text(node.get("priority")).casefold() in {"critical", "high"}
        )
    selected_ids = selected_ids[: _max_items(config, "max_entities", 24)]

    entities: list[dict[str, Any]] = []
    selected: dict[str, dict[str, Any]] = {}
    for node_id in selected_ids:
        node = nodes_by_id[node_id]
        node_type = _text(node.get("type"))
        review = _text(node.get("review_status"))
        evidence = _text(node.get("evidence_status") or node.get("evidence_level"))
        if node_type not in node_types or node_type.casefold() in EXCLUDED_NODE_TYPES:
            raise ProjectionError(f"{node_id}: selected core entity has invalid type {node_type!r}")
        if review != "reviewed" or evidence not in VERIFIED_EVIDENCE:
            raise ProjectionError(f"{node_id}: selected core entity is not reviewed verified business truth")
        if not _closed_refs(node, fact_source_ids, fact_claim_ids, required=True):
            raise ProjectionError(f"{node_id}: selected core entity lacks closed source/claim refs")
        label = _text(node.get("label") or node.get("name"))
        if not label:
            raise ProjectionError(f"{node_id}: selected core entity lacks a label")
        identity = node.get("business_identity")
        identity = identity if isinstance(identity, Mapping) else {}
        canonical_key = _text(identity.get("canonical_key"))
        glossary = node.get("context_glossary")
        glossary = glossary if isinstance(glossary, Mapping) else {}
        definition = _text(glossary.get("short_definition"))
        definition_claim = _text(glossary.get("claim_id"))
        if definition:
            if len(definition) > MAX_SHORT_DEFINITION:
                raise ProjectionError(f"{node_id}: context short_definition exceeds {MAX_SHORT_DEFINITION} characters")
            claim = claims_by_id.get(definition_claim, {})
            if (
                definition_claim not in fact_claim_ids
                or definition_claim not in _strings(node.get("claim_ids"))
                or _text(claim.get("review_status")) != "reviewed"
            ):
                raise ProjectionError(f"{node_id}: context short_definition lacks reviewed closed claim")
        row = {
            "id": node_id,
            "type": node_type,
            "label": label,
            "canonical_key": canonical_key,
            "preferred_term": _text(glossary.get("preferred_term") or label),
            "short_definition": definition,
            "definition_claim_id": definition_claim,
            "source_ids": _strings(node.get("source_ids")),
            "claim_ids": _strings(node.get("claim_ids")),
        }
        entities.append(row)
        selected[node_id] = node
    entities.sort(key=lambda item: (item["label"].casefold(), item["id"]))

    aliases: list[dict[str, Any]] = []
    ambiguity_aliases: list[dict[str, Any]] = []
    avoid: list[dict[str, Any]] = []
    for entity in entities:
        for alias in _alias_rows(selected[entity["id"]]):
            value = _text(alias.get("value"))
            status = _text(alias.get("review_status"))
            allowed_claim_ids = ambiguity_claim_ids if status == "conflict" else fact_claim_ids
            if not value or not _closed_refs(alias, source_ids, allowed_claim_ids, required=True):
                continue
            row = {
                "value": value,
                "entity_id": entity["id"],
                "entity_label": entity["label"],
                "kind": _text(alias.get("kind") or "business_term"),
                "valid_from": _text(alias.get("valid_from")),
                "valid_to": _text(alias.get("valid_to")),
                "source_ids": _strings(alias.get("source_ids")),
                "claim_ids": _strings(alias.get("claim_ids")),
            }
            if status == "deprecated":
                avoid.append(row)
            elif status == "reviewed":
                aliases.append(row)
            elif status == "conflict":
                ambiguity_aliases.append(row)
    alias_key = lambda item: (item["value"].casefold(), item["entity_label"].casefold(), item["entity_id"])
    aliases.sort(key=alias_key)
    avoid.sort(key=alias_key)

    valid_edges: list[dict[str, Any]] = []
    conflict_edges: list[dict[str, Any]] = []
    for index, edge in enumerate(inputs["edges"], 1):
        source = _text(edge.get("source") or edge.get("source_id") or edge.get("from"))
        target = _text(edge.get("target") or edge.get("target_id") or edge.get("to"))
        edge_type = _text(edge.get("type") or edge.get("relation"))
        if source not in selected or target not in selected:
            continue
        allowed_claim_ids = ambiguity_claim_ids if edge_type == "identity_conflict" else fact_claim_ids
        allowed_source_ids = source_ids if edge_type == "identity_conflict" else fact_source_ids
        if edge_type not in edge_types or not _closed_refs(edge, allowed_source_ids, allowed_claim_ids, required=True):
            continue
        status = _text(edge.get("review_status"))
        row = {
            "id": _text(edge.get("id") or f"edge-{index:05d}"),
            "source": source,
            "target": target,
            "type": edge_type,
            "source_label": next(item["label"] for item in entities if item["id"] == source),
            "target_label": next(item["label"] for item in entities if item["id"] == target),
            "source_ids": _strings(edge.get("source_ids")),
            "claim_ids": _strings(edge.get("claim_ids")),
        }
        if edge_type == "identity_conflict" and status in {"reviewed", "conflict"}:
            conflict_edges.append(row)
        elif status == "reviewed":
            valid_edges.append(row)
    edge_key = lambda item: (item["source_label"].casefold(), item["type"], item["target_label"].casefold(), item["id"])
    valid_edges.sort(key=edge_key)
    identity_edges = list(valid_edges)
    valid_edges = valid_edges[: _max_items(config, "max_relationships", 32)]
    conflict_edges.sort(key=edge_key)

    parent = {entity["id"]: entity["id"] for entity in entities}

    def find(item: str) -> str:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(left: str, right: str) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            first, second = sorted((left_root, right_root))
            parent[second] = first

    for edge in identity_edges:
        if edge["type"] == "same_as":
            union(edge["source"], edge["target"])

    ambiguities: list[dict[str, Any]] = []
    for conflict in inputs.get("conflicts", []):
        entity_ids = _strings(conflict.get("entity_ids") or conflict.get("subject_entity_ids"))
        if not entity_ids:
            subject = _text(conflict.get("subject")).casefold()
            entity_ids = sorted(entity["id"] for entity in entities if subject in {_text(entity["id"]).casefold(), _text(entity["label"]).casefold(), _text(entity.get("canonical_key")).casefold()})
        if conflict.get("status", "open") == "closed" or not entity_ids or not set(entity_ids) <= set(selected):
            continue
        conflict_type = _text(conflict.get("conflict_type") or "claim_value")
        if conflict_type == "alias":
            if len(set(entity_ids)) < 2 or not _closed_refs(conflict, source_ids, ambiguity_claim_ids, required=True):
                continue
            ambiguities.append({
                "kind": "alias_conflict", "conflict_id": _text(conflict.get("conflict_id")),
                "term": (_strings(conflict.get("values")) or [_text(conflict.get("subject"))])[0],
                "entity_ids": entity_ids,
                "entity_labels": sorted((next(item["label"] for item in entities if item["id"] == entity_id) for entity_id in entity_ids), key=str.casefold),
            })
            continue
        if conflict_type == "entity_identity":
            if len(set(entity_ids)) < 2 or not _closed_refs(conflict, source_ids, ambiguity_claim_ids, required=True):
                continue
            ambiguities.append({
                "kind": "identity_conflict", "conflict_id": _text(conflict.get("conflict_id")),
                "id": _text(conflict.get("conflict_id")),
                "source": entity_ids[0], "target": entity_ids[-1],
                "source_label": next(item["label"] for item in entities if item["id"] == entity_ids[0]),
                "target_label": next(item["label"] for item in entities if item["id"] == entity_ids[-1]),
                "type": "identity_conflict", "claim_ids": _strings(conflict.get("claim_ids")),
                "source_ids": _strings(conflict.get("source_ids")),
            })
            continue
        if conflict_type != "claim_value":
            continue
        claim_refs = _strings(conflict.get("claim_ids") or conflict.get("existing_claim_ids"))
        candidate_claim = _text(conflict.get("candidate_claim_id"))
        if candidate_claim:
            claim_refs.append(candidate_claim)
        claim_refs = sorted(set(claim_refs))
        if not claim_refs or not set(claim_refs) <= (ambiguity_claim_ids | fact_claim_ids) or not set(claim_refs).intersection(ambiguity_claim_ids):
            continue
        ambiguities.append({
            "kind": "claim_value_conflict",
            "conflict_id": _text(conflict.get("conflict_id")),
            "entity_ids": entity_ids,
            "entity_labels": sorted((next(item["label"] for item in entities if item["id"] == entity_id) for entity_id in entity_ids), key=str.casefold),
            "predicate": _text(conflict.get("predicate")),
            "values": _strings(conflict.get("values")),
        })
    ambiguities.sort(
        key=lambda item: (
            item["kind"], _text(item.get("term")).casefold(), _text(item.get("source")), _text(item.get("target"))
        )
    )
    return {
        "entities": entities,
        "aliases": aliases,
        "avoid": avoid,
        "relationships": valid_edges,
        "ambiguities": ambiguities,
    }


def _inline(value: Any) -> str:
    return " ".join(_text(value).split()).replace("`", "ʼ")


def _interval(row: Mapping[str, Any]) -> str:
    start, end = _text(row.get("valid_from")), _text(row.get("valid_to"))
    if not start and not end:
        return ""
    return f"; valid {_inline(start or 'open')}..{_inline(end or 'open')}"


def render_projection(inputs: Mapping[str, Any], model: Mapping[str, Any]) -> str:
    manifest = inputs["manifest"]
    manifest_version = _text(
        manifest.get("schema_version") or manifest.get("version") or manifest.get("bootstrap_version") or "unknown"
    )
    lines = [
        "<!-- GENERATED PROJECTION. DO NOT EDIT.",
        "SOURCE OF TRUTH: Business Map",
        f"owner: {OWNER}",
        f"projection_schema: {SCHEMA_VERSION}",
        f"source_manifest: {inputs['relative_paths']['manifest']}",
        f"source_manifest_version: {manifest_version}",
        f"source_manifest_digest: {inputs['manifest_digest']}",
        f"source_digest: {inputs['source_digest']}",
        "-->",
        "",
        "# Domain Vocabulary",
        "",
    ]
    for entity in model["entities"]:
        suffix = f"; key `{_inline(entity['canonical_key'])}`" if entity["canonical_key"] else ""
        definition = (
            f" — {_inline(entity['short_definition'])} (`{_inline(entity['definition_claim_id'])}`)"
            if entity["short_definition"] else ""
        )
        lines.append(f"- `{_inline(entity['preferred_term'])}`{definition}; type `{_inline(entity['type'])}`{suffix}")
    lines.extend(["", "# Avoid / Aliases", ""])
    for alias in model["aliases"]:
        lines.append(
            f"- `{_inline(alias['value'])}` → `{_inline(alias['entity_label'])}`"
            f" (`{_inline(alias['entity_id'])}`{_interval(alias)})"
        )
    for alias in model["avoid"]:
        lines.append(
            f"- Avoid `{_inline(alias['value'])}`; use `{_inline(alias['entity_label'])}`"
            f" (`{_inline(alias['entity_id'])}`{_interval(alias)})"
        )
    lines.extend(["", "# Core Entities", ""])
    for entity in model["entities"]:
        lines.append(
            f"- `{_inline(entity['id'])}`: `{_inline(entity['label'])}` (`{_inline(entity['type'])}`)"
        )
    lines.extend(["", "# Core Relationships", ""])
    for edge in model["relationships"]:
        lines.append(
            f"- `{_inline(edge['source_label'])}` —`{_inline(edge['type'])}`→ "
            f"`{_inline(edge['target_label'])}` (`{_inline(edge['id'])}`)"
        )
    lines.extend(["", "# Important Ambiguities", ""])
    for item in model["ambiguities"]:
        if item["kind"] == "alias_conflict":
            targets = ", ".join(f"`{_inline(value)}`" for value in item["entity_labels"])
            lines.append(f"- `{_inline(item['term'])}` maps to multiple canonical entities: {targets}.")
        else:
            if item["kind"] == "identity_conflict":
                lines.append(
                    f"- Identity conflict: `{_inline(item['source_label'])}` ↔ "
                    f"`{_inline(item['target_label'])}` (`{_inline(item['id'])}`)."
                )
            else:
                targets = " ↔ ".join(f"`{_inline(value)}`" for value in item["entity_labels"])
                values = " vs ".join(_inline(value) for value in item.get("values", []))
                detail = f".{_inline(item.get('predicate'))} has unresolved conflicting values: {values}" if item.get("predicate") and values else " has unresolved conflicting knowledge"
                lines.append(f"- {targets}{detail} (`{_inline(item['conflict_id'])}`).")
    lines.extend(["", "# Pointers", ""])
    for label, key in (
        ("Ontology", "ontology"),
        ("Entities", "nodes"),
        ("Relationships", "edges"),
        ("Claims", "claim_map"),
        ("Sources", "source_registry"),
        ("Conflicts", "conflicts"),
        ("Graph manifest", "manifest"),
    ):
        lines.append(f"- {label}: `{inputs['relative_paths'][key]}`")
    return "\n".join(lines) + "\n"


def _owned(text: str) -> bool:
    return "GENERATED PROJECTION. DO NOT EDIT." in text and f"owner: {OWNER}" in text


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def generate(kb_root: Path, config_file: Path | None = None) -> dict[str, Any]:
    inputs = _read_inputs(kb_root, config_file)
    model = build_projection_model(inputs)
    output = inputs["output_path"]
    if not model["entities"]:
        removed = False
        if output.exists():
            existing = output.read_text(encoding="utf-8")
            if not _owned(existing):
                raise ProjectionError(f"refusing to remove unowned projection: {output}")
            output.unlink()
            removed = True
        return {
            "status": "passed",
            "action": "generate",
            "projection_written": False,
            "empty_business_context": True,
            "removed_stale_projection": removed,
            "output": str(output),
        }
    expected = render_projection(inputs, model)
    if output.exists() and not _owned(output.read_text(encoding="utf-8")):
        raise ProjectionError(f"refusing to overwrite unowned projection: {output}")
    _atomic_write(output, expected)
    return {
        "status": "passed",
        "action": "generate",
        "projection_written": True,
        "output": str(output),
        "source_digest": inputs["source_digest"],
        "entity_count": len(model["entities"]),
        "relationship_count": len(model["relationships"]),
        "alias_count": len(model["aliases"]) + len(model["avoid"]),
        "ambiguity_count": len(model["ambiguities"]),
    }


def check(kb_root: Path, config_file: Path | None = None) -> dict[str, Any]:
    inputs = _read_inputs(kb_root, config_file)
    model = build_projection_model(inputs)
    output = inputs["output_path"]
    if not model["entities"]:
        if output.exists():
            return {
                "status": "failed",
                "action": "check",
                "reason": "empty_map_has_projection",
                "output": str(output),
            }
        return {
            "status": "passed",
            "action": "check",
            "projection_exists": False,
            "empty_business_context": True,
            "output": str(output),
        }
    if not output.is_file():
        return {
            "status": "failed",
            "action": "check",
            "reason": "projection_missing",
            "output": str(output),
        }
    actual = output.read_text(encoding="utf-8")
    expected = render_projection(inputs, model)
    if actual == expected:
        return {
            "status": "passed",
            "action": "check",
            "projection_exists": True,
            "stale": False,
            "output": str(output),
            "source_digest": inputs["source_digest"],
        }
    found = SOURCE_HASH_PATTERN.search(actual)
    reason = (
        "stale_source"
        if not found or found.group(1) != inputs["source_digest"]
        else "manual_or_generator_drift"
    )
    return {
        "status": "failed",
        "action": "check",
        "reason": reason,
        "stale": reason == "stale_source",
        "output": str(output),
        "expected_source_digest": inputs["source_digest"],
        "actual_source_digest": found.group(1) if found else None,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate or check Business Map agent context")
    parser.add_argument("action", choices=("generate", "check"))
    parser.add_argument("--kb-root", required=True)
    parser.add_argument("--config")
    parser.add_argument("--format", choices=("json",), default="json")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        result = (generate if args.action == "generate" else check)(
            Path(args.kb_root), Path(args.config) if args.config else None
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"status": "blocked", "action": args.action, "errors": [str(exc)]}
    print(stable_json(result), end="")
    return 0 if result.get("status") == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
