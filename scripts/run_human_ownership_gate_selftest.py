#!/usr/bin/env python3
"""Selftest for human ownership gate."""

from __future__ import annotations

import json
from typing import Any

from human_ownership_gate import evaluate_human_ownership


def stable(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def good_payload() -> dict[str, Any]:
    return {
        "changed_files": ["scripts/example.py", "README.md"],
        "diff_summary": "新增 deterministic gate 和 selftest 文档说明。",
        "owner_explanation_bullets": [
            "改了什么：新增 gate helper。",
            "为什么：降低 AI slop。",
            "如何验证：运行新增 selftest。",
            "风险：规则可能过严。",
            "回滚/下一步：回滚新增脚本或调整阈值。",
        ],
        "owner_reviewed_diff": True,
        "owner_reviewed_tests": True,
        "cannot_explain_files": [],
        "publish_requested": True,
    }


def main() -> int:
    problems: list[str] = []

    good = evaluate_human_ownership(good_payload())
    if good["status"] != "pass" or good["unknown_ai_generated_code"]:
        problems.append("fully reviewed owner explanation should pass")

    unreviewed = good_payload()
    unreviewed["owner_reviewed_diff"] = False
    if evaluate_human_ownership(unreviewed)["status"] != "blocked":
        problems.append("publish request without reviewed diff must block")

    cannot_explain = good_payload()
    cannot_explain["cannot_explain_files"] = ["src/unknown.py"]
    result = evaluate_human_ownership(cannot_explain)
    if result["status"] != "blocked" or not result["unknown_ai_generated_code"]:
        problems.append("cannot_explain_files must block and mark unknown AI-generated code risk")

    too_few = good_payload()
    too_few["owner_explanation_bullets"] = ["改了什么：只写一句。"]
    if evaluate_human_ownership(too_few)["status"] != "blocked":
        problems.append("publish request with too few ownership bullets must block")

    plan_only = good_payload()
    plan_only["publish_requested"] = False
    plan_only["owner_reviewed_tests"] = False
    if evaluate_human_ownership(plan_only)["status"] != "needs_user_decision":
        problems.append("non-publish missing reviewed tests should need user decision")

    if stable(good) != stable(evaluate_human_ownership(good_payload())):
        problems.append("human ownership output must be stable")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} human ownership gate selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
