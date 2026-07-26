#!/usr/bin/env python3
"""Repository entrypoint for the Wizard Scope Lock self-test."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SELFTEST = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "scope-lock"
    / "selftest.py"
)


def load_selftest() -> Any:
    sys.path.insert(0, str(SELFTEST.parent))
    spec = importlib.util.spec_from_file_location("wizard_scope_lock_selftest", SELFTEST)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {SELFTEST}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == "__main__":
    raise SystemExit(load_selftest().main())
