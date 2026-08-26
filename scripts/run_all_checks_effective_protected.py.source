#!/usr/bin/env python3
"""Run the SafeNet-protected healthcheck with its fixed repository extension.

The protected ``run_all_checks.py`` remains the only check orchestrator.  This
bootstrap performs a fail-closed plan comparison, installs the bounded static
extension, and then calls the protected runner's existing ``main`` function.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import importlib.machinery
import importlib.util
import sys
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent
INFRASTRUCTURE_ERROR = 2
SYNC_SOURCE = ROOT / "scripts" / "sync_protected_healthcheck_runtime.py.source"


def load_runtime_sync():
    loader = importlib.machinery.SourceFileLoader(
        "protected_healthcheck_runtime_sync",
        str(SYNC_SOURCE),
    )
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise RuntimeError(f"cannot load protected healthcheck runtime sync: {SYNC_SOURCE}")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def load_effective_runner():
    """Load one protected runner instance after installing the bounded effective plan."""

    import protected_healthcheck_plan
    import run_all_checks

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


@contextmanager
def effective_runner_session() -> Iterator[object]:
    """Hold a shared runtime lock for readiness, plan loading, and execution."""

    runtime_sync = load_runtime_sync()
    with runtime_sync.protected_healthcheck_runtime_lock(ROOT, exclusive=False):
        runtime_sync.assert_runtime_ready(ROOT)
        yield load_effective_runner()


def main() -> int:
    try:
        with effective_runner_session() as runner:
            runner.configure_output_streams()
            return int(runner.main())
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        print(f"protected healthcheck plan blocked: {exc}", file=sys.stderr)
        return INFRASTRUCTURE_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
