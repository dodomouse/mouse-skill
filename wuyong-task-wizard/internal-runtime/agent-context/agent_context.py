#!/usr/bin/env python3
"""Build one deterministic, read-only Map context pack for an Agent task.

The package is deliberately not a Skill, Module, knowledge store, or Managed
Task Context.  It reads existing project-local projections and emits one
bounded JSON object to stdout.  It never builds or refreshes a Map, starts
research, accesses the network, or writes a runtime artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Iterable, Mapping, Sequence


SCHEMA_VERSION = "wuyong-agent-context-pack/v1"
DEFAULT_MAX_TOKENS = 1000
HELPER_MAX_TOKENS = 500
MIN_MAX_TOKENS = 500
MAX_MAX_TOKENS = 4096
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_SOURCE_ITEMS = 80
SOURCE_KINDS = ("code_map", "business_map", "business_knowledge")
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
SOURCE_DIGEST_RE = re.compile(r"^source_digest:\s*(sha256:[0-9a-f]{64})\s*$", re.MULTILINE)
SOURCE_MANIFEST_VERSION_RE = re.compile(
    r"^source_manifest_version:\s*(\S.*?)\s*$", re.MULTILINE
)
BACKTICK_RE = re.compile(r"`([^`]{1,160})`")
PATH_RE = re.compile(r"(?:[A-Za-z0-9_.-]+[/\\])+[A-Za-z0-9_.-]+")
ASCII_TERM_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.:$-]{2,}")
HAN_CHUNK_RE = re.compile(r"[\u3400-\u9fff]{2,}")

TRIVIAL_TERMS = (
    "readme typo", "heading typo", "format this file", "格式化", "错别字",
    "拼写", "标题", "排版", "仅改文档", "只改文档", "修改 readme",
)
CODE_TASK_TERMS = (
    "bug", "fix", "implement", "refactor", "code", "source", "test",
    "function", "class", "api", "修复", "实现", "开发", "重构", "代码",
    "源码", "函数", "接口", "测试", "依赖", "模块", "分析",
)
BUSINESS_TASK_TERMS = (
    "business", "domain", "workflow", "behavior", "rule", "invariant",
    "architecture", "bounded context", "业务", "领域", "流程", "行为",
    "规则", "约束", "架构", "限界上下文", "模块边界", "用户目标",
)
KNOWLEDGE_TASK_TERMS = (
    "standard", "protocol", "regulation", "compliance", "industry",
    "interoperability", "business correctness", "标准", "协议", "法规",
    "合规", "行业", "互操作", "业务正确性", "外部领域知识", "背景知识",
)
GENERIC_HAN_TERMS = (
    "请", "帮我", "当前", "这个", "一个", "项目", "工程", "代码", "任务",
    "分析", "实现", "修改", "修复", "检查", "评审", "重构", "补充", "更新",
    "测试", "功能", "问题", "使用", "作为", "需要", "进行", "全部", "业务",
    "模块", "架构", "然后", "同时", "以及", "并且",
)
GENERIC_ASCII_TERMS = {
    "the", "this", "that", "with", "from", "into", "please", "project",
    "task", "code", "fix", "implement", "update", "review", "analyze",
    "analysis", "test", "tests", "using", "use", "current",
}
SAFE_BINDING_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,160}$")
SENSITIVE_TEXT_PATTERNS = (
    re.compile(
        r"(?i)\b(authorization|cookie|set-cookie|x-api-key|x-auth-token|"
        r"proxy-authorization)\s*[:=]\s*(?:bearer\s+)?[^\s,;]+"
    ),
    re.compile(
        r"(?i)\b(token|secret|password|passwd|api[_-]?key|private[_-]?key)"
        r"\s*[:=]\s*[^\s,;]+"
    ),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)


class ContextError(ValueError):
    """A safe project or input boundary could not be established."""


def stable_json(value: Any, *, pretty: bool = False) -> str:
    if pretty:
        return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def estimate_tokens(value: Any) -> int:
    return math.ceil(len(stable_json(value)) / 4)


def sha256_bytes(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def instruction_digest(value: str) -> str:
    return sha256_bytes(value.encode("utf-8"))


def redact_text(value: Any) -> str:
    rendered = str(value or "")
    for pattern in SENSITIVE_TEXT_PATTERNS:
        rendered = pattern.sub("[REDACTED]", rendered)
    return rendered


def safe_text(value: Any, limit: int) -> str:
    return redact_text(value)[:limit]


def safe_identifier(value: Any) -> str:
    rendered = str(value or "")
    redacted = redact_text(rendered)
    if redacted != rendered:
        return "redacted:" + hashlib.sha256(rendered.encode("utf-8")).hexdigest()[:16]
    return redacted[:200]


def _is_inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def _reject_link_components(root: Path, candidate: Path) -> None:
    current = root
    for part in candidate.relative_to(root).parts:
        current = current / part
        if current.exists() and current.is_symlink():
            raise ContextError(f"project context path contains a symlink: {current}")


def safe_project_root(value: str | Path) -> Path:
    root = Path(value).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ContextError(f"project root is not a directory: {root}")
    return root


def safe_project_path(
    root: Path,
    value: str | Path,
    *,
    must_exist: bool = True,
) -> Path:
    raw = Path(value).expanduser()
    unresolved = raw if raw.is_absolute() else root / raw
    absolute = Path(os.path.abspath(unresolved))
    if not _is_inside(root, absolute):
        raise ContextError(f"project context path escapes project root: {value}")
    _reject_link_components(root, absolute)
    resolved = absolute.resolve(strict=must_exist)
    if not _is_inside(root, resolved):
        raise ContextError(f"project context path escapes project root: {value}")
    return resolved


def skills_root() -> Path:
    wizard = Path(__file__).resolve().parents[2]
    if wizard.name != "wuyong-task-wizard":
        raise ContextError("agent-context is not anchored under wuyong-task-wizard")
    return wizard.parent


def read_bytes(path: Path, *, limit: int = MAX_FILE_BYTES) -> bytes:
    size = path.stat().st_size
    if size > limit:
        raise ContextError(f"context source exceeds {limit} bytes: {path}")
    return path.read_bytes()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(read_bytes(path).decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise ContextError(f"JSON context source must be an object: {path}")
    return value


def _normalized(value: Any) -> str:
    return " ".join(str(value or "").casefold().replace("\\", "/").split())


def _contains_any(text: str, terms: Sequence[str]) -> bool:
    lowered = text.casefold()
    return any(term.casefold() in lowered for term in terms)


def task_terms(task: str, selectors: Iterable[str] = ()) -> list[str]:
    found: set[str] = {
        _normalized(redact_text(item))
        for item in selectors
        if _normalized(redact_text(item))
    }
    task = redact_text(task)
    for path in PATH_RE.findall(task):
        found.add(_normalized(path))
    for term in ASCII_TERM_RE.findall(task):
        normalized = _normalized(term)
        if normalized not in GENERIC_ASCII_TERMS:
            found.add(normalized)
    scrubbed = task
    for generic in GENERIC_HAN_TERMS:
        scrubbed = scrubbed.replace(generic, " ")
    for chunk in HAN_CHUNK_RE.findall(scrubbed):
        normalized = _normalized(chunk)
        if len(normalized) < 2:
            continue
        found.add(normalized)
        for width in range(2, min(6, len(normalized)) + 1):
            for start in range(0, len(normalized) - width + 1):
                found.add(normalized[start : start + width])
    return sorted(found, key=lambda item: (-len(item), item))[:96]


def select_sources(task: str, requested: Sequence[str]) -> tuple[str, list[str]]:
    explicit = [item.replace("-", "_") for item in requested if item != "auto"]
    if explicit:
        return "explicit", [item for item in SOURCE_KINDS if item in set(explicit)]
    lowered = task.casefold().strip()
    if not lowered or _contains_any(lowered, TRIVIAL_TERMS):
        return "auto", []
    selected: list[str] = []
    if _contains_any(lowered, CODE_TASK_TERMS) or not _contains_any(
        lowered, BUSINESS_TASK_TERMS + KNOWLEDGE_TASK_TERMS
    ):
        selected.append("code_map")
    if _contains_any(lowered, BUSINESS_TASK_TERMS):
        if "code_map" not in selected:
            selected.append("code_map")
        selected.append("business_map")
    if _contains_any(lowered, KNOWLEDGE_TASK_TERMS):
        if "business_map" not in selected:
            selected.append("business_map")
        selected.append("business_knowledge")
    return "auto", [item for item in SOURCE_KINDS if item in set(selected)]


def _empty_source(kind: str, *, status: str = "missing") -> dict[str, Any]:
    authority = {
        "code_map": "implementation_truth_candidate",
        "business_map": "project_business_truth",
        "business_knowledge": "external_domain_knowledge",
    }[kind]
    return {
        "kind": kind,
        "status": status,
        "authority": authority,
        "freshness": "unknown",
        "coverage": "unknown",
        "revision": "",
        "digest": "",
        "query": {
            "shown": 0,
            "total": 0,
            "truncated": False,
            "truncation_reasons": [],
            "zero_reason": "not_indexed" if status == "missing" else "invalid",
        },
        "items": [],
        "gaps": [],
        "blind_spots": [],
        "pointers": [],
    }


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple)):
        return sorted({str(item) for item in value if str(item)})
    return []


def _score(fields: Iterable[Any], terms: Sequence[str]) -> int:
    values = [_normalized(item) for item in fields if _normalized(item)]
    best = 0
    for term in terms:
        for value in values:
            if value == term:
                best = max(best, 1000 + len(term))
            elif term in value:
                best = max(best, 500 + len(term))
            elif len(value) >= 3 and value in term:
                best = max(best, 200 + len(value))
    return best


def _compact_ref_list(value: Any) -> list[str]:
    return sorted({safe_identifier(item) for item in _strings(value) if safe_identifier(item)})[:4]


def _code_candidates(payload: Mapping[str, Any], terms: Sequence[str]) -> tuple[list[dict[str, Any]], int]:
    graph_ir = payload.get("schema_version") == "wuyong-graph-ir/v1"
    raw_nodes = payload.get("nodes", []) if graph_ir else payload.get("节点", payload.get("nodes", []))
    raw_edges = payload.get("edges", []) if graph_ir else payload.get("边", payload.get("edges", []))
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise ContextError("Code Map nodes/edges must be arrays")
    nodes: dict[str, dict[str, Any]] = {}
    ranked: list[tuple[int, str]] = []
    for raw in raw_nodes:
        if not isinstance(raw, Mapping):
            continue
        node = dict(raw)
        node_id = str(node.get("id") if graph_ir else node.get("编号") or node.get("id") or "")
        if not node_id or node_id in nodes:
            continue
        nodes[node_id] = node
        fields = (
            node_id,
            node.get("label") if graph_ir else node.get("名称"),
            node.get("type") if graph_ir else node.get("类型"),
            node.get("locator") if graph_ir else node.get("路径或定位符") or node.get("路径"),
            *(_strings(node.get("aliases")) if graph_ir else ()),
        )
        score = _score(fields, terms)
        if score:
            ranked.append((score, node_id))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    selected_scores = {node_id: score for score, node_id in ranked[:24]}
    parsed_edges: list[tuple[str, str, str, dict[str, Any]]] = []
    for raw in raw_edges:
        if not isinstance(raw, Mapping):
            continue
        edge = dict(raw)
        edge_id = str(edge.get("id") if graph_ir else edge.get("编号") or edge.get("id") or "")
        source = str(edge.get("source_id") if graph_ir else edge.get("起点节点") or edge.get("from_id") or "")
        target = str(edge.get("target_id") if graph_ir else edge.get("终点节点") or edge.get("to_id") or "")
        if edge_id and source in nodes and target in nodes:
            parsed_edges.append((edge_id, source, target, edge))
    for edge_id, source, target, _edge in sorted(parsed_edges):
        if source in selected_scores and target not in selected_scores:
            selected_scores[target] = max(1, selected_scores[source] - 100)
        if target in selected_scores and source not in selected_scores:
            selected_scores[source] = max(1, selected_scores[target] - 100)
        if len(selected_scores) >= 48:
            break
    items: list[tuple[int, str, dict[str, Any]]] = []
    for node_id, score in selected_scores.items():
        node = nodes[node_id]
        item = {
            "id": safe_identifier(node_id),
            "kind": safe_text(node.get("type") if graph_ir else node.get("类型") or "node", 80),
            "label": safe_text(node.get("label") if graph_ir else node.get("名称") or "", 200),
            "locator": safe_text(node.get("locator") if graph_ir else node.get("路径或定位符") or node.get("路径") or "", 240),
            "verification_status": safe_text(node.get("verification_status") if graph_ir else node.get("置信度") or "unverified", 40),
            "freshness": safe_text(node.get("freshness") if graph_ir else "unknown", 40),
            "refs": _compact_ref_list(node.get("evidence_refs") if graph_ir else node.get("证据编号")),
        }
        items.append((score, f"0:{node_id}", item))
    for edge_id, source, target, edge in parsed_edges:
        if source not in selected_scores or target not in selected_scores:
            continue
        score = max(selected_scores[source], selected_scores[target]) - 1
        item = {
            "id": safe_identifier(edge_id),
            "kind": safe_text(edge.get("type") if graph_ir else edge.get("类型") or "edge", 80),
            "source_id": safe_identifier(source),
            "target_id": safe_identifier(target),
            "verification_status": safe_text(edge.get("verification_status") if graph_ir else edge.get("置信度") or "unverified", 40),
            "freshness": safe_text(edge.get("freshness") if graph_ir else "unknown", 40),
            "refs": _compact_ref_list(edge.get("evidence_refs") if graph_ir else edge.get("证据编号")),
        }
        items.append((score, f"1:{edge_id}", item))
    items.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in items], len(items)


def _freshness_state(
    value: Mapping[str, Any],
    *,
    graph_fingerprint: str,
    expected_graph_commit: str,
    artifact_integrity: bool,
) -> tuple[str, str, list[str]]:
    status = str(value.get("status") or value.get("freshness_status") or value.get("freshness") or "unknown").casefold()
    graph_fp = str(value.get("graph_fingerprint") or "")
    current_fp = str(value.get("current_fingerprint") or "")
    sidecar_graph_commit = str(value.get("graph_commit") or "")
    current_commit = str(value.get("current_commit") or "")
    sidecar_bound = bool(graph_fp and graph_fp == current_fp) or bool(
        sidecar_graph_commit and sidecar_graph_commit == current_commit
    )
    graph_bound = bool(graph_fingerprint and graph_fp == graph_fingerprint) or bool(
        expected_graph_commit
        and sidecar_graph_commit == expected_graph_commit
        and sidecar_graph_commit == current_commit
    )
    revision = current_commit or current_fp
    if not artifact_integrity:
        return "unknown", revision, ["code_map_artifact_digest_unverified"]
    if (graph_fingerprint or expected_graph_commit) and not graph_bound:
        return "stale", revision, ["code_map_freshness_graph_binding_mismatch"]
    if status in {"fresh", "pass", "passed", "current"} and sidecar_bound and graph_bound:
        return "current", revision, ["workspace_freshness_not_recomputed_by_context_reader"]
    if status in {"stale", "failed", "fail"}:
        return "stale", revision, ["reported_code_map_stale"]
    return "unknown", revision, ["code_map_freshness_unproven"]


def _artifact_integrity(project: Path, graph_path: Path, raw: bytes) -> tuple[bool, list[str]]:
    manifest_path = project / ".code-map" / "index" / "manifest.json"
    if not manifest_path.is_file():
        return False, ["code_map_artifact_manifest_missing"]
    try:
        manifest = read_json(safe_project_path(project, manifest_path))
    except (OSError, UnicodeError, json.JSONDecodeError, ContextError):
        return False, ["code_map_artifact_manifest_invalid"]
    if manifest.get("schema_version") != "wuyong-code-map-artifact-manifest/v1":
        return False, ["code_map_artifact_manifest_invalid"]
    relative = graph_path.relative_to(project / ".code-map").as_posix()
    rows = manifest.get("artifacts", [])
    if not isinstance(rows, list):
        return False, ["code_map_artifact_manifest_invalid"]
    matches = [row for row in rows if isinstance(row, Mapping) and row.get("path") == relative]
    if len(matches) != 1:
        return False, ["code_map_artifact_digest_missing"]
    expected = str(matches[0].get("sha256") or "")
    actual = hashlib.sha256(raw).hexdigest()
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or expected != actual:
        return False, ["code_map_artifact_digest_mismatch"]
    return True, []


def collect_code_map(project: Path, terms: Sequence[str]) -> dict[str, Any]:
    source = _empty_source("code_map")
    candidates = (
        ".code-map/graph/graph-ir.json",
        ".code-map/code-map.json",
        ".code-map/graph/code-map.json",
    )
    graph_path: Path | None = None
    for item in candidates:
        if (project / item).is_file():
            graph_path = safe_project_path(project, item)
            break
    if graph_path is None:
        source["gaps"] = ["code_map_missing"]
        return source
    source["pointers"] = [safe_text(graph_path.relative_to(project).as_posix(), 240)]
    try:
        raw = read_bytes(graph_path)
        payload = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(payload, dict):
            raise ContextError("Code Map root must be an object")
        items, total = _code_candidates(payload, terms)
    except (OSError, UnicodeError, json.JSONDecodeError, ContextError) as exc:
        source.update(status="invalid", digest="", gaps=[f"code_map_invalid:{type(exc).__name__}"])
        source["query"]["zero_reason"] = "invalid"
        return source
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else payload.get("元数据", {})
    metadata = metadata if isinstance(metadata, Mapping) else {}
    graph_fingerprint = str(
        metadata.get("source_fingerprint")
        or metadata.get("scan_fingerprint")
        or metadata.get("source_digest")
        or ""
    )
    graph_commit = str(
        metadata.get("source_commit")
        or metadata.get("commit_sha")
        or metadata.get("commit")
        or ""
    )
    coverage = str(metadata.get("coverage_status") or "unknown").casefold()
    if metadata.get("full_build_completed") is False:
        coverage = "partial"
    if coverage not in {"full", "partial"}:
        coverage = "unknown"
    declared_blind_spots = metadata.get("blind_spots")
    blind_spots = (
        sorted({safe_text(item, 120) for item in declared_blind_spots if safe_text(item, 120)})
        if isinstance(declared_blind_spots, list)
        else ["dynamic_dispatch", "reflection_or_dependency_injection", "runtime_only_flow"]
    )
    freshness_path = project / ".code-map" / "review" / "freshness.json"
    integrity, integrity_gaps = _artifact_integrity(project, graph_path, raw)
    if freshness_path.is_file():
        try:
            safe_freshness = safe_project_path(project, freshness_path)
            freshness, revision, gaps = _freshness_state(
                read_json(safe_freshness),
                graph_fingerprint=graph_fingerprint,
                expected_graph_commit=graph_commit,
                artifact_integrity=integrity,
            )
            source["pointers"].append(
                safe_text(safe_freshness.relative_to(project).as_posix(), 240)
            )
        except (OSError, UnicodeError, json.JSONDecodeError, ContextError):
            freshness, revision, gaps = "unknown", graph_commit or graph_fingerprint, ["code_map_freshness_invalid"]
    else:
        freshness, revision, gaps = "unknown", graph_commit or graph_fingerprint, ["code_map_freshness_missing"]
    gaps = sorted(set(gaps + integrity_gaps))
    status = "ready"
    if freshness == "stale":
        status = "stale"
    elif freshness == "unknown" or coverage != "full":
        status = "partial"
    limited = items[:MAX_SOURCE_ITEMS]
    source.update(
        status=status,
        freshness=freshness,
        coverage=coverage,
        revision=revision,
        digest=sha256_bytes(raw),
        items=limited,
        gaps=gaps + (["code_map_coverage_partial"] if coverage == "partial" else []),
        blind_spots=blind_spots,
    )
    source["query"].update(
        shown=len(limited),
        total=total,
        truncated=total > len(limited),
        truncation_reasons=["item_limit"] if total > len(limited) else [],
        zero_reason=(
            None if limited else "stale" if freshness == "stale" else
            "coverage_partial" if coverage != "full" else
            "blind_spot" if source["blind_spots"] else "confirmed_absence"
        ),
    )
    return source


def _run_json(command: Sequence[str], *, cwd: Path) -> tuple[int, dict[str, Any]]:
    completed = subprocess.run(
        list(command),
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
    )
    try:
        value = json.loads(completed.stdout) if completed.stdout.strip() else {}
    except json.JSONDecodeError:
        value = {}
    return completed.returncode, value if isinstance(value, dict) else {}


def discover_business_map(project: Path, explicit: str | None) -> tuple[Path | None, str | None]:
    if explicit:
        root = safe_project_path(project, explicit)
        return (root, None) if root.is_dir() else (None, "business_map_root_not_directory")
    candidates = []
    for relative in (".business-map", "docs/knowledge"):
        candidate = project / relative
        if candidate.is_dir() and (candidate / "kb-config.yml").is_file():
            candidates.append(safe_project_path(project, candidate))
    if len(candidates) > 1:
        return None, "business_map_ambiguous"
    return (candidates[0], None) if candidates else (None, "business_map_missing")


def _context_lines(text: str, terms: Sequence[str]) -> tuple[list[dict[str, Any]], int]:
    section = "context"
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    for line in text.splitlines():
        if line.startswith("# "):
            section = _normalized(line[2:]).replace(" ", "_")[:64] or "context"
            continue
        if not line.startswith("- "):
            continue
        score = _score((line,), terms)
        if not score:
            continue
        rendered = safe_text(line[2:].strip(), 320)
        item_id = "context:" + hashlib.sha256(
            f"{section}\0{rendered}".encode("utf-8")
        ).hexdigest()[:16]
        item = {
            "id": item_id,
            "kind": section,
            "text": rendered,
            "refs": sorted({safe_identifier(item) for item in BACKTICK_RE.findall(rendered)})[:4],
        }
        ranked.append((score, item_id, item))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in ranked], len(ranked)


def collect_business_map(
    project: Path,
    terms: Sequence[str],
    explicit_root: str | None,
) -> tuple[dict[str, Any], Path | None]:
    source = _empty_source("business_map")
    try:
        root, problem = discover_business_map(project, explicit_root)
    except (OSError, ContextError) as exc:
        source.update(status="invalid", gaps=[f"business_map_path_invalid:{type(exc).__name__}"])
        source["query"]["zero_reason"] = "invalid"
        return source, None
    if root is None:
        source["gaps"] = [problem or "business_map_missing"]
        return source, None
    checker = skills_root() / "wuyong-business-map" / "scripts" / "business_context_projection.py"
    if not checker.is_file():
        source.update(status="invalid", gaps=["business_map_projection_checker_missing"])
        source["query"]["zero_reason"] = "invalid"
        return source, root
    try:
        code, result = _run_json(
            [sys.executable, str(checker), "check", "--kb-root", str(root), "--format", "json"],
            cwd=project,
        )
    except (OSError, subprocess.TimeoutExpired):
        source.update(status="invalid", gaps=["business_map_projection_check_failed"])
        source["query"]["zero_reason"] = "invalid"
        return source, root
    output_value = str(result.get("output") or root / "projections" / "CONTEXT.md")
    try:
        output = safe_project_path(project, output_value, must_exist=False)
    except ContextError:
        source.update(status="invalid", gaps=["business_map_projection_path_invalid"])
        source["query"]["zero_reason"] = "invalid"
        return source, root
    if not output.is_file():
        source.update(status="partial", gaps=["business_map_context_projection_missing"])
        source["query"]["zero_reason"] = "not_indexed"
        return source, root
    try:
        raw = read_bytes(output, limit=2 * 1024 * 1024)
        text = raw.decode("utf-8-sig")
        items, total = _context_lines(text, terms)
    except (OSError, UnicodeError, ContextError) as exc:
        source.update(status="invalid", gaps=[f"business_map_context_invalid:{type(exc).__name__}"])
        source["query"]["zero_reason"] = "invalid"
        return source, root
    passed = code == 0 and result.get("status") == "passed" and result.get("stale") is not True
    freshness = "current" if passed else "stale" if result.get("stale") or result.get("reason") == "stale_source" else "unknown"
    status = "ready" if passed else "stale" if freshness == "stale" else "partial"
    usable = items if passed else []
    limited = usable[:MAX_SOURCE_ITEMS]
    digest = SOURCE_DIGEST_RE.search(text)
    manifest_version = SOURCE_MANIFEST_VERSION_RE.search(text)
    source.update(
        status=status,
        freshness=freshness,
        coverage="core_projection",
        revision=(manifest_version.group(1)[:160] if manifest_version else str(result.get("source_digest") or "")[:160]),
        digest=digest.group(1) if digest else sha256_bytes(raw),
        items=limited,
        gaps=[] if passed else [f"business_map_projection_{result.get('reason') or 'unverified'}"],
        pointers=[safe_text(output.relative_to(project).as_posix(), 240)],
    )
    source["query"].update(
        shown=len(limited), total=total,
        truncated=(total > len(limited)),
        truncation_reasons=(
            ["stale_source"] if not passed and total else
            ["item_limit"] if total > len(limited) else []
        ),
        zero_reason=(None if limited else "stale" if freshness == "stale" else "not_indexed"),
    )
    return source, root


def _knowledge_entry_fields(entry: Mapping[str, Any]) -> list[Any]:
    values: list[Any] = [
        entry.get("topic_id"), entry.get("title"), *(_strings(entry.get("entity"))),
        *(_strings(entry.get("business_map_refs"))),
    ]
    for category in (
        "business_rules", "invariants", "failure_modes", "edge_cases",
        "compatibility", "acceptance_rules",
    ):
        for claim in entry.get(category, []):
            if isinstance(claim, Mapping):
                values.extend((claim.get("claim_id"), claim.get("statement")))
    return values


def _knowledge_candidates(pack: Mapping[str, Any], terms: Sequence[str]) -> tuple[list[dict[str, Any]], int]:
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    entries = pack.get("entries", [])
    if not isinstance(entries, list):
        raise ContextError("Business Knowledge review pack entries must be an array")
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        score = _score(_knowledge_entry_fields(entry), terms)
        if not score:
            continue
        topic_id = str(entry.get("topic_id") or "")
        review_ready = entry.get("review_ready") is True
        for gap in _strings(entry.get("critical_gaps")):
            gap_id = f"{topic_id}:gap:{hashlib.sha256(gap.encode('utf-8')).hexdigest()[:12]}"
            ranked.append((score + 50, gap_id, {
                "id": safe_identifier(gap_id), "kind": "critical_gap", "topic_id": safe_identifier(topic_id),
                "text": safe_text(gap, 280), "refs": [],
            }))
        if not review_ready:
            continue
        for category in (
            "business_rules", "invariants", "failure_modes", "edge_cases",
            "compatibility", "acceptance_rules",
        ):
            values = entry.get(category, [])
            if not isinstance(values, list):
                continue
            for claim in values:
                if not isinstance(claim, Mapping):
                    continue
                if str(claim.get("verification_status") or "") != "verified":
                    continue
                claim_id = str(claim.get("claim_id") or "")
                if not claim_id:
                    continue
                item = {
                    "id": safe_identifier(claim_id),
                    "kind": category,
                    "topic_id": safe_identifier(topic_id),
                    "text": safe_text(claim.get("statement") or "", 280),
                    "authority": safe_text(claim.get("authority") or "advisory", 40),
                    "verification_status": "verified",
                    "refs": _compact_ref_list(claim.get("source_ids")),
                }
                ranked.append((score, claim_id, item))
    unique: dict[str, tuple[int, dict[str, Any]]] = {}
    for score, item_id, item in ranked:
        previous = unique.get(item_id)
        if previous is None or score > previous[0]:
            unique[item_id] = (score, item)
    ordered = sorted(
        ((score, item_id, item) for item_id, (score, item) in unique.items()),
        key=lambda row: (-row[0], row[1]),
    )
    return [item for _score_value, _item_id, item in ordered], len(ordered)


def collect_business_knowledge(
    project: Path,
    terms: Sequence[str],
    explicit_root: str | None,
    business_map_root: Path | None,
) -> dict[str, Any]:
    source = _empty_source("business_knowledge")
    try:
        root = safe_project_path(project, explicit_root or "business-knowledge", must_exist=False)
    except ContextError:
        source.update(status="invalid", gaps=["business_knowledge_path_invalid"])
        source["query"]["zero_reason"] = "invalid"
        return source
    if not root.is_dir():
        source["gaps"] = ["business_knowledge_missing"]
        return source
    manifest_path = root / "manifest.json"
    pack_path = root / "review" / "review-pack.json"
    if not manifest_path.is_file() or not pack_path.is_file():
        source.update(status="partial", gaps=["business_knowledge_review_pack_missing"])
        return source
    try:
        safe_manifest = safe_project_path(project, manifest_path)
        safe_pack = safe_project_path(project, pack_path)
        manifest = read_json(safe_manifest)
        raw = read_bytes(safe_pack)
        pack = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(pack, dict):
            raise ContextError("Business Knowledge review pack must be an object")
        if manifest.get("owner") != "wuyong-business-knowledge":
            raise ContextError("Business Knowledge manifest owner is invalid")
        if pack.get("schema_version") != "wuyong-business-knowledge/v1":
            raise ContextError("Business Knowledge review pack schema is invalid")
        snapshot = pack.get("snapshot") if isinstance(pack.get("snapshot"), Mapping) else {}
        if not SHA256_RE.fullmatch(str(snapshot.get("fact_digest") or "")):
            raise ContextError("Business Knowledge review pack fact digest is invalid")
        items, total = _knowledge_candidates(pack, terms)
    except (OSError, UnicodeError, json.JSONDecodeError, ContextError) as exc:
        source.update(status="invalid", gaps=[f"business_knowledge_invalid:{type(exc).__name__}"])
        source["query"]["zero_reason"] = "invalid"
        return source
    validator = skills_root() / "wuyong-business-knowledge" / "scripts" / "business_knowledge.py"
    validation: dict[str, Any] = {}
    code = 2
    if validator.is_file() and business_map_root is not None:
        try:
            code, validation = _run_json(
                [
                    sys.executable, str(validator), "validate",
                    "--business-map-root", str(business_map_root),
                    "--output-root", str(root), "--format", "json",
                ],
                cwd=project,
            )
        except (OSError, subprocess.TimeoutExpired):
            validation = {}
    validation_status = str(validation.get("status") or "")
    usable = code == 0 and validation_status in {"pass", "partial"}
    status = "ready" if validation_status == "pass" else "partial" if usable else "stale"
    freshness = "current" if usable else "stale"
    limited = items[:MAX_SOURCE_ITEMS] if usable else []
    source.update(
        status=status,
        freshness=freshness,
        coverage="review_pack",
        revision=safe_text(manifest.get("updated_at") or pack.get("snapshot", {}).get("fact_digest") or "", 160),
        digest=sha256_bytes(raw),
        items=limited,
        gaps=(
            [] if validation_status == "pass" else
            ["business_knowledge_coverage_partial"] if usable else
            ["business_knowledge_validation_or_freshness_failed"]
        ),
        pointers=[
            safe_text(safe_pack.relative_to(project).as_posix(), 240),
            safe_text(safe_manifest.relative_to(project).as_posix(), 240),
        ],
    )
    source["query"].update(
        shown=len(limited), total=total,
        truncated=(total > len(limited)),
        truncation_reasons=(
            ["stale_source"] if not usable and total else
            ["item_limit"] if total > len(limited) else []
        ),
        zero_reason=(None if limited else "stale" if not usable else "not_indexed"),
    )
    return source


def _mark_budget_truncation(source: dict[str, Any]) -> None:
    query = source["query"]
    query["shown"] = len(source["items"])
    query["truncated"] = query["total"] > query["shown"]
    if "token_budget" not in query["truncation_reasons"]:
        query["truncation_reasons"].append("token_budget")
        query["truncation_reasons"].sort()
    if query["shown"] == 0 and query["total"]:
        query["zero_reason"] = "truncated"


def fit_budget(pack: dict[str, Any], max_tokens: int) -> dict[str, Any]:
    pack["budget"] = {"max_tokens": max_tokens, "estimated_tokens": 0, "exhausted": False}
    for _ in range(8):
        estimated = estimate_tokens(pack)
        pack["budget"]["estimated_tokens"] = estimated
        if estimate_tokens(pack) == estimated:
            break
    while estimate_tokens(pack) > max_tokens:
        removed = False
        for source in reversed(pack["sources"]):
            if source["items"]:
                source["items"].pop()
                _mark_budget_truncation(source)
                removed = True
                break
        if removed:
            continue
        for source in reversed(pack["sources"]):
            for key in ("blind_spots", "pointers", "gaps"):
                if len(source[key]) > 1:
                    source[key].pop()
                    removed = True
                    break
            if removed:
                break
        if removed:
            continue
        if len(pack["gaps"]) > 1:
            pack["gaps"].pop()
            continue
        raise ContextError(
            f"max token budget {max_tokens} is too small for the mandatory context envelope"
        )
    pack["budget"]["exhausted"] = any(
        source["query"]["truncated"] for source in pack["sources"]
    )
    for _ in range(8):
        estimated = estimate_tokens(pack)
        pack["budget"]["estimated_tokens"] = estimated
        if estimate_tokens(pack) == estimated:
            break
    if pack["budget"]["estimated_tokens"] > max_tokens:
        raise ContextError("context pack token accounting did not converge below budget")
    return pack


def build_pack(
    *,
    project_root: str | Path,
    task: str,
    requested_sources: Sequence[str] = ("auto",),
    selectors: Sequence[str] = (),
    max_tokens: int = DEFAULT_MAX_TOKENS,
    role: str = "main",
    assignment_id: str | None = None,
    agent_identity_ref: str | None = None,
    business_map_root: str | None = None,
    business_knowledge_root: str | None = None,
) -> dict[str, Any]:
    if role not in {"main", "helper"}:
        raise ContextError("role must be main or helper")
    normalized_requested = tuple(item.replace("-", "_") for item in requested_sources)
    if not normalized_requested or any(
        item not in {*SOURCE_KINDS, "auto"} for item in normalized_requested
    ):
        raise ContextError("requested_sources contains an unsupported source")
    if not MIN_MAX_TOKENS <= max_tokens <= MAX_MAX_TOKENS:
        raise ContextError(
            f"max_tokens must be between {MIN_MAX_TOKENS} and {MAX_MAX_TOKENS}"
        )
    project = safe_project_root(project_root)
    if role == "helper":
        if not assignment_id or not SAFE_BINDING_RE.fullmatch(assignment_id):
            raise ContextError("helper context requires a safe assignment_id")
        if not agent_identity_ref or not SAFE_BINDING_RE.fullmatch(agent_identity_ref):
            raise ContextError("helper context requires a safe agent_identity_ref")
        if not selectors:
            raise ContextError("helper context requires at least one assignment selector")
        if not any(item != "auto" for item in requested_sources):
            raise ContextError("helper context requires explicit source selection")
    selection_mode, selected = select_sources(task, requested_sources)
    terms = task_terms("" if role == "helper" else task, selectors)
    sources: list[dict[str, Any]] = []
    resolved_business_map: Path | None = None
    if "code_map" in selected:
        sources.append(collect_code_map(project, terms))
    if "business_map" in selected or "business_knowledge" in selected:
        business_source, resolved_business_map = collect_business_map(
            project, terms, business_map_root
        )
        if "business_map" in selected:
            sources.append(business_source)
    if "business_knowledge" in selected:
        sources.append(
            collect_business_knowledge(
                project, terms, business_knowledge_root, resolved_business_map
            )
        )
    source_gaps = sorted(
        {f"{source['kind']}:{gap}" for source in sources for gap in source["gaps"]}
    )
    shown = sum(source["query"]["shown"] for source in sources)
    if shown:
        context_status = "partial" if any(
            source["status"] != "ready" for source in sources
        ) else "ready"
    else:
        context_status = "none" if not sources or all(
            source["status"] == "missing" for source in sources
        ) else "partial"
    pack = {
        "schema_version": SCHEMA_VERSION,
        "execution_status": "pass",
        "context_status": context_status,
        "non_authoritative_projection": True,
        "task": {
            "instruction_sha256": instruction_digest(task),
            "selection_mode": selection_mode,
            "role": role,
            "selectors": list(terms[:24]),
            "assignment_id": assignment_id if role == "helper" else None,
            "agent_identity_ref": agent_identity_ref if role == "helper" else None,
            "selector_digest": sha256_bytes(stable_json(list(terms)).encode("utf-8")),
        },
        "sources": sources,
        "gaps": source_gaps,
        "side_effects": {
            "writes": False,
            "build": False,
            "refresh": False,
            "research": False,
            "network": False,
            "runtime_artifacts": False,
        },
    }
    return fit_budget(pack, max_tokens)


def blocked_pack(
    *,
    task: str,
    requested_sources: Sequence[str],
    role: str,
    max_tokens: int,
    error_kind: str,
) -> dict[str, Any]:
    """Return a schema-valid failure envelope without disclosing raw errors."""
    safe_budget = max_tokens
    if not MIN_MAX_TOKENS <= safe_budget <= MAX_MAX_TOKENS:
        safe_budget = DEFAULT_MAX_TOKENS if role == "main" else HELPER_MAX_TOKENS
    selection_mode = (
        "explicit"
        if any(item != "auto" for item in requested_sources)
        else "auto"
    )
    value = {
        "schema_version": SCHEMA_VERSION,
        "execution_status": "blocked",
        "context_status": "none",
        "non_authoritative_projection": True,
        "task": {
            "instruction_sha256": instruction_digest(task),
            "selection_mode": selection_mode,
            "role": role,
            "selectors": [],
            "assignment_id": None,
            "agent_identity_ref": None,
            "selector_digest": sha256_bytes(b"[]"),
        },
        "sources": [],
        "gaps": [f"agent_context_blocked:{error_kind}"],
        "side_effects": {
            "writes": False,
            "build": False,
            "refresh": False,
            "research": False,
            "network": False,
            "runtime_artifacts": False,
        },
    }
    return fit_budget(value, safe_budget)


class ContextArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ContextError("invalid_arguments")


def parser() -> argparse.ArgumentParser:
    result = ContextArgumentParser(description=__doc__)
    result.add_argument("--project-root", required=True)
    result.add_argument("--task", required=True)
    result.add_argument(
        "--source",
        action="append",
        choices=("auto", "code-map", "business-map", "business-knowledge"),
        default=[],
    )
    result.add_argument("--selector", action="append", default=[])
    result.add_argument("--role", choices=("main", "helper"), default="main")
    result.add_argument("--max-tokens", type=int)
    result.add_argument("--business-map-root")
    result.add_argument("--business-knowledge-root")
    result.add_argument("--assignment-id")
    result.add_argument("--agent-identity-ref")
    result.add_argument("--format", choices=("json",), default="json")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    raw_argv = list(argv if argv is not None else sys.argv[1:])
    try:
        args = parser().parse_args(raw_argv)
    except (ContextError, argparse.ArgumentError):
        task = ""
        if "--task" in raw_argv and raw_argv.index("--task") + 1 < len(raw_argv):
            task = raw_argv[raw_argv.index("--task") + 1]
        value = blocked_pack(
            task=task,
            requested_sources=("auto",),
            role="main",
            max_tokens=DEFAULT_MAX_TOKENS,
            error_kind="invalid_arguments",
        )
        print(stable_json(value), end="")
        return 2
    max_tokens = args.max_tokens
    if max_tokens is None:
        max_tokens = DEFAULT_MAX_TOKENS if args.role == "main" else HELPER_MAX_TOKENS
    try:
        value = build_pack(
            project_root=args.project_root,
            task=args.task,
            requested_sources=tuple(args.source or ("auto",)),
            selectors=tuple(args.selector),
            max_tokens=max_tokens,
            role=args.role,
            assignment_id=args.assignment_id,
            agent_identity_ref=args.agent_identity_ref,
            business_map_root=args.business_map_root,
            business_knowledge_root=args.business_knowledge_root,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ContextError) as exc:
        value = blocked_pack(
            task=args.task,
            requested_sources=tuple(args.source or ("auto",)),
            role=args.role,
            max_tokens=max_tokens,
            error_kind=type(exc).__name__,
        )
        print(stable_json(value), end="")
        return 2
    print(stable_json(value), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
