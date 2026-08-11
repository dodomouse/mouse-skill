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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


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
    "research-queries.jsonl", "research-rounds.jsonl", "topic-synthesis.jsonl",
)
NORMATIVE_LANGUAGE = re.compile(
    r"(?:"
    r"\b(?:must(?:\s+not)?|should(?:\s+not)?|shall(?:\s+not)?|required|forbidden|prohibited)\b"
    r"|必须|应当|不得|禁止|严禁|不可|不允许|要求|应该"
    # A bare 应 is ambiguous inside ordinary words such as 对应、响应、适应、
    # 供应、效应 and 反应.  Recognize it only as a modal immediately before a
    # conservative set of rule predicates; the unambiguous forms above do not
    # need this contextual guard.
    r"|(?<![对响适供效反])(?:不应|应)(?=(?:被|由|按|依|为|以|予以|支持|提供|保持|确保|避免|使用|采用|允许|拒绝|返回|执行|满足|符合|遵循|具备|能够|显示|记录|处理|验证|检查|发生|包含|超过|低于|高于|小于|大于|等于|及时|自动|仅|不))"
    r")",
    re.IGNORECASE,
)
LEVEL_RANK = {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4}
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
TRACKING_QUERY_KEYS = {
    "fbclid", "gclid", "mc_cid", "mc_eid", "ref_src",
    "utm_campaign", "utm_content", "utm_medium", "utm_source", "utm_term",
}
EXPERT_DEPTH_KEYS = (
    "version_history", "interoperability", "standards_comparison",
    "advanced_failure_analysis", "industry_variants",
)
QUERY_TYPES = {
    "discovery", "official_standard", "standard_section", "engineering_explanation",
    "failure_mode", "edge_case", "testing", "compatibility", "version", "industry_reference",
}
TOPIC_EQUIVALENCE_RELATION_TYPES = {
    "same_topic", "knowledge_topic", "conceptual_group", "same_as",
}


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


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return cleaned or hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def _node_identity(node: Mapping[str, Any], node_id: str) -> tuple[str, bool]:
    identity = node.get("business_identity") if isinstance(node.get("business_identity"), dict) else {}
    explicit = (
        node.get("knowledge_topic_key") or node.get("topic_canonical_key")
        or node.get("conceptual_key") or identity.get("canonical_key")
    )
    namespace = str(node.get("namespace") or identity.get("namespace") or "business")
    if explicit:
        return f"{_slug(namespace)}:{_slug(str(explicit))}", True
    # The normalized label remains useful for display/search, but it is not
    # evidence that two Business Map nodes represent the same concept.  Bind a
    # fallback topic identity to the stable map node id instead.
    node_identity = f"{namespace}\0{node_id}"
    node_hash = hashlib.sha256(node_identity.encode("utf-8")).hexdigest()[:12]
    return f"{_slug(namespace)}:business-map-node:{_slug(node_id)}-{node_hash}", False


def _priority(node_type: str, node: Mapping[str, Any]) -> str:
    explicit = str(node.get("priority") or "").lower()
    if explicit in {"critical", "high", "normal", "background"}:
        return explicit
    for priority, types in PRIORITY_TYPES.items():
        if node_type in types:
            return priority
    return "background"


def _load_map_relationships(root: Path) -> list[dict[str, Any]]:
    common = _common()
    _config, paths = _map_paths(root)
    rows, errors = common.load_jsonl(paths["edges"])
    if errors:
        raise KnowledgeError("business_map_invalid", "Business Map edges are invalid", errors=errors)
    result = []
    for index, edge in enumerate(rows, 1):
        source = str(edge.get("source") or edge.get("source_id") or edge.get("from") or "")
        target = str(edge.get("target") or edge.get("target_id") or edge.get("to") or "")
        if source and target:
            result.append({
                **edge, "relationship_id": str(edge.get("id") or f"business-map-edge-{index:05d}"),
                "source_id": source, "target_id": target,
                "relationship_type": str(edge.get("type") or edge.get("relation") or "related_to"),
            })
    return result


def _research_role(node_type: str, node: Mapping[str, Any], priority: str, degree: int) -> str:
    explicit = str(node.get("research_role") or node.get("topic_role") or "").strip().lower()
    if explicit in {"standalone_topic", "supporting_entity", "excluded"}:
        return explicit
    lowered = node_type.casefold()
    if (
        lowered in {"source", "claim", "alias", "knowledgepage", "generateddocument", "reviewtask"}
        or bool(node.get("generated")) or str(node.get("origin") or "").casefold() == "generated"
    ):
        return "excluded"
    owns_behavior = any(bool(node.get(key)) for key in (
        "owns_business_behavior", "defines_rule", "defines_protocol", "defines_scenario",
        "independent_review_relevance", "review_relevant",
    ))
    if priority in {"critical", "high"} or owns_behavior:
        return "standalone_topic"
    if node.get("knowledge_topic_key") or node.get("topic_canonical_key"):
        return "standalone_topic"
    # Connected normal entities may own useful engineering context; low-signal
    # leaf nodes remain supporting concepts. Unknown extension types are never
    # excluded merely because their type is unfamiliar.
    if priority == "normal" and (degree > 0 or node.get("summary") or node.get("description")):
        return "standalone_topic"
    return "supporting_entity"


def load_map_entities(root: Path) -> list[dict[str, Any]]:
    common = _common()
    _config, paths = _map_paths(root)
    nodes, errors = common.load_jsonl(paths["nodes"])
    if errors:
        raise KnowledgeError("business_map_invalid", "Business Map nodes are invalid", errors=errors)
    relationships = _load_map_relationships(root)
    degree: dict[str, int] = {}
    for edge in relationships:
        degree[edge["source_id"]] = degree.get(edge["source_id"], 0) + 1
        degree[edge["target_id"]] = degree.get(edge["target_id"], 0) + 1
    entities: list[dict[str, Any]] = []
    for index, node in enumerate(nodes, 1):
        node_id = _node_id(node, index)
        node_type = str(node.get("type") or "Unknown")
        label = str(node.get("label") or node.get("name") or node_id)
        priority = _priority(node_type, node)
        canonical_key, identity_explicit = _node_identity(node, node_id)
        entities.append({
            "entity_id": node_id, "type": node_type, "label": label,
            "priority": priority, "source_digest": digest(node), "business_map_node": node,
            "canonical_key": canonical_key, "canonical_identity_explicit": identity_explicit,
            "research_role": _research_role(node_type, node, priority, degree.get(node_id, 0)),
            "declared_topic_role": str(node.get("topic_role") or node.get("research_role") or ""),
            "extension_topic_role": (
                str(node.get("topic_role")) if node.get("topic_role")
                and str(node.get("topic_role")).strip().lower() not in {"standalone_topic", "supporting_entity", "excluded"}
                else ""
            ),
        })
    return entities


def _domain_for_group(group: list[Mapping[str, Any]], relationships: list[dict[str, Any]], by_id: Mapping[str, Mapping[str, Any]]) -> tuple[str, str]:
    for entity in group:
        node = entity.get("business_map_node") if isinstance(entity.get("business_map_node"), dict) else {}
        raw = node.get("domain") or node.get("domain_id") or node.get("category")
        if raw:
            return str(raw), "business_map"
    refs = {str(item["entity_id"]) for item in group}
    for edge in relationships:
        if edge["source_id"] not in refs or edge["relationship_type"] not in {"part_of", "belongs_to", "has_domain", "grouped_by"}:
            continue
        target = by_id.get(edge["target_id"])
        if target:
            return str(target.get("label") or target.get("type") or "Project Domain"), "business_map"
    node_type = str(group[0].get("type") or "Project").replace("_", " ")
    lowered = node_type.casefold()
    if "protocol" in lowered or "standard" in lowered:
        return "Standards and Protocols", "derived_navigation"
    if "scenario" in lowered or "process" in lowered or "workflow" in lowered or "behavior" in lowered:
        return "Business Flows", "derived_navigation"
    if "device" in lowered:
        return "Device Capabilities", "derived_navigation"
    if "data" in lowered or "object" in lowered or "format" in lowered:
        return "Domain Data", "derived_navigation"
    if node_type and node_type.casefold() not in {"unknown", "project"}:
        return f"{node_type} Knowledge", "derived_navigation"
    return "Project Domain", "derived_navigation"


def _question_tree(title: str, context: str, gaps: Iterable[str]) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    questions: dict[str, list[str]] = {}
    queries: list[dict[str, Any]] = []
    standards = " ".join(sorted(set(re.findall(r"\b(?:RFC\s*\d+|IEEE\s*\d+(?:-\d+)?|ISO(?:/IEC)?\s*\d+)\b", context, re.I))))
    context_terms = [item.strip() for item in context.split(" | ") if item.strip() and item.strip() != title][:4]
    context_hint = ", ".join(context_terms)
    templates = {
        "definition": [f"What is the precise boundary of {title}, and which adjacent concepts must not be conflated with it?"],
        "domain_model": [f"Which actors, identities, objects, states, and relationships define {title}?", f"Can one logical {title} entity appear through multiple endpoints or contexts?"],
        "business_rules": [f"Which rules and invariants govern the observable behavior of {title}, and why do they exist?"],
        "standards": [f"Which normative standards or protocol sections define {title}, including scope and conformance language?"],
        "inputs_outputs": [f"What are the valid inputs, outputs, state transitions, and data semantics for {title}?"],
        "failure_modes": [f"How must {title} behave when an input, dependency, interface, or peer becomes unavailable?"],
        "edge_cases": [f"How should {title} handle duplicates, empty state, ambiguous identity, concurrency, and boundary values?"],
        "compatibility": [f"Which versions, profiles, vendors, or environments change the behavior of {title}?"],
        "testing": [f"Which conformance, interoperability, negative, recovery, and acceptance scenarios should {title} pass?"],
        "industry_reference": [f"How do independent industry implementations handle {title}, without treating practice as a normative requirement?"],
    }
    query_type = {
        "definition": "discovery", "domain_model": "engineering_explanation", "business_rules": "official_standard",
        "standards": "official_standard", "inputs_outputs": "engineering_explanation", "failure_modes": "failure_mode",
        "edge_cases": "edge_case", "compatibility": "compatibility", "testing": "testing",
        "industry_reference": "industry_reference",
    }
    for dimension in gaps:
        if dimension not in templates:
            continue
        questions[dimension] = list(templates[dimension])
        if context_hint:
            questions[dimension].append(f"How do the project-context concepts ({context_hint}) constrain this {dimension.replace('_', ' ')} question for {title}?")
        suffix = {
            "definition": "definition terminology boundary", "domain_model": "domain model actors states relationships",
            "business_rules": "business rules invariants official", "standards": "official standard specification requirements",
            "inputs_outputs": "input output data semantics", "failure_modes": "failure modes expected behavior",
            "edge_cases": "edge cases duplicate ambiguous boundary", "compatibility": "versions compatibility profiles",
            "testing": "interoperability conformance testing acceptance", "industry_reference": "industry implementation practice",
        }[dimension]
        query = " ".join(part for part in (title, standards or " ".join(context_terms[:2]), suffix) if part).strip()
        queries.append({"query_type": query_type[dimension], "query": query, "reason": f"close {dimension} knowledge gap"})
    return questions, queries


def _research_topic(group: list[Mapping[str, Any]], domain: str, taxonomy_origin: str) -> dict[str, Any]:
    standalone_candidates = [
        item for item in group if item.get("research_role") == "standalone_topic"
    ] or group
    # Explicit equivalence relations may join multiple standalone nodes whose
    # local keys differ. An explicit conceptual identity is stronger than a
    # fallback node-local identity; within each class, lexical selection keeps
    # the public Topic identity independent of input node order.
    standalone = min(
        standalone_candidates,
        key=lambda item: (
            not bool(item.get("canonical_identity_explicit")),
            str(item.get("canonical_key") or ""),
            str(item.get("entity_id") or ""),
        ),
    )
    priority = min((str(item["priority"]) for item in group), key=lambda value: ("critical", "high", "normal", "background").index(value))
    target = "L3" if priority in {"critical", "high"} else ("L2" if priority == "normal" else "L1")
    context_parts: list[str] = []
    for item in group:
        node = item.get("business_map_node", {})
        for key in ("label", "summary", "description", "standard_id", "protocol_id", "known_facts", "aliases"):
            raw = node.get(key)
            if isinstance(raw, list):
                context_parts.extend(str(value) for value in raw if value)
            elif raw:
                context_parts.append(str(raw))
    context = " | ".join(dict.fromkeys(context_parts))
    questions, queries = _question_tree(str(standalone["label"]), context, DIMENSIONS)
    canonical_key = str(standalone["canonical_key"])
    return {
        "topic_id": _topic_id(canonical_key), "canonical_key": canonical_key, "title": standalone["label"],
        "research_role": "standalone_topic",
        "business_map_node_refs": sorted(str(item["entity_id"]) for item in group),
        "supporting_entity_refs": sorted(str(item["entity_id"]) for item in group if item.get("research_role") == "supporting_entity"),
        "business_map_node_type": standalone["type"],
        "business_map_source_digest": digest(sorted(str(item["source_digest"]) for item in group)),
        "entity_digest": digest(sorted(str(item["source_digest"]) for item in group)), "priority": priority,
        "domain": domain, "domain_id": _slug(domain), "taxonomy_origin": taxonomy_origin,
        "target_level": target,
        "known": list(dict.fromkeys(context_parts)) or ["project intent and identity from Business Map"],
        "business_context_facts": list(dict.fromkeys(context_parts)),
        "unknown": list(DIMENSIONS), "knowledge_gaps": [{"knowledge_gap_type": f"missing_{dimension.rstrip('s')}", "dimension": dimension, "reason": f"No review-usable {dimension.replace('_', ' ')} claim is available."} for dimension in DIMENSIONS],
        "critical_questions": questions, "question_tree": questions, "query_families": queries,
        "review_relevant_expansion_gate": True, "research_status": "planned",
        "why_it_matters_to_code_review": "",
    }


def plan(resolution: Resolution, *, topic_filter: str | None = None) -> dict[str, Any]:
    entities = load_map_entities(resolution.business_map_root)
    relationships = _load_map_relationships(resolution.business_map_root)
    by_id = {str(item["entity_id"]): item for item in entities}
    # Explicit conceptual relations are navigation/identity metadata, not
    # external facts. They may consolidate nodes without mutating Business Map.
    parent = {str(item["entity_id"]): str(item["entity_id"]) for item in entities}

    def find(entity_id: str) -> str:
        while parent[entity_id] != entity_id:
            parent[entity_id] = parent[parent[entity_id]]
            entity_id = parent[entity_id]
        return entity_id

    def union(left: str, right: str) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            # Lexical root makes the deterministic closure independent of edge order.
            smaller, larger = sorted((left_root, right_root))
            parent[larger] = smaller

    identity_owner: dict[str, str] = {}
    for entity in entities:
        entity_id, identity = str(entity["entity_id"]), str(entity["canonical_key"])
        if not entity["canonical_identity_explicit"]:
            continue
        if identity in identity_owner:
            union(entity_id, identity_owner[identity])
        else:
            identity_owner[identity] = entity_id
    for edge in relationships:
        relation = str(edge["relationship_type"]).casefold()
        source, target = edge["source_id"], edge["target_id"]
        if source not in by_id or target not in by_id:
            continue
        if relation in TOPIC_EQUIVALENCE_RELATION_TYPES:
            union(source, target)
        elif relation in {"part_of", "belongs_to", "supports"} and by_id[source]["research_role"] == "supporting_entity" and by_id[target]["research_role"] == "standalone_topic":
            union(source, target)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for entity in entities:
        if entity["research_role"] == "excluded":
            continue
        grouped.setdefault(find(str(entity["entity_id"])), []).append(entity)
    all_fresh: list[dict[str, Any]] = []
    for group in grouped.values():
        if not any(item["research_role"] == "standalone_topic" for item in group):
            continue
        domain, origin = _domain_for_group(group, relationships, by_id)
        topic = _research_topic(group, domain, origin)
        refs = {str(item["entity_id"]) for item in group}
        relevant_edges = [edge for edge in relationships if edge["source_id"] in refs or edge["target_id"] in refs]
        topic["business_map_relationship_digest"] = digest(relevant_edges)
        topic["business_map_source_digest"] = digest({
            "entities": sorted(str(item["source_digest"]) for item in group),
            "relationships": relevant_edges,
        })
        topic["entity_digest"] = topic["business_map_source_digest"]
        all_fresh.append(topic)
    all_fresh.sort(key=lambda item: item["topic_id"])
    fresh = all_fresh
    if topic_filter:
        fresh = [item for item in fresh if topic_filter in {item["topic_id"], *item["business_map_node_refs"]}]
    existing_rows = read_jsonl(resolution.output_root / "data/research-topics.jsonl")
    existing = {item.get("topic_id"): item for item in existing_rows}
    existing_by_identity = {
        str(item["canonical_key"]): item for item in existing_rows if item.get("canonical_key")
    }
    existing_by_ref = {
        str(ref): item for item in existing_rows for ref in item.get("business_map_node_refs", [])
    }
    merged: list[dict[str, Any]] = []
    changed = 0
    for item in fresh:
        old = existing.get(item["topic_id"]) or existing_by_identity.get(str(item["canonical_key"]))
        if not old:
            old = next((existing_by_ref.get(str(ref)) for ref in item["business_map_node_refs"] if str(ref) in existing_by_ref), None)
        if old:
            # Preserve the stable public topic id while normalizing legacy v1
            # rows in memory; no factual confidence or level is promoted.
            item["topic_id"] = str(old.get("topic_id") or item["topic_id"])
        if old and old.get("business_map_source_digest") == item["business_map_source_digest"]:
            merged.append({**item, **old})
        else:
            changed += 1
            merged.append({**(old or {}), **item, "refresh_required": bool(old)})
    # Preserve researched knowledge for removed nodes, but mark it orphaned rather than deleting it.
    selected_ids = {item["topic_id"] for item in fresh}
    current_entity_ids = {str(item["entity_id"]) for item in entities}
    for key, old in existing.items():
        if key in selected_ids:
            continue
        preserved = dict(old)
        if not current_entity_ids.intersection(str(ref) for ref in old.get("business_map_node_refs", [])):
            preserved["business_map_orphaned"] = True
        else:
            preserved.pop("business_map_orphaned", None)
        merged.append(preserved)
    topic_for_ref = {str(ref): item["topic_id"] for item in merged for ref in item.get("business_map_node_refs", [])}
    entity_rows = []
    for entity in entities:
        clean = {key: value for key, value in entity.items() if key != "business_map_node"}
        clean["topic_id"] = topic_for_ref.get(str(entity["entity_id"]), "")
        entity_rows.append(clean)
    domains: dict[str, dict[str, Any]] = {}
    for topic in merged:
        if topic.get("business_map_orphaned"):
            continue
        domain_id = str(topic.get("domain_id") or _slug(str(topic.get("domain") or "Project Domain")))
        row = domains.setdefault(domain_id, {
            "domain_id": domain_id, "label": topic.get("domain") or "Project Domain",
            "taxonomy_origin": topic.get("taxonomy_origin") or "derived_navigation", "topic_ids": [],
        })
        row["topic_ids"].append(topic["topic_id"])
        if topic.get("taxonomy_origin") == "business_map":
            row["taxonomy_origin"] = "business_map"
    files: dict[str, str] = {
        "config.json": stable_json({
            "schema_version": SCHEMA, "business_map_access": "read_only",
            "business_map_root": str(resolution.business_map_root),
            "project_root": str(resolution.project_root), "output_root": str(resolution.output_root),
            "knowledge_dimensions": list(DIMENSIONS), "fact_layer": "JSON/JSONL/Graph IR",
            "html_projection": "derived", "freshness_policy": "source-type-and-version-aware",
        }),
        "data/research-topics.jsonl": _jsonl(sorted(merged, key=lambda item: item["topic_id"])),
        "data/entities.jsonl": _jsonl(entity_rows),
        "data/relationships.jsonl": _jsonl(relationships),
        "data/business-map-links.jsonl": _jsonl(
            {"topic_id": topic_for_ref[str(e["entity_id"])], "business_map_node_id": e["entity_id"], "relation": "derived_from"}
            for e in entities if str(e["entity_id"]) in topic_for_ref
        ),
        "data/domain-taxonomy.json": stable_json({"schema_version": SCHEMA, "domains": sorted(domains.values(), key=lambda item: item["domain_id"])}),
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
        "research_role_counts": {role: sum(item["research_role"] == role for item in entities) for role in ("standalone_topic", "supporting_entity", "excluded")},
    })
    return {
        **resolution.json(), "action": "plan", "topic_count": len(merged),
        "changed_or_new_topic_count": changed,
        "research_role_counts": {role: sum(item["research_role"] == role for item in entities) for role in ("standalone_topic", "supporting_entity", "excluded")},
        "domain_count": len(domains),
    }


def empty_graph() -> dict[str, Any]:
    return {
        "schema_version": GRAPH_SCHEMA, "graph_kind": "business",
        "graph_id": "business-knowledge", "namespace": "business-knowledge", "revision": 1,
        "evidence": [], "nodes": [], "edges": [], "applied_changesets": {},
    }


def _canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/") or "/"
    query = urlencode([
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.casefold() not in TRACKING_QUERY_KEYS and not key.casefold().startswith("utm_")
    ], doseq=True)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, query, ""))


def _load_evidence(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    data = _read_json(path, None)
    if not isinstance(data, dict):
        raise KnowledgeError("web_evidence_invalid", "web research evidence must be a JSON object")
    sources = [dict(item) for item in data.get("sources", []) if isinstance(item, dict)]
    claims = [dict(item) for item in data.get("claims", []) if isinstance(item, dict)]
    conflicts = [dict(item) for item in data.get("conflicts", []) if isinstance(item, dict)]
    queries = [dict(item) for item in data.get("queries", []) if isinstance(item, dict)]
    synthesis = [dict(item) for item in data.get("topic_synthesis", data.get("synthesis", [])) if isinstance(item, dict)]
    if not sources or not claims:
        raise KnowledgeError("web_evidence_invalid", "web research evidence must contain opened sources and extracted claims")
    metadata = dict(data.get("research_round") or {}) if isinstance(data.get("research_round"), dict) else {}
    return sources, claims, conflicts, queries, synthesis, metadata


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
        query_type = str(item.get("query_type") or "discovery")
        if query_type not in QUERY_TYPES:
            errors.append(f"query[{index}]: unsupported query_type {query_type!r}")
        parent_query_id = str(item.get("parent_query_id") or "")
        if parent_query_id and not item.get("reason"):
            errors.append(f"query[{index}]: evolved query requires reason")
        missing = sorted(set(result_sources) - source_ids)
        if not result_sources or missing:
            errors.append(f"query[{index}]: result source closure failed; missing={missing}")
        derived_source = str(item.get("derived_from_source_id") or "")
        if derived_source and derived_source not in source_ids:
            errors.append(f"query[{index}]: derived_from_source_id closure failed: {derived_source}")
        normalized_query = re.sub(r"[^\w]+", " ", query.casefold(), flags=re.UNICODE).strip()
        normalized.append({
            **item,
            "query_id": str(item.get("query_id") or f"query-{digest({'topic': topic_id, 'round': round_value, 'query': normalized_query})[:16]}"),
            "query": query,
            "normalized_query": normalized_query,
            "topic_id": topic_id,
            "round": round_value,
            "query_type": query_type,
            "result_source_ids": result_sources,
        })
    return normalized, errors


def _parse_iso(value: Any, *, field: str, owner: str, errors: list[str]) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            parsed_date = date.fromisoformat(raw)
            return datetime(parsed_date.year, parsed_date.month, parsed_date.day, tzinfo=timezone.utc)
        normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        parsed = datetime.fromisoformat(normalized)
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        errors.append(f"{owner}: {field} must be an ISO-8601 date or datetime")
        return None


def _freshness_class(source: Mapping[str, Any]) -> str:
    explicit = str(source.get("source_freshness_class") or "")
    allowed = {
        "stable_standard", "active_standard", "regulation", "active_software_docs",
        "active_product_docs", "academic_paper", "engineering_reference", "anecdotal",
    }
    if explicit in allowed:
        return explicit
    kind = " ".join(str(source.get(key) or "") for key in ("source_type", "publisher", "standard_id", "notes")).casefold()
    if "regulation" in kind or "government" in kind or "regulator" in kind:
        return "regulation"
    if "api" in kind or "software" in kind or "release" in kind:
        return "active_software_docs"
    if "product" in kind or "vendor" in kind:
        return "active_product_docs"
    if "paper" in kind or "journal" in kind or "academic" in kind:
        return "academic_paper"
    if source.get("standard_id") or "standard" in kind or "specification" in kind:
        return "active_standard" if source.get("current_sensitive") else "stable_standard"
    if str(source.get("tier")) == "D":
        return "anecdotal"
    return "engineering_reference"


def _apply_source_freshness(source: dict[str, Any], errors: list[str]) -> None:
    freshness_class = _freshness_class(source)
    source["source_freshness_class"] = freshness_class
    retrieved = _parse_iso(source.get("retrieved_at"), field="retrieved_at", owner=str(source.get("source_id") or "<source>"), errors=errors)
    current_sensitive = bool(source.get("current_sensitive"))
    horizons = {
        "active_standard": 365, "regulation": 180, "active_software_docs": 90,
        "active_product_docs": 120, "engineering_reference": 730,
    }
    horizon = horizons.get(freshness_class)
    source["freshness_policy"] = {
        "class": freshness_class,
        "basis": "version-and-digest" if freshness_class in {"stable_standard", "academic_paper"} else "advisory-review-horizon",
        "review_horizon_days": horizon,
    }
    if source.get("refresh_required"):
        source["freshness"] = "refresh_required"
    elif retrieved and horizon and (current_sensitive or freshness_class in {"regulation", "active_software_docs", "active_product_docs"}) and datetime.now(timezone.utc) - retrieved > timedelta(days=horizon):
        source["freshness"] = "refresh_required"
        source["refresh_required"] = True
    elif retrieved and (source.get("version") or source.get("content_digest") or source.get("excerpt_digest")):
        source.setdefault("freshness", "current")
    else:
        source.setdefault("freshness", "unknown")


def _validate_sources(sources: list[dict[str, Any]], *, strict_new: bool = False) -> list[str]:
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
        content_digest = str(source.get("content_digest") or "")
        excerpt = str(source.get("relevant_excerpt") or "")
        excerpt_digest = str(source.get("excerpt_digest") or "")
        if content_digest and SHA256_RE.fullmatch(content_digest):
            source["integrity_status"] = "verified_content_digest"
        elif content_digest:
            if strict_new:
                errors.append(f"{sid}: content_digest must be sha256:<64 lowercase hex>")
            source["integrity_status"] = "legacy_unverified"
        elif excerpt:
            expected = "sha256:" + hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
            if not SHA256_RE.fullmatch(excerpt_digest) or excerpt_digest != expected:
                errors.append(f"{sid}: excerpt_digest must match the UTF-8 relevant_excerpt SHA-256")
                source["integrity_status"] = "invalid"
            else:
                source["integrity_status"] = "verified_excerpt_digest"
        elif strict_new:
            errors.append(f"{sid}: new evidence requires a strict content_digest or excerpt_digest")
        _apply_source_freshness(source, errors)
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
        # Industry examples may quote vendor-specific MUST/必须 wording, but
        # that does not turn the example into domain-wide normative authority.
        # All other claim types derive semantics from their statement, so a
        # caller-provided normative=false cannot downgrade a real rule.
        normative = False if ctype == "industry_reference" else (
            ctype == "standard_requirement"
            or bool(NORMATIVE_LANGUAGE.search(str(claim.get("statement") or "")))
        )
        claim["normative"] = normative
        verified = str(claim.get("verification_status") or "candidate") == "verified"
        if str(claim.get("verification_status") or "candidate") not in {"verified", "candidate", "unverified", "contradicted", "superseded"}:
            errors.append(f"{cid}: invalid verification_status")
        if normative and verified and "A" not in tiers:
            errors.append(f"{cid}: verified normative claim requires a Tier A source")
        if verified and tiers == {"D"}:
            errors.append(f"{cid}: Tier D-only evidence cannot promote a claim to verified")
        if ctype == "industry_reference":
            claim["normative"] = False
        claim.setdefault("observed_at", now())
        claim.setdefault("confidence", "medium")
        claim.setdefault("verification_status", "candidate")
        claim.setdefault("valid_from", "")
        claim.setdefault("valid_to", "")
        claim.setdefault("superseded_by", "")
        claim.setdefault("conflicts_with", [])
        observed = _parse_iso(claim.get("observed_at"), field="observed_at", owner=cid, errors=errors)
        valid_from = _parse_iso(claim.get("valid_from"), field="valid_from", owner=cid, errors=errors)
        valid_to = _parse_iso(claim.get("valid_to"), field="valid_to", owner=cid, errors=errors)
        if valid_from and valid_to and valid_from > valid_to:
            errors.append(f"{cid}: valid_from must not be after valid_to")
        if claim.get("current_sensitive") and any(source_by_id[sid].get("refresh_required") for sid in refs):
            claim["refresh_required"] = True
            claim["knowledge_freshness"] = "refresh_required"
    for claim in claims:
        cid = str(claim.get("claim_id") or "")
        superseded_by = str(claim.get("superseded_by") or "")
        if superseded_by:
            if superseded_by == cid:
                errors.append(f"{cid}: a claim cannot supersede itself")
            elif superseded_by not in seen:
                errors.append(f"{cid}: superseded_by claim closure failed: {superseded_by}")
            else:
                old_time = _parse_iso(claim.get("valid_to") or claim.get("observed_at"), field="supersession_time", owner=cid, errors=[])
                newer = next((item for item in claims if str(item.get("claim_id")) == superseded_by), {})
                new_time = _parse_iso(newer.get("valid_from") or newer.get("observed_at"), field="supersession_time", owner=superseded_by, errors=[])
                if old_time and new_time and new_time < old_time:
                    errors.append(f"{cid}: superseding claim {superseded_by} predates the superseded claim")
        missing_conflicts = [str(item) for item in claim.get("conflicts_with") or [] if str(item) not in seen]
        if missing_conflicts:
            errors.append(f"{cid}: conflicts_with claim closure failed: {missing_conflicts}")
    return errors


def _validate_synthesis(
    rows: list[dict[str, Any]], claim_by_id: Mapping[str, Mapping[str, Any]], topic_ids: set[str],
    source_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()

    def support_ids(value: Any) -> set[str]:
        found: set[str] = set()
        if isinstance(value, dict):
            for key in ("claim_refs", "supporting_claim_ids", "claim_ids"):
                found.update(str(item) for item in value.get(key, []) if item)
            for nested in value.values():
                found.update(support_ids(nested))
        elif isinstance(value, list):
            for nested in value:
                found.update(support_ids(nested))
        return found

    for row in rows:
        topic_id = str(row.get("topic_id") or "")
        if not topic_id or topic_id in seen or topic_id not in topic_ids:
            errors.append(f"synthesis topic_id missing, duplicate, or unknown: {topic_id!r}")
            continue
        seen.add(topic_id)
        factual_sections = (
            "overview", "why_it_matters_to_code_review", "core_concepts", "domain_model",
            "normal_flow", "design_rationale", "examples", "common_misunderstandings",
        )
        sections: list[tuple[str, Any]] = [(section, row.get(section)) for section in factual_sections]
        for block in row.get("blocks", []) if isinstance(row.get("blocks"), list) else []:
            if not isinstance(block, dict):
                continue
            block_type = str(block.get("section_type") or block.get("section") or block.get("type") or "")
            if block_type in factual_sections:
                sections.append((block_type, block))
        for section, value in sections:
            if not value:
                continue
            refs = support_ids(value)
            if not refs:
                errors.append(f"{topic_id}: factual synthesis section {section} requires supporting_claim_ids")
                continue
            missing = sorted(refs - set(claim_by_id))
            wrong_topic = sorted(ref for ref in refs if ref in claim_by_id and str(claim_by_id[ref].get("topic_id")) != topic_id)
            if missing or wrong_topic:
                errors.append(f"{topic_id}: synthesis {section} claim closure failed; missing={missing}, wrong_topic={wrong_topic}")
                continue
            if source_by_id is not None:
                missing_sources = sorted({
                    str(source_id) for ref in refs for source_id in claim_by_id[ref].get("source_ids", [])
                    if str(source_id) not in source_by_id
                })
                unopened = sorted({
                    str(source_id) for ref in refs for source_id in claim_by_id[ref].get("source_ids", [])
                    if str(source_id) in source_by_id
                    and str(source_by_id[str(source_id)].get("fetch_status") or source_by_id[str(source_id)].get("status") or "")
                    not in {"fetched", "opened", "available"}
                })
                empty_source_claims = sorted(ref for ref in refs if not claim_by_id[ref].get("source_ids"))
                if missing_sources or unopened or empty_source_claims:
                    errors.append(
                        f"{topic_id}: synthesis {section} Claim→opened Source closure failed; "
                        f"missing={missing_sources}, unopened={unopened}, empty_claims={empty_source_claims}"
                    )
    return errors


def _authority(claim: Mapping[str, Any], source_by_id: Mapping[str, Mapping[str, Any]]) -> str:
    refs = [str(item) for item in claim.get("source_ids", [])]
    tiers = {str(source_by_id.get(item, {}).get("tier") or "") for item in refs}
    if claim.get("normative") and "A" in tiers:
        return "normative"
    if claim.get("claim_type") == "industry_reference":
        return "industry_reference"
    if claim.get("verification_status") != "verified" or tiers == {"D"}:
        return "anecdotal" if tiers == {"D"} else "advisory"
    if claim.get("support_status") == "corroborated":
        return "corroborated_practice"
    if tiers.intersection({"A", "B"}):
        return "authoritative_engineering"
    return "advisory"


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


def _not_applicable_contract(
    dimension: str, requested: Mapping[str, Any], topic_claims: list[dict[str, Any]],
    source_by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, Any] | None, str]:
    reason = str(requested.get("reason") or "").strip()
    claim_refs = {str(item) for item in requested.get("claim_refs", requested.get("claim_ids", [])) if item}
    source_refs = {str(item) for item in requested.get("source_refs", []) if item}
    assessed_errors: list[str] = []
    assessed_at = _parse_iso(requested.get("assessed_at"), field="assessed_at", owner=f"dimension:{dimension}", errors=assessed_errors)
    reopen = requested.get("reopen_conditions")
    reopen_present = bool(str(reopen).strip()) if isinstance(reopen, str) else bool(reopen) if isinstance(reopen, list) else False
    claim_by_id = {str(item.get("claim_id")): item for item in topic_claims}
    if not reason or not claim_refs or not source_refs or not assessed_at or assessed_errors or not reopen_present:
        return None, "not_applicable_contract"
    if not claim_refs.issubset(claim_by_id) or not source_refs.issubset(source_by_id):
        return None, "not_applicable_closure"
    assessments = [claim_by_id[item] for item in claim_refs]
    if any(item.get("verification_status") != "verified" or item.get("refresh_required") for item in assessments):
        return None, "not_applicable_verified_evidence"
    semantic = all(
        dimension == str(item.get("assesses_dimension") or "")
        or dimension in {str(value) for value in item.get("not_applicable_dimensions", [])}
        for item in assessments
    )
    linked_sources = {str(source_id) for item in assessments for source_id in item.get("source_ids", [])}
    if not semantic or not source_refs.issubset(linked_sources):
        return None, "not_applicable_semantic_evidence"
    if dimension in CRITICAL_DIMENSIONS and any(str(source_by_id[item].get("tier")) not in {"A", "B"} for item in source_refs):
        return None, "not_applicable_critical_authority"
    return {
        "status": "not_applicable", "reason": reason,
        "claim_refs": sorted(claim_refs), "claim_ids": sorted(claim_refs),
        "source_refs": sorted(source_refs), "assessed_at": requested.get("assessed_at"),
        "reopen_conditions": reopen,
    }, ""


def _expert_depth_evidence(
    topic: Mapping[str, Any], topic_claims: list[dict[str, Any]],
    source_by_id: Mapping[str, Mapping[str, Any]], verified_claim_ids: set[str],
) -> tuple[dict[str, dict[str, Any]], list[str], bool]:
    raw = topic.get("expert_depth") if isinstance(topic.get("expert_depth"), dict) else {}
    kind = str(topic.get("business_map_node_type") or "").casefold()
    required: set[str] = set()
    if "protocol" in kind or "standard" in kind:
        required.update({"version_history", "interoperability", "standards_comparison", "advanced_failure_analysis"})
    if str(topic.get("target_level") or "") == "L4" or topic.get("expert_target"):
        required.update({"version_history", "interoperability", "advanced_failure_analysis"})
    # Callers may increase expert depth, never shrink the kind-derived floor.
    required.update(str(item) for item in topic.get("expert_depth_required", []) if str(item) in EXPERT_DEPTH_KEYS)
    claim_by_id = {str(item.get("claim_id")): item for item in topic_claims}
    details: dict[str, dict[str, Any]] = {}
    allowed_types = {
        "version_history": {"compatibility", "standard_requirement"},
        "interoperability": {"compatibility", "acceptance_rule", "test_requirement"},
        "standards_comparison": {"standard_requirement", "compatibility"},
        "advanced_failure_analysis": {"failure_mode", "risk", "acceptance_rule", "test_requirement"},
        "industry_variants": {"industry_reference", "compatibility"},
    }
    for key in EXPERT_DEPTH_KEYS:
        entry = raw.get(key) if isinstance(raw.get(key), dict) else {}
        refs = {str(item) for item in entry.get("claim_refs", entry.get("claim_ids", [])) if item}
        claims_for_key = [claim_by_id[item] for item in refs if item in claim_by_id]
        source_ids = {str(source_id) for item in claims_for_key for source_id in item.get("source_ids", [])}
        families = {_source_family(source_by_id[item]) for item in source_ids if item in source_by_id}
        publishers = {family[0] for family in families}
        types = {str(item.get("claim_type")) for item in claims_for_key}
        valid = (
            entry.get("status") == "covered" and bool(refs) and refs.issubset(verified_claim_ids)
            and types.issubset(allowed_types[key]) and bool(types)
            and all(str(source_by_id.get(item, {}).get("tier")) in ({"B", "C"} if key == "industry_variants" else {"A", "B"}) for item in source_ids)
        )
        if key == "version_history":
            valid = valid and "compatibility" in types and any(
                item.get("valid_from") or item.get("valid_to") or re.search(r"\b(?:version|revision|profile|v\d+)\b", str(item.get("statement") or ""), re.I)
                for item in claims_for_key
            ) and any(str(source_by_id.get(item, {}).get("tier")) == "A" for item in source_ids)
        elif key == "interoperability":
            valid = valid and "compatibility" in types and bool(types & {"acceptance_rule", "test_requirement"}) and len(families) >= 2
        elif key == "standards_comparison":
            valid = valid and "standard_requirement" in types and len({_source_family(source_by_id[item]) for item in source_ids if str(source_by_id.get(item, {}).get("tier")) == "A"}) >= 2
        elif key == "advanced_failure_analysis":
            valid = valid and bool(types & {"failure_mode", "risk"}) and bool(types & {"acceptance_rule", "test_requirement"}) and len(families) >= 2
        elif key == "industry_variants":
            valid = valid and "industry_reference" in types and len(publishers) >= 2
        details[key] = {
            "status": "covered" if valid else "gap", "claim_ids": sorted(refs),
            "evidence_valid": valid, "required": key in required,
        }
    return details, sorted(required), bool(required) and all(details[key]["evidence_valid"] for key in required)


def _coverage(
    topics: list[dict[str, Any]], claims: list[dict[str, Any]], conflicts: list[dict[str, Any]],
    sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    by_topic: dict[str, list[dict[str, Any]]] = {}
    for claim in claims:
        by_topic.setdefault(str(claim.get("topic_id") or ""), []).append(claim)
    unresolved_critical = {
        str(item.get("topic") or item.get("topic_id") or "")
        for item in conflicts if bool(item.get("unresolved", True)) and str(item.get("severity") or "").lower() == "critical"
    }
    source_by_id = {str(item.get("source_id")): item for item in (sources or [])}
    rows: list[dict[str, Any]] = []
    for topic in topics:
        topic_id = str(topic["topic_id"])
        scores = {dimension: 0 for dimension in DIMENSIONS}
        dimension_status: dict[str, dict[str, Any]] = {
            dimension: {"status": "gap", "reason": "No review-usable evidence is available.", "claim_ids": []}
            for dimension in DIMENSIONS
        }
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
                dimension_status[dimension] = {
                    "status": "covered" if score == 2 else "gap",
                    "reason": "Verified review-usable evidence." if score == 2 else "Evidence is candidate, stale, or structurally incomplete.",
                    "claim_ids": sorted({*dimension_status[dimension]["claim_ids"], str(claim.get("claim_id"))}),
                }
        requested_status = topic.get("dimension_status") if isinstance(topic.get("dimension_status"), dict) else {}
        verified_claim_ids = {
            str(item.get("claim_id")) for item in topic_claims
            if item.get("verification_status") == "verified" and not item.get("refresh_required")
        }
        for dimension, requested in requested_status.items():
            if dimension not in dimension_status or not isinstance(requested, dict) or requested.get("status") != "not_applicable":
                continue
            normalized_na, na_error = _not_applicable_contract(dimension, requested, topic_claims, source_by_id)
            if normalized_na is None:
                structured_fact_gaps.append(f"dimension:{dimension}:{na_error}")
                continue
            scores[dimension] = 0
            dimension_status[dimension] = normalized_na
        applicable = [dimension for dimension in DIMENSIONS if dimension_status[dimension]["status"] != "not_applicable"]
        percent = round(sum(scores[name] for name in applicable) / max(1, len(applicable) * 2) * 100, 1)
        critical_gaps = [dimension for dimension in CRITICAL_DIMENSIONS if dimension_status[dimension]["status"] != "not_applicable" and scores[dimension] < 2]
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
            }.items() if not supported and dimension_status.get("compatibility" if label == "compatibility" else label, {}).get("status") != "not_applicable"
        ]
        critical_support_gaps: list[str] = []
        if source_by_id:
            for dimension in CRITICAL_DIMENSIONS:
                if dimension_status[dimension]["status"] == "not_applicable":
                    continue
                supported = False
                for claim in topic_claims:
                    if CLAIM_DIMENSION.get(str(claim.get("claim_type"))) != dimension or claim.get("verification_status") != "verified" or claim.get("refresh_required"):
                        continue
                    authority = _authority(claim, source_by_id)
                    if authority in {"normative", "authoritative_engineering", "corroborated_practice"}:
                        supported = True
                        break
                if not supported:
                    critical_support_gaps.append(dimension)
        review_ready = (
            percent >= 80 and not critical_gaps and not review_pack_gaps and topic_id not in unresolved_critical
            and not refresh_required and not critical_support_gaps
            and all(scores[dimension] >= 1 or dimension_status[dimension]["status"] == "not_applicable" for dimension in DIMENSIONS if dimension != "industry_reference")
        )
        expert_depth, expert_required, expert_gate = _expert_depth_evidence(
            topic, topic_claims, source_by_id, verified_claim_ids,
        )
        if review_ready and expert_gate:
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
            "dimension_status": dimension_status,
            "review_ready": review_ready, "critical_gaps": critical_gaps,
            "review_pack_gaps": review_pack_gaps,
            "critical_claim_support_gaps": critical_support_gaps,
            "critical_unresolved_conflict": topic_id in unresolved_critical,
            "refresh_required": refresh_required,
            "structured_fact_gaps": sorted(set(structured_fact_gaps)),
            "expert_depth": expert_depth, "expert_depth_required": expert_required,
            "expert_depth_gate_met": expert_gate,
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
        "critical_gap_count": sum(
            len(item.get("critical_gaps") or []) for item in coverage_rows
            if item.get("priority") in {"critical", "high"}
        ),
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


def _review_pack(
    topics: list[dict[str, Any]], claims: list[dict[str, Any]], coverage: dict[str, Any],
    sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    by_topic: dict[str, list[dict[str, Any]]] = {}
    for claim in claims:
        by_topic.setdefault(str(claim.get("topic_id") or ""), []).append(claim)
    coverage_by = {item["topic_id"]: item for item in coverage["topics"]}
    source_by_id = {str(item.get("source_id")): item for item in (sources or [])}
    entries = []
    for topic in topics:
        topic_claims = []
        for raw in by_topic.get(topic["topic_id"], []):
            item = dict(raw)
            item["authority"] = _authority(item, source_by_id) if source_by_id else str(item.get("authority") or "advisory")
            item["review_severity"] = item.get("review_severity") or item.get("severity") or "unspecified"
            topic_claims.append(item)
        select = lambda *types: [item for item in topic_claims if item.get("claim_type") in types]
        authoritative = [item for item in topic_claims if item["authority"] in {"normative", "authoritative_engineering", "corroborated_practice"}]
        advisory = [item for item in topic_claims if item not in authoritative]
        categories = {
            "business_rules": select("business_rule"), "invariants": select("invariant"),
            "failure_modes": select("failure_mode", "risk"), "edge_cases": select("edge_case", "limitation"),
            "compatibility": select("compatibility"), "acceptance_rules": select("acceptance_rule", "test_requirement"),
        }
        entries.append({
            "topic_id": topic["topic_id"], "entity": topic.get("business_map_node_refs", []),
            **categories,
            "authority_groups": {"authoritative": authoritative, "advisory": advisory},
            "classified": {
                name: {
                    "authoritative": [item for item in values if item["authority"] in {"normative", "authoritative_engineering", "corroborated_practice"}],
                    "advisory": [item for item in values if item["authority"] not in {"normative", "authoritative_engineering", "corroborated_practice"}],
                } for name, values in categories.items()
            },
            "critical_gaps": coverage_by.get(topic["topic_id"], {}).get("critical_gaps", []),
            "dimension_status": coverage_by.get(topic["topic_id"], {}).get("dimension_status", {}),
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
    entities: list[dict[str, Any]] | None = None,
    relationships: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    try:
        from site_renderer import canonical_graph_projection
        return canonical_graph_projection({
            "topics": topics, "sources": sources, "claims": claims,
            "conflicts": conflicts, "coverage": dict(coverage),
            "entities": entities or [], "relationships": relationships or [], "manual_notes": [],
            "config": {}, "manifest": {},
        }, "business-knowledge")
    except Exception as exc:
        raise KnowledgeError("graph_projection_invalid", f"canonical Graph IR projection failed: {exc}") from exc


def research(resolution: Resolution, evidence_file: Path | None, *, refresh: bool = False, topic_filter: str | None = None) -> dict[str, Any]:
    # No output is created before both hard dependencies have passed.
    if evidence_file is None:
        raise KnowledgeError("web_research_unavailable", "research/update-research requires real web/search/fetch capability and opened-source evidence")
    evidence_file = evidence_file.resolve(strict=True)
    sources_in, claims_in, conflicts_in, queries_in, synthesis_in, research_metadata = _load_evidence(evidence_file)
    errors = _validate_sources(sources_in, strict_new=True)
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
    map_topic_ids = {
        _topic_id(str(entity["canonical_key"])) for entity in load_map_entities(resolution.business_map_root)
        if entity.get("research_role") == "standalone_topic"
    }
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
    existing_synthesis = read_jsonl(resolution.output_root / "data/topic-synthesis.jsonl")
    synthesis_by_topic = {str(item.get("topic_id")): dict(item) for item in existing_synthesis if item.get("topic_id")}
    for item in synthesis_in:
        topic_id = str(item.get("topic_id") or "")
        synthesis_by_topic[topic_id] = {**synthesis_by_topic.get(topic_id, {}), **item}
    synthesis = sorted(synthesis_by_topic.values(), key=lambda item: str(item.get("topic_id")))
    existing_sources = read_jsonl(resolution.output_root / "data/sources.jsonl")
    existing_by_url = {_canonical_url(str(item.get("url") or "")): item for item in existing_sources}
    changed_urls = {
        _canonical_url(str(item.get("url") or ""))
        for item in sources_in
        if _canonical_url(str(item.get("url") or "")) in existing_by_url
        and any(
            str(existing_by_url[_canonical_url(str(item.get("url") or ""))].get(field) or "") != str(item.get(field) or "")
            for field in ("version", "content_digest", "excerpt_digest")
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
    synthesis_errors = _validate_synthesis(
        synthesis, final_claim_by, {str(item.get("topic_id")) for item in topics}, source_by_final,
    )
    if synthesis_errors:
        raise KnowledgeError("web_evidence_invalid", "topic synthesis failed claim closure validation", errors=synthesis_errors)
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
    # Synthesis may carry navigation/readiness metadata, but never changes a
    # claim's verification state or invents source provenance.
    synthesis_by_topic = {str(item.get("topic_id")): item for item in synthesis}
    for topic in topics:
        synth = synthesis_by_topic.get(str(topic.get("topic_id")), {})
        for key in ("dimension_status", "expert_depth", "expert_depth_required"):
            if key in synth:
                topic[key] = synth[key]
    coverage = _coverage(topics, claims, conflicts, sources)
    coverage["metrics"] = quality_metrics(coverage["topics"], claims, conflicts, sources)
    pack = _review_pack(topics, claims, coverage, sources)
    graph = _graph(
        topics, sources, claims, coverage, conflicts,
        read_jsonl(resolution.output_root / "data/entities.jsonl"),
        read_jsonl(resolution.output_root / "data/relationships.jsonl"),
    )
    topic_by_id = {str(item.get("topic_id")): item for item in topics}
    proposals = []
    for claim in claims:
        if (
            claim.get("verification_status") != "verified"
            or claim.get("claim_type") not in {"business_rule", "invariant", "standard_requirement", "limitation"}
            or not str(claim.get("review_relevance") or claim.get("review_impact") or "").strip()
        ):
            continue
        topic = topic_by_id.get(str(claim.get("topic_id")), {})
        for node_ref in topic.get("business_map_node_refs", []):
            proposals.append({
                "proposal_id": f"proposal-{claim['claim_id']}-{node_ref}",
                "business_map_node_id": node_ref, "proposed_claim": claim.get("statement", ""),
                "source_refs": claim.get("source_ids", []), "reason": claim.get("review_relevance", "review-relevant external knowledge"),
                "confidence": claim.get("confidence", "medium"), "review_required": True,
                "proposal_type": {
                    "business_rule": "project_rule_candidate", "invariant": "requirement_candidate",
                    "standard_requirement": "requirement_candidate", "limitation": "limitation_candidate",
                }[str(claim.get("claim_type"))],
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
        synth = synthesis_by_topic.get(str(item["topic_id"]), {})
        synth_why = synth.get("why_it_matters_to_code_review") if isinstance(synth.get("why_it_matters_to_code_review"), dict) else {}
        if str(synth_why.get("text") or "").strip():
            item["why_it_matters_to_code_review"] = str(synth_why["text"]).strip()
        item["knowledge_level"] = cov_by[item["topic_id"]]["knowledge_level"]
        item["review_ready"] = cov_by[item["topic_id"]]["review_ready"]
        topic_with_status.append(item)
    diminishing = research_metadata.get("material_review_knowledge_added") is False
    stop_rule = {
        "stop": (
            _coverage_target_met(coverage["topics"])
            and coverage["metrics"]["critical_gap_count"] == 0
            and coverage["metrics"]["critical_conflict_count"] == 0
            and not any(row.get("critical_claim_support_gaps") for row in coverage["topics"])
            and diminishing
        ),
        "coverage_target_met": _coverage_target_met(coverage["topics"]),
        "critical_gap_count": coverage["metrics"]["critical_gap_count"],
        "critical_conflict_count": coverage["metrics"]["critical_conflict_count"],
        "critical_claim_support_adequate": not any(row.get("critical_claim_support_gaps") for row in coverage["topics"]),
        "material_review_knowledge_added": research_metadata.get("material_review_knowledge_added"),
    }
    stop_rule["reason"] = "diminishing_return" if stop_rule["stop"] else "coverage-conflict-support-or-material-knowledge-remains"
    for item in topic_with_status:
        item["next_research"] = None if stop_rule["stop"] else {"status": "pending_gap_analysis"}
    existing_rounds = read_jsonl(resolution.output_root / "data/research-rounds.jsonl")
    round_value = research_metadata.get("round") or len(existing_rounds) + 1
    round_record = {
        "round_id": str(research_metadata.get("round_id") or f"round-{round_value}-{digest({'at': research_time, 'queries': [item.get('query_id') for item in queries_in]})[:12]}"),
        "round": round_value, "observed_at": research_time,
        "topic_ids": sorted({str(item.get("topic_id")) for item in claims_in}),
        "query_ids": sorted(str(item.get("query_id")) for item in queries_in),
        "material_review_knowledge_added": research_metadata.get("material_review_knowledge_added"),
        "stop_rule": stop_rule,
    }
    round_by_id = {str(item.get("round_id")): item for item in [*existing_rounds, round_record] if item.get("round_id")}
    research_rounds = sorted(round_by_id.values(), key=lambda item: (str(item.get("round")), str(item.get("round_id"))))
    files = {
        "data/research-topics.jsonl": _jsonl(topic_with_status),
        "data/topic-synthesis.jsonl": _jsonl(synthesis),
        "data/research-queries.jsonl": _jsonl(research_queries),
        "data/research-rounds.jsonl": _jsonl(research_rounds),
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
        "last_research_round": round_record, "last_stop_rule": stop_rule,
    })
    return {
        **resolution.json(), "status": "pass" if _coverage_target_met(coverage["topics"]) else "partial",
        "action": "research", "research_round": "gap-filling" if refresh else "broad-or-focused",
        "metrics": coverage["metrics"],
        "stop_rule": stop_rule,
    }


def _gap_type(dimension: str) -> str:
    return {
        "definition": "missing_definition", "domain_model": "missing_domain_model",
        "business_rules": "missing_rule", "standards": "missing_standard",
        "inputs_outputs": "missing_io_semantics", "failure_modes": "missing_failure_behavior",
        "edge_cases": "missing_edge_case", "compatibility": "missing_compatibility",
        "testing": "missing_testing", "industry_reference": "missing_industry_reference",
    }.get(dimension, f"missing_{dimension}")


def next_research(resolution: Resolution, *, topic_filter: str | None = None) -> dict[str, Any]:
    if not (resolution.output_root / "manifest.json").exists():
        plan(resolution, topic_filter=topic_filter)
    topics = read_jsonl(resolution.output_root / "data/research-topics.jsonl")
    claims = read_jsonl(resolution.output_root / "data/claims.jsonl")
    sources = read_jsonl(resolution.output_root / "data/sources.jsonl")
    conflicts = read_jsonl(resolution.output_root / "data/conflicts.jsonl")
    queries = read_jsonl(resolution.output_root / "data/research-queries.jsonl")
    rounds = read_jsonl(resolution.output_root / "data/research-rounds.jsonl")
    coverage = _coverage(topics, claims, conflicts, sources)
    by_topic_claims: dict[str, list[dict[str, Any]]] = {}
    for claim in claims:
        by_topic_claims.setdefault(str(claim.get("topic_id") or ""), []).append(claim)
    source_by_id = {str(item.get("source_id")): item for item in sources}
    unresolved = {
        str(item.get("topic") or item.get("topic_id") or ""): item
        for item in conflicts if item.get("unresolved", True)
    }
    row_by = {str(item.get("topic_id")): item for item in coverage["topics"]}
    packets = []
    for topic in topics:
        topic_id = str(topic.get("topic_id"))
        if topic_filter and topic_filter not in {topic_id, *topic.get("business_map_node_refs", [])}:
            continue
        row = row_by.get(topic_id, {})
        gaps: list[dict[str, Any]] = []
        for dimension, status in (row.get("dimension_status") or {}).items():
            if status.get("status") == "gap":
                gaps.append({"knowledge_gap_type": _gap_type(dimension), "dimension": dimension, "reason": status.get("reason")})
        if unresolved.get(topic_id):
            gaps.append({"knowledge_gap_type": "conflicting_sources", "dimension": "compatibility", "reason": "Resolve the unresolved conflict with version-specific primary sources."})
        topic_claims = by_topic_claims.get(topic_id, [])
        if row.get("refresh_required") or any(item.get("refresh_required") for item in topic_claims):
            gaps.append({"knowledge_gap_type": "stale_source", "dimension": "compatibility", "reason": "Recheck stale or changed source observations."})
        if any(item.get("current_sensitive") and item.get("knowledge_freshness") != "current" for item in topic_claims):
            gaps.append({"knowledge_gap_type": "unknown_version_semantics", "dimension": "compatibility", "reason": "Confirm current-sensitive behavior against the current version."})
        if topic.get("priority") in {"critical", "high"} and any(
            item.get("claim_type") in {"business_rule", "invariant", "failure_mode", "edge_case", "test_requirement", "acceptance_rule"}
            and item.get("support_status") == "single-source" for item in topic_claims
        ):
            gaps.append({"knowledge_gap_type": "insufficient_corroboration", "dimension": "business_rules", "reason": "Find an independent authority appropriate to the critical claim type."})
        target_met = LEVEL_RANK.get(str(row.get("knowledge_level") or "L0"), 0) >= LEVEL_RANK.get(str(row.get("target_level") or "L1"), 1)
        if target_met:
            special = {"conflicting_sources", "stale_source", "insufficient_corroboration", "unknown_version_semantics"}
            gaps = [item for item in gaps if item["knowledge_gap_type"] in special]
        if not gaps and target_met:
            continue
        if not gaps:
            gaps.append({"knowledge_gap_type": "missing_definition", "dimension": "definition", "reason": "The topic has not reached its target knowledge level."})
        dimensions = list(dict.fromkeys(str(item.get("dimension") or "definition") for item in gaps))
        context = " | ".join([
            str(topic.get("title") or ""),
            *(str(item) for item in (topic.get("business_context_facts") or topic.get("known") or []) if item),
        ])
        questions, query_rows = _question_tree(str(topic.get("title") or topic_id), context, dimensions)
        if unresolved.get(topic_id):
            questions.setdefault("compatibility", []).insert(0, f"Which version-specific primary evidence resolves the conflicting claims about {topic.get('title')}?")
            query_rows.insert(0, {"query_type": "version", "query": f"{topic.get('title')} version compatibility official specification conflict", "reason": "resolve critical conflict"})
        prior_queries = sorted({str(item.get("normalized_query") or item.get("query") or "") for item in queries if item.get("topic_id") == topic_id})
        packets.append({
            "topic_id": topic_id, "priority": topic.get("priority"), "reason": sorted({str(item["knowledge_gap_type"]) for item in gaps}),
            "business_context": {"title": topic.get("title"), "business_map_node_refs": topic.get("business_map_node_refs", []), "domain": topic.get("domain")},
            "knowledge_gaps": gaps, "questions": questions, "queries": query_rows,
            "preferred_source_types": sorted({
                "primary_normative" if item["dimension"] in {"standards", "business_rules", "compatibility"} else
                "authoritative_engineering" if item["dimension"] in {"failure_modes", "edge_cases", "testing"} else "authoritative_reference"
                for item in gaps
            }),
            "existing_sources": sorted({sid for item in topic_claims for sid in item.get("source_ids", []) if sid in source_by_id}),
            "existing_claims": sorted(str(item.get("claim_id")) for item in topic_claims),
            "do_not_duplicate_queries": prior_queries,
        })
    coverage_target = _coverage_target_met(coverage["topics"])
    critical_conflicts = sum(bool(item.get("unresolved", True)) and str(item.get("severity", "")).lower() == "critical" for item in conflicts)
    metrics = quality_metrics(coverage["topics"], claims, conflicts, sources)
    last_stop = rounds[-1].get("stop_rule", {}) if rounds else {}
    persisted_stop = bool(
        not packets and last_stop.get("stop") and last_stop.get("material_review_knowledge_added") is False
        and coverage_target and metrics["critical_gap_count"] == 0 and critical_conflicts == 0
        and not any(item.get("critical_claim_support_gaps") for item in coverage["topics"])
    )
    stop_rule = {
        "stop": persisted_stop, "coverage_target_met": coverage_target,
        "critical_gap_count": metrics["critical_gap_count"], "critical_conflict_count": critical_conflicts,
        "critical_claim_support_adequate": not any(item.get("critical_claim_support_gaps") for item in coverage["topics"]),
        "material_review_knowledge_added": last_stop.get("material_review_knowledge_added") if rounds else None,
        "reason": "diminishing_return" if persisted_stop else ("host-research-required" if packets else "diminishing-return-observation-required"),
    }
    return {
        **resolution.json(), "action": "next-research", "status": "research_required" if packets else "pass",
        "topics_needing_research": packets,
        "next_research_packet": None if persisted_stop else {"topics_needing_research": packets},
        "stop_rule": stop_rule,
    }


def update(
    resolution: Resolution, evidence_file: Path | None = None, *, refresh: bool = False,
    topic_filter: str | None = None,
) -> dict[str, Any]:
    plan_result = plan(resolution, topic_filter=topic_filter)
    if evidence_file is None:
        packet = next_research(resolution, topic_filter=topic_filter)
        return {**packet, "action": "update", "incremental_plan": plan_result}
    research_result = research(resolution, evidence_file, refresh=True, topic_filter=topic_filter)
    render_result = render(resolution)
    validation = validate(resolution)
    packet = next_research(resolution, topic_filter=topic_filter)
    return {
        **packet, "action": "update", "status": "research_required" if packet["topics_needing_research"] else validation["status"],
        "incremental_plan": plan_result, "research_result": research_result,
        "render_result": render_result, "validation": validation,
    }


def status(resolution: Resolution) -> dict[str, Any]:
    manifest = _owned_manifest(resolution.output_root) if resolution.output_root.exists() else {}
    coverage = _read_json(resolution.output_root / "data/coverage.json", {"metrics": {}})
    current_map_digest = _map_digest(resolution.business_map_root)
    rows = coverage.get("topics", []) if isinstance(coverage, dict) else []
    topics = read_jsonl(resolution.output_root / "data/research-topics.jsonl")
    next_packet = next_research(resolution) if manifest else None
    return {**resolution.json(), "action": "status", "initialized": bool(manifest), "manifest": manifest,
            "business_map_changed": bool(manifest) and manifest.get("business_map_digest") != current_map_digest,
            "metrics": coverage.get("metrics", {}),
            "freshness": {str(item.get("topic_id")): item.get("knowledge_freshness", "unknown") for item in topics},
            "critical_gaps": {str(item.get("topic_id")): item.get("critical_gaps", []) for item in rows if item.get("critical_gaps")},
            "change_candidates": sorted({
                str(item.get("topic_id")) for item in [*rows, *topics]
                if item.get("refresh_required") or item.get("critical_gaps")
            }),
            "next_research": next_packet,
            "next_research_packet": next_packet.get("next_research_packet") if next_packet else None,
            "stop_rule": next_packet.get("stop_rule") if next_packet else None}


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


def _canonical_review_pack_from_output(output_root: Path) -> dict[str, Any]:
    """Rebuild the renderer-owned pack from the current structured facts.

    The renderer computes its manifest snapshot before adding site ownership
    metadata. Reconstruct that deterministic pre-render manifest and delegate
    all pack entries and digests to the renderer's canonical helper.
    """
    from site_renderer import _normalized_model, _review_pack, load_fact_model

    raw = load_fact_model(output_root)
    manifest = dict(raw.get("manifest") or {})
    for key in (
        "generator", "html_contract", "generated_at", "project", "business_map_source",
        "site_owned_files", "fact_layer", "html_is_projection",
    ):
        manifest.pop(key, None)
    generated = {
        str(item) for item in manifest.get("generated_files", [])
        if str(item).startswith("data/")
        or str(item) in {
            "config.json", "graph/graph-ir.json", "review/review-pack.json",
            "reports/business-map-adoption-proposals.jsonl", "manifest.json",
        }
    }
    manifest["generated_files"] = sorted(generated)
    raw["manifest"] = manifest
    return _review_pack(_normalized_model(raw))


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
    synthesis = read_jsonl(resolution.output_root / "data/topic-synthesis.jsonl")
    topic_ids = [str(item.get("topic_id") or "") for item in topics]
    unknown_claim_topics = sorted({
        str(item.get("topic_id") or "")
        for item in claims
        if str(item.get("topic_id") or "") not in set(topic_ids)
    })
    if unknown_claim_topics:
        errors.append(f"claim/topic closure failed; unknown={unknown_claim_topics}")
    errors.extend(_validate_synthesis(
        synthesis, {str(item.get("claim_id")): item for item in claims}, set(topic_ids),
        {str(item.get("source_id")): item for item in sources},
    ))
    entities = read_jsonl(resolution.output_root / "data/entities.jsonl")
    entity_ids = {str(item.get("entity_id") or "") for item in entities}
    for entity in entities:
        role = str(entity.get("research_role") or "standalone_topic")  # v1 compatibility
        linked_topic = str(entity.get("topic_id") or "")
        if role not in {"standalone_topic", "supporting_entity", "excluded"}:
            errors.append(f"{entity.get('entity_id')}: invalid research_role {role!r}")
        if role == "excluded" and linked_topic:
            errors.append(f"{entity.get('entity_id')}: excluded entity cannot link to a topic")
        if linked_topic and linked_topic not in set(topic_ids):
            errors.append(f"{entity.get('entity_id')}: entity/topic closure failed: {linked_topic}")
    relationships = read_jsonl(resolution.output_root / "data/relationships.jsonl")
    for relationship in relationships:
        if str(relationship.get("source_id") or "") not in entity_ids or str(relationship.get("target_id") or "") not in entity_ids:
            errors.append(f"{relationship.get('relationship_id')}: relationship/entity closure failed")
    taxonomy_path = resolution.output_root / "data/domain-taxonomy.json"
    if taxonomy_path.is_file():
        taxonomy = _read_json(taxonomy_path, {})
        taxonomy_topic_ids: list[str] = []
        for domain in taxonomy.get("domains", []):
            if domain.get("taxonomy_origin") not in {"business_map", "derived_navigation"}:
                errors.append(f"{domain.get('domain_id')}: invalid taxonomy_origin")
            taxonomy_topic_ids.extend(str(item) for item in domain.get("topic_ids", []))
        active_topic_ids = {str(item.get("topic_id")) for item in topics if not item.get("business_map_orphaned")}
        missing_taxonomy = sorted(active_topic_ids - set(taxonomy_topic_ids))
        extra_taxonomy = sorted(set(taxonomy_topic_ids) - set(topic_ids))
        if missing_taxonomy or extra_taxonomy or len(taxonomy_topic_ids) != len(set(taxonomy_topic_ids)):
            errors.append(f"domain taxonomy integrity failed; missing={missing_taxonomy}, extra={extra_taxonomy}")
    else:
        warnings.append("legacy v1 output has no domain-taxonomy.json; update will derive navigation metadata")
    coverage_ids = [str(item.get("topic_id") or "") for item in coverage.get("topics", [])]
    if len(coverage_ids) != len(set(coverage_ids)):
        errors.append("coverage contains duplicate topic rows")
    missing_coverage = sorted(set(topic_ids) - set(coverage_ids))
    extra_coverage = sorted(set(coverage_ids) - set(topic_ids))
    if missing_coverage or extra_coverage:
        errors.append(f"topic/coverage closure failed; missing={missing_coverage}, extra={extra_coverage}")
    topic_by_id = {str(item.get("topic_id")): item for item in topics}
    recalculated = {str(item.get("topic_id")): item for item in _coverage(topics, claims, conflicts, sources)["topics"]}
    for row in coverage.get("topics", []):
        if row.get("review_ready") and (row.get("critical_gaps") or row.get("critical_unresolved_conflict")):
            errors.append(f"{row.get('topic_id')}: invalid Review Ready promotion")
        if row.get("knowledge_level") in {"L3", "L4"} and not row.get("review_ready"):
            errors.append(f"{row.get('topic_id')}: L3/L4 requires review_ready=true")
        if row.get("knowledge_level") == "L4" and "expert_depth_gate_met" in row and not row.get("expert_depth_gate_met"):
            errors.append(f"{row.get('topic_id')}: L4 requires expert-depth gate")
        elif row.get("knowledge_level") == "L4" and "expert_depth_gate_met" not in row:
            warnings.append(f"{row.get('topic_id')}: legacy L4 has no expert-depth metadata; update will recalculate without promoting facts")
        expected = recalculated.get(str(row.get("topic_id")), {})
        if "dimension_status" in row and (
            row.get("review_ready") != expected.get("review_ready")
            or row.get("knowledge_level") != expected.get("knowledge_level")
            or row.get("expert_depth_gate_met") != expected.get("expert_depth_gate_met")
        ):
            errors.append(f"{row.get('topic_id')}: readiness/N-A/expert-depth projection does not match canonical coverage")
        if row.get("knowledge_level") in {"L2", "L3", "L4"} and not str(
            topic_by_id.get(str(row.get("topic_id")), {}).get("why_it_matters_to_code_review") or ""
        ).strip():
            errors.append(f"{row.get('topic_id')}: L2+ topic requires why_it_matters_to_code_review")
    rounds = read_jsonl(resolution.output_root / "data/research-rounds.jsonl")
    for round_row in rounds:
        temporal_errors: list[str] = []
        _parse_iso(round_row.get("observed_at"), field="observed_at", owner=str(round_row.get("round_id") or "<round>"), errors=temporal_errors)
        errors.extend(temporal_errors)
    if rounds and rounds[-1].get("stop_rule", {}).get("stop"):
        stop_evidence = rounds[-1]["stop_rule"]
        if stop_evidence.get("material_review_knowledge_added") is not False:
            errors.append("research stop requires persisted material_review_knowledge_added=false")
        if any(topic.get("next_research") is not None for topic in topics):
            errors.append("stopped research requires topic next_research=null")
        expected_metrics = quality_metrics(list(recalculated.values()), claims, conflicts, sources)
        if not _coverage_target_met(list(recalculated.values())) or expected_metrics["critical_gap_count"] or expected_metrics["critical_conflict_count"]:
            errors.append("persisted research stop is inconsistent with current coverage/conflicts")
    pack = _read_json(resolution.output_root / "review/review-pack.json", {"entries": []})
    try:
        canonical_pack = _canonical_review_pack_from_output(resolution.output_root)
    except Exception as exc:
        errors.append(f"Review Pack canonical parity rebuild failed: {exc}")
        canonical_pack = {}
    if canonical_pack:
        if pack.get("snapshot") != canonical_pack.get("snapshot"):
            errors.append("Review Pack fact/manifest digest parity failed")
        if pack.get("entries") != canonical_pack.get("entries"):
            errors.append("Review Pack readiness/knowledge-level/claim/source content parity failed")
        if pack.get("schema_version") != canonical_pack.get("schema_version"):
            errors.append("Review Pack schema parity failed")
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
