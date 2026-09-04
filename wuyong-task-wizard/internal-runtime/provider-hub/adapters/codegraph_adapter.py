from base import executable_prefix, fixture_argv, normalize_bundle, option, required_option, require_unfiltered_repository_scope, validate_request

PROVIDER_ID = "codegraph"
ADAPTER_VERSION = "1.0.0"
OUTPUT_OPTIONAL_CAPABILITIES = {"handshake", "index"}

def _node(value, prefix="symbol"):
    item = dict(value) if isinstance(value, dict) else {"name": str(value)}
    if "filePath" in item and "file_path" not in item:
        item["file_path"] = item.pop("filePath")
    if "startLine" in item and "start_line" not in item:
        item["start_line"] = item.pop("startLine")
    if "endLine" in item and "end_line" not in item:
        item["end_line"] = item.pop("endLine")
    if item.get("path") and not item.get("file_path"):
        item["file_path"] = item["path"]
    identity = item.get("id") or item.get("path") or "|".join(str(item.get(key) or "") for key in ("file_path", "name", "startLine"))
    item["id"] = str(identity or f"{prefix}:unresolved")
    item.setdefault("label", item.get("name") or item.get("path") or item["id"])
    return item

def build_argv(runtime, request_path, output_path):
    if runtime.get("execution_protocol") == "fixture-json-v1":
        return fixture_argv(runtime, request_path, output_path)
    import json
    request = json.loads(request_path.read_text(encoding="utf-8"))
    capability = request["capability"]
    prefix = executable_prefix(runtime)
    if capability == "handshake":
        return [*prefix, "--version"]
    require_unfiltered_repository_scope(request)
    if capability == "index":
        from pathlib import Path
        bridge = Path(__file__).resolve().parent / "codegraph_index_bridge.cjs"
        module = Path(str(runtime.get("library_entry") or ""))
        if not module.is_file():
            raise ValueError("CodeGraph managed library entry is unavailable")
        interpreter = str(runtime.get("library_interpreter") or "")
        if not interpreter:
            raise ValueError("CodeGraph managed bundled Node interpreter is required")
        return [interpreter, str(bridge), str(module), request["workspace_root"]]
    if capability == "status":
        return [*prefix, "status", request["workspace_root"], "--json"]
    if capability == "file-structure":
        argv = [*prefix, "files", "--path", request["workspace_root"], "--json"]
        if option(request, "path"):
            argv.extend(["--filter", option(request, "path")])
        return argv
    commands = {"symbol-search": "query", "node-source": "node", "callers": "callers", "callees": "callees", "impact": "impact", "explore": "explore"}
    argv = [*prefix, commands[capability], required_option(request, "query"), "--path", request["workspace_root"]]
    if capability not in {"node-source", "explore"}:
        argv.append("--json")
    return argv

def normalize(receipt_id, raw):
    value = dict(raw)
    symbol = value.get("symbol")
    if "callers" in value:
        callers = [_node(item, "caller") for item in value.get("callers", [])] if isinstance(value.get("callers"), list) else []
        value["nodes"] = [*value.get("nodes", []), *callers]
        value["edges"] = [*value.get("edges", []), *[{"id": f"caller:{item.get('id')}->{symbol}", "from": item.get("id") or item.get("name"), "to": symbol, "type": "calls"} for item in callers]]
    if "callees" in value:
        callees = [_node(item, "callee") for item in value.get("callees", [])] if isinstance(value.get("callees"), list) else []
        value["nodes"] = [*value.get("nodes", []), *callees]
        value["edges"] = [*value.get("edges", []), *[{"id": f"callee:{symbol}->{item.get('id')}", "from": symbol, "to": item.get("id") or item.get("name"), "type": "calls"} for item in callees]]
    if "affected" in value:
        affected = value.get("affected") if isinstance(value.get("affected"), list) else []
        impacts = []
        for item in affected:
            if not isinstance(item, dict):
                continue
            normalized = _node(item, "affected")
            normalized["provider_local_identity"] = normalized["id"]
            normalized["provider_risk_score"] = value.get("risk_score")
            impacts.append(normalized)
        value["impacts"] = [*value.get("impacts", []), *impacts]
    return normalize_bundle(PROVIDER_ID, receipt_id, value)

def collect_output(request, output_path, stdout_text, state_root):
    import json
    capability = request["capability"]
    if capability in {"node-source", "explore"} and stdout_text:
        query = str((request.get("provider_options") or {}).get("query") or "")
        return {"nodes": [{"id": query, "label": query, "source_text": stdout_text, "status": "EXTRACTED"}], "edges": []}
    if not stdout_text:
        return None
    try:
        value = json.loads(stdout_text)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if isinstance(value, list):
        if capability == "symbol-search":
            nodes = []
            for result in value:
                if isinstance(result, dict) and isinstance(result.get("node"), dict):
                    nodes.append({**_node(result["node"]), "provider_score": result.get("score")})
                else:
                    nodes.append(_node(result))
            return {"nodes": nodes, "edges": []}
        if capability == "file-structure":
            return {"nodes": [_node(item, "file") for item in value], "edges": []}
        return {"nodes": [], "edges": [], "result": value}
    return value if isinstance(value, dict) else None
