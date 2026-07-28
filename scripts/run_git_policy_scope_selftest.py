#!/usr/bin/env python3
"""Verify repository-local main policy does not leak into the generic Wizard."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
REQUIRED = {
    "AGENTS.md": (
        "该 `main-only` 约束是本仓库维护政策",
        "默认提交到该目标仓库的当前分支",
        "不得以明示、暗示、建议、咨询或询问命名等方式推动创建新分支",
        "不允许创建 PR",
    ),
    "README.md": (
        "这是本源仓库的维护政策",
        "commit 默认写入目标仓库的当前分支",
        "不得询问、暗示",
        "建议或咨询创建、命名新分支",
        "创建 PR 永久禁止",
    ),
    "wuyong-task-wizard/SKILL.md": (
        "默认写入该仓库的当前分支",
        "不得把 Mouse Skill 源仓库的 `main-only` 规则传播为通用策略",
        "不得以明示、暗示、建议、咨询或询问命名等方式推动创建新分支",
        "Wizard 在任何情况下都不创建 PR",
    ),
    "wuyong-task-wizard/README.md": (
        "只有用户当前指令显式要求创建新分支时才允许创建",
        "创建 PR 永久禁止",
    ),
    "wuyong-task-wizard/references/routing-matrix.md": (
        "新分支仅在用户当前指令显式要求创建时允许",
        "创建 PR 与 force push 永久禁止",
    ),
    "prompt-packs/task-wizard.md": (
        "只有用户当前指令显式要求创建新分支时才允许创建",
        "创建 PR 永久禁止",
    ),
    "wuyong-task-wizard/references/question-bank.md": (
        "创建新分支属于不可询问红线",
        "创建 PR",
        "永久 `block`",
    ),
    "wuyong-task-wizard/internal-runtime/decision-gate/README.md": (
        "新分支是不可询问红线",
        "创建 PR 永久禁止",
    ),
    "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/references/git-policy.md": (
        "创建 PR 永久 `block`",
        "不得询问用户是否需要创建",
    ),
}
GENERIC_WIZARD_FORBIDDEN = (
    "所有提交默认且必须提交到 `main`",
    "所有提交默认且必须落在 `main`",
)
STALE_POLICY_MARKERS = (
    "PR 授权不自动包含创建或命名分支",
    "PR 请求表明分支意图",
    "用户请求创建 PR",
    "只请求创建 PR",
    "需要新分支且用户尚未明确命名或授权时，只询问",
)
POLICY_TOOL = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-policy-enforcer"
    / "scripts"
    / "tool.py"
)


def _load_policy_tool():
    spec = importlib.util.spec_from_file_location(
        "wuyong_git_policy_selftest_tool",
        POLICY_TOOL,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("policy tool import failed")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    problems: list[str] = []
    documents: dict[str, str] = {}
    for relative, markers in REQUIRED.items():
        path = ROOT / relative
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            problems.append(f"{relative}: 无法读取：{exc}")
            continue
        documents[relative] = text
        for marker in markers:
            if marker not in text:
                problems.append(f"{relative}: 缺少政策范围标记 {marker!r}")

    wizard = documents.get("wuyong-task-wizard/SKILL.md", "")
    for forbidden in GENERIC_WIZARD_FORBIDDEN:
        if forbidden in wizard:
            problems.append(
                "wuyong-task-wizard/SKILL.md: "
                f"本仓库 main-only 规则泄漏到通用 Wizard 合同：{forbidden!r}"
            )

    for relative, text in documents.items():
        for marker in STALE_POLICY_MARKERS:
            if marker in text:
                problems.append(
                    f"{relative}: 仍包含已废除的分支/PR 询问规则 {marker!r}"
                )

    try:
        policy_tool = _load_policy_tool()
    except (OSError, RuntimeError) as exc:
        problems.append(f"Policy Enforcer 无法加载：{exc}")
    else:
        for command in (
            "git switch -c feature/redline",
            "git checkout -b feature/redline",
            "git branch feature/redline",
            "git worktree add -b feature/redline ../redline",
        ):
            result = policy_tool.decide(
                {
                    "action": "shell",
                    "command": command,
                    "user_confirmation": {"confirmation_text": ""},
                }
            )
            if (
                result.get("decision") != "block"
                or result.get("required_user_confirmation")
                or "ask" in str(result.get("safe_alternative", "")).lower()
                or "询问" in str(result.get("safe_alternative", ""))
            ):
                problems.append(
                    f"Policy Enforcer 未硬阻断或仍建议询问新分支：{command!r}"
                )

        branch_action = policy_tool.decide(
            {
                "action": "github.create_branch",
                "command": "",
                "user_confirmation": {"confirmation_text": ""},
            }
        )
        if (
            branch_action.get("decision") != "block"
            or branch_action.get("required_user_confirmation")
        ):
            problems.append(
                "Policy Enforcer 未硬阻断无当前显式指令的 create_branch action"
            )

        authorized_branch = policy_tool.decide(
            {
                "action": "shell",
                "command": "git switch -c feature/redline",
                "user_confirmation": {
                    "confirmation_text": "branch-creation-authorized"
                },
            }
        )
        if authorized_branch.get("decision") != "allow":
            problems.append(
                "Policy Enforcer 未接受来自当前显式用户指令的分支创建 token"
            )

        for request in (
            {
                "action": "shell",
                "command": "gh pr create --title redline",
                "user_confirmation": {
                    "confirmation_text": "publish-authorized"
                },
            },
            {
                "action": "github.create_pull_request",
                "command": "",
                "user_confirmation": {
                    "confirmation_text": "publish-authorized"
                },
            },
        ):
            result = policy_tool.decide(request)
            if (
                result.get("decision") != "block"
                or result.get("required_user_confirmation")
            ):
                problems.append(
                    "Policy Enforcer 必须永久阻断 PR 创建且不得请求确认"
                )

    if problems:
        print("FAIL: Git 分支政策范围合同")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS: Git 分支政策范围合同")
    return 0


if __name__ == "__main__":
    sys.exit(main())
