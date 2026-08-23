#!/usr/bin/env python3
"""Targeted regression tests for the Business Map Unified Graph IR adapter."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys


SCRIPT_ROOT = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_ROOT.parent
FIXTURE = SKILL_ROOT / "selftests" / "fixtures" / "graph-ir-business"
sys.path.insert(0, str(SCRIPT_ROOT))

import business_graph_ir_adapter as adapter  # noqa: E402
from _business_kb_common import load_jsonl, sources_from_registry  # noqa: E402


EXTERNAL_NODES = {
    "CODE-CUSTOMER-SERVICE": ("CodeSymbol", "CustomerService"),
    "CODE-LOGIN-HANDLER": ("CodeSymbol", "login_handler"),
    "CODE-LOGIN-API": ("API", "POST /login"),
    "CODE-USERS-TABLE": ("DatabaseTable", "users"),
    "CODE-LOGIN-E2E": ("TestCase", "login_e2e"),
    "CODE-AUTH-BIOMETRIC": ("DeviceCommand", "AUTH_BIOMETRIC"),
}


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _fixture() -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    nodes, node_errors = load_jsonl(FIXTURE / "legacy-nodes.jsonl")
    edges, edge_errors = load_jsonl(FIXTURE / "legacy-edges.jsonl")
    claims, claim_errors = load_jsonl(FIXTURE / "claim-source-map.jsonl")
    sources, source_errors = sources_from_registry(FIXTURE / "source-registry.yml")
    errors = [*node_errors, *edge_errors, *claim_errors, *source_errors]
    _assert(not errors, f"fixture parse errors: {errors}")
    return nodes, edges, sources, claims


def _external_graph(ir: object) -> object:
    evidence_id = ir.stable_evidence_id(
        "code", "repo://synthetic-login", "src/login.py", "static_analysis"
    )
    evidence = ir.Evidence(
        id=evidence_id,
        kind="static_code_evidence",
        source_uri="repo://synthetic-login",
        source_path="src/login.py",
        source_digest="sha256:synthetic",
        source_commit="fixture",
        capture_method="static_analysis",
        captured_at="2026-08-09T00:00:00Z",
        extractor="wuyong-code-map",
        extractor_version="fixture/v1",
        summary="Synthetic static code inventory",
    )
    nodes = []
    for legacy_id, (node_type, label) in EXTERNAL_NODES.items():
        nodes.append(
            ir.Node(
                id=ir.stable_node_id("code", node_type, legacy_id),
                namespace="code",
                type=node_type,
                label=label,
                graph_kind="code",
                locator=f"fixture:{legacy_id}",
                properties={"legacy_id": legacy_id},
                verification_status="candidate",
                confidence="medium",
                freshness="current",
                evidence_refs=(evidence_id,),
                source_refs=("SRC-CODE-CANDIDATE",),
                observed_at="2026-08-09T00:00:00Z",
            )
        )
    graph = ir.GraphDocument(
        graph_id="synthetic-code-map",
        namespace="code",
        graph_kind="code",
        evidence=(evidence,),
        nodes=tuple(nodes),
    )
    ir.validate_graph(graph)
    return graph


def _expect_adapter_error(callable_: object, fragment: str) -> None:
    try:
        callable_()
    except adapter.BusinessGraphAdapterError as exc:
        _assert(fragment in str(exc), f"unexpected error: {exc}")
    else:
        raise AssertionError(f"expected BusinessGraphAdapterError containing {fragment!r}")


def main() -> int:
    ir = adapter._load_graph_ir()
    legacy_nodes, legacy_edges, sources, claims = _fixture()
    external = _external_graph(ir)
    graph = adapter.legacy_to_graph(
        legacy_nodes,
        legacy_edges,
        sources,
        claims,
        external_graphs=(external,),
    )
    _assert(graph.schema_version == "wuyong-graph-ir/v1", "wrong schema version")
    _assert(graph.graph_kind == "business", "wrong graph kind")
    _assert(not ir.validate_graph(graph), "canonical graph validation failed")
    _assert(
        graph.to_dict() == ir.GraphDocument.from_dict(graph.to_dict()).to_dict(),
        "GraphDocument serialization is not lossless",
    )

    relation_types = {edge.type for edge in graph.edges}
    required = {
        "implements", "exposed_by", "persisted_in", "verified_by", "triggers",
        "implemented_by",
    }
    _assert(required <= relation_types, "required cross-domain Login relations are missing")
    for edge in graph.edges:
        if edge.type not in required:
            continue
        _assert(edge.source_refs and edge.claim_refs, f"{edge.type} lacks trace refs")
        _assert(len(edge.evidence_refs) >= 2, f"{edge.type} lacks source+claim evidence")
        referenced_kinds = {
            item.kind for item in graph.evidence if item.id in edge.evidence_refs
        }
        _assert(
            {"business_source", "business_claim"} <= referenced_kinds,
            f"{edge.type} evidence does not resolve to both Source and Claim records",
        )
        _assert(edge.verification_status == "candidate", f"{edge.type} overstates verification")
        _assert(edge.confidence == "medium", f"{edge.type} overstates confidence")
    imported = [
        node for node in graph.nodes
        if node.properties.get("adapter_kind") == "external_graph_node"
    ]
    _assert(len(imported) == len(EXTERNAL_NODES), "external shortlist was not imported exactly once")
    _assert(
        all(node.namespace == "business" and node.properties.get("origin_namespace") == "code"
            for node in imported),
        "external nodes must be namespace-safe projections with origin provenance",
    )
    legacy_id_to_ir = {
        node.properties.get("legacy_id"): node.id
        for node in graph.nodes
        if node.properties.get("adapter_kind") == "legacy_business_node"
    }
    login_sources = tuple(
        legacy_id_to_ir[item]
        for item in (
            "BUS-LOGIN", "BUS-FEATURE-LOGIN", "BUS-USER-ACCOUNT",
            "BUS-LOGIN-BUTTON", "BUS-BIOMETRIC-LOGIN",
        )
    )
    bridge_query = ir.GraphIndex(graph).cross_domain(login_sources, max_depth=1)
    bridge_nodes = [node for node in graph.nodes if node.id in bridge_query.node_ids]
    bridge_edges = [edge for edge in graph.edges if edge.id in bridge_query.edge_ids]
    _assert(len(bridge_edges) == 6, "cross_domain query did not return the six Login bridges")
    _assert({edge.type for edge in bridge_edges} == required,
            "cross_domain query returned the wrong relation types")
    bridge_edge_evidence = {ref for edge in bridge_edges for ref in edge.evidence_refs}
    complete_fact_evidence = bridge_edge_evidence | {
        ref for node in bridge_nodes for ref in node.evidence_refs
    }
    _assert(
        bridge_edge_evidence <= set(bridge_query.evidence_ids),
        "cross_domain query lost bridge-edge evidence compatibility",
    )
    _assert(
        set(bridge_query.evidence_ids) == complete_fact_evidence,
        "cross_domain query did not preserve the complete node+edge evidence closure",
    )
    bridge_bundle = ir.build_context_bundle(graph, bridge_query)
    ir.validate_projection(bridge_bundle["contract"], graph)
    _assert(
        {item["id"] for item in bridge_bundle["graph"]["evidence"]} == complete_fact_evidence,
        "cross_domain result could not materialize a complete context bundle",
    )
    _assert(
        all(
            {item.kind for item in ir.GraphIndex(graph).provenance(edge_ids=(edge.id,))}
            >= {"business_source", "business_claim"}
            for edge in bridge_edges
        ),
        "cross_domain query provenance is not Source/Claim traceable",
    )

    at_2024 = adapter.resolve_identity(graph, "Client", as_of="2024-06-01T00:00:00Z")
    _assert(at_2024["status"] == "resolved", "2024 alias should resolve")
    _assert(len(at_2024["canonical_node_ids"]) == 2, "same_as group was not preserved")
    at_2025 = adapter.resolve_identity(graph, "Client", as_of="2025-06-01T00:00:00Z")
    _assert(at_2025["status"] == "ambiguous", "overlapping temporal aliases must be ambiguous")
    _assert(at_2025["conflict_edge_ids"], "identity conflict evidence was not surfaced")
    at_2026 = adapter.resolve_identity(graph, "Client", as_of="2026-06-01T00:00:00Z")
    _assert(at_2026["status"] == "resolved", "expired alias must not remain active")
    _assert(len(at_2026["canonical_node_ids"]) == 1, "2026 Client should resolve to one identity")
    crm = adapter.resolve_identity(graph, "CRM-A", as_of="2026-06-01T00:00:00Z")
    _assert(crm["status"] == "resolved" and len(crm["canonical_node_ids"]) == 2,
            "same_as identity resolution failed")

    roundtrip = adapter.graph_to_legacy(graph)
    _assert(
        roundtrip["nodes"] == sorted(legacy_nodes, key=lambda item: item["id"]),
        "legacy node round-trip changed payloads",
    )
    expected_edges = sorted(
        legacy_edges,
        key=lambda item: (item["source"], item["type"], item["target"], item.get("id", "")),
    )
    _assert(roundtrip["edges"] == expected_edges, "legacy edge round-trip changed payloads")

    renamed_nodes = copy.deepcopy(legacy_nodes)
    renamed_edges = copy.deepcopy(legacy_edges)
    renamed_nodes[0]["id"] = "BUS-CUSTOMER-A-RENAMED"
    for edge in renamed_edges:
        if edge.get("source") == "BUS-CUSTOMER-A":
            edge["source"] = "BUS-CUSTOMER-A-RENAMED"
        if edge.get("target") == "BUS-CUSTOMER-A":
            edge["target"] = "BUS-CUSTOMER-A-RENAMED"
    renamed_graph = adapter.legacy_to_graph(
        renamed_nodes,
        renamed_edges,
        sources,
        claims,
        external_graphs=(external,),
    )
    original_entities = {
        (node.type, node.properties.get("canonical_identity")): node.id
        for node in graph.nodes
        if node.properties.get("adapter_kind") == "legacy_business_node"
    }
    renamed_entities = {
        (node.type, node.properties.get("canonical_identity")): node.id
        for node in renamed_graph.nodes
        if node.properties.get("adapter_kind") == "legacy_business_node"
    }
    _assert(
        renamed_entities == original_entities,
        "legacy id rename changed canonical business entity IDs",
    )
    original_alias_ids = {
        (node.properties.get("canonical_node_id"), node.properties.get("alias_kind"), node.label): node.id
        for node in graph.nodes
        if node.properties.get("adapter_kind") == "business_alias"
    }
    renamed_alias_ids = {
        (node.properties.get("canonical_node_id"), node.properties.get("alias_kind"), node.label): node.id
        for node in renamed_graph.nodes
        if node.properties.get("adapter_kind") == "business_alias"
    }
    _assert(renamed_alias_ids == original_alias_ids, "legacy id rename changed alias IDs")
    _assert(
        {(edge.type, edge.source_id, edge.target_id): edge.id for edge in renamed_graph.edges}
        == {(edge.type, edge.source_id, edge.target_id): edge.id for edge in graph.edges},
        "legacy endpoint rename changed canonical relation IDs",
    )
    renamed_roundtrip = adapter.graph_to_legacy(renamed_graph)
    _assert(
        any(node["id"] == "BUS-CUSTOMER-A-RENAMED" for node in renamed_roundtrip["nodes"]),
        "legacy rename was not preserved by round-trip",
    )

    changed_identity_nodes = copy.deepcopy(legacy_nodes)
    changed_identity_nodes[0]["business_identity"]["canonical_key"] = "customer-account-sonodaq"
    changed_identity_graph = adapter.legacy_to_graph(
        changed_identity_nodes,
        legacy_edges,
        sources,
        claims,
        external_graphs=(external,),
    )
    original_customer_id = original_entities[("BusinessObject", "customer-account-a")]
    changed_customer_id = next(
        node.id
        for node in changed_identity_graph.nodes
        if node.properties.get("legacy_id") == "BUS-CUSTOMER-A"
    )
    _assert(
        changed_customer_id != original_customer_id,
        "canonical_key change with the same legacy id must change the stable node ID",
    )

    namespaced_nodes = copy.deepcopy(legacy_nodes)
    namespaced_nodes[0]["business_identity"]["namespace"] = "hardware"
    software_channel = copy.deepcopy(namespaced_nodes[0])
    software_channel["id"] = "BUS-CUSTOMER-A-SOFTWARE"
    software_channel["business_identity"]["namespace"] = "software"
    software_channel["business_identity"]["aliases"] = []
    namespaced_nodes.append(software_channel)
    namespaced_graph = adapter.legacy_to_graph(
        namespaced_nodes,
        legacy_edges,
        sources,
        claims,
        external_graphs=(external,),
    )
    namespaced_entities = {
        node.properties.get("legacy_id"): node
        for node in namespaced_graph.nodes
        if node.properties.get("adapter_kind") == "legacy_business_node"
    }
    hardware_entity = namespaced_entities["BUS-CUSTOMER-A"]
    software_entity = namespaced_entities["BUS-CUSTOMER-A-SOFTWARE"]
    _assert(
        hardware_entity.id != software_entity.id,
        "different Business identity namespaces merged equal type/canonical_key entities",
    )
    _assert(
        hardware_entity.namespace == software_entity.namespace == "business",
        "Business identity namespace must not replace the Graph IR domain namespace",
    )
    _assert(
        hardware_entity.properties.get("identity_namespace") == "hardware"
        and software_entity.properties.get("identity_namespace") == "software",
        "Business identity namespace was not preserved in canonical node properties",
    )
    reordered_namespaced_graph = adapter.legacy_to_graph(
        list(reversed(namespaced_nodes)),
        legacy_edges,
        sources,
        claims,
        external_graphs=(external,),
    )
    reordered_ids = {
        node.properties.get("legacy_id"): node.id
        for node in reordered_namespaced_graph.nodes
        if node.properties.get("adapter_kind") == "legacy_business_node"
    }
    _assert(
        reordered_ids["BUS-CUSTOMER-A"] == hardware_entity.id
        and reordered_ids["BUS-CUSTOMER-A-SOFTWARE"] == software_entity.id,
        "namespace-aware canonical entity IDs changed with input ordering",
    )

    colliding_nodes = copy.deepcopy(legacy_nodes)
    collision = copy.deepcopy(colliding_nodes[0])
    collision["id"] = "BUS-CUSTOMER-A-DUPLICATE"
    collision["business_identity"]["aliases"] = []
    colliding_nodes.append(collision)
    _expect_adapter_error(
        lambda: adapter.legacy_to_graph(
            colliding_nodes, legacy_edges, sources, claims, external_graphs=(external,)
        ),
        "canonical identity collision",
    )
    _expect_adapter_error(
        lambda: adapter.legacy_to_graph(
            [collision, *legacy_nodes], legacy_edges, sources, claims, external_graphs=(external,)
        ),
        "canonical identity collision",
    )

    missing_claim = copy.deepcopy(legacy_edges)
    missing_claim[2].pop("claim_ids")
    _expect_adapter_error(
        lambda: adapter.legacy_to_graph(
            legacy_nodes, missing_claim, sources, claims, external_graphs=(external,)
        ),
        "requires both source and claim evidence",
    )
    _expect_adapter_error(
        lambda: adapter.legacy_to_graph(legacy_nodes, legacy_edges, sources, claims),
        "missing endpoint",
    )
    bad_alias_nodes = copy.deepcopy(legacy_nodes)
    bad_alias_nodes[0]["business_identity"]["aliases"][0]["valid_from"] = "2027-01-01"
    _expect_adapter_error(
        lambda: adapter.legacy_to_graph(
            bad_alias_nodes, legacy_edges, sources, claims, external_graphs=(external,)
        ),
        "valid_from must not follow valid_to",
    )
    missing_same_as_evidence = copy.deepcopy(legacy_edges)
    missing_same_as_evidence[0]["source_ids"] = []
    _expect_adapter_error(
        lambda: adapter.legacy_to_graph(
            legacy_nodes, missing_same_as_evidence, sources, claims, external_graphs=(external,)
        ),
        "requires both source and claim evidence",
    )

    print(json.dumps({
        "status": "passed",
        "nodes": len(graph.nodes),
        "edges": len(graph.edges),
        "evidence": len(graph.evidence),
        "cross_domain_relations": sorted(required),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
