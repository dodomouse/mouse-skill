from base import _safe_child, bounded_scope_root, executable_prefix, fixture_argv, normalize_bundle, required_option, validate_request

PROVIDER_ID = "graphify"
ADAPTER_VERSION = "1.1.3"
OUTPUT_OPTIONAL_CAPABILITIES = {"handshake"}
REQUIRED_OFFLINE_CAPABILITIES = {
    "code-graph-extraction",
    "document-extraction",
    "markdown-document-extraction",
    "pdf-document-extraction",
    "source-anchored-document-candidates",
}
OPTIONAL_SEPARATELY_AUTHORIZED_CAPABILITIES = {
    "model-assisted-semantic-enrichment",
    "office-extraction",
}

def build_argv(runtime, request_path, output_path):
    if runtime.get("execution_protocol") == "fixture-json-v1":
        return fixture_argv(runtime, request_path, output_path)
    import json
    request = json.loads(request_path.read_text(encoding="utf-8"))
    command = request["capability"]
    prefix = executable_prefix(runtime)
    state_root = str(runtime["provider_state_root"])
    if command == "handshake":
        return [*prefix, "--version"]
    if command == "document-extraction" and request["network_policy"] == "offline":
        from pathlib import Path
        interpreter = str(runtime.get("interpreter") or "")
        if not interpreter:
            raise ValueError("managed Graphify interpreter is required for offline document extraction")
        bridge = Path(__file__).with_name("graphify_document_bridge.py").resolve(strict=True)
        return [interpreter, str(bridge), "--request", str(request_path), "--output", str(output_path)]
    if command == "code-extraction":
        return [*prefix, "extract", bounded_scope_root(request), "--code-only", "--out", state_root]
    if command == "document-extraction":
        return [*prefix, "extract", bounded_scope_root(request), "--out", state_root]
    if command == "community":
        # The pinned release has no community CLI command. Perform an identity
        # handshake, then derive candidates from its already bounded graph.
        return [*prefix, "--version"]
    if command in {"query", "explain"}:
        return [*prefix, command, required_option(request, "query"), "--graph", str(__import__("pathlib").Path(state_root) / "graphify-out" / "graph.json")]
    if command == "path":
        return [*prefix, "path", required_option(request, "source"), required_option(request, "target"), "--graph", str(__import__("pathlib").Path(state_root) / "graphify-out" / "graph.json")]
    raise ValueError(f"unsupported Graphify native capability: {command}")

def normalize(receipt_id, raw):
    return normalize_bundle(PROVIDER_ID, receipt_id, raw)

def collect_output(request, output_path, stdout_text, state_root):
    import json
    if request["capability"] in {"code-extraction", "document-extraction"}:
        graph = _safe_child(state_root, "graphify-out/graph.json", label="Graphify graph output")
        if graph.is_file():
            if graph.is_symlink() or graph.stat().st_size > request["limits"]["max_output_bytes"]:
                raise ValueError("Graphify graph output is indirect or exceeds the output limit")
            raw = json.loads(graph.read_text(encoding="utf-8"))
            if "links" in raw and "edges" not in raw:
                raw["edges"] = raw.pop("links")
            return raw
    if request["capability"] == "community":
        graph = _safe_child(state_root, "graphify-out/graph.json", label="Graphify graph output")
        if not graph.is_file() or graph.is_symlink() or graph.stat().st_size > request["limits"]["max_output_bytes"]:
            raise ValueError("Graphify community query requires a current bounded managed graph")
        raw = json.loads(graph.read_text(encoding="utf-8"))
        communities = raw.get("communities") if isinstance(raw, dict) else None
        if not isinstance(communities, list):
            grouped = {}
            for node in raw.get("nodes", []) if isinstance(raw, dict) else []:
                if not isinstance(node, dict):
                    continue
                identity = node.get("community_id", node.get("community"))
                if identity not in {None, ""}:
                    grouped.setdefault(str(identity), []).append(str(node.get("id") or ""))
            communities = [{"id": key, "member_provider_node_ids": values} for key, values in sorted(grouped.items())]
        query = str((request.get("provider_options") or {}).get("query") or "").casefold()
        if query:
            communities = [item for item in communities if query in json.dumps(item, ensure_ascii=False).casefold()]
        return {"nodes": [], "edges": [], "communities": communities}
    return {"nodes": [], "edges": [], "summary": stdout_text} if stdout_text else None
