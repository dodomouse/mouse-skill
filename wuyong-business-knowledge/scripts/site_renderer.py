#!/usr/bin/env python3
"""Offline HTML projection for a Business Knowledge fact layer.

This module deliberately contains no research or Business Map logic.  It reads
already-governed JSON/JSONL facts (or an equivalent in-memory mapping), builds
reproducible projections, validates the staged site, and publishes only the
files it owns.  HTML is never parsed as an input.
"""

from __future__ import annotations

import hashlib
import html
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlparse


GENERATOR = "wuyong-business-knowledge"
SITE_CONTRACT = "wuyong-business-knowledge-html/v1"
FACT_FILES = {
    "topics": "research-topics.jsonl",
    "sources": "sources.jsonl",
    "claims": "claims.jsonl",
    "entities": "entities.jsonl",
    "relationships": "relationships.jsonl",
    "business_rules": "business-rules.jsonl",
    "invariants": "invariants.jsonl",
    "failure_modes": "failure-modes.jsonl",
    "edge_cases": "edge-cases.jsonl",
    "acceptance_rules": "acceptance-rules.jsonl",
    "conflicts": "conflicts.jsonl",
    "business_map_links": "business-map-links.jsonl",
    "manual_notes": "manual-notes.jsonl",
}
LEVEL_RANK = {f"L{i}": i for i in range(5)}
REVIEW_TYPES = {
    "business_rule": "Business Rules",
    "invariant": "Invariants",
    "failure_mode": "Failure Modes",
    "edge_case": "Edge Cases",
    "compatibility": "Compatibility / Versions",
    "test_requirement": "Testing / Acceptance",
    "acceptance_rule": "Testing / Acceptance",
    "standard_requirement": "Standards / Protocols",
}
TOPIC_SECTIONS = (
    ("definition", "What It Is"),
    ("review_relevance", "Why It Matters to Code Review"),
    ("domain_model", "Domain Model"),
    ("core_concepts", "Core Concepts"),
    ("normal_flow", "Normal Business Flow"),
    ("business_rule", "Business Rules"),
    ("invariant", "Engineering Invariants"),
    ("standard_requirement", "Standards / Protocols"),
    ("input_output", "Inputs / Outputs"),
    ("failure_mode", "Failure Modes"),
    ("edge_case", "Edge Cases"),
    ("compatibility", "Compatibility / Versions"),
    ("acceptance", "Testing / Acceptance"),
    ("industry_reference", "Industry Reference"),
    ("conflicts", "Known Conflicts"),
    ("gaps", "Knowledge Gaps"),
    ("evidence", "Evidence & Sources"),
)


class RenderError(RuntimeError):
    """Raised when facts cannot be projected without losing integrity."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _text(value: Any, default: str = "") -> str:
    return str(value if value is not None else default).strip()


def _identifier(item: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        value = _text(item.get(key))
        if value:
            return value
    return ""


def _slug(value: str) -> str:
    ascii_slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if ascii_slug:
        return ascii_slug[:72]
    return "item-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def _h(value: Any) -> str:
    return html.escape(_text(value), quote=True)


def _json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RenderError(f"invalid JSON fact file {path}: {exc}") from exc


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    result: list[dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise RenderError(f"invalid JSONL fact {path}:{number}: {exc}") from exc
        if not isinstance(value, dict):
            raise RenderError(f"JSONL fact must be an object: {path}:{number}")
        result.append(value)
    return result


def load_fact_model(output_root: str | Path) -> dict[str, Any]:
    """Load the structured fact layer.  Generated HTML is never consulted."""
    root = Path(output_root).resolve()
    data = root / "data"
    model: dict[str, Any] = {key: _jsonl(data / name) for key, name in FACT_FILES.items()}
    model["coverage"] = _json(data / "coverage.json", {})
    model["config"] = _json(root / "config.json", {})
    model["manifest"] = _json(root / "manifest.json", {})
    return model


def _merge_model(output_root: Path, supplied: Mapping[str, Any] | None) -> dict[str, Any]:
    if supplied is None:
        return load_fact_model(output_root)
    # An in-memory model is authoritative.  Missing collections are empty, not
    # silently recovered from old generated output.
    result = {key: list(_as_list(supplied.get(key))) for key in FACT_FILES}
    result["coverage"] = dict(supplied.get("coverage") or {})
    result["config"] = dict(supplied.get("config") or {})
    result["manifest"] = dict(supplied.get("manifest") or {})
    return result


def _normalize_topic(raw: Mapping[str, Any]) -> dict[str, Any]:
    topic_id = _identifier(raw, "topic_id", "id", "entity_id", "node_id")
    if not topic_id:
        raise RenderError("topic is missing topic_id/id")
    title = _identifier(raw, "title", "name", "label") or topic_id
    coverage = raw.get("coverage") if isinstance(raw.get("coverage"), Mapping) else {}
    score = sum(int(value or 0) for value in coverage.values())
    denominator = max(1, len(coverage) * 2)
    percent = raw.get("coverage_percent")
    try:
        percent = round(float(percent)) if percent is not None else round(score * 100 / denominator)
    except (TypeError, ValueError):
        percent = round(score * 100 / denominator)
    current_level = _identifier(raw, "knowledge_level", "current_level", "level") or "L0"
    target = _identifier(raw, "target_level") or "L2"
    if "critical_gaps" in raw:
        gaps = _as_list(raw.get("critical_gaps"))
    elif "gaps" in raw:
        gaps = _as_list(raw.get("gaps"))
    else:
        gaps = _as_list(raw.get("unknown"))
    return {
        **raw,
        "topic_id": topic_id,
        "title": title,
        "slug": _slug(topic_id),
        "aliases": [_text(x) for x in _as_list(raw.get("aliases")) if _text(x)],
        "domain": _identifier(raw, "domain", "domain_id", "category") or "general",
        "priority": _identifier(raw, "priority") or "normal",
        "knowledge_level": current_level if current_level in LEVEL_RANK else "L0",
        "target_level": target if target in LEVEL_RANK else "L2",
        "coverage": dict(coverage),
        "coverage_percent": max(0, min(100, int(percent))),
        "review_ready": bool(raw.get("review_ready", False)),
        "business_map_node_refs": [
            _text(x) for x in _as_list(raw.get("business_map_node_refs") or raw.get("business_map_refs")) if _text(x)
        ],
        "critical_questions": [_text(x) for x in _as_list(raw.get("critical_questions")) if _text(x)],
        "gaps": gaps,
        "main_standards": [_text(x) for x in _as_list(raw.get("main_standards") or raw.get("standards")) if _text(x)],
        "last_researched_at": _identifier(raw, "last_researched_at", "researched_at"),
        "source_latest_checked_at": _identifier(raw, "source_latest_checked_at"),
        "knowledge_freshness": _identifier(raw, "knowledge_freshness", "freshness") or "unknown",
    }


def _normalized_model(model: Mapping[str, Any]) -> dict[str, Any]:
    coverage_model = model.get("coverage") if isinstance(model.get("coverage"), Mapping) else {}
    coverage_rows = coverage_model.get("topics", []) if isinstance(coverage_model, Mapping) else []
    coverage_by_topic = {
        _identifier(item, "topic_id", "id"): item
        for item in coverage_rows if isinstance(item, Mapping) and _identifier(item, "topic_id", "id")
    }
    topics = []
    for item in model.get("topics", []):
        if not isinstance(item, Mapping):
            continue
        topic_id = _identifier(item, "topic_id", "id", "entity_id", "node_id")
        coverage_row = coverage_by_topic.get(topic_id, {})
        merged = {**item, **coverage_row}
        if isinstance(item.get("coverage"), Mapping) and not isinstance(coverage_row.get("coverage"), Mapping):
            merged["coverage"] = item["coverage"]
        topics.append(_normalize_topic(merged))
    topic_ids = {item["topic_id"] for item in topics}
    entities = [dict(item) for item in model.get("entities", []) if isinstance(item, Mapping)]
    # A usable entity fact may itself be the planned topic.  This fallback is
    # deterministic and preserves extension entity types.
    for entity in entities:
        entity_id = _identifier(entity, "topic_id", "entity_id", "id", "node_id")
        if entity_id and entity_id not in topic_ids and entity.get("as_topic") is True:
            topics.append(_normalize_topic(entity))
            topic_ids.add(entity_id)

    sources = [dict(x) for x in model.get("sources", []) if isinstance(x, Mapping)]
    source_ids = set()
    for source in sources:
        source_id = _identifier(source, "source_id", "id")
        if not source_id:
            raise RenderError("source is missing source_id/id")
        if source_id in source_ids:
            raise RenderError(f"duplicate source id: {source_id}")
        source["source_id"] = source_id
        source_ids.add(source_id)

    claims = [dict(x) for x in model.get("claims", []) if isinstance(x, Mapping)]
    seen_claims = {_identifier(x, "claim_id", "id") for x in claims}
    for collection, claim_type in (
        ("business_rules", "business_rule"), ("invariants", "invariant"),
        ("failure_modes", "failure_mode"), ("edge_cases", "edge_case"),
        ("acceptance_rules", "acceptance_rule"),
    ):
        for item in model.get(collection, []):
            if not isinstance(item, Mapping):
                continue
            item = dict(item)
            claim_id = _identifier(item, "claim_id", "id")
            if claim_id and claim_id in seen_claims:
                continue
            item.setdefault("claim_type", claim_type)
            claims.append(item)
            seen_claims.add(claim_id)
    for index, claim in enumerate(claims, 1):
        claim_id = _identifier(claim, "claim_id", "id") or f"claim-{index:05d}"
        claim["claim_id"] = claim_id
        claim["claim_type"] = _identifier(claim, "claim_type", "type") or "definition"
        claim["topic_id"] = _identifier(claim, "topic_id", "entity_id", "knowledge_id")
        claim["statement"] = _identifier(claim, "statement", "text", "definition", "expected_behavior")
        claim["source_ids"] = [_text(x) for x in _as_list(claim.get("source_ids") or claim.get("source_refs")) if _text(x)]

    return {
        **model,
        "topics": sorted(topics, key=lambda x: (x["domain"], x["title"].lower(), x["topic_id"])),
        "sources": sources,
        "claims": claims,
        "conflicts": [dict(x) for x in model.get("conflicts", []) if isinstance(x, Mapping)],
        "entities": entities,
        "relationships": [dict(x) for x in model.get("relationships", []) if isinstance(x, Mapping)],
        "business_map_links": [dict(x) for x in model.get("business_map_links", []) if isinstance(x, Mapping)],
        "manual_notes": [dict(x) for x in model.get("manual_notes", []) if isinstance(x, Mapping)],
        "coverage": dict(coverage_model),
        "config": dict(model.get("config") or {}),
        "manifest": dict(model.get("manifest") or {}),
    }


def _claim_sources(claim: Mapping[str, Any], source_by_id: Mapping[str, Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [source_by_id[x] for x in claim.get("source_ids", []) if x in source_by_id]


def _citation_links(claim: Mapping[str, Any], source_by_id: Mapping[str, Mapping[str, Any]]) -> str:
    links = []
    for index, source in enumerate(_claim_sources(claim, source_by_id), 1):
        source_id = _h(source["source_id"])
        links.append(f'<a class="citation" href="#source-{source_id}" aria-label="Evidence {index}">[{index}]</a>')
    return " ".join(links)


def _claim_card(claim: Mapping[str, Any], source_by_id: Mapping[str, Mapping[str, Any]]) -> str:
    claim_id = _h(claim.get("claim_id"))
    statement = _h(claim.get("statement") or "No statement recorded")
    severity = _h(claim.get("severity") or claim.get("review_relevance") or "normal")
    status = _h(claim.get("verification_status") or "candidate")
    impact = _h(claim.get("review_impact") or claim.get("review_relevance") or "")
    condition = _h(claim.get("condition") or "")
    expected = _h(claim.get("expected_behavior") or "")
    details = ""
    if condition or expected:
        details = f'<dl><dt>Condition</dt><dd>{condition or "—"}</dd><dt>Expected behavior</dt><dd>{expected or "—"}</dd></dl>'
    return (
        f'<article class="knowledge-card" id="claim-{claim_id}"><header><code>{claim_id}</code>'
        f'<span class="badge severity-{severity.lower()}">{severity}</span><span class="badge">{status}</span></header>'
        f'<p>{statement} {_citation_links(claim, source_by_id)}</p>{details}'
        + (f'<p class="review-impact"><strong>Code Review Impact:</strong> {impact}</p>' if impact else "")
        + "</article>"
    )


def _source_list(sources: Sequence[Mapping[str, Any]], claims: Sequence[Mapping[str, Any]]) -> str:
    claim_refs: dict[str, list[str]] = defaultdict(list)
    for claim in claims:
        for source_id in claim.get("source_ids", []):
            claim_refs[source_id].append(_text(claim.get("claim_id")))
    if not sources:
        return '<p class="empty">No evidence source is linked yet.</p>'
    items = []
    for source in sources:
        source_id = _text(source["source_id"])
        title = _h(source.get("title") or source.get("url") or source_id)
        url = _text(source.get("url") or source.get("source_uri"))
        href = _h(url) if urlparse(url).scheme in {"http", "https"} else ""
        title_html = f'<a href="{href}" rel="noopener noreferrer">{title}</a>' if href else title
        refs = ", ".join(_h(x) for x in sorted(set(claim_refs[source_id]))) or "none"
        items.append(
            f'<li id="source-{_h(source_id)}"><strong>{title_html}</strong>'
            f'<div>{_h(source.get("publisher"))} · Tier {_h(source.get("tier") or "?")} · '
            f'Retrieved {_h(source.get("retrieved_at") or "unknown")}</div><div>Claims: {refs}</div></li>'
        )
    return '<ol class="evidence-list">' + "".join(items) + "</ol>"


def _coverage_table(topics: Sequence[Mapping[str, Any]]) -> str:
    rows = []
    for topic in topics:
        gaps = topic.get("gaps") or []
        rows.append(
            "<tr>"
            f'<th scope="row"><a href="../topics/{_h(topic["slug"])}.html">{_h(topic["title"])}</a></th>'
            f'<td>{_h(topic["domain"])}</td><td>{_h(topic["priority"])}</td>'
            f'<td>{_h(topic["target_level"])}</td><td>{_h(topic["knowledge_level"])}</td>'
            f'<td>{topic["coverage_percent"]}%</td><td>{len(gaps)}</td></tr>'
        )
    return (
        '<div class="table-wrap"><table><caption>Knowledge coverage by review topic</caption>'
        '<thead><tr><th>Topic</th><th>Domain</th><th>Priority</th><th>Target</th><th>Current</th><th>Coverage</th><th>Gaps</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def _metric(model: Mapping[str, Any], name: str, fallback: Any = 0) -> Any:
    coverage = model.get("coverage") or {}
    metrics = coverage.get("metrics") if isinstance(coverage.get("metrics"), Mapping) else coverage
    return metrics.get(name, fallback) if isinstance(metrics, Mapping) else fallback


def _navigation(topics: Sequence[Mapping[str, Any]], prefix: str) -> str:
    by_domain: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for topic in topics:
        by_domain[topic["domain"]].append(topic)
    groups = []
    for domain in sorted(by_domain):
        topic_links = "".join(
            f'<li><a href="{prefix}topics/{_h(x["slug"])}.html">{_h(x["title"])}</a></li>'
            for x in by_domain[domain]
        )
        groups.append(
            f'<li><a class="domain-link" href="{prefix}domains/{_h(_slug(domain))}.html">{_h(domain)}</a>'
            f'<ul>{topic_links}</ul></li>'
        )
    return f'<nav class="side-nav" aria-label="Knowledge topics"><ul>{"".join(groups)}</ul></nav>'


def _shell(*, title: str, body: str, topics: Sequence[Mapping[str, Any]], prefix: str, sidebar: bool = True) -> str:
    navigation = _navigation(topics, prefix) if sidebar else ""
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_h(title)} · Business Knowledge</title><link rel="stylesheet" href="{prefix}assets/site.css"></head>
<body data-root-prefix="{prefix}"><a class="skip-link" href="#content">Skip to content</a>
<header class="topbar"><a class="brand" href="{prefix}index.html">Business Knowledge</a>
<label class="search"><span class="sr-only">Search knowledge</span><input id="site-search" type="search" placeholder="Search rules, failures, standards…" autocomplete="off"></label>
<button id="mode-toggle" type="button" aria-pressed="false">Review mode</button></header>
<div id="search-results" class="search-results" hidden aria-live="polite"></div>
<div class="layout">{navigation}<main id="content">{body}</main></div>
<script src="{prefix}assets/search-data.js"></script><script src="{prefix}assets/search.js"></script><script src="{prefix}assets/app.js"></script></body></html>'''


def _topic_page(topic: Mapping[str, Any], model: Mapping[str, Any], source_by_id: Mapping[str, Mapping[str, Any]]) -> str:
    claims = [x for x in model["claims"] if x.get("topic_id") == topic["topic_id"]]
    claims_by_type: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for claim in claims:
        claims_by_type[claim["claim_type"]].append(claim)
    conflicts = [x for x in model["conflicts"] if _text(x.get("topic") or x.get("topic_id")) == topic["topic_id"]]
    source_ids = {x for claim in claims for x in claim.get("source_ids", [])}
    sources = [source_by_id[x] for x in sorted(source_ids) if x in source_by_id]
    standard_names = topic.get("main_standards") or [x.get("statement") for x in claims_by_type["standard_requirement"]]
    header = f'''<header class="topic-header"><p class="eyebrow">{_h(topic["domain"])}</p><h1>{_h(topic["title"])}</h1>
<div class="topic-facts"><span><strong>Level</strong> {_h(topic["knowledge_level"])}</span><span><strong>Coverage</strong> {topic["coverage_percent"]}%</span>
<span><strong>Review Ready</strong> {"Yes" if topic["review_ready"] else "No"}</span><span><strong>Freshness</strong> {_h(topic["knowledge_freshness"])}</span>
<span><strong>Sources</strong> {len(sources)}</span></div></header>'''
    refs = ", ".join(_h(x) for x in topic["business_map_node_refs"]) or "None recorded"
    standards = ", ".join(_h(x) for x in standard_names if x) or "None recorded"
    aside = f'''<aside class="context-panel"><h2>Review context</h2><dl><dt>Business Map</dt><dd>{refs}</dd>
<dt>Main standards</dt><dd>{standards}</dd><dt>Last researched</dt><dd>{_h(topic["last_researched_at"] or "unknown")}</dd></dl></aside>'''
    sections = []
    raw_section_fields = {
        "definition": topic.get("definition") or topic.get("known"),
        "review_relevance": topic.get("why_it_matters") or topic.get("review_relevance"),
        "domain_model": topic.get("domain_model"), "core_concepts": topic.get("core_concepts"),
        "normal_flow": topic.get("normal_flow") or topic.get("basic_flow"),
    }
    for key, label in TOPIC_SECTIONS:
        section_class = "review-section" if key in {"business_rule", "invariant", "failure_mode", "edge_case", "compatibility", "acceptance", "conflicts", "gaps"} else "reading-only"
        content = ""
        if key in raw_section_fields:
            values = [_text(x) for x in _as_list(raw_section_fields[key]) if _text(x)]
            content = "".join(f"<p>{_h(x)}</p>" for x in values)
            content += "".join(_claim_card(x, source_by_id) for x in claims_by_type[key])
        elif key == "acceptance":
            values = claims_by_type["test_requirement"] + claims_by_type["acceptance_rule"]
            if values:
                content = '<ul class="checklist">' + "".join(
                    f'<li id="claim-{_h(x.get("claim_id"))}"><span aria-hidden="true">☐</span> {_h(x.get("statement"))} {_citation_links(x, source_by_id)}</li>' for x in values
                ) + "</ul>"
        elif key == "conflicts":
            content = "".join(_conflict_card(x) for x in conflicts)
        elif key == "gaps":
            gaps = topic.get("gaps") or []
            content = "".join(f'<article class="gap-card"><strong>Knowledge gap</strong><p>{_h(x if not isinstance(x, Mapping) else x.get("question") or x.get("description"))}</p></article>' for x in gaps)
        elif key == "evidence":
            content = _source_list(sources, claims)
        else:
            content = "".join(_claim_card(x, source_by_id) for x in claims_by_type[key])
        if content:
            sections.append(f'<section class="{section_class}" id="{_h(key)}"><h2>{_h(label)}</h2>{content}</section>')
    return header + aside + "".join(sections)


def _conflict_card(conflict: Mapping[str, Any]) -> str:
    conflict_id = _identifier(conflict, "conflict_id", "id") or "conflict"
    severity = _identifier(conflict, "severity") or "normal"
    reason = _identifier(conflict, "possible_reason") or "Reason not yet resolved."
    claim_ids = ", ".join(_h(x) for x in _as_list(conflict.get("claim_ids")))
    status = "Unresolved" if conflict.get("unresolved", True) else "Resolved"
    return (
        f'<article class="conflict-card"><header><strong>CONFLICT · {_h(conflict_id)}</strong>'
        f'<span class="badge severity-{_h(severity.lower())}">{_h(severity)}</span></header>'
        f'<p>Claims: {claim_ids or "not recorded"}</p><p>{_h(reason)}</p><p>Status: {_h(status)}</p></article>'
    )


def _domain_svg(domain_topics: Sequence[Mapping[str, Any]]) -> str:
    if not domain_topics:
        return ""
    width, row_height = 720, 58
    height = 40 + row_height * len(domain_topics)
    boxes = []
    for index, topic in enumerate(domain_topics):
        y = 18 + index * row_height
        boxes.append(f'<rect x="18" y="{y}" width="684" height="40" rx="4"/><text x="34" y="{y + 25}">{_h(topic["title"])}</text>')
        if index:
            boxes.append(f'<path d="M360 {y - 18} V {y}"/>')
    return f'<svg class="domain-model" viewBox="0 0 {width} {height}" role="img" aria-label="Domain topic relationship overview">{"".join(boxes)}</svg>'


def _review_pack(model: Mapping[str, Any]) -> dict[str, Any]:
    claims_by_topic: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for claim in model["claims"]:
        claims_by_topic[claim.get("topic_id", "")].append(claim)
    entries = []
    for topic in model["topics"]:
        relevant = claims_by_topic[topic["topic_id"]]
        by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for claim in relevant:
            compact = {
                key: claim.get(key) for key in (
                    "claim_id", "statement", "severity", "verification_status", "source_ids",
                    "condition", "expected_behavior", "review_impact", "valid_from", "valid_to",
                ) if claim.get(key) not in (None, "", [])
            }
            by_type[claim["claim_type"]].append(compact)
        entries.append({
            "topic_id": topic["topic_id"], "entity": topic["business_map_node_refs"],
            "title": topic["title"], "knowledge_level": topic["knowledge_level"],
            "review_ready": topic["review_ready"], "business_map_refs": topic["business_map_node_refs"],
            "business_rules": by_type["business_rule"], "invariants": by_type["invariant"],
            "failure_modes": by_type["failure_mode"] + by_type["risk"],
            "edge_cases": by_type["edge_case"] + by_type["limitation"],
            "compatibility": by_type["compatibility"],
            "acceptance_rules": by_type["acceptance_rule"] + by_type["test_requirement"],
            "critical_gaps": topic["gaps"],
            "source_refs": sorted({source for claim in relevant for source in claim.get("source_ids", [])}),
        })
    return {"schema_version": "wuyong-business-knowledge/v1", "generated_at": _utc_now(), "entries": entries}


def _load_graph_core() -> Any:
    skill_root = Path(__file__).resolve().parents[1]
    path = skill_root.parent / "wuyong-task-wizard" / "internal-runtime" / "graph-ir" / "unified_graph_ir.py"
    if not path.is_file():
        raise RenderError(f"canonical wuyong-graph-ir/v1 implementation not found: {path}")
    spec = importlib.util.spec_from_file_location("wuyong_business_knowledge_graph_ir", path)
    if spec is None or spec.loader is None:
        raise RenderError(f"cannot load canonical Graph IR: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(spec.name, None)
        raise
    if getattr(module, "SCHEMA_VERSION", "") != "wuyong-graph-ir/v1":
        raise RenderError("canonical Graph IR version is not wuyong-graph-ir/v1")
    return module


def _graph_projection(model: Mapping[str, Any], project_name: str) -> dict[str, Any]:
    ir = _load_graph_core()
    namespace = "business-knowledge"
    source_nodes: dict[str, str] = {}
    topic_nodes: dict[str, str] = {}
    claim_nodes: dict[str, str] = {}
    evidence = []
    nodes = []
    edges = []
    for source in model["sources"]:
        source_id = source["source_id"]
        uri = _text(source.get("url") or source.get("source_uri")) or f"urn:business-knowledge:source:{source_id}"
        identity = ir.stable_source_identity(namespace, uri)
        evidence_id = ir.stable_evidence_observation_id(
            namespace, uri, capture_method="web-research", source_digest=_text(source.get("content_digest")),
            extractor="wuyong-business-knowledge", extractor_version="1",
        )
        evidence.append(ir.Evidence(
            evidence_id, _text(source.get("source_type")) or "external-source", uri,
            source_digest=_text(source.get("content_digest")), source_version=_text(source.get("version")),
            capture_method="web-research", captured_at=_text(source.get("retrieved_at")),
            extractor="wuyong-business-knowledge", extractor_version="1", summary=_text(source.get("notes")),
            source_identity=identity,
        ))
        node_id = ir.stable_node_id(namespace, "Source", source_id)
        source_nodes[source_id] = node_id
        source_freshness = _text(source.get("freshness") or source.get("knowledge_freshness"))
        source_freshness = "stale" if source_freshness in {"aging", "stale", "refresh_required"} else (
            "current" if source_freshness in {"current", "available"} else "unknown"
        )
        nodes.append(ir.Node(
            node_id, namespace, "Source", _text(source.get("title")) or source_id, graph_kind="business",
            locator=uri, properties={"source_id": source_id, "tier": source.get("tier", "")},
            verification_status="verified" if source.get("status") in {"available", "verified", "current"} else "candidate",
            confidence="high" if source.get("tier") in {"A", "B"} else "medium", freshness=source_freshness,
            evidence_refs=(evidence_id,), source_refs=(source_id,), observed_at=_text(source.get("retrieved_at")),
        ))
    source_evidence = {
        node.properties.get("source_id"): node.evidence_refs[0]
        for node in nodes if node.type == "Source" and node.evidence_refs
    }
    topic_source_ids: dict[str, set[str]] = defaultdict(set)
    for claim in model["claims"]:
        topic_source_ids[claim.get("topic_id", "")].update(claim.get("source_ids", []))
    for topic in model["topics"]:
        topic_id = topic["topic_id"]
        node_id = ir.stable_node_id(namespace, "Topic", topic_id)
        topic_nodes[topic_id] = node_id
        linked_source_ids = tuple(sorted(x for x in topic_source_ids[topic_id] if x in source_evidence))
        linked_evidence = tuple(source_evidence[x] for x in linked_source_ids)
        nodes.append(ir.Node(
            node_id, namespace, "Topic", topic["title"], graph_kind="business", aliases=tuple(topic["aliases"]),
            locator=f"topics/{topic['slug']}.html", properties={
                "topic_id": topic_id, "domain": topic["domain"], "knowledge_level": topic["knowledge_level"],
                "coverage_percent": topic["coverage_percent"], "review_ready": topic["review_ready"],
                "business_map_refs": topic["business_map_node_refs"],
            }, verification_status="verified" if topic["review_ready"] and linked_evidence else "candidate",
            confidence="high" if topic["review_ready"] else "medium",
            freshness=("stale" if topic["knowledge_freshness"] in {"aging", "stale", "refresh_required"}
                       else "current" if topic["knowledge_freshness"] == "current" else "unknown"),
            evidence_refs=linked_evidence, source_refs=linked_source_ids, observed_at=topic["last_researched_at"],
        ))
    claim_types: dict[str, str] = {}
    for claim in model["claims"]:
        claim_id = claim["claim_id"]
        type_name = {
            "business_rule": "BusinessRule", "failure_mode": "FailureMode", "edge_case": "EdgeCase",
            "acceptance_rule": "AcceptanceRule", "test_requirement": "AcceptanceRule",
        }.get(claim["claim_type"], "".join(x.title() for x in claim["claim_type"].split("_")) or "Claim")
        claim_types[claim_id] = type_name
        claim_nodes[claim_id] = ir.stable_node_id(namespace, type_name, claim_id)
    for claim in model["claims"]:
        claim_id = claim["claim_id"]
        type_name = claim_types[claim_id]
        node_id = claim_nodes[claim_id]
        # Resolve evidence without relying on graph node order.
        evidence_refs = tuple(source_evidence[x] for x in claim.get("source_ids", []) if x in source_evidence)
        verification = _text(claim.get("verification_status")) or "candidate"
        if verification not in {"verified", "candidate", "unverified", "contradicted", "superseded"}:
            verification = "candidate"
        confidence = _text(claim.get("confidence")) or "medium"
        if confidence not in {"high", "medium", "low"}:
            confidence = "medium"
        claim_freshness = _text(claim.get("knowledge_freshness") or claim.get("freshness"))
        claim_freshness = "stale" if claim.get("refresh_required") or claim_freshness in {"aging", "stale", "refresh_required"} else (
            "current" if claim_freshness in {"", "current"} else "unknown"
        )
        superseded_by = claim_nodes.get(_text(claim.get("superseded_by")), "")
        nodes.append(ir.Node(
            node_id, namespace, type_name, claim["statement"] or claim_id, graph_kind="business",
            properties={"claim_id": claim_id, "claim_type": claim["claim_type"], "normative": bool(claim.get("normative")),
                        "review_relevance": claim.get("review_relevance", "")},
            verification_status=verification, confidence=confidence, freshness=claim_freshness, evidence_refs=evidence_refs,
            source_refs=tuple(claim.get("source_ids", [])), claim_refs=(claim_id,), observed_at=_text(claim.get("observed_at")),
            valid_from=_text(claim.get("valid_from")), valid_to=_text(claim.get("valid_to")), superseded_by=superseded_by,
        ))
        topic_node = topic_nodes.get(claim.get("topic_id", ""))
        if topic_node:
            edges.append(ir.Edge(
                ir.stable_edge_id(namespace, "applies_to", node_id, topic_node), namespace, "applies_to", node_id, topic_node,
                graph_kind="business", verification_status=verification, confidence=confidence, freshness=claim_freshness,
                evidence_refs=evidence_refs, source_refs=tuple(claim.get("source_ids", [])), claim_refs=(claim_id,),
            ))
        for source_id in claim.get("source_ids", []):
            source_node = source_nodes.get(source_id)
            if source_node:
                edges.append(ir.Edge(
                    ir.stable_edge_id(namespace, "supports", source_node, node_id), namespace, "supports", source_node, node_id,
                    graph_kind="business", verification_status=verification, confidence=confidence, freshness=claim_freshness,
                    evidence_refs=(source_evidence[source_id],), source_refs=(source_id,), claim_refs=(claim_id,),
                ))
    for relation in model["relationships"]:
        source_key = _identifier(relation, "source_id", "from", "source")
        target_key = _identifier(relation, "target_id", "to", "target")
        source = topic_nodes.get(source_key) or claim_nodes.get(source_key) or source_nodes.get(source_key)
        target = topic_nodes.get(target_key) or claim_nodes.get(target_key) or source_nodes.get(target_key)
        if not source or not target:
            continue
        edge_type = _identifier(relation, "type", "relation") or "related_to"
        edges.append(ir.Edge(
            ir.stable_edge_id(namespace, edge_type, source, target, _identifier(relation, "id", "relationship_id")),
            namespace, edge_type, source, target, graph_kind="business", verification_status="candidate",
            confidence="medium", freshness="current", properties={"domain": "business-knowledge"},
        ))
    graph = ir.GraphDocument(
        graph_id=f"business-knowledge:{_slug(project_name)}", namespace=namespace, graph_kind="business", revision=0,
        created_at=_utc_now(), updated_at=_utc_now(), evidence=tuple(evidence), nodes=tuple(nodes), edges=tuple(edges),
    )
    ir.validate_graph(graph, strict=True)
    return graph.to_dict()


def canonical_graph_projection(model: Mapping[str, Any], project_name: str = "business-knowledge") -> dict[str, Any]:
    """Build Graph IR only through the canonical v1 implementation."""
    supplied = {key: list(_as_list(model.get(key))) for key in FACT_FILES}
    supplied["coverage"] = dict(model.get("coverage") or {})
    supplied["config"] = dict(model.get("config") or {})
    supplied["manifest"] = dict(model.get("manifest") or {})
    return _graph_projection(_normalized_model(supplied), project_name)


def _search_index(model: Mapping[str, Any]) -> list[dict[str, Any]]:
    topic_by_id = {x["topic_id"]: x for x in model["topics"]}
    index: list[dict[str, Any]] = []
    for topic in model["topics"]:
        text_parts = [topic["title"], *topic["aliases"], _text(topic.get("definition")), _text(topic.get("known")), *topic["main_standards"]]
        index.append({"id": topic["topic_id"], "kind": "topic", "title": topic["title"], "url": f"topics/{topic['slug']}.html", "text": " ".join(text_parts)})
    for claim in model["claims"]:
        topic = topic_by_id.get(claim.get("topic_id", ""))
        if not topic:
            continue
        index.append({
            "id": claim["claim_id"], "kind": claim["claim_type"], "title": claim["statement"] or claim["claim_id"],
            "url": f"topics/{topic['slug']}.html#claim-{claim['claim_id']}",
            "text": " ".join(_text(claim.get(x)) for x in ("statement", "condition", "expected_behavior", "review_impact")),
        })
    return index


def _css() -> str:
    return r'''*{box-sizing:border-box}:root{--ink:#17212b;--muted:#5d6975;--line:#d5dce3;--paper:#fff;--soft:#f4f6f8;--accent:#245a7a;--warn:#865c11;--danger:#8a3535;--ok:#326743;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--paper)}body{margin:0}.skip-link{position:absolute;left:-999px}.skip-link:focus{left:1rem;top:1rem;background:#fff;padding:.5rem;z-index:10}.topbar{position:sticky;top:0;z-index:5;display:flex;gap:1rem;align-items:center;padding:.65rem 1rem;border-bottom:1px solid var(--line);background:#fff}.brand{font-weight:700;color:var(--ink);text-decoration:none}.search{flex:1;max-width:48rem}.search input{width:100%;padding:.55rem .7rem;border:1px solid #9ba8b4;border-radius:4px;font:inherit}button{padding:.5rem .75rem;border:1px solid #8795a2;border-radius:4px;background:#fff;color:var(--ink);cursor:pointer}.layout{display:grid;grid-template-columns:18rem minmax(0,1fr);min-height:calc(100vh - 3.5rem)}.side-nav{padding:1.2rem;border-right:1px solid var(--line);background:var(--soft)}.side-nav ul{list-style:none;padding:0;margin:.2rem 0}.side-nav ul ul{padding-left:1rem}.side-nav a{display:block;padding:.22rem 0;color:#244d69;text-decoration:none}.domain-link{font-weight:700;margin-top:.55rem}main{width:100%;max-width:78rem;padding:2rem clamp(1rem,3vw,3rem);margin:0 auto}h1,h2,h3{line-height:1.2}h1{font-size:2rem;margin:.2rem 0 1rem}h2{font-size:1.28rem;margin-top:2rem;border-bottom:1px solid var(--line);padding-bottom:.35rem}.eyebrow{text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-size:.8rem}.topic-facts,.metric-grid{display:flex;flex-wrap:wrap;gap:.65rem}.topic-facts span,.metric{border:1px solid var(--line);background:var(--soft);padding:.55rem .7rem;border-radius:4px}.metric{min-width:10rem}.metric strong{display:block;font-size:1.5rem}.context-panel{float:right;width:18rem;margin:0 0 1rem 2rem;padding:1rem;border:1px solid var(--line);background:var(--soft)}dl{display:grid;grid-template-columns:max-content 1fr;gap:.25rem .75rem}dt{font-weight:700}.knowledge-card,.conflict-card,.gap-card{border:1px solid var(--line);border-left:4px solid var(--accent);padding:.85rem 1rem;margin:.75rem 0;background:#fff}.knowledge-card header,.conflict-card header{display:flex;gap:.55rem;align-items:center}.review-impact{background:var(--soft);padding:.5rem}.conflict-card{border-left-color:var(--danger)}.gap-card{border-left-color:var(--warn)}.badge{display:inline-block;border:1px solid var(--line);border-radius:1rem;padding:.08rem .45rem;font-size:.78rem}.severity-critical,.severity-high{border-color:#a66;color:var(--danger)}.citation{font-size:.78rem;vertical-align:super}.evidence-list li{margin:.7rem 0}.checklist{list-style:none;padding:0}.checklist li{padding:.35rem;border-bottom:1px solid var(--line)}.table-wrap{overflow-x:auto}table{width:100%;border-collapse:collapse}caption{text-align:left;font-weight:700;margin:.5rem 0}th,td{text-align:left;vertical-align:top;border:1px solid var(--line);padding:.45rem}.coverage-bar{height:.7rem;background:#e2e7eb;border-radius:1rem;overflow:hidden}.coverage-bar>span{display:block;height:100%;background:var(--accent)}.domain-model{max-width:45rem;width:100%}.domain-model rect{fill:#f4f6f8;stroke:#8795a2}.domain-model path{stroke:#8795a2;fill:none}.domain-model text{font-size:14px;fill:#17212b}.search-results{position:fixed;z-index:8;top:3.6rem;left:20rem;right:2rem;max-height:70vh;overflow:auto;background:#fff;border:1px solid #8795a2;box-shadow:0 6px 18px #0002;padding:.5rem}.search-results a{display:block;padding:.55rem;color:var(--ink);text-decoration:none;border-bottom:1px solid var(--line)}.search-results small{color:var(--muted)}body.review-mode .reading-only{display:none}body.review-mode .review-section{border-left:3px solid var(--accent);padding-left:1rem}.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}.empty{color:var(--muted);font-style:italic}@media(max-width:820px){.layout{display:block}.side-nav{border-right:0;border-bottom:1px solid var(--line)}.context-panel{float:none;width:auto;margin:1rem 0}.topbar{flex-wrap:wrap}.search{order:3;flex-basis:100%}.search-results{left:1rem;right:1rem}.metric{min-width:8rem}}@media print{.topbar,.side-nav,.search-results,#mode-toggle{display:none!important}.layout{display:block}main{max-width:none;padding:0}.knowledge-card,.conflict-card,.gap-card{break-inside:avoid}a{color:inherit;text-decoration:none}}'''


def _app_js() -> str:
    return r'''(()=>{const body=document.body,button=document.getElementById("mode-toggle"),query=new URLSearchParams(location.search);let review=query.get("mode")==="review"||localStorage.getItem("bk-mode")==="review";function apply(){body.classList.toggle("review-mode",review);if(button){button.setAttribute("aria-pressed",String(review));button.textContent=review?"Reading mode":"Review mode"}}if(button)button.addEventListener("click",()=>{review=!review;localStorage.setItem("bk-mode",review?"review":"reading");apply()});apply()})();'''


def _search_js() -> str:
    return r'''(()=>{const input=document.getElementById("site-search"),box=document.getElementById("search-results"),data=window.BK_SEARCH_INDEX||[],prefix=document.body.dataset.rootPrefix||"";if(!input||!box)return;const esc=s=>s.replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));input.addEventListener("input",()=>{const terms=input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);if(!terms.length){box.hidden=true;box.innerHTML="";return}const hits=data.filter(x=>terms.every(t=>(x.title+" "+x.text+" "+x.kind).toLowerCase().includes(t))).slice(0,30);box.innerHTML=hits.length?hits.map(x=>`<a href="${prefix+encodeURI(x.url)}"><strong>${esc(x.title)}</strong><br><small>${esc(x.kind)}</small></a>`).join(""):"<p>No matching knowledge.</p>";box.hidden=false});document.addEventListener("keydown",e=>{if(e.key==="Escape"){box.hidden=true;input.blur()}})})();'''


def _write_text(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _write_json(root: Path, relative: str, value: Any) -> None:
    _write_text(root, relative, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def _links(html_text: str) -> Iterable[str]:
    return re.findall(r'''(?:href|src)=["']([^"']+)''', html_text)


def validate_staged_site(stage: Path) -> list[str]:
    """Return deterministic projection problems; an empty list means valid."""
    issues: list[str] = []
    required = (
        "index.html", "assets/site.css", "assets/app.js", "assets/search.js", "search-index.json",
        "review/index.html", "review/review-pack.json", "reports/coverage.html", "graph/graph-ir.json",
    )
    for relative in required:
        if not (stage / relative).is_file():
            issues.append(f"missing:{relative}")
    for page in stage.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        if '<main id="content">' not in text or '<html lang="en">' not in text:
            issues.append(f"accessibility-shell:{page.relative_to(stage)}")
        for target in _links(text):
            parsed = urlparse(target)
            if parsed.scheme in {"http", "https", "mailto"} or target.startswith("//"):
                continue
            path_text = parsed.path
            resolved = (page.parent / path_text).resolve() if path_text else page.resolve()
            try:
                resolved.relative_to(stage.resolve())
            except ValueError:
                issues.append(f"link-outside-site:{page.relative_to(stage)}:{target}")
                continue
            if not resolved.exists():
                issues.append(f"dangling-link:{page.relative_to(stage)}:{target}")
                continue
            if parsed.fragment and resolved.is_file():
                destination = resolved.read_text(encoding="utf-8", errors="replace")
                if f'id="{parsed.fragment}"' not in destination and f"id='{parsed.fragment}'" not in destination:
                    issues.append(f"dangling-fragment:{page.relative_to(stage)}:{target}")
    try:
        search = _json(stage / "search-index.json", [])
        if not isinstance(search, list):
            issues.append("search-index:not-list")
        else:
            for item in search:
                target = _text(item.get("url")) if isinstance(item, Mapping) else ""
                path_text, _separator, fragment = target.partition("#")
                target_path = stage / path_text
                if not path_text or not target_path.is_file():
                    issues.append(f"search-index:dangling:{target}")
                    continue
                if fragment and f'id="{fragment}"' not in target_path.read_text(encoding="utf-8"):
                    issues.append(f"search-index:dangling-fragment:{target}")
            search_script = (stage / "assets/search-data.js").read_text(encoding="utf-8")
            prefix = "window.BK_SEARCH_INDEX="
            if not search_script.startswith(prefix) or not search_script.rstrip().endswith(";"):
                issues.append("search-data:invalid-wrapper")
            else:
                try:
                    embedded_search = json.loads(search_script[len(prefix):].strip().removesuffix(";"))
                except json.JSONDecodeError:
                    issues.append("search-data:invalid-json")
                else:
                    if embedded_search != search:
                        issues.append("search-data:index-parity")
        review = _json(stage / "review/review-pack.json", {})
        if review.get("schema_version") != "wuyong-business-knowledge/v1" or not isinstance(review.get("entries"), list):
            issues.append("review-pack:wrong-schema")
        graph = _json(stage / "graph/graph-ir.json", {})
        if graph.get("schema_version") != "wuyong-graph-ir/v1" or graph.get("graph_kind") != "business":
            issues.append("graph-ir:wrong-contract")
    except RenderError as exc:
        issues.append(str(exc))
    return sorted(set(issues))


def render_site(
    output_root: str | Path,
    model: Mapping[str, Any] | None = None,
    *,
    project_name: str | None = None,
    business_map_source: str | None = None,
) -> dict[str, Any]:
    """Render and atomically publish owned site files from structured facts.

    ``model`` is optional so the CLI can render directly from ``data/*.jsonl``.
    Callers may pass the same keys as :data:`FACT_FILES`, plus ``coverage``,
    ``config`` and ``manifest``.  The function does not mutate the supplied
    mapping or any fact file.
    """
    root = Path(output_root).resolve()
    facts = _normalized_model(_merge_model(root, model))
    config = facts["config"]
    project = project_name or _identifier(config, "project", "project_name", "domain") or root.parent.name
    map_source = business_map_source or _identifier(config, "business_map_source", "business_map_root") or "unknown"
    source_by_id = {x["source_id"]: x for x in facts["sources"]}
    search_index = _search_index(facts)
    review_pack = _review_pack(facts)
    graph = _graph_projection(facts, project)
    generated_at = _utc_now()

    temp_parent = root.parent if root.parent.exists() else Path(tempfile.gettempdir())
    stage = Path(tempfile.mkdtemp(prefix=".business-knowledge-render-", dir=temp_parent))
    try:
        # Assets and machine projections.
        _write_text(stage, "assets/site.css", _css())
        _write_text(stage, "assets/app.js", _app_js())
        _write_text(stage, "assets/search.js", _search_js())
        _write_text(stage, "assets/search-data.js", "window.BK_SEARCH_INDEX=" + json.dumps(search_index, ensure_ascii=False, separators=(",", ":")) + ";\n")
        _write_json(stage, "search-index.json", search_index)
        _write_json(stage, "review/review-pack.json", review_pack)
        _write_json(stage, "graph/graph-ir.json", graph)

        coverage_percent = int(_metric(facts, "coverage_average", 0) or 0)
        if not coverage_percent and facts["topics"]:
            coverage_percent = round(sum(x["coverage_percent"] for x in facts["topics"]) / len(facts["topics"]))
        ready = int(_metric(facts, "review_ready_topic_count", sum(1 for x in facts["topics"] if x["review_ready"])))
        critical_gaps = int(_metric(facts, "critical_gap_count", sum(len(x["gaps"]) for x in facts["topics"] if x["priority"] in {"critical", "high"})))
        critical_conflicts = int(_metric(facts, "critical_conflict_count", sum(1 for x in facts["conflicts"] if x.get("unresolved") and x.get("severity") in {"critical", "high"})))
        home = f'''<header><p class="eyebrow">{_h(project)}</p><h1>Business Knowledge Dashboard</h1>
<p>External domain knowledge projected from evidence-backed facts. Business Map source: <code>{_h(map_source)}</code>.</p></header>
<section aria-labelledby="metrics"><h2 id="metrics">Knowledge status</h2><div class="metric-grid">
<div class="metric"><span>Knowledge Coverage</span><strong>{coverage_percent}%</strong><div class="coverage-bar" aria-label="{coverage_percent} percent"><span style="width:{coverage_percent}%"></span></div></div>
<div class="metric"><span>Review Ready</span><strong>{ready} / {len(facts["topics"])}</strong></div><div class="metric"><span>Critical Gaps</span><strong>{critical_gaps}</strong></div>
<div class="metric"><span>Unresolved Conflicts</span><strong>{critical_conflicts}</strong></div></div></section>
<section><h2>Topics</h2>{_coverage_table(facts["topics"]).replace('../topics/','topics/')}</section>
<section><h2>Recently updated</h2><ul>{''.join(f'<li><a href="topics/{_h(x["slug"])}.html">{_h(x["title"])}</a> · {_h(x["last_researched_at"] or "unknown")}</li>' for x in sorted(facts["topics"],key=lambda y:y["last_researched_at"],reverse=True)[:8]) or '<li>No research recorded.</li>'}</ul></section>'''
        _write_text(stage, "index.html", _shell(title="Dashboard", body=home, topics=facts["topics"], prefix=""))

        for topic in facts["topics"]:
            body = _topic_page(topic, facts, source_by_id)
            _write_text(stage, f"topics/{topic['slug']}.html", _shell(title=topic["title"], body=body, topics=facts["topics"], prefix="../"))

        domains: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for topic in facts["topics"]:
            domains[topic["domain"]].append(topic)
        claims_by_topic: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for claim in facts["claims"]:
            claims_by_topic[claim.get("topic_id", "")].append(claim)
        for domain, topics in domains.items():
            important = [claim for topic in topics for claim in claims_by_topic[topic["topic_id"]] if claim["claim_type"] in {"business_rule", "invariant", "standard_requirement"}]
            domain_sources = {sid for claim in important for sid in claim.get("source_ids", [])}
            body = f'''<header><p class="eyebrow">Domain</p><h1>{_h(domain)}</h1><p>{len(topics)} knowledge topics; {sum(1 for x in topics if x["review_ready"])} review ready.</p></header>
<section><h2>Domain model</h2>{_domain_svg(topics)}</section><section><h2>Coverage</h2>{_coverage_table(topics)}</section>
<section class="review-section"><h2>Critical rules and standards</h2>{''.join(_claim_card(x,source_by_id) for x in important) or '<p class="empty">No critical rule recorded.</p>'}</section>
<section><h2>Evidence coverage</h2><p>{len(domain_sources)} linked sources.</p>{_source_list([source_by_id[x] for x in sorted(domain_sources) if x in source_by_id], important)}</section>'''
            _write_text(stage, f"domains/{_slug(domain)}.html", _shell(title=domain, body=body, topics=facts["topics"], prefix="../"))

        review_types = {
            "business-rules.html": {"business_rule"}, "invariants.html": {"invariant"},
            "failure-modes.html": {"failure_mode"}, "edge-cases.html": {"edge_case"},
            "acceptance-rules.html": {"acceptance_rule", "test_requirement"},
        }
        review_links = []
        all_review_cards = []
        for filename, types in review_types.items():
            selected = [x for x in facts["claims"] if x["claim_type"] in types]
            label = ", ".join(REVIEW_TYPES.get(x, x) for x in sorted(types))
            selected_sources = [
                source_by_id[source_id]
                for source_id in sorted({source_id for claim in selected for source_id in claim.get("source_ids", [])})
                if source_id in source_by_id
            ]
            body = (
                f'<header><p class="eyebrow">Review knowledge</p><h1>{_h(label)}</h1></header>'
                + ("".join(_claim_card(x, source_by_id) for x in selected) or '<p class="empty">No facts recorded.</p>')
                + '<section><h2>Evidence & Sources</h2>' + _source_list(selected_sources, selected) + '</section>'
            )
            _write_text(stage, f"review/{filename}", _shell(title=label, body=body, topics=facts["topics"], prefix="../"))
            review_links.append(f'<li><a href="{filename}">{_h(label)}</a> · {len(selected)}</li>')
            all_review_cards.extend(selected)
        gaps = [x for x in facts["topics"] if x["gaps"] and x["priority"] in {"critical", "high"}]
        review_home = f'''<header><p class="eyebrow">Reviewer / Agent entry</p><h1>Business-Correctness Review</h1>
<p>Use these evidence-linked constraints with Business Map intent and Code Map implementation truth.</p></header>
<section><h2>Review collections</h2><ul>{''.join(review_links)}</ul></section>
<section class="review-section"><h2>Critical gaps</h2>{''.join(f'<article class="gap-card"><strong>{_h(x["title"])}</strong><p>{_h("; ".join(_text(g) for g in x["gaps"]))}</p></article>' for x in gaps) or '<p>No critical gap recorded.</p>'}</section>
<section class="review-section"><h2>Unresolved conflicts</h2>{''.join(_conflict_card(x) for x in facts["conflicts"] if x.get("unresolved",True)) or '<p>No unresolved conflict recorded.</p>'}</section>'''
        _write_text(stage, "review/index.html", _shell(title="Review", body=review_home, topics=facts["topics"], prefix="../"))

        coverage_body = '<header><p class="eyebrow">Report</p><h1>Coverage</h1></header>' + _coverage_table(facts["topics"])
        _write_text(stage, "reports/coverage.html", _shell(title="Coverage report", body=coverage_body, topics=facts["topics"], prefix="../"))
        gap_body = '<header><p class="eyebrow">Report</p><h1>Critical / High Knowledge Gaps</h1></header>' + "".join(
            f'<article class="gap-card"><h2>{_h(x["title"])}</h2><p>{_h("; ".join(_text(g if not isinstance(g,Mapping) else g.get("description") or g.get("question")) for g in x["gaps"]))}</p><p><strong>Review impact:</strong> {_h(x.get("review_relevance") or x.get("why_it_matters") or "Gap may prevent business-correctness decisions.")}</p></article>' for x in gaps
        )
        _write_text(stage, "reports/gaps.html", _shell(title="Gap report", body=gap_body, topics=facts["topics"], prefix="../"))
        conflict_body = '<header><p class="eyebrow">Report</p><h1>Knowledge Conflicts</h1></header>' + ("".join(_conflict_card(x) for x in facts["conflicts"]) or '<p>No conflict recorded.</p>')
        _write_text(stage, "reports/conflicts.html", _shell(title="Conflict report", body=conflict_body, topics=facts["topics"], prefix="../"))
        stale_topics = [x for x in facts["topics"] if x["knowledge_freshness"] in {"aging", "stale", "unknown", "refresh_required"}]
        freshness_body = '<header><p class="eyebrow">Report</p><h1>Freshness</h1></header><div class="table-wrap"><table><caption>Knowledge freshness</caption><thead><tr><th>Topic</th><th>Status</th><th>Last researched</th><th>Latest source check</th></tr></thead><tbody>' + "".join(
            f'<tr><th scope="row"><a href="../topics/{_h(x["slug"])}.html">{_h(x["title"])}</a></th><td>{_h(x["knowledge_freshness"])}</td><td>{_h(x["last_researched_at"] or "unknown")}</td><td>{_h(x["source_latest_checked_at"] or "unknown")}</td></tr>' for x in stale_topics
        ) + '</tbody></table></div>'
        _write_text(stage, "reports/freshness.html", _shell(title="Freshness report", body=freshness_body, topics=facts["topics"], prefix="../"))
        tier_counts = Counter(_text(x.get("tier")) or "unknown" for x in facts["sources"])
        publisher_docs = Counter(_text(x.get("publisher")) or "unknown" for x in facts["sources"])
        single_source = sum(1 for x in facts["claims"] if len(set(x.get("source_ids", []))) == 1)
        source_body = f'''<header><p class="eyebrow">Report</p><h1>Sources</h1></header>
<section><h2>Quality metrics</h2><p>Tier distribution: {_h(dict(sorted(tier_counts.items())))}</p><p>Single-source claims: {single_source}</p><p>Publishers: {_h(dict(sorted(publisher_docs.items())))}</p></section>
<section><h2>Registry</h2>{_source_list(facts["sources"],facts["claims"])}</section>'''
        _write_text(stage, "reports/sources.html", _shell(title="Source report", body=source_body, topics=facts["topics"], prefix="../"))

        issues = validate_staged_site(stage)
        if issues:
            raise RenderError("staged site validation failed: " + "; ".join(issues))

        owned = sorted(str(path.relative_to(stage)) for path in stage.rglob("*") if path.is_file())
        manifest = dict(facts.get("manifest") or {})
        prior_generated = set(manifest.get("generated_files") or [])
        manifest.update({
            "schema_version": "wuyong-business-knowledge/v1", "owner": GENERATOR,
            "generator": GENERATOR, "html_contract": SITE_CONTRACT, "generated_at": generated_at,
            "project": project, "business_map_source": map_source, "site_owned_files": owned,
            "fact_layer": "data/*.jsonl and data/coverage.json", "html_is_projection": True,
        })
        manifest["generated_files"] = sorted(prior_generated | set(owned) | {"manifest.json"})
        _write_json(stage, "manifest.json", manifest)
        owned.append("manifest.json")

        root.mkdir(parents=True, exist_ok=True)
        old_manifest = _json(root / "manifest.json", {})
        old_site_owned = set(old_manifest.get("site_owned_files") or []) if isinstance(old_manifest, Mapping) else set()
        old_owned = set(old_site_owned)
        if (isinstance(old_manifest, Mapping) and old_manifest.get("owner") == GENERATOR
                and old_manifest.get("schema_version") == "wuyong-business-knowledge/v1"):
            old_owned.update(old_manifest.get("generated_files") or [])
        for relative in owned:
            destination = root / relative
            if destination.exists() and relative not in old_owned and relative != "manifest.json":
                # The standard first render may target names that did not yet
                # have an ownership manifest.  Refuse to overwrite them.
                raise RenderError(f"refusing to overwrite unowned output file: {destination}")
        # Assemble a complete copy (facts + unknown user files + new site) and
        # expose it with one directory swap.  A failure while overlaying staged
        # files therefore cannot leave a mixed old/new site under ``root``.
        publish_stage = Path(tempfile.mkdtemp(prefix=".business-knowledge-publish-", dir=temp_parent))
        backup = root.parent / f".{root.name}.render-backup-{publish_stage.name.rsplit('-', 1)[-1]}"
        moved_old = False
        published = False
        try:
            for existing in root.rglob("*"):
                if existing.is_symlink():
                    raise RenderError(f"refusing to publish through symlink: {existing}")
            shutil.copytree(root, publish_stage, dirs_exist_ok=True)
            for relative in [x for x in owned if x != "manifest.json"]:
                destination = publish_stage / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                os.replace(stage / relative, destination)
            # Delete only obsolete files explicitly owned by the old renderer.
            for relative in sorted(old_site_owned - set(owned)):
                obsolete = publish_stage / relative
                if obsolete.is_file():
                    obsolete.unlink()
            os.replace(stage / "manifest.json", publish_stage / "manifest.json")
            publish_issues = validate_staged_site(publish_stage)
            if publish_issues:
                raise RenderError("complete publish validation failed: " + "; ".join(publish_issues))
            os.replace(root, backup)
            moved_old = True
            try:
                os.replace(publish_stage, root)
                published = True
            except Exception:
                if backup.exists() and not root.exists():
                    os.replace(backup, root)
                    moved_old = False
                raise
            if backup.exists():
                shutil.rmtree(backup)
                moved_old = False
        finally:
            if not published and moved_old and backup.exists() and not root.exists():
                os.replace(backup, root)
            shutil.rmtree(publish_stage, ignore_errors=True)
            if published and backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
        metrics = {
            "topic_count": len(facts["topics"]), "search_entry_count": len(search_index),
            "review_pack_entity_count": len(review_pack["entries"]),
            "graph_node_count": len(graph["nodes"]), "graph_edge_count": len(graph["edges"]),
            "coverage_average": coverage_percent, "review_ready_topic_count": ready,
            "critical_gap_count": critical_gaps, "critical_conflict_count": critical_conflicts,
        }
        return {
            "status": "pass", "html_contract": SITE_CONTRACT, "output_root": str(root),
            "generated_file_count": len(owned), "generated_files": owned, "metrics": metrics,
        }
    finally:
        shutil.rmtree(stage, ignore_errors=True)


__all__ = ["RenderError", "canonical_graph_projection", "load_fact_model", "render_site", "validate_staged_site"]
