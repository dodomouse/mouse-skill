#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path


MODULE_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = MODULE_ROOT / "scripts"
FIXTURES = MODULE_ROOT / "selftests" / "fixtures" / "task-scope-review"
SCHEMA = MODULE_ROOT / "templates" / "task-scope-review.schema.json"
PROVENANCE_SCHEMA = MODULE_ROOT / "templates" / "independent-review-provenance.schema.json"
VERIFICATION_RUNTIME = (
    MODULE_ROOT.parents[1]
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
    / "verification_runtime.py"
)
sys.path.insert(0, str(SCRIPTS))

import review_bundle  # noqa: E402
import code_map_review_context  # noqa: E402
import independent_review_provenance as provenance  # noqa: E402
import task_scope_review  # noqa: E402


class FixtureHostReceipt:
    __slots__ = ("authority", "provenance")

    def __init__(self, authority: object, serialized_provenance: dict) -> None:
        self.authority = authority
        self.provenance = serialized_provenance


class FixtureHostReviewVerifier(provenance.HostReviewVerifier):
    """Test-only host adapter; production ships no default verifier."""

    def __init__(self, *, receipt_authority: object, **bindings) -> None:
        super().__init__(**bindings)
        self._receipt_authority = receipt_authority

    def verify_and_issue_context(self, host_receipt, bindings):
        if (
            not isinstance(host_receipt, FixtureHostReceipt)
            or host_receipt.authority is not self._receipt_authority
        ):
            raise ValueError("fixture_host_receipt_untrusted")
        if (
            bindings.repository_root != self.repository_root
            or bindings.repository_identity != self.repository_identity
            or bindings.project_slug != self.project_slug
            or bindings.task_identity != self.task_identity
            or bindings.scope_session_id != self.scope_session_id
        ):
            raise ValueError("fixture_host_binding_mismatch")
        serialized = host_receipt.provenance
        validation = provenance.validate_serialized_independent_review_provenance(
            serialized,
            required=True,
            expected_git_diff_sha256=bindings.git_diff_sha256,
            expected_task_diff_sha256=bindings.task_diff_sha256,
            expected_scope_session_id=bindings.scope_session_id,
            expected_changed_files=bindings.changed_files,
            expected_review_result_sha256=bindings.review_result_sha256,
            expected_review_status=bindings.review_status,
        )
        if not validation["schema_valid"] or validation["pass_eligible"]:
            raise ValueError("fixture_serialized_provenance_invalid")
        reviewer = serialized["reviewer_identity"]
        implementer = serialized["implementer_identity"]
        context = serialized["fresh_minimal_context"]
        review_evidence = serialized["review_evidence"]
        resolved_root, resolved_path = provenance._resolve_artifact_path(
            self.canonical_artifact_root, review_evidence["reference"]
        )
        document = provenance._read_evidence_document(
            resolved_path, review_evidence["artifact_sha256"]
        )
        expected_document = provenance.build_independent_review_evidence_document(
            evidence_id=review_evidence["evidence_id"],
            reviewer_id=reviewer["id"],
            reviewer_source=reviewer["source"],
            owner_id=review_evidence["owner_id"],
            owner_source=review_evidence["owner_source"],
            context_sha256=context["context_sha256"],
            git_diff_sha256=bindings.git_diff_sha256,
            task_diff_sha256=bindings.task_diff_sha256,
            scope_session_id=bindings.scope_session_id,
            review_result_sha256_value=bindings.review_result_sha256,
            status=bindings.review_status,
        )
        if dict(document) != expected_document:
            raise ValueError("fixture_evidence_content_mismatch")
        return self._issue_context(
            bindings=bindings,
            reviewer_id=reviewer["id"],
            reviewer_source=reviewer["source"],
            implementer_id=implementer["id"],
            implementer_source=implementer["source"],
            context_sha256=context["context_sha256"],
            evidence_id=review_evidence["evidence_id"],
            evidence_status=review_evidence["status"],
            evidence_owner_id=review_evidence["owner_id"],
            evidence_owner_source=review_evidence["owner_source"],
            artifact_path=resolved_path,
            artifact_sha256=review_evidence["artifact_sha256"],
            host_receipt_digest=hashlib.sha256(
                f"fixture:{id(host_receipt.authority)}".encode("ascii")
            ).hexdigest(),
        )


class RuntimeHostReviewVerifier(provenance.HostReviewVerifier):
    """Test host adapter that materializes evidence from runtime bindings."""

    def __init__(self, *, receipt_authority: object, artifact_path: Path, **bindings):
        super().__init__(**bindings)
        self._receipt_authority = receipt_authority
        self._artifact_path = artifact_path

    def verify_and_issue_context(self, host_receipt, bindings):
        if host_receipt is not self._receipt_authority:
            raise ValueError("runtime host receipt is untrusted")
        context_sha256 = provenance.fresh_minimal_context_sha256(
            git_diff_sha256=bindings.git_diff_sha256,
            task_diff_sha256=bindings.task_diff_sha256,
            scope_session_id=bindings.scope_session_id,
            included_files=bindings.changed_files,
        )
        document = provenance.build_independent_review_evidence_document(
            evidence_id="canonical-runtime-review",
            reviewer_id="runtime-reviewer-02",
            reviewer_source="host_agent_adapter",
            owner_id="runtime-reviewer-02",
            owner_source="host_agent_adapter",
            context_sha256=context_sha256,
            git_diff_sha256=bindings.git_diff_sha256,
            task_diff_sha256=bindings.task_diff_sha256,
            scope_session_id=bindings.scope_session_id,
            review_result_sha256_value=bindings.review_result_sha256,
            status=bindings.review_status,
        )
        content = json.dumps(
            document, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        self._artifact_path.parent.mkdir(parents=True, exist_ok=True)
        self._artifact_path.write_bytes(content)
        return self._issue_context(
            bindings=bindings,
            reviewer_id="runtime-reviewer-02",
            reviewer_source="host_agent_adapter",
            implementer_id="runtime-implementer-01",
            implementer_source="host_agent_adapter",
            context_sha256=context_sha256,
            evidence_id="canonical-runtime-review",
            evidence_status="pass",
            evidence_owner_id="runtime-reviewer-02",
            evidence_owner_source="host_agent_adapter",
            artifact_path=self._artifact_path.resolve(strict=True),
            artifact_sha256=hashlib.sha256(content).hexdigest(),
            host_receipt_digest=hashlib.sha256(
                f"runtime:{id(host_receipt)}".encode("ascii")
            ).hexdigest(),
        )


def valid_provenance(
    *,
    git_diff_sha256: str,
    task_diff_sha256: str,
    scope_session_id: str,
    changed_files: list[str],
    review_result: dict,
    artifact_sha256: str = "f" * 64,
    reference: str = "reviews/review-evidence-01.json",
) -> dict:
    return {
        "schema_version": provenance.PROVENANCE_SCHEMA_VERSION,
        "reviewer_identity": {
            "id": "agent-reviewer-02",
            "source": "host_agent_adapter",
        },
        "implementer_identity": {
            "id": "agent-implementer-01",
            "source": "host_agent_adapter",
        },
        "fresh_minimal_context": {
            "source": "verification_gate_review_bundle",
            "context_sha256": provenance.fresh_minimal_context_sha256(
                git_diff_sha256=git_diff_sha256,
                task_diff_sha256=task_diff_sha256,
                scope_session_id=scope_session_id,
                included_files=changed_files,
            ),
            "included_files": changed_files,
            "full_history_loaded": False,
            "raw_evidence_loaded_by_link_only": True,
        },
        "fixed_diff": {
            "source": "fixed_git_diff",
            "git_diff_sha256": git_diff_sha256,
            "task_diff_sha256": task_diff_sha256,
            "scope_session_id": scope_session_id,
        },
        "review_evidence": {
            "evidence_id": "review-evidence-01",
            "reference": reference,
            "owner_id": "agent-reviewer-02",
            "owner_source": "host_agent_adapter",
            "review_result_sha256": provenance.review_result_sha256(review_result),
            "artifact_sha256": artifact_sha256,
            "status": "pass",
        },
    }


def test_independent_review_provenance() -> int:
    schema = json.loads(PROVENANCE_SCHEMA.read_text(encoding="utf-8"))
    assert schema["properties"]["schema_version"]["const"] == provenance.PROVENANCE_SCHEMA_VERSION
    git_diff_sha256 = "a" * 64
    task_diff_sha256 = "b" * 64
    scope_session_id = "scope-session-0001"
    changed_files = ["src/feature.py"]
    review_result = {"status": "pass", "findings": []}
    candidate = valid_provenance(
        git_diff_sha256=git_diff_sha256,
        task_diff_sha256=task_diff_sha256,
        scope_session_id=scope_session_id,
        changed_files=changed_files,
        review_result=review_result,
    )

    def validate(value, *, required: bool = True):
        return provenance.validate_serialized_independent_review_provenance(
            value,
            required=required,
            expected_git_diff_sha256=git_diff_sha256,
            expected_task_diff_sha256=task_diff_sha256,
            expected_scope_session_id=scope_session_id,
            expected_changed_files=changed_files,
            expected_review_result_sha256=provenance.review_result_sha256(review_result),
            expected_review_status="pass",
        )

    positive = validate(candidate)
    assert positive["schema_valid"] is True
    assert positive["status"] == "schema_valid_untrusted"
    assert positive["authority"] == "none"
    assert positive["pass_eligible"] is False
    absent = validate(None, required=False)
    assert absent["status"] == "not_provided_untrusted"
    assert absent["pass_eligible"] is False
    deprecated = provenance.validate_independent_review_provenance(
        candidate,
        required=True,
        expected_git_diff_sha256=git_diff_sha256,
        expected_task_diff_sha256=task_diff_sha256,
        expected_scope_session_id=scope_session_id,
        expected_changed_files=changed_files,
        expected_review_result_sha256=provenance.review_result_sha256(review_result),
        expected_review_status="pass",
    )
    assert deprecated["deprecated_untrusted"] is True
    assert deprecated["schema_valid"] is True
    assert deprecated["pass_eligible"] is False
    negative_cases = {
        "independent_review_provenance_missing": None,
        "reviewer_not_independent": deepcopy(candidate),
        "caller_relationship_assertion_forbidden": deepcopy(candidate),
        "review_evidence_owner_mismatch": deepcopy(candidate),
        "git_diff_sha256_mismatch": deepcopy(candidate),
        "task_diff_sha256_mismatch": deepcopy(candidate),
        "fresh_minimal_context_loaded_full_history": deepcopy(candidate),
        "fresh_minimal_context_raw_evidence_not_link_only": deepcopy(candidate),
    }
    negative_cases["reviewer_not_independent"]["reviewer_identity"] = deepcopy(
        candidate["implementer_identity"]
    )
    negative_cases["caller_relationship_assertion_forbidden"]["relationship"] = "independent"
    negative_cases["review_evidence_owner_mismatch"]["review_evidence"]["owner_id"] = "other"
    negative_cases["git_diff_sha256_mismatch"]["fixed_diff"]["git_diff_sha256"] = "c" * 64
    negative_cases["task_diff_sha256_mismatch"]["fixed_diff"]["task_diff_sha256"] = "c" * 64
    negative_cases["fresh_minimal_context_loaded_full_history"]["fresh_minimal_context"][
        "full_history_loaded"
    ] = True
    negative_cases["fresh_minimal_context_raw_evidence_not_link_only"]["fresh_minimal_context"][
        "raw_evidence_loaded_by_link_only"
    ] = False
    for reason, value in negative_cases.items():
        result = validate(value)
        assert result["schema_valid"] is False, reason
        assert result["pass_eligible"] is False, reason
        assert reason in result["reasons"], (reason, result["reasons"])
    return 3 + len(negative_cases)


def test_review_bundle_provenance_gate() -> tuple[int, int]:
    with tempfile.TemporaryDirectory() as temporary:
        workspace = Path(temporary)
        root = workspace / "repository"
        artifact_root = workspace / "artifacts"
        artifact_path = artifact_root / "reviews" / "review-evidence-01.json"
        root.mkdir()
        artifact_path.parent.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(
            ["git", "config", "user.email", "selftest@example.invalid"],
            cwd=root,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Selftest"], cwd=root, check=True
        )
        target = root / "feature.py"
        target.write_text("VALUE = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "feature.py"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "baseline"], cwd=root, check=True)
        target.write_text("VALUE = 2\n", encoding="utf-8")

        task_diff_sha256 = "b" * 64
        scope_session_id = "scope-session-0001"
        evidence = review_bundle.build_diff_evidence(
            root,
            {"kind": "local"},
            authoritative_task_diff_sha256=task_diff_sha256,
        )
        package = {
            "review_target": {"kind": "local"},
            "task_contract": {
                "primary_goal": "change the value",
                "acceptance": [
                    {
                        "id": "A1",
                        "criterion": "value is changed",
                        "status": "met",
                        "observed_behavior": "VALUE is 2",
                    }
                ],
            },
            "scope_audit": {
                "status": "in_scope",
                "scope_session_id": scope_session_id,
                "task_diff_sha256": task_diff_sha256,
                "actual_changed_files": ["feature.py"],
                "claimed_changed_files": ["feature.py"],
                "changed_file_claim_matches": True,
                "file_results": [
                    {
                        "file": "feature.py",
                        "status": "in_scope",
                        "reason": "initial_scope",
                        "acceptance_id": "A1",
                    }
                ],
            },
            "verification_audit": {"status": "pass"},
            "semantic_diff_evidence": {
                "annotations": [
                    {
                        "file": "feature.py",
                        "hunk_id": evidence["hunks"][0]["hunk_id"],
                        "marker": "mapped",
                        "acceptance_id": "A1",
                        "summary": "changes requested value",
                        "tags": [],
                        "review_source": "fixed_diff",
                    }
                ]
            },
        }
        global_review_result = {"status": "pass", "findings": []}
        low_risk = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
        )
        assert low_risk["status"] == "pass", low_risk
        assert low_risk["independent_review_provenance"]["status"] == "not_required"

        context_sha256 = provenance.fresh_minimal_context_sha256(
            git_diff_sha256=evidence["git_diff_sha256"],
            task_diff_sha256=task_diff_sha256,
            scope_session_id=scope_session_id,
            included_files=["feature.py"],
        )
        evidence_document = provenance.build_independent_review_evidence_document(
            evidence_id="review-evidence-01",
            reviewer_id="agent-reviewer-02",
            reviewer_source="host_agent_adapter",
            owner_id="agent-reviewer-02",
            owner_source="host_agent_adapter",
            context_sha256=context_sha256,
            git_diff_sha256=evidence["git_diff_sha256"],
            task_diff_sha256=task_diff_sha256,
            scope_session_id=scope_session_id,
            review_result_sha256_value=provenance.review_result_sha256(
                global_review_result
            ),
            status="pass",
        )
        evidence_bytes = json.dumps(
            evidence_document, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        artifact_path.write_bytes(evidence_bytes)
        serialized_provenance = valid_provenance(
            git_diff_sha256=evidence["git_diff_sha256"],
            task_diff_sha256=task_diff_sha256,
            scope_session_id=scope_session_id,
            changed_files=["feature.py"],
            review_result=global_review_result,
            artifact_sha256=hashlib.sha256(evidence_bytes).hexdigest(),
        )

        package["global_review_options"] = {"high_risk": True}
        missing = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result={
                **global_review_result,
                "independent_review_provenance": serialized_provenance,
            },
        )
        assert missing["status"] == "inconclusive", missing
        assert {
            "host_review_verifier_missing",
            "serialized_provenance_not_authority",
            "trusted_independent_review_context_missing",
        } <= set(missing["independent_review_provenance"]["reasons"])

        try:
            provenance.create_trusted_independent_review_context(
                serialized_provenance,
                artifact_root=artifact_root,
                expected_git_diff_sha256=evidence["git_diff_sha256"],
                expected_task_diff_sha256=task_diff_sha256,
                expected_scope_session_id=scope_session_id,
                expected_changed_files=["feature.py"],
                expected_review_result_sha256=provenance.review_result_sha256(
                    global_review_result
                ),
                expected_review_status="pass",
            )
        except RuntimeError as exc:
            assert str(exc) == "public_context_factory_disabled"
        else:
            raise AssertionError("production public factory must remain disabled")

        canonical_root, repository_identity, project_slug = (
            review_bundle.canonical_repository_bindings(root)
        )
        bindings = provenance.ExpectedIndependentReviewBindings(
            repository_root=canonical_root,
            repository_identity=repository_identity,
            project_slug=project_slug,
            task_identity=scope_session_id,
            scope_session_id=scope_session_id,
            git_diff_sha256=evidence["git_diff_sha256"],
            task_diff_sha256=task_diff_sha256,
            changed_files=("feature.py",),
            review_result_sha256=provenance.review_result_sha256(
                global_review_result
            ),
            review_status="pass",
        )
        receipt_authority = object()
        verifier = FixtureHostReviewVerifier(
            receipt_authority=receipt_authority,
            canonical_artifact_root=artifact_root.resolve(strict=True),
            repository_root=canonical_root,
            repository_identity=repository_identity,
            project_slug=project_slug,
            task_identity=scope_session_id,
            scope_session_id=scope_session_id,
        )
        registry = provenance.HostReviewRegistry(
            canonical_artifact_root=artifact_root.resolve(strict=True),
            repository_root=canonical_root,
            repository_identity=repository_identity,
            project_slug=project_slug,
            task_identity=scope_session_id,
            scope_session_id=scope_session_id,
        )
        registry.register(verifier)
        receipt = FixtureHostReceipt(receipt_authority, serialized_provenance)
        trusted_context = verifier.verify_and_issue_context(receipt, bindings)
        try:
            json.dumps(trusted_context)
        except TypeError:
            pass
        else:
            raise AssertionError("trusted context must not be JSON serializable")

        accepted = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier=verifier,
            host_review_receipt=receipt,
        )
        assert accepted["status"] == "pass", accepted
        assert accepted["independent_review_provenance"]["status"] == "pass"

        fake_verifier = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier={"artifact_root": str(artifact_root)},
            host_review_receipt=receipt,
        )
        assert "host_review_verifier_untrusted" in fake_verifier[
            "independent_review_provenance"
        ]["reasons"]

        unregistered_verifier = FixtureHostReviewVerifier(
            receipt_authority=receipt_authority,
            canonical_artifact_root=artifact_root.resolve(strict=True),
            repository_root=canonical_root,
            repository_identity=repository_identity,
            project_slug=project_slug,
            task_identity=scope_session_id,
            scope_session_id=scope_session_id,
        )
        unregistered = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier=unregistered_verifier,
            host_review_receipt=receipt,
        )
        assert "host_review_verifier_not_registered" in unregistered[
            "independent_review_provenance"
        ]["reasons"]

        serialized_receipt = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier=verifier,
            host_review_receipt={"authority": "forged"},
        )
        assert "serialized_host_review_receipt_not_authority" in serialized_receipt[
            "independent_review_provenance"
        ]["reasons"]

        wrong_binding_verifier = FixtureHostReviewVerifier(
            receipt_authority=receipt_authority,
            canonical_artifact_root=artifact_root.resolve(strict=True),
            repository_root=canonical_root,
            repository_identity="0" * 64,
            project_slug=project_slug,
            task_identity=scope_session_id,
            scope_session_id=scope_session_id,
        )
        wrong_binding_registry = provenance.HostReviewRegistry(
            canonical_artifact_root=artifact_root.resolve(strict=True),
            repository_root=canonical_root,
            repository_identity="0" * 64,
            project_slug=project_slug,
            task_identity=scope_session_id,
            scope_session_id=scope_session_id,
        )
        wrong_binding_registry.register(wrong_binding_verifier)
        wrong_binding = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=wrong_binding_registry,
            trusted_host_review_verifier=wrong_binding_verifier,
            host_review_receipt=receipt,
        )
        assert "host_verifier_repository_identity_mismatch" in wrong_binding[
            "independent_review_provenance"
        ]["reasons"]

        forged_context = provenance.TrustedIndependentReviewContext(
            **{field: getattr(trusted_context, field) for field in (
                "reviewer_id", "reviewer_source", "implementer_id",
                "implementer_source", "context_sha256", "git_diff_sha256",
                "task_diff_sha256", "scope_session_id", "changed_files",
                "evidence_id", "evidence_status", "evidence_owner_id",
                "evidence_owner_source", "review_result_sha256", "artifact_root",
                "artifact_path", "artifact_sha256", "repository_root",
                "repository_identity", "project_slug", "task_identity",
                "host_receipt_digest", "receipt_digest"
            )},
            _authority=provenance._TRUSTED_FACTORY_AUTHORITY,
        )
        try:
            review_bundle.run_review_bundle(
                package,
                repository_root=root,
                global_review_result=global_review_result,
                trusted_independent_review_context=forged_context,
            )
        except TypeError:
            pass
        else:
            raise AssertionError("legacy direct-context API must not exist")

        original_bytes = artifact_path.read_bytes()
        artifact_path.write_text('{"tampered":true}', encoding="utf-8")
        tampered = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier=verifier,
            host_review_receipt=receipt,
        )
        assert tampered["status"] == "inconclusive", tampered
        assert "host_review_verification_failed" in tampered[
            "independent_review_provenance"
        ]["reasons"]
        artifact_path.write_bytes(original_bytes)

        wrong_authority = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier=verifier,
            host_review_receipt=FixtureHostReceipt(object(), serialized_provenance),
        )
        assert "host_review_verification_failed" in wrong_authority[
            "independent_review_provenance"
        ]["reasons"]

        missing_serialized = deepcopy(serialized_provenance)
        missing_serialized["review_evidence"]["reference"] = "reviews/missing.json"
        missing_artifact = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier=verifier,
            host_review_receipt=FixtureHostReceipt(
                receipt_authority, missing_serialized
            ),
        )
        assert "host_review_verification_failed" in missing_artifact[
            "independent_review_provenance"
        ]["reasons"]

        escaped_serialized = deepcopy(serialized_provenance)
        escaped_serialized["review_evidence"]["reference"] = "../outside.json"
        escaped_artifact = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier=verifier,
            host_review_receipt=FixtureHostReceipt(
                receipt_authority, escaped_serialized
            ),
        )
        assert "host_review_verification_failed" in escaped_artifact[
            "independent_review_provenance"
        ]["reasons"]

        wrong_digest_serialized = deepcopy(serialized_provenance)
        wrong_digest_serialized["review_evidence"]["artifact_sha256"] = "0" * 64
        wrong_digest = review_bundle.run_review_bundle(
            package,
            repository_root=root,
            global_review_result=global_review_result,
            trusted_host_review_registry=registry,
            trusted_host_review_verifier=verifier,
            host_review_receipt=FixtureHostReceipt(
                receipt_authority, wrong_digest_serialized
            ),
        )
        assert "host_review_verification_failed" in wrong_digest[
            "independent_review_provenance"
        ]["reasons"]

        symlink_cases = 0
        outside = workspace / "outside.json"
        outside.write_bytes(original_bytes)
        link_path = artifact_root / "reviews" / "linked-evidence.json"
        try:
            link_path.symlink_to(outside)
        except OSError:
            pass
        else:
            linked_serialized = deepcopy(serialized_provenance)
            linked_serialized["review_evidence"]["reference"] = (
                "reviews/linked-evidence.json"
            )
            linked = review_bundle.run_review_bundle(
                package,
                repository_root=root,
                global_review_result=global_review_result,
                trusted_host_review_registry=registry,
                trusted_host_review_verifier=verifier,
                host_review_receipt=FixtureHostReceipt(
                    receipt_authority, linked_serialized
                ),
            )
            assert "host_review_verification_failed" in linked[
                "independent_review_provenance"
            ]["reasons"]
            symlink_cases = 1
    return 13 + symlink_cases, 1 - symlink_cases


def test_canonical_runtime_host_review() -> int:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "canonical-runtime-project"
        root.mkdir()
        subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
        subprocess.run(
            ["git", "config", "user.email", "review@example.invalid"],
            cwd=root,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Review Runtime"],
            cwd=root,
            check=True,
        )
        (root / ".gitignore").write_text(
            "codex_artifact/\nverification-contract.json\n", encoding="utf-8"
        )
        (root / "feature.py").write_text("value = 'baseline'\n", encoding="utf-8")
        (root / "verify_runtime.py").write_text(
            "print('VERIFIED')\n", encoding="utf-8"
        )
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(
            ["git", "commit", "-m", "baseline"],
            cwd=root,
            check=True,
            capture_output=True,
        )

        runtime_dir = VERIFICATION_RUNTIME.parent
        if str(runtime_dir) not in sys.path:
            sys.path.insert(0, str(runtime_dir))
        spec = importlib.util.spec_from_file_location(
            "wuyong_canonical_verification_runtime_selftest",
            VERIFICATION_RUNTIME,
        )
        assert spec is not None and spec.loader is not None
        runtime = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = runtime
        spec.loader.exec_module(runtime)
        gate = runtime._load_gate()
        acceptance = [
            {
                "id": "A1",
                "criterion": "canonical host Review and verifier pass",
                "status": "pass",
                "command_ids": ["verify-runtime"],
                "evidence_ids": ["verify-runtime-output"],
            }
        ]
        created = gate.scope_guard.create_session(
            root,
            {
                "primary_goal": "change feature with required independent Review",
                "acceptance": acceptance,
                "expected_write_paths": ["feature.py"],
                "no_touch": [],
                "change_budget": {
                    "expected_files": ["feature.py"],
                    "expected_module_roots": [],
                    "expected_module_count": 1,
                    "material_expansion_signals": [],
                },
            },
        )
        (root / "feature.py").write_text("value = 'changed'\n", encoding="utf-8")
        contract = {
            "acceptance_criteria": acceptance,
            "commands": [
                {
                    "id": "verify-runtime",
                    "argv": [sys.executable, str(root / "verify_runtime.py")],
                    "evidence_id": "verify-runtime-output",
                    "oracle": {"type": "output_contains", "all": ["VERIFIED"]},
                    "timeout_seconds": 10,
                }
            ],
            "claimed_changed_files": ["feature.py"],
            "allowed_paths": [str(root)],
            "primary_goal": "change feature with required independent Review",
            "scope_session_id": created["scope_session_id"],
            "scope_contract_sha256": created["scope_contract_sha256"],
            "expected_write_paths": ["feature.py"],
            "expected_write_roots": [],
            "no_touch": [],
            "authorized_dirty_files": [],
            "authorized_dirty_file_reason": {},
            "authorized_scope_expansions": [],
            "change_scope_map": [
                {
                    "file": "feature.py",
                    "acceptance_id": "A1",
                    "reason": "requested_change",
                    "authorization_source": "initial_scope_lock",
                }
            ],
            "independent_review_required": True,
        }
        route_engine = runtime._load_route_engine()
        contract["independent_review_requirement"] = (
            route_engine._independent_review_requirement(
                "direct-task",
                contract["primary_goal"],
            )
        )
        artifact_root = root / "codex_artifact"
        artifact_root.mkdir()
        contract_path = artifact_root / "verification-contract.json"
        contract_path.write_text(json.dumps(contract), encoding="utf-8")
        route_capability = route_engine._issue_host_route_admission(
            primary_route_id="direct-task",
            user_text=contract["primary_goal"],
            verification_binding=runtime.host_route_admission_binding(
                contract_path,
                root,
            ),
        )
        canonical_root, repository_identity, project_slug = (
            review_bundle.canonical_repository_bindings(root)
        )
        registry = provenance.HostReviewRegistry(
            canonical_artifact_root=artifact_root,
            repository_root=canonical_root,
            repository_identity=repository_identity,
            project_slug=project_slug,
            task_identity=created["scope_session_id"],
            scope_session_id=created["scope_session_id"],
        )
        authority = object()
        verifier = RuntimeHostReviewVerifier(
            receipt_authority=authority,
            artifact_path=artifact_root / "reviews" / "canonical-runtime.json",
            canonical_artifact_root=artifact_root.resolve(strict=True),
            repository_root=canonical_root,
            repository_identity=repository_identity,
            project_slug=project_slug,
            task_identity=created["scope_session_id"],
            scope_session_id=created["scope_session_id"],
        )
        registry.register(verifier)
        result = runtime.run_and_evaluate(
            contract_path,
            root,
            root,
            host_route_admission_capability=route_capability,
            host_review_registry=registry,
            host_review_verifier=verifier,
            host_review_receipt=authority,
            host_review_result={"status": "pass", "findings": []},
        )
        assert result["completion_decision"] == "pass", result
        assert result["independent_review"]["status"] == "pass", result
        assert result["independent_review_provenance"]["pass_eligible"] is True
        assert result["route_review_admission_validation"]["pass_eligible"] is True
        assert result["command_results"], result
        assert result["accepted_evidence"], result

        def issue_route_capability(bound_contract: dict) -> object:
            contract_path.write_text(json.dumps(bound_contract), encoding="utf-8")
            return route_engine._issue_host_route_admission(
                primary_route_id="direct-task",
                user_text=bound_contract["primary_goal"],
                verification_binding=runtime.host_route_admission_binding(
                    contract_path,
                    root,
                ),
            )

        def run_contract(candidate: dict, capability: object) -> dict:
            contract_path.write_text(json.dumps(candidate), encoding="utf-8")
            return runtime.run_and_evaluate(
                contract_path,
                root,
                root,
                host_route_admission_capability=capability,
                host_review_registry=registry,
                host_review_verifier=verifier,
                host_review_receipt=authority,
                host_review_result={"status": "pass", "findings": []},
            )

        def mutate_acceptance(candidate: dict) -> None:
            candidate["acceptance_criteria"][0]["criterion"] = (
                "caller weakened the admitted acceptance"
            )

        def mutate_command(candidate: dict) -> None:
            candidate["commands"][0]["argv"].append("--caller-tampered")

        def mutate_oracle(candidate: dict) -> None:
            candidate["commands"][0]["oracle"]["none"] = [
                "THIS_TOKEN_IS_NOT_PRINTED"
            ]

        def mutate_timeout(candidate: dict) -> None:
            candidate["commands"][0]["timeout_seconds"] = 9

        def mutate_root(candidate: dict) -> None:
            candidate["allowed_paths"].append(
                str(Path(candidate["allowed_paths"][0]) / "caller-added-root")
            )

        def mutate_evidence(candidate: dict) -> None:
            candidate["commands"][0]["evidence_id"] = "caller-evidence-id"
            candidate["acceptance_criteria"][0]["evidence_ids"] = [
                "caller-evidence-id"
            ]

        full_contract_tamper_cases = {
            "acceptance": mutate_acceptance,
            "command": mutate_command,
            "oracle": mutate_oracle,
            "timeout": mutate_timeout,
            "root": mutate_root,
            "evidence": mutate_evidence,
        }
        for case_name, mutate in full_contract_tamper_cases.items():
            case_root = Path(temporary) / f"route-tamper-{case_name}"
            case_root.mkdir()
            subprocess.run(
                ["git", "init"], cwd=case_root, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "config", "user.email", "review@example.invalid"],
                cwd=case_root,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Review Runtime"],
                cwd=case_root,
                check=True,
            )
            (case_root / ".gitignore").write_text(
                "verification-contract.json\n", encoding="utf-8"
            )
            (case_root / "verify_runtime.py").write_text(
                "print('VERIFIED')\n", encoding="utf-8"
            )
            subprocess.run(["git", "add", "."], cwd=case_root, check=True)
            subprocess.run(
                ["git", "commit", "-m", "baseline"],
                cwd=case_root,
                check=True,
                capture_output=True,
            )
            case_goal = f"read-only route binding check for {case_name}"
            admitted_contract = {
                "acceptance_criteria": [
                    {
                        "id": "A1",
                        "criterion": "canonical route binding remains intact",
                        "status": "pass",
                        "command_ids": ["verify-runtime"],
                        "evidence_ids": ["verify-runtime-output"],
                    }
                ],
                "commands": [
                    {
                        "id": "verify-runtime",
                        "argv": [
                            sys.executable,
                            str(case_root / "verify_runtime.py"),
                        ],
                        "evidence_id": "verify-runtime-output",
                        "oracle": {
                            "type": "output_contains",
                            "all": ["VERIFIED"],
                        },
                        "timeout_seconds": 10,
                    }
                ],
                "claimed_changed_files": [],
                "allowed_paths": [str(case_root)],
                "primary_goal": case_goal,
                "independent_review_required": False,
                "independent_review_requirement": (
                    route_engine._independent_review_requirement(
                        "direct-task",
                        case_goal,
                    )
                ),
            }
            case_contract_path = case_root / "verification-contract.json"
            case_contract_path.write_text(
                json.dumps(admitted_contract), encoding="utf-8"
            )
            admitted_binding = runtime.host_route_admission_binding(
                case_contract_path,
                case_root,
            )
            route_capability = route_engine._issue_host_route_admission(
                primary_route_id="direct-task",
                user_text=case_goal,
                verification_binding=admitted_binding,
            )
            tampered_contract = deepcopy(admitted_contract)
            mutate(tampered_contract)
            case_contract_path.write_text(
                json.dumps(tampered_contract), encoding="utf-8"
            )
            tampered_result = runtime.run_and_evaluate(
                case_contract_path,
                case_root,
                case_root,
                host_route_admission_capability=route_capability,
            )
            assert tampered_result["completion_decision"] != "pass", (
                case_name,
                tampered_result,
            )
            route_validation = tampered_result.get(
                "route_review_admission_validation"
            )
            assert isinstance(route_validation, dict), (
                case_name,
                tampered_result,
            )
            assert route_validation.get("pass_eligible", False) is False, (
                case_name,
                tampered_result,
            )
            assert route_validation.get("status") == "missing", (
                case_name,
                tampered_result,
            )
            assert route_validation.get("authority") == "missing", (
                case_name,
                tampered_result,
            )
            assert tampered_result.get("scope_session_lifecycle") == (
                "temporary-closed"
            ), (case_name, tampered_result)
            assert route_engine._consume_host_route_admission(
                route_capability,
                admitted_binding,
            ) is None, (case_name, "route capability was not consumed")

        invalid_contract_cases: dict[str, tuple[dict, str]] = {}

        caller_fake_results = deepcopy(contract)
        caller_fake_results["command_results"] = [
            {"command_id": "verify-runtime", "exit_code": 0, "status": "pass"}
        ]
        invalid_contract_cases["caller_fake_command_results"] = (
            caller_fake_results,
            "rejects caller-supplied command_results",
        )

        caller_fake_evidence = deepcopy(contract)
        caller_fake_evidence["evidence"] = [
            {
                "id": "verify-runtime-output",
                "reference": "missing/caller-evidence.json",
                "status": "pass",
            }
        ]
        invalid_contract_cases["caller_fake_or_missing_evidence"] = (
            caller_fake_evidence,
            "rejects caller-supplied evidence",
        )

        missing_command_evidence = deepcopy(contract)
        del missing_command_evidence["commands"][0]["evidence_id"]
        invalid_contract_cases["missing_command_evidence_id"] = (
            missing_command_evidence,
            "evidence_id must be present",
        )

        missing_acceptance_evidence = deepcopy(contract)
        missing_acceptance_evidence["acceptance_criteria"][0]["evidence_ids"] = []
        invalid_contract_cases["missing_acceptance_evidence_mapping"] = (
            missing_acceptance_evidence,
            "evidence_ids must be a unique non-empty string array",
        )

        blocked_acceptance = deepcopy(contract)
        blocked_acceptance["acceptance_criteria"][0]["status"] = "blocked"
        invalid_contract_cases["blocked_acceptance_cannot_pass"] = (
            blocked_acceptance,
            "invalid id, criterion, or status",
        )

        for case_name, (candidate, expected_error) in invalid_contract_cases.items():
            route_capability = issue_route_capability(candidate)
            try:
                run_contract(candidate, route_capability)
            except runtime.VerificationRuntimeError as exc:
                assert expected_error in str(exc), (case_name, str(exc))
            else:
                raise AssertionError(f"{case_name} must fail closed before PASS")
    return 1 + len(full_contract_tamper_cases) + len(invalid_contract_cases)

def main() -> int:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    required = set(schema.get("required", []))
    expected_required = {
        "schema_version",
        "status",
        "review_type",
        "compliance_status",
        "findings",
        "semantic_hunks",
        "combined_review",
    }
    assert expected_required <= required, sorted(expected_required - required)

    fixture_paths = sorted(FIXTURES.glob("*.json"))
    assert len(fixture_paths) == 12, len(fixture_paths)
    for fixture_path in fixture_paths:
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        result = task_scope_review.review_task_scope(
            fixture["input"], fixture_id=fixture["fixture_id"]
        )
        expected = fixture["expected"]
        assert result["compliance_status"] == expected["compliance_status"], fixture_path.name
        assert result["combined_review"]["final_status"] == expected["combined_status"], fixture_path.name
        finding_types = sorted(item["finding_type"] for item in result["findings"])
        assert finding_types == sorted(expected["finding_types"]), fixture_path.name
        semantic_markers = sorted(item["marker"] for item in result["semantic_hunks"])
        assert semantic_markers == sorted(expected["semantic_markers"]), fixture_path.name

    assert review_bundle.stable_sha256(b"verification-gate") == hashlib.sha256(
        b"verification-gate"
    ).hexdigest()
    no_map = code_map_review_context.no_map_context()
    assert no_map["code_map_status"] == "not_provided"
    assert no_map["code_map_input"] == {"kind": "none", "path": ""}
    assert no_map["review_downgrade_rules"]
    unavailable_args = code_map_review_context.parse_args(
        ["--code-map-json", str(MODULE_ROOT / "does-not-exist.json")]
    )
    unavailable = code_map_review_context.build_context(unavailable_args)
    assert unavailable["code_map_status"] == "unavailable"
    assert unavailable["queries"][0]["problems"] == ["file not found"]
    local_args, kind = review_bundle.target_diff_args({"kind": "local"})
    assert kind == "local"
    assert local_args == ["diff", "--no-ext-diff", "--unified=3", "--binary", "HEAD", "--"]
    provenance_cases = test_independent_review_provenance()
    bundle_cases, bundle_skipped = test_review_bundle_provenance_gate()
    canonical_runtime_cases = test_canonical_runtime_host_review()
    print(
        json.dumps(
            {
                "status": "PASS",
                "fixtures": len(fixture_paths),
                "code_map_context": 2,
                "independent_review_provenance_cases": provenance_cases,
                "review_bundle_provenance_cases": bundle_cases,
                "review_bundle_provenance_skipped": bundle_skipped,
                "canonical_runtime_host_review_cases": canonical_runtime_cases,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
