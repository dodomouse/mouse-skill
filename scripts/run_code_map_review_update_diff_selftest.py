#!/usr/bin/env python3
"""Selftest draft for code-map graph review/update/diff/freshness helpers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PROJECT_SCAN_PLAN = ROOT / "wuyong-code-map" / "scripts" / "project_scan_plan.py"
STATIC_GRAPH_BUILDER = ROOT / "wuyong-code-map" / "scripts" / "static_graph_builder.py"
CODE_MAP = ROOT / "wuyong-code-map" / "scripts" / "code_map.py"
CODE_MAP_UPDATE = ROOT / "wuyong-code-map" / "scripts" / "code_map_update.py"
CODE_MAP_FRESHNESS_GATE = ROOT / "wuyong-code-map" / "scripts" / "code_map_freshness_gate.py"
DIFF_OVERLAY = ROOT / "wuyong-code-map" / "scripts" / "diff_overlay.py"
GRAPH_REVIEW = ROOT / "wuyong-code-map" / "scripts" / "graph_review.py"
SYNTHETIC_PROJECT = ROOT / "wuyong-code-map" / "selftests" / "fixtures" / "synthetic-project"


def run_cmd(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(args, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def run_json(args: list[str]) -> dict[str, Any]:
    completed = run_cmd(args)
    stdout = decode(completed.stdout)
    stderr = decode(completed.stderr)
    if completed.returncode != 0:
        raise AssertionError(f"command failed ({completed.returncode}): {' '.join(args)}\nstdout={stdout}\nstderr={stderr}")
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON output: {' '.join(args)}\nstdout={stdout}") from exc
    if not isinstance(data, dict):
        raise AssertionError(f"JSON output must be object: {' '.join(args)}")
    return data


def write_auth(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                '项目: "synthetic-project"',
                f'项目根目录: "{SYNTHETIC_PROJECT.as_posix()}"',
                '授权级别: "read_only_authorized"',
                "允许读取路径:",
                f"  - {SYNTHETIC_PROJECT.as_posix()}",
                "禁止触碰路径: []",
                "排除路径:",
                "  - node_modules",
                "  - dist",
                "  - build",
                "  - target",
                "  - .git",
                "  - .venv",
                "  - __pycache__",
                "允许写入代码地图: false",
                '代码地图输出目录: ".code-map"',
                '证据输出目录: ""',
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def assert_all_overlay_candidates_unverified(overlay: dict[str, Any]) -> None:
    candidates = overlay.get("overlay_candidates", [])
    assert_true(bool(candidates), "diff overlay should produce at least one candidate")
    for item in candidates:
        assert_true(item.get("candidate_only") is True, f"overlay candidate must be candidate_only: {item}")
        assert_true(item.get("confidence") == "未验证", f"overlay candidate must remain 未验证: {item}")
        assert_true(item.get("review_blocking_allowed") is False, f"overlay candidate cannot allow blocking review: {item}")
        assert_true(bool(item.get("evidence_id")), f"overlay candidate must include evidence_id: {item}")


def write_ai_update(path: Path) -> None:
    update = {
        "证据": [
            {
                "编号": "证据:ai-update:billing",
                "类型": "AI 推断",
                "来源": "selftest synthetic AI-only update",
                "摘要": "AI-only guessed external billing call candidate.",
            }
        ],
        "节点": [
            {
                "编号": "外部系统:Billing",
                "类型": "外部系统",
                "名称": "Billing",
                "路径或定位符": "synthetic://billing",
                "属性": {"source": "ai-only"},
                "置信度": "已验证",
                "证据编号": "证据:ai-update:billing",
            }
        ],
        "边": [
            {
                "编号": "边:JobExecutionService.execute->Billing",
                "起点节点": "服务方法:JobExecutionService.execute",
                "终点节点": "外部系统:Billing",
                "类型": "调用外部系统",
                "属性": {"source": "ai-only"},
                "置信度": "已验证",
                "证据编号": "证据:ai-update:billing",
            }
        ],
    }
    path.write_text(json.dumps(update, ensure_ascii=False, indent=2), encoding="utf-8")


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    try:
        for path in (PROJECT_SCAN_PLAN, STATIC_GRAPH_BUILDER, CODE_MAP, CODE_MAP_UPDATE, CODE_MAP_FRESHNESS_GATE, DIFF_OVERLAY, GRAPH_REVIEW, SYNTHETIC_PROJECT):
            if not path.exists():
                raise AssertionError(f"missing required path: {path}")

        with tempfile.TemporaryDirectory(prefix="wuyong-code-map-review-") as tmp:
            tmp_path = Path(tmp)
            auth_path = tmp_path / "授权.yaml"
            scan_plan_path = tmp_path / "scan-plan.json"
            graph_path = tmp_path / "code-map.json"
            stale_graph_path = tmp_path / "code-map-stale.json"
            update_path = tmp_path / "ai-update.json"
            updated_graph_path = tmp_path / "code-map-updated.json"
            overlay_path = tmp_path / "diff-overlay.json"
            freshness_path = tmp_path / "freshness.json"
            write_auth(auth_path)

            scan_plan = run_json(
                [
                    sys.executable,
                    str(PROJECT_SCAN_PLAN),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--authorization",
                    str(auth_path),
                    "--format",
                    "json",
                ]
            )
            scan_plan_path.write_text(json.dumps(scan_plan, ensure_ascii=False, indent=2), encoding="utf-8")

            graph = run_json(
                [
                    sys.executable,
                    str(STATIC_GRAPH_BUILDER),
                    "--scan-plan-json",
                    str(scan_plan_path),
                    "--out-json",
                    str(graph_path),
                    "--format",
                    "json",
                ]
            )
            assert_true(graph.get("元数据", {}).get("verification_state") == "candidate_only", "static graph metadata must remain candidate_only")
            for item in graph.get("节点", []) + graph.get("边", []):
                assert_true(item.get("置信度") == "未验证", f"static graph item must remain 未验证: {item}")

            graph["元数据"]["source_commit"] = "old-commit"
            stale_graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")

            query = run_json(
                [
                    sys.executable,
                    str(CODE_MAP),
                    "query-node",
                    "--input",
                    str(stale_graph_path),
                    "--id",
                    "服务方法:JobExecutionService.execute",
                    "--format",
                    "json",
                ]
            )
            assert_true(query.get("review_safety", {}).get("blocking_review_allowed") is False, "query safety must not allow blocking review")

            write_ai_update(update_path)
            update_result = run_json(
                [
                    sys.executable,
                    str(CODE_MAP_UPDATE),
                    "--base-json",
                    str(stale_graph_path),
                    "--update-json",
                    str(update_path),
                    "--out-json",
                    str(updated_graph_path),
                    "--omit-graph",
                    "--format",
                    "json",
                ]
            )
            assert_true(update_result.get("status") == "pass", f"update should pass: {update_result}")
            assert_true(bool(update_result.get("downgraded_verified_items")), "AI-only update must downgrade verified claims")
            updated_graph = json.loads(updated_graph_path.read_text(encoding="utf-8"))
            for item in updated_graph.get("节点", []) + updated_graph.get("边", []):
                if item.get("证据编号") == "证据:ai-update:billing":
                    assert_true(item.get("置信度") == "未验证", f"AI-only item must remain 未验证: {item}")

            overlay = run_json(
                [
                    sys.executable,
                    str(DIFF_OVERLAY),
                    "--code-map-json",
                    str(updated_graph_path),
                    "--changed-symbol",
                    "JobExecutionService.execute",
                    "--format",
                    "json",
                ]
            )
            overlay_path.write_text(json.dumps(overlay, ensure_ascii=False, indent=2), encoding="utf-8")
            assert_true(overlay.get("candidate_only") is True, "diff overlay must be candidate_only")
            assert_true(overlay.get("review_blocking_allowed") is False, "diff overlay must not allow blocking review")
            assert_all_overlay_candidates_unverified(overlay)

            freshness = run_json(
                [
                    sys.executable,
                    str(CODE_MAP_FRESHNESS_GATE),
                    "--code-map-json",
                    str(updated_graph_path),
                    "--current-commit",
                    "new-commit",
                    "--format",
                    "json",
                ]
            )
            freshness_path.write_text(json.dumps(freshness, ensure_ascii=False, indent=2), encoding="utf-8")
            assert_true(freshness.get("freshness_status") == "stale", f"freshness should be stale: {freshness}")
            assert_true(freshness.get("freshness_allows_blocking_review") is False, "stale graph cannot allow blocking review")

            review = run_json(
                [
                    sys.executable,
                    str(GRAPH_REVIEW),
                    "--code-map-json",
                    str(updated_graph_path),
                    "--diff-overlay-json",
                    str(overlay_path),
                    "--freshness-json",
                    str(freshness_path),
                    "--changed-node",
                    "服务方法:JobExecutionService.execute",
                    "--depth",
                    "3",
                    "--format",
                    "json",
                ]
            )
            decision = review.get("review_decision", {})
            assert_true(decision.get("blocking_level_review_allowed") is False, f"review must not allow blocking: {decision}")
            assert_true(decision.get("confirmed_allowed") is False, f"review must not allow confirmed: {decision}")
            assert_true(decision.get("advisory_verdict") != "CONFIRMED", f"stale graph must not produce CONFIRMED: {decision}")
            assert_true(any("stale" in json.dumps(gap, ensure_ascii=False) for gap in review.get("gaps", [])), f"review gaps must mention stale: {review.get('gaps')}")
            for finding in review.get("findings", []):
                assert_true(bool(finding.get("evidence_id")), f"important finding must include evidence_id: {finding}")
                assert_true(finding.get("blocking_allowed") is False, f"finding must not allow blocking: {finding}")

            if (SYNTHETIC_PROJECT / ".code-map").exists():
                raise AssertionError("selftest must not write synthetic-project/.code-map")
    except AssertionError as exc:
        problems.append(str(exc))
    return {"status": "fail" if problems else "pass", "problems": problems}


def main() -> int:
    result = run_selftest()
    if result["status"] == "pass":
        print("PASS code-map review/update/diff selftest")
        return 0
    print("FAIL code-map review/update/diff selftest")
    for problem in result["problems"]:
        print(f"- {problem}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
