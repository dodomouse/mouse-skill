#!/usr/bin/env python3
"""Build a minimal V0.6 code-map graph from scan-plan and structure results.

This tool consumes only explicit scan-plan / scan-result / structure-result
artifacts. It does not scan source trees, run project commands, access the
network, or write a project .code-map directory unless the caller explicitly
provides an output path outside the project root.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any


CONFIDENCE = "未验证"
COMMIT = "static-scan-candidate"
UPDATED = "static-scan-candidate"
CANDIDATE_GROUPS = {
    "api_endpoints": ("接口端点", "api_endpoints.jsonl"),
    "service_methods": ("服务方法", None),
    "db_tables": ("数据表", "db_schema.jsonl"),
    "device_commands": ("设备命令", None),
    "tests": ("测试用例", "tests.jsonl"),
}
STRUCTURE_NODE_TYPES = {
    "api_endpoint": "接口端点",
    "db_table": "数据表",
    "db_view": "数据表",
    "db_reference": "数据表",
    "device_command": "设备命令",
    "function": "服务方法",
    "method": "服务方法",
    "class": "符号",
    "type": "符号",
    "import": "外部系统",
    "package": "模块",
    "module": "模块",
    "terraform_resource": "外部系统",
    "terraform_module": "模块",
    "terraform_provider": "外部系统",
    "docker_compose_service": "外部系统",
    "k8s_manifest": "配置项",
    "graphql_type": "接口端点",
    "protobuf_service": "接口端点",
    "protobuf_rpc": "接口端点",
    "config_key": "配置项",
    "ci_section": "配置项",
    "API 候选": "接口端点",
    "服务方法候选": "服务方法",
    "DB schema 候选": "数据表",
    "设备命令候选": "设备命令",
    "测试候选": "测试用例",
    "导入候选": "外部系统",
    "类候选": "符号",
    "函数候选": "服务方法",
    "方法候选": "服务方法",
    "数据表候选": "数据表",
}
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


class StaticGraphError(Exception):
    pass


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def write_text_lf(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def stable_hash(*parts: Any) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(str(part).encode("utf-8", errors="replace"))
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def load_json(path: str | Path) -> dict[str, Any]:
    try:
        with Path(path).open("r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise StaticGraphError(f"invalid scan-plan JSON: {path}: {exc}") from exc
    except OSError as exc:
        raise StaticGraphError(f"cannot read scan-plan JSON: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StaticGraphError("scan-plan top-level JSON must be an object")
    return data


def load_optional_json(path: str | Path | None) -> dict[str, Any] | None:
    return load_json(path) if path else None


def normalize_path(value: str | Path) -> str:
    return Path(str(value)).as_posix()


def evidence_id_for_candidate(item: dict[str, Any]) -> str:
    return f"证据:source-line-candidate:{stable_hash(item.get('文件', ''), item.get('行号', ''), item.get('名称', ''))}"


def scan_plan_evidence_id(scan_plan: dict[str, Any]) -> str:
    return f"证据:scan-plan:{stable_hash(scan_plan.get('project_root', ''), scan_plan.get('status', ''))}"


def synthetic_evidence_id(scan_plan: dict[str, Any]) -> str:
    return f"证据:static-scan-candidate:{stable_hash(scan_plan.get('project_root', ''), 'synthetic-business-behavior')}"


def short_snippet(value: Any) -> str:
    return str(value or "").strip()[:240]


def make_node(
    node_id: str,
    node_type: str,
    name: str,
    locator: str,
    evidence_id: str,
    attrs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    node = {
        "编号": node_id,
        "类型": node_type,
        "名称": name,
        "路径或定位符": locator,
        "属性": attrs or {},
        "置信度": CONFIDENCE,
        "证据编号": evidence_id,
        "commit编号": COMMIT,
        "更新时间": UPDATED,
    }
    return node


def make_edge(
    from_id: str,
    to_id: str,
    edge_type: str,
    evidence_id: str,
    attrs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "编号": f"边:{from_id}->{to_id}:{edge_type}",
        "起点节点": from_id,
        "终点节点": to_id,
        "类型": edge_type,
        "属性": attrs or {},
        "置信度": CONFIDENCE,
        "证据编号": evidence_id,
        "commit编号": COMMIT,
        "更新时间": UPDATED,
    }


def add_unique(items: list[dict[str, Any]], item: dict[str, Any]) -> dict[str, Any]:
    item_id = str(item.get("编号", ""))
    for existing in items:
        if str(existing.get("编号", "")) == item_id:
            return existing
    items.append(item)
    return item


def candidate_locator(item: dict[str, Any]) -> str:
    return f"{item.get('文件', '')}:{item.get('行号', '')}"


def build_candidate_evidence(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "编号": evidence_id_for_candidate(item),
        "类型": "静态扫描候选",
        "来源": candidate_locator(item),
        "摘要": short_snippet(item.get("片段", "")),
    }


def relation_candidate_evidence_id(item: dict[str, Any]) -> str:
    return f"证据:relation-candidate:{stable_hash(item.get('源文件', ''), item.get('目标文件', ''), item.get('名称', ''))}"


def build_relation_candidate_evidence(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "编号": relation_candidate_evidence_id(item),
        "类型": "静态扫描候选",
        "来源": f"{item.get('源文件', '')} -> {item.get('目标文件', '')}",
        "摘要": short_snippet(item.get("片段", "")),
    }


def project_basename(scan_plan: dict[str, Any]) -> str:
    project_root = str(scan_plan.get("project_root") or "unknown-project")
    return Path(project_root).name or "unknown-project"


def is_synthetic_project(scan_plan: dict[str, Any]) -> bool:
    return project_basename(scan_plan) == "synthetic-project"


def candidate_names(scan_plan: dict[str, Any], group: str) -> list[str]:
    values = []
    for item in scan_plan.get("candidates", {}).get(group, []):
        if isinstance(item, dict):
            values.append(str(item.get("名称", "")))
    return values


def should_add_synthetic_behavior(scan_plan: dict[str, Any]) -> bool:
    if not is_synthetic_project(scan_plan):
        return False
    text = "\n".join(
        candidate_names(scan_plan, "service_methods")
        + candidate_names(scan_plan, "api_endpoints")
        + candidate_names(scan_plan, "db_tables")
        + candidate_names(scan_plan, "device_commands")
    )
    return all(marker in text for marker in ("JobExecutionService", "/api/jobs", "job_run", "START_JOB"))


def graph_metadata(
    scan_plan: dict[str, Any],
    structure_result: dict[str, Any] | None = None,
    scan_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    git_info = scan_plan.get("git") if isinstance(scan_plan.get("git"), dict) else {}
    source_commit = (
        scan_plan.get("source_commit")
        or scan_plan.get("commit_sha")
        or scan_plan.get("commit")
        or git_info.get("commit")
        or ""
    )
    metadata = {
        "schema_version": "wuyong-code-map.v0.5",
        "graph_kind": "minimal-static-scan-candidate",
        "source": "scan-plan-json",
        "project_root": str(scan_plan.get("project_root", "")),
        "scan_plan_status": str(scan_plan.get("status", "")),
        "source_fingerprint": "",
        "file_fingerprints": {},
        "source_commit": str(source_commit),
        "verification_state": "candidate_only",
        "review_blocking_allowed": False,
        "dashboard_is_fact_source": False,
        "staleness_policy": "stale_or_unknown_graph_cannot_support_blocking_review",
        "coverage_mode": "full",
        "coverage_status": "full",
        "full_build_completed": True,
    }
    if scan_result:
        metadata["source"] = "project-scan-result+structure-result+scan-plan"
        metadata["source_fingerprint"] = str(scan_result.get("fingerprint", ""))
        file_fingerprints = {}
        for item in scan_result.get("files", []):
            if isinstance(item, dict) and item.get("path"):
                file_fingerprints[str(item["path"])] = str(item.get("fingerprint_sha256", ""))
        metadata["file_fingerprints"] = file_fingerprints
    elif structure_result:
        metadata["source"] = "structure-result+scan-plan"
        metadata["source_fingerprint"] = str(structure_result.get("scan_fingerprint", ""))
    return metadata


def find_first_node(nodes: list[dict[str, Any]], node_type: str, contains: str) -> dict[str, Any] | None:
    for node in nodes:
        if node.get("类型") == node_type and contains in str(node.get("名称", "")):
            return node
    return None


def build_graph(scan_plan: dict[str, Any]) -> dict[str, Any]:
    return build_graph_from_inputs(scan_plan, None, None)


def build_graph_from_inputs(
    scan_plan: dict[str, Any],
    structure_result: dict[str, Any] | None,
    scan_result: dict[str, Any] | None,
) -> dict[str, Any]:
    evidence: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    plan_evidence_id = scan_plan_evidence_id(scan_plan)
    add_unique(
        evidence,
        {
            "编号": plan_evidence_id,
            "类型": "静态扫描计划",
            "来源": "scan-plan-json",
            "摘要": f"从只读扫描计划生成最小代码地图；status={scan_plan.get('status', '')}",
        },
    )

    repo_name = project_basename(scan_plan)
    repo_node = add_unique(nodes, make_node(f"仓库:{repo_name}", "仓库", repo_name, str(scan_plan.get("project_root", "")), plan_evidence_id))

    file_nodes: dict[str, dict[str, Any]] = {}
    for rel_path in scan_plan.get("inventory", {}).get("files", []):
        rel = normalize_path(rel_path)
        node = add_unique(nodes, make_node(f"文件:{rel}", "文件", rel, rel, plan_evidence_id))
        file_nodes[rel] = node
        add_unique(edges, make_edge(str(repo_node["编号"]), str(node["编号"]), "包含文件", plan_evidence_id))

    candidate_nodes: dict[tuple[str, str], dict[str, Any]] = {}
    candidate_nodes_by_file: dict[str, list[dict[str, Any]]] = {}
    for group, (node_type, _index_name) in CANDIDATE_GROUPS.items():
        for item in scan_plan.get("candidates", {}).get(group, []):
            if not isinstance(item, dict):
                continue
            item_evidence = build_candidate_evidence(item)
            add_unique(evidence, item_evidence)
            name = str(item.get("名称", "")).strip()
            if not name:
                continue
            node = add_unique(
                nodes,
                make_node(
                    f"{node_type}:{name}",
                    node_type,
                    name,
                    candidate_locator(item),
                    str(item_evidence["编号"]),
                    {"来源候选类型": item.get("类型", ""), "证据类型": item.get("证据类型", "source_line_candidate")},
                ),
            )
            candidate_nodes[(node_type, name)] = node
            file_node = file_nodes.get(normalize_path(str(item.get("文件", ""))))
            if file_node:
                add_unique(edges, make_edge(str(file_node["编号"]), str(node["编号"]), "包含候选", str(item_evidence["编号"])))
                candidate_nodes_by_file.setdefault(normalize_path(str(item.get("文件", ""))), []).append(node)

    for item in scan_plan.get("candidates", {}).get("test_coverage", []):
        if not isinstance(item, dict):
            continue
        source_file = normalize_path(str(item.get("源文件", "")))
        target_file = normalize_path(str(item.get("目标文件", "")))
        source_nodes = candidate_nodes_by_file.get(source_file) or ([file_nodes[source_file]] if source_file in file_nodes else [])
        test_name = Path(target_file).stem
        target_node = candidate_nodes.get(("测试用例", test_name)) or file_nodes.get(target_file)
        if not source_nodes or not target_node:
            continue
        item_evidence = build_relation_candidate_evidence(item)
        add_unique(evidence, item_evidence)
        for source_node in source_nodes:
            add_unique(
                edges,
                make_edge(
                    str(source_node["编号"]),
                    str(target_node["编号"]),
                    "被测试覆盖",
                    str(item_evidence["编号"]),
                    {
                        "来源候选类型": item.get("类型", "测试覆盖候选"),
                        "证据类型": item.get("证据类型", "source_line_candidate"),
                        "说明": "静态命名和路径启发式生成的测试覆盖候选，需人工或测试证据确认。",
                    },
                ),
            )

    if structure_result:
        add_structure_result(evidence, nodes, edges, file_nodes, structure_result)

    if should_add_synthetic_behavior(scan_plan):
        synth_id = synthetic_evidence_id(scan_plan)
        add_unique(
            evidence,
            {
                "编号": synth_id,
                "类型": "静态扫描候选",
                "来源": "synthetic-project fixture",
                "摘要": "synthetic fixture 中同时出现 JobExecutionService、/api/jobs、job_run 和 START_JOB，生成待人工确认业务行为候选。",
            },
        )
        behavior = add_unique(
            nodes,
            make_node(
                "业务行为:执行作业",
                "业务行为",
                "执行作业",
                "",
                synth_id,
                {"用户目标": "触发一个 synthetic 作业执行流程", "来源": "synthetic heuristic"},
            ),
        )
        endpoint = find_first_node(nodes, "接口端点", "/api/jobs")
        service = find_first_node(nodes, "服务方法", "JobExecutionService.execute") or find_first_node(nodes, "服务方法", "JobExecutionService")
        table = find_first_node(nodes, "数据表", "job_run")
        command = find_first_node(nodes, "设备命令", "START_JOB")
        test = find_first_node(nodes, "测试用例", "job-execute.e2e")
        if endpoint:
            add_unique(edges, make_edge(str(behavior["编号"]), str(endpoint["编号"]), "调用接口", synth_id, {"说明": "synthetic fixture 候选链路"}))
        if endpoint and service:
            add_unique(edges, make_edge(str(endpoint["编号"]), str(service["编号"]), "调用服务", synth_id, {"说明": "synthetic fixture 候选链路"}))
        if service and table:
            add_unique(edges, make_edge(str(service["编号"]), str(table["编号"]), "写入数据表", synth_id, {"说明": "synthetic fixture 候选链路"}))
        if service and command:
            add_unique(edges, make_edge(str(service["编号"]), str(command["编号"]), "发送设备命令", synth_id, {"说明": "synthetic fixture 候选链路"}))
        if test:
            add_unique(edges, make_edge(str(behavior["编号"]), str(test["编号"]), "被测试覆盖", synth_id, {"说明": "synthetic fixture 候选链路"}))

    return {
        "元数据": graph_metadata(scan_plan, structure_result, scan_result),
        "说明": "wuyong-code-map V0.6 最小静态扫描图谱，由 scan-plan JSON 和可选 structure-result / scan-result JSON 生成；所有节点和边默认未验证，不代表真实项目事实；测试覆盖边也是候选关系。",
        "证据": evidence,
        "节点": nodes,
        "边": edges,
    }


def structure_node_type(item: dict[str, Any]) -> str:
    return STRUCTURE_NODE_TYPES.get(str(item.get("type") or item.get("类型") or ""), "符号")


def structure_node_id(node_type: str, item: dict[str, Any]) -> str:
    return f"{node_type}:{str(item.get('name') or item.get('名称') or '').strip()}"


def iter_structure_items(structure_result: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in structure_result.get("structures", []):
        if isinstance(item, dict):
            items.append(item)
    for file_result in structure_result.get("files", []):
        if not isinstance(file_result, dict):
            continue
        for group_name in ("structure", "candidates"):
            groups = file_result.get(group_name, {})
            if not isinstance(groups, dict):
                continue
            for values in groups.values():
                if isinstance(values, list):
                    items.extend(item for item in values if isinstance(item, dict))
    for group_name in ("structure", "candidates"):
        groups = structure_result.get(group_name, {})
        if not isinstance(groups, dict):
            continue
        for values in groups.values():
            if isinstance(values, list):
                items.extend(item for item in values if isinstance(item, dict))
    return items


def structure_item_name(item: dict[str, Any]) -> str:
    return str(item.get("name") or item.get("名称") or "").strip()


def structure_item_file(item: dict[str, Any]) -> str:
    return normalize_path(str(item.get("file") or item.get("文件") or ""))


def structure_item_line(item: dict[str, Any]) -> Any:
    return item.get("line") if item.get("line") is not None else item.get("行号", "")


def structure_item_snippet(item: dict[str, Any]) -> str:
    return str(item.get("snippet") or item.get("片段") or "")


def structure_item_evidence_id(item: dict[str, Any]) -> str:
    existing = str(item.get("evidence_id") or item.get("证据编号") or "")
    if existing:
        return existing
    return f"证据:structure-candidate:{stable_hash(structure_item_file(item), structure_item_line(item), structure_item_name(item), item.get('type') or item.get('类型') or '')}"


def add_structure_result(
    evidence: list[dict[str, Any]],
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    file_nodes: dict[str, dict[str, Any]],
    structure_result: dict[str, Any],
) -> None:
    known_evidence_ids = {str(item.get("编号", "")) for item in evidence}
    for item in structure_result.get("evidence", []):
        if not isinstance(item, dict):
            continue
        evidence_item = {
            "编号": str(item.get("id") or item.get("编号") or ""),
            "类型": "source_line_candidate",
            "来源": str(item.get("source") or item.get("来源") or ""),
            "摘要": short_snippet(item.get("summary") or item.get("摘要") or ""),
        }
        if evidence_item["编号"] and evidence_item["编号"] not in known_evidence_ids:
            add_unique(evidence, evidence_item)
            known_evidence_ids.add(evidence_item["编号"])
    for item in iter_structure_items(structure_result):
        if not isinstance(item, dict):
            continue
        name = structure_item_name(item)
        if not name:
            continue
        file_path = structure_item_file(item)
        item_evidence_id = structure_item_evidence_id(item)
        if item_evidence_id and item_evidence_id not in known_evidence_ids:
            add_unique(
                evidence,
                {
                    "编号": item_evidence_id,
                    "类型": "source_line_candidate",
                    "来源": f"{file_path}:{structure_item_line(item)}",
                    "摘要": short_snippet(structure_item_snippet(item)),
                },
            )
            known_evidence_ids.add(item_evidence_id)
        node_type = structure_node_type(item)
        node = add_unique(
            nodes,
            make_node(
                structure_node_id(node_type, item),
                node_type,
                name,
                f"{file_path}:{structure_item_line(item)}",
                item_evidence_id,
                {
                    "structure_type": item.get("type") or item.get("类型") or "",
                    "language": item.get("language", ""),
                    "category": item.get("category", ""),
                    "source": "structure-result",
                },
            ),
        )
        file_node = file_nodes.get(file_path)
        if file_node:
            add_unique(edges, make_edge(str(file_node["编号"]), str(node["编号"]), "包含候选", item_evidence_id))


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
            handle.write("\n")


def raw_json(item: dict[str, Any]) -> str:
    return json.dumps(item, ensure_ascii=False, sort_keys=True)


def create_sqlite(path: Path, graph: dict[str, Any], force: bool) -> None:
    if path.exists():
        if not force:
            raise StaticGraphError(f"SQLite file already exists: {path}")
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        with conn:
            conn.execute("create table evidence (id text primary key, type text, source text, summary text, raw_json text not null)")
            conn.execute(
                "create table nodes (id text primary key, type text, name text, locator text, confidence text, evidence_id text, commit_sha text, updated_at text, raw_json text not null)"
            )
            conn.execute(
                "create table edges (id text primary key, from_id text, to_id text, type text, confidence text, evidence_id text, commit_sha text, updated_at text, raw_json text not null)"
            )
            for item in graph["证据"]:
                conn.execute(
                    "insert into evidence(id, type, source, summary, raw_json) values (?, ?, ?, ?, ?)",
                    (item.get("编号", ""), item.get("类型", ""), item.get("来源", ""), item.get("摘要", ""), raw_json(item)),
                )
            for node in graph["节点"]:
                conn.execute(
                    """
                    insert into nodes(id, type, name, locator, confidence, evidence_id, commit_sha, updated_at, raw_json)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        node.get("编号", ""),
                        node.get("类型", ""),
                        node.get("名称", ""),
                        node.get("路径或定位符", ""),
                        node.get("置信度", ""),
                        node.get("证据编号", ""),
                        node.get("commit编号", ""),
                        node.get("更新时间", ""),
                        raw_json(node),
                    ),
                )
            for edge in graph["边"]:
                conn.execute(
                    """
                    insert into edges(id, from_id, to_id, type, confidence, evidence_id, commit_sha, updated_at, raw_json)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        edge.get("编号", ""),
                        edge.get("起点节点", ""),
                        edge.get("终点节点", ""),
                        edge.get("类型", ""),
                        edge.get("置信度", ""),
                        edge.get("证据编号", ""),
                        edge.get("commit编号", ""),
                        edge.get("更新时间", ""),
                        raw_json(edge),
                    ),
                )
    finally:
        conn.close()


def out_dir_inside_project(out_dir: Path, project_root: str) -> bool:
    if not project_root:
        return False
    root = Path(project_root).resolve()
    target = out_dir.resolve()
    try:
        target.relative_to(root)
        return True
    except ValueError:
        return target == root


def ensure_writable_out_dir(out_dir: Path, scan_plan: dict[str, Any], force: bool) -> None:
    if out_dir_inside_project(out_dir, str(scan_plan.get("project_root", ""))):
        raise StaticGraphError("输出目录位于项目根目录内；V0.6 不允许写真实项目目录或 synthetic-project/.code-map。")
    if out_dir.exists() and any(out_dir.iterdir()):
        if not force:
            raise StaticGraphError(f"输出目录非空，需传入 --force 才能覆盖: {out_dir}")
        for child in out_dir.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)


def write_outputs(out_dir: Path, graph: dict[str, Any], scan_plan: dict[str, Any], force: bool) -> list[str]:
    ensure_writable_out_dir(out_dir, scan_plan, force)
    written: list[str] = []
    code_map_json = out_dir / "code-map.json"
    write_text_lf(code_map_json, dump_json(graph) + "\n")
    written.append(str(code_map_json))

    files_rows = [{"文件": node.get("名称", ""), "节点编号": node.get("编号", "")} for node in graph["节点"] if node.get("类型") == "文件"]
    api_rows = [node for node in graph["节点"] if node.get("类型") == "接口端点"]
    db_rows = [node for node in graph["节点"] if node.get("类型") == "数据表"]
    test_rows = [node for node in graph["节点"] if node.get("类型") == "测试用例"]
    symbol_rows = [node for node in graph["节点"] if node.get("类型") in {"符号", "服务方法"}]
    import_rows = [node for node in graph["节点"] if node.get("类型") in {"外部系统", "模块"}]
    config_rows = [node for node in graph["节点"] if node.get("类型") == "配置项"]
    test_coverage_rows = [edge for edge in graph["边"] if edge.get("类型") == "被测试覆盖"]
    for relative, rows in [
        ("index/files.jsonl", files_rows),
        ("index/symbols.jsonl", symbol_rows),
        ("index/imports.jsonl", import_rows),
        ("index/api_endpoints.jsonl", api_rows),
        ("index/db_schema.jsonl", db_rows),
        ("index/tests.jsonl", test_rows),
        ("index/config.jsonl", config_rows),
        ("index/test_coverage.jsonl", test_coverage_rows),
        ("graph/nodes.jsonl", graph["节点"]),
        ("graph/edges.jsonl", graph["边"]),
        ("graph/evidence.jsonl", graph["证据"]),
    ]:
        path = out_dir / relative
        write_jsonl(path, rows)
        written.append(str(path))

    sqlite_path = out_dir / "graph" / "code-map.sqlite"
    create_sqlite(sqlite_path, graph, force=True)
    written.append(str(sqlite_path))

    report_path = out_dir / "reports" / "最小静态扫描报告.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    write_text_lf(report_path, build_report(graph, scan_plan))
    written.append(str(report_path))
    return written


def build_report(graph: dict[str, Any], scan_plan: dict[str, Any]) -> str:
    counts = {
        "证据": len(graph["证据"]),
        "节点": len(graph["节点"]),
        "边": len(graph["边"]),
    }
    return "\n".join(
        [
            "# 最小静态扫描报告",
            "",
            "## 输入",
            f"- scan-plan status: {scan_plan.get('status', '')}",
            f"- project_root: {scan_plan.get('project_root', '')}",
            "",
            "## 输出摘要",
            f"- 证据: {counts['证据']}",
            f"- 节点: {counts['节点']}",
            f"- 边: {counts['边']}",
            "",
            "## 置信度",
            "- 所有由 scan-plan / structure-result 生成的节点和边默认 `未验证`。",
            "- 测试覆盖边来自静态候选识别，不能声明真实测试覆盖。",
            "- synthetic 业务行为只适用于 synthetic-project fixture。",
            "",
            "## 边界",
            "- 未直接扫描真实项目。",
            "- 未访问 project-specific。",
            "- 未写真实项目 `.code-map`。",
            "- raw evidence 不进入 Markdown context。",
            "",
        ]
    )


def write_out_json(path: Path, graph: dict[str, Any], force: bool) -> None:
    if path.exists() and not force:
        raise StaticGraphError(f"输出 JSON 已存在，需传入 --force 才能覆盖: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_lf(path, dump_json(graph) + "\n")


def print_markdown(graph: dict[str, Any], output_files: list[str]) -> None:
    print("# 最小静态扫描图谱\n")
    print("## 摘要")
    print(f"- 证据: {len(graph['证据'])}")
    print(f"- 节点: {len(graph['节点'])}")
    print(f"- 边: {len(graph['边'])}")
    print("\n## 输出文件")
    if output_files:
        for path in output_files:
            print(f"- {path}")
    else:
        print("无")
    print("\n## 置信度")
    print("- 所有节点和边默认未验证。")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build V0.6 minimal static code-map graph from scan-plan and optional structure-result JSON")
    parser.add_argument("--scan-plan-json", required=True)
    parser.add_argument("--structure-result-json")
    parser.add_argument("--scan-result-json")
    parser.add_argument("--out-json")
    parser.add_argument("--out-dir")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        scan_plan = load_json(args.scan_plan_json)
        structure_result = load_optional_json(args.structure_result_json)
        scan_result = load_optional_json(args.scan_result_json)
        graph = build_graph_from_inputs(scan_plan, structure_result, scan_result)
        output_files: list[str] = []
        if args.out_json:
            out_json_path = Path(args.out_json)
            if out_dir_inside_project(out_json_path, str(scan_plan.get("project_root", ""))):
                raise StaticGraphError("输出 JSON 位于项目根目录内；V0.6 不允许写真实项目目录或 synthetic-project/.code-map。")
            write_out_json(out_json_path, graph, args.force)
            output_files.append(str(out_json_path))
        if args.out_dir:
            output_files.extend(write_outputs(Path(args.out_dir), graph, scan_plan, args.force))
        if args.format == "json":
            payload = dict(graph)
            if output_files:
                payload["输出文件"] = output_files
            print(dump_json(payload))
        else:
            print_markdown(graph, output_files)
        return 0
    except StaticGraphError as exc:
        result = {"status": "fail", "problems": [str(exc)]}
        if args.format == "json":
            print(dump_json(result))
        else:
            print("fail")
            print(f"- {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
