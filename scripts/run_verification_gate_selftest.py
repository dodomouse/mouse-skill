#!/usr/bin/env python3
"""Self-test live verification execution, oracle, and capability boundaries."""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import mock

from verification_gate import FINAL_STATUSES, evaluate_verification_gate, trusted_runner
from verification_deployed_copy_check import (
    check_deployed_copy,
    check_live_trust_boundary,
)


COMMAND_ID = "verification-command"
EVIDENCE_ID = "verification-command-output"
FOUNDATIONCTL = (
    Path(__file__).resolve().parents[1]
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-runtime-foundation"
    / "assets"
    / "runtime"
    / "foundationctl.py"
)


def payload_skeleton(root: Path) -> dict:
    return {
        "acceptance_criteria": [
            {
                "id": "criterion-1",
                "criterion": "real verification command passes its oracle",
                "status": "pass",
                "command_ids": [COMMAND_ID],
                "evidence_ids": [EVIDENCE_ID],
            }
        ],
        "command_results": [],
        "evidence": [],
        "actual_changed_files": ["src/feature.py"],
        "claimed_changed_files": ["src/feature.py"],
        "actual_diff_source": "git_scope_session",
        "scope_session_id": "1" * 32,
        "scope_contract_sha256": "2" * 64,
        "task_diff_sha256": "3" * 64,
        "baseline_head_sha": "4" * 40,
        "repository_root": str(root),
        "allowed_paths": [str(root)],
        "expected_write_paths": ["src/feature.py"],
        "no_touch": [],
        "preexisting_dirty_files": [],
        "authorized_dirty_files": [],
        "change_scope_map": [
            {
                "file": "src/feature.py",
                "acceptance_id": "criterion-1",
                "reason": "requested_change",
                "authorization_source": "initial_scope_lock",
            }
        ],
    }


def execute_payload(
    root: Path,
    script: str,
    *,
    oracle: dict | None = None,
) -> tuple[dict, dict[str, object]]:
    root.mkdir(parents=True, exist_ok=True)
    candidate = payload_skeleton(root)
    run = trusted_runner.run_trusted_command(
        verification_context_sha256_value=trusted_runner.verification_context_sha256(candidate),
        command_id=COMMAND_ID,
        command=[sys.executable, "-c", script],
        cwd=root,
        evidence_root=root / "runner-evidence",
        evidence_id=EVIDENCE_ID,
        oracle=oracle,
        timeout_seconds=10,
    )
    candidate["command_results"] = [run.command_result]
    candidate["evidence"] = [run.evidence]
    return candidate, {COMMAND_ID: run.capability}


def decision(payload: dict, capabilities: dict[str, object] | None = None) -> str:
    return evaluate_verification_gate(
        payload, trusted_capabilities=capabilities
    )["completion_decision"]


def contract(root: Path, *, marker: str = "VERIFIED") -> dict:
    script_path = root / "verification_fixture.py"
    script_path.write_text(
        "import sys\nprint(sys.argv[1] if len(sys.argv) > 1 else 'VERIFIED')\n",
        encoding="utf-8",
    )
    return {
        "acceptance_criteria": [
            {
                "id": "criterion-1",
                "criterion": "production verification entry passes",
                "status": "pass",
                "command_ids": [COMMAND_ID],
                "evidence_ids": [EVIDENCE_ID],
            }
        ],
        "commands": [
            {
                "id": COMMAND_ID,
                "argv": [sys.executable, str(script_path), marker],
                "evidence_id": EVIDENCE_ID,
                "oracle": {"type": "output_contains", "all": [marker]},
                "timeout_seconds": 10,
            }
        ],
        "claimed_changed_files": [],
        "allowed_paths": [str(root)],
        "expected_write_paths": [],
        "no_touch": [],
        "authorized_dirty_files": [],
        "change_scope_map": [],
    }


def run_foundationctl(
    contract_path: Path,
    cwd: Path,
    evidence_root: Path | None = None,
    repository_root: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    argv = [
        sys.executable,
        str(FOUNDATIONCTL),
        "verification",
        "run-and-evaluate",
        "--contract",
        str(contract_path),
        "--repository-root",
        str(repository_root or cwd),
        "--cwd",
        str(cwd),
        "--format",
        "json",
    ]
    if evidence_root is not None:
        argv.extend(
            [
                "--artifact-root",
                str(evidence_root.parent),
                "--evidence-root",
                str(evidence_root),
            ]
        )
    return subprocess.run(argv, check=False, capture_output=True, text=True)


def main() -> int:
    problems: list[str] = []
    if FINAL_STATUSES != {
        "pass", "partial", "blocked", "unverified", "waived_by_user"
    }:
        problems.append("final status vocabulary drifted")
    if hasattr(trusted_runner, "issue_trusted_command_receipt"):
        problems.append("public arbitrary-field issuer must not exist")
    if hasattr(trusted_runner, "AUTHORITY_KEY_ENV"):
        problems.append("environment-selected authority key must not exist")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        baseline, baseline_caps = execute_payload(
            root,
            "print('VERIFIED')",
            oracle={"type": "output_contains", "all": ["VERIFIED"]},
        )
        if decision(baseline, baseline_caps) != "pass":
            problems.append("zero exit plus deterministic oracle pass must pass")
        required_scope_bindings = {
            "scope_session_id": ("scope_session_required", "A" * 32),
            "scope_contract_sha256": ("scope_contract_hash_required", "A" * 64),
            "task_diff_sha256": ("task_diff_fingerprint_required", "A" * 64),
            "baseline_head_sha": ("baseline_head_required", "A" * 40),
        }
        for field, (expected_reason, malformed_value) in (
            required_scope_bindings.items()
        ):
            for label, value in (("missing", ""), ("malformed", malformed_value)):
                invalid_binding = deepcopy(baseline)
                invalid_binding[field] = value
                invalid_result = evaluate_verification_gate(
                    invalid_binding,
                    trusted_capabilities=baseline_caps,
                )
                if (
                    invalid_result.get("completion_decision") != "blocked"
                    or invalid_result.get("reason") != expected_reason
                ):
                    problems.append(
                        f"write verification with {label} {field} must block "
                        f"with {expected_reason}"
                    )
        unmapped = deepcopy(baseline)
        unmapped["change_scope_map"] = []
        unmapped_result = evaluate_verification_gate(
            unmapped, trusted_capabilities=baseline_caps
        )
        if (
            unmapped_result.get("completion_decision") != "blocked"
            or unmapped_result.get("reason") != "unmapped_changed_files"
        ):
            problems.append("unmapped Changed File must block pass")
        command_result = baseline["command_results"][0]
        if command_result.get("output_captured") is not True:
            problems.append("complete output must be marked captured")
        if command_result.get("oracle_status") != "pass":
            problems.append("runner must record deterministic oracle pass")
        if "output_checked" in command_result:
            problems.append("false output_checked contract must be removed")

        no_oracle, no_oracle_caps = execute_payload(root / "no-oracle", "print('ok')")
        if decision(no_oracle, no_oracle_caps) != "unverified":
            problems.append("exit zero without an explicit oracle must be unverified")

        wrong_oracle, wrong_caps = execute_payload(
            root / "wrong-oracle",
            "print('WRONG')",
            oracle={"type": "output_contains", "all": ["EXPECTED"]},
        )
        if decision(wrong_oracle, wrong_caps) != "partial":
            problems.append("a failed output oracle must be partial")

        with mock.patch.object(trusted_runner, "MAX_OUTPUT_BYTES", 8):
            truncated, truncated_caps = execute_payload(
                root / "truncated",
                "print('VERIFIED-' * 8)",
                oracle={"type": "output_contains", "all": ["VERIFIED"]},
            )
        if decision(truncated, truncated_caps) != "unverified":
            problems.append("truncated output must never pass")
        truncated_evidence = Path(truncated["evidence"][0]["reference"])
        if truncated_evidence.stat().st_size > 8:
            problems.append(
                "bounded streaming capture must not retain bytes beyond its limit"
            )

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
        if cli.returncode != 0 or json.loads(cli.stdout)["completion_decision"] != "unverified":
            problems.append("cross-process JSON Gate CLI must require rerun")

        forged = deepcopy(baseline)
        forged["command_results"][0]["oracle_status"] = "fail"
        with mock.patch.dict(
            os.environ,
            {"WUYONG_VERIFICATION_RECEIPT_AUTHORITY_KEY": "attacker-key"},
        ):
            if decision(forged, baseline_caps) != "blocked":
                problems.append("tampered oracle status must be blocked")

        production_contract = root / "verification.json"
        production_contract.write_text(
            json.dumps(contract(root)), encoding="utf-8"
        )
        production = run_foundationctl(production_contract, root)
        if production.returncode != 0:
            problems.append(f"run-and-evaluate failed: {production.stderr}")
        else:
            result = json.loads(production.stdout)
            if result.get("completion_decision") != "pass":
                problems.append("production run-and-evaluate must obtain pass")
            if result.get("evidence_lifecycle") != "temporary-cleaned":
                problems.append("Direct verification must clean temporary evidence")
            for evidence in result.get("accepted_evidence", []):
                if evidence.get("reference") != "<temporary-evidence-cleaned>":
                    problems.append("cleaned evidence must not expose a stale path")

        missing_root = subprocess.run(
            [
                sys.executable,
                str(FOUNDATIONCTL),
                "verification",
                "run-and-evaluate",
                "--contract",
                str(production_contract),
                "--cwd",
                str(root),
                "--format",
                "json",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if (
            missing_root.returncode == 0
            or "--repository-root" not in missing_root.stderr
        ):
            problems.append("repository_root must be a mandatory host argument")

        persistent = root / "codex_artifact" / "persistent-evidence"
        retained = run_foundationctl(production_contract, root, persistent)
        if retained.returncode != 0:
            problems.append("persistent run-and-evaluate failed")
        else:
            retained_result = json.loads(retained.stdout)
            references = [
                Path(item["reference"])
                for item in retained_result.get("accepted_evidence", [])
            ]
            if (
                retained_result.get("evidence_lifecycle") != "retained"
                or not references
                or not all(path.is_file() for path in references)
            ):
                problems.append("explicit evidence root must retain verified evidence")

        injected = contract(root)
        injected["command_results"] = [{"returncode": 0, "oracle_status": "pass"}]
        injected_path = root / "injected.json"
        injected_path.write_text(json.dumps(injected), encoding="utf-8")
        injected_run = run_foundationctl(injected_path, root)
        if injected_run.returncode == 0:
            problems.append("caller-supplied results must be rejected")

        escaped = run_foundationctl(
            production_contract,
            root.parent,
            repository_root=root,
        )
        if (
            escaped.returncode == 0
            or json.loads(escaped.stdout).get("completion_decision") != "blocked"
        ):
            problems.append("cwd outside repository_root must be blocked")

        blocked_commands = {
            "shell": ["cmd", "/c", "echo", "VERIFIED"],
            "inline interpreter": [sys.executable, "-c", "print('VERIFIED')"],
            "git write": ["git", "commit", "-m", "not-authorized"],
            "publish": ["npm", "publish"],
            "production": ["kubectl", "apply", "-f", "deployment.yaml"],
            "credential": ["aws", "configure"],
            "system configuration": [
                "powershell",
                "-Command",
                "Set-Item x y",
            ],
            "npx meta execution": ["npx", "node", "-e", "print('x')"],
            "npm meta execution": [
                "npm",
                "exec",
                "--",
                "sh",
                "-c",
                "echo x",
            ],
            "cargo run": ["cargo", "run", "--bin", "dangerous"],
            "dotnet run": ["dotnet", "run"],
            "external executable": [
                str(root.parent / "npm.cmd"),
                "run",
                "verify",
            ],
            "cmake shell meta execution": [
                "cmake",
                "-E",
                "env",
                "sh",
                "-c",
                "echo x",
            ],
            "cmake destructive meta execution": [
                "cmake",
                "-E",
                "remove_directory",
                "build",
            ],
            "git external diff": ["git", "diff", "--ext-diff"],
            "git textconv": ["git", "diff", "--textconv"],
        }
        for label, argv in blocked_commands.items():
            blocked_contract = contract(root)
            blocked_contract["commands"][0]["argv"] = argv
            blocked_path = root / f"blocked-{label.replace(' ', '-')}.json"
            blocked_path.write_text(
                json.dumps(blocked_contract), encoding="utf-8"
            )
            blocked_run = run_foundationctl(blocked_path, root)
            blocked_result = json.loads(blocked_run.stdout)
            if (
                blocked_run.returncode == 0
                or blocked_result.get("completion_decision") != "blocked"
            ):
                problems.append(
                    f"{label} command must be blocked before execution"
                )

        outside_script = root.parent / "verification_outside.py"
        outside_script.write_text("print('VERIFIED')\n", encoding="utf-8")
        outside_contract = contract(root)
        outside_contract["commands"][0]["argv"] = [
            sys.executable,
            str(outside_script),
        ]
        outside_path = root / "outside-script.json"
        outside_path.write_text(json.dumps(outside_contract), encoding="utf-8")
        outside_run = run_foundationctl(outside_path, root)
        if json.loads(outside_run.stdout).get("completion_decision") != "blocked":
            problems.append("verification script outside repository_root must be blocked")

        problems.extend(
            check_live_trust_boundary(
                root,
                baseline,
                baseline_caps,
                execute_payload,
                decision,
            )
        )
        problems.extend(check_deployed_copy(FOUNDATIONCTL.parent, root))

    encoding_check = subprocess.run(
        [sys.executable, "scripts/verification_output_encoding_check.py"],
        cwd=FOUNDATIONCTL.parents[5],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if encoding_check.returncode != 0:
        problems.append(f"verification output encoding check failed: {encoding_check.stdout} {encoding_check.stderr}")

    if problems:
        print("Verification Gate selftest: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Verification Gate selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
