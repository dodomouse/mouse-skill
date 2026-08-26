#!/usr/bin/env python3
"""Exercise Verification from an isolated copied runtime without Host receipts."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE_RUNTIME = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
)


def _init_repository(root: Path) -> None:
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "deployed@example.invalid"],
        cwd=root,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Deployed Verification"],
        cwd=root,
        check=True,
    )
    (root / "test_deployed.py").write_text(
        "print('DEPLOYED VERIFIED')\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(
        ["git", "commit", "-m", "baseline"],
        cwd=root,
        check=True,
        capture_output=True,
    )


def check_deployed_copy(source_runtime: Path, root: Path) -> list[str]:
    problems: list[str] = []
    deployed_root = root / "deployed"
    deployed = (
        deployed_root
        / "wuyong-task-wizard"
        / "internal-runtime"
        / "foundation"
        / "assets"
        / "runtime"
    )
    deployed.parent.mkdir(parents=True)
    shutil.copytree(source_runtime, deployed)
    shutil.copytree(
        ROOT
        / "wuyong-task-wizard"
        / "internal-modules"
        / "wuyong-verification-gate",
        deployed_root
        / "wuyong-task-wizard"
        / "internal-modules"
        / "wuyong-verification-gate",
    )
    repository = root / "repository"
    repository.mkdir()
    _init_repository(repository)
    contract = root / "contract.json"
    contract.write_text(
        json.dumps(
            {
                "primary_goal": "verify a deployed runtime",
                "acceptance_criteria": [
                    {
                        "id": "A1",
                        "criterion": "deployed command succeeds",
                        "status": "pass",
                    }
                ],
                "commands": [
                    {
                        "id": "deployed",
                        "argv": [
                            sys.executable,
                            str(repository / "test_deployed.py"),
                        ],
                        "evidence_id": "deployed-output",
                        "oracle": {"type": "exit_code"},
                    }
                ],
                "claimed_changed_files": [],
                "allowed_paths": [str(repository)],
            }
        ),
        encoding="utf-8",
    )
    driver = (
        "import json,sys; from pathlib import Path; "
        "sys.path.insert(0, sys.argv[1]); import verification_runtime as v; "
        "print(json.dumps(v.run_and_evaluate(Path(sys.argv[2]), "
        "Path(sys.argv[3]), Path(sys.argv[3]))))"
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-c",
            driver,
            str(deployed),
            str(contract),
            str(repository),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        timeout=60,
    )
    if completed.returncode != 0:
        problems.append(f"deployed runtime failed: {completed.stderr.strip()}")
        return problems
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError:
        problems.append("deployed runtime did not emit JSON")
        return problems
    if result.get("completion_decision") != "pass":
        problems.append(f"deployed runtime did not PASS: {result}")
    if result.get("independent_review", {}).get("status") != "not_required":
        problems.append("deployed runtime projected an unexpected review state")
    if result.get("command_results", [{}])[0].get("oracle_type") != "exit_code":
        problems.append("deployed runtime did not use exit_code oracle")
    return problems


def main() -> int:
    with tempfile.TemporaryDirectory() as temporary:
        problems = check_deployed_copy(SOURCE_RUNTIME, Path(temporary))
    if problems:
        print(json.dumps({"status": "FAIL", "problems": problems}, sort_keys=True))
        return 1
    print(json.dumps({"status": "PASS", "cases": 1}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
