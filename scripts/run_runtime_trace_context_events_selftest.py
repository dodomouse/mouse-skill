#!/usr/bin/env python3
"""Selftest for runtime-trace context event metadata."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-runtime-trace" / "scripts" / "tool.py"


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


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="runtime-trace-context-") as tmp:
        root = Path(tmp)
        trace = root / "trace.json"
        init = run_tool("init", "--trace", str(trace), "--global-task-no", "123456", "--run-id", "run-1")
        assert_true(init.returncode == 0, f"init failed: {init.stdout} {init.stderr}")
        cases.append("trace-init")

        event_path = root / "event.json"
        event_path.write_text(
            json.dumps(
                {
                    "kind": "context_event",
                    "task_id": "123456",
                    "run_id": "run-1",
                    "agent_id": "agent-a",
                    "item_id": "ctx-001",
                    "event_type": "context_indexed_without_compression",
                    "content_type": "diff_patch",
                    "risk_level": "high",
                    "source_reference": "git diff -- app.py",
                    "artifact_link": "ARTIFACT_ROOT/run-1/diff.patch",
                    "reason": "diff cannot be summarized",
                    "timestamp": "2026-06-15T00:00:00Z",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        append = run_tool("append-event", "--trace", str(trace), "--event", str(event_path))
        assert_true(append.returncode == 0, f"context append failed: {append.stdout} {append.stderr}")
        data = json.loads(trace.read_text(encoding="utf-8"))
        assert_true(len(data["context_events"]) == 1, "context event not appended")
        assert_true(data["context_events"][0]["event_type"] == "context_indexed_without_compression", "event type mismatch")
        validate = run_tool("validate", "--trace", str(trace))
        assert_true(validate.returncode == 0, f"trace validation failed: {validate.stdout} {validate.stderr}")
        cases.append("context-event-metadata-only")

        bad_event = root / "bad-event.json"
        bad_event.write_text(
            json.dumps(
                {
                    "kind": "context_event",
                    "task_id": "123456",
                    "run_id": "run-1",
                    "agent_id": "agent-a",
                    "item_id": "ctx-002",
                    "event_type": "context_compressed",
                    "content_type": "terminal_output",
                    "risk_level": "low",
                    "source_reference": "ARTIFACT_ROOT/run-1/raw.txt",
                    "artifact_link": "ARTIFACT_ROOT/run-1/raw.txt",
                    "reason": "demo",
                    "timestamp": "2026-06-15T00:00:00Z",
                    "raw_payload": "SHOULD-NOT-LEAK",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        rejected = run_tool("append-event", "--trace", str(trace), "--event", str(bad_event))
        assert_true(rejected.returncode != 0, "raw payload context event should be rejected")
        cases.append("raw-payload-rejected")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
