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
import tempfile
from collections import Counter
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


PACK_SCHEMA = "wuyong-business-map/knowledge-candidate-pack/v1"
DECISION_SCHEMA = "wuyong-business-map/knowledge-admission-decision/v1"
PAGE_MANIFEST_SCHEMA = "wuyong-business-map/knowledge-page-manifest/v1"
PAGE_OWNER = "wuyong-business-map"
PAGE_INDEX_MARKER = "<!-- GENERATED PROJECTION. SOURCE OF TRUTH: Business Map -->"
ORIGINS = {
    "explicit_build", "explicit_maintain", "task_observation", "user_input",
    "internal_document", "public_source", "code_map", "runtime_observation",
    "business_knowledge",
}
ACTIONS = {"add", "update", "supersede", "conflict", "reject", "defer"}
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
    absolute = Path(os.path.abspath(candidate))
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
    return {"kb_root": kb_root, "paths": paths, "sources": sources, "claims": claims, "nodes": nodes, "edges": edges, "gaps": gaps, "ontology": ontology, "ontology_changed": False}


def validate_pack(pack: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    required = (
        "candidate_pack_id", "schema_version", "producer", "created_at", "scope",
        "source_digest", "origin", "sources", "claims", "entity_candidates",
        "relationship_candidates", "verification_gap_candidates", "conflict_candidates",
        "proposed_actions",
    )
    allowed = set(required) | {"knowledge_page_candidates", "ontology_updates"}
    for key in sorted(set(pack) - allowed):
        errors.append(f"candidate pack has unsupported field {key}")
    for key in required:
        if key not in pack:
            errors.append(f"candidate pack missing {key}")
    if pack.get("schema_version") != PACK_SCHEMA:
        errors.append(f"schema_version must be {PACK_SCHEMA}")
    if pack.get("origin") not in ORIGINS:
        errors.append(f"invalid origin: {pack.get('origin')!r}")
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
        if not isinstance(item, Mapping) or item.get("action") not in ACTIONS:
            errors.append(f"invalid proposed action: {item!r}")
    return errors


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


def _admit_pages(state: dict[str, Any], candidates: list[Mapping[str, Any]], decisions: list[dict[str, Any]]) -> None:
    if not candidates:
        return
    existing_manifest = state["paths"]["page_manifest"]
    existing_pages: list[dict[str, Any]] = []
    if existing_manifest.exists():
        parsed = _owned_page_manifest(existing_manifest, state["kb_root"])
        existing_pages = [dict(item) for item in parsed.get("pages", []) if isinstance(item, Mapping)]
    _ensure_owned_page_index(state["paths"]["page_index"])
    manifests_by_id = {_text(item.get("page_id")): item for item in existing_pages}
    for page in sorted(candidates, key=lambda row: _text(row.get("page_id"))):
        page_id = _text(page.get("page_id")) or stable_id("PAGE", *_list(page.get("subject_entity_ids")))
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
        _write_if_changed(path, owned + content + "\n")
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
    _write_if_changed(state["paths"]["page_manifest"], stable_json(manifest))
    lines = ["# Knowledge Pages", "", "<!-- GENERATED PROJECTION. SOURCE OF TRUTH: Business Map -->", ""]
    lines.extend(
        f"- [{row['page_id']}]({Path(os.path.relpath(state['kb_root'] / row['content_path'], state['paths']['page_index'].parent)).as_posix()})"
        for row in manifests
    )
    _write_if_changed(state["paths"]["page_index"], "\n".join(lines) + "\n")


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


def promote(kb_root: Path, pack: Mapping[str, Any]) -> dict[str, Any]:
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
    canonical_pack = _canonical(dict(pack))
    if pack_path.exists():
        if json.loads(pack_path.read_text(encoding="utf-8")) != canonical_pack:
            raise LifecycleError(f"candidate_pack_id collision: {pack_id}")
        if not decision_path.is_file():
            raise LifecycleError(f"incomplete prior admission for candidate_pack_id: {pack_id}")
        prior = json.loads(decision_path.read_text(encoding="utf-8"))
        if (
            not isinstance(prior, Mapping)
            or prior.get("schema_version") != DECISION_SCHEMA
            or prior.get("candidate_pack_id") != pack_id
            or prior.get("candidate_pack_digest") != digest(pack)
            or not isinstance(prior.get("decisions"), list)
        ):
            raise LifecycleError(f"invalid prior admission decision for candidate_pack_id: {pack_id}")
        counts = Counter(_text(item.get("decision")) for item in prior["decisions"] if isinstance(item, Mapping))
        return {
            "status": "passed", "operation": "PROMOTE", "candidate_pack_id": pack_id,
            "idempotent_replay": True,
            "decision_counts": {key: counts.get(key, 0) for key in sorted(DECISIONS)},
            "changed_canonical_artifacts": [], "decision_artifact": decision_path.relative_to(kb_root).as_posix(),
            "decisions": prior["decisions"],
        }
    _write_if_changed(pack_path, stable_json(canonical_pack))

    decisions: list[dict[str, Any]] = []
    actions_by_target = {
        _text(item.get("target") or item.get("candidate_id")): _text(item.get("action"))
        for item in pack.get("proposed_actions", [])
        if isinstance(item, Mapping) and _text(item.get("target") or item.get("candidate_id"))
    }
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
    source_by_id = {_text(item.get("source_id")): item for item in state["sources"]}
    source_identity = {_source_identity(item): _text(item.get("source_id")) for item in state["sources"]}
    source_id_map: dict[str, str] = {}
    for raw in sorted(pack["sources"], key=lambda item: json.dumps(_canonical(item), ensure_ascii=False, sort_keys=True)):
        candidate = _normalize_source(raw, _text(pack["origin"]), _text(pack["created_at"]))
        candidate_ref = _text(raw.get("source_id")) or candidate["source_id"]
        source_action = _text(raw.get("proposed_action") or actions_by_target.get(candidate_ref) or "add")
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
        if existing_id:
            if candidate["source_id"] in source_by_id and _source_identity(source_by_id[candidate["source_id"]]) != _source_identity(candidate):
                raise LifecycleError(f"source_id collision with different identity: {candidate['source_id']}")
            existing = source_by_id[existing_id]
            if source_action != "update" and _text(candidate.get("content_digest")) != _text(existing.get("content_digest")):
                raise LifecycleError(f"source identity changed content without reviewed update: {candidate_ref}")
            if source_action == "update":
                if candidate.get("review_status") != "reviewed":
                    decisions.append(_decision("REVIEW_REQUIRED", "source", candidate_ref, existing_id, "source update requires reviewed evidence"))
                    continue
                existing.update(candidate)
                existing.update({"source_id": existing_id, "knowledge_freshness": "current"})
                existing.pop("observed_content_digest", None)
                source_id_map[candidate_ref] = existing_id
                decisions.append(_decision("SUPERSEDE", "source", candidate_ref, existing_id, "reviewed source version replaced prior content"))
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
        semantic = _claim_semantic(row)
        candidate_ref = _text(row.get("claim_id")) or stable_id("CLM", *semantic)
        action = _text(row.get("proposed_action") or actions_by_target.get(candidate_ref) or "add")
        if action == "reject":
            decisions.append(_decision("REJECT", "claim", candidate_ref, None, "candidate explicitly rejected"))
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
            if (
                existing_claim.get("knowledge_status") == "stale"
                and row.get("review_status") == "reviewed"
                and refresh_sources
                and all(item is not None and _safe_source(item) for item in refresh_sources)
            ):
                existing_claim.update(row)
                existing_claim.update({"claim_id": existing_id, "review_status": "reviewed", "knowledge_status": "current", "refresh_required": False})
            claim_id_map[candidate_ref] = existing_id
            decisions.append(_decision("ADMIT", "claim", candidate_ref, existing_id, "stale claim refreshed" if existing_claim.get("knowledge_status") == "current" and existing_claim.get("refresh_required") is False else "duplicate semantic claim reused"))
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
        contradictions = [item for item in subject_predicate.get(semantic[:2], []) if _text(item.get("object")) != semantic[2] and item.get("review_status") == "reviewed" and item.get("knowledge_status", "current") == "current"]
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
        elif contradictions:
            row.update({"review_status": "conflict", "knowledge_status": "conflict", "business_verified": False, "runtime_verified": False})
            decision = "CONFLICT"
            reason = "contradicts current reviewed claim; last-write-wins forbidden"
            conflict = {"conflict_id": stable_id("CONFLICT", *semantic[:2], semantic[2]), "subject": semantic[0], "predicate": semantic[1], "candidate_claim_id": row["claim_id"], "existing_claim_ids": sorted(_text(item.get("claim_id")) for item in contradictions), "status": "open"}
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
        decisions.append(_decision(decision, "claim", candidate_ref, row["claim_id"], reason))
    state["claims"] = sorted(claim_by_id.values(), key=lambda item: _text(item.get("claim_id")))

    node_by_id = {_text(item.get("id") or item.get("node_id")): item for item in state["nodes"]}
    identity_by = {}
    for item in state["nodes"]:
        identity = item.get("business_identity") if isinstance(item.get("business_identity"), Mapping) else {}
        key = (_text(item.get("type")), _text(identity.get("canonical_key")))
        if key[1]:
            identity_by[key] = _text(item.get("id") or item.get("node_id"))
    node_id_map: dict[str, str] = {}
    node_types = set(state["ontology"].get("node_types", [])) if isinstance(state["ontology"], Mapping) else set()
    for raw in sorted(pack["entity_candidates"], key=lambda item: json.dumps(_canonical(item), ensure_ascii=False, sort_keys=True)):
        candidate_ref = _text(raw.get("id") or raw.get("candidate_id"))
        node_type = _text(raw.get("type"))
        identity = raw.get("business_identity") if isinstance(raw.get("business_identity"), Mapping) else {}
        canonical_key = _text(identity.get("canonical_key") or raw.get("canonical_key"))
        node_id = stable_id("ENT", node_type, canonical_key)
        candidate_ref = candidate_ref or node_id
        existing_id = identity_by.get((node_type, canonical_key))
        if existing_id:
            refs = [claim_id_map.get(item, item) for item in _list(raw.get("claim_ids"))]
            claims = [claim_by_id.get(item) for item in refs]
            if refs and all(item and item.get("review_status") == "reviewed" and item.get("knowledge_status", "current") == "current" for item in claims):
                existing = node_by_id[existing_id]
                union_refs = sorted(set(_list(existing.get("claim_ids"))) | set(refs))
                union_claims = [claim_by_id[item] for item in union_refs]
                existing.update({"claim_ids": union_refs, "source_ids": sorted({sid for claim in union_claims for sid in _list(claim.get("source_ids"))}), "review_status": "reviewed", "knowledge_status": "current"})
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
            "business_identity": {**dict(identity), "canonical_key": canonical_key},
            "source_ids": source_refs, "claim_ids": refs, "review_status": "reviewed",
            "evidence_status": _text(raw.get("evidence_status") or "business_verified"),
            "knowledge_status": "current", "context_priority": raw.get("context_priority"),
        }
        if definition:
            node["context_glossary"] = {"preferred_term": _text(glossary.get("preferred_term") or node["label"]), "short_definition": definition, "claim_id": definition_ref}
        node_by_id[node_id] = node
        identity_by[(node_type, canonical_key)] = node_id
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
        key = (source, edge_type, target)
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
        edge = {"id": edge_id, "source": source, "target": target, "type": edge_type, "claim_ids": refs, "source_ids": sorted({sid for claim in claims for sid in _list(claim.get("source_ids"))}), "review_status": "reviewed", "knowledge_status": "current"}
        edge_by_key[key] = edge
        decisions.append(_decision("ADMIT", "relationship", candidate_ref, edge_id, "reviewed relationship closure"))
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
        action = _text(raw.get("proposed_action") or actions_by_target.get(gap_id) or "add")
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
        claim_refs = set(_list(normalized.get("related_claim_ids")))
        source_refs = set(_list(normalized.get("related_source_ids")))
        closed_refs = claim_refs <= set(claim_by_id) and source_refs <= set(source_by_id)
        if action == "conflict":
            normalized.update({"status": "open", "review_status": "conflict"})
            gap_by[gap_id] = normalized
            decisions.append(_decision("CONFLICT", "verification_gap", gap_id, gap_id, "gap candidate records conflicting verification evidence"))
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
            normalized.update({"status": "open", "review_status": "review_required"})
            gap_by[gap_id] = normalized
            reason = "gap candidate explicitly deferred" if action == "defer" else "gap reference or evidence contract is incomplete"
            decisions.append(_decision("REVIEW_REQUIRED", "verification_gap", gap_id, gap_id, reason))
        elif action == "update" and gap_id not in gap_by:
            normalized.update({"status": "open", "review_status": "review_required"})
            gap_by[gap_id] = normalized
            decisions.append(_decision("REVIEW_REQUIRED", "verification_gap", gap_id, gap_id, "gap update target does not exist"))
        else:
            gap_by[gap_id] = normalized
            decisions.append(_decision("ADMIT", "verification_gap", gap_id, gap_id, "verification gap contract admitted"))
    for raw in pack["conflict_candidates"]:
        conflict_id = _text(raw.get("conflict_id")) or stable_id(
            "CONFLICT", raw.get("subject"), raw.get("predicate"), raw.get("candidate_claim_id")
        )
        referenced_claims = set(_list(raw.get("existing_claim_ids"))) | ({_text(raw.get("candidate_claim_id"))} if _text(raw.get("candidate_claim_id")) else set())
        if referenced_claims - set(claim_by_id):
            decisions.append(_decision("REVIEW_REQUIRED", "conflict", conflict_id, None, "conflict candidate has unknown claim refs"))
            continue
        row = {**dict(raw), "conflict_id": conflict_id, "status": raw.get("status") or "open"}
        state["conflicts"].append(row)
        decisions.append(_decision("CONFLICT", "conflict", conflict_id, conflict_id, "explicit conflict candidate retained for resolution"))
    state["gaps"] = sorted(gap_by.values(), key=lambda item: _text(item.get("gap_id")))
    conflict_by = {_text(item.get("conflict_id")): item for item in state["conflicts"] if _text(item.get("conflict_id"))}
    state["conflicts"] = sorted(conflict_by.values(), key=lambda item: _text(item.get("conflict_id")))
    _admit_pages(state, list(pack.get("knowledge_page_candidates", [])), decisions)
    changed = _persist_state(state)
    decision_record = {"schema_version": DECISION_SCHEMA, "candidate_pack_id": pack_id, "candidate_pack_digest": digest(pack), "decisions": sorted(decisions, key=lambda item: (item["record_type"], item["candidate_id"], item["decision"])), "changed_canonical_artifacts": changed}
    _write_if_changed(decision_path, stable_json(decision_record))
    counts = Counter(item["decision"] for item in decisions)
    return {"status": "passed", "operation": "PROMOTE", "candidate_pack_id": pack_id, "idempotent_replay": False, "decision_counts": {key: counts.get(key, 0) for key in sorted(DECISIONS)}, "changed_canonical_artifacts": changed, "decision_artifact": decision_path.relative_to(kb_root).as_posix(), "decisions": decision_record["decisions"]}


def coverage(kb_root: Path, *, write: bool = True) -> dict[str, Any]:
    state = _load_state(kb_root)
    counts = {dimension: Counter({key: 0 for key in ("missing", "candidate", "reviewed", "conflict", "verification_gap")}) for dimension in COVERAGE_DIMENSIONS}
    mapping = {
        "identity": [row.get("review_status") for row in state["nodes"]],
        "definition": ["reviewed" if isinstance(row.get("context_glossary"), Mapping) and row["context_glossary"].get("short_definition") else "missing" for row in state["nodes"]],
        "relationships": [row.get("review_status") for row in state["edges"]],
        "source_coverage": [row.get("review_status") for row in state["sources"]],
        "verification": ["verification_gap" if row.get("status") != "closed" else "reviewed" for row in state["gaps"]],
    }
    claim_types = {dimension: [] for dimension in COVERAGE_DIMENSIONS}
    type_map = {"purpose": {"purpose"}, "business_rules": {"business_rule", "decision", "invariant"}, "workflow": {"workflow", "process"}, "inputs_outputs": {"input", "output", "api"}, "constraints": {"constraint", "limitation", "compatibility"}}
    for dimension, types in type_map.items():
        claim_types[dimension] = [row.get("review_status") for row in state["claims"] if row.get("claim_type") in types]
    mapping.update(claim_types)
    for dimension in COVERAGE_DIMENSIONS:
        values = mapping.get(dimension, [])
        if not values:
            counts[dimension]["missing"] += 1
        for value in values:
            key = "candidate" if value in {"draft", "review_required"} else _text(value or "missing")
            counts[dimension][key] += 1
    result = {"schema_version": "wuyong-business-map/knowledge-coverage/v1", "dimensions": {key: dict(sorted(value.items())) for key, value in counts.items()}}
    if write:
        _atomic_write(state["paths"]["coverage"], stable_json(result))
    return result


def maintain(kb_root: Path, source_states: Mapping[str, Any]) -> dict[str, Any]:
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
    stale_claims: set[str] = set()
    for claim in state["claims"]:
        if stale_sources.intersection(_list(claim.get("source_ids"))):
            claim.update({"knowledge_status": "stale", "review_status": "review_required", "refresh_required": True})
            stale_claims.add(_text(claim.get("claim_id")))
    stale_nodes: set[str] = set()
    for node in state["nodes"]:
        if stale_claims.intersection(_list(node.get("claim_ids"))):
            node.update({"knowledge_status": "stale", "review_status": "review_required"})
            stale_nodes.add(_text(node.get("id")))
    stale_edges: set[str] = set()
    for edge in state["edges"]:
        if stale_claims.intersection(_list(edge.get("claim_ids"))) or _text(edge.get("source")) in stale_nodes or _text(edge.get("target")) in stale_nodes:
            edge.update({"knowledge_status": "stale", "review_status": "review_required"})
            stale_edges.add(_text(edge.get("id")))
    page_count = 0
    page_manifest = state["paths"]["page_manifest"]
    if page_manifest.exists():
        pages = _owned_page_manifest(page_manifest, state["kb_root"])
        for page in pages.get("pages", []):
            if stale_sources.intersection(_list(page.get("source_ids"))) or stale_claims.intersection(_list(page.get("claim_ids"))) or stale_nodes.intersection(_list(page.get("subject_entity_ids"))) or stale_edges.intersection(_list(page.get("relationship_ids"))):
                page["stale"] = True
                page_count += 1
        _write_if_changed(page_manifest, stable_json(pages))
    artifacts = _persist_state({**state, "conflicts": extract_json_from_markdown(state["paths"]["conflicts"])[0]}) if changed else []
    return {"status": "passed", "operation": "MAINTAIN", "changed_source_ids": sorted(changed), "stale_claim_ids": sorted(stale_claims), "stale_entity_ids": sorted(stale_nodes), "stale_relationship_ids": sorted(stale_edges), "stale_page_count": page_count, "changed_canonical_artifacts": artifacts}


def validate_lifecycle(kb_root: Path) -> dict[str, Any]:
    state = _load_state(kb_root)
    errors: list[str] = []
    source_ids = {_text(item.get("source_id")) for item in state["sources"]}
    claim_ids = {_text(item.get("claim_id")) for item in state["claims"]}
    source_by = {_text(item.get("source_id")): item for item in state["sources"]}
    claim_by = {_text(item.get("claim_id")): item for item in state["claims"]}
    node_ids = {_text(item.get("id") or item.get("node_id")) for item in state["nodes"]}
    edge_ids = {_text(item.get("id")) for item in state["edges"]}
    for claim in state["claims"]:
        unknown = set(_list(claim.get("source_ids"))) - source_ids
        if unknown:
            errors.append(f"{claim.get('claim_id')}: unknown sources {sorted(unknown)}")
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
            if len(definition) > MAX_SHORT_DEFINITION or not claim or claim.get("review_status") != "reviewed" or claim.get("knowledge_status", "current") != "current":
                errors.append(f"{node.get('id')}: invalid context_glossary closure")
    return {"status": "passed" if not errors else "failed", "errors": errors, "counts": {"sources": len(source_ids), "claims": len(claim_ids), "entities": len(node_ids), "relationships": len(edge_ids)}}
