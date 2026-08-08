#!/usr/bin/env python3
"""Focused regression tests for the conservative Verification Gate removal."""

from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile


WIZARD = Path(__file__).resolve().parents[3]
RUNTIME = (
    WIZARD
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
    / "verification_runtime.py"
)
TASK_SCOPE_REVIEW = Path(__file__).with_name("task_scope_review.py")
EXECUTION_SCHEMA = (
    WIZARD
    / "internal-runtime"
    / "verification"
    / "verification-execution-contract.schema.json"
)
EVIDENCE_SCHEMA = (
    WIZARD
    / "internal-runtime"
    / "verification"
    / "verification-evidence.schema.json"
)
TASK_SCOPE_FIXTURES = (
    Path(__file__).resolve().parents[1]
    / "selftests"
    / "fixtures"
    / "task-scope-review"
)


def load_module(name: str, path: Path):
    module_dir = path.parent
    if str(module_dir) not in sys.path:
        sys.path.insert(0, str(module_dir))
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def init_repository(root: Path) -> Path:
    repository = root / "repository"
    repository.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=repository, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "verification@example.invalid"],
        cwd=repository,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Verification Selftest"],
        cwd=repository,
        check=True,
    )
    (repository / "test_verify.py").write_text(
        "import sys\n"
        "mode = sys.argv[1]\n"
        "if mode == 'large': print('X' * 4096)\n"
        "elif mode == 'fail': raise SystemExit(7)\n"
        "else: print('VERIFIED')\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=repository, check=True)
    subprocess.run(
        ["git", "commit", "-m", "baseline"],
        cwd=repository,
        check=True,
        capture_output=True,
    )
    return repository


def contract(repository: Path, *, mode: str = "ok") -> dict:
    return {
        "primary_goal": "verify the current repository",
        "acceptance_criteria": [
            {
                "id": "A1",
                "criterion": "the project verification command succeeds",
                "status": "pass",
            }
        ],
        "commands": [
            {
                "id": "verify",
                "argv": [sys.executable, str(repository / "test_verify.py"), mode],
                "evidence_id": "verify-output",
                "oracle": {"type": "exit_code"},
                "timeout_seconds": 10,
            }
        ],
        "claimed_changed_files": [],
        "allowed_paths": [str(repository)],
        "no_touch": [],
    }


def run_contract(runtime, root: Path, repository: Path, payload: dict) -> dict:
    path = root / "contract.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return runtime.run_and_evaluate(path, repository, repository)


def main() -> int:
    runtime = load_module("wuyong_verification_conservative_gate_selftest", RUNTIME)
    task_scope = load_module("wuyong_task_scope_review_selftest", TASK_SCOPE_REVIEW)
    cases = 0
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        repository = init_repository(root)

        direct = run_contract(runtime, root, repository, contract(repository))
        assert direct["completion_decision"] == "pass", direct
        assert direct["command_results"][0]["oracle_type"] == "exit_code", direct
        assert direct["acceptance_matrix"][0]["command_ids"] == ["verify"], direct
        assert direct["acceptance_mapping_source"] == "post_execution_generated", direct
        cases += 1

        advisory_payload = contract(repository)
        advisory_payload["independent_review_recommended"] = True
        advisory = run_contract(runtime, root, repository, advisory_payload)
        assert advisory["completion_decision"] == "pass", advisory
        assert advisory["independent_review_advisory"] is True, advisory
        assert advisory["independent_review"]["status"] == (
            "self_review_fallback"
        ), advisory
        cases += 1

        mandatory_payload = deepcopy(advisory_payload)
        mandatory_payload["independent_review_mandatory"] = True
        mandatory = run_contract(runtime, root, repository, mandatory_payload)
        assert mandatory["completion_decision"] == "unverified", mandatory
        assert mandatory["reason"] == "user_required_independent_review_missing", mandatory
        cases += 1

        structured_payload = deepcopy(mandatory_payload)
        structured_payload["independent_review_evidence"] = {
            "status": "pass",
            "review_mode": "fresh_independent",
            "findings": [],
            "risk_note": "fresh reviewer inspected the final diff",
        }
        structured = run_contract(runtime, root, repository, structured_payload)
        assert structured["completion_decision"] == "pass", structured
        assert structured["independent_review"]["authority"] == (
            "structured_fresh_independent_review"
        ), structured
        cases += 1

        original_limit = runtime.trusted_command_runner.MAX_OUTPUT_BYTES
        runtime.trusted_command_runner.MAX_OUTPUT_BYTES = 64
        try:
            truncated = run_contract(
                runtime, root, repository, contract(repository, mode="large")
            )
        finally:
            runtime.trusted_command_runner.MAX_OUTPUT_BYTES = original_limit
        assert truncated["completion_decision"] == "pass", truncated
        assert truncated["command_results"][0]["output_truncated"] is True, truncated
        assert truncated["diagnostic_warnings"], truncated
        cases += 1

        failed = run_contract(runtime, root, repository, contract(repository, mode="fail"))
        assert failed["completion_decision"] == "partial", failed
        assert failed["command_results"][0]["returncode"] == 7, failed
        cases += 1

        snapshot_repository = init_repository(root / "snapshot-case")
        (snapshot_repository / "test_snapshot.py").write_text(
            "from pathlib import Path\n"
            "Path('snapshot.txt').write_text('updated\\n', encoding='utf-8')\n",
            encoding="utf-8",
        )
        subprocess.run(
            ["git", "add", "test_snapshot.py"], cwd=snapshot_repository, check=True
        )
        subprocess.run(
            ["git", "commit", "-m", "add snapshot verifier"],
            cwd=snapshot_repository,
            check=True,
            capture_output=True,
        )
        snapshot_payload = contract(snapshot_repository)
        snapshot_payload["commands"][0]["argv"] = [
            sys.executable,
            str(snapshot_repository / "test_snapshot.py"),
        ]
        snapshot_payload["allowed_paths"] = ["test_snapshot.py"]
        snapshot = run_contract(
            runtime, root / "snapshot-case", snapshot_repository, snapshot_payload
        )
        assert snapshot["completion_decision"] == "pass", snapshot
        assert snapshot.get("verification_scope_reconciliation", {}).get("status") == (
            "reconciled"
        ), snapshot
        assert snapshot["verification_scope_reconciliation"]["verification_passes"] == 2, snapshot
        assert "snapshot.txt" in snapshot["actual_changed_files"], snapshot
        assert snapshot["path_violations"] == [], snapshot
        snapshot_mapping = {
            item["file"]: item
            for item in snapshot.get("scope_audit", {}).get("change_scope_map") or []
        }
        assert snapshot_mapping["snapshot.txt"]["reason"] == "generated_or_tool_output", snapshot
        assert snapshot_mapping["snapshot.txt"]["rationale"], snapshot
        cases += 1

        suspicious_repository = init_repository(root / "suspicious-source-case")
        (suspicious_repository / "test_suspicious.py").write_text(
            "from pathlib import Path\n"
            "Path('snapshot_helper.py').write_text('UNRELATED = True\\n', encoding='utf-8')\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "test_suspicious.py"], cwd=suspicious_repository, check=True)
        subprocess.run(
            ["git", "commit", "-m", "add suspicious verifier"],
            cwd=suspicious_repository,
            check=True,
            capture_output=True,
        )
        suspicious_payload = contract(suspicious_repository)
        suspicious_payload["commands"][0]["argv"] = [
            sys.executable,
            str(suspicious_repository / "test_suspicious.py"),
        ]
        suspicious = run_contract(
            runtime,
            root / "suspicious-source-case",
            suspicious_repository,
            suspicious_payload,
        )
        assert suspicious["completion_decision"] == "blocked", suspicious
        assert suspicious["reason"] == "unrelated_change", suspicious
        cases += 1

        declared_source_map = runtime._posthoc_verification_scope_map(
            {"verification_generated_paths": ["app.py"]},
            {"actual_changed_files": []},
            {
                "status": "blocked",
                "reason": "unrelated_change",
                "actual_changed_files": ["app.py"],
                "blocked_files": ["app.py"],
                "no_touch_files": [],
                "excluded_files": [],
            },
            [],
        )
        assert declared_source_map is None, declared_source_map
        cases += 1

        unstable_repository = init_repository(root / "unstable-case")
        (unstable_repository / "test_unstable.py").write_text(
            "from pathlib import Path\n"
            "p = Path('snapshot.txt')\n"
            "value = int(p.read_text()) + 1 if p.exists() else 1\n"
            "p.write_text(str(value), encoding='utf-8')\n",
            encoding="utf-8",
        )
        subprocess.run(
            ["git", "add", "test_unstable.py"], cwd=unstable_repository, check=True
        )
        subprocess.run(
            ["git", "commit", "-m", "add unstable verifier"],
            cwd=unstable_repository,
            check=True,
            capture_output=True,
        )
        unstable_payload = contract(unstable_repository)
        unstable_payload["commands"][0]["argv"] = [
            sys.executable,
            str(unstable_repository / "test_unstable.py"),
        ]
        unstable = run_contract(
            runtime, root / "unstable-case", unstable_repository, unstable_payload
        )
        assert unstable["completion_decision"] == "unverified", unstable
        assert unstable["reason"] == (
            "verification_scope_did_not_stabilize_after_rerun"
        ), unstable
        assert unstable["verification_scope_reconciliation"]["status"] == (
            "unstable"
        ), unstable
        cases += 1

        forged = contract(repository)
        forged["command_results"] = [{"id": "verify", "returncode": 0}]
        forged_path = root / "forged.json"
        forged_path.write_text(json.dumps(forged), encoding="utf-8")
        try:
            runtime.run_and_evaluate(forged_path, repository, repository)
        except runtime.VerificationRuntimeError as exc:
            assert "caller-supplied command_results" in str(exc)
        else:
            raise AssertionError("caller-supplied command results must be rejected")
        cases += 1

        # Git and its canonical Scope map are authoritative.  A stale caller claim
        # remains diagnostic, while every actual file receives the Scope decision.
        scope_result = task_scope.review_task_scope(
            {
                "task_contract": {"claimed_changed_files": ["A.cpp"]},
                "scope_audit": {
                    "status": "in_scope",
                    "actual_changed_files": ["A.cpp", "B.h", "C.cpp", "test/test_a.cpp"],
                    "change_scope_map": [
                        {"file": "A.cpp", "reason": "requested_change"},
                        {"file": "B.h", "reason": "required_support", "rationale": "header required by A.cpp"},
                        {"file": "C.cpp", "reason": "required_support", "rationale": "implementation required by A.cpp"},
                        {
                            "file": "test/test_a.cpp",
                            "reason": "test_or_verification_support",
                        },
                    ],
                },
                "verification_audit": {"status": "pass"},
                "semantic_diff_evidence": {
                    "changed_files": ["A.cpp", "B.h", "C.cpp", "test/test_a.cpp"]
                },
                "global_review_result": {"status": "pass"},
            },
            fixture_id="actual-diff-authoritative",
        )
        assert scope_result["compliance_status"] == "compliant", scope_result
        assert scope_result["combined_review"]["pass_eligible"] is True, scope_result
        assert scope_result["caller_claim_authoritative"] is False, scope_result
        assert any(
            item["code"] == "caller_changed_file_claim_mismatch"
            for item in scope_result["diagnostics"]
        ), scope_result
        cases += 1

        legacy_scope = task_scope.review_task_scope(
            {
                "scope_audit": {
                    "status": "in_scope",
                    "actual_changed_files": ["src/legacy.py"],
                    "no_touch_violations": ["src/legacy.py"],
                    "file_results": [
                        {
                            "file": "src/legacy.py",
                            "classification": "unrelated_change",
                        }
                    ],
                },
                "verification_audit": {"status": "pass"},
            },
            fixture_id="legacy-scope-fields-diagnostic-only",
        )
        assert legacy_scope["compliance_status"] == "non_compliant", legacy_scope
        assert legacy_scope["change_scope_map"][0]["mapping_source"] == (
            "canonical_scope_map_missing"
        ), legacy_scope
        assert any(
            item["code"] == "legacy_scope_audit_fields_ignored"
            for item in legacy_scope["diagnostics"]
        ), legacy_scope
        cases += 1

        for fixture_path in sorted(TASK_SCOPE_FIXTURES.glob("*.json")):
            fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
            fixture_result = task_scope.review_task_scope(
                fixture["input"], fixture_id=fixture["fixture_id"]
            )
            expected = fixture["expected"]
            assert fixture_result["compliance_status"] == expected[
                "compliance_status"
            ], (fixture_path, fixture_result)
            assert fixture_result["combined_review"]["pass_eligible"] is expected[
                "pass_eligible"
            ], (fixture_path, fixture_result)
            cases += 1

    execution_schema = json.loads(EXECUTION_SCHEMA.read_text(encoding="utf-8"))
    evidence_schema = json.loads(EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    oracle_variants = execution_schema["properties"]["commands"]["items"][
        "properties"
    ]["oracle"]["oneOf"]
    assert any(
        item.get("properties", {}).get("type", {}).get("const") == "exit_code"
        for item in oracle_variants
    )
    assert "exit_code" in evidence_schema["properties"]["command_results"]["items"][
        "properties"
    ]["oracle_type"]["enum"]
    cases += 1

    print(json.dumps({"status": "PASS", "cases": cases}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
