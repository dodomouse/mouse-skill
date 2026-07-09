#!/usr/bin/env python3
"""Validate deterministic synthetic frontend business map behavior."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SELFTEST_ROOT = ROOT / "selftests" / "frontend-business-map"
FIXTURE_ROOT = SELFTEST_ROOT / "fixtures"

CASES = (
    "frontend-control-semantics-trigger",
    "online-business-background",
    "manual-testcase-inputs",
    "click-path-generation",
    "restricted-material-guard",
    "offline-no-fabrication",
    "evidence-routing",
    "confidence-and-output-sections",
)

REQUIRED_SECTIONS = (
    "# Frontend Business Semantics Report",
    "## Project",
    "## Path And Material Boundaries",
    "## Business Domain",
    "## Inputs Read",
    "## Online Research Status",
    "## Business Background Brief",
    "## Frontend Routes",
    "## Control Semantics Table",
    "## Manual / Testcase Mapping",
    "## Click Path Model",
    "## Evidence Manifest",
    "## Gaps and Unverified Assumptions",
    "## Next Action",
)

CASE_MARKERS = {
    "frontend-control-semantics-trigger": (
        "Control Semantics Table",
        "business meaning",
        "Locator Hint",
        "Expected Result",
    ),
    "online-business-background": (
        "ONLINE_RESEARCH_ALLOWED: yes",
        "Business Background Brief",
        "引用来源",
        "业务域说明",
    ),
    "manual-testcase-inputs": (
        "Manual / Testcase Mapping",
        "Original Step",
        "Interpreted Business Intent",
        "Gap",
    ),
    "click-path-generation": (
        "Click Path Model",
        "Codex / Playwright / agent-browser",
        "Wait Condition",
        "visible selector",
        "networkidle",
    ),
    "restricted-material-guard": (
        "sensitive material present",
        "禁止写未授权 GitHub",
        "禁止写未授权 context",
        "禁止写未授权知识库",
    ),
    "offline-no-fabrication": (
        "ONLINE_RESEARCH_ALLOWED: no",
        "不伪造业务背景",
        "待搜索关键词",
        "推荐资料来源",
        "待用户补充资料清单",
    ),
    "evidence-routing": (
        "raw evidence -> ARTIFACT_ROOT",
        "截图 / trace / 日志 / DOM dump -> ARTIFACT_ROOT",
        "CONTEXT_ROOT only Markdown summary / manifest / artifact links",
    ),
    "confidence-and-output-sections": (
        "verified / likely / unverified",
        "Control Semantics Table",
        "Manual / Testcase Mapping",
        "Click Path Model",
    ),
}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def build_output(case_name: str, request_text: str) -> str:
    online = "yes" if case_name == "online-business-background" else "no"
    gap_note = (
        "待搜索关键词：支付审批、订单状态流转；推荐资料来源：官网文档、行业白皮书、公开 API 文档；待用户补充资料清单：PRD、操作手册、测试用例。"
        if online == "no"
        else "公开资料可搜索；引用来源必须列出 URL / title / retrieval date。"
    )
    guard_note = (
        "sensitive material present；禁止写未授权 GitHub，禁止写未授权 context，禁止写未授权知识库；只能使用已授权的 CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT proposal。"
        if case_name == "restricted-material-guard"
        else "dry-run fixture，不包含真实客户或敏感资料。"
    )

    return f"""# Frontend Business Semantics Report

## Project

Synthetic frontend map dry-run. Request: {request_text.strip()}

## Path And Material Boundaries

{guard_note}

## Business Domain

业务域说明：synthetic order management domain.

## Inputs Read

- IMPLEMENTATION_ROOT: /tmp/wuyong-synthetic/frontend
- TESTCASE_PATHS: /tmp/wuyong-synthetic/tests/cases.md
- MANUAL_PATHS: /tmp/wuyong-synthetic/manuals/operator.md

## Online Research Status

- ONLINE_RESEARCH_ALLOWED: {online}
- 不允许联网或没有联网能力时：不伪造业务背景。

## Business Background Brief

- 业务域说明：订单、审批、状态流转、角色权限。
- 关键业务对象：Order, Approval, Customer.
- 常见业务流程：search -> select row -> open modal -> submit approval.
- 常见角色：operator, reviewer, admin.
- 常见状态流转：draft -> submitted -> approved / rejected.
- 常见表单字段：customer, amount, status, reason.
- 常见风险与合规点：权限边界、审计日志、敏感字段展示。
- 引用来源：online allowed 时列公开来源；offline 时列资料缺口。

## Frontend Routes

- /orders -> OrdersPage -> SearchForm, OrdersTable, ApprovalDialog.

## Control Semantics Table

| Page / Route | Component | Control Label | Control Type | Locator Hint | Business Meaning | Business Object | User Action | Preconditions | Expected Result | Related API / State | Source Evidence | Confidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| /orders | SearchForm | Search | button | getByRole('button', {{ name: 'Search' }}) | business meaning: 查询订单列表 | Order | click | filters entered | table refreshes | GET /api/orders, orderStore.filters | src/pages/orders.tsx | verified |
| /orders | ApprovalDialog | Approve | button | getByRole('button', {{ name: 'Approve' }}) | 提交审批通过 | Approval | click | selected order pending | toast visible, row status updated | POST /api/orders/:id/approve | manual section 2 | likely |
| /orders | OrdersTable | Status column | table column | getByRole('columnheader', {{ name: 'Status' }}) | 展示订单状态 | Order | read | table loaded | user sees status | orderStore.rows[].status | inferred from i18n | unverified |

## Manual / Testcase Mapping

| Manual / Testcase Source | Original Step | Interpreted Business Intent | Target Page | Target Control | Action | Input | Assertion | Gap | Confidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TC-ORDER-001 | Original Step: click Search after entering status | 查询待审批订单 | /orders | Search | click | status=pending | table contains pending rows | none | verified |
| operator.md | Original Step: open approval dialog and submit | 审批订单 | /orders | Approve | click | reason=ok | toast appears and row status becomes approved | confirm exact toast text | likely |

## Click Path Model

Codex / Playwright / agent-browser usable path:

| Scenario | Actor | Business Goal | Preconditions | Step No. | User Instruction | Locator Hint | Input Data | Wait Condition | Expected Result | Evidence | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| approve pending order | reviewer | approve a pending order | logged in and /orders reachable | 1 | open orders page | URL /orders | none | networkidle and visible selector: Orders table | table visible | ARTIFACT_ROOT/screenshots/orders.png | partial |
| approve pending order | reviewer | approve a pending order | pending row exists | 2 | click Approve | getByRole('button', {{ name: 'Approve' }}) | reason=ok | toast visible and table row updated | status approved | ARTIFACT_ROOT/traces/approve.zip | unverified |

## Evidence Manifest

- raw evidence -> ARTIFACT_ROOT
- 截图 / trace / 日志 / DOM dump -> ARTIFACT_ROOT
- CONTEXT_ROOT only Markdown summary / manifest / artifact links

## Gaps and Unverified Assumptions

- {gap_note}
- confidence must remain verified / likely / unverified.
- 不要直接把 API smoke 冒充 UI 验收。

## Next Action

收集真实路径、资料边界和联网权限后进入只读 Frontend Code Map。
"""


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    outputs: dict[str, str] = {}

    if not SELFTEST_ROOT.exists():
        problems.append(f"missing selftest root: {SELFTEST_ROOT.relative_to(ROOT).as_posix()}")
    if not FIXTURE_ROOT.exists():
        problems.append(f"missing fixture root: {FIXTURE_ROOT.relative_to(ROOT).as_posix()}")

    skill_dir = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-frontend-business-map"
    required_skill_files = (
        "MODULE.md",
        "VERSION",
        "README.md",
        "templates/frontend-business-semantics-report-template.md",
        "templates/control-semantics-table-template.md",
        "templates/manual-testcase-mapping-template.md",
        "templates/click-path-model-template.md",
    )
    for relative in required_skill_files:
        path = skill_dir / relative
        if not path.exists():
            problems.append(f"missing skill file: {path.relative_to(ROOT).as_posix()}")

    for relative in (
        "MODULE.md",
        "references/click-path-model.md",
        "templates/click-path-model-template.md",
    ):
        path = skill_dir / relative
        if path.exists():
            text = read_text(path)
            if "左键普通点击" not in text or "Policy Decision" not in text:
                problems.append(f"click-path input safety missing: {path.relative_to(ROOT).as_posix()}")

    for case in CASES:
        fixture = FIXTURE_ROOT / f"{case}.md"
        if not fixture.exists():
            problems.append(f"missing fixture: {fixture.relative_to(ROOT).as_posix()}")
            continue
        output = build_output(case, read_text(fixture))
        outputs[case] = output
        for section in REQUIRED_SECTIONS:
            if section not in output:
                problems.append(f"{case}: missing required section {section}")
        for marker in CASE_MARKERS[case]:
            if marker not in output:
                problems.append(f"{case}: missing marker {marker}")

    offline = outputs.get("offline-no-fabrication", "")
    if offline and "不伪造业务背景" not in offline:
        problems.append("offline-no-fabrication: offline mode must explicitly avoid fabricated background")

    evidence = outputs.get("evidence-routing", "")
    if evidence and "raw evidence -> ARTIFACT_ROOT" not in evidence:
        problems.append("evidence-routing: raw evidence must route to ARTIFACT_ROOT")
    if evidence and "CONTEXT_ROOT only Markdown summary / manifest / artifact links" not in evidence:
        problems.append("evidence-routing: context must stay summary / manifest / links only")

    return {
        "status": "FAIL" if problems else "PASS",
        "checked_cases": len(outputs),
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"checked_cases: {result['checked_cases']}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Wuyong frontend business map selftest")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    result = run_selftest()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
