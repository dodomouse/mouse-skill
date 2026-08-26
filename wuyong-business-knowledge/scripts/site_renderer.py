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
    "topic_synthesis": "topic-synthesis.jsonl",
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


def _unique_list(values: Iterable[Any]) -> list[Any]:
    result: list[Any] = []
    for value in values:
        if value not in result:
            result.append(value)
    return result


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
    model["domain_taxonomy"] = _json(data / "domain-taxonomy.json", {})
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
    result["domain_taxonomy"] = supplied.get("domain_taxonomy") or {}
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
    critical_gaps = _unique_list(_as_list(raw.get("critical_gaps")))
    if "critical_gaps" in raw or "gaps" in raw:
        gap_candidates = [*critical_gaps, *_as_list(raw.get("gaps"))]
    else:
        gap_candidates = _as_list(raw.get("unknown"))
    gaps = _unique_list(gap_candidates)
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
        "critical_gaps": critical_gaps,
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
        "topic_synthesis": [dict(x) for x in model.get("topic_synthesis", []) if isinstance(x, Mapping)],
        "domain_taxonomy": model.get("domain_taxonomy") or {},
        "coverage": dict(coverage_model),
        "config": dict(model.get("config") or {}),
        "manifest": dict(model.get("manifest") or {}),
    }


def _validate_projection_closure(model: Mapping[str, Any]) -> None:
    """Fail closed when factual article prose cannot reach Claim -> Source."""
    claims = {item["claim_id"]: item for item in model["claims"]}
    sources = {item["source_id"] for item in model["sources"]}
    factual_sections = {
        "overview", "why_it_matters_to_code_review", "core_concepts", "domain_model",
        "normal_flow", "design_rationale", "examples", "common_misunderstandings",
    }
    errors: list[str] = []
    for synthesis in model.get("topic_synthesis", []):
        topic_id = _identifier(synthesis, "topic_id", "id") or "unknown-topic"
        values: list[tuple[str, Mapping[str, Any]]] = []
        for section in factual_sections:
            for value in _as_list(synthesis.get(section)):
                if isinstance(value, Mapping):
                    values.append((section, value))
        for block in _as_list(synthesis.get("blocks")):
            if isinstance(block, Mapping) and _identifier(block, "section", "section_type") in factual_sections:
                values.append((_identifier(block, "section", "section_type"), block))
        for section, value in values:
            refs = [_text(x) for x in _as_list(
                value.get("claim_refs") or value.get("supporting_claim_ids") or value.get("claim_ids")
            ) if _text(x)]
            if not refs:
                errors.append(f"{topic_id}:{section}:missing-claim-refs")
                continue
            for claim_id in refs:
                claim = claims.get(claim_id)
                if claim is None:
                    errors.append(f"{topic_id}:{section}:unknown-claim:{claim_id}")
                    continue
                if not any(source_id in sources for source_id in claim.get("source_ids", [])):
                    errors.append(f"{topic_id}:{section}:claim-without-source:{claim_id}")
    if errors:
        raise RenderError("synthesis provenance closure failed: " + ", ".join(sorted(set(errors))))


def _claim_sources(claim: Mapping[str, Any], source_by_id: Mapping[str, Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [source_by_id[x] for x in claim.get("source_ids", []) if x in source_by_id]


def _citation_links(
    claim: Mapping[str, Any],
    source_by_id: Mapping[str, Mapping[str, Any]],
    *,
    view: str = "reviewer",
) -> str:
    links = []
    for index, source in enumerate(_claim_sources(claim, source_by_id), 1):
        if view == "reader":
            title = _h(source.get("title") or source.get("publisher") or source.get("url") or "Source")
            url = _text(source.get("url") or source.get("source_uri"))
            href = _h(url) if urlparse(url).scheme in {"http", "https"} else ""
            links.append(
                f'<a class="source-link" href="{href}" rel="noopener noreferrer">{title}</a>'
                if href else f'<span class="source-link">{title}</span>'
            )
        else:
            source_id = _h(source["source_id"])
            links.append(f'<a class="citation" href="#source-{source_id}" aria-label="Evidence {index}">[{index}]</a>')
    return " ".join(links)


def _claim_card(
    claim: Mapping[str, Any],
    source_by_id: Mapping[str, Mapping[str, Any]],
    *,
    view: str = "reviewer",
) -> str:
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
    if view == "reader":
        return (
            '<article class="knowledge-card">'
            f'<p>{statement} {_citation_links(claim, source_by_id, view="reader")}</p>{details}'
            '</article>'
        )
    return (
        f'<article class="knowledge-card" id="claim-{claim_id}"><header><code>{claim_id}</code>'
        f'<span class="badge severity-{severity.lower()}">{severity}</span><span class="badge">{status}</span></header>'
        f'<p>{statement} {_citation_links(claim, source_by_id)}</p>{details}'
        + (f'<p class="review-impact"><strong>Code Review Impact:</strong> {impact}</p>' if impact else "")
        + "</article>"
    )


def _source_list(
    sources: Sequence[Mapping[str, Any]],
    claims: Sequence[Mapping[str, Any]],
    *,
    view: str = "reviewer",
) -> str:
    claim_refs: dict[str, list[str]] = defaultdict(list)
    for claim in claims:
        for source_id in claim.get("source_ids", []):
            claim_refs[source_id].append(_text(claim.get("claim_id")))
    if not sources:
        return (
            '<p class="empty">No readable source is linked yet.</p>'
            if view == "reader"
            else '<p class="empty">No evidence source is linked yet.</p>'
        )
    items = []
    for source in sources:
        source_id = _text(source["source_id"])
        url = _text(source.get("url") or source.get("source_uri"))
        title_value = (
            source.get("title")
            or source.get("publisher")
            or source.get("url")
            or source.get("source_uri")
            or ("Source" if view == "reader" else source_id)
        )
        title = _h(title_value)
        href = _h(url) if urlparse(url).scheme in {"http", "https"} else ""
        title_html = f'<a href="{href}" rel="noopener noreferrer">{title}</a>' if href else title
        if view == "reader":
            freshness = source.get("knowledge_freshness") or source.get("freshness") or source.get("integrity_status")
            updated = source.get("updated_at") or source.get("published_at") or source.get("retrieved_at")
            context = [
                _h(source.get("publisher") or "Unknown publisher"),
                *( [f'Updated {_h(updated)}'] if updated else [] ),
                *( [f'Freshness {_h(freshness)}'] if freshness else [] ),
            ]
            items.append(
                f'<li><strong>{title_html}</strong><div>{" · ".join(context)}</div></li>'
            )
            continue
        refs = ", ".join(_h(x) for x in sorted(set(claim_refs[source_id]))) or "none"
        dates = []
        for key, label in (("published_at", "Published"), ("updated_at", "Updated"), ("retrieved_at", "Retrieved")):
            if source.get(key):
                dates.append(f'{label} {_h(source.get(key))}')
        details = [
            f'Tier {_h(source.get("tier") or "?")}',
            _h(source.get("source_type") or "unknown type"),
        ]
        if source.get("version"):
            details.append(f'Version {_h(source.get("version"))}')
        if source.get("standard_id"):
            details.append(f'Standard {_h(source.get("standard_id"))}')
        freshness = source.get("knowledge_freshness") or source.get("freshness") or source.get("integrity_status")
        if freshness:
            details.append(f'Status {_h(freshness)}')
        excerpt = _text(source.get("relevant_excerpt"))
        items.append(
            f'<li id="source-{_h(source_id)}"><strong>{title_html}</strong>'
            f'<div>{_h(source.get("publisher") or "Unknown publisher")} · {" · ".join(details)}</div>'
            f'<div>{" · ".join(dates) or "Dates unknown"}</div><div>Claims ({len(set(claim_refs[source_id]))}): {refs}</div>'
            + (f'<blockquote>{_h(excerpt)}</blockquote>' if excerpt else "")
            + '</li>'
        )
    list_class = "source-list" if view == "reader" else "evidence-list"
    return f'<ol class="{list_class}">' + "".join(items) + "</ol>"


def _coverage_table(topics: Sequence[Mapping[str, Any]]) -> str:
    rows = []
    for topic in topics:
        gaps = topic.get("gaps") or []
        rows.append(
            "<tr>"
            f'<th scope="row"><a href="../review/topics/{_h(topic["slug"])}.html">{_h(topic["title"])}</a></th>'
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


def _navigation(topics: Sequence[Mapping[str, Any]], prefix: str, view: str) -> str:
    by_domain: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for topic in topics:
        by_domain[topic["domain"]].append(topic)
    groups = []
    for domain in sorted(by_domain):
        topic_links = "".join(
            f'<li><a href="{prefix}{"review/" if view == "reviewer" else ""}topics/{_h(x["slug"])}.html">{_h(x["title"])}</a></li>'
            for x in by_domain[domain]
        )
        groups.append(
            f'<li><a class="domain-link" href="{prefix}domains/{_h(_slug(domain))}.html">{_h(domain)}</a>'
            f'<ul>{topic_links}</ul></li>'
        )
    return f'<nav class="side-nav" aria-label="Knowledge topics"><ul>{"".join(groups)}</ul></nav>'


def _shell(
    *,
    title: str,
    body: str,
    topics: Sequence[Mapping[str, Any]],
    prefix: str,
    sidebar: bool = True,
    view: str = "reader",
) -> str:
    if view not in {"reader", "reviewer"}:
        raise RenderError(f"unknown HTML view: {view}")
    navigation = _navigation(topics, prefix, view) if sidebar else ""
    view_link = (
        f'<a class="view-link" href="{prefix}review/index.html">Reviewer view</a>'
        if view == "reader"
        else f'<a class="view-link" href="{prefix}index.html">Reader view</a>'
    )
    search_data = (
        f"{prefix}assets/search-data.js"
        if view == "reader"
        else f"{prefix}review/search-data.js"
    )
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_h(title)} · Business Knowledge</title><link rel="stylesheet" href="{prefix}assets/site.css"></head>
<body class="{_h(view)}-view" data-root-prefix="{prefix}"><a class="skip-link" href="#content">Skip to content</a>
<header class="topbar"><a class="brand" href="{prefix}index.html">Business Knowledge</a>
<label class="search"><span class="sr-only">Search knowledge</span><input id="site-search" type="search" placeholder="Search rules, failures, standards…" autocomplete="off"></label>
{view_link}</header>
<div id="search-results" class="search-results" hidden aria-live="polite"></div>
<div class="layout">{navigation}<main id="content">{body}</main></div>
<script src="{search_data}"></script><script src="{prefix}assets/search.js"></script></body></html>'''


def _supporting_claims(
    value: Mapping[str, Any] | Sequence[Any], claim_by_id: Mapping[str, Mapping[str, Any]],
    source_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        # ``claim_refs`` is the canonical article-block contract.  The older
        # names remain read-compatible, but never bypass Claim closure.
        raw_ids = value.get("claim_refs") or value.get("supporting_claim_ids") or value.get("claim_ids")
    else:
        raw_ids = []
    seen: set[str] = set()
    result = []
    for claim_id in (_text(x) for x in _as_list(raw_ids)):
        claim = claim_by_id.get(claim_id)
        source_closed = source_by_id is None or bool(
            [source_id for source_id in _as_list(claim.get("source_ids") if claim else []) if source_id in source_by_id]
        )
        if claim_id and claim is not None and source_closed and claim_id not in seen:
            result.append(claim)
            seen.add(claim_id)
    return result


def _synthesis_section(synthesis: Mapping[str, Any], section: str, *, multiple: bool = False) -> Any:
    """Read canonical typed blocks first, then the v1 section-shaped form."""
    blocks = synthesis.get("blocks")
    if isinstance(blocks, list):
        matched: list[dict[str, Any]] = []
        for raw in blocks:
            if not isinstance(raw, Mapping) or _identifier(raw, "section", "section_type") != section:
                continue
            content = raw.get("content")
            value = dict(content) if isinstance(content, Mapping) else {}
            value.update({key: item for key, item in raw.items() if key not in {"content", "blocks"}})
            matched.append(value)
        if matched:
            return matched if multiple else matched[0]
    return synthesis.get(section, [] if multiple else None)


def _synthesis_citations(
    supporting: Sequence[Mapping[str, Any]], source_by_id: Mapping[str, Mapping[str, Any]], *, view: str = "reviewer"
) -> str:
    if view == "reader":
        links: list[str] = []
        seen: set[str] = set()
        for claim in supporting:
            for source in _claim_sources(claim, source_by_id):
                source_id = _text(source.get("source_id"))
                if not source_id or source_id in seen:
                    continue
                seen.add(source_id)
                title = _h(source.get("title") or source.get("publisher") or source.get("url") or "Source")
                url = _text(source.get("url") or source.get("source_uri"))
                href = _h(url) if urlparse(url).scheme in {"http", "https"} else ""
                links.append(
                    f'<a class="source-link" href="{href}" rel="noopener noreferrer">{title}</a>'
                    if href else f'<span class="source-link">{title}</span>'
                )
        return f'<span class="reader-sources">Sources: {"; ".join(links)}</span>' if links else ""
    source_ids: list[str] = []
    claim_links = []
    for claim in supporting:
        claim_id = _text(claim.get("claim_id"))
        if claim_id:
            claim_links.append(f'<a class="claim-reference" href="#claim-{_h(claim_id)}">{_h(claim_id)}</a>')
        for source_id in claim.get("source_ids", []):
            if source_id in source_by_id and source_id not in source_ids:
                source_ids.append(source_id)
    citations = " ".join(
        f'<a class="citation" href="#source-{_h(source_id)}" aria-label="Evidence {index}">[{index}]</a>'
        for index, source_id in enumerate(source_ids, 1)
    )
    provenance = ", ".join(claim_links)
    if not citations and not provenance:
        return ""
    return f'<span class="synthesis-provenance">{citations}<small>Derived from {provenance}</small></span>'


def _synthesis_text(value: Any, *keys: str) -> str:
    if isinstance(value, Mapping):
        for key in keys:
            text = _text(value.get(key))
            if text:
                return text
        return ""
    return _text(value)


def _relationship_svg(
    relationships: Sequence[Mapping[str, Any]], labels: Mapping[str, str], focus_ids: set[str],
    claim_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    source_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    view: str = "reviewer",
) -> str:
    """Render only relationships present in the fact layer; never infer edges."""
    rows: list[tuple[str, str, str, str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for relation in relationships:
        source = _identifier(relation, "source_id", "from", "source")
        target = _identifier(relation, "target_id", "to", "target")
        relation_type = _identifier(relation, "type", "relation", "edge_type") or "related_to"
        claim_refs = [_text(x) for x in _as_list(relation.get("claim_refs")) if _text(x)]
        source_refs = [_text(x) for x in _as_list(relation.get("source_refs")) if _text(x)]
        claims = claim_by_id or {}
        sources = source_by_id or {}
        claim_closed = bool(claim_refs) and all(
            claim_id in claims
            and bool([source_id for source_id in _as_list(claims[claim_id].get("source_ids")) if source_id in sources])
            for claim_id in claim_refs
        )
        source_closed = bool(source_refs) and all(source_id in sources for source_id in source_refs)
        relation_origin = "external-evidence" if claim_closed or source_closed else "project-context/navigation"
        status = _identifier(relation, "verification_status", "status") or (
            "candidate" if relation_origin == "external-evidence" else "recorded"
        )
        if not source or not target or source == target:
            continue
        if focus_ids and source not in focus_ids and target not in focus_ids:
            continue
        if view == "reader" and (source not in labels or target not in labels):
            continue
        key = (source, relation_type, target)
        if key in seen:
            continue
        seen.add(key)
        rows.append((labels.get(source, source), relation_type, labels.get(target, target), status, relation_origin))
    if not rows:
        return '<p class="empty">No recorded domain relationship model available yet.</p>'
    width, row_height = 920, 76
    height = 24 + len(rows) * row_height
    parts = []
    origins: set[str] = set()
    for index, (source, relation_type, target, status, relation_origin) in enumerate(rows):
        origins.add(relation_origin)
        y = 16 + index * row_height
        metadata = (
            f' data-verification-status="{_h(status)}" data-relationship-origin="{_h(relation_origin)}"'
            if view == "reviewer" else ""
        )
        parts.append(
            f'<g{metadata}>'
            f'<rect x="12" y="{y}" width="300" height="44" rx="4"/>'
            f'<text x="28" y="{y + 27}">{_h(source[:44])}</text><path d="M312 {y + 22} H608" marker-end="url(#arrow)"/>'
            f'<text class="edge-label" x="460" y="{y + 15}" text-anchor="middle">{_h(relation_type)}</text>'
            + (f'<text class="edge-origin" x="460" y="{y + 34}" text-anchor="middle">{_h(relation_origin)}</text>' if view == "reviewer" else "")
            + f'<rect x="608" y="{y}" width="300" height="44" rx="4"/><text x="624" y="{y + 27}">{_h(target[:44])}</text></g>'
        )
    if view == "reader":
        aria = "Recorded domain relationships"
        caption = "Recorded relationships between business concepts."
    elif origins == {"external-evidence"}:
        aria = "Evidence-backed domain relationships"
        caption = "Relationships close to recorded Claims and Sources."
    elif origins == {"project-context/navigation"}:
        aria = "Project-context domain relationships"
        caption = "Recorded Business Map relationships shown as project context/navigation; they are not external evidence."
    else:
        aria = "Recorded domain relationships"
        caption = "External-evidence relationships and Business Map project-context/navigation relationships are labelled separately."
    return (
        f'<figure class="relationship-figure"><svg class="domain-model" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{_h(aria)}"><defs><marker id="arrow" markerWidth="8" markerHeight="8" '
        'refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker></defs>'
        f'{"".join(parts)}</svg><figcaption>{_h(caption)}</figcaption></figure>'
    )


def _flow_svg(
    steps: Sequence[Any], supporting: Sequence[Mapping[str, Any]], *, view: str = "reviewer"
) -> str:
    labels = []
    for step in steps:
        label = _synthesis_text(step, "step", "name", "text", "description")
        if label:
            labels.append(label)
    if len(labels) < 2 or not supporting:
        return ""
    width = max(720, len(labels) * 210)
    parts = []
    for index, label in enumerate(labels):
        x = 12 + index * 205
        parts.append(f'<rect x="{x}" y="24" width="170" height="56" rx="5"/><text x="{x + 85}" y="57" text-anchor="middle">{_h(label[:24])}</text>')
        if index < len(labels) - 1:
            parts.append(f'<path d="M{x + 170} 52 H{x + 202}" marker-end="url(#flow-arrow)"/>')
    return (
        f'<figure class="flow-figure"><svg class="normal-flow" viewBox="0 0 {width} 104" role="img" '
        'aria-label="Normal business flow"><defs><marker id="flow-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        f'<path d="M0,0 L8,4 L0,8 z"/></marker></defs>{"".join(parts)}</svg><figcaption>{"Business flow." if view == "reader" else "Flow derived from claim-bound topic synthesis."}</figcaption></figure>'
    )


def _topic_page(
    topic: Mapping[str, Any],
    model: Mapping[str, Any],
    source_by_id: Mapping[str, Mapping[str, Any]],
    *,
    view: str,
) -> str:
    claims = [x for x in model["claims"] if x.get("topic_id") == topic["topic_id"]]
    claims_by_type: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for claim in claims:
        claims_by_type[claim["claim_type"]].append(claim)
    conflicts = [x for x in model["conflicts"] if _text(x.get("topic") or x.get("topic_id")) == topic["topic_id"]]
    source_ids = {x for claim in claims for x in claim.get("source_ids", [])}
    sources = [source_by_id[x] for x in sorted(source_ids) if x in source_by_id]
    standard_names = topic.get("main_standards") or [x.get("statement") for x in claims_by_type["standard_requirement"]]
    if view == "reader":
        header = f'''<header class="topic-header"><p class="eyebrow">{_h(topic["domain"])}</p><h1>{_h(topic["title"])}</h1>
<div class="topic-facts"><span><strong>Freshness</strong> {_h(topic["knowledge_freshness"])}</span>
<span><strong>Sources</strong> {len(sources)}</span></div></header>'''
    else:
        header = f'''<header class="topic-header"><p class="eyebrow">{_h(topic["domain"])}</p><h1>{_h(topic["title"])}</h1>
<div class="topic-facts"><span><strong>Level</strong> {_h(topic["knowledge_level"])}</span><span><strong>Coverage</strong> {topic["coverage_percent"]}%</span>
<span><strong>Review Ready</strong> {"Yes" if topic["review_ready"] else "No"}</span><span><strong>Freshness</strong> {_h(topic["knowledge_freshness"])}</span>
<span><strong>Sources</strong> {len(sources)}</span></div></header>'''
    refs = ", ".join(_h(x) for x in topic["business_map_node_refs"]) or "None recorded"
    standards = ", ".join(_h(x) for x in standard_names if x) or "None recorded"
    aside = (
        f'''<aside class="context-panel"><h2>About this topic</h2><dl><dt>Main standards</dt><dd>{standards}</dd>
<dt>Last updated</dt><dd>{_h(topic["last_researched_at"] or "unknown")}</dd></dl></aside>'''
        if view == "reader"
        else f'''<aside class="context-panel"><h2>Review context</h2><dl><dt>Business Map</dt><dd>{refs}</dd>
<dt>Main standards</dt><dd>{standards}</dd><dt>Last researched</dt><dd>{_h(topic["last_researched_at"] or "unknown")}</dd></dl></aside>'''
    )
    claim_by_id = {x["claim_id"]: x for x in claims}
    synthesis = next(
        (x for x in model.get("topic_synthesis", []) if _identifier(x, "topic_id", "id") == topic["topic_id"]), {}
    )
    sections: list[tuple[str, str, str]] = []
    article_sections: list[str] = []
    claim_card = lambda claim: _claim_card(claim, source_by_id, view=view)
    citations = lambda supporting: _synthesis_citations(supporting, source_by_id, view=view)

    def acceptance_item(claim: Mapping[str, Any]) -> str:
        anchor = f' id="claim-{_h(claim.get("claim_id"))}"' if view == "reviewer" else ""
        return (
            f'<li{anchor}><span aria-hidden="true">☐</span> {_h(claim.get("statement"))} '
            f'{_citation_links(claim, source_by_id, view=view)}</li>'
        )

    def add_section(key: str, label: str, content: str, mode: str = "reading-section") -> None:
        if not content:
            return
        sections.append((key, label, mode))
        article_sections.append(f'<section class="topic-section {mode}" id="{_h(key)}"><h2>{_h(label)}</h2>{content}</section>')

    overview = _synthesis_section(synthesis, "overview") if isinstance(synthesis, Mapping) else None
    overview_claims = _supporting_claims(overview, claim_by_id, source_by_id) if isinstance(overview, Mapping) else []
    overview_text = _synthesis_text(overview, "summary", "text") if overview_claims else ""
    overview_cards = "".join(claim_card(x) for x in claims_by_type["definition"])
    add_section(
        "overview", "Overview",
        (f'<div class="prose"><p>{_h(overview_text)} {citations(overview_claims)}</p></div>' if overview_text else "") + overview_cards,
    )

    canonical_why = topic.get("why_it_matters_to_code_review")
    synthesis_why = _synthesis_section(synthesis, "why_it_matters_to_code_review") if isinstance(synthesis, Mapping) else None
    why_claims = _supporting_claims(synthesis_why, claim_by_id, source_by_id) if isinstance(synthesis_why, Mapping) else []
    why_text = _synthesis_text(synthesis_why, "text", "summary") if why_claims else ""
    project_why = _text(canonical_why or topic.get("why_it_matters") or topic.get("review_relevance"))
    why_content = (
        f'<div class="review-callout"><p>{_h(why_text)} {citations(why_claims)}</p></div>'
        if why_text else ""
    )
    if project_why and not why_text:
        why_content += (
            f'<aside class="project-context-note"><strong>{"Business context" if view == "reader" else "Project context (Business Map; not external evidence)"}</strong>'
            f'<p>{_h(project_why)}</p></aside>'
        )
    add_section(
        "why_it_matters_to_code_review", "Why It Matters" if view == "reader" else "Why It Matters to Code Review",
        why_content + "".join(claim_card(x) for x in claims_by_type["review_relevance"]),
        "review-section reading-section",
    )

    concepts = _synthesis_section(synthesis, "core_concepts", multiple=True) if isinstance(synthesis, Mapping) else []
    concept_items = []
    for item in _as_list(concepts):
        if not isinstance(item, Mapping):
            continue
        supporting = _supporting_claims(item, claim_by_id, source_by_id)
        if not supporting:
            continue
        name = _synthesis_text(item, "concept", "name")
        explanation = _synthesis_text(item, "explanation", "text")
        if name and explanation:
            concept_items.append(f'<div><dt>{_h(name)}</dt><dd>{_h(explanation)} {citations(supporting)}</dd></div>')
    concept_html = '<dl class="concept-list">' + "".join(concept_items) + "</dl>" if concept_items else ""
    concept_html += "".join(claim_card(x) for x in claims_by_type["core_concepts"])
    add_section("core_concepts", "Core Concepts", concept_html)

    labels = {x["topic_id"]: x["title"] for x in model["topics"]}
    for entity in model.get("entities", []):
        entity_id = _identifier(entity, "entity_id", "node_id", "id")
        if entity_id:
            entity_label = _identifier(entity, "title", "name", "label")
            if entity_label or view == "reviewer":
                labels[entity_id] = entity_label or entity_id
    model_synthesis = _synthesis_section(synthesis, "domain_model") if isinstance(synthesis, Mapping) else None
    model_claims = _supporting_claims(model_synthesis, claim_by_id, source_by_id) if isinstance(model_synthesis, Mapping) else []
    model_parts = []
    if model_claims and isinstance(model_synthesis, Mapping):
        narrative = _synthesis_text(model_synthesis, "narrative", "text")
        if narrative:
            model_parts.append(f'<p>{_h(narrative)} {citations(model_claims)}</p>')
        for name, label in (("actors", "Actors"), ("objects", "Objects"), ("states", "States")):
            values = [_synthesis_text(x, "name", "text", "description") for x in _as_list(model_synthesis.get(name))]
            values = [x for x in values if x]
            if values:
                model_parts.append(f'<h3>{label}</h3><ul>' + "".join(f'<li>{_h(x)}</li>' for x in values) + "</ul>")
    focus_ids = {topic["topic_id"], *topic["business_map_node_refs"]}
    relationship_html = _relationship_svg(
        model.get("relationships", []), labels, focus_ids, claim_by_id, source_by_id, view=view
    )
    model_parts.append(relationship_html)
    model_parts.extend(claim_card(x) for x in claims_by_type["domain_model"])
    add_section("domain_model", "Domain Model", "".join(model_parts))

    flow = _synthesis_section(synthesis, "normal_flow") if isinstance(synthesis, Mapping) else None
    flow_claims = _supporting_claims(flow, claim_by_id, source_by_id) if isinstance(flow, Mapping) else []
    flow_steps = _as_list(flow.get("steps")) if isinstance(flow, Mapping) else []
    flow_items = []
    if flow_claims:
        for step in flow_steps:
            step_claims = _supporting_claims(step, claim_by_id, source_by_id) if isinstance(step, Mapping) else []
            supporting = step_claims or flow_claims
            label = _synthesis_text(step, "step", "name", "text", "description")
            if label:
                flow_items.append(f'<li>{_h(label)} {citations(supporting)}</li>')
    flow_html = ('<ol class="flow-steps">' + "".join(flow_items) + "</ol>" + _flow_svg(flow_steps, flow_claims, view=view)) if flow_items else ""
    flow_html += "".join(claim_card(x) for x in claims_by_type["normal_flow"])
    add_section("normal_flow", "Normal Business Flow", flow_html)

    rationale = _synthesis_section(synthesis, "design_rationale") if isinstance(synthesis, Mapping) else None
    rationale_claims = _supporting_claims(rationale, claim_by_id, source_by_id) if isinstance(rationale, Mapping) else []
    explanations = _as_list(rationale.get("explanations")) if isinstance(rationale, Mapping) and rationale_claims else []
    rationale_html = "".join(
        f'<p>{_h(_synthesis_text(x, "explanation", "text"))} {citations(_supporting_claims(x, claim_by_id, source_by_id) or rationale_claims)}</p>'
        for x in explanations if _synthesis_text(x, "explanation", "text")
    )
    add_section("design_rationale", "Design Rationale", rationale_html)

    raw_section_fields = {
        "input_output": topic.get("inputs_outputs"),
    }
    for key, label in TOPIC_SECTIONS:
        if key in {"definition", "review_relevance", "domain_model", "core_concepts", "normal_flow", "industry_reference", "conflicts", "gaps", "evidence"}:
            continue
        section_class = "review-section" if key in {"business_rule", "invariant", "failure_mode", "edge_case", "compatibility", "acceptance", "conflicts", "gaps"} else "reading-only"
        content = ""
        if key in raw_section_fields:
            values = [_text(x) for x in _as_list(raw_section_fields[key]) if _text(x)]
            content = "".join(f"<p>{_h(x)}</p>" for x in values)
            content += "".join(claim_card(x) for x in claims_by_type[key])
        elif key == "acceptance":
            values = claims_by_type["test_requirement"] + claims_by_type["acceptance_rule"]
            if values:
                content = '<ul class="checklist">' + "".join(acceptance_item(x) for x in values) + "</ul>"
        else:
            content = "".join(claim_card(x) for x in claims_by_type[key])
        if content:
            add_section(key, label, content, section_class)

    examples = _synthesis_section(synthesis, "examples", multiple=True) if isinstance(synthesis, Mapping) else []
    example_html = []
    for item in _as_list(examples):
        if not isinstance(item, Mapping):
            continue
        supporting = _supporting_claims(item, claim_by_id, source_by_id)
        if not supporting:
            continue
        scenario = _synthesis_text(item, "scenario", "title")
        explanation = _synthesis_text(item, "explanation", "text")
        if scenario and explanation:
            kind = "Illustrative Example" if item.get("illustrative") else "Evidence-backed Example"
            example_html.append(f'<article class="example"><h3>{_h(scenario)}</h3><p class="example-kind">{kind}</p><p>{_h(explanation)} {citations(supporting)}</p></article>')
    add_section("worked_examples", "Worked Examples", "".join(example_html))

    misunderstandings = _synthesis_section(synthesis, "common_misunderstandings", multiple=True) if isinstance(synthesis, Mapping) else []
    misunderstanding_html = []
    for item in _as_list(misunderstandings):
        if not isinstance(item, Mapping):
            continue
        supporting = _supporting_claims(item, claim_by_id, source_by_id)
        statement = _synthesis_text(item, "misunderstanding", "statement", "text")
        correction = _synthesis_text(item, "correction", "explanation")
        if supporting and statement:
            misunderstanding_html.append(f'<li><strong>{_h(statement)}</strong>' + (f'<br>{_h(correction)}' if correction else "") + f' {citations(supporting)}</li>')
    add_section("common_misunderstandings", "Common Misunderstandings", '<ul class="misunderstandings">' + "".join(misunderstanding_html) + "</ul>" if misunderstanding_html else "")

    industry_html = "".join(claim_card(x) for x in claims_by_type["industry_reference"])
    add_section("industry_reference", "Industry Reference", industry_html)

    known_types = {key for key, _label in TOPIC_SECTIONS} | {"test_requirement", "acceptance_rule"}
    additional = [x for x in claims if x["claim_type"] not in known_types]
    add_section("additional_claims", "Additional Knowledge", "".join(claim_card(x) for x in additional))

    gaps = topic.get("gaps") or []
    gap_label = "Limitation or open question" if view == "reader" else "Knowledge gap"
    gap_html = "".join(f'<article class="gap-card"><strong>{gap_label}</strong><p>{_h(x if not isinstance(x, Mapping) else x.get("question") or x.get("description"))}</p></article>' for x in gaps)
    if view == "reviewer":
        add_section("conflicts", "Known Conflicts", "".join(_conflict_card(x) for x in conflicts), "review-section")
        add_section("gaps", "Knowledge Gaps", gap_html, "review-section")
    else:
        add_section("limitations", "Limitations and Open Questions", gap_html, "reading-section")
    add_section(
        "sources" if view == "reader" else "evidence",
        "Sources" if view == "reader" else "Evidence & Sources",
        _source_list(sources, claims, view=view), "reading-section review-section",
    )

    selected_links = "".join(
        f'<li><a href="#{_h(key)}">{_h(label)}</a></li>'
        for key, label, mode in sections
        if (view == "reader" and "reading" in mode) or (view == "reviewer" and "review" in mode)
    )
    toc = f'''<nav class="topic-toc" aria-label="Topic sections"><div class="{view}-nav"><strong>{"Reading path" if view == "reader" else "Review path"}</strong><ol>{selected_links}</ol></div></nav>'''
    return header + toc + aside + '<article class="topic-article">' + "".join(article_sections) + "</article>"


def _conflict_card(conflict: Mapping[str, Any]) -> str:
    conflict_id = _identifier(conflict, "conflict_id", "id") or "conflict"
    severity = _identifier(conflict, "severity") or "normal"
    reason = _identifier(conflict, "possible_reason") or "Reason not yet resolved."
    claim_ids = ", ".join(_h(x) for x in _as_list(conflict.get("claim_ids")))
    status = "Unresolved" if _conflict_is_unresolved(conflict) else "Resolved"
    return (
        f'<article class="conflict-card"><header><strong>CONFLICT · {_h(conflict_id)}</strong>'
        f'<span class="badge severity-{_h(severity.lower())}">{_h(severity)}</span></header>'
        f'<p>Claims: {claim_ids or "not recorded"}</p><p>{_h(reason)}</p><p>Status: {_h(status)}</p></article>'
    )


def _conflict_is_unresolved(conflict: Mapping[str, Any]) -> bool:
    """Treat only an explicit JSON boolean false as a resolved conflict."""

    return conflict.get("unresolved", True) is not False


def _domain_svg(
    domain_topics: Sequence[Mapping[str, Any]], relationships: Sequence[Mapping[str, Any]],
    entities: Sequence[Mapping[str, Any]], claims: Sequence[Mapping[str, Any]], sources: Sequence[Mapping[str, Any]],
    *, view: str = "reviewer",
) -> str:
    labels = {x["topic_id"]: x["title"] for x in domain_topics}
    focus_ids = set(labels)
    for topic in domain_topics:
        focus_ids.update(topic.get("business_map_node_refs", []))
    for entity in entities:
        entity_id = _identifier(entity, "entity_id", "node_id", "id")
        if entity_id:
            entity_label = _identifier(entity, "title", "name", "label")
            if entity_label or view == "reviewer":
                labels[entity_id] = entity_label or entity_id
    return _relationship_svg(
        relationships, labels, focus_ids,
        {_identifier(item, "claim_id", "id"): item for item in claims},
        {_identifier(item, "source_id", "id"): item for item in sources}, view=view,
    )


def _domain_taxonomy_record(model: Mapping[str, Any], domain: str) -> Mapping[str, Any]:
    taxonomy = model.get("domain_taxonomy") or {}
    records = taxonomy.get("domains", []) if isinstance(taxonomy, Mapping) else taxonomy
    if isinstance(records, Mapping):
        records = [dict(value, domain_id=key) if isinstance(value, Mapping) else {"domain_id": key, "summary": value}
                   for key, value in records.items()]
    for record in _as_list(records):
        if not isinstance(record, Mapping):
            continue
        identity = _identifier(record, "domain_id", "id", "name", "title")
        if identity == domain or _slug(identity) == _slug(domain):
            return record
    return {}


def _claim_authority(claim: Mapping[str, Any], source_by_id: Mapping[str, Mapping[str, Any]]) -> str:
    # Authority is a projection of governed evidence, never a trusted label
    # supplied by a worker/LLM on the Claim itself.
    claim_type = _text(claim.get("claim_type"))
    verified = _text(claim.get("verification_status")) == "verified"
    if claim_type == "industry_reference":
        return "industry_reference"
    sources = _claim_sources(claim, source_by_id)
    tiers = {_text(x.get("tier")).upper() for x in sources}
    if (claim.get("normative") or claim_type == "standard_requirement") and verified and "A" in tiers:
        return "normative"
    if not verified:
        return "anecdotal" if tiers and tiers <= {"D"} else "advisory"
    if tiers & {"A", "B"}:
        return "authoritative_engineering"
    publishers = {_text(x.get("publisher")).lower() for x in sources if _text(x.get("publisher"))}
    document_families = {
        _text(x.get("document_family") or x.get("standard_id") or x.get("url")).lower()
        for x in sources if _text(x.get("document_family") or x.get("standard_id") or x.get("url"))
    }
    if len(publishers) >= 2 and len(document_families) >= 2 and tiers & {"A", "B", "C"}:
        return "corroborated_practice"
    if tiers and tiers <= {"D"}:
        return "anecdotal"
    return "advisory"


def _review_pack(model: Mapping[str, Any]) -> dict[str, Any]:
    source_by_id = {x["source_id"]: x for x in model["sources"]}
    claims_by_topic: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for claim in model["claims"]:
        claims_by_topic[claim.get("topic_id", "")].append(claim)
    entries = []
    for topic in model["topics"]:
        relevant = claims_by_topic[topic["topic_id"]]
        by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
        authoritative: list[dict[str, Any]] = []
        advisory: list[dict[str, Any]] = []
        for claim in relevant:
            authority = _claim_authority(claim, source_by_id)
            compact = {
                key: claim.get(key) for key in (
                    "claim_id", "statement", "severity", "verification_status", "source_ids",
                    "condition", "expected_behavior", "review_impact", "valid_from", "valid_to", "normative",
                ) if claim.get(key) not in (None, "", [])
            }
            compact["authority"] = authority
            compact["review_severity"] = claim.get("review_severity") or claim.get("severity") or "normal"
            by_type[claim["claim_type"]].append(compact)
            (authoritative if authority in {"normative", "authoritative_engineering", "corroborated_practice"} else advisory).append(compact)
        topic_claim_ids = sorted(_text(claim.get("claim_id")) for claim in relevant if _text(claim.get("claim_id")))
        topic_conflicts = [
            dict(conflict) for conflict in model["conflicts"]
            if _text(conflict.get("topic") or conflict.get("topic_id")) == topic["topic_id"]
            or bool(set(_text(x) for x in _as_list(conflict.get("claim_ids"))) & set(topic_claim_ids))
        ]
        entries.append({
            "topic_id": topic["topic_id"], "entity": topic["business_map_node_refs"],
            "title": topic["title"], "knowledge_level": topic["knowledge_level"],
            "review_ready": topic["review_ready"], "business_map_refs": topic["business_map_node_refs"],
            "business_rules": by_type["business_rule"], "invariants": by_type["invariant"],
            "failure_modes": by_type["failure_mode"] + by_type["risk"],
            "edge_cases": by_type["edge_case"] + by_type["limitation"],
            "compatibility": by_type["compatibility"],
            "acceptance_rules": by_type["acceptance_rule"] + by_type["test_requirement"],
            "authority_groups": {"authoritative": authoritative, "advisory": advisory},
            "critical_gaps": topic["critical_gaps"],
            "conflicts": topic_conflicts,
            "claim_refs": topic_claim_ids,
            "source_refs": sorted({source for claim in relevant for source in claim.get("source_ids", [])}),
            "readiness": {
                "knowledge_level": topic["knowledge_level"], "target_level": topic["target_level"],
                "coverage_percent": topic["coverage_percent"], "review_ready": topic["review_ready"],
                "critical_gap_count": len(topic["critical_gaps"]),
                "unresolved_conflict_count": sum(
                    1 for conflict in topic_conflicts if _conflict_is_unresolved(conflict)
                ),
            },
        })
    snapshot_payload = {
        key: model.get(key, []) for key in (
            "topics", "sources", "claims", "relationships", "conflicts", "business_map_links", "topic_synthesis"
        )
    }
    canonical_snapshot = json.dumps(snapshot_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    canonical_manifest = json.dumps(model.get("manifest") or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "schema_version": "wuyong-business-knowledge/v1", "generated_at": _utc_now(),
        "snapshot": {
            "algorithm": "sha256",
            "fact_digest": "sha256:" + hashlib.sha256(canonical_snapshot.encode("utf-8")).hexdigest(),
            "manifest_digest": "sha256:" + hashlib.sha256(canonical_manifest.encode("utf-8")).hexdigest(),
            "business_map_snapshot_digest": _text((model.get("manifest") or {}).get("business_map_snapshot_digest")),
            "topic_count": len(model["topics"]), "claim_count": len(model["claims"]),
            "source_count": len(model["sources"]),
        },
        "entries": entries,
    }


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
    entity_nodes: dict[str, str] = {}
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
    # Preserve every recorded Business Map/supporting entity.  Relationships
    # must not disappear merely because an endpoint is not a standalone Topic.
    for entity in model["entities"]:
        entity_id = _identifier(entity, "entity_id", "node_id", "id")
        if not entity_id:
            continue
        entity_type = _identifier(entity, "type", "entity_type", "node_type") or "BusinessEntity"
        entity_type = re.sub(r"[^A-Za-z0-9_]", "", entity_type) or "BusinessEntity"
        node_id = ir.stable_node_id(namespace, entity_type, entity_id)
        entity_nodes[entity_id] = node_id
        nodes.append(ir.Node(
            node_id, namespace, entity_type, _identifier(entity, "title", "name", "label") or entity_id,
            graph_kind="business", properties={
                "entity_id": entity_id, "research_role": entity.get("research_role", ""),
                "business_map_type": _identifier(entity, "type", "entity_type", "node_type"),
                "project_context": True,
            }, verification_status="candidate", confidence="medium", freshness="unknown",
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
        source = topic_nodes.get(source_key) or entity_nodes.get(source_key) or claim_nodes.get(source_key) or source_nodes.get(source_key)
        target = topic_nodes.get(target_key) or entity_nodes.get(target_key) or claim_nodes.get(target_key) or source_nodes.get(target_key)
        if not source or not target:
            raise RenderError(f"relationship endpoint missing from graph projection: {source_key}->{target_key}")
        edge_type = _identifier(relation, "type", "relation") or "related_to"
        raw_claim_refs = tuple(_text(value) for value in _as_list(relation.get("claim_refs")) if _text(value))
        raw_source_refs = tuple(_text(value) for value in _as_list(relation.get("source_refs")) if _text(value))
        unknown_claim_refs = [value for value in raw_claim_refs if value not in claim_nodes]
        unknown_source_refs = [value for value in raw_source_refs if value not in source_evidence]
        if unknown_claim_refs or unknown_source_refs:
            raise RenderError(
                f"relationship provenance is dangling: claims={unknown_claim_refs}, sources={unknown_source_refs}"
            )
        relation_claim_ids = tuple(
            x for x in raw_claim_refs if x in claim_nodes
        )
        relation_source_ids = tuple(
            x for x in raw_source_refs if x in source_evidence
        )
        for claim_id in relation_claim_ids:
            relation_source_ids += tuple(
                x for x in next((claim for claim in model["claims"] if claim["claim_id"] == claim_id), {}).get("source_ids", [])
                if x in source_evidence and x not in relation_source_ids
            )
        relation_evidence = tuple(source_evidence[x] for x in relation_source_ids)
        evidence_backed = bool(relation_claim_ids or relation_source_ids)
        relation_verified = bool(relation_claim_ids) and all(
            _text(next(claim for claim in model["claims"] if claim["claim_id"] == claim_id).get("verification_status"))
            == "verified" for claim_id in relation_claim_ids
        )
        edges.append(ir.Edge(
            ir.stable_edge_id(namespace, edge_type, source, target, _identifier(relation, "id", "relationship_id")),
            namespace, edge_type, source, target, graph_kind="business",
            verification_status=("verified" if relation_verified else "candidate"),
            confidence=("high" if relation_verified else "medium"), freshness=("current" if evidence_backed else "unknown"),
            evidence_refs=relation_evidence, source_refs=relation_source_ids, claim_refs=relation_claim_ids,
            properties={
                "domain": "business-knowledge",
                "relationship_origin": "external-evidence" if evidence_backed else "project-context/navigation",
                "recorded_relationship_id": _identifier(relation, "id", "relationship_id"),
            },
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


def _search_index(model: Mapping[str, Any], *, view: str) -> list[dict[str, Any]]:
    topic_by_id = {x["topic_id"]: x for x in model["topics"]}
    claim_by_id = {x["claim_id"]: x for x in model["claims"]}
    source_by_id = {x["source_id"]: x for x in model["sources"]}
    synthesis_by_topic = {
        _identifier(x, "topic_id", "id"): x for x in model.get("topic_synthesis", [])
        if _identifier(x, "topic_id", "id")
    }
    index: list[dict[str, Any]] = []
    for topic in model["topics"]:
        synthesis = synthesis_by_topic.get(topic["topic_id"], {})
        synthesis_text: list[str] = []
        synthesis_values = list(synthesis.values()) if isinstance(synthesis, Mapping) else []
        if isinstance(synthesis, Mapping) and isinstance(synthesis.get("blocks"), list):
            synthesis_values.extend(synthesis["blocks"])
        for value in synthesis_values:
            if isinstance(value, Mapping) and _supporting_claims(value, claim_by_id, source_by_id):
                synthesis_text.extend(_text(value.get(key)) for key in ("summary", "text", "narrative") if _text(value.get(key)))
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, Mapping) and _supporting_claims(item, claim_by_id, source_by_id):
                        synthesis_text.extend(_text(item.get(key)) for key in ("concept", "explanation", "scenario", "misunderstanding", "correction") if _text(item.get(key)))
        text_parts = [
            topic["title"], *topic["aliases"], _text(topic.get("definition")), _text(topic.get("known")),
            _text(topic.get("why_it_matters_to_code_review") or topic.get("why_it_matters") or topic.get("review_relevance")),
            *topic["main_standards"], *synthesis_text,
        ]
        index.append({
            "id": topic["topic_id"] if view == "reviewer" else f"topic-{topic['slug']}",
            "kind": "topic", "section_type": "topic",
            **({"authority": "navigation"} if view == "reviewer" else {}),
            "title": topic["title"],
            "url": f'{"review/" if view == "reviewer" else ""}topics/{topic["slug"]}.html',
            "text": " ".join(text_parts),
            "snippet": next((x for x in (_text(topic.get("definition")), *synthesis_text) if x), topic["title"]),
        })
    for claim in model["claims"]:
        topic = topic_by_id.get(claim.get("topic_id", ""))
        if not topic:
            continue
        search_fields = (
            ("statement", "condition", "expected_behavior", "review_impact")
            if view == "reviewer"
            else ("statement", "condition", "expected_behavior")
        )
        index.append({
            "id": claim["claim_id"] if view == "reviewer" else f"knowledge-{len(index)}",
            "kind": claim["claim_type"] if view == "reviewer" else "knowledge",
            "section_type": claim["claim_type"] if view == "reviewer" else "knowledge",
            **({"authority": _claim_authority(claim, source_by_id)} if view == "reviewer" else {}),
            "title": claim["statement"] or (claim["claim_id"] if view == "reviewer" else topic["title"]),
            "url": (
                f"review/topics/{topic['slug']}.html#claim-{claim['claim_id']}"
                if view == "reviewer" else f"topics/{topic['slug']}.html"
            ),
            "text": " ".join(_text(claim.get(x)) for x in search_fields),
            "snippet": _text(claim.get("statement"))[:240],
        })
    return index


def _css() -> str:
    return r'''*{box-sizing:border-box}:root{--ink:#17212b;--muted:#5d6975;--line:#d5dce3;--paper:#fff;--soft:#f4f6f8;--accent:#245a7a;--warn:#865c11;--danger:#8a3535;--ok:#326743;font:15px/1.62 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--paper)}body{margin:0}.skip-link{position:absolute;left:-999px}.skip-link:focus{left:1rem;top:1rem;background:#fff;padding:.5rem;z-index:10}.topbar{position:sticky;top:0;z-index:5;display:flex;gap:1rem;align-items:center;padding:.65rem 1rem;border-bottom:1px solid var(--line);background:#fff}.brand{font-weight:700;color:var(--ink);text-decoration:none}.search{flex:1;max-width:48rem}.search input{width:100%;padding:.55rem .7rem;border:1px solid #9ba8b4;border-radius:4px;font:inherit}button{padding:.5rem .75rem;border:1px solid #8795a2;border-radius:4px;background:#fff;color:var(--ink);cursor:pointer}.layout{display:grid;grid-template-columns:18rem minmax(0,1fr);min-height:calc(100vh - 3.5rem)}.side-nav{padding:1.2rem;border-right:1px solid var(--line);background:var(--soft)}.side-nav ul{list-style:none;padding:0;margin:.2rem 0}.side-nav ul ul{padding-left:1rem}.side-nav a{display:block;padding:.22rem 0;color:#244d69;text-decoration:none}.domain-link{font-weight:700;margin-top:.55rem}main{width:100%;max-width:78rem;padding:2rem clamp(1rem,3vw,3rem);margin:0 auto}h1,h2,h3{line-height:1.2}h1{font-size:2rem;margin:.2rem 0 1rem}h2{font-size:1.28rem;margin-top:2.4rem;border-bottom:1px solid var(--line);padding-bottom:.35rem}h3{margin-top:1.4rem}.eyebrow{text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-size:.8rem}.topic-facts,.metric-grid{display:flex;flex-wrap:wrap;gap:.65rem}.topic-facts span,.metric{border:1px solid var(--line);background:var(--soft);padding:.55rem .7rem;border-radius:4px}.metric{min-width:10rem}.metric strong{display:block;font-size:1.5rem}.context-panel{float:right;width:18rem;margin:0 0 1rem 2rem;padding:1rem;border:1px solid var(--line);background:var(--soft)}.topic-article{display:flex;flex-direction:column;max-width:54rem}.topic-section{order:2;scroll-margin-top:5rem}.topic-section .prose,.topic-section>p{max-width:48rem}.topic-toc{max-width:48rem;margin:1.5rem 0;padding:1rem;border:1px solid var(--line);background:var(--soft)}.topic-toc ol{columns:2;margin:.5rem 0}.topic-toc a{color:var(--accent)}.review-nav{display:none}.review-callout{border-left:4px solid var(--accent);padding:.35rem 1rem;background:var(--soft)}.concept-list{display:block}.concept-list>div{margin:.8rem 0}.concept-list dd{margin:.25rem 0 0 1rem}.synthesis-provenance{white-space:nowrap}.synthesis-provenance small{display:block;color:var(--muted);white-space:normal}.claim-reference{font-family:ui-monospace,monospace;font-size:.8rem}.example{padding:.3rem 1rem;border-left:3px solid var(--line)}.example-kind{color:var(--muted);font-size:.85rem}.flow-steps{max-width:45rem}.relationship-figure,.flow-figure{margin:1rem 0;overflow-x:auto}.relationship-figure figcaption,.flow-figure figcaption{color:var(--muted);font-size:.85rem}.normal-flow{min-width:650px;max-width:100%;height:auto}.normal-flow rect{fill:var(--soft);stroke:#8795a2}.normal-flow path{stroke:#8795a2;fill:none}.normal-flow text{font-size:13px;fill:var(--ink)}dl{display:grid;grid-template-columns:max-content 1fr;gap:.25rem .75rem}dt{font-weight:700}.knowledge-card,.conflict-card,.gap-card{border:1px solid var(--line);border-left:4px solid var(--accent);padding:.85rem 1rem;margin:.75rem 0;background:#fff}.knowledge-card header,.conflict-card header{display:flex;gap:.55rem;align-items:center}.review-impact{background:var(--soft);padding:.5rem}.conflict-card{border-left-color:var(--danger)}.gap-card{border-left-color:var(--warn)}.badge{display:inline-block;border:1px solid var(--line);border-radius:1rem;padding:.08rem .45rem;font-size:.78rem}.severity-critical,.severity-high{border-color:#a66;color:var(--danger)}.citation{font-size:.78rem;vertical-align:super}.evidence-list li,.source-list li{margin:1rem 0}.evidence-list blockquote{margin:.5rem 0;padding:.5rem 1rem;border-left:3px solid var(--line);color:var(--muted)}.checklist{list-style:none;padding:0}.checklist li{padding:.35rem;border-bottom:1px solid var(--line)}.table-wrap{overflow-x:auto}table{width:100%;border-collapse:collapse}caption{text-align:left;font-weight:700;margin:.5rem 0}th,td{text-align:left;vertical-align:top;border:1px solid var(--line);padding:.45rem}.coverage-bar{height:.7rem;background:#e2e7eb;border-radius:1rem;overflow:hidden}.coverage-bar>span{display:block;height:100%;background:var(--accent)}.domain-model{min-width:680px;max-width:57rem;width:100%}.domain-model rect{fill:#f4f6f8;stroke:#8795a2}.domain-model path{stroke:#8795a2;fill:none}.domain-model marker path{fill:#8795a2}.domain-model text{font-size:14px;fill:#17212b}.domain-model .edge-label{font-size:12px;fill:var(--muted)}.search-results{position:fixed;z-index:8;top:3.6rem;left:20rem;right:2rem;max-height:70vh;overflow:auto;background:#fff;border:1px solid #8795a2;box-shadow:0 6px 18px #0002;padding:.5rem}.search-results a{display:block;padding:.55rem;color:var(--ink);text-decoration:none;border-bottom:1px solid var(--line)}.search-results small{color:var(--muted)}body.review-mode .reading-nav{display:none}body.review-mode .review-nav{display:block}body.review-mode .topic-article>.review-section{order:1;border-left:3px solid var(--accent);padding-left:1rem}body.review-mode .topic-article>.reading-only{order:3;color:#43505b}.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}.empty{color:var(--muted);font-style:italic}@media(max-width:820px){.layout{display:block}.side-nav{border-right:0;border-bottom:1px solid var(--line)}.context-panel{float:none;width:auto;margin:1rem 0}.topbar{flex-wrap:wrap}.search{order:3;flex-basis:100%}.search-results{left:1rem;right:1rem}.metric{min-width:8rem}.topic-toc ol{columns:1}}@media print{.topbar,.side-nav,.search-results,#mode-toggle{display:none!important}.layout{display:block}main{max-width:none;padding:0}.knowledge-card,.conflict-card,.gap-card,.example{break-inside:avoid}a{color:inherit;text-decoration:none}}'''


def _app_js() -> str:
    return r'''(()=>{const body=document.body,button=document.getElementById("mode-toggle"),query=new URLSearchParams(location.search);let review=query.get("mode")==="review"||localStorage.getItem("bk-mode")==="review";function apply(){body.classList.toggle("review-mode",review);body.classList.toggle("reading-mode",!review);if(button){button.setAttribute("aria-pressed",String(review));button.textContent=review?"Reading mode":"Review mode"}}if(button)button.addEventListener("click",()=>{review=!review;localStorage.setItem("bk-mode",review?"review":"reading");apply()});apply()})();'''


def _search_js() -> str:
    return r'''(()=>{const input=document.getElementById("site-search"),box=document.getElementById("search-results"),data=window.BK_SEARCH_INDEX||[],prefix=document.body.dataset.rootPrefix||"",reviewer=document.body.classList.contains("reviewer-view");if(!input||!box)return;const esc=s=>String(s||"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));input.addEventListener("input",()=>{const terms=input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);if(!terms.length){box.hidden=true;box.innerHTML="";return}const hits=data.filter(x=>terms.every(t=>(x.title+" "+x.text+" "+x.kind+" "+(x.authority||"")).toLowerCase().includes(t))).slice(0,30);box.innerHTML=hits.length?hits.map(x=>{const meta=reviewer?`${x.section_type||x.kind} · ${x.authority||"unclassified"}`:"Business knowledge";return `<a href="${prefix+encodeURI(x.url)}"><strong>${esc(x.title)}</strong><br><small>${esc(meta)}</small><br><span>${esc((x.snippet||x.text||"").slice(0,180))}</span></a>`}).join(""):"<p>No matching knowledge.</p>";box.hidden=false});document.addEventListener("keydown",e=>{if(e.key==="Escape"){box.hidden=true;input.blur()}})})();'''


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
        "index.html", "assets/site.css", "assets/app.js", "assets/search.js",
        "search-index.json", "reader-search-index.json",
        "review/index.html", "review/search-index.json", "review/search-data.js",
        "review/review-pack.json", "reports/coverage.html", "graph/graph-ir.json",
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
        for search_relative, script_relative, index_label, data_label in (
            ("reader-search-index.json", "assets/search-data.js", "reader-search-index", "search-data"),
            ("review/search-index.json", "review/search-data.js", "review-search-index", "review-search-data"),
        ):
            search = _json(stage / search_relative, [])
            if not isinstance(search, list):
                issues.append(f"{index_label}:not-list")
                continue
            for item in search:
                target = _text(item.get("url")) if isinstance(item, Mapping) else ""
                path_text, _separator, fragment = target.partition("#")
                target_path = stage / path_text
                if not path_text or not target_path.is_file():
                    issues.append(f"{index_label}:dangling:{target}")
                    continue
                if fragment and f'id="{fragment}"' not in target_path.read_text(encoding="utf-8"):
                    issues.append(f"{index_label}:dangling-fragment:{target}")
            search_script = (stage / script_relative).read_text(encoding="utf-8")
            prefix = "window.BK_SEARCH_INDEX="
            if not search_script.startswith(prefix) or not search_script.rstrip().endswith(";"):
                issues.append(f"{data_label}:invalid-wrapper")
            else:
                try:
                    embedded_search = json.loads(search_script[len(prefix):].strip().removesuffix(";"))
                except json.JSONDecodeError:
                    issues.append(f"{data_label}:invalid-json")
                else:
                    if embedded_search != search:
                        issues.append(f"{data_label}:index-parity")
        machine_search = _json(stage / "search-index.json", [])
        reviewer_search = _json(stage / "review/search-index.json", [])
        if machine_search != reviewer_search:
            issues.append("search-index:reviewer-parity")
        review = _json(stage / "review/review-pack.json", {})
        if review.get("schema_version") != "wuyong-business-knowledge/v1" or not isinstance(review.get("entries"), list):
            issues.append("review-pack:wrong-schema")
        snapshot = review.get("snapshot") if isinstance(review.get("snapshot"), Mapping) else {}
        digest_pattern = re.compile(r"^sha256:[0-9a-f]{64}$")
        if not digest_pattern.fullmatch(_text(snapshot.get("fact_digest"))):
            issues.append("review-pack:missing-fact-snapshot-digest")
        if not digest_pattern.fullmatch(_text(snapshot.get("manifest_digest"))):
            issues.append("review-pack:missing-manifest-digest")
        for entry in review.get("entries", []):
            if not isinstance(entry, Mapping):
                issues.append("review-pack:invalid-entry")
                continue
            required = {"claim_refs", "source_refs", "conflicts", "readiness", "authority_groups"}
            if required - set(entry):
                issues.append(f"review-pack:incomplete-entry:{_identifier(entry, 'topic_id', 'id')}")
            claim_refs = set(_text(x) for x in _as_list(entry.get("claim_refs")) if _text(x))
            packed_claim_refs = {
                _text(item.get("claim_id"))
                for group in ("authoritative", "advisory")
                for item in _as_list((entry.get("authority_groups") or {}).get(group))
                if isinstance(item, Mapping) and _text(item.get("claim_id"))
            }
            if packed_claim_refs != claim_refs:
                issues.append(f"review-pack:claim-ref-parity:{_identifier(entry, 'topic_id', 'id')}")
        graph = _json(stage / "graph/graph-ir.json", {})
        if graph.get("schema_version") != "wuyong-graph-ir/v1" or graph.get("graph_kind") != "business":
            issues.append("graph-ir:wrong-contract")
    except RenderError as exc:
        issues.append(str(exc))
    return sorted(set(issues))


def knowledge_status_envelope(model: Mapping[str, Any]) -> dict[str, Any]:
    """Summarize knowledge completeness from the canonical fact model.

    This is deliberately independent from command/process success so both the
    renderer and the public CLI adapter use one completion rule.
    """

    facts = _normalized_model(model)
    _validate_projection_closure(facts)
    coverage_percent = (
        round(
            sum(topic["coverage_percent"] for topic in facts["topics"])
            / len(facts["topics"])
        )
        if facts["topics"]
        else 0
    )
    target_met_count = sum(
        1
        for topic in facts["topics"]
        if LEVEL_RANK.get(topic["knowledge_level"], 0)
        >= LEVEL_RANK.get(topic["target_level"], 0)
        and topic["coverage_percent"] > 0
    )
    gap_count = sum(len(topic["gaps"]) for topic in facts["topics"])
    critical_gaps = sum(len(topic["critical_gaps"]) for topic in facts["topics"])
    unresolved_conflicts = sum(
        1 for item in facts["conflicts"] if _conflict_is_unresolved(item)
    )
    critical_conflicts = sum(
        1
        for item in facts["conflicts"]
        if _conflict_is_unresolved(item)
        and _text(item.get("severity")).lower() in {"critical", "high"}
    )
    freshness_counts = Counter(
        topic["knowledge_freshness"] for topic in facts["topics"]
    )
    coverage_complete = bool(facts["topics"]) and target_met_count == len(facts["topics"])
    freshness_complete = bool(facts["topics"]) and all(
        topic["knowledge_freshness"] == "current" for topic in facts["topics"]
    )
    knowledge_complete = (
        coverage_complete
        and freshness_complete
        and gap_count == 0
        and unresolved_conflicts == 0
    )
    return {
        "knowledge_status": (
            "complete" if knowledge_complete else "partial" if facts["topics"] else "empty"
        ),
        "coverage": {
            "percent": coverage_percent,
            "topic_count": len(facts["topics"]),
            "target_met_count": target_met_count,
            "complete": coverage_complete,
        },
        "freshness": {
            "counts": dict(sorted(freshness_counts.items())),
            "complete": freshness_complete,
        },
        "gaps": {
            "count": gap_count,
            "critical_count": critical_gaps,
            "present": gap_count > 0,
        },
        "conflicts": {
            "unresolved_count": unresolved_conflicts,
            "critical_count": critical_conflicts,
            "present": unresolved_conflicts > 0,
        },
    }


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
    _validate_projection_closure(facts)
    config = facts["config"]
    project = project_name or _identifier(config, "project", "project_name", "domain") or root.parent.name
    map_source = business_map_source or _identifier(config, "business_map_source", "business_map_root") or "unknown"
    source_by_id = {x["source_id"]: x for x in facts["sources"]}
    reader_search_index = _search_index(facts, view="reader")
    reviewer_search_index = _search_index(facts, view="reviewer")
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
        _write_text(stage, "assets/search-data.js", "window.BK_SEARCH_INDEX=" + json.dumps(reader_search_index, ensure_ascii=False, separators=(",", ":")) + ";\n")
        _write_text(stage, "review/search-data.js", "window.BK_SEARCH_INDEX=" + json.dumps(reviewer_search_index, ensure_ascii=False, separators=(",", ":")) + ";\n")
        # The root index is the established machine projection consumed by
        # validators.  Reader pages never load it; they use the sanitized
        # reader index and script generated from the same normalized model.
        _write_json(stage, "search-index.json", reviewer_search_index)
        _write_json(stage, "reader-search-index.json", reader_search_index)
        _write_json(stage, "review/search-index.json", reviewer_search_index)
        _write_json(stage, "review/review-pack.json", review_pack)
        _write_json(stage, "graph/graph-ir.json", graph)

        knowledge_envelope = knowledge_status_envelope(facts)
        coverage_percent = knowledge_envelope["coverage"]["percent"]
        ready = sum(1 for x in facts["topics"] if x["review_ready"])
        gap_count = knowledge_envelope["gaps"]["count"]
        critical_gaps = knowledge_envelope["gaps"]["critical_count"]
        unresolved_conflicts = knowledge_envelope["conflicts"]["unresolved_count"]
        critical_conflicts = knowledge_envelope["conflicts"]["critical_count"]
        current_topics = sum(1 for x in facts["topics"] if x["knowledge_freshness"] == "current")
        topic_directory = "".join(
            f'<li><a href="topics/{_h(x["slug"])}.html">{_h(x["title"])}</a> · {_h(x["domain"])} · freshness {_h(x["knowledge_freshness"])}</li>'
            for x in facts["topics"]
        )
        home = f'''<header><p class="eyebrow">{_h(project)}</p><h1>Business Knowledge</h1>
<p>Business conclusions, explanations, limitations, and readable references for this project.</p></header>
<section aria-labelledby="summary"><h2 id="summary">Knowledge summary</h2><div class="metric-grid">
<div class="metric"><span>Topics</span><strong>{len(facts["topics"])}</strong></div>
<div class="metric"><span>Current</span><strong>{current_topics}</strong></div></div></section>
<section><h2>Topics</h2><ul>{topic_directory or '<li>No knowledge topic recorded.</li>'}</ul></section>
<section><h2>Recently updated</h2><ul>{''.join(f'<li><a href="topics/{_h(x["slug"])}.html">{_h(x["title"])}</a> · {_h(x["last_researched_at"] or "unknown")}</li>' for x in sorted(facts["topics"],key=lambda y:y["last_researched_at"],reverse=True)[:8]) or '<li>No research recorded.</li>'}</ul></section>'''
        _write_text(stage, "index.html", _shell(title="Knowledge", body=home, topics=facts["topics"], prefix="", view="reader"))

        for topic in facts["topics"]:
            reader_body = _topic_page(topic, facts, source_by_id, view="reader")
            reviewer_body = _topic_page(topic, facts, source_by_id, view="reviewer")
            _write_text(stage, f"topics/{topic['slug']}.html", _shell(title=topic["title"], body=reader_body, topics=facts["topics"], prefix="../", view="reader"))
            _write_text(stage, f"review/topics/{topic['slug']}.html", _shell(title=topic["title"], body=reviewer_body, topics=facts["topics"], prefix="../../", view="reviewer"))

        domains: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for topic in facts["topics"]:
            domains[topic["domain"]].append(topic)
        claims_by_topic: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for claim in facts["claims"]:
            claims_by_topic[claim.get("topic_id", "")].append(claim)
        for domain, topics in domains.items():
            domain_claims = [claim for topic in topics for claim in claims_by_topic[topic["topic_id"]]]
            standards_claims = [x for x in domain_claims if x["claim_type"] == "standard_requirement"]
            important_rules = [x for x in domain_claims if x["claim_type"] in {"business_rule", "invariant"} and _text(x.get("severity") or x.get("review_severity")) in {"critical", "high"}]
            failures = [x for x in domain_claims if x["claim_type"] in {"failure_mode", "edge_case", "risk"}]
            domain_sources = {sid for claim in domain_claims for sid in claim.get("source_ids", [])}
            taxonomy = _domain_taxonomy_record(facts, domain)
            summary = _identifier(taxonomy, "summary", "overview", "description")
            domain_gaps = [topic for topic in topics if topic.get("gaps") and topic.get("priority") in {"critical", "high"}]
            topic_links = "".join(f'<li><a href="../topics/{_h(x["slug"])}.html">{_h(x["title"])}</a> · freshness {_h(x["knowledge_freshness"])}</li>' for x in topics)
            limitations = "".join(
                f'<article class="gap-card"><h3>{_h(x["title"])}</h3><p>{_h("; ".join(_text(g if not isinstance(g, Mapping) else g.get("question") or g.get("description")) for g in x["gaps"]))}</p></article>'
                for x in domain_gaps
            )
            body = f'''<header><p class="eyebrow">Domain</p><h1>{_h(domain)}</h1><p>{_h(summary) if summary else "Related business knowledge grouped for easier reading."}</p>
<p>{len(topics)} knowledge topics.</p></header>
<section><h2>Key Topics</h2><ul>{topic_links}</ul></section>
<section><h2>Topic Relationships</h2>{_domain_svg(topics, facts["relationships"], facts["entities"], facts["claims"], facts["sources"], view="reader")}</section>
<section><h2>Important Standards</h2>{''.join(_claim_card(x,source_by_id,view="reader") for x in standards_claims) or '<p class="empty">No domain standard recorded.</p>'}</section>
<section><h2>Important Business Rules</h2>{''.join(_claim_card(x,source_by_id,view="reader") for x in important_rules) or '<p class="empty">No important rule recorded.</p>'}</section>
<section><h2>Failures and Edge Cases</h2>{''.join(_claim_card(x,source_by_id,view="reader") for x in failures) or '<p class="empty">No failure theme recorded.</p>'}</section>
<section><h2>Limitations and Open Questions</h2>{limitations or '<p class="empty">No limitation recorded.</p>'}</section>
<section><h2>Sources</h2>{_source_list([source_by_id[x] for x in sorted(domain_sources) if x in source_by_id], domain_claims, view="reader")}</section>'''
            _write_text(stage, f"domains/{_slug(domain)}.html", _shell(title=domain, body=body, topics=facts["topics"], prefix="../", view="reader"))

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
            _write_text(stage, f"review/{filename}", _shell(title=label, body=body, topics=facts["topics"], prefix="../", view="reviewer"))
            review_links.append(f'<li><a href="{filename}">{_h(label)}</a> · {len(selected)}</li>')
            all_review_cards.extend(selected)
        gaps = [x for x in facts["topics"] if x["critical_gaps"]]
        reviewer_topics = "".join(
            f'<li><a href="topics/{_h(x["slug"])}.html">{_h(x["title"])}</a> · {_h(x["knowledge_level"])} · {x["coverage_percent"]}%</li>'
            for x in facts["topics"]
        )
        review_home = f'''<header><p class="eyebrow">Reviewer / Agent entry</p><h1>Business-Correctness Review</h1>
<p>Use these evidence-linked constraints with Business Map intent and Code Map implementation truth.</p></header>
<section><h2>Reviewer topics</h2><ul>{reviewer_topics}</ul></section>
<section><h2>Review collections</h2><ul>{''.join(review_links)}</ul></section>
<section><h2>Reviewer reports</h2><ul><li><a href="../reports/coverage.html">Coverage</a></li><li><a href="../reports/gaps.html">Gaps</a></li><li><a href="../reports/conflicts.html">Conflicts</a></li><li><a href="../reports/freshness.html">Freshness</a></li><li><a href="../reports/sources.html">Source quality</a></li></ul></section>
<section class="review-section"><h2>Critical gaps</h2>{''.join(f'<article class="gap-card"><strong>{_h(x["title"])}</strong><p>{_h("; ".join(_text(g) for g in x["critical_gaps"]))}</p></article>' for x in gaps) or '<p>No critical gap recorded.</p>'}</section>
<section class="review-section"><h2>Unresolved conflicts</h2>{''.join(_conflict_card(x) for x in facts["conflicts"] if _conflict_is_unresolved(x)) or '<p>No unresolved conflict recorded.</p>'}</section>'''
        _write_text(stage, "review/index.html", _shell(title="Review", body=review_home, topics=facts["topics"], prefix="../", view="reviewer"))

        coverage_body = '<header><p class="eyebrow">Report</p><h1>Coverage</h1></header>' + _coverage_table(facts["topics"])
        _write_text(stage, "reports/coverage.html", _shell(title="Coverage report", body=coverage_body, topics=facts["topics"], prefix="../", view="reviewer"))
        gap_body = '<header><p class="eyebrow">Report</p><h1>Critical / High Knowledge Gaps</h1></header>' + "".join(
            f'<article class="gap-card"><h2>{_h(x["title"])}</h2><p>{_h("; ".join(_text(g if not isinstance(g,Mapping) else g.get("description") or g.get("question")) for g in x["critical_gaps"]))}</p><p><strong>Review impact:</strong> {_h(x.get("why_it_matters_to_code_review") or x.get("why_it_matters") or x.get("review_relevance") or "Gap may prevent business-correctness decisions.")}</p></article>' for x in gaps
        )
        _write_text(stage, "reports/gaps.html", _shell(title="Gap report", body=gap_body, topics=facts["topics"], prefix="../", view="reviewer"))
        conflict_body = '<header><p class="eyebrow">Report</p><h1>Knowledge Conflicts</h1></header>' + ("".join(_conflict_card(x) for x in facts["conflicts"]) or '<p>No conflict recorded.</p>')
        _write_text(stage, "reports/conflicts.html", _shell(title="Conflict report", body=conflict_body, topics=facts["topics"], prefix="../", view="reviewer"))
        stale_topics = [x for x in facts["topics"] if x["knowledge_freshness"] in {"aging", "stale", "unknown", "refresh_required"}]
        freshness_body = '<header><p class="eyebrow">Report</p><h1>Freshness</h1></header><div class="table-wrap"><table><caption>Knowledge freshness</caption><thead><tr><th>Topic</th><th>Status</th><th>Last researched</th><th>Latest source check</th></tr></thead><tbody>' + "".join(
            f'<tr><th scope="row"><a href="../review/topics/{_h(x["slug"])}.html">{_h(x["title"])}</a></th><td>{_h(x["knowledge_freshness"])}</td><td>{_h(x["last_researched_at"] or "unknown")}</td><td>{_h(x["source_latest_checked_at"] or "unknown")}</td></tr>' for x in stale_topics
        ) + '</tbody></table></div>'
        _write_text(stage, "reports/freshness.html", _shell(title="Freshness report", body=freshness_body, topics=facts["topics"], prefix="../", view="reviewer"))
        tier_counts = Counter(_text(x.get("tier")) or "unknown" for x in facts["sources"])
        publisher_docs = Counter(_text(x.get("publisher")) or "unknown" for x in facts["sources"])
        single_source = sum(1 for x in facts["claims"] if len(set(x.get("source_ids", []))) == 1)
        source_body = f'''<header><p class="eyebrow">Report</p><h1>Sources</h1></header>
<section><h2>Quality metrics</h2><p>Tier distribution: {_h(dict(sorted(tier_counts.items())))}</p><p>Single-source claims: {single_source}</p><p>Publishers: {_h(dict(sorted(publisher_docs.items())))}</p></section>
<section><h2>Registry</h2>{_source_list(facts["sources"],facts["claims"])}</section>'''
        _write_text(stage, "reports/sources.html", _shell(title="Source report", body=source_body, topics=facts["topics"], prefix="../", view="reviewer"))

        issues = validate_staged_site(stage)
        if issues:
            raise RenderError("staged site validation failed: " + "; ".join(issues))

        owned = sorted(path.relative_to(stage).as_posix() for path in stage.rglob("*") if path.is_file())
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
            "topic_count": len(facts["topics"]), "search_entry_count": len(reader_search_index),
            "review_pack_entity_count": len(review_pack["entries"]),
            "graph_node_count": len(graph["nodes"]), "graph_edge_count": len(graph["edges"]),
            "coverage_average": coverage_percent, "review_ready_topic_count": ready,
            "gap_count": gap_count, "critical_gap_count": critical_gaps,
            "unresolved_conflict_count": unresolved_conflicts,
            "critical_conflict_count": critical_conflicts,
        }
        return {
            # ``status`` remains the backward-compatible renderer/process
            # outcome.  Knowledge completeness is intentionally independent:
            # a valid partial knowledge site is still a successful render.
            "status": "pass", "process_success": True,
            **knowledge_envelope,
            "html_contract": SITE_CONTRACT, "output_root": str(root),
            "generated_file_count": len(owned), "generated_files": owned, "metrics": metrics,
        }
    finally:
        shutil.rmtree(stage, ignore_errors=True)


__all__ = [
    "RenderError",
    "canonical_graph_projection",
    "knowledge_status_envelope",
    "load_fact_model",
    "render_site",
    "validate_staged_site",
]
