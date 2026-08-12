#!/usr/bin/env python3
"""Deterministic Candidate → Admission → Canonical Knowledge lifecycle.

The strong model extracts and synthesizes knowledge.  This module only owns
identity, provenance closure, admission, conflict/freshness transitions and
generated projection manifests.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import ctypes
import tempfile
import shutil
from collections import Counter
from contextlib import contextmanager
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


PACK_SCHEMA_V1 = "wuyong-business-map/knowledge-candidate-pack/v1"
PACK_SCHEMA_V2 = "wuyong-business-map/knowledge-candidate-pack/v2"
CURRENT_PACK_SCHEMA = PACK_SCHEMA_V2
# Compatibility export used by existing producers. It always means the current
# new-admission contract, never "accept every historical schema".
PACK_SCHEMA = CURRENT_PACK_SCHEMA
DECISION_SCHEMA = "wuyong-business-map/knowledge-admission-decision/v1"
TRANSACTION_SCHEMA = "wuyong-business-map/admission-transaction/v1"
PAGE_MANIFEST_SCHEMA = "wuyong-business-map/knowledge-page-manifest/v1"
PAGE_OWNER = "wuyong-business-map"
PAGE_INDEX_MARKER = "<!-- GENERATED PROJECTION. SOURCE OF TRUTH: Business Map -->"
ORIGINS = {
    "explicit_build", "explicit_maintain", "task_observation", "user_input",
    "internal_document", "public_source", "code_map", "runtime_observation",
    "business_knowledge",
}
ACTIONS = {"add", "update", "supersede", "conflict", "reject", "defer"}
ACTION_MATRIX = {
    "source": {"add", "update", "supersede", "reject", "defer"},
    "claim": {"add", "update", "supersede", "conflict", "reject", "defer"},
    "entity": {"add", "update", "conflict", "reject", "defer"},
    "relationship": {"add", "update", "conflict", "reject", "defer"},
    "verification_gap": {"add", "update", "supersede", "conflict", "reject", "defer"},
    "knowledge_page": {"add", "update", "reject", "defer"},
}
DECISIONS = {"ADMIT", "SUPERSEDE", "CONFLICT", "REVIEW_REQUIRED", "REJECT"}
SAFE_EVIDENCE = {
    "official", "official_public_page", "official_public_marketing", "primary",
    "business_verified", "hardware_verified", "runtime_verified", "internal_claim",
}
COVERAGE_DIMENSIONS = (
    "identity", "definition", "purpose", "relationships", "business_rules",
    "workflow", "inputs_outputs", "constraints", "verification", "source_coverage",
)
MAX_SHORT_DEFINITION = 160
SAFE_ARTIFACT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
PACK_SCHEMA_V1_PATH = Path(__file__).resolve().parent.parent / "templates/knowledge-candidate-pack-v1.schema.json"
PACK_SCHEMA_V2_PATH = Path(__file__).resolve().parent.parent / "templates/knowledge-candidate-pack.schema.json"


class LifecycleError(ValueError):
    """A deterministic lifecycle contract was violated."""


def _text(value: Any) -> str:
    return str(value or "").strip()


def _list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted({_text(item) for item in value if _text(item)})


def _canonical(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _canonical(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, list):
        rows = [_canonical(item) for item in value]
        return sorted(rows, key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return value


def digest(value: Any) -> str:
    raw = json.dumps(_canonical(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def stable_id(prefix: str, *parts: Any) -> str:
    material = "\x1f".join(" ".join(_text(item).casefold().split()) for item in parts)
    return f"{prefix}-{hashlib.sha256(material.encode()).hexdigest()[:16]}"


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_if_changed(path: Path, content: str) -> bool:
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return False
    _atomic_write(path, content)
    return True


def _jsonl(rows: Iterable[Mapping[str, Any]]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)


def _yaml_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return json.dumps(str(value), ensure_ascii=False)


def _sources_yaml(rows: Iterable[Mapping[str, Any]]) -> str:
    ordered = sorted(rows, key=lambda item: _text(item.get("source_id")))
    if not ordered:
        return "sources: []\n"
    lines = ["sources:"]
    for row in ordered:
        for index, key in enumerate(sorted(row)):
            lines.append(f"  {'- ' if index == 0 else '  '}{key}: {_yaml_scalar(row[key])}")
    return "\n".join(lines) + "\n"


def _yaml_lines(value: Any, indent: int = 0) -> list[str]:
    prefix = " " * indent
    if isinstance(value, Mapping):
        lines: list[str] = []
        for key in sorted(value, key=str):
            child = value[key]
            if isinstance(child, (Mapping, list)) and child:
                lines.append(f"{prefix}{key}:")
                lines.extend(_yaml_lines(child, indent + 2))
            else:
                lines.append(f"{prefix}{key}: {_yaml_scalar(child)}")
        return lines
    if isinstance(value, list):
        lines = []
        for child in value:
            if isinstance(child, Mapping):
                rendered = _yaml_lines(child, indent + 2)
                if rendered:
                    lines.append(f"{prefix}- {rendered[0].lstrip()}")
                    lines.extend(rendered[1:])
            else:
                lines.append(f"{prefix}- {_yaml_scalar(child)}")
        return lines
    return [f"{prefix}{_yaml_scalar(value)}"]


def _safe_kb_path(kb_root: Path, path: Path) -> Path:
    root = kb_root.resolve(strict=True)
    candidate = path if path.is_absolute() else root / path
    # resolve(strict=False) normalizes platform aliases such as macOS /var ->
    # /private/var while still allowing not-yet-created transaction paths.
    absolute = candidate.resolve(strict=False)
    try:
        relative = absolute.relative_to(root)
    except ValueError as exc:
        raise LifecycleError(f"lifecycle path escapes Business Map root: {path}") from exc
    current = root
    for part in relative.parts:
        current = current / part
        if current.exists() and current.is_symlink():
            raise LifecycleError(f"lifecycle path contains symlink: {current}")
    return absolute


def _paths(kb_root: Path) -> dict[str, Path]:
    if kb_root.is_symlink():
        raise LifecycleError(f"Business Map root must not be a symlink: {kb_root}")
    config = load_config(kb_root)
    paths = {
        "sources": config_path(kb_root, config, "source_registry_path", "sources/source-registry.yml"),
        "claims": config_path(kb_root, config, "claim_map_path", "graph/claim-source-map.jsonl"),
        "ontology": config_path(kb_root, config, "ontology_path", "graph/ontology.yml"),
        "nodes": config_path(kb_root, config, "nodes_path", "graph/nodes.jsonl"),
        "edges": config_path(kb_root, config, "edges_path", "graph/edges.jsonl"),
        "manifest": config_path(kb_root, config, "graph_manifest_path", "graph/graph-manifest.json"),
        "gaps": config_path(kb_root, config, "verification_gap_index_path", "index/verification-gaps.md"),
        "conflicts": config_path(kb_root, config, "conflict_log_path", "index/conflicts.md"),
        "candidates": config_path(kb_root, config, "candidate_root_path", "admission/candidates"),
        "decisions": config_path(kb_root, config, "admission_decision_root_path", "admission/decisions"),
        "transactions": config_path(kb_root, config, "admission_transaction_root_path", "admission/transactions"),
        "pages": config_path(kb_root, config, "knowledge_page_root_path", "projections/knowledge-pages"),
        "page_manifest": config_path(kb_root, config, "knowledge_page_manifest_path", "projections/knowledge-pages/manifest.json"),
        "coverage": config_path(kb_root, config, "knowledge_coverage_path", "index/knowledge-coverage.json"),
        "page_index": config_path(kb_root, config, "knowledge_page_index_path", "index/knowledge-pages.md"),
    }
    return {key: _safe_kb_path(kb_root, value) for key, value in paths.items()}


def _load_state(kb_root: Path) -> dict[str, Any]:
    paths = _paths(kb_root)
    sources, source_errors = sources_from_registry(paths["sources"])
    claims, claim_errors = load_jsonl(paths["claims"])
    nodes, node_errors = load_jsonl(paths["nodes"])
    edges, edge_errors = load_jsonl(paths["edges"])
    gaps, gap_errors = extract_json_from_markdown(paths["gaps"])
    errors = source_errors + claim_errors + node_errors + edge_errors + gap_errors
    if errors:
        raise LifecycleError("invalid canonical Business Map: " + "; ".join(errors))
    ontology = load_structured(paths["ontology"])
    if not isinstance(ontology, Mapping):
        raise LifecycleError("canonical Business Map ontology must be an object")

    def require_unique(rows: Iterable[Mapping[str, Any]], label: str, key) -> None:
        seen: dict[Any, int] = {}
        for index, row in enumerate(rows, 1):
            identity = key(row)
            if not identity or identity in seen:
                prior = seen.get(identity)
                detail = f"duplicate with row {prior}" if prior else "missing"
                raise LifecycleError(f"canonical {label} identity {identity!r} is {detail} at row {index}")
            seen[identity] = index

    require_unique(sources, "source", lambda row: _text(row.get("source_id")))
    require_unique(sources, "source provenance", _source_identity)
    require_unique(claims, "claim", lambda row: _text(row.get("claim_id")))
    require_unique(nodes, "entity", lambda row: _text(row.get("id") or row.get("node_id")))
    require_unique(
        (
            row for row in nodes
            if isinstance(row.get("business_identity"), Mapping)
            and _text(row["business_identity"].get("canonical_key"))
        ),
        "canonical entity",
        lambda row: (
            _text(row.get("namespace") or row["business_identity"].get("namespace")),
            _text(row.get("type")),
            _text(row["business_identity"].get("canonical_key")),
        ),
    )
    require_unique(edges, "relationship", lambda row: _text(row.get("id")))
    require_unique(
        edges,
        "relationship semantic",
        lambda row: (
            _text(row.get("source")), _text(row.get("type")), _text(row.get("target"))
        ),
    )
    require_unique(gaps, "gap", lambda row: _text(row.get("gap_id")))
    return {"kb_root": kb_root, "paths": paths, "config": load_config(kb_root), "sources": sources, "claims": claims, "nodes": nodes, "edges": edges, "gaps": gaps, "ontology": ontology, "ontology_changed": False}


def _schema_errors(value: Any, schema: Mapping[str, Any], root: Mapping[str, Any], path: str = "$", *, in_choice: bool = False) -> list[str]:
    if "$ref" in schema:
        target: Any = root
        for part in str(schema["$ref"]).removeprefix("#/").split("/"):
            target = target[part]
        return _schema_errors(value, target, root, path, in_choice=in_choice)
    if "const" in schema and value != schema["const"]:
        return [f"{path}: must equal {schema['const']!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: value is not in enum"]
    expected = schema.get("type")
    expected_types = expected if isinstance(expected, list) else [expected] if expected else []
    type_ok = not expected_types or any({"object": isinstance(value, Mapping), "array": isinstance(value, list), "string": isinstance(value, str), "integer": isinstance(value, int) and not isinstance(value, bool), "boolean": isinstance(value, bool)}.get(item, value is None if item == "null" else False) for item in expected_types)
    if not type_ok:
        return [f"{path}: invalid type"]
    errors: list[str] = []
    if isinstance(value, str):
        if len(value) < int(schema.get("minLength", 0)): errors.append(f"{path}: string is too short")
        if schema.get("maxLength") is not None and len(value) > int(schema["maxLength"]): errors.append(f"{path}: string is too long")
        if schema.get("pattern") and not re.fullmatch(str(schema["pattern"]), value): errors.append(f"{path}: string does not match pattern")
    if isinstance(value, list):
        if schema.get("uniqueItems") and len({json.dumps(_canonical(item), ensure_ascii=False, sort_keys=True) for item in value}) != len(value): errors.append(f"{path}: duplicate items")
        if isinstance(schema.get("items"), Mapping):
            for index, item in enumerate(value): errors.extend(_schema_errors(item, schema["items"], root, f"{path}[{index}]"))
    if isinstance(value, Mapping):
        for required in schema.get("required", []):
            if required not in value: errors.append(f"{path}: missing {required}")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in set(value) - set(properties): errors.append(f"{path}: unsupported field {key}")
        for key, child in properties.items():
            if key in value: errors.extend(_schema_errors(value[key], child, root, f"{path}.{key}"))
        additional = schema.get("additionalProperties")
        if isinstance(additional, Mapping):
            for key in set(value) - set(properties): errors.extend(_schema_errors(value[key], additional, root, f"{path}.{key}"))
    for choice_key in ("anyOf", "oneOf"):
        if choice_key in schema:
            matches = sum(not _schema_errors(value, option, root, path, in_choice=True) for option in schema[choice_key])
            if (choice_key == "anyOf" and matches == 0) or (choice_key == "oneOf" and matches != 1): errors.append(f"{path}: {choice_key} contract failed")
    for rule in schema.get("allOf", []):
        condition = rule.get("if")
        if not condition or not _schema_errors(value, condition, root, path, in_choice=True):
            if isinstance(rule.get("then"), Mapping): errors.extend(_schema_errors(value, rule["then"], root, path))
    return [] if in_choice and not errors else errors


def validate_pack_v2(pack: Mapping[str, Any]) -> list[str]:
    schema = json.loads(PACK_SCHEMA_V2_PATH.read_text(encoding="utf-8"))
    errors: list[str] = _schema_errors(pack, schema, schema)
    required = (
        "candidate_pack_id", "schema_version", "producer", "created_at", "scope",
        "source_digest", "origin", "sources", "claims", "entity_candidates",
        "relationship_candidates", "verification_gap_candidates", "conflict_candidates",
        "proposed_actions", "target_binding",
    )
    allowed = set(required) | {"knowledge_page_candidates", "ontology_updates", "source_business_map_identity"}
    for key in sorted(set(pack) - allowed):
        errors.append(f"candidate pack has unsupported field {key}")
    for key in required:
        if key not in pack:
            errors.append(f"candidate pack missing {key}")
    if pack.get("schema_version") != PACK_SCHEMA_V2:
        errors.append(f"schema_version must be {PACK_SCHEMA_V2}")
    if pack.get("origin") not in ORIGINS:
        errors.append(f"invalid origin: {pack.get('origin')!r}")
    binding = pack.get("target_binding")
    if not isinstance(binding, Mapping):
        errors.append("target_binding must be an object")
    else:
        mode = binding.get("target_mode")
        if mode not in {"bound", "portable"}:
            errors.append("target_binding.target_mode must be bound or portable")
        if mode == "bound" and not _text(binding.get("target_kb_identity")):
            errors.append("bound target_binding requires target_kb_identity")
        if mode == "portable" and not (_text(binding.get("namespace")) or _text(binding.get("domain"))):
            errors.append("portable target_binding requires namespace or domain")
    if not _text(pack.get("producer")):
        errors.append("producer must be non-empty")
    if not _text(pack.get("created_at")):
        errors.append("created_at must be non-empty")
    if not isinstance(pack.get("scope"), (str, Mapping)):
        errors.append("scope must be a string or object")
    if not _text(pack.get("candidate_pack_id")):
        errors.append("candidate_pack_id must be non-empty")
    elif not SAFE_ARTIFACT_ID.fullmatch(_text(pack.get("candidate_pack_id"))):
        errors.append("candidate_pack_id is not a safe artifact identifier")
    source_digest = _text(pack.get("source_digest"))
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", source_digest):
        errors.append("source_digest must be sha256:<64 hex>")
    elif isinstance(pack.get("sources"), list) and source_digest != digest(pack["sources"]):
        errors.append("source_digest does not match canonical Candidate Pack sources")
    for key in ("sources", "claims", "entity_candidates", "relationship_candidates", "verification_gap_candidates", "conflict_candidates", "proposed_actions", "knowledge_page_candidates"):
        if key == "knowledge_page_candidates" and key not in pack:
            continue
        if not isinstance(pack.get(key), list):
            errors.append(f"{key} must be an array")
        elif any(not isinstance(item, Mapping) for item in pack[key]):
            errors.append(f"{key} items must be objects")
    for item in pack.get("proposed_actions", []):
        record_type = _text(item.get("record_type")) if isinstance(item, Mapping) else ""
        action = item.get("action") if isinstance(item, Mapping) else None
        if record_type not in ACTION_MATRIX or action not in ACTION_MATRIX.get(record_type, set()):
            errors.append(f"invalid proposed action: {item!r}")
        elif not _text(item.get("target") or item.get("candidate_id")):
            errors.append(f"proposed action requires target or candidate_id: {item!r}")
    action_keys = [(_text(item.get("record_type")), _text(item.get("target") or item.get("candidate_id"))) for item in pack.get("proposed_actions", []) if isinstance(item, Mapping)]
    if len(action_keys) != len(set(action_keys)):
        errors.append("duplicate proposed action target")
    source_enums = {
        "source_type": {"official_webpage", "datasheet", "manual", "whitepaper", "standard", "article", "internal_doc", "code_analysis", "runtime_log", "test_report", "meeting_note", "customer_feedback", "training_material", "user_input", "unknown"},
        "source_scope": {"public", "internal", "restricted"},
        "usage_scope": {"public_output_allowed", "internal_only", "reference_only", "do_not_quote"},
        "evidence_level": {"official", "official_public_page", "official_public_marketing", "primary", "secondary", "internal_claim", "static_code_evidence", "runtime_verified", "business_verified", "hardware_verified", "unknown"},
        "review_status": {"draft", "review_required", "reviewed", "deprecated", "conflict"},
        "fetch_status": {"fetched", "partial", "failed", "local_read", "manual_input", "unknown"},
    }
    for index, source in enumerate(pack.get("sources", [])):
        if not isinstance(source, Mapping):
            continue
        for field, values in source_enums.items():
            if field in source and source[field] not in values:
                errors.append(f"sources[{index}].{field} has invalid canonical value {source[field]!r}")
        if source.get("source_scope") == "restricted" and source.get("usage_scope") == "public_output_allowed":
            errors.append(f"sources[{index}] restricted source cannot be public_output_allowed")
    inline = {
        "sources": "source", "claims": "claim", "entity_candidates": "entity",
        "relationship_candidates": "relationship", "verification_gap_candidates": "verification_gap",
        "knowledge_page_candidates": "knowledge_page",
    }
    for collection, record_type in inline.items():
        for item in pack.get(collection, []):
            if isinstance(item, Mapping) and "proposed_action" in item and item["proposed_action"] not in ACTION_MATRIX[record_type]:
                errors.append(f"{record_type} does not support action {item['proposed_action']!r}")
    for index, claim in enumerate(pack.get("claims", [])):
        if not isinstance(claim, Mapping):
            continue
        start, end = _text(claim.get("valid_from")), _text(claim.get("valid_to"))
        try:
            parsed_start, parsed_end = _parse_temporal(start), _parse_temporal(end)
        except ValueError:
            parsed_start = parsed_end = None
            errors.append(f"claims[{index}] has invalid temporal interval")
            continue
        if (start and parsed_start is None) or (end and parsed_end is None) or (parsed_start and parsed_end and parsed_end <= parsed_start):
            errors.append(f"claims[{index}] has invalid temporal interval")
    return errors


def validate_pack_v1(pack: Mapping[str, Any]) -> list[str]:
    """Validate the historical v1 contract, including the mislabeled strict era.

    Commit e8536d6 persisted the future-v2 shape under the v1 identifier. Those
    artifacts remain historical v1 data; accepting that exact strict shape is
    compatibility, not silent migration.
    """
    legacy_schema = json.loads(PACK_SCHEMA_V1_PATH.read_text(encoding="utf-8"))
    legacy_errors = _schema_errors(pack, legacy_schema, legacy_schema)
    if not legacy_errors:
        return []
    strict_candidate = dict(pack)
    strict_candidate["schema_version"] = PACK_SCHEMA_V2
    strict_errors = validate_pack_v2(strict_candidate)
    return [] if not strict_errors else legacy_errors


def _is_original_v1_candidate(pack: Mapping[str, Any]) -> bool:
    legacy_schema = json.loads(PACK_SCHEMA_V1_PATH.read_text(encoding="utf-8"))
    return not _schema_errors(pack, legacy_schema, legacy_schema)


def validate_pack(pack: Mapping[str, Any]) -> list[str]:
    schema_version = pack.get("schema_version")
    if schema_version == PACK_SCHEMA_V1:
        return validate_pack_v1(pack)
    if schema_version == PACK_SCHEMA_V2:
        return validate_pack_v2(pack)
    return [f"unsupported candidate pack schema_version: {schema_version!r}"]


def _source_identity(source: Mapping[str, Any]) -> tuple[str, str]:
    # Stable explicit IDs prevent a generated content digest from changing a
    # title-only source's identity after its first admission. URLs and paths
    # remain stronger provenance identities and still catch duplicate records.
    for key in ("url", "local_path", "source_id", "content_digest"):
        if _text(source.get(key)):
            return key, _text(source[key])
    return "title", f"{_text(source.get('source_type'))}:{_text(source.get('title'))}"


def _normalize_source(source: Mapping[str, Any], origin: str, created_at: str) -> dict[str, Any]:
    row = dict(source)
    if origin == "user_input":
        if row.get("source_type") not in (None, "", "user_input"):
            raise LifecycleError("user_input origin cannot masquerade as another source_type")
        row.update({
            "source_type": "user_input", "fetch_status": "manual_input",
            "evidence_level": "internal_claim",
        })
    if origin == "code_map":
        row.update({
            "source_type": "code_analysis", "source_scope": "internal",
            "usage_scope": "internal_only", "evidence_level": "static_code_evidence",
            "fetch_status": row.get("fetch_status") if row.get("fetch_status") in {"local_read", "fetched"} else "local_read",
        })
    identity = _source_identity(row)
    row["source_id"] = _text(row.get("source_id")) or stable_id("SRC", *identity)
    row.setdefault("title", row["source_id"])
    row.setdefault("source_type", "unknown")
    row.setdefault("source_scope", "internal")
    row.setdefault("usage_scope", "internal_only")
    row.setdefault("evidence_level", "unknown")
    row.setdefault("review_status", "review_required")
    row.setdefault("fetch_status", "unknown")
    row.setdefault("captured_at", created_at)
    row["knowledge_freshness"] = row.get("knowledge_freshness") or "current"
    row["content_digest"] = _text(row.get("content_digest")) or digest({key: row[key] for key in sorted(row) if key not in {"captured_at", "knowledge_freshness"}})
    return row


def _safe_source(source: Mapping[str, Any]) -> bool:
    return (
        source.get("review_status") == "reviewed"
        and source.get("fetch_status") not in {"failed", "partial", "unknown"}
        and source.get("evidence_level") in SAFE_EVIDENCE
        and source.get("knowledge_freshness", "current") == "current"
    )


def _claim_semantic(claim: Mapping[str, Any]) -> tuple[str, str, str]:
    return (_text(claim.get("subject")), _text(claim.get("predicate")), _text(claim.get("object")))


def _kb_identity(state: Mapping[str, Any]) -> dict[str, str]:
    target = state.get("config", {}).get("target_kb", {})
    target = target if isinstance(target, Mapping) else {}
    namespace = _text(target.get("namespace") or target.get("domain_name"))
    domain = _text(target.get("domain_name"))
    identity = _text(target.get("identity")) or stable_id("KB", namespace, domain, target.get("name"))
    return {"identity": identity, "namespace": namespace, "domain": domain}


def _validate_target_binding(state: Mapping[str, Any], pack: Mapping[str, Any]) -> None:
    binding = pack["target_binding"]
    actual = _kb_identity(state)
    if pack.get("origin") == "business_knowledge" and _text(pack.get("source_business_map_identity")) != actual["identity"]:
        raise LifecycleError("Business Knowledge source Business Map identity does not match target")
    if binding["target_mode"] == "bound":
        if _text(binding.get("target_kb_identity")) != actual["identity"]:
            raise LifecycleError("candidate target binding does not match this Business Map")
        return
    if _text(binding.get("namespace")) and _text(binding.get("namespace")) != actual["namespace"]:
        raise LifecycleError("portable candidate namespace does not match this Business Map")
    if _text(binding.get("domain")) and _text(binding.get("domain")) != actual["domain"]:
        raise LifecycleError("portable candidate domain does not match this Business Map")


def normalize_v1_candidate(
    state: Mapping[str, Any], pack: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Deterministically derive a v2 admission view without rewriting v1 input."""
    if pack.get("schema_version") != PACK_SCHEMA_V1:
        raise LifecycleError("legacy normalization requires a v1 Candidate Pack")
    actual = _kb_identity(state)
    if not actual["identity"] or not actual["namespace"]:
        raise LifecycleError("legacy candidate requires explicit migration input: target identity or namespace is ambiguous")
    normalized = json.loads(json.dumps(pack))
    normalized["schema_version"] = PACK_SCHEMA_V2
    normalized.setdefault(
        "target_binding",
        {"target_mode": "bound", "target_kb_identity": actual["identity"]},
    )
    for entity in normalized.get("entity_candidates", []):
        if not isinstance(entity, dict):
            continue
        identity = entity.get("business_identity")
        explicit_namespace = _text(entity.get("namespace"))
        identity_namespace = _text(identity.get("namespace")) if isinstance(identity, Mapping) else ""
        if explicit_namespace and identity_namespace and explicit_namespace != identity_namespace:
            raise LifecycleError("legacy candidate requires explicit migration input: entity namespace is contradictory")
        entity.setdefault("namespace", explicit_namespace or identity_namespace or actual["namespace"])

    collections = {
        "source": ("sources", ("source_id",)),
        "claim": ("claims", ("claim_id",)),
        "entity": ("entity_candidates", ("id", "candidate_id")),
        "relationship": ("relationship_candidates", ("id", "candidate_id")),
        "verification_gap": ("verification_gap_candidates", ("gap_id",)),
        "knowledge_page": ("knowledge_page_candidates", ("page_id",)),
    }
    migrated_actions = []
    for action in normalized.get("proposed_actions", []):
        migrated = dict(action)
        if not _text(migrated.get("record_type")):
            target = _text(migrated.get("target") or migrated.get("candidate_id"))
            matches = []
            for record_type, (collection, identity_fields) in collections.items():
                if any(
                    target and target in {_text(row.get(field)) for field in identity_fields}
                    for row in normalized.get(collection, []) if isinstance(row, Mapping)
                ):
                    matches.append(record_type)
            if len(matches) != 1:
                raise LifecycleError(
                    "legacy candidate requires explicit migration input: action record type is ambiguous"
                )
            migrated["record_type"] = matches[0]
        migrated_actions.append(migrated)
    normalized["proposed_actions"] = migrated_actions
    errors = validate_pack_v2(normalized)
    if errors:
        raise LifecycleError(
            "legacy candidate requires explicit migration input: " + "; ".join(errors)
        )
    metadata = {
        "original_schema_version": PACK_SCHEMA_V1,
        "normalized_candidate_schema_version": PACK_SCHEMA_V2,
        "target_kb_identity": actual["identity"],
    }
    return normalized, metadata


def _entity_identity(row: Mapping[str, Any], state: Mapping[str, Any]) -> tuple[str, str, str]:
    identity = row.get("business_identity") if isinstance(row.get("business_identity"), Mapping) else {}
    namespace = _text(row.get("namespace") or identity.get("namespace"))
    if not namespace:
        namespace = _kb_identity(state)["namespace"]
    return namespace, _text(row.get("type")), _text(identity.get("canonical_key") or row.get("canonical_key"))


def _predicate_cardinality(ontology: Mapping[str, Any], predicate: str) -> str:
    predicates = ontology.get("claim_predicates", {}) if isinstance(ontology, Mapping) else {}
    semantics = predicates.get(predicate, {}) if isinstance(predicates, Mapping) else {}
    return _text(semantics.get("cardinality") if isinstance(semantics, Mapping) else "") or "multi"


def _intervals_overlap(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    left_from, left_to = _parse_temporal(left.get("valid_from")), _parse_temporal(left.get("valid_to"))
    right_from, right_to = _parse_temporal(right.get("valid_from")), _parse_temporal(right.get("valid_to"))
    return not ((left_to and right_from and left_to <= right_from) or (right_to and left_from and right_to <= left_from))


def _parse_temporal(value: Any) -> datetime | None:
    text = _text(value)
    if not text:
        return None
    parsed = datetime.fromisoformat(text.removesuffix("Z") + ("+00:00" if text.endswith("Z") else ""))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _reuse_claim_decision(claim: Mapping[str, Any]) -> tuple[str, str]:
    status = _text(claim.get("knowledge_status") or claim.get("review_status"))
    review = _text(claim.get("review_status"))
    if status == "current" and review == "reviewed":
        return "ADMIT", "reviewed current semantic claim reused"
    if status == "conflict" or review == "conflict":
        return "CONFLICT", "existing semantic claim remains conflict"
    return "REVIEW_REQUIRED", f"existing semantic claim is {status or review or 'not current'}"


def _find_open_conflict_for_claim(conflicts: Iterable[Mapping[str, Any]], claim_id: str) -> str:
    matches: set[str] = set()
    for conflict in conflicts:
        if _text(conflict.get("status")) == "closed":
            continue
        conflict_type = _text(conflict.get("conflict_type"))
        if conflict_type not in {"", "claim_value"}:
            continue
        referenced_claim_ids = set(_list(conflict.get("claim_ids")))
        referenced_claim_ids.update(_list(conflict.get("existing_claim_ids")))
        candidate_claim_id = _text(conflict.get("candidate_claim_id"))
        if candidate_claim_id:
            referenced_claim_ids.add(candidate_claim_id)
        if claim_id in referenced_claim_ids:
            conflict_id = _text(conflict.get("conflict_id"))
            if conflict_id:
                matches.add(conflict_id)
    if not matches:
        raise LifecycleError("canonical conflict claim has no unresolved Conflict Registry record")
    if len(matches) != 1:
        raise LifecycleError("canonical conflict claim maps to multiple unresolved conflicts")
    return next(iter(matches))


def invalidate_source_dependencies(state: dict[str, Any], source_ids: Iterable[str]) -> dict[str, list[str] | int]:
    stale_sources = set(source_ids)
    stale_claims: set[str] = set()
    for claim in state["claims"]:
        if stale_sources.intersection(_list(claim.get("source_ids"))):
            claim.update({"knowledge_status": "stale", "review_status": "review_required", "refresh_required": True})
            stale_claims.add(_text(claim.get("claim_id")))
    stale_nodes: set[str] = set()
    for node in state["nodes"]:
        if stale_claims.intersection(_list(node.get("claim_ids"))):
            node.update({"knowledge_status": "stale", "review_status": "review_required", "freshness_invalidated": True})
            stale_nodes.add(_text(node.get("id") or node.get("node_id")))
    stale_edges: set[str] = set()
    for edge in state["edges"]:
        if stale_claims.intersection(_list(edge.get("claim_ids"))) or _text(edge.get("source")) in stale_nodes or _text(edge.get("target")) in stale_nodes:
            edge.update({"knowledge_status": "stale", "review_status": "review_required", "freshness_invalidated": True})
            stale_edges.add(_text(edge.get("id")))
    page_count = 0
    page_manifest = state["paths"]["page_manifest"]
    if page_manifest.exists():
        pages = _owned_page_manifest(page_manifest, state["kb_root"])
        for page in pages.get("pages", []):
            if stale_sources.intersection(_list(page.get("source_ids"))) or stale_claims.intersection(_list(page.get("claim_ids"))) or stale_nodes.intersection(_list(page.get("subject_entity_ids"))) or stale_edges.intersection(_list(page.get("relationship_ids"))):
                page["stale"] = True
                page_count += 1
        state["prospective_page_manifest"] = pages
    return {"stale_claim_ids": sorted(stale_claims), "stale_entity_ids": sorted(stale_nodes), "stale_relationship_ids": sorted(stale_edges), "stale_page_count": page_count}


def _gap(gap_id: str, reason: str, claim_ids: list[str], source_ids: list[str], *, status: str = "open") -> dict[str, Any]:
    return {
        "gap_id": gap_id, "title": reason, "gap_type": "business",
        "related_claim_ids": claim_ids, "related_source_ids": source_ids,
        "current_evidence": "candidate evidence is insufficient for canonical admission",
        "required_evidence": reason, "priority": "P2", "risk_if_unverified": reason,
        "suggested_validation": "supply reviewed evidence and re-run admission",
        "review_status": "review_required" if status != "closed" else "reviewed",
        "status": status,
    }


def _decision(kind: str, record_type: str, candidate_id: str, canonical_id: str | None, reason: str) -> dict[str, Any]:
    if kind not in DECISIONS:
        raise LifecycleError(f"invalid admission decision {kind}")
    return {"decision": kind, "record_type": record_type, "candidate_id": candidate_id, "canonical_id": canonical_id, "reason": reason}


def _knowledge_status(decisions: Iterable[Mapping[str, Any]]) -> str:
    kinds = {_text(item.get("decision")) for item in decisions}
    if "CONFLICT" in kinds:
        return "conflict"
    if "REVIEW_REQUIRED" in kinds:
        return "review_required"
    if "REJECT" in kinds:
        return "partial"
    return "current"


def _render_gap_index(gaps: Iterable[Mapping[str, Any]]) -> str:
    rows = sorted(gaps, key=lambda item: _text(item.get("gap_id")))
    return "# Verification Gaps\n\n```json\n" + json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True) + "\n```\n"


def _render_conflicts(conflicts: Iterable[Mapping[str, Any]]) -> str:
    rows = sorted(conflicts, key=lambda item: (_text(item.get("subject")), _text(item.get("predicate")), _text(item.get("conflict_id"))))
    return "# Conflicts\n\n```json\n" + json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True) + "\n```\n"


def _persist_graph_manifest(state: Mapping[str, Any]) -> bool:
    path = state["paths"]["manifest"]
    existing = load_structured(path) if path.exists() else {}
    manifest = dict(existing) if isinstance(existing, Mapping) else {}
    manifest.update({
        "schema_version": "wuyong-business-map-graph-manifest/v2",
        "generator": "wuyong-business-map/knowledge-lifecycle",
        "source_digest": digest(state["sources"]),
        "claim_digest": digest(state["claims"]),
        "node_digest": digest(state["nodes"]),
        "edge_digest": digest(state["edges"]),
    })
    return _write_if_changed(path, stable_json(manifest))


def _persist_state(state: Mapping[str, Any]) -> list[str]:
    paths = state["paths"]
    payloads = {
        paths["sources"]: _sources_yaml(state["sources"]),
        paths["claims"]: _jsonl(sorted(state["claims"], key=lambda item: _text(item.get("claim_id")))),
        paths["nodes"]: _jsonl(sorted(state["nodes"], key=lambda item: _text(item.get("id") or item.get("node_id")))),
        paths["edges"]: _jsonl(sorted(state["edges"], key=lambda item: _text(item.get("id")))),
        paths["gaps"]: _render_gap_index(state["gaps"]),
        paths["conflicts"]: _render_conflicts(state.get("conflicts", [])),
    }
    ontology = state.get("ontology", {})
    if state.get("ontology_changed") and isinstance(ontology, Mapping):
        payloads[paths["ontology"]] = "\n".join(_yaml_lines(_canonical(ontology))) + "\n"
    changed: list[str] = []
    for path, content in payloads.items():
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            _atomic_write(path, content)
            changed.append(path.relative_to(state["kb_root"]).as_posix())
    if _persist_graph_manifest(state):
        changed.append(paths["manifest"].relative_to(state["kb_root"]).as_posix())
    return sorted(set(changed))


def _state_payloads(state: Mapping[str, Any]) -> dict[str, str]:
    paths = state["paths"]
    payloads = {
        paths["sources"].relative_to(state["kb_root"]).as_posix(): _sources_yaml(state["sources"]),
        paths["claims"].relative_to(state["kb_root"]).as_posix(): _jsonl(sorted(state["claims"], key=lambda item: _text(item.get("claim_id")))),
        paths["nodes"].relative_to(state["kb_root"]).as_posix(): _jsonl(sorted(state["nodes"], key=lambda item: _text(item.get("id") or item.get("node_id")))),
        paths["edges"].relative_to(state["kb_root"]).as_posix(): _jsonl(sorted(state["edges"], key=lambda item: _text(item.get("id")))),
        paths["gaps"].relative_to(state["kb_root"]).as_posix(): _render_gap_index(state["gaps"]),
        paths["conflicts"].relative_to(state["kb_root"]).as_posix(): _render_conflicts(state.get("conflicts", [])),
    }
    if state.get("ontology_changed"):
        payloads[paths["ontology"].relative_to(state["kb_root"]).as_posix()] = "\n".join(_yaml_lines(_canonical(state["ontology"]))) + "\n"
    manifest_path = paths["manifest"]
    existing = load_structured(manifest_path) if manifest_path.exists() else {}
    manifest = dict(existing) if isinstance(existing, Mapping) else {}
    manifest.update({"schema_version": "wuyong-business-map-graph-manifest/v2", "generator": "wuyong-business-map/knowledge-lifecycle", "source_digest": digest(state["sources"]), "claim_digest": digest(state["claims"]), "node_digest": digest(state["nodes"]), "edge_digest": digest(state["edges"])})
    payloads[manifest_path.relative_to(state["kb_root"]).as_posix()] = stable_json(manifest)
    if isinstance(state.get("prospective_page_manifest"), Mapping):
        pages = state["prospective_page_manifest"]
        payloads[paths["page_manifest"].relative_to(state["kb_root"]).as_posix()] = stable_json(pages)
    payloads.update(state.get("page_payloads", {}))
    return payloads


def _validate_prospective_state(state: Mapping[str, Any], payloads: Mapping[str, str]) -> dict[str, Any]:
    from business_kb_validate import validate_kb

    with tempfile.TemporaryDirectory(prefix="business-map-prospective-") as raw:
        root = Path(raw) / "kb"
        shutil.copytree(
            state["kb_root"], root,
            ignore=shutil.ignore_patterns("transactions", "*.tmp", "__pycache__"),
        )
        for relative, content in payloads.items():
            _atomic_write(root / relative, content)
        canonical = validate_kb(root)
        lifecycle = validate_lifecycle(root)
        lifecycle_errors = [
            item for item in lifecycle.get("errors", [])
            if not (item.startswith("knowledge page ") and ("projection is stale" in item or "content or source digest is stale" in item))
        ]
        errors = [*canonical.get("errors", []), *lifecycle_errors]
        failed = canonical.get("status") in {"failed", "blocked"} or bool(lifecycle_errors)
        return {
            "status": "failed" if failed else "passed",
            "canonical": canonical,
            "lifecycle": lifecycle,
            "errors": errors,
        }


def _file_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "missing"


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        process_query_limited_information = 0x1000
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        handle = kernel32.OpenProcess(
            process_query_limited_information, False, pid
        )
        if not handle:
            # ERROR_INVALID_PARAMETER is the documented no-such-process result.
            # Access denied and every unknown result remain live/unknown so the
            # writer lock fails closed instead of deleting another process's lock.
            return ctypes.get_last_error() != 87
        kernel32.CloseHandle(handle)
        return True
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.kill(pid, 0) == 0:
        return True
    return ctypes.get_errno() != 3  # ESRCH means the process does not exist.


@contextmanager
def _admission_writer_lock(
    state: Mapping[str, Any], pack_id: str, *, operation: str = "PROMOTE"
):
    lock_path = state["paths"]["transactions"].parent / ".writer-lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    host = socket.gethostname()
    token = digest({"pid": os.getpid(), "host": host, "pack": pack_id, "time": datetime.now(timezone.utc).isoformat()})
    record = {
        "pid": os.getpid(), "host": host,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "operation": operation, "candidate_pack_id": pack_id, "token": token,
    }
    recovery_path = lock_path.with_name(lock_path.name + ".recovery")
    try:
        fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        try:
            recovery_fd = os.open(recovery_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as exc:
            raise LifecycleError("Business Map writer-lock recovery is already active; concurrent writer is blocked") from exc
        try:
            with os.fdopen(recovery_fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(stable_json(record))
                handle.flush()
                os.fsync(handle.fileno())
            try:
                current = json.loads(lock_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise LifecycleError("Business Map admission writer lock is malformed; recovery requires explicit inspection") from exc
            current_host = _text(current.get("host"))
            try:
                current_pid = int(current.get("pid"))
            except (TypeError, ValueError):
                current_pid = -1
            if current_host != host or _pid_exists(current_pid):
                raise LifecycleError(
                    "Business Map admission writer lock is active or cannot be proven stale: "
                    f"host={current_host or '<missing>'} pid={current_pid} started_at={current.get('started_at')!r}"
                )
            lock_path.unlink()
            try:
                fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError as exc:
                raise LifecycleError("Business Map writer appeared during stale-lock recovery") from exc
        finally:
            recovery_path.unlink(missing_ok=True)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(stable_json(record))
        handle.flush()
        os.fsync(handle.fileno())
    try:
        yield
    finally:
        try:
            current = json.loads(lock_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            current = {}
        if current.get("token") == token:
            lock_path.unlink(missing_ok=True)


def _prepare_transaction(
    state: Mapping[str, Any], pack_id: str, pack_digest: str,
    payloads: Mapping[str, str], decisions: list[dict[str, Any]],
    *, candidate_schema_version: str, admitted_schema_version: str,
    migration_metadata: Mapping[str, Any] | None = None,
) -> tuple[Path, dict[str, Any]]:
    tx_root = state["paths"]["transactions"] / pack_id
    stage_root = tx_root / "staging"
    owned = []
    paths = state["paths"]
    canonical_order = {
        paths[key].relative_to(state["kb_root"]).as_posix(): index
        for index, key in enumerate(("sources", "ontology", "claims", "nodes", "edges", "gaps", "conflicts", "manifest"))
    }
    page_root = paths["pages"].relative_to(state["kb_root"]).as_posix().rstrip("/") + "/"
    page_manifest = paths["page_manifest"].relative_to(state["kb_root"]).as_posix()
    page_index = paths["page_index"].relative_to(state["kb_root"]).as_posix()

    def publish_order(relative: str) -> tuple[int, int | str]:
        if relative in canonical_order:
            return 0, canonical_order[relative]
        if relative.startswith(page_root) and relative != page_manifest:
            return 1, relative
        if relative == page_manifest:
            return 2, relative
        if relative == page_index:
            return 3, relative
        return 4, relative

    for relative in sorted(payloads, key=publish_order):
        destination = stage_root / relative
        _atomic_write(destination, payloads[relative])
        final = state["kb_root"] / relative
        owned.append({"path": relative, "before_digest": _file_digest(final), "after_digest": _file_digest(destination), "published": False})
    decision = {"schema_version": DECISION_SCHEMA, "candidate_pack_id": pack_id, "candidate_pack_digest": pack_digest, "candidate_schema_version": candidate_schema_version, "admitted_as_schema_version": admitted_schema_version, "legacy_migration_applied": bool(migration_metadata), "decisions": sorted(decisions, key=lambda item: (item["record_type"], item["candidate_id"], item["decision"])), "changed_canonical_artifacts": [row["path"] for row in owned if row["before_digest"] != row["after_digest"]]}
    if migration_metadata:
        decision["migration_metadata"] = dict(migration_metadata)
    _atomic_write(stage_root / "decision.json", stable_json(decision))
    tx = {"schema_version": TRANSACTION_SCHEMA, "candidate_pack_id": pack_id, "candidate_pack_digest": pack_digest, "candidate_schema_version": candidate_schema_version, "admitted_as_schema_version": admitted_schema_version, "legacy_migration_applied": bool(migration_metadata), "status": "prepared", "owned_files": owned, "decision_digest": _file_digest(stage_root / "decision.json")}
    if migration_metadata:
        tx["migration_metadata"] = dict(migration_metadata)
    _atomic_write(tx_root / "transaction.json", stable_json(tx))
    return tx_root, tx


def _validate_transaction_metadata(state: Mapping[str, Any], tx_root: Path, tx: Mapping[str, Any]) -> None:
    if tx.get("schema_version") != TRANSACTION_SCHEMA or tx.get("status") not in {"prepared", "publishing", "committed", "failed"}:
        raise LifecycleError("invalid admission transaction state")
    if not isinstance(tx.get("owned_files"), list) or any(not isinstance(item, Mapping) or not _text(item.get("path")) for item in tx["owned_files"]):
        raise LifecycleError("invalid admission transaction owned file set")
    owned_paths = [_text(item["path"]) for item in tx["owned_files"]]
    if len(owned_paths) != len(set(owned_paths)):
        raise LifecycleError("duplicate admission transaction owned path")
    exact_owned = {
        state["paths"][key].relative_to(state["kb_root"]).as_posix()
        for key in ("sources", "claims", "ontology", "nodes", "edges", "gaps", "conflicts", "manifest", "page_manifest", "page_index")
    }
    page_root_path = state["paths"]["pages"].relative_to(state["kb_root"])
    digest_pattern = re.compile(r"^(?:missing|sha256:[0-9a-f]{64})$")
    _safe_kb_path(state["kb_root"], tx_root)
    for owned in tx["owned_files"]:
        raw_relative = _text(owned["path"])
        relative = Path(raw_relative)
        if relative.is_absolute() or ".." in relative.parts or relative.as_posix().startswith("/") or "\\" in raw_relative or relative.as_posix() != raw_relative:
            raise LifecycleError("admission transaction path escapes Business Map root")
        is_page_content = relative.parent.as_posix() == page_root_path.as_posix() and relative.suffix == ".md" and bool(SAFE_ARTIFACT_ID.fullmatch(relative.stem))
        if relative.as_posix() not in exact_owned and not is_page_content:
            raise LifecycleError(f"admission transaction does not own path: {relative.as_posix()}")
        if not digest_pattern.fullmatch(_text(owned.get("before_digest"))) or not digest_pattern.fullmatch(_text(owned.get("after_digest"))) or not isinstance(owned.get("published"), bool):
            raise LifecycleError(f"invalid admission transaction digest/progress: {relative.as_posix()}")


def _publish_or_resume_transaction(state: Mapping[str, Any], tx_root: Path, tx: dict[str, Any], decision_path: Path, failure_injection: str | None) -> dict[str, Any]:
    tx_path, stage_root = tx_root / "transaction.json", tx_root / "staging"
    _validate_transaction_metadata(state, tx_root, tx)
    if tx.get("status") not in {"prepared", "publishing"}:
        raise LifecycleError("only prepared or publishing transactions can publish or resume")
    page_root_path = state["paths"]["pages"].relative_to(state["kb_root"])
    page_root = page_root_path.as_posix().rstrip("/") + "/"
    _safe_kb_path(state["kb_root"], stage_root)
    for owned in tx["owned_files"]:
        relative = Path(_text(owned["path"]))
        staged = _safe_kb_path(state["kb_root"], stage_root / relative)
        _safe_kb_path(state["kb_root"], state["kb_root"] / relative)
        if _file_digest(staged) != owned.get("after_digest"):
            raise LifecycleError(f"staged owned file digest mismatch: {relative.as_posix()}")
    staged_decision = stage_root / "decision.json"
    if _file_digest(staged_decision) != tx.get("decision_digest"):
        raise LifecycleError("staged decision digest mismatch")
    staged_record = json.loads(staged_decision.read_text(encoding="utf-8"))
    if staged_record.get("schema_version") != DECISION_SCHEMA or staged_record.get("candidate_pack_id") != tx.get("candidate_pack_id") or staged_record.get("candidate_pack_digest") != tx.get("candidate_pack_digest"):
        raise LifecycleError("transaction and staged decision identity mismatch")
    for field in ("candidate_schema_version", "admitted_as_schema_version", "legacy_migration_applied", "migration_metadata"):
        if field in tx and staged_record.get(field) != tx.get(field):
            raise LifecycleError(f"transaction and staged Decision {field} mismatch")
    if tx.get("candidate_schema_version") not in {None, PACK_SCHEMA_V1, PACK_SCHEMA_V2} or tx.get("admitted_as_schema_version") not in {None, PACK_SCHEMA_V2}:
        raise LifecycleError("invalid transaction Candidate schema provenance")
    tx["status"] = "publishing"
    _atomic_write(tx_path, stable_json(tx))
    for index, owned in enumerate(tx["owned_files"]):
        final = _safe_kb_path(state["kb_root"], state["kb_root"] / owned["path"])
        staged = _safe_kb_path(state["kb_root"], stage_root / owned["path"])
        observed = _file_digest(final)
        if observed == owned["after_digest"]:
            owned["published"] = True
        elif observed == owned["before_digest"]:
            _atomic_write(final, staged.read_text(encoding="utf-8"))
            owned["published"] = True
        else:
            tx["status"] = "failed"
            tx["failure_reason"] = f"external change at {owned['path']}"
            _atomic_write(tx_path, stable_json(tx))
            raise LifecycleError(f"transaction recovery found external change: {owned['path']}")
        _atomic_write(tx_path, stable_json(tx))
        if index == 0 and failure_injection == "publish_first_file":
            raise LifecycleError("injected failure after first canonical file publish")
        if failure_injection == "pages_published" and owned["path"].startswith(page_root):
            raise LifecycleError("injected failure during page publication")
    if failure_injection == "before_decision":
        raise LifecycleError("injected failure before decision")
    if _file_digest(decision_path) not in {"missing", _file_digest(staged_decision)}:
        tx["status"] = "failed"
        tx["failure_reason"] = "decision artifact changed outside transaction"
        _atomic_write(tx_path, stable_json(tx))
        raise LifecycleError("decision artifact changed outside transaction")
    _atomic_write(decision_path, staged_decision.read_text(encoding="utf-8"))
    tx["committed_decision"] = staged_record
    tx["status"] = "committed"
    _atomic_write(tx_path, stable_json(tx))
    return staged_record


def _load_committed_result(
    state: Mapping[str, Any], tx_root: Path, tx: dict[str, Any],
    decision_path: Path, *, pack_id: str, pack_digest: str,
) -> dict[str, Any]:
    """Read or repair only the Decision for a terminal transaction.

    This function intentionally never reads canonical before/after digests and
    never calls the publishing path. Canonical knowledge may have evolved.
    """
    _validate_transaction_metadata(state, tx_root, tx)
    if tx.get("status") != "committed":
        raise LifecycleError("historical result requires a committed transaction")
    if tx.get("candidate_pack_id") != pack_id or tx.get("candidate_pack_digest") != pack_digest:
        raise LifecycleError(f"transaction pack identity mismatch: {pack_id}")
    decision_digest = _text(tx.get("decision_digest"))
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", decision_digest):
        raise LifecycleError("invalid committed transaction decision digest")
    if not decision_path.is_file():
        repair = tx.get("committed_decision")
        if not isinstance(repair, Mapping):
            staged = tx_root / "staging" / "decision.json"
            if _file_digest(staged) == decision_digest:
                repair = json.loads(staged.read_text(encoding="utf-8"))
        if not isinstance(repair, Mapping) or "sha256:" + hashlib.sha256(stable_json(dict(repair)).encode()).hexdigest() != decision_digest:
            raise LifecycleError("committed Decision is missing and cannot be deterministically repaired")
        _atomic_write(decision_path, stable_json(dict(repair)))
    if _file_digest(decision_path) != decision_digest:
        raise LifecycleError("committed Decision digest mismatch")
    prior = json.loads(decision_path.read_text(encoding="utf-8"))
    if (
        not isinstance(prior, Mapping)
        or prior.get("schema_version") != DECISION_SCHEMA
        or prior.get("candidate_pack_id") != pack_id
        or prior.get("candidate_pack_digest") != pack_digest
        or not isinstance(prior.get("decisions"), list)
    ):
        raise LifecycleError(f"invalid prior admission decision for candidate_pack_id: {pack_id}")
    for field in ("candidate_schema_version", "admitted_as_schema_version", "legacy_migration_applied", "migration_metadata"):
        if field in tx and prior.get(field) != tx.get(field):
            raise LifecycleError(f"transaction and Decision {field} mismatch")
    return dict(prior)


def _load_legacy_pre_transaction_result(
    kb_root: Path, decision_path: Path, *, pack_id: str, pack_digest: str,
) -> dict[str, Any]:
    try:
        prior = json.loads(decision_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LifecycleError(f"invalid legacy historical Decision: {pack_id}") from exc
    if not isinstance(prior, Mapping) or prior.get("schema_version") != DECISION_SCHEMA:
        raise LifecycleError(f"invalid legacy historical Decision schema: {pack_id}")
    historical_fields = {
        "schema_version", "candidate_pack_id", "candidate_pack_digest",
        "decisions", "changed_canonical_artifacts",
    }
    if set(prior) != historical_fields:
        raise LifecycleError(f"invalid legacy historical Decision format: {pack_id}")
    if prior.get("candidate_pack_id") != pack_id:
        raise LifecycleError(f"legacy historical Decision identity mismatch: {pack_id}")
    if not _text(prior.get("candidate_pack_digest")):
        raise LifecycleError("legacy historical Decision lacks sufficient provenance")
    if prior.get("candidate_pack_digest") != pack_digest:
        raise LifecycleError(f"legacy historical Decision Candidate digest mismatch: {pack_id}")
    rows = prior.get("decisions")
    historical_decision_fields = {
        "decision", "record_type", "candidate_id", "canonical_id", "reason",
    }
    if not isinstance(rows, list) or any(
        not isinstance(row, Mapping)
        or set(row) != historical_decision_fields
        or _text(row.get("decision")) not in DECISIONS
        or not _text(row.get("record_type"))
        or not _text(row.get("candidate_id"))
        or not _text(row.get("reason"))
        or (row.get("canonical_id") is not None and not _text(row.get("canonical_id")))
        for row in rows
    ):
        raise LifecycleError(f"invalid legacy historical Decision rows: {pack_id}")
    changed = prior.get("changed_canonical_artifacts")
    if not isinstance(changed, list) or any(not isinstance(item, str) or not item for item in changed):
        raise LifecycleError(f"invalid legacy historical Decision changed artifacts: {pack_id}")
    counts = Counter(_text(item.get("decision")) for item in rows)
    return {
        "status": "passed", "execution_status": "passed", "operation": "PROMOTE",
        "candidate_pack_id": pack_id,
        "candidate_schema_version": PACK_SCHEMA_V1,
        "admitted_schema_version": PACK_SCHEMA_V1,
        "legacy_migration_applied": False,
        "idempotent_replay": True,
        "historical_read_only": True,
        "legacy_pre_transaction": True,
        "decision_counts": {key: counts.get(key, 0) for key in sorted(DECISIONS)},
        "changed_canonical_artifacts": [],
        "decision_artifact": decision_path.relative_to(kb_root).as_posix(),
        "decisions": rows,
    }


def _owned_page_manifest(path: Path, kb_root: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LifecycleError(f"invalid Knowledge Page manifest: {path}") from exc
    if not isinstance(value, dict) or value.get("schema_version") != PAGE_MANIFEST_SCHEMA or value.get("owner") != PAGE_OWNER:
        raise LifecycleError(f"refusing to use unowned Knowledge Page manifest: {path}")
    if not isinstance(value.get("pages"), list) or any(not isinstance(item, Mapping) for item in value["pages"]):
        raise LifecycleError(f"invalid Knowledge Page manifest pages: {path}")
    page_ids = [_text(item.get("page_id")) for item in value["pages"]]
    if any(not item or not SAFE_ARTIFACT_ID.fullmatch(item) for item in page_ids) or len(page_ids) != len(set(page_ids)):
        raise LifecycleError(f"invalid or duplicate Knowledge Page identity: {path}")
    for item in value["pages"]:
        content_path = _text(item.get("content_path"))
        if not content_path:
            raise LifecycleError(f"Knowledge Page manifest lacks content_path: {path}")
        _safe_kb_path(kb_root, kb_root / content_path)
    return value


def _ensure_owned_page_index(path: Path) -> None:
    if path.exists() and PAGE_INDEX_MARKER not in path.read_text(encoding="utf-8"):
        raise LifecycleError(f"refusing to overwrite unowned Knowledge Page index: {path}")


def _page_reference_errors(state: Mapping[str, Any], refs: Mapping[str, list[str]]) -> list[str]:
    lookups = {
        "subject_entity_ids": {_text(row.get("id") or row.get("node_id")): row for row in state["nodes"]},
        "claim_ids": {_text(row.get("claim_id")): row for row in state["claims"]},
        "relationship_ids": {_text(row.get("id")): row for row in state["edges"]},
        "gap_ids": {_text(row.get("gap_id")): row for row in state["gaps"]},
        "source_ids": {_text(row.get("source_id")): row for row in state["sources"]},
    }
    errors: list[str] = []
    for required in ("subject_entity_ids", "claim_ids", "source_ids"):
        if not refs[required]:
            errors.append(f"{required} is empty")
    for key, values in refs.items():
        missing = sorted(set(values) - set(lookups[key]))
        if missing:
            errors.append(f"unknown {key}: {missing}")
    if errors:
        return errors
    claims = [lookups["claim_ids"][item] for item in refs["claim_ids"]]
    sources = [lookups["source_ids"][item] for item in refs["source_ids"]]
    if any(item.get("review_status") != "reviewed" or item.get("knowledge_status", "current") != "current" for item in claims):
        errors.append("claim is not reviewed current fact")
    if any(not _safe_source(item) for item in sources):
        errors.append("source is not reviewed current evidence")
    page_claims, page_sources = set(refs["claim_ids"]), set(refs["source_ids"])
    if any(set(_list(item.get("source_ids"))) - page_sources for item in claims):
        errors.append("claim source closure is incomplete")
    for key in ("subject_entity_ids", "relationship_ids"):
        for item_id in refs[key]:
            item = lookups[key][item_id]
            if item.get("review_status") != "reviewed" or item.get("knowledge_status", "current") != "current":
                errors.append(f"{key} includes non-current fact")
            if set(_list(item.get("claim_ids"))) - page_claims or set(_list(item.get("source_ids"))) - page_sources:
                errors.append(f"{key} provenance closure is incomplete")
    for gap_id in refs["gap_ids"]:
        gap = lookups["gap_ids"][gap_id]
        if set(_list(gap.get("related_claim_ids"))) - page_claims or set(_list(gap.get("related_source_ids"))) - page_sources:
            errors.append("gap provenance closure is incomplete")
    return sorted(set(errors))


def _page_source_model(state: Mapping[str, Any], refs: Mapping[str, list[str]]) -> dict[str, Any]:
    lookups = {
        "subject_entity_ids": {_text(row.get("id") or row.get("node_id")): row for row in state["nodes"]},
        "claim_ids": {_text(row.get("claim_id")): row for row in state["claims"]},
        "relationship_ids": {_text(row.get("id")): row for row in state["edges"]},
        "gap_ids": {_text(row.get("gap_id")): row for row in state["gaps"]},
        "source_ids": {_text(row.get("source_id")): row for row in state["sources"]},
    }
    errors = _page_reference_errors(state, refs)
    if errors:
        raise LifecycleError("Knowledge Page reference closure is incomplete: " + "; ".join(errors))
    return {key: [lookups[key][item] for item in value] for key, value in refs.items()}


def _admit_pages(
    state: dict[str, Any], candidates: list[Mapping[str, Any]], decisions: list[dict[str, Any]],
    actions_by_target: Mapping[tuple[str, str], str],
) -> None:
    if not candidates:
        return
    existing_manifest = state["paths"]["page_manifest"]
    existing_pages: list[dict[str, Any]] = []
    if existing_manifest.exists():
        parsed = _owned_page_manifest(existing_manifest, state["kb_root"])
        existing_pages = [dict(item) for item in parsed.get("pages", []) if isinstance(item, Mapping)]
    _ensure_owned_page_index(state["paths"]["page_index"])
    manifests_by_id = {_text(item.get("page_id")): item for item in existing_pages}
    page_payloads: dict[str, str] = {}
    for page in sorted(candidates, key=lambda row: _text(row.get("page_id"))):
        page_id = _text(page.get("page_id")) or stable_id("PAGE", *_list(page.get("subject_entity_ids")))
        action = _text(page.get("proposed_action") or actions_by_target.get(("knowledge_page", page_id)) or "add")
        existing = manifests_by_id.get(page_id)
        if action == "reject":
            decisions.append(_decision("REJECT", "knowledge_page", page_id, None, "page candidate explicitly rejected"))
            continue
        if action == "defer":
            decisions.append(_decision("REVIEW_REQUIRED", "knowledge_page", page_id, None, "page candidate explicitly deferred"))
            continue
        if action == "update" and not existing:
            decisions.append(_decision("REVIEW_REQUIRED", "knowledge_page", page_id, None, "page update target does not exist"))
            continue
        if action == "add" and existing:
            decisions.append(_decision("ADMIT", "knowledge_page", page_id, page_id, "existing page projection reused"))
            continue
        if not SAFE_ARTIFACT_ID.fullmatch(page_id):
            decisions.append(_decision("REJECT", "knowledge_page", page_id, None, "page_id is not a safe artifact identifier"))
            continue
        refs = {
            "subject_entity_ids": _list(page.get("subject_entity_ids")),
            "claim_ids": _list(page.get("claim_ids")),
            "relationship_ids": _list(page.get("relationship_ids")),
            "gap_ids": _list(page.get("gap_ids")),
            "source_ids": _list(page.get("source_ids")),
        }
        closure_errors = _page_reference_errors(state, refs)
        if closure_errors:
            decisions.append(_decision("REVIEW_REQUIRED", "knowledge_page", page_id, None, "page reference closure is incomplete: " + "; ".join(closure_errors)))
            continue
        content = _text(page.get("content"))
        if not content:
            decisions.append(_decision("REVIEW_REQUIRED", "knowledge_page", page_id, None, "strong-model synthesis content is missing"))
            continue
        path = _safe_kb_path(state["kb_root"], state["paths"]["pages"] / f"{page_id}.md")
        owned = f"<!-- GENERATED KNOWLEDGE PAGE; page_id: {page_id}; DO NOT EDIT MANIFEST -->\n"
        if path.exists() and not path.read_text(encoding="utf-8").startswith(owned):
            raise LifecycleError(f"refusing to overwrite unowned Knowledge Page: {path}")
        page_payloads[path.relative_to(state["kb_root"]).as_posix()] = owned + content + "\n"
        manifests_by_id[page_id] = {
            "page_id": page_id, **refs,
            "content_path": path.relative_to(state["kb_root"]).as_posix(),
            "content_digest": digest(content),
            "generated_from_digest": digest(_page_source_model(state, refs)),
            "stale": False,
        }
        decisions.append(_decision("ADMIT", "knowledge_page", page_id, page_id, "closed projection manifest"))
    manifests = [manifests_by_id[key] for key in sorted(manifests_by_id)]
    manifest = {"schema_version": PAGE_MANIFEST_SCHEMA, "owner": PAGE_OWNER, "pages": manifests}
    page_payloads[state["paths"]["page_manifest"].relative_to(state["kb_root"]).as_posix()] = stable_json(manifest)
    lines = ["# Knowledge Pages", "", "<!-- GENERATED PROJECTION. SOURCE OF TRUTH: Business Map -->", ""]
    lines.extend(
        f"- [{row['page_id']}]({Path(os.path.relpath(state['kb_root'] / row['content_path'], state['paths']['page_index'].parent)).as_posix()})"
        for row in manifests
    )
    page_payloads[state["paths"]["page_index"].relative_to(state["kb_root"]).as_posix()] = "\n".join(lines) + "\n"
    state["page_payloads"] = page_payloads
    state["prospective_page_manifest"] = manifest


def project_pages(kb_root: Path, *, write: bool = True) -> dict[str, Any]:
    state = _load_state(kb_root)
    manifest_path = state["paths"]["page_manifest"]
    if not manifest_path.exists():
        return {"status": "passed", "page_count": 0, "stale_page_ids": []}
    manifest = _owned_page_manifest(manifest_path, state["kb_root"])
    _ensure_owned_page_index(state["paths"]["page_index"])
    stale: list[str] = []
    for page in manifest.get("pages", []):
        refs = {key: _list(page.get(key)) for key in ("subject_entity_ids", "claim_ids", "relationship_ids", "gap_ids", "source_ids")}
        try:
            content_path = _safe_kb_path(state["kb_root"], state["kb_root"] / _text(page.get("content_path")))
            expected_owner = f"<!-- GENERATED KNOWLEDGE PAGE; page_id: {_text(page.get('page_id'))}; DO NOT EDIT MANIFEST -->"
            closure_errors = _page_reference_errors(state, refs)
        except LifecycleError:
            page["stale"] = True
        else:
            body = ""
            if content_path.is_file():
                lines = content_path.read_text(encoding="utf-8").splitlines()
                if lines and lines[0] == expected_owner:
                    body = "\n".join(lines[1:]).strip()
            page["stale"] = (
                not content_path.is_file()
                or bool(closure_errors)
                or not content_path.read_text(encoding="utf-8").startswith(expected_owner + "\n")
                or digest(body) != page.get("content_digest")
                or digest(_page_source_model(state, refs)) != page.get("generated_from_digest")
            )
        if page.get("stale"):
            stale.append(_text(page.get("page_id")))
    if write:
        _write_if_changed(manifest_path, stable_json(manifest))
        lines = ["# Knowledge Pages", "", "<!-- GENERATED PROJECTION. SOURCE OF TRUTH: Business Map -->", ""]
        lines.extend(
            f"- [{row['page_id']}]({Path(os.path.relpath(kb_root / row['content_path'], state['paths']['page_index'].parent)).as_posix()})"
            for row in manifest.get("pages", [])
        )
        _write_if_changed(state["paths"]["page_index"], "\n".join(lines) + "\n")
    return {"status": "failed" if stale else "passed", "page_count": len(manifest.get("pages", [])), "stale_page_ids": sorted(stale)}


def _admission_result(
    kb_root: Path, decision_path: Path, tx_path: Path, decision: Mapping[str, Any],
    *, replay: bool, migration_applied: bool,
) -> dict[str, Any]:
    rows = decision.get("decisions", [])
    counts = Counter(_text(item.get("decision")) for item in rows if isinstance(item, Mapping))
    return {
        "status": "passed", "execution_status": "passed",
        "knowledge_status": _knowledge_status(rows), "operation": "PROMOTE",
        "candidate_pack_id": decision.get("candidate_pack_id"),
        "candidate_schema_version": decision.get("candidate_schema_version"),
        "admitted_schema_version": decision.get("admitted_as_schema_version"),
        "legacy_migration_applied": migration_applied,
        "idempotent_replay": replay,
        "decision_counts": {key: counts.get(key, 0) for key in sorted(DECISIONS)},
        "changed_canonical_artifacts": [] if replay else list(decision.get("changed_canonical_artifacts", [])),
        "decision_artifact": decision_path.relative_to(kb_root).as_posix(),
        "transaction": tx_path.relative_to(kb_root).as_posix(),
        "decisions": rows,
    }


def _promote_with_lock_held(kb_root: Path, pack: Mapping[str, Any], *, failure_injection: str | None = None) -> dict[str, Any]:
    errors = validate_pack(pack)
    if errors:
        raise LifecycleError("; ".join(errors))
    state = _load_state(kb_root)
    state["conflicts"], conflict_errors = extract_json_from_markdown(state["paths"]["conflicts"])
    if conflict_errors:
        raise LifecycleError("; ".join(conflict_errors))
    pack_id = _text(pack["candidate_pack_id"])
    pack_path = state["paths"]["candidates"] / f"{pack_id}.json"
    decision_path = state["paths"]["decisions"] / f"{pack_id}.json"
    tx_root = state["paths"]["transactions"] / pack_id
    tx_path = tx_root / "transaction.json"
    original_schema_version = _text(pack.get("schema_version"))
    original_pack_digest = digest(pack)
    canonical_pack = _canonical(dict(pack))
    if pack_path.exists():
        if json.loads(pack_path.read_text(encoding="utf-8")) != canonical_pack:
            raise LifecycleError(f"candidate_pack_id collision: {pack_id}")
        if tx_path.is_file():
            tx = json.loads(tx_path.read_text(encoding="utf-8"))
            if tx.get("candidate_pack_id") != pack_id or tx.get("candidate_pack_digest") != original_pack_digest:
                raise LifecycleError(f"transaction pack identity mismatch: {pack_id}")
            if tx.get("status") == "committed":
                prior = _load_committed_result(
                    state, tx_root, tx, decision_path,
                    pack_id=pack_id, pack_digest=original_pack_digest,
                )
                prior.setdefault("candidate_schema_version", original_schema_version)
                prior.setdefault("admitted_as_schema_version", tx.get("admitted_as_schema_version") or original_schema_version)
                return _admission_result(
                    kb_root, decision_path, tx_path, prior, replay=True,
                    migration_applied=bool(tx.get("legacy_migration_applied")),
                )
            if tx.get("status") in {"prepared", "publishing"}:
                prior = _publish_or_resume_transaction(state, tx_root, tx, decision_path, failure_injection)
                prior.setdefault("candidate_schema_version", original_schema_version)
                prior.setdefault("admitted_as_schema_version", tx.get("admitted_as_schema_version") or original_schema_version)
                return _admission_result(
                    kb_root, decision_path, tx_path, prior, replay=True,
                    migration_applied=bool(tx.get("legacy_migration_applied")),
                )
            raise LifecycleError(f"invalid transaction status for candidate_pack_id: {pack_id}")
        if (
            decision_path.exists()
            and original_schema_version == PACK_SCHEMA_V1
            and _is_original_v1_candidate(pack)
            and not tx_root.exists()
        ):
            return _load_legacy_pre_transaction_result(
                kb_root, decision_path, pack_id=pack_id, pack_digest=original_pack_digest,
            )
        if decision_path.exists():
            raise LifecycleError(f"admission Decision has no transaction provenance: {pack_id}")
        # Candidate persistence precedes prospective preparation. An identical
        # pack with no transaction is safe to recompute from current canonical.
    elif tx_path.exists() or decision_path.exists():
        raise LifecycleError(f"historical Candidate artifact is missing: {pack_id}")

    migration_metadata: dict[str, Any] | None = None
    admission_pack = dict(pack)
    if original_schema_version == PACK_SCHEMA_V1:
        admission_pack, migration_metadata = normalize_v1_candidate(state, pack)
    _validate_target_binding(state, admission_pack)
    _write_if_changed(pack_path, stable_json(canonical_pack))
    if failure_injection == "candidate_persisted":
        raise LifecycleError("injected failure after candidate persisted")

    decisions: list[dict[str, Any]] = []
    actions_by_target = {
        (_text(item.get("record_type")), _text(item.get("target") or item.get("candidate_id"))): _text(item.get("action"))
        for item in admission_pack.get("proposed_actions", [])
        if isinstance(item, Mapping) and _text(item.get("target") or item.get("candidate_id"))
    }
    pack = admission_pack
    ontology_updates = pack.get("ontology_updates", {})
    if ontology_updates not in ({}, None) and not isinstance(ontology_updates, Mapping):
        raise LifecycleError("ontology_updates must be an object")
    if isinstance(ontology_updates, Mapping):
        for key in ("node_types", "edge_types"):
            additions = ontology_updates.get(key, [])
            if not isinstance(additions, list) or any(not _text(item) for item in additions):
                raise LifecycleError(f"ontology_updates.{key} must be non-empty strings")
            current = {_text(item) for item in state["ontology"].get(key, [])}
            for addition in sorted({_text(item) for item in additions}):
                candidate_id = f"{key}:{addition}"
                if addition in current:
                    decisions.append(_decision("ADMIT", "ontology", candidate_id, candidate_id, "existing ontology term reused"))
                elif pack["origin"] in {"explicit_build", "explicit_maintain"}:
                    current.add(addition)
                    state["ontology_changed"] = True
                    decisions.append(_decision("ADMIT", "ontology", candidate_id, candidate_id, "explicit ontology construction operation"))
                else:
                    decisions.append(_decision("REVIEW_REQUIRED", "ontology", candidate_id, None, "incidental promotion cannot silently extend ontology"))
            state["ontology"][key] = sorted(current)
        predicate_updates = ontology_updates.get("claim_predicates", {})
        if not isinstance(predicate_updates, Mapping):
            raise LifecycleError("ontology_updates.claim_predicates must be an object")
        current_predicates = state["ontology"].get("claim_predicates", {})
        if not isinstance(current_predicates, Mapping):
            current_predicates = {}
        current_predicates = dict(current_predicates)
        for predicate, semantics in sorted(predicate_updates.items()):
            if not isinstance(semantics, Mapping) or semantics.get("cardinality") not in {"single", "multi"}:
                raise LifecycleError(f"invalid claim predicate semantics: {predicate}")
            candidate_id = f"claim_predicates:{predicate}"
            if pack["origin"] not in {"explicit_build", "explicit_maintain"} and predicate not in current_predicates:
                decisions.append(_decision("REVIEW_REQUIRED", "ontology", candidate_id, None, "incidental promotion cannot extend predicate semantics"))
                continue
            current_predicates[str(predicate)] = dict(semantics)
            state["ontology_changed"] = True
            decisions.append(_decision("ADMIT", "ontology", candidate_id, candidate_id, "predicate semantics admitted"))
        state["ontology"]["claim_predicates"] = current_predicates
    source_by_id = {_text(item.get("source_id")): item for item in state["sources"]}
    source_identity = {_source_identity(item): _text(item.get("source_id")) for item in state["sources"]}
    source_id_map: dict[str, str] = {}
    for raw in sorted(pack["sources"], key=lambda item: json.dumps(_canonical(item), ensure_ascii=False, sort_keys=True)):
        candidate = _normalize_source(raw, _text(pack["origin"]), _text(pack["created_at"]))
        candidate_ref = _text(raw.get("source_id")) or candidate["source_id"]
        source_action = _text(raw.get("proposed_action") or actions_by_target.get(("source", candidate_ref)) or "add")
        existing_id = source_identity.get(_source_identity(candidate)) or (candidate["source_id"] if candidate["source_id"] in source_by_id else None)
        if source_action == "reject":
            decisions.append(_decision("REJECT", "source", candidate_ref, None, "source candidate explicitly rejected"))
            continue
        if source_action == "defer":
            decisions.append(_decision("REVIEW_REQUIRED", "source", candidate_ref, None, "source candidate explicitly deferred"))
            continue
        if source_action == "update" and not existing_id:
            decisions.append(_decision("REVIEW_REQUIRED", "source", candidate_ref, None, "source update target does not exist"))
            continue
        if source_action == "supersede":
            supersedes_id = _text(raw.get("supersedes"))
            if not supersedes_id or supersedes_id not in source_by_id:
                decisions.append(_decision("REVIEW_REQUIRED", "source", candidate_ref, None, "source supersession target does not exist"))
                continue
            existing_id = supersedes_id
        if existing_id:
            if candidate["source_id"] in source_by_id and _source_identity(source_by_id[candidate["source_id"]]) != _source_identity(candidate):
                raise LifecycleError(f"source_id collision with different identity: {candidate['source_id']}")
            existing = source_by_id[existing_id]
            if source_action not in {"update", "supersede"} and _text(candidate.get("content_digest")) != _text(existing.get("content_digest")):
                raise LifecycleError(f"source identity changed content without reviewed update: {candidate_ref}")
            if source_action in {"update", "supersede"}:
                if candidate.get("review_status") != "reviewed":
                    decisions.append(_decision("REVIEW_REQUIRED", "source", candidate_ref, existing_id, "source update requires reviewed evidence"))
                    continue
                changed_source = (
                    _text(candidate.get("content_digest")) != _text(existing.get("content_digest"))
                    or _text(candidate.get("version")) != _text(existing.get("version"))
                )
                if changed_source:
                    invalidate_source_dependencies(state, [existing_id])
                existing.update(candidate)
                existing.update({"source_id": existing_id, "knowledge_freshness": "current"})
                existing.pop("observed_content_digest", None)
                source_id_map[candidate_ref] = existing_id
                decisions.append(_decision("SUPERSEDE", "source", candidate_ref, existing_id, "reviewed source supersession" if source_action == "supersede" else "reviewed source version replaced prior content"))
                continue
            source_id_map[candidate_ref] = existing_id
            decisions.append(_decision("ADMIT", "source", candidate_ref, existing_id, "duplicate source identity reused"))
            continue
        source_by_id[candidate["source_id"]] = candidate
        source_identity[_source_identity(candidate)] = candidate["source_id"]
        source_id_map[candidate_ref] = candidate["source_id"]
        decisions.append(_decision("ADMIT", "source", candidate_ref, candidate["source_id"], "new source identity"))
    state["sources"] = sorted(source_by_id.values(), key=lambda item: _text(item.get("source_id")))

    claim_by_id = {_text(item.get("claim_id")): item for item in state["claims"]}
    semantic_by = {_claim_semantic(item): _text(item.get("claim_id")) for item in state["claims"]}
    subject_predicate: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in state["claims"]:
        subject_predicate.setdefault(_claim_semantic(item)[:2], []).append(item)
    claim_id_map: dict[str, str] = {}
    for raw in sorted(pack["claims"], key=lambda item: json.dumps(_canonical(item), ensure_ascii=False, sort_keys=True)):
        row = dict(raw)
        conflict_id_for_decision: str | None = None
        semantic = _claim_semantic(row)
        candidate_ref = _text(row.get("claim_id")) or stable_id("CLM", *semantic)
        action = _text(row.get("proposed_action") or actions_by_target.get(("claim", candidate_ref)) or "add")
        if action == "reject":
            decisions.append(_decision("REJECT", "claim", candidate_ref, None, "candidate explicitly rejected"))
            continue
        if action == "defer":
            decisions.append(_decision("REVIEW_REQUIRED", "claim", candidate_ref, None, "candidate explicitly deferred"))
            continue
        if not all(semantic):
            decisions.append(_decision("REJECT", "claim", candidate_ref, None, "subject/predicate/object are required"))
            continue
        source_refs = [source_id_map.get(item, item) for item in _list(row.get("source_ids"))]
        row["source_ids"] = sorted(set(source_refs))
        row["claim_id"] = stable_id("CLM", *semantic)
        existing_id = semantic_by.get(semantic)
        if existing_id:
            existing_claim = claim_by_id[existing_id]
            refresh_sources = [source_by_id.get(item) for item in row["source_ids"]]
            if action == "update":
                if row.get("review_status") != "reviewed" or not refresh_sources or not all(item is not None and _safe_source(item) for item in refresh_sources):
                    decisions.append(_decision("REVIEW_REQUIRED", "claim", candidate_ref, existing_id, "claim update requires reviewed evidence closure"))
                    continue
                existing_claim.update(row)
                existing_claim.update({"claim_id": existing_id, "review_status": "reviewed", "knowledge_status": "current"})
                claim_id_map[candidate_ref] = existing_id
                decisions.append(_decision("ADMIT", "claim", candidate_ref, existing_id, "existing semantic claim updated with reviewed evidence"))
                continue
            if (
                existing_claim.get("knowledge_status") == "stale"
                and row.get("review_status") == "reviewed"
                and refresh_sources
                and all(item is not None and _safe_source(item) for item in refresh_sources)
            ):
                existing_claim.update(row)
                existing_claim.update({"claim_id": existing_id, "review_status": "reviewed", "knowledge_status": "current", "refresh_required": False})
            claim_id_map[candidate_ref] = existing_id
            kind, reason = _reuse_claim_decision(existing_claim)
            decision_row = _decision(kind, "claim", candidate_ref, existing_id, "stale claim refreshed" if kind == "ADMIT" and existing_claim.get("refresh_required") is False else reason)
            if kind == "CONFLICT":
                decision_row["conflict_id"] = _find_open_conflict_for_claim(state["conflicts"], existing_id)
            decisions.append(decision_row)
            continue
        if action == "update":
            decisions.append(_decision("REVIEW_REQUIRED", "claim", candidate_ref, None, "claim update target does not exist"))
            continue
        sources = [source_by_id.get(item) for item in row["source_ids"]]
        safe = bool(sources) and all(item is not None and _safe_source(item) for item in sources)
        static_only = bool(sources) and all(item and item.get("evidence_level") == "static_code_evidence" for item in sources)
        decision_fields_closed = True
        if row.get("claim_type") == "decision":
            decision_fields_closed = (
                bool(_text(row.get("rationale")))
                and isinstance(row.get("alternatives"), list)
                and bool(_text(row.get("scope")))
                and bool(_text(row.get("effective_from")))
            )
            safe = safe and decision_fields_closed
        contradictions = [item for item in subject_predicate.get(semantic[:2], []) if _predicate_cardinality(state["ontology"], semantic[1]) == "single" and _text(item.get("object")) != semantic[2] and item.get("review_status") == "reviewed" and item.get("knowledge_status", "current") == "current" and _intervals_overlap(item, row)]
        supersedes_id = _text(row.get("supersedes"))
        supersession_target = claim_by_id.get(supersedes_id)
        valid_supersession = bool(
            supersession_target
            and _claim_semantic(supersession_target)[:2] == semantic[:2]
            and supersession_target.get("review_status") == "reviewed"
            and supersession_target.get("knowledge_status", "current") == "current"
        )
        if action == "supersede" and safe and row.get("review_status") == "reviewed" and valid_supersession:
            previous = claim_by_id[supersedes_id]
            previous.update({"review_status": "deprecated", "knowledge_status": "superseded", "superseded_by": row["claim_id"]})
            row.update({"review_status": "reviewed", "knowledge_status": "current", "supersedes": supersedes_id})
            decision, reason = "SUPERSEDE", "explicit evidence-backed supersession"
        elif action == "supersede":
            row.update({"review_status": "review_required", "knowledge_status": "review_required"})
            decision, reason = "REVIEW_REQUIRED", "supersession target or evidence closure is invalid"
            state["gaps"].append(_gap(stable_id("GAP", row["claim_id"]), reason, [row["claim_id"]], row["source_ids"]))
        elif action == "conflict" and not (safe and row.get("review_status") == "reviewed"):
            row.update({"review_status": "review_required", "knowledge_status": "review_required"})
            decision, reason = "REVIEW_REQUIRED", "explicit conflict requires reviewed evidence closure"
            state["gaps"].append(_gap(stable_id("GAP", row["claim_id"]), reason, [row["claim_id"]], row["source_ids"]))
        elif action == "conflict" or contradictions:
            row.update({"review_status": "conflict", "knowledge_status": "conflict", "business_verified": False, "runtime_verified": False})
            decision = "CONFLICT"
            reason = "contradicts current reviewed claim; last-write-wins forbidden"
            existing_claim_ids = sorted(_text(item.get("claim_id")) for item in contradictions)
            conflict_claim_ids = set(existing_claim_ids) | {row["claim_id"]}
            subject_key = semantic[0].casefold()
            conflict_entity_ids = {
                _text(item.get("id") or item.get("node_id"))
                for item in state["nodes"]
                if conflict_claim_ids.intersection(_list(item.get("claim_ids")))
                or subject_key in {
                    _text(item.get("id") or item.get("node_id")).casefold(),
                    _text(item.get("label")).casefold(),
                    _text(item.get("canonical_key") or (item.get("business_identity") or {}).get("canonical_key")).casefold(),
                }
            }
            for entity_candidate in pack["entity_candidates"]:
                candidate_claim_ids = {claim_id_map.get(item, item) for item in _list(entity_candidate.get("claim_ids"))}
                if conflict_claim_ids.intersection(candidate_claim_ids):
                    entity_namespace, entity_type, entity_key = _entity_identity(entity_candidate, state)
                    conflict_entity_ids.add(stable_id("ENT", entity_namespace, entity_type, entity_key))
            conflict_id_for_decision = stable_id("CONFLICT", *semantic[:2], semantic[2])
            conflict = {
                "conflict_id": conflict_id_for_decision, "conflict_type": "claim_value",
                "subject": semantic[0], "predicate": semantic[1],
                "candidate_claim_id": row["claim_id"], "existing_claim_ids": existing_claim_ids,
                "claim_ids": sorted(conflict_claim_ids), "candidate_ids": [candidate_ref],
                "values": sorted({_text(item.get("object")) for item in contradictions} | {semantic[2]}),
                "source_ids": sorted({sid for claim in [*contradictions, row] for sid in _list(claim.get("source_ids"))}),
                "status": "open", "review_status": "conflict",
                "created_from_candidate_pack": pack_id, "created_at": _text(pack.get("created_at")),
            }
            if conflict_entity_ids:
                conflict["entity_ids"] = sorted(conflict_entity_ids)
                conflict["subject_entity_ids"] = sorted(conflict_entity_ids)
            state["conflicts"].append(conflict)
        elif safe and row.get("review_status") == "reviewed" and not static_only:
            row.update({"review_status": "reviewed", "knowledge_status": "current"})
            decision, reason = "ADMIT", "reviewed evidence closure is safe"
        else:
            row.update({"review_status": "review_required", "knowledge_status": "review_required", "business_verified": False if static_only else bool(row.get("business_verified")), "runtime_verified": False if static_only else bool(row.get("runtime_verified"))})
            decision, reason = "REVIEW_REQUIRED", "evidence qualification is incomplete"
            gap_reason = "static evidence cannot prove business/runtime truth" if static_only else ("decision claim requires rationale/alternatives/scope/effective_from" if row.get("claim_type") == "decision" and not decision_fields_closed else "claim requires reviewed evidence closure")
            state["gaps"].append(_gap(stable_id("GAP", row["claim_id"]), gap_reason, [row["claim_id"]], row["source_ids"]))
        row.setdefault("claim_text", f"{semantic[0]} {semantic[1]} {semantic[2]}")
        row.setdefault("claim_type", "concept")
        row.setdefault("public_output_allowed", False)
        claim_by_id[row["claim_id"]] = row
        semantic_by[semantic] = row["claim_id"]
        subject_predicate.setdefault(semantic[:2], []).append(row)
        claim_id_map[candidate_ref] = row["claim_id"]
        decision_row = _decision(decision, "claim", candidate_ref, row["claim_id"], reason)
        if conflict_id_for_decision:
            decision_row["conflict_id"] = conflict_id_for_decision
        decisions.append(decision_row)
    state["claims"] = sorted(claim_by_id.values(), key=lambda item: _text(item.get("claim_id")))

    # Same-Pack refresh restores only derived facts whose complete claim
    # closure is current again. Projections remain stale until PROJECT.
    for node in state["nodes"]:
        refs = _list(node.get("claim_ids"))
        if node.get("freshness_invalidated") is True and refs and all(claim_by_id.get(item, {}).get("review_status") == "reviewed" and claim_by_id.get(item, {}).get("knowledge_status", "current") == "current" for item in refs):
            node.update({"review_status": "reviewed", "knowledge_status": "current"})
            node.pop("freshness_invalidated", None)
    current_node_ids = {_text(row.get("id") or row.get("node_id")) for row in state["nodes"] if row.get("review_status") == "reviewed" and row.get("knowledge_status", "current") == "current"}
    for edge in state["edges"]:
        refs = _list(edge.get("claim_ids"))
        if edge.get("freshness_invalidated") is True and refs and _text(edge.get("source")) in current_node_ids and _text(edge.get("target")) in current_node_ids and all(claim_by_id.get(item, {}).get("review_status") == "reviewed" and claim_by_id.get(item, {}).get("knowledge_status", "current") == "current" for item in refs):
            edge.update({"review_status": "reviewed", "knowledge_status": "current"})
            edge.pop("freshness_invalidated", None)

    node_by_id = {_text(item.get("id") or item.get("node_id")): item for item in state["nodes"]}
    identity_by = {}
    for item in state["nodes"]:
        key = _entity_identity(item, state)
        if key[2]:
            identity_by[key] = _text(item.get("id") or item.get("node_id"))
    node_id_map: dict[str, str] = {}
    node_types = set(state["ontology"].get("node_types", [])) if isinstance(state["ontology"], Mapping) else set()
    for raw in sorted(pack["entity_candidates"], key=lambda item: json.dumps(_canonical(item), ensure_ascii=False, sort_keys=True)):
        candidate_ref = _text(raw.get("id") or raw.get("candidate_id"))
        action = _text(raw.get("proposed_action") or actions_by_target.get(("entity", candidate_ref)) or "add")
        if action == "reject":
            decisions.append(_decision("REJECT", "entity", candidate_ref, None, "entity candidate explicitly rejected"))
            continue
        if action == "defer":
            decisions.append(_decision("REVIEW_REQUIRED", "entity", candidate_ref, None, "entity candidate explicitly deferred"))
            continue
        namespace, node_type, canonical_key = _entity_identity(raw, state)
        identity = raw.get("business_identity") if isinstance(raw.get("business_identity"), Mapping) else {}
        node_id = stable_id("ENT", namespace, node_type, canonical_key)
        candidate_ref = candidate_ref or node_id
        existing_id = identity_by.get((namespace, node_type, canonical_key))
        if action == "conflict":
            conflict_id = stable_id("CONFLICT", "entity_identity", namespace, node_type, canonical_key, candidate_ref)
            state["conflicts"].append({
                "conflict_id": conflict_id, "conflict_type": "entity_identity",
                "subject": canonical_key or candidate_ref, "predicate": "canonical_identity",
                "entity_ids": [existing_id] if existing_id else [],
                "claim_ids": [claim_id_map.get(item, item) for item in _list(raw.get("claim_ids"))],
                "source_ids": [source_id_map.get(item, item) for item in _list(raw.get("source_ids"))],
                "candidate_ids": [candidate_ref], "values": [canonical_key] if canonical_key else [],
                "status": "open", "review_status": "conflict",
                "created_from_candidate_pack": pack_id, "created_at": _text(pack.get("created_at")),
            })
            decision_row = _decision("CONFLICT", "entity", candidate_ref, existing_id, "explicit entity identity conflict retained for review")
            decision_row["conflict_id"] = conflict_id
            decisions.append(decision_row)
            continue
        if action == "update" and not existing_id:
            decisions.append(_decision("REVIEW_REQUIRED", "entity", candidate_ref, None, "entity update target does not exist"))
            continue
        if existing_id:
            refs = [claim_id_map.get(item, item) for item in _list(raw.get("claim_ids"))]
            claims = [claim_by_id.get(item) for item in refs]
            if refs and all(item and item.get("review_status") == "reviewed" and item.get("knowledge_status", "current") == "current" for item in claims):
                existing = node_by_id[existing_id]
                union_refs = sorted(set(_list(existing.get("claim_ids"))) | set(refs))
                union_claims = [claim_by_id[item] for item in union_refs]
                existing.update({"claim_ids": union_refs, "source_ids": sorted({sid for claim in union_claims for sid in _list(claim.get("source_ids"))}), "review_status": "reviewed", "knowledge_status": "current"})
                if "coverage_not_applicable" in raw:
                    existing["coverage_not_applicable"] = sorted(set(_list(raw.get("coverage_not_applicable"))))
            elif refs:
                decisions.append(_decision("REVIEW_REQUIRED", "entity", candidate_ref, existing_id, "duplicate identity has unreviewed claim refs"))
                continue
            node_id_map[candidate_ref] = existing_id
            decisions.append(_decision("ADMIT", "entity", candidate_ref, existing_id, "duplicate canonical identity reused"))
            continue
        refs = [claim_id_map.get(item, item) for item in _list(raw.get("claim_ids"))]
        claims = [claim_by_id.get(item) for item in refs]
        safe = bool(canonical_key and node_type in node_types and claims) and all(item and item.get("review_status") == "reviewed" and item.get("knowledge_status", "current") == "current" for item in claims)
        if not safe:
            decisions.append(_decision("REVIEW_REQUIRED", "entity", candidate_ref, None, "identity, ontology or reviewed claim closure incomplete"))
            state["gaps"].append(_gap(stable_id("GAP", candidate_ref), "entity admission incomplete", refs, _list(raw.get("source_ids"))))
            continue
        glossary = raw.get("context_glossary") if isinstance(raw.get("context_glossary"), Mapping) else {}
        definition = _text(glossary.get("short_definition"))
        definition_ref = claim_id_map.get(_text(glossary.get("claim_id")), _text(glossary.get("claim_id")))
        if definition and (len(definition) > MAX_SHORT_DEFINITION or definition_ref not in refs):
            decisions.append(_decision("REVIEW_REQUIRED", "entity", candidate_ref, None, "context glossary definition is unbounded or lacks claim closure"))
            continue
        source_refs = sorted({source for claim in claims for source in _list(claim.get("source_ids"))})
        node = {
            "id": node_id, "label": _text(raw.get("label")), "type": node_type,
            "namespace": namespace, "business_identity": {**dict(identity), "namespace": namespace, "canonical_key": canonical_key},
            "source_ids": source_refs, "claim_ids": refs, "review_status": "reviewed",
            "evidence_status": _text(raw.get("evidence_status") or "business_verified"),
            "knowledge_status": "current", "context_priority": raw.get("context_priority"),
        }
        if definition:
            node["context_glossary"] = {"preferred_term": _text(glossary.get("preferred_term") or node["label"]), "short_definition": definition, "claim_id": definition_ref}
        if raw.get("coverage_not_applicable"):
            node["coverage_not_applicable"] = sorted(set(_list(raw.get("coverage_not_applicable"))))
        node_by_id[node_id] = node
        identity_by[(namespace, node_type, canonical_key)] = node_id
        node_id_map[candidate_ref] = node_id
        decisions.append(_decision("ADMIT", "entity", candidate_ref, node_id, "unique identity with reviewed claim closure"))
    state["nodes"] = sorted(node_by_id.values(), key=lambda item: _text(item.get("id")))

    edge_by_key = {(_text(item.get("source")), _text(item.get("type")), _text(item.get("target"))): item for item in state["edges"]}
    edge_types = set(state["ontology"].get("edge_types", [])) if isinstance(state["ontology"], Mapping) else set()
    for raw in sorted(pack["relationship_candidates"], key=lambda item: json.dumps(_canonical(item), ensure_ascii=False, sort_keys=True)):
        source = node_id_map.get(_text(raw.get("source")), _text(raw.get("source")))
        target = node_id_map.get(_text(raw.get("target")), _text(raw.get("target")))
        edge_type = _text(raw.get("type"))
        candidate_ref = _text(raw.get("id")) or stable_id("REL", source, edge_type, target)
        action = _text(raw.get("proposed_action") or actions_by_target.get(("relationship", candidate_ref)) or "add")
        if action == "reject":
            decisions.append(_decision("REJECT", "relationship", candidate_ref, None, "relationship candidate explicitly rejected"))
            continue
        if action == "defer":
            decisions.append(_decision("REVIEW_REQUIRED", "relationship", candidate_ref, None, "relationship candidate explicitly deferred"))
            continue
        if edge_type not in edge_types:
            raise LifecycleError(f"relationship candidate uses unknown ontology relation: {edge_type}")
        key = (source, edge_type, target)
        if action == "conflict" and key in edge_by_key:
            existing_edge_id = _text(edge_by_key[key].get("id"))
            conflict_id = stable_id("CONFLICT", "relationship", source, edge_type, target, candidate_ref)
            state["conflicts"].append({
                "conflict_id": conflict_id, "conflict_type": "relationship",
                "subject": source, "predicate": edge_type,
                "entity_ids": sorted({source, target}), "relationship_ids": [existing_edge_id],
                "claim_ids": [claim_id_map.get(item, item) for item in _list(raw.get("claim_ids"))],
                "source_ids": [source_id_map.get(item, item) for item in _list(raw.get("source_ids"))],
                "candidate_ids": [candidate_ref], "values": [target],
                "status": "open", "review_status": "conflict",
                "created_from_candidate_pack": pack_id, "created_at": _text(pack.get("created_at")),
            })
            decision_row = _decision("CONFLICT", "relationship", candidate_ref, existing_edge_id, "existing relationship retained as unresolved conflict")
            decision_row["conflict_id"] = conflict_id
            decisions.append(decision_row)
            continue
        if action == "update" and key not in edge_by_key:
            decisions.append(_decision("REVIEW_REQUIRED", "relationship", candidate_ref, None, "relationship update target does not exist"))
            continue
        if key in edge_by_key:
            refs = [claim_id_map.get(item, item) for item in _list(raw.get("claim_ids"))]
            claims = [claim_by_id.get(item) for item in refs]
            if refs and all(item and item.get("review_status") == "reviewed" and item.get("knowledge_status", "current") == "current" for item in claims):
                existing_edge = edge_by_key[key]
                union_refs = sorted(set(_list(existing_edge.get("claim_ids"))) | set(refs))
                union_claims = [claim_by_id[item] for item in union_refs]
                existing_edge.update({"claim_ids": union_refs, "source_ids": sorted({sid for claim in union_claims for sid in _list(claim.get("source_ids"))}), "review_status": "reviewed", "knowledge_status": "current"})
            elif refs:
                decisions.append(_decision("REVIEW_REQUIRED", "relationship", candidate_ref, _text(edge_by_key[key].get("id")), "duplicate relationship has unreviewed claim refs"))
                continue
            decisions.append(_decision("ADMIT", "relationship", candidate_ref, _text(edge_by_key[key].get("id")), "duplicate relationship reused"))
            continue
        refs = [claim_id_map.get(item, item) for item in _list(raw.get("claim_ids"))]
        claims = [claim_by_id.get(item) for item in refs]
        safe = source in node_by_id and target in node_by_id and edge_type in edge_types and bool(claims) and all(item and item.get("review_status") == "reviewed" and item.get("knowledge_status", "current") == "current" for item in claims)
        if not safe:
            decisions.append(_decision("REVIEW_REQUIRED", "relationship", candidate_ref, None, "endpoint, ontology or reviewed claim closure incomplete"))
            state["gaps"].append(_gap(stable_id("GAP", candidate_ref), "relationship admission incomplete", refs, []))
            continue
        edge_id = stable_id("REL", *key)
        edge = {"id": edge_id, "source": source, "target": target, "type": edge_type, "claim_ids": refs, "source_ids": sorted({sid for claim in claims for sid in _list(claim.get("source_ids"))}), "review_status": "conflict" if action == "conflict" else "reviewed", "knowledge_status": "conflict" if action == "conflict" else "current"}
        edge_by_key[key] = edge
        decision_row = _decision("CONFLICT" if action == "conflict" else "ADMIT", "relationship", candidate_ref, edge_id, "explicit relationship conflict" if action == "conflict" else "reviewed relationship closure")
        if action == "conflict":
            conflict_id = stable_id("CONFLICT", "relationship", source, edge_type, target, candidate_ref)
            state["conflicts"].append({
                "conflict_id": conflict_id, "conflict_type": "relationship",
                "subject": source, "predicate": edge_type, "entity_ids": sorted({source, target}),
                "relationship_ids": [edge_id], "claim_ids": refs, "source_ids": edge["source_ids"],
                "candidate_ids": [candidate_ref], "values": [target], "status": "open",
                "review_status": "conflict", "created_from_candidate_pack": pack_id,
                "created_at": _text(pack.get("created_at")),
            })
            decision_row["conflict_id"] = conflict_id
        decisions.append(decision_row)
    state["edges"] = sorted(edge_by_key.values(), key=lambda item: _text(item.get("id")))

    superseded_claim_ids = {
        _text(item.get("claim_id"))
        for item in state["claims"]
        if item.get("knowledge_status") == "superseded"
    }
    for node in state["nodes"]:
        if superseded_claim_ids.intersection(_list(node.get("claim_ids"))):
            node.update({"knowledge_status": "stale", "review_status": "review_required"})
    for edge in state["edges"]:
        if superseded_claim_ids.intersection(_list(edge.get("claim_ids"))):
            edge.update({"knowledge_status": "stale", "review_status": "review_required"})

    gap_by = {_text(item.get("gap_id")): item for item in state["gaps"] if _text(item.get("gap_id"))}
    for raw in pack["verification_gap_candidates"]:
        gap_id = _text(raw.get("gap_id")) or stable_id("GAP", raw.get("reason"), *_list(raw.get("claim_ids")))
        action = _text(raw.get("proposed_action") or actions_by_target.get(("verification_gap", gap_id)) or "add")
        if action == "reject":
            decisions.append(_decision("REJECT", "verification_gap", gap_id, None, "gap candidate explicitly rejected"))
            continue
        normalized = _gap(
            gap_id,
            _text(raw.get("reason") or raw.get("required_evidence") or "verification evidence required"),
            _list(raw.get("related_claim_ids") or raw.get("claim_ids")),
            _list(raw.get("related_source_ids") or raw.get("source_ids")),
            status=_text(raw.get("status") or "open"),
        )
        normalized.update(dict(raw))
        normalized["gap_id"] = gap_id
        normalized.setdefault("priority", "P2")
        normalized.setdefault("required_evidence", normalized["title"])
        claim_refs = {claim_id_map.get(item, item) for item in _list(normalized.get("related_claim_ids"))}
        source_refs = {source_id_map.get(item, item) for item in _list(normalized.get("related_source_ids"))}
        normalized["related_claim_ids"] = sorted(claim_refs)
        normalized["related_source_ids"] = sorted(source_refs)
        closed_refs = claim_refs <= set(claim_by_id) and source_refs <= set(source_by_id)
        if action == "conflict":
            normalized.update({"status": "open", "review_status": "conflict"})
            gap_by[gap_id] = normalized
            conflict_id = stable_id("CONFLICT", "verification", gap_id)
            state["conflicts"].append({
                "conflict_id": conflict_id, "conflict_type": "verification",
                "subject": gap_id, "predicate": "verification_evidence",
                "gap_ids": [gap_id], "claim_ids": sorted(claim_refs), "source_ids": sorted(source_refs),
                "candidate_ids": [gap_id], "values": [_text(normalized.get("reason") or normalized.get("required_evidence"))],
                "status": "open", "review_status": "conflict",
                "created_from_candidate_pack": pack_id, "created_at": _text(pack.get("created_at")),
            })
            decision_row = _decision("CONFLICT", "verification_gap", gap_id, gap_id, "gap candidate records conflicting verification evidence")
            decision_row["conflict_id"] = conflict_id
            decisions.append(decision_row)
        elif action == "supersede":
            target = _text(raw.get("supersedes"))
            if target and target in gap_by and target != gap_id and closed_refs:
                gap_by[target].update({"status": "superseded", "review_status": "deprecated", "superseded_by": gap_id})
                normalized["supersedes"] = target
                gap_by[gap_id] = normalized
                decisions.append(_decision("SUPERSEDE", "verification_gap", gap_id, gap_id, "explicit gap supersession admitted"))
            else:
                normalized.update({"status": "open", "review_status": "review_required"})
                gap_by[gap_id] = normalized
                decisions.append(_decision("REVIEW_REQUIRED", "verification_gap", gap_id, gap_id, "gap supersession target or reference closure is invalid"))
        elif action == "defer" or not closed_refs or not _text(normalized.get("required_evidence")):
            reason = "gap candidate explicitly deferred" if action == "defer" else "gap reference or evidence contract is incomplete"
            decisions.append(_decision("REVIEW_REQUIRED", "verification_gap", gap_id, gap_id, reason))
        elif action == "update" and gap_id not in gap_by:
            decisions.append(_decision("REVIEW_REQUIRED", "verification_gap", gap_id, None, "gap update target does not exist"))
        else:
            gap_by[gap_id] = normalized
            decisions.append(_decision("ADMIT", "verification_gap", gap_id, gap_id, "verification gap contract admitted"))
    for raw in pack["conflict_candidates"]:
        conflict_id = _text(raw.get("conflict_id")) or stable_id(
            "CONFLICT", raw.get("subject"), raw.get("predicate"), raw.get("candidate_claim_id")
        )
        if raw.get("proposed_action") == "reject":
            decisions.append(_decision("REJECT", "conflict", conflict_id, None, "conflict candidate explicitly rejected"))
            continue
        referenced_claims = {claim_id_map.get(item, item) for item in _list(raw.get("existing_claim_ids"))}
        candidate_claim = claim_id_map.get(_text(raw.get("candidate_claim_id")), _text(raw.get("candidate_claim_id")))
        if candidate_claim:
            referenced_claims.add(candidate_claim)
        if referenced_claims - set(claim_by_id):
            decisions.append(_decision("REVIEW_REQUIRED", "conflict", conflict_id, None, "conflict candidate has unknown claim refs"))
            continue
        row = {
            **dict(raw), "conflict_id": conflict_id,
            "conflict_type": raw.get("conflict_type") or "other",
            "claim_ids": sorted(referenced_claims),
            "candidate_ids": _list(raw.get("candidate_ids")) or [conflict_id],
            "source_ids": [source_id_map.get(item, item) for item in _list(raw.get("source_ids"))],
            "status": raw.get("status") or "open",
            "review_status": raw.get("review_status") or "conflict",
            "created_from_candidate_pack": pack_id,
            "created_at": raw.get("created_at") or _text(pack.get("created_at")),
        }
        state["conflicts"].append(row)
        decision_row = _decision("CONFLICT", "conflict", conflict_id, conflict_id, "explicit conflict candidate retained for resolution")
        decision_row["conflict_id"] = conflict_id
        decisions.append(decision_row)
    state["gaps"] = sorted(gap_by.values(), key=lambda item: _text(item.get("gap_id")))
    conflict_by = {_text(item.get("conflict_id")): item for item in state["conflicts"] if _text(item.get("conflict_id"))}
    state["conflicts"] = sorted(conflict_by.values(), key=lambda item: _text(item.get("conflict_id")))
    _admit_pages(state, list(pack.get("knowledge_page_candidates", [])), decisions, actions_by_target)
    payloads = _state_payloads(state)
    prospective = _validate_prospective_state(state, payloads)
    if prospective["status"] != "passed":
        raise LifecycleError("prospective Business Map validation failed: " + "; ".join(prospective["errors"]))
    tx_root, tx = _prepare_transaction(
        state, pack_id, original_pack_digest, payloads, decisions,
        candidate_schema_version=original_schema_version,
        admitted_schema_version=PACK_SCHEMA_V2,
        migration_metadata=migration_metadata,
    )
    if failure_injection == "staging_built":
        raise LifecycleError("injected failure after prospective staging built")
    decision_record = _publish_or_resume_transaction(state, tx_root, tx, decision_path, failure_injection)
    result = _admission_result(
        kb_root, decision_path, tx_root / "transaction.json", decision_record,
        replay=False, migration_applied=bool(migration_metadata),
    )
    result.update({
        "candidate_schema_status": "valid",
        "candidate_admissibility_status": "admissible",
        "prospective_business_map_status": "valid",
    })
    return result


def promote(kb_root: Path, pack: Mapping[str, Any], *, failure_injection: str | None = None) -> dict[str, Any]:
    errors = validate_pack(pack)
    if errors:
        raise LifecycleError("; ".join(errors))
    state = _load_state(kb_root)
    pack_id = _text(pack.get("candidate_pack_id"))
    with _admission_writer_lock(state, pack_id):
        return _promote_with_lock_held(kb_root, pack, failure_injection=failure_injection)


def coverage(kb_root: Path, *, write: bool = True) -> dict[str, Any]:
    state = _load_state(kb_root)
    claims_by = {_text(row.get("claim_id")): row for row in state["claims"]}
    sources_by = {_text(row.get("source_id")): row for row in state["sources"]}
    gaps = state["gaps"]
    type_map = {"purpose": {"purpose"}, "business_rules": {"business_rule", "decision", "invariant"}, "workflow": {"workflow", "process"}, "inputs_outputs": {"input", "output", "api"}, "constraints": {"constraint", "limitation", "compatibility"}}

    def state_of(rows: list[Mapping[str, Any]]) -> str:
        if any(row.get("review_status") == "conflict" or row.get("knowledge_status") == "conflict" for row in rows): return "conflict"
        if any(row.get("review_status") == "reviewed" and row.get("knowledge_status", "current") == "current" for row in rows): return "reviewed"
        if rows: return "candidate"
        return "missing"

    per_entity: dict[str, Any] = {}
    for node in state["nodes"]:
        entity_id = _text(node.get("id") or node.get("node_id"))
        claim_rows = [claims_by[item] for item in _list(node.get("claim_ids")) if item in claims_by]
        incident = [row for row in state["edges"] if entity_id in {_text(row.get("source")), _text(row.get("target"))}]
        related_gaps = [row for row in gaps if set(_list(row.get("related_claim_ids"))).intersection(_list(node.get("claim_ids"))) and row.get("status") != "closed"]
        not_applicable = set(_list(node.get("coverage_not_applicable")))
        glossary = node.get("context_glossary") if isinstance(node.get("context_glossary"), Mapping) else {}
        definition_claim = claims_by.get(_text(glossary.get("claim_id")))
        definition_is_current = bool(
            definition_claim
            and _text(definition_claim.get("claim_id")) in set(_list(node.get("claim_ids")))
            and definition_claim.get("review_status") == "reviewed"
            and definition_claim.get("knowledge_status", "current") == "current"
        )
        source_rows = [sources_by.get(source_id) for claim in claim_rows for source_id in _list(claim.get("source_ids"))]
        source_closure_current = bool(
            claim_rows
            and source_rows
            and all(
                source
                and source.get("review_status") == "reviewed"
                and source.get("knowledge_freshness", "current") == "current"
                for source in source_rows
            )
            and all(_list(claim.get("source_ids")) for claim in claim_rows)
        )
        verification_rows = [row for row in claim_rows if row.get("business_verified") is True]
        dimensions = {
            "identity": state_of([node]),
            "definition": "reviewed" if glossary.get("short_definition") and definition_is_current else "missing",
            "relationships": state_of(incident),
            "verification": "verification_gap" if related_gaps else state_of(verification_rows),
            "source_coverage": "reviewed" if source_closure_current else ("candidate" if claim_rows else "missing"),
        }
        for dimension, types in type_map.items():
            dimensions[dimension] = state_of([row for row in claim_rows if row.get("claim_type") in types])
        for dimension in not_applicable:
            if dimension in dimensions:
                dimensions[dimension] = "not_applicable"
        per_entity[entity_id] = {"label": _text(node.get("label")), "namespace": _entity_identity(node, state)[0], "dimensions": dimensions}
    aggregates = Counter()
    for entity in per_entity.values():
        for value in entity["dimensions"].values(): aggregates[value] += 1
    business_scope = state["config"].get("business_scope", {})
    scope_gaps: list[dict[str, str]] = []
    if isinstance(business_scope, Mapping):
        labels = {_text(row.get("label")).casefold() for row in state["nodes"]}
        for scope_type, expected in business_scope.items():
            if isinstance(expected, list):
                for item in expected:
                    name = _text(item if not isinstance(item, Mapping) else item.get("name") or item.get("id"))
                    if name and name.casefold() not in labels:
                        scope_gaps.append({"scope_type": str(scope_type), "expected_object": name, "state": "missing"})
    result = {"schema_version": "wuyong-business-map/knowledge-coverage/v2", "per_entity": per_entity, "aggregate": {"entity_count": len(per_entity), "reviewed_dimension_count": aggregates["reviewed"], "missing_dimension_count": aggregates["missing"], "conflict_dimension_count": aggregates["conflict"], "verification_gap_count": aggregates["verification_gap"]}, "scope_gaps": scope_gaps}
    if write:
        _atomic_write(state["paths"]["coverage"], stable_json(result))
    return result


def _maintain_with_lock_held(kb_root: Path, source_states: Mapping[str, Any]) -> dict[str, Any]:
    state = _load_state(kb_root)
    changed: set[str] = set()
    stale_sources: set[str] = set()
    if not isinstance(source_states, Mapping) or set(source_states) - {"sources"}:
        raise LifecycleError("source freshness input must be an object containing only sources")
    states = source_states.get("sources", [])
    if not isinstance(states, list) or any(not isinstance(item, Mapping) for item in states):
        raise LifecycleError("source freshness sources must be an array of objects")
    by_id = {_text(item.get("source_id")): item for item in state["sources"]}
    for update in states:
        source_id = _text(update.get("source_id"))
        source = by_id.get(source_id)
        if not source:
            continue
        incoming = _text(update.get("content_digest"))
        status = _text(update.get("status") or "unchanged")
        if status not in {"unchanged", "changed", "stale", "unavailable", "superseded"}:
            raise LifecycleError(f"invalid source freshness status: {status}")
        digest_changed = bool(incoming and incoming != source.get("content_digest"))
        if status in {"changed", "stale", "unavailable", "superseded"} or digest_changed:
            if digest_changed and status == "unchanged":
                status = "changed"
            source["knowledge_freshness"] = status if status != "changed" else "changed"
            source["review_status"] = "deprecated" if status == "superseded" else "review_required"
            if incoming:
                source["observed_content_digest"] = incoming
            stale_sources.add(source_id)
            changed.add(source_id)
    invalidation = invalidate_source_dependencies(state, stale_sources)
    stale_claims = set(invalidation["stale_claim_ids"])
    stale_nodes = set(invalidation["stale_entity_ids"])
    stale_edges = set(invalidation["stale_relationship_ids"])
    page_count = int(invalidation["stale_page_count"])
    if isinstance(state.get("prospective_page_manifest"), Mapping):
        _write_if_changed(state["paths"]["page_manifest"], stable_json(state["prospective_page_manifest"]))
    artifacts = _persist_state({**state, "conflicts": extract_json_from_markdown(state["paths"]["conflicts"])[0]}) if changed else []
    return {"status": "passed", "operation": "MAINTAIN", "changed_source_ids": sorted(changed), "stale_claim_ids": sorted(stale_claims), "stale_entity_ids": sorted(stale_nodes), "stale_relationship_ids": sorted(stale_edges), "stale_page_count": page_count, "changed_canonical_artifacts": artifacts}


def maintain(kb_root: Path, source_states: Mapping[str, Any]) -> dict[str, Any]:
    state = _load_state(kb_root)
    with _admission_writer_lock(state, "MAINTAIN", operation="MAINTAIN"):
        return _maintain_with_lock_held(kb_root, source_states)


def validate_lifecycle(kb_root: Path) -> dict[str, Any]:
    state = _load_state(kb_root)
    errors: list[str] = []
    conflicts, conflict_errors = extract_json_from_markdown(state["paths"]["conflicts"])
    errors.extend(conflict_errors)
    source_ids = {_text(item.get("source_id")) for item in state["sources"]}
    claim_ids = {_text(item.get("claim_id")) for item in state["claims"]}
    source_by = {_text(item.get("source_id")): item for item in state["sources"]}
    claim_by = {_text(item.get("claim_id")): item for item in state["claims"]}
    node_ids = {_text(item.get("id") or item.get("node_id")) for item in state["nodes"]}
    edge_ids = {_text(item.get("id")) for item in state["edges"]}
    gap_ids = {_text(item.get("gap_id")) for item in state["gaps"]}
    conflict_ids: set[str] = set()
    for conflict in conflicts:
        conflict_id = _text(conflict.get("conflict_id"))
        if not conflict_id or conflict_id in conflict_ids:
            errors.append(f"conflict {conflict_id or '<missing>'}: missing or duplicate conflict_id")
        conflict_ids.add(conflict_id)
        conflict_type = _text(conflict.get("conflict_type") or "claim_value")
        if conflict_type not in {"claim_value", "entity_identity", "relationship", "verification", "alias", "other"}:
            errors.append(f"conflict {conflict_id}: invalid conflict_type")
        closures = (
            ("claim_ids", claim_ids), ("entity_ids", node_ids), ("subject_entity_ids", node_ids),
            ("relationship_ids", edge_ids), ("gap_ids", gap_ids),
            ("source_ids", source_ids),
        )
        for field, known in closures:
            unknown = set(_list(conflict.get(field))) - known
            if unknown:
                errors.append(f"conflict {conflict_id}: unknown {field} {sorted(unknown)}")
    for claim in state["claims"]:
        unknown = set(_list(claim.get("source_ids"))) - source_ids
        if unknown:
            errors.append(f"{claim.get('claim_id')}: unknown sources {sorted(unknown)}")
        if claim.get("review_status") == "conflict" or claim.get("knowledge_status") == "conflict":
            try:
                _find_open_conflict_for_claim(conflicts, _text(claim.get("claim_id")))
            except LifecycleError as exc:
                errors.append(f"{claim.get('claim_id')}: {exc}")
        if claim.get("review_status") == "reviewed" and any(source_by[item].get("review_status") != "reviewed" or source_by[item].get("knowledge_freshness", "current") != "current" for item in _list(claim.get("source_ids")) if item in source_by):
            errors.append(f"{claim.get('claim_id')}: reviewed claim depends on non-current source")
    for record_type, records in (("node", state["nodes"]), ("edge", state["edges"])):
        for record in records:
            unknown = set(_list(record.get("claim_ids"))) - claim_ids
            if unknown:
                errors.append(f"{record_type} {record.get('id')}: unknown claims {sorted(unknown)}")
            if record.get("review_status") == "reviewed" and any(claim_by[item].get("review_status") != "reviewed" or claim_by[item].get("knowledge_status", "current") != "current" for item in _list(record.get("claim_ids")) if item in claim_by):
                errors.append(f"{record_type} {record.get('id')}: reviewed fact depends on non-current claim")
    manifest_path = state["paths"]["page_manifest"]
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for page in manifest.get("pages", []):
            if page.get("stale") is True:
                errors.append(f"knowledge page {page.get('page_id')}: projection is stale")
            if not set(_list(page.get("claim_ids"))) <= claim_ids or not set(_list(page.get("subject_entity_ids"))) <= node_ids or not set(_list(page.get("relationship_ids"))) <= edge_ids or not set(_list(page.get("source_ids"))) <= source_ids:
                errors.append(f"knowledge page {page.get('page_id')}: reference closure failed")
        page_check = project_pages(kb_root, write=False)
        for page_id in page_check["stale_page_ids"]:
            errors.append(f"knowledge page {page_id}: content or source digest is stale")
    for node in state["nodes"]:
        glossary = node.get("context_glossary") if isinstance(node.get("context_glossary"), Mapping) else {}
        if glossary:
            definition = _text(glossary.get("short_definition"))
            claim = next((item for item in state["claims"] if item.get("claim_id") == glossary.get("claim_id")), None)
            current_fact = node.get("review_status") == "reviewed" and node.get("knowledge_status", "current") == "current"
            if len(definition) > MAX_SHORT_DEFINITION or not claim or (current_fact and (claim.get("review_status") != "reviewed" or claim.get("knowledge_status", "current") != "current")):
                errors.append(f"{node.get('id')}: invalid context_glossary closure")
    return {"status": "passed" if not errors else "failed", "errors": errors, "counts": {"sources": len(source_ids), "claims": len(claim_ids), "entities": len(node_ids), "relationships": len(edge_ids), "gaps": sum(1 for row in state["gaps"] if row.get("status") != "closed"), "conflicts": sum(1 for row in conflicts if row.get("status") != "closed")}}
