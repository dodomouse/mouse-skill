#!/usr/bin/env python3
"""Run the SafeNet-protected healthcheck with its fixed repository extension.

The protected ``run_all_checks.py`` remains the only check orchestrator.  This
bootstrap performs a fail-closed plan comparison, installs the bounded static
extension, and then calls the protected runner's existing ``main`` function.
"""

from __future__ import annotations

from pathlib import Path
import sys

import protected_healthcheck_plan
import run_all_checks


ROOT = Path(__file__).resolve().parent.parent
INFRASTRUCTURE_ERROR = 2


def load_effective_runner():
    """Load one protected runner instance after installing the bounded effective plan."""

    required_checks, projections, _reports = protected_healthcheck_plan.load_and_assert_current_plan(
        ROOT,
        run_all_checks,
    )
    protected_healthcheck_plan.install_effective_protected_plan(
        run_all_checks,
        required_checks,
        projections,
        source_root=ROOT,
    )
    return run_all_checks


def main() -> int:
    try:
        runner = load_effective_runner()
        runner.configure_output_streams()
        return int(runner.main())
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        print(f"protected healthcheck plan blocked: {exc}", file=sys.stderr)
        return INFRASTRUCTURE_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
