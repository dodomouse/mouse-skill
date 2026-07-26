#!/usr/bin/env python3
"""Validate the removed Supervisor control-plane compatibility boundary."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PROTOCOL_PATH = ROOT / "wuyong-task-wizard" / "supervisor" / "protocol.py"


def _load_protocol() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "wuyong_removed_supervisor_protocol",
        PROTOCOL_PATH,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("unable to load removed Supervisor protocol fixture")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _active_compatibility_result() -> dict[str, Any]:
    protocol = _load_protocol()
    config = SimpleNamespace(session_root=None, max_workers=0)
    return protocol.build_supervisor_gate(config, ROOT)


def main() -> int:
    wizard = (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    template = (
        ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md"
    ).read_text(encoding="utf-8")
    result = _active_compatibility_result()
    gate = result.get("supervisor_worker_gate") or {}
    console = result.get("supervisor_console_panel") or {}

    problems: list[str] = []
    for forbidden in ("Supervisor Mode Status", "Worker Cohort Status"):
        if forbidden in template:
            problems.append(
                f"{forbidden} must not be in the default wizard template"
            )
    for marker in (
        "无真实 Subagent 能力时默认降级为单 Agent 连续执行",
        "只有用户明确把真实并行设为硬前提时才阻断",
    ):
        if marker not in wizard:
            problems.append(f"wizard missing native fallback boundary: {marker}")
    if result.get("status") != "blocked-control-plane-removed":
        problems.append("-s compatibility must report blocked-control-plane-removed")
    if result.get("supervisor_requested") is not True:
        problems.append(
            "-s compatibility fixture must record supervisor_requested=true"
        )
    if gate.get("worker_launch_method") != "not-available":
        problems.append("removed control plane must not expose a worker launch method")
    if gate.get("manual_launch_required") is not False:
        problems.append("removed control plane must not request manual worker launch")
    if gate.get("top_like_console_command") or console.get(
        "top_like_console_command"
    ):
        problems.append("removed control plane must not expose broker console commands")
    if console.get("broker_status") != "removed":
        problems.append("removed control plane must report broker_status=removed")
    if "use ordinary slice-first task-wizard route" not in (
        gate.get("allowed_next_actions") or []
    ):
        problems.append("removed -s route must offer ordinary single-agent fallback")

    if problems:
        print("FAIL removed Supervisor contract selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS removed Supervisor contract selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
