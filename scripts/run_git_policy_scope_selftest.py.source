#!/usr/bin/env python3
"""Verify repository-local Git rules and canonical Policy decisions."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent.parent
POLICY_TOOL = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-policy-enforcer"
    / "scripts"
    / "tool.py"
)
REQUIRED = {
    "AGENTS.md": (
        "未经用户当前指令明确要求，不创建新分支",
        "本仓库提交必须位于 `main`",
        "禁止 force push",
        "不得创建 PR",
    ),
    "wuyong-task-wizard/SKILL.md": (
        "Force push 和 PR 永久禁止",
        "commit、push、publish 只接受用户当前指令的明确授权",
    ),
    "wuyong-task-wizard/internal-runtime/decision-gate/README.md": (
        "新分支是不可询问红线",
        "创建 PR 永久禁止",
    ),
    "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/references/git-policy.md": (
        "不允许 force push",
        "创建 PR 永久 `block`",
        "branch-creation-authorized",
    ),
}


def load_policy_tool():
    spec = importlib.util.spec_from_file_location("git_policy_scope_tool", POLICY_TOOL)
    if spec is None or spec.loader is None:
        raise RuntimeError("policy tool import failed")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decide(tool, command: str, *, confirmation: str = "", action: str = "shell"):
    return tool.decide(
        {
            "action": action,
            "command": command,
            "user_confirmation": {
                "status": "confirmed" if confirmation else "not_confirmed",
                "confirmation_text": confirmation,
                "authorization_source": "explicit_current_user_request" if confirmation else "",
            },
        }
    )


def main() -> int:
    problems: list[str] = []
    for relative, markers in REQUIRED.items():
        path = ROOT / relative
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            problems.append(f"{relative}: cannot read canonical policy projection: {exc}")
            continue
        for marker in markers:
            if marker not in text:
                problems.append(f"{relative}: missing canonical marker {marker!r}")

    try:
        tool = load_policy_tool()
    except (OSError, RuntimeError) as exc:
        problems.append(f"Policy Enforcer cannot load: {exc}")
    else:
        branch_commands = (
            "git switch -c feature/redline",
            "git checkout -b feature/redline",
            "git branch feature/redline",
            "git worktree add -b feature/redline ../redline",
        )
        for command in branch_commands:
            result = decide(tool, command)
            if result.get("decision") != "block" or result.get("required_user_confirmation"):
                problems.append(f"unauthorized branch creation was not hard-blocked: {command!r}")
            authorized = decide(tool, command, confirmation="branch-creation-authorized")
            if authorized.get("decision") != "block":
                problems.append(f"untrusted file adapter accepted branch authorization: {command!r}")

        branch_action = decide(tool, "", action="github.create_branch")
        if branch_action.get("decision") != "block":
            problems.append("unauthorized create_branch action was not blocked")
        authorized_action = decide(
            tool,
            "",
            action="github.create_branch",
            confirmation="branch-creation-authorized",
        )
        if authorized_action.get("decision") != "block":
            problems.append("untrusted file adapter accepted create_branch authorization")

        for command in ("git branch --show-current", "git branch --list", "git status --short"):
            if decide(tool, command).get("decision") != "allow":
                problems.append(f"read-only Git command was incorrectly blocked: {command!r}")

        for request in (
            ("gh pr create --title redline", "shell"),
            ("", "github.create_pull_request"),
        ):
            result = decide(
                tool,
                request[0],
                action=request[1],
                confirmation="publish-authorized branch-creation-authorized",
            )
            if result.get("decision") != "block" or result.get("required_user_confirmation"):
                problems.append("PR creation must remain permanently blocked without confirmation")

        force_push = decide(tool, "git push --force origin main", confirmation="publish-authorized")
        if force_push.get("decision") != "block":
            problems.append("force push must remain permanently blocked")

    if problems:
        print("FAIL: Git policy scope contract")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS: Git policy scope contract")
    return 0


if __name__ == "__main__":
    sys.exit(main())
