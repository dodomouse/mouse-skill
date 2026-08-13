#!/usr/bin/env python3
"""Deterministic synthetic code-map query core for wuyong-code-map V0.2."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any


K_DESC = "说明"
K_EVIDENCE = "证据"
K_NODES = "节点"
K_EDGES = "边"
K_ID = "编号"
K_TYPE = "类型"
K_NAME = "名称"
K_LOCATOR = "路径或定位符"
K_ATTRS = "属性"
K_CONFIDENCE = "置信度"
K_EVIDENCE_ID = "证据编号"
K_COMMIT = "commit编号"
K_UPDATED = "更新时间"
K_FROM = "起点节点"
K_TO = "终点节点"
K_SOURCE = "来源"
K_SUMMARY = "摘要"
REPO_ROOT = Path(__file__).resolve().parents[2]

VALID_CONFIDENCE = {"已验证", "可能", "未验证"}
AI_EVIDENCE_TYPES = {
    "AI 推断",
    "AI推断",
    "AI-only",
    "AI only",
    "ai-only",
    "ai_only",
    "ai inference",
    "ai_inference",
}
RUN_EVIDENCE_TYPES = {"运行 trace", "运行trace", "日志", "测试结果"}
HIGH_RISK_TYPES = {"接口端点", "数据表", "数据列", "SQL 语句", "设备命令", "外部系统", "消息主题"}
BEHAVIOR_TYPES = {"业务行为"}
TEST_TYPES = {"测试用例"}
BLOCKING_EVIDENCE_TYPES = {"源码行号", "静态扫描", "运行 trace", "运行trace", "测试结果", "日志", "人工确认"}
HIGH_RISK_EDGE_TYPES = {
    "调用接口",
    "调用服务",
    "读取数据表",
    "写入数据表",
    "发送设备命令",
    "调用外部系统",
    "发布事件",
    "消费事件",
    "需要权限",
    "受配置控制",
}


class CodeMapError(Exception):
    pass


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def print_json(data: Any) -> None:
    print(dump_json(data))


def load_json_map(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        data = json.loads(read_text_with_tracked_fallback(source))
    except json.JSONDecodeError as exc:
        raise CodeMapError(f"invalid JSON: {source}: {exc}") from exc
    except OSError as exc:
        raise CodeMapError(f"cannot read input: {source}: {exc}") from exc
    if not isinstance(data, dict):
        raise CodeMapError("top-level JSON must be an object")
    return data


def read_text_with_tracked_fallback(source: Path) -> str:
    try:
        return source.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        fallback = read_tracked_text(source)
        if fallback is not None:
            return fallback
        raise


def read_tracked_text(source: Path) -> str | None:
    git = shutil.which("git")
    if git is None:
        return None
    try:
        rel_path = source.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return None
    for spec in (f":{rel_path}", f"HEAD:{rel_path}"):
        try:
            completed = subprocess.run(
                [git, "cat-file", "-p", spec],
                cwd=REPO_ROOT,
                text=True,
                encoding="utf-8",
                errors="strict",
                capture_output=True,
                check=False,
            )
        except UnicodeDecodeError:
            continue
        if completed.returncode == 0:
            return completed.stdout
    return None


def validate_map(data: dict[str, Any]) -> dict[str, Any]:
    problems: list[str] = []
    evidence = data.get(K_EVIDENCE)
    nodes = data.get(K_NODES)
    edges = data.get(K_EDGES)

    if not isinstance(evidence, list):
        problems.append("顶层字段 证据 必须是数组")
        evidence = []
    if not isinstance(nodes, list):
        problems.append("顶层字段 节点 必须是数组")
        nodes = []
    if not isinstance(edges, list):
        problems.append("顶层字段 边 必须是数组")
        edges = []

    evidence_by_id: dict[str, dict[str, Any]] = {}
    evidence_ids: set[str] = set()
    for index, item in enumerate(evidence):
        if not isinstance(item, dict):
            problems.append(f"证据[{index}] 必须是对象")
            continue
        evidence_id = item.get(K_ID)
        if not evidence_id:
            problems.append(f"证据[{index}] 缺少 编号")
            continue
        canonical_id = str(evidence_id)
        if canonical_id in evidence_ids:
            problems.append(f"duplicate evidence id: {canonical_id}")
        evidence_ids.add(canonical_id)
        evidence_by_id[canonical_id] = item

    node_ids: set[str] = set()
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            problems.append(f"节点[{index}] 必须是对象")
            continue
        for field in (K_ID, K_TYPE, K_NAME, K_CONFIDENCE):
            if not node.get(field):
                problems.append(f"节点[{index}] 缺少 {field}")
        node_id = node.get(K_ID)
        if node_id:
            canonical_id = str(node_id)
            if canonical_id in node_ids:
                problems.append(f"duplicate node id: {canonical_id}")
            node_ids.add(canonical_id)
        validate_confidence("节点", index, node, evidence_by_id, problems)

    edge_ids: set[str] = set()
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            problems.append(f"边[{index}] 必须是对象")
            continue
        for field in (K_ID, K_FROM, K_TO, K_TYPE, K_CONFIDENCE):
            if not edge.get(field):
                problems.append(f"边[{index}] 缺少 {field}")
        edge_id = edge.get(K_ID)
        if edge_id:
            canonical_id = str(edge_id)
            if canonical_id in edge_ids:
                problems.append(f"duplicate edge id: {canonical_id}")
            edge_ids.add(canonical_id)
        from_id = edge.get(K_FROM)
        to_id = edge.get(K_TO)
        if from_id and str(from_id) not in node_ids:
            problems.append(f"边[{index}] 起点节点不存在: {from_id}")
        if to_id and str(to_id) not in node_ids:
            problems.append(f"边[{index}] 终点节点不存在: {to_id}")
        validate_confidence("边", index, edge, evidence_by_id, problems)

    return {
        "status": "fail" if problems else "pass",
        "problems": problems,
        "counts": {
            "evidence": len(evidence),
            "nodes": len(nodes),
            "edges": len(edges),
        },
    }


def validate_confidence(
    kind: str,
    index: int,
    item: dict[str, Any],
    evidence_by_id: dict[str, dict[str, Any]],
    problems: list[str],
) -> None:
    confidence = item.get(K_CONFIDENCE)
    evidence_id = item_evidence_id(item)
    if confidence not in VALID_CONFIDENCE:
        problems.append(f"{kind}[{index}] 置信度非法: {confidence}")
    evidence_item = None
    if evidence_id:
        evidence_item = evidence_by_id.get(str(evidence_id))
        if evidence_item is None:
            problems.append(f"{kind}[{index}] 证据编号不存在: {evidence_id}")
    if confidence == "已验证":
        if not evidence_id:
            problems.append(f"{kind}[{index}] 已验证必须有证据编号")
        elif evidence_item and is_ai_evidence_type(evidence_item.get(K_TYPE)):
            problems.append(f"{kind}[{index}] AI 推断不能单独作为已验证")


def load_map_from_sqlite(path: str | Path) -> dict[str, Any]:
    db_path = Path(path)
    if not db_path.is_file():
        raise CodeMapError(f"SQLite file does not exist: {db_path}")
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        with conn:
            evidence = load_raw_json_rows(conn, "evidence")
            nodes = load_raw_json_rows(conn, "nodes")
            edges = load_raw_json_rows(conn, "edges")
    except sqlite3.Error as exc:
        raise CodeMapError(f"cannot read SQLite: {db_path}: {exc}") from exc
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return {K_DESC: f"SQLite code map loaded from {db_path}", K_EVIDENCE: evidence, K_NODES: nodes, K_EDGES: edges}


def load_raw_json_rows(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    try:
        rows = conn.execute(f"select raw_json from {table}").fetchall()
    except sqlite3.Error as exc:
        raise CodeMapError(f"missing or unreadable table: {table}") from exc
    return [json.loads(row["raw_json"]) for row in rows]


def load_map_for_query(args: argparse.Namespace) -> dict[str, Any]:
    if args.input:
        return load_json_map(args.input)
    if args.sqlite:
        return load_map_from_sqlite(args.sqlite)
    raise CodeMapError("must provide --input or --sqlite")


def ensure_valid_or_raise(data: dict[str, Any]) -> None:
    result = validate_map(data)
    if result["status"] != "pass":
        raise CodeMapError("; ".join(result["problems"]))


def command_validate(args: argparse.Namespace) -> int:
    try:
        data = load_json_map(args.input)
        result = validate_map(data)
    except CodeMapError as exc:
        result = {"status": "fail", "problems": [str(exc)], "counts": {"evidence": 0, "nodes": 0, "edges": 0}}
    if args.format == "json":
        print_json(result)
    else:
        print(result["status"])
        for problem in result["problems"]:
            print(f"- {problem}")
    return 0 if result["status"] == "pass" else 1


def command_export_jsonl(args: argparse.Namespace) -> int:
    data = load_json_map(args.input)
    ensure_valid_or_raise(data)
    out_dir = Path(args.out_dir)
    if out_dir.exists() and any(out_dir.iterdir()) and not args.force:
        raise CodeMapError(f"output directory is not empty: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "evidence.jsonl": data.get(K_EVIDENCE, []),
        "nodes.jsonl": data.get(K_NODES, []),
        "edges.jsonl": data.get(K_EDGES, []),
    }
    for name, rows in outputs.items():
        with (out_dir / name).open("w", encoding="utf-8", newline="\n") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
                fh.write("\n")
    print_json({"status": "pass", "out_dir": str(out_dir), "files": sorted(outputs)})
    return 0


def command_build_sqlite(args: argparse.Namespace) -> int:
    data = load_json_map(args.input)
    ensure_valid_or_raise(data)
    sqlite_path = Path(args.sqlite)
    if sqlite_path.exists():
        if not args.force:
            raise CodeMapError(f"SQLite file already exists: {sqlite_path}")
        sqlite_path.unlink()
    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(sqlite_path))
    try:
        with conn:
            create_schema(conn)
            insert_evidence(conn, data.get(K_EVIDENCE, []))
            insert_nodes(conn, data.get(K_NODES, []))
            insert_edges(conn, data.get(K_EDGES, []))
            counts = {
                "evidence": conn.execute("select count(*) from evidence").fetchone()[0],
                "nodes": conn.execute("select count(*) from nodes").fetchone()[0],
                "edges": conn.execute("select count(*) from edges").fetchone()[0],
            }
    finally:
        conn.close()
    expected = {
        "evidence": len(data.get(K_EVIDENCE, [])),
        "nodes": len(data.get(K_NODES, [])),
        "edges": len(data.get(K_EDGES, [])),
    }
    if counts != expected:
        raise CodeMapError(f"SQLite count mismatch: expected={expected}, actual={counts}")
    print_json({"status": "pass", "sqlite": str(sqlite_path), "counts": counts})
    return 0


def create_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        create table evidence (
          id text primary key,
          type text,
          source text,
          summary text,
          raw_json text not null
        )
        """
    )
    conn.execute(
        """
        create table nodes (
          id text primary key,
          type text,
          name text,
          locator text,
          confidence text,
          evidence_id text,
          commit_sha text,
          updated_at text,
          raw_json text not null
        )
        """
    )
    conn.execute(
        """
        create table edges (
          id text primary key,
          from_id text,
          to_id text,
          type text,
          confidence text,
          evidence_id text,
          commit_sha text,
          updated_at text,
          raw_json text not null
        )
        """
    )


def raw_json(item: dict[str, Any]) -> str:
    return json.dumps(item, ensure_ascii=False, sort_keys=True)


def insert_evidence(conn: sqlite3.Connection, evidence: list[dict[str, Any]]) -> None:
    for item in evidence:
        conn.execute(
            "insert into evidence(id, type, source, summary, raw_json) values (?, ?, ?, ?, ?)",
            (item.get(K_ID, ""), item.get(K_TYPE, ""), item.get(K_SOURCE, ""), item.get(K_SUMMARY, ""), raw_json(item)),
        )


def insert_nodes(conn: sqlite3.Connection, nodes: list[dict[str, Any]]) -> None:
    for node in nodes:
        conn.execute(
            """
            insert into nodes(id, type, name, locator, confidence, evidence_id, commit_sha, updated_at, raw_json)
            values (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                node.get(K_ID, ""),
                node.get(K_TYPE, ""),
                node.get(K_NAME, ""),
                node.get(K_LOCATOR, ""),
                node.get(K_CONFIDENCE, ""),
                node.get(K_EVIDENCE_ID, ""),
                node.get(K_COMMIT, ""),
                node.get(K_UPDATED, ""),
                raw_json(node),
            ),
        )


def insert_edges(conn: sqlite3.Connection, edges: list[dict[str, Any]]) -> None:
    for edge in edges:
        conn.execute(
            """
            insert into edges(id, from_id, to_id, type, confidence, evidence_id, commit_sha, updated_at, raw_json)
            values (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                edge.get(K_ID, ""),
                edge.get(K_FROM, ""),
                edge.get(K_TO, ""),
                edge.get(K_TYPE, ""),
                edge.get(K_CONFIDENCE, ""),
                edge.get(K_EVIDENCE_ID, ""),
                edge.get(K_COMMIT, ""),
                edge.get(K_UPDATED, ""),
                raw_json(edge),
            ),
        )


def index_map(data: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    evidence_by_id = {str(item.get(K_ID)): item for item in data.get(K_EVIDENCE, []) if isinstance(item, dict) and item.get(K_ID)}
    nodes_by_id = {str(item.get(K_ID)): item for item in data.get(K_NODES, []) if isinstance(item, dict) and item.get(K_ID)}
    edges = [item for item in data.get(K_EDGES, []) if isinstance(item, dict)]
    return evidence_by_id, nodes_by_id, edges


def item_evidence_id(item: dict[str, Any]) -> str:
    return str(item.get(K_EVIDENCE_ID) or item.get("evidence_id") or item.get("证据id") or "")


def item_ref(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item.get(K_ID, ""),
        "type": item.get(K_TYPE, ""),
        "name": item.get(K_NAME, item.get(K_SUMMARY, "")),
        "evidence_id": item_evidence_id(item),
        "confidence": item.get(K_CONFIDENCE, ""),
    }


def is_ai_evidence_type(value: Any) -> bool:
    normalized = str(value or "").strip()
    return normalized in AI_EVIDENCE_TYPES or normalized.lower() in AI_EVIDENCE_TYPES


def is_important_review_item(item: dict[str, Any]) -> bool:
    item_type = str(item.get(K_TYPE, ""))
    return item_type in HIGH_RISK_TYPES or item_type in BEHAVIOR_TYPES or item_type in HIGH_RISK_EDGE_TYPES


def review_safety_summary(items: list[dict[str, Any]], evidence_by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    important_items = [item for item in items if is_important_review_item(item)]
    missing_evidence_id: list[dict[str, Any]] = []
    missing_evidence_record: list[dict[str, Any]] = []
    ai_only_items: list[dict[str, Any]] = []
    synthetic_only_items: list[dict[str, Any]] = []
    unverified_or_candidate_items: list[dict[str, Any]] = []
    blocking_eligible_items: list[dict[str, Any]] = []

    for item in important_items:
        evidence_id = item_evidence_id(item)
        ref = item_ref(item)
        if not evidence_id:
            missing_evidence_id.append(ref)
            continue
        evidence = evidence_by_id.get(evidence_id)
        if evidence is None:
            missing_evidence_record.append(ref)
            continue
        evidence_type = evidence.get(K_TYPE, "")
        if is_ai_evidence_type(evidence_type):
            ai_only_items.append(ref)
            continue
        if evidence_type == "合成示例":
            synthetic_only_items.append(ref)
            continue
        if item.get(K_CONFIDENCE) != "已验证":
            unverified_or_candidate_items.append(ref)
            continue
        if evidence_type not in BLOCKING_EVIDENCE_TYPES:
            unverified_or_candidate_items.append(ref)
            continue
        blocking_eligible_items.append(ref)

    reasons = [
        "code-map 查询结果只能作为评审输入，不能单独产生阻断级代码评审结论。",
        "阻断级评审仍需要当前源码、调用链、状态链、数据链、保护机制和测试或运行证据。",
    ]
    if missing_evidence_id:
        reasons.append("存在重要项缺少 evidence_id / 证据编号。")
    if missing_evidence_record:
        reasons.append("存在重要项引用了不存在的 evidence_id / 证据编号。")
    if ai_only_items:
        reasons.append("存在仅由 AI 推断支撑的重要项，不能视为已验证。")
    if synthetic_only_items:
        reasons.append("存在 synthetic-only 重要项，不能推广为真实项目阻断事实。")
    if unverified_or_candidate_items:
        reasons.append("存在未验证或候选重要项，只能作为调查线索。")

    return {
        "important_item_count": len(important_items),
        "blocking_review_allowed": False,
        "blocking_review_status": "not_allowed_from_code_map_query_alone",
        "blocking_eligible_item_count": len(blocking_eligible_items),
        "blocking_eligible_items": blocking_eligible_items,
        "missing_evidence_id": missing_evidence_id,
        "missing_evidence_record": missing_evidence_record,
        "ai_only_items": ai_only_items,
        "synthetic_only_items": synthetic_only_items,
        "unverified_or_candidate_items": unverified_or_candidate_items,
        "reasons": reasons,
    }


def command_query_node(args: argparse.Namespace) -> int:
    data = load_map_for_query(args)
    ensure_valid_or_raise(data)
    evidence_by_id, nodes_by_id, edges = index_map(data)
    matched = []
    for node in nodes_by_id.values():
        if args.id and node.get(K_ID) != args.id:
            continue
        if args.name and args.name not in str(node.get(K_NAME, "")):
            continue
        if args.type and node.get(K_TYPE) != args.type:
            continue
        matched.append(node)
    matched_ids = {node.get(K_ID) for node in matched}
    related_edges = [edge for edge in edges if edge.get(K_FROM) in matched_ids or edge.get(K_TO) in matched_ids]
    evidence = collect_evidence(evidence_by_id, matched + related_edges)
    result = {
        "matched_nodes": matched,
        "related_edges": related_edges,
        "evidence": evidence,
        "confidence_summary": confidence_summary(matched + related_edges),
        "review_safety": review_safety_summary(matched + related_edges, evidence_by_id),
    }
    if args.format == "json":
        print_json(result)
    else:
        print_query_node_markdown(result)
    return 0


def collect_evidence(evidence_by_id: dict[str, dict[str, Any]], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    collected: list[dict[str, Any]] = []
    for item in items:
        evidence_id = item_evidence_id(item)
        if evidence_id and evidence_id not in seen and str(evidence_id) in evidence_by_id:
            seen.add(str(evidence_id))
            collected.append(evidence_by_id[str(evidence_id)])
    return collected


def confidence_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    raw_counts = Counter(str(item.get(K_CONFIDENCE, "未验证")) for item in items)
    effective_counts: Counter[str] = Counter()
    missing_evidence = 0
    for item in items:
        confidence = item.get(K_CONFIDENCE)
        if confidence == "已验证" and not item_evidence_id(item):
            effective_counts["未验证"] += 1
            missing_evidence += 1
        elif confidence in VALID_CONFIDENCE:
            effective_counts[confidence] += 1
        else:
            effective_counts["未验证"] += 1
    return {
        "raw": {key: raw_counts.get(key, 0) for key in sorted(VALID_CONFIDENCE)},
        "effective": {key: effective_counts.get(key, 0) for key in sorted(VALID_CONFIDENCE)},
        "missing_evidence_id": missing_evidence,
    }


def command_impact(args: argparse.Namespace) -> int:
    if args.depth < 0:
        raise CodeMapError("--depth must be >= 0")
    data = load_map_for_query(args)
    ensure_valid_or_raise(data)
    evidence_by_id, nodes_by_id, edges = index_map(data)
    start = nodes_by_id.get(args.node_id)
    upstream_entries = traverse(nodes_by_id, edges, args.node_id, "upstream", args.depth) if args.direction in {"upstream", "both"} else []
    downstream_entries = traverse(nodes_by_id, edges, args.node_id, "downstream", args.depth) if args.direction in {"downstream", "both"} else []
    involved_items = ([start] if start else []) + [entry["边"] for entry in upstream_entries + downstream_entries] + [entry["节点"] for entry in upstream_entries + downstream_entries]
    involved_items = [item for item in involved_items if item]
    involved_nodes = dedupe_by_id([entry["节点"] for entry in upstream_entries + downstream_entries] + ([start] if start else []))
    result = {
        "查询": {"node_id": args.node_id, "direction": args.direction, "depth": args.depth},
        "匹配节点": [start] if start else [],
        "上游影响": upstream_entries,
        "下游影响": downstream_entries,
        "业务行为影响": [node for node in involved_nodes if node.get(K_TYPE) in BEHAVIOR_TYPES],
        "接口数据库设备外部系统影响": [node for node in involved_nodes if node.get(K_TYPE) in HIGH_RISK_TYPES],
        "测试覆盖": [node for node in involved_nodes if node.get(K_TYPE) in TEST_TYPES],
        "架构边界风险": [],
        "证据": collect_evidence(evidence_by_id, involved_items),
        "置信度": confidence_summary(involved_items),
        "评审安全": review_safety_summary(involved_items, evidence_by_id),
        "下一步": build_next_steps(involved_items, start is not None),
    }
    if args.format == "json":
        print_json(result)
    else:
        print_impact_markdown(result)
    return 0


def traverse(
    nodes_by_id: dict[str, dict[str, Any]],
    edges: list[dict[str, Any]],
    start_id: str,
    direction: str,
    depth: int,
) -> list[dict[str, Any]]:
    if start_id not in nodes_by_id:
        return []
    if depth == 0:
        return []
    by_from: dict[str, list[dict[str, Any]]] = {}
    by_to: dict[str, list[dict[str, Any]]] = {}
    for edge in edges:
        by_from.setdefault(str(edge.get(K_FROM, "")), []).append(edge)
        by_to.setdefault(str(edge.get(K_TO, "")), []).append(edge)

    queue: deque[tuple[str, int]] = deque([(start_id, 0)])
    seen_nodes = {start_id}
    seen_entries: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    while queue:
        current_id, current_depth = queue.popleft()
        if current_depth >= depth:
            continue
        candidates = by_from.get(current_id, []) if direction == "downstream" else by_to.get(current_id, [])
        for edge in candidates:
            next_id = str(edge.get(K_TO if direction == "downstream" else K_FROM, ""))
            next_node = nodes_by_id.get(next_id)
            if not next_node:
                continue
            key = (str(edge.get(K_ID, "")), next_id)
            if key not in seen_entries:
                seen_entries.add(key)
                result.append({"深度": current_depth + 1, "边": edge, "节点": next_node})
            if next_id not in seen_nodes:
                seen_nodes.add(next_id)
                queue.append((next_id, current_depth + 1))
    return result


def dedupe_by_id(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        item_id = item.get(K_ID)
        if item_id and item_id not in seen:
            seen.add(str(item_id))
            result.append(item)
    return result


def build_next_steps(items: list[dict[str, Any]], found_start: bool) -> list[str]:
    steps: list[str] = []
    if not found_start:
        steps.append("未找到匹配节点，请确认节点编号。")
    if any(item.get(K_CONFIDENCE) == "已验证" and not item_evidence_id(item) for item in items):
        steps.append("存在缺少证据编号的已验证项，需要补充证据后再用于评审结论。")
    steps.append("V0.2 只输出影响面和需要验证的事项，不输出阻断级代码评审结论。")
    return steps


def print_query_node_markdown(result: dict[str, Any]) -> None:
    print("# 节点查询报告\n")
    print("## 匹配节点")
    print_item_list(result["matched_nodes"])
    print("\n## 相关边")
    print_item_list(result["related_edges"])
    print("\n## 证据")
    print_item_list(result["evidence"])
    print("\n## 置信度")
    print(f"```json\n{dump_json(result['confidence_summary'])}\n```")
    print("\n## 评审安全")
    print(f"```json\n{dump_json(result['review_safety'])}\n```")


def print_impact_markdown(result: dict[str, Any]) -> None:
    print("# 影响查询报告\n")
    for title, key in [
        ("查询", "查询"),
        ("匹配节点", "匹配节点"),
        ("上游影响", "上游影响"),
        ("下游影响", "下游影响"),
        ("业务行为影响", "业务行为影响"),
        ("接口 / 数据库 / 设备 / 外部系统影响", "接口数据库设备外部系统影响"),
        ("测试覆盖", "测试覆盖"),
        ("架构边界风险", "架构边界风险"),
        ("证据", "证据"),
        ("置信度", "置信度"),
        ("评审安全", "评审安全"),
        ("下一步", "下一步"),
    ]:
        print(f"## {title}")
        value = result[key]
        if key in {"查询", "置信度", "评审安全"}:
            print(f"```json\n{dump_json(value)}\n```")
        elif key in {"上游影响", "下游影响"}:
            print_impact_entries(value)
        elif key == "下一步":
            print_string_list(value)
        else:
            print_item_list(value)
        print()


def print_impact_entries(entries: list[dict[str, Any]]) -> None:
    if not entries:
        print("无")
        return
    for entry in entries:
        node = entry["节点"]
        edge = entry["边"]
        print(f"- 深度 {entry['深度']}: {node.get(K_ID)} ({node.get(K_TYPE)})，经由 {edge.get(K_ID)} / {edge.get(K_TYPE)}")


def print_item_list(items: list[dict[str, Any]]) -> None:
    if not items:
        print("无")
        return
    for item in items:
        item_id = item.get(K_ID, "")
        item_type = item.get(K_TYPE, "")
        item_name = item.get(K_NAME, item.get(K_SUMMARY, ""))
        confidence = item.get(K_CONFIDENCE, "")
        suffix = f"，置信度={confidence}" if confidence else ""
        print(f"- {item_id} ({item_type}) {item_name}{suffix}")


def print_string_list(items: list[str]) -> None:
    if not items:
        print("无")
        return
    for item in items:
        print(f"- {item}")


def command_behavior(args: argparse.Namespace) -> int:
    data = load_map_for_query(args)
    ensure_valid_or_raise(data)
    evidence_by_id, nodes_by_id, edges = index_map(data)
    behavior_nodes = [
        node for node in nodes_by_id.values()
        if node.get(K_TYPE) == "业务行为" and args.name in str(node.get(K_NAME, ""))
    ]
    selected = behavior_nodes[0] if behavior_nodes else None
    entries = traverse(nodes_by_id, edges, selected.get(K_ID), "downstream", args.depth) if selected else []
    downstream_nodes = dedupe_by_id([entry["节点"] for entry in entries])
    involved_items = ([selected] if selected else []) + downstream_nodes + [entry["边"] for entry in entries]
    involved_items = [item for item in involved_items if item]
    categories = behavior_categories(selected, downstream_nodes, evidence_by_id, involved_items)
    if args.format == "json":
        print_json(categories)
    else:
        print_behavior_markdown(categories)
    return 0


def command_search(args: argparse.Namespace) -> int:
    data = load_map_for_query(args)
    ensure_valid_or_raise(data)
    evidence_by_id, nodes_by_id, edges = index_map(data)
    query = str(args.query or "").lower()
    matched_nodes = [
        node
        for node in nodes_by_id.values()
        if (
            query in str(node.get(K_ID, "")).lower()
            or query in str(node.get(K_NAME, "")).lower()
            or query in str(node.get(K_TYPE, "")).lower()
            or query in str(node.get(K_LOCATOR, "")).lower()
        )
        and (not args.type or node.get(K_TYPE) == args.type)
        and (not args.confidence or node.get(K_CONFIDENCE) == args.confidence)
    ]
    matched_nodes = matched_nodes[: args.limit]
    matched_ids = {node.get(K_ID) for node in matched_nodes}
    related_edges = [edge for edge in edges if edge.get(K_FROM) in matched_ids or edge.get(K_TO) in matched_ids]
    result = {
        "query": args.query,
        "matched_nodes": matched_nodes,
        "related_edges": related_edges,
        "evidence": collect_evidence(evidence_by_id, matched_nodes + related_edges),
        "confidence_summary": confidence_summary(matched_nodes + related_edges),
        "review_safety": review_safety_summary(matched_nodes + related_edges, evidence_by_id),
    }
    if args.format == "json":
        print_json(result)
    else:
        print_query_node_markdown(result)
    return 0


def command_directional(args: argparse.Namespace, direction: str) -> int:
    data = load_map_for_query(args)
    ensure_valid_or_raise(data)
    evidence_by_id, nodes_by_id, edges = index_map(data)
    start = nodes_by_id.get(args.node_id)
    entries = traverse(nodes_by_id, edges, args.node_id, direction, args.depth)
    involved_items = ([start] if start else []) + [entry["边"] for entry in entries] + [entry["节点"] for entry in entries]
    involved_items = [item for item in involved_items if item]
    result = {
        "query": {"node_id": args.node_id, "direction": direction, "depth": args.depth},
        "matched_node": start,
        "entries": entries,
        "evidence": collect_evidence(evidence_by_id, involved_items),
        "confidence_summary": confidence_summary(involved_items),
        "review_safety": review_safety_summary(involved_items, evidence_by_id),
        "notes": ["方向查询只解释显式输入图谱，不说明无风险。"],
    }
    if args.format == "json":
        print_json(result)
    else:
        print_impact_entries(entries)
    return 0


def command_upstream(args: argparse.Namespace) -> int:
    return command_directional(args, "upstream")


def command_downstream(args: argparse.Namespace) -> int:
    return command_directional(args, "downstream")


def command_tests(args: argparse.Namespace) -> int:
    data = load_map_for_query(args)
    ensure_valid_or_raise(data)
    evidence_by_id, nodes_by_id, edges = index_map(data)
    if args.node_id:
        upstream_entries = traverse(nodes_by_id, edges, args.node_id, "upstream", args.depth)
        downstream_entries = traverse(nodes_by_id, edges, args.node_id, "downstream", args.depth)
        involved_nodes = dedupe_by_id([entry["节点"] for entry in upstream_entries + downstream_entries])
        involved_edges = [entry["边"] for entry in upstream_entries + downstream_entries]
        tests = [node for node in involved_nodes if node.get(K_TYPE) in TEST_TYPES]
        coverage_edges = [edge for edge in involved_edges if edge.get(K_TYPE) == "被测试覆盖"]
        start = nodes_by_id.get(args.node_id)
        involved_items = ([start] if start else []) + tests + coverage_edges
    else:
        tests = [node for node in nodes_by_id.values() if node.get(K_TYPE) in TEST_TYPES]
        coverage_edges = [edge for edge in edges if edge.get(K_TYPE) == "被测试覆盖"]
        involved_items = tests + coverage_edges
    result = {
        "query": {"node_id": args.node_id or "", "depth": args.depth},
        "tests": tests,
        "coverage_edges": coverage_edges,
        "evidence": collect_evidence(evidence_by_id, involved_items),
        "confidence_summary": confidence_summary(involved_items),
        "notes": ["被测试覆盖 边可能只是候选，不能声明真实测试覆盖或风险已消除。"],
    }
    if args.format == "json":
        print_json(result)
    else:
        print_item_list(tests)
    return 0


def command_gaps(args: argparse.Namespace) -> int:
    data = load_map_for_query(args)
    validation = validate_map(data)
    evidence_by_id, nodes_by_id, edges = index_map(data)
    all_items = list(nodes_by_id.values()) + edges
    missing_evidence = [item_ref(item) for item in all_items if not item_evidence_id(item)]
    unknown_evidence = [
        item_ref(item)
        for item in all_items
        if item_evidence_id(item) and item_evidence_id(item) not in evidence_by_id
    ]
    ai_verified = []
    for item in all_items:
        evidence = evidence_by_id.get(item_evidence_id(item), {})
        if item.get(K_CONFIDENCE) == "已验证" and is_ai_evidence_type(evidence.get(K_TYPE)):
            ai_verified.append(item_ref(item))
    unverified_important = [item_ref(item) for item in all_items if is_important_review_item(item) and item.get(K_CONFIDENCE) != "已验证"]
    tests = [node for node in nodes_by_id.values() if node.get(K_TYPE) in TEST_TYPES]
    coverage_edges = [edge for edge in edges if edge.get(K_TYPE) == "被测试覆盖"]
    gaps = []
    if validation.get("problems"):
        gaps.append({"type": "schema", "items": validation.get("problems", [])})
    if missing_evidence:
        gaps.append({"type": "missing_evidence_id", "items": missing_evidence})
    if unknown_evidence:
        gaps.append({"type": "unknown_evidence_id", "items": unknown_evidence})
    if ai_verified:
        gaps.append({"type": "ai_only_marked_verified", "items": ai_verified})
    if unverified_important:
        gaps.append({"type": "unverified_important_items", "items": unverified_important})
    if not tests or not coverage_edges:
        gaps.append({"type": "test_coverage_gap", "items": ["缺少测试节点或被测试覆盖边；不能声明测试覆盖充分。"]})
    result = {
        "status": "pass" if not gaps else "partial",
        "validation_status": validation.get("status"),
        "gaps": gaps,
        "review_safety": review_safety_summary(all_items, evidence_by_id),
        "notes": ["gaps 查询只列出缺口，不代表没有列出的区域无风险。"],
    }
    if args.format == "json":
        print_json(result)
    else:
        for gap in gaps:
            print(f"- {gap['type']}: {len(gap['items'])}")
    return 0


def behavior_categories(
    selected: dict[str, Any] | None,
    nodes: list[dict[str, Any]],
    evidence_by_id: dict[str, dict[str, Any]],
    involved_items: list[dict[str, Any]],
) -> dict[str, Any]:
    by_type: dict[str, list[dict[str, Any]]] = {}
    for node in nodes:
        by_type.setdefault(str(node.get(K_TYPE, "")), []).append(node)
    evidence = collect_evidence(evidence_by_id, involved_items)
    has_run_evidence = any(item.get(K_TYPE) in RUN_EVIDENCE_TYPES for item in evidence)
    gaps: list[str] = []
    if not selected:
        gaps.append("未找到业务行为节点。")
    if selected and not by_type.get("接口端点"):
        gaps.append("未提供接口端点链路。")
    if selected and not by_type.get("服务方法") and not by_type.get("后端处理器"):
        gaps.append("未提供后端处理链路。")
    if selected and not has_run_evidence:
        gaps.append("未提供运行证据。")
    return {
        "行为": [selected] if selected else [],
        "用户目标": selected.get(K_ATTRS, {}).get("用户目标", "") if selected else "",
        "入口": by_type.get("界面控件", []) + by_type.get("接口端点", []) + by_type.get("定时任务", []) + by_type.get("消息主题", []),
        "界面控件": by_type.get("界面控件", []),
        "前端流程": by_type.get("前端路由", []) + by_type.get("界面控件", []),
        "接口流程": by_type.get("接口端点", []),
        "后端流程": by_type.get("后端处理器", []) + by_type.get("服务方法", []),
        "数据库影响": by_type.get("数据表", []) + by_type.get("数据列", []) + by_type.get("SQL 语句", []),
        "设备 / 外部系统影响": by_type.get("设备命令", []) + by_type.get("外部系统", []),
        "权限 / 配置": by_type.get("权限", []) + by_type.get("配置项", []),
        "测试": by_type.get("测试用例", []),
        "运行证据": "已提供运行证据" if has_run_evidence else "未提供运行证据",
        "缺口": gaps,
        "置信度": confidence_summary(involved_items),
        "评审安全": review_safety_summary(involved_items, evidence_by_id),
        "证据": evidence,
        "说明": "V0.6 查询内核只解释 synthetic 或显式输入代码地图，不把合成示例、候选图谱或 AI-only 输入推广成真实项目事实。",
    }


def print_behavior_markdown(result: dict[str, Any]) -> None:
    print("# 业务行为地图\n")
    for title in [
        "行为",
        "用户目标",
        "入口",
        "界面控件",
        "前端流程",
        "接口流程",
        "后端流程",
        "数据库影响",
        "设备 / 外部系统影响",
        "权限 / 配置",
        "测试",
        "运行证据",
        "缺口",
        "置信度",
        "评审安全",
    ]:
        print(f"## {title}")
        value = result[title]
        if title in {"置信度", "评审安全"}:
            print(f"```json\n{dump_json(value)}\n```")
        elif isinstance(value, list) and (not value or isinstance(value[0], dict)):
            print_item_list(value)
        elif isinstance(value, list):
            print_string_list(value)
        else:
            print(value if value else "无")
        print()


def add_common_input_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", help="输入的代码地图 JSON")
    group.add_argument("--sqlite", help="输入的代码地图 SQLite")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="wuyong-code-map V0.6 explicit code-map query core")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate")
    validate.add_argument("--input", required=True)
    validate.add_argument("--format", choices=["json", "text"], default="text")
    validate.set_defaults(func=command_validate)

    export_jsonl = subparsers.add_parser("export-jsonl")
    export_jsonl.add_argument("--input", required=True)
    export_jsonl.add_argument("--out-dir", required=True)
    export_jsonl.add_argument("--force", action="store_true")
    export_jsonl.set_defaults(func=command_export_jsonl)

    build_sqlite = subparsers.add_parser("build-sqlite")
    build_sqlite.add_argument("--input", required=True)
    build_sqlite.add_argument("--sqlite", required=True)
    build_sqlite.add_argument("--force", action="store_true")
    build_sqlite.set_defaults(func=command_build_sqlite)

    query_node = subparsers.add_parser("query-node")
    add_common_input_args(query_node)
    query_node.add_argument("--id")
    query_node.add_argument("--name")
    query_node.add_argument("--type")
    query_node.add_argument("--format", choices=["json", "markdown"], default="json")
    query_node.set_defaults(func=command_query_node)

    impact = subparsers.add_parser("impact")
    add_common_input_args(impact)
    impact.add_argument("--node-id", required=True)
    impact.add_argument("--direction", choices=["upstream", "downstream", "both"], default="both")
    impact.add_argument("--depth", type=int, default=2)
    impact.add_argument("--format", choices=["json", "markdown"], default="json")
    impact.set_defaults(func=command_impact)

    behavior = subparsers.add_parser("behavior")
    add_common_input_args(behavior)
    behavior.add_argument("--name", required=True)
    behavior.add_argument("--depth", type=int, default=10)
    behavior.add_argument("--format", choices=["json", "markdown"], default="json")
    behavior.set_defaults(func=command_behavior)

    search = subparsers.add_parser("search")
    add_common_input_args(search)
    search.add_argument("--query", required=True)
    search.add_argument("--type")
    search.add_argument("--confidence", choices=sorted(VALID_CONFIDENCE))
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--format", choices=["json", "markdown"], default="json")
    search.set_defaults(func=command_search)

    upstream = subparsers.add_parser("upstream")
    add_common_input_args(upstream)
    upstream.add_argument("--node-id", required=True)
    upstream.add_argument("--depth", type=int, default=2)
    upstream.add_argument("--format", choices=["json", "markdown"], default="json")
    upstream.set_defaults(func=command_upstream)

    downstream = subparsers.add_parser("downstream")
    add_common_input_args(downstream)
    downstream.add_argument("--node-id", required=True)
    downstream.add_argument("--depth", type=int, default=2)
    downstream.add_argument("--format", choices=["json", "markdown"], default="json")
    downstream.set_defaults(func=command_downstream)

    tests = subparsers.add_parser("tests")
    add_common_input_args(tests)
    tests.add_argument("--node-id")
    tests.add_argument("--depth", type=int, default=3)
    tests.add_argument("--format", choices=["json", "markdown"], default="json")
    tests.set_defaults(func=command_tests)

    gaps = subparsers.add_parser("gaps")
    add_common_input_args(gaps)
    gaps.add_argument("--format", choices=["json", "markdown"], default="json")
    gaps.set_defaults(func=command_gaps)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except CodeMapError as exc:
        print_json({"status": "fail", "problems": [str(exc)]})
        return 1
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
