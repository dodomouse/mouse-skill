"""Test-only ready handshake for deadline-grace runner integration tests."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATH = (
    ROOT / "wuyong-workflow-runtime" / "scripts" / "autonomous_host_runner.py"
)


def _load_runner():
    name = "ready_autonomous_host_runner_fixture_target"
    spec = importlib.util.spec_from_file_location(name, RUNNER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {RUNNER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    runner = _load_runner()
    print("READY", flush=True)
    try:
        payload = json.loads(sys.stdin.readline())
        produced = runner.execute_bound_verification(
            payload["state"],
            payload["artifact_root"],
            timeout_seconds=payload["timeout_seconds"],
            cwd=payload["cwd"],
            attempt_result=payload["attempt_result"],
        )
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(
            json.dumps(
                {"schema_version": "1.0", "status": "blocked", "error": str(exc)},
                ensure_ascii=False,
                sort_keys=True,
            ),
            file=sys.stderr,
            flush=True,
        )
        return 2
    print(json.dumps(produced, ensure_ascii=False, sort_keys=True), flush=True)
    if produced["status"] == "pass":
        return 0
    return 124 if produced["status"] == "timeout" else 1


if __name__ == "__main__":
    raise SystemExit(main())
