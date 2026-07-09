#!/usr/bin/env python3
"""Selftest for wuyong-task-context shared-memory helper."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "shared_memory_tool.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_tool(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="shared-memory-") as tmp:
        task_root = Path(tmp) / "task-context"
        shared = task_root / "shared-memory"

        init = run_tool("init", "--task-context-root", str(task_root))
        assert_true(init.returncode == 0, f"init failed: {init.stderr}")
        for name in [
            "README.md",
            "index.jsonl",
            "context-items.jsonl",
            "evidence-links.jsonl",
            "agent-findings.jsonl",
            "recall-requests.jsonl",
            "compression-events.jsonl",
            "dedupe-index.json",
            "hot.md",
            "warm.md",
            "cold-manifest.json",
        ]:
            assert_true((shared / name).exists(), f"{name} was not created")
        cases.append("init-creates-layout")

        item = {
            "item_id": "ctx-001",
            "task_id": "123456",
            "run_id": "run-1",
            "agent_id": "agent-a",
            "source_type": "tool",
            "content_type": "terminal_output",
            "risk_level": "low",
            "summary": "npm install completed with no vulnerabilities",
            "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/npm.txt"}],
            "artifact_link": "ARTIFACT_ROOT/run-1/npm.txt",
            "source_reference": "ARTIFACT_ROOT/run-1/npm.txt",
            "created_at": "2026-06-15T00:00:00Z",
            "hash": "hash-001",
            "dedupe_key": "npm-install",
            "recall_policy": "HOT",
            "raw_payload": "this raw payload must not be written",
        }
        added = run_tool("add-item", "--task-context-root", str(task_root), "--item-json", json.dumps(item))
        assert_true(added.returncode == 0, f"add-item failed: {added.stderr}")
        add_result = json.loads(added.stdout)
        assert_true(add_result["status"] == "added", "item was not added")
        items = read_jsonl(shared / "context-items.jsonl")
        assert_true(len(items) == 1, "context item count mismatch")
        assert_true("raw_payload" not in json.dumps(items, ensure_ascii=False), "raw payload was written")
        cases.append("add-item-writes-context-item")

        duplicate = {**item, "agent_id": "agent-b", "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/npm-2.txt"}]}
        deduped = run_tool("add-item", "--task-context-root", str(task_root), "--item-json", json.dumps(duplicate))
        assert_true(deduped.returncode == 0, f"dedupe failed: {deduped.stderr}")
        dedupe_result = json.loads(deduped.stdout)
        assert_true(dedupe_result["status"] == "deduped", "duplicate item was not deduped")
        items = read_jsonl(shared / "context-items.jsonl")
        assert_true(len(items) == 1, "duplicate item was appended")
        assert_true(len(items[0]["evidence_refs"]) == 2, "dedupe did not merge evidence refs")
        dedupe_index = json.loads((shared / "dedupe-index.json").read_text(encoding="utf-8"))
        assert_true(dedupe_index["npm-install"] == "ctx-001", "dedupe index missing")
        cases.append("dedupe-key-merges-evidence")

        finding = {
            "finding_id": "finding-001",
            "task_id": "123456",
            "run_id": "run-1",
            "agent_id": "agent-b",
            "dedupe_key": "npm-install",
            "summary": "agent-b reused npm install context",
            "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/npm.txt"}],
            "conflict": "",
            "raw_output": "must not be written",
        }
        finding_result = run_tool("add-finding", "--task-context-root", str(task_root), "--finding-json", json.dumps(finding))
        assert_true(finding_result.returncode == 0, f"add-finding failed: {finding_result.stderr}")
        finding_records = read_jsonl(shared / "agent-findings.jsonl")
        assert_true(finding_records[-1]["context_item_id"] == "ctx-001", "finding was not linked to context item")
        assert_true("raw_output" not in json.dumps(finding_records, ensure_ascii=False), "finding raw output was written")
        cases.append("agent-finding-linked")

        recall = {
            "request_id": "recall-001",
            "task_id": "123456",
            "run_id": "run-1",
            "agent_id": "agent-c",
            "item_id": "ctx-001",
            "reason": "need exact install warning",
            "artifact_link": "ARTIFACT_ROOT/run-1/npm.txt",
        }
        recall_result = run_tool("add-recall-request", "--task-context-root", str(task_root), "--request-json", json.dumps(recall))
        assert_true(recall_result.returncode == 0, f"add-recall-request failed: {recall_result.stderr}")
        assert_true(len(read_jsonl(shared / "recall-requests.jsonl")) == 1, "recall request missing")
        cases.append("recall-request-written")

        hot = run_tool("build-hot", "--task-context-root", str(task_root))
        assert_true(hot.returncode == 0, f"build-hot failed: {hot.stderr}")
        hot_text = (shared / "hot.md").read_text(encoding="utf-8")
        assert_true("npm install completed" in hot_text, "hot.md summary missing")
        assert_true("raw payload" not in hot_text, "hot.md contains raw payload")
        assert_true((shared / "warm.md").exists(), "warm.md missing")
        cases.append("hot-warm-built")

        cold = run_tool("build-cold-manifest", "--task-context-root", str(task_root))
        assert_true(cold.returncode == 0, f"build-cold-manifest failed: {cold.stderr}")
        manifest = json.loads((shared / "cold-manifest.json").read_text(encoding="utf-8"))
        assert_true(manifest["item_count"] == 1, "cold manifest count mismatch")
        assert_true("summary" not in manifest["items"][0], "cold manifest should not include item summary")
        assert_true("raw payload" not in json.dumps(manifest, ensure_ascii=False), "cold manifest contains raw payload")
        cases.append("cold-manifest-index-only")

        list_hot = run_tool("list-hot", "--task-context-root", str(task_root))
        assert_true(list_hot.returncode == 0, "list-hot failed")
        assert_true("Shared Memory Hot Context" in list_hot.stdout, "list-hot output missing")
        cases.append("list-hot-reads-hot-md")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
