#!/usr/bin/env python3
"""Thin deployed entry for the canonical Verification Gate implementation."""

import importlib.util
from pathlib import Path
import sys


_CORE_NAME = "wuyong_verification_gate_core"
_CORE_PATH = Path(__file__).resolve().with_name("verification_gate_core.py")
core = sys.modules.get(_CORE_NAME)
if core is not None and Path(getattr(core, "__file__", "")).resolve() != _CORE_PATH:
    raise RuntimeError("Verification Gate core module is bound to another runtime")
if core is None:
    spec = importlib.util.spec_from_file_location(_CORE_NAME, _CORE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load Verification Gate core: {_CORE_PATH}")
    core = importlib.util.module_from_spec(spec)
    sys.modules[_CORE_NAME] = core
    runtime_path = str(_CORE_PATH.parent)
    inserted_runtime_path = runtime_path not in sys.path
    if inserted_runtime_path:
        sys.path.insert(0, runtime_path)
    try:
        spec.loader.exec_module(core)
    except BaseException:
        sys.modules.pop(_CORE_NAME, None)
        raise
    finally:
        if inserted_runtime_path:
            sys.path.remove(runtime_path)

evaluate_verification_gate = core.evaluate_verification_gate
_evaluate_verification_gate_for_scope_completion = (
    core._evaluate_verification_gate_for_scope_completion
)
_consume_trusted_scope_completion_gate_result = (
    core._consume_trusted_scope_completion_gate_result
)
evaluate_independent_review = core.evaluate_independent_review
COMMAND_EVIDENCE_SOURCE = core.COMMAND_EVIDENCE_SOURCE
FINAL_STATUSES = core.FINAL_STATUSES
REJECTED_EVIDENCE_SOURCES = core.REJECTED_EVIDENCE_SOURCES
TrustedIndependentReviewReceipt = core.TrustedIndependentReviewReceipt
create_trusted_independent_review_receipt = (
    core.create_trusted_independent_review_receipt
)
verification_context_receipt = core.verification_context_receipt
validate_verification_context_receipt = core.validate_verification_context_receipt
verification_criterion_receipt = core.verification_criterion_receipt
verification_result_receipt = core.verification_result_receipt
validate_verification_result_receipt = core.validate_verification_result_receipt
main = core.main
scope_guard = core.scope_guard
trusted_runner = core.trusted_runner

__all__ = [
    "evaluate_verification_gate",
    "evaluate_independent_review",
    "COMMAND_EVIDENCE_SOURCE",
    "FINAL_STATUSES",
    "REJECTED_EVIDENCE_SOURCES",
    "TrustedIndependentReviewReceipt",
    "create_trusted_independent_review_receipt",
    "verification_context_receipt",
    "validate_verification_context_receipt",
    "verification_criterion_receipt",
    "verification_result_receipt",
    "validate_verification_result_receipt",
    "main",
    "scope_guard",
    "trusted_runner",
]


if __name__ == "__main__":
    raise SystemExit(main())
