#!/usr/bin/env python3
"""Deterministic contracts for the wuyong-business-knowledge CLI.

The model/host performs web research.  This module owns the filesystem boundary,
Business Map dependency, evidence ingestion, coverage/readiness calculations and
the structured projection consumed by the static renderer.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit, urlunsplit


OWNER = "wuyong-business-knowledge"
SCHEMA = "wuyong-business-knowledge/v1"
GRAPH_SCHEMA = "wuyong-graph-ir/v1"
DIMENSIONS = (
    "definition", "domain_model", "business_rules", "standards",
    "inputs_outputs", "failure_modes", "edge_cases", "compatibility",
    "testing", "industry_reference",
)
CRITICAL_DIMENSIONS = ("business_rules", "failure_modes", "edge_cases", "testing")
CLAIM_TYPES = {
    "definition", "domain_model", "business_rule", "invariant",
    "standard_requirement", "input_output", "failure_mode", "edge_case",
    "compatibility", "test_requirement", "acceptance_rule",
    "industry_reference", "limitation", "risk",
}
CLAIM_DIMENSION = {
    "definition": "definition", "domain_model": "domain_model",
    "business_rule": "business_rules", "invariant": "business_rules",
    "standard_requirement": "standards", "input_output": "inputs_outputs",
    "failure_mode": "failure_modes", "edge_case": "edge_cases",
    "compatibility": "compatibility", "test_requirement": "testing",
    "acceptance_rule": "testing", "industry_reference": "industry_reference",
    "limitation": "edge_cases", "risk": "failure_modes",
}
PRIORITY_TYPES = {
    "critical": {"Protocol", "Standard", "RiskBoundary", "VerificationGap"},
    "high": {"Feature", "BusinessBehavior", "Scenario", "Requirement", "DataFormat", "DeviceCapability"},
    "normal": {"BusinessObject", "Process", "Workflow", "Limitation", "Product"},
}
IGNORE_DIRS = {
    ".git", "node_modules", "dist", "build", "out", "output", "target",
    ".venv", "venv", "codex_context", "codex_artifact", "business-knowledge",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".tox",
}
REQUIRED_DATA_FILES = (
    "research-topics.jsonl", "sources.jsonl", "claims.jsonl", "entities.jsonl",
    "relationships.jsonl", "business-map-links.jsonl", "business-rules.jsonl",
    "invariants.jsonl", "failure-modes.jsonl", "edge-cases.jsonl",
    "acceptance-rules.jsonl", "conflicts.jsonl", "manual-notes.jsonl",
    "research-queries.jsonl",
)
NORMATIVE_LANGUAGE = re.compile(
    r"\b(?:must(?:\s+not)?|should(?:\s+not)?|shall(?:\s+not)?|required|forbidden|prohibited)\b",
    re.IGNORECASE,
)
LEVEL_RANK = {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4}


class KnowledgeError(RuntimeError):
    def __init__(self, reason: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.reason = reason
        self.details = details

    def result(self) -> dict[str, Any]:
        return {"status": "blocked", "reason": self.reason, "message": str(self), **self.details}


@dataclass(frozen=True)
class Resolution:
    project_root: Path
    business_map_root: Path
    output_root: Path
    selection: str
    directories_scanned: int
    candidate_count: int

    def json(self) -> dict[str, Any]:
        return {
            "status": "pass", "project_root": str(self.project_root),
            "business_map_root": str(self.business_map_root),
            "business_map_access": "read_only", "business_map_selection": self.selection,
            "output_root": str(self.output_root), "directories_scanned": self.directories_scanned,
            "candidate_count": self.candidate_count,
        }


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def digest(value: Any) -> str:
    raw = value if isinstance(value, bytes) else stable_json(value).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _canonical_module(relative: str, name: str) -> Any:
    # Installed repo-managed skills are siblings.  Importing the canonical owner
    # keeps YAML/config semantics shared without copying its parser.
    candidate = Path(__file__).resolve().parents[2] / "wuyong-business-map" / "scripts" / relative
    if not candidate.is_file() or candidate.is_symlink():
        raise KnowledgeError("business_map_contract_unavailable", f"canonical Business Map helper is unavailable: {candidate}")
    spec = importlib.util.spec_from_file_location(name, candidate)
    if spec is None or spec.loader is None:
        raise KnowledgeError("business_map_contract_unavailable", f"cannot load canonical Business Map helper: {candidate}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _common() -> Any:
    return _canonical_module("_business_kb_common.py", "wuyong_business_map_common_for_knowledge")


def _is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        attrs = getattr(os.lstat(path), "st_file_attributes", 0)
    except FileNotFoundError:
        return False
    return bool(attrs & 0x400)


def _reject_link_components(path: Path, reason: str = "path_boundary") -> None:
    absolute = path.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if current.exists() and _is_link_or_reparse(current):
            raise KnowledgeError(reason, f"path contains symlink/reparse/junction: {current}")


def _within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _map_paths(root: Path) -> tuple[dict[str, Any], dict[str, Path]]:
    common = _common()
    config_file = root / "kb-config.yml"
    if not config_file.is_file() or _is_link_or_reparse(config_file):
        raise ValueError("kb-config.yml is missing or unsafe")
    config = common.load_config(root, config_file)
    paths = {
        "nodes": common.config_path(root, config, "nodes_path", "graph/nodes.jsonl"),
        "edges": common.config_path(root, config, "edges_path", "graph/edges.jsonl"),
        "manifest": common.config_path(root, config, "graph_manifest_path", "graph/graph-manifest.json"),
    }
    resolved_root = root.resolve(strict=True)
    for label, path in paths.items():
        _reject_link_components(path, "business_map_invalid")
        resolved = path.resolve(strict=True)
        if not _within(resolved, resolved_root) or not resolved.is_file():
            raise ValueError(f"canonical {label} file is missing or outside Business Map root")
    # Parse all markers; a mere filename match is not a valid Business Map.
    _nodes, node_errors = common.load_jsonl(paths["nodes"])
    _edges, edge_errors = common.load_jsonl(paths["edges"])
    if node_errors or edge_errors:
        raise ValueError("canonical graph JSONL is invalid: " + "; ".join([*node_errors, *edge_errors]))
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("graph manifest is not an object")
    return config, paths


def is_valid_business_map(root: Path) -> bool:
    try:
        if not root.is_dir() or _is_link_or_reparse(root):
            return False
        _reject_link_components(root, "business_map_invalid")
        _map_paths(root)
        return True
    except (OSError, ValueError, json.JSONDecodeError, KnowledgeError):
        return False


def resolve_business_map(project_root: Path, explicit: Path | None = None) -> tuple[Path, str, int, int]:
    project_root = project_root.resolve(strict=True)
    if explicit is not None:
        candidate = explicit if explicit.is_absolute() else project_root / explicit
        _reject_link_components(candidate, "business_map_invalid")
        if not candidate.exists() or not is_valid_business_map(candidate):
            raise KnowledgeError(
                "business_map_invalid",
                f"Explicit Business Map root is not a valid canonical Business Map: {candidate}",
                candidates=[str(candidate)],
            )
        return candidate.resolve(strict=True), "explicit", 0, 1

    preferred = project_root / ".business-map"
    if is_valid_business_map(preferred):
        return preferred.resolve(strict=True), "cwd-default", 1, 1

    candidates: list[Path] = []
    scanned = 0
    for current, directories, _files in os.walk(project_root, topdown=True, followlinks=False):
        scanned += 1
        current_path = Path(current)
        kept: list[str] = []
        for name in sorted(directories):
            child = current_path / name
            if name in IGNORE_DIRS or _is_link_or_reparse(child):
                continue
            kept.append(name)
        directories[:] = kept
        if current_path != preferred and is_valid_business_map(current_path):
            candidates.append(current_path.resolve(strict=True))
            directories[:] = []
    candidates = sorted(set(candidates), key=lambda item: item.as_posix())
    if not candidates:
        raise KnowledgeError(
            "business_map_required",
            f"Business Map is required before Business Knowledge can be researched. No valid Business Map was found under {project_root}. Create/build the Business Map first or specify --business-map-root.",
            candidates=[], directories_scanned=scanned, candidate_count=0,
        )
    if len(candidates) > 1:
        raise KnowledgeError(
            "business_map_ambiguous", "multiple equally credible Business Map roots were found; specify --business-map-root",
            candidates=[str(item) for item in candidates], directories_scanned=scanned,
            candidate_count=len(candidates),
        )
    return candidates[0], "unique-nested", scanned, 1


def resolve_all(
    project_root: Path,
    business_map_root: Path | None,
    output_root: Path | None,
    *,
    no_touch_paths: Iterable[Path] = (),
) -> Resolution:
    project_root = project_root.resolve(strict=True)
    map_root, selection, scanned, count = resolve_business_map(project_root, business_map_root)
    if output_root is None:
        output = project_root / "business-knowledge"
    else:
        output = output_root if output_root.is_absolute() else project_root / output_root
    _reject_link_components(output, "output_boundary")
    output = output.resolve(strict=False)
    if output_root is None and not _within(output, project_root):
        raise KnowledgeError("output_boundary", "default Business Knowledge output must remain inside current working directory")
    for raw_protected in no_touch_paths:
        protected = raw_protected if raw_protected.is_absolute() else project_root / raw_protected
        _reject_link_components(protected, "output_boundary")
        protected = protected.resolve(strict=False)
        if output == protected or _within(output, protected) or _within(protected, output):
            raise KnowledgeError(
                "output_boundary",
                f"Business Knowledge output overlaps a no_touch path: {protected}",
            )
    return Resolution(project_root, map_root, output, selection, scanned, count)


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise KnowledgeError("invalid_fact_layer", f"{path}:{line_no}: JSONL row must be an object")
        rows.append(item)
    return rows


def _jsonl(rows: Iterable[Mapping[str, Any]]) -> str:
    return "".join(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n" for row in rows)


def _atomic_text(path: Path, text: str) -> None:
    _reject_link_components(path, "output_boundary")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and _is_link_or_reparse(path):
        raise KnowledgeError("output_boundary", f"refusing to overwrite symlink/reparse output: {path}")
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _owned_manifest(output: Path, creating: bool = False) -> dict[str, Any]:
    manifest_path = output / "manifest.json"
    if not output.exists():
        return {}
    if not output.is_dir() or _is_link_or_reparse(output):
        raise KnowledgeError("output_boundary", f"output root is not a safe directory: {output}")
    if manifest_path.is_file():
        manifest = _read_json(manifest_path, {})
        if manifest.get("owner") != OWNER or manifest.get("schema_version") != SCHEMA:
            raise KnowledgeError("output_root_unowned", f"output manifest is not owned by {OWNER}: {manifest_path}")
        return manifest
    if any(output.iterdir()):
        raise KnowledgeError("output_root_unowned", f"existing non-empty output has no {OWNER} ownership manifest: {output}")
    return {}


def _publish(output: Path, files: Mapping[str, str], manifest_fields: Mapping[str, Any]) -> None:
    previous = _owned_manifest(output, creating=True)
    previous_files = set(previous.get("generated_files") or [])
    for relative in files:
        candidate = Path(relative)
        if candidate.is_absolute() or ".." in candidate.parts or relative in {"", ".", "manifest.json"}:
            raise KnowledgeError("output_boundary", f"invalid generated output path: {relative!r}")
        target = output / relative
        if target.exists() and relative not in previous_files and previous:
            raise KnowledgeError("output_file_unowned", f"refusing to overwrite unowned output file: {target}")
    generated = sorted(previous_files | set(files) | {"manifest.json"})
    manifest = {
        "schema_version": SCHEMA, "owner": OWNER, "generated_files": generated,
        "updated_at": now(), **dict(manifest_fields),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{output.name}.stage-", dir=output.parent))
    backup = output.parent / f".{output.name}.backup-{stage.name.rsplit('-', 1)[-1]}"
    moved_old = False
    published = False
    try:
        if output.exists():
            for existing in output.rglob("*"):
                if _is_link_or_reparse(existing):
                    raise KnowledgeError("output_boundary", f"refusing to stage unsafe output entry: {existing}")
            shutil.copytree(output, stage, dirs_exist_ok=True)
        for relative, content in sorted(files.items()):
            _atomic_text(stage / relative, content)
        _atomic_text(stage / "manifest.json", stable_json(manifest))
        # Validate the complete staged batch before exposing any of it.
        staged_manifest = _read_json(stage / "manifest.json", {})
        if staged_manifest != manifest:
            raise KnowledgeError("atomic_publish_invalid", "staged ownership manifest failed read-back validation")
        for relative, content in files.items():
            target = stage / relative
            if not target.is_file() or target.read_text(encoding="utf-8") != content:
                raise KnowledgeError("atomic_publish_invalid", f"staged generated file failed read-back validation: {relative}")
        if output.exists():
            os.replace(output, backup)
            moved_old = True
        try:
            os.replace(stage, output)
            published = True
        except Exception:
            if moved_old and backup.exists() and not output.exists():
                os.replace(backup, output)
                moved_old = False
            raise
        if moved_old:
            shutil.rmtree(backup)
            moved_old = False
    finally:
        if not published and moved_old and backup.exists() and not output.exists():
            os.replace(backup, output)
        shutil.rmtree(stage, ignore_errors=True)
        if published and backup.exists():
            shutil.rmtree(backup, ignore_errors=True)


def _map_digest(root: Path) -> str:
    _config, paths = _map_paths(root)
    value = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in sorted(paths.items())}
    return digest(value)


def _node_id(node: Mapping[str, Any], index: int) -> str:
    return str(node.get("id") or node.get("node_id") or f"BUS-MAP-{index:05d}")


def _topic_id(node_id: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", node_id.casefold()).strip("-")
    return f"topic-{cleaned or hashlib.sha256(node_id.encode()).hexdigest()[:12]}"


def _priority(node_type: str, node: Mapping[str, Any]) -> str:
    explicit = str(node.get("priority") or "").lower()
    if explicit in {"critical", "high", "normal", "background"}:
        return explicit
    for priority, types in PRIORITY_TYPES.items():
        if node_type in types:
            return priority
    return "background"


def load_map_entities(root: Path) -> list[dict[str, Any]]:
    common = _common()
    _config, paths = _map_paths(root)
    nodes, errors = common.load_jsonl(paths["nodes"])
    if errors:
        raise KnowledgeError("business_map_invalid", "Business Map nodes are invalid", errors=errors)
    entities: list[dict[str, Any]] = []
    for index, node in enumerate(nodes, 1):
        node_id = _node_id(node, index)
        node_type = str(node.get("type") or "Unknown")
        label = str(node.get("label") or node.get("name") or node_id)
        priority = _priority(node_type, node)
        entities.append({
            "entity_id": node_id, "type": node_type, "label": label,
            "priority": priority, "source_digest": digest(node), "business_map_node": node,
        })
    return entities


def _research_topic(entity: Mapping[str, Any]) -> dict[str, Any]:
    priority = str(entity["priority"])
    target = "L3" if priority in {"critical", "high"} else ("L2" if priority == "normal" else "L1")
    questions = {
        dimension: [
            f"What evidence-backed {dimension.replace('_', ' ')} knowledge about {entity['label']} can materially change a business-correctness code-review decision?"
        ] for dimension in DIMENSIONS
    }
    return {
        "topic_id": _topic_id(str(entity["entity_id"])), "title": entity["label"],
        "business_map_node_refs": [entity["entity_id"]], "business_map_node_type": entity["type"],
        "business_map_source_digest": entity["source_digest"], "entity_digest": entity["source_digest"], "priority": priority,
        "target_level": target, "known": ["project intent and identity from Business Map"],
        "unknown": list(DIMENSIONS), "critical_questions": questions, "question_tree": questions,
        "query_families": [f"{dimension.replace('_', ' ')} query" for dimension in DIMENSIONS],
        "review_relevant_expansion_gate": True, "research_status": "planned",
        "why_it_matters_to_code_review": "",
    }


def plan(resolution: Resolution, *, topic_filter: str | None = None) -> dict[str, Any]:
    entities = load_map_entities(resolution.business_map_root)
    all_fresh = [_research_topic(entity) for entity in entities]
    fresh = all_fresh
    if topic_filter:
        fresh = [item for item in fresh if topic_filter in {item["topic_id"], *item["business_map_node_refs"]}]
    existing = {item.get("topic_id"): item for item in read_jsonl(resolution.output_root / "data/research-topics.jsonl")}
    merged: list[dict[str, Any]] = []
    changed = 0
    for item in fresh:
        old = existing.get(item["topic_id"])
        if old and old.get("business_map_source_digest") == item["business_map_source_digest"]:
            merged.append({**item, **old})
        else:
            changed += 1
            merged.append({**(old or {}), **item, "refresh_required": bool(old)})
    # Preserve researched knowledge for removed nodes, but mark it orphaned rather than deleting it.
    selected_ids = {item["topic_id"] for item in fresh}
    current_map_ids = {item["topic_id"] for item in all_fresh}
    for key, old in existing.items():
        if key in selected_ids:
            continue
        preserved = dict(old)
        if key not in current_map_ids:
            preserved["business_map_orphaned"] = True
        else:
            preserved.pop("business_map_orphaned", None)
        merged.append(preserved)
    files: dict[str, str] = {
        "config.json": stable_json({
            "schema_version": SCHEMA, "business_map_access": "read_only",
            "business_map_root": str(resolution.business_map_root),
            "project_root": str(resolution.project_root), "output_root": str(resolution.output_root),
            "knowledge_dimensions": list(DIMENSIONS), "fact_layer": "JSON/JSONL/Graph IR",
            "html_projection": "derived", "freshness_policy": "source-type-and-version-aware",
        }),
        "data/research-topics.jsonl": _jsonl(sorted(merged, key=lambda item: item["topic_id"])),
        "data/entities.jsonl": _jsonl({key: value for key, value in entity.items() if key != "business_map_node"} for entity in entities),
        "data/business-map-links.jsonl": _jsonl({"topic_id": _topic_id(str(e["entity_id"])), "business_map_node_id": e["entity_id"], "relation": "derived_from"} for e in entities),
    }
    for name in REQUIRED_DATA_FILES:
        relative = f"data/{name}"
        if relative not in files and not (resolution.output_root / relative).exists():
            files[relative] = ""
    if not (resolution.output_root / "data/coverage.json").exists():
        files["data/coverage.json"] = stable_json({"schema_version": SCHEMA, "topics": [], "metrics": {}})
    if not (resolution.output_root / "graph/graph-ir.json").exists():
        files["graph/graph-ir.json"] = stable_json(empty_graph())
    if not (resolution.output_root / "reports/business-map-adoption-proposals.jsonl").exists():
        files["reports/business-map-adoption-proposals.jsonl"] = ""
    _publish(resolution.output_root, files, {
        "business_map_root": str(resolution.business_map_root),
        "business_map_digest": _map_digest(resolution.business_map_root),
        "entity_digests": {str(item["entity_id"]): str(item["source_digest"]) for item in entities},
        "last_plan_at": now(), "topic_count": len(merged),
    })
    return {**resolution.json(), "action": "plan", "topic_count": len(merged), "changed_or_new_topic_count": changed}


def empty_graph() -> dict[str, Any]:
    return {
        "schema_version": GRAPH_SCHEMA, "graph_kind": "business",
        "graph_id": "business-knowledge", "namespace": "business-knowledge", "revision": 1,
        "evidence": [], "nodes": [], "edges": [], "applied_changesets": {},
    }


def _canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))


def _load_evidence(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    data = _read_json(path, None)
    if not isinstance(data, dict):
        raise KnowledgeError("web_evidence_invalid", "web research evidence must be a JSON object")
    sources = [dict(item) for item in data.get("sources", []) if isinstance(item, dict)]
    claims = [dict(item) for item in data.get("claims", []) if isinstance(item, dict)]
    conflicts = [dict(item) for item in data.get("conflicts", []) if isinstance(item, dict)]
    queries = [dict(item) for item in data.get("queries", []) if isinstance(item, dict)]
    if not sources or not claims:
        raise KnowledgeError("web_evidence_invalid", "web research evidence must contain opened sources and extracted claims")
    metadata = dict(data.get("research_round") or {}) if isinstance(data.get("research_round"), dict) else {}
    return sources, claims, conflicts, queries, metadata


def _normalize_queries(
    queries: list[dict[str, Any]],
    *,
    topic_ids: set[str],
    source_ids: set[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    normalized: list[dict[str, Any]] = []
    errors: list[str] = []
    if not queries:
        return [], ["web research evidence must record at least one research query"]
    for index, item in enumerate(queries, 1):
        query = " ".join(str(item.get("query") or "").split())
        topic_id = str(item.get("topic_id") or "")
        round_value = str(item.get("round") or "").strip()
        result_sources = sorted({str(value) for value in item.get("result_source_ids") or []})
        if not query:
            errors.append(f"query[{index}]: query is required")
        if topic_id not in topic_ids:
            errors.append(f"query[{index}]: unknown topic_id {topic_id!r}")
        if not round_value:
            errors.append(f"query[{index}]: round is required")
        missing = sorted(set(result_sources) - source_ids)
        if not result_sources or missing:
            errors.append(f"query[{index}]: result source closure failed; missing={missing}")
        normalized.append({
            **item,
            "query": query,
            "normalized_query": query.casefold(),
            "topic_id": topic_id,
            "round": round_value,
            "result_source_ids": result_sources,
        })
    return normalized, errors


def _validate_sources(sources: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    for source in sources:
        sid = str(source.get("source_id") or "")
        if not sid or sid in seen_ids:
            errors.append(f"source_id missing or duplicate: {sid!r}")
        seen_ids.add(sid)
        url = str(source.get("url") or "")
        if not url.startswith(("http://", "https://")):
            errors.append(f"{sid}: source URL must be an opened HTTP(S) resource")
        if str(source.get("tier") or "") not in {"A", "B", "C", "D"}:
            errors.append(f"{sid}: tier must be A/B/C/D")
        status = str(source.get("fetch_status") or source.get("status") or "")
        if status not in {"fetched", "opened", "available"}:
            errors.append(f"{sid}: source content was not opened/fetched")
        if source.get("evidence_origin") == "search_snippet" or not (source.get("content_digest") or source.get("relevant_excerpt")):
            errors.append(f"{sid}: search snippet/metadata alone is not evidence")
        source.setdefault("retrieved_at", now())
        source.setdefault("status", "available")
        source["url"] = _canonical_url(url) if url else url
    return errors


def _validate_claims(claims: list[dict[str, Any]], source_by_id: Mapping[str, Mapping[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for claim in claims:
        cid = str(claim.get("claim_id") or "")
        if not cid or cid in seen:
            errors.append(f"claim_id missing or duplicate: {cid!r}")
        seen.add(cid)
        ctype = str(claim.get("claim_type") or "")
        if ctype not in CLAIM_TYPES:
            errors.append(f"{cid}: unsupported claim_type {ctype!r}")
        refs = [str(item) for item in claim.get("source_ids") or []]
        missing = [sid for sid in refs if sid not in source_by_id]
        if not refs or missing:
            errors.append(f"{cid}: source closure failed; missing={missing}")
            continue
        tiers = {str(source_by_id[sid].get("tier")) for sid in refs}
        # Normative semantics are derived from the claim, never trusted from a
        # caller-controlled boolean that could downgrade a MUST/SHOULD rule.
        normative = ctype == "standard_requirement" or bool(NORMATIVE_LANGUAGE.search(str(claim.get("statement") or "")))
        claim["normative"] = normative
        verified = str(claim.get("verification_status") or "candidate") == "verified"
        if str(claim.get("verification_status") or "candidate") not in {"verified", "candidate", "unverified", "contradicted", "superseded"}:
            errors.append(f"{cid}: invalid verification_status")
        if normative and verified and "A" not in tiers:
            errors.append(f"{cid}: verified normative claim requires a Tier A source")
        if verified and tiers == {"D"}:
            errors.append(f"{cid}: Tier D-only evidence cannot promote a claim to verified")
        if ctype == "industry_reference":
            if normative:
                errors.append(f"{cid}: normative language cannot be classified as industry_reference")
            claim["normative"] = False
        claim.setdefault("observed_at", now())
        claim.setdefault("confidence", "medium")
        claim.setdefault("verification_status", "candidate")
        claim.setdefault("valid_from", "")
        claim.setdefault("valid_to", "")
        claim.setdefault("superseded_by", "")
        claim.setdefault("conflicts_with", [])
        valid_from = str(claim.get("valid_from") or "")
        valid_to = str(claim.get("valid_to") or "")
        if valid_from and valid_to and valid_from > valid_to:
            errors.append(f"{cid}: valid_from must not be after valid_to")
    for claim in claims:
        cid = str(claim.get("claim_id") or "")
        superseded_by = str(claim.get("superseded_by") or "")
        if superseded_by and superseded_by not in seen:
            errors.append(f"{cid}: superseded_by claim closure failed: {superseded_by}")
        missing_conflicts = [str(item) for item in claim.get("conflicts_with") or [] if str(item) not in seen]
        if missing_conflicts:
            errors.append(f"{cid}: conflicts_with claim closure failed: {missing_conflicts}")
    return errors


def _validate_conflicts(
    conflicts: list[dict[str, Any]],
    claim_ids: set[str],
    claim_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[str]:
    errors: list[str] = []
    for conflict in conflicts:
        conflict_id = str(conflict.get("conflict_id") or "")
        refs = [str(item) for item in conflict.get("claim_ids") or []]
        missing = [item for item in refs if item not in claim_ids]
        topic = str(conflict.get("topic") or conflict.get("topic_id") or "")
        severity = str(conflict.get("severity") or "").lower()
        if not conflict_id or len(refs) < 2 or missing:
            errors.append(f"{conflict_id or '<missing-conflict-id>'}: conflict claim closure failed; missing={missing}")
        if severity not in {"critical", "high", "medium", "low"}:
            errors.append(f"{conflict_id or '<missing-conflict-id>'}: conflict severity is required")
        if claim_by_id:
            referenced_topics = {
                str(claim_by_id[claim_id].get("topic_id") or "")
                for claim_id in refs if claim_id in claim_by_id
            }
            referenced_topics.discard("")
            if not topic and len(referenced_topics) == 1:
                topic = next(iter(referenced_topics))
                conflict["topic"] = topic
            elif not topic:
                errors.append(f"{conflict_id or '<missing-conflict-id>'}: conflict topic cannot be derived uniquely")
            if referenced_topics and topic and topic not in referenced_topics:
                errors.append(f"{conflict_id or '<missing-conflict-id>'}: conflict topic does not match referenced claims")
        elif not topic:
            errors.append(f"{conflict_id or '<missing-conflict-id>'}: conflict topic is required")
    return errors


def _source_family(source: Mapping[str, Any]) -> tuple[str, str]:
    publisher = str(source.get("publisher") or source.get("owner_or_vendor") or "unknown").strip().casefold()
    family = str(source.get("document_family") or source.get("standard_id") or "").strip().casefold()
    if not family:
        parts = urlsplit(str(source.get("url") or ""))
        family = f"{parts.netloc.casefold()}:{parts.path.rstrip('/').casefold()}"
    return publisher, family


def _annotate_support_diversity(claims: list[dict[str, Any]], source_by_id: Mapping[str, Mapping[str, Any]]) -> None:
    for claim in claims:
        families = {_source_family(source_by_id[sid]) for sid in claim.get("source_ids", []) if sid in source_by_id}
        publishers = {item[0] for item in families}
        claim["support_diversity"] = {
            "independent_source_count": len(families),
            "independent_publisher_count": len(publishers),
            "publisher_document_families": [f"{publisher}|{family}" for publisher, family in sorted(families)],
        }
        claim["support_status"] = "corroborated" if len(families) >= 2 and len(publishers) >= 2 else "single-source"


def _dedupe_sources(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_url: dict[str, dict[str, Any]] = {}
    for item in [*existing, *incoming]:
        key = _canonical_url(str(item.get("url") or "")) or str(item.get("source_id") or "")
        old = by_url.get(key)
        if old:
            # Preserve stable id while accepting newer metadata/version checks.
            by_url[key] = {**old, **item, "source_id": old.get("source_id")}
        else:
            by_url[key] = dict(item)
    return sorted(by_url.values(), key=lambda item: str(item.get("source_id")))


def _dedupe_claims(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {str(item.get("claim_id")): dict(item) for item in existing}
    for item in incoming:
        cid = str(item.get("claim_id"))
        if cid in by_id and by_id[cid].get("verification_status") == "verified" and item.get("verification_status") != "verified":
            continue
        by_id[cid] = {**by_id.get(cid, {}), **item}
    return sorted(by_id.values(), key=lambda item: str(item.get("claim_id")))


def _dedupe_conflicts(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {str(item.get("conflict_id")): dict(item) for item in existing if item.get("conflict_id")}
    for item in incoming:
        conflict_id = str(item.get("conflict_id") or "")
        if not conflict_id:
            conflict_id = "conflict-" + digest({"claim_ids": item.get("claim_ids", []), "topic": item.get("topic")})[:16]
            item["conflict_id"] = conflict_id
        by_id[conflict_id] = {**by_id.get(conflict_id, {}), **item}
    return sorted(by_id.values(), key=lambda item: str(item.get("conflict_id")))


def _coverage(topics: list[dict[str, Any]], claims: list[dict[str, Any]], conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    by_topic: dict[str, list[dict[str, Any]]] = {}
    for claim in claims:
        by_topic.setdefault(str(claim.get("topic_id") or ""), []).append(claim)
    unresolved_critical = {
        str(item.get("topic") or item.get("topic_id") or "")
        for item in conflicts if bool(item.get("unresolved", True)) and str(item.get("severity") or "").lower() == "critical"
    }
    rows: list[dict[str, Any]] = []
    for topic in topics:
        topic_id = str(topic["topic_id"])
        scores = {dimension: 0 for dimension in DIMENSIONS}
        topic_claims = by_topic.get(topic_id, [])
        structured_fact_gaps: list[str] = []
        for claim in topic_claims:
            dimension = CLAIM_DIMENSION.get(str(claim.get("claim_type")))
            if dimension:
                structured = True
                if claim.get("claim_type") in {"failure_mode", "risk", "edge_case", "limitation", "acceptance_rule", "test_requirement"}:
                    required = ("condition", "expected_behavior", "severity", "review_impact", "test_coverage")
                    missing = [field for field in required if not claim.get(field)]
                    structured = not missing
                    if missing:
                        structured_fact_gaps.append(f"{claim.get('claim_id')}:{','.join(missing)}")
                score = 2 if claim.get("verification_status") == "verified" and not claim.get("refresh_required") and structured else 1
                scores[dimension] = max(scores[dimension], score)
        percent = round(sum(scores.values()) / (len(DIMENSIONS) * 2) * 100, 1)
        critical_gaps = [dimension for dimension in CRITICAL_DIMENSIONS if scores[dimension] < 2]
        claim_types = {
            str(item.get("claim_type")) for item in topic_claims
            if item.get("verification_status") == "verified" and not item.get("refresh_required")
            and not any(gap.startswith(f"{item.get('claim_id')}:") for gap in structured_fact_gaps)
        }
        refresh_required = any(bool(item.get("refresh_required")) for item in topic_claims)
        review_pack_gaps = [
            label for label, supported in {
                "business_rules": "business_rule" in claim_types,
                "invariants": "invariant" in claim_types,
                "failure_modes": bool(claim_types & {"failure_mode", "risk"}),
                "edge_cases": bool(claim_types & {"edge_case", "limitation"}),
                "compatibility": "compatibility" in claim_types,
                "acceptance_rules": bool(claim_types & {"acceptance_rule", "test_requirement"}),
            }.items() if not supported
        ]
        review_ready = (
            percent >= 80 and not critical_gaps and not review_pack_gaps and topic_id not in unresolved_critical
            and not refresh_required
            and all(scores[dimension] >= 1 for dimension in DIMENSIONS if dimension != "industry_reference")
        )
        if review_ready and all(score == 2 for score in scores.values()):
            level = "L4"
        elif review_ready:
            level = "L3"
        elif all(scores[name] >= 1 for name in ("definition", "domain_model", "standards", "inputs_outputs")) and sum(value > 0 for value in scores.values()) >= 5:
            level = "L2"
        elif scores["definition"] >= 1:
            level = "L1"
        else:
            level = "L0"
        rows.append({
            "topic_id": topic_id, "priority": topic.get("priority"), "target_level": topic.get("target_level"),
            "knowledge_level": level, "coverage": scores, "coverage_percent": percent,
            "review_ready": review_ready, "critical_gaps": critical_gaps,
            "review_pack_gaps": review_pack_gaps,
            "critical_unresolved_conflict": topic_id in unresolved_critical,
            "refresh_required": refresh_required,
            "structured_fact_gaps": sorted(set(structured_fact_gaps)),
        })
    metrics = quality_metrics(rows, claims, conflicts, [])
    return {"schema_version": SCHEMA, "generated_at": now(), "topics": rows, "metrics": metrics}


def _coverage_target_met(rows: list[dict[str, Any]]) -> bool:
    if not rows:
        return False
    for row in rows:
        if row.get("priority") in {"critical", "high"}:
            if not row.get("review_ready"):
                return False
            continue
        level = str(row.get("knowledge_level") or "L0")
        target = str(row.get("target_level") or "L1")
        if LEVEL_RANK.get(level, 0) < LEVEL_RANK.get(target, 1):
            return False
    return True


def quality_metrics(coverage_rows: list[dict[str, Any]], claims: list[dict[str, Any]], conflicts: list[dict[str, Any]], sources: list[dict[str, Any]]) -> dict[str, Any]:
    def count_type(*types: str) -> int:
        return sum(str(item.get("claim_type")) in types for item in claims)
    return {
        "topic_count": len(coverage_rows),
        "review_ready_topic_count": sum(bool(item.get("review_ready")) for item in coverage_rows),
        "coverage_average": round(sum(float(item.get("coverage_percent", 0)) for item in coverage_rows) / max(1, len(coverage_rows)), 1),
        "critical_gap_count": sum(len(item.get("critical_gaps") or []) for item in coverage_rows),
        "critical_conflict_count": sum(bool(item.get("unresolved", True)) and str(item.get("severity", "")).lower() == "critical" for item in conflicts),
        "source_count": len(sources), "tier_a_source_count": sum(item.get("tier") == "A" for item in sources),
        "tier_b_source_count": sum(item.get("tier") == "B" for item in sources),
        "single_source_claim_count": sum(item.get("support_status") == "single-source" for item in claims),
        "verified_claim_count": sum(item.get("verification_status") == "verified" for item in claims),
        "candidate_claim_count": sum(item.get("verification_status") != "verified" for item in claims),
        "stale_claim_count": sum(item.get("knowledge_freshness") in {"stale", "refresh_required"} for item in claims),
        "business_rule_count": count_type("business_rule"), "invariant_count": count_type("invariant"),
        "failure_mode_count": count_type("failure_mode", "risk"), "edge_case_count": count_type("edge_case", "limitation"),
        "acceptance_rule_count": count_type("acceptance_rule", "test_requirement"),
    }


def _fact_rows(claims: list[dict[str, Any]], types: set[str]) -> list[dict[str, Any]]:
    return [item for item in claims if str(item.get("claim_type")) in types]


def _review_pack(topics: list[dict[str, Any]], claims: list[dict[str, Any]], coverage: dict[str, Any]) -> dict[str, Any]:
    by_topic: dict[str, list[dict[str, Any]]] = {}
    for claim in claims:
        by_topic.setdefault(str(claim.get("topic_id") or ""), []).append(claim)
    coverage_by = {item["topic_id"]: item for item in coverage["topics"]}
    entries = []
    for topic in topics:
        topic_claims = by_topic.get(topic["topic_id"], [])
        select = lambda *types: [item for item in topic_claims if item.get("claim_type") in types]
        entries.append({
            "topic_id": topic["topic_id"], "entity": topic.get("business_map_node_refs", []),
            "business_rules": select("business_rule"), "invariants": select("invariant"),
            "failure_modes": select("failure_mode", "risk"), "edge_cases": select("edge_case", "limitation"),
            "compatibility": select("compatibility"), "acceptance_rules": select("acceptance_rule", "test_requirement"),
            "critical_gaps": coverage_by.get(topic["topic_id"], {}).get("critical_gaps", []),
            "source_refs": sorted({sid for item in topic_claims for sid in item.get("source_ids", [])}),
            "review_ready": coverage_by.get(topic["topic_id"], {}).get("review_ready", False),
        })
    return {"schema_version": SCHEMA, "generated_at": now(), "entries": entries}


def _graph(
    topics: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    claims: list[dict[str, Any]],
    coverage: Mapping[str, Any],
    conflicts: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        from site_renderer import canonical_graph_projection
        return canonical_graph_projection({
            "topics": topics, "sources": sources, "claims": claims,
            "conflicts": conflicts, "coverage": dict(coverage),
            "entities": [], "relationships": [], "manual_notes": [],
            "config": {}, "manifest": {},
        }, "business-knowledge")
    except Exception as exc:
        raise KnowledgeError("graph_projection_invalid", f"canonical Graph IR projection failed: {exc}") from exc


def research(resolution: Resolution, evidence_file: Path | None, *, refresh: bool = False, topic_filter: str | None = None) -> dict[str, Any]:
    # No output is created before both hard dependencies have passed.
    if evidence_file is None:
        raise KnowledgeError("web_research_unavailable", "research/update-research requires real web/search/fetch capability and opened-source evidence")
    evidence_file = evidence_file.resolve(strict=True)
    sources_in, claims_in, conflicts_in, queries_in, research_metadata = _load_evidence(evidence_file)
    errors = _validate_sources(sources_in)
    source_by = {str(item.get("source_id")): item for item in sources_in}
    errors.extend(_validate_claims(claims_in, source_by))
    prior_claim_ids = {
        str(item.get("claim_id")) for item in read_jsonl(resolution.output_root / "data/claims.jsonl")
    } if resolution.output_root.exists() else set()
    prior_claims = read_jsonl(resolution.output_root / "data/claims.jsonl") if resolution.output_root.exists() else []
    preflight_claim_by = {
        str(item.get("claim_id")): item for item in [*prior_claims, *claims_in] if item.get("claim_id")
    }
    errors.extend(_validate_conflicts(
        conflicts_in,
        prior_claim_ids | {str(item.get("claim_id")) for item in claims_in},
        preflight_claim_by,
    ))
    if errors:
        raise KnowledgeError("web_evidence_invalid", "web evidence failed deterministic validation", errors=errors)
    existing_topic_ids = {
        str(item.get("topic_id")) for item in read_jsonl(resolution.output_root / "data/research-topics.jsonl")
    } if resolution.output_root.exists() else set()
    map_topic_ids = {_topic_id(str(entity["entity_id"])) for entity in load_map_entities(resolution.business_map_root)}
    allowed_topic_ids = existing_topic_ids | map_topic_ids
    if topic_filter:
        allowed_topic_ids = {item for item in allowed_topic_ids if item == topic_filter}
    preflight_bad_topics = sorted({str(item.get("topic_id") or "") for item in claims_in} - allowed_topic_ids)
    if preflight_bad_topics:
        raise KnowledgeError("web_evidence_invalid", "claims reference unknown or unselected topics", topic_ids=preflight_bad_topics)
    queries_in, query_errors = _normalize_queries(
        queries_in,
        topic_ids=allowed_topic_ids,
        source_ids={str(item.get("source_id")) for item in sources_in},
    )
    if query_errors:
        raise KnowledgeError("web_evidence_invalid", "research query provenance is invalid", errors=query_errors)
    if not (resolution.output_root / "manifest.json").exists():
        plan(resolution, topic_filter=topic_filter)
    topics = read_jsonl(resolution.output_root / "data/research-topics.jsonl")
    topic_ids = {str(item.get("topic_id")) for item in topics}
    if topic_filter:
        topic_ids = {tid for tid in topic_ids if tid == topic_filter}
    bad_topics = sorted({str(item.get("topic_id") or "") for item in claims_in} - topic_ids)
    if bad_topics:
        raise KnowledgeError("web_evidence_invalid", "claims reference unknown or unselected topics", topic_ids=bad_topics)
    existing_sources = read_jsonl(resolution.output_root / "data/sources.jsonl")
    existing_by_url = {_canonical_url(str(item.get("url") or "")): item for item in existing_sources}
    changed_urls = {
        _canonical_url(str(item.get("url") or ""))
        for item in sources_in
        if _canonical_url(str(item.get("url") or "")) in existing_by_url
        and any(
            str(existing_by_url[_canonical_url(str(item.get("url") or ""))].get(field) or "") != str(item.get(field) or "")
            for field in ("version", "content_digest")
        )
    }
    confirmed_urls = {
        _canonical_url(str(item.get("url") or ""))
        for item in sources_in
        if _canonical_url(str(item.get("url") or "")) in existing_by_url
        and _canonical_url(str(item.get("url") or "")) not in changed_urls
        and bool(existing_by_url[_canonical_url(str(item.get("url") or ""))].get("refresh_required")
                 or existing_by_url[_canonical_url(str(item.get("url") or ""))].get("freshness") == "refresh_required")
    }
    sources = _dedupe_sources(existing_sources, sources_in)
    remap: dict[str, str] = {}
    for source in sources_in:
        canonical = _canonical_url(str(source.get("url") or ""))
        match = next(item for item in sources if _canonical_url(str(item.get("url") or "")) == canonical)
        remap[str(source["source_id"])] = str(match["source_id"])
    for claim in claims_in:
        claim["source_ids"] = sorted({remap.get(str(sid), str(sid)) for sid in claim.get("source_ids", [])})
    for query in queries_in:
        query["result_source_ids"] = sorted({
            remap.get(str(source_id), str(source_id))
            for source_id in query.get("result_source_ids", [])
        })
    claims = _dedupe_claims(read_jsonl(resolution.output_root / "data/claims.jsonl"), claims_in)
    conflicts = _dedupe_conflicts(read_jsonl(resolution.output_root / "data/conflicts.jsonl"), conflicts_in)
    source_by_final = {str(item.get("source_id")): item for item in sources}
    changed_source_ids = {
        str(item.get("source_id")) for item in sources if _canonical_url(str(item.get("url") or "")) in changed_urls
    }
    confirmed_source_ids = {
        str(item.get("source_id")) for item in sources if _canonical_url(str(item.get("url") or "")) in confirmed_urls
    }
    for item in sources:
        if str(item.get("source_id")) in changed_source_ids:
            item["freshness"] = "refresh_required"
            item["refresh_required"] = True
        elif str(item.get("source_id")) in confirmed_source_ids:
            item["freshness"] = "current"
            item["refresh_required"] = False
    incoming_claim_ids = {str(item.get("claim_id")) for item in claims_in}
    for claim in claims:
        claim_source_ids = {str(sid) for sid in claim.get("source_ids", [])}
        if changed_source_ids.intersection(claim_source_ids):
            claim["knowledge_freshness"] = "refresh_required"
            claim["refresh_required"] = True
        elif str(claim.get("claim_id")) in incoming_claim_ids and claim_source_ids and all(
            not source_by_final[sid].get("refresh_required")
            for sid in claim_source_ids if sid in source_by_final
        ):
            claim["knowledge_freshness"] = "current"
            claim["refresh_required"] = False
    _annotate_support_diversity(claims, source_by_final)
    final_claim_errors = _validate_claims(claims, source_by_final)
    if final_claim_errors:
        raise KnowledgeError("web_evidence_invalid", "merged source/claim registry failed closure validation", errors=final_claim_errors)
    final_claim_by = {str(item.get("claim_id")): item for item in claims}
    conflict_errors = _validate_conflicts(conflicts, set(final_claim_by), final_claim_by)
    if conflict_errors:
        raise KnowledgeError("web_evidence_invalid", "conflicts failed deterministic closure validation", errors=conflict_errors)
    existing_queries = read_jsonl(resolution.output_root / "data/research-queries.jsonl")
    query_by_key = {
        (
            str(item.get("topic_id")),
            str(item.get("round")),
            str(item.get("normalized_query") or " ".join(str(item.get("query") or "").split()).casefold()),
        ): item
        for item in [*existing_queries, *queries_in]
        if item.get("query")
    }
    research_queries = sorted(query_by_key.values(), key=lambda item: (str(item.get("topic_id")), str(item.get("round")), str(item.get("query"))))
    coverage = _coverage(topics, claims, conflicts)
    coverage["metrics"] = quality_metrics(coverage["topics"], claims, conflicts, sources)
    pack = _review_pack(topics, claims, coverage)
    graph = _graph(topics, sources, claims, coverage, conflicts)
    topic_by_id = {str(item.get("topic_id")): item for item in topics}
    proposals = []
    for claim in claims:
        if claim.get("verification_status") != "verified" or claim.get("claim_type") not in {"business_rule", "invariant", "standard_requirement"}:
            continue
        topic = topic_by_id.get(str(claim.get("topic_id")), {})
        for node_ref in topic.get("business_map_node_refs", []):
            proposals.append({
                "proposal_id": f"proposal-{claim['claim_id']}-{node_ref}",
                "business_map_node_id": node_ref, "proposed_claim": claim.get("statement", ""),
                "source_refs": claim.get("source_ids", []), "reason": claim.get("review_relevance", "review-relevant external knowledge"),
                "confidence": claim.get("confidence", "medium"), "review_required": True,
            })
    research_time = now()
    topic_with_status = []
    cov_by = {item["topic_id"]: item for item in coverage["topics"]}
    for topic in topics:
        item = dict(topic)
        topic_claims = [c for c in claims if c.get("topic_id") == item["topic_id"]]
        if item["topic_id"] in {str(c.get("topic_id")) for c in claims_in}:
            item.update({"research_status": "researched", "last_researched_at": research_time, "source_latest_checked_at": research_time, "knowledge_freshness": "current", "refresh_required": False})
        if any(c.get("refresh_required") for c in topic_claims):
            item.update({"knowledge_freshness": "refresh_required", "refresh_required": True})
        review_impacts = sorted({
            str(claim.get("review_relevance") or claim.get("review_impact") or "").strip()
            for claim in topic_claims
            if str(claim.get("review_relevance") or claim.get("review_impact") or "").strip()
        })
        if review_impacts:
            item["why_it_matters_to_code_review"] = " ".join(review_impacts)
        item["knowledge_level"] = cov_by[item["topic_id"]]["knowledge_level"]
        item["review_ready"] = cov_by[item["topic_id"]]["review_ready"]
        topic_with_status.append(item)
    files = {
        "data/research-topics.jsonl": _jsonl(topic_with_status),
        "data/research-queries.jsonl": _jsonl(research_queries),
        "data/sources.jsonl": _jsonl(sources), "data/claims.jsonl": _jsonl(claims),
        "data/conflicts.jsonl": _jsonl(conflicts), "data/coverage.json": stable_json(coverage),
        "data/business-rules.jsonl": _jsonl(_fact_rows(claims, {"business_rule"})),
        "data/invariants.jsonl": _jsonl(_fact_rows(claims, {"invariant"})),
        "data/failure-modes.jsonl": _jsonl(_fact_rows(claims, {"failure_mode", "risk"})),
        "data/edge-cases.jsonl": _jsonl(_fact_rows(claims, {"edge_case", "limitation"})),
        "data/acceptance-rules.jsonl": _jsonl(_fact_rows(claims, {"acceptance_rule", "test_requirement"})),
        "review/review-pack.json": stable_json(pack), "graph/graph-ir.json": stable_json(graph),
        "reports/business-map-adoption-proposals.jsonl": _jsonl(proposals),
    }
    _publish(resolution.output_root, files, {
        "business_map_root": str(resolution.business_map_root), "business_map_digest": _map_digest(resolution.business_map_root),
        "entity_digests": {
            str(reference): str(topic.get("business_map_source_digest") or topic.get("entity_digest") or "")
            for topic in topics for reference in topic.get("business_map_node_refs", [])
        },
        "source_freshness": {
            str(source.get("source_id")): str(source.get("freshness") or "unknown") for source in sources
        },
        "last_research_at": research_time, "topic_count": len(topics), "source_count": len(sources), "claim_count": len(claims),
    })
    high_rows = [row for row in coverage["topics"] if row.get("priority") in {"critical", "high"}]
    diminishing = research_metadata.get("material_review_knowledge_added") is False
    stop = bool(high_rows) and all(row.get("review_ready") for row in high_rows) and coverage["metrics"]["critical_conflict_count"] == 0 and diminishing
    return {
        **resolution.json(), "status": "pass" if _coverage_target_met(coverage["topics"]) else "partial",
        "action": "research", "research_round": "gap-filling" if refresh else "broad-or-focused",
        "metrics": coverage["metrics"],
        "stop_rule": {"stop": stop, "reason": "diminishing_return" if stop else "coverage_or_material-knowledge-remains"},
    }


def status(resolution: Resolution) -> dict[str, Any]:
    manifest = _owned_manifest(resolution.output_root) if resolution.output_root.exists() else {}
    coverage = _read_json(resolution.output_root / "data/coverage.json", {"metrics": {}})
    current_map_digest = _map_digest(resolution.business_map_root)
    rows = coverage.get("topics", []) if isinstance(coverage, dict) else []
    topics = read_jsonl(resolution.output_root / "data/research-topics.jsonl")
    return {**resolution.json(), "action": "status", "initialized": bool(manifest), "manifest": manifest,
            "business_map_changed": bool(manifest) and manifest.get("business_map_digest") != current_map_digest,
            "metrics": coverage.get("metrics", {}),
            "freshness": {str(item.get("topic_id")): item.get("knowledge_freshness", "unknown") for item in topics},
            "critical_gaps": {str(item.get("topic_id")): item.get("critical_gaps", []) for item in rows if item.get("critical_gaps")},
            "change_candidates": sorted({
                str(item.get("topic_id")) for item in [*rows, *topics]
                if item.get("refresh_required") or item.get("critical_gaps")
            })}


def render(resolution: Resolution) -> dict[str, Any]:
    manifest = _owned_manifest(resolution.output_root)
    if not manifest:
        raise KnowledgeError("knowledge_not_initialized", "render requires an initialized structured Business Knowledge fact layer")
    try:
        from site_renderer import render_site  # delayed to keep discover/plan independent
    except ImportError as exc:
        raise KnowledgeError("renderer_unavailable", f"static renderer is unavailable: {exc}") from exc
    try:
        result = render_site(resolution.output_root)
    except Exception as exc:  # renderer boundary; convert to stable CLI status
        raise KnowledgeError("render_failed", f"static site render failed: {exc}") from exc
    if not isinstance(result, dict):
        result = {"rendered": True}
    return {**resolution.json(), "action": "render", **result}


def _validate_graph(graph: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    if graph.get("schema_version") != GRAPH_SCHEMA or graph.get("graph_kind") != "business":
        errors.append("graph-ir.json must reuse wuyong-graph-ir/v1 with graph_kind=business")
    ids = {str(item.get("id")) for item in graph.get("nodes", []) if isinstance(item, dict)}
    for edge in graph.get("edges", []):
        if edge.get("source_id") not in ids or edge.get("target_id") not in ids:
            errors.append(f"graph edge closure failed: {edge.get('id')}")
    try:
        from site_renderer import _load_graph_core
        ir = _load_graph_core()
        errors.extend(
            f"canonical Graph IR {issue.code} at {issue.path}: {issue.message}"
            for issue in ir.validate_graph(graph, strict=False)
        )
    except Exception as exc:
        errors.append(f"canonical Graph IR validation failed: {exc}")
    return errors


def validate(resolution: Resolution, *, require_html: bool = True) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    manifest = _owned_manifest(resolution.output_root)
    if not manifest:
        errors.append("Business Knowledge output is not initialized")
    sources = read_jsonl(resolution.output_root / "data/sources.jsonl")
    claims = read_jsonl(resolution.output_root / "data/claims.jsonl")
    conflicts = read_jsonl(resolution.output_root / "data/conflicts.jsonl")
    errors.extend(_validate_sources(sources))
    errors.extend(_validate_claims(claims, {str(item.get("source_id")): item for item in sources}))
    errors.extend(_validate_conflicts(conflicts, {str(item.get("claim_id")) for item in claims}))
    graph = _read_json(resolution.output_root / "graph/graph-ir.json", {})
    errors.extend(_validate_graph(graph))
    coverage = _read_json(resolution.output_root / "data/coverage.json", {})
    topics = read_jsonl(resolution.output_root / "data/research-topics.jsonl")
    topic_ids = [str(item.get("topic_id") or "") for item in topics]
    unknown_claim_topics = sorted({
        str(item.get("topic_id") or "")
        for item in claims
        if str(item.get("topic_id") or "") not in set(topic_ids)
    })
    if unknown_claim_topics:
        errors.append(f"claim/topic closure failed; unknown={unknown_claim_topics}")
    coverage_ids = [str(item.get("topic_id") or "") for item in coverage.get("topics", [])]
    if len(coverage_ids) != len(set(coverage_ids)):
        errors.append("coverage contains duplicate topic rows")
    missing_coverage = sorted(set(topic_ids) - set(coverage_ids))
    extra_coverage = sorted(set(coverage_ids) - set(topic_ids))
    if missing_coverage or extra_coverage:
        errors.append(f"topic/coverage closure failed; missing={missing_coverage}, extra={extra_coverage}")
    topic_by_id = {str(item.get("topic_id")): item for item in topics}
    for row in coverage.get("topics", []):
        if row.get("review_ready") and (row.get("critical_gaps") or row.get("critical_unresolved_conflict")):
            errors.append(f"{row.get('topic_id')}: invalid Review Ready promotion")
        if row.get("knowledge_level") in {"L3", "L4"} and not row.get("review_ready"):
            errors.append(f"{row.get('topic_id')}: L3/L4 requires review_ready=true")
        if row.get("knowledge_level") in {"L2", "L3", "L4"} and not str(
            topic_by_id.get(str(row.get("topic_id")), {}).get("why_it_matters_to_code_review") or ""
        ).strip():
            errors.append(f"{row.get('topic_id')}: L2+ topic requires why_it_matters_to_code_review")
    pack = _read_json(resolution.output_root / "review/review-pack.json", {"entries": []})
    pack_by = {item.get("topic_id"): item for item in pack.get("entries", []) if isinstance(item, dict)}
    if set(pack_by) != set(coverage_ids):
        errors.append(
            "review-pack/coverage closure failed; "
            f"missing={sorted(set(coverage_ids) - set(pack_by))}, extra={sorted(set(pack_by) - set(coverage_ids))}"
        )
    for row in coverage.get("topics", []):
        entry = pack_by.get(row.get("topic_id"), {})
        if sorted(entry.get("critical_gaps") or []) != sorted(row.get("critical_gaps") or []):
            errors.append(f"{row.get('topic_id')}: Review Pack gaps do not match coverage")
        if not row.get("review_ready"):
            continue
        for field in ("business_rules", "invariants", "failure_modes", "edge_cases", "acceptance_rules"):
            if not entry.get(field):
                errors.append(f"{row.get('topic_id')}: Review Ready pack missing {field}")
    query_rows = read_jsonl(resolution.output_root / "data/research-queries.jsonl")
    _normalized_queries, query_errors = _normalize_queries(
        query_rows,
        topic_ids=set(topic_ids),
        source_ids={str(item.get("source_id")) for item in sources},
    )
    errors.extend(query_errors)
    if require_html:
        required_html = ["index.html", "review/index.html", "reports/coverage.html", "reports/gaps.html", "reports/conflicts.html", "reports/sources.html", "reports/freshness.html", "search-index.json"]
        missing = [name for name in required_html if not (resolution.output_root / name).is_file()]
        if missing:
            errors.append(f"HTML projection/link contract is incomplete: {missing}")
        else:
            try:
                from site_renderer import validate_staged_site
                errors.extend(
                    f"HTML projection validation failed: {item}"
                    for item in validate_staged_site(resolution.output_root)
                )
            except Exception as exc:
                errors.append(f"HTML projection validator failed: {exc}")
            search = _read_json(resolution.output_root / "search-index.json", [])
            search_ids = {str(item.get("id")) for item in search if isinstance(item, dict)}
            expected_search_ids = set(topic_ids) | {str(item.get("claim_id")) for item in claims}
            if not expected_search_ids.issubset(search_ids):
                errors.append(f"search-index fact parity failed; missing={sorted(expected_search_ids - search_ids)}")
    if manifest.get("business_map_root") != str(resolution.business_map_root):
        errors.append("manifest Business Map root does not match resolved read-only dependency")
    metrics = quality_metrics(coverage.get("topics", []), claims, conflicts, sources)
    validation_status = "blocked" if errors else ("pass" if _coverage_target_met(coverage.get("topics", [])) else "partial")
    return {**resolution.json(), "action": "validate", "status": validation_status, "errors": errors, "warnings": warnings, "metrics": metrics}
