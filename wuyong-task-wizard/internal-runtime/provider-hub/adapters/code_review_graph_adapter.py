from base import executable_prefix, fixture_argv, normalize_bundle, require_unfiltered_repository_scope, validate_request

PROVIDER_ID = "code-review-graph"
ADAPTER_VERSION = "1.0.0"
OUTPUT_OPTIONAL_CAPABILITIES = {"handshake", "build", "update"}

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
    argv = [*executable_prefix(runtime), command, "--repo", request["workspace_root"]]
    base = str((request.get("revision") or {}).get("base") or "")
    if base and command in {"update", "detect-changes"}:
        argv.extend(["--base", base])
    return argv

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
