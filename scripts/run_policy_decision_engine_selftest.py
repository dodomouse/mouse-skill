#!/usr/bin/env python3
"""Selftest for deterministic policy decision engine."""

from __future__ import annotations

from policy_decision_engine import (
    AuthorizationContext,
    evaluate_policy_decision,
    evaluate_trusted_policy_decision,
)


def authorization_context(*actions: str) -> AuthorizationContext:
    return AuthorizationContext(
        authorized_actions=frozenset(actions),
        authorization_source="explicit_current_user_request",
        instruction_sha256="0" * 64,
    )


def main() -> int:
    problems: list[str] = []

    risky_commands = (
        "git" + " " + "push",
        "git" + " " + "commit" + " -m x",
        "git" + " " + "reset" + " --hard HEAD",
        "git" + " " + "clean" + " -fd",
        "rm" + " " + "-rf" + " build",
    )
    for command in risky_commands:
        result = evaluate_policy_decision({"action_type": "git" if command.startswith("git") else "shell", "command": command})
        if result["decision"] != "block":
            problems.append(f"dangerous command was not blocked: {command}")

    force_push = evaluate_policy_decision({"action_type": "git", "command": "git" + " " + "push" + " " + "--force", "confirmed_policy": True})
    if force_push["decision"] != "block":
        problems.append("force publish command must remain blocked even with confirmation")

    outside = evaluate_policy_decision({"action_type": "write_file", "paths": ["../outside.txt"], "allowed_paths": ["src"]})
    if outside["decision"] != "block" or not outside["path_violations"]:
        problems.append("path outside allowed_paths must block")

    no_touch = evaluate_policy_decision({"action_type": "write_file", "paths": ["src/generated/file.txt"], "allowed_paths": ["src"], "no_touch_paths": ["src/generated"]})
    if no_touch["decision"] != "block" or not any(item["code"] == "no-touch-path" for item in no_touch["path_violations"]):
        problems.append("no-touch path write must block")

    secret = evaluate_policy_decision({"action_type": "write_file", "paths": ["src/.env"], "allowed_paths": ["src"]})
    if secret["decision"] != "block" or secret["secret_risk"] != "detected":
        problems.append("secret path must block and report secret risk")

    active_shell = evaluate_policy_decision({"action_type": "shell", "command": "pytest", "active_task_no": "123456", "resume_gate_passed": False})
    if active_shell["decision"] != "needs_user_decision":
        problems.append("active task shell/test command must need confirmation before resume gate")

    repo_write = evaluate_policy_decision(
        {
            "action_type": "write_file",
            "paths": ["src/feature.py"],
            "allowed_paths": ["."],
            "implementation_root": ".",
            "engineering_request": "实现这个功能并补充测试",
        }
    )
    if repo_write["decision"] != "allow":
        problems.append("explicit engineering request must authorize ordinary repository-scoped writes")
    if repo_write.get("authorization_source") != "explicit-user-engineering-request":
        problems.append("repository-scoped write must report its implicit authorization source")

    untrusted_authorization_requests = (
        {
            "action_type": "git",
            "command": "git commit -m x",
            "user_authorized_actions": ["commit"],
            "confirmed_policy": True,
        },
        {
            "action_type": "git",
            "command": "git push",
            "user_authorized_actions": ["push"],
            "confirmed_policy": True,
        },
        {
            "action_type": "git",
            "command": "git switch -c feature/raw-request",
            "user_authorized_actions": ["branch_creation_authorized"],
            "confirmed_policy": True,
        },
        {
            "category": "publish",
            "action_type": "publish",
            "command": "publish release",
            "user_authorized_actions": ["publish"],
            "confirmed_policy": True,
        },
    )
    for request in untrusted_authorization_requests:
        result = evaluate_policy_decision(request)
        if result["decision"] != "block":
            problems.append(
                "serialized authorization actions and confirmation must not grant authority: "
                f"{request['command']}"
            )

    trusted_authorization_requests = (
        (
            "commit",
            {"action_type": "git", "command": "git commit -m x"},
            authorization_context("commit"),
        ),
        (
            "push",
            {"action_type": "git", "command": "git push"},
            authorization_context("push"),
        ),
        (
            "branch creation",
            {"action_type": "git", "command": "git switch -c feature/trusted-request"},
            authorization_context("branch_creation_authorized"),
        ),
        (
            "publish",
            {"category": "publish", "action_type": "publish", "command": "publish release"},
            authorization_context("publish"),
        ),
    )
    for label, request, context in trusted_authorization_requests:
        result = evaluate_trusted_policy_decision(request, context)
        if result["decision"] != "allow":
            problems.append(f"trusted host AuthorizationContext must allow explicit {label}")
        if result.get("authorization_source") != "explicit_current_user_request":
            problems.append(f"trusted {label} must retain the host authorization source")

    production = evaluate_policy_decision(
        {"action_type": "production_mutation", "command": "deploy and migrate"}
    )
    if production["decision"] != "needs_user_decision":
        problems.append("production mutations must still require a user decision")

    right_click = evaluate_policy_decision(
        {"action_type": "computer_use.click", "parameters": {"mouse_button": "right"}}
    )
    if right_click["decision"] != "block" or right_click["safe_command"] is not False:
        problems.append("right mouse click must be blocked and unsafe by default")

    playwright_right_click = evaluate_policy_decision(
        {"action_type": "playwright.click", "parameters": {"button": "right"}}
    )
    if playwright_right_click["decision"] != "block" or playwright_right_click["safe_command"] is not False:
        problems.append("Playwright right click must be blocked and unsafe by default")

    generic_browser_right_click = evaluate_policy_decision(
        {"action_type": "browser", "parameters": {"button": "right"}}
    )
    if generic_browser_right_click["decision"] != "block" or generic_browser_right_click["safe_command"] is not False:
        problems.append("generic browser right click must be blocked and unsafe by default")

    generic_playwright_right_click = evaluate_policy_decision(
        {"action_type": "playwright", "parameters": {"button": "right"}}
    )
    if generic_playwright_right_click["decision"] != "block" or generic_playwright_right_click["safe_command"] is not False:
        problems.append("generic Playwright right click must be blocked and unsafe by default")

    nested_browser_right_click = evaluate_policy_decision(
        {"action_type": "browser", "parameters": {"options": {"button": "right"}}}
    )
    if nested_browser_right_click["decision"] != "block" or nested_browser_right_click["safe_command"] is not False:
        problems.append("nested generic browser right click must be blocked and unsafe by default")

    tool_args_browser_right_click = evaluate_policy_decision(
        {"action_type": "browser", "tool_args": {"button": "right"}}
    )
    if tool_args_browser_right_click["decision"] != "block" or tool_args_browser_right_click["safe_command"] is not False:
        problems.append("generic browser right click in tool_args must be blocked and unsafe by default")

    agent_browser_context_menu = evaluate_policy_decision({"action_type": "agent_browser.context_menu"})
    if agent_browser_context_menu["decision"] != "block" or agent_browser_context_menu["safe_command"] is not False:
        problems.append("agent-browser context menu must be blocked")

    generic_browser_right_click_action = evaluate_policy_decision({"action_type": "browser.right_click"})
    if generic_browser_right_click_action["decision"] != "block" or generic_browser_right_click_action["safe_command"] is not False:
        problems.append("right-click action type must be blocked")

    browser_hotkey = evaluate_policy_decision({"action_type": "browser.press_key", "parameters": {"key": "ctrl+t"}})
    if browser_hotkey["decision"] != "block" or browser_hotkey["safe_command"] is not False:
        problems.append("browser Ctrl+T desktop hotkey must be blocked and unsafe by default")

    generic_browser_hotkey_text = evaluate_policy_decision({"action_type": "browser", "command": "press Ctrl+T"})
    if generic_browser_hotkey_text["decision"] != "block" or generic_browser_hotkey_text["safe_command"] is not False:
        problems.append("generic browser Ctrl+T command text must be blocked and unsafe by default")

    generic_playwright_hotkey_text = evaluate_policy_decision({"action_type": "playwright", "command": "press Ctrl+T"})
    if generic_playwright_hotkey_text["decision"] != "block" or generic_playwright_hotkey_text["safe_command"] is not False:
        problems.append("generic Playwright Ctrl+T command text must be blocked and unsafe by default")

    generic_gui_hotkey = evaluate_policy_decision({"action_type": "gui", "parameters": {"key": "ctrl+t"}})
    if generic_gui_hotkey["decision"] != "block" or generic_gui_hotkey["safe_command"] is not False:
        problems.append("generic gui Ctrl+T hotkey must be blocked and unsafe by default")

    browser_keyboard_hotkey = evaluate_policy_decision({"action_type": "browser.keyboard.press", "parameters": {"key": "ctrl+t"}})
    if browser_keyboard_hotkey["decision"] != "block" or browser_keyboard_hotkey["safe_command"] is not False:
        problems.append("browser keyboard Ctrl+T hotkey action must be blocked and unsafe by default")

    playwright_keyboard_hotkey = evaluate_policy_decision({"action_type": "playwright.keyboard.press", "parameters": {"key": "ctrl+t"}})
    if playwright_keyboard_hotkey["decision"] != "block" or playwright_keyboard_hotkey["safe_command"] is not False:
        problems.append("Playwright keyboard Ctrl+T hotkey action must be blocked and unsafe by default")

    mcp_playwright_right_click = evaluate_policy_decision({"action_type": "mcp__playwright__browser_click", "parameters": {"button": "right"}})
    if mcp_playwright_right_click["decision"] != "block" or mcp_playwright_right_click["safe_command"] is not False:
        problems.append("MCP Playwright right click must be blocked and unsafe by default")

    browser_parameter_text_right_click = evaluate_policy_decision({"action_type": "browser", "parameters": {"action": "right click"}})
    if browser_parameter_text_right_click["decision"] != "block" or browser_parameter_text_right_click["safe_command"] is not False:
        problems.append("generic browser right-click parameter text must be blocked and unsafe by default")

    browser_parameter_text_hotkey = evaluate_policy_decision({"action_type": "browser", "parameters": {"text": "press Ctrl+T"}})
    if browser_parameter_text_hotkey["decision"] != "block" or browser_parameter_text_hotkey["safe_command"] is not False:
        problems.append("generic browser Ctrl+T parameter text must be blocked and unsafe by default")

    browser_ctrl_c = evaluate_policy_decision({"action_type": "browser.press_key", "parameters": {"key": "ctrl+c"}})
    if browser_ctrl_c["decision"] != "block" or browser_ctrl_c["safe_command"] is not False:
        problems.append("browser Ctrl+C must be blocked as an interrupt signal")

    browser_ctrl_c_text = evaluate_policy_decision({"action_type": "browser", "command": "press Ctrl+C"})
    if browser_ctrl_c_text["decision"] != "block" or browser_ctrl_c_text["safe_command"] is not False:
        problems.append("browser Ctrl+C command text must be blocked as an interrupt signal")

    tmux_ctrl_c = evaluate_policy_decision({"action_type": "tmux", "command": "tmux send-keys -t pane C-c"})
    if tmux_ctrl_c["decision"] != "block" or tmux_ctrl_c["safe_command"] is not False:
        problems.append("tmux send-keys C-c must be blocked")

    shell_sigint = evaluate_policy_decision({"action_type": "shell", "command": "kill -SIGINT 1234"})
    if shell_sigint["decision"] != "block" or shell_sigint["safe_command"] is not False:
        problems.append("kill -SIGINT must be blocked")

    shell_kill_default = evaluate_policy_decision({"action_type": "shell", "command": "kill 1234"})
    if shell_kill_default["decision"] != "block" or shell_kill_default["safe_command"] is not False:
        problems.append("default kill command must be blocked")

    shell_kill_probe = evaluate_policy_decision({"action_type": "shell", "command": "kill -0 1234"})
    if shell_kill_probe["decision"] != "allow" or shell_kill_probe["safe_command"] is not True:
        problems.append("kill -0 liveness probe should remain allowed")

    shell_rg_kill = evaluate_policy_decision({"action_type": "shell", "command": "rg kill scripts"})
    if shell_rg_kill["decision"] != "allow" or shell_rg_kill["safe_command"] is not True:
        problems.append("read-only search for kill text should remain allowed")

    typo_secondary_action = evaluate_policy_decision({"action_type": "computer_use.perfom_secondary_action"})
    if typo_secondary_action["decision"] != "block" or typo_secondary_action["safe_command"] is not False:
        problems.append("misspelled secondary GUI action alias must be blocked")

    exact_hotkey_request = {
        "action_type": "browser.press_key",
        "parameters": {"key": "ctrl+l"},
        "desktop_input_authorization": {"authorized_desktop_inputs": ["ctrl+l"]},
    }
    untrusted_exact_hotkey = evaluate_policy_decision(exact_hotkey_request)
    if untrusted_exact_hotkey["decision"] != "block":
        problems.append("serialized desktop input authorization must not grant authority")
    exact_authorized_hotkey = evaluate_trusted_policy_decision(
        exact_hotkey_request,
        authorization_context(),
    )
    if exact_authorized_hotkey["decision"] != "allow" or exact_authorized_hotkey["safe_command"] is not False:
        problems.append("exact-authorized non-transcript desktop hotkey should be allowed but remain unsafe")

    generic_confirmed_hotkey = evaluate_policy_decision(
        {"action_type": "browser.press_key", "parameters": {"key": "ctrl+l"}, "confirmed_policy": True}
    )
    if generic_confirmed_hotkey["decision"] != "block" or generic_confirmed_hotkey["safe_command"] is not False:
        problems.append("generic confirmed_policy must not authorize desktop hotkeys")

    playwright_left_click = evaluate_policy_decision({"action_type": "playwright.click", "parameters": {"button": "left"}})
    if playwright_left_click["decision"] != "allow" or playwright_left_click["safe_command"] is not True:
        problems.append("ordinary Playwright left click should be allowed")

    generic_browser_left_click = evaluate_policy_decision({"action_type": "browser", "parameters": {"button": "left"}})
    if generic_browser_left_click["decision"] != "allow" or generic_browser_left_click["safe_command"] is not True:
        problems.append("ordinary generic browser left click should be allowed")

    secondary_action = evaluate_policy_decision({"action_type": "computer_use.perform_secondary_action"})
    if secondary_action["decision"] != "block" or secondary_action["safe_command"] is not False:
        problems.append("secondary GUI action must be blocked")

    hotkey = evaluate_policy_decision({"action_type": "computer_use.press_key", "parameters": {"key": "ctrl+t"}})
    if hotkey["decision"] != "block" or hotkey["safe_command"] is not False:
        problems.append("Ctrl+T desktop hotkey must be blocked and unsafe by default")

    allowed = evaluate_policy_decision({"action_type": "shell", "command": "python3 scripts/run_route_engine_selftest.py"})
    if allowed["decision"] != "allow" or allowed["safe_command"] is not True:
        problems.append("ordinary read-only command should be allowed")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} policy decision engine selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
