#!/usr/bin/env python3
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "wuyong-task-wizard" / "internal-runtime" / "decision-graph"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


DG = load_module("decision_graph_selftest_runtime", PACKAGE / "decision_graph.py")
WORKFLOW = DG.workflow_runtime()
T0 = "2026-08-19T00:00:00Z"
T1 = "2026-08-19T00:01:00Z"
T2 = "2026-08-19T00:02:00Z"
SHA_A = "a" * 64
SHA_B = "b" * 64


def task_ref(identifier: str = "T1") -> dict:
    return {"owner": "wuyong-workflow-runtime", "canonical_id": identifier}


def claim_ref(identifier: str = "C1") -> dict:
    return {"owner": "wuyong-business-map", "canonical_id": identifier}


def work_unit_ref(identifier: str = "W1") -> dict:
    return {"owner": "wuyong-workflow-runtime", "canonical_id": identifier}


def artifact_ref(identifier: str = "A1", digest: str = SHA_A) -> dict:
    return {
        "owner": "wuyong-artifact-provenance",
        "canonical_id": identifier,
        "sha256": digest,
    }


def verification_ref(
    identifier: str = "V1", status: str = "pass", digest: str = SHA_A
) -> dict:
    return {
        "owner": "wuyong-verification-gate",
        "canonical_id": identifier,
        "sha256": digest,
        "status": status,
        "ref_kind": "acceptance_criterion",
    }


def policy_ref(identifier: str, digest: str) -> dict:
    return {
        "owner": "wuyong-policy-enforcer",
        "canonical_id": identifier,
        "sha256": digest,
    }


def empty() -> dict:
    return DG.empty_store(
        "decision-graph-selftest",
        {"workflow_id": "wf-selftest", "run_id": "run-selftest"},
        created_at=T0,
    )


def closure() -> tuple[dict, dict[str, str]]:
    store = empty()
    store, claim_id = DG.register_node(
        store, node_type="Claim", canonical_ref=claim_ref(), created_at=T0
    )
    store, decision_id = DG.record_decision(
        store,
        decision_key="compatibility-check-1",
        category="compatibility_verification",
        authority="accepted",
        task_ref=task_ref(),
        created_at=T0,
        rationale_summary="Compatibility verification is required.",
        basis_refs=[claim_id],
        outcome={
            "kind": "run_compatibility_tests",
            "summary": "Run the public API compatibility suite.",
        },
        metadata={
            "task_type": "api_change",
            "affected_paths": ["src/public_api.py"],
            "tags": ["compatibility", "public-api"],
            "context_summary": "A public API signature changed.",
        },
    )
    store, work_unit_id = DG.register_node(
        store, node_type="WorkUnit", canonical_ref=work_unit_ref(), created_at=T0
    )
    store, artifact_id = DG.register_node(
        store, node_type="Artifact", canonical_ref=artifact_ref(), created_at=T0
    )
    store, verification_id = DG.register_node(
        store,
        node_type="Verification",
        canonical_ref=verification_ref(),
        created_at=T0,
    )
    for edge_type, source_id, target_id in (
        ("CAUSES", decision_id, work_unit_id),
        ("PRODUCED", work_unit_id, artifact_id),
        ("VERIFIED_BY", artifact_id, verification_id),
    ):
        store, _ = DG.add_relationship(
            store,
            edge_type=edge_type,
            source_id=source_id,
            target_id=target_id,
            created_at=T0,
        )
    return store, {
        "claim": claim_id,
        "decision": decision_id,
        "work_unit": work_unit_id,
        "artifact": artifact_id,
        "verification": verification_id,
    }


def contract(workflow_id: str = "wf-decision", run_id: str = "run-decision") -> dict:
    return {
        "workflow_id": workflow_id,
        "source_run_id": run_id,
        "admission_id": f"admission-{workflow_id}",
        "primary_goal": "exercise Decision Graph integration",
        "primary_output": "deterministic graph records",
        "allowed_reads": ["src", "tests"],
        "allowed_writes": ["src"],
        "allowed_files": ["src", "tests"],
        "no_touch": [".git", "secrets"],
        "max_iterations": 10,
        "same_failure_limit": 3,
        "no_progress_limit": 2,
        "auto_commit_policy": "forbidden",
        "auto_push_policy": "forbidden",
        "snapshot_binding": {"snapshot_revision": 1, "snapshot_digest": SHA_A},
        "work_units": [
            {
                "work_unit_id": "W1",
                "depends_on": [],
                "allowed_paths": ["src/one.py"],
                "acceptance": ["unit accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            }
        ],
    }


class DecisionSchemaTests(unittest.TestCase):
    def test_json_schemas_are_draft_2020_12_and_valid_decision_passes(self) -> None:
        for name in (
            "decision-record.schema.json",
            "decision-graph-store.schema.json",
            "decision-graph-projection.schema.json",
        ):
            schema = json.loads((PACKAGE / name).read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
        store, ids = closure()
        decision = next(
            item
            for item in store["records"]
            if item.get("record_type") == "decision" and item["decision_id"] == ids["decision"]
        )
        schema = json.loads(
            (PACKAGE / "decision-record.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual([], list(Draft202012Validator(schema).iter_errors(decision)))

    def test_missing_basis_is_rejected(self) -> None:
        with self.assertRaisesRegex(DG.DecisionGraphError, "basis_refs"):
            DG.record_decision(
                empty(),
                decision_key="bad-basis",
                category="verification_strategy",
                authority="proposed",
                task_ref=task_ref(),
                created_at=T0,
                rationale_summary="A summary.",
                basis_refs=[],
                outcome={"kind": "run_tests", "summary": "Run tests."},
            )

    def test_single_character_category_and_outcome_kind_match_runtime_grammar(self) -> None:
        store, claim_id = DG.register_node(
            empty(), node_type="Claim", canonical_ref=claim_ref(), created_at=T0
        )
        store, decision_id = DG.record_decision(
            store,
            decision_key="single-character-schema-values",
            category="a",
            authority="proposed",
            task_ref=task_ref(),
            created_at=T0,
            rationale_summary="A bounded one-character value exercises the schema boundary.",
            basis_refs=[claim_id],
            outcome={"kind": "b", "summary": "A valid planned outcome."},
        )
        decision = next(
            item
            for item in store["records"]
            if item.get("record_type") == "decision"
            and item["decision_id"] == decision_id
        )
        schema = json.loads(
            (PACKAGE / "decision-record.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual([], list(Draft202012Validator(schema).iter_errors(decision)))

    def test_identical_decision_record_is_idempotent(self) -> None:
        store, claim_id = DG.register_node(
            empty(), node_type="Claim", canonical_ref=claim_ref(), created_at=T0
        )
        arguments = {
            "decision_key": "idempotent-decision",
            "category": "verification_strategy",
            "authority": "accepted",
            "task_ref": task_ref(),
            "created_at": T0,
            "rationale_summary": "Compatibility verification is required.",
            "basis_refs": [claim_id],
            "outcome": {"kind": "run_tests", "summary": "Run tests."},
        }
        recorded, decision_id = DG.record_decision(store, **arguments)
        replayed, replay_id = DG.record_decision(recorded, **arguments)
        self.assertEqual(decision_id, replay_id)
        self.assertEqual(recorded, replayed)

    def test_forbidden_reasoning_field_is_recursively_rejected(self) -> None:
        store, claim_id = DG.register_node(
            empty(), node_type="Claim", canonical_ref=claim_ref(), created_at=T0
        )
        with self.assertRaisesRegex(DG.DecisionGraphError, "forbidden reasoning"):
            DG.record_decision(
                store,
                decision_key="bad-reasoning",
                category="verification_strategy",
                authority="proposed",
                task_ref=task_ref(),
                created_at=T0,
                rationale_summary="A public summary.",
                basis_refs=[claim_id],
                outcome={"kind": "run_tests", "summary": "Run tests."},
                metadata={"hiddenReasoning": "must never persist"},
            )

    def test_artifact_reference_requires_digest(self) -> None:
        with self.assertRaisesRegex(DG.DecisionGraphError, "requires sha256"):
            DG.register_node(
                empty(),
                node_type="Artifact",
                canonical_ref={
                    "owner": "wuyong-artifact-provenance",
                    "canonical_id": "A1",
                },
                created_at=T0,
            )

    def test_unknown_edge_and_invalid_endpoint_are_rejected(self) -> None:
        store, ids = closure()
        with self.assertRaisesRegex(DG.DecisionGraphError, "unknown edge type"):
            DG.add_relationship(
                store,
                edge_type="MODEL_INVENTED_EDGE",
                source_id=ids["decision"],
                target_id=ids["work_unit"],
                created_at=T1,
            )
        with self.assertRaisesRegex(DG.DecisionGraphError, "invalid PRODUCED endpoints"):
            DG.add_relationship(
                store,
                edge_type="PRODUCED",
                source_id=ids["decision"],
                target_id=ids["artifact"],
                created_at=T1,
            )
        with self.assertRaisesRegex(DG.DecisionGraphError, "unknown target node"):
            DG.add_relationship(
                store,
                edge_type="CAUSES",
                source_id=ids["decision"],
                target_id="missing-work-unit",
                created_at=T1,
            )

    def test_duplicate_node_id_is_rejected(self) -> None:
        store, _ = closure()
        node = next(item for item in store["records"] if item.get("record_type") == "node")
        tampered = deepcopy(store)
        duplicate = deepcopy(node)
        duplicate["created_at"] = T1
        duplicate = DG._seal_record(duplicate)
        tampered["records"].append(duplicate)
        tampered["updated_at"] = T1
        tampered = DG._seal_store(tampered)
        with self.assertRaisesRegex(DG.DecisionGraphError, "duplicate node id"):
            DG.validate_store(tampered)

    def test_decision_requires_exactly_one_task_binding(self) -> None:
        store, ids = closure()
        task_bindings = [
            item
            for item in store["records"]
            if item.get("record_type") == "relationship"
            and item.get("edge_type") == "CAUSES"
            and item.get("target_id") == ids["decision"]
        ]
        self.assertEqual(1, len(task_bindings))
        task_node = next(
            item
            for item in store["records"]
            if item.get("record_type") == "node"
            and item.get("node_id") == task_bindings[0]["source_id"]
        )
        self.assertEqual("Task", task_node["node_type"])
        decision = next(
            item
            for item in store["records"]
            if item.get("record_type") == "decision"
            and item.get("decision_id") == ids["decision"]
        )
        self.assertEqual(decision["task_ref"], task_node["canonical_ref"])

        orphaned = deepcopy(store)
        orphaned["records"] = [
            item
            for item in orphaned["records"]
            if item.get("record_id") != task_bindings[0]["record_id"]
        ]
        orphaned = DG._seal_store(orphaned)
        with self.assertRaisesRegex(
            DG.DecisionGraphError, "Task.*CAUSES.*Decision|Decision.*Task binding"
        ):
            DG.validate_store(orphaned)

    def test_orphan_decision_projection_node_is_rejected(self) -> None:
        store, ids = closure()
        orphaned = deepcopy(store)
        orphaned["records"] = [
            item
            for item in orphaned["records"]
            if not (
                item.get("record_type") == "decision"
                and item.get("decision_id") == ids["decision"]
            )
        ]
        orphaned = DG._seal_store(orphaned)
        with self.assertRaisesRegex(
            DG.DecisionGraphError, "Decision record/node identity mismatch"
        ):
            DG.validate_store(orphaned)

    def test_decision_rejects_second_task_binding(self) -> None:
        store, ids = closure()
        store, other_task = DG.register_node(
            store,
            node_type="Task",
            canonical_ref=task_ref("T2"),
            created_at=T1,
        )
        with self.assertRaisesRegex(
            DG.DecisionGraphError, "Task.*CAUSES.*Decision|Decision.*Task binding"
        ):
            DG.add_relationship(
                store,
                edge_type="CAUSES",
                source_id=other_task,
                target_id=ids["decision"],
                created_at=T1,
            )

    def test_invalid_timestamp_digest_and_cross_root_path_are_rejected(self) -> None:
        store, claim_id = DG.register_node(
            empty(), node_type="Claim", canonical_ref=claim_ref(), created_at=T0
        )
        with self.assertRaisesRegex(DG.DecisionGraphError, "timestamp"):
            DG.record_decision(
                store,
                decision_key="bad-time",
                category="verification_strategy",
                authority="proposed",
                task_ref=task_ref(),
                created_at="2026-08-19 00:00:00",
                rationale_summary="A summary.",
                basis_refs=[claim_id],
                outcome={"kind": "run_tests", "summary": "Run tests."},
            )
        with self.assertRaisesRegex(DG.DecisionGraphError, "path boundary"):
            DG.record_decision(
                store,
                decision_key="bad-path",
                category="verification_strategy",
                authority="proposed",
                task_ref=task_ref(),
                created_at=T0,
                rationale_summary="A summary.",
                basis_refs=[claim_id],
                outcome={"kind": "run_tests", "summary": "Run tests."},
                metadata={"affected_paths": ["../outside"]},
            )
        tampered = deepcopy(store)
        tampered["store_digest"] = SHA_B
        with self.assertRaisesRegex(DG.DecisionGraphError, "store_digest"):
            DG.validate_store(tampered)


class CausalGraphTests(unittest.TestCase):
    def test_forward_trace_matches_decision_workunit_artifact_verification(self) -> None:
        store, ids = closure()
        result = DG.trace_descendants(store, ids["decision"])
        self.assertEqual(
            ["Decision", "WorkUnit", "Artifact", "Verification"],
            [item["node_type"] for item in result["nodes"]],
        )
        self.assertEqual([0, 1, 2, 3], [item["depth"] for item in result["nodes"]])

    def test_reverse_trace_reaches_basis_claim(self) -> None:
        store, ids = closure()
        result = DG.trace_ancestors(store, ids["verification"])
        self.assertEqual(
            ["Verification", "Artifact", "WorkUnit", "Decision"],
            [item["node_type"] for item in result["nodes"][:4]],
        )
        self.assertEqual(
            {"Claim", "Task"},
            {item["node_type"] for item in result["nodes"][4:]},
        )

    def test_impact_separates_direct_and_transitive_without_mutation(self) -> None:
        store, ids = closure()
        before = DG.store_to_json(store)
        result = DG.analyze_impact(store, ids["claim"])
        self.assertEqual(["Decision"], [item["node_type"] for item in result["direct_impact"]])
        self.assertEqual(
            ["WorkUnit", "Artifact", "Verification"],
            [item["node_type"] for item in result["transitive_impact"]],
        )
        self.assertFalse(result["canonical_objects_mutated"])
        self.assertEqual(before, DG.store_to_json(store))

    def test_invalidation_and_temporal_query_are_append_only(self) -> None:
        store, ids = closure()
        store, invalidator = DG.record_decision(
            store,
            decision_key="invalidate-claim",
            category="basis_review",
            authority="accepted",
            task_ref=task_ref(),
            created_at=T1,
            rationale_summary="The prior basis no longer applies.",
            basis_refs=[ids["claim"]],
            outcome={"kind": "review_downstream", "summary": "Review dependent results."},
        )
        store, _ = DG.record_invalidation(
            store,
            target_node_id=ids["claim"],
            invalidator_node_id=invalidator,
            created_at=T2,
            reason_summary="The claim was invalidated by a later review.",
        )
        self.assertEqual("invalidated", DG.current_validity(store, ids["claim"]))
        self.assertEqual("active", DG.current_validity(store, ids["claim"], as_of=T1))
        impacted = DG.analyze_impact(store, ids["claim"])
        self.assertEqual(
            {ids["decision"], ids["work_unit"], ids["artifact"], ids["verification"]},
            {item["node_id"] for item in impacted["direct_impact"] + impacted["transitive_impact"]}
            - {invalidator},
        )
        with self.assertRaisesRegex(DG.DecisionGraphError, "did not exist"):
            DG.trace_descendants(store, invalidator, as_of=T0)

    def test_supersedes_is_a_dag_and_validity_is_derived(self) -> None:
        store, ids = closure()
        store, newer = DG.record_decision(
            store,
            decision_key="compatibility-check-2",
            category="compatibility_verification",
            authority="accepted",
            task_ref=task_ref(),
            created_at=T1,
            rationale_summary="A broader compatibility suite is now required.",
            basis_refs=[ids["claim"]],
            outcome={"kind": "run_full_suite", "summary": "Run the full suite."},
            supersedes=[ids["decision"]],
        )
        self.assertEqual("superseded", DG.current_validity(store, ids["decision"]))
        with self.assertRaisesRegex(DG.DecisionGraphError, "SUPERSEDES cycle"):
            DG.add_relationship(
                store,
                edge_type="SUPERSEDES",
                source_id=ids["decision"],
                target_id=newer,
                created_at=T2,
            )

    def test_cross_edge_causal_cycle_is_rejected_but_affects_may_be_bidirectional(self) -> None:
        store, ids = closure()
        store, work_unit_2 = DG.register_node(
            store, node_type="WorkUnit", canonical_ref=work_unit_ref("W2"), created_at=T1
        )
        store, _ = DG.add_relationship(
            store,
            edge_type="DEPENDS_ON",
            source_id=work_unit_2,
            target_id=ids["work_unit"],
            created_at=T1,
        )
        with self.assertRaisesRegex(DG.DecisionGraphError, "causal cycle"):
            DG.add_relationship(
                store,
                edge_type="DEPENDS_ON",
                source_id=ids["work_unit"],
                target_id=work_unit_2,
                created_at=T2,
            )
        store, _ = DG.add_relationship(
            store,
            edge_type="AFFECTS",
            source_id=ids["decision"],
            target_id=work_unit_2,
            created_at=T2,
        )
        store, _ = DG.add_relationship(
            store,
            edge_type="AFFECTS",
            source_id=work_unit_2,
            target_id=ids["decision"],
            created_at=T2,
        )
        self.assertTrue(DG.validate_store(store))

    def test_causes_and_depends_on_reject_all_cross_type_pairs(self) -> None:
        store, ids = closure()
        task_id = next(
            item["node_id"]
            for item in store["records"]
            if item.get("record_type") == "node" and item.get("node_type") == "Task"
        )
        store, second_decision = DG.record_decision(
            store,
            decision_key="second-endpoint-pair-decision",
            category="verification_strategy",
            authority="proposed",
            task_ref=task_ref(),
            created_at=T1,
            rationale_summary="A second Decision provides a distinct endpoint.",
            basis_refs=[ids["claim"]],
            outcome={"kind": "review_tests", "summary": "Review tests."},
        )
        for edge_type, source_id, target_id in (
            ("CAUSES", task_id, ids["work_unit"]),
            ("CAUSES", ids["decision"], second_decision),
            ("DEPENDS_ON", ids["decision"], ids["work_unit"]),
            ("DEPENDS_ON", ids["work_unit"], ids["decision"]),
        ):
            with self.subTest(
                edge_type=edge_type, source_id=source_id, target_id=target_id
            ):
                with self.assertRaisesRegex(
                    DG.DecisionGraphError, f"invalid {edge_type} endpoint pair"
                ):
                    DG.add_relationship(
                        store,
                        edge_type=edge_type,
                        source_id=source_id,
                        target_id=target_id,
                        created_at=T1,
                    )

    def test_replaying_existing_decision_can_append_missing_supersedes_edge(self) -> None:
        store, ids = closure()
        arguments = {
            "decision_key": "replay-supersedes-decision",
            "category": "compatibility_verification",
            "authority": "accepted",
            "task_ref": task_ref(),
            "created_at": T1,
            "rationale_summary": "A later suite replaces the earlier plan.",
            "basis_refs": [ids["claim"]],
            "outcome": {
                "kind": "run_full_suite",
                "summary": "Run the complete compatibility suite.",
            },
        }
        store, newer = DG.record_decision(store, **arguments)
        self.assertEqual("active", DG.current_validity(store, ids["decision"]))
        replayed, replayed_id = DG.record_decision(
            store, supersedes=[ids["decision"]], **arguments
        )
        self.assertEqual(newer, replayed_id)
        self.assertEqual("superseded", DG.current_validity(replayed, ids["decision"]))
        supersedes_edges = [
            item
            for item in replayed["records"]
            if item.get("record_type") == "relationship"
            and item.get("edge_type") == "SUPERSEDES"
            and item.get("source_id") == newer
            and item.get("target_id") == ids["decision"]
        ]
        self.assertEqual(1, len(supersedes_edges))
        replayed_again, _ = DG.record_decision(
            replayed, supersedes=[ids["decision"]], **arguments
        )
        self.assertEqual(replayed, replayed_again)


class PrecedentTests(unittest.TestCase):
    def test_same_category_returns_context_basis_action_verification_and_outcome(self) -> None:
        store, ids = closure()
        result = DG.find_precedents(
            store,
            category="compatibility_verification",
            task_type="api_change",
            affected_path="src/public_api.py",
            basis_type="Claim",
            outcome_kind="run_compatibility_tests",
            verification_result="pass",
            tags=["compatibility"],
        )
        self.assertEqual(1, len(result))
        precedent = result[0]
        self.assertEqual(ids["decision"], precedent["decision_id"])
        self.assertEqual(["W1"], precedent["work_units"])
        self.assertEqual(
            {
                "kind": "run_compatibility_tests",
                "summary": "Run the public API compatibility suite.",
            },
            precedent["planned_outcome"],
        )
        self.assertEqual(["pass"], precedent["verification_results"])
        self.assertEqual("active", precedent["current_validity"])
        self.assertTrue(precedent["basis"])

    def test_different_category_and_current_decision_are_excluded(self) -> None:
        store, ids = closure()
        self.assertEqual([], DG.find_precedents(store, category="deployment_strategy"))
        self.assertEqual(
            [],
            DG.find_precedents(
                store,
                category="compatibility_verification",
                current_decision_id=ids["decision"],
            ),
        )

    def test_superseded_and_failed_verification_are_returned_without_upgrade(self) -> None:
        store, ids = closure()
        store, newer = DG.record_decision(
            store,
            decision_key="compatibility-check-2",
            category="compatibility_verification",
            authority="accepted",
            task_ref=task_ref(),
            created_at=T1,
            rationale_summary="Retry with a stronger suite.",
            basis_refs=[ids["claim"]],
            outcome={"kind": "run_compatibility_tests", "summary": "Retry tests."},
            supersedes=[ids["decision"]],
        )
        store, failed = DG.register_node(
            store,
            node_type="Verification",
            canonical_ref=verification_ref("V2", "blocked", SHA_B),
            created_at=T1,
        )
        store, _ = DG.add_relationship(
            store,
            edge_type="VERIFIED_BY",
            source_id=newer,
            target_id=failed,
            created_at=T1,
        )
        all_results = DG.find_precedents(store, category="compatibility_verification")
        by_id = {item["decision_id"]: item for item in all_results}
        self.assertTrue(by_id[ids["decision"]]["superseded"])
        self.assertEqual(
            ["blocked"],
            by_id[newer]["verification_results"],
        )
        blocked_only = DG.find_precedents(
            store,
            category="compatibility_verification",
            verification_result="blocked",
        )
        self.assertEqual([newer], [item["decision_id"] for item in blocked_only])

    def test_fail_is_not_a_verification_status_or_precedent_filter(self) -> None:
        store, _ = closure()
        with self.assertRaisesRegex(
            DG.DecisionGraphError, "Verification.*status.*invalid"
        ):
            DG.register_node(
                store,
                node_type="Verification",
                canonical_ref=verification_ref("V-fail", "fail", SHA_B),
                created_at=T1,
            )
        with self.assertRaisesRegex(DG.DecisionGraphError, "verification_result"):
            DG.find_precedents(
                store,
                category="compatibility_verification",
                verification_result="fail",
            )

    def test_multiple_explicit_stores_are_merged_deterministically(self) -> None:
        first, first_ids = closure()
        second = DG.empty_store(
            "decision-graph-history-2",
            {"workflow_id": "wf-history", "run_id": "run-history"},
            created_at=T0,
        )
        second, claim_id = DG.register_node(
            second,
            node_type="Claim",
            canonical_ref=claim_ref("C2"),
            created_at=T0,
        )
        second, second_id = DG.record_decision(
            second,
            decision_key="history-decision",
            category="compatibility_verification",
            authority="accepted",
            task_ref=task_ref("T2"),
            created_at=T1,
            rationale_summary="A second project used compatibility verification.",
            basis_refs=[claim_id],
            outcome={"kind": "run_compatibility_tests", "summary": "Run tests."},
        )
        result = DG.find_precedents_across_stores(
            [first, second], category="compatibility_verification"
        )
        self.assertEqual(
            [second_id, first_ids["decision"]],
            [item["decision_id"] for item in result],
        )


class PersistenceAndSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="decision-graph-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.repository = DG.DecisionGraphRepository(self.root, "runtime/wf/decision-graph")

    def test_write_read_and_cas_retains_previous_file_on_conflict(self) -> None:
        store, _ = closure()
        self.repository.commit(store, create=True)
        before = self.repository.store_path.read_bytes()
        with self.assertRaisesRegex(DG.DecisionGraphError, "CAS conflict"):
            self.repository.write_store(
                store, create=False, expected_store_digest=SHA_B
            )
        self.assertEqual(before, self.repository.store_path.read_bytes())
        self.assertEqual(store, self.repository.load_store())

    def test_append_only_update_rejects_valid_rollbacks_without_changing_bytes(
        self,
    ) -> None:
        old_store, _ = closure()
        current_raw, _ = DG.register_node(
            old_store,
            node_type="Source",
            canonical_ref={
                "owner": "wuyong-business-map",
                "canonical_id": "S-current",
            },
            created_at=T1,
        )
        extension, _ = DG.register_node(
            current_raw,
            node_type="Source",
            canonical_ref={
                "owner": "wuyong-business-map",
                "canonical_id": "S-extension",
            },
            created_at=T1,
        )
        current_store = deepcopy(current_raw)
        current_store["updated_at"] = T2
        current_store = DG._seal_store(current_store)
        self.assertTrue(DG.validate_store(current_store))
        self.repository.commit(current_store, create=True)
        baseline_bytes = self.repository.store_path.read_bytes()
        expected_digest = current_store["store_digest"]

        deleted_records = deepcopy(old_store)
        deleted_records["revision"] = current_store["revision"] + 1
        deleted_records["updated_at"] = T2
        deleted_records = DG._seal_store(deleted_records)

        changed_namespace = DG.empty_store(
            "other-namespace", current_store["workflow_ref"], created_at=T0
        )
        changed_namespace["revision"] = current_store["revision"] + 1
        changed_namespace["updated_at"] = T2
        changed_namespace = DG._seal_store(changed_namespace)

        changed_workflow = DG.empty_store(
            current_store["namespace"],
            {"workflow_id": "wf-other", "run_id": "run-other"},
            created_at=T0,
        )
        changed_workflow["revision"] = current_store["revision"] + 1
        changed_workflow["updated_at"] = T2
        changed_workflow = DG._seal_store(changed_workflow)

        changed_created_at = DG.empty_store(
            current_store["namespace"],
            current_store["workflow_ref"],
            created_at="2026-08-18T23:59:00Z",
        )
        changed_created_at["revision"] = current_store["revision"] + 1
        changed_created_at["updated_at"] = T2
        changed_created_at = DG._seal_store(changed_created_at)

        candidates = (
            ("old revision", old_store, "advance revision"),
            ("deleted immutable record", deleted_records, "immutable record"),
            ("changed namespace", changed_namespace, "namespace"),
            ("changed workflow", changed_workflow, "workflow_ref"),
            ("changed created_at", changed_created_at, "created_at"),
            ("backwards updated_at", extension, "updated_at backwards"),
        )
        for label, candidate, error_pattern in candidates:
            with self.subTest(label=label):
                self.assertTrue(DG.validate_store(candidate))
                with self.assertRaisesRegex(
                    DG.DecisionGraphError, error_pattern
                ):
                    self.repository.write_store(
                        candidate,
                        create=False,
                        expected_store_digest=expected_digest,
                    )
                self.assertEqual(
                    baseline_bytes,
                    self.repository.store_path.read_bytes(),
                )
                self.assertEqual(current_store, self.repository.load_store())

        recovered = self.repository.write_store(
            current_store,
            create=False,
            expected_store_digest=expected_digest,
        )
        self.assertEqual(expected_digest, recovered["store_digest"])
        self.assertEqual(baseline_bytes, self.repository.store_path.read_bytes())
        self.assertEqual(current_store, self.repository.load_store())

    @unittest.skipUnless(os.name == "nt", "Windows case-alias CAS regression")
    def test_windows_case_aliases_share_one_cross_process_cas_mutex(self) -> None:
        canonical_root = str(self.root)
        if len(canonical_root) < 2 or canonical_root[1] != ":":
            self.skipTest("temporary root has no drive-letter case alias")
        alias_root = canonical_root[0].swapcase() + canonical_root[1:]
        if alias_root == canonical_root:
            self.skipTest("temporary root has no distinct drive-letter case alias")
        try:
            if not Path(alias_root).samefile(self.root):
                self.skipTest("filesystem does not resolve case aliases to one directory")
        except OSError as exc:
            self.skipTest(f"filesystem cannot verify case aliases: {exc}")

        relative = os.path.join("case-alias-cas", "target.bin")
        initial = b"initial-cas-value"
        writer = DG.secure_io()
        writer.atomic_write_secure_bytes(
            self.root,
            relative,
            initial,
            limit=9 * 1024 * 1024,
            label="case-alias CAS fixture",
            create=True,
            create_parents=True,
        )
        expected = hashlib.sha256(initial).hexdigest()
        barrier = self.root / "case-alias-start.flag"
        ready_a = self.root / "case-alias-a.ready"
        ready_b = self.root / "case-alias-b.ready"
        worker_source = r"""
import importlib.util
from pathlib import Path
import sys
import time

spec = importlib.util.spec_from_file_location("decision_graph_case_alias_writer", sys.argv[1])
if spec is None or spec.loader is None:
    raise SystemExit(10)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
root, relative, expected, token, ready, barrier = sys.argv[2:8]
payload = token.encode("ascii") * (8 * 1024 * 1024)
Path(ready).write_text("ready", encoding="utf-8")
deadline = time.monotonic() + 15.0
while not Path(barrier).exists():
    if time.monotonic() >= deadline:
        raise SystemExit(11)
    time.sleep(0.01)
try:
    module.atomic_write_secure_bytes(
        root,
        relative,
        payload,
        limit=len(payload) + 1,
        label="case-alias CAS worker",
        create=False,
        expected_sha256=expected,
    )
except module.SecureControlFileError as exc:
    print(str(exc), file=sys.stderr)
    raise SystemExit(3)
"""
        common = [
            "-c",
            worker_source,
            str(Path(writer.__file__).resolve()),
        ]
        process_a = subprocess.Popen(
            [
                sys.executable,
                *common,
                canonical_root,
                relative,
                expected,
                "A",
                str(ready_a),
                str(barrier),
            ],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        process_b = subprocess.Popen(
            [
                sys.executable,
                *common,
                alias_root,
                relative,
                expected,
                "B",
                str(ready_b),
                str(barrier),
            ],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        def stop_workers() -> None:
            for process in (process_a, process_b):
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

        self.addCleanup(stop_workers)
        deadline = time.monotonic() + 15.0
        while not (ready_a.exists() and ready_b.exists()):
            if process_a.poll() is not None or process_b.poll() is not None:
                stdout_a, stderr_a = process_a.communicate(timeout=5)
                stdout_b, stderr_b = process_b.communicate(timeout=5)
                self.fail(
                    "case-alias worker exited before synchronization: "
                    f"a=({process_a.returncode}, {stdout_a!r}, {stderr_a!r}) "
                    f"b=({process_b.returncode}, {stdout_b!r}, {stderr_b!r})"
                )
            if time.monotonic() >= deadline:
                self.fail("case-alias workers did not reach the synchronization point")
            time.sleep(0.01)
        barrier.write_text("go", encoding="utf-8")
        stdout_a, stderr_a = process_a.communicate(timeout=45)
        stdout_b, stderr_b = process_b.communicate(timeout=45)
        self.assertEqual(
            [0, 3],
            sorted([process_a.returncode, process_b.returncode]),
            msg=(
                f"a=({process_a.returncode}, {stdout_a!r}, {stderr_a!r}) "
                f"b=({process_b.returncode}, {stdout_b!r}, {stderr_b!r})"
            ),
        )
        final_payload = (self.root / relative).read_bytes()
        self.assertIn(final_payload, {b"A" * (8 * 1024 * 1024), b"B" * (8 * 1024 * 1024)})

    def test_missing_and_corrupt_projection_are_rebuilt_deterministically(self) -> None:
        store, _ = closure()
        self.repository.commit(store, create=True)
        expected = self.repository.load_projection(store)
        self.repository.projection_path.unlink()
        rebuilt_missing = self.repository.load_projection(store)
        self.assertEqual(expected, rebuilt_missing)
        old_digest = hashlib.sha256(
            self.repository.projection_path.read_bytes()
        ).hexdigest()
        DG.secure_io().atomic_write_secure_text(
            self.root,
            self.repository.projection_relative.replace("/", os.sep),
            "{corrupt",
            limit=DG.MAX_PROJECTION_BYTES,
            label="corrupt projection fixture",
            create=False,
            expected_sha256=old_digest,
            create_parents=True,
        )
        rebuilt_corrupt = self.repository.load_projection(store)
        self.assertEqual(expected, rebuilt_corrupt)
        self.assertEqual(
            DG.canonical_json(expected), DG.canonical_json(rebuilt_corrupt)
        )

    def test_stale_projection_rebuild_race_converges_to_new_canonical_store(self) -> None:
        old_store, _ = closure()
        self.repository.commit(old_store, create=True)
        new_store, _ = DG.register_node(
            old_store,
            node_type="Source",
            canonical_ref={
                "owner": "wuyong-business-map",
                "canonical_id": "S-race",
            },
            created_at=T1,
        )

        stale_writer_ready = threading.Event()
        allow_stale_writer = threading.Event()
        stale_result: dict[str, object] = {}
        secure_writer = DG.secure_io()
        original_atomic_write = secure_writer.atomic_write_secure_text
        blocked_once = False

        def interleaved_atomic_write(*args, **kwargs):
            nonlocal blocked_once
            if (
                threading.current_thread().name == "stale-projection-rebuild"
                and kwargs.get("label") == "Decision Graph projection"
                and not blocked_once
            ):
                blocked_once = True
                stale_writer_ready.set()
                if not allow_stale_writer.wait(timeout=15):
                    raise RuntimeError("projection race fixture timed out")
            return original_atomic_write(*args, **kwargs)

        def rebuild_from_old_store() -> None:
            try:
                stale_result["projection"] = self.repository.write_projection(old_store)
            except Exception as exc:  # the safe implementation may fail closed
                stale_result["error"] = exc

        with mock.patch.object(
            secure_writer,
            "atomic_write_secure_text",
            side_effect=interleaved_atomic_write,
        ):
            stale_thread = threading.Thread(
                target=rebuild_from_old_store,
                name="stale-projection-rebuild",
                daemon=True,
            )
            stale_thread.start()
            self.assertTrue(
                stale_writer_ready.wait(timeout=15),
                "stale projection writer did not reach the deterministic race point",
            )
            self.repository.write_store(
                new_store,
                create=False,
                expected_store_digest=old_store["store_digest"],
            )
            allow_stale_writer.set()
            stale_thread.join(timeout=30)
            self.assertFalse(stale_thread.is_alive(), "stale projection writer did not converge")

        if "projection" in stale_result:
            self.assertEqual(
                new_store["store_digest"],
                stale_result["projection"]["source_store_digest"],
            )
        else:
            self.assertIsInstance(stale_result.get("error"), DG.DecisionGraphError)
        persisted = json.loads(
            self.repository.projection_path.read_text(encoding="utf-8")
        )
        self.assertEqual(
            new_store["store_digest"], persisted["source_store_digest"]
        )
        DG.validate_projection(persisted, new_store)

        stale_projection = DG.rebuild_projection(old_store)
        current_projection_digest = hashlib.sha256(
            self.repository.projection_path.read_bytes()
        ).hexdigest()
        secure_writer.atomic_write_secure_text(
            self.root,
            self.repository.projection_relative.replace("/", os.sep),
            DG.canonical_json(stale_projection),
            limit=DG.MAX_PROJECTION_BYTES,
            label="stale projection self-heal fixture",
            create=False,
            expected_sha256=current_projection_digest,
            create_parents=True,
        )
        healed = self.repository.load_projection(new_store)
        self.assertEqual(new_store["store_digest"], healed["source_store_digest"])
        DG.validate_projection(healed, new_store)

    def test_serialization_and_projection_order_are_deterministic(self) -> None:
        store, _ = closure()
        first = DG.store_to_json(store)
        second = DG.store_to_json(DG.store_from_json(first))
        self.assertEqual(first, second)
        self.assertEqual(DG.rebuild_projection(store), DG.rebuild_projection(store))

    def test_relative_escape_and_absolute_paths_are_rejected(self) -> None:
        with self.assertRaisesRegex(DG.DecisionGraphError, "path boundary"):
            DG.DecisionGraphRepository(self.root, "../escape")
        absolute = str((self.root / "absolute").resolve())
        with self.assertRaises(DG.DecisionGraphError):
            DG.DecisionGraphRepository(self.root, absolute)
        with self.assertRaises(DG.secure_io().SecureControlFileError):
            DG.secure_io().atomic_write_secure_text(
                self.root,
                os.path.join("..", "escape.json"),
                "bad",
                limit=100,
                label="escape fixture",
                create=True,
            )

    def test_symlink_or_reparse_parent_is_rejected_when_supported(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        link = self.root / "link"
        try:
            os.symlink(outside, link, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            if os.name != "nt":
                self.skipTest(f"directory link creation unavailable: {exc}")
            completed = subprocess.run(
                ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(outside)],
                text=True,
                capture_output=True,
                check=False,
            )
            if completed.returncode != 0:
                self.skipTest(
                    f"Windows junction creation unavailable: {completed.stderr.strip()}"
                )
        with self.assertRaises(DG.secure_io().SecureControlFileError):
            DG.secure_io().atomic_write_secure_text(
                self.root,
                os.path.join("link", "escape.json"),
                "bad",
                limit=100,
                label="indirect fixture",
                create=True,
            )


class IntegrationAndBoundaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="decision-graph-integration-")
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name).resolve() / "project"
        self.project.mkdir()
        self.runtime_root = self.project / "codex_artifact" / "aiskill-runtime"

    def initialize_workflow(self) -> Path:
        contract_path = self.project / "workflow-contract.json"
        contract_path.write_text(
            json.dumps(contract(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result = WORKFLOW.initialize_runtime(
            contract_path, self.project, self.runtime_root
        )
        self.assertEqual("runtime_initialized", result["status"])
        return Path(result["workflow_state"])

    def test_managed_mutation_binds_workflow_lease_cas_and_artifact_links(self) -> None:
        state_path = self.initialize_workflow()
        state = WORKFLOW.load_state(state_path)
        result = DG.mutate_managed_graph(
            state_path,
            expected_revision=state["revision"],
            created_at=T0,
            mutation=lambda store: DG.register_node(
                store, node_type="Claim", canonical_ref=claim_ref(), created_at=T0
            ),
        )
        self.assertEqual("recorded", result["status"])
        updated = WORKFLOW.load_state(state_path, validate_artifacts=False)
        self.assertEqual(state["revision"] + 1, updated["revision"])
        repository, loaded_state = DG.managed_repository(
            state_path, require_active=True
        )
        self.assertEqual(updated["workflow_id"], loaded_state["workflow_id"])
        self.assertEqual(2, len([item for item in updated["artifact_links"] if "decision-graph" in item]))
        self.assertTrue(DG.validate_store(repository.load_store()))
        with self.assertRaisesRegex(DG.DecisionGraphError, "workflow CAS"):
            DG.mutate_managed_graph(
                state_path,
                expected_revision=state["revision"],
                created_at=T1,
                mutation=lambda store: DG.register_node(
                    store, node_type="Source", canonical_ref={"owner": "wuyong-business-map", "canonical_id": "S1"}, created_at=T1
                ),
            )

    def test_artifact_link_save_failure_converges_on_idempotent_retry(self) -> None:
        state_path = self.initialize_workflow()
        baseline = WORKFLOW.load_state(state_path, validate_artifacts=False)

        def mutation(store: dict) -> tuple[dict, str]:
            return DG.register_node(
                store,
                node_type="Claim",
                canonical_ref=claim_ref(),
                created_at=T0,
            )

        with mock.patch.object(
            WORKFLOW,
            "save_state",
            side_effect=RuntimeError("injected workflow artifact-link save failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "artifact-link save failure"):
                DG.mutate_managed_graph(
                    state_path,
                    expected_revision=baseline["revision"],
                    created_at=T0,
                    mutation=mutation,
                )

        unchanged = WORKFLOW.load_state(state_path, validate_artifacts=False)
        self.assertEqual(baseline["revision"], unchanged["revision"])
        self.assertEqual(baseline["artifact_links"], unchanged["artifact_links"])
        repository, _ = DG.managed_repository(state_path, require_active=True)
        committed = repository.load_store()
        committed_digest = committed["store_digest"]
        claim_nodes = [
            item
            for item in committed["records"]
            if item.get("record_type") == "node" and item.get("node_type") == "Claim"
        ]
        self.assertEqual(1, len(claim_nodes))

        retried = DG.mutate_managed_graph(
            state_path,
            expected_revision=baseline["revision"],
            created_at=T0,
            mutation=mutation,
        )
        self.assertEqual("recorded", retried["status"])
        self.assertEqual(committed_digest, retried["store_digest"])
        converged = WORKFLOW.load_state(state_path, validate_artifacts=False)
        self.assertEqual(baseline["revision"] + 1, converged["revision"])
        self.assertEqual(
            2,
            len(
                [
                    item
                    for item in converged["artifact_links"]
                    if "decision-graph" in item
                ]
            ),
        )
        final_store = repository.load_store()
        self.assertEqual(committed, final_store)

    def test_canonical_owner_indexes_validate_real_reference_shapes(self) -> None:
        policy = {
            "decision": "allow",
            "reason": "The bounded local mutation is authorized.",
            "safe_alternative": "",
            "evidence_required_after_action": ["targeted tests"],
        }
        policy_digest = DG.sha256_payload(policy)
        verification = {
            "acceptance_criteria": [
                {"id": "V1", "criterion": "Compatibility tests pass", "status": "pass"}
            ],
            "command_results": [],
            "evidence": [],
        }
        verification_digest = DG.sha256_payload(verification)
        store, ids = closure()
        store, policy_id = DG.register_node(
            store,
            node_type="Policy",
            canonical_ref=policy_ref(
                f"policy-decision:{policy_digest}", policy_digest
            ),
            created_at=T1,
        )
        store, _ = DG.add_relationship(
            store,
            edge_type="GOVERNED_BY",
            source_id=ids["decision"],
            target_id=policy_id,
            created_at=T1,
        )
        # Replace fixture Verification digest with the digest of the real owner
        # envelope by creating a second exact reference and linking it.
        store, verification_id = DG.register_node(
            store,
            node_type="Verification",
            canonical_ref=verification_ref("V1", "pass", verification_digest),
            created_at=T1,
        )
        store, _ = DG.add_relationship(
            store,
            edge_type="VERIFIED_BY",
            source_id=ids["artifact"],
            target_id=verification_id,
            created_at=T1,
        )
        indexes = DG.build_canonical_indexes(
            workflow_state={"work_units": [{"work_unit_id": "W1"}]},
            business_map={
                "sources": [{"source_id": "S1"}],
                "claims": [{"claim_id": "C1", "source_ids": ["S1"]}],
            },
            artifact_manifests=[
                {
                    "schema_version": "wuyong-artifact-manifest/v1",
                    "artifacts": [
                        {
                            "artifact_id": "A1",
                            "relative_path": "results/compat.json",
                            "sha256": SHA_A,
                            "size_bytes": 1,
                            "media_type": "application/json",
                            "redaction_status": "not_required",
                            "source_links": [],
                        }
                    ],
                }
            ],
            verification_evidence=[verification],
            policy_decisions=[policy],
        )
        issues = DG.validate_canonical_references(store, indexes)
        # The original fixture Verification intentionally uses a different
        # digest; this proves mismatch detection without changing owner state.
        self.assertEqual(
            ["canonical_ref_sha256_mismatch"],
            sorted({item["code"] for item in issues}),
        )
        clean_store = deepcopy(store)
        clean_store["records"] = [
            item
            for item in clean_store["records"]
            if not (
                item.get("record_type") == "node"
                and item.get("node_id") == ids["verification"]
            )
            and not (
                item.get("record_type") == "relationship"
                and item.get("target_id") == ids["verification"]
            )
        ]
        clean_store = DG._seal_store(clean_store)
        self.assertTrue(DG.validate_store(clean_store))
        self.assertEqual([], DG.validate_canonical_references(clean_store, indexes))

    def test_direct_import_creates_no_runtime_state_or_startup_route(self) -> None:
        isolated = self.project / "direct"
        isolated.mkdir()
        before = sorted(path.name for path in isolated.iterdir())
        load_module("decision_graph_direct_import", PACKAGE / "decision_graph.py")
        after = sorted(path.name for path in isolated.iterdir())
        self.assertEqual(before, after)
        self.assertFalse((isolated / "codex_context").exists())
        self.assertFalse((isolated / "codex_artifact").exists())
        registry = json.loads(
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json").read_text(
                encoding="utf-8"
            )
        )
        serialized = json.dumps(registry, ensure_ascii=False)
        self.assertNotIn("decision-graph", serialized)
        self.assertFalse((ROOT / "wuyong-decision-graph").exists())

    def test_decision_graph_source_has_no_external_graph_or_embedding_dependency(self) -> None:
        source = (PACKAGE / "decision_graph.py").read_text(encoding="utf-8").casefold()
        forbidden_imports = (
            "import networkx",
            "import rdflib",
            "import neo4j",
            "import chromadb",
            "import faiss",
            "import sqlite3",
        )
        self.assertFalse([item for item in forbidden_imports if item in source])


class CliContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="decision-graph-cli-")
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name).resolve() / "project"
        self.project.mkdir()
        self.runtime_root = self.project / "codex_artifact" / "aiskill-runtime"
        contract_path = self.project / "workflow-contract.json"
        contract_path.write_text(
            json.dumps(contract("wf-decision-cli", "run-decision-cli"), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        initialized = WORKFLOW.initialize_runtime(
            contract_path, self.project, self.runtime_root
        )
        self.state_path = Path(initialized["workflow_state"])
        self.input_index = 0

    def write_input(self, payload: dict) -> Path:
        self.input_index += 1
        path = self.project / f"decision-graph-cli-input-{self.input_index}.json"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return path

    def run_cli(self, *arguments: str, expected_code: int = 0):
        environment = dict(os.environ)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [sys.executable, str(PACKAGE / "decision_graph.py"), *arguments],
            cwd=ROOT,
            env=environment,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        self.assertEqual(
            expected_code,
            completed.returncode,
            msg=f"stdout={completed.stdout!r} stderr={completed.stderr!r}",
        )
        rendered = completed.stdout if expected_code == 0 else completed.stderr
        try:
            return json.loads(rendered)
        except json.JSONDecodeError as exc:
            self.fail(
                f"CLI did not return its JSON contract: {exc}; "
                f"stdout={completed.stdout!r} stderr={completed.stderr!r}"
            )

    def mutate_cli(self, command: str, revision: int, payload: dict) -> dict:
        return self.run_cli(
            command,
            "--workflow-state",
            str(self.state_path),
            "--expected-revision",
            str(revision),
            "--input",
            str(self.write_input(payload)),
        )

    def test_subprocess_cli_runs_causal_precedent_impact_and_rebuild_closure(self) -> None:
        revision = WORKFLOW.load_state(
            self.state_path, validate_artifacts=False
        )["revision"]
        claim_result = self.mutate_cli(
            "register-node",
            revision,
            {
                "node_type": "Claim",
                "canonical_ref": claim_ref(),
                "created_at": T0,
            },
        )
        claim_id = claim_result["result"]
        revision = claim_result["workflow_revision"]
        repository, _ = DG.managed_repository(self.state_path, require_active=True)
        early_store = repository.load_store()
        stale_cli_projection = repository.load_projection(early_store)
        decision_result = self.mutate_cli(
            "record-decision",
            revision,
            {
                "decision_key": "cli-compatibility-decision",
                "category": "compatibility_verification",
                "authority": "accepted",
                "task_ref": task_ref(),
                "created_at": T0,
                "rationale_summary": "Compatibility verification is required.",
                "basis_refs": [claim_id],
                "outcome": {
                    "kind": "run_compatibility_tests",
                    "summary": "Run the public API compatibility suite.",
                },
                "metadata": {
                    "task_type": "api_change",
                    "affected_paths": ["src/public_api.py"],
                    "tags": ["compatibility"],
                    "context_summary": "A public API signature changed.",
                },
            },
        )
        decision_id = decision_result["result"]
        revision = decision_result["workflow_revision"]

        registered_ids: dict[str, str] = {}
        for key, payload in (
            (
                "work_unit",
                {
                    "node_type": "WorkUnit",
                    "canonical_ref": work_unit_ref(),
                    "created_at": T0,
                },
            ),
            (
                "artifact",
                {
                    "node_type": "Artifact",
                    "canonical_ref": artifact_ref(),
                    "created_at": T0,
                },
            ),
            (
                "verification",
                {
                    "node_type": "Verification",
                    "canonical_ref": verification_ref(),
                    "created_at": T0,
                },
            ),
        ):
            result = self.mutate_cli("register-node", revision, payload)
            registered_ids[key] = result["result"]
            revision = result["workflow_revision"]

        for edge_type, source_id, target_id in (
            ("CAUSES", decision_id, registered_ids["work_unit"]),
            ("PRODUCED", registered_ids["work_unit"], registered_ids["artifact"]),
            (
                "VERIFIED_BY",
                registered_ids["artifact"],
                registered_ids["verification"],
            ),
        ):
            result = self.run_cli(
                "link",
                "--workflow-state",
                str(self.state_path),
                "--expected-revision",
                str(revision),
                "--edge-type",
                edge_type,
                "--source-id",
                source_id,
                "--target-id",
                target_id,
                "--created-at",
                T0,
            )
            revision = result["workflow_revision"]

        forward = self.run_cli(
            "trace",
            "--workflow-state",
            str(self.state_path),
            "--node-id",
            decision_id,
            "--direction",
            "descendants",
        )
        self.assertEqual(
            ["Decision", "WorkUnit", "Artifact", "Verification"],
            [item["node_type"] for item in forward["nodes"]],
        )
        reverse = self.run_cli(
            "trace",
            "--workflow-state",
            str(self.state_path),
            "--node-id",
            registered_ids["verification"],
            "--direction",
            "ancestors",
        )
        reverse_types = [item["node_type"] for item in reverse["nodes"]]
        for node_type in (
            "Verification",
            "Artifact",
            "WorkUnit",
            "Decision",
            "Claim",
            "Task",
        ):
            self.assertIn(node_type, reverse_types)
        self.assertLess(reverse_types.index("Artifact"), reverse_types.index("WorkUnit"))
        self.assertLess(reverse_types.index("WorkUnit"), reverse_types.index("Decision"))
        self.assertLess(reverse_types.index("Decision"), reverse_types.index("Claim"))

        precedents = self.run_cli(
            "precedents",
            "--workflow-state",
            str(self.state_path),
            "--category",
            "compatibility_verification",
            "--verification-result",
            "pass",
        )
        self.assertEqual([decision_id], [item["decision_id"] for item in precedents])
        self.assertEqual(
            "run_compatibility_tests",
            precedents[0]["planned_outcome"]["kind"],
        )
        self.assertEqual(["pass"], precedents[0]["verification_results"])
        impact = self.run_cli(
            "impact",
            "--workflow-state",
            str(self.state_path),
            "--node-id",
            claim_id,
        )
        self.assertEqual(
            {decision_id, *registered_ids.values()},
            {
                item["node_id"]
                for item in impact["direct_impact"] + impact["transitive_impact"]
            },
        )
        valid = self.run_cli(
            "validate", "--workflow-state", str(self.state_path)
        )
        self.assertEqual("valid", valid["status"])

        current_projection_digest = hashlib.sha256(
            repository.projection_path.read_bytes()
        ).hexdigest()
        DG.secure_io().atomic_write_secure_text(
            repository.artifact_root,
            repository.projection_relative.replace("/", os.sep),
            DG.canonical_json(stale_cli_projection),
            limit=DG.MAX_PROJECTION_BYTES,
            label="stale CLI projection fixture",
            create=False,
            expected_sha256=current_projection_digest,
            create_parents=True,
        )
        rebuilt = self.run_cli(
            "rebuild", "--workflow-state", str(self.state_path)
        )
        self.assertEqual("rebuilt", rebuilt["status"])
        self.assertEqual(valid["store_digest"], rebuilt["store_digest"])
        rebuilt_projection = repository.load_projection(repository.load_store())
        self.assertEqual(
            valid["store_digest"], rebuilt_projection["source_store_digest"]
        )
        after_rebuild = self.run_cli(
            "trace",
            "--workflow-state",
            str(self.state_path),
            "--node-id",
            decision_id,
            "--direction",
            "descendants",
        )
        self.assertEqual(forward, after_rebuild)

    def test_cli_invalid_input_returns_exit_two_without_workflow_mutation(self) -> None:
        baseline = WORKFLOW.load_state(self.state_path, validate_artifacts=False)
        error = self.run_cli(
            "register-node",
            "--workflow-state",
            str(self.state_path),
            "--expected-revision",
            str(baseline["revision"]),
            "--input",
            str(
                self.write_input(
                    {
                        "node_type": "ModelThought",
                        "canonical_ref": {
                            "owner": "model",
                            "canonical_id": "not-authoritative",
                        },
                        "created_at": T0,
                    }
                )
            ),
            expected_code=2,
        )
        self.assertEqual("error", error["status"])
        self.assertIn("unknown node type", error["error"])
        after = WORKFLOW.load_state(self.state_path, validate_artifacts=False)
        self.assertEqual(baseline["revision"], after["revision"])
        self.assertEqual(baseline["artifact_links"], after["artifact_links"])

    def test_cli_input_must_stay_within_managed_implementation_root(self) -> None:
        baseline = WORKFLOW.load_state(self.state_path, validate_artifacts=False)
        outside = Path(self.temp.name).resolve() / "outside-input.json"
        outside.write_text(
            json.dumps(
                {
                    "node_type": "Claim",
                    "canonical_ref": claim_ref(),
                    "created_at": T0,
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        for input_path in (str(outside), os.path.join("..", "outside-input.json")):
            with self.subTest(input_path=input_path):
                error = self.run_cli(
                    "register-node",
                    "--workflow-state",
                    str(self.state_path),
                    "--expected-revision",
                    str(baseline["revision"]),
                    "--input",
                    input_path,
                    expected_code=2,
                )
                self.assertEqual("error", error["status"])
                self.assertRegex(
                    error["error"], "contained.*implementation_root|unsafe segment"
                )
        after = WORKFLOW.load_state(self.state_path, validate_artifacts=False)
        self.assertEqual(baseline["revision"], after["revision"])
        self.assertEqual(baseline["artifact_links"], after["artifact_links"])


def run() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    payload = {
        "status": "pass" if result.wasSuccessful() else "fail",
        "tests": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    if not result.wasSuccessful():
        print(stream.getvalue(), file=sys.stderr)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(run())
