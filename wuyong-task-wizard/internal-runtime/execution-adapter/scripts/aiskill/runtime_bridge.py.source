#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib.util
import ipaddress
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


BRIDGE_VERSION = "0.2"
SUPPORTED_ACTIONS = {
    "start_process",
    "stop_process",
    "execute_command",
    "trigger_workflow",
    "call_api",
    "observe_ui",
    "observe_backend",
    "collect_logs",
}
DEFAULT_MAX_RESPONSE_BYTES = 1024 * 1024
DEFAULT_LOG_MAX_BYTES = 8192
BROAD_ALLOWED_DOMAINS = {
    "com",
    "net",
    "org",
    "io",
    "co",
    "co.uk",
    "app",
    "dev",
    "ai",
    "github.io",
    "pages.dev",
    "workers.dev",
    "vercel.app",
    "netlify.app",
    "web.app",
    "firebaseapp.com",
    "herokuapp.com",
    "azurewebsites.net",
    "amazonaws.com",
    "cloudfront.net",
    "appspot.com",
}
REDACTED = "[REDACTED]"
SENSITIVE_TEXT_MARKERS = (
    "authorization",
    "auth",
    "access_token",
    "token",
    "secret",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "api-key",
    "key",
    "session",
    "cookie",
    "code",
)
SENSITIVE_COMMAND_OPTIONS = (
    "--authorization",
    "--auth",
    "--access-token",
    "--token",
    "--secret",
    "--password",
    "--passwd",
    "--api-key",
    "--apikey",
    "--key",
    "--session",
    "--cookie",
)
SENSITIVE_HEADER_MARKERS = (
    "authorization",
    "cookie",
    "set-cookie",
    "proxy-authorization",
    "token",
    "secret",
    "api-key",
    "apikey",
    "access-key",
    "session",
    "private-token",
)
SENSITIVE_ENV_MARKERS = (
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "COOKIE",
    "API_KEY",
    "APIKEY",
    "PRIVATE_KEY",
    "ACCESS_KEY",
    "AUTHORIZATION",
)
POLICY_EVALUATION_FIELD = "policy_evaluation"
EXPLICIT_AUTHORIZATION_CAPABILITIES = {
    "allow_broad_domain",
    "allow_cwd_outside_boundary",
    "allow_private_network",
    "allow_sensitive_env",
    "allow_sensitive_headers",
    "call_api_mutating",
    "inherit_env_full",
    "observe_backend_by_pid",
    "stop_process",
}
LOCAL_EXECUTION_RISKS = {
    "",
    "unspecified",
    "readonly",
    "read_only",
    "writes_state",
    "process_lifecycle",
    "network",
    "test",
    "selftest",
}
HIGH_RISK_EXECUTION_POLICY: dict[str, tuple[str, str]] = {
    "git_commit": ("git", "commit"),
    "git_push": ("git", "push"),
    "git_force_push": ("git", "force_push"),
    "production": ("production", "production"),
    "production_mutation": ("production", "production_mutation"),
    "credential": ("credential", "credential"),
    "credential_export": ("credential", "credential_export"),
    "irreversible_operation": ("irreversible_operation", "irreversible_operation"),
    "irreversible_external_action": (
        "irreversible_operation",
        "irreversible_external_action",
    ),
    "external_cost": ("external_cost", "external_cost"),
    "payment": ("external_cost", "payment"),
    "purchase": ("external_cost", "purchase"),
}
_POLICY_ENGINE_CACHE: Any | None = None
_TRUSTED_POLICY_REGISTRY: dict[tuple[str, str, str], dict[str, Any]] = {}
_TRUSTED_PROCESS_REGISTRY: dict[str, dict[str, Any]] = {}
SECRET_PREVIEW_PATTERNS = (
    re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"\bghp_[A-Za-z0-9_]{8,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{8,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{12,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
    re.compile(r"(?i)\b(authorization|cookie|set-cookie|x-api-key|x-auth-token|proxy-authorization)\s*[:=]\s*\S+"),
    re.compile(r"(?i)\b(token|secret|password|api[_-]?key)\s*[:=]\s*\S+"),
)


def _now() -> float:
    return time.time()


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _string_list(value: Any) -> list[str]:
    return [str(item) for item in _as_list(value) if str(item)]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _is_under(path: Path, parent: Path) -> bool:
    resolved_path = path.resolve()
    resolved_parent = parent.resolve()
    return resolved_path == resolved_parent or resolved_parent in resolved_path.parents


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _implementation_root(params: dict[str, Any]) -> Path:
    raw = str(params.get("implementation_root") or os.environ.get("IMPLEMENTATION_ROOT") or "").strip()
    return Path(raw).expanduser().resolve() if raw else _repo_root()


def _allowed_artifact_roots(params: dict[str, Any]) -> list[Path]:
    roots = [
        _implementation_root(params) / "codex_artifact",
        Path(tempfile.gettempdir()),
    ]
    return [root.resolve() for root in roots]


def _resolve_path(raw: str, base: Path) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def _policy_list(work_unit: dict[str, Any], params: dict[str, Any], *keys: str) -> list[str]:
    values: list[str] = []
    for source in (work_unit, params):
        if not isinstance(source, dict):
            continue
        for key in keys:
            values.extend(_string_list(source.get(key)))
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _policy_paths(raw_paths: list[str], base: Path) -> list[Path]:
    return [_resolve_path(raw, base) for raw in raw_paths]


def _path_boundary_error(
    path: Path,
    *,
    allowed_paths: list[Path],
    no_touch_paths: list[Path],
    require_explicit_allowed: bool,
    purpose: str,
) -> tuple[str, str]:
    if require_explicit_allowed and not allowed_paths:
        return "path_allowed_boundary_required", f"{purpose} requires explicit allowed_paths"
    if no_touch_paths and any(_is_under(path, blocked) for blocked in no_touch_paths):
        return "path_inside_no_touch_boundary", f"{purpose} is inside no_touch_paths: {path}"
    if allowed_paths and not any(_is_under(path, allowed) for allowed in allowed_paths):
        return "path_outside_allowed_boundary", f"{purpose} is outside allowed_paths: {path}"
    return "", ""


def _path_policy(
    work_unit: dict[str, Any],
    params: dict[str, Any],
    *,
    base: Path,
    include_implementation_root: bool = False,
) -> tuple[list[Path], list[Path]]:
    implementation_root = _implementation_root(params)
    allowed = _policy_paths(_policy_list(work_unit, params, "allowed_paths", "allowed_reads"), implementation_root)
    no_touch = _policy_paths(_policy_list(work_unit, params, "no_touch_paths", "no_touch"), implementation_root)
    if include_implementation_root:
        allowed = [implementation_root, *allowed]
    return allowed, no_touch


def _policy_engine_module() -> Any:
    global _POLICY_ENGINE_CACHE
    if _POLICY_ENGINE_CACHE is not None:
        return _POLICY_ENGINE_CACHE
    wizard_root = Path(__file__).resolve().parents[4]
    engine_path = wizard_root / "internal-modules" / "wuyong-policy-enforcer" / "scripts" / "policy_engine.py"
    if not engine_path.is_file():
        raise RuntimeError("canonical Policy engine is unavailable")
    spec = importlib.util.spec_from_file_location("wuyong_execution_policy_engine", engine_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("canonical Policy engine cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _POLICY_ENGINE_CACHE = module
    return module


def _policy_request_sha256(request: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def register_trusted_policy_authorization(
    work_unit: dict[str, Any],
    capability: str,
    request: dict[str, Any],
    authorization_context: Any,
) -> dict[str, Any]:
    """Trusted same-process host hook; serialized work-unit fields cannot invoke it."""

    if capability == "execute_command":
        raise ValueError(
            "execute_command authorization must use "
            "register_trusted_execution_authorization"
        )

    return _register_trusted_policy_authorization(
        work_unit,
        capability,
        request,
        authorization_context,
    )


def _register_trusted_policy_authorization(
    work_unit: dict[str, Any],
    capability: str,
    request: dict[str, Any],
    authorization_context: Any,
) -> dict[str, Any]:

    params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    task_identity = _task_identity(work_unit, params)
    if not task_identity:
        raise ValueError("task identity is required for trusted Policy authorization")
    module = _policy_engine_module()
    if not isinstance(authorization_context, module.AuthorizationContext):
        raise TypeError("authorization_context must be the canonical non-serialized AuthorizationContext")
    result = module.evaluate_trusted_policy_decision(request, authorization_context)
    request_sha256 = _policy_request_sha256(request)
    for key in tuple(_TRUSTED_POLICY_REGISTRY):
        if key[0] == task_identity and key[1] == capability:
            del _TRUSTED_POLICY_REGISTRY[key]
    _TRUSTED_POLICY_REGISTRY[(task_identity, capability, request_sha256)] = {
        "work_unit": work_unit,
        "result": dict(result),
    }
    return {
        "task_identity": task_identity,
        "adapter_capability": capability,
        "request_sha256": request_sha256,
        "decision": result.get("decision"),
    }


def register_trusted_execution_authorization(
    work_unit: dict[str, Any],
    authorization_context: Any,
) -> dict[str, Any]:
    """Register one exact command request; callers cannot substitute a request."""

    params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    request = execution_policy_request(work_unit, params)
    return _register_trusted_policy_authorization(
        work_unit,
        "execute_command",
        request,
        authorization_context,
    )


def _policy_evaluation(work_unit: dict[str, Any], params: dict[str, Any], capability: str) -> dict[str, Any] | None:
    for source in (params, work_unit):
        if not isinstance(source, dict):
            continue
        evaluations = _as_list(source.get("policy_evaluations"))
        singular = source.get(POLICY_EVALUATION_FIELD)
        if singular is not None:
            evaluations.append(singular)
        for evaluation in evaluations:
            if isinstance(evaluation, dict) and str(evaluation.get("adapter_capability") or "") == capability:
                return evaluation
    return None


def canonical_policy_result(
    work_unit: dict[str, Any],
    params: dict[str, Any],
    capability: str,
) -> tuple[dict[str, Any] | None, str]:
    """Recompute a structured Policy request; caller-supplied allow/status is never authoritative."""

    evaluation = _policy_evaluation(work_unit, params, capability)
    if evaluation is None:
        return None, "canonical policy_evaluation is required"
    if str(evaluation.get("adapter_capability") or "") != capability:
        return None, f"policy_evaluation.adapter_capability must equal {capability}"
    request = evaluation.get("request")
    if not isinstance(request, dict):
        return None, "policy_evaluation.request must be an object"
    try:
        module = _policy_engine_module()
        if "authorization_context" in evaluation:
            return None, "serialized policy_evaluation.authorization_context is never authority"
        if capability in EXPLICIT_AUTHORIZATION_CAPABILITIES:
            params_identity = _task_identity(work_unit, params)
            request_sha256 = _policy_request_sha256(request)
            binding = _TRUSTED_POLICY_REGISTRY.get((params_identity, capability, request_sha256))
            if binding is None or binding.get("work_unit") is not work_unit:
                return None, f"{capability} requires trusted same-process canonical Policy authorization"
            result = binding.get("result")
            if not isinstance(result, dict):
                return None, f"{capability} trusted Policy binding is invalid"
        else:
            result = module.evaluate_policy_decision(request)
    except (ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
        return None, f"canonical Policy evaluation failed: {type(exc).__name__}: {exc}"
    supplied_result = evaluation.get("result")
    if supplied_result is not None and supplied_result != result:
        return None, "policy_evaluation.result does not match canonical recomputation"
    return result, ""


def policy_allows(work_unit: dict[str, Any], params: dict[str, Any], capability: str) -> bool:
    result, error = canonical_policy_result(work_unit, params, capability)
    return not error and isinstance(result, dict) and result.get("decision") == "allow"


def _policy_bypass_error(work_unit: dict[str, Any], params: dict[str, Any], capability: str) -> tuple[str, str]:
    if policy_allows(work_unit, params, capability):
        return "", ""
    return "policy_decision_required", f"{capability}=true requires approved Policy Decision"


def _value_present(value: Any) -> bool:
    return value not in (None, "", [])


def _work_unit_flag(work_unit: dict[str, Any], params: dict[str, Any], key: str) -> Any:
    return params.get(key) if key in params else work_unit.get(key)


def _execution_risk(work_unit: dict[str, Any], params: dict[str, Any]) -> str:
    top_level = str(work_unit.get("execution_risk") or "").strip().lower()
    nested = str(params.get("execution_risk") or "").strip().lower()
    if top_level and nested and top_level != nested:
        raise ValueError(
            "top-level and params.execution_risk conflict; refusing ambiguous authorization"
        )
    return nested or top_level or "unspecified"


def _command_policy_text(command: list[str] | str) -> str:
    if isinstance(command, list):
        return subprocess.list2cmdline(command)
    return command


def execution_policy_request(
    work_unit: dict[str, Any],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the exact Policy request used at the command execution boundary."""

    actual_params = params if isinstance(params, dict) else (
        work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    )
    command, _, command_error, command_message = _command_from_params(work_unit, actual_params)
    if command_error:
        raise ValueError(command_message)
    risk = _execution_risk(work_unit, actual_params)
    return _execution_policy_request_from_snapshot(
        command,
        risk,
        work_unit=work_unit,
        params=actual_params,
    )


def _execution_policy_request_from_snapshot(
    command: list[str] | str,
    risk: str,
    *,
    work_unit: dict[str, Any],
    params: dict[str, Any],
) -> dict[str, Any]:
    """Build a Policy request from the immutable execution-boundary values."""

    category, action_type = HIGH_RISK_EXECUTION_POLICY.get(risk, ("shell", "shell"))
    command_text = _command_policy_text(command)
    module = _policy_engine_module()
    target_command = command_text
    if isinstance(command, list) and command:
        executable_name = Path(str(command[0])).name.casefold()
        if executable_name in {"cmd", "cmd.exe"}:
            command_switch = next(
                (index for index, value in enumerate(command[1:], start=1) if str(value).casefold() in {"/c", "/k"}),
                -1,
            )
            if command_switch >= 0 and command_switch + 1 < len(command):
                target_command = subprocess.list2cmdline([str(value) for value in command[command_switch + 1 :]])
        elif not module.destructive_command_targets(command_text):
            # Policy parsing is command-name based.  Preserve the exact argv in
            # the request while normalizing only the executable basename for
            # destructive-target discovery.
            target_command = subprocess.list2cmdline(
                [Path(str(command[0])).name, *[str(value) for value in command[1:]]]
            )
    target_paths = list(module.destructive_command_targets(target_command))
    return {
        "category": category,
        "action": "execute_command",
        # Policy classification receives the semantic command (for example the
        # command after ``cmd /c``).  The complete immutable argv remains below
        # and is included in the request digest.
        "command": target_command,
        "target_paths": target_paths,
        "no_touch_paths": _policy_list(work_unit, params, "no_touch_paths", "no_touch"),
        "repository_root": str(_implementation_root(params)),
        "parameters": {
            "action_type": action_type,
            "argv": list(command) if isinstance(command, list) else None,
            "shell": isinstance(command, str),
            "declared_execution_risk": risk,
        },
    }


def _registered_policy_result(
    work_unit: dict[str, Any],
    params: dict[str, Any],
    capability: str,
    request: dict[str, Any],
    *,
    consume: bool = False,
) -> dict[str, Any] | None:
    task_identity = _task_identity(work_unit, params)
    if not task_identity:
        return None
    key = (task_identity, capability, _policy_request_sha256(request))
    binding = _TRUSTED_POLICY_REGISTRY.get(key)
    if binding is None or binding.get("work_unit") is not work_unit:
        return None
    if consume:
        del _TRUSTED_POLICY_REGISTRY[key]
    result = binding.get("result")
    return dict(result) if isinstance(result, dict) else None


def _execution_policy_error(
    work_unit: dict[str, Any],
    params: dict[str, Any],
    request: dict[str, Any],
    risk: str,
) -> tuple[str, str]:
    """Require a trusted, exact-request Policy result for risky commands."""

    try:
        module = _policy_engine_module()
        diagnostic = module.evaluate_policy_decision(request)
    except (ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
        return "policy_decision_required", (
            f"canonical Policy evaluation failed: {type(exc).__name__}: {exc}"
        )

    diagnostic_decision = str(diagnostic.get("decision") or "")
    # A destructive command target always requires a trusted same-process
    # authorization bound to the exact request.  The local diagnostic result
    # is sufficient only for non-destructive reads/writes inside the declared
    # implementation root.
    if (
        risk in LOCAL_EXECUTION_RISKS
        and diagnostic_decision == "allow"
        and not request.get("target_paths")
    ):
        return "", ""

    trusted = _registered_policy_result(
        work_unit,
        params,
        "execute_command",
        request,
        consume=True,
    )
    if trusted is None:
        return "policy_decision_required", (
            f"execution_risk={risk} requires trusted same-process Policy authorization "
            "bound to this exact command request"
        )
    decision = str(trusted.get("decision") or "")
    if decision == "allow":
        return "", ""
    if decision == "needs_user_decision":
        return "policy_user_decision_required", (
            f"Policy requires a current-user decision for execution_risk={risk}"
        )
    if decision == "block":
        return "policy_blocked", f"Policy blocked execution_risk={risk}"
    return "policy_decision_required", "trusted Policy result has an invalid decision"


def _preview_policy_error(work_unit: dict[str, Any], params: dict[str, Any]) -> tuple[str, str]:
    if not (_work_unit_flag(work_unit, params, "allow_redacted_preview")):
        return "", ""
    return _policy_bypass_error(work_unit, params, "allow_redacted_preview")


def _guard_single_path(
    work_unit: dict[str, Any],
    params: dict[str, Any],
    raw: str,
    *,
    base: Path,
    purpose: str,
    require_explicit_allowed: bool = True,
    include_implementation_root: bool = False,
    extra_allowed_paths: list[Path] | None = None,
) -> tuple[Path | None, str, str]:
    path = _resolve_path(raw, base)
    allowed, no_touch = _path_policy(work_unit, params, base=base, include_implementation_root=include_implementation_root)
    if extra_allowed_paths:
        allowed = [*allowed, *extra_allowed_paths]
    code, message = _path_boundary_error(
        path,
        allowed_paths=allowed,
        no_touch_paths=no_touch,
        require_explicit_allowed=require_explicit_allowed,
        purpose=purpose,
    )
    return (None, code, message) if code else (path, "", "")


def _guard_paths(
    work_unit: dict[str, Any],
    params: dict[str, Any],
    raw_paths: list[str],
    *,
    base: Path,
    purpose: str,
) -> tuple[list[Path], str, str]:
    guarded: list[Path] = []
    for raw in raw_paths:
        path, code, message = _guard_single_path(work_unit, params, raw, base=base, purpose=purpose)
        if code:
            return [], code, message
        if path is not None:
            guarded.append(path)
    return guarded, "", ""


def _env_key_sensitive(name: str) -> bool:
    upper_name = name.upper()
    return any(marker in upper_name for marker in SENSITIVE_ENV_MARKERS)


def _parent_env(work_unit: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, str] | None, str, str]:
    inherit_env = str(params.get("inherit_env") or work_unit.get("inherit_env") or "safe").strip().lower()
    if inherit_env not in {"safe", "none", "full"}:
        return None, "invalid_inherit_env", "inherit_env must be one of safe, none, full"
    if inherit_env == "none":
        return {}, "", ""
    if inherit_env == "full":
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "inherit_env_full")
        if policy_error:
            return None, policy_error, policy_message
        return os.environ.copy(), "", ""
    return {key: value for key, value in os.environ.items() if not _env_key_sensitive(key)}, "", ""


def _command_env(work_unit: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, str] | None, str, str]:
    env, env_error, env_message = _parent_env(work_unit, params)
    if env_error or env is None:
        return None, env_error, env_message
    raw_env = params.get("env")
    if raw_env is None:
        return env, "", ""
    if not isinstance(raw_env, dict):
        return None, "env_object_required", "params.env must be an object"
    allowlist = set(_string_list(params.get("env_allowlist")))
    allow_sensitive = bool(params.get("allow_sensitive_env"))
    if allow_sensitive:
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "allow_sensitive_env")
        if policy_error:
            return None, policy_error, policy_message
    for key, value in raw_env.items():
        name = str(key)
        if allowlist and name not in allowlist:
            return None, "env_key_not_allowlisted", f"env key is not in env_allowlist: {name}"
        if not allow_sensitive and _env_key_sensitive(name):
            return None, "sensitive_env_key_blocked", f"sensitive env key requires explicit policy allowance: {name}"
        env[name] = str(value)
    return env, "", ""


def _domain_allowed(hostname: str, allowed_domains: list[str]) -> bool:
    host = hostname.lower().rstrip(".")
    for raw_domain in allowed_domains:
        domain = raw_domain.lower().strip().rstrip(".")
        if not domain:
            continue
        if host == domain or host.endswith(f".{domain}"):
            return True
    return False


def _broad_allowed_domains(allowed_domains: list[str]) -> list[str]:
    broad: list[str] = []
    for raw_domain in allowed_domains:
        domain = raw_domain.lower().strip().rstrip(".")
        if domain in BROAD_ALLOWED_DOMAINS:
            broad.append(domain)
    return broad


def _network_address_policy_error(address: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_localhost: bool, allow_private_network: bool) -> tuple[str, str]:
    if address.is_loopback and not allow_localhost:
        return "localhost_not_allowed", "loopback API calls require allow_localhost=true"
    if (address.is_private or address.is_link_local) and not (allow_private_network or address.is_loopback):
        return "private_network_not_allowed", "private network API calls require allow_private_network=true"
    return "", ""


def _url_policy_error(work_unit: dict[str, Any], params: dict[str, Any], url: str) -> tuple[str, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return "url_scheme_not_allowed", "only http and https URLs are allowed"
    hostname = parsed.hostname or ""
    if not hostname:
        return "url_host_required", "URL host is required"
    allowed_domains = _policy_list(work_unit, params, "allowed_domains")
    if not allowed_domains:
        return "allowed_domains_required", "params.allowed_domains is required for API calls"
    broad_domains = _broad_allowed_domains(allowed_domains)
    if broad_domains:
        if not (params.get("allow_broad_domain") or work_unit.get("allow_broad_domain")):
            return "allowed_domain_too_broad", f"allowed_domains is too broad: {', '.join(broad_domains)}"
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "allow_broad_domain")
        if policy_error:
            return policy_error, policy_message
    if not _domain_allowed(hostname, allowed_domains):
        return "domain_outside_allowed_boundary", f"URL host is outside allowed_domains: {hostname}"
    allow_localhost = bool(params.get("allow_localhost") or work_unit.get("allow_localhost"))
    allow_private_network = bool(params.get("allow_private_network") or work_unit.get("allow_private_network"))
    if allow_localhost:
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "allow_localhost")
        if policy_error:
            return policy_error, policy_message
    if allow_private_network:
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "allow_private_network")
        if policy_error:
            return policy_error, policy_message
    host_lower = hostname.lower()
    if host_lower in {"localhost", "localhost.localdomain"} and not allow_localhost:
        return "localhost_not_allowed", "localhost API calls require allow_localhost=true"
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address is not None:
        return _network_address_policy_error(address, allow_localhost=allow_localhost, allow_private_network=allow_private_network)
    if params.get("resolve_host_for_network_policy") or work_unit.get("resolve_host_for_network_policy"):
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            resolved = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            return "url_host_resolution_failed", f"host resolution failed for network policy: {exc}"
        for item in resolved:
            try:
                resolved_address = ipaddress.ip_address(str(item[4][0]))
            except (ValueError, IndexError):
                continue
            address_error, address_message = _network_address_policy_error(
                resolved_address,
                allow_localhost=allow_localhost,
                allow_private_network=allow_private_network,
            )
            if address_error:
                return address_error, address_message
    return "", ""


def _header_key_sensitive(name: str) -> bool:
    lowered = name.lower()
    return any(marker in lowered for marker in SENSITIVE_HEADER_MARKERS)


def _request_headers_error(work_unit: dict[str, Any], headers: dict[str, str], params: dict[str, Any]) -> tuple[str, str]:
    if params.get("allow_sensitive_headers") or work_unit.get("allow_sensitive_headers"):
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "allow_sensitive_headers")
        if policy_error:
            return policy_error, policy_message
        return "", ""
    for key in headers:
        if _header_key_sensitive(key):
            return "sensitive_request_header_blocked", f"sensitive request header requires explicit policy allowance: {key}"
    return "", ""


def _redact_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        key: REDACTED if _header_key_sensitive(key) else value
        for key, value in headers.items()
    }


def _redact_sensitive_text(text: str) -> str:
    redacted = text
    for pattern in SECRET_PREVIEW_PATTERNS:
        redacted = pattern.sub(lambda match: match.group(1) + " " + REDACTED if match.groups() else REDACTED, redacted)
    for marker in SENSITIVE_TEXT_MARKERS:
        redacted = re.sub(rf"(?i)\b{re.escape(marker)}\b", REDACTED, redacted)
    return redacted


def _query_key_sensitive(name: str) -> bool:
    lowered = name.lower()
    return any(marker in lowered for marker in SENSITIVE_TEXT_MARKERS)


def _redact_url(url: str) -> tuple[str, bool]:
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return _redact_sensitive_text(url), True
    changed = False
    hostname = parsed.hostname or ""
    netloc = hostname
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"
    if parsed.username or parsed.password:
        changed = True
    query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    redacted_pairs: list[tuple[str, str]] = []
    for key, value in query_pairs:
        if _query_key_sensitive(key):
            redacted_pairs.append((key, REDACTED))
            changed = True
        else:
            redacted_value = _redact_sensitive_text(value)
            redacted_pairs.append((key, redacted_value))
            changed = changed or redacted_value != value
    redacted_query = urllib.parse.urlencode(redacted_pairs, doseq=True)
    redacted_fragment = _redact_sensitive_text(parsed.fragment) if parsed.fragment else ""
    changed = changed or redacted_fragment != parsed.fragment
    redacted = urllib.parse.urlunsplit((parsed.scheme, netloc, parsed.path, redacted_query, redacted_fragment))
    return redacted, changed


def _redact_command(command: list[str] | str) -> tuple[list[str] | str, bool]:
    if isinstance(command, str):
        redacted = _redact_sensitive_text(command)
        return redacted, redacted != command
    redacted_items: list[str] = []
    changed = False
    redact_next = False
    for item in command:
        value = str(item)
        lowered = value.lower()
        if redact_next:
            redacted_items.append(REDACTED)
            changed = True
            redact_next = False
            continue
        if lowered in SENSITIVE_COMMAND_OPTIONS:
            redacted_items.append(value)
            redact_next = True
            continue
        if any(lowered.startswith(option + "=") for option in SENSITIVE_COMMAND_OPTIONS):
            option = value.split("=", 1)[0]
            redacted_items.append(f"{option}={REDACTED}")
            changed = True
            continue
        redacted_value = _redact_sensitive_text(value)
        redacted_items.append(redacted_value)
        changed = changed or redacted_value != value
    return redacted_items, changed


def _command_metadata(command: list[str] | str, *, shell: bool, cwd: str, **extra: Any) -> dict[str, Any]:
    redacted_command, command_redacted = _redact_command(command)
    metadata = {
        "command": redacted_command,
        "command_redacted": command_redacted,
        "raw_command_in_artifact": False,
        "shell": shell,
        "cwd": cwd,
    }
    metadata.update(extra)
    return metadata


def _artifact_info(path: Path) -> dict[str, Any]:
    return {
        "artifact": str(path),
        "bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256(path) if path.exists() else "",
    }


def _stdio_logs(
    stdout_path: Path,
    stderr_path: Path,
    *,
    stdout_text: str = "",
    stderr_text: str = "",
    allow_redacted_preview: bool = False,
) -> dict[str, Any]:
    stdio = {
        "stdout_artifact": str(stdout_path),
        "stderr_artifact": str(stderr_path),
        "stdout_bytes": stdout_path.stat().st_size,
        "stderr_bytes": stderr_path.stat().st_size,
        "stdout_sha256": _sha256(stdout_path),
        "stderr_sha256": _sha256(stderr_path),
    }
    if allow_redacted_preview:
        stdio["stdout_preview_redacted"] = _redacted_preview(stdout_text)
        stdio["stderr_preview_redacted"] = _redacted_preview(stderr_text)
    return {**stdio, "stdio": dict(stdio)}


def _redacted_preview(text: str) -> str:
    preview = text[-1000:]
    return _redact_sensitive_text(preview)


def _text_or_empty(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _file_state(paths: list[Path]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for path in paths:
        if path.exists() and path.is_file():
            result[str(path)] = {
                "exists": True,
                "size": path.stat().st_size,
                "sha256": _sha256(path),
                "mtime": path.stat().st_mtime,
            }
        else:
            result[str(path)] = {"exists": False, "size": 0, "sha256": "", "mtime": 0}
    return result


def _state_delta(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for path in sorted(set(before) | set(after)):
        if before.get(path) != after.get(path):
            changes.append({"path": path, "before": before.get(path, {}), "after": after.get(path, {})})
    return changes


def _artifact_root(params: dict[str, Any]) -> tuple[Path | None, str]:
    raw = str(params.get("artifact_root") or "").strip()
    if not raw:
        return None, "artifact_root_required"
    root = Path(raw).expanduser().resolve()
    allowed_roots = _allowed_artifact_roots(params)
    if not any(_is_under(root, allowed) for allowed in allowed_roots):
        return None, "artifact_root_outside_allowed_boundary"
    root.mkdir(parents=True, exist_ok=True)
    return root, ""


def _write_text(root: Path, name: str, text: str) -> str:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", errors="replace")
    return str(path)


def _write_json(root: Path, name: str, payload: Any) -> str:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return str(path)


def _base_result(work_unit: dict[str, Any], action: str, started: float) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "bridge_version": BRIDGE_VERSION,
        "work_unit_id": str(work_unit.get("id") or work_unit.get("work_unit_id") or ""),
        "action": action,
        "target": str(work_unit.get("target") or ""),
        "success": False,
        "status": "blocked",
        "execution_claim": "not_executed",
        "state_change": "",
        "observation": {
            "backend_state": {},
            "frontend_state": {},
            "electron_state": {},
            "logs": {},
            "api_response": {},
            "process_state": {},
        },
        "evidence": {
            "artifacts": [],
            "state_delta": [],
            "raw_payload_in_context": False,
        },
        "started_at": _iso(started),
        "ended_at": "",
        "duration_seconds": 0,
        "errors": [],
    }


def _finish(result: dict[str, Any], started: float) -> dict[str, Any]:
    ended = _now()
    result["ended_at"] = _iso(ended)
    result["duration_seconds"] = round(ended - started, 3)
    return result


def _blocked(work_unit: dict[str, Any], action: str, started: float, code: str, message: str) -> dict[str, Any]:
    result = _base_result(work_unit, action, started)
    result["status"] = "blocked"
    result["errors"].append({"code": code, "message": message})
    return _finish(result, started)


def _failed(
    work_unit: dict[str, Any],
    action: str,
    started: float,
    code: str,
    message: str,
    *,
    execution_claim: str = "not_executed",
) -> dict[str, Any]:
    result = _base_result(work_unit, action, started)
    result["status"] = "failed"
    result["execution_claim"] = execution_claim
    result["errors"].append({"code": code, "message": message})
    return _finish(result, started)


def _timeout_seconds(params: dict[str, Any], default: float) -> tuple[float, str]:
    try:
        timeout = float(params.get("timeout_seconds") or default)
    except (TypeError, ValueError):
        return 0, "invalid_timeout_seconds"
    if timeout <= 0:
        return 0, "invalid_timeout_seconds"
    return timeout, ""


def _positive_int_param(params: dict[str, Any], key: str, default: int) -> tuple[int, str]:
    try:
        value = int(params.get(key) or default)
    except (TypeError, ValueError):
        return 0, f"invalid_{key}"
    if value <= 0:
        return 0, f"invalid_{key}"
    return value, ""


def _read_bounded_response(response: Any, max_bytes: int) -> tuple[bytes, bool]:
    body = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        return body[:max_bytes], True
    return body, False


def _api_mutation_policy_error(
    work_unit: dict[str, Any],
    params: dict[str, Any],
    method: str,
    *,
    has_body: bool,
) -> tuple[str, str]:
    if method in {"GET", "HEAD"} and not has_body:
        return "", ""
    if policy_allows(work_unit, params, "call_api_mutating"):
        return "", ""
    return "policy_decision_required", "mutating API calls require approved Policy Decision for call_api_mutating"


def _command_from_params(work_unit: dict[str, Any], params: dict[str, Any]) -> tuple[list[str] | str, bool, str, str]:
    command = params.get("command") or params.get("argv")
    if isinstance(command, list) and all(isinstance(item, (str, int, float)) for item in command):
        return [str(item) for item in command], False, "", ""
    if isinstance(command, str):
        return command, True, "", ""
    return [], False, "command_required", "command or argv is required"


def _execute_command(
    work_unit: dict[str, Any],
    started: float,
    *,
    result_action: str = "execute_command",
) -> dict[str, Any]:
    raw_params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    # Snapshot the mutable boundary once.  Policy and subprocess execution must see
    # the same command/risk pair even if another in-process caller retains a reference.
    params = dict(raw_params)
    root, root_error = _artifact_root(params)
    if root is None:
        return _blocked(work_unit, result_action, started, root_error, "params.artifact_root or ARTIFACT_ROOT is required")
    command, shell, command_error, command_message = _command_from_params(work_unit, params)
    if command_error:
        return _blocked(work_unit, result_action, started, command_error, command_message)
    command_snapshot = list(command) if isinstance(command, list) else command
    try:
        risk_snapshot = _execution_risk(work_unit, params)
    except ValueError as exc:
        return _blocked(
            work_unit,
            result_action,
            started,
            "execution_risk_conflict",
            str(exc),
        )
    work_unit_snapshot = dict(work_unit)
    work_unit_snapshot["params"] = params
    policy_request = _execution_policy_request_from_snapshot(
        command_snapshot,
        risk_snapshot,
        work_unit=work_unit_snapshot,
        params=params,
    )
    policy_error, policy_message = _execution_policy_error(
        work_unit,
        params,
        policy_request,
        risk_snapshot,
    )
    if policy_error:
        return _blocked(work_unit, result_action, started, policy_error, policy_message)
    preview_error, preview_message = _preview_policy_error(work_unit, params)
    if preview_error:
        return _blocked(work_unit, result_action, started, preview_error, preview_message)

    cwd_raw = str(params.get("cwd") or os.getcwd())
    allow_cwd_outside = bool(params.get("allow_cwd_outside_boundary") or work_unit.get("allow_cwd_outside_boundary"))
    if allow_cwd_outside:
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "allow_cwd_outside_boundary")
        if policy_error:
            return _blocked(work_unit, result_action, started, policy_error, policy_message)
    cwd_path, cwd_error, cwd_message = _guard_single_path(
        work_unit,
        params,
        cwd_raw,
        base=Path(os.getcwd()),
        purpose="cwd",
        require_explicit_allowed=False,
        include_implementation_root=not allow_cwd_outside,
    )
    if cwd_error:
        return _blocked(work_unit, result_action, started, cwd_error, cwd_message)
    cwd = str(cwd_path or Path(cwd_raw).expanduser().resolve())
    state_path_values = _string_list(params.get("state_files") or params.get("state_paths"))
    state_paths, state_error, state_message = _guard_paths(
        work_unit,
        params,
        state_path_values,
        base=Path(cwd),
        purpose="state_files",
    )
    if state_error:
        return _blocked(work_unit, result_action, started, state_error, state_message)
    before = _file_state(state_paths)
    timeout, timeout_error = _timeout_seconds(params, 60)
    if timeout_error:
        return _blocked(work_unit, result_action, started, timeout_error, "timeout_seconds must be a positive number")
    env, env_error, env_message = _command_env(work_unit, params)
    if env_error or env is None:
        return _blocked(work_unit, result_action, started, env_error, env_message)

    try:
        proc = subprocess.run(
            command_snapshot,
            cwd=cwd,
            env=env,
            shell=shell,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _text_or_empty(exc.stdout)
        stderr = _text_or_empty(exc.stderr)
        stdout_path = Path(_write_text(root, "stdout.log", stdout))
        stderr_path = Path(_write_text(root, "stderr.log", stderr))
        command_path = _write_json(
            root,
            "command.json",
            _command_metadata(command, shell=shell, cwd=cwd, timeout_seconds=timeout, timed_out=True),
        )
        result = _base_result(work_unit, result_action, started)
        result["status"] = "failed"
        result["execution_claim"] = "executed"
        result["state_change"] = f"command timed out after {timeout:g} seconds"
        result["observation"]["process_state"] = {
            "returncode": 124,
            "cwd": cwd,
            "shell": shell,
            "command_kind": "shell" if shell else "argv",
            "timed_out": True,
        }
        result["observation"]["logs"] = _stdio_logs(stdout_path, stderr_path)
        result["evidence"]["artifacts"] = [command_path, str(stdout_path), str(stderr_path)]
        result["errors"].append({"code": "command_timeout", "message": result["state_change"]})
        return _finish(result, started)
    except OSError as exc:
        return _failed(work_unit, result_action, started, "command_start_failed", f"{type(exc).__name__}: {exc}")
    after = _file_state(state_paths)
    delta = _state_delta(before, after)
    stdout_path = Path(_write_text(root, "stdout.log", proc.stdout))
    stderr_path = Path(_write_text(root, "stderr.log", proc.stderr))
    command_path = _write_json(root, "command.json", _command_metadata(command, shell=shell, cwd=cwd, returncode=proc.returncode))

    result = _base_result(work_unit, result_action, started)
    result["success"] = proc.returncode == 0
    result["status"] = "executed" if proc.returncode == 0 else "failed"
    result["execution_claim"] = "executed"
    result["state_change"] = (
        f"command exited {proc.returncode}; {len(delta)} tracked state file(s) changed"
        if state_paths
        else f"command exited {proc.returncode}; no explicit state_files were provided"
    )
    result["observation"]["process_state"] = {
        "returncode": proc.returncode,
        "cwd": cwd,
        "shell": shell,
        "command_kind": "shell" if shell else "argv",
    }
    result["observation"]["logs"] = _stdio_logs(
        stdout_path,
        stderr_path,
        stdout_text=proc.stdout,
        stderr_text=proc.stderr,
        allow_redacted_preview=bool(_work_unit_flag(work_unit, params, "allow_redacted_preview")),
    )
    result["evidence"]["artifacts"] = [command_path, str(stdout_path), str(stderr_path)]
    result["evidence"]["state_delta"] = delta
    result["evidence"]["raw_payload_in_context"] = False
    return _finish(result, started)


def _start_process(work_unit: dict[str, Any], started: float) -> dict[str, Any]:
    params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    root, root_error = _artifact_root(params)
    if root is None:
        return _blocked(work_unit, "start_process", started, root_error, "params.artifact_root or ARTIFACT_ROOT is required")
    command, shell, command_error, command_message = _command_from_params(work_unit, params)
    if command_error:
        return _blocked(work_unit, "start_process", started, command_error, command_message)
    cwd_raw = str(params.get("cwd") or os.getcwd())
    allow_cwd_outside = bool(params.get("allow_cwd_outside_boundary") or work_unit.get("allow_cwd_outside_boundary"))
    if allow_cwd_outside:
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "allow_cwd_outside_boundary")
        if policy_error:
            return _blocked(work_unit, "start_process", started, policy_error, policy_message)
    cwd_path, cwd_error, cwd_message = _guard_single_path(
        work_unit,
        params,
        cwd_raw,
        base=Path(os.getcwd()),
        purpose="cwd",
        require_explicit_allowed=False,
        include_implementation_root=not allow_cwd_outside,
    )
    if cwd_error:
        return _blocked(work_unit, "start_process", started, cwd_error, cwd_message)
    cwd = str(cwd_path or Path(cwd_raw).expanduser().resolve())
    env, env_error, env_message = _command_env(work_unit, params)
    if env_error or env is None:
        return _blocked(work_unit, "start_process", started, env_error, env_message)
    requested_pid_file: Path | None = None
    if params.get("pid_file"):
        requested_pid_file = Path(str(params["pid_file"])).expanduser().resolve()
        if not _is_under(requested_pid_file, root):
            return _blocked(work_unit, "start_process", started, "pid_file_outside_artifact_root", "pid_file must be inside artifact_root")
        guarded_pid, pid_error, pid_message = _guard_single_path(
            work_unit,
            params,
            str(requested_pid_file),
            base=Path(os.getcwd()),
            purpose="pid_file",
            require_explicit_allowed=False,
            extra_allowed_paths=[root],
        )
        if pid_error or guarded_pid is None:
            return _blocked(work_unit, "start_process", started, pid_error, pid_message)
        requested_pid_file = guarded_pid
    stdout_file = None
    stderr_file = None
    try:
        stdout_file = (root / "process.stdout.log").open("w", encoding="utf-8")
        stderr_file = (root / "process.stderr.log").open("w", encoding="utf-8")
        proc = subprocess.Popen(command, cwd=cwd, env=env, shell=shell, stdout=stdout_file, stderr=stderr_file, text=True)
    except OSError as exc:
        return _failed(work_unit, "start_process", started, "process_start_failed", f"{type(exc).__name__}: {exc}")
    finally:
        if stdout_file is not None:
            stdout_file.close()
        if stderr_file is not None:
            stderr_file.close()
    try:
        wait_seconds = float(params.get("wait_seconds") or 0)
    except (TypeError, ValueError):
        wait_seconds = 0
    if wait_seconds > 0:
        time.sleep(min(wait_seconds, 5))
    task_identity = _task_identity(work_unit, params)
    process_identity = _process_identity(proc.pid)
    if not task_identity or not process_identity:
        try:
            proc.terminate()
        except OSError:
            pass
        return _failed(
            work_unit,
            "start_process",
            started,
            "process_identity_unavailable",
            "start_process could not create a task-bound OS process identity",
        )
    pid_path = ""
    if requested_pid_file is not None:
        pid_path = _write_text(root, "pid.txt", str(proc.pid))
        requested_pid_file.parent.mkdir(parents=True, exist_ok=True)
        requested_pid_file.write_text(str(proc.pid), encoding="utf-8")
    command_path = _write_json(root, "start-process.json", _command_metadata(command, shell=shell, cwd=cwd, pid=proc.pid))
    command_digest = hashlib.sha256(
        json.dumps(command, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    process_record_path = _write_json(
        root,
        "process-ownership.json",
        {
            "schema_version": "process-ownership/v1",
            "task_identity": task_identity,
            "pid": proc.pid,
            "creation_identity": process_identity["creation_identity"],
            "executable": process_identity["executable"],
            "command_sha256": command_digest,
            "runtime_started_at": _iso(started),
            "status": "running" if proc.poll() is None else "exited",
        },
    )
    _TRUSTED_PROCESS_REGISTRY[str(Path(process_record_path).resolve())] = {
        "schema_version": "process-ownership/v1",
        "task_identity": task_identity,
        "pid": proc.pid,
        "creation_identity": process_identity["creation_identity"],
        "executable": process_identity["executable"],
        "command_sha256": command_digest,
        "runtime_started_at": _iso(started),
        "status": "running" if proc.poll() is None else "exited",
    }
    result = _base_result(work_unit, "start_process", started)
    result["success"] = proc.poll() is None
    result["status"] = "executed" if result["success"] else "failed"
    result["execution_claim"] = "executed"
    result["state_change"] = f"process started with pid {proc.pid}"
    result["observation"]["process_state"] = {
        "pid": proc.pid,
        "alive": proc.poll() is None,
        "returncode": proc.poll(),
        "process_started_by_current_task": True,
        "task_identity": task_identity,
        "process_record": process_record_path,
        "creation_identity": process_identity["creation_identity"],
        "executable": process_identity["executable"],
    }
    result["evidence"]["artifacts"] = [
        command_path,
        process_record_path,
        str(root / "process.stdout.log"),
        str(root / "process.stderr.log"),
    ]
    if pid_path:
        result["evidence"]["artifacts"].append(pid_path)
    return _finish(result, started)


def _stop_process(work_unit: dict[str, Any], started: float) -> dict[str, Any]:
    params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    pid = params.get("pid")
    record: dict[str, Any] | None = None
    record_path: Path | None = None
    if params.get("process_record"):
        record, record_path, record_error, record_message = _load_owned_process_record(work_unit, params)
        if record_error or record is None:
            return _blocked(work_unit, "stop_process", started, record_error, record_message)
        pid = record.get("pid")
    elif not policy_allows(work_unit, params, "stop_process"):
        return _blocked(
            work_unit,
            "stop_process",
            started,
            "process_ownership_required",
            "stop_process requires a verified task-local process record or a canonical true-risk Policy allow",
        )
    if not pid and params.get("pid_file"):
        try:
            pid_file, pid_error, pid_message = _guard_single_path(
                work_unit,
                params,
                str(params["pid_file"]),
                base=Path(os.getcwd()),
                purpose="pid_file",
                require_explicit_allowed=True,
            )
            if pid_error or pid_file is None:
                return _blocked(work_unit, "stop_process", started, pid_error, pid_message)
            pid = pid_file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            return _failed(work_unit, "stop_process", started, "pid_file_read_failed", f"{type(exc).__name__}: {exc}")
    if not pid:
        return _blocked(work_unit, "stop_process", started, "pid_required", "pid or pid_file is required")
    try:
        signum = int(params.get("signal") or signal.SIGTERM)
        normalized_pid = int(pid)
    except (TypeError, ValueError) as exc:
        return _blocked(work_unit, "stop_process", started, "invalid_pid_or_signal", f"{type(exc).__name__}: {exc}")
    try:
        os.kill(normalized_pid, signum)
    except ProcessLookupError as exc:
        return _failed(work_unit, "stop_process", started, "process_not_found", f"{type(exc).__name__}: {exc}")
    except PermissionError as exc:
        return _failed(work_unit, "stop_process", started, "process_permission_denied", f"{type(exc).__name__}: {exc}")
    except OSError as exc:
        return _failed(work_unit, "stop_process", started, "process_stop_failed", f"{type(exc).__name__}: {exc}")
    result = _base_result(work_unit, "stop_process", started)
    result["success"] = True
    result["status"] = "executed"
    result["execution_claim"] = "executed"
    result["state_change"] = f"sent signal {signum} to pid {normalized_pid}"
    result["observation"]["process_state"] = {
        "pid": normalized_pid,
        "signal": signum,
        "task_identity": record.get("task_identity") if record else None,
        "ownership_verified": record is not None,
    }
    if record is not None and record_path is not None:
        _TRUSTED_PROCESS_REGISTRY.pop(str(record_path), None)
        record["status"] = "termination-signal-sent"
        record["termination_signal"] = signum
        record["termination_requested_at"] = _iso(_now())
        record_path.write_text(json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        result["evidence"]["artifacts"] = [str(record_path)]
    return _finish(result, started)


def _call_api(work_unit: dict[str, Any], started: float) -> dict[str, Any]:
    params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    root, root_error = _artifact_root(params)
    if root is None:
        return _blocked(work_unit, "call_api", started, root_error, "params.artifact_root or ARTIFACT_ROOT is required")
    url = str(params.get("url") or params.get("target_url") or "").strip()
    if not url:
        return _blocked(work_unit, "call_api", started, "url_required", "params.url is required")
    redacted_url, url_redacted = _redact_url(url)
    url_error, url_message = _url_policy_error(work_unit, params, url)
    if url_error:
        return _blocked(work_unit, "call_api", started, url_error, url_message)
    method = str(params.get("method") or "GET").upper()
    body = params.get("body")
    mutation_error, mutation_message = _api_mutation_policy_error(work_unit, params, method, has_body=body is not None)
    if mutation_error:
        return _blocked(work_unit, "call_api", started, mutation_error, mutation_message)
    headers = {str(k): str(v) for k, v in (params.get("headers") or {}).items()} if isinstance(params.get("headers"), dict) else {}
    header_error, header_message = _request_headers_error(work_unit, headers, params)
    if header_error:
        return _blocked(work_unit, "call_api", started, header_error, header_message)
    data: bytes | None = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        else:
            data = str(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    status_code = 0
    response_headers: dict[str, str] = {}
    response_body = b""
    error = ""
    timeout, timeout_error = _timeout_seconds(params, 30)
    if timeout_error:
        return _blocked(work_unit, "call_api", started, timeout_error, "timeout_seconds must be a positive number")
    max_response_bytes, max_response_error = _positive_int_param(params, "max_response_bytes", DEFAULT_MAX_RESPONSE_BYTES)
    if max_response_error:
        return _blocked(work_unit, "call_api", started, max_response_error, "max_response_bytes must be a positive integer")
    response_too_large = False
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status_code = int(response.status)
            response_headers = {str(k): str(v) for k, v in response.headers.items()}
            response_body, response_too_large = _read_bounded_response(response, max_response_bytes)
    except urllib.error.HTTPError as exc:
        status_code = int(exc.code)
        response_headers = {str(k): str(v) for k, v in exc.headers.items()}
        response_body, response_too_large = _read_bounded_response(exc, max_response_bytes)
        error = str(exc)
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"
        meta_path = _write_json(
            root,
            "api-response.json",
            {
                "url": redacted_url,
                "url_redacted": url_redacted,
                "method": method,
                "status_code": status_code,
                "headers": {},
                "error": error,
                "transport_attempted": True,
                "http_response_received": False,
            },
        )
        result = _base_result(work_unit, "call_api", started)
        result["status"] = "failed"
        result["execution_claim"] = "not_executed"
        result["state_change"] = f"API {method} {redacted_url} failed before HTTP response"
        result["observation"]["api_response"] = {
            "status_code": status_code,
            "headers": {},
            "body_artifact": "",
            "error": error,
            "url": redacted_url,
            "url_redacted": url_redacted,
            "body_bytes": 0,
            "max_response_bytes": max_response_bytes,
            "body_truncated": False,
            "partial_body_artifact": "",
            "transport_attempted": True,
            "http_response_received": False,
        }
        result["evidence"]["artifacts"] = [meta_path]
        result["errors"].append({"code": "api_request_failed", "message": error})
        return _finish(result, started)
    redacted_headers = _redact_headers(response_headers)
    response_path = root / ("api-response.partial.body" if response_too_large else "api-response.body")
    response_path.write_bytes(response_body)
    if response_too_large:
        error = "response_too_large"
    meta_path = _write_json(
        root,
        "api-response.json",
        {
            "url": redacted_url,
            "url_redacted": url_redacted,
            "method": method,
            "status_code": status_code,
            "headers": redacted_headers,
            "error": error,
            "body_bytes": len(response_body),
            "max_response_bytes": max_response_bytes,
            "response_too_large": response_too_large,
            "transport_attempted": True,
            "http_response_received": True,
            "sensitivity": {"headers": "redacted"},
        },
    )
    result = _base_result(work_unit, "call_api", started)
    result["success"] = 200 <= status_code < 400 and not response_too_large
    result["status"] = "executed" if result["success"] else "failed"
    result["execution_claim"] = "executed"
    result["state_change"] = (
        f"API {method} {redacted_url} response exceeded max_response_bytes={max_response_bytes}"
        if response_too_large
        else f"API {method} {redacted_url} returned HTTP {status_code}"
    )
    result["observation"]["api_response"] = {
        "status_code": status_code,
        "headers": redacted_headers,
        "body_artifact": str(response_path),
        "error": error,
        "url": redacted_url,
        "url_redacted": url_redacted,
        "body_bytes": len(response_body),
        "max_response_bytes": max_response_bytes,
        "body_truncated": response_too_large,
        "partial_body_artifact": str(response_path) if response_too_large else "",
        "transport_attempted": True,
        "http_response_received": True,
    }
    result["evidence"]["artifacts"] = [meta_path, str(response_path)]
    if response_too_large:
        result["errors"].append({"code": "response_too_large", "message": result["state_change"]})
    return _finish(result, started)


def _collect_logs(work_unit: dict[str, Any], started: float) -> dict[str, Any]:
    params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    root, root_error = _artifact_root(params)
    if root is None:
        return _blocked(work_unit, "collect_logs", started, root_error, "params.artifact_root or ARTIFACT_ROOT is required")
    artifacts: list[str] = []
    log_summary: dict[str, Any] = {}
    max_bytes, max_bytes_error = _positive_int_param(params, "max_bytes", DEFAULT_LOG_MAX_BYTES)
    if max_bytes_error:
        return _blocked(work_unit, "collect_logs", started, max_bytes_error, "max_bytes must be a positive integer")
    log_paths = _string_list(params.get("log_paths"))
    if not log_paths:
        return _blocked(work_unit, "collect_logs", started, "log_paths_required", "params.log_paths is required")
    guarded_log_paths, log_error, log_message = _guard_paths(
        work_unit,
        params,
        log_paths,
        base=Path(os.getcwd()),
        purpose="log_paths",
    )
    if log_error:
        return _blocked(work_unit, "collect_logs", started, log_error, log_message)
    for path in guarded_log_paths:
        if not path.exists() or not path.is_file():
            log_summary[str(path)] = {"exists": False}
            continue
        data = path.read_bytes()[-max_bytes:]
        artifact = root / f"log-{hashlib.sha256(str(path).encode()).hexdigest()[:12]}.txt"
        artifact.write_bytes(data)
        artifacts.append(str(artifact))
        log_summary[str(path)] = {"exists": True, "size": path.stat().st_size, "tail_artifact": str(artifact)}
    result = _base_result(work_unit, "collect_logs", started)
    result["success"] = bool(artifacts)
    result["status"] = "executed" if result["success"] else "blocked"
    result["execution_claim"] = "executed" if result["success"] else "not_executed"
    result["state_change"] = f"collected {len(artifacts)} log artifact(s)"
    result["observation"]["logs"] = {**log_summary, "collected_logs": dict(log_summary)}
    result["evidence"]["artifacts"] = artifacts
    if not artifacts:
        result["errors"].append({"code": "no_log_artifacts_collected", "message": "no requested log files were readable"})
    return _finish(result, started)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
        except OSError:
            return bool(_process_identity(pid))
        return proc.returncode == 0 and str(pid) in proc.stdout
    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "pid="],
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except OSError:
        if sys.platform == "darwin":
            return bool(_darwin_process_identity(pid))
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
    if proc.returncode == 0 and str(pid) in proc.stdout:
        return True
    if sys.platform == "darwin":
        return bool(_darwin_process_identity(pid))
    return False


def _darwin_process_identity(pid: int) -> dict[str, str]:
    if sys.platform != "darwin":
        return {}
    try:
        import ctypes
        import struct

        if struct.calcsize("P") != 8 or pid <= 0:
            return {}
        libc = ctypes.CDLL(None)
        info = ctypes.create_string_buffer(136)
        if libc.proc_pidinfo(int(pid), 3, 0, info, 136) != 136:
            return {}
        _, status, _, info_pid = struct.unpack_from("<IIII", info.raw, 0)
        if int(info_pid) != int(pid) or status == 5:
            return {}
        tvsec, tvusec = struct.unpack_from("<QQ", info.raw, 120)
        path_buf = ctypes.create_string_buffer(4096)
        path_len = libc.proc_pidpath(int(pid), path_buf, 4096)
        executable = path_buf.value.decode("utf-8", "replace") if path_len > 0 else ""
        if not executable:
            executable = info.raw[48:64].split(b"\x00", 1)[0].decode("utf-8", "replace")
        if not executable:
            return {}
        return {"creation_identity": f"darwin-proc:{tvsec}.{tvusec:06d}", "executable": executable}
    except (AttributeError, OSError, ValueError, struct.error):
        return {}


def _process_identity(pid: int) -> dict[str, str]:
    """Return an OS-backed identity that changes when a PID is reused."""

    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            process_query_limited_information = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
            if not handle:
                return {}
            try:
                creation = wintypes.FILETIME()
                exit_time = wintypes.FILETIME()
                kernel = wintypes.FILETIME()
                user = wintypes.FILETIME()
                if not ctypes.windll.kernel32.GetProcessTimes(
                    handle,
                    ctypes.byref(creation),
                    ctypes.byref(exit_time),
                    ctypes.byref(kernel),
                    ctypes.byref(user),
                ):
                    return {}
                size = wintypes.DWORD(32768)
                buffer = ctypes.create_unicode_buffer(size.value)
                if not ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                    return {}
                created = (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime)
                return {"creation_identity": f"windows-filetime:{created}", "executable": buffer.value}
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        except (AttributeError, OSError, ValueError):
            return {}
    proc_root = Path("/proc") / str(pid)
    if proc_root.is_dir():
        try:
            stat_fields = (proc_root / "stat").read_text(encoding="utf-8").split()
            executable = str((proc_root / "exe").resolve(strict=True))
            if len(stat_fields) > 21:
                return {"creation_identity": f"proc-start-ticks:{stat_fields[21]}", "executable": executable}
        except (OSError, ValueError):
            return {}
    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart=", "-o", "comm="],
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except OSError:
        return _darwin_process_identity(pid)
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    if proc.returncode != 0 or not lines:
        return _darwin_process_identity(pid)
    return {"creation_identity": f"ps:{lines[0]}", "executable": lines[-1]}


def _task_identity(work_unit: dict[str, Any], params: dict[str, Any]) -> str:
    candidates: list[str] = []
    for source in (params, work_unit):
        if not isinstance(source, dict):
            continue
        for key in ("task_identity", "task_id", "workflow_id", "run_id", "scope_key"):
            value = str(source.get(key) or "").strip()
            if value:
                candidates.append(value)
    # These fields are aliases for the authorization binding, not a precedence
    # list.  Treat disagreement as an ambiguous identity so a nested params
    # object cannot silently override the work-unit identity selected by the
    # trusted Host.
    if len(set(candidates)) > 1:
        return ""
    if candidates:
        return candidates[0]
    return str(work_unit.get("id") or work_unit.get("work_unit_id") or "").strip()


def _load_owned_process_record(
    work_unit: dict[str, Any],
    params: dict[str, Any],
) -> tuple[dict[str, Any] | None, Path | None, str, str]:
    raw_record = str(params.get("process_record") or "").strip()
    if not raw_record:
        return None, None, "process_record_required", "task-owned process operation requires process_record from start_process"
    root, root_error = _artifact_root(params)
    if root is None:
        return None, None, root_error, "task-owned process operation requires the original artifact_root"
    record_path = Path(raw_record).expanduser().resolve()
    expected_path = (root / "process-ownership.json").resolve()
    if record_path != expected_path:
        return None, None, "process_record_path_mismatch", "process_record must be the canonical record in artifact_root"
    trusted_record = _TRUSTED_PROCESS_REGISTRY.get(str(record_path))
    if trusted_record is None or trusted_record.get("status") != "running":
        return None, None, "process_registry_miss", "process record is not active in this trusted runtime process"
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, None, "process_record_invalid", f"cannot read process ownership record: {type(exc).__name__}: {exc}"
    if not isinstance(record, dict) or record.get("schema_version") != "process-ownership/v1":
        return None, None, "process_record_invalid", "process ownership record schema is invalid"
    if record != trusted_record:
        return None, None, "process_record_projection_mismatch", "serialized process record differs from trusted runtime registry"
    task_identity = _task_identity(work_unit, params)
    if not task_identity or record.get("task_identity") != task_identity:
        return None, None, "process_task_identity_mismatch", "process ownership record belongs to a different task"
    try:
        pid = int(record.get("pid"))
    except (TypeError, ValueError):
        return None, None, "process_record_invalid", "process ownership record pid is invalid"
    supplied_pid = params.get("pid")
    if _value_present(supplied_pid):
        try:
            if int(supplied_pid) != pid:
                return None, None, "process_record_pid_mismatch", "supplied pid does not match process ownership record"
        except (TypeError, ValueError):
            return None, None, "invalid_pid", "pid must be an integer"
    current_identity = _process_identity(pid)
    if not current_identity:
        return None, None, "process_identity_unavailable", "the recorded process no longer has a verifiable OS identity"
    if (
        current_identity.get("creation_identity") != record.get("creation_identity")
        or current_identity.get("executable") != record.get("executable")
    ):
        return None, None, "process_identity_mismatch", "pid now belongs to a different process identity"
    return record, record_path, "", ""


def _observe_backend(work_unit: dict[str, Any], started: float) -> dict[str, Any]:
    params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
    root, root_error = _artifact_root(params)
    if root is None:
        return _blocked(work_unit, "observe_backend", started, root_error, "params.artifact_root or ARTIFACT_ROOT is required")
    backend: dict[str, Any] = {}
    pid_value = params.get("pid")
    if params.get("process_record"):
        record, _record_path, record_error, record_message = _load_owned_process_record(work_unit, params)
        if record_error or record is None:
            return _blocked(work_unit, "observe_backend", started, record_error, record_message)
        pid_value = record.get("pid")
    elif _value_present(pid_value):
        policy_error, policy_message = _policy_bypass_error(work_unit, params, "observe_backend_by_pid")
        if policy_error:
            return _blocked(work_unit, "observe_backend", started, policy_error, policy_message)
    if _value_present(pid_value):
        try:
            pid = int(pid_value)
        except (TypeError, ValueError) as exc:
            return _blocked(work_unit, "observe_backend", started, "invalid_pid", f"{type(exc).__name__}: {exc}")
        alive = _pid_alive(pid)
        backend["process"] = {"pid": pid, "alive": alive}
    if params.get("url"):
        api_unit = dict(work_unit)
        api_unit["action"] = "call_api"
        api_unit["params"] = {**params, "method": params.get("method") or "GET"}
        return _call_api(api_unit, started)
    _write_json(root, "backend-observation.json", backend)
    result = _base_result(work_unit, "observe_backend", started)
    result["success"] = bool(backend)
    result["status"] = "executed" if backend else "blocked"
    result["execution_claim"] = "executed" if backend else "not_executed"
    result["state_change"] = "backend state observed" if backend else ""
    result["observation"]["backend_state"] = backend
    if backend:
        result["evidence"]["artifacts"] = [str(root / "backend-observation.json")]
    if not backend:
        result["errors"].append({"code": "backend_observation_target_required", "message": "pid or url is required"})
    return _finish(result, started)


def execute(work_unit: dict[str, Any]) -> dict[str, Any]:
    started = _now()
    if not isinstance(work_unit, dict):
        return _blocked({}, "", started, "work_unit_object_required", "work_unit must be an object")
    action = str(work_unit.get("action") or "").strip()
    try:
        if action not in SUPPORTED_ACTIONS:
            return _blocked(work_unit, action, started, "unsupported_action", f"unsupported action: {action}")
        if action == "execute_command":
            return _execute_command(work_unit, started)
        if action == "start_process":
            return _start_process(work_unit, started)
        if action == "stop_process":
            return _stop_process(work_unit, started)
        if action == "call_api":
            return _call_api(work_unit, started)
        if action == "trigger_workflow":
            params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
            has_command = _value_present(params.get("command")) or _value_present(params.get("argv"))
            has_url = _value_present(params.get("url")) or _value_present(params.get("target_url"))
            if has_command and has_url:
                return _blocked(work_unit, action, started, "ambiguous_trigger_workflow_target", "trigger_workflow must choose command/argv or url/target_url, not both")
            if has_command:
                return _execute_command(work_unit, started, result_action="trigger_workflow")
            if has_url:
                delegated = dict(work_unit)
                delegated["action"] = "call_api"
                return _call_api(delegated, started)
            return _blocked(work_unit, action, started, "workflow_trigger_required", "trigger_workflow requires command or url")
        if action == "observe_backend":
            return _observe_backend(work_unit, started)
        if action == "observe_ui":
            params = work_unit.get("params") if isinstance(work_unit.get("params"), dict) else {}
            if params.get("url"):
                delegated = dict(work_unit)
                delegated["action"] = "call_api"
                result = _call_api(delegated, started)
                result["action"] = "observe_ui"
                result["observation"]["frontend_state"] = {"url": params.get("url"), "http_status": result["observation"].get("api_response", {}).get("status_code")}
                return result
            return _blocked(work_unit, action, started, "ui_observation_target_required", "observe_ui requires url in this adapter")
        if action == "collect_logs":
            return _collect_logs(work_unit, started)
        return _blocked(work_unit, action, started, "unsupported_action", f"unsupported action: {action}")
    except Exception as exc:  # noqa: BLE001 - bridge boundary must return RuntimeExecutionResult.
        return _failed(work_unit, action, started, "runtime_bridge_unhandled_exception", f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    print(json.dumps(execute(payload), ensure_ascii=False, sort_keys=True, indent=2))
