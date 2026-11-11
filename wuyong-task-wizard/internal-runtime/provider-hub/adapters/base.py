#!/usr/bin/env python3
"""Provider-specific adapters 共用的请求边界；不包含通用图结构。"""

from __future__ import annotations

import json
import os
import stat
import hashlib
from pathlib import Path
from typing import Any, Mapping


ALLOWED_NETWORK = {"offline", "allowed"}
PROVIDER_CAPABILITIES = {
    "graphify": {"code-extraction", "document-extraction", "community", "path", "explain", "query", "handshake"},
    "code-review-graph": {"build", "update", "detect-changes", "diff-impact", "affected-flows", "minimal-context", "test-gaps", "architecture-overview", "handshake"},
    "codegraph": {"index", "symbol-search", "node-source", "callers", "callees", "impact", "explore", "file-structure", "status", "handshake"},
    "xerj": {"handshake"},
    "moli": {"handshake"},
    "archify": {"guide", "validate", "deliver", "visual-check", "compare", "diagram", "architecture-delta", "handshake"},
}


class AdapterError(ValueError):
    pass


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _reject_indirection(path: Path) -> None:
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        if not current.exists():
            continue
        if current.is_symlink():
            raise AdapterError(f"path indirection is forbidden: {current}")
        if os.name == "nt" and getattr(current.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise AdapterError(f"reparse point is forbidden: {current}")


def _safe_child(root: Path, value: str, *, label: str) -> Path:
    raw = Path(value)
    candidate = raw if raw.is_absolute() else root / raw
    lexical = Path(os.path.abspath(candidate))
    if not _inside(lexical, root):
        raise AdapterError(f"{label} escapes its root")
    _reject_indirection(lexical)
    resolved = lexical.resolve(strict=False)
    if not _inside(resolved, root):
        raise AdapterError(f"{label} resolves outside its root")
    return resolved


def validate_request(request: Mapping[str, Any], provider_id: str) -> dict[str, Any]:
    required = {"schema_version", "provider_id", "capability", "workspace_root", "scope", "limits", "network_policy", "background_policy", "artifact_root"}
    missing = sorted(required - request.keys())
    if missing:
        raise AdapterError(f"provider request missing: {', '.join(missing)}")
    unknown_request = set(request) - (required | {"revision", "provider_options"})
    if unknown_request:
        raise AdapterError(f"unknown provider request fields: {', '.join(sorted(unknown_request))}")
    if request["schema_version"] != "wuyong-provider-request/v1":
        raise AdapterError("unsupported provider request schema")
    if request["provider_id"] != provider_id:
        raise AdapterError("provider request identity mismatch")
    if request["capability"] not in PROVIDER_CAPABILITIES[provider_id]:
        raise AdapterError(f"unsupported capability: {request['capability']}")
    revision = request.get("revision") or {}
    if not isinstance(revision, Mapping) or any(key not in {"base", "head"} for key in revision):
        raise AdapterError("revision must contain only base/head")
    if any(not isinstance(value, str) or len(value) > 512 or "\x00" in value for value in revision.values()):
        raise AdapterError("revision values must be bounded strings")
    capability = str(request["capability"])
    if provider_id != "archify" and capability != "handshake":
        if not isinstance(request.get("revision"), Mapping) or not str(revision.get("head") or ""):
            raise AdapterError("stateful Provider requests require a non-empty revision.head")
        delta_capabilities = {"detect-changes", "diff-impact", "affected-flows", "minimal-context", "test-gaps"}
        if provider_id == "code-review-graph" and capability in delta_capabilities and not str(revision.get("base") or ""):
            raise AdapterError("delta Provider requests require a non-empty revision.base")
    workspace_raw = Path(str(request["workspace_root"]))
    artifact_raw = Path(str(request["artifact_root"]))
    if not workspace_raw.is_absolute() or not artifact_raw.is_absolute():
        raise AdapterError("workspace_root and artifact_root must be absolute")
    _reject_indirection(Path(os.path.abspath(workspace_raw)))
    _reject_indirection(Path(os.path.abspath(artifact_raw)))
    workspace = workspace_raw.resolve(strict=True)
    artifact = artifact_raw.resolve(strict=False)
    if not artifact.is_absolute():
        raise AdapterError("artifact_root must be absolute")
    if _inside(workspace, artifact):
        raise AdapterError("artifact_root cannot equal or contain workspace_root")
    if request["background_policy"] != "forbidden":
        raise AdapterError("background_policy must be forbidden")
    if request["network_policy"] not in ALLOWED_NETWORK:
        raise AdapterError("invalid network policy")
    limits = request["limits"]
    if not isinstance(limits, Mapping):
        raise AdapterError("limits must be an object")
    ceilings = {"max_files": 10000, "max_nodes": 100000, "max_output_bytes": 64 * 1024 * 1024, "timeout_seconds": 1800}
    if set(limits) != set(ceilings):
        raise AdapterError("limits fields do not match the request contract")
    for key, ceiling in ceilings.items():
        value = limits.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0 or value > ceiling:
            raise AdapterError(f"invalid limit: {key}")
    scope = request["scope"]
    if not isinstance(scope, Mapping):
        raise AdapterError("scope must be an object")
    if set(scope) != {"include", "exclude", "no_touch"}:
        raise AdapterError("scope fields do not match the request contract")
    for key in ("include", "exclude", "no_touch"):
        values = scope.get(key, [])
        if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
            raise AdapterError(f"scope.{key} must be a string array")
        for value in values:
            candidate = Path(value)
            if candidate.is_absolute() or ".." in candidate.parts:
                raise AdapterError(f"scope.{key} contains unsafe path: {value}")
            _safe_child(workspace, value, label=f"scope.{key}")
    vcs_metadata = workspace / ".git"
    if _inside(artifact, vcs_metadata) or _inside(vcs_metadata, artifact):
        raise AdapterError("artifact_root overlaps Git metadata")
    scope_blocked = [workspace / value for value in [*scope.get("exclude", []), *scope.get("no_touch", [])]]
    if any(_inside(artifact, blocked) or _inside(blocked, artifact) for blocked in scope_blocked):
        raise AdapterError("artifact_root overlaps exclude/no_touch scope")
    options = request.get("provider_options") or {}
    if not isinstance(options, Mapping):
        raise AdapterError("provider_options must be an object")
    allowed_options = {"query", "source", "target", "path", "diagram_type", "input_path", "output_path", "base_path", "head_path"}
    unknown = set(options) - allowed_options
    if unknown:
        raise AdapterError(f"unknown provider options: {', '.join(sorted(unknown))}")
    option_limits = {"query": 4096, "source": 1024, "target": 1024, "path": 2048, "diagram_type": 64, "input_path": 4096, "output_path": 4096, "base_path": 4096, "head_path": 4096}
    for key, value in options.items():
        if not isinstance(value, str) or "\x00" in value or len(value) > option_limits[key]:
            raise AdapterError(f"provider_options.{key} must be a bounded string")
    if options.get("diagram_type") and options["diagram_type"] not in {"architecture", "workflow", "sequence", "dataflow", "lifecycle"}:
        raise AdapterError("provider_options.diagram_type is unsupported")
    no_touch = [workspace / value for value in scope.get("no_touch", [])]
    for key in ("input_path", "base_path", "head_path"):
        if not options.get(key):
            continue
        candidate = Path(str(options[key]))
        relative_root = artifact if request.get("provider_id") == "archify" and request.get("capability") == "visual-check" and key == "input_path" else workspace
        if candidate.is_absolute():
            candidate = Path(os.path.abspath(candidate))
            if not (_inside(candidate, workspace) or _inside(candidate, artifact)):
                raise AdapterError(f"provider_options.{key} escapes workspace and artifact_root")
            _reject_indirection(candidate)
            resolved = candidate.resolve(strict=False)
            if not (_inside(resolved, workspace) or _inside(resolved, artifact)):
                raise AdapterError(f"provider_options.{key} resolves outside workspace and artifact_root")
            candidate = resolved
        else:
            candidate = _safe_child(relative_root, str(candidate), label=f"provider_options.{key}")
        if not (_inside(candidate, workspace) or _inside(candidate, artifact)):
            raise AdapterError(f"provider_options.{key} escapes workspace and artifact_root")
        if _inside(candidate, workspace) and any(_inside(candidate, blocked) for blocked in no_touch):
            raise AdapterError(f"provider_options.{key} enters no_touch")
        if request.get("provider_id") == "archify" and request.get("capability") == "visual-check" and key == "input_path" and not _inside(candidate, artifact):
            raise AdapterError("Archify visual-check input must be inside artifact_root because it creates sidecars")
    if options.get("path"):
        candidate = Path(str(options["path"]))
        if candidate.is_absolute() or ".." in candidate.parts:
            raise AdapterError("provider_options.path must be a safe workspace-relative path")
        candidate = _safe_child(workspace, str(candidate), label="provider_options.path")
        if any(_inside(candidate, blocked) or _inside(blocked, candidate) for blocked in no_touch):
            raise AdapterError("provider_options.path enters no_touch")
    if options.get("output_path"):
        output = Path(str(options["output_path"]))
        if output.is_absolute():
            output = Path(os.path.abspath(output))
            if not _inside(output, artifact):
                raise AdapterError("provider_options.output_path escapes artifact_root")
            _reject_indirection(output)
            if not _inside(output.resolve(strict=False), artifact):
                raise AdapterError("provider_options.output_path resolves outside artifact_root")
        else:
            _safe_child(artifact, str(output), label="provider_options.output_path")
    result = dict(request)
    result["workspace_root"] = str(workspace)
    result["artifact_root"] = str(artifact)
    return result


def bounded_scope_root(request: Mapping[str, Any]) -> str:
    workspace = Path(str(request["workspace_root"]))
    scope = request["scope"]
    includes = list(scope.get("include") or [])
    if len(includes) > 1:
        raise AdapterError("native provider accepts only one bounded include root per run")
    selected = _safe_child(workspace, includes[0], label="scope.include") if includes else workspace
    blocked = [_safe_child(workspace, item, label="scope exclusion") for item in [*scope.get("exclude", []), *scope.get("no_touch", [])]]
    if any(_inside(item, selected) or _inside(selected, item) for item in blocked):
        raise AdapterError("native provider cannot enforce an exclusion/no_touch inside its selected root")
    return str(selected)


def require_unfiltered_repository_scope(request: Mapping[str, Any]) -> None:
    scope = request["scope"]
    if scope.get("include") or scope.get("exclude") or scope.get("no_touch"):
        raise AdapterError("native provider cannot enforce filtered repository scope for this capability")


def fixture_argv(runtime: Mapping[str, Any], request_path: Path, output_path: Path) -> list[str]:
    """Fixture 与真实 adapter handshake 共用的受控 JSON 协议入口。"""
    executable = str(runtime["executable"])
    suffix = Path(executable).suffix.casefold()
    if suffix == ".py":
        interpreter = str(runtime.get("interpreter") or os.environ.get("PYTHON", "") or __import__("sys").executable)
        return [interpreter, executable, "--request", str(request_path), "--output", str(output_path)]
    if suffix in {".js", ".cjs", ".mjs"}:
        interpreter = str(runtime.get("interpreter") or "")
        if not interpreter:
            raise AdapterError("JavaScript fixture requires the managed Node interpreter")
        return [interpreter, executable, "--request", str(request_path), "--output", str(output_path)]
    return [executable, "--request", str(request_path), "--output", str(output_path)]


def executable_prefix(runtime: Mapping[str, Any]) -> list[str]:
    executable = str(runtime["executable"])
    interpreter = str(runtime.get("interpreter") or "")
    return [interpreter, executable] if interpreter else [executable]


def option(request: Mapping[str, Any], name: str, default: str = "") -> str:
    options = request.get("provider_options")
    if not isinstance(options, Mapping):
        return default
    value = options.get(name, default)
    if not isinstance(value, str):
        raise AdapterError(f"provider_options.{name} must be a string")
    return value


def required_option(request: Mapping[str, Any], name: str) -> str:
    value = option(request, name)
    if not value:
        raise AdapterError(f"provider_options.{name} is required for this capability")
    return value


def normalize_bundle(provider_id: str, receipt_id: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    mapping_arrays = ("nodes", "edges", "impacts", "test_gaps", "communities", "code_business_links", "evidence_observations")
    for key in mapping_arrays:
        value = raw.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
            raise ValueError(f"provider output {key} must be an object array")
    if not isinstance(raw.get("confidence", []), list):
        raise ValueError("provider output confidence must be an array")
    if not isinstance(raw.get("unresolved_identities", []), list):
        raise ValueError("provider output unresolved_identities must be an array")
    if not isinstance(raw.get("warnings", []), list) or not all(isinstance(item, str) for item in raw.get("warnings", [])):
        raise ValueError("provider output warnings must be a string array")
    if raw.get("truncation") is not None and not isinstance(raw.get("truncation"), Mapping):
        raise ValueError("provider output truncation must be an object")
    status_map = {"EXTRACTED": "extracted", "INFERRED": "inferred", "AMBIGUOUS": "ambiguous"}
    raw_digest = hashlib.sha256(json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    output_evidence_id = f"evidence:provider-output:{raw_digest[:24]}"
    observations = []
    for value in raw.get("evidence_observations", []) or []:
        if not isinstance(value, Mapping):
            continue
        item = dict(value)
        if "provider_receipt_id" in item and item["provider_receipt_id"] != receipt_id:
            item["provider_raw_provider_receipt_id"] = item["provider_receipt_id"]
        item["provider_receipt_id"] = receipt_id
        observations.append(item)
    if not any(item.get("id") == output_evidence_id for item in observations):
        observations.append({"id": output_evidence_id, "kind": "provider-structured-output", "sha256": raw_digest, "provider_receipt_id": receipt_id})

    def candidate_items(values: Any, **extra: Any) -> list[dict[str, Any]]:
        result = []
        for value in values or []:
            item = dict(value)
            for field in ("status", "verification_status", "freshness", "wuyong_status", "confidence", "risk_score"):
                if field in item:
                    item[f"provider_raw_{field}"] = item.pop(field)
            item["evidence_ids"] = list(dict.fromkeys([*[str(evidence) for evidence in item.get("evidence_ids", []) if evidence], output_evidence_id]))
            item.update(extra)
            result.append(item)
        return result

    nodes = []
    seen_nodes: dict[str, str] = {}
    duplicate_warnings: list[str] = []
    for item in raw.get("nodes", []):
        candidate = dict(item)
        raw_status = candidate.pop("status", None)
        raw_confidence = candidate.pop("confidence", None)
        raw_freshness = candidate.pop("freshness", None)
        raw_verification = candidate.pop("verification_status", None)
        candidate["provider_node_id"] = str(candidate.pop("id", candidate.get("provider_node_id", "")))
        if not candidate["provider_node_id"]:
            raise ValueError("provider node lacks a provider-local identity")
        extraction_status = raw_confidence if str(raw_confidence).upper() in status_map else raw_status
        candidate["provider_extraction_status"] = status_map.get(str(extraction_status or "INFERRED").upper(), "inferred")
        candidate["provider_raw_status"] = raw_status
        candidate["provider_raw_confidence"] = raw_confidence
        candidate["provider_raw_freshness"] = raw_freshness
        candidate["provider_raw_verification_status"] = raw_verification
        candidate["wuyong_status"] = "candidate"
        candidate["confidence_ceiling"] = "possible" if candidate["provider_extraction_status"] != "extracted" else "likely"
        candidate["evidence_ids"] = list(dict.fromkeys([*[str(evidence) for evidence in candidate.get("evidence_ids", []) if evidence], output_evidence_id]))
        identity_digest = hashlib.sha256(json.dumps(candidate, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        previous_digest = seen_nodes.get(candidate["provider_node_id"])
        if previous_digest is not None:
            if previous_digest != identity_digest:
                raise ValueError(f"provider node identity collision: {candidate['provider_node_id']}")
            duplicate_warnings.append(f"deduplicated identical provider node: {candidate['provider_node_id']}")
            continue
        seen_nodes[candidate["provider_node_id"]] = identity_digest
        nodes.append(candidate)
    unresolved = list(raw.get("unresolved_identities", []))
    unresolved.extend({"provider_node_id": item["provider_node_id"], "reason": "ambiguous provider identity"} for item in nodes if item["provider_extraction_status"] == "ambiguous")
    edges = []
    seen_edge_ids: dict[str, str] = {}
    for raw_edge in raw.get("edges", []) or []:
        edge = dict(raw_edge)
        raw_status = edge.pop("status", None)
        raw_confidence = edge.pop("confidence", None)
        raw_freshness = edge.pop("freshness", None)
        raw_verification = edge.pop("verification_status", None)
        explicit_edge_id = edge.pop("id", edge.get("provider_edge_id") or edge.get("canonical_key") or "")
        if not explicit_edge_id:
            edge_identity = {key: edge.get(key) for key in ("source", "target", "from", "to", "relation", "type", "source_file", "file_path", "locator")}
            explicit_edge_id = "derived-edge:" + hashlib.sha256(json.dumps([provider_id, edge_identity], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24]
        edge["provider_edge_id"] = str(explicit_edge_id)
        extraction_status = raw_confidence if str(raw_confidence).upper() in status_map else raw_status
        edge["provider_extraction_status"] = status_map.get(str(extraction_status or "INFERRED").upper(), "inferred")
        edge["provider_raw_status"] = raw_status
        edge["provider_raw_confidence"] = raw_confidence
        edge["provider_raw_freshness"] = raw_freshness
        edge["provider_raw_verification_status"] = raw_verification
        edge["wuyong_status"] = "candidate"
        edge["confidence_ceiling"] = "possible" if edge["provider_extraction_status"] != "extracted" else "likely"
        edge["evidence_ids"] = list(dict.fromkeys([*[str(evidence) for evidence in edge.get("evidence_ids", []) if evidence], output_evidence_id]))
        identity_digest = hashlib.sha256(json.dumps(edge, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        previous_digest = seen_edge_ids.get(edge["provider_edge_id"])
        if previous_digest is not None:
            if previous_digest != identity_digest:
                raise ValueError(f"provider edge identity collision: {edge['provider_edge_id']}")
            duplicate_warnings.append(f"deduplicated identical provider edge: {edge['provider_edge_id']}")
            continue
        seen_edge_ids[edge["provider_edge_id"]] = identity_digest
        if edge["provider_extraction_status"] == "ambiguous":
            unresolved.append({"provider_edge_id": edge["provider_edge_id"], "source": edge.get("source", edge.get("from")), "target": edge.get("target", edge.get("to")), "reason": "ambiguous provider relationship"})
        edges.append(edge)
    return {
        "schema_version": "wuyong-provider-candidate-bundle/v1",
        "provider_id": provider_id,
        "provider_receipt_id": receipt_id,
        "candidate_nodes": nodes,
        "candidate_edges": edges,
        "candidate_impacts": candidate_items(raw.get("impacts", []), wuyong_status="candidate"),
        "candidate_test_gaps": candidate_items(raw.get("test_gaps", []), wuyong_status="candidate"),
        "candidate_communities": candidate_items(raw.get("communities", []), wuyong_status="candidate", auto_admit=False),
        "candidate_code_business_links": candidate_items(raw.get("code_business_links", []), status="review_required"),
        "evidence_observations": observations,
        "provider_confidence": list(raw.get("confidence", [])),
        "unresolved_identities": unresolved,
        "normalization_warnings": [*list(raw.get("warnings", [])), *duplicate_warnings],
        "truncation": dict(raw.get("truncation", {})) if isinstance(raw.get("truncation"), Mapping) else {},
    }
