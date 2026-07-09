#!/usr/bin/env python3
"""Concurrent task number allocation selftest."""

from __future__ import annotations

import importlib.util
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TOOL_PATH = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "tool.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("wuyong_task_context_tool", TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load task context tool")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    problems: list[str] = []
    tool = load_tool()
    with tempfile.TemporaryDirectory(prefix="task-context-unique-id-") as tmp:
        root = Path(tmp) / "task-context"
        worker_count = 50
        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            task_nos = list(pool.map(lambda _: tool.allocate_task_no(root), range(worker_count)))
        if len(task_nos) != worker_count:
            problems.append(f"expected {worker_count} ids, got {len(task_nos)}")
        if len(set(task_nos)) != len(task_nos):
            problems.append(f"task numbers are not unique: {task_nos}")
        if any(not tool.TASK_NO_RE.match(task_no) for task_no in task_nos):
            problems.append("at least one task number is not six digits")
        missing_dirs = [task_no for task_no in task_nos if not (root / "tasks" / task_no).is_dir()]
        if missing_dirs:
            problems.append(f"allocated task dirs missing: {missing_dirs}")
        if (root / "registry" / "task-no.lock").exists():
            problems.append("task-no.lock was not released")
        if sorted(task_nos) != [f"{index:06d}" for index in range(1, worker_count + 1)]:
            problems.append(f"task numbers are not contiguous from 000001: {sorted(task_nos)}")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} task context unique id selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
