#!/usr/bin/env python3
"""Functional selftest for Wuyong self-improving memory."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-correction-memory" / "scripts" / "tool.py"


def run_tool(memory_root: Path, *args: str) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8:replace"
    env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [sys.executable, str(TOOL), "--memory-root", str(memory_root), *args],
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"tool failed: {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON from {' '.join(args)}: {result.stdout}") from exc


def write_warm_memory(memory_root: Path) -> None:
    project = memory_root / "projects" / "aiskill.md"
    project.parent.mkdir(parents=True, exist_ok=True)
    project.write_text(
        "# aiskill Project Memory\n\n"
        "- 修改 repo-managed skill 后必须同步 VERSION、wuyong-skill-versions.md 和 skill-map.md。\n",
        encoding="utf-8",
    )
    domain = memory_root / "domains" / "codex.md"
    domain.parent.mkdir(parents=True, exist_ok=True)
    domain.write_text(
        "# Codex Domain Memory\n\n"
        "- 恢复任务默认只加载 HOT 与匹配 WARM，不加载 COLD archive。\n",
        encoding="utf-8",
    )


def assert_secret_not_present(memory_root: Path, secret_markers: tuple[str, ...]) -> None:
    joined = "\n".join(path.read_text(encoding="utf-8") for path in memory_root.rglob("*.md"))
    for marker in secret_markers:
        assert marker not in joined, marker
    assert "[REDACTED]" in joined or "[REDACTED_TOKEN]" in joined


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    evidence: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="self-improving-") as tmp:
        memory_root = Path(tmp) / "self-improving"
        try:
            initialized = run_tool(memory_root, "init")
            assert initialized["status"] == "initialized"
            write_warm_memory(memory_root)
            run_id = "run-self-improving-test"

            corr1 = run_tool(
                memory_root,
                "log-correction",
                "--summary",
                "不要在未确认 root 时写长期记忆。",
                "--details",
                "用户明确纠正：应该先走 proposal-first。",
                "--suggested-action",
                "涉及 memory/docs 写入时先生成 proposal 并等待编号确认。",
                "--area",
                "safety-boundary",
                "--priority",
                "high",
                "--scope",
                "project",
                "--project",
                "aiskill",
                "--task-type",
                "skill-maintenance",
                "--skill-route",
                "wuyong-correction-memory",
                "--skill-issue",
                "yes",
                "--affected-skill",
                "wuyong-correction-memory",
                "--proposed-aiskill-update",
                "补强 correction capture，使其在发现 skill 本身问题时输出 Aiskill Update Suggestion。",
                "--selftest-gap",
                "缺少 skill defect assessment 与 aiskill update suggestion 覆盖。",
                "--tags",
                "memory,safety",
                "--pattern-key",
                "memory.write.confirmation",
                "--run-id",
                run_id,
            )
            assert corr1["status"] == "logged"
            assert corr1["aiskill_update_suggestion"]["status"] == "recommended"
            assert corr1["aiskill_update_suggestion"]["related_skill"] == "wuyong-correction-memory"
            assert corr1["aiskill_update_suggestion"]["selftest_update_needed"] == "yes"

            corr2 = run_tool(
                memory_root,
                "log-correction",
                "--summary",
                "不要在未确认 root 时写长期记忆。",
                "--details",
                "重复 correction 应该增加 recurrence。",
                "--suggested-action",
                "生成项目级规则候选。",
                "--area",
                "safety-boundary",
                "--priority",
                "high",
                "--scope",
                "project",
                "--project",
                "aiskill",
                "--pattern-key",
                "memory.write.confirmation",
                "--run-id",
                run_id,
            )
            assert corr2["status"] == "duplicate-updated"
            assert corr2["recurrence_count"] == 2
            assert any(item["target"] == "project memory" for item in corr2["promotion_suggestions"])
            assert corr2["aiskill_update_suggestion"]["status"] == "recommended"

            err = run_tool(
                memory_root,
                "log-error",
                "--command",
                "npm install -g @openai/codex",
                "--exit-code",
                "190",
                "--area",
                "environment",
                "--status",
                "unresolved",
                "--symptom",
                "ENOTEMPTY rename failed.",
                "--context",
                "macOS npm global install password=do-not-store Authorization: Bearer ghp_should_not_store_1234567890",
                "--diagnosis",
                "目标目录残留导致 rename 失败。",
                "--suggested-fix",
                "清理残留目录后重试。",
                "--output",
                "token=abc123 password=hunter2 mysql://user:secret@localhost:3306/db",
                "--project",
                "aiskill",
                "--run-id",
                run_id,
            )
            assert err["status"] == "logged"

            feat = run_tool(
                memory_root,
                "log-feature",
                "--request",
                "希望 task wizard 启动时自动读取历史纠错。",
                "--rationale",
                "避免长任务中重复踩坑。",
                "--suggested-implementation",
                "preflight 加载 HOT + 项目 WARM + unresolved errors。",
                "--area",
                "task-wizard",
                "--project",
                "aiskill",
                "--run-id",
                run_id,
            )
            assert feat["status"] == "logged"

            refl = run_tool(
                memory_root,
                "log-reflection",
                "--task",
                "补强 self-improving memory",
                "--result",
                "completed",
                "--area",
                "codex-skill",
                "--what-happened",
                "实现了记录、preflight 和 postflight。",
                "--what-went-wrong",
                "需要避免一次加载全部历史。",
                "--what-should-be-reused",
                "HOT/WARM/COLD 分层和 proposal-first。",
                "--promotion-candidate",
                "重复 correction 进入项目级候选。",
                "--follow-up",
                "保持自测覆盖脱敏。",
                "--project",
                "aiskill",
                "--run-id",
                run_id,
            )
            assert refl["status"] == "logged"

            preflight = run_tool(memory_root, "preflight", "--project", "aiskill", "--domain", "codex")
            assert preflight["status"] == "loaded"
            assert preflight["hot_memory"]["rules"] >= 0
            assert preflight["project_memory"]["rules"] >= 1
            assert preflight["domain_memory"]["rules"] >= 1
            assert preflight["recent_corrections"]
            assert preflight["unresolved_errors"]
            assert preflight["cold_loaded"] is False

            postflight = run_tool(memory_root, "postflight", "--run-id", run_id)
            assert postflight["status"] == "postflight-ready"
            assert postflight["new_learnings"]["corrections"] == 1
            assert postflight["new_learnings"]["errors"] == 1
            assert postflight["new_learnings"]["feature_requests"] == 1
            assert postflight["new_learnings"]["reflections"] == 1
            assert postflight["promotion_candidates"]

            sanitized = run_tool(
                memory_root,
                "sanitize",
                "--text",
                "Authorization: Bearer ghp_should_not_store_1234567890 mysql://user:secret@host/db",
            )
            assert "ghp_should_not_store" not in sanitized["text"]
            assert "secret@host" not in sanitized["text"]
            assert_secret_not_present(
                memory_root,
                (
                    "hunter2",
                    "abc123",
                    "secret@localhost",
                    "ghp_should_not_store",
                    "do-not-store",
                ),
            )
            corrections_text = (memory_root / "corrections.md").read_text(encoding="utf-8")
            assert "### Skill Defect Assessment" in corrections_text
            assert "### Aiskill Update Suggestion" in corrections_text
            evidence = {
                "memory_root": str(memory_root),
                "preflight_summary": preflight["summary"],
                "postflight_counts": postflight["new_learnings"],
            }
        except Exception as exc:  # noqa: BLE001 - deterministic selftest boundary.
            problems.append(f"{type(exc).__name__}: {exc}")
    return {
        "status": "FAIL" if problems else "PASS",
        "checked_scenarios": [
            "record correction",
            "skill defect assessment",
            "aiskill update suggestion",
            "record command error",
            "record feature request",
            "record task reflection",
            "duplicate correction promotion suggestion",
            "preflight HOT + project WARM",
            "postflight new learnings",
            "secret redaction",
        ],
        "problems": problems,
        "evidence": evidence,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run self-improving memory functional selftest.")
    parser.add_argument("--result-json", help="Optional path to write the selftest result JSON.")
    args = parser.parse_args()
    result = run_selftest()
    if args.result_json:
        result_path = Path(args.result_json).expanduser()
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
