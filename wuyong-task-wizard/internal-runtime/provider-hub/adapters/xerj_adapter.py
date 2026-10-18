"""Native identity handshake; retrieval belongs to the bounded local-search runner."""
from base import executable_prefix, fixture_argv, normalize_bundle, validate_request

PROVIDER_ID = "xerj"
ADAPTER_VERSION = "1.0.0"


def build_argv(runtime, request_path, output_path):
    import json
    request = json.loads(request_path.read_text(encoding="utf-8"))
    if request["capability"] != "handshake":
        raise ValueError("XERJ retrieval requires internal-runtime/local-search/xerj_search.py")
    if runtime.get("execution_protocol") == "fixture-json-v1":
        return fixture_argv(runtime, request_path, output_path)
    return [*executable_prefix(runtime), "--version"]


def collect_output(request, output_path, stdout_text, state_root):
    import re
    if not re.fullmatch(r"xerj v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?\s*", stdout_text, re.I):
        raise ValueError("XERJ did not return its native version identity")
    return {"native_version": stdout_text.strip(), "evidence_kind": "cli-handshake-only", "search_entrypoint": "internal-runtime/local-search/xerj_search.py"}


def normalize(receipt_id, raw):
    return normalize_bundle(PROVIDER_ID, receipt_id, raw)
