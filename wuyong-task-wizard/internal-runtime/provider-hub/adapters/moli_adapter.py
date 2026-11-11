"""Moli identity handshake; page and CDP operations use browser/moli_browser.py."""
from base import executable_prefix, fixture_argv, normalize_bundle, validate_request

PROVIDER_ID = "moli"
ADAPTER_VERSION = "1.0.0"


def build_argv(runtime, request_path, output_path):
    import json
    request = json.loads(request_path.read_text(encoding="utf-8"))
    if request["capability"] != "handshake":
        raise ValueError("Moli browser operations require internal-runtime/browser/moli_browser.py")
    if runtime.get("execution_protocol") == "fixture-json-v1":
        return fixture_argv(runtime, request_path, output_path)
    return [*executable_prefix(runtime), "--version"]


def collect_output(request, output_path, stdout_text, state_root):
    import re
    if not re.fullmatch(r"moli v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?\s*", stdout_text, re.I):
        raise ValueError("Moli did not return its native version identity")
    return {"native_version": stdout_text.strip(), "evidence_kind": "cli-handshake-only",
            "browser_entrypoint": "internal-runtime/browser/moli_browser.py"}


def normalize(receipt_id, raw):
    return normalize_bundle(PROVIDER_ID, receipt_id, raw)
