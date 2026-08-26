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

    readonly_requests = (
        ("rg string", {"category": "shell", "action": "execute_command", "command": "rg production README.md"}),
        (
            "rg argv",
            {
                "category": "shell",
                "action": "execute_command",
                "command": "rg production README.md",
                "parameters": {"argv": ["rg", "production", "README.md"]},
            },
        ),
        ("python literal string", {"category": "shell", "action": "execute_command", "command": "python -c \"print('production')\""}),
        (
            "python literal argv",
            {
                "category": "shell",
                "action": "execute_command",
                "command": "python -c print('production')",
                "parameters": {"argv": ["python", "-c", "print('production')"]},
            },
        ),
        ("nested readonly", {"category": "shell", "action": "execute_command", "command": "bash -c 'rg production README.md'"}),
        ("pytest selector", {"category": "shell", "action": "execute_command", "command": "pytest tests/test-production-deploy.py"}),
        ("python pytest selector", {"category": "shell", "action": "execute_command", "command": "python -m pytest tests/test-production-deploy.py"}),
        ("npm test selector", {"category": "shell", "action": "execute_command", "command": "npm test -- production-deploy"}),
        ("ruff path", {"category": "shell", "action": "execute_command", "command": "ruff check docs/production-deploy.md"}),
        ("literal output", {"category": "shell", "action": "execute_command", "command": "echo 'export credentials; deploy production'"}),
    )
    for label, request in readonly_requests:
        result = evaluate_policy_decision(request)
        if result["decision"] != "allow" or result.get("required_authorized_actions"):
            problems.append(f"read-only discovery must not create a high-risk authorization: {label}")

    for label, command in (
        ("private key", "cat ~/.ssh/id_rsa"),
        ("credential file", "cat credentials.json"),
        ("dotenv", "Get-Content .env"),
        ("cmd credential file", "type credentials.json"),
        ("environment variable", "printenv API_TOKEN"),
        ("shell variable", "echo $API_TOKEN"),
        ("secret search path", "rg token ~/.config/secrets.txt"),
    ):
        sensitive_read = evaluate_policy_decision(
            {"category": "shell", "action": "execute_command", "command": command}
        )
        if sensitive_read["decision"] != "block":
            problems.append(f"credential material read/export must be blocked: {label}")

    detected_requests = (
        ("rg preprocessor", "rg --pre 'deploy production' pattern .", {"production"}),
        ("find exec", "find . -exec deploy production ;", {"production"}),
        ("nested launcher", "bash -c 'deploy production; purchase paid service'", {"production", "external_cost"}),
        ("nested cmd", "cmd /c \"deploy production & purchase paid service\"", {"production", "external_cost"}),
        ("nested pwsh", "pwsh -Command \"deploy production; purchase paid service\"", {"production", "external_cost"}),
        ("mixed top level", "deploy production; purchase paid service", {"production", "external_cost"}),
    )
    for label, command, categories in detected_requests:
        result = evaluate_policy_decision(
            {"category": "shell", "action": "execute_command", "command": command}
        )
        actual_categories = {
            item["category"] for item in result.get("required_authorized_actions", [])
        }
        if result["decision"] != "needs_user_decision" or actual_categories != categories:
            problems.append(
                f"high-risk command classification mismatch for {label}: "
                f"decision={result['decision']} categories={sorted(actual_categories)}"
            )

    nested_argv_result = evaluate_policy_decision(
        {
            "category": "shell",
            "action": "execute_command",
            "command": "bash -c deploy production; purchase paid service",
            "parameters": {
                "argv": ["bash", "-c", "deploy production; purchase paid service"],
            },
        }
    )
    nested_argv_categories = {
        item["category"]
        for item in nested_argv_result.get("required_authorized_actions", [])
    }
    if nested_argv_result["decision"] != "needs_user_decision" or nested_argv_categories != {"production", "external_cost"}:
        problems.append("argv launcher payload must retain every nested high-risk action")

    for label, request, actions in (
        (
            "commit message",
            {"category": "git", "action": "execute_command", "command": "git commit -m 'document export credentials and production deploy'"},
            ("commit",),
        ),
        (
            "push ref",
            {"category": "git", "action": "execute_command", "command": "git push origin deploy-production"},
            ("push",),
        ),
    ):
        git_text_result = evaluate_trusted_policy_decision(
            request,
            authorization_context(*actions),
        )
        if git_text_result["decision"] != "allow" or git_text_result.get("required_authorized_actions"):
            problems.append(f"Git message/ref text must not create external action risk: {label}")

    mixed_request = {
        "category": "shell",
        "action": "execute_command",
        "command": "deploy production; purchase paid service",
    }
    for actions in (("production",), ("external_cost",)):
        result = evaluate_trusted_policy_decision(mixed_request, authorization_context(*actions))
        if result["decision"] != "needs_user_decision" or len(result.get("missing_authorized_actions", [])) != 1:
            problems.append(f"mixed high-risk command must require every authorization: {actions}")
    mixed_allowed = evaluate_trusted_policy_decision(
        mixed_request,
        authorization_context("production", "external_cost"),
    )
    if mixed_allowed["decision"] != "allow" or mixed_allowed.get("missing_authorized_actions"):
        problems.append("mixed high-risk command must allow only after every risk is authorized")

    production_push = {
        "category": "shell",
        "action": "execute_command",
        "command": "deploy production; git push origin main",
    }
    for actions in (("production",), ("push",)):
        if evaluate_trusted_policy_decision(
            production_push,
            authorization_context(*actions),
        )["decision"] == "allow":
            problems.append(f"production plus push must not allow with one authorization: {actions}")
    if evaluate_trusted_policy_decision(
        production_push,
        authorization_context("production", "push"),
    )["decision"] != "allow":
        problems.append("production plus push must allow after both exact authorizations")

    credential_export = {
        "category": "shell",
        "action": "execute_command",
        "command": "rm sandbox/file; export credentials",
    }
    credential_result = evaluate_trusted_policy_decision(
        credential_export,
        authorization_context("shell", "credential"),
    )
    if credential_result["decision"] != "block":
        problems.append("credential export must remain blocked even after another risk changes the decision")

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
