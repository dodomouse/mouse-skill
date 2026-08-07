#!/usr/bin/env python3
"""Compatibility constants consumed by the no-touch CodexMgr runtime.

The retired Habit cleanup evaluator and CLI are intentionally not preserved.
This module exposes only the stable status vocabulary required by the external
CodexMgr database validator until that no-touch consumer migrates ownership.
"""

from __future__ import annotations


STATUS_VALUES = {"satisfied", "partial", "blocked", "not_needed"}

__all__ = ["STATUS_VALUES"]
