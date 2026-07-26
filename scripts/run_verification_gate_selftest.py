#!/usr/bin/env python3
"""Self-test the live trusted-runner Verification Gate boundary."""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import mock

from verification_gate import (
    FINAL_STATUSES,
    evaluate_verification_gate,
    trusted_runner,
)


COMMAND_ID = "verification-command"
EVIDENCE_ID = "verification-command-output"


def payload_skeleton(root: Path) -> dict:
    return {
        "acceptance_criteria": [
            {
                "id": "criterion-1",
                "criterion": "real verification command passes",
                "status": "pass",
                "command_ids": [COMMAND_ID],
                "evidence_ids": [EVIDENCE_ID],
            }
        ],
        "command_results": [],
        "evidence": [],
        "changed_files": [str(root / "src" / "feature.py")],
        "allowed_paths": [str(root)],
    }


def execute_payload(
    root: Path,
    script: str,
    *,
    payload: dict | None = None,
) -> tuple[dict, dict[str, object]]:
    root.mkdir(parents=True, exist_ok=True)
    candidate = deepcopy(payload) if payload is not None else payload_skeleton(root)
    run = trusted_runner.run_trusted_command(
        verification_context_sha256_value=(
            trusted_runner.verification_context_sha256(candidate)
        ),
        command_id=COMMAND_ID,
        command=[sys.executable, "-c", script],
        cwd=root,
        evidence_root=root / "runner-evidence",
        evidence_id=EVIDENCE_ID,
        timeout_seconds=10,
    )
    candidate["command_results"] = [run.command_result]
    candidate["evidence"] = [run.evidence]
    return candidate, {COMMAND_ID: run.capability}


def decision(
    payload: dict,
    capabilities: dict[str, object] | None = None,
) -> str:
    return evaluate_verification_gate(
        payload,
        trusted_capabilities=capabilities,
    )["completion_decision"]


def main() -> int:
    problems: list[str] = []
    if FINAL_STATUSES != {
        "pass",
        "partial",
        "blocked",
        "unverified",
        "waived_by_user",
    }:
        problems.append("final status vocabulary drifted")
    if hasattr(trusted_runner, "issue_trusted_command_receipt"):
        problems.append("public arbitrary-field issuer must not exist")
    if hasattr(trusted_runner, "AUTHORITY_KEY_ENV"):
        problems.append("environment-selected authority key must not exist")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        baseline, baseline_caps = execute_payload(root, "print('verified')")
        if decision(baseline, baseline_caps) != "pass":
            problems.append("a real zero-exit trusted runner execution must pass")

        if decision(baseline) != "unverified":
            problems.append("bare evaluate_verification_gate must never pass")

        cli = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("verification_gate.py")),
                "--payload-json",
                json.dumps(baseline),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if cli.returncode != 0:
            problems.append("Verification Gate JSON CLI failed to render a decision")
        else:
            cli_decision = json.loads(cli.stdout)["completion_decision"]
            if cli_decision != "unverified":
                problems.append("cross-process JSON CLI must require rerun")

        forged = deepcopy(baseline)
        forged["command_results"][0]["trusted_receipt"] = {
            "path": str(root / "attacker-receipt.json"),
            "sha256": "0" * 64,
        }
        with mock.patch.dict(
            os.environ,
            {
                "WUYONG_VERIFICATION_RECEIPT_AUTHORITY_KEY": (
                    "attacker-chosen-authority-key-material"
                )
            },
        ):
            if decision(forged) == "pass":
                problems.append(
                    "caller-selected env key plus fake serialized receipt must not pass"
                )

        failed, failed_caps = execute_payload(
            root / "failed",
            "import sys; print('failed'); sys.exit(7)",
        )
        if decision(failed, failed_caps) != "partial":
            problems.append("a real nonzero trusted runner execution must be partial")

        tampered_returncode = deepcopy(baseline)
        tampered_returncode["command_results"][0]["returncode"] = 0 if (
            baseline["command_results"][0]["returncode"] != 0
        ) else 1
        if decision(tampered_returncode, baseline_caps) != "blocked":
            problems.append("tampered returncode must be blocked")

        tampered_command = deepcopy(baseline)
        tampered_command["command_results"][0]["command"] = [
            sys.executable,
            "-c",
            "print('not executed')",
        ]
        if decision(tampered_command, baseline_caps) != "blocked":
            problems.append("tampered command must be blocked")

        replay = deepcopy(baseline)
        replay["acceptance_criteria"][0]["criterion"] = "different acceptance"
        if decision(replay, baseline_caps) != "blocked":
            problems.append("capability replay into another context must be blocked")

        evidence_path = Path(baseline["evidence"][0]["reference"])
        evidence_path.write_text("attacker changed output", encoding="utf-8")
        if decision(baseline, baseline_caps) != "blocked":
            problems.append("evidence modified after execution must be blocked")

        fresh, fresh_caps = execute_payload(root / "fresh", "print('fresh')")
        worker_report = deepcopy(fresh)
        worker_report["evidence"][0]["source_type"] = "worker_report"
        if decision(worker_report, fresh_caps) != "blocked":
            problems.append("worker report substitution must not pass")

        bool_returncode = deepcopy(fresh)
        bool_returncode["command_results"][0]["returncode"] = True
        if decision(bool_returncode, fresh_caps) != "blocked":
            problems.append("boolean returncode substitution must be blocked")

        waived = {
            "acceptance_criteria": [
                {
                    "id": "criterion-1",
                    "criterion": "user explicitly waived this scope",
                    "status": "waived_by_user",
                    "waiver": {
                        "scope": "visual review only",
                        "reason": "user accepted manual follow-up",
                        "authorized_by": "user",
                    },
                }
            ],
            "command_results": [],
            "evidence": [],
            "changed_files": [],
            "allowed_paths": [],
        }
        if decision(waived) != "waived_by_user":
            problems.append("a scoped explicit user waiver must remain waived_by_user")

        try:
            trusted_runner.run_trusted_command(
                verification_context_sha256_value=(
                    trusted_runner.verification_context_sha256(fresh)
                ),
                command_id=COMMAND_ID,
                command="print fake pass",  # type: ignore[arg-type]
                cwd=root,
                evidence_root=root / "invalid",
                evidence_id=EVIDENCE_ID,
            )
        except trusted_runner.TrustedRunnerError:
            pass
        else:
            problems.append("trusted runner must reject shell command strings")

    if problems:
        print("Verification Gate selftest: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Verification Gate selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
