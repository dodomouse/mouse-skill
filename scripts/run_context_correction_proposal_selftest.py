#!/usr/bin/env python3
"""Selftest for context correction proposal helper."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-correction-memory" / "scripts" / "context_correction_proposal.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_tool(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def run_selftest() -> dict:
    cases: list[str] = []
    agents = ROOT / "AGENTS.md"
    skill = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-correction-memory" / "MODULE.md"
    agents_before = sha(agents)
    skill_before = sha(skill)

    with tempfile.TemporaryDirectory(prefix="context-correction-") as tmp:
        task_root = Path(tmp) / "task-context"
        record = run_tool(
            "record",
            "--task-context-root",
            str(task_root),
            "--case",
            "这个不能压缩",
            "--message",
            "用户指出：这个不能压缩，必须召回原文。",
            "--task-id",
            "123456",
            "--run-id",
            "run-1",
            "--agent-id",
            "agent-a",
            "--artifact-link",
            "ARTIFACT_ROOT/run-1/raw.txt",
            "--source-reference",
            "ARTIFACT_ROOT/run-1/raw.txt",
            "--related-skill",
            "wuyong-context-budgeter",
        )
        assert_true(record.returncode == 0, f"record failed: {record.stderr}")
        payload = json.loads(record.stdout)
        assert_true(payload["status"] == "proposal-written", "proposal was not written")
        assert_true(payload["direct_agents_md_write"] is False, "AGENTS.md write should be false")
        assert_true(payload["direct_skill_md_write"] is False, "SKILL.md write should be false")
        path = Path(payload["path"])
        text = path.read_text(encoding="utf-8")
        assert_true("是否建议写入项目 AGENTS.md: proposal-only" in text, "AGENTS proposal suggestion missing")
        assert_true("是否建议新增 CompressionRule: true" in text, "CompressionRule suggestion missing")
        assert_true("requires user confirmation" in text, "confirmation requirement missing")
        cases.append("cannot-compress-proposal-written")

        assert_true(sha(agents) == agents_before, "AGENTS.md was modified")
        assert_true(sha(skill) == skill_before, "SKILL.md was modified")
        cases.append("no-direct-agents-or-skill-write")

        summary = run_tool("summary", "--task-context-root", str(task_root))
        assert_true(summary.returncode == 0, f"summary failed: {summary.stderr}")
        summary_payload = json.loads(summary.stdout)
        assert_true(summary_payload["proposal_count"] == 1, "closeout summary proposal count mismatch")
        assert_true("proposal-only" in summary_payload["closeout_note"], "closeout note missing")
        cases.append("closeout-summary-readable")

        feature = run_tool(
            "record",
            "--task-context-root",
            str(task_root),
            "--case",
            "duplicate_agent_reads",
            "--message",
            "子 Agent 重复读同一批文件，需要 shared-memory 去重。",
            "--kind",
            "feature",
        )
        assert_true(feature.returncode == 0, "feature proposal failed")
        feature_payload = json.loads(feature.stdout)
        assert_true(feature_payload["path"].endswith("feature-requests.md"), "feature proposal target mismatch")
        feature_text = Path(feature_payload["path"]).read_text(encoding="utf-8")
        assert_true("是否建议调整 context-budgeter 策略: true" in feature_text, "budgeter suggestion missing")
        cases.append("feature-proposal-written")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
