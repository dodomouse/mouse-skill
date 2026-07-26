#!/usr/bin/env python3
"""Source-repository CLI wrapper for Runtime Foundation Verification Gate."""

from __future__ import annotations

from pathlib import Path
import sys


RUNTIME_DIR = (
    Path(__file__).resolve().parents[1]
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-runtime-foundation"
    / "assets"
    / "runtime"
)
sys.path.insert(0, str(RUNTIME_DIR))

import trusted_command_runner as trusted_runner  # noqa: E402

sys.modules.setdefault("wuyong_trusted_command_runner", trusted_runner)
from verification_gate_runtime import (  # noqa: E402
    COMMAND_EVIDENCE_SOURCE,
    FINAL_STATUSES,
    REJECTED_EVIDENCE_SOURCES,
    evaluate_verification_gate,
    main,
)


if __name__ == "__main__":
    raise SystemExit(main())
