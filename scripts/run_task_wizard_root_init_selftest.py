#!/usr/bin/env python3
"""Validate root initialization remains gated and not a public wizard menu item."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    text = "\n".join(
        [
            (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8"),
            (ROOT / "prompt-packs" / "task-wizard.md").read_text(encoding="utf-8"),
        ]
    )
    problems: list[str] = []
    for needle in (
        "public menu removed",
        "public_menu_count: 0",
        "selected_route_source",
        "not_applicable_menu_removed",
        "explicit optional gate",
        "Slice Contract",
        "Policy Decision",
        "CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context",
        "ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact",
        "project-local-only-no-context-artifact-fallback",
        "wizard_activation_status",
        "TASK_CONTEXT_ROOT` 是全局轻量索引",
    ):
        if needle not in text:
            problems.append(f"missing root gate marker {needle}")
    for forbidden in (
        "7. " + "创建 agent 友好的新项目",
        "8. " + "提交并 push 当前工程与知识库",
        "主菜单固定为 " + "8 项",
        "default public menu exactly 6",
        "selected_menu_item: one of 1-" + "8",
        "selected_menu_item: one of 1-" + "6",
    ):
        if forbidden in text:
            problems.append(f"wizard must not expose forbidden public menu marker {forbidden}")
    if problems:
        print("FAIL task-wizard-root-init-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS task-wizard-root-init-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
