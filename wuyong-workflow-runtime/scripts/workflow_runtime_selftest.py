#!/usr/bin/env python3
from __future__ import annotations

import json
import importlib.util
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "wuyong-workflow-runtime"


def run(label: str, args: list[str]) -> dict[str, object]:
    completed = subprocess.run(
        args,
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(
            f"{label} failed ({completed.returncode})\n"
            f"stdout:\n{completed.stdout}\n"
            f"stderr:\n{completed.stderr}"
        )
    return {
        "label": label,
        "returncode": completed.returncode,
        "stdout_tail": completed.stdout.strip().splitlines()[-1:] or [],
        "stderr_tail": completed.stderr.strip().splitlines()[-1:] or [],
    }


def require_files() -> list[str]:
    required = [
        SKILL / "SKILL.md",
        SKILL / "VERSION",
        SKILL / "skill.capability.json",
        SKILL / "scripts" / "autonomous_host_runner.py",
        SKILL / "scripts" / "workflow_orchestrator.py",
        SKILL / "scripts" / "workflow_wizard_bridge.py",
        SKILL / "selftests" / "test_host_runner_contracts.py",
        SKILL / "templates" / "workflow-runtime-contract.json",
        SKILL / "templates" / "workflow-control-decision.schema.json",
        SKILL / "templates" / "autonomous-loop-state.schema.json",
        ROOT / "wuyong-task-wizard" / "internal-runtime" / "foundation" / "assets" / "runtime" / "foundationctl.py",
        ROOT / "wuyong-task-wizard" / "internal-runtime" / "execution-adapter" / "scripts" / "executor.py",
        ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "secure_control_file.py",
    ]
    missing = [str(path.relative_to(ROOT)) for path in required if not path.is_file()]
    if missing:
        raise AssertionError(f"missing workflow runtime files: {missing}")
    return [str(path.relative_to(ROOT)).replace("\\", "/") for path in required]


def main() -> int:
    required = require_files()
    schema_projection = (
        run(
            "workflow runtime schema projections",
            [sys.executable, "-m", "unittest", "wuyong-workflow-runtime/selftests/test_runtime_schema_projection.py"],
        )
        if importlib.util.find_spec("jsonschema") is not None
        else {
            "label": "workflow runtime schema projections",
            "returncode": 0,
            "status": "SKIP",
            "reason": "optional dependency jsonschema unavailable",
            "stdout_tail": [],
            "stderr_tail": [],
        }
    )
    commands = [
        run(
            "workflow admission contracts",
            [sys.executable, "-m", "unittest", "wuyong-workflow-runtime/selftests/test_workflow_admission_contracts.py"],
        ),
        run(
            "workflow orchestrator contract",
            [sys.executable, "wuyong-workflow-runtime/scripts/workflow_orchestrator_contract_selftest.py"],
        ),
        schema_projection,
        run(
            "bounded recovery deterministic runtime",
            [sys.executable, "test/test_autonomous_loop_runtime.py"],
        ),
        run(
            "bounded recovery bridge",
            [sys.executable, "test/test_autonomous_workflow_bridge.py"],
        ),
        run(
            "bounded recovery Host runner contracts",
            [
                sys.executable,
                "-m",
                "unittest",
                "wuyong-workflow-runtime/selftests/test_host_runner_contracts.py",
            ],
        ),
        run(
            "host adapter assignment protocol",
            [sys.executable, "-m", "unittest", "wuyong-workflow-runtime/selftests/test_foundation_assignment_protocol.py"],
        ),
    ]
    if sys.platform == "win32":
        optional_skips = ["bounded-recovery-posix-executable-path-contract"]
    elif sys.platform in {"linux", "darwin"}:
        optional_skips = [
            "bounded-recovery-windows-executable-path-contract",
            "host-runner-windows-fixed-taskkill-path-contract",
        ]
    else:
        raise RuntimeError(f"unsupported Workflow Runtime selftest platform: {sys.platform}")
    print(
        json.dumps(
            {
                "status": "PASS",
                "required_file_count": len(required),
                "checks": commands,
                "platform": sys.platform,
                "coverage_complete": False,
                "required_checks_complete": True,
                "skipped_checks": optional_skips,
                "diagnostic_warnings": [
                    f"optional platform check not run on {sys.platform}: {item}"
                    for item in optional_skips
                ],
                "coverage": {
                    "complete": False,
                    "required": {"complete": True, "skipped": []},
                    "optional": {"complete": False, "skipped": optional_skips},
                },
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    print(
        json.dumps(
            {
                "status": "PASS",
                "coverage_complete": False,
                "required_checks_complete": True,
                "skipped_checks": optional_skips,
                "coverage": {
                    "complete": False,
                    "required": {"complete": True, "skipped": []},
                    "optional": {"complete": False, "skipped": optional_skips},
                },
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
