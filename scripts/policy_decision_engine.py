#!/usr/bin/env python3
"""Compatibility CLI for the canonical internal Policy Enforcer engine."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


ENGINE = (
    Path(__file__).resolve().parents[1]
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-policy-enforcer"
    / "scripts"
    / "policy_engine.py"
)
SPEC = importlib.util.spec_from_file_location("wuyong_policy_engine", ENGINE)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load canonical Policy Enforcer: {ENGINE}")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

evaluate_policy_decision = MODULE.evaluate_policy_decision
evaluate_trusted_policy_decision = MODULE.evaluate_trusted_policy_decision
AuthorizationContext = MODULE.AuthorizationContext
main = MODULE.main


if __name__ == "__main__":
    raise SystemExit(main())
