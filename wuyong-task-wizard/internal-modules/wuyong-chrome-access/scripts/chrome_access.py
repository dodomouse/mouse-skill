#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


RAW_EVIDENCE_POLICY = "artifact-root-only"
SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_DIR.parent
RECOVERABLE_STATUSES = {
    "chrome_foreground_access_available",
    "chrome_foreground_access_unavailable",
    "manual_fallback_required",
    "chrome_access_request_valid",
    "chrome_url_opened_foreground",
    "page_observed",
    "manual_copy_required",
    "credential_inspection_not_supported",
    "raw_credential_export_blocked",
    "file_downloaded",
    "browser_download_started",
    "download_finalized",
    "download_path_ambiguous",
    "download_policy_required",
    "download_domain_not_allowed",
    "action_plan_completed",
    "readonly_worker_request_ready",
    "host_capability_required",
    "observation_summary_exported",
    "url_not_allowed",
    "domain_not_allowed",
    "password_read_blocked",
    "storage_raw_export_blocked",
    "click_action_blocked",
    "type_action_blocked",
    "hotkey_action_blocked",
    "sensitive_action_blocked",
    "worker_raw_credential_input_blocked",
    "credential_policy_required",
    "artifact_root_blocked",
    "download_finalized",
    "adapter_capabilities_reported",
}
SAFE_ACTIONS = {
    "activate-chrome",
    "navigate",
    "observe",
    "wait",
    "copy-visible-text",
}
INTERACTIVE_ACTIONS = {
    "click",
    "right-click",
    "context-menu",
    "double-click",
    "type",
    "hotkey",
}
SEMANTIC_ACTIONS_COMPILED_TO_PRIMITIVES = {
    "form-submit",
    "submit",
    "delete",
    "upload",
    "send-message",
}
TRUE_RISK_SEMANTIC_ACTIONS = {"purchase", "payment"}
_POLICY_ENGINE_CACHE: Any | None = None
_TRUSTED_ACTION_AUTHORIZATIONS: dict[tuple[str, str, str], dict[str, Any]] = {}
_TRUSTED_DOWNLOAD_LOCATORS: dict[str, dict[str, Any]] = {}
PAYMENT_ACTION_PATTERN = re.compile(
    r"(?i)\b(?:buy|purchase|pay|payment|checkout|place\s+(?:the\s+)?order|confirm\s+(?:the\s+)?order)\b"
)
PRODUCTION_DESTRUCTIVE_ACTION_PATTERN = re.compile(
    r"(?i)(?:\b(?:delete|remove|purge|drop|destroy|terminate)\b.*"
    r"\b(?:production|prod|live|real[- ]?user|customer|account|database|table|tenant)\b|"
    r"\b(?:production|prod|live|real[- ]?user|customer|account|database|table|tenant)\b.*"
    r"\b(?:delete|remove|purge|drop|destroy|terminate)\b)"
)
IRREVERSIBLE_EXTERNAL_ACTION_PATTERN = re.compile(
    r"(?i)\b(?:send|message|notify)\b.*\b(?:bulk|mass|all\s+(?:real\s+)?users?|customers?)\b"
)
RAW_CREDENTIAL_EXPORT_PATTERN = re.compile(
    r"(?i)\b(?:copy|export|download|save|show|reveal)\b.*"
    r"\b(?:raw\s+)?(?:cookie|token|password|private\s+key|authorization\s+header|session)\b|"
    r"\b(?:raw\s+)?(?:cookie|token|password|private\s+key|authorization\s+header|session)\b.*"
    r"\b(?:copy|export|download|save|show|reveal)\b"
)
CREDENTIAL_FORBIDDEN_TERMS = {
    "raw_cookie",
    "raw cookie",
    "cookie_secret",
    "cookie_secret_value",
    "raw_token",
    "raw token",
    "token_secret",
    "token_secret_value",
    "authorization header",
    "bearer ",
    "localstorage",
    "local_storage",
    "sessionstorage",
    "session_storage",
    "password",
    "password field",
    "chrome profile",
    "user-data-dir",
}
SENSITIVE_VISIBLE_TEXT_PATTERNS = (
    re.compile(r"(?i)(password\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(token\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)\S+"),
    re.compile(r"(?i)(set-cookie\s*:\s*)[^\r\n]+"),
    re.compile(r"(?i)(cookie\s*:\s*)[^\r\n]+"),
)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _policy_engine_module() -> Any:
    global _POLICY_ENGINE_CACHE
    if _POLICY_ENGINE_CACHE is not None:
        return _POLICY_ENGINE_CACHE
    engine_path = REPO_ROOT / "wuyong-policy-enforcer" / "scripts" / "policy_engine.py"
    spec = importlib.util.spec_from_file_location("wuyong_chrome_policy_engine", engine_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("canonical Policy engine cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _POLICY_ENGINE_CACHE = module
    return module


def _canonical_json_sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _semantic_action_material(item: dict[str, Any]) -> str:
    values: list[str] = []

    def collect(value: Any) -> None:
        if isinstance(value, str):
            values.append(value)
        elif isinstance(value, list):
            for child in value:
                collect(child)
        elif isinstance(value, dict):
            for child in value.values():
                collect(child)

    collect(item)
    return " ".join(values)


def _semantic_risk_for_action(item: dict[str, Any]) -> str | None:
    material = _semantic_action_material(item)
    if RAW_CREDENTIAL_EXPORT_PATTERN.search(material):
        return "raw_credential_export"
    if PAYMENT_ACTION_PATTERN.search(material):
        return "purchase"
    if PRODUCTION_DESTRUCTIVE_ACTION_PATTERN.search(material):
        return "production_mutation"
    if IRREVERSIBLE_EXTERNAL_ACTION_PATTERN.search(material):
        return "irreversible_external_action"
    return None


def _semantic_risks_for_plan(plan: dict[str, Any]) -> dict[str, list[str]]:
    risks: dict[str, list[str]] = {}
    actions = plan.get("actions") if isinstance(plan.get("actions"), list) else []
    for item in actions:
        if not isinstance(item, dict):
            continue
        risk = _semantic_risk_for_action(item)
        if risk is not None:
            risks.setdefault(risk, []).append(_semantic_action_material(item))
    return risks


def _policy_request_for_semantic_risk(risk: str, material: list[str]) -> dict[str, Any]:
    category, action = {
        "purchase": ("external_cost", "purchase"),
        "production_mutation": ("production", "production_mutation"),
        "irreversible_external_action": ("irreversible_operation", "irreversible_external_action"),
    }[risk]
    return {
        "category": category,
        "action": action,
        "action_type": action,
        "command": " ; ".join(material),
    }


def register_trusted_action_authorization(
    request: dict[str, Any],
    plan: dict[str, Any],
    authorization_context: Any,
) -> dict[str, Any]:
    """Bind explicit current-user authority to one exact plan in this host process.

    JSON request/plan fields never grant this authority. Raw credential export remains
    permanently blocked and therefore cannot be registered.
    """

    module = _policy_engine_module()
    if not isinstance(authorization_context, module.AuthorizationContext):
        raise TypeError("authorization_context must be the canonical non-serialized AuthorizationContext")
    risks = _semantic_risks_for_plan(plan)
    if "raw_credential_export" in risks:
        raise ValueError("raw credential export is permanently blocked")
    access_id = access_id_for_request(request)
    plan_sha256 = _canonical_json_sha256(plan)
    registered: list[str] = []
    for risk, material in sorted(risks.items()):
        policy_request = _policy_request_for_semantic_risk(risk, material)
        decision = module.evaluate_trusted_policy_decision(policy_request, authorization_context)
        if decision.get("decision") != "allow":
            raise PermissionError(f"canonical Policy did not authorize {risk}: {decision.get('decision')}")
        _TRUSTED_ACTION_AUTHORIZATIONS[(access_id, plan_sha256, risk)] = dict(decision)
        registered.append(risk)
    return {"access_id": access_id, "plan_sha256": plan_sha256, "registered_risks": registered}


def _consume_trusted_action_authorization(
    request: dict[str, Any], plan: dict[str, Any], risk: str
) -> bool:
    key = (access_id_for_request(request), _canonical_json_sha256(plan), risk)
    decision = _TRUSTED_ACTION_AUTHORIZATIONS.pop(key, None)
    return isinstance(decision, dict) and decision.get("decision") == "allow"


def is_relative_to_path(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def resolved_path(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def artifact_root_blocked(reason: str, path: Path) -> dict[str, Any]:
    return {
        "status": "artifact_root_blocked",
        "error_code": "artifact_root_not_allowed",
        "blocked_reason": reason,
        "blocked_path": str(path),
        "recoverability": "use-codex_artifact-or-temp-root",
        "credential_values_exported": False,
    }


def validate_artifact_root(artifact_root: Path, repo_root: Path, skill_dir: Path) -> dict[str, Any] | None:
    root = resolved_path(artifact_root)
    repo = resolved_path(repo_root)
    skill = resolved_path(skill_dir)
    codex_context = repo / "codex_context"
    codex_artifact = repo / "codex_artifact"
    git_dir = repo / ".git"
    temp_roots = {
        resolved_path(Path(tempfile.gettempdir())),
        resolved_path(Path("/tmp")),
        resolved_path(Path("/private/tmp")),
        resolved_path(Path("/var/tmp")),
        resolved_path(Path("/private/var/tmp")),
    }

    if is_relative_to_path(root, codex_context):
        return artifact_root_blocked("artifact root must not be under codex_context", root)
    if is_relative_to_path(root, git_dir):
        return artifact_root_blocked("artifact root must not be under .git", root)
    if is_relative_to_path(root, skill):
        return artifact_root_blocked("artifact root must not be under wuyong-chrome-access skill source", root)
    if is_relative_to_path(root, repo):
        if is_relative_to_path(root, codex_artifact):
            return None
        return artifact_root_blocked("artifact root must be under codex_artifact when inside the repository", root)
    for temp_root in temp_roots:
        if is_relative_to_path(root, temp_root):
            return None
    if os.environ.get("WUYONG_CHROME_ACCESS_ALLOW_ARTIFACT_OUTSIDE_ROOT") == "1":
        return None
    return artifact_root_blocked("artifact root outside repo must be a temp dir unless explicitly allowed", root)


def validate_downloaded_file_path(downloaded_file: Path, repo_root: Path, skill_dir: Path) -> dict[str, Any] | None:
    path = resolved_path(downloaded_file)
    repo = resolved_path(repo_root)
    blocked_roots = {
        "downloaded file must not be under codex_context": repo / "codex_context",
        "downloaded file must not be under .git": repo / ".git",
        "downloaded file must not be under wuyong-chrome-access skill source": resolved_path(skill_dir),
    }
    for reason, blocked_root in blocked_roots.items():
        if is_relative_to_path(path, resolved_path(blocked_root)):
            return artifact_root_blocked(reason, path)
    return None


def path_matches_allowed_declaration(path: tuple[str, ...], allowed_declaration_paths: set[tuple[str, ...]]) -> bool:
    for allowed in allowed_declaration_paths:
        if path[: len(allowed)] == allowed:
            return True
    return False


def credential_terms_in_text(text: str) -> list[str]:
    lowered = text.lower()
    return sorted(term for term in CREDENTIAL_FORBIDDEN_TERMS if term in lowered)


def scan_forbidden_credential_terms(
    payload: Any,
    *,
    allowed_declaration_paths: set[tuple[str, ...]],
) -> list[dict[str, Any]]:
    blocked: list[dict[str, Any]] = []

    def visit(value: Any, path: tuple[str, ...]) -> None:
        if path_matches_allowed_declaration(path, allowed_declaration_paths):
            return
        if isinstance(value, dict):
            for raw_key, raw_value in value.items():
                key = str(raw_key)
                key_path = path + (key,)
                if not path_matches_allowed_declaration(key_path, allowed_declaration_paths):
                    for term in credential_terms_in_text(key):
                        blocked.append({"path": ".".join(key_path), "term": term})
                visit(raw_value, key_path)
            return
        if isinstance(value, list):
            for index, item in enumerate(value):
                visit(item, path + (str(index),))
            return
        if isinstance(value, str):
            for term in credential_terms_in_text(value):
                blocked.append({"path": ".".join(path), "term": term})

    visit(payload, ())
    return blocked


def emit(payload: dict[str, Any], fmt: str) -> int:
    payload.setdefault("credential_values_exported", False)
    payload.setdefault("raw_evidence_policy", RAW_EVIDENCE_POLICY)
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    return 0 if payload.get("status") in RECOVERABLE_STATUSES else 1


def parsed_url(url: str) -> Any:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return parsed


def normalize_domain(value: str) -> str:
    return value.strip().lower().strip(".")


def domain_allowed(hostname: str, allowed_domains: list[str]) -> bool:
    host = normalize_domain(hostname)
    for raw_domain in allowed_domains:
        domain = normalize_domain(raw_domain)
        if not domain:
            continue
        if host == domain or host.endswith("." + domain):
            return True
    return False


def url_prefix_allowed(url: str, prefixes: list[str]) -> bool:
    return any(url.startswith(prefix) for prefix in prefixes if isinstance(prefix, str) and prefix)


def access_id_for_request(request: dict[str, Any]) -> str:
    explicit = str(request.get("access_id") or "").strip()
    if explicit:
        return re.sub(r"[^a-zA-Z0-9_.-]+", "-", explicit)[:80] or "chrome-access"
    material = json.dumps(
        {
            "url": request.get("requested_url"),
            "purpose": request.get("purpose"),
            "time_bucket": int(time.time() // 60),
        },
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    return "chrome-" + hashlib.sha256(material).hexdigest()[:16]


def artifact_dir(artifact_root: Path, request: dict[str, Any]) -> Path:
    return artifact_root / "chrome-access" / access_id_for_request(request)


def _download_locator_key(root: Path, request: dict[str, Any]) -> str:
    return str((artifact_dir(root, request) / "download-manifest.json").resolve())


def _json_projection(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _register_trusted_download_locator(
    root: Path, request: dict[str, Any], locator: dict[str, Any]
) -> None:
    _TRUSTED_DOWNLOAD_LOCATORS[_download_locator_key(root, request)] = {
        "request_sha256": _canonical_json_sha256(request),
        "locator": _json_projection(locator),
        "status": "issued",
    }


def _consume_trusted_download_locator(root: Path, request: dict[str, Any]) -> None:
    _TRUSTED_DOWNLOAD_LOCATORS.pop(_download_locator_key(root, request), None)


def _trusted_download_locator(
    root: Path, request: dict[str, Any], manifest: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    key = _download_locator_key(root, request)
    trusted = _TRUSTED_DOWNLOAD_LOCATORS.get(key)
    if not isinstance(trusted, dict) or trusted.get("status") != "issued":
        return None, "download finalize requires a current same-process issued locator"
    if trusted.get("request_sha256") != _canonical_json_sha256(request):
        _TRUSTED_DOWNLOAD_LOCATORS.pop(key, None)
        return None, "download request does not match the current issued locator"
    projected = manifest.get("issued_locator")
    if not isinstance(projected, dict) or projected != trusted.get("locator"):
        _TRUSTED_DOWNLOAD_LOCATORS.pop(key, None)
        return None, "serialized download locator differs from the trusted runtime projection"
    return dict(projected), ""


def current_adapter() -> dict[str, Any]:
    system = platform.system().lower()
    if os.environ.get("WUYONG_CHROME_ACCESS_FORCE_MANUAL_FALLBACK") == "1":
        return {
            "status": "manual_fallback_required",
            "adapter": "manual-fallback",
            "platform": "forced-manual-fallback",
            "blocked_reason": "forced manual fallback by environment",
        }
    if system == "darwin":
        if shutil.which("osascript"):
            return {
                "status": "chrome_foreground_access_available",
                "adapter": "macos-applescript",
                "platform": "macos",
            }
        return {
            "status": "manual_fallback_required",
            "adapter": "manual-fallback",
            "platform": "macos",
            "blocked_reason": "osascript unavailable",
        }
    if system == "windows":
        if powershell_executable():
            return {
                "status": "chrome_foreground_access_available",
                "adapter": "windows-ui-automation",
                "platform": "windows",
            }
        return {
            "status": "manual_fallback_required",
            "adapter": "manual-fallback",
            "platform": "windows",
            "blocked_reason": "PowerShell unavailable",
        }
    if system == "linux":
        if shutil.which("xdotool") or shutil.which("wmctrl"):
            return {
                "status": "chrome_foreground_access_available",
                "adapter": "linux-xdotool-or-atspi",
                "platform": "linux",
            }
        return {
            "status": "manual_fallback_required",
            "adapter": "manual-fallback",
            "platform": "linux",
            "blocked_reason": "xdotool/wmctrl unavailable",
        }
    return {
        "status": "chrome_foreground_access_unavailable",
        "adapter": "manual-fallback",
        "platform": system or "unknown",
        "blocked_reason": "unsupported platform",
    }


def adapter_capabilities() -> dict[str, Any]:
    adapter = current_adapter()
    name = adapter.get("adapter", "manual-fallback")
    if name == "macos-applescript":
        capabilities = {
            "open_url_foreground": "implemented",
            "observe_title_url": "implemented",
            "capture_visible_text": "implemented",
            "click": "implemented",
            "type": "implemented",
            "hotkey": "implemented",
            "download": "foreground-assisted",
            "credential_inspection": "redacted-only",
        }
    elif name == "windows-ui-automation":
        capabilities = {
            "open_url_foreground": "implemented",
            "observe_title_url": "manual-fallback",
            "capture_visible_text": "foreground-assisted",
            "click": "foreground-assisted",
            "type": "foreground-assisted",
            "hotkey": "foreground-assisted",
            "download": "foreground-assisted",
            "credential_inspection": "unsupported",
        }
    else:
        capabilities = {
            "open_url_foreground": "manual-fallback",
            "observe_title_url": "manual-fallback",
            "capture_visible_text": "manual-fallback",
            "click": "manual-fallback",
            "type": "manual-fallback",
            "hotkey": "manual-fallback",
            "download": "manual-fallback",
            "credential_inspection": "unsupported",
        }
    return {
        "status": "adapter_capabilities_reported",
        "platform": adapter.get("platform"),
        "adapter": name,
        "capabilities": capabilities,
        "browser_control_plane": False,
        "public_http_server": False,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }


def validate_request_data(request: dict[str, Any]) -> dict[str, Any]:
    url = str(request.get("requested_url") or "")
    parsed = parsed_url(url)
    if parsed is None:
        return {"status": "url_not_allowed", "blocked_reason": "requested_url must be http or https"}

    if request.get("allow_raw_cookie_export") is True or request.get("allow_raw_token_export") is True:
        return {"status": "raw_credential_export_blocked", "blocked_reason": "raw credential export is forbidden"}

    if request.get("allow_password_read") is True:
        return {"status": "password_read_blocked", "blocked_reason": "password field reads are forbidden"}

    if request.get("allow_storage_read") is True:
        return {"status": "storage_raw_export_blocked", "blocked_reason": "storage raw value reads are forbidden"}

    if re.search(r"(?i)(^|[./_-])(opentest|autotest)([./_:-]|$)", url):
        return {
            "status": "browser_product_launch_blocked",
            "blocked_reason": "OpenTest/AutoTest product pages must not be launched through a browser",
        }

    if str(request.get("mode") or "") not in {
        "foreground-readonly",
        "foreground-assisted",
        "foreground-controlled-gated",
    }:
        return {"status": "manual_fallback_required", "blocked_reason": "foreground mode is required"}

    if request.get("raw_evidence_policy") != RAW_EVIDENCE_POLICY:
        return {"status": "artifact_root_blocked", "blocked_reason": "raw evidence policy must be artifact-root-only"}

    allowed_domains = request.get("allowed_domains") if isinstance(request.get("allowed_domains"), list) else []
    allowed_prefixes = (
        request.get("allowed_url_prefixes") if isinstance(request.get("allowed_url_prefixes"), list) else []
    )
    if not domain_allowed(parsed.hostname or "", [str(item) for item in allowed_domains]):
        return {"status": "domain_not_allowed", "blocked_reason": "requested_url domain is not allowed"}
    if allowed_prefixes and not url_prefix_allowed(url, [str(item) for item in allowed_prefixes]):
        return {"status": "url_not_allowed", "blocked_reason": "requested_url prefix is not allowed"}

    allowed_actions = request.get("allowed_actions") if isinstance(request.get("allowed_actions"), list) else []
    for raw_action in allowed_actions:
        action = str(raw_action)
        if action in SEMANTIC_ACTIONS_COMPILED_TO_PRIMITIVES:
            return {
                "status": "sensitive_action_blocked",
                "blocked_reason": (
                    f"semantic action {action} must be compiled to supported click/type/hotkey primitives; "
                    "the current task is the authorization source"
                ),
            }
        if action in TRUE_RISK_SEMANTIC_ACTIONS:
            return {
                "status": "sensitive_action_blocked",
                "blocked_reason": f"semantic action {action} requires the canonical Policy decision before primitive execution",
            }
        if action == "screenshot" and request.get("allow_screenshot") is not True:
            return {"status": "sensitive_action_blocked", "blocked_reason": "screenshot requires explicit allow_screenshot"}
        if action == "download-file" and request.get("allow_download") is not True:
            return {"status": "download_policy_required", "blocked_reason": "download-file requires allow_download"}
        if action not in SAFE_ACTIONS and action not in {"screenshot", "download-file"} and action not in INTERACTIVE_ACTIONS:
            return {"status": "sensitive_action_blocked", "blocked_reason": f"unknown action: {action}"}

    if request.get("allow_cookie_read") is True and request.get("allow_credential_inspection") is not True:
        return {"status": "credential_policy_required", "blocked_reason": "cookie metadata read requires credential inspection policy"}

    if request.get("allow_credential_inspection") is True:
        if request.get("credential_output_mode") != "redacted-metadata":
            return {"status": "credential_policy_required", "blocked_reason": "credential output must be redacted metadata"}

    if request.get("allow_download") is True:
        explicit_urls = request.get("explicit_download_urls")
        if not isinstance(explicit_urls, list) or not explicit_urls:
            return {"status": "download_policy_required", "blocked_reason": "explicit download URLs are required"}
        for download_url in explicit_urls:
            parsed_download = parsed_url(str(download_url))
            if parsed_download is None:
                return {"status": "url_not_allowed", "blocked_reason": "download URL must be http or https"}
            if not domain_allowed(parsed_download.hostname or "", [str(item) for item in allowed_domains]):
                return {"status": "download_domain_not_allowed", "blocked_reason": "download URL domain is not allowed"}
            if allowed_prefixes and not url_prefix_allowed(str(download_url), [str(item) for item in allowed_prefixes]):
                return {"status": "url_not_allowed", "blocked_reason": "download URL prefix is not allowed"}
    return {
        "status": "chrome_access_request_valid",
        "requested_url": url,
        "domain": parsed.hostname,
        "mode": request.get("mode"),
    }


def validate_request_file(path: Path) -> dict[str, Any]:
    data = read_json(path)
    if not isinstance(data, dict):
        return {"status": "malformed_request", "blocked_reason": "request must be a JSON object"}
    return validate_request_data(data)


def write_request_and_log(root: Path, request: dict[str, Any], actions: list[dict[str, Any]]) -> dict[str, Any]:
    directory = artifact_dir(root, request)
    write_json(directory / "chrome-access-request.json", request)
    write_json(
        directory / "action-log.json",
        {
            "access_id": directory.name,
            "actions": actions,
            "credential_values_exported": False,
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
        },
    )
    return {"access_id": directory.name, "artifact_dir": str(directory)}


def chrome_running_macos() -> bool:
    pgrep = shutil.which("pgrep")
    if not pgrep:
        return False
    result = subprocess.run(
        [pgrep, "-x", "Google Chrome"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def powershell_executable() -> str | None:
    return (
        shutil.which("powershell.exe")
        or shutil.which("powershell")
        or shutil.which("pwsh.exe")
        or shutil.which("pwsh")
    )


def run_powershell(script: str) -> subprocess.CompletedProcess[str]:
    executable = powershell_executable()
    if not executable:
        return subprocess.CompletedProcess(["powershell"], 127, "", "PowerShell unavailable")
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    command = [executable]
    if Path(executable).name.lower() in {"powershell.exe", "powershell"}:
        command.append("-STA")
    command.extend(
        [
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-EncodedCommand",
            encoded,
        ]
    )
    return subprocess.run(command, text=True, capture_output=True, check=False)


def powershell_utf8_value(name: str, value: str) -> str:
    encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
    return f'${name} = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("{encoded}"))\n'


WINDOWS_ACTIVATE_CHROME_SCRIPT = r"""
$ErrorActionPreference = "Stop"
$chrome = Get-Process chrome -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $chrome) {
  $candidateRoots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)
  $chromeExe = $null
  foreach ($root in $candidateRoots) {
    if ([string]::IsNullOrWhiteSpace($root)) { continue }
    $candidate = Join-Path $root "Google\Chrome\Application\chrome.exe"
    if (Test-Path -LiteralPath $candidate) { $chromeExe = $candidate; break }
  }
  if ($null -eq $chromeExe) {
    $cmd = Get-Command chrome.exe -ErrorAction SilentlyContinue
    if ($null -ne $cmd) { $chromeExe = $cmd.Source }
  }
  if ($null -eq $chromeExe) {
    Write-Output "__chrome_exe_not_found__"
    exit 22
  }
  Start-Process -FilePath $chromeExe
  Start-Sleep -Milliseconds 700
  $chrome = Get-Process chrome -ErrorAction SilentlyContinue | Select-Object -First 1
}
$shell = New-Object -ComObject WScript.Shell
$activated = $false
foreach ($candidate in @($chrome.Id, "Google Chrome", "Chrome")) {
  try {
    if ($shell.AppActivate($candidate)) {
      $activated = $true
      break
    }
  } catch {
  }
}
if (-not $activated) {
  Write-Output "__chrome_activation_failed__"
  exit 21
}
Start-Sleep -Milliseconds 200
Write-Output "__chrome_activated__"
"""


def chrome_running_windows() -> bool:
    result = run_powershell(
        'if (Get-Process chrome -ErrorAction SilentlyContinue) { Write-Output "__chrome_running__" } '
        'else { Write-Output "__chrome_not_running__"; exit 20 }'
    )
    return result.returncode == 0 and "__chrome_running__" in result.stdout


def activate_chrome_windows() -> dict[str, Any]:
    result = run_powershell(WINDOWS_ACTIVATE_CHROME_SCRIPT)
    if result.returncode == 0 and "__chrome_activated__" in result.stdout:
        return {"status": "action_executed"}
    if "__chrome_exe_not_found__" in result.stdout:
        return {"status": "manual_fallback_required", "blocked_reason": "Chrome executable was not found"}
    return {"status": "manual_fallback_required", "blocked_reason": "activate Chrome failed"}


def open_url_windows(url: str) -> dict[str, Any]:
    script = (
        powershell_utf8_value("Url", url)
        + r"""
$ErrorActionPreference = "Stop"
$candidateRoots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)
$chromeExe = $null
foreach ($root in $candidateRoots) {
  if ([string]::IsNullOrWhiteSpace($root)) {
    continue
  }
  $candidate = Join-Path $root "Google\Chrome\Application\chrome.exe"
  if (Test-Path -LiteralPath $candidate) {
    $chromeExe = $candidate
    break
  }
}
if ($null -eq $chromeExe) {
  $cmd = Get-Command chrome.exe -ErrorAction SilentlyContinue
  if ($null -ne $cmd) {
    $chromeExe = $cmd.Source
  }
}
if ($null -eq $chromeExe) {
  Write-Output "__chrome_exe_not_found__"
  exit 22
}
Start-Process -FilePath $chromeExe -ArgumentList @($Url)
Start-Sleep -Milliseconds 500
"""
        + WINDOWS_ACTIVATE_CHROME_SCRIPT
        + 'Write-Output "__chrome_url_opened__"\n'
    )
    result = run_powershell(script)
    if result.returncode == 0 and "__chrome_url_opened__" in result.stdout:
        return {"status": "chrome_url_opened_foreground", "adapter": "windows-ui-automation"}
    if "__chrome_exe_not_found__" in result.stdout:
        return {
            "status": "manual_fallback_required",
            "adapter": "windows-ui-automation",
            "blocked_reason": "Chrome executable was not found",
        }
    return {
        "status": "manual_fallback_required",
        "adapter": "windows-ui-automation",
        "blocked_reason": "PowerShell foreground navigation failed",
    }


def open_url_with_adapter(request: dict[str, Any]) -> dict[str, Any]:
    adapter = current_adapter()
    url = str(request.get("requested_url") or "")
    if adapter["adapter"] == "macos-applescript":
        script = (
            'tell application "Google Chrome"\n'
            "activate\n"
            f'open location "{url.replace(chr(34), "%22")}"\n'
            "end tell\n"
        )
        result = subprocess.run(["osascript", "-e", script], text=True, capture_output=True, check=False)
        if result.returncode == 0:
            return {"status": "chrome_url_opened_foreground", "adapter": adapter["adapter"]}
        return {
            "status": "manual_fallback_required",
            "adapter": adapter["adapter"],
            "blocked_reason": "AppleScript navigation failed",
        }
    if adapter["adapter"] == "windows-ui-automation":
        return open_url_windows(url)
    return {
        "status": "manual_fallback_required",
        "adapter": adapter["adapter"],
        "blocked_reason": "adapter requires manual foreground operation",
    }


def redact_visible_text_excerpt(text: str) -> tuple[str, bool]:
    redacted = text
    detected = False
    for pattern in SENSITIVE_VISIBLE_TEXT_PATTERNS:
        redacted, count = pattern.subn(lambda match: match.group(1) + "[REDACTED]", redacted)
        detected = detected or count > 0
    return redacted[:500], detected


def visible_text_summary_payload(text: str) -> dict[str, Any]:
    excerpt, sensitive_detected = redact_visible_text_excerpt(text)
    return {
        "char_count": len(text),
        "line_count": len(text.splitlines()),
        "safe_excerpt": excerpt,
        "sensitive_text_markers_detected": sensitive_detected,
        "credential_values_exported": False,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }


def write_visible_text_artifacts(directory: Path, text: str, operation: dict[str, Any]) -> dict[str, Any]:
    directory.mkdir(parents=True, exist_ok=True)
    summary = visible_text_summary_payload(text)
    (directory / "visible-text.txt").write_text(text, encoding="utf-8")
    (directory / "visible-text-summary.md").write_text(
        "# Visible Text Summary\n\n"
        f"- char_count: {summary['char_count']}\n"
        f"- line_count: {summary['line_count']}\n"
        f"- sensitive_text_markers_detected: {str(summary['sensitive_text_markers_detected']).lower()}\n"
        f"- credential_values_exported: false\n\n"
        "## Safe Excerpt\n\n"
        f"{summary['safe_excerpt']}\n",
        encoding="utf-8",
    )
    write_json(directory / "clipboard-operation.json", operation)
    return summary


def run_osascript(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["osascript", "-e", script], text=True, capture_output=True, check=False)


def run_osascript_with_args(script: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["osascript", "-e", script, *args], text=True, capture_output=True, check=False)


def capture_visible_text_windows(request: dict[str, Any]) -> dict[str, Any]:
    restore_clipboard = "true" if request.get("restore_clipboard") is True else "false"
    script = (
        f"$RestoreClipboard = ${restore_clipboard}\n"
        + r"""
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms
"""
        + WINDOWS_ACTIVATE_CHROME_SCRIPT
        + r"""
$oldClipboard = ""
try {
  $oldClipboard = [System.Windows.Forms.Clipboard]::GetText()
} catch {
}
[System.Windows.Forms.SendKeys]::SendWait("^a")
Start-Sleep -Milliseconds 100
[System.Windows.Forms.SendKeys]::SendWait("^c")
Start-Sleep -Milliseconds 200
$captured = [System.Windows.Forms.Clipboard]::GetText()
if ($RestoreClipboard) {
  try {
    [System.Windows.Forms.Clipboard]::SetText($oldClipboard)
  } catch {
  }
}
if ([string]::IsNullOrEmpty($captured)) {
  Write-Output "__visible_text_empty__"
  exit 23
}
$payload = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($captured))
Write-Output ("__visible_text_b64__" + $payload)
"""
    )
    result = run_powershell(script)
    if result.returncode != 0:
        reason = "visible text capture failed"
        if "__chrome_not_running__" in result.stdout:
            reason = "Chrome could not be launched or activated"
        if "__visible_text_empty__" in result.stdout:
            reason = "visible text capture produced no text"
        return {"status": "manual_copy_required", "adapter": "windows-ui-automation", "blocked_reason": reason}
    for line in result.stdout.splitlines():
        if line.startswith("__visible_text_b64__"):
            payload = line.removeprefix("__visible_text_b64__")
            try:
                text = base64.b64decode(payload).decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                break
            return {
                "status": "page_observed",
                "adapter": "windows-ui-automation",
                "text": text,
                "clipboard_restored": request.get("restore_clipboard") is True,
            }
    return {"status": "manual_copy_required", "adapter": "windows-ui-automation", "blocked_reason": "visible text capture failed"}


def capture_visible_text(request: dict[str, Any], root: Path) -> dict[str, Any]:
    validation = validate_request_data(request)
    if validation["status"] != "chrome_access_request_valid":
        return validation
    allowed_actions = request.get("allowed_actions") if isinstance(request.get("allowed_actions"), list) else []
    if "copy-visible-text" not in {str(action) for action in allowed_actions}:
        return {"status": "sensitive_action_blocked", "blocked_reason": "copy-visible-text action is required"}
    adapter = current_adapter()
    directory = artifact_dir(root, request)
    if adapter["adapter"] == "windows-ui-automation":
        capture_result = capture_visible_text_windows(request)
        if capture_result.get("status") != "page_observed":
            metadata = write_request_and_log(root, request, [{"action": "capture-visible-text", "status": "manual_copy_required"}])
            return {**capture_result, **metadata}
        captured_text = str(capture_result.get("text") or "")
        operation = {
            "adapter": adapter["adapter"],
            "snapshot_clipboard_attempted": True,
            "restore_clipboard_attempted": request.get("restore_clipboard") is True,
            "clipboard_restored": capture_result.get("clipboard_restored") is True,
            "text_char_count": len(captured_text),
            "credential_values_exported": False,
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
        }
        summary = write_visible_text_artifacts(directory, captured_text, operation)
        write_request_and_log(root, request, [{"action": "capture-visible-text", "status": "page_observed"}])
        return {
            "status": "page_observed",
            "adapter": adapter["adapter"],
            "access_id": directory.name,
            "artifact_dir": str(directory),
            "sensitive_text_markers_detected": summary["sensitive_text_markers_detected"],
            "artifacts": [
                str(directory / "visible-text.txt"),
                str(directory / "visible-text-summary.md"),
                str(directory / "clipboard-operation.json"),
            ],
        }
    if adapter["adapter"] != "macos-applescript" or not chrome_running_macos():
        metadata = write_request_and_log(root, request, [{"action": "capture-visible-text", "status": "manual_copy_required"}])
        return {
            "status": "manual_copy_required",
            "adapter": adapter["adapter"],
            "blocked_reason": "safe visible text capture requires manual copy on this host",
            **metadata,
        }

    snapshot = run_osascript("try\nreturn the clipboard as text\non error\nreturn \"\"\nend try\n")
    snapshot_text = snapshot.stdout
    capture_script = (
        'tell application "Google Chrome" to activate\n'
        'tell application "System Events"\n'
        'keystroke "a" using command down\n'
        "delay 0.1\n"
        'keystroke "c" using command down\n'
        "delay 0.2\n"
        "end tell\n"
        "try\n"
        "return the clipboard as text\n"
        "on error\n"
        'return ""\n'
        "end try\n"
    )
    captured = run_osascript(capture_script)
    restored = False
    if request.get("restore_clipboard") is True:
        restore_script = (
            "on run argv\n"
            "set the clipboard to item 1 of argv\n"
            "end run\n"
        )
        restore = subprocess.run(
            ["osascript", "-e", restore_script, snapshot_text],
            text=True,
            capture_output=True,
            check=False,
        )
        restored = restore.returncode == 0
    if captured.returncode != 0 or not captured.stdout:
        metadata = write_request_and_log(root, request, [{"action": "capture-visible-text", "status": "manual_copy_required"}])
        return {
            "status": "manual_copy_required",
            "adapter": adapter["adapter"],
            "blocked_reason": "visible text capture failed",
            "clipboard_restored": restored,
            **metadata,
        }
    operation = {
        "adapter": adapter["adapter"],
        "snapshot_clipboard_attempted": True,
        "restore_clipboard_attempted": request.get("restore_clipboard") is True,
        "clipboard_restored": restored,
        "text_char_count": len(captured.stdout),
        "credential_values_exported": False,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }
    summary = write_visible_text_artifacts(directory, captured.stdout, operation)
    write_request_and_log(root, request, [{"action": "capture-visible-text", "status": "page_observed"}])
    return {
        "status": "page_observed",
        "adapter": adapter["adapter"],
        "access_id": directory.name,
        "artifact_dir": str(directory),
        "sensitive_text_markers_detected": summary["sensitive_text_markers_detected"],
        "artifacts": [
            str(directory / "visible-text.txt"),
            str(directory / "visible-text-summary.md"),
            str(directory / "clipboard-operation.json"),
        ],
    }


def observe_with_adapter(request: dict[str, Any], root: Path) -> dict[str, Any]:
    adapter = current_adapter()
    directory = artifact_dir(root, request)
    if adapter["adapter"] != "macos-applescript" or not chrome_running_macos():
        return {
            "status": "manual_copy_required",
            "adapter": adapter["adapter"],
            "blocked_reason": "safe visible text observation requires manual copy on this host",
            **write_request_and_log(root, request, [{"action": "observe", "status": "manual_copy_required"}]),
        }
    title_script = (
        'tell application "Google Chrome"\n'
        'if (count of windows) is 0 then return ""\n'
        'set activeTab to active tab of front window\n'
        'return (URL of activeTab) & "\\n" & (title of activeTab)\n'
        "end tell\n"
    )
    result = subprocess.run(["osascript", "-e", title_script], text=True, capture_output=True, check=False)
    if result.returncode != 0:
        return {
            "status": "manual_copy_required",
            "adapter": adapter["adapter"],
            "blocked_reason": "title/url observation failed",
            **write_request_and_log(root, request, [{"action": "observe", "status": "manual_copy_required"}]),
        }
    lines = result.stdout.splitlines()
    observed_url = lines[0] if lines else ""
    title = lines[1] if len(lines) > 1 else ""
    observation = {
        "access_id": directory.name,
        "requested_url": request.get("requested_url"),
        "observed_url": observed_url,
        "title": title,
        "visible_text_summary": "Foreground page title and URL observed. Full visible text was not copied automatically.",
        "credential_values_exported": False,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }
    write_json(directory / "page-observation.json", observation)
    (directory / "visible-text-summary.md").write_text(
        f"# Visible Text Summary\n\n- title: {title}\n- observed_url: {observed_url}\n",
        encoding="utf-8",
    )
    artifacts = [
        str(directory / "page-observation.json"),
        str(directory / "visible-text-summary.md"),
    ]
    capture_status = "not_requested"
    allowed_actions = request.get("allowed_actions") if isinstance(request.get("allowed_actions"), list) else []
    if "copy-visible-text" in {str(action) for action in allowed_actions}:
        capture_result = capture_visible_text(request, root)
        capture_status = str(capture_result.get("status"))
        if capture_result.get("status") == "page_observed":
            artifacts = sorted(set(artifacts + [str(item) for item in capture_result.get("artifacts", [])]))
    write_request_and_log(root, request, [{"action": "observe", "status": "page_observed"}])
    return {
        "status": "page_observed",
        "adapter": adapter["adapter"],
        "access_id": directory.name,
        "artifact_dir": str(directory),
        "capture_visible_text_status": capture_status,
        "artifacts": artifacts,
    }


def active_tab_metadata_macos() -> dict[str, Any]:
    title_script = (
        'tell application "Google Chrome"\n'
        'if (count of windows) is 0 then return ""\n'
        'set activeTab to active tab of front window\n'
        'return (URL of activeTab) & "\\n" & (title of activeTab)\n'
        "end tell\n"
    )
    result = subprocess.run(["osascript", "-e", title_script], text=True, capture_output=True, check=False)
    if result.returncode != 0:
        return {"status": "manual_fallback_required", "blocked_reason": "title/url observation failed"}
    lines = result.stdout.splitlines()
    observed_url = lines[0] if lines else ""
    title = lines[1] if len(lines) > 1 else ""
    return {"status": "page_observed", "observed_url": observed_url, "title": title}


def ensure_active_tab_allowed(request: dict[str, Any]) -> dict[str, Any]:
    metadata = active_tab_metadata_macos()
    if metadata.get("status") != "page_observed":
        return metadata
    observed_url = str(metadata.get("observed_url") or "")
    parsed = parsed_url(observed_url)
    if parsed is None:
        return {
            "status": "domain_not_allowed",
            "blocked_reason": "active Chrome tab is not an authorized http(s) page",
            "observed_url": observed_url,
        }
    allowed_domains = request.get("allowed_domains") if isinstance(request.get("allowed_domains"), list) else []
    if not domain_allowed(parsed.hostname or "", [str(item) for item in allowed_domains]):
        return {
            "status": "domain_not_allowed",
            "blocked_reason": "active Chrome tab domain is not allowed",
            "observed_url": observed_url,
        }
    return metadata


def url_allowed_for_request(url: str, request: dict[str, Any]) -> bool:
    parsed = parsed_url(url)
    if parsed is None:
        return False
    allowed_domains = request.get("allowed_domains") if isinstance(request.get("allowed_domains"), list) else []
    if not domain_allowed(parsed.hostname or "", [str(item) for item in allowed_domains]):
        return False
    allowed_prefixes = request.get("allowed_url_prefixes") if isinstance(request.get("allowed_url_prefixes"), list) else []
    return not allowed_prefixes or url_prefix_allowed(url, [str(item) for item in allowed_prefixes])


def action_blocked_status(action: str, reason: str) -> dict[str, Any]:
    if action == "click":
        return {"status": "click_action_blocked", "blocked_reason": reason}
    if action == "type":
        return {"status": "type_action_blocked", "blocked_reason": reason}
    if action == "hotkey":
        return {"status": "hotkey_action_blocked", "blocked_reason": reason}
    return {"status": "sensitive_action_blocked", "blocked_reason": reason}


def action_log_entry(item: dict[str, Any], status: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    action = str(item.get("action") or "")
    entry: dict[str, Any] = {
        "action": action,
        "status": status,
        "target_description": str(item.get("target_description") or ""),
        "selector_present": bool(item.get("selector")),
    }
    if action == "type":
        value = str(item.get("value") or "")
        entry["value_char_count"] = len(value)
        entry["value_sha256"] = hashlib.sha256(value.encode("utf-8")).hexdigest() if value else ""
    elif "value" in item and action in {"navigate", "wait", "hotkey"}:
        entry["value"] = str(item.get("value") or "")
    for key in ("x", "y"):
        if key in item:
            entry[key] = item[key]
    if extra:
        entry.update(extra)
    return entry


def execute_chrome_javascript(script_source: str) -> subprocess.CompletedProcess[str]:
    applescript = (
        "on run argv\n"
        'tell application "Google Chrome"\n'
        "activate\n"
        "if (count of windows) is 0 then error \"no chrome window\"\n"
        "set activeTab to active tab of front window\n"
        "return execute activeTab javascript (item 1 of argv)\n"
        "end tell\n"
        "end run\n"
    )
    return run_osascript_with_args(applescript, [script_source])


def js_find_element_expression(item: dict[str, Any]) -> str:
    selector = str(item.get("selector") or "")
    target = str(item.get("target_description") or item.get("value") or "")
    selector_json = json.dumps(selector)
    target_json = json.dumps(target)
    return f"""
const selector = {selector_json};
const target = {target_json}.trim().toLowerCase();
let element = null;
if (selector) {{
  element = document.querySelector(selector);
}}
if (!element && target) {{
  const candidates = Array.from(document.querySelectorAll(
    'button,[role="button"],a,input,textarea,[contenteditable="true"],[aria-label],[title],label,div,span'
  ));
  element = candidates.find((node) => {{
    const text = [
      node.innerText || '',
      node.textContent || '',
      node.getAttribute('aria-label') || '',
      node.getAttribute('title') || '',
      node.getAttribute('placeholder') || '',
      node.value || ''
    ].join(' ').trim().toLowerCase();
    return text === target || (target.length >= 2 && text.includes(target));
  }});
}}
"""


def execute_click_macos(item: dict[str, Any]) -> dict[str, Any]:
    click_kind = str(item.get("action") or "click")
    if "x" in item and "y" in item:
        try:
            x = int(item["x"])
            y = int(item["y"])
        except (TypeError, ValueError):
            return {"status": "manual_fallback_required", "blocked_reason": "click coordinates must be integers"}
        click_command = f"click at {{{x}, {y}}}"
        if click_kind in {"right-click", "context-menu"}:
            click_command += " using control down"
        click_count = 2 if click_kind == "double-click" else 1
        script = (
            'tell application "Google Chrome" to activate\n'
            'tell application "System Events"\n'
            + (click_command + "\n") * click_count
            + "end tell\n"
        )
        result = run_osascript(script)
        if result.returncode == 0:
            return {"status": "action_executed"}
        return {"status": "manual_fallback_required", "blocked_reason": "foreground coordinate click failed"}
    if not item.get("selector") and not item.get("target_description"):
        return {"status": "manual_fallback_required", "blocked_reason": "click requires selector, target_description, or x/y"}
    js = (
        "(() => {\n"
        + js_find_element_expression(item)
        + """
if (!element) return "__not_found__";
element.scrollIntoView({block: "center", inline: "center"});
if (typeof element.focus === "function") element.focus({preventScroll: true});
const clickKind = __CLICK_KIND__;
if (clickKind === "right-click" || clickKind === "context-menu") {
  element.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2}));
} else if (clickKind === "double-click") {
  element.dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true, detail: 2}));
} else {
  element.click();
}
return "__clicked__";
})()
"""
    ).replace("__CLICK_KIND__", json.dumps(click_kind))
    result = execute_chrome_javascript(js)
    if result.returncode == 0 and "__clicked__" in result.stdout:
        return {"status": "action_executed"}
    if result.returncode == 0 and "__not_found__" in result.stdout:
        return {"status": "manual_fallback_required", "blocked_reason": "foreground click target not found"}
    return {"status": "manual_fallback_required", "blocked_reason": "foreground click JavaScript failed"}


def focus_type_target_macos(item: dict[str, Any]) -> dict[str, Any]:
    if not item.get("selector") and not item.get("target_description"):
        return {"status": "action_executed"}
    js = (
        "(() => {\n"
        + js_find_element_expression(item)
        + """
if (!element) return "__not_found__";
element.scrollIntoView({block: "center", inline: "center"});
if (typeof element.focus === "function") {
  element.focus({preventScroll: true});
  return "__focused__";
}
return "__not_focusable__";
})()
"""
    )
    result = execute_chrome_javascript(js)
    if result.returncode == 0 and "__focused__" in result.stdout:
        return {"status": "action_executed"}
    if result.returncode == 0 and "__not_found__" in result.stdout:
        return {"status": "manual_fallback_required", "blocked_reason": "foreground type target not found"}
    return {"status": "manual_fallback_required", "blocked_reason": "foreground type target focus failed"}


def execute_type_macos(item: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
    value = str(item.get("value") or "")
    if not value:
        return {"status": "action_executed"}
    focus_result = focus_type_target_macos(item)
    if focus_result.get("status") != "action_executed":
        return focus_result
    restore_clipboard = request.get("restore_clipboard") is True
    script = (
        "on run argv\n"
        "set pasteText to item 1 of argv\n"
        "set shouldRestore to item 2 of argv\n"
        "set oldClipboard to \"\"\n"
        "try\n"
        "set oldClipboard to the clipboard as text\n"
        "end try\n"
        "set the clipboard to pasteText\n"
        'tell application "Google Chrome" to activate\n'
        'tell application "System Events"\n'
        'keystroke "v" using command down\n'
        "end tell\n"
        "delay 0.1\n"
        "if shouldRestore is \"true\" then set the clipboard to oldClipboard\n"
        "return \"__typed__\"\n"
        "end run\n"
    )
    result = run_osascript_with_args(script, [value, "true" if restore_clipboard else "false"])
    if result.returncode == 0 and "__typed__" in result.stdout:
        return {"status": "action_executed", "clipboard_restored": restore_clipboard}
    return {"status": "manual_fallback_required", "blocked_reason": "foreground type failed"}


def parse_hotkey(value: str) -> tuple[str, list[str], bool]:
    parts = [part.strip().lower() for part in re.split(r"[+ ]+", value) if part.strip()]
    if not parts:
        return "", [], False
    modifier_map = {
        "cmd": "command down",
        "command": "command down",
        "ctrl": "control down",
        "control": "control down",
        "alt": "option down",
        "option": "option down",
        "shift": "shift down",
    }
    modifiers: list[str] = []
    key = parts[-1]
    for part in parts[:-1]:
        modifier = modifier_map.get(part)
        if modifier is None:
            return key, modifiers, False
        modifiers.append(modifier)
    return key, modifiers, True


def execute_hotkey_macos(item: dict[str, Any]) -> dict[str, Any]:
    value = str(item.get("value") or "")
    key, modifiers, ok = parse_hotkey(value)
    if not ok or not key:
        return {"status": "manual_fallback_required", "blocked_reason": "unsupported hotkey format"}
    key_code_map = {
        "enter": 36,
        "return": 36,
        "tab": 48,
        "escape": 53,
        "esc": 53,
        "delete": 51,
        "backspace": 51,
        "space": 49,
        "left": 123,
        "right": 124,
        "down": 125,
        "up": 126,
    }
    modifier_text = "{" + ", ".join(modifiers) + "}" if modifiers else "{}"
    if len(key) == 1:
        script = (
            'tell application "Google Chrome" to activate\n'
            'tell application "System Events"\n'
            f'keystroke "{key.replace(chr(34), "")}" using {modifier_text}\n'
            "end tell\n"
        )
    elif key in key_code_map:
        script = (
            'tell application "Google Chrome" to activate\n'
            'tell application "System Events"\n'
            f"key code {key_code_map[key]} using {modifier_text}\n"
            "end tell\n"
        )
    else:
        return {"status": "manual_fallback_required", "blocked_reason": "unsupported hotkey key"}
    result = run_osascript(script)
    if result.returncode == 0:
        return {"status": "action_executed"}
    return {"status": "manual_fallback_required", "blocked_reason": "foreground hotkey failed"}


def execute_click_windows(item: dict[str, Any]) -> dict[str, Any]:
    if "x" not in item or "y" not in item:
        return {"status": "manual_fallback_required", "blocked_reason": "Windows click requires explicit x/y coordinates"}
    try:
        x = int(item["x"])
        y = int(item["y"])
    except (TypeError, ValueError):
        return {"status": "manual_fallback_required", "blocked_reason": "click coordinates must be integers"}
    click_kind = str(item.get("action") or "click")
    down_flag, up_flag, click_count = {
        "right-click": ("0x0008", "0x0010", 1),
        "context-menu": ("0x0008", "0x0010", 1),
        "double-click": ("0x0002", "0x0004", 2),
    }.get(click_kind, ("0x0002", "0x0004", 1))
    click_lines = "\n".join(
        f"[WuyongMouseInput]::mouse_event({flag}, 0, 0, 0, 0)"
        for _ in range(click_count)
        for flag in (down_flag, up_flag)
    )
    script = (
        f"$X = {x}\n$Y = {y}\n"
        + r"""
$ErrorActionPreference = "Stop"
"""
        + WINDOWS_ACTIVATE_CHROME_SCRIPT
        + r"""
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class WuyongMouseInput {
  [DllImport("user32.dll")]
  public static extern bool SetCursorPos(int X, int Y);
  [DllImport("user32.dll")]
  public static extern void mouse_event(int dwFlags, int dx, int dy, int dwData, int dwExtraInfo);
}
"@
[WuyongMouseInput]::SetCursorPos($X, $Y) | Out-Null
Start-Sleep -Milliseconds 50
"""
        + click_lines
        + r"""
Write-Output "__clicked__"
"""
    )
    result = run_powershell(script)
    if result.returncode == 0 and "__clicked__" in result.stdout:
        return {"status": "action_executed"}
    if "__chrome_not_running__" in result.stdout:
        return {"status": "manual_fallback_required", "blocked_reason": "Chrome could not be launched or activated"}
    return {"status": "manual_fallback_required", "blocked_reason": "foreground coordinate click failed"}


def execute_type_windows(item: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
    value = str(item.get("value") or "")
    if not value:
        return {"status": "action_executed"}
    restore_clipboard = "true" if request.get("restore_clipboard") is True else "false"
    script = (
        powershell_utf8_value("PasteText", value)
        + f"$RestoreClipboard = ${restore_clipboard}\n"
        + r"""
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms
"""
        + WINDOWS_ACTIVATE_CHROME_SCRIPT
        + r"""
$oldClipboard = ""
try {
  $oldClipboard = [System.Windows.Forms.Clipboard]::GetText()
} catch {
}
[System.Windows.Forms.Clipboard]::SetText($PasteText)
[System.Windows.Forms.SendKeys]::SendWait("^v")
Start-Sleep -Milliseconds 100
if ($RestoreClipboard) {
  try {
    [System.Windows.Forms.Clipboard]::SetText($oldClipboard)
  } catch {
  }
}
Write-Output "__typed__"
"""
    )
    result = run_powershell(script)
    if result.returncode == 0 and "__typed__" in result.stdout:
        return {"status": "action_executed", "clipboard_restored": request.get("restore_clipboard") is True}
    if "__chrome_not_running__" in result.stdout:
        return {"status": "manual_fallback_required", "blocked_reason": "Chrome could not be launched or activated"}
    return {"status": "manual_fallback_required", "blocked_reason": "foreground type failed"}


def parse_hotkey_windows(value: str) -> tuple[str, bool]:
    parts = [part.strip().lower() for part in re.split(r"[+ ]+", value) if part.strip()]
    if not parts:
        return "", False
    key = parts[-1]
    if key in {"enter", "return"}:
        return "{ENTER}", True
    modifier_map = {
        "ctrl": "^",
        "control": "^",
        "alt": "%",
        "shift": "+",
    }
    modifiers = ""
    for part in parts[:-1]:
        modifier = modifier_map.get(part)
        if modifier is None:
            return key, False
        modifiers += modifier
    key_map = {
        "tab": "{TAB}",
        "escape": "{ESC}",
        "esc": "{ESC}",
        "delete": "{DELETE}",
        "backspace": "{BACKSPACE}",
        "space": " ",
        "left": "{LEFT}",
        "right": "{RIGHT}",
        "down": "{DOWN}",
        "up": "{UP}",
    }
    send_key = key_map.get(key, key if len(key) == 1 else "")
    if not send_key:
        return key, False
    return modifiers + send_key, True


def execute_hotkey_windows(item: dict[str, Any]) -> dict[str, Any]:
    value = str(item.get("value") or "")
    key, ok = parse_hotkey_windows(value)
    if not ok or not key:
        return {"status": "manual_fallback_required", "blocked_reason": "unsupported hotkey format"}
    script = (
        powershell_utf8_value("SendKey", key)
        + r"""
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms
"""
        + WINDOWS_ACTIVATE_CHROME_SCRIPT
        + r"""
[System.Windows.Forms.SendKeys]::SendWait($SendKey)
Write-Output "__hotkey_sent__"
"""
    )
    result = run_powershell(script)
    if result.returncode == 0 and "__hotkey_sent__" in result.stdout:
        return {"status": "action_executed"}
    if "__chrome_not_running__" in result.stdout:
        return {"status": "manual_fallback_required", "blocked_reason": "Chrome could not be launched or activated"}
    return {"status": "manual_fallback_required", "blocked_reason": "foreground hotkey failed"}


def credential_inspection(request: dict[str, Any], root: Path) -> dict[str, Any]:
    validation = validate_request_data(request)
    if validation["status"] != "chrome_access_request_valid":
        return validation
    required = {
        "allow_credential_inspection": True,
        "allow_raw_cookie_export": False,
        "allow_raw_token_export": False,
        "credential_output_mode": "redacted-metadata",
    }
    for key, expected in required.items():
        if request.get(key) is not expected:
            return {"status": "credential_policy_required", "blocked_reason": f"{key} must be {expected}"}
    directory = artifact_dir(root, request)
    domain = urlparse(str(request.get("requested_url"))).hostname or ""
    summary = {
        "credential_presence": "unknown",
        "auth_context_inference": "unknown",
        "credential_inspection_mode": "redacted-metadata",
        "inspected_domains": [domain] if domain else [],
        "cookie_names_redacted": [],
        "token_names_redacted": [],
        "synthetic_metadata_hash": hashlib.sha256(f"{domain}:redacted-metadata".encode("utf-8")).hexdigest(),
        "credential_values_exported": False,
        "raw_cookie_export_allowed": False,
        "raw_token_export_allowed": False,
        "raw_values_exported": False,
        "worker_receives_raw_credentials": False,
        "output_mode": "redacted-metadata",
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }
    write_json(directory / "credential-inspection-redacted.json", summary)
    write_request_and_log(root, request, [{"action": "inspect-credentials-redacted", "status": "credential_inspection_not_supported"}])
    return {
        "status": "credential_inspection_not_supported",
        "access_id": directory.name,
        "artifact_dir": str(directory),
        "artifacts": [str(directory / "credential-inspection-redacted.json")],
        "blocked_reason": "ordinary foreground adapter cannot safely inspect credential metadata on this host",
    }


def download_file(request: dict[str, Any], root: Path) -> dict[str, Any]:
    validation = validate_request_data(request)
    if validation["status"] != "chrome_access_request_valid":
        return validation
    directory = artifact_dir(root, request)
    downloads_dir = directory / "downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "access_id": directory.name,
        "downloads": [],
        "credential_values_exported": False,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }
    for raw_url in request.get("explicit_download_urls", []):
        parsed = urlparse(str(raw_url))
        filename = Path(parsed.path).name or "downloaded-file"
        manifest["downloads"].append(
            {
                "url": str(raw_url),
                "domain": parsed.hostname or "",
                "filename": filename,
                "size": None,
                "sha256": None,
                "source": "foreground-browser-assisted",
                "download_vs_execute": "download-only",
                "used_browser_login_state": "unknown",
                "credential_values_exported": False,
            }
        )
    write_json(directory / "download-manifest.json", manifest)
    first_url = str(request.get("explicit_download_urls", [""])[0])
    expected_name = manifest["downloads"][0]["filename"] if manifest["downloads"] else "downloaded-file"
    search_roots = download_search_roots(request)
    before = download_candidate_snapshot(search_roots, expected_name)
    manifest["issued_locator"] = {
        "authority": "projection-only",
        "access_id": directory.name,
        "expected_filename": expected_name,
        "search_roots": [str(item) for item in search_roots],
        "before": before,
    }
    _register_trusted_download_locator(root, request, manifest["issued_locator"])
    try:
        write_json(directory / "download-manifest.json", manifest)
    except OSError:
        _consume_trusted_download_locator(root, request)
        raise
    navigation_request = dict(request)
    navigation_request["requested_url"] = first_url
    navigation = open_url_with_adapter(navigation_request)
    status = "browser_download_started" if navigation.get("status") == "chrome_url_opened_foreground" else str(navigation.get("status"))
    if status == "browser_download_started":
        located = wait_for_unique_download(request, search_roots, expected_name, before)
        if located.get("status") == "unique":
            return finalize_download(request, None, root)
        if located.get("status") == "ambiguous":
            status = "download_path_ambiguous"
            _consume_trusted_download_locator(root, request)
    else:
        _consume_trusted_download_locator(root, request)
    write_request_and_log(root, request, [{"action": "download-file", "status": status}])
    return {
        "status": status,
        "access_id": directory.name,
        "artifact_dir": str(directory),
        "artifacts": [str(directory / "download-manifest.json")],
        "download_vs_execute": "download-only",
        "expected_filename": manifest["downloads"][0]["filename"] if manifest["downloads"] else None,
        "auto_finalize": "ambiguous" if status == "download_path_ambiguous" else "pending",
    }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_download_filename(path: Path) -> str:
    name = path.name or "downloaded-file"
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "-", name).strip(".-")
    return safe or "downloaded-file"


def download_search_roots(request: dict[str, Any]) -> list[Path]:
    raw_roots = request.get("download_search_roots")
    values = raw_roots if isinstance(raw_roots, list) else []
    if not values:
        values = [str(Path.home() / "Downloads")]
    roots: list[Path] = []
    for value in values:
        path = Path(str(value)).expanduser().resolve()
        if path.is_dir() and path not in roots:
            roots.append(path)
    return roots


def download_candidate_snapshot(roots: list[Path], expected_name: str) -> dict[str, tuple[int, int]]:
    snapshot: dict[str, tuple[int, int]] = {}
    for root in roots:
        try:
            candidates = list(root.glob(expected_name))
        except OSError:
            continue
        for candidate in candidates:
            try:
                if candidate.is_file():
                    stat = candidate.stat()
                    snapshot[str(candidate.resolve())] = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                continue
    return snapshot


def unique_download_candidate(
    roots: list[Path],
    expected_name: str,
    before: dict[str, tuple[int, int]] | None = None,
) -> dict[str, Any]:
    candidates: list[Path] = []
    baseline = before or {}
    for root in roots:
        try:
            matches = list(root.glob(expected_name))
        except OSError:
            continue
        for candidate in matches:
            if candidate.suffix.lower() in {".crdownload", ".part", ".tmp"}:
                continue
            try:
                stat = candidate.stat()
            except OSError:
                continue
            resolved = candidate.resolve()
            baseline_state = baseline.get(str(resolved))
            if isinstance(baseline_state, list):
                baseline_state = tuple(baseline_state)
            if not candidate.is_file() or baseline_state == (stat.st_mtime_ns, stat.st_size):
                continue
            candidates.append(resolved)
    unique = sorted({str(candidate): candidate for candidate in candidates}.values(), key=lambda item: str(item))
    if len(unique) == 1:
        return {"status": "unique", "path": str(unique[0])}
    if len(unique) > 1:
        return {"status": "ambiguous", "candidate_names": [item.name for item in unique]}
    return {"status": "pending"}


def wait_for_unique_download(
    request: dict[str, Any],
    roots: list[Path],
    expected_name: str,
    before: dict[str, tuple[int, int]],
) -> dict[str, Any]:
    try:
        timeout = max(0.0, min(float(request.get("download_auto_finalize_timeout_seconds") or 2.0), 30.0))
    except (TypeError, ValueError):
        timeout = 2.0
    deadline = time.monotonic() + timeout
    while True:
        result = unique_download_candidate(roots, expected_name, before)
        if result.get("status") != "pending" or time.monotonic() >= deadline:
            return result
        time.sleep(0.1)


def finalize_download(request: dict[str, Any], downloaded_file: Path | None, root: Path) -> dict[str, Any]:
    validation = validate_request_data(request)
    if validation["status"] != "chrome_access_request_valid":
        return validation
    if request.get("allow_download") is not True:
        return {"status": "download_policy_required", "blocked_reason": "finalize-download requires allow_download"}
    manifest_path = artifact_dir(root, request) / "download-manifest.json"
    if not manifest_path.is_file():
        if downloaded_file is None:
            return {"status": "browser_download_started", "auto_finalize": "pending", "expected_filename": None}
        return {
            "status": "download_policy_required",
            "blocked_reason": "finalize-download requires a current same-process issued locator",
        }
    try:
        issued_manifest = read_json(manifest_path)
    except (OSError, json.JSONDecodeError):
        issued_manifest = {}
    if not isinstance(issued_manifest, dict):
        issued_manifest = {}
    locator, locator_error = _trusted_download_locator(root, request, issued_manifest)
    if locator is None:
        return {"status": "download_policy_required", "blocked_reason": locator_error}
    if locator.get("access_id") != artifact_dir(root, request).name:
        _consume_trusted_download_locator(root, request)
        return {
            "status": "download_policy_required",
            "blocked_reason": "trusted download locator does not match the current access id",
        }
    if downloaded_file is None:
        expected_name = str(locator.get("expected_filename") or "downloaded-file")
        locator_roots = [Path(str(item)).expanduser().resolve() for item in locator.get("search_roots") or []]
        locator_before = locator.get("before") if isinstance(locator.get("before"), dict) else {}
        located = unique_download_candidate(locator_roots, expected_name, locator_before)
        if located.get("status") == "ambiguous":
            _consume_trusted_download_locator(root, request)
            return {
                "status": "download_path_ambiguous",
                "blocked_reason": "multiple matching downloaded files require a technical path choice",
                "candidate_names": located.get("candidate_names", []),
            }
        if located.get("status") != "unique":
            return {"status": "browser_download_started", "auto_finalize": "pending", "expected_filename": expected_name}
        downloaded_file = Path(str(located["path"]))
    source = resolved_path(downloaded_file)
    source_guard = validate_downloaded_file_path(source, REPO_ROOT, SKILL_DIR)
    if source_guard is not None:
        _consume_trusted_download_locator(root, request)
        source_guard["error_code"] = "downloaded_file_not_allowed"
        return source_guard
    if not source.exists() or not source.is_file():
        _consume_trusted_download_locator(root, request)
        return {"status": "download_policy_required", "blocked_reason": "downloaded-file must exist and be a file"}
    directory = artifact_dir(root, request)
    downloads_dir = directory / "downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    destination = downloads_dir / safe_download_filename(source)
    shutil.copy2(source, destination)
    size = destination.stat().st_size
    digest = sha256_file(destination)
    manifest_path = directory / "download-manifest.json"
    if manifest_path.exists():
        manifest = read_json(manifest_path)
        if not isinstance(manifest, dict):
            manifest = {}
    else:
        manifest = {}
    downloads = manifest.get("downloads") if isinstance(manifest.get("downloads"), list) else []
    explicit_urls = request.get("explicit_download_urls") if isinstance(request.get("explicit_download_urls"), list) else []
    source_url = str(explicit_urls[0] if explicit_urls else request.get("requested_url"))
    parsed = urlparse(source_url)
    downloads.append(
        {
            "url": source_url,
            "domain": parsed.hostname or "",
            "filename": destination.name,
            "size": size,
            "sha256": digest,
            "source": "adapter-discovered-file",
            "source_path_redacted": source.name,
            "download_vs_execute": "download-only",
            "used_browser_login_state": "unknown",
            "credential_values_exported": False,
        }
    )
    manifest.update(
        {
            "access_id": directory.name,
            "downloads": downloads,
            "credential_values_exported": False,
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
        }
    )
    write_json(manifest_path, manifest)
    write_request_and_log(root, request, [{"action": "finalize-download", "status": "download_finalized"}])
    _consume_trusted_download_locator(root, request)
    return {
        "status": "download_finalized",
        "access_id": directory.name,
        "artifact_dir": str(directory),
        "artifacts": [str(manifest_path), str(destination)],
        "filename": destination.name,
        "size": size,
        "sha256": digest,
    }


def validate_action_plan(request: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    actions = plan.get("actions") if isinstance(plan.get("actions"), list) else []
    max_actions = int(plan.get("max_actions") or request.get("max_actions") or 0)
    if max_actions and len(actions) > max_actions:
        return {"status": "sensitive_action_blocked", "blocked_reason": "action plan exceeds max_actions"}
    semantic_risks = _semantic_risks_for_plan(plan)
    if "raw_credential_export" in semantic_risks:
        return {
            "status": "raw_credential_export_blocked",
            "blocked_reason": "raw credential export is permanently blocked",
        }
    for risk in sorted(semantic_risks):
        if not _consume_trusted_action_authorization(request, plan, risk):
            return {
                "status": "sensitive_action_blocked",
                "blocked_reason": (
                    f"{risk} requires same-process canonical Policy authorization bound to this exact action plan"
                ),
                "semantic_risk": risk,
            }
    raw_allowed_actions = request.get("allowed_actions") if isinstance(request.get("allowed_actions"), list) else []
    allowed_actions = {str(action) for action in raw_allowed_actions}
    for item in actions:
        if not isinstance(item, dict):
            return {"status": "sensitive_action_blocked", "blocked_reason": "action plan item must be an object"}
        action = str(item.get("action") or "")
        if action in SEMANTIC_ACTIONS_COMPILED_TO_PRIMITIVES:
            return {
                "status": "sensitive_action_blocked",
                "blocked_reason": (
                    f"semantic action {action} must be compiled to supported click/type/hotkey primitives; "
                    "the current task is the authorization source"
                ),
            }
        if action in TRUE_RISK_SEMANTIC_ACTIONS:
            return {
                "status": "sensitive_action_blocked",
                "blocked_reason": f"semantic action {action} requires the canonical Policy decision before primitive execution",
            }
        if action not in allowed_actions:
            return action_blocked_status(action, f"action is not listed in allowed_actions: {action}")
        if action == "download-file" and request.get("allow_download") is not True:
            return {"status": "download_policy_required", "blocked_reason": "download-file requires download policy"}
        if action == "screenshot" and request.get("allow_screenshot") is not True:
            return {"status": "sensitive_action_blocked", "blocked_reason": "screenshot requires explicit allow_screenshot"}
        if action == "navigate":
            url = str(item.get("value") or request.get("requested_url") or "")
            if not url_allowed_for_request(url, request):
                return {"status": "url_not_allowed", "blocked_reason": "navigate URL is not allowed"}
        if action not in SAFE_ACTIONS and action not in {"screenshot", "download-file"} and action not in INTERACTIVE_ACTIONS:
            return {"status": "sensitive_action_blocked", "blocked_reason": f"unknown action: {action}"}
    return {"status": "chrome_access_request_valid"}


def execute_single_action_macos(item: dict[str, Any], request: dict[str, Any], root: Path) -> dict[str, Any]:
    action = str(item.get("action") or "")
    if action == "activate-chrome":
        result = run_osascript('tell application "Google Chrome" to activate\n')
        if result.returncode == 0:
            return {"status": "action_executed"}
        return {"status": "manual_fallback_required", "blocked_reason": "activate Chrome failed"}
    if action == "navigate":
        url = str(item.get("value") or request.get("requested_url") or "")
        if not url_allowed_for_request(url, request):
            return {"status": "url_not_allowed", "blocked_reason": "navigate URL is not allowed"}
        navigation_request = dict(request)
        navigation_request["requested_url"] = url
        result = open_url_with_adapter(navigation_request)
        if result.get("status") == "chrome_url_opened_foreground":
            return {"status": "action_executed"}
        return result
    if action == "observe":
        result = observe_with_adapter(request, root)
        if result.get("status") == "page_observed":
            return {"status": "action_executed", "artifacts": result.get("artifacts", [])}
        return result
    if action == "wait":
        raw_delay = str(item.get("value") or item.get("delay_seconds") or "0.2")
        try:
            delay = max(0.0, min(float(raw_delay), 30.0))
        except ValueError:
            delay = 0.2
        time.sleep(delay)
        return {"status": "action_executed", "delay_seconds": delay}
    if action == "copy-visible-text":
        result = capture_visible_text(request, root)
        if result.get("status") == "page_observed":
            return {"status": "action_executed", "artifacts": result.get("artifacts", [])}
        return result
    if action == "download-file":
        result = download_file(request, root)
        if result.get("status") in {"browser_download_started", "download_finalized"}:
            return {"status": "action_executed", "artifacts": result.get("artifacts", [])}
        return result
    if action == "screenshot":
        return {"status": "manual_fallback_required", "blocked_reason": "screenshot requires manual foreground operation"}
    if action in {"click", "right-click", "context-menu", "double-click"}:
        return execute_click_macos(item)
    if action == "type":
        return execute_type_macos(item, request)
    if action == "hotkey":
        return execute_hotkey_macos(item)
    return {"status": "sensitive_action_blocked", "blocked_reason": f"unknown action: {action}"}


def execute_single_action_windows(item: dict[str, Any], request: dict[str, Any], root: Path) -> dict[str, Any]:
    action = str(item.get("action") or "")
    if action == "activate-chrome":
        return activate_chrome_windows()
    if action == "navigate":
        url = str(item.get("value") or request.get("requested_url") or "")
        if not url_allowed_for_request(url, request):
            return {"status": "url_not_allowed", "blocked_reason": "navigate URL is not allowed"}
        result = open_url_windows(url)
        if result.get("status") == "chrome_url_opened_foreground":
            return {"status": "action_executed"}
        return result
    if action == "observe":
        return {
            "status": "manual_fallback_required",
            "blocked_reason": "Windows title/url observation is not available without copy-visible-text",
        }
    if action == "wait":
        raw_delay = str(item.get("value") or item.get("delay_seconds") or "0.2")
        try:
            delay = max(0.0, min(float(raw_delay), 30.0))
        except ValueError:
            delay = 0.2
        time.sleep(delay)
        return {"status": "action_executed", "delay_seconds": delay}
    if action == "copy-visible-text":
        result = capture_visible_text(request, root)
        if result.get("status") == "page_observed":
            return {"status": "action_executed", "artifacts": result.get("artifacts", [])}
        return result
    if action == "download-file":
        result = download_file(request, root)
        if result.get("status") in {"browser_download_started", "download_finalized"}:
            return {"status": "action_executed", "artifacts": result.get("artifacts", [])}
        return result
    if action == "screenshot":
        return {"status": "manual_fallback_required", "blocked_reason": "screenshot requires manual foreground operation"}
    if action in {"click", "right-click", "context-menu", "double-click"}:
        return execute_click_windows(item)
    if action == "type":
        return execute_type_windows(item, request)
    if action == "hotkey":
        return execute_hotkey_windows(item)
    return {"status": "sensitive_action_blocked", "blocked_reason": f"unknown action: {action}"}


def execute_action_plan_with_adapter(request: dict[str, Any], plan: dict[str, Any], root: Path) -> dict[str, Any]:
    adapter = current_adapter()
    adapter_name = str(adapter.get("adapter") or "")
    if adapter_name not in {"macos-applescript", "windows-ui-automation"}:
        return {
            "status": "manual_fallback_required",
            "adapter": adapter.get("adapter"),
            "blocked_reason": "foreground action execution requires a supported foreground adapter",
        }
    executed: list[dict[str, Any]] = []
    for item in plan.get("actions", []):
        if not isinstance(item, dict):
            return {"status": "sensitive_action_blocked", "blocked_reason": "action plan item must be an object"}
        action = str(item.get("action") or "")
        if adapter_name == "macos-applescript" and action not in {"activate-chrome", "navigate"}:
            domain_guard = ensure_active_tab_allowed(request)
            if domain_guard.get("status") != "page_observed":
                domain_guard["executed_actions"] = executed
                return domain_guard
        if adapter_name == "windows-ui-automation":
            result = execute_single_action_windows(item, request, root)
        else:
            result = execute_single_action_macos(item, request, root)
        status = str(result.get("status") or "")
        executed.append(action_log_entry(item, status, {k: v for k, v in result.items() if k in {"delay_seconds", "clipboard_restored"}}))
        if status != "action_executed":
            result["executed_actions"] = executed
            return result
        if adapter_name == "macos-applescript" and action in {"click", "hotkey", "navigate"}:
            domain_guard = ensure_active_tab_allowed(request)
            if domain_guard.get("status") != "page_observed":
                domain_guard["executed_actions"] = executed
                return domain_guard
    return {"status": "action_plan_completed", "executed_actions": executed}


def run_action_plan(request: dict[str, Any], plan: dict[str, Any], root: Path) -> dict[str, Any]:
    validation = validate_request_data(request)
    if validation["status"] != "chrome_access_request_valid":
        return validation
    plan_validation = validate_action_plan(request, plan)
    if plan_validation["status"] != "chrome_access_request_valid":
        return plan_validation
    directory = artifact_dir(root, request)
    write_json(directory / "action-plan.json", plan)
    execution = execute_action_plan_with_adapter(request, plan, root)
    execution_status = str(execution.get("status") or "")
    write_request_and_log(
        root,
        request,
        [
            {
                "action": "run-action-plan",
                "status": execution_status,
                "executed_actions": execution.get("executed_actions", []),
            }
        ],
    )
    if execution_status != "action_plan_completed":
        execution.update(
            {
                "access_id": directory.name,
                "artifact_dir": str(directory),
                "artifacts": [str(directory / "action-plan.json")],
            }
        )
        return execution
    return {
        "status": "action_plan_completed",
        "access_id": directory.name,
        "artifact_dir": str(directory),
        "artifacts": [str(directory / "action-plan.json")],
        "executed_actions": execution.get("executed_actions", []),
    }


def start_readonly_worker(request: dict[str, Any], worker_request: dict[str, Any], root: Path) -> dict[str, Any]:
    validation = validate_request_data(request)
    if validation["status"] != "chrome_access_request_valid":
        return validation
    blocked_paths = scan_forbidden_credential_terms(
        worker_request,
        allowed_declaration_paths={("forbidden_inputs",)},
    )
    if blocked_paths:
        return {
            "status": "worker_raw_credential_input_blocked",
            "blocked_reason": "worker request contains credential-sensitive raw input markers outside forbidden_inputs",
            "blocked_paths": blocked_paths,
        }
    if worker_request.get("raw_evidence_policy") != RAW_EVIDENCE_POLICY:
        return {"status": "artifact_root_blocked", "blocked_reason": "worker raw evidence policy must be artifact-root-only"}
    directory = artifact_dir(root, request)
    packet = {
        "worker_request": worker_request,
        "host_mediated_only": True,
        "worker_launch_control_plane": False,
        "raw_credentials_to_worker": False,
        "credential_values_exported": False,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }
    write_json(directory / "readonly-worker-request.json", packet)
    write_request_and_log(root, request, [{"action": "start-readonly-worker", "status": "readonly_worker_request_ready"}])
    return {
        "status": "readonly_worker_request_ready",
        "access_id": directory.name,
        "artifact_dir": str(directory),
        "artifacts": [str(directory / "readonly-worker-request.json")],
    }


def export_observation_summary(path: Path) -> dict[str, Any]:
    data = read_json(path)
    if not isinstance(data, dict):
        return {"status": "malformed_observation", "blocked_reason": "observation must be a JSON object"}
    summary = {
        "status": "observation_summary_exported",
        "title": data.get("title", ""),
        "observed_url": data.get("observed_url", ""),
        "visible_text_summary": data.get("visible_text_summary", ""),
        "credential_values_exported": False,
        "download_contents_included": False,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }
    return summary


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=("json", "text"), default="text")


def main() -> int:
    parser = argparse.ArgumentParser(description="Foreground ordinary Chrome access adapter")
    sub = parser.add_subparsers(dest="command", required=True)

    status_p = sub.add_parser("status")
    add_common(status_p)

    adapter_p = sub.add_parser("adapter-capabilities")
    add_common(adapter_p)

    validate_p = sub.add_parser("validate-request")
    validate_p.add_argument("--request", required=True)
    add_common(validate_p)

    open_p = sub.add_parser("open-url-foreground")
    open_p.add_argument("--request", required=True)
    open_p.add_argument("--artifact-root", required=True)
    add_common(open_p)

    observe_p = sub.add_parser("observe-foreground-page")
    observe_p.add_argument("--request", required=True)
    observe_p.add_argument("--artifact-root", required=True)
    add_common(observe_p)

    capture_p = sub.add_parser("capture-visible-text")
    capture_p.add_argument("--request", required=True)
    capture_p.add_argument("--artifact-root", required=True)
    add_common(capture_p)

    inspect_p = sub.add_parser("inspect-credentials-redacted")
    inspect_p.add_argument("--request", required=True)
    inspect_p.add_argument("--artifact-root", required=True)
    add_common(inspect_p)

    download_p = sub.add_parser("download-file")
    download_p.add_argument("--request", required=True)
    download_p.add_argument("--artifact-root", required=True)
    add_common(download_p)

    finalize_p = sub.add_parser("finalize-download")
    finalize_p.add_argument("--request", required=True)
    finalize_p.add_argument("--downloaded-file", default="")
    finalize_p.add_argument("--artifact-root", required=True)
    add_common(finalize_p)

    plan_p = sub.add_parser("run-action-plan")
    plan_p.add_argument("--request", required=True)
    plan_p.add_argument("--action-plan", required=True)
    plan_p.add_argument("--artifact-root", required=True)
    add_common(plan_p)

    worker_p = sub.add_parser("start-readonly-worker")
    worker_p.add_argument("--request", required=True)
    worker_p.add_argument("--worker-request", required=True)
    worker_p.add_argument("--artifact-root", required=True)
    add_common(worker_p)

    summary_p = sub.add_parser("export-observation-summary")
    summary_p.add_argument("--observation", required=True)
    add_common(summary_p)

    args = parser.parse_args()

    try:
        if args.command == "status":
            return emit(current_adapter(), args.format)
        if args.command == "adapter-capabilities":
            return emit(adapter_capabilities(), args.format)
        if args.command == "validate-request":
            return emit(validate_request_file(Path(args.request)), args.format)

        request = read_json(Path(args.request)) if hasattr(args, "request") else {}
        if not isinstance(request, dict):
            return emit({"status": "malformed_request", "blocked_reason": "request must be a JSON object"}, args.format)

        artifact_root = Path(getattr(args, "artifact_root", "") or ".")
        if hasattr(args, "artifact_root"):
            artifact_guard = validate_artifact_root(artifact_root, REPO_ROOT, SKILL_DIR)
            if artifact_guard is not None:
                return emit(artifact_guard, args.format)
        if args.command == "open-url-foreground":
            validation = validate_request_data(request)
            if validation["status"] != "chrome_access_request_valid":
                return emit(validation, args.format)
            metadata = write_request_and_log(artifact_root, request, [{"action": "open-url-foreground", "status": "started"}])
            result = open_url_with_adapter(request)
            result.update(metadata)
            return emit(result, args.format)
        if args.command == "observe-foreground-page":
            validation = validate_request_data(request)
            if validation["status"] != "chrome_access_request_valid":
                return emit(validation, args.format)
            return emit(observe_with_adapter(request, artifact_root), args.format)
        if args.command == "capture-visible-text":
            return emit(capture_visible_text(request, artifact_root), args.format)
        if args.command == "inspect-credentials-redacted":
            return emit(credential_inspection(request, artifact_root), args.format)
        if args.command == "download-file":
            return emit(download_file(request, artifact_root), args.format)
        if args.command == "finalize-download":
            downloaded_file = Path(args.downloaded_file) if args.downloaded_file else None
            return emit(finalize_download(request, downloaded_file, artifact_root), args.format)
        if args.command == "run-action-plan":
            plan = read_json(Path(args.action_plan))
            if not isinstance(plan, dict):
                return emit({"status": "malformed_action_plan", "blocked_reason": "action plan must be a JSON object"}, args.format)
            return emit(run_action_plan(request, plan, artifact_root), args.format)
        if args.command == "start-readonly-worker":
            worker = read_json(Path(args.worker_request))
            if not isinstance(worker, dict):
                return emit({"status": "malformed_worker_request", "blocked_reason": "worker request must be a JSON object"}, args.format)
            return emit(start_readonly_worker(request, worker, artifact_root), args.format)
        if args.command == "export-observation-summary":
            return emit(export_observation_summary(Path(args.observation)), args.format)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return emit({"status": "fail", "error": str(exc), "recoverable": False}, getattr(args, "format", "json"))
    return emit({"status": "fail", "error": f"unknown command: {args.command}", "recoverable": False}, args.format)


if __name__ == "__main__":
    raise SystemExit(main())
