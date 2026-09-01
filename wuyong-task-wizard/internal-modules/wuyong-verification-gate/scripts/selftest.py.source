#!/usr/bin/env python3
"""Focused regression tests for the conservative Verification Gate removal."""

from __future__ import annotations

import copy
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import pickle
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
REVIEW_BUNDLE = Path(__file__).with_name("review_bundle.py")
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
PROVENANCE_SCHEMA = (
    Path(__file__).resolve().parents[1]
    / "templates"
    / "independent-review-provenance.schema.json"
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


def init_filesystem_workspace(root: Path) -> Path:
    repository = root / "workspace"
    repository.mkdir(parents=True)
    (repository / "test_verify.py").write_text(
        "from pathlib import Path\n"
        "import sys\n"
        "mode = sys.argv[1]\n"
        "if mode == 'mutate':\n"
        "    Path(__file__).with_name('verification-write.txt').write_text('changed\\n')\n"
        "print('VERIFIED')\n",
        encoding="utf-8",
    )
    (repository / "implementation.txt").write_text(
        "baseline\n", encoding="utf-8"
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


def run_contract(
    runtime, root: Path, repository: Path, payload: dict, **runtime_options
) -> dict:
    path = root / "contract.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return runtime.run_and_evaluate(
        path, repository, repository, **runtime_options
    )


def bind_scope_session(
    gate,
    repository: Path,
    payload: dict,
    *,
    expected_write_paths: list[str] | None = None,
) -> dict:
    created = gate.scope_guard.create_session(
        repository,
        {
            "primary_goal": payload["primary_goal"],
            "acceptance": [
                {"id": item["id"], "criterion": item["criterion"]}
                for item in payload["acceptance_criteria"]
            ],
            "expected_write_paths": list(expected_write_paths or []),
            "no_touch": list(payload.get("no_touch") or []),
        },
    )
    payload["scope_session_id"] = created["scope_session_id"]
    payload["scope_contract_sha256"] = created["scope_contract_sha256"]
    return created


def main() -> int:
    runtime = load_module("wuyong_verification_conservative_gate_selftest", RUNTIME)
    task_scope = load_module("wuyong_task_scope_review_selftest", TASK_SCOPE_REVIEW)
    review_bundle = load_module("wuyong_review_bundle_selftest", REVIEW_BUNDLE)
    gate = runtime._load_gate()
    cases = 0
    default_target = review_bundle.target_diff_args({})
    local_target = review_bundle.target_diff_args({"kind": "local"})
    assert default_target == local_target
    assert default_target == (
        ["diff", "--no-ext-diff", "--unified=3", "--binary", "HEAD", "--"],
        "local",
    )
    cases += 1
    for unsupported_target in (
        {"kind": "branch", "base_ref": "main"},
        {"kind": "commit", "commit_ref": "HEAD"},
        {"kind": "unknown"},
    ):
        try:
            review_bundle.target_diff_args(unsupported_target)
        except ValueError as exc:
            assert str(exc) == "review_target.kind must be local", exc
        else:
            raise AssertionError(f"unsupported target was accepted: {unsupported_target}")
        cases += 1

    def changed_files_from_diff(diff_text: str) -> list[str]:
        original_run_git = review_bundle.run_git
        original_file_bytes = review_bundle.file_bytes
        try:
            review_bundle.run_git = lambda _root, args, **_options: (
                diff_text.encode("utf-8") if args and args[0] == "diff" else b""
            )
            review_bundle.file_bytes = lambda *_args, **_kwargs: b""
            evidence = review_bundle.build_diff_evidence(
                Path.cwd(),
                {"kind": "local"},
                authoritative_task_diff_sha256="0" * 64,
            )
        finally:
            review_bundle.run_git = original_run_git
            review_bundle.file_bytes = original_file_bytes
        return evidence["changed_files"]

    file_header_cases = (
        (
            "pure rename",
            "diff --git a/old name.txt b/new name.txt\n"
            "similarity index 100%\n"
            "rename from old name.txt\n"
            "rename to new name.txt\n",
            ["new name.txt", "old name.txt"],
        ),
        (
            "pure copy changes only its target",
            "diff --git a/source.txt b/copied.txt\n"
            "similarity index 100%\n"
            "copy from source.txt\n"
            "copy to copied.txt\n",
            ["copied.txt"],
        ),
        (
            "mode only",
            "diff --git a/scripts/tool.sh b/scripts/tool.sh\n"
            "old mode 100644\n"
            "new mode 100755\n",
            ["scripts/tool.sh"],
        ),
        (
            "binary without text hunk",
            "diff --git a/assets/blob.bin b/assets/blob.bin\n"
            "index 1111111..2222222 100644\n"
            "Binary files a/assets/blob.bin and b/assets/blob.bin differ\n",
            ["assets/blob.bin"],
        ),
        (
            "text path with spaces",
            "diff --git a/docs/path with space.md b/docs/path with space.md\n"
            "index 1111111..2222222 100644\n"
            "--- a/docs/path with space.md\n"
            "+++ b/docs/path with space.md\n"
            "@@ -1 +1 @@\n"
            "-before\n"
            "+after\n",
            ["docs/path with space.md"],
        ),
    )
    for label, diff_text, expected_files in file_header_cases:
        assert changed_files_from_diff(diff_text) == expected_files, label
        cases += 1

    mode_and_text = (
        "diff --git a/scripts/tool.sh b/scripts/tool.sh\n"
        "old mode 100644\n"
        "new mode 100755\n"
        "index 1111111..2222222\n"
        "--- a/scripts/tool.sh\n"
        "+++ b/scripts/tool.sh\n"
        "@@ -1 +1 @@\n"
        "-before\n"
        "+after\n"
    )
    mode_and_text_records = review_bundle.split_diff_hunks(mode_and_text)
    assert [path for path, _content in mode_and_text_records] == [
        "scripts/tool.sh",
        "scripts/tool.sh",
    ], mode_and_text_records
    assert any(content.startswith("@@ ") for _path, content in mode_and_text_records)
    assert any("old mode 100644" in content for _path, content in mode_and_text_records)
    cases += 1

    rename_text_and_mode = (
        "diff --git a/old.txt b/new.txt\n"
        "old mode 100644\n"
        "new mode 100755\n"
        "similarity index 80%\n"
        "rename from old.txt\n"
        "rename to new.txt\n"
        "--- a/old.txt\n"
        "+++ b/new.txt\n"
        "@@ -1 +1 @@\n"
        "-before\n"
        "+after\n"
    )
    rename_text_and_mode_records = review_bundle.split_diff_hunks(
        rename_text_and_mode
    )
    assert [path for path, _content in rename_text_and_mode_records] == [
        "new.txt",
        "old.txt",
        "new.txt",
    ], rename_text_and_mode_records
    assert sum(
        content.startswith("@@ ") for _path, content in rename_text_and_mode_records
    ) == 1
    assert sum(
        "old mode 100644" in content
        for _path, content in rename_text_and_mode_records
    ) == 2
    cases += 1

    malicious_headers = (
        "diff --git a/../outside.txt b/../outside.txt\n"
        "old mode 100644\n"
        "new mode 100755\n",
        "diff --git a/safe.txt b/safe.txt\n"
        "similarity index 100%\n"
        "rename from safe.txt\n"
        "rename to ../outside.txt\n",
        "diff --git a/source.txt b/copied.txt\n"
        "similarity index 100%\n"
        "copy from different-source.txt\n"
        "copy to copied.txt\n",
        "diff --git a/safe.txt b/safe.txt\n",
    )
    for malicious_header in malicious_headers:
        assert changed_files_from_diff(malicious_header) == [], malicious_header
        cases += 1
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        original_session_root = gate.scope_guard.git_scope.session_root
        isolated_session_root = root / "scope-sessions"
        gate.scope_guard.git_scope.session_root = lambda value=None: original_session_root(
            value if value is not None else isolated_session_root
        )
        repository = init_repository(root)

        direct = run_contract(runtime, root, repository, contract(repository))
        assert direct["completion_decision"] == "pass", direct
        assert direct["command_results"][0]["oracle_type"] == "exit_code", direct
        assert direct["acceptance_matrix"][0]["command_ids"] == ["verify"], direct
        assert direct["acceptance_mapping_source"] == "post_execution_generated", direct
        assert direct["scope_session_lifecycle"] == "ephemeral-read-only", direct
        assert direct["verification_context_receipt"]["gate_input"][
            "actual_diff_source"
        ] == "git_ephemeral_read_only", direct
        assert not list(isolated_session_root.glob("*.json")), direct
        cases += 1

        filesystem_case = root / "filesystem-ephemeral-read-only"
        filesystem_repository = init_filesystem_workspace(filesystem_case)
        filesystem_direct = run_contract(
            runtime,
            filesystem_case,
            filesystem_repository,
            contract(filesystem_repository),
        )
        assert filesystem_direct["completion_decision"] == "pass", filesystem_direct
        assert filesystem_direct["scope_session_lifecycle"] == (
            "ephemeral-read-only"
        ), filesystem_direct
        assert filesystem_direct["verification_context_receipt"]["gate_input"][
            "actual_diff_source"
        ] == "filesystem_ephemeral_read_only", filesystem_direct
        assert not list(isolated_session_root.glob("*.json")), filesystem_direct
        cases += 1

        filesystem_unavailable_case = root / "filesystem-ephemeral-unavailable"
        filesystem_unavailable_repository = init_filesystem_workspace(
            filesystem_unavailable_case
        )
        original_capture_snapshot = (
            gate.scope_guard.git_scope.capture_git_snapshot
        )
        gate.scope_guard.git_scope.capture_git_snapshot = lambda *_args, **_kwargs: {
            "status": "unverified",
            "scope_baseline_status": "unavailable",
            "reason": "scope_baseline_unavailable",
            "detail": "simulated unsupported filesystem node",
        }
        try:
            filesystem_unavailable = run_contract(
                runtime,
                filesystem_unavailable_case,
                filesystem_unavailable_repository,
                contract(filesystem_unavailable_repository, mode="mutate"),
            )
        finally:
            gate.scope_guard.git_scope.capture_git_snapshot = (
                original_capture_snapshot
            )
        assert filesystem_unavailable["completion_decision"] == "unverified", (
            filesystem_unavailable
        )
        assert filesystem_unavailable["reason"] == (
            "ephemeral_scope_baseline_unavailable"
        ), filesystem_unavailable
        assert filesystem_unavailable["scope_session_lifecycle"] == (
            "ephemeral-unverified"
        ), filesystem_unavailable
        assert filesystem_unavailable["command_results"] == [], (
            filesystem_unavailable
        )
        assert not (
            filesystem_unavailable_repository / "verification-write.txt"
        ).exists(), filesystem_unavailable
        assert not list(isolated_session_root.glob("*.json")), filesystem_unavailable
        cases += 1

        filesystem_mutation_case = root / "filesystem-ephemeral-mutation"
        filesystem_mutation_repository = init_filesystem_workspace(
            filesystem_mutation_case
        )
        filesystem_mutation = run_contract(
            runtime,
            filesystem_mutation_case,
            filesystem_mutation_repository,
            contract(filesystem_mutation_repository, mode="mutate"),
        )
        assert filesystem_mutation["completion_decision"] == "blocked", (
            filesystem_mutation
        )
        assert filesystem_mutation["reason"] == (
            "verification_changed_workspace_without_scope_session"
        ), filesystem_mutation
        assert filesystem_mutation["scope_session_lifecycle"] == (
            "ephemeral-write-blocked"
        ), filesystem_mutation
        assert filesystem_mutation["scope_audit"]["workspace_mode"] == (
            "filesystem"
        ), filesystem_mutation
        assert filesystem_mutation["command_results"][0]["returncode"] == 0, (
            filesystem_mutation
        )
        assert filesystem_mutation["command_results"][0]["oracle_status"] == "pass", (
            filesystem_mutation
        )
        assert not list(isolated_session_root.glob("*.json")), filesystem_mutation
        cases += 1

        filesystem_scope_case = root / "filesystem-scope-session"
        filesystem_scope_repository = init_filesystem_workspace(
            filesystem_scope_case
        )
        filesystem_scope_session_root = root / "filesystem-scope-sessions"
        gate.scope_guard.git_scope.session_root = lambda value=None: (
            original_session_root(
                value if value is not None else filesystem_scope_session_root
            )
        )
        filesystem_scope_payload = contract(filesystem_scope_repository)
        filesystem_scope_session = bind_scope_session(
            gate,
            filesystem_scope_repository,
            filesystem_scope_payload,
            expected_write_paths=["implementation.txt"],
        )
        (filesystem_scope_repository / "implementation.txt").write_text(
            "implemented\n", encoding="utf-8"
        )
        filesystem_scope_payload["claimed_changed_files"] = ["implementation.txt"]
        filesystem_scoped = run_contract(
            runtime,
            filesystem_scope_case,
            filesystem_scope_repository,
            filesystem_scope_payload,
        )
        assert filesystem_scoped["completion_decision"] == "pass", (
            filesystem_scoped
        )
        assert filesystem_scoped["scope_session_lifecycle"] == "closed", (
            filesystem_scoped
        )
        filesystem_gate_input = filesystem_scoped["verification_context_receipt"][
            "gate_input"
        ]
        assert filesystem_gate_input["actual_diff_source"] == (
            "filesystem_scope_session"
        ), filesystem_scoped
        assert filesystem_gate_input["baseline_head_sha"] == "", filesystem_scoped
        assert len(filesystem_gate_input["baseline_dirty_snapshot_hash"]) == 64, (
            filesystem_scoped
        )
        missing_filesystem_baseline = deepcopy(filesystem_gate_input)
        missing_filesystem_baseline["baseline_dirty_snapshot_hash"] = ""
        missing_filesystem_baseline_result = gate.evaluate_verification_gate(
            missing_filesystem_baseline,
            execution_trusted=True,
        )
        assert missing_filesystem_baseline_result["completion_decision"] == (
            "blocked"
        ), missing_filesystem_baseline_result
        assert missing_filesystem_baseline_result["reason"] == (
            "baseline_state_hash_required"
        ), missing_filesystem_baseline_result
        gate.scope_guard.git_scope.session_root = lambda value=None: (
            original_session_root(
                value if value is not None else isolated_session_root
            )
        )
        cases += 1

        late_repository = init_repository(root / "late-baseline-case")
        (late_repository / "test_verify.py").write_text(
            (late_repository / "test_verify.py").read_text(encoding="utf-8")
            + "# task write happened before verification\n",
            encoding="utf-8",
        )
        late = run_contract(
            runtime,
            root / "late-baseline-case",
            late_repository,
            contract(late_repository),
        )
        assert late["completion_decision"] == "unverified", late
        assert late["reason"] == "scope_session_missing_for_dirty_workspace", late
        assert late["command_results"] == [], late
        assert late["scope_session_lifecycle"] == "missing-pre-task-scope", late
        assert not list(isolated_session_root.glob("*.json")), late
        cases += 1

        repository_a = init_repository(root / "foreign-repository-a")
        repository_b = init_repository(root / "foreign-repository-b")
        repository_a_payload = contract(repository_a)
        repository_a_session = bind_scope_session(
            gate, repository_a, repository_a_payload
        )
        repository_b_payload = contract(repository_b)
        repository_b_payload.update(
            {
                "scope_session_id": repository_a_session["scope_session_id"],
                "scope_contract_sha256": repository_a_session[
                    "scope_contract_sha256"
                ],
            }
        )
        foreign_repository = run_contract(
            runtime,
            root / "foreign-repository-b",
            repository_b,
            repository_b_payload,
        )
        assert foreign_repository["completion_decision"] == "blocked", (
            foreign_repository
        )
        assert foreign_repository["reason"] == "scope_session_repository_mismatch", (
            foreign_repository
        )
        assert foreign_repository["command_results"] == [], foreign_repository
        gate.scope_guard.git_scope.close_scope_session(
            dict(
                gate.scope_guard.git_scope.load_scope_session(
                    repository_a_session["scope_session_id"]
                )
            )
        )
        cases += 1

        foreign_task_repository = init_repository(root / "foreign-task-case")
        old_task_payload = contract(foreign_task_repository)
        old_task_session = bind_scope_session(
            gate, foreign_task_repository, old_task_payload
        )
        new_task_payload = contract(foreign_task_repository)
        new_task_payload["acceptance_criteria"][0]["criterion"] = (
            "a different task acceptance must not reuse the old Scope session"
        )
        new_task_payload.update(
            {
                "scope_session_id": old_task_session["scope_session_id"],
                "scope_contract_sha256": old_task_session["scope_contract_sha256"],
            }
        )
        foreign_task = run_contract(
            runtime,
            root / "foreign-task-case",
            foreign_task_repository,
            new_task_payload,
        )
        assert foreign_task["completion_decision"] == "blocked", foreign_task
        assert foreign_task["reason"] == "scope_session_task_mismatch", foreign_task
        assert foreign_task["command_results"] == [], foreign_task
        gate.scope_guard.git_scope.close_scope_session(
            dict(
                gate.scope_guard.git_scope.load_scope_session(
                    old_task_session["scope_session_id"]
                )
            )
        )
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
        assert structured["completion_decision"] == "unverified", structured
        assert structured["independent_review"]["pass_eligible"] is False, structured
        assert structured["independent_review"]["authority"] == (
            "unverified_serialized_review_evidence"
        ), structured
        cases += 1

        final_diff = "a" * 64
        review_result = {
            "status": "pass",
            "review_mode": "fresh_independent",
            "task_diff_sha256": final_diff,
            "review_result_ref": "memory://task-1/review-1",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "findings": [],
            "risk_note": "reviewed the final task diff",
        }
        trusted_receipt = gate.create_trusted_independent_review_receipt(
            review_result,
            task_identity_ref="task-1",
            scope_session_id="1" * 32,
            implementer_identity_ref="agent:implementer",
            reviewer_identity_ref="agent:reviewer",
        )
        for stale_or_future_timestamp in (
            "2000-01-01T00:00:00Z",
            "2999-01-01T00:00:00Z",
        ):
            stale_or_future_result = {
                **review_result,
                "review_result_ref": (
                    "memory://task-1/time-" + stale_or_future_timestamp[:4]
                ),
                "reviewed_at": stale_or_future_timestamp,
            }
            try:
                gate.create_trusted_independent_review_receipt(
                    stale_or_future_result,
                    task_identity_ref="task-1",
                    scope_session_id="1" * 32,
                    implementer_identity_ref="agent:implementer",
                    reviewer_identity_ref="agent:reviewer",
                )
            except ValueError as exc:
                assert "freshness window" in str(exc), exc
            else:
                raise AssertionError(
                    "stale or future review timestamps must not receive authority"
                )
            cases += 1

        def resolve_review(reference: str):
            return (
                trusted_receipt
                if reference == trusted_receipt.review_result_ref
                else None
            )

        review_payload = {
            "independent_review_recommended": True,
            "independent_review_mandatory": True,
            "independent_review_evidence": review_result,
            "task_diff_sha256": final_diff,
            "scope_session_id": "1" * 32,
        }
        public_factory_attack = gate.evaluate_independent_review(
            review_payload,
            trusted_review_receipt_resolver=resolve_review,
            trusted_task_identity_ref="task-1",
            trusted_implementer_identity_ref="agent:implementer",
        )
        assert public_factory_attack["status"] == "inconclusive", (
            public_factory_attack
        )
        assert public_factory_attack["pass_eligible"] is False, (
            public_factory_attack
        )
        assert public_factory_attack["authority"] == (
            "runtime_issued_diagnostic_review_receipt"
        ), public_factory_attack
        assert public_factory_attack["identity_provenance"] == (
            "unverified_caller_claims"
        ), public_factory_attack
        assert public_factory_attack["host_identity_attestation_available"] is (
            False
        ), public_factory_attack
        assert "native Host reviewer identity attestation is unavailable" in (
            public_factory_attack["reasons"]
        ), public_factory_attack
        cases += 1

        receipt_values = {
            name: getattr(trusted_receipt, name)
            for name in trusted_receipt.__dataclass_fields__
        }
        directly_constructed = gate.TrustedIndependentReviewReceipt(
            **receipt_values
        )
        object_new_receipt = object.__new__(gate.TrustedIndependentReviewReceipt)
        for name, value in receipt_values.items():
            object.__setattr__(object_new_receipt, name, value)
        copied_receipts = (
            directly_constructed,
            object_new_receipt,
            copy.copy(trusted_receipt),
            copy.deepcopy(trusted_receipt),
            pickle.loads(pickle.dumps(trusted_receipt)),
        )
        for candidate in copied_receipts:
            copied_result = gate.evaluate_independent_review(
                review_payload,
                trusted_review_receipt_resolver=lambda _reference, value=candidate: value,
                trusted_task_identity_ref="task-1",
                trusted_implementer_identity_ref="agent:implementer",
            )
            assert copied_result["pass_eligible"] is False, copied_result
            assert "review receipt was not issued by this runtime process" in (
                copied_result["reasons"]
            ), copied_result
            cases += 1

        try:
            setattr(trusted_receipt, "reviewer_identity_ref", "agent:attacker")
        except (AttributeError, TypeError):
            pass
        else:
            raise AssertionError("trusted review receipt must be frozen")
        cases += 1

        tamper_result = {
            **review_result,
            "review_result_ref": "memory://task-1/tamper-review",
        }
        tamper_receipt = gate.create_trusted_independent_review_receipt(
            tamper_result,
            task_identity_ref="task-1",
            scope_session_id="1" * 32,
            implementer_identity_ref="agent:implementer",
            reviewer_identity_ref="agent:reviewer",
        )
        object.__setattr__(
            tamper_receipt, "reviewer_identity_ref", "agent:attacker"
        )
        object.__setattr__(
            tamper_receipt,
            "receipt_sha256",
            gate.trusted_runner.canonical_json_sha256(
                gate.core._trusted_review_receipt_material(tamper_receipt)
            ),
        )
        tamper_payload = {
            **review_payload,
            "independent_review_evidence": tamper_result,
        }
        tampered_review = gate.evaluate_independent_review(
            tamper_payload,
            trusted_review_receipt_resolver=lambda _reference: tamper_receipt,
            trusted_task_identity_ref="task-1",
            trusted_implementer_identity_ref="agent:implementer",
        )
        assert tampered_review["pass_eligible"] is False, tampered_review
        assert "review receipt changed after runtime issuance" in tampered_review[
            "reasons"
        ], tampered_review
        cases += 1

        forged_receipt = gate.evaluate_independent_review(
            review_payload,
            trusted_review_receipt_resolver=lambda _reference: {
                "status": "pass",
                "review_mode": "fresh_independent",
            },
            trusted_task_identity_ref="task-1",
            trusted_implementer_identity_ref="agent:implementer",
        )
        assert forged_receipt["pass_eligible"] is False, forged_receipt
        assert any(
            "trusted in-memory review receipt" in item
            for item in forged_receipt["reasons"]
        ), forged_receipt
        cases += 1

        for changed_field, changed_value, expected_reason in (
            ("task_diff_sha256", "b" * 64, "current final task diff"),
            ("scope_session_id", "2" * 32, "another Scope session"),
        ):
            changed_payload = deepcopy(review_payload)
            changed_payload[changed_field] = changed_value
            changed_review = gate.evaluate_independent_review(
                changed_payload,
                trusted_review_receipt_resolver=resolve_review,
                trusted_task_identity_ref="task-1",
                trusted_implementer_identity_ref="agent:implementer",
            )
            assert changed_review["pass_eligible"] is False, changed_review
            assert any(
                expected_reason in item for item in changed_review["reasons"]
            ), changed_review
            cases += 1

        for task_identity, implementer_identity, expected_reason in (
            ("task-2", "agent:implementer", "another task"),
            ("task-1", "agent:other", "current implementer"),
        ):
            identity_review = gate.evaluate_independent_review(
                review_payload,
                trusted_review_receipt_resolver=resolve_review,
                trusted_task_identity_ref=task_identity,
                trusted_implementer_identity_ref=implementer_identity,
            )
            assert identity_review["pass_eligible"] is False, identity_review
            assert any(
                expected_reason in item for item in identity_review["reasons"]
            ), identity_review
            cases += 1

        altered_result_payload = deepcopy(review_payload)
        altered_result_payload["independent_review_evidence"]["risk_note"] = (
            "caller changed the serialized result"
        )
        altered_result = gate.evaluate_independent_review(
            altered_result_payload,
            trusted_review_receipt_resolver=resolve_review,
            trusted_task_identity_ref="task-1",
            trusted_implementer_identity_ref="agent:implementer",
        )
        assert altered_result["pass_eligible"] is False, altered_result
        assert "review receipt result digest mismatch" in altered_result["reasons"], (
            altered_result
        )
        cases += 1

        for changed_field, changed_value, expected_reason in (
            ("review_result_ref", "memory://task-1/reused-ref", "result reference"),
            (
                "reviewed_at",
                (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat(),
                "timestamp",
            ),
        ):
            reused_payload = deepcopy(review_payload)
            reused_payload["independent_review_evidence"][changed_field] = (
                changed_value
            )
            reused_review = gate.evaluate_independent_review(
                reused_payload,
                trusted_review_receipt_resolver=lambda _reference: trusted_receipt,
                trusted_task_identity_ref="task-1",
                trusted_implementer_identity_ref="agent:implementer",
            )
            assert reused_review["pass_eligible"] is False, reused_review
            assert any(
                expected_reason in item for item in reused_review["reasons"]
            ), reused_review
            cases += 1

        for missing_location, missing_field in (
            ("payload", "task_diff_sha256"),
            ("evidence", "task_diff_sha256"),
            ("evidence", "review_result_ref"),
            ("evidence", "reviewed_at"),
        ):
            missing_payload = deepcopy(review_payload)
            if missing_location == "payload":
                missing_payload.pop(missing_field)
            else:
                missing_payload["independent_review_evidence"].pop(missing_field)
            missing_review = gate.evaluate_independent_review(
                missing_payload,
                trusted_review_receipt_resolver=resolve_review,
                trusted_task_identity_ref="task-1",
                trusted_implementer_identity_ref="agent:implementer",
            )
            assert missing_review["pass_eligible"] is False, missing_review
            cases += 1

        recommended_unverified = deepcopy(review_payload)
        recommended_unverified["independent_review_mandatory"] = False
        recommended_result = gate.evaluate_independent_review(
            recommended_unverified,
        )
        assert recommended_result["status"] == "self_review_fallback", (
            recommended_result
        )
        assert recommended_result["pass_eligible"] is True, recommended_result
        assert recommended_result["residual_risk"], recommended_result
        cases += 1

        try:
            gate.create_trusted_independent_review_receipt(
                review_result,
                task_identity_ref="task-1",
                scope_session_id="1" * 32,
                implementer_identity_ref="agent:same",
                reviewer_identity_ref="agent:same",
            )
        except ValueError as exc:
            assert "identities must differ" in str(exc), exc
        else:
            raise AssertionError("the implementer cannot issue its own review receipt")
        cases += 1

        bundle_result = review_bundle.run_review_bundle(
            {
                "review_target": {"kind": "local"},
                "task_contract": {"claimed_changed_files": []},
                "scope_audit": {
                    "status": "in_scope",
                    "scope_session_id": "1" * 32,
                    "task_diff_sha256": final_diff,
                    "actual_changed_files": [],
                    "change_scope_map": [],
                },
                "verification_audit": {"status": "pass"},
                "independent_review_recommended": True,
                "independent_review_mandatory": True,
                "independent_review_evidence": review_result,
            },
            repository_root=repository,
            global_review_result={"status": "pass"},
        )
        assert bundle_result["pass_eligible"] is False, bundle_result
        assert bundle_result["status"] == "inconclusive", bundle_result
        assert bundle_result["independent_review_evidence"]["pass_eligible"] is (
            False
        ), bundle_result
        cases += 1

        original_review_git = review_bundle.run_git

        def fail_filesystem_review_git(*_args, **_kwargs):
            raise AssertionError("filesystem review bundle must not call Git")

        review_bundle.run_git = fail_filesystem_review_git
        try:
            filesystem_bundle = review_bundle.run_review_bundle(
                {
                    "review_target": {"kind": "local"},
                    "task_contract": {
                        "claimed_changed_files": ["implementation.txt"]
                    },
                    "scope_audit": {
                        "status": "in_scope",
                        "workspace_mode": "filesystem",
                        "scope_session_id": "1" * 32,
                        "task_diff_sha256": final_diff,
                        "actual_changed_files": ["implementation.txt"],
                        "change_scope_map": [
                            {
                                "file": "implementation.txt",
                                "reason": "requested_change",
                            }
                        ],
                    },
                    "verification_audit": {"status": "pass"},
                    "independent_review_recommended": True,
                },
                repository_root=repository,
                global_review_result={"status": "pass"},
            )
        finally:
            review_bundle.run_git = original_review_git
        assert filesystem_bundle["status"] == "inconclusive", filesystem_bundle
        assert filesystem_bundle["pass_eligible"] is False, filesystem_bundle
        assert filesystem_bundle["semantic_diff_evidence"]["source"] == (
            "fixed_filesystem_diff_unavailable"
        ), filesystem_bundle
        filesystem_review_reason = filesystem_bundle["task_scope_review"][
            "reason"
        ]
        assert "self-review fallback" in filesystem_review_reason, filesystem_bundle
        assert filesystem_bundle["scope_audit_binding"]["pass_eligible"] is (
            False
        ), filesystem_bundle
        cases += 1

        trusted_bundle_result = review_bundle.run_review_bundle(
            {
                "review_target": {"kind": "local"},
                "task_contract": {"claimed_changed_files": []},
                "scope_audit": {
                    "status": "in_scope",
                    "scope_session_id": "1" * 32,
                    "task_diff_sha256": final_diff,
                    "actual_changed_files": [],
                    "change_scope_map": [],
                },
                "verification_audit": {"status": "pass"},
                "independent_review_recommended": True,
                "independent_review_mandatory": True,
                "independent_review_evidence": review_result,
            },
            repository_root=repository,
            global_review_result={"status": "pass"},
            trusted_review_receipt_resolver=resolve_review,
            trusted_task_identity_ref="task-1",
            trusted_implementer_identity_ref="agent:implementer",
        )
        assert trusted_bundle_result["independent_review_evidence"][
            "pass_eligible"
        ] is False, trusted_bundle_result
        assert trusted_bundle_result["pass_eligible"] is False, trusted_bundle_result
        assert trusted_bundle_result["scope_audit_binding"]["pass_eligible"] is (
            False
        ), trusted_bundle_result
        cases += 1

        review_repository = init_repository(root / "trusted-review-case")
        runtime_payload = contract(review_repository)
        created = bind_scope_session(
            gate,
            review_repository,
            runtime_payload,
            expected_write_paths=["test_verify.py"],
        )
        implementation_file = review_repository / "test_verify.py"
        implementation_file.write_text(
            implementation_file.read_text(encoding="utf-8")
            + "# reviewed implementation\n",
            encoding="utf-8",
        )
        review_audit = gate.scope_guard.audit_diff(
            created["scope_session_id"],
            claimed_changed_files=["test_verify.py"],
            scope_contract_sha256=created["scope_contract_sha256"],
            phase="pre_verification",
        )
        assert review_audit["status"] == "in_scope", review_audit
        runtime_diff = review_audit["actual_diff"]["task_diff_sha256"]
        runtime_review_result = {
            **review_result,
            "task_diff_sha256": runtime_diff,
            "review_result_ref": "memory://runtime-task/review-1",
        }
        runtime_receipt = gate.create_trusted_independent_review_receipt(
            runtime_review_result,
            task_identity_ref="runtime-task",
            scope_session_id=created["scope_session_id"],
            implementer_identity_ref="agent:runtime-implementer",
            reviewer_identity_ref="agent:runtime-reviewer",
        )
        trusted_live_bundle = review_bundle.run_review_bundle(
            {
                "review_target": {"kind": "local"},
                "task_contract": {"claimed_changed_files": ["test_verify.py"]},
                "scope_audit": review_audit,
                "verification_audit": {"status": "pass"},
                "independent_review_recommended": True,
                "independent_review_mandatory": True,
                "independent_review_evidence": runtime_review_result,
            },
            repository_root=review_repository,
            global_review_result={"status": "pass"},
            trusted_review_receipt_resolver=lambda reference: (
                runtime_receipt
                if reference == runtime_receipt.review_result_ref
                else None
            ),
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        )
        assert trusted_live_bundle["status"] == "inconclusive", trusted_live_bundle
        assert trusted_live_bundle["pass_eligible"] is False, trusted_live_bundle
        assert trusted_live_bundle["scope_audit_binding"]["pass_eligible"] is (
            True
        ), trusted_live_bundle
        assert "native Host reviewer identity attestation is unavailable" in (
            trusted_live_bundle["independent_review_evidence"]["reasons"]
        ), trusted_live_bundle
        cases += 1

        stale_scope_claim_bundle = review_bundle.run_review_bundle(
            {
                "review_target": {"kind": "local"},
                "task_contract": {"claimed_changed_files": []},
                "scope_audit": {
                    **review_audit,
                    "task_diff_sha256": "f" * 64,
                    "actual_changed_files": [],
                },
                "verification_audit": {"status": "pass"},
                "independent_review_recommended": True,
                "independent_review_mandatory": True,
                "independent_review_evidence": runtime_review_result,
            },
            repository_root=review_repository,
            global_review_result={"status": "pass"},
            trusted_review_receipt_resolver=lambda _reference: runtime_receipt,
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        )
        assert stale_scope_claim_bundle["pass_eligible"] is False, (
            stale_scope_claim_bundle
        )
        assert stale_scope_claim_bundle["scope_audit_binding"]["pass_eligible"] is (
            True
        ), stale_scope_claim_bundle
        assert stale_scope_claim_bundle["scope_audit_binding"][
            "diagnostic_claim_mismatches"
        ], stale_scope_claim_bundle
        cases += 1

        reviewed_bundle_content = implementation_file.read_text(encoding="utf-8")
        implementation_file.write_text(
            reviewed_bundle_content + "# changed after bundled review\n",
            encoding="utf-8",
        )
        changed_after_bundle = review_bundle.run_review_bundle(
            {
                "review_target": {"kind": "local"},
                "task_contract": {"claimed_changed_files": ["test_verify.py"]},
                "scope_audit": review_audit,
                "verification_audit": {"status": "pass"},
                "independent_review_recommended": True,
                "independent_review_mandatory": True,
                "independent_review_evidence": runtime_review_result,
            },
            repository_root=review_repository,
            global_review_result={"status": "pass"},
            trusted_review_receipt_resolver=lambda _reference: runtime_receipt,
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        )
        assert changed_after_bundle["pass_eligible"] is False, changed_after_bundle
        assert changed_after_bundle["independent_review_evidence"][
            "diff_matches"
        ] is False, changed_after_bundle
        implementation_file.write_text(reviewed_bundle_content, encoding="utf-8")
        cases += 1

        support_repository = init_repository(root / "review-support-case")
        support_payload = contract(support_repository)
        support_session = bind_scope_session(
            gate,
            support_repository,
            support_payload,
            expected_write_paths=["test_verify.py"],
        )
        support_source = support_repository / "test_verify.py"
        support_source.write_text(
            support_source.read_text(encoding="utf-8")
            + "# requested implementation\n",
            encoding="utf-8",
        )
        (support_repository / "support.txt").write_text(
            "required verification support\n", encoding="utf-8"
        )
        support_entry = {
            "kind": "test_failure",
            "status": "current",
            "command": [sys.executable, "test_verify.py"],
            "source": "test_verify.py",
            "target": "support.txt",
            "returncode": 1,
            "oracle": {"type": "exit_code", "status": "fail"},
        }
        support_digest = "sha256:" + hashlib.sha256(
            gate.scope_guard.stable_json(support_entry).encode("utf-8")
        ).hexdigest()
        support_audit = gate.scope_guard.audit_diff(
            support_session["scope_session_id"],
            claimed_changed_files=["test_verify.py", "support.txt"],
            change_scope_map=[
                {"file": "test_verify.py", "reason": "requested_change"},
                {
                    "file": "support.txt",
                    "reason": "required_support",
                    "rationale": "verification failure requires this support artifact",
                    "support_evidence": {
                        "kind": "test_failure",
                        "source": "test_verify.py",
                        "evidence_digest": support_digest,
                    },
                },
            ],
            support_evidence_catalog={support_digest: support_entry},
            scope_contract_sha256=support_session["scope_contract_sha256"],
            phase="pre_verification",
        )
        assert support_audit["status"] == "in_scope", support_audit
        support_replay = support_audit["scope_review_inputs"]
        assert support_replay["schema_version"] == "wuyong-scope-review-input/v1"
        assert support_replay["audit_phase"] == "pre_verification"
        assert support_replay["scope_session_id"] == support_session["scope_session_id"]
        assert support_replay["scope_contract_sha256"] == support_session["scope_contract_sha256"]
        assert support_replay["repository_identity_sha256"] == support_audit["repository_identity_sha256"]
        assert support_replay["task_binding"] == {
            "task_kernel_sha256": support_audit["scope_contract"]["task_scope_kernel"]["kernel_sha256"],
            "expected_primary_goal": "verify the current repository",
            "expected_acceptance_criteria": [
                {"id": "A1", "criterion": "the project verification command succeeds"}
            ],
        }
        assert support_replay["claimed_changed_files"] == ["test_verify.py", "support.txt"]
        assert support_replay["change_scope_map"] == [
                {"file": "test_verify.py", "reason": "requested_change"},
                {
                    "file": "support.txt",
                    "rationale": "verification failure requires this support artifact",
                    "reason": "required_support",
                    "support_evidence": {
                        "evidence_digest": support_digest,
                        "kind": "test_failure",
                        "source": "test_verify.py",
                    },
                },
            ]
        assert support_replay["support_evidence_catalog"] == {
            support_digest: support_entry
        }
        support_diff = support_audit["task_diff_sha256"]
        support_review_result = {
            **review_result,
            "task_diff_sha256": support_diff,
            "review_result_ref": "memory://support-task/review-1",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        }
        support_receipt = gate.create_trusted_independent_review_receipt(
            support_review_result,
            task_identity_ref="support-task",
            scope_session_id=support_session["scope_session_id"],
            implementer_identity_ref="agent:support-implementer",
            reviewer_identity_ref="agent:support-reviewer",
        )
        support_bundle = review_bundle.run_review_bundle(
            {
                "review_target": {"kind": "local"},
                "task_contract": {
                    "claimed_changed_files": ["test_verify.py", "support.txt"]
                },
                "scope_audit": support_audit,
                "verification_audit": {"status": "pass"},
                "independent_review_recommended": True,
                "independent_review_mandatory": True,
                "independent_review_evidence": support_review_result,
            },
            repository_root=support_repository,
            global_review_result={"status": "pass"},
            trusted_review_receipt_resolver=lambda _reference: support_receipt,
            trusted_task_identity_ref="support-task",
            trusted_implementer_identity_ref="agent:support-implementer",
        )
        assert support_bundle["status"] == "inconclusive", support_bundle
        assert support_bundle["pass_eligible"] is False, support_bundle
        assert "native Host reviewer identity attestation is unavailable" in (
            support_bundle["independent_review_evidence"]["reasons"]
        ), support_bundle
        cases += 1
        scope_only_package = {
            "review_target": {"kind": "local"},
            "task_contract": {
                "claimed_changed_files": ["test_verify.py", "support.txt"]
            },
            "scope_audit": support_audit,
            "verification_audit": {"status": "pass"},
        }
        legacy_v0_audit = deepcopy(support_audit)
        legacy_v0_audit["scope_review_inputs"] = {
            key: deepcopy(support_replay[key])
            for key in (
                "claimed_changed_files",
                "change_scope_map",
                "support_evidence_catalog",
            )
        }
        legacy_v0_bundle = review_bundle.run_review_bundle(
            {**scope_only_package, "scope_audit": legacy_v0_audit},
            repository_root=support_repository,
            global_review_result={"status": "pass"},
        )
        assert legacy_v0_bundle["scope_audit_binding"]["pass_eligible"] is True, legacy_v0_bundle
        cases += 1
        malformed_replays = []
        final_phase_audit = deepcopy(support_audit)
        final_phase_audit["scope_review_inputs"]["audit_phase"] = "final"
        malformed_replays.append(final_phase_audit)
        malformed_map_audit = deepcopy(support_audit)
        malformed_map_audit["scope_review_inputs"]["change_scope_map"].append("invalid")
        malformed_replays.append(malformed_map_audit)
        mismatched_goal_audit = deepcopy(support_audit)
        mismatched_goal_audit["scope_review_inputs"]["task_binding"][
            "expected_primary_goal"
        ] = "another task"
        malformed_replays.append(mismatched_goal_audit)
        missing_replay_audit = deepcopy(support_audit)
        missing_replay_audit.pop("scope_review_inputs")
        malformed_replays.append(missing_replay_audit)
        for malformed_audit in malformed_replays:
            malformed_bundle = review_bundle.run_review_bundle(
                {**scope_only_package, "scope_audit": malformed_audit},
                repository_root=support_repository,
                global_review_result={"status": "pass"},
            )
            assert malformed_bundle["pass_eligible"] is False, malformed_bundle
            assert malformed_bundle["scope_audit_binding"]["pass_eligible"] is False, malformed_bundle
            cases += 1
        runtime_payload.update(
            {
                "claimed_changed_files": ["test_verify.py"],
                "scope_session_id": created["scope_session_id"],
                "scope_contract_sha256": created["scope_contract_sha256"],
                "independent_review_recommended": True,
                "independent_review_mandatory": True,
                "independent_review_evidence": runtime_review_result,
            }
        )

        ordinary_json_review = run_contract(
            runtime,
            root / "trusted-review-case",
            review_repository,
            runtime_payload,
        )
        assert ordinary_json_review["completion_decision"] == "unverified", (
            ordinary_json_review
        )
        assert ordinary_json_review["independent_review"]["pass_eligible"] is (
            False
        ), ordinary_json_review
        assert any(
            "resolver is unavailable" in item
            for item in ordinary_json_review["independent_review"]["reasons"]
        ), ordinary_json_review
        cases += 1

        reviewed_implementation = implementation_file.read_text(encoding="utf-8")
        implementation_file.write_text(
            reviewed_implementation + "# changed after review\n",
            encoding="utf-8",
        )
        stale_review = run_contract(
            runtime,
            root / "trusted-review-case",
            review_repository,
            runtime_payload,
            trusted_review_receipt_resolver=lambda reference: (
                runtime_receipt
                if reference == runtime_receipt.review_result_ref
                else None
            ),
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        )
        assert stale_review["completion_decision"] == "unverified", stale_review
        assert stale_review["independent_review"]["pass_eligible"] is False, (
            stale_review
        )
        assert any(
            "current final task diff" in item
            for item in stale_review["independent_review"]["reasons"]
        ), stale_review
        implementation_file.write_text(reviewed_implementation, encoding="utf-8")
        cases += 1

        runtime_review = run_contract(
            runtime,
            root / "trusted-review-case",
            review_repository,
            runtime_payload,
            trusted_review_receipt_resolver=lambda reference: (
                runtime_receipt
                if reference == runtime_receipt.review_result_ref
                else None
            ),
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        )
        assert runtime_review["completion_decision"] == "unverified", runtime_review
        assert runtime_review["independent_review"]["pass_eligible"] is False, (
            runtime_review
        )
        assert runtime_review["scope_session_lifecycle"] == "active", runtime_review
        assert gate.scope_guard.git_scope.load_scope_session(
            created["scope_session_id"], require_active=False
        )["status"] == "active", runtime_review
        cases += 1

        retained_gate_input = runtime_review["verification_context_receipt"][
            "gate_input"
        ]
        retained_evidence_digests = {
            str(item.get("reference") or item.get("output_ref") or ""): str(
                item.get("sha256") or ""
            )
            for item in retained_gate_input["evidence"]
        }
        retained_evidence_resolver = lambda reference: retained_evidence_digests.get(
            reference, ""
        )
        retained_review = gate.evaluate_verification_gate(
            deepcopy(retained_gate_input),
            execution_trusted=True,
            evidence_sha256_resolver=retained_evidence_resolver,
            trusted_review_receipt_resolver=lambda reference: (
                runtime_receipt
                if reference == runtime_receipt.review_result_ref
                else None
            ),
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        )
        retained_review["evidence_lifecycle"] = "retained"
        result_receipt = gate.verification_result_receipt(
            retained_review,
            evidence_sha256_resolver=retained_evidence_resolver,
            trusted_review_receipt_resolver=lambda reference: (
                runtime_receipt
                if reference == runtime_receipt.review_result_ref
                else None
            ),
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        )
        assert gate.validate_verification_result_receipt(
            result_receipt,
            evidence_sha256_resolver=retained_evidence_resolver,
            trusted_review_receipt_resolver=lambda reference: (
                runtime_receipt
                if reference == runtime_receipt.review_result_ref
                else None
            ),
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        ) == [], result_receipt
        assert gate.validate_verification_result_receipt(
            result_receipt,
            evidence_sha256_resolver=retained_evidence_resolver,
            trusted_task_identity_ref="runtime-task",
            trusted_implementer_identity_ref="agent:runtime-implementer",
        ) == [], result_receipt
        assert result_receipt["gate_result"]["completion_decision"] == (
            "unverified"
        ), result_receipt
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
        snapshot_session = bind_scope_session(
            gate, snapshot_repository, snapshot_payload
        )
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
        assert snapshot["scope_session_lifecycle"] == "closed", snapshot
        snapshot_gate_input = snapshot["verification_context_receipt"]["gate_input"]
        assert snapshot_gate_input["actual_diff_source"] == "git_scope_session", (
            snapshot
        )
        missing_git_baseline = deepcopy(snapshot_gate_input)
        missing_git_baseline["baseline_head_sha"] = ""
        missing_git_baseline_result = gate.evaluate_verification_gate(
            missing_git_baseline,
            execution_trusted=True,
        )
        assert missing_git_baseline_result["completion_decision"] == "blocked", (
            missing_git_baseline_result
        )
        assert missing_git_baseline_result["reason"] == "baseline_head_required", (
            missing_git_baseline_result
        )
        assert gate.scope_guard.git_scope.load_scope_session(
            snapshot_session["scope_session_id"], require_active=False
        )["status"] == "closed", snapshot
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
        suspicious_session = bind_scope_session(
            gate, suspicious_repository, suspicious_payload
        )
        suspicious = run_contract(
            runtime,
            root / "suspicious-source-case",
            suspicious_repository,
            suspicious_payload,
        )
        assert suspicious["completion_decision"] == "blocked", suspicious
        assert suspicious["reason"] == "unrelated_change", suspicious
        gate.scope_guard.git_scope.close_scope_session(
            dict(
                gate.scope_guard.git_scope.load_scope_session(
                    suspicious_session["scope_session_id"]
                )
            )
        )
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
        unstable_session = bind_scope_session(
            gate, unstable_repository, unstable_payload
        )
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
        gate.scope_guard.git_scope.close_scope_session(
            dict(
                gate.scope_guard.git_scope.load_scope_session(
                    unstable_session["scope_session_id"]
                )
            )
        )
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
    provenance_schema = json.loads(PROVENANCE_SCHEMA.read_text(encoding="utf-8"))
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
    execution_review_properties = execution_schema["properties"][
        "independent_review_evidence"
    ]["properties"]
    provenance_review_properties = provenance_schema["properties"]
    for field in ("task_diff_sha256", "review_result_ref", "reviewed_at"):
        assert field in execution_review_properties
        assert field in provenance_review_properties
    assert "public same-process receipt factory" in provenance_schema["description"]
    assert "mandatory independent review" in provenance_schema["description"]
    cases += 1

    print(json.dumps({"status": "PASS", "cases": cases}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
