#!/usr/bin/env python3
"""Smoke test task-wizard activation parser availability."""

from __future__ import annotations

import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PARSER = ROOT / "wuyong-task-wizard" / "scripts" / "parse_task_wizard_activation.py"


def main() -> int:
    spec = importlib.util.spec_from_file_location("parse_task_wizard_activation", PARSER)
    if spec is None or spec.loader is None:
        print("FAIL activation-parser-selftest")
        print("- parser module cannot be loaded")
        return 1
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "main"):
        print("FAIL activation-parser-selftest")
        print("- parser module missing main")
        return 1
    print("PASS activation-parser-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
