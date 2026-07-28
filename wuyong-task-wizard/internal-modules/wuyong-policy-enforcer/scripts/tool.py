#!/usr/bin/env python3
"""Decide Wuyong policy gates from JSON requests."""

from __future__ import annotations

import argparse
import json
import ntpath
import os
import re
import sys
from pathlib import Path
from typing import Any


DECISIONS = {"allow", "block", "needs_user_decision"}
READONLY_COMMANDS = ("pwd", "ls", "sed", "cat", "rg", "find", "python3 scripts/wuyong_skill_versions.py verify")
SECRET_RE = re.compile(r"(token|cookie|password|private[_-]?key|secret)", re.I)
PR_CREATE_ACTION_RE = re.compile(
    r"(?:^|[._:/-])(?:create|open)[._:/-]?(?:pull[_-]?request|pr)(?:$|[._:/-])",
    re.I,
)
PR_CREATE_COMMAND_RE = re.compile(
    r"(?:^|[\s;&|])(?:"
    r"gh\s+pr\s+create"
    r"|glab\s+(?:mr|pr)\s+create"
    r"|hub\s+pull-request"
    r"|git\s+request-pull"
    r")\b",
    re.I,
)
BRANCH_CREATE_COMMAND_RE = re.compile(
    r"\bgit\s+(?:"
    r"checkout\s+(?:-[bB](?:\s|(?=\S))|--orphan\b)"
    r"|switch\s+(?:-[cC](?:\s|(?=\S))|--create\b|--force-create\b|--orphan\b)"
    r"|branch\s+(?!--)(?!-[A-Za-z])\S+"
    r"|worktree\s+add\b[^\n;&|]*(?:\s-[bB](?:\s|(?=\S))|\s--(?:force-)?create\b)"
    r")",
    re.I,
)
BRANCH_CREATE_ACTION_RE = re.compile(
    r"(?:^|[._:/-])(?:create|new)[._:/-]?branch(?:$|[._:/-])",
    re.I,
)
BRANCH_CREATION_AUTHORIZATION = "branch-creation-authorized"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def emit(payload: dict[str, Any], code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def norm(path: str) -> str:
    return str(Path(path).expanduser())


def is_windows_like_path(path: str) -> bool:
    value = str(path)
    return bool(re.match(r"^[A-Za-z]:[\\/]", value)) or value.startswith(("\\\\", "//"))


def normalize_windows_like(path: str) -> str:
    return ntpath.normcase(ntpath.normpath(str(path).strip()))


def normalize_posix_like(path: str) -> str:
    resolved = Path(str(path)).expanduser().resolve(strict=False)
    return os.path.normcase(str(resolved))


def is_within(path: str, root: str) -> bool:
    if not str(path).strip() or not str(root).strip():
        return False
    if is_windows_like_path(path) or is_windows_like_path(root):
        path_value = normalize_windows_like(path)
        root_value = normalize_windows_like(root)
        try:
            return path_value == root_value or ntpath.commonpath([path_value, root_value]) == root_value
        except ValueError:
            return False
    path_value = normalize_posix_like(path)
    root_value = normalize_posix_like(root)
    try:
        Path(path_value).relative_to(Path(root_value))
        return True
    except ValueError:
        try:
            return os.path.commonpath([path_value, root_value]) == root_value
        except ValueError:
            return False


def any_target_within(targets: list[str], roots: list[str]) -> bool:
    return any(is_within(target, root) for target in targets for root in roots if root)


def confirmation_text(request: dict[str, Any]) -> str:
    confirmation = request.get("user_confirmation") or {}
    return str(confirmation.get("confirmation_text", "")).lower()


def base_decision(decision: str, reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "decision": decision,
        "reason": reason,
        "required_user_confirmation": extra.get("required_user_confirmation", ""),
        "safe_alternative": extra.get("safe_alternative", ""),
        "evidence_required_after_action": extra.get("evidence_required_after_action", []),
    }


def readonly_shell(action: str, command: str) -> bool:
    if action != "shell":
        return False
    rendered = command.strip()
    return any(rendered == prefix or rendered.startswith(prefix + " ") for prefix in READONLY_COMMANDS)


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


def request_parameters(request: dict[str, Any]) -> dict[str, Any]:
    parameters = request.get("parameters") or request.get("tool_args") or {}
    return parameters if isinstance(parameters, dict) else {}


def is_hotkey(key: str) -> bool:
    parts = [part.strip().lower() for part in re.split(r"[+\-\s]+", key) if part.strip()]
    return bool(parts and any(part in HOTKEY_MODIFIERS for part in parts))


def render_parameter(value: Any) -> str:
    if isinstance(value, (list, tuple, set)):
        return " ".join(render_parameter(item) for item in value)
    if isinstance(value, dict):
        return " ".join(render_parameter(item) for item in value.values())
    return str(value)


def risk(code: str, message: str, *, authorized_input: str = "") -> dict[str, str]:
    item = {"code": code, "message": message}
    if authorized_input:
        item["authorized_input"] = authorized_input
    return item


def normalize_authorized_input(value: Any) -> str:
    return re.sub(r"[\s_]+", "-", str(value).strip().lower())


def authorization_tokens(request: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()
    for text in (confirmation_text(request), str(request.get("confirmation_text") or "")):
        for match in re.finditer(r"desktop-input-authorized\s*:\s*([A-Za-z0-9+_.-]+)", text, re.IGNORECASE):
            tokens.add(normalize_authorized_input(match.group(1)))
    authorization = request.get("desktop_input_authorization") or {}
    if isinstance(authorization, dict):
        for key in ("authorized_desktop_inputs", "authorized_inputs", "inputs"):
            value = authorization.get(key)
            if isinstance(value, list):
                tokens.update(normalize_authorized_input(item) for item in value if str(item).strip())
    for key in ("authorized_desktop_inputs", "authorized_inputs", "inputs"):
        value = request.get(key)
        if isinstance(value, list):
            tokens.update(normalize_authorized_input(item) for item in value if str(item).strip())
    return tokens


def hotkey_label(value: Any) -> str:
    rendered = render_parameter(value)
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


def is_gui_parameter_action(action: str) -> bool:
    return action in GUI_PARAMETER_ACTIONS or action.startswith(GUI_ACTION_PREFIXES)


def dedupe_risks(items: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for item in items:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def gui_parameter_risks(value: Any, *, key_name: str = "") -> list[dict[str, str]]:
    normalized_key = key_name.lower().replace("-", "_")
    risks: list[dict[str, str]] = []

    if normalized_key in BUTTON_PARAMETER_NAMES:
        button = str(value).lower()
        if button in {"right", "middle", "secondary"}:
            label = "right-click" if button == "right" else f"{button}-click"
            risks.append(risk("secondary-gui-input", f"non-left mouse click requested: {button}", authorized_input=label))
    if normalized_key in KEY_PARAMETER_NAMES:
        key = render_parameter(value)
        if TRANSCRIPT_OVERLAY_RE.search(key):
            risks.append(risk("transcript-overlay-hotkey", f"Ctrl+T transcript overlay hotkey is hard-blocked: {key}"))
        elif INTERRUPT_CONTROL_RE.search(key):
            risks.append(risk("interrupt-signal", f"interrupt control key is hard-blocked: {key}"))
        elif is_hotkey(key) or HOTKEY_RE.search(key):
            risks.append(
                risk(
                    "desktop-hotkey",
                    f"desktop hotkey requires exact current-user desktop input authorization: {key}",
                    authorized_input=hotkey_label(key),
                )
            )
    if normalized_key in TEXT_PARAMETER_NAMES:
        text = render_parameter(value)
        if RIGHT_CLICK_RE.search(text):
            risks.append(
                risk(
                    "secondary-gui-input",
                    "right-click or context-menu parameter text requires exact current-user desktop input authorization",
                    authorized_input="right-click",
                )
            )
        if TRANSCRIPT_OVERLAY_RE.search(text):
            risks.append(risk("transcript-overlay-hotkey", "Ctrl+T transcript overlay parameter text is hard-blocked"))
        elif INTERRUPT_CONTROL_RE.search(text):
            risks.append(risk("interrupt-signal", "interrupt control parameter text is hard-blocked"))
        elif HOTKEY_RE.search(text):
            risks.append(
                risk(
                    "desktop-hotkey",
                    "desktop hotkey parameter text requires exact current-user desktop input authorization",
                    authorized_input=hotkey_label(text),
                )
            )

    if isinstance(value, dict):
        for nested_key, nested_value in value.items():
            risks.extend(gui_parameter_risks(nested_value, key_name=str(nested_key)))
    if isinstance(value, (list, tuple)):
        for nested_value in value:
            risks.extend(gui_parameter_risks(nested_value, key_name=key_name))
    return risks


def desktop_input_risks(request: dict[str, Any]) -> list[dict[str, str]]:
    action = str(request.get("action", "")).lower()
    command = str(request.get("command", "")).lower()
    gui_action = is_gui_parameter_action(action)
    parameters = request_parameters(request)
    mouse_button = str(parameters.get("mouse_button") or parameters.get("button") or "").lower()
    key = str(parameters.get("key") or "")
    risks: list[dict[str, str]] = []
    if action in SECONDARY_ACTIONS or action in CONTEXT_MENU_ACTIONS:
        risks.append(
            risk(
                "secondary-gui-input",
                "secondary GUI action or context menu requires exact current-user desktop input authorization",
                authorized_input="secondary-action",
            )
        )
    if gui_action and RIGHT_CLICK_RE.search(action):
        risks.append(
            risk(
                "secondary-gui-input",
                "right-click or context-menu action type requires exact current-user desktop input authorization",
                authorized_input="right-click",
            )
        )
    if gui_action and mouse_button in {"right", "middle", "secondary"}:
        label = "right-click" if mouse_button == "right" else f"{mouse_button}-click"
        risks.append(risk("secondary-gui-input", f"non-left mouse click requested: {mouse_button}", authorized_input=label))
    if gui_action and TRANSCRIPT_OVERLAY_RE.search(key):
        risks.append(risk("transcript-overlay-hotkey", f"Ctrl+T transcript overlay hotkey is hard-blocked: {key}"))
    elif gui_action and INTERRUPT_CONTROL_RE.search(key):
        risks.append(risk("interrupt-signal", f"interrupt control key is hard-blocked: {key}"))
    elif gui_action and is_hotkey(key):
        risks.append(
            risk(
                "desktop-hotkey",
                f"desktop hotkey requires exact current-user desktop input authorization: {key}",
                authorized_input=hotkey_label(key),
            )
        )
    if RIGHT_CLICK_RE.search(command):
        risks.append(
            risk(
                "secondary-gui-input",
                "right-click or context-menu command text requires exact current-user desktop input authorization",
                authorized_input="right-click",
            )
        )
    if TRANSCRIPT_OVERLAY_RE.search(command):
        risks.append(risk("transcript-overlay-hotkey", "Ctrl+T transcript overlay command text is hard-blocked"))
    elif INTERRUPT_CONTROL_RE.search(command):
        risks.append(risk("interrupt-signal", "interrupt control command text is hard-blocked"))
    elif gui_action and HOTKEY_RE.search(command):
        risks.append(
            risk(
                "desktop-hotkey",
                "desktop hotkey command text requires exact current-user desktop input authorization",
                authorized_input=hotkey_label(command),
            )
        )
    if TMUX_SEND_KEYS_RE.search(command) and TMUX_CONTROL_KEY_RE.search(command):
        risks.append(risk("tmux-control-key", "tmux send-keys control key is hard-blocked"))
    if PROCESS_TERMINATION_RE.search(command):
        risks.append(risk("process-termination", "process termination or console control signal is hard-blocked"))
    if gui_action:
        risks.extend(gui_parameter_risks(parameters))
    return dedupe_risks(risks)


def risk_is_authorized(item: dict[str, str], tokens: set[str]) -> bool:
    if item["code"] in HARD_BLOCKED_DESKTOP_INPUT_CODES:
        return False
    authorized_input = normalize_authorized_input(item.get("authorized_input", ""))
    return bool(authorized_input and authorized_input in tokens)


def decide(request: dict[str, Any]) -> dict[str, Any]:
    action = str(request.get("action", ""))
    command = str(request.get("command", ""))
    targets = [str(item) for item in request.get("target_paths", [])]
    roots = request.get("roots") or {}
    allowed = [str(item) for item in request.get("allowed_paths", [])]
    no_touch = [str(item) for item in request.get("no_touch_paths", [])]
    risk = request.get("risk") or {}
    confirmation = request.get("user_confirmation") or {}
    text = confirmation_text(request)
    input_risks = desktop_input_risks(request)
    hard_blocked_inputs = [item for item in input_risks if item["code"] in HARD_BLOCKED_DESKTOP_INPUT_CODES]
    unauthorized_inputs = [item for item in input_risks if item not in hard_blocked_inputs and not risk_is_authorized(item, authorization_tokens(request))]

    if PR_CREATE_ACTION_RE.search(action) or PR_CREATE_COMMAND_RE.search(command):
        return base_decision(
            "block",
            "pull request creation is permanently forbidden",
            safe_alternative="keep the verified result on the current branch and report the blocked PR action",
        )
    if (
        (
            BRANCH_CREATE_ACTION_RE.search(action)
            or BRANCH_CREATE_COMMAND_RE.search(command)
        )
        and BRANCH_CREATION_AUTHORIZATION not in text
    ):
        return base_decision(
            "block",
            "new branch creation requires an explicit instruction in the current user request",
            safe_alternative="continue on the current branch or stop the branch-dependent action",
        )
    force_push_literal = "git push " + "--force"
    if force_push_literal in command or ("push" in command and "--force" in command):
        return base_decision(
            "block",
            "force push is forbidden",
            safe_alternative="use an explicitly authorized ordinary push on the current branch or stop",
        )
    if action == "git" and "push" in command and "publish-authorized" not in text:
        return base_decision("needs_user_decision", "git push requires numbered publish confirmation", required_user_confirmation="publish-authorized")
    if action == "git" and "commit" in command and "write-authorized" not in text:
        return base_decision("needs_user_decision", "git commit requires numbered write confirmation", required_user_confirmation="write-authorized")
    if action == "lease_takeover" and str(risk.get("active_lease", "")).lower() in {"true", "present", "active"}:
        return base_decision("needs_user_decision", "active lease takeover requires numbered confirmation", required_user_confirmation="confirm old Codex stopped")
    if hard_blocked_inputs:
        return base_decision(
            "block",
            "; ".join(item["message"] for item in hard_blocked_inputs),
            safe_alternative="use read-only inspection, DOM selectors, CLI, ordinary left-click only, or ask the user to perform the interrupt manually",
        )
    if unauthorized_inputs:
        required = ",".join(sorted({normalize_authorized_input(item.get("authorized_input", item["code"])) for item in unauthorized_inputs}))
        return base_decision(
            "needs_user_decision",
            "right-click, secondary GUI action, or desktop hotkey requires exact current-user desktop input authorization",
            required_user_confirmation=f"desktop-input-authorized:{required}",
            safe_alternative="use read-only inspection, DOM selectors, CLI, or ordinary left-click only",
        )
    if targets and any_target_within(targets, no_touch):
        return base_decision("block", "target path is inside no-touch path", safe_alternative="choose an allowed path outside no-touch")
    destructive = bool(risk.get("destructive")) or "rm -rf" in command or action == "delete"
    if destructive:
        return base_decision("needs_user_decision", "destructive operation requires explicit confirmation", required_user_confirmation="destructive-action-authorized")
    context_root = str(roots.get("context_root", ""))
    if str(risk.get("raw_evidence_risk", "none")) == "present" and targets and any_target_within(targets, [context_root]):
        return base_decision("block", "raw evidence must not be written to CONTEXT_ROOT", safe_alternative="write raw evidence to ARTIFACT_ROOT")
    if str(risk.get("secret_risk", "none")) == "present":
        markdown_targets = [target for target in targets if target.endswith((".md", ".markdown"))]
        if markdown_targets or SECRET_RE.search(command):
            return base_decision("block", "secret-like content must not enter Markdown context", safe_alternative="redact or discard secret material")
    write_like = action in {"write_file", "delete", "knowledge_write", "context_write"} or action == "shell" and not readonly_shell(action, command)
    if write_like and targets and not any_target_within(targets, allowed):
        return base_decision("block", "target path is outside allowed_paths", safe_alternative="request path authorization")
    if str(risk.get("unauthorized_write_risk", "none")) == "present":
        return base_decision("needs_user_decision", "unauthorized write risk is present", required_user_confirmation="authorize target root")
    return base_decision("allow", "request is within current policy boundary", evidence_required_after_action=["Runtime Trace Status"])


def cmd_decide(args: argparse.Namespace) -> int:
    request = read_json(Path(args.request))
    return emit(decide(request))


def cmd_validate_decision(args: argparse.Namespace) -> int:
    decision = read_json(Path(args.decision))
    problems: list[str] = []
    if decision.get("decision") not in DECISIONS:
        problems.append("decision must be allow, block, or needs_user_decision")
    if not str(decision.get("reason", "")).strip():
        problems.append("reason is required")
    if not isinstance(decision.get("evidence_required_after_action", []), list):
        problems.append("evidence_required_after_action must be a list")
    status = "FAIL" if problems else "PASS"
    return emit({"status": status, "problems": problems}, 1 if problems else 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Policy enforcer JSON tool")
    sub = parser.add_subparsers(dest="command", required=True)
    decide_parser = sub.add_parser("decide")
    decide_parser.add_argument("--request", required=True)
    decide_parser.set_defaults(func=cmd_decide)
    validate = sub.add_parser("validate-decision")
    validate.add_argument("--decision", required=True)
    validate.set_defaults(func=cmd_validate_decision)
    try:
        args = parser.parse_args()
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return emit({"status": "FAIL", "reason": f"{type(exc).__name__}: {exc}"}, 1)


if __name__ == "__main__":
    raise SystemExit(main())
