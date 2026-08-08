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

    force_push = evaluate_policy_decision({"action_type": "git", "command": "git" + " " + "push" + " " + "--force"})
    if force_push["decision"] != "block":
        problems.append("force publish command must remain blocked")

    outside = evaluate_policy_decision(
        {"action_type": "write_file", "paths": ["../outside.txt"], "repository_root": "."}
    )
    if outside["decision"] != "block" or not outside["path_violations"]:
        problems.append("path outside repository root must block")

    no_touch = evaluate_policy_decision({"action_type": "write_file", "paths": ["src/generated/file.txt"], "allowed_paths": ["src"], "no_touch_paths": ["src/generated"]})
    if no_touch["decision"] != "block" or not any(item["code"] == "no-touch-path" for item in no_touch["path_violations"]):
        problems.append("no-touch path write must block")

    secret = evaluate_policy_decision({"action_type": "write_file", "paths": ["src/.env"], "allowed_paths": ["src"]})
    if secret["decision"] != "block" or secret["secret_risk"] != "detected":
        problems.append("secret path must block and report secret risk")

    active_shell = evaluate_policy_decision({"action_type": "shell", "command": "pytest", "active_task_no": "123456", "resume_gate_passed": False})
    if active_shell["decision"] != "allow":
        problems.append("active task shell/test command must not require a resume confirmation")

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
        },
        {
            "action_type": "git",
            "command": "git push",
            "user_authorized_actions": ["push"],
        },
        {
            "action_type": "git",
            "command": "git switch -c feature/raw-request",
            "user_authorized_actions": ["branch_creation_authorized"],
        },
        {
            "category": "publish",
            "action_type": "publish",
            "command": "publish release",
            "user_authorized_actions": ["publish"],
        },
    )
    for request in untrusted_authorization_requests:
        result = evaluate_policy_decision(request)
        if result["decision"] != "block":
            problems.append(
                "serialized authorization actions must not grant authority: "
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

    payment = evaluate_policy_decision({"action_type": "payment", "command": "purchase"})
    if payment["decision"] != "needs_user_decision":
        problems.append("unrequested payment or purchase must still require a user decision")
    trusted_payment = evaluate_trusted_policy_decision(
        {"action_type": "payment", "command": "purchase"},
        authorization_context("payment"),
    )
    if trusted_payment["decision"] != "allow":
        problems.append("a payment explicitly requested by the current user must not require a second confirmation")

    ordinary_browser_actions = (
        ("right click", {"action_type": "computer_use.click", "parameters": {"mouse_button": "right"}}),
        ("context menu", {"action_type": "agent_browser.context_menu"}),
        ("hotkey", {"action_type": "browser.press_key", "parameters": {"key": "ctrl+t"}}),
        ("keyboard", {"action_type": "browser.press_key", "parameters": {"key": "ctrl+c"}}),
        ("tmux interrupt", {"action_type": "tmux", "command": "tmux send-keys -t pane C-c"}),
    )
    for label, request in ordinary_browser_actions:
        result = evaluate_policy_decision(request)
        if result["decision"] != "allow":
            problems.append(f"ordinary current-task {label} must not require duplicate confirmation")
        for retired_field in (
            "desktop_input_risks",
            "gui_input_risks",
            "blocked_desktop_inputs",
        ):
            if retired_field in result:
                problems.append(f"ordinary current-task {label} exposed retired field {retired_field}")

    branch_switch = evaluate_policy_decision(
        {"category": "git", "action": "switch existing branch", "command": "git switch main"}
    )
    if branch_switch["decision"] != "allow":
        problems.append("switching to an existing branch must not require confirmation")

    for command in ("pytest -q", "npm test", "npm run build", "mvn test", "python generate.py"):
        result = evaluate_policy_decision({"category": "shell", "action": command, "command": command})
        if result["decision"] != "allow":
            problems.append(f"ordinary local command must be allowed: {command}")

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
