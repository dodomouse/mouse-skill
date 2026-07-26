#!/usr/bin/env python3
"""Validate the concise strong-model Wizard contract."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
REMOVED_METHOD_MODULES = (
    "wuyong-bugfix-discipline",
    "wuyong-diagnose-loop",
    "wuyong-tdd-slice",
    "wuyong-change-impact-reviewer",
    "wuyong-verification-orchestrator",
    "wuyong-external-capability-adapter",
)
REMOVED_COMPLEXITY_MARKERS = (
    "Full Load Gate",
    "Checkpoint Nonce",
    "Inventory Watermark",
    "Physical Always Full",
)


def main() -> int:
    problems: list[str] = []
    wizard_path = ROOT / "wuyong-task-wizard" / "SKILL.md"
    routing_path = ROOT / "wuyong-task-wizard" / "references" / "routing-matrix.md"
    coverage_path = ROOT / "wuyong-task-wizard" / "references" / "internal-skill-coverage.md"
    legacy_path = ROOT / "wuyong-task-wizard" / "references" / "legacy-input-normalization.md"
    template_path = (
        ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md"
    )
    wizard = wizard_path.read_text(encoding="utf-8")
    routing = routing_path.read_text(encoding="utf-8")
    coverage = coverage_path.read_text(encoding="utf-8")
    legacy = legacy_path.read_text(encoding="utf-8")
    template = template_path.read_text(encoding="utf-8")
    combined = "\n".join((wizard, routing, coverage, legacy))

    line_count = len(wizard.splitlines())
    if line_count > 300:
        problems.append(f"Wizard SKILL.md exceeds hard maximum: {line_count} > 300")
    if not 120 <= line_count <= 220:
        print(f"warning: Wizard SKILL.md misses target line budget 120..220: {line_count}")

    for marker in (
        "minimum_model_class: strong-agentic-coding-model",
        "gpt-5.6-sol",
        "stronger-successor-models",
        "weak_model_compatibility: best-effort",
        "Direct Execution",
        "Managed Workflow",
        "Instruction Analysis",
        "Verification Gate",
        "startup_references_loaded: 0",
        "default_runtime_artifacts: none",
        "default_user_confirmations: 0",
        "plan_output_required: false",
    ):
        if marker not in combined:
            problems.append(f"missing strong-model Wizard marker: {marker}")

    for marker in (
        "建立可信失败信号",
        "最小安全修复",
        "连续三次",
        "协议、算法、状态机",
        "强制独立 Review",
        "Review 意见",
        "只并行无共享写状态",
        "未运行能够证明 Acceptance",
    ):
        if marker not in wizard:
            problems.append(f"Wizard does not own required concise rule: {marker}")

    for marker in REMOVED_METHOD_MODULES + REMOVED_COMPLEXITY_MARKERS:
        if marker in wizard:
            problems.append(f"Wizard retains removed method/control marker: {marker}")

    for marker in (
        "legacy_request: superpowers",
        "normalized_to: wizard-strict-execution",
        "external_provider_called: false",
        "Superpowers 支持已移除",
    ):
        if marker not in legacy:
            problems.append(f"legacy normalization missing: {marker}")

    for marker in ("结果", "主要修改", "验证结果", "剩余风险"):
        if marker not in template + wizard:
            problems.append(f"default output contract missing: {marker}")

    if problems:
        print("FAIL task-wizard-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS task-wizard-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
