#!/usr/bin/env python3
"""Compatibility wrapper for the current real-parallel evidence gate."""

from habit_gate import BLOCKED_ACTIONS_WHEN_UNSATISFIED  # exported compatibility constant
from run_habit_agent_pool_continuity_selftest import main

assert BLOCKED_ACTIONS_WHEN_UNSATISFIED


if __name__ == "__main__":
    raise SystemExit(main())
