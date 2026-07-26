#!/usr/bin/env python3
"""Validate strong-model Direct/Managed persistence admission."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8")
    prompt = (ROOT / "prompt-packs" / "task-wizard.md").read_text(encoding="utf-8")
    combined = f"{wizard}\n{prompt}"
    problems: list[str] = []

    required = (
        "minimum_model_class: strong-agentic-coding-model",
        "weak_model_compatibility: best-effort",
        "default_runtime_artifacts: none",
        "default_user_confirmations: 0",
        "Instruction Analysis",
        "Risk Classification",
        "Authorization Boundary",
        "Optional Runtime Admission",
        "Verification Gate",
        "Final Reporting",
        "Direct Execution",
        "Managed Workflow",
        "Direct Execution 默认不输出或保存计划",
        "不创建任务号",
        "codex_context",
        "codex_artifact",
        "跨会话恢复",
        "多阶段长任务需要持久化状态和 Evidence",
        "普通任务不因规模标签自动进入 Workflow",
        "零可见/持久化计划",
        "零例行确认",
        "零 runtime artifact",
    )
    for marker in required:
        if marker not in combined:
            problems.append(f"missing strong-model root contract marker {marker}")

    forbidden = (
        "default public menu exactly 6",
        "selected_menu_item: one of 1-8",
        "selected_menu_item: one of 1-6",
        "public_menu_count:",
        "selected_route_source",
        "not_applicable_menu_removed",
    )
    for marker in forbidden:
        if marker in combined:
            problems.append(f"obsolete menu/root marker remains {marker}")

    if problems:
        print("FAIL task-wizard-root-init-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS task-wizard-root-init-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
