#!/usr/bin/env python3
"""把 Provider Candidate Bundle 转为 Code Map 中立候选，不直接写 canonical map。"""

from __future__ import annotations

import argparse
import hashlib
import json
import importlib.util
import sys
from pathlib import Path
from typing import Any, Mapping


ALLOWED_PROVIDERS = {"graphify", "code-review-graph", "codegraph"}
ALLOWED_CAPABILITIES = {
    "graphify": {"code-extraction", "document-extraction", "community", "path", "explain", "query"},
    "code-review-graph": {"build", "update", "detect-changes", "diff-impact", "affected-flows", "minimal-context", "test-gaps", "architecture-overview"},
    "codegraph": {"index", "symbol-search", "node-source", "callers", "callees", "impact", "explore", "file-structure"},
}
HUB = Path(__file__).resolve().parents[2] / "wuyong-task-wizard" / "internal-runtime" / "provider-hub"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load Provider Hub contract: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _active_lock_identity(provider_id: str) -> tuple[str, str, str]:
    repository_root = Path(__file__).resolve().parents[2]
    repository_lock = repository_root / "external-projects" / "provider-lock.json"
    if repository_lock.is_file() and not repository_lock.is_symlink():
        payload = json.loads(repository_lock.read_text(encoding="utf-8"))
        digest = "sha256:" + hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    else:
        resolver = _load(HUB / "provider_resolver.py", "_wuyong_code_map_runtime_resolver")
        runtime = resolver.load_runtime(repository_root)
        _catalog, payload, _compatibility = resolver._identity_contracts(runtime, repository_root / ".wuyong-third-party")
        digest = str(runtime.get("lock_digest") or "")
    rows = [item for item in payload.get("providers", []) if isinstance(item, Mapping) and item.get("id") == provider_id]
    if payload.get("schema_version") != "wuyong-provider-lock/v1" or len(rows) != 1:
        raise ValueError("active Provider lock identity is invalid")
    row = rows[0]
    source = row.get("git_commit") or row.get("artifact_sha256_or_registry_integrity")
    return str(row.get("version") or ""), str(source or ""), digest


def adapt(bundle: Mapping[str, Any], receipt: Mapping[str, Any], *, code_revision: str) -> dict[str, Any]:
    if bundle.get("schema_version") != "wuyong-provider-candidate-bundle/v1":
        raise ValueError("unsupported candidate bundle schema")
    provider_id = str(bundle.get("provider_id") or "")
    if provider_id not in ALLOWED_PROVIDERS:
        raise ValueError(f"provider cannot supply Code Map candidates: {provider_id}")
    if receipt.get("schema_version") != "wuyong-provider-receipt/v1" or receipt.get("provider_id") != provider_id:
        raise ValueError("provider receipt identity mismatch")
    if receipt.get("capability") not in ALLOWED_CAPABILITIES[provider_id]:
        raise ValueError("provider capability cannot supply Code Map candidates")
    receipt_contract = _load(HUB / "provider_receipt.py", "_wuyong_code_map_receipt_contract")
    receipt_contract.validate_receipt(receipt)
    adapter_files = {"graphify": "graphify_adapter.py", "code-review-graph": "code_review_graph_adapter.py", "codegraph": "codegraph_adapter.py"}
    adapter_dir = HUB / "adapters"
    if str(adapter_dir) not in sys.path:
        sys.path.insert(0, str(adapter_dir))
    adapter = _load(adapter_dir / adapter_files[provider_id], f"_wuyong_code_map_{provider_id.replace('-', '_')}_adapter")
    if receipt.get("adapter_version") != adapter.ADAPTER_VERSION:
        raise ValueError("provider receipt adapter is incompatible")
    if receipt.get("provider_version") in {None, "", "unknown"} or receipt.get("provider_source_revision") in {None, "", "unknown"}:
        raise ValueError("provider receipt source identity is incomplete")
    locked_version, locked_source, lock_digest = _active_lock_identity(provider_id)
    if (receipt.get("provider_version"), receipt.get("provider_source_revision"), receipt.get("lock_digest")) != (locked_version, locked_source, lock_digest):
        raise ValueError("provider receipt does not match the active Provider lock")
    if receipt.get("background_processes_started") is not False:
        raise ValueError("provider run left or reported a background process")
    if bundle.get("provider_receipt_id") != receipt.get("run_id"):
        raise ValueError("candidate bundle is not bound to receipt")
    if receipt.get("status") != "success" or receipt.get("truncated") or receipt.get("freshness") != "current":
        raise ValueError("incomplete provider run cannot be adopted")
    artifacts = [item for item in receipt.get("artifacts", []) if isinstance(item, Mapping)]
    raw_outputs = [item for item in artifacts if item.get("kind") == "provider-raw-output"]
    bundle_outputs = [item for item in artifacts if item.get("kind") == "provider-candidate-bundle"]
    if len(raw_outputs) != 1 or len(bundle_outputs) != 1 or not all(str(item.get("sha256") or "") for item in [*raw_outputs, *bundle_outputs]):
        raise ValueError("provider receipt lacks unique raw-output and candidate-bundle identities")
    canonical_bundle = json.dumps(bundle, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
    if hashlib.sha256(canonical_bundle).hexdigest() != bundle_outputs[0]["sha256"]:
        raise ValueError("candidate bundle content does not match the Provider receipt")
    requested_revision = str((receipt.get("input_revision") or {}).get("head") or "")
    if not requested_revision:
        raise ValueError("provider receipt revision does not match Code Map revision")
    if requested_revision.casefold() not in {"worktree", "working-tree", "workspace"} and requested_revision != code_revision:
        raise ValueError("provider receipt revision does not match Code Map revision")
    if receipt.get("observed_revision") != code_revision:
        raise ValueError("Provider did not observe the claimed Code Map revision")
    if requested_revision.casefold() in {"worktree", "working-tree", "workspace"} and (not str(code_revision).startswith("worktree:") or not receipt.get("workspace_fingerprint")):
        raise ValueError("working-tree Provider result lacks a bounded content identity")
    evidence_items = [dict(item) for item in bundle.get("evidence_observations", []) if isinstance(item, Mapping) and item.get("id")]
    evidence = {str(item.get("id")): item for item in evidence_items}
    if len(evidence) != len(evidence_items):
        raise ValueError("provider evidence identities are duplicated")
    if any(item.get("provider_receipt_id") != receipt.get("run_id") for item in evidence.values()):
        raise ValueError("provider evidence is not bound to the receipt")
    candidates = []
    candidate_keys: set[str] = set()
    for kind, items in (("node", bundle.get("candidate_nodes", [])), ("edge", bundle.get("candidate_edges", []))):
        for raw in items:
            item = dict(raw)
            if item.get("wuyong_status") != "candidate":
                raise ValueError(f"{kind} candidate is not normalized to candidate status")
            forbidden_authority = {"status", "verification_status", "freshness", "confidence", "risk_score"} & set(item)
            if forbidden_authority:
                raise ValueError(f"{kind} candidate contains unnamespaced authority fields: {', '.join(sorted(forbidden_authority))}")
            refs = [str(value) for value in item.get("evidence_ids", [])]
            if not refs or any(value not in evidence for value in refs):
                raise ValueError(f"{kind} candidate lacks bound evidence observation")
            provider_key = str(item.get("provider_node_id") or item.get("provider_edge_id") or item.get("canonical_key") or item.get("id") or "")
            if not provider_key:
                raise ValueError(f"{kind} candidate lacks provider-local identity")
            # Provider identity is input to a candidate key, never the Wuyong stable ID itself.
            stable_candidate_key = hashlib.sha256(json.dumps([provider_id, kind, provider_key, code_revision], separators=(",", ":")).encode()).hexdigest()
            candidate_key = f"provider-candidate:{stable_candidate_key[:24]}"
            if candidate_key in candidate_keys:
                raise ValueError(f"duplicated Code Map provider candidate identity: {provider_key}")
            candidate_keys.add(candidate_key)
            candidates.append({"candidate_key": candidate_key, "kind": kind, "provider_local_identity": provider_key, "payload": item, "evidence_ids": refs, "status": "candidate", "verification_status": "unverified", "freshness": "current", "code_observation_revision": code_revision, "provider_receipt_id": receipt["run_id"]})
    return {"schema_version": "wuyong-code-map-provider-candidates/v1", "provider_id": provider_id, "provider_receipt_id": receipt["run_id"], "code_revision": code_revision, "candidate_only": True, "candidates": candidates, "evidence_observations": list(evidence.values()), "warnings": list(bundle.get("normalization_warnings", []))}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--receipt", required=True)
    parser.add_argument("--code-revision", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()
    try:
        result = adapt(json.loads(Path(args.bundle).read_text(encoding="utf-8")), json.loads(Path(args.receipt).read_text(encoding="utf-8")), code_revision=args.code_revision)
        text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            print(text)
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "errors": [str(exc)]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
