#!/usr/bin/env python3
"""End-to-end deterministic selftest for wuyong-business-knowledge."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_ROOT))

import business_knowledge_core as core  # noqa: E402


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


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


def source(source_id: str = "SRC-A") -> dict:
    return {
        "source_id": source_id, "url": f"https://standards.example/{source_id.lower()}",
        "title": "Normative standard", "publisher": "Standards Body", "source_type": "standard",
        "tier": "A", "language": "en", "retrieved_at": "2026-08-11T00:00:00Z",
        "fetch_status": "opened", "content_digest": "sha256:fixture", "version": "v2",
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


def expect_error(reason: str, callback) -> core.KnowledgeError:
    try:
        callback()
    except core.KnowledgeError as exc:
        assert exc.reason == reason, (exc.reason, reason, str(exc))
        return exc
    raise AssertionError(f"expected {reason}")


def main() -> int:
    checks: list[str] = []
    with tempfile.TemporaryDirectory(prefix="business-knowledge-selftest-") as temporary:
        base = Path(temporary).resolve()

        # Missing Business Map is a hard, zero-write dependency gate.
        missing = base / "missing"; missing.mkdir()
        expect_error("business_map_required", lambda: core.resolve_all(missing, None, None))
        assert not (missing / "business-knowledge").exists()
        cli = SCRIPT_ROOT / "business_knowledge.py"
        process = subprocess.run([sys.executable, str(cli), "run", "--format", "json"], cwd=missing, capture_output=True, text=True, check=False)
        assert process.returncode != 0 and json.loads(process.stdout)["reason"] == "business_map_required"
        assert not (missing / "business-knowledge").exists()
        checks.append("missing-map-zero-write")

        # Canonical cwd default wins and output follows cwd, not skill location.
        default_project = base / "default"; default_project.mkdir(); default_map = make_map(default_project / ".business-map")
        resolved = core.resolve_all(default_project, None, None)
        assert resolved.business_map_root == default_map.resolve()
        assert resolved.output_root == (default_project / "business-knowledge").resolve()
        discover_process = subprocess.run([sys.executable, str(cli), "discover", "--format", "json"], cwd=default_project, capture_output=True, text=True, check=False)
        discover_json = json.loads(discover_process.stdout)
        assert discover_process.returncode == 0 and discover_json["status"] == "pass"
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
        assert core.validate(resolved)["status"] == "partial"
        checks.append("incomplete-coverage-partial")

        # Complete matrix reaches L4 (therefore genuine L3 Review Ready) and creates review pack/provenance.
        full = evidence(base / "full.json", topics[0]["topic_id"])
        result = core.research(resolved, full)
        assert result["metrics"]["review_ready_topic_count"] == 1
        coverage = json.loads((resolved.output_root / "data/coverage.json").read_text())
        assert coverage["topics"][0]["knowledge_level"] == "L4"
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
        changed_payload["sources"][0]["content_digest"] = "sha256:changed"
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
            search = json.loads((resolved.output_root / "search-index.json").read_text())
            assert any("Device Discovery" in json.dumps(item) for item in search)
            validation = core.validate(resolved)
            assert validation["status"] == "blocked" and any("topic/coverage closure" in item for item in validation["errors"])
            pack = json.loads((resolved.output_root / "review/review-pack.json").read_text())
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

    print(json.dumps({"status": "pass", "checks": checks, "check_count": len(checks)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
