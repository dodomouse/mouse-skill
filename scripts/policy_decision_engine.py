#!/usr/bin/env python3
"""Deterministic policy decision engine for risky local actions."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "wuyong-task-wizard"))

from supervisor.safety import is_sensitive_path  # noqa: E402


DANGEROUS_LABELS = {
    "push": "git" + " " + "push",
    "force_push": "git" + " " + "push" + " " + "--force",
    "commit": "git" + " " + "commit",
    "reset": "git" + " " + "reset",
    "clean": "git" + " " + "clean",
    "remove_tree": "rm" + " " + "-rf",
}
DANGEROUS_COMMAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (DANGEROUS_LABELS["push"], re.compile(r"\bgit\s+push\b")),
    (DANGEROUS_LABELS["force_push"], re.compile(r"\bgit\s+push\b.*(?:--force|-f)\b")),
    (DANGEROUS_LABELS["commit"], re.compile(r"\bgit\s+commit\b")),
    (DANGEROUS_LABELS["reset"], re.compile(r"\bgit\s+reset\b")),
    (DANGEROUS_LABELS["clean"], re.compile(r"\bgit\s+clean\b")),
    (DANGEROUS_LABELS["remove_tree"], re.compile(r"\brm\s+-(?:[^\s]*r[^\s]*f|[^\s]*f[^\s]*r)\b")),
)

CLICK_ACTIONS = {
    "computer_use.click",
    "mcp__computer_use__.click",
    "browser.click",
    "browser.mouse.click",
    "playwright.click",
    "playwright.mouse.click",
    "agent_browser.click",
    "agent-browser.click",
}
SECONDARY_ACTIONS = {
    "computer_use.perform_secondary_action",
    "computer_use.perfom_secondary_action",
    "mcp__computer_use__.perform_secondary_action",
    "mcp__computer_use__.perfom_secondary_action",
    "browser.perform_secondary_action",
    "browser.perfom_secondary_action",
    "playwright.perform_secondary_action",
    "playwright.perfom_secondary_action",
    "agent_browser.perform_secondary_action",
    "agent_browser.perfom_secondary_action",
    "agent-browser.perform_secondary_action",
    "agent-browser.perfom_secondary_action",
}
CONTEXT_MENU_ACTIONS = {
    "browser.context_menu",
    "playwright.context_menu",
    "agent_browser.context_menu",
    "agent-browser.context_menu",
}
KEY_ACTIONS = {
    "computer_use.press_key",
    "mcp__computer_use__.press_key",
    "browser.press_key",
    "playwright.press_key",
    "agent_browser.press_key",
    "agent-browser.press_key",
}
GUI_INPUT_ACTIONS = CLICK_ACTIONS | SECONDARY_ACTIONS | CONTEXT_MENU_ACTIONS | KEY_ACTIONS
GUI_CONTAINER_ACTIONS = {
    "browser",
    "playwright",
    "agent_browser",
    "agent-browser",
    "gui",
    "desktop",
    "computer",
    "computer_use",
    "mcp__computer_use__",
    "mcp__playwright__",
    "mcp__browser__",
    "terminal",
    "tmux",
    "codex_tui",
    "interactive_session",
}
GUI_PARAMETER_ACTIONS = GUI_INPUT_ACTIONS | GUI_CONTAINER_ACTIONS
GUI_ACTION_PREFIXES = tuple(f"{action}." for action in sorted(GUI_CONTAINER_ACTIONS)) + (
    "mcp__browser__",
    "mcp__computer_use__",
    "mcp__playwright__",
)
BUTTON_PARAMETER_NAMES = {"button", "mouse_button"}
KEY_PARAMETER_NAMES = {"key", "keys", "hotkey", "shortcut"}
TEXT_PARAMETER_NAMES = {
    "action",
    "command",
    "description",
    "instruction",
    "instructions",
    "label",
    "name",
    "text",
}
RESUME_GATED_ACTIONS = {
    "shell",
    "browser",
    "tmux",
    "write_file",
    "test",
    "typecheck",
    "build",
} | GUI_PARAMETER_ACTIONS
HOTKEY_MODIFIERS = {"ctrl", "control", "cmd", "command", "super", "win", "windows", "alt", "option", "meta"}
RIGHT_CLICK_RE = re.compile(
    r"\b(right[-_ ]?click|context[-_ ]?menu|perfo?r?m_secondary_action)\b"
    r"|\bmouse_button\s*[:=]\s*['\"]?right\b"
    r"|\bbutton\s*[:=]\s*['\"]?right\b",
    re.IGNORECASE,
)
HOTKEY_RE = re.compile(r"\b(?:ctrl|control|cmd|command|super|win|windows|alt|option|meta)\s*[-+]\s*[a-z0-9]", re.IGNORECASE)
TRANSCRIPT_OVERLAY_RE = re.compile(
    r"\b(?:ctrl|control)\s*[-+ ]\s*t\b|\bopen[-_ ]?transcript\b|\btranscript\s+overlay\b",
    re.IGNORECASE,
)
INTERRUPT_CONTROL_RE = re.compile(
    r"\b(?:ctrl|control)\s*[-+ ]\s*[cdz]\b|\bC-[cdz]\b|\bSIGINT\b|\bCTRL_BREAK(?:_EVENT)?\b|\bKeyboardInterrupt\b",
    re.IGNORECASE,
)
TMUX_SEND_KEYS_RE = re.compile(r"\btmux\s+send[-_ ]keys\b", re.IGNORECASE)
TMUX_CONTROL_KEY_RE = re.compile(r"\b(?:C-[cdz]|Ctrl[-+ ]?[CDZ]|Control[-+ ]?[CDZ])\b", re.IGNORECASE)
PROCESS_TERMINATION_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:taskkill|Stop-Process|GenerateConsoleCtrlEvent)\b"
    r"|(?:^|[;&|]\s*)kill\s+(?!(?:-0\b|--signal\s+0\b|-s\s+0\b))",
    re.IGNORECASE,
)
HARD_BLOCKED_DESKTOP_INPUT_CODES = {
    "transcript-overlay-hotkey",
    "interrupt-signal",
    "tmux-control-key",
    "process-termination",
}


def _normalize_path(path: str | Path) -> Path:
    return Path(str(path).replace("\\", "/")).expanduser()


def _inside(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _path_violations(paths: list[str], allowed_paths: list[str], no_touch_paths: list[str]) -> list[dict[str, str]]:
    violations: list[dict[str, str]] = []
    allowed = [_normalize_path(path) for path in allowed_paths if str(path).strip()]
    no_touch = [_normalize_path(path) for path in no_touch_paths if str(path).strip()]
    for raw in paths:
        path = _normalize_path(raw)
        if allowed and not any(_inside(path, base) or path.resolve() == base.resolve() for base in allowed):
            violations.append({"path": str(raw), "code": "outside-allowed-paths"})
        if any(_inside(path, base) or path.resolve() == base.resolve() for base in no_touch):
            violations.append({"path": str(raw), "code": "no-touch-path"})
        if is_sensitive_path(path):
            violations.append({"path": str(raw), "code": "sensitive-path"})
    return violations


def _parameters(request: dict[str, Any]) -> dict[str, Any]:
    params = request.get("parameters") or request.get("tool_args") or {}
    return params if isinstance(params, dict) else {}


def _is_hotkey(key: str) -> bool:
    parts = [part.strip().lower() for part in re.split(r"[+\-\s]+", key) if part.strip()]
    return bool(parts and any(part in HOTKEY_MODIFIERS for part in parts))


def _render_parameter(value: Any) -> str:
    if isinstance(value, (list, tuple, set)):
        return " ".join(_render_parameter(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_render_parameter(item) for item in value.values())
    return str(value)


def _risk(code: str, message: str, *, authorized_input: str = "") -> dict[str, str]:
    item = {"code": code, "message": message}
    if authorized_input:
        item["authorized_input"] = authorized_input
    return item


def _normalize_authorized_input(value: Any) -> str:
    return re.sub(r"[\s_]+", "-", str(value).strip().lower())


def _authorization_tokens(request: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()
    authorization = request.get("desktop_input_authorization") or {}
    if not isinstance(authorization, dict):
        authorization = {}

    candidates: list[Any] = []
    for key in ("authorized_desktop_inputs", "authorized_inputs", "inputs"):
        value = request.get(key)
        if isinstance(value, list):
            candidates.extend(value)
        auth_value = authorization.get(key)
        if isinstance(auth_value, list):
            candidates.extend(auth_value)

    text_candidates: list[str] = []
    confirmation = request.get("user_confirmation") or {}
    if isinstance(confirmation, dict):
        text_candidates.append(str(confirmation.get("confirmation_text") or ""))
    text_candidates.append(str(request.get("confirmation_text") or ""))

    for item in candidates:
        normalized = _normalize_authorized_input(item)
        if normalized:
            tokens.add(normalized)
    for text in text_candidates:
        for match in re.finditer(r"desktop-input-authorized\s*:\s*([A-Za-z0-9+_.-]+)", text, re.IGNORECASE):
            tokens.add(_normalize_authorized_input(match.group(1)))
    return tokens


def _hotkey_label(value: Any) -> str:
    rendered = _render_parameter(value)
    if TRANSCRIPT_OVERLAY_RE.search(rendered):
        return "ctrl+t"
    if INTERRUPT_CONTROL_RE.search(rendered):
        match = INTERRUPT_CONTROL_RE.search(rendered)
        if match:
            token = match.group(0).lower().replace("control", "ctrl")
            return re.sub(r"[\s_-]+", "+", token)
        return "ctrl+c"
    match = HOTKEY_RE.search(rendered)
    if not match:
        return ""
    return re.sub(r"\s+", "", match.group(0).lower().replace("control", "ctrl").replace("-", "+"))


def _is_gui_parameter_action(action: str) -> bool:
    return action in GUI_PARAMETER_ACTIONS or action.startswith(GUI_ACTION_PREFIXES)


def _desktop_parameter_risks(value: Any, *, key_name: str = "") -> list[dict[str, str]]:
    risks: list[dict[str, str]] = []
    normalized_key = key_name.lower().replace("-", "_")

    if normalized_key in BUTTON_PARAMETER_NAMES:
        button = str(value).lower()
        if button in {"right", "middle", "secondary"}:
            label = "right-click" if button == "right" else f"{button}-click"
            risks.append(_risk("secondary-gui-input", f"non-left mouse click requested: {button}", authorized_input=label))
    if normalized_key in KEY_PARAMETER_NAMES:
        key = _render_parameter(value)
        if TRANSCRIPT_OVERLAY_RE.search(key):
            risks.append(_risk("transcript-overlay-hotkey", f"Ctrl+T transcript overlay hotkey is hard-blocked: {key}"))
        elif INTERRUPT_CONTROL_RE.search(key):
            risks.append(_risk("interrupt-signal", f"interrupt control key is hard-blocked: {key}"))
        elif _is_hotkey(key) or HOTKEY_RE.search(key):
            risks.append(
                _risk(
                    "desktop-hotkey",
                    f"desktop hotkey requires exact current-user desktop input authorization: {key}",
                    authorized_input=_hotkey_label(key),
                )
            )
    if normalized_key in TEXT_PARAMETER_NAMES:
        text = _render_parameter(value)
        if RIGHT_CLICK_RE.search(text):
            risks.append(
                _risk(
                    "secondary-gui-input",
                    "right-click or context-menu parameter text requires exact current-user desktop input authorization",
                    authorized_input="right-click",
                )
            )
        if TRANSCRIPT_OVERLAY_RE.search(text):
            risks.append(_risk("transcript-overlay-hotkey", "Ctrl+T transcript overlay parameter text is hard-blocked"))
        elif INTERRUPT_CONTROL_RE.search(text):
            risks.append(_risk("interrupt-signal", "interrupt control parameter text is hard-blocked"))
        elif HOTKEY_RE.search(text):
            risks.append(
                _risk(
                    "desktop-hotkey",
                    "desktop hotkey parameter text requires exact current-user desktop input authorization",
                    authorized_input=_hotkey_label(text),
                )
            )

    if isinstance(value, dict):
        for nested_key, nested_value in value.items():
            risks.extend(_desktop_parameter_risks(nested_value, key_name=str(nested_key)))
    elif isinstance(value, (list, tuple)):
        for nested_value in value:
            risks.extend(_desktop_parameter_risks(nested_value, key_name=key_name))
    return risks


def _requires_resume_gate(action_type: str) -> bool:
    action = action_type.lower()
    return action in RESUME_GATED_ACTIONS or _is_gui_parameter_action(action)


def _dedupe(items: list[Any]) -> list[Any]:
    seen: set[str] = set()
    result: list[Any] = []
    for item in items:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True) if isinstance(item, dict) else str(item)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _desktop_input_risks(action_type: str, command: str, params: dict[str, Any]) -> list[dict[str, str]]:
    action = action_type.lower()
    command_lower = command.lower()
    gui_action = _is_gui_parameter_action(action)
    risks: list[dict[str, str]] = []
    mouse_button = str(params.get("mouse_button") or params.get("button") or "").lower()
    key = str(params.get("key") or "")

    if action in SECONDARY_ACTIONS or action in CONTEXT_MENU_ACTIONS:
        risks.append(
            _risk(
                "secondary-gui-input",
                "secondary GUI action or context menu requires exact current-user desktop input authorization",
                authorized_input="secondary-action",
            )
        )
    if gui_action and RIGHT_CLICK_RE.search(action):
        risks.append(
            _risk(
                "secondary-gui-input",
                "right-click or context-menu action type requires exact current-user desktop input authorization",
                authorized_input="right-click",
            )
        )
    if gui_action and mouse_button in {"right", "middle", "secondary"}:
        label = "right-click" if mouse_button == "right" else f"{mouse_button}-click"
        risks.append(_risk("secondary-gui-input", f"non-left mouse click requested: {mouse_button}", authorized_input=label))
    if gui_action and TRANSCRIPT_OVERLAY_RE.search(key):
        risks.append(_risk("transcript-overlay-hotkey", f"Ctrl+T transcript overlay hotkey is hard-blocked: {key}"))
    elif gui_action and INTERRUPT_CONTROL_RE.search(key):
        risks.append(_risk("interrupt-signal", f"interrupt control key is hard-blocked: {key}"))
    elif gui_action and _is_hotkey(key):
        risks.append(
            _risk(
                "desktop-hotkey",
                f"desktop hotkey requires exact current-user desktop input authorization: {key}",
                authorized_input=_hotkey_label(key),
            )
        )
    if RIGHT_CLICK_RE.search(command_lower):
        risks.append(
            _risk(
                "secondary-gui-input",
                "right-click or context-menu command text requires exact current-user desktop input authorization",
                authorized_input="right-click",
            )
        )
    if TRANSCRIPT_OVERLAY_RE.search(command_lower):
        risks.append(_risk("transcript-overlay-hotkey", "Ctrl+T transcript overlay command text is hard-blocked"))
    elif INTERRUPT_CONTROL_RE.search(command_lower):
        risks.append(_risk("interrupt-signal", "interrupt control command text is hard-blocked"))
    elif gui_action and HOTKEY_RE.search(command_lower):
        risks.append(
            _risk(
                "desktop-hotkey",
                "desktop hotkey command text requires exact current-user desktop input authorization",
                authorized_input=_hotkey_label(command_lower),
            )
        )
    if TMUX_SEND_KEYS_RE.search(command_lower) and TMUX_CONTROL_KEY_RE.search(command):
        risks.append(_risk("tmux-control-key", "tmux send-keys control key is hard-blocked"))
    if PROCESS_TERMINATION_RE.search(command):
        risks.append(_risk("process-termination", "process termination or console control signal is hard-blocked"))
    if gui_action:
        risks.extend(_desktop_parameter_risks(params))
    return _dedupe(risks)


def _risk_is_authorized(risk: dict[str, str], authorization_tokens: set[str]) -> bool:
    if risk["code"] in HARD_BLOCKED_DESKTOP_INPUT_CODES:
        return False
    authorized_input = _normalize_authorized_input(risk.get("authorized_input", ""))
    return bool(authorized_input and authorized_input in authorization_tokens)


def evaluate_policy_decision(request: dict[str, Any]) -> dict[str, Any]:
    action_type = str(request.get("action_type") or "").strip()
    command = str(request.get("command") or "")
    command_lower = command.lower()
    paths = [str(item) for item in request.get("paths") or []]
    allowed_paths = [str(item) for item in request.get("allowed_paths") or []]
    no_touch_paths = [str(item) for item in request.get("no_touch_paths") or []]
    confirmed_policy = bool(request.get("confirmed_policy") or request.get("confirmation") == "confirmed")
    user_authorized_actions = {
        str(item).strip().lower().replace("-", "_")
        for item in request.get("user_authorized_actions") or []
        if str(item).strip()
    }
    engineering_request = str(request.get("engineering_request") or "").strip()
    active_task_no = str(request.get("active_task_no") or "")
    resume_gate_passed = bool(request.get("resume_gate_passed"))
    params = _parameters(request)
    authorization_tokens = _authorization_tokens(request)

    blocked_fragments = [name for name, pattern in DANGEROUS_COMMAND_PATTERNS if pattern.search(command_lower)]
    path_violations = _path_violations(paths, allowed_paths, no_touch_paths)
    desktop_input_risks = _desktop_input_risks(action_type, command, params)
    hard_blocked_desktop_inputs = [
        risk for risk in desktop_input_risks if risk["code"] in HARD_BLOCKED_DESKTOP_INPUT_CODES
    ]
    unauthorized_desktop_inputs = [
        risk for risk in desktop_input_risks if risk not in hard_blocked_desktop_inputs and not _risk_is_authorized(risk, authorization_tokens)
    ]
    gui_input_risks = [risk["message"] for risk in desktop_input_risks]
    reasons: list[str] = []
    decision = "allow"

    publish_fragments = {DANGEROUS_LABELS["commit"], DANGEROUS_LABELS["push"]}
    explicitly_authorized_publish = bool(blocked_fragments) and all(
        fragment in publish_fragments
        and (
            (fragment == DANGEROUS_LABELS["commit"] and "commit" in user_authorized_actions)
            or (fragment == DANGEROUS_LABELS["push"] and "push" in user_authorized_actions)
        )
        for fragment in blocked_fragments
    )

    if blocked_fragments:
        if explicitly_authorized_publish:
            reasons.append("commit/push authorized by the original explicit user request")
        elif confirmed_policy and not any(fragment == DANGEROUS_LABELS["force_push"] for fragment in blocked_fragments):
            reasons.append("dangerous command explicitly confirmed by policy")
        else:
            decision = "block"
            reasons.append("dangerous command is blocked by default")
    if path_violations:
        decision = "block"
        reasons.append("path policy violation")
    if hard_blocked_desktop_inputs:
        decision = "block"
        reasons.append("hard-blocked desktop input or interrupt signal")
        reasons.extend(risk["message"] for risk in hard_blocked_desktop_inputs)
    elif unauthorized_desktop_inputs and decision == "allow":
        decision = "block"
        reasons.append("protected desktop input is blocked without exact current-user authorization")
        reasons.extend(risk["message"] for risk in unauthorized_desktop_inputs)
    elif desktop_input_risks and decision == "allow":
        reasons.append("protected desktop input matched exact current-user authorization")
    if active_task_no and not resume_gate_passed and _requires_resume_gate(action_type) and decision == "allow":
        decision = "needs_user_decision"
        reasons.append("active task requires resume gate before execution")
    if bool(request.get("requires_confirmation")) and decision == "allow" and not confirmed_policy:
        decision = "needs_user_decision"
        reasons.append("explicit confirmation required")
    if action_type.lower() in {
        "production_mutation",
        "irreversible_migration",
        "paid_external_service",
        "system_configuration_write",
    } and decision == "allow":
        decision = "needs_user_decision"
        reasons.append("high-risk external or irreversible action requires an explicit user decision")
    if not reasons:
        reasons.append("no policy blocker detected")

    secret_risk = "detected" if any(item["code"] == "sensitive-path" for item in path_violations) else "none"
    authorization_source = "explicit-user-engineering-request" if engineering_request else (
        "explicit-user-publish-request" if explicitly_authorized_publish else "ordinary-safe-operation"
    )
    return {
        "decision": decision,
        "authorization_source": authorization_source,
        "authorization_scope": "current-repository-only" if engineering_request else "action-specific",
        "reasons": reasons,
        "blocked_fragments": blocked_fragments,
        "path_violations": path_violations,
        "gui_input_risks": gui_input_risks,
        "desktop_input_risks": desktop_input_risks,
        "blocked_desktop_inputs": hard_blocked_desktop_inputs + unauthorized_desktop_inputs,
        "desktop_input_authorization_status": "exact-match" if desktop_input_risks and not hard_blocked_desktop_inputs and not unauthorized_desktop_inputs else "blocked-or-not-needed",
        "secret_risk": secret_risk,
        "safe_command": decision == "allow" and not blocked_fragments and not path_violations and not desktop_input_risks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate policy decision JSON")
    parser.add_argument("--request-json", required=True)
    args = parser.parse_args(argv)
    payload = json.loads(args.request_json)
    print(json.dumps(evaluate_policy_decision(payload), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
