#!/usr/bin/env python3
"""Apply a bounded code-map graph update.

This is a deterministic merge helper, not a scanner. AI-only updates are kept
as unverified candidates and cannot promote nodes or edges to verified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from code_map import (
    K_EDGES,
    K_EVIDENCE,
    K_EVIDENCE_ID,
    K_ID,
    K_LOCATOR,
    K_NODES,
    K_CONFIDENCE,
    K_TYPE,
    dump_json,
    is_ai_evidence_type,
    item_evidence_id,
    load_json_map,
    validate_map,
)


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


class CodeMapUpdateError(Exception):
    pass


def write_text_lf(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def load_json_file(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise CodeMapUpdateError(f"JSON must be object: {path}")
    return data


def graph_metadata(graph: dict[str, Any]) -> dict[str, Any]:
    metadata = graph.get("元数据", {}) if isinstance(graph.get("元数据"), dict) else {}
    if not metadata and isinstance(graph.get("metadata"), dict):
        metadata = graph["metadata"]
    return metadata


def graph_file_fingerprints(graph: dict[str, Any]) -> dict[str, str]:
    values = graph_metadata(graph).get("file_fingerprints", {})
    if not isinstance(values, dict):
        return {}
    return {str(key): str(value) for key, value in values.items()}


def scan_file_fingerprints(scan_result: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in scan_result.get("files", []):
        if isinstance(item, dict) and item.get("path"):
            result[str(item["path"])] = str(item.get("fingerprint_sha256", ""))
    return result


def build_incremental_plan(previous: dict[str, Any] | None, scan_result: dict[str, Any]) -> dict[str, Any]:
    previous_files = graph_file_fingerprints(previous or {})
    current_files = scan_file_fingerprints(scan_result)
    added = sorted(path for path in current_files if path not in previous_files)
    removed = sorted(path for path in previous_files if path not in current_files)
    changed = sorted(path for path in current_files if path in previous_files and current_files[path] != previous_files[path])
    unchanged = sorted(path for path in current_files if path in previous_files and current_files[path] == previous_files[path])
    previous_fp = str(graph_metadata(previous or {}).get("source_fingerprint", ""))
    current_fp = str(scan_result.get("fingerprint", ""))
    return {
        "schema": "wuyong-code-map.update-plan.v1",
        "status": "pass",
        "previous_fingerprint": previous_fp,
        "current_fingerprint": current_fp,
        "fingerprint_changed": bool(previous_fp and current_fp and previous_fp != current_fp),
        "added_files": added,
        "changed_files": changed,
        "removed_files": removed,
        "unchanged_files": unchanged,
        "needs_rebuild": bool(added or changed or removed or (previous_fp and current_fp and previous_fp != current_fp)),
        "review_blocking_allowed": False,
        "notes": [
            "增量计划只基于 fingerprint，不证明无风险。",
            "stale graph 不能用于阻断级 review；请运行 code_map_freshness_gate.py。",
        ],
    }


def _path_matches(path: str, roots: set[str]) -> bool:
    normalized = str(path).replace("\\", "/").strip("/")
    return any(normalized == root or normalized.startswith(root + "/") for root in roots)


def build_development_diff_plan(
    previous: dict[str, Any] | None,
    scan_result: dict[str, Any],
    *,
    touched_files: list[str],
    deleted_files: list[str],
    renamed_files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Build a subset-aware plan for Wizard development accumulation.

    Unlike the legacy complete-snapshot plan, absence from ``scan_result`` is
    never deletion. Deletion is authoritative only when supplied by Git final
    diff as ``deleted_files`` or a rename source.
    """
    previous_files = graph_file_fingerprints(previous or {})
    current_files = scan_file_fingerprints(scan_result)
    touched = {str(item).replace("\\", "/").strip("/") for item in touched_files if str(item).strip()}
    deleted = {str(item).replace("\\", "/").strip("/") for item in deleted_files if str(item).strip()}
    renames = renamed_files or []
    deleted.update(str(item.get("source", "")).replace("\\", "/").strip("/") for item in renames if item.get("source"))
    selected = {path for path in current_files if _path_matches(path, touched)}
    added = sorted(path for path in selected if path not in previous_files)
    changed = sorted(path for path in selected if path in previous_files and current_files[path] != previous_files[path])
    preserved = sorted(path for path in previous_files if path not in deleted and path not in selected)
    removed = sorted(path for path in previous_files if path in deleted)
    metadata = graph_metadata(previous or {})
    return {
        "schema": "wuyong-code-map.development-diff-plan.v1",
        "status": "pass",
        "coverage_mode": "incremental",
        "coverage_status": "partial" if metadata.get("full_build_completed") is not True else str(metadata.get("coverage_status") or "full"),
        "full_build_completed": bool(metadata.get("full_build_completed") is True),
        "touched_files": sorted(touched),
        "added_files": added,
        "changed_files": changed,
        "removed_files": removed,
        "preserved_files": preserved,
        "renamed_files": renames,
        "scanned_files": sorted(current_files),
        "requires_full_rebuild": False,
        "notes": ["development subset semantics: absence from touched scan is not deletion; Git final diff owns deletion."],
    }


def _item_owned_by_paths(item: dict[str, Any], evidence_by_id: dict[str, dict[str, Any]], paths: set[str]) -> bool:
    values = [
        str(item.get(K_LOCATOR, "")),
        str(item.get("名称", "")),
        str(item.get("路径", "")),
        str(item.get("来源", "")),
        str(item.get("source_path", "")),
    ]
    evidence = evidence_by_id.get(str(item.get(K_EVIDENCE_ID, "")), {})
    values.extend([str(evidence.get("来源", "")), str(evidence.get("source_path", ""))])
    return any(_path_matches(value.split(":", 1)[0], paths) for value in values if value)


def _merge_development_items(
    base_items: list[dict[str, Any]],
    patch_items: list[dict[str, Any]],
    *,
    kind: str,
    strict_conflict: bool = False,
) -> list[dict[str, Any]]:
    """Merge canonical IDs exactly once in stable ID order."""
    by_id: dict[str, dict[str, Any]] = {}
    for source, items in (("existing", base_items), ("patch", patch_items)):
        observed: set[str] = set()
        for item in items:
            item_id = str(item.get(K_ID, ""))
            if not item_id:
                raise CodeMapUpdateError(f"{kind} item is missing canonical id")
            if item_id in observed:
                raise CodeMapUpdateError(f"duplicate {kind} id in {source}: {item_id}")
            observed.add(item_id)
            prior = by_id.get(item_id)
            if strict_conflict and prior is not None and prior != item:
                raise CodeMapUpdateError(f"conflicting {kind} id outside touched ownership: {item_id}")
            by_id[item_id] = dict(item)
    return [by_id[item_id] for item_id in sorted(by_id)]


def merge_development_graph(
    previous: dict[str, Any] | None,
    patch: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any]:
    """Merge only touched ownership; preserve unscanned graph facts."""
    base = dict(previous or {"说明": "development incremental seed", K_EVIDENCE: [], K_NODES: [], K_EDGES: []})
    for key in (K_EVIDENCE, K_NODES, K_EDGES):
        base[key] = list(base.get(key) or [])
    touched = set(plan.get("touched_files") or [])
    deleted = set(plan.get("removed_files") or [])
    owned_paths = touched | deleted
    evidence_by_id = {str(row.get(K_ID)): row for row in base[K_EVIDENCE] if row.get(K_ID)}
    owned_node_ids = {str(row.get(K_ID)) for row in base[K_NODES] if _item_owned_by_paths(row, evidence_by_id, owned_paths)}
    kept_nodes = [row for row in base[K_NODES] if str(row.get(K_ID)) not in owned_node_ids]
    kept_edges = [row for row in base[K_EDGES] if str(row.get("起点节点")) not in owned_node_ids and str(row.get("终点节点")) not in owned_node_ids and not _item_owned_by_paths(row, evidence_by_id, owned_paths)]
    owned_evidence = {str(row.get(K_ID)) for row in base[K_EVIDENCE] if _item_owned_by_paths(row, evidence_by_id, owned_paths)}
    kept_evidence = [row for row in base[K_EVIDENCE] if str(row.get(K_ID)) not in owned_evidence]
    merged = dict(base)
    merged[K_NODES] = _merge_development_items(kept_nodes, list(patch.get(K_NODES) or []), kind="node")
    merged[K_EDGES] = _merge_development_items(kept_edges, list(patch.get(K_EDGES) or []), kind="edge")
    merged[K_EVIDENCE] = _merge_development_items(
        kept_evidence,
        list(patch.get(K_EVIDENCE) or []),
        kind="evidence",
        strict_conflict=True,
    )
    prior_metadata = graph_metadata(base)
    prior_full_build = prior_metadata.get("full_build_completed") is True
    metadata = dict(prior_metadata)
    patch_meta = graph_metadata(patch)
    metadata.update({key: value for key, value in patch_meta.items() if key not in {"file_fingerprints", "source_fingerprint", "coverage_mode", "coverage_status", "full_build_completed"}})
    fingerprints = dict(graph_file_fingerprints(base))
    fingerprints.update({str(path): str(value) for path, value in patch_meta.get("file_fingerprints", {}).items()})
    for path in deleted:
        fingerprints.pop(path, None)
    metadata["file_fingerprints"] = fingerprints
    metadata["coverage_mode"] = "incremental"
    metadata["coverage_status"] = "full" if prior_full_build else "partial"
    metadata["full_build_completed"] = prior_full_build
    metadata["accumulation_mode"] = "development_write"
    metadata["covered_files"] = sorted(fingerprints)
    merged["元数据"] = metadata
    return merged


def _development_scan(repository_root: Path, allowed_files: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the existing bounded scan pair for only the requested files."""
    import project_scan_plan
    import project_scan_result

    args = ["--project-root", str(repository_root)]
    for path in allowed_files:
        args.extend(["--allowed-path", path])
    plan = project_scan_plan.build_plan(project_scan_plan.parse_args(args))
    result = project_scan_result.build_scan_result(project_scan_result.parse_args(args))
    if plan.get("status") not in {"planned", "read_only_ready", "write_ready"}:
        raise CodeMapUpdateError(f"development scan plan failed: {plan.get('status')}")
    if result.get("status") not in {"read_only_ready", "planned", "write_ready"}:
        raise CodeMapUpdateError(f"development scan result failed: {result.get('status')}")
    return plan, result


def sync_development_diff(args: argparse.Namespace) -> dict[str, Any]:
    """Synchronize a Wizard final diff without treating a subset as a snapshot."""
    import static_graph_builder

    repository_root = Path(args.repository_root).resolve(strict=True)
    previous = load_json_file(args.previous_code_map_json) if args.previous_code_map_json and Path(args.previous_code_map_json).exists() else None
    if previous is not None:
        previous_validation = validate_map(previous)
        if previous_validation["status"] != "pass":
            raise CodeMapUpdateError(f"existing Code Map is invalid: {previous_validation['problems']}")
    touched = [str(value).replace("\\", "/") for value in (args.touched_file or [])]
    direct = [str(value).replace("\\", "/") for value in (args.direct_file or [])]
    deleted = [str(value).replace("\\", "/") for value in (args.deleted_file or [])]
    renamed: list[dict[str, str]] = []
    for value in args.renamed_file or []:
        source, separator, target = str(value).partition(":")
        if not separator or not source or not target:
            raise CodeMapUpdateError(f"--renamed-file expects SOURCE:TARGET: {value}")
        renamed.append({"source": source.replace("\\", "/"), "target": target.replace("\\", "/")})
        deleted.append(source)
        touched.append(target)
    selected = sorted(set(touched + direct))
    if not selected and not deleted:
        raise CodeMapUpdateError("development diff needs touched/deleted/renamed files")
    if selected:
        plan_input, scan_result = _development_scan(repository_root, selected)
    else:
        plan_input = {
            "status": "planned",
            "project_root": str(repository_root),
            "inventory": {"files": []},
            "candidates": {},
            "source_commit": "",
        }
        scan_result = {"status": "read_only_ready", "project_root": str(repository_root), "files": [], "files_read": [], "fingerprint": ""}
    # The scan result is the deterministic fingerprint source; the digest is
    # intentionally not used to infer deletion.
    patch = static_graph_builder.build_graph_from_inputs(plan_input, None, scan_result)
    patch_validation = validate_map(patch)
    if patch_validation["status"] != "pass":
        raise CodeMapUpdateError(f"development patch graph is invalid: {patch_validation['problems']}")
    plan = build_development_diff_plan(
        previous,
        scan_result,
        touched_files=touched,
        deleted_files=deleted,
        renamed_files=renamed,
    )
    merged = merge_development_graph(previous, patch, plan)
    merged.setdefault("元数据", {})["scan_inventory"] = list(scan_result.get("files_read", []))
    merged["元数据"]["last_incremental_sync"] = "development_diff"
    merged_validation = validate_map(merged)
    if merged_validation["status"] != "pass":
        raise CodeMapUpdateError(f"merged Code Map is invalid: {merged_validation['problems']}")
    result = {
        "status": "pass",
        "schema": "wuyong-code-map.development-diff-sync.v1",
        "plan": plan,
        "scan_inventory": list(scan_result.get("files_read", [])),
        "updated_graph": merged,
        "output_json": "",
        "full_build_requested": False,
        "requires_full_rebuild": False,
        "validation": merged_validation,
        "notes": ["Automatic development sync is touched-scope only; use explicit full BUILD for a repository scan."],
    }
    if args.out_json:
        path = Path(args.out_json)
        if path.exists() and not args.force:
            raise CodeMapUpdateError(f"output JSON exists; pass --force to overwrite: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        write_text_lf(path, dump_json(merged) + "\n")
        result["output_json"] = str(path)
    # The manifest is the small deterministic ownership receipt consumed by
    # Scope Audit; it does not trigger a repository rescan.
    map_root = repository_root / ".code-map"
    manifest_path = map_root / "index/manifest.json"
    artifacts = []
    if map_root.is_dir():
        for artifact in sorted(item for item in map_root.rglob("*") if item.is_file() and item != manifest_path):
            artifacts.append({
                "path": artifact.relative_to(map_root).as_posix(),
                "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                "bytes": artifact.stat().st_size,
            })
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    write_text_lf(manifest_path, dump_json({
        "schema_version": "wuyong-code-map-artifact-manifest/v1",
        "generator": "wuyong-code-map/development-diff",
        "artifact_role": "development_knowledge",
        "project_root": str(repository_root),
        "artifacts": artifacts,
    }) + "\n")
    result["manifest_path"] = str(manifest_path)
    return result


def ensure_list(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise CodeMapUpdateError(f"update field must be list: {key}")
    result: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise CodeMapUpdateError(f"{key}[{index}] must be object")
        result.append(dict(item))
    return result


def merge_by_id(base_items: list[dict[str, Any]], patch_items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int, int]:
    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for item in base_items:
        item_id = str(item.get(K_ID, ""))
        if not item_id:
            continue
        if item_id not in by_id:
            order.append(item_id)
        by_id[item_id] = dict(item)
    added = 0
    replaced = 0
    for item in patch_items:
        item_id = str(item.get(K_ID, ""))
        if item_id in by_id:
            replaced += 1
        else:
            added += 1
            order.append(item_id)
        by_id[item_id] = dict(item)
    return [by_id[item_id] for item_id in order], added, replaced


def normalize_patch(update: dict[str, Any], source: str) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
    problems: list[str] = []
    downgraded: list[dict[str, Any]] = []
    evidence = ensure_list(update, K_EVIDENCE)
    nodes = ensure_list(update, K_NODES)
    edges = ensure_list(update, K_EDGES)
    evidence_by_id = {str(item.get(K_ID)): item for item in evidence if item.get(K_ID)}

    for index, item in enumerate(evidence):
        if not item.get(K_ID):
            problems.append(f"证据[{index}] 缺少 编号")
        if source == "ai-only" and not item.get(K_TYPE):
            item[K_TYPE] = "AI 推断"

    for section, items in ((K_NODES, nodes), (K_EDGES, edges)):
        for index, item in enumerate(items):
            if not item.get(K_ID):
                problems.append(f"{section}[{index}] 缺少 编号")
            evidence_id = item_evidence_id(item)
            if not evidence_id:
                problems.append(f"{section}[{index}] 缺少 evidence_id / 证据编号")
            elif evidence_id not in evidence_by_id:
                problems.append(f"{section}[{index}] 引用了 update 中不存在的 evidence_id / 证据编号: {evidence_id}")
            if source == "ai-only" and item.get(K_CONFIDENCE) == "已验证":
                item[K_CONFIDENCE] = "未验证"
                downgraded.append({"section": section, "id": item.get(K_ID), "reason": "AI-only update cannot mark verified"})
            elif not item.get(K_CONFIDENCE):
                item[K_CONFIDENCE] = "未验证"

    if source == "ai-only":
        for section, items in ((K_NODES, nodes), (K_EDGES, edges)):
            for item in items:
                evidence_item = evidence_by_id.get(item_evidence_id(item), {})
                if is_ai_evidence_type(evidence_item.get(K_TYPE)) and item.get(K_CONFIDENCE) == "已验证":
                    item[K_CONFIDENCE] = "未验证"
                    downgraded.append({"section": section, "id": item.get(K_ID), "reason": "AI evidence cannot mark verified"})

    return {K_EVIDENCE: evidence, K_NODES: nodes, K_EDGES: edges}, problems, downgraded


def apply_update(args: argparse.Namespace) -> dict[str, Any]:
    base = load_json_map(args.base_json)
    base_validation = validate_map(base)
    if base_validation.get("status") != "pass":
        raise CodeMapUpdateError(f"base code-map invalid: {base_validation.get('problems')}")
    update = load_json_map(args.update_json)
    patch, patch_problems, downgraded = normalize_patch(update, args.source)
    if patch_problems:
        return {
            "status": "failed",
            "problems": patch_problems,
            "downgraded_verified_items": downgraded,
            "updated_graph": None,
            "merge_summary": {"evidence_added": 0, "nodes_added": 0, "nodes_replaced": 0, "edges_added": 0, "edges_replaced": 0},
            "rules": ["重要节点和边必须有 evidence_id / 证据编号。", "AI-only update 不能产生已验证节点或边。"],
        }

    merged = dict(base)
    merged_evidence, evidence_added, _evidence_replaced = merge_by_id(list(base.get(K_EVIDENCE, [])), patch[K_EVIDENCE])
    merged_nodes, nodes_added, nodes_replaced = merge_by_id(list(base.get(K_NODES, [])), patch[K_NODES])
    merged_edges, edges_added, edges_replaced = merge_by_id(list(base.get(K_EDGES, [])), patch[K_EDGES])
    merged[K_EVIDENCE] = merged_evidence
    merged[K_NODES] = merged_nodes
    merged[K_EDGES] = merged_edges
    metadata = dict(merged.get("元数据", {})) if isinstance(merged.get("元数据"), dict) else {}
    metadata["last_update_source"] = args.source
    metadata["last_update_candidate_only"] = args.source == "ai-only"
    if args.source == "ai-only":
        metadata["verification_state"] = "candidate_only"
        metadata["review_blocking_allowed"] = False
    merged["元数据"] = metadata

    merged_validation = validate_map(merged)
    if merged_validation.get("status") != "pass":
        return {
            "status": "failed",
            "problems": list(merged_validation.get("problems", [])),
            "downgraded_verified_items": downgraded,
            "updated_graph": None,
            "merge_summary": {"evidence_added": evidence_added, "nodes_added": nodes_added, "nodes_replaced": nodes_replaced, "edges_added": edges_added, "edges_replaced": edges_replaced},
            "rules": ["合并后图谱必须继续通过 code_map validate。"],
        }

    output_path = ""
    if args.out_json:
        path = Path(args.out_json)
        if path.exists() and not args.force:
            raise CodeMapUpdateError(f"output JSON exists; pass --force to overwrite: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        write_text_lf(path, dump_json(merged) + "\n")
        output_path = str(path)

    return {
        "status": "pass",
        "problems": [],
        "downgraded_verified_items": downgraded,
        "updated_graph": None if args.omit_graph else merged,
        "output_json": output_path,
        "merge_summary": {
            "evidence_added": evidence_added,
            "nodes_added": nodes_added,
            "nodes_replaced": nodes_replaced,
            "edges_added": edges_added,
            "edges_replaced": edges_replaced,
        },
        "rules": ["AI-only update 不能产生已验证节点或边。", "重要节点和边必须有 evidence_id / 证据编号。"],
    }


def print_markdown(result: dict[str, Any]) -> None:
    print("# Code Map Update\n")
    print(f"- status: {result.get('status')}")
    if result.get("schema") == "wuyong-code-map.update-plan.v1":
        print(f"- needs_rebuild: {str(result.get('needs_rebuild')).lower()}")
        print(f"- previous_fingerprint: {result.get('previous_fingerprint', '')}")
        print(f"- current_fingerprint: {result.get('current_fingerprint', '')}")
        for title, key in [("Added", "added_files"), ("Changed", "changed_files"), ("Removed", "removed_files")]:
            print(f"\n## {title}")
            values = result.get(key, [])
            if values:
                for item in values:
                    print(f"- {item}")
            else:
                print("无")
        print("\n## Notes")
        for item in result.get("notes", []):
            print(f"- {item}")
        return
    print(f"- output_json: {result.get('output_json', '') or '无'}")
    print("\n## Merge Summary")
    print(f"```json\n{dump_json(result.get('merge_summary', {}))}\n```")
    print("\n## Downgraded")
    print(f"```json\n{dump_json(result.get('downgraded_verified_items', []))}\n```")
    print("\n## Problems")
    problems = result.get("problems") or []
    if not problems:
        print("无")
    else:
        for problem in problems:
            print(f"- {problem}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Apply a bounded code-map graph update")
    parser.add_argument("--base-json")
    parser.add_argument("--update-json")
    parser.add_argument("--previous-code-map-json")
    parser.add_argument("--scan-result-json")
    parser.add_argument("--development-diff", action="store_true", help="Wizard touched-scope development accumulation sync")
    parser.add_argument("--repository-root")
    parser.add_argument("--touched-file", action="append", default=[])
    parser.add_argument("--deleted-file", action="append", default=[])
    parser.add_argument("--renamed-file", action="append", default=[])
    parser.add_argument("--direct-file", action="append", default=[])
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--out-json")
    parser.add_argument("--source", choices=["ai-only", "static-scan", "human-confirmed", "test-result", "runtime-trace"], default="ai-only")
    parser.add_argument("--omit-graph", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.development_diff:
            if not args.repository_root:
                raise CodeMapUpdateError("--repository-root is required for --development-diff")
            result = sync_development_diff(args)
        elif args.plan_only or args.scan_result_json:
            if not args.scan_result_json:
                raise CodeMapUpdateError("--scan-result-json is required for --plan-only")
            previous_path = args.previous_code_map_json or args.base_json
            previous = load_json_file(previous_path) if previous_path else None
            result = build_incremental_plan(previous, load_json_file(args.scan_result_json))
            if args.out_json:
                path = Path(args.out_json)
                if path.exists() and not args.force:
                    raise CodeMapUpdateError(f"output JSON exists; pass --force to overwrite: {path}")
                path.parent.mkdir(parents=True, exist_ok=True)
                write_text_lf(path, dump_json(result) + "\n")
        else:
            if not args.base_json or not args.update_json:
                raise CodeMapUpdateError("--base-json and --update-json are required unless --plan-only/--scan-result-json is used")
            result = apply_update(args)
    except Exception as exc:
        result = {
            "status": "failed",
            "problems": [f"{type(exc).__name__}: {exc}"],
            "downgraded_verified_items": [],
            "updated_graph": None,
            "output_json": "",
            "merge_summary": {"evidence_added": 0, "nodes_added": 0, "nodes_replaced": 0, "edges_added": 0, "edges_replaced": 0},
            "rules": ["AI-only update 不能产生已验证节点或边。", "重要节点和边必须有 evidence_id / 证据编号。"],
        }
    if args.format == "json":
        print(dump_json(result))
    else:
        print_markdown(result)
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
