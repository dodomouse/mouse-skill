from base import executable_prefix, fixture_argv, normalize_bundle, option, required_option, validate_request

PROVIDER_ID = "archify"
ADAPTER_VERSION = "1.1.0"
OUTPUT_OPTIONAL_CAPABILITIES = {"handshake"}

def build_argv(runtime, request_path, output_path):
    if runtime.get("execution_protocol") == "fixture-json-v1":
        return fixture_argv(runtime, request_path, output_path)
    import json
    request = json.loads(request_path.read_text(encoding="utf-8"))
    capability = request["capability"]
    prefix = executable_prefix(runtime)
    from pathlib import Path
    def workspace_path(name):
        raw = Path(required_option(request, name))
        return str(raw if raw.is_absolute() else Path(request["workspace_root"]) / raw)
    def artifact_path(name):
        raw = Path(required_option(request, name))
        return str(raw if raw.is_absolute() else Path(request["artifact_root"]) / raw)
    def readable_path(name, *, artifact_default=False):
        raw = Path(required_option(request, name))
        if raw.is_absolute():
            return str(raw)
        return str((Path(request["artifact_root"]) if artifact_default else Path(request["workspace_root"])) / raw)
    if capability == "handshake":
        # Archify 3 rejects doctor options; the hub treats this bounded textual
        # readiness response as optional structured output for handshake only.
        return [*prefix, "doctor"]
    if capability in {"validate", "deliver"}:
        argv = [*prefix, capability, required_option(request, "diagram_type"), workspace_path("input_path")]
        if capability == "deliver":
            argv.append(artifact_path("output_path"))
        return [*argv, "--json"]
    if capability == "visual-check":
        return [*prefix, "visual-check", readable_path("input_path", artifact_default=True), "--json"]
    if capability in {"compare", "architecture-delta"}:
        return [*prefix, "compare", "architecture", workspace_path("base_path"), workspace_path("head_path"), artifact_path("output_path"), "--json"]
    if capability in {"guide", "diagram"}:
        return [*prefix, "guide", required_option(request, "diagram_type"), "--json"]
    raise ValueError(f"unsupported Archify native capability: {capability}")

def normalize(receipt_id, raw):
    normalized = raw
    if raw.get("mode") == "recommendation" and isinstance(raw.get("confidence"), str):
        # Native guide confidence rates recipe matching, not code evidence.
        # Keep its original meaning instead of passing the scalar to the
        # candidate bundle's array-shaped evidence-confidence contract.
        normalized = dict(raw)
        normalized["confidence"] = [{"kind": "scenario-recommendation", "value": raw["confidence"]}]
    bundle = normalize_bundle(PROVIDER_ID, receipt_id, normalized)
    if raw.get("mode") in {"recommendation", "list"}:
        bundle["guide_result"] = raw
    artifacts = []
    for key in ("output", "_wuyong_artifacts"):
        value = raw.get(key)
        if isinstance(value, str) and value:
            artifacts.append({"path": value, "kind": "diagram-output"})
        elif isinstance(value, dict):
            path = value.get("path") or value.get("output")
            if path:
                artifacts.append({"path": str(path), "kind": "diagram-output"})
            for sidecar in value.get("sidecars", []) if isinstance(value.get("sidecars"), list) else []:
                artifacts.append({"path": str(sidecar), "kind": "diagram-sidecar"})
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and item.get("path"):
                    artifacts.append({"path": str(item["path"]), "kind": str(item.get("kind") or "diagram-output")})
    unique = {}
    for item in artifacts:
        unique[(item["path"], item["kind"])] = item
    bundle["diagram_artifacts"] = list(unique.values())
    bundle["validation_receipt"] = raw if raw.get("command") == "validate" else raw.get("validation")
    return bundle


def collect_output(request, output_path, stdout_text, state_root):
    import json
    from pathlib import Path
    if not stdout_text:
        return None
    raw = json.loads(stdout_text)
    if not isinstance(raw, dict):
        raise ValueError("Archify JSON output must be an object")
    capability = request["capability"]
    options = request.get("provider_options") or {}
    artifact_root = Path(request["artifact_root"])
    generated = []
    if capability in {"deliver", "compare", "architecture-delta"}:
        requested = Path(str(options.get("output_path") or ""))
        delivered = requested if requested.is_absolute() else artifact_root / requested
        generated.append({"path": str(delivered), "kind": "diagram-output"})
        if capability in {"compare", "architecture-delta"}:
            receipt_path = delivered.with_name(f"{delivered.stem}.receipt.json")
            generated.append({"path": str(receipt_path), "kind": "diagram-validation-receipt"})
    elif capability == "visual-check":
        requested = Path(str(options.get("input_path") or ""))
        artifact = requested if requested.is_absolute() else artifact_root / requested
        reported_artifact = Path(str((raw.get("artifact") or {}).get("path") or ""))
        if not reported_artifact.is_absolute() or reported_artifact.resolve(strict=False) != artifact.resolve(strict=False):
            raise ValueError("Archify visual-check receipt does not match its input artifact")
        expected_prefix = f"{artifact.stem}.visual-check"
        sidecars = raw.get("sidecars") if isinstance(raw.get("sidecars"), dict) else {}
        receipt_name = str(sidecars.get("receipt") or "")
        if receipt_name != f"{expected_prefix}.json":
            raise ValueError("Archify visual-check receipt sidecar has an unexpected name")
        generated.append({"path": str(artifact.parent / receipt_name), "kind": "diagram-visual-check-receipt"})
        captures = raw.get("captures") if isinstance(raw.get("captures"), dict) else {}
        contact_name = str(captures.get("contactSheet") or "")
        if contact_name:
            if contact_name != f"{expected_prefix}.html":
                raise ValueError("Archify visual-check contact sheet has an unexpected name")
            generated.append({"path": str(artifact.parent / contact_name), "kind": "diagram-contact-sheet"})
        for capture in captures.get("screenshots", []) if isinstance(captures.get("screenshots"), list) else []:
            name = str(capture.get("file") or "") if isinstance(capture, dict) else ""
            if not name or Path(name).name != name or not name.startswith(f"{expected_prefix}.") or not name.endswith(".png"):
                raise ValueError("Archify visual-check screenshot has an unexpected name")
            generated.append({"path": str(artifact.parent / name), "kind": "diagram-screenshot"})
    raw["_wuyong_artifacts"] = generated
    return raw
