#!/usr/bin/env python3
"""Build and query the documented in-memory Decision Graph closure."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys


PACKAGE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "wuyong_decision_graph_example", PACKAGE / "decision_graph.py"
)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Decision Graph runtime is unavailable")
DG = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = DG
SPEC.loader.exec_module(DG)

T0 = "2026-08-19T00:00:00Z"
T1 = "2026-08-19T00:01:00Z"
T2 = "2026-08-19T00:02:00Z"
T3 = "2026-08-19T00:03:00Z"


def owner(name: str, canonical_id: str, **fields: str) -> dict[str, str]:
    return {"owner": name, "canonical_id": canonical_id, **fields}


def friendly_labels(store: dict) -> dict[str, str]:
    decisions = {
        item["decision_id"]: item["decision_key"]
        for item in store["records"]
        if item.get("record_type") == "decision"
    }
    return {
        item["node_id"]: (
            f"Decision:{decisions[item['node_id']]}"
            if item["node_type"] == "Decision"
            else f"{item['node_type']}:{item['canonical_ref']['canonical_id']}"
        )
        for item in store["records"]
        if item.get("record_type") == "node"
    }


def trace_labels(result: dict, labels: dict[str, str]) -> list[str]:
    return [labels[item["node_id"]] for item in result["nodes"]]


def main() -> int:
    store = DG.empty_store(
        "decision-graph-example",
        {"workflow_id": "workflow-T1", "run_id": "run-T1"},
        created_at=T0,
    )
    store, claim = DG.register_node(
        store,
        node_type="Claim",
        canonical_ref=owner("wuyong-business-map", "C1"),
        created_at=T0,
    )
    store, decision = DG.record_decision(
        store,
        decision_key="D1",
        category="compatibility_verification",
        authority="accepted",
        task_ref=owner("wuyong-workflow-runtime", "T1"),
        created_at=T0,
        rationale_summary="Compatibility verification is required.",
        basis_refs=[claim],
        outcome={
            "kind": "run_compatibility_tests",
            "summary": "Run compatibility tests for the changed public API.",
        },
        metadata={
            "task_type": "public_api_change",
            "affected_paths": ["src/public_api.py"],
            "tags": ["compatibility"],
            "context_summary": "Public API changed.",
        },
    )
    store, work_unit = DG.register_node(
        store,
        node_type="WorkUnit",
        canonical_ref=owner("wuyong-workflow-runtime", "W1"),
        created_at=T0,
    )
    store, artifact = DG.register_node(
        store,
        node_type="Artifact",
        canonical_ref=owner(
            "wuyong-artifact-provenance", "A1", sha256="a" * 64
        ),
        created_at=T0,
    )
    store, verification = DG.register_node(
        store,
        node_type="Verification",
        canonical_ref=owner(
            "wuyong-verification-gate",
            "V1",
            sha256="b" * 64,
            status="pass",
            ref_kind="acceptance_criterion",
        ),
        created_at=T0,
    )
    for edge_type, source_id, target_id in (
        ("CAUSES", decision, work_unit),
        ("PRODUCED", work_unit, artifact),
        ("VERIFIED_BY", artifact, verification),
    ):
        store, _ = DG.add_relationship(
            store,
            edge_type=edge_type,
            source_id=source_id,
            target_id=target_id,
            created_at=T0,
        )

    labels = friendly_labels(store)
    forward = trace_labels(DG.trace_descendants(store, decision), labels)
    reverse = trace_labels(DG.trace_ancestors(store, verification), labels)

    store, invalidator = DG.register_node(
        store,
        node_type="Verification",
        canonical_ref=owner(
            "wuyong-verification-gate",
            "V-invalidates-C1",
            sha256="c" * 64,
            status="unverified",
            ref_kind="acceptance_criterion",
        ),
        created_at=T1,
    )
    store, _ = DG.record_invalidation(
        store,
        target_node_id=claim,
        invalidator_node_id=invalidator,
        created_at=T2,
        reason_summary="C1 requires review after its canonical owner invalidated it.",
    )
    labels = friendly_labels(store)
    impact_result = DG.analyze_impact(store, claim)
    impact = [
        labels[item["node_id"]]
        for item in impact_result["direct_impact"] + impact_result["transitive_impact"]
    ]

    store, decision_2 = DG.record_decision(
        store,
        decision_key="D2",
        category="compatibility_verification",
        authority="proposed",
        task_ref=owner("wuyong-workflow-runtime", "T1"),
        created_at=T3,
        rationale_summary="A new compatibility strategy is being evaluated.",
        basis_refs=[claim],
        outcome={
            "kind": "evaluate_compatibility_strategy",
            "summary": "Evaluate whether the compatibility suite should change.",
        },
    )
    precedents = DG.find_precedents(
        store,
        category="compatibility_verification",
        current_decision_id=decision_2,
    )
    precedent = precedents[0]
    result = {
        "schema_version": "wuyong-decision-graph-example/v1",
        "closure": [
            "Task:T1",
            "Claim:C1",
            "Decision:D1",
            "WorkUnit:W1",
            "Artifact:A1",
            "Verification:V1(pass)",
        ],
        "trace_decision_descendants": forward,
        "trace_verification_ancestors": reverse,
        "impact_invalidated_claim": {
            "current_validity": impact_result["current_validity"],
            "affected": impact,
            "canonical_objects_mutated": impact_result["canonical_objects_mutated"],
        },
        "precedent_for_D2": {
            "decision": "D1",
            "basis": precedent["basis"],
            "work_units": precedent["work_units"],
            "verification": precedent["verification"],
            "outcome": precedent["outcome"],
            "current_validity": precedent["current_validity"],
            "superseded": precedent["superseded"],
        },
        "projection_digest": DG.rebuild_projection(store)["projection_digest"],
    }
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
