#!/usr/bin/env python3
"""Selftest for context-budgeter context load plan."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SHARED_TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "shared_memory_tool.py"
PLAN_TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-context-budgeter" / "scripts" / "context_load_plan.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_command(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def add_item(task_root: Path, item: dict) -> None:
    result = run_command([
        str(SHARED_TOOL),
        "add-item",
        "--task-context-root",
        str(task_root),
        "--item-json",
        json.dumps(item),
    ])
    assert_true(result.returncode == 0, f"add item failed: {result.stderr}")


def load_plan(task_root: Path, profile: str) -> dict:
    result = run_command([
        str(PLAN_TOOL),
        "--task-context-root",
        str(task_root),
        "--profile",
        profile,
        "--format",
        "json",
    ])
    assert_true(result.returncode == 0, f"context load plan failed: {result.stderr}")
    return json.loads(result.stdout)


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="context-budgeter-") as tmp:
        task_root = Path(tmp) / "task-context"
        init = run_command([str(SHARED_TOOL), "init", "--task-context-root", str(task_root)])
        assert_true(init.returncode == 0, f"shared init failed: {init.stderr}")

        add_item(
            task_root,
            {
                "item_id": "hot-001",
                "task_id": "123456",
                "run_id": "run-1",
                "agent_id": "main",
                "source_type": "summary",
                "content_type": "agent_report",
                "risk_level": "low",
                "summary": "Coordinator report for current slice.",
                "evidence_refs": [{"source_reference": "CONTEXT_ROOT/report.md"}],
                "artifact_link": "ARTIFACT_ROOT/run-1/report.txt",
                "source_reference": "CONTEXT_ROOT/report.md",
                "hash": "hash-hot",
                "dedupe_key": "hot-report",
                "recall_policy": "HOT",
            },
        )
        add_item(
            task_root,
            {
                "item_id": "warm-001",
                "task_id": "123456",
                "run_id": "run-1",
                "agent_id": "agent-a",
                "source_type": "search",
                "content_type": "grep_result",
                "risk_level": "medium",
                "summary": "Search hits for changed modules.",
                "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/grep.txt"}],
                "artifact_link": "ARTIFACT_ROOT/run-1/grep.txt",
                "source_reference": "ARTIFACT_ROOT/run-1/grep.txt",
                "hash": "hash-warm",
                "dedupe_key": "warm-grep",
                "recall_policy": "WARM",
            },
        )
        add_item(
            task_root,
            {
                "item_id": "diff-001",
                "task_id": "123456",
                "run_id": "run-1",
                "agent_id": "agent-b",
                "source_type": "diff",
                "content_type": "diff_patch",
                "risk_level": "high",
                "summary": "Diff index only.",
                "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/diff.patch"}],
                "artifact_link": "ARTIFACT_ROOT/run-1/diff.patch",
                "source_reference": "git diff -- app.py",
                "hash": "hash-diff",
                "dedupe_key": "diff",
                "recall_policy": "COLD",
            },
        )
        add_item(
            task_root,
            {
                "item_id": "project_ref-001",
                "task_id": "123456",
                "run_id": "run-1",
                "agent_id": "agent-c",
                "source_type": "business-chain",
                "content_type": "project_specific_business_chain",
                "risk_level": "critical",
                "summary": "project-specific chain index only.",
                "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/project_ref.txt"}],
                "artifact_link": "ARTIFACT_ROOT/run-1/project_ref.txt",
                "source_reference": "ARTIFACT_ROOT/run-1/project_ref.txt",
                "hash": "hash-project_ref",
                "dedupe_key": "project_ref",
                "recall_policy": "COLD",
            },
        )
        build_hot = run_command([str(SHARED_TOOL), "build-hot", "--task-context-root", str(task_root)])
        assert_true(build_hot.returncode == 0, f"build hot failed: {build_hot.stderr}")
        build_cold = run_command([str(SHARED_TOOL), "build-cold-manifest", "--task-context-root", str(task_root)])
        assert_true(build_cold.returncode == 0, f"build cold failed: {build_cold.stderr}")

        default_plan = load_plan(task_root, "default")
        assert_true(default_plan["hot_loaded"] == ["shared-memory/hot.md"], "default resume should load only hot")
        assert_true(default_plan["warm_loaded"] == [], "default profile should not load warm.md by default")
        assert_true(default_plan["cold_index_only"] == ["shared-memory/cold-manifest.json"], "cold manifest not indexed")
        cases.append("resume-loads-hot-and-cold-index")

        codereview_plan = load_plan(task_root, "codereview")
        assert_true(codereview_plan["warm_loaded"] == ["shared-memory/warm.md"], "codereview should load matching warm context")
        forbidden_ids = {item["item_id"] for item in codereview_plan["forbidden_summary_items"]}
        assert_true("diff-001" in forbidden_ids, "diff item not marked forbidden summary")
        recall_ids = {item["item_id"] for item in codereview_plan["recall_required_before_final"]}
        assert_true("diff-001" in recall_ids, "codereview diff should force raw recall")
        cases.append("codereview-forces-diff-recall")

        project_ref_plan = load_plan(task_root, "project-ref-analysis")
        project_ref_recall = {item["item_id"] for item in project_ref_plan["recall_required_before_final"]}
        assert_true("project_ref-001" in project_ref_recall, "project_ref business chain should force raw recall")
        cases.append("project_ref-business-chain-forces-recall")

        retired_fiction = run_command([
            str(PLAN_TOOL),
            "--task-context-root",
            str(task_root),
            "--profile",
            "novel-writing",
            "--format",
            "json",
        ])
        assert_true(retired_fiction.returncode != 0, "retired fiction profile must not load")
        assert_true("profile not found" in retired_fiction.stderr or "not found" in retired_fiction.stderr, "retired fiction profile failure should be explicit")
        cases.append("retired-fiction-profile-blocked")

        markdown = run_command([
            str(PLAN_TOOL),
            "--task-context-root",
            str(task_root),
            "--profile",
            "codereview",
            "--format",
            "markdown",
        ])
        assert_true(markdown.returncode == 0, "markdown plan failed")
        assert_true("# Context Load Plan" in markdown.stdout, "markdown header missing")
        assert_true("* forbidden_summary_items:" in markdown.stdout, "markdown forbidden section missing")
        assert_true("* recall_required_before_final:" in markdown.stdout, "markdown recall section missing")
        cases.append("markdown-contract")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
