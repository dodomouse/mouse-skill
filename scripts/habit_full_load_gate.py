#!/usr/bin/env python3
"""Deprecated Full Load compatibility shim.

The fixed-count Full Load protocol was removed.  This module remains only so
older callers can transition without turning a missing host observer into an
execution blocker.
"""

from __future__ import annotations

from typing import Any


ENFORCED_PHASES: set[str] = set()


def validate_full_load_gate(
    concurrency_plan: dict[str, Any],
    provenance_validation: dict[str, Any],
    pool_validation: dict[str, Any],
    task_phase: str,
    concurrency_inputs: dict[str, Any],
) -> dict[str, Any]:
    """Return a non-blocking legacy result with single-agent fallback."""

    del concurrency_plan
    del provenance_validation
    del pool_validation
    del task_phase
    del concurrency_inputs
    return {
        "full_load_gate_status": "legacy_compat_deprecated",
        "full_load_gate_ok": True,
        "full_load_gate_applicable": False,
        "full_load_gate_reason": (
            "fixed-count Full Load enforcement was removed; continue with "
            "single_agent_fallback when real delegation is unavailable"
        ),
        "full_load_fallback": "single_agent_fallback",
        "full_load_blocks_non_refill_work": False,
        "full_load_allowed_actions": [],
    }
