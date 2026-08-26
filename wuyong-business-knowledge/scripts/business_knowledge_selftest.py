#!/usr/bin/env python3
"""End-to-end deterministic selftest for wuyong-business-knowledge."""

from __future__ import annotations

import builtins
import hashlib
import importlib.machinery
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_ROOT))

import business_knowledge_core as core  # noqa: E402


def valid_digest(character: str) -> str:
    return "sha256:" + character * 64


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def run_python_cli(arguments: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run a repository-owned Python JSON protocol with explicit UTF-8 I/O."""

    return subprocess.run(
        [sys.executable, "-X", "utf8", *arguments],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        check=False,
    )


def jsonl(rows: list[dict]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)


def make_map(root: Path, *, node_id: str = "BUS-DISCOVERY", node_type: str = "Feature", label: str = "Device Discovery") -> Path:
    write(root / "kb-config.yml", """target_kb:
  nodes_path: graph/nodes.jsonl
  edges_path: graph/edges.jsonl
  graph_manifest_path: graph/graph-manifest.json
""")
    write(root / "graph/nodes.jsonl", jsonl([{"id": node_id, "type": node_type, "label": label}]))
    write(root / "graph/edges.jsonl", "")
    write(root / "graph/graph-manifest.json", json.dumps({"nodes": "nodes.jsonl", "edges": "edges.jsonl"}))
    return root


def make_quality_map(root: Path) -> Path:
    """A realistic deterministic map with explicit conceptual grouping and domains."""
    write(root / "kb-config.yml", """target_kb:
  nodes_path: graph/nodes.jsonl
  edges_path: graph/edges.jsonl
  graph_manifest_path: graph/graph-manifest.json
""")
    nodes = [
        {"id": "DOMAIN-NET", "type": "Domain", "label": "Networking", "research_role": "excluded"},
        {"id": "DOMAIN-SYNC", "type": "Domain", "label": "Synchronization", "research_role": "excluded"},
        {"id": "DOMAIN-SENSOR", "type": "Domain", "label": "Sensors", "research_role": "excluded"},
        {"id": "FEATURE-DISCOVERY", "type": "Feature", "label": "Device Discovery", "priority": "high", "research_role": "standalone_topic", "conceptual_key": "device-discovery", "domain": "Networking", "known_facts": ["mDNS", "Direct Ethernet", "No manual IP"]},
        {"id": "BEHAVIOR-DISCOVER", "type": "BusinessBehavior", "label": "Discover Devices", "research_role": "supporting_entity", "conceptual_key": "device-discovery", "domain": "Networking"},
        {"id": "REQ-AUTOMATIC", "type": "Requirement", "label": "Automatic Discovery", "research_role": "supporting_entity", "conceptual_key": "device-discovery", "domain": "Networking"},
        {"id": "PROTOCOL-PTP", "type": "Protocol", "label": "PTP Synchronization", "priority": "normal", "research_role": "standalone_topic", "conceptual_key": "ptp-synchronization", "domain": "Synchronization"},
        {"id": "FORMAT-TEDS", "type": "DataFormat", "label": "Sensor TEDS", "priority": "normal", "research_role": "standalone_topic", "conceptual_key": "sensor-teds", "domain": "Sensors"},
        {"id": "SOURCE-1", "type": "Source", "label": "Project source", "research_role": "excluded"},
        {"id": "ALIAS-1", "type": "Alias", "label": "Discovery alias", "research_role": "excluded"},
    ]
    edges = [
        {"id": "E-DISC-MDNS", "from": "FEATURE-DISCOVERY", "to": "BEHAVIOR-DISCOVER", "type": "uses"},
        {"id": "E-DISC-REQ", "from": "FEATURE-DISCOVERY", "to": "REQ-AUTOMATIC", "type": "requires"},
        {"id": "E-DISC-DOMAIN", "from": "FEATURE-DISCOVERY", "to": "DOMAIN-NET", "type": "belongs_to"},
        {"id": "E-PTP-DOMAIN", "from": "PROTOCOL-PTP", "to": "DOMAIN-SYNC", "type": "belongs_to"},
        {"id": "E-TEDS-DOMAIN", "from": "FORMAT-TEDS", "to": "DOMAIN-SENSOR", "type": "belongs_to"},
    ]
    write(root / "graph/nodes.jsonl", jsonl(nodes))
    write(root / "graph/edges.jsonl", jsonl(edges))
    write(root / "graph/graph-manifest.json", json.dumps({"nodes": "nodes.jsonl", "edges": "edges.jsonl"}))
    return root


def source(source_id: str = "SRC-A") -> dict:
    return {
        "source_id": source_id, "url": f"https://standards.example/{source_id.lower()}",
        "title": "Normative standard", "publisher": "Standards Body", "source_type": "standard",
        "tier": "A", "language": "en", "retrieved_at": "2026-08-11T00:00:00Z",
        "fetch_status": "opened", "content_digest": valid_digest("a"), "version": "v2",
    }


def quality_source(source_id: str, *, tier: str, source_type: str, publisher: str, digest_character: str, **extra) -> dict:
    return {
        "source_id": source_id,
        "url": f"https://evidence.example/{source_id.lower()}?utm_source=selftest",
        "title": extra.pop("title", source_id),
        "publisher": publisher,
        "source_type": source_type,
        "tier": tier,
        "language": "en",
        "retrieved_at": "2026-08-11T00:00:00Z",
        "fetch_status": "opened",
        "content_digest": valid_digest(digest_character),
        **extra,
    }


TYPE_FOR_DIMENSION = {
    "definition": "definition", "domain_model": "domain_model", "business_rules": "business_rule",
    "standards": "standard_requirement", "inputs_outputs": "input_output", "failure_modes": "failure_mode",
    "edge_cases": "edge_case", "compatibility": "compatibility", "testing": "acceptance_rule",
    "industry_reference": "industry_reference",
}


def evidence(path: Path, topic_id: str, *, testing: bool = True, conflict: bool = False) -> Path:
    claims = []
    for dimension, claim_type in TYPE_FOR_DIMENSION.items():
        if dimension == "testing" and not testing:
            continue
        claim = {
            "claim_id": f"CLM-{dimension.upper()}", "topic_id": topic_id,
            "statement": f"Evidence-backed {dimension} rule", "claim_type": claim_type,
            "source_ids": ["SRC-A"], "verification_status": "verified", "confidence": "high",
            "normative": claim_type == "standard_requirement", "review_relevance": "changes code-review decision",
        }
        if claim_type in {"failure_mode", "edge_case", "acceptance_rule", "test_requirement"}:
            claim.update({"condition": "review condition", "expected_behavior": "defined behavior", "severity": "high", "review_impact": "detects a business error", "test_coverage": "required"})
        claims.append(claim)
    claims.append({
        "claim_id": "CLM-INVARIANT", "topic_id": topic_id,
        "statement": "Identity remains stable across rediscovery", "claim_type": "invariant",
        "source_ids": ["SRC-A"], "verification_status": "verified", "confidence": "high",
        "normative": False, "review_relevance": "detects identity lifecycle bugs",
    })
    conflicts = []
    if conflict:
        conflicts.append({"conflict_id": "CONFLICT-1", "claim_ids": ["CLM-BUSINESS_RULES", "CLM-INVARIANT"], "topic": topic_id, "severity": "critical", "possible_reason": "version difference", "version_difference": True, "vendor_difference": False, "unresolved": True})
    write(path, json.dumps({
        "sources": [source()], "claims": claims, "conflicts": conflicts,
        "queries": [{
            "query": "device discovery standard failure testing",
            "topic_id": topic_id,
            "round": 1,
            "result_source_ids": ["SRC-A"],
        }],
    }))
    return path


def quality_evidence(path: Path, topic_id: str, *, material_added: bool = True) -> Path:
    sources = [
        quality_source("SRC-RFC-6762", tier="A", source_type="standard", publisher="IETF", digest_character="1", title="RFC 6762 Multicast DNS", standard_id="RFC 6762", version="2013", source_freshness_class="stable_standard"),
        quality_source("SRC-ENG-DISCOVERY", tier="B", source_type="engineering_reference", publisher="Independent Engineering Lab", digest_character="2", title="Multi-interface Discovery Engineering Guide", version="2", source_freshness_class="engineering_reference"),
        quality_source("SRC-INDUSTRY", tier="C", source_type="industry_reference", publisher="Industry Vendor", digest_character="3", title="Discovery Interoperability Practice", version="2026", source_freshness_class="active_product_docs"),
    ]
    specs = [
        ("CLM-DEF", "definition", "Discovery locates available service instances before connection.", ["SRC-RFC-6762"]),
        ("CLM-MODEL", "domain_model", "A logical device can be represented by service, host and endpoint identities.", ["SRC-RFC-6762", "SRC-ENG-DISCOVERY"]),
        ("CLM-RULE", "business_rule", "Discovery and permanent connection are separate lifecycle states.", ["SRC-RFC-6762"]),
        ("CLM-STD", "standard_requirement", "Responders MUST scope multicast DNS behavior to the applicable link.", ["SRC-RFC-6762"]),
        ("CLM-IO", "input_output", "Announcements expose identity and endpoint data used during resolution.", ["SRC-RFC-6762"]),
        ("CLM-FAIL", "failure_mode", "Loss of one network interface must not invalidate discoveries on another active interface.", ["SRC-RFC-6762", "SRC-ENG-DISCOVERY"]),
        ("CLM-EDGE", "edge_case", "Duplicate display names do not prove that two announcements identify one device.", ["SRC-RFC-6762", "SRC-ENG-DISCOVERY"]),
        ("CLM-COMPAT", "compatibility", "Link-local discovery behavior depends on interface scope rather than a global cache.", ["SRC-RFC-6762"]),
        ("CLM-TEST", "acceptance_rule", "Interoperability tests cover multiple NICs, duplicate names, address changes and rediscovery.", ["SRC-ENG-DISCOVERY"]),
        ("CLM-INDUSTRY", "industry_reference", "Industry implementations commonly expose rediscovery diagnostics.", ["SRC-INDUSTRY"]),
        ("CLM-INVARIANT", "invariant", "Stable device identity is not derived only from a mutable display name.", ["SRC-RFC-6762", "SRC-ENG-DISCOVERY"]),
    ]
    claims = []
    for claim_id, claim_type, statement, source_ids in specs:
        claim = {
            "claim_id": claim_id,
            "topic_id": topic_id,
            "statement": statement,
            "claim_type": claim_type,
            "source_ids": source_ids,
            "verification_status": "verified",
            "confidence": "high",
            "review_relevance": "changes a discovery business-correctness decision",
            "observed_at": "2026-08-11T00:00:00Z",
        }
        if claim_type in {"failure_mode", "edge_case", "acceptance_rule"}:
            claim.update({"condition": "discovery lifecycle condition", "expected_behavior": statement, "severity": "high", "review_impact": "review the corresponding control flow and tests", "test_coverage": "required"})
        claims.append(claim)
    synthesis = {
        "topic_id": topic_id,
        "overview": {"summary": "Device discovery finds and resolves devices before a durable connection is established.", "supporting_claim_ids": ["CLM-DEF", "CLM-RULE"]},
        "why_it_matters_to_code_review": {"text": "Code may be technically sound yet business-wrong when it scans only one interface or treats discovery as connection.", "supporting_claim_ids": ["CLM-RULE", "CLM-FAIL"]},
        "core_concepts": [
            {"concept": "Device identity", "explanation": "Identity must remain distinct from display name and endpoint address.", "supporting_claim_ids": ["CLM-MODEL", "CLM-INVARIANT"]},
            {"concept": "Interface scope", "explanation": "Discovery observations belong to an applicable network interface.", "supporting_claim_ids": ["CLM-STD", "CLM-COMPAT"]},
        ],
        "domain_model": {"narrative": "Service instances resolve through hosts and endpoints to a logical device identity.", "actors": ["Discovery client", "Responder"], "objects": ["Service instance", "Device identity", "Network interface"], "states": ["announced", "resolved", "connected"], "relationships": ["service resolves to endpoint", "endpoint belongs to interface"], "supporting_claim_ids": ["CLM-MODEL", "CLM-IO"]},
        "normal_flow": {"steps": ["Discover announcements", "Resolve service and host", "Identify logical device", "Expose connection candidate"], "supporting_claim_ids": ["CLM-DEF", "CLM-IO", "CLM-RULE"]},
        "design_rationale": {"explanations": ["Keeping discovery separate from connection permits rediscovery and multi-interface behavior."], "supporting_claim_ids": ["CLM-RULE", "CLM-FAIL"]},
        "examples": [{"scenario": "One of two NICs disconnects", "explanation": "Discoveries from the remaining interface stay valid.", "supporting_claim_ids": ["CLM-FAIL"], "illustrative": True}],
        "common_misunderstandings": [{"misunderstanding": "A display name is a stable identity.", "correction": "Names can collide; identity needs stronger evidence.", "supporting_claim_ids": ["CLM-EDGE", "CLM-INVARIANT"]}],
    }
    queries = [
        {"query_id": "Q-1", "query": "RFC 6762 multiple interfaces mDNS scope", "query_type": "official_standard", "topic_id": topic_id, "round": 1, "result_source_ids": ["SRC-RFC-6762"]},
        {"query_id": "Q-2", "query": "device discovery multi NIC interoperability testing", "query_type": "testing", "topic_id": topic_id, "round": 1, "result_source_ids": ["SRC-ENG-DISCOVERY"]},
        {"query_id": "Q-3", "query": "discovery duplicate device display names industry behavior", "query_type": "industry_reference", "topic_id": topic_id, "round": 1, "result_source_ids": ["SRC-INDUSTRY"], "parent_query_id": "Q-1", "derived_from_source_id": "SRC-RFC-6762", "reason": "follow the standard terminology into implementation practice"},
    ]
    write(path, json.dumps({"sources": sources, "claims": claims, "conflicts": [], "queries": queries, "topic_synthesis": [synthesis], "research_round": {"round": 1, "material_review_knowledge_added": material_added}}))
    return path


def expect_error(reason: str, callback) -> core.KnowledgeError:
    try:
        callback()
    except core.KnowledgeError as exc:
        assert exc.reason == reason, (exc.reason, reason, str(exc))
        return exc
    raise AssertionError(f"expected {reason}")


def main() -> int:
    import site_renderer

    checks: list[str] = []
    skipped_checks: list[str] = []
    with tempfile.TemporaryDirectory(prefix="business-knowledge-selftest-") as temporary:
        base = Path(temporary).resolve()

        # Missing Business Map is a hard, zero-write dependency gate.
        missing = base / "missing"; missing.mkdir()
        expect_error("business_map_required", lambda: core.resolve_all(missing, None, None))
        assert not (missing / "business-knowledge").exists()
        cli = SCRIPT_ROOT / "business_knowledge_cli.py.source"
        adapter_loader = importlib.machinery.SourceFileLoader(
            "wuyong_business_knowledge_cli_adapter_selftest", str(cli)
        )
        adapter_spec = importlib.util.spec_from_loader(
            adapter_loader.name, adapter_loader
        )
        assert adapter_spec is not None
        cli_adapter = importlib.util.module_from_spec(adapter_spec)
        sys.modules[adapter_spec.name] = cli_adapter
        adapter_loader.exec_module(cli_adapter)

        original_get_source = importlib.machinery.SourceFileLoader.get_source
        original_exec_module = importlib.machinery.SourceFileLoader.exec_module
        original_compile = builtins.compile
        protected_source_reads = 0
        protected_exec_module_calls = 0

        def counted_get_source(loader, fullname):
            nonlocal protected_source_reads
            if Path(loader.path).resolve() == cli_adapter.PROTECTED_CLI.resolve():
                protected_source_reads += 1
            return original_get_source(loader, fullname)

        def reject_protected_exec_module(loader, module):
            nonlocal protected_exec_module_calls
            if Path(loader.path).resolve() == cli_adapter.PROTECTED_CLI.resolve():
                protected_exec_module_calls += 1
                raise AssertionError("protected CLI must execute the verified source, not loader bytecode")
            return original_exec_module(loader, module)

        protected_module_name = "wuyong_business_knowledge_protected_cli"
        previous_protected_module = sys.modules.get(protected_module_name)
        sentinel_module = object()

        def reject_protected_compile(source, filename, mode, *args, **kwargs):
            if Path(filename).resolve() == cli_adapter.PROTECTED_CLI.resolve():
                raise RuntimeError("synthetic protected CLI compile failure")
            return original_compile(source, filename, mode, *args, **kwargs)

        sys.modules[protected_module_name] = sentinel_module
        builtins.compile = reject_protected_compile
        try:
            try:
                cli_adapter._load_protected_cli()
            except RuntimeError as exc:
                assert str(exc) == "synthetic protected CLI compile failure"
            else:
                raise AssertionError("synthetic protected CLI compile failure was not propagated")
            assert sys.modules[protected_module_name] is sentinel_module
        finally:
            builtins.compile = original_compile
            if previous_protected_module is None:
                sys.modules.pop(protected_module_name, None)
            else:
                sys.modules[protected_module_name] = previous_protected_module

        importlib.machinery.SourceFileLoader.get_source = counted_get_source
        importlib.machinery.SourceFileLoader.exec_module = reject_protected_exec_module
        try:
            protected_cli = cli_adapter._load_protected_cli()
        finally:
            importlib.machinery.SourceFileLoader.get_source = original_get_source
            importlib.machinery.SourceFileLoader.exec_module = original_exec_module
        assert protected_source_reads == 1
        assert protected_exec_module_calls == 0
        assert Path(protected_cli.parser.__code__.co_filename).resolve() == cli_adapter.PROTECTED_CLI.resolve()
        assert Path(protected_cli.execute.__code__.co_filename).resolve() == cli_adapter.PROTECTED_CLI.resolve()
        assert protected_cli.core is core
        assert sys.modules[protected_module_name] is protected_cli
        assert protected_cli.__spec__ is not None
        assert protected_cli.__spec__.name == protected_module_name
        assert protected_cli.__loader__ is protected_cli.__spec__.loader
        assert Path(protected_cli.__file__).resolve() == cli_adapter.PROTECTED_CLI.resolve()
        checks.append("cli-adapter-executes-single-verified-source")

        process = run_python_cli([str(cli), "run", "--format", "json"], cwd=missing)
        blocked_json = json.loads(process.stdout)
        assert process.returncode != 0 and blocked_json["reason"] == "business_map_required"
        assert blocked_json["process_success"] is False
        assert blocked_json["knowledge_status"] == "unavailable"
        assert blocked_json["coverage"]["complete"] is False
        assert blocked_json["freshness"]["complete"] is False
        assert blocked_json["gaps"]["present"] is False
        assert blocked_json["conflicts"]["present"] is False
        assert not (missing / "business-knowledge").exists()
        checks.append("missing-map-zero-write")
        checks.append("blocked-nonzero-exit")

        invalid_process = run_python_cli([str(cli), "not-an-action"], cwd=missing)
        invalid_json = json.loads(invalid_process.stdout)
        assert invalid_process.returncode != 0
        assert invalid_json["reason"] == "invalid_arguments"
        assert invalid_json["process_success"] is False
        assert invalid_json["knowledge_status"] == "unavailable"
        checks.append("cli-envelope-invalid-arguments")

        # Canonical cwd default wins and output follows cwd, not skill location.
        default_project = base / "default"; default_project.mkdir(); default_map = make_map(default_project / ".business-map")
        resolved = core.resolve_all(default_project, None, None)
        assert resolved.business_map_root == default_map.resolve()
        assert resolved.output_root == (default_project / "business-knowledge").resolve()
        discover_process = run_python_cli(
            [str(cli), "discover", "--format", "json"], cwd=default_project
        )
        discover_json = json.loads(discover_process.stdout)
        assert discover_process.returncode == 0 and discover_json["status"] == "pass"
        assert discover_json["process_success"] is True
        assert discover_json["knowledge_status"] == "empty"
        assert discover_json["coverage"] == {
            "percent": 0, "topic_count": 0, "target_met_count": 0, "complete": False,
        }
        assert discover_json["freshness"] == {"counts": {}, "complete": False}
        assert discover_json["gaps"] == {"count": 0, "critical_count": 0, "present": False}
        assert discover_json["conflicts"] == {
            "unresolved_count": 0, "critical_count": 0, "present": False,
        }
        assert "directories_scanned" in discover_json and "candidate_count" in discover_json
        checks.append("cwd-default-map-and-output")

        # Explicit map is highest priority even if cwd has other valid candidates.
        explicit = make_map(base / "explicit-map", node_id="BUS-EXPLICIT")
        explicit_resolved = core.resolve_all(default_project, explicit, base / "explicit-output")
        assert explicit_resolved.business_map_root == explicit.resolve()
        assert explicit_resolved.output_root == (base / "explicit-output").resolve()
        invalid_explicit = default_project / "not-a-map"; invalid_explicit.mkdir()
        expect_error("business_map_invalid", lambda: core.resolve_all(default_project, invalid_explicit, None))
        checks.append("explicit-map-and-output-priority")

        # Unique nested map is selected; equal candidates fail with deterministic list.
        nested_project = base / "nested"; nested_project.mkdir(); nested_map = make_map(nested_project / "project-data/business-map")
        nested = core.resolve_all(nested_project, None, None)
        assert nested.business_map_root == nested_map.resolve()
        make_map(nested_project / "second/map", node_id="BUS-SECOND")
        ambiguous = expect_error("business_map_ambiguous", lambda: core.resolve_all(nested_project, None, None))
        assert ambiguous.details["candidates"] == sorted(ambiguous.details["candidates"])
        checks.append("unique-and-ambiguous-discovery")

        # Symlink candidates are not followed outside cwd.
        link_project = base / "links"; link_project.mkdir(); outside = make_map(base / "outside")
        try:
            (link_project / "linked-map").symlink_to(outside, target_is_directory=True)
        except OSError:
            checks.append("symlink-pruning-skip")
            skipped_checks.append("symlink-pruning")
        else:
            expect_error("business_map_required", lambda: core.resolve_all(link_project, None, None))
            checks.append("symlink-pruning")

        # Plan initializes only an owned fact layer and preserves extension types.
        plan_result = core.plan(resolved)
        assert plan_result["topic_count"] == 1
        topics = core.read_jsonl(resolved.output_root / "data/research-topics.jsonl")
        assert topics[0]["target_level"] == "L3"
        assert (resolved.output_root / "manifest.json").is_file()
        checks.append("plan-fact-layer")

        # A display label is only a local hint. Distinct stable Business Map
        # nodes with no explicit conceptual identity remain distinct topics,
        # even when their labels match exactly.
        same_label_project = base / "same-label-distinct"; same_label_project.mkdir()
        same_label_map = make_map(same_label_project / ".business-map")
        write(same_label_map / "graph/nodes.jsonl", jsonl([
            {
                "id": "FEATURE-A", "type": "Feature", "label": "Configuration",
                "research_role": "standalone_topic", "domain": "Module A",
            },
            {
                "id": "FEATURE-B", "type": "Feature", "label": "Configuration",
                "research_role": "standalone_topic", "domain": "Module B",
            },
        ]))
        same_label_resolution = core.resolve_all(same_label_project, None, None)
        same_label_plan = core.plan(same_label_resolution)
        same_label_topics = core.read_jsonl(
            same_label_resolution.output_root / "data/research-topics.jsonl"
        )
        same_label_entities = core.load_map_entities(same_label_map)
        assert same_label_plan["topic_count"] == 2
        assert len({item["topic_id"] for item in same_label_topics}) == 2
        assert {item["domain"] for item in same_label_topics} == {"Module A", "Module B"}
        assert not any(item["canonical_identity_explicit"] for item in same_label_entities)
        checks.append("same-label-no-implicit-topic-merge")

        # An explicit conceptual key remains valid N:1 consolidation evidence.
        explicit_identity_project = base / "same-label-explicit-identity"
        explicit_identity_project.mkdir()
        explicit_identity_map = make_map(explicit_identity_project / ".business-map")
        write(explicit_identity_map / "graph/nodes.jsonl", jsonl([
            {
                "id": "FEATURE-A", "type": "Feature", "label": "Configuration",
                "research_role": "standalone_topic", "domain": "Module A",
                "conceptual_key": "shared-configuration",
            },
            {
                "id": "FEATURE-B", "type": "Feature", "label": "Configuration",
                "research_role": "standalone_topic", "domain": "Module B",
                "conceptual_key": "shared-configuration",
            },
        ]))
        explicit_identity_resolution = core.resolve_all(explicit_identity_project, None, None)
        explicit_identity_plan = core.plan(explicit_identity_resolution)
        explicit_identity_topics = core.read_jsonl(
            explicit_identity_resolution.output_root / "data/research-topics.jsonl"
        )
        assert explicit_identity_plan["topic_count"] == 1
        assert explicit_identity_topics[0]["business_map_node_refs"] == ["FEATURE-A", "FEATURE-B"]
        assert all(
            item["canonical_identity_explicit"]
            for item in core.load_map_entities(explicit_identity_map)
        )
        explicit_identity_topic_id = explicit_identity_topics[0]["topic_id"]
        renamed_explicit_nodes = core.read_jsonl(explicit_identity_map / "graph/nodes.jsonl")
        renamed_explicit_nodes[0]["id"] = "FEATURE-A-RENAMED"
        write(explicit_identity_map / "graph/nodes.jsonl", jsonl(renamed_explicit_nodes))
        core.plan(explicit_identity_resolution)
        renamed_explicit_topic = core.read_jsonl(
            explicit_identity_resolution.output_root / "data/research-topics.jsonl"
        )[0]
        assert renamed_explicit_topic["topic_id"] == explicit_identity_topic_id
        assert renamed_explicit_topic["business_map_node_refs"] == ["FEATURE-A-RENAMED", "FEATURE-B"]
        checks.append("explicit-identity-topic-merge")
        checks.append("explicit-identity-rename-stability")

        # Explicit conceptual-equivalence relationships are also valid merge
        # evidence, independently of label equality.
        explicit_relation_project = base / "explicit-topic-relation"
        explicit_relation_project.mkdir()
        explicit_relation_map = make_map(explicit_relation_project / ".business-map")
        write(explicit_relation_map / "graph/nodes.jsonl", jsonl([
            {
                "id": "TOPIC-A", "type": "Feature", "label": "Configuration",
                "research_role": "standalone_topic", "domain": "Module A",
            },
            {
                "id": "TOPIC-B", "type": "Feature", "label": "Settings",
                "research_role": "standalone_topic", "domain": "Module B",
            },
        ]))
        write(explicit_relation_map / "graph/edges.jsonl", jsonl([
            {"id": "SAME-AB", "from": "TOPIC-A", "to": "TOPIC-B", "type": "same_topic"},
        ]))
        explicit_relation_resolution = core.resolve_all(explicit_relation_project, None, None)
        explicit_relation_plan = core.plan(explicit_relation_resolution)
        explicit_relation_topics = core.read_jsonl(
            explicit_relation_resolution.output_root / "data/research-topics.jsonl"
        )
        assert explicit_relation_plan["topic_count"] == 1
        assert explicit_relation_topics[0]["business_map_node_refs"] == ["TOPIC-A", "TOPIC-B"]
        checks.append("explicit-relation-topic-merge")

        # Relation names are an exact semantic contract, not a substring
        # heuristic. Negative or merely related relation types must not become
        # conceptual-equivalence authority.
        non_equivalence_project = base / "non-equivalence-relations"
        non_equivalence_project.mkdir()
        non_equivalence_map = make_map(non_equivalence_project / ".business-map")
        write(non_equivalence_map / "graph/nodes.jsonl", jsonl([
            {
                "id": "NEG-A", "type": "Feature", "label": "Configuration",
                "research_role": "standalone_topic",
            },
            {
                "id": "NEG-B", "type": "Feature", "label": "Settings",
                "research_role": "standalone_topic",
            },
            {
                "id": "NEG-C", "type": "Feature", "label": "Preferences",
                "research_role": "standalone_topic",
            },
        ]))
        write(non_equivalence_map / "graph/edges.jsonl", jsonl([
            {"id": "NOT-SAME", "from": "NEG-A", "to": "NEG-B", "type": "not_same_topic"},
            {
                "id": "RELATED-KNOWLEDGE", "from": "NEG-B", "to": "NEG-C",
                "type": "related_to_knowledge_topic",
            },
        ]))
        non_equivalence_resolution = core.resolve_all(non_equivalence_project, None, None)
        non_equivalence_plan = core.plan(non_equivalence_resolution)
        non_equivalence_topics = core.read_jsonl(
            non_equivalence_resolution.output_root / "data/research-topics.jsonl"
        )
        assert non_equivalence_plan["topic_count"] == 3
        assert len({item["topic_id"] for item in non_equivalence_topics}) == 3
        checks.append("non-equivalence-relation-no-topic-merge")

        # Reversing Business Map node order must not change the representative
        # canonical identity selected for an explicit equivalence group.
        reversed_relation_project = base / "explicit-topic-relation-reversed"
        reversed_relation_project.mkdir()
        reversed_relation_map = make_map(reversed_relation_project / ".business-map")
        explicit_relation_nodes = core.read_jsonl(explicit_relation_map / "graph/nodes.jsonl")
        write(reversed_relation_map / "graph/nodes.jsonl", jsonl(list(reversed(explicit_relation_nodes))))
        write(reversed_relation_map / "graph/edges.jsonl", jsonl([
            {"id": "SAME-AB", "from": "TOPIC-A", "to": "TOPIC-B", "type": "same_topic"},
        ]))
        reversed_relation_resolution = core.resolve_all(reversed_relation_project, None, None)
        reversed_relation_plan = core.plan(reversed_relation_resolution)
        reversed_relation_topics = core.read_jsonl(
            reversed_relation_resolution.output_root / "data/research-topics.jsonl"
        )
        assert reversed_relation_plan["topic_count"] == 1
        assert reversed_relation_topics[0]["canonical_key"] == explicit_relation_topics[0]["canonical_key"]
        assert reversed_relation_topics[0]["topic_id"] == explicit_relation_topics[0]["topic_id"]
        assert reversed_relation_topics[0]["title"] == explicit_relation_topics[0]["title"]
        checks.append("explicit-relation-input-order-stability")

        # Within an explicit relation group, a declared conceptual identity is
        # the stable representative. A fallback member's map id and input order
        # therefore cannot take over or perturb the public Topic identity.
        mixed_identity_project = base / "mixed-explicit-fallback-relation"
        mixed_identity_project.mkdir()
        mixed_identity_map = make_map(mixed_identity_project / ".business-map")
        mixed_explicit_node = {
            "id": "ZZ-EXPLICIT", "type": "Feature", "label": "Stable Concept",
            "research_role": "standalone_topic", "conceptual_key": "shared-stable",
        }
        mixed_fallback_node = {
            "id": "AA-FALLBACK", "type": "Feature", "label": "Local Projection",
            "research_role": "standalone_topic",
        }
        write(mixed_identity_map / "graph/nodes.jsonl", jsonl([
            mixed_fallback_node, mixed_explicit_node,
        ]))
        write(mixed_identity_map / "graph/edges.jsonl", jsonl([
            {"id": "MIXED-SAME", "from": "AA-FALLBACK", "to": "ZZ-EXPLICIT", "type": "same_topic"},
        ]))
        mixed_identity_resolution = core.resolve_all(mixed_identity_project, None, None)
        mixed_identity_plan = core.plan(mixed_identity_resolution)
        mixed_identity_topic = core.read_jsonl(
            mixed_identity_resolution.output_root / "data/research-topics.jsonl"
        )[0]
        assert mixed_identity_plan["topic_count"] == 1
        assert mixed_identity_topic["canonical_key"] == "business:shared-stable"
        assert mixed_identity_topic["title"] == "Stable Concept"

        renamed_mixed_project = base / "mixed-explicit-fallback-relation-renamed"
        renamed_mixed_project.mkdir()
        renamed_mixed_map = make_map(renamed_mixed_project / ".business-map")
        renamed_fallback_node = {
            **mixed_fallback_node, "id": "00-FALLBACK-RENAMED",
        }
        write(renamed_mixed_map / "graph/nodes.jsonl", jsonl([
            mixed_explicit_node, renamed_fallback_node,
        ]))
        write(renamed_mixed_map / "graph/edges.jsonl", jsonl([
            {
                "id": "MIXED-SAME", "from": "00-FALLBACK-RENAMED",
                "to": "ZZ-EXPLICIT", "type": "same_topic",
            },
        ]))
        renamed_mixed_resolution = core.resolve_all(renamed_mixed_project, None, None)
        renamed_mixed_plan = core.plan(renamed_mixed_resolution)
        renamed_mixed_topic = core.read_jsonl(
            renamed_mixed_resolution.output_root / "data/research-topics.jsonl"
        )[0]
        assert renamed_mixed_plan["topic_count"] == 1
        assert renamed_mixed_topic["canonical_key"] == mixed_identity_topic["canonical_key"]
        assert renamed_mixed_topic["topic_id"] == mixed_identity_topic["topic_id"]
        assert renamed_mixed_topic["title"] == mixed_identity_topic["title"]
        checks.append("mixed-explicit-fallback-representative-stability")

        # Lifecycle continuation is command success even while knowledge still
        # needs another research round.
        next_research_process = run_python_cli(
            [str(cli), "next-research", "--format", "json"],
            cwd=explicit_relation_project,
        )
        next_research_json = json.loads(next_research_process.stdout)
        assert next_research_json["status"] == "research_required"
        assert next_research_process.returncode == 0
        assert next_research_json["process_success"] is True
        assert next_research_json["knowledge_status"] == "partial"
        assert next_research_json["coverage"]["complete"] is False
        checks.append("research-required-zero-exit")
        update_process = run_python_cli(
            [str(cli), "update", "--format", "json"],
            cwd=explicit_relation_project,
        )
        update_json = json.loads(update_process.stdout)
        assert update_json["status"] == "research_required"
        assert update_process.returncode == 0
        assert update_json["process_success"] is True
        assert update_json["knowledge_status"] == "partial"
        assert update_json["freshness"]["complete"] is False
        checks.append("update-research-required-zero-exit")

        # A filtered plan preserves unselected map topics without orphaning them.
        nodes_path = default_map / "graph/nodes.jsonl"
        original_nodes = core.read_jsonl(nodes_path)
        write(nodes_path, jsonl([*original_nodes, {"id": "BUS-SECOND", "type": "Feature", "label": "Second Feature"}]))
        core.plan(resolved)
        core.plan(resolved, topic_filter=topics[0]["topic_id"])
        filtered_topics = core.read_jsonl(resolved.output_root / "data/research-topics.jsonl")
        assert len(filtered_topics) == 2 and not any(item.get("business_map_orphaned") for item in filtered_topics)
        write(nodes_path, jsonl(original_nodes)); core.plan(resolved)
        topics = core.read_jsonl(resolved.output_root / "data/research-topics.jsonl")
        checks.append("filtered-plan-preserves-nonselected")

        # Research cannot proceed from model memory or snippets.
        no_web_project = base / "no-web"; no_web_project.mkdir(); make_map(no_web_project / ".business-map")
        no_web = core.resolve_all(no_web_project, None, None)
        expect_error("web_research_unavailable", lambda: core.research(no_web, None))
        assert not no_web.output_root.exists()
        snippet = base / "snippet.json"
        snippet_source = source(); snippet_source.pop("content_digest"); snippet_source["evidence_origin"] = "search_snippet"
        write(snippet, json.dumps({"sources": [snippet_source], "claims": [{"claim_id": "C", "topic_id": "topic-bus-discovery", "statement": "x", "claim_type": "definition", "source_ids": ["SRC-A"]}]}))
        expect_error("web_evidence_invalid", lambda: core.research(no_web, snippet))
        assert not no_web.output_root.exists()
        checks.append("web-and-snippet-hard-gate")

        # Tier D cannot verify a normative claim.
        tier_d = source(); tier_d["tier"] = "D"
        invalid_normative = base / "tier-d.json"
        write(invalid_normative, json.dumps({"sources": [tier_d], "claims": [{"claim_id": "C-D", "topic_id": topics[0]["topic_id"], "statement": "must", "claim_type": "standard_requirement", "source_ids": ["SRC-A"], "verification_status": "verified", "normative": True}]}))
        expect_error("web_evidence_invalid", lambda: core.research(resolved, invalid_normative))
        invalid_normative_payload = json.loads(invalid_normative.read_text())
        invalid_normative_payload["claims"][0].update({"claim_type": "business_rule", "statement": "Clients MUST retry", "normative": False})
        write(invalid_normative, json.dumps(invalid_normative_payload))
        expect_error("web_evidence_invalid", lambda: core.research(resolved, invalid_normative))
        tier_d_definition = {
            "claim_id": "C-D-DEF", "topic_id": topics[0]["topic_id"], "statement": "anecdotal definition",
            "claim_type": "definition", "source_ids": ["SRC-A"], "verification_status": "verified", "normative": False,
        }
        assert any("Tier D-only" in item for item in core._validate_claims([tier_d_definition], {"SRC-A": tier_d}))
        checks.append("normative-tier-gate")

        # Chinese normative semantics are derived from statement text and use
        # the same Tier A authority gate as English MUST/SHALL claims.
        tier_b = source("SRC-B")
        tier_b.update({"tier": "B", "language": "zh"})
        chinese_normative_claims = [
            {
                "claim_id": f"CLM-ZH-{index}", "topic_id": topics[0]["topic_id"],
                "statement": statement, "claim_type": "business_rule",
                "source_ids": ["SRC-B"], "verification_status": "verified",
                "normative": False,
            }
            for index, statement in enumerate((
                "设备必须支持自动发现。",
                "设备不得使用重复的稳定标识。",
                "用户应当能够看到错误状态。",
                "生产环境禁止使用默认凭据。",
            ), 1)
        ]
        chinese_normative_errors = core._validate_claims(
            chinese_normative_claims, {"SRC-B": tier_b}
        )
        assert all(item["normative"] is True for item in chinese_normative_claims)
        assert sum(
            "verified normative claim requires a Tier A source" in item
            for item in chinese_normative_errors
        ) == len(chinese_normative_claims)
        checks.append("chinese-normative-detection")

        # A bare 应 inside an ordinary word is not a modal requirement. The
        # complete modal 应该 remains normative independently of 响应.
        chinese_descriptive_claims = [
            {
                "claim_id": f"CLM-ZH-DESC-{index}", "topic_id": topics[0]["topic_id"],
                "statement": statement, "claim_type": "business_rule",
                "source_ids": ["SRC-B"], "verification_status": "verified",
                "normative": False,
            }
            for index, statement in enumerate((
                "这是对应设备的配置页面。",
                "系统响应保持稳定。",
                "该策略适应不同网络环境。",
            ), 1)
        ]
        assert core._validate_claims(chinese_descriptive_claims, {"SRC-B": tier_b}) == []
        assert not any(item["normative"] for item in chinese_descriptive_claims)
        chinese_should_claim = {
            "claim_id": "CLM-ZH-SHOULD", "topic_id": topics[0]["topic_id"],
            "statement": "系统响应应该保持稳定。", "claim_type": "business_rule",
            "source_ids": ["SRC-B"], "verification_status": "verified",
            "normative": False,
        }
        chinese_should_errors = core._validate_claims(
            [chinese_should_claim], {"SRC-B": tier_b}
        )
        assert chinese_should_claim["normative"] is True
        assert any(
            "verified normative claim requires a Tier A source" in item
            for item in chinese_should_errors
        )
        checks.append("chinese-normative-false-positive-guard")

        # Vendor-specific normative wording remains an industry reference; it
        # is not promoted to domain-wide normative authority.
        industry_claim = {
            "claim_id": "CLM-ZH-INDUSTRY", "topic_id": topics[0]["topic_id"],
            "statement": "厂商要求设备必须启用自动发现。",
            "claim_type": "industry_reference", "source_ids": ["SRC-B"],
            "verification_status": "verified", "normative": True,
        }
        assert core._validate_claims([industry_claim], {"SRC-B": tier_b}) == []
        assert industry_claim["normative"] is False
        assert core._authority(industry_claim, {"SRC-B": tier_b}) == "industry_reference"
        checks.append("industry-reference-remains-non-normative")

        # URL identity preserves semantic query parameters such as ref while
        # removing only known marketing trackers.
        ref_v1 = core._canonical_url("https://docs.example/spec?ref=v1")
        ref_v2 = core._canonical_url("https://docs.example/spec?ref=v2")
        assert ref_v1 == "https://docs.example/spec?ref=v1"
        assert ref_v2 == "https://docs.example/spec?ref=v2"
        assert ref_v1 != ref_v2
        assert core._canonical_url(
            "https://docs.example/spec?ref=v2&utm_source=x"
        ) == ref_v2
        checks.append("url-ref-preserved")
        assert core._canonical_url(
            "https://docs.example/spec?utm_source=x&fbclid=f&gclid=g&ref_src=legacy"
        ) == "https://docs.example/spec"
        checks.append("tracking-query-removed")
        distinct_ref_sources = core._dedupe_sources([], [
            {"source_id": "SRC-REF-V1", "url": ref_v1},
            {"source_id": "SRC-REF-V2", "url": ref_v2},
        ])
        tracking_duplicate_sources = core._dedupe_sources([], [
            {"source_id": "SRC-CLEAN", "url": "https://docs.example/spec"},
            {"source_id": "SRC-TRACKED", "url": "https://docs.example/spec?utm_source=x"},
        ])
        assert len(distinct_ref_sources) == 2
        assert len(tracking_duplicate_sources) == 1
        checks.append("url-ref-distinct-source-identity")

        # Valid evidence below the target is partial, never a false PASS/L3.
        low = base / "low.json"
        write(low, json.dumps({"sources": [source()], "claims": [{
            "claim_id": "CLM-DEFINITION", "topic_id": topics[0]["topic_id"], "statement": "A definition",
            "claim_type": "definition", "source_ids": ["SRC-A"], "verification_status": "verified",
        }], "queries": [{
            "query": "device discovery definition", "topic_id": topics[0]["topic_id"],
            "round": 1, "result_source_ids": ["SRC-A"],
        }]}))
        assert core.research(resolved, low)["status"] == "partial"
        core.render(resolved)
        partial_validation = core.validate(resolved)
        assert partial_validation["status"] == "partial", partial_validation
        partial_process = run_python_cli(
            [str(cli), "validate", "--format", "json"],
            cwd=default_project,
        )
        partial_json = json.loads(partial_process.stdout)
        assert partial_json["status"] == "partial"
        assert partial_process.returncode == 0
        assert partial_json["process_success"] is True
        assert partial_json["knowledge_status"] == "partial"
        assert partial_json["coverage"]["complete"] is False
        checks.append("partial-zero-exit")
        checks.append("cli-process-and-knowledge-envelope")
        checks.append("incomplete-coverage-partial")

        # Complete review matrix reaches L3; ordinary completeness is not expert-depth L4.
        full = evidence(base / "full.json", topics[0]["topic_id"])
        result = core.research(resolved, full)
        assert result["metrics"]["review_ready_topic_count"] == 1
        coverage = json.loads((resolved.output_root / "data/coverage.json").read_text())
        assert coverage["topics"][0]["knowledge_level"] == "L3"
        assert coverage["topics"][0]["review_ready"] is True
        pack = json.loads((resolved.output_root / "review/review-pack.json").read_text())
        entry = pack["entries"][0]
        assert entry["business_rules"] and entry["failure_modes"] and entry["edge_cases"] and entry["acceptance_rules"]
        graph = json.loads((resolved.output_root / "graph/graph-ir.json").read_text())
        assert graph["schema_version"] == "wuyong-graph-ir/v1" and graph["graph_kind"] == "business"
        assert graph["edges"]
        stored_claims = core.read_jsonl(resolved.output_root / "data/claims.jsonl")
        assert all(item["support_status"] == "single-source" for item in stored_claims)
        diversity_claim = {"source_ids": ["S1", "S2"]}
        core._annotate_support_diversity([diversity_claim], {
            "S1": {"publisher": "Same Vendor", "document_family": "family-one", "url": "https://vendor.example/one"},
            "S2": {"publisher": "Same Vendor", "document_family": "family-two", "url": "https://vendor.example/two"},
        })
        assert diversity_claim["support_status"] == "single-source" and diversity_claim["support_diversity"]["independent_source_count"] == 2
        checks.append("coverage-level-review-pack-provenance")

        # Missing testing and critical unresolved conflict independently block L3.
        matrix_topics = topics
        claims_without_testing = [item for item in json.loads((base / "full.json").read_text())["claims"] if item["claim_type"] not in {"acceptance_rule", "test_requirement"}]
        cov = core._coverage(matrix_topics, claims_without_testing, [])
        assert cov["topics"][0]["coverage"]["testing"] == 0 and not cov["topics"][0]["review_ready"]
        all_claims = json.loads((base / "full.json").read_text())["claims"]
        conflict_rows = [{"topic": topics[0]["topic_id"], "severity": "critical", "unresolved": True}]
        cov_conflict = core._coverage(matrix_topics, all_claims, conflict_rows)
        assert not cov_conflict["topics"][0]["review_ready"]
        ambiguous_conflict = [{"conflict_id": "C-X", "claim_ids": ["A", "B"], "severity": "critical", "unresolved": True}]
        assert core._validate_conflicts(ambiguous_conflict, {"A", "B"}, {
            "A": {"topic_id": "topic-a"}, "B": {"topic_id": "topic-b"},
        })
        no_industry = [item for item in all_claims if item["claim_type"] != "industry_reference"]
        cov_no_industry = core._coverage(matrix_topics, no_industry, [])
        assert cov_no_industry["topics"][0]["knowledge_level"] == "L3" and cov_no_industry["topics"][0]["review_ready"]
        checks.append("critical-dimension-and-conflict-gates")

        # A changed source version/digest makes dependent claims and topics refresh-required.
        changed_payload = json.loads((base / "full.json").read_text())
        changed_payload["sources"][0]["version"] = "v3"
        changed_payload["sources"][0]["content_digest"] = "sha256:" + "b" * 64
        changed_file = base / "changed-source.json"; write(changed_file, json.dumps(changed_payload))
        core.research(resolved, changed_file, refresh=True)
        refreshed_claims = core.read_jsonl(resolved.output_root / "data/claims.jsonl")
        refreshed_topics = core.read_jsonl(resolved.output_root / "data/research-topics.jsonl")
        assert all(item.get("refresh_required") for item in refreshed_claims)
        assert refreshed_topics[0]["knowledge_freshness"] == "refresh_required"
        refreshed_coverage = json.loads((resolved.output_root / "data/coverage.json").read_text())
        assert not refreshed_coverage["topics"][0]["review_ready"] and refreshed_coverage["topics"][0]["knowledge_level"] not in {"L3", "L4"}
        core.research(resolved, changed_file, refresh=True)
        confirmed_claims = core.read_jsonl(resolved.output_root / "data/claims.jsonl")
        confirmed_topics = core.read_jsonl(resolved.output_root / "data/research-topics.jsonl")
        assert not any(item.get("refresh_required") for item in confirmed_claims)
        assert confirmed_topics[0]["knowledge_freshness"] == "current" and confirmed_topics[0]["review_ready"]
        checks.append("source-version-freshness")

        # A realistic map selects standalone topics, consolidates supporting
        # entities, and preserves Business Map-driven navigation domains.
        quality_project = base / "quality-depth"; quality_project.mkdir()
        quality_map = make_quality_map(quality_project / ".business-map")
        quality_resolution = core.resolve_all(quality_project, None, None)
        quality_plan = core.plan(quality_resolution)
        assert quality_plan["topic_count"] == 3
        assert quality_plan["research_role_counts"] == {
            "standalone_topic": 3, "supporting_entity": 2, "excluded": 5,
        }
        quality_topics = core.read_jsonl(quality_resolution.output_root / "data/research-topics.jsonl")
        discovery = next(item for item in quality_topics if item["title"] == "Device Discovery")
        assert discovery["business_map_node_refs"] == ["BEHAVIOR-DISCOVER", "FEATURE-DISCOVERY", "REQ-AUTOMATIC"]
        assert discovery["supporting_entity_refs"] == ["BEHAVIOR-DISCOVER", "REQ-AUTOMATIC"]
        assert discovery["canonical_key"] == "business:device-discovery"
        assert discovery["domain"] == "Networking" and discovery["taxonomy_origin"] == "business_map"
        taxonomy = json.loads((quality_resolution.output_root / "data/domain-taxonomy.json").read_text())
        assert {item["label"] for item in taxonomy["domains"]} == {"Networking", "Sensors", "Synchronization"}
        assert all(item["label"].casefold() != "general" for item in taxonomy["domains"])
        entities = core.read_jsonl(quality_resolution.output_root / "data/entities.jsonl")
        assert {item["research_role"] for item in entities} == {"standalone_topic", "supporting_entity", "excluded"}
        stable_topic_id = discovery["topic_id"]
        nodes_path_quality = quality_map / "graph/nodes.jsonl"
        renamed_nodes = core.read_jsonl(nodes_path_quality)
        for node in renamed_nodes:
            if node.get("id") == "FEATURE-DISCOVERY":
                node["id"] = "FEATURE-DISCOVERY-RENAMED"
        write(nodes_path_quality, jsonl(renamed_nodes))
        renamed_edges = core.read_jsonl(quality_map / "graph/edges.jsonl")
        for edge in renamed_edges:
            if edge.get("from") == "FEATURE-DISCOVERY":
                edge["from"] = "FEATURE-DISCOVERY-RENAMED"
        write(quality_map / "graph/edges.jsonl", jsonl(renamed_edges))
        core.plan(quality_resolution)
        assert next(item for item in core.read_jsonl(quality_resolution.output_root / "data/research-topics.jsonl") if item["title"] == "Device Discovery")["topic_id"] == stable_topic_id
        checks.append("topic-role-consolidation-taxonomy-stability")

        # same_topic/conceptual grouping is an equivalence relation, not an
        # order-dependent one-hop rewrite.  Unknown extension topic_role
        # metadata is retained even when the deterministic research role is a
        # supporting entity.
        transitive_project = base / "transitive-topic"; transitive_project.mkdir()
        transitive_map = make_map(transitive_project / ".business-map")
        write(transitive_map / "graph/nodes.jsonl", jsonl([
            {
                "id": "TOPIC-A", "type": "Feature", "label": "Unified Discovery",
                "research_role": "standalone_topic", "conceptual_key": "unified-discovery",
            },
            {
                "id": "TOPIC-B", "type": "BusinessObject", "label": "Discovery Identity",
                "research_role": "supporting_entity", "conceptual_key": "discovery-identity",
            },
            {
                "id": "TOPIC-C", "type": "PartnerExtensionThing", "label": "Extension Endpoint",
                "priority": "background", "topic_role": "domain_anchor", "conceptual_key": "extension-endpoint",
            },
        ]))
        write(transitive_map / "graph/edges.jsonl", jsonl([
            {"id": "SAME-AB", "from": "TOPIC-A", "to": "TOPIC-B", "type": "same_topic"},
            {"id": "SAME-BC", "from": "TOPIC-B", "to": "TOPIC-C", "type": "same_topic"},
        ]))
        transitive_resolution = core.resolve_all(transitive_project, None, None)
        transitive_plan = core.plan(transitive_resolution)
        transitive_topics = core.read_jsonl(transitive_resolution.output_root / "data/research-topics.jsonl")
        assert transitive_plan["topic_count"] == 1
        assert transitive_topics[0]["business_map_node_refs"] == ["TOPIC-A", "TOPIC-B", "TOPIC-C"]
        extension_entity = next(
            item for item in core.read_jsonl(transitive_resolution.output_root / "data/entities.jsonl")
            if item["entity_id"] == "TOPIC-C"
        )
        assert extension_entity["research_role"] == "supporting_entity"
        assert extension_entity["declared_topic_role"] == "domain_anchor"
        assert extension_entity["extension_topic_role"] == "domain_anchor"
        checks.append("transitive-topic-consolidation-and-extension-role")

        # The next-round packet is gap-driven and contains actual searchable
        # questions/queries grounded in Business Map context.
        packet = core.next_research(quality_resolution)
        discovery_packet = next(item for item in packet["topics_needing_research"] if item["topic_id"] == stable_topic_id)
        assert "testing" in discovery_packet["questions"]
        assert any("Device Discovery" in item["query"] and item["query_type"] == "testing" for item in discovery_packet["queries"])
        assert any("mDNS" in question or "Direct Ethernet" in question or "No manual IP" in question for values in discovery_packet["questions"].values() for question in values)
        assert all(item["query"].strip() and not item["query"].endswith(" query") for item in discovery_packet["queries"])
        assert core.update(quality_resolution)["status"] == "research_required"
        checks.append("gap-driven-next-research-and-update")

        # Realistic multi-source evidence creates an L3 article, not an
        # automatic L4 promotion, and retains authority distinctions.
        quality_file = quality_evidence(base / "quality-evidence.json", stable_topic_id, material_added=True)
        quality_result = core.research(quality_resolution, quality_file)
        quality_coverage = json.loads((quality_resolution.output_root / "data/coverage.json").read_text())
        discovery_coverage = next(item for item in quality_coverage["topics"] if item["topic_id"] == stable_topic_id)
        assert discovery_coverage["knowledge_level"] == "L3" and discovery_coverage["review_ready"] is True
        assert discovery_coverage["expert_depth_gate_met"] is False
        assert quality_result["stop_rule"]["material_review_knowledge_added"] is True
        stored_sources = core.read_jsonl(quality_resolution.output_root / "data/sources.jsonl")
        assert all("utm_source" not in item["url"] for item in stored_sources)
        assert {item["source_freshness_class"] for item in stored_sources} == {"stable_standard", "engineering_reference", "active_product_docs"}
        quality_pack = json.loads((quality_resolution.output_root / "review/review-pack.json").read_text())
        discovery_pack = next(item for item in quality_pack["entries"] if item["topic_id"] == stable_topic_id)
        assert discovery_pack["classified"]["business_rules"]["authoritative"]
        assert discovery_pack["authority_groups"]["advisory"]
        assert {item["authority"] for item in discovery_pack["business_rules"]}.issubset({"normative", "authoritative_engineering", "corroborated_practice", "advisory"})

        # Graph projection must not discard the Business Map's real semantic
        # relationships.  A derived navigation edge is acceptable only when
        # it is labelled explicitly as navigation metadata.
        quality_graph = json.loads((quality_resolution.output_root / "graph/graph-ir.json").read_text())
        semantic_graph_edges = [
            edge for edge in quality_graph.get("edges", [])
            if edge.get("type") in {"uses", "requires", "belongs_to", "same_topic"}
            or (edge.get("properties") or {}).get("taxonomy_origin") == "derived_navigation"
        ]
        assert semantic_graph_edges
        checks.append("realistic-L3-authority-and-freshness")

        # L4 is an explicit expert-depth promotion, while evidence-backed N/A
        # is excluded from the denominator without becoming an automatic 2.
        quality_claims = core.read_jsonl(quality_resolution.output_root / "data/claims.jsonl")
        expert_sources = [*stored_sources, quality_source(
            "SRC-RFC-6763", tier="A", source_type="standard", publisher="IETF DNS-SD Working Group",
            digest_character="8", title="RFC 6763 DNS-Based Service Discovery", standard_id="RFC 6763",
            version="2013", source_freshness_class="stable_standard",
        )]
        expert_claims = [dict(item) for item in quality_claims]
        next(item for item in expert_claims if item["claim_id"] == "CLM-COMPAT")["valid_from"] = "2013-02-01"
        expert_claims.append({
            "claim_id": "CLM-STD-2", "topic_id": stable_topic_id,
            "statement": "A second primary standard defines the service-discovery side of interoperability.",
            "claim_type": "standard_requirement", "source_ids": ["SRC-RFC-6763"],
            "verification_status": "verified", "confidence": "high",
        })
        expert_topic = dict(next(item for item in quality_topics if item["topic_id"] == stable_topic_id))
        expert_topic["expert_depth_required"] = ["version_history", "interoperability", "advanced_failure_analysis"]
        expert_topic["expert_depth"] = {
            "version_history": {"status": "covered", "claim_ids": ["CLM-COMPAT"]},
            "interoperability": {"status": "covered", "claim_ids": ["CLM-COMPAT", "CLM-TEST"]},
            "advanced_failure_analysis": {"status": "covered", "claim_ids": ["CLM-FAIL", "CLM-TEST"]},
        }
        expert_row = core._coverage([expert_topic], expert_claims, [], expert_sources)["topics"][0]
        assert expert_row["knowledge_level"] == "L4" and expert_row["expert_depth_gate_met"] is True
        na_topic = dict(next(item for item in quality_topics if item["topic_id"] == stable_topic_id))
        na_assessment = {
            "claim_id": "CLM-NA-INDUSTRY", "topic_id": stable_topic_id,
            "statement": "Vendor comparison is not needed to decide normative discovery conformance.",
            "claim_type": "definition", "source_ids": ["SRC-INDUSTRY"],
            "verification_status": "verified", "assesses_dimension": "industry_reference",
        }
        na_topic["dimension_status"] = {
            "industry_reference": {
                "status": "not_applicable",
                "reason": "Normative discovery semantics do not require a vendor comparison.",
                "claim_refs": ["CLM-NA-INDUSTRY"], "source_refs": ["SRC-INDUSTRY"],
                "assessed_at": "2026-08-11", "reopen_conditions": ["The review scope expands to vendor behavior."],
            },
        }
        na_claims = [item for item in quality_claims if item["claim_type"] != "industry_reference"] + [na_assessment]
        na_row = core._coverage([na_topic], na_claims, [], stored_sources)["topics"][0]
        assert na_row["dimension_status"]["industry_reference"]["status"] == "not_applicable"
        assert na_row["coverage"]["industry_reference"] == 0 and na_row["review_ready"] is True

        # N/A is not an evidence substitute.  In particular, a reason-only
        # declaration cannot erase every review-critical dimension and promote
        # an otherwise empty topic to L3.
        unsupported_na_topic = dict(next(item for item in quality_topics if item["topic_id"] == stable_topic_id))
        unsupported_na_topic["dimension_status"] = {
            dimension: {
                "status": "not_applicable",
                "reason": f"Fixture claims {dimension} is not applicable without evidence.",
                "claim_ids": [],
            }
            for dimension in core.DIMENSIONS
        }
        unsupported_na_row = core._coverage([unsupported_na_topic], [], [], stored_sources)["topics"][0]
        assert unsupported_na_row["knowledge_level"] != "L3"
        assert unsupported_na_row["review_ready"] is False
        assert set(core.CRITICAL_DIMENSIONS).issubset(set(unsupported_na_row["critical_gaps"]))
        checks.append("L4-expert-depth-and-not-applicable")

        # Protocol expert depth is semantic: callers cannot shrink the
        # canonical gate to one convenient key or support it with an unrelated
        # definition claim.  Matching expert claims can still earn L4.
        protocol_topic = dict(next(item for item in quality_topics if item["topic_id"] == stable_topic_id))
        protocol_topic["business_map_node_type"] = "Protocol"
        protocol_topic["expert_depth_required"] = ["version_history"]
        protocol_topic["expert_depth"] = {
            "version_history": {"status": "covered", "claim_ids": ["CLM-DEF"]},
        }
        shrunk_expert_row = core._coverage([protocol_topic], expert_claims, [], expert_sources)["topics"][0]
        assert shrunk_expert_row["knowledge_level"] == "L3"
        assert shrunk_expert_row["expert_depth_gate_met"] is False

        proper_protocol_topic = dict(protocol_topic)
        proper_protocol_topic["expert_depth_required"] = [
            "version_history", "interoperability", "standards_comparison", "advanced_failure_analysis",
        ]
        proper_protocol_topic["expert_depth"] = {
            "version_history": {"status": "covered", "claim_ids": ["CLM-COMPAT"]},
            "interoperability": {"status": "covered", "claim_ids": ["CLM-COMPAT", "CLM-TEST"]},
            "standards_comparison": {"status": "covered", "claim_ids": ["CLM-STD", "CLM-STD-2"]},
            "advanced_failure_analysis": {"status": "covered", "claim_ids": ["CLM-FAIL", "CLM-TEST"]},
        }
        proper_expert_row = core._coverage([proper_protocol_topic], expert_claims, [], expert_sources)["topics"][0]
        assert proper_expert_row["knowledge_level"] == "L4"
        assert proper_expert_row["expert_depth_gate_met"] is True
        checks.append("L4-semantic-expert-depth-gate")

        # Reader and Reviewer pages are separate projections of the same fact
        # model.  Reader HTML exposes business meaning and readable references,
        # while governance identifiers and evidence mappings remain in the
        # Reviewer/agent entry.
        core.render(quality_resolution)
        topic_page = quality_resolution.output_root / "topics" / f"{stable_topic_id}.html"
        topic_html = topic_page.read_text(encoding="utf-8")
        for marker in (
            "Overview", "Why It Matters", "Core Concepts", "Domain Model",
            "Normal Business Flow", "Business Rules", "Failure Modes", "Testing / Acceptance", "Sources",
        ):
            assert marker in topic_html
        assert "scans only one interface" in topic_html
        assert 'class="relationship-figure"' in topic_html and 'class="flow-figure"' in topic_html
        assert 'class="reader-view"' in topic_html and 'class="reader-nav"' in topic_html
        assert 'href="../review/index.html"' in topic_html

        reader_pages = [quality_resolution.output_root / "index.html"]
        reader_pages.extend((quality_resolution.output_root / "topics").glob("*.html"))
        reader_pages.extend((quality_resolution.output_root / "domains").glob("*.html"))
        reader_html = "\n".join(path.read_text(encoding="utf-8") for path in reader_pages)
        for internal_marker in (
            "CLM-", "SRC-", "CONFLICT-", "Derived from", "Claims (", "Review Ready",
            "Code Review Impact:", "data-verification-status", "Business Map source",
            "claim_id", "source_id", "verification_status", 'id="claim-', 'id="source-',
            "BM-NODE-",
        ):
            assert internal_marker not in reader_html, internal_marker
        assert "RFC 6762 Multicast DNS" in topic_html
        assert "https://evidence.example/" in topic_html
        assert "Freshness" in topic_html

        reviewer_page = quality_resolution.output_root / "review" / "topics" / f"{stable_topic_id}.html"
        reviewer_html = reviewer_page.read_text(encoding="utf-8")
        for reviewer_marker in (
            'class="reviewer-view"', 'class="reviewer-nav"', "Why It Matters to Code Review",
            "CLM-RULE", "verified", "Derived from", "Claims (", "Tier A", "Freshness",
        ):
            assert reviewer_marker in reviewer_html, reviewer_marker
        assert 'href="../../index.html"' in reviewer_html

        quality_search = json.loads(
            (quality_resolution.output_root / "reader-search-index.json").read_text(encoding="utf-8")
        )
        assert any("Device discovery finds and resolves" in str(item.get("text")) for item in quality_search)
        assert any(item.get("section_type") and "snippet" in item for item in quality_search)
        assert all("authority" not in item and "#claim-" not in item.get("url", "") for item in quality_search)
        assert all(not str(item.get("id", "")).startswith(("CLM-", "SRC-")) for item in quality_search)
        reviewer_search = json.loads(
            (quality_resolution.output_root / "review/search-index.json").read_text(encoding="utf-8")
        )
        machine_search = json.loads(
            (quality_resolution.output_root / "search-index.json").read_text(encoding="utf-8")
        )
        assert machine_search == reviewer_search
        assert any(item.get("id") == "CLM-RULE" and item.get("authority") for item in reviewer_search)
        assert any("#claim-CLM-RULE" in item.get("url", "") for item in reviewer_search)
        review_pack = json.loads(
            (quality_resolution.output_root / "review/review-pack.json").read_text(encoding="utf-8")
        )
        review_entry = next(item for item in review_pack["entries"] if item["topic_id"] == stable_topic_id)
        assert {
            "claim_refs", "source_refs", "conflicts", "critical_gaps", "readiness", "authority_groups",
        }.issubset(review_entry)

        reader_source_fallback = site_renderer._source_list(
            [{"source_id": "SRC-INTERNAL-FALLBACK"}], [], view="reader"
        )
        reviewer_source_fallback = site_renderer._source_list(
            [{"source_id": "SRC-INTERNAL-FALLBACK"}], [], view="reviewer"
        )
        assert "SRC-INTERNAL-FALLBACK" not in reader_source_fallback
        assert "SRC-INTERNAL-FALLBACK" in reviewer_source_fallback
        reader_relationship_fallback = site_renderer._relationship_svg(
            [{
                "source_id": stable_topic_id, "target_id": "BM-NODE-INTERNAL-FALLBACK",
                "type": "related_to",
            }],
            {stable_topic_id: "Device Discovery"},
            {stable_topic_id, "BM-NODE-INTERNAL-FALLBACK"},
            view="reader",
        )
        reviewer_relationship_fallback = site_renderer._relationship_svg(
            [{
                "source_id": stable_topic_id, "target_id": "BM-NODE-INTERNAL-FALLBACK",
                "type": "related_to",
            }],
            {
                stable_topic_id: "Device Discovery",
                "BM-NODE-INTERNAL-FALLBACK": "BM-NODE-INTERNAL-FALLBACK",
            },
            {stable_topic_id, "BM-NODE-INTERNAL-FALLBACK"},
            view="reviewer",
        )
        assert "BM-NODE-INTERNAL-FALLBACK" not in reader_relationship_fallback
        assert "BM-NODE-INTERNAL-FALLBACK" in reviewer_relationship_fallback
        assert core.validate(quality_resolution)["status"] == "partial"  # normal PTP/TEDS remain deliberately unresearched
        checks.append("reader-reviewer-html-and-search-isolation")

        # Renderer authority is derived from governed evidence, never trusted
        # from a claim-supplied label.  Review Pack readiness and content must
        # also remain closed over coverage and fact-layer digests.
        fake_tier_d_source = quality_source(
            "SRC-FAKE-AUTHORITY", tier="D", source_type="anecdotal", publisher="Forum",
            digest_character="6",
        )
        fake_authority_claim = {
            "claim_id": "CLM-FAKE-AUTHORITY", "topic_id": stable_topic_id,
            "statement": "A worker-labelled rule", "claim_type": "business_rule",
            "source_ids": ["SRC-FAKE-AUTHORITY"], "verification_status": "candidate",
            "normative": False, "authority": "normative",
        }
        assert site_renderer._claim_authority(
            fake_authority_claim, {"SRC-FAKE-AUTHORITY": fake_tier_d_source},
        ) not in {"normative", "authoritative_engineering", "corroborated_practice"}

        canonical_pack = json.loads((quality_resolution.output_root / "review/review-pack.json").read_text(encoding="utf-8"))
        tampered_pack = json.loads(json.dumps(canonical_pack))
        tampered_entry = next(item for item in tampered_pack["entries"] if item["topic_id"] == stable_topic_id)
        tampered_entry["review_ready"] = False
        tampered_entry["business_rules"][0]["statement"] = "Tampered derived rule"
        write(quality_resolution.output_root / "review/review-pack.json", json.dumps(tampered_pack))
        pack_errors = core.validate(quality_resolution, require_html=False)["errors"]
        assert any(
            "Review Pack" in item and ("readiness" in item.lower() or "digest" in item.lower() or "parity" in item.lower())
            for item in pack_errors
        )
        core.render(quality_resolution)
        checks.append("renderer-authority-and-review-pack-closure")

        # Canonical why_it_matters_to_code_review is sufficient by itself;
        # legacy aliases are compatibility fallbacks only.
        canonical_model_root = base / "canonical-why"
        import site_renderer
        canonical_render = site_renderer.render_site(canonical_model_root, {
            "topics": [{
                "topic_id": "topic-canonical-why", "title": "Canonical Why", "domain": "Test",
                "why_it_matters_to_code_review": "Canonical field reaches the article.",
                "knowledge_level": "L1", "coverage": {}, "business_map_node_refs": ["NODE-1"],
            }],
            "sources": [], "claims": [], "conflicts": [], "coverage": {"topics": [], "metrics": {}},
            "relationships": [], "entities": [], "topic_synthesis": [], "domain_taxonomy": {"domains": []},
        })
        canonical_html = (canonical_model_root / "topics/topic-canonical-why.html").read_text(encoding="utf-8")
        canonical_reviewer_html = (
            canonical_model_root / "review/topics/topic-canonical-why.html"
        ).read_text(encoding="utf-8")
        assert "Why It Matters" in canonical_html and "Canonical field reaches the article." in canonical_html
        assert "Why It Matters to Code Review" in canonical_reviewer_html
        assert "No readable source is linked yet." in canonical_html
        assert "No evidence source is linked yet." not in canonical_html
        assert "No evidence source is linked yet." in canonical_reviewer_html
        assert canonical_render["status"] == "pass" and canonical_render["process_success"] is True
        assert canonical_render["knowledge_status"] == "partial"
        assert canonical_render["coverage"] == {
            "percent": 0, "topic_count": 1, "target_met_count": 0, "complete": False,
        }
        assert canonical_render["freshness"] == {"counts": {"unknown": 1}, "complete": False}
        assert canonical_render["gaps"] == {
            "count": 0, "critical_count": 0, "present": False,
        }
        assert canonical_render["conflicts"] == {
            "unresolved_count": 0, "critical_count": 0, "present": False,
        }
        complete_render = site_renderer.render_site(base / "complete-render-envelope", {
            "topics": [{
                "topic_id": "topic-complete", "title": "Complete", "domain": "Test",
                "knowledge_level": "L1", "target_level": "L1",
                "knowledge_freshness": "current", "coverage": {"definition": 2},
                "business_map_node_refs": ["NODE-COMPLETE"],
            }],
            "sources": [], "claims": [], "conflicts": [], "coverage": {"topics": [], "metrics": {}},
            "relationships": [], "entities": [], "topic_synthesis": [], "domain_taxonomy": {"domains": []},
        })
        assert complete_render["process_success"] is True
        assert complete_render["knowledge_status"] == "complete"
        assert complete_render["coverage"]["complete"] is True
        assert complete_render["freshness"]["complete"] is True

        zero_coverage_render = site_renderer.render_site(base / "zero-coverage-envelope", {
            "topics": [{
                "topic_id": "topic-zero-coverage", "title": "Zero Coverage", "domain": "Test",
                "knowledge_level": "L1", "target_level": "L1",
                "knowledge_freshness": "current", "coverage": {},
                "business_map_node_refs": ["NODE-ZERO-COVERAGE"],
            }],
            "sources": [], "claims": [], "conflicts": [], "coverage": {"topics": [], "metrics": {}},
            "relationships": [], "entities": [], "topic_synthesis": [], "domain_taxonomy": {"domains": []},
        })
        assert zero_coverage_render["process_success"] is True
        assert zero_coverage_render["knowledge_status"] == "partial"
        assert zero_coverage_render["coverage"] == {
            "percent": 0, "topic_count": 1, "target_met_count": 0, "complete": False,
        }

        ordinary_gap_render = site_renderer.render_site(base / "ordinary-gap-envelope", {
            "topics": [{
                "topic_id": "topic-ordinary-gap", "title": "Ordinary Gap", "domain": "Test",
                "priority": "normal", "knowledge_level": "L1", "target_level": "L1",
                "knowledge_freshness": "current", "coverage": {"definition": 2},
                "gaps": ["A non-critical knowledge question remains unanswered."],
                "business_map_node_refs": ["NODE-ORDINARY-GAP"],
            }],
            "sources": [], "claims": [], "conflicts": [],
            "coverage": {"topics": [], "metrics": {"critical_gap_count": 0}},
            "relationships": [], "entities": [], "topic_synthesis": [], "domain_taxonomy": {"domains": []},
        })
        assert ordinary_gap_render["knowledge_status"] == "partial"
        assert ordinary_gap_render["coverage"]["complete"] is True
        assert ordinary_gap_render["gaps"] == {
            "count": 1, "critical_count": 0, "present": True,
        }

        coexist_topic = site_renderer._normalize_topic({
            "topic_id": "topic-coexisting-gaps", "title": "Coexisting Gaps",
            "critical_gaps": ["Critical gap", "Shared gap"],
            "gaps": ["Ordinary gap", "Shared gap"],
        })
        assert coexist_topic["gaps"] == ["Critical gap", "Shared gap", "Ordinary gap"]
        assert coexist_topic["critical_gaps"] == ["Critical gap", "Shared gap"]
        empty_critical_topic = site_renderer._normalize_topic({
            "topic_id": "topic-empty-critical-gaps", "title": "Empty Critical Gaps",
            "critical_gaps": [], "gaps": ["Ordinary gap"],
        })
        assert empty_critical_topic["gaps"] == ["Ordinary gap"]
        assert coexist_topic["gaps"].count("Shared gap") == 1
        empty_critical_render = site_renderer.render_site(base / "empty-critical-gap-envelope", {
            "topics": [{
                "topic_id": "topic-empty-critical", "title": "Empty Critical", "domain": "Test",
                "knowledge_level": "L1", "target_level": "L1",
                "knowledge_freshness": "current", "coverage": {"definition": 2},
                "gaps": ["Ordinary gap"],
                "business_map_node_refs": ["NODE-EMPTY-CRITICAL"],
            }],
            "sources": [], "claims": [], "conflicts": [],
            "coverage": {
                "topics": [{"topic_id": "topic-empty-critical", "critical_gaps": []}],
                "metrics": {"critical_gap_count": 0},
            },
            "relationships": [], "entities": [], "topic_synthesis": [], "domain_taxonomy": {"domains": []},
        })
        assert empty_critical_render["knowledge_status"] == "partial"
        assert empty_critical_render["gaps"] == {
            "count": 1, "critical_count": 0, "present": True,
        }
        empty_critical_pack = json.loads(
            (base / "empty-critical-gap-envelope/review/review-pack.json").read_text(encoding="utf-8")
        )
        assert empty_critical_pack["entries"][0]["critical_gaps"] == []
        assert empty_critical_pack["entries"][0]["readiness"]["critical_gap_count"] == 0
        empty_critical_report = (
            base / "empty-critical-gap-envelope/reports/gaps.html"
        ).read_text(encoding="utf-8")
        assert "Ordinary gap" not in empty_critical_report

        critical_gap_render = site_renderer.render_site(base / "critical-gap-envelope", {
            "topics": [{
                "topic_id": "topic-critical-gap", "title": "Critical Gap", "domain": "Test",
                "priority": "critical", "knowledge_level": "L1", "target_level": "L1",
                "knowledge_freshness": "current", "coverage": {"definition": 2},
                "business_map_node_refs": ["NODE-CRITICAL-GAP"],
            }],
            "sources": [], "claims": [], "conflicts": [],
            "coverage": {
                "topics": [{
                    "topic_id": "topic-critical-gap",
                    "critical_gaps": ["A critical knowledge question remains unanswered."],
                }],
                "metrics": {"critical_gap_count": 1},
            },
            "relationships": [], "entities": [], "topic_synthesis": [], "domain_taxonomy": {"domains": []},
        })
        assert critical_gap_render["knowledge_status"] == "partial"
        assert critical_gap_render["gaps"] == {
            "count": 1, "critical_count": 1, "present": True,
        }
        assert critical_gap_render["metrics"]["critical_gap_count"] == 1
        critical_gap_pack = json.loads(
            (base / "critical-gap-envelope/review/review-pack.json").read_text(encoding="utf-8")
        )
        assert critical_gap_pack["entries"][0]["critical_gaps"] == [
            "A critical knowledge question remains unanswered."
        ]

        custom_freshness_render = site_renderer.render_site(base / "custom-freshness-envelope", {
            "topics": [{
                "topic_id": "topic-custom-freshness", "title": "Custom Freshness", "domain": "Test",
                "knowledge_level": "L1", "target_level": "L1",
                "knowledge_freshness": "vendor-current", "coverage": {"definition": 2},
                "business_map_node_refs": ["NODE-CUSTOM-FRESHNESS"],
            }],
            "sources": [], "claims": [], "conflicts": [], "coverage": {"topics": [], "metrics": {}},
            "relationships": [], "entities": [], "topic_synthesis": [], "domain_taxonomy": {"domains": []},
        })
        assert custom_freshness_render["knowledge_status"] == "partial"
        assert custom_freshness_render["freshness"] == {
            "counts": {"vendor-current": 1}, "complete": False,
        }

        unresolved_conflict_render = site_renderer.render_site(base / "unresolved-conflict-envelope", {
            "topics": [{
                "topic_id": "topic-conflict", "title": "Conflict", "domain": "Test",
                "knowledge_level": "L1", "target_level": "L1",
                "knowledge_freshness": "current", "coverage": {"definition": 2},
                "business_map_node_refs": ["NODE-CONFLICT"],
            }],
            "sources": [], "claims": [],
            "conflicts": [{
                "conflict_id": "CONFLICT-UNKNOWN-STATE", "topic_id": "topic-conflict",
                "severity": "high",
            }],
            "coverage": {"topics": [], "metrics": {"critical_conflict_count": 0}},
            "relationships": [], "entities": [], "topic_synthesis": [], "domain_taxonomy": {"domains": []},
        })
        assert unresolved_conflict_render["knowledge_status"] == "partial"
        assert unresolved_conflict_render["conflicts"] == {
            "unresolved_count": 1, "critical_count": 1, "present": True,
        }
        checks.append("canonical-why-rendering")
        checks.append("render-process-and-knowledge-status-separated")
        checks.append("render-knowledge-status-fail-closed")
        checks.append("render-gap-field-union-and-deduplication")

        # Canonical synthesis uses claim_refs.  Bound prose is accepted and
        # rendered; prose with no claim binding is never projected as fact.
        claim_refs_synthesis = [{
            "topic_id": "topic-claim-refs",
            "overview": {"summary": "Claim-ref-bound overview.", "claim_refs": ["CLM-BOUND"]},
        }]
        bound_claim = {
            "claim_id": "CLM-BOUND", "topic_id": "topic-claim-refs", "claim_type": "definition",
            "statement": "Bound source fact.", "source_ids": ["SRC-BOUND"], "verification_status": "verified",
        }
        assert core._validate_synthesis(
            claim_refs_synthesis, {"CLM-BOUND": bound_claim}, {"topic-claim-refs"},
        ) == []
        synthesis_root = base / "claim-refs-synthesis"
        site_renderer.render_site(synthesis_root, {
            "topics": [{
                "topic_id": "topic-claim-refs", "title": "Claim Refs", "domain": "Test",
                "knowledge_level": "L1", "review_ready": False, "coverage": {},
                "business_map_node_refs": ["NODE-BOUND"],
            }],
            "sources": [{
                "source_id": "SRC-BOUND", "url": "https://evidence.example/bound",
                "title": "Bound Evidence", "publisher": "Evidence Publisher", "tier": "A",
                "content_digest": valid_digest("7"),
            }],
            "claims": [bound_claim], "conflicts": [], "coverage": {"topics": [], "metrics": {}},
            "relationships": [], "entities": [], "domain_taxonomy": {"domains": []},
            "topic_synthesis": claim_refs_synthesis,
        })
        claim_refs_html = (synthesis_root / "topics/topic-claim-refs.html").read_text(encoding="utf-8")
        assert "Claim-ref-bound overview." in claim_refs_html
        unsupported_root = base / "unsupported-synthesis"
        unsupported_model = {
            "topics": [{
                "topic_id": "topic-unsupported", "title": "Unsupported Synthesis", "domain": "Test",
                "knowledge_level": "L1", "review_ready": False, "coverage": {},
                "business_map_node_refs": ["NODE-UNSUPPORTED"],
            }],
            "sources": [], "claims": [], "conflicts": [], "coverage": {"topics": [], "metrics": {}},
            "relationships": [], "entities": [], "domain_taxonomy": {"domains": []},
            "topic_synthesis": [{
                "topic_id": "topic-unsupported",
                "overview": {"summary": "UNSUPPORTED-SYNTHESIS-MUST-NOT-RENDER"},
            }],
        }
        try:
            site_renderer.render_site(unsupported_root, unsupported_model)
        except site_renderer.RenderError:
            pass  # Fail-closed is a valid way to prevent unsupported prose.
        else:
            unsupported_html = (unsupported_root / "topics/topic-unsupported.html").read_text(encoding="utf-8")
            assert "UNSUPPORTED-SYNTHESIS-MUST-NOT-RENDER" not in unsupported_html
        checks.append("canonical-claim-refs-synthesis")

        # Strict new evidence integrity, excerpt hashing, and ISO temporal
        # ordering are deterministic validation boundaries.
        invalid_source = source("SRC-BAD"); invalid_source["content_digest"] = "sha256:not-real"
        assert any("content_digest" in item for item in core._validate_sources([invalid_source], strict_new=True))
        excerpt = "A short relevant excerpt."
        excerpt_source = source("SRC-EXCERPT"); excerpt_source.pop("content_digest")
        excerpt_source.update({"relevant_excerpt": excerpt, "excerpt_digest": "sha256:" + hashlib.sha256(excerpt.encode()).hexdigest()})
        assert core._validate_sources([excerpt_source], strict_new=True) == []
        bad_temporal = [{
            "claim_id": "CLM-TIME", "topic_id": stable_topic_id, "statement": "Temporal claim", "claim_type": "definition",
            "source_ids": ["SRC-EXCERPT"], "verification_status": "candidate", "observed_at": "2026-99-99",
            "valid_from": "2027-01-01", "valid_to": "2026-01-01",
        }]
        temporal_errors = core._validate_claims(bad_temporal, {"SRC-EXCERPT": excerpt_source})
        assert any("ISO-8601" in item for item in temporal_errors) and any("valid_from must not be after valid_to" in item for item in temporal_errors)
        active_docs = quality_source(
            "SRC-CURRENT-API", tier="A", source_type="official API documentation", publisher="API Owner",
            digest_character="4", retrieved_at="2025-01-01T00:00:00Z", current_sensitive=True,
            source_freshness_class="active_software_docs",
        )
        assert core._validate_sources([active_docs], strict_new=True) == []
        assert active_docs["freshness"] == "refresh_required" and active_docs["freshness_policy"]["review_horizon_days"] == 90
        stable_standard = quality_source(
            "SRC-STABLE", tier="A", source_type="standard", publisher="Standards Body", digest_character="5",
            retrieved_at="2020-01-01", source_freshness_class="stable_standard",
        )
        assert core._validate_sources([stable_standard], strict_new=True) == []
        assert stable_standard["freshness"] == "current" and stable_standard["freshness_policy"]["review_horizon_days"] is None
        dangling_synthesis = [{"topic_id": stable_topic_id, "overview": {"summary": "Unsupported", "supporting_claim_ids": ["NO-CLAIM"]}}]
        assert core._validate_synthesis(dangling_synthesis, {}, {stable_topic_id})
        checks.append("digest-temporal-and-synthesis-closure")

        # Stop applies to an all-normal project once its target is met and a
        # round adds no material review knowledge; it is not high-topic-only.
        normal_project = base / "normal-stop"; normal_project.mkdir()
        normal_map = make_map(normal_project / ".business-map", node_id="NORMAL-DISCOVERY", label="Normal Discovery")
        normal_nodes = core.read_jsonl(normal_map / "graph/nodes.jsonl")
        normal_nodes[0].update({"priority": "normal", "research_role": "standalone_topic", "conceptual_key": "normal-discovery"})
        write(normal_map / "graph/nodes.jsonl", jsonl(normal_nodes))
        normal_resolution = core.resolve_all(normal_project, None, None)
        core.plan(normal_resolution)
        normal_topic_id = core.read_jsonl(normal_resolution.output_root / "data/research-topics.jsonl")[0]["topic_id"]
        normal_evidence = quality_evidence(base / "normal-evidence.json", normal_topic_id, material_added=False)
        normal_result = core.research(normal_resolution, normal_evidence)
        assert normal_result["stop_rule"]["coverage_target_met"] is True
        assert normal_result["stop_rule"]["stop"] is True and normal_result["stop_rule"]["reason"] == "diminishing_return"
        persisted_stop = core.status(normal_resolution)["next_research"]["stop_rule"]
        assert persisted_stop["stop"] is True
        assert persisted_stop["coverage_target_met"] == normal_result["stop_rule"]["coverage_target_met"]
        assert persisted_stop["reason"] == normal_result["stop_rule"]["reason"]
        checks.append("normal-topic-stop-rule")

        # Incremental Business Map addition preserves verified knowledge and only adds a new planned topic.
        claims_before = (resolved.output_root / "data/claims.jsonl").read_text()
        prior_nodes = core.read_jsonl(nodes_path)
        write(nodes_path, jsonl([*prior_nodes, {"id": "BUS-PROTOCOL", "type": "Protocol", "label": "Discovery Protocol"}]))
        incremental = core.plan(resolved)
        assert incremental["changed_or_new_topic_count"] == 1
        assert (resolved.output_root / "data/claims.jsonl").read_text() == claims_before
        assert len(core.read_jsonl(resolved.output_root / "data/research-topics.jsonl")) == 3
        checks.append("incremental-preserves-verified")

        # Unknown existing files cannot be appropriated without an ownership manifest.
        foreign_project = base / "foreign"; foreign_project.mkdir(); make_map(foreign_project / ".business-map")
        foreign_output = foreign_project / "business-knowledge"; write(foreign_output / "notes.txt", "mine")
        foreign_resolution = core.resolve_all(foreign_project, None, None)
        expect_error("output_root_unowned", lambda: core.plan(foreign_resolution))
        assert (foreign_output / "notes.txt").read_text() == "mine"
        checks.append("manifest-ownership")

        # A staged file failure leaves the entire previously published batch intact.
        baseline_config = (resolved.output_root / "config.json").read_bytes()
        baseline_claims = (resolved.output_root / "data/claims.jsonl").read_bytes()
        original_atomic = core._atomic_text
        calls = 0
        def fail_second(path: Path, text: str) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected staged write failure")
            original_atomic(path, text)
        core._atomic_text = fail_second
        try:
            try:
                core._publish(resolved.output_root, {"config.json": "new\n", "data/claims.jsonl": "new\n"}, {})
            except OSError:
                pass
            else:
                raise AssertionError("injected publish failure did not fail")
        finally:
            core._atomic_text = original_atomic
        assert (resolved.output_root / "config.json").read_bytes() == baseline_config
        assert (resolved.output_root / "data/claims.jsonl").read_bytes() == baseline_claims
        checks.append("atomic-batch-rollback")

        # Renderer projection is reproducible from facts when the renderer is present.
        try:
            import site_renderer  # noqa: F401
        except ImportError:
            checks.append("html-projection-pending-renderer")
        else:
            core.render(resolved)
            baseline_graph = (resolved.output_root / "graph/graph-ir.json").read_bytes()
            baseline_manifest = (resolved.output_root / "manifest.json").read_bytes()
            original_replace = site_renderer.os.replace
            render_replace_calls = 0
            def fail_render_replace(source_path, destination_path):
                nonlocal render_replace_calls
                render_replace_calls += 1
                if render_replace_calls == 8:
                    raise OSError("injected render publish failure")
                return original_replace(source_path, destination_path)
            site_renderer.os.replace = fail_render_replace
            try:
                expect_error("render_failed", lambda: core.render(resolved))
            finally:
                site_renderer.os.replace = original_replace
            assert (resolved.output_root / "graph/graph-ir.json").read_bytes() == baseline_graph
            assert (resolved.output_root / "manifest.json").read_bytes() == baseline_manifest
            (resolved.output_root / "index.html").unlink()
            core.render(resolved)
            assert (resolved.output_root / "index.html").is_file()
            search = json.loads((resolved.output_root / "search-index.json").read_text(encoding="utf-8"))
            assert any("Device Discovery" in json.dumps(item) for item in search)
            validation = core.validate(resolved)
            assert validation["status"] == "blocked" and any("topic/coverage closure" in item for item in validation["errors"])
            pack = json.loads((resolved.output_root / "review/review-pack.json").read_text(encoding="utf-8"))
            discovery_entry = next(item for item in pack["entries"] if item["topic_id"] == topics[0]["topic_id"])
            assert discovery_entry["critical_gaps"] == []
            discovery_entry["critical_gaps"] = ["testing"]
            write(resolved.output_root / "review/review-pack.json", json.dumps(pack))
            mismatch = core.validate(resolved)
            assert any("Review Pack gaps do not match coverage" in item for item in mismatch["errors"])
            core.render(resolved)
            write(resolved.output_root / "assets/search-data.js", "window.BK_SEARCH_INDEX=[];\n")
            search_mismatch = core.validate(resolved)
            assert any("search-data:index-parity" in item for item in search_mismatch["errors"])
            core.render(resolved)
            checks.append("html-derived-search-and-validation")

        # Direct callers can propagate the Wizard's no_touch write boundary.
        protected_project = base / "protected"; protected_project.mkdir(); make_map(protected_project / ".business-map")
        expect_error(
            "output_boundary",
            lambda: core.resolve_all(protected_project, None, None, no_touch_paths=[Path("business-knowledge")]),
        )
        assert not (protected_project / "business-knowledge").exists()
        expect_error(
            "output_boundary",
            lambda: core.resolve_all(protected_project, None, None, no_touch_paths=[Path("business-knowledge/data")]),
        )
        checks.append("no-touch-output-boundary")

    print(
        json.dumps(
            {
                "status": "pass",
                "checks": checks,
                "check_count": len(checks),
                "skipped": len(skipped_checks),
                "skipped_checks": skipped_checks,
                "coverage_complete": not skipped_checks,
                "required_checks_complete": True,
                "diagnostic_warnings": [
                    f"{item} was not executed because symbolic-link creation is unavailable"
                    for item in skipped_checks
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
