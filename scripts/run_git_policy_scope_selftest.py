#!/usr/bin/env python3
"""Verify repository-local main policy does not leak into the generic Wizard."""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
REQUIRED = {
    "AGENTS.md": (
        "该 `main-only` 约束是本仓库维护政策",
        "默认提交到该目标仓库的当前分支",
    ),
    "README.md": (
        "这是本源仓库的维护政策",
        "commit 默认写入目标仓库的当前分支",
    ),
    "wuyong-task-wizard/SKILL.md": (
        "默认写入该仓库的当前分支",
        "不得把 Mouse Skill 源仓库的 `main-only` 维护规则传播为通用策略",
    ),
    "wuyong-task-wizard/README.md": (
        "PR 授权不自动包含创建或命名分支",
        "只询问一次最小必要问题",
    ),
    "wuyong-task-wizard/references/routing-matrix.md": (
        "PR 授权不自动包含创建或命名分支",
        "只询问一次最小必要问题",
    ),
    "prompt-packs/task-wizard.md": (
        "PR 授权不自动包含创建或命名分支",
        "只询问一次最小必要问题",
    ),
}
GENERIC_WIZARD_FORBIDDEN = (
    "所有提交默认且必须提交到 `main`",
    "所有提交默认且必须落在 `main`",
)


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

    if problems:
        print("FAIL: Git 分支政策范围合同")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS: Git 分支政策范围合同")
    return 0


if __name__ == "__main__":
    sys.exit(main())
