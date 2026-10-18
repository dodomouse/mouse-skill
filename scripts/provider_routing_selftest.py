#!/usr/bin/env python3
"""Deterministic Wizard routing checks for stable Wuyong Provider capabilities."""

from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ROUTER = ROOT / "scripts" / "wuyong_route_engine.py.source"


def _load_router():
    loader = SourceFileLoader("wuyong_route_engine_source", str(ROUTER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None or spec.loader is None:
        raise AssertionError("Wizard route engine could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    router = _load_router()
    cases = (
        ("UNDERSTAND_PROJECT", "understand-project", ["wuyong-code-map"], ["code_map"], ["multi-source-graph"], False),
        ("BUILD_CODE_MAP", "code-map", ["wuyong-code-map"], ["code_map"], ["code-extraction"], False),
        ("BUILD_BUSINESS_KNOWLEDGE", "business-knowledge", ["wuyong-business-knowledge", "wuyong-business-map"], ["business_map", "business_knowledge"], [], False),
        ("LINK_BUSINESS_AND_CODE", "code-business-link", ["wuyong-code-map", "wuyong-business-map"], ["code_map", "business_map"], ["multi-source-graph"], False),
        ("REVIEW_DELTA", "code-review", ["wuyong-code-review"], ["code_map", "business_map"], ["diff-impact"], False),
        ("REVIEW_FULL", "code-review", ["wuyong-code-review"], ["code_map", "business_map"], ["multi-source-graph", "diff-impact"], False),
        ("REVIEW_TARGETED", "code-review", ["wuyong-code-review"], ["code_map", "business_map"], ["targeted-bug"], False),
        ("BUG_HUNT", "code-review", ["wuyong-code-review"], ["code_map", "business_map"], ["targeted-bug"], False),
        ("DRAW_ARCHITECTURE", "diagram", ["wuyong-architecture"], ["code_map", "business_map"], ["diagram"], True),
        ("DRAW_BEHAVIOR", "diagram", ["wuyong-code-map", "wuyong-business-map"], ["code_map", "business_map"], ["diagram"], True),
        ("DRAW_ARCHITECTURE_DELTA", "diagram", ["wuyong-architecture"], ["code_map", "business_map"], ["architecture-delta"], True),
    )
    for task_intent, modifier, skills, context, capabilities, diagram in cases:
        result = router.decide_route(
            user_text="",
            task_intent=task_intent,
            publish_authorized=False,
            real_subagent_available=False,
            useful_parallel_opportunities=0,
            active_agent_count=1,
            current_user_interactions=0,
        )
        assert result["execution_mode"] == "direct-execution", result
        assert result["workflow_control_required"] is False, result
        assert result["secondary_route_id"] == task_intent, result
        assert result["route_modifier"] == modifier, result
        assert result["optional_discoverable_skills"] == skills, result
        assert result["agent_context_plan"]["sources"] == context, result
        assert result["agent_context_plan"]["selection_mode"] == "intent-contract", result
        assert result["provider_capability_selection"]["capabilities"] == capabilities, result
        assert ("wuyong-diagram-designer" in result["optional_modules"]) is diagram, result

    direct_review = router.decide_route(
        user_text="$wuyong-code-review",
        task_intent=None,
        publish_authorized=False,
        real_subagent_available=False,
        useful_parallel_opportunities=0,
        active_agent_count=1,
        current_user_interactions=0,
    )
    assert direct_review["secondary_route_id"] == "REVIEW_DELTA", direct_review
    assert direct_review["route_modifier"] == "code-review", direct_review
    assert direct_review["provider_capability_selection"]["capabilities"] == ["diff-impact"], direct_review

    unrelated = router.decide_route(
        user_text="修正文档拼写",
        task_intent=None,
        publish_authorized=False,
        real_subagent_available=False,
        useful_parallel_opportunities=0,
        active_agent_count=1,
        current_user_interactions=0,
    )
    assert "wuyong-code-review" not in unrelated["optional_discoverable_skills"], unrelated
    local_cases = (
        ("修复源码中的 normalize 函数", None, True),
        ("", "UNDERSTAND_PROJECT", True),
        ("", "REVIEW_DELTA", True),
        ("", "BUILD_BUSINESS_KNOWLEDGE", False),
        ("修正文档拼写", None, False),
        ("只读分析源码，不写入任何文件", None, False),
        ("分析源码但不要使用 xerj", None, False),
        ("提交并推送", None, False),
    )
    for prompt, intent, expected in local_cases:
        local = router.decide_route(user_text=prompt, task_intent=intent)["local_search_plan"]
        assert local["enabled"] is expected, (prompt, local)
        assert local["persistent_service"] is False and local["persistent_index"] is False, local
        assert local["map_authority"] is False and local["install_during_task"] is False, local
    print(json.dumps({"status": "PASS", "cases": len(cases) + 2 + len(local_cases)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
