"""Deployable Verification Gate facade bound to the colocated trusted runner."""

from __future__ import annotations

import sys

import trusted_command_runner as trusted_runner


sys.modules.setdefault("wuyong_trusted_command_runner", trusted_runner)
from verification_gate_core import (  # noqa: E402
    COMMAND_EVIDENCE_SOURCE,
    FINAL_STATUSES,
    REJECTED_EVIDENCE_SOURCES,
    evaluate_verification_gate,
    main,
    scope_guard,
)


__all__ = [
    "COMMAND_EVIDENCE_SOURCE",
    "FINAL_STATUSES",
    "REJECTED_EVIDENCE_SOURCES",
    "evaluate_verification_gate",
    "main",
    "scope_guard",
    "trusted_runner",
]
