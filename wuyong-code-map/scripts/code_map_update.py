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


REVERSE_DEPENDENCY_EDGE_TYPES = {
    "imports",
    "导入依赖",
    "calls",
    "调用",
    "调用接口",
    "调用服务",
}
REVERSE_DEPENDENCY_EDGE_TYPES_CASEFOLD = {
    value.casefold() for value in REVERSE_DEPENDENCY_EDGE_TYPES
}
DEFAULT_REVERSE_DEPENDENCY_MAX_FILES = 64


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


def reverse_dependency_closure(
    previous: dict[str, Any] | None,
    seed_files: list[str],
    *,
    max_files: int = DEFAULT_REVERSE_DEPENDENCY_MAX_FILES,
) -> dict[str, Any]:
    """Return the bounded depth-one reverse dependency file closure.

    Edge direction is dependency source -> dependency target.  Only the small
    allowlist above participates; containment, test candidates and business
    projection edges cannot silently expand a development scan.
    """
    if max_files < 1:
        raise CodeMapUpdateError("reverse dependency max_files must be at least 1")
    graph = previous or {}
    known_files = sorted(graph_file_fingerprints(graph))
    normalized_seeds = {
        str(path).replace("\\", "/").strip("/")
        for path in seed_files
        if str(path).strip()
    }
    blind_spots: list[dict[str, Any]] = []
    if not previous or not known_files:
        return {
            "depth": 1,
            "allowed_edge_types": sorted(REVERSE_DEPENDENCY_EDGE_TYPES),
            "seed_node_ids": [],
            "closure_files": [],
            "closure_edge_ids": [],
            "closure_truncated": False,
            "closure_total": 0,
            "closure_limit": max_files,
            "closure_edge_total": 0,
            "closure_edge_limit": max_files,
            "closure_status": "not_indexed",
            "blind_spots": [{
                "code": "file_fingerprints_missing",
                "detail": "previous graph has no indexed file fingerprints",
            }],
        }

    metadata = graph_metadata(graph)
    if metadata.get("full_build_completed") is not True or metadata.get("coverage_status") != "full":
        blind_spots.append({
            "code": "dependency_edge_coverage_partial",
            "coverage_status": str(metadata.get("coverage_status") or "unknown"),
            "detail": "previous graph is partial, so absent dependency edges cannot prove an empty reverse closure",
        })

    missing_seed_files = sorted(normalized_seeds - set(known_files))
    for path in missing_seed_files:
        blind_spots.append({
            "code": "seed_file_not_indexed",
            "path": path,
            "detail": "seed file has no previous-graph fingerprint",
        })

    evidence_by_id = {
        str(row.get(K_ID)): row
        for row in graph.get(K_EVIDENCE, [])
        if isinstance(row, dict) and row.get(K_ID)
    }
    node_paths: dict[str, tuple[str, ...]] = {}
    for row in graph.get(K_NODES, []):
        if not isinstance(row, dict) or not row.get(K_ID):
            continue
        owners = tuple(
            path
            for path in known_files
            if _item_owned_by_paths(row, evidence_by_id, {path})
        )
        if owners:
            node_paths[str(row[K_ID])] = owners

    seed_node_ids = {
        node_id
        for node_id, owners in node_paths.items()
        if normalized_seeds.intersection(owners)
    }
    for path in sorted(normalized_seeds & set(known_files)):
        if not any(path in owners for owners in node_paths.values()):
            blind_spots.append({
                "code": "seed_ownership_missing",
                "path": path,
                "detail": "indexed seed file has no owned previous-graph node",
            })
    candidate_files: set[str] = set()
    closure_edges_by_file: dict[str, set[str]] = {}
    for edge in sorted(
        (row for row in graph.get(K_EDGES, []) if isinstance(row, dict)),
        key=lambda row: str(row.get(K_ID, "")),
    ):
        edge_type = str(edge.get(K_TYPE, "")).strip()
        if edge_type.casefold() not in REVERSE_DEPENDENCY_EDGE_TYPES_CASEFOLD:
            continue
        target_id = str(edge.get("终点节点", ""))
        if target_id not in seed_node_ids:
            continue
        source_id = str(edge.get("起点节点", ""))
        owners = node_paths.get(source_id, ())
        if not owners:
            blind_spots.append({
                "code": "dependent_ownership_missing",
                "edge_id": str(edge.get(K_ID, "")),
                "node_id": source_id,
                "detail": "reverse dependent node has no indexed file ownership",
            })
            continue
        edge_id = str(edge.get(K_ID, ""))
        for owner in owners:
            if owner in normalized_seeds:
                continue
            candidate_files.add(owner)
            if edge_id:
                closure_edges_by_file.setdefault(owner, set()).add(edge_id)

    ordered = sorted(candidate_files - normalized_seeds)
    selected_files = ordered[:max_files]
    selected_edge_candidates = sorted({
        edge_id
        for path in selected_files
        for edge_id in closure_edges_by_file.get(path, set())
    })
    file_truncated = len(ordered) > max_files
    edge_truncated = len(selected_edge_candidates) > max_files
    truncated = file_truncated or edge_truncated
    if file_truncated:
        blind_spots.append({
            "code": "closure_file_limit_reached",
            "omitted_count": len(ordered) - max_files,
            "detail": "reverse dependency files exceeded the configured bound",
        })
    if edge_truncated:
        blind_spots.append({
            "code": "closure_edge_limit_reached",
            "omitted_count": len(selected_edge_candidates) - max_files,
            "detail": "reverse dependency evidence edges exceeded the configured bound",
        })
    closure_status = "partial" if blind_spots or truncated else "complete"
    return {
        "depth": 1,
        "allowed_edge_types": sorted(REVERSE_DEPENDENCY_EDGE_TYPES),
        "seed_node_ids": sorted(seed_node_ids),
        "closure_files": selected_files,
        "closure_edge_ids": selected_edge_candidates[:max_files],
        "closure_truncated": truncated,
        "closure_total": len(ordered),
        "closure_limit": max_files,
        "closure_edge_total": len(selected_edge_candidates),
        "closure_edge_limit": max_files,
        "closure_status": closure_status,
        "blind_spots": blind_spots,
    }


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
    # Git final diff owns deletion.  Keep authoritative deleted paths even
    # when an older/partial graph has no file_fingerprints entry so the merge
    # can still remove path-owned legacy nodes and their incident edges.
    removed = sorted(deleted)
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


def _development_items_by_id(
    items: list[dict[str, Any]],
    *,
    kind: str,
    source: str,
) -> dict[str, dict[str, Any]]:
    """Index a graph collection without losing duplicate/missing-ID evidence."""
    indexed: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            raise CodeMapUpdateError(f"{kind} item in {source} must be an object")
        item_id = str(item.get(K_ID, ""))
        if not item_id:
            raise CodeMapUpdateError(f"{kind} item in {source} is missing canonical id")
        if item_id in indexed:
            raise CodeMapUpdateError(f"duplicate {kind} id in {source}: {item_id}")
        indexed[item_id] = item
    return indexed


def build_development_removal_plan(
    base: dict[str, Any],
    patch: dict[str, Any],
    *,
    owned_paths: set[str],
    evidence_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Plan and validate removals before the legacy graph is mutated.

    The plan is deliberately computed from the complete pre-merge graph.  In
    particular, incident edges are enumerated while their deleted endpoints
    still exist, so the later receipt is evidence of a checked action rather
    than a post-hoc comparison with an already-filtered graph.
    """
    base_nodes = _development_items_by_id(list(base.get(K_NODES) or []), kind="node", source="existing")
    patch_nodes = _development_items_by_id(list(patch.get(K_NODES) or []), kind="node", source="patch")
    base_edges = _development_items_by_id(list(base.get(K_EDGES) or []), kind="edge", source="existing")
    patch_edges = _development_items_by_id(list(patch.get(K_EDGES) or []), kind="edge", source="patch")

    owned_node_ids = {
        node_id
        for node_id, node in base_nodes.items()
        if _item_owned_by_paths(node, evidence_by_id, owned_paths)
    }
    kept_node_ids = set(base_nodes) - owned_node_ids
    final_node_ids = kept_node_ids | set(patch_nodes)
    removed_node_ids = set(base_nodes) - final_node_ids

    for edge_id, edge in sorted(patch_edges.items()):
        missing_endpoints = sorted({
            endpoint
            for endpoint in (
                str(edge.get("起点节点", "")),
                str(edge.get("终点节点", "")),
            )
            if endpoint not in final_node_ids
        })
        if missing_endpoints:
            raise CodeMapUpdateError(
                f"patch edge references nodes absent from the planned graph: {edge_id}: {missing_endpoints}"
            )

    kept_edge_ids: set[str] = set()
    removed_edges_by_id: dict[str, dict[str, Any]] = {}
    for edge_id, edge in sorted(base_edges.items()):
        source_id = str(edge.get("起点节点", ""))
        target_id = str(edge.get("终点节点", ""))
        incident_to_removed_node = source_id in removed_node_ids or target_id in removed_node_ids
        replaced_by_patch = edge_id in patch_edges
        owned_edge = _item_owned_by_paths(edge, evidence_by_id, owned_paths)
        if replaced_by_patch:
            # A regular same-ID patch replacement is handled by the merge.  If
            # it was incident to a removed node, however, the old edge fact is
            # still an explicit removal followed by an add and must appear in
            # the deletion plan.
            if incident_to_removed_node:
                removed_edges_by_id[edge_id] = {
                    "id": edge_id,
                    "source_id": source_id,
                    "target_id": target_id,
                    "type": str(edge.get(K_TYPE, "")),
                    "reason": "incident_to_removed_node",
                    "final_state": "replaced",
                }
            continue
        if not incident_to_removed_node and not owned_edge:
            kept_edge_ids.add(edge_id)
            continue
        removed_edges_by_id[edge_id] = {
            "id": edge_id,
            "source_id": source_id,
            "target_id": target_id,
            "type": str(edge.get(K_TYPE, "")),
            "reason": "incident_to_removed_node" if incident_to_removed_node else "reparsed_edge_removed",
            "final_state": "absent",
        }

    removed_nodes: list[dict[str, Any]] = []
    for node_id in sorted(removed_node_ids):
        incident_edge_ids = sorted(
            edge_id
            for edge_id, edge in base_edges.items()
            if node_id in {
                str(edge.get("起点节点", "")),
                str(edge.get("终点节点", "")),
            }
        )
        missing_incident_actions = sorted(set(incident_edge_ids) - set(removed_edges_by_id))
        if missing_incident_actions:
            raise CodeMapUpdateError(
                f"removal plan omitted incident edges for node {node_id}: {missing_incident_actions}"
            )
        removed_nodes.append({
            "id": node_id,
            "incident_edge_ids": incident_edge_ids,
            "reason": "deleted_or_reparsed_source",
        })

    for edge_id in sorted(kept_edge_ids):
        edge = base_edges[edge_id]
        missing_endpoints = sorted({
            endpoint
            for endpoint in (
                str(edge.get("起点节点", "")),
                str(edge.get("终点节点", "")),
            )
            if endpoint not in final_node_ids
        })
        if missing_endpoints:
            raise CodeMapUpdateError(
                f"removal plan would retain a dangling edge: {edge_id}: {missing_endpoints}"
            )

    removed_edges = [removed_edges_by_id[edge_id] for edge_id in sorted(removed_edges_by_id)]
    plan_material = {
        "kept_node_ids": sorted(kept_node_ids),
        "kept_edge_ids": sorted(kept_edge_ids),
        "patch_node_ids": sorted(patch_nodes),
        "patch_edge_ids": sorted(patch_edges),
        "removed_nodes": removed_nodes,
        "removed_edges": removed_edges,
    }
    plan_digest = "sha256:" + hashlib.sha256(
        json.dumps(plan_material, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "schema": "wuyong-code-map.removal-plan.v1",
        "planned_before_merge": True,
        "validation_status": "pass",
        "plan_digest": plan_digest,
        **plan_material,
        "removed_node_ids": [item["id"] for item in removed_nodes],
        "removed_edge_ids": [item["id"] for item in removed_edges],
    }


def merge_development_graph_with_receipt(
    previous: dict[str, Any] | None,
    patch: dict[str, Any],
    plan: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Merge touched ownership and enumerate every removed graph fact."""
    base = dict(previous or {"说明": "development incremental seed", K_EVIDENCE: [], K_NODES: [], K_EDGES: []})
    for key in (K_EVIDENCE, K_NODES, K_EDGES):
        base[key] = list(base.get(key) or [])
    touched = set(plan.get("reparse_files") or plan.get("touched_files") or [])
    deleted = set(plan.get("removed_files") or [])
    owned_paths = touched | deleted
    evidence_by_id = {str(row.get(K_ID)): row for row in base[K_EVIDENCE] if row.get(K_ID)}
    removal_plan = build_development_removal_plan(
        base,
        patch,
        owned_paths=owned_paths,
        evidence_by_id=evidence_by_id,
    )
    kept_node_ids = set(removal_plan["kept_node_ids"])
    kept_edge_ids = set(removal_plan["kept_edge_ids"])
    kept_nodes = [row for row in base[K_NODES] if str(row.get(K_ID)) in kept_node_ids]
    kept_edges = [row for row in base[K_EDGES] if str(row.get(K_ID)) in kept_edge_ids]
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
    merged_node_ids = {str(row.get(K_ID)) for row in merged[K_NODES] if row.get(K_ID)}
    merged_edge_ids = {str(row.get(K_ID)) for row in merged[K_EDGES] if row.get(K_ID)}
    expected_node_ids = set(removal_plan["kept_node_ids"]) | set(removal_plan["patch_node_ids"])
    expected_edge_ids = set(removal_plan["kept_edge_ids"]) | set(removal_plan["patch_edge_ids"])
    if merged_node_ids != expected_node_ids:
        raise CodeMapUpdateError(
            f"merged node IDs diverged from validated removal plan: expected={sorted(expected_node_ids)} actual={sorted(merged_node_ids)}"
        )
    if merged_edge_ids != expected_edge_ids:
        raise CodeMapUpdateError(
            f"merged edge IDs diverged from validated removal plan: expected={sorted(expected_edge_ids)} actual={sorted(merged_edge_ids)}"
        )
    remaining_removed_nodes = sorted(set(removal_plan["removed_node_ids"]) & merged_node_ids)
    remaining_absent_edges = sorted(
        item["id"]
        for item in removal_plan["removed_edges"]
        if item["final_state"] == "absent" and item["id"] in merged_edge_ids
    )
    if remaining_removed_nodes or remaining_absent_edges:
        raise CodeMapUpdateError(
            "validated removals were not executed: "
            f"nodes={remaining_removed_nodes} edges={remaining_absent_edges}"
        )
    receipt = {
        "schema": "wuyong-code-map.removal-receipt.v1",
        "planned_before_merge": True,
        "removal_plan_validation": removal_plan["validation_status"],
        "removal_plan_digest": removal_plan["plan_digest"],
        "explicit_incident_edge_removal": True,
        "removed_nodes": removal_plan["removed_nodes"],
        "removed_edges": removal_plan["removed_edges"],
        "removed_node_ids": removal_plan["removed_node_ids"],
        "removed_edge_ids": removal_plan["removed_edge_ids"],
    }
    return merged, receipt


def merge_development_graph(
    previous: dict[str, Any] | None,
    patch: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any]:
    """Backward-compatible graph-only wrapper for existing callers."""
    merged, _receipt = merge_development_graph_with_receipt(previous, patch, plan)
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
        initial_plan_input, initial_scan_result = _development_scan(repository_root, selected)
    else:
        initial_plan_input = {
            "status": "planned",
            "project_root": str(repository_root),
            "inventory": {"files": []},
            "candidates": {},
            "source_commit": "",
        }
        initial_scan_result = {"status": "read_only_ready", "project_root": str(repository_root), "files": [], "files_read": [], "fingerprint": ""}
    initial_plan = build_development_diff_plan(
        previous,
        initial_scan_result,
        touched_files=selected,
        deleted_files=deleted,
        renamed_files=renamed,
    )
    seed_files = sorted(set(
        list(initial_plan.get("added_files") or [])
        + list(initial_plan.get("changed_files") or [])
        + list(initial_plan.get("removed_files") or [])
    ))
    closure = reverse_dependency_closure(
        previous,
        seed_files,
        max_files=int(getattr(args, "closure_max_files", DEFAULT_REVERSE_DEPENDENCY_MAX_FILES)),
    )
    reparse_files = sorted(
        (set(selected) | set(closure["closure_files"])) - set(deleted)
    )
    initial_plan.update({
        "seed_files": seed_files,
        "closure_files": closure["closure_files"],
        "closure_edge_ids": closure["closure_edge_ids"],
        "closure_depth": 1,
        "closure_truncated": closure["closure_truncated"],
        "closure_total": closure["closure_total"],
        "closure_limit": closure["closure_limit"],
        "closure_edge_total": closure["closure_edge_total"],
        "closure_edge_limit": closure["closure_edge_limit"],
        "closure_status": closure["closure_status"],
        "blind_spots": closure["blind_spots"],
        "reparse_files": reparse_files,
    })

    # A final diff entry whose content hash matches the previous graph is a
    # true no-op.  Do not rewrite graph JSON, metadata, or artifact manifest;
    # callers can compare these flags without relying on mtimes.
    if not seed_files:
        previous_validation = validate_map(previous) if previous is not None else {"status": "pass", "problems": []}
        return {
            "status": "pass",
            "schema": "wuyong-code-map.development-diff-sync.v1",
            "plan": initial_plan,
            "no_op": True,
            "graph_mutated": False,
            "manifest_mutated": False,
            "scan_inventory": list(initial_scan_result.get("files_read", [])),
            "updated_graph": previous,
            "output_json": "",
            "manifest_path": "",
            "full_build_requested": False,
            "requires_full_rebuild": False,
            "removal_receipt": {
                "schema": "wuyong-code-map.removal-receipt.v1",
                "planned_before_merge": False,
                "removal_plan_validation": "not_applicable",
                "explicit_incident_edge_removal": True,
                "removed_nodes": [],
                "removed_edges": [],
                "removed_node_ids": [],
                "removed_edge_ids": [],
            },
            "validation": previous_validation,
            "notes": ["Same-hash development diff is a true no-op; graph and manifest bytes were not rewritten."],
        }

    if reparse_files == selected:
        plan_input, scan_result = initial_plan_input, initial_scan_result
    else:
        plan_input, scan_result = _development_scan(repository_root, reparse_files)
    # The scan result is the deterministic fingerprint source; the digest is
    # intentionally not used to infer deletion.
    patch = static_graph_builder.build_graph_from_inputs(plan_input, None, scan_result)
    patch_validation = validate_map(patch)
    if patch_validation["status"] != "pass":
        raise CodeMapUpdateError(f"development patch graph is invalid: {patch_validation['problems']}")
    plan = build_development_diff_plan(
        previous,
        scan_result,
        touched_files=reparse_files,
        deleted_files=deleted,
        renamed_files=renamed,
    )
    plan.update({
        "touched_files": sorted(set(touched)),
        "direct_files": sorted(set(direct)),
        "seed_files": seed_files,
        "closure_files": closure["closure_files"],
        "closure_edge_ids": closure["closure_edge_ids"],
        "closure_depth": 1,
        "closure_truncated": closure["closure_truncated"],
        "closure_total": closure["closure_total"],
        "closure_limit": closure["closure_limit"],
        "closure_edge_total": closure["closure_edge_total"],
        "closure_edge_limit": closure["closure_edge_limit"],
        "closure_status": closure["closure_status"],
        "blind_spots": closure["blind_spots"],
        "reparse_files": reparse_files,
    })
    merged, removal_receipt = merge_development_graph_with_receipt(previous, patch, plan)
    merged.setdefault("元数据", {})["scan_inventory"] = list(scan_result.get("files_read", []))
    merged["元数据"]["last_incremental_sync"] = "development_diff"
    merged_validation = validate_map(merged)
    if merged_validation["status"] != "pass":
        raise CodeMapUpdateError(f"merged Code Map is invalid: {merged_validation['problems']}")
    result = {
        "status": "pass",
        "schema": "wuyong-code-map.development-diff-sync.v1",
        "plan": plan,
        "no_op": False,
        "graph_mutated": True,
        "manifest_mutated": True,
        "scan_inventory": list(scan_result.get("files_read", [])),
        "updated_graph": merged,
        "output_json": "",
        "full_build_requested": False,
        "requires_full_rebuild": False,
        "removal_receipt": removal_receipt,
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
    parser.add_argument(
        "--closure-max-files",
        type=int,
        default=DEFAULT_REVERSE_DEPENDENCY_MAX_FILES,
        help="Maximum previous-graph reverse dependents reparsed at fixed depth 1",
    )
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
