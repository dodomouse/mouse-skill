#!/usr/bin/env python3
"""Targeted contract tests for Unified Graph IR v1 and the Code Map adapter."""

from __future__ import annotations

import ast
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

from unified_graph_adapter import IR, graph_to_legacy, legacy_to_graph, query_graph
from python_ast_graph_extractor import extract_python_graph

ROOT = Path(__file__).resolve().parents[2]


def check(condition: bool, message: str) -> None:
    if not condition: raise AssertionError(message)


def base_graph():
    namespace = "selftest"; evidence_id = IR.stable_evidence_id(namespace, "file://fixture.py", "fixture.py", "ast")
    evidence = IR.Evidence(evidence_id, "source_file", "file://fixture.py", "fixture.py", "sha256:" + "0" * 64,
                           capture_method="ast", extractor="selftest", extractor_version="1", summary="fixture")
    nodes = []
    for type_name, key in (("file", "fixture.py"), ("function", "fixture.py:run"), ("test", "test_fixture.py:test_run")):
        nodes.append(IR.Node(IR.stable_node_id(namespace, type_name, key), namespace, type_name, key,
            graph_kind="code", properties={"canonical_key": key, "domain": "code"}, verification_status="verified",
            confidence="high", freshness="current", evidence_refs=(evidence_id,)))
    edges = (
        IR.Edge(IR.stable_edge_id(namespace, "contains", nodes[0].id, nodes[1].id), namespace, "contains", nodes[0].id, nodes[1].id,
                graph_kind="code", verification_status="verified", confidence="high", freshness="current", evidence_refs=(evidence_id,)),
        IR.Edge(IR.stable_edge_id(namespace, "tested_by", nodes[1].id, nodes[2].id), namespace, "tested_by", nodes[1].id, nodes[2].id,
                graph_kind="cross_domain", properties={"domain":"cross-domain"}, verification_status="candidate", confidence="medium", freshness="current", evidence_refs=(evidence_id,)),
    )
    return IR.GraphDocument("selftest-graph", namespace, "code", evidence=(evidence,), nodes=tuple(nodes), edges=edges)


def bounded_graph():
    namespace = "bounded"
    evidence = tuple(
        IR.Evidence(
            IR.stable_evidence_id(namespace, f"file://item-{index}.py", f"item-{index}.py", "ast"),
            "source_file", f"file://item-{index}.py", f"item-{index}.py",
            source_digest="sha256:" + str(index) * 64, capture_method="ast",
            extractor="selftest", extractor_version="1", summary=f"item {index}",
        )
        for index in range(4)
    )
    nodes = tuple(
        IR.Node(
            IR.stable_node_id(namespace, "function", f"item-{index}.py:run"), namespace, "function", f"run_{index}",
            graph_kind="code", locator=f"item-{index}.py:1", properties={"canonical_key": f"item-{index}.py:run"},
            verification_status="verified", confidence="high", freshness="current", evidence_refs=(evidence[index].id,),
        )
        for index in range(4)
    )
    edges = tuple(
        IR.Edge(
            IR.stable_edge_id(namespace, "calls", nodes[index].id, nodes[index + 1].id), namespace, "calls",
            nodes[index].id, nodes[index + 1].id, graph_kind="code", verification_status="verified",
            confidence="high", freshness="current", evidence_refs=(evidence[index + 1].id,),
        )
        for index in range(3)
    )
    return IR.GraphDocument("bounded-graph", namespace, "code", evidence=evidence, nodes=nodes, edges=edges)


def query_assurance(graph):
    receipt = {
        "schema_version": IR.QUERY_ASSURANCE_SCHEMA_VERSION,
        "graph_id": graph.graph_id,
        "graph_revision": graph.revision,
        "graph_digest": IR.graph_digest(graph),
        "coverage_status": "full",
        "graph_freshness": "current",
        "blind_spots": [],
        "checks": {
            "coverage": {"status": "pass", "evidence_digest": "sha256:" + "c" * 64},
            "freshness": {"status": "pass", "evidence_digest": "sha256:" + "f" * 64},
        },
    }
    receipt["receipt_digest"] = IR.query_assurance_receipt_digest(receipt)
    return {"coverage_status": "full", "graph_freshness": "current", "assurance_receipt": receipt}


def test_core_contract() -> None:
    graph = base_graph(); check(not IR.validate_graph(graph), "valid graph rejected")
    check(IR.graph_digest(graph) == IR.graph_digest(IR.GraphDocument.from_dict(graph.to_dict())), "digest unstable")
    node_keys = set(graph.nodes[0].to_dict()); edge_keys = set(graph.edges[0].to_dict()); evidence_keys = set(graph.evidence[0].to_dict())
    check(node_keys == {"schema_version","graph_kind","id","namespace","type","label","aliases","locator","properties","verification_status","confidence","freshness","evidence_refs","source_refs","claim_refs","observed_at","valid_from","valid_to","superseded_by","revision"}, "Node fields drifted")
    check(edge_keys == node_keys | {"source_id","target_id"}, "Edge fields drifted")
    check(evidence_keys == {"id","kind","source_uri","source_path","source_digest","source_version","source_commit","capture_method","captured_at","extractor","extractor_version","summary","source_identity"}, "Evidence fields drifted")
    first = IR.stable_evidence_id("x", "file://x", "x", "ast")
    check(first == "x:evidence:ast:28cde80ca0822b5101e137d4", "legacy evidence helper bytes changed")
    check(IR.stable_evidence_observation_id("x","file://x","x")==IR.stable_evidence_id("x","file://x","x"),"empty observation helper compatibility changed")
    source_identity=IR.stable_source_identity("x","file://x","x")
    check(source_identity==IR.stable_source_identity("x","file://x","x") and source_identity!=IR.stable_source_identity("x","file://other","other"),"source identity unstable")
    observation_a = IR.stable_evidence_observation_id("x", "file://x", "x", "ast", source_digest="sha256:"+"a"*64, extractor="parser", extractor_version="1")
    observation_b = IR.stable_evidence_observation_id("x", "file://x", "x", "ast", source_digest="sha256:"+"b"*64, extractor="parser", extractor_version="1")
    check(observation_a != observation_b, "distinct source observations collapsed")
    check(observation_a == IR.stable_evidence_observation_id("x", "file://x", "x", "ast", source_digest="sha256:"+"a"*64, extractor="parser", extractor_version="1"), "observation identity unstable")
    check(observation_a == IR.stable_evidence_observation_id("x", "file://x", "x", "ast", source_digest="sha256:"+"a"*64, source_version="display-v2", extractor="parser", extractor_version="1"), "display source_version changed observation identity")
    check(observation_a != IR.stable_evidence_observation_id("x","file://x","x","ast",source_digest="sha256:"+"a"*64,source_commit="commit-2",extractor="parser",extractor_version="1"),"source commit omitted from observation identity")
    check(observation_a != IR.stable_evidence_observation_id("x","file://x","x","regex",source_digest="sha256:"+"a"*64,extractor="parser",extractor_version="1"),"capture method omitted from observation identity")
    check(observation_a != IR.stable_evidence_observation_id("x","file://x","x","ast",source_digest="sha256:"+"a"*64,extractor="parser",extractor_version="2"),"extractor semantics omitted from observation identity")
    observations = (
        IR.Evidence(observation_a,"source_file","file://x","x",source_digest="sha256:"+"a"*64,capture_method="ast",extractor="parser",extractor_version="1",source_identity=source_identity),
        IR.Evidence(observation_b,"source_file","file://x","x",source_digest="sha256:"+"b"*64,capture_method="ast",extractor="parser",extractor_version="1",source_identity=source_identity),
    )
    check(not IR.validate_graph(IR.GraphDocument("observations","x","code",evidence=observations)), "multiple observations of one source rejected")
    legacy_graph = graph.to_dict(); legacy_graph["evidence"][0].pop("source_identity")
    check(not IR.validate_graph(legacy_graph), "legacy v1 evidence without source_identity rejected")
    invalid = IR.Node("n", "selftest", "function", "bad", graph_kind="code", verification_status="verified")
    broken = IR.GraphDocument("bad", "selftest", "code", nodes=(invalid,))
    check(any(item.code == "verified_without_evidence" for item in IR.validate_graph(broken, strict=False)), "verified evidence rule missing")
    dangling_value=graph.nodes[0].to_dict(); dangling_value.update(verification_status="superseded",freshness="stale",superseded_by="missing")
    dangling=IR.GraphDocument("dangling","selftest","code",evidence=graph.evidence,nodes=(IR.Node.from_dict(dangling_value),))
    check(any(item.code=="dangling_supersession" for item in IR.validate_graph(dangling,strict=False)),"dangling supersession accepted")


def test_changesets() -> None:
    graph = base_graph(); original = graph.nodes[0]; key = "fixture.py:helper"
    added = IR.Node(IR.stable_node_id(graph.namespace,"function",key),graph.namespace,"function","helper",graph_kind="code",
                    properties={"canonical_key":key},verification_status="candidate",confidence="medium",freshness="current",evidence_refs=(graph.evidence[0].id,),revision=1)
    change = IR.GraphChangeSet("cs-1",graph.graph_id,0,1,add_nodes=(added,),evidence_refs=(graph.evidence[0].id,))
    result = IR.apply_changeset(graph,change); check(result.applied and result.revision==1,"changeset not applied")
    check(next(x for x in result.graph.nodes if x.id==original.id).to_dict()==original.to_dict(),"unrelated state changed")
    replay = IR.apply_changeset(result.graph,change); check(replay.idempotent_replay and not replay.applied,"replay not idempotent")
    try: IR.apply_changeset(result.graph,IR.GraphChangeSet("stale",graph.graph_id,0,1))
    except IR.StaleRevisionError: pass
    else: raise AssertionError("stale revision accepted")
    try: IR.apply_changeset(graph,IR.GraphChangeSet("jump",graph.graph_id,0,2))
    except IR.ChangeSetConflictError: pass
    else: raise AssertionError("revision jump accepted")
    check(IR.validate_changeset(change,graph)==(),"valid changeset rejected")
    incomplete=change.to_dict(); incomplete.pop("new_revision")
    check(any(x.code=="missing_fields" for x in IR.validate_changeset(incomplete,strict=False)),"changeset shape omission accepted")
    supersede=IR.GraphChangeSet("cs-2",graph.graph_id,1,2,supersede_nodes=({"id":original.id,"superseded_by":added.id},))
    superseded=IR.apply_changeset(result.graph,supersede).graph
    check(next(x for x in superseded.nodes if x.id==original.id).superseded_by==added.id,"supersession missing")
    try: IR.apply_changeset(result.graph,IR.GraphChangeSet("bad-super",graph.graph_id,1,2,supersede_nodes=({"id":original.id,"superseded_by":original.id},)))
    except IR.ChangeSetConflictError: pass
    else: raise AssertionError("self supersession accepted")

    source_identity=IR.stable_source_identity(graph.namespace,"file://generated.py","generated.py")
    observation_id=IR.stable_evidence_observation_id(graph.namespace,"file://generated.py","generated.py","ast",source_digest="sha256:"+"1"*64,extractor="selftest",extractor_version="1")
    observation=IR.Evidence(observation_id,"source_file","file://generated.py","generated.py",source_digest="sha256:"+"1"*64,
                            capture_method="ast",extractor="selftest",extractor_version="1",source_identity=source_identity)
    generated=IR.Node(IR.stable_node_id(graph.namespace,"function","generated.py:run"),graph.namespace,"function","generated.run",
                      graph_kind="code",properties={"canonical_key":"generated.py:run"},verification_status="verified",confidence="high",
                      freshness="current",evidence_refs=(observation.id,),revision=1)
    generated_edge=IR.Edge(IR.stable_edge_id(graph.namespace,"calls",graph.nodes[1].id,generated.id),graph.namespace,"calls",graph.nodes[1].id,generated.id,
                           graph_kind="code",verification_status="verified",confidence="high",freshness="current",evidence_refs=(observation.id,),revision=1)
    observe=IR.GraphChangeSet("cs-observe",graph.graph_id,0,1,add_evidence=(observation,),add_nodes=(generated,),add_edges=(generated_edge,),evidence_refs=(observation.id,))
    observed=IR.apply_changeset(graph,observe)
    check(observation in observed.graph.evidence and generated in observed.graph.nodes and generated_edge in observed.graph.edges,"same-revision evidence/facts not applied")
    check(IR.apply_changeset(observed.graph,observe).idempotent_replay,"evidence changeset replay not idempotent")
    altered=IR.GraphChangeSet("cs-observe",graph.graph_id,0,1,add_evidence=(IR.Evidence.from_dict({**observation.to_dict(),"summary":"different"}),),
                              add_nodes=(generated,),add_edges=(generated_edge,),evidence_refs=(observation.id,))
    check(observe.digest != altered.digest,"evidence omitted from changeset digest")
    try: IR.apply_changeset(observed.graph,altered)
    except IR.ChangeSetConflictError: pass
    else: raise AssertionError("same changeset id with different evidence accepted")

    identical=IR.GraphChangeSet("same-evidence",graph.graph_id,0,1,add_evidence=(graph.evidence[0],),evidence_refs=(graph.evidence[0].id,))
    identical_result=IR.apply_changeset(graph,identical).graph
    check(len(identical_result.evidence)==len(graph.evidence),"identical existing evidence was duplicated")
    conflicting_evidence=IR.Evidence.from_dict({**graph.evidence[0].to_dict(),"summary":"conflict"})
    try: IR.apply_changeset(graph,IR.GraphChangeSet("different-evidence",graph.graph_id,0,1,add_evidence=(conflicting_evidence,),evidence_refs=(conflicting_evidence.id,)))
    except IR.ChangeSetConflictError: pass
    else: raise AssertionError("existing evidence ID with different payload accepted")

    removed_node=graph.nodes[1]; incident=tuple(edge.id for edge in graph.edges if removed_node.id in {edge.source_id,edge.target_id})
    try: IR.apply_changeset(graph,IR.GraphChangeSet("implicit-cascade",graph.graph_id,0,1,remove_nodes=(removed_node.id,)))
    except IR.ChangeSetConflictError: pass
    else: raise AssertionError("node removal implicitly cascaded incident edges")
    explicit=IR.apply_changeset(graph,IR.GraphChangeSet("explicit-edges",graph.graph_id,0,1,remove_nodes=(removed_node.id,),remove_edges=incident)).graph
    check(removed_node.id not in {node.id for node in explicit.nodes} and not ({*incident} & {edge.id for edge in explicit.edges}),"explicit incident-edge removal failed")


def test_query_projection_storage() -> None:
    graph=base_graph(); index=IR.GraphIndex(graph); start=graph.nodes[0].id; target=graph.nodes[2].id
    check(index.get_node(start) is not None,"get-node failed")
    check(target in index.impact((start,),max_depth=2).node_ids,"impact failed")
    check(index.shortest_path(start,target)==(start,graph.nodes[1].id,target),"shortest path unstable")
    check(index.paths(start,target),"path query empty")
    check(index.subgraph((start,graph.nodes[1].id)).edges,"subgraph missing edge")
    check(index.provenance(node_ids=(start,)),"provenance empty")
    check(index.temporal("2026-01-01T00:00:00Z").node_ids,"temporal query empty")
    check(index.cross_domain((graph.nodes[1].id,)).edge_ids,"cross-domain edge types not discovered")
    bridge_types=("exposed_by","implemented_by","implements","persisted_in","triggers","verified_by")
    bridges=tuple(IR.Edge(IR.stable_edge_id(graph.namespace,t,graph.nodes[0].id,graph.nodes[1].id,t),graph.namespace,t,
        graph.nodes[0].id,graph.nodes[1].id,graph_kind="cross_domain",properties={"domain":"cross-domain"},
        verification_status="candidate",confidence="medium",freshness="current",evidence_refs=(graph.evidence[0].id,)) for t in bridge_types)
    bridge_graph=IR.GraphDocument("bridges",graph.namespace,"cross_domain",evidence=graph.evidence,nodes=graph.nodes,edges=bridges)
    discovered=IR.GraphIndex(bridge_graph).cross_domain((graph.nodes[0].id,)).edge_ids
    check({edge.type for edge in bridges}=={IR.GraphIndex(bridge_graph).edges[item].type for item in discovered},"cross-domain relation types collapsed")
    keyword=index.retrieve(IR.QuerySpec(text="run")); check(graph.nodes[1].id in keyword.node_ids,"keyword retrieval failed")
    check(IR.graph_digest(IR.graph_from_json(IR.graph_to_json(graph)))==IR.graph_digest(graph),"JSON roundtrip failed")
    jsonl=IR.graph_to_jsonl(graph); check(IR.graph_digest(IR.graph_from_jsonl(jsonl))==IR.graph_digest(graph),"JSONL roundtrip failed")
    community=IR.build_community_projection(graph); IR.validate_projection(community["contract"],graph)
    check(all({"node_ids","edge_ids","evidence_ids"} <= set(item) for item in community["communities"]),"community provenance missing")
    summaries=IR.build_community_summary_projection(graph); IR.validate_projection(summaries["contract"],graph)
    check(summaries["community_summaries"][0]["evidence_ids"],"community summary provenance missing")
    bundle=IR.build_context_bundle(graph,index.impact((start,),max_depth=2)); IR.validate_projection(bundle["contract"],graph)
    check(bundle["node_ids"] and bundle["evidence_ids"],"context bundle provenance missing")
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)/"index.sqlite"; IR.build_sqlite_index(graph,path)
        connection=sqlite3.connect(path)
        try:
            check(connection.execute("select count(*) from nodes").fetchone()[0]==3,"SQLite nodes incomplete")
            check(connection.execute("select value from graph_meta where key='digest'").fetchone()[0]==IR.graph_digest(graph),"SQLite revision identity missing")
        finally: connection.close()
        sentinel=Path(directory)/"sentinel.sqlite"; connection=sqlite3.connect(sentinel)
        try: connection.execute("create table sentinel(value text)"); connection.execute("insert into sentinel values ('keep')"); connection.commit()
        finally: connection.close()
        try: IR.build_sqlite_index(graph,sentinel)
        except FileExistsError: pass
        else: raise AssertionError("existing SQLite index overwritten without replace=True")
        connection=sqlite3.connect(sentinel)
        try: check(connection.execute("select value from sentinel").fetchone()[0]=="keep","sentinel changed after rejected build")
        finally: connection.close()
        IR.build_sqlite_index(graph,sentinel,replace=True); connection=sqlite3.connect(sentinel)
        try:
            check(connection.execute("select count(*) from nodes").fetchone()[0]==3,"explicit SQLite rebuild failed")
            try: connection.execute("select * from sentinel").fetchall()
            except sqlite3.OperationalError: pass
            else: raise AssertionError("explicit SQLite rebuild retained unrelated sentinel table")
        finally: connection.close()
    metrics=IR.quality_metrics(graph,known_types=("file","function","test","contains","tested_by"))
    required={"orphan_rate","dangling_edge_count","unknown_type_count","evidence_coverage","verified_ratio","candidate_ratio","duplicate_entity_candidates","unresolved_same_as","stale_ratio","superseded_fact_count","temporal_conflict_count","cross_map_bridge_count","bridge_evidence_coverage"}
    check(required <= set(metrics),"quality metric fields missing")


def test_bounded_query_contract() -> None:
    graph = bounded_graph(); index = IR.GraphIndex(graph); start = graph.nodes[0].id
    assurance = query_assurance(graph)
    node_cap = index.retrieve(IR.QuerySpec(start_ids=(start,), direction="downstream", max_depth=3, limit=2, **assurance))
    check(node_cap.shown["nodes"] == 2 and node_cap.total["nodes"] == 4, "node shown/total contract failed")
    check(node_cap.truncated and node_cap.result_status == "truncated" and "node_limit" in node_cap.truncation_reasons, "node cap not reported")
    check(node_cap.budget["nodes"] == 2 and node_cap.shown["estimated_tokens"] > 0, "node/token budget receipt missing")
    check(index.impact((start,), max_depth=1).result_status == "complete", "default non-empty query lost backward-compatible status")

    edge_cap = index.retrieve(IR.QuerySpec(start_ids=(start,), direction="downstream", max_depth=3, limit=4, edge_limit=1, **assurance))
    check(edge_cap.shown["edges"] == 1 and edge_cap.total["edges"] == 3, "edge shown/total contract failed")
    check(edge_cap.truncation_reasons == ("edge_limit",), "edge truncation reason unstable")
    bundle = IR.build_context_bundle(graph, edge_cap); IR.validate_projection(bundle["contract"], graph)
    check({item["id"] for item in bundle["graph"]["edges"]} == set(edge_cap.edge_ids), "context bundle reintroduced omitted edges")
    check({item["id"] for item in bundle["graph"]["evidence"]} == set(edge_cap.evidence_ids), "context bundle evidence is not exact")
    check(bundle["shown"] == dict(edge_cap.shown) and bundle["total"] == dict(edge_cap.total), "context bundle dropped query counts")

    evidence_cap = index.retrieve(IR.QuerySpec(start_ids=(start,), direction="downstream", max_depth=3, limit=4, evidence_limit=2, **assurance))
    check(evidence_cap.shown["evidence"] == 2 and evidence_cap.total["evidence"] == 4, "evidence cap failed")
    check("evidence_limit" in evidence_cap.truncation_reasons, "evidence truncation reason missing")
    token_cap = index.retrieve(IR.QuerySpec(start_ids=(start,), direction="downstream", max_depth=3, limit=4, token_budget=1, **assurance))
    check(token_cap.shown["estimated_tokens"] <= 1 and token_cap.result_status == "truncated", "token cap failed")
    check("token_budget" in token_cap.truncation_reasons, "token truncation reason missing")
    history_graph = replace(
        graph,
        applied_changesets={f"changeset-{item:04d}": "sha256:" + "a" * 64 for item in range(2000)},
    )
    tiny_result = IR.GraphIndex(history_graph).retrieve(IR.QuerySpec(
        start_ids=(start,), direction="downstream", max_depth=3, limit=4,
        token_budget=1, **assurance,
    ))
    tiny_bundle = IR.build_context_bundle(history_graph, tiny_result)
    tiny_receipt = tiny_bundle["bundle_budget_receipt"]
    check(tiny_bundle["graph"]["applied_changesets"] == {}, "context bundle leaked full changeset history")
    check(tiny_receipt["source_applied_changesets_total"] == 2000 and tiny_receipt["source_applied_changesets_shown"] == 0, "changeset omission receipt is incomplete")
    check(tiny_receipt["bundle_estimated_tokens"] < 1000, "tiny item budget produced an unbounded context envelope")
    check(tiny_receipt["bundle_within_declared_item_token_budget"] is False, "bundle receipt hid mandatory envelope cost")
    check(edge_cap.to_dict() == index.retrieve(IR.QuerySpec(start_ids=(start,), direction="downstream", max_depth=3, limit=4, edge_limit=1, **assurance)).to_dict(), "bounded result is nondeterministic")

    missing = index.retrieve(IR.QuerySpec(start_ids=("missing",), **assurance))
    check(missing.result_status == "not_indexed" and missing.diagnostics["missing_start_ids"] == ["missing"], "unknown start was silent")
    stale_value = graph.nodes[0].to_dict(); stale_value.update(freshness="stale")
    stale_graph = IR.GraphDocument(graph.graph_id, graph.namespace, graph.graph_kind, evidence=graph.evidence,
        nodes=(IR.Node.from_dict(stale_value), *graph.nodes[1:]), edges=graph.edges)
    stale = IR.GraphIndex(stale_graph).retrieve(IR.QuerySpec(start_ids=(start,), **assurance))
    check(stale.result_status == "stale" and stale.diagnostics["stale_start_ids"] == [start], "stale start was silent")
    blind = index.retrieve(IR.QuerySpec(text="does-not-exist", blind_spots=("dynamic_dispatch",), **assurance))
    check(blind.result_status == "blind_spot" and blind.diagnostics["blind_spots"] == ["dynamic_dispatch"], "blind spot empty result misreported")
    absent = index.retrieve(IR.QuerySpec(text="does-not-exist", **assurance))
    check(absent.result_status == "confirmed_absence" and not absent.truncated, "confirmed absence assurance failed")
    forged_boolean = index.retrieve(IR.QuerySpec(
        text="does-not-exist", coverage_status="full", graph_freshness="current", assurance_verified=True,
    ))
    check(forged_boolean.result_status == "not_indexed", "bare assurance boolean forged confirmed_absence")
    check(forged_boolean.diagnostics["legacy_assurance_claim_ignored"] is True, "ignored legacy assurance was not diagnosed")
    tampered_receipt = dict(assurance["assurance_receipt"])
    tampered_receipt["graph_digest"] = "sha256:" + "0" * 64
    tampered = index.retrieve(IR.QuerySpec(
        text="does-not-exist", coverage_status="full", graph_freshness="current", assurance_receipt=tampered_receipt,
    ))
    check(tampered.result_status == "not_indexed" and tampered.diagnostics["assurance_status"] == "invalid", "tampered assurance receipt was accepted")

    adapter = query_graph(graph, "impact", node_ids=(start,), max_depth=3, limit=4, edge_limit=1, **assurance)
    check(adapter["shown"]["edges"] == 1 and adapter["result_status"] == "truncated", "adapter omitted bounded contract")
    with tempfile.TemporaryDirectory() as directory:
        graph_path = Path(directory) / "bounded.json"; graph_path.write_text(json.dumps(graph.to_dict()), encoding="utf-8")
        completed = subprocess.run([
            sys.executable, str(ROOT / "wuyong-code-map/scripts/unified_graph_adapter.py"), "query",
            "--input", str(graph_path), "--query", "impact", "--node-id", start,
            "--max-depth", "3", "--limit", "4", "--edge-limit", "1",
            "--coverage-status", "full", "--graph-freshness", "current",
        ], capture_output=True, text=True, timeout=30)
        cli = json.loads(completed.stdout) if completed.returncode == 0 else {}
        check(completed.returncode == 0 and cli.get("shown", {}).get("edges") == 1, f"adapter CLI bounds failed: {completed.stderr}")
        empty_completed = subprocess.run([
            sys.executable, str(ROOT / "wuyong-code-map/scripts/unified_graph_adapter.py"), "query",
            "--input", str(graph_path), "--query", "search", "--text", "does-not-exist",
            "--coverage-status", "full", "--graph-freshness", "current",
        ], capture_output=True, text=True, timeout=30)
        empty_cli = json.loads(empty_completed.stdout) if empty_completed.returncode == 0 else {}
        check(empty_completed.returncode == 0, f"negative assurance CLI failed: {empty_completed.stderr}")
        check(empty_cli.get("result_status") == "not_indexed", "CLI forged confirmed_absence from bare strings")
        check(empty_cli.get("diagnostics", {}).get("assurance_verified") is False, "CLI assurance diagnostics are dishonest")


def test_legacy_adapter() -> None:
    legacy={"说明":"fixture","top_custom":{"kept":True},"证据":[{"编号":"ev:1","类型":"source","来源":"a.py","摘要":"x","custom":"kept"}],
            "节点":[{"编号":"n:1","类型":"函数","名称":"run","置信度":"已验证","证据编号":"ev:1","custom_node":7},
                    {"编号":"n:2","类型":"测试","名称":"test","置信度":"可能","证据编号":"ev:1"}],
            "边":[{"编号":"e:1","起点节点":"n:1","终点节点":"n:2","类型":"被测试覆盖","置信度":"可能","证据编号":"ev:1","custom_edge":8}]}
    graph=legacy_to_graph(legacy); projected=graph_to_legacy(graph)
    check(projected["证据"][0]["编号"]=="ev:1" and projected["证据"][0]["custom"]=="kept","legacy evidence not lossless")
    check(projected["说明"]=="fixture" and projected["top_custom"]=={"kept":True},"legacy top-level metadata changed")
    check(projected["节点"][0]["证据编号"]=="ev:1","legacy evidence refs changed")
    check({item["编号"] for item in projected["节点"]}=={"n:1","n:2"},"legacy node ids changed")
    check(projected["边"][0]["custom_edge"]==8,"legacy edge extension lost")
    check(query_graph(graph,"impact",node_ids=(graph.nodes[0].id,),max_depth=1)["node_ids"],"adapter query failed")
    queries=(("get-node",{"node_id":graph.nodes[0].id}),("neighbors",{"node_id":graph.nodes[0].id}),
             ("path",{"source_id":graph.nodes[0].id,"target_id":graph.nodes[1].id}),
             ("shortest-path",{"source_id":graph.nodes[0].id,"target_id":graph.nodes[1].id}),
             ("subgraph",{"node_ids":tuple(x.id for x in graph.nodes)}),("provenance",{"node_ids":(graph.nodes[0].id,)}),
             ("temporal",{"as_of":"2026-01-01T00:00:00Z"}),("cross-domain",{"node_ids":(graph.nodes[0].id,)}))
    for name,options in queries: check(query_graph(graph,name,**options)==query_graph(graph,name,**options),f"{name} query is nondeterministic")
    with tempfile.TemporaryDirectory() as directory:
        graph_path=Path(directory)/"graph.json"; graph_path.write_text(json.dumps(graph.to_dict(),ensure_ascii=False),encoding="utf-8")
        adapter=ROOT/"wuyong-code-map/scripts/unified_graph_adapter.py"
        temporal=subprocess.run([sys.executable,str(adapter),"query","--input",str(graph_path),"--query","temporal","--as-of","2026-01-01T00:00:00Z"],capture_output=True,text=True,timeout=30)
        check(temporal.returncode==0 and json.loads(temporal.stdout)["node_ids"],f"temporal CLI failed: {temporal.stderr}")
        provenance=subprocess.run([sys.executable,str(adapter),"query","--input",str(graph_path),"--query","provenance","--node-id",graph.nodes[0].id,"--edge-id",graph.edges[0].id],capture_output=True,text=True,timeout=30)
        check(provenance.returncode==0 and json.loads(provenance.stdout)["evidence"],f"provenance CLI failed: {provenance.stderr}")


def test_ast_and_fallback() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory); source=root/"sample.py"; source.write_text("class A:\n    def run(self):\n        return helper()\n",encoding="utf-8")
        first=extract_python_graph(root,source)["graph"]; ids={x.label:x.id for x in first.nodes if x.type in {"class","function"}}
        check(any(x.type=="calls" for x in first.edges),"AST call edge missing")
        source.write_text("\n\nclass A:\n    def run(self):\n        return helper()\n",encoding="utf-8")
        second=extract_python_graph(root,source)["graph"]; shifted={x.label:x.id for x in second.nodes if x.type in {"class","function"}}
        check(ids==shifted,"symbol IDs changed after blank-line insertion")
        source.write_text("def recover(:\n    pass\nclass StillVisible:\n",encoding="utf-8")
        fallback=extract_python_graph(root,source); check(fallback["extraction_mode"]=="regex-fallback","regex fallback not used")
        check(any(x.label=="StillVisible" for x in fallback["graph"].nodes),"fallback candidate missing")
        try: extract_python_graph(root,source,no_touch_paths=("sample.py",))
        except ValueError: pass
        else: raise AssertionError("no_touch bypassed")
        outside=root.parent/"outside.py"; outside.write_text("x=1\n",encoding="utf-8")
        try: extract_python_graph(root,outside)
        except ValueError: pass
        else: raise AssertionError("repository escape accepted")
        outside.unlink()


def test_ast_relative_import_candidates() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve(); package = root / "package"; package.mkdir()
        source = package / "module.py"
        source.write_text(
            "from . import Local as Alias\nfrom . import Other\nfrom . import *\n"
            "from .. import Parent\nfrom .module import Relative\n"
            "from module import Absolute\nimport module as module_alias\n",
            encoding="utf-8",
        )
        untouched = package / "__init__.py"; untouched.write_text("Local = 1\n", encoding="utf-8")
        other_package = root / "other"; other_package.mkdir()
        other_source = other_package / "module.py"; other_source.write_text("from .module import Relative\n", encoding="utf-8")
        original_read_bytes = Path.read_bytes; reads = []

        def explicit_source_only(path):
            check(path in {source, other_source}, f"import target was read: {path}")
            reads.append(path)
            return original_read_bytes(path)

        with patch.object(Path, "read_bytes", explicit_source_only):
            graph = extract_python_graph(root, source, no_touch_paths=("package/__init__.py",))["graph"]
            replay = extract_python_graph(root, source, no_touch_paths=("package/__init__.py",))["graph"]
            other_graph = extract_python_graph(root, other_source)["graph"]
        check(reads == [source, source, other_source], "relative imports caused an extra source read")
        check(IR.graph_digest(graph) == IR.graph_digest(replay), "relative import extraction is nondeterministic")
        modules = {node.label: node for node in graph.nodes if node.type == "module"}
        check(set(modules) == {".", "..", ".module", "module"}, "relative imports disappeared or collapsed into absolute modules")
        check(modules["module"].id == IR.stable_node_id("code-map", "module", "module"), "absolute module identity changed")
        check(modules[".module"].id != next(node.id for node in other_graph.nodes if node.type == "module"), "relative modules from different packages merged")
        check(all(node.properties.get("resolution") == "unresolved" for label, node in modules.items() if label.startswith(".")), "relative import was reported as resolved")
        imports = {next(node.label for node in graph.nodes if node.id == edge.target_id): edge for edge in graph.edges if edge.type == "imports"}
        check(imports["."].properties["imported_names"] == ["*", "Local", "Other"], "same-package names, aliases or wildcard were lost")
        check(imports[".."].properties["import_level"] == 2 and imports[".."].properties["imported_names"] == ["Parent"], "parent package import evidence lost")
        check(imports[".module"].properties["import_level"] == 1 and imports[".module"].properties["imported_names"] == ["Relative"], "relative module evidence lost")
        check(imports["module"].properties["imported_names"] == ["Absolute"], "later plain import overwrote imported names")
        check(all(item.verification_status == "candidate" and item.evidence_refs == (graph.evidence[0].id,) for item in (*modules.values(), *imports.values())), "import candidate provenance changed")
        check(not IR.validate_graph(IR.graph_from_json(IR.graph_to_json(graph))), "relative import graph no longer round-trips")


def test_architecture_boundaries() -> None:
    check(not any(path.is_dir() for path in ROOT.glob("wuyong-graph-*")),"public wuyong-graph skill introduced")
    core_path=ROOT/"wuyong-task-wizard/internal-runtime/graph-ir/unified_graph_ir.py"; tree=ast.parse(core_path.read_text(encoding="utf-8"))
    imports=set()
    for item in ast.walk(tree):
        if isinstance(item,ast.Import): imports.update(alias.name.split(".")[0] for alias in item.names)
        elif isinstance(item,ast.ImportFrom) and item.module: imports.add(item.module.split(".")[0])
    forbidden={"neo4j","langgraph","graphrag","numpy","pandas","sklearn","sentence_transformers"}
    check(not imports & forbidden,"external graph/embedding dependency introduced")
    check(all(name in sys.stdlib_module_names or name=="__future__" for name in imports),f"non-stdlib core import: {imports}")
    schema=json.loads((ROOT/"wuyong-task-wizard/internal-runtime/graph-ir/unified-graph-ir-v1.schema.json").read_text(encoding="utf-8"))
    check(schema["$defs"]["graphKind"]["enum"]==["code","business","cross_domain","task"],"graph_kind schema drifted")
    changeset=set(schema["$defs"]["graph_changeset"]["required"])
    check({"graph_id","base_revision","new_revision","add_evidence","add_nodes","update_nodes","supersede_nodes","remove_nodes","add_edges","update_edges","supersede_edges","remove_edges","evidence_refs"} <= changeset,"changeset schema incomplete")
    check(set(schema["$defs"]["node"]["required"])==set(IR.Node.__dataclass_fields__),"Node schema/core parity failed")
    check(set(schema["$defs"]["edge"]["required"])==set(IR.Edge.__dataclass_fields__),"Edge schema/core parity failed")
    check(set(schema["$defs"]["evidence"]["properties"])==set(IR.Evidence.__dataclass_fields__),"Evidence schema/core property parity failed")
    check(set(schema["$defs"]["evidence"]["required"])==set(IR.Evidence.__dataclass_fields__)-{"source_identity"},"Evidence legacy input compatibility drifted")
    check(changeset==set(IR.GraphChangeSet.__dataclass_fields__),"changeset schema/core parity failed")
    scope=ROOT/"wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py"
    snippet=("import importlib.util,sys; p=sys.argv[1]; s=importlib.util.spec_from_file_location('scope_probe',p); "
             "m=importlib.util.module_from_spec(s); sys.modules['scope_probe']=m; s.loader.exec_module(m); "
             "print(any('unified_graph_ir' in name for name in sys.modules))")
    completed=subprocess.run([sys.executable,"-c",snippet,str(scope)],capture_output=True,text=True,timeout=30)
    check(completed.returncode==0 and completed.stdout.strip().endswith("False"),f"ordinary Scope import loaded Graph core: {completed.stderr}")


def main() -> int:
    tests=(test_core_contract,test_changesets,test_query_projection_storage,test_bounded_query_contract,test_legacy_adapter,test_ast_and_fallback,test_ast_relative_import_candidates,test_architecture_boundaries)
    for test in tests: test()
    print(json.dumps({"status":"pass","tests":len(tests),"schema_version":IR.SCHEMA_VERSION},sort_keys=True)); return 0


if __name__=="__main__": raise SystemExit(main())
