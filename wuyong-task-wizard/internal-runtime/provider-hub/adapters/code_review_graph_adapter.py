from base import executable_prefix, fixture_argv, normalize_bundle, require_unfiltered_repository_scope, validate_request

PROVIDER_ID = "code-review-graph"
ADAPTER_VERSION = "1.1.0"
OUTPUT_OPTIONAL_CAPABILITIES = {"handshake"}

# Use the same upstream API as the native CLI, retaining its full postprocess
# defaults. The CLI exits zero even for partial builds and can omit the reason;
# preserving its structured result lets the runner verify completion honestly.
# Neither embeddings nor an external service is requested by this bridge.
def _run_build_bridge(capability, workspace_root, base):
    import contextlib
    import json
    import sys
    from code_review_graph.tools.build import build_or_update_graph
    with contextlib.redirect_stdout(sys.stderr):
        result = build_or_update_graph(full_rebuild=capability == "build",
            repo_root=workspace_root, base=base or None, postprocess="full")
    if not isinstance(result, dict) or result.get("status") not in {"ok", "partial", "error"}:
        raise ValueError("code-review-graph returned an invalid build result")
    print(json.dumps(result, ensure_ascii=False))

def build_argv(runtime, request_path, output_path):
    if runtime.get("execution_protocol") == "fixture-json-v1":
        return fixture_argv(runtime, request_path, output_path)
    import json
    request = json.loads(request_path.read_text(encoding="utf-8"))
    capability = request["capability"]
    commands = {"build": "build", "update": "update", "detect-changes": "detect-changes", "diff-impact": "detect-changes", "affected-flows": "detect-changes", "minimal-context": "detect-changes", "test-gaps": "detect-changes", "architecture-overview": "architecture", "handshake": "--version"}
    command = commands[capability]
    if capability == "handshake":
        return [*executable_prefix(runtime), "--version"]
    require_unfiltered_repository_scope(request)
    base = str((request.get("revision") or {}).get("base") or "")
    if command in {"build", "update"}:
        from pathlib import Path
        interpreter = str(runtime.get("interpreter") or "")
        if not interpreter:
            raise ValueError("managed code-review-graph interpreter is required for build/update")
        return [interpreter, str(Path(__file__).resolve(strict=True)), command, request["workspace_root"], base]
    argv = [*executable_prefix(runtime), command, "--repo", request["workspace_root"]]
    if base and command in {"update", "detect-changes"}:
        argv.extend(["--base", base])
    return argv

def validate_completion(request, stdout_text, stderr_text, raw):
    """Reject explicit upstream incomplete results, not ordinary warnings."""
    if request["capability"] not in {"build", "update"}:
        return
    if isinstance(raw, dict):
        status = raw.get("status")
        if status in {"partial", "error", "failed"}:
            raise ValueError(f"code-review-graph reported incomplete {request['capability']}: {status}")
        if raw.get("errors") or raw.get("postprocess_failed") is True or raw.get("postprocess_contended") is True:
            raise ValueError("code-review-graph reported failed files or incomplete postprocessing")
    # Also recognize the pinned CLI's exact failure summaries in fixture and
    # compatibility executions. Other stderr warnings do not imply failure.
    import re
    if re.search(r"(?m)^Errors: [1-9][0-9]*\s*$", stdout_text) or re.search(
        r"(?m)^Warning: [1-9][0-9]* file\(s\) failed to parse and were not updated:", stderr_text
    ):
        raise ValueError("code-review-graph reported files that failed to parse")

def normalize(receipt_id, raw):
    value = dict(raw)
    changed = value.get("changed_functions") if isinstance(value.get("changed_functions"), list) else []
    value["nodes"] = [*value.get("nodes", []), *[dict(item, id=item.get("id") or item.get("qualified_name") or item.get("name") or f"changed:{index}") for index, item in enumerate(changed) if isinstance(item, dict)]]
    affected = value.get("affected_flows") if isinstance(value.get("affected_flows"), list) else []
    priorities = value.get("review_priorities") if isinstance(value.get("review_priorities"), list) else []
    impacts = [dict(item, impact_kind="affected-flow") for item in affected if isinstance(item, dict)]
    impacts.extend(dict(item, impact_kind="review-priority") for item in priorities if isinstance(item, dict))
    if value.get("risk_score") is not None:
        impacts.append({"impact_kind": "provider-risk-ranking", "provider_risk_score": value.get("risk_score")})
    if value.get("architecture_overview"):
        impacts.append({"impact_kind": "architecture-overview-candidate", "summary": value["architecture_overview"]})
    value["impacts"] = [*value.get("impacts", []), *impacts]
    if value.get("functions_truncated") is True:
        value["truncation"] = {**(value.get("truncation") if isinstance(value.get("truncation"), dict) else {}), "changed_functions": {"truncated": True}}
    return normalize_bundle(PROVIDER_ID, receipt_id, value)

def collect_output(request, output_path, stdout_text, state_root):
    import json
    try:
        value = json.loads(stdout_text)
        return value if isinstance(value, dict) else {"nodes": [], "edges": [], "result": value}
    except (TypeError, ValueError, json.JSONDecodeError):
        if request["capability"] == "architecture-overview" and stdout_text:
            return {"nodes": [], "edges": [], "architecture_overview": stdout_text}
        if "No changes detected" in stdout_text:
            return {"nodes": [], "edges": [], "impacts": [], "test_gaps": [], "honest_zero": True, "summary": stdout_text}
        return None


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 4 or sys.argv[1] not in {"build", "update"}:
        raise SystemExit("usage: code_review_graph_adapter.py {build|update} WORKSPACE BASE")
    _run_build_bridge(sys.argv[1], sys.argv[2], sys.argv[3])
