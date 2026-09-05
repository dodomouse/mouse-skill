#!/usr/bin/env python3
"""End-to-end selftests for BUILD/MAINTAIN/PROMOTE/PROJECT lifecycle."""

from __future__ import annotations

import json
import re
import tempfile
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path

from business_context_projection import ProjectionError, check as check_context, generate as generate_context
from business_kb_bootstrap import bootstrap_business_kb
from business_knowledge_lifecycle import PACK_SCHEMA, _load_state, coverage, digest, maintain, project_pages, promote, validate_lifecycle, validate_pack
from business_map import business_knowledge_candidate, main as business_map_main


HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
PROVIDER_BRANDS = {"graphify", "code-review-graph", "codegraph", "archify"}


def canonical_public_skill_names() -> set[str]:
    names: set[str] = set()
    for skill_root in sorted(REPO_ROOT.glob("wuyong-*")):
        if not skill_root.is_dir() or not (skill_root / "SKILL.md").is_file():
            continue
        version_path = skill_root / "VERSION"
        capability_path = skill_root / "skill.capability.json"
        assert version_path.is_file() and capability_path.is_file()
        capability = json.loads(capability_path.read_text(encoding="utf-8"))
        invocation = capability.get("invocation")
        assert isinstance(invocation, dict)
        assert invocation.get("user_entry") is True
        assert invocation.get("internal_only") is False
        names.add(skill_root.name)
    return names


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def dump(path: Path, value: object) -> None:
    write(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def base_pack(pack_id: str = "PACK-BUILD-1") -> dict:
    sources = [
        {
            "source_id": "SRC-DEVICE", "title": "Device domain specification",
            "source_type": "internal_doc", "source_scope": "internal",
            "usage_scope": "internal_only", "evidence_level": "business_verified",
            "review_status": "reviewed", "fetch_status": "local_read",
            "local_path": "docs/device-domain.md", "content_digest": digest("device-v1"),
        },
        {
            "source_id": "SRC-PLATFORM", "title": "Platform specification",
            "source_type": "internal_doc", "source_scope": "internal",
            "usage_scope": "internal_only", "evidence_level": "business_verified",
            "review_status": "reviewed", "fetch_status": "local_read",
            "local_path": "docs/platform.md", "content_digest": digest("platform-v1"),
        },
    ]
    claims = [
        {"claim_id": "C-DEVICE", "claim_type": "concept", "subject": "Device", "predicate": "definition", "object": "captures signals", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True},
        {"claim_id": "C-PLATFORM", "claim_type": "purpose", "subject": "Platform", "predicate": "definition", "object": "operates devices", "source_ids": ["SRC-PLATFORM"], "review_status": "reviewed", "business_verified": True},
        {"claim_id": "C-REL", "claim_type": "workflow", "subject": "Device", "predicate": "part_of", "object": "Platform", "source_ids": ["SRC-DEVICE", "SRC-PLATFORM"], "review_status": "reviewed", "business_verified": True},
    ]
    entities = [
        {"id": "DEVICE", "type": "BusinessObject", "label": "Device", "canonical_key": "device", "claim_ids": ["C-DEVICE"], "context_priority": "core", "context_glossary": {"preferred_term": "Device", "short_definition": "A business device that captures signals.", "claim_id": "C-DEVICE"}},
        {"id": "PLATFORM", "type": "BusinessObject", "label": "Platform", "canonical_key": "platform", "claim_ids": ["C-PLATFORM"], "context_priority": "core", "context_glossary": {"preferred_term": "Platform", "short_definition": "The business platform that operates devices.", "claim_id": "C-PLATFORM"}},
    ]
    relationships = [{"id": "DEVICE-PART-OF-PLATFORM", "source": "DEVICE", "target": "PLATFORM", "type": "part_of", "claim_ids": ["C-REL"]}]
    material = {"sources": sources, "claims": claims, "entities": entities, "relationships": relationships}
    return {
        "candidate_pack_id": pack_id, "schema_version": PACK_SCHEMA,
        "producer": "business-map-lifecycle-selftest", "created_at": "2026-08-12T00:00:00Z",
        "scope": {"domain": "fixture"}, "source_digest": digest(sources),
        "target_binding": {"target_mode": "portable", "domain": "project"},
        "origin": "explicit_build", "sources": sources, "claims": claims,
        "entity_candidates": entities, "relationship_candidates": relationships,
        "verification_gap_candidates": [], "conflict_candidates": [],
        "knowledge_page_candidates": [], "proposed_actions": [],
    }


def seal(pack: dict) -> dict:
    pack["source_digest"] = digest(pack["sources"])
    return pack


def bootstrap(repo: Path) -> Path:
    result = bootstrap_business_kb(repo, repo / ".business-map")
    assert result["status"] == "pass"
    return Path(str(result["target_kb_root"]))


def main() -> int:
    cases: list[str] = []
    temp_parent = Path("/private/tmp") if Path("/private/tmp").is_dir() else None
    with tempfile.TemporaryDirectory(prefix="business-map-lifecycle-", dir=temp_parent) as raw:
        parent = Path(raw)

        repo = parent / "build-repo"
        repo.mkdir()
        pack_path = repo / "candidate.json"
        dump(pack_path, base_pack())
        cli_stdout = StringIO()
        with redirect_stdout(cli_stdout):
            returncode = business_map_main([
                "build", "--repository-root", str(repo),
                "--candidate-pack", str(pack_path), "--format", "json",
            ])
        assert returncode == 0, cli_stdout.getvalue()
        built = json.loads(cli_stdout.getvalue())
        assert built["operation"] == "BUILD" and built["status"] == "passed"
        kb = repo / ".business-map"
        state = _load_state(kb)
        assert (len(state["sources"]), len(state["claims"]), len(state["nodes"]), len(state["edges"])) == (2, 3, 2, 1)
        context = (kb / "projections/CONTEXT.md").read_text(encoding="utf-8")
        assert "A business device that captures signals." in context
        assert check_context(kb)["status"] == "passed"
        cases.append("build-from-empty-through-projection-validate")

        malformed = base_pack("PACK-MALFORMED")
        malformed["unexpected"] = True
        malformed["claims"] = ["not-an-object"]
        malformed_errors = validate_pack(malformed)
        assert any("unsupported field" in item for item in malformed_errors)
        assert any("claims items must be objects" in item for item in malformed_errors)
        candidate_schema = json.loads((HERE.parent / "templates/knowledge-candidate-pack.schema.json").read_text(encoding="utf-8"))
        assert candidate_schema["properties"]["claims"]["items"]["$ref"] == "#/$defs/claim"
        assert set(candidate_schema["$defs"]["claim"]["required"]) >= {"subject", "predicate", "object", "source_ids", "review_status"}
        assert candidate_schema["properties"]["verification_gap_candidates"]["items"]["$ref"] == "#/$defs/verificationGap"
        cases.append("candidate-pack-envelope-and-item-schema")

        repo_ontology = parent / "ontology-repo"
        repo_ontology.mkdir()
        kb_ontology = bootstrap(repo_ontology)
        ontology_pack = base_pack("PACK-ONTOLOGY")
        ontology_pack["claims"][0]["subject"] = "Instrument"
        ontology_pack["entity_candidates"][0].update({"id": "INSTRUMENT", "type": "DomainInstrument", "label": "Instrument", "canonical_key": "instrument"})
        ontology_pack["entity_candidates"] = ontology_pack["entity_candidates"][:1]
        ontology_pack["relationship_candidates"] = []
        ontology_pack["ontology_updates"] = {"node_types": ["DomainInstrument"], "edge_types": []}
        ontology_pack = seal(ontology_pack)
        ontology_result = promote(kb_ontology, ontology_pack)
        ontology_decision = next(row for row in ontology_result["decisions"] if row["record_type"] == "ontology" and row["candidate_id"] == "node_types:DomainInstrument")
        assert ontology_decision["decision"] == "ADMIT"
        assert "DomainInstrument" in _load_state(kb_ontology)["ontology"]["node_types"]
        cases.append("explicit-ontology-admission")

        before = {key: len(state[key]) for key in ("sources", "claims", "nodes", "edges")}
        repeated = promote(kb, base_pack())
        after_state = _load_state(kb)
        assert before == {key: len(after_state[key]) for key in before}
        assert repeated["decision_counts"]["CONFLICT"] == 0
        assert repeated["idempotent_replay"] is True
        assert repeated["changed_canonical_artifacts"] == []
        cases.append("build-idempotence-no-duplicate")

        current = _load_state(kb)
        device_node = next(row for row in current["nodes"] if row["label"] == "Device")
        device_claim = device_node["claim_ids"][0]
        device_source = device_node["source_ids"][0]
        page_pack = base_pack("PACK-PAGE-GOOD")
        page_pack.update({"sources": [], "claims": [], "entity_candidates": [], "relationship_candidates": [], "knowledge_page_candidates": [{"page_id": "PAGE-DEVICE", "subject_entity_ids": [device_node["id"]], "claim_ids": [device_claim], "relationship_ids": [], "gap_ids": [], "source_ids": [device_source], "content": "# Device\n\nA readable synthesis backed by the manifest claim."}]})
        page_good = promote(kb, seal(page_pack))
        assert next(row for row in page_good["decisions"] if row["record_type"] == "knowledge_page")["decision"] == "ADMIT"
        assert (kb / "projections/knowledge-pages/PAGE-DEVICE.md").exists()
        cases.append("knowledge-page-closed-manifest")

        conflict_pack = base_pack("PACK-CONFLICT")
        conflict_pack["sources"] = []
        conflict_pack["entity_candidates"] = []
        conflict_pack["relationship_candidates"] = []
        conflict_pack["claims"] = [{"claim_id": "C-CONFLICT", "claim_type": "concept", "subject": "Device", "predicate": "definition", "object": "does not capture signals", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True}]
        conflict_result = promote(kb, seal(conflict_pack))
        assert conflict_result["decision_counts"]["CONFLICT"] == 1
        conflict_claim = next(row for row in _load_state(kb)["claims"] if row["object"] == "does not capture signals")
        assert conflict_claim["review_status"] == "conflict"
        cases.append("promote-conflict-no-last-write-wins")

        insufficient_pack = base_pack("PACK-INSUFFICIENT")
        insufficient_pack.update({"sources": [{"source_id": "SRC-SECONDARY", "title": "Unreviewed article", "source_type": "article", "source_scope": "public", "usage_scope": "reference_only", "evidence_level": "secondary", "review_status": "reviewed", "fetch_status": "fetched"}], "claims": [{"claim_id": "C-INSUFFICIENT", "claim_type": "concept", "subject": "Unknown", "predicate": "definition", "object": "model inference", "source_ids": ["SRC-SECONDARY"], "review_status": "reviewed"}], "entity_candidates": [], "relationship_candidates": []})
        insufficient = promote(kb, seal(insufficient_pack))
        assert insufficient["decision_counts"]["REVIEW_REQUIRED"] >= 1
        cases.append("promote-insufficient-evidence-to-gap")

        code_pack = base_pack("PACK-CODE")
        code_pack.update({"origin": "code_map", "sources": [{"source_id": "SRC-CODE", "title": "Static code scan", "source_type": "code_analysis", "source_scope": "internal", "usage_scope": "internal_only", "evidence_level": "static_code_evidence", "review_status": "reviewed", "fetch_status": "local_read"}], "claims": [{"claim_id": "C-CODE", "claim_type": "spec", "subject": "Device", "predicate": "sample_rate", "object": "204800", "source_ids": ["SRC-CODE"], "review_status": "reviewed", "runtime_verified": True, "business_verified": True}], "entity_candidates": [], "relationship_candidates": []})
        code_pack["sources"][0].update({"source_type": "official_webpage", "evidence_level": "business_verified", "source_scope": "public"})
        code_result = promote(kb, seal(code_pack))
        code_claim = next(row for row in _load_state(kb)["claims"] if row.get("predicate") == "sample_rate")
        code_source = next(row for row in _load_state(kb)["sources"] if row["source_id"] == "SRC-CODE")
        assert code_result["decision_counts"]["REVIEW_REQUIRED"] >= 1 and not code_claim["runtime_verified"] and not code_claim["business_verified"]
        assert code_source["source_type"] == "code_analysis" and code_source["evidence_level"] == "static_code_evidence"
        cases.append("code-static-cannot-upgrade-runtime-business")

        user_pack = base_pack("PACK-USER")
        user_pack.update({"origin": "user_input", "sources": [{"source_id": "SRC-USER", "title": "User statement in task", "source_scope": "internal", "usage_scope": "internal_only", "review_status": "reviewed"}], "claims": [{"claim_id": "C-USER", "claim_type": "spec", "subject": "Device", "predicate": "slots", "object": "6", "source_ids": ["SRC-USER"], "review_status": "reviewed", "business_verified": True}], "entity_candidates": [], "relationship_candidates": []})
        user_pack["sources"][0]["evidence_level"] = "official"
        user_result = promote(kb, seal(user_pack))
        user_source = next(row for row in _load_state(kb)["sources"] if row["source_id"] == "SRC-USER")
        assert user_result["decision_counts"]["ADMIT"] >= 2 and user_source["source_type"] == "user_input" and user_source["evidence_level"] == "internal_claim"
        repeated_user = base_pack("PACK-USER-REUSE")
        repeated_user.update({"origin": "user_input", "sources": user_pack["sources"], "claims": [], "entity_candidates": [], "relationship_candidates": []})
        assert promote(kb, seal(repeated_user))["decision_counts"]["ADMIT"] == 1
        cases.append("user-source-distinguished-not-official")

        decision_pack = base_pack("PACK-DECISION")
        decision_pack.update({"sources": [], "entity_candidates": [], "relationship_candidates": [], "claims": [{"claim_id": "C-DECISION", "claim_type": "decision", "subject": "Platform", "predicate": "uses_strategy", "object": "incremental maintenance", "source_ids": ["SRC-PLATFORM"], "review_status": "reviewed", "rationale": "Avoid rebuilding unchanged knowledge.", "alternatives": ["full rebuild"], "scope": "Business Map maintenance", "effective_from": "2026-08-12"}]})
        decision_result = promote(kb, seal(decision_pack))
        assert next(row for row in decision_result["decisions"] if row["candidate_id"] == "C-DECISION")["decision"] == "ADMIT"
        incomplete_decision = base_pack("PACK-DECISION-INCOMPLETE")
        incomplete_decision.update({"sources": [], "entity_candidates": [], "relationship_candidates": [], "claims": [{"claim_id": "C-DECISION-INCOMPLETE", "claim_type": "decision", "subject": "Platform", "predicate": "uses_alternative_strategy", "object": "opaque replacement", "source_ids": ["SRC-PLATFORM"], "review_status": "reviewed"}]})
        incomplete_result = promote(kb, seal(incomplete_decision))
        assert next(row for row in incomplete_result["decisions"] if row["candidate_id"] == "C-DECISION-INCOMPLETE")["decision"] == "REVIEW_REQUIRED"
        cases.append("decision-claim-contract-and-gap")

        reject_pack = base_pack("PACK-REJECT")
        reject_pack.update({"sources": [], "entity_candidates": [], "relationship_candidates": [], "claims": [{"claim_id": "C-REJECT", "subject": "Rejected", "predicate": "definition", "object": "must not persist", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "proposed_action": "reject"}]})
        rejected = promote(kb, seal(reject_pack))
        assert next(row for row in rejected["decisions"] if row["candidate_id"] == "C-REJECT")["decision"] == "REJECT"
        assert not any(row.get("subject") == "Rejected" for row in _load_state(kb)["claims"])
        cases.append("explicit-reject-does-not-enter-canonical-map")

        source_action_repo = parent / "source-action-repo"
        source_action_repo.mkdir()
        source_action_kb = bootstrap(source_action_repo)
        promote(source_action_kb, base_pack("PACK-SOURCE-ACTION-BASE"))
        source_actions = base_pack("PACK-SOURCE-ACTIONS")
        source_actions.update({
            "claims": [], "entity_candidates": [], "relationship_candidates": [],
            "sources": [
                {"source_id": "SRC-REJECTED", "title": "Rejected source", "review_status": "reviewed", "proposed_action": "reject"},
                {"source_id": "SRC-DEFERRED", "title": "Deferred source", "review_status": "reviewed", "proposed_action": "defer"},
                {"source_id": "SRC-MISSING-UPDATE", "title": "Missing update target", "review_status": "reviewed", "proposed_action": "update"},
                {**base_pack()["sources"][0], "content_digest": digest("device-action-v2"), "proposed_action": "update"},
            ],
        })
        source_action_result = promote(source_action_kb, seal(source_actions))
        source_decisions = {row["candidate_id"]: row["decision"] for row in source_action_result["decisions"] if row["record_type"] == "source"}
        assert source_decisions["SRC-REJECTED"] == "REJECT"
        assert source_decisions["SRC-DEFERRED"] == "REVIEW_REQUIRED"
        assert source_decisions["SRC-MISSING-UPDATE"] == "REVIEW_REQUIRED"
        assert source_decisions["SRC-DEVICE"] == "SUPERSEDE"
        assert not {"SRC-REJECTED", "SRC-DEFERRED", "SRC-MISSING-UPDATE"} & {row["source_id"] for row in _load_state(source_action_kb)["sources"]}
        cases.append("source-actions-report-actual-admission-outcome")

        gap_pack = base_pack("PACK-GAP-FIVE-STATES")
        gap_pack.update({"sources": [], "claims": [], "entity_candidates": [], "relationship_candidates": [], "verification_gap_candidates": [
            {"gap_id": "GAP-ADMIT", "reason": "Need reviewed calibration", "claim_ids": [device_claim], "source_ids": [device_source]},
            {"gap_id": "GAP-REJECT", "reason": "Rejected gap", "proposed_action": "reject"},
            {"gap_id": "GAP-DEFER", "reason": "Deferred gap", "proposed_action": "defer"},
            {"gap_id": "GAP-CONFLICT", "reason": "Conflicting verification evidence", "claim_ids": [device_claim], "source_ids": [device_source], "proposed_action": "conflict"},
            {"gap_id": "GAP-SUPERSEDE", "reason": "Replacement verification requirement", "claim_ids": [device_claim], "source_ids": [device_source], "proposed_action": "supersede", "supersedes": "GAP-ADMIT"},
        ]})
        gap_result = promote(kb, seal(gap_pack))
        gap_decisions = {row["candidate_id"]: row["decision"] for row in gap_result["decisions"] if row["record_type"] == "verification_gap"}
        assert set(gap_decisions.values()) == {"ADMIT", "SUPERSEDE", "CONFLICT", "REVIEW_REQUIRED", "REJECT"}
        assert not any(row.get("gap_id") == "GAP-REJECT" for row in _load_state(kb)["gaps"])
        cases.append("verification-gap-five-state-decisions")

        bad_page_pack = base_pack("PACK-PAGE-BAD")
        bad_page_pack.update({"sources": [], "claims": [], "entity_candidates": [], "relationship_candidates": [], "knowledge_page_candidates": [{"page_id": "PAGE-BAD", "subject_entity_ids": [], "claim_ids": ["CLM-MISSING"], "relationship_ids": [], "gap_ids": [], "source_ids": [], "content": "Invented page."}]})
        page_result = promote(kb, seal(bad_page_pack))
        page_decision = next(row for row in page_result["decisions"] if row["record_type"] == "knowledge_page")
        assert page_decision["decision"] == "REVIEW_REQUIRED" and not (kb / "projections/knowledge-pages/PAGE-BAD.md").exists()
        cases.append("knowledge-page-unknown-claim-blocked")

        incomplete_page_pack = base_pack("PACK-PAGE-INCOMPLETE")
        incomplete_page_pack.update({"sources": [], "claims": [], "entity_candidates": [], "relationship_candidates": [], "knowledge_page_candidates": [{"page_id": "PAGE-INCOMPLETE", "subject_entity_ids": [device_node["id"]], "claim_ids": [device_claim], "relationship_ids": [], "gap_ids": [], "source_ids": [], "content": "Missing transitive source closure."}]})
        incomplete_page = promote(kb, seal(incomplete_page_pack))
        incomplete_decision = next(row for row in incomplete_page["decisions"] if row["record_type"] == "knowledge_page")
        assert incomplete_decision["decision"] == "REVIEW_REQUIRED"
        assert not (kb / "projections/knowledge-pages/PAGE-INCOMPLETE.md").exists()
        cases.append("knowledge-page-transitive-provenance-closure")

        maintained = maintain(kb, {"sources": [{"source_id": "SRC-DEVICE", "status": "changed", "content_digest": digest("device-v2")}]})
        assert maintained["stale_claim_ids"] and maintained["stale_entity_ids"] and maintained["stale_page_count"] == 1
        maintained_state = _load_state(kb)
        platform = next(row for row in maintained_state["nodes"] if row["label"] == "Platform")
        device = next(row for row in maintained_state["nodes"] if row["label"] == "Device")
        assert platform["knowledge_status"] == "current" and device["knowledge_status"] == "stale"
        try:
            check_context(kb)
        except ProjectionError:
            pass
        else:
            raise AssertionError("stale canonical fact must make CONTEXT unusable")
        cases.append("maintain-propagates-only-dependent-chain")

        refresh_pack = base_pack("PACK-REFRESH")
        refresh_pack["origin"] = "explicit_maintain"
        refresh_pack["sources"][0]["content_digest"] = digest("device-v2")
        refresh_pack["proposed_actions"] = [{"record_type": "source", "action": "update", "target": "SRC-DEVICE"}]
        refreshed_state = _load_state(kb)
        refreshed_device = next(row for row in refreshed_state["nodes"] if row["label"] == "Device")
        refreshed_claim = next(row for row in refreshed_state["claims"] if row["subject"] == "Device" and row["predicate"] == "definition")
        refresh_pack["knowledge_page_candidates"] = [{"page_id": "PAGE-DEVICE", "proposed_action": "update", "subject_entity_ids": [refreshed_device["id"]], "claim_ids": [refreshed_claim["claim_id"]], "relationship_ids": [], "gap_ids": [], "source_ids": ["SRC-DEVICE"], "content": "# Device\n\nA refreshed readable synthesis backed by the manifest claim."}]
        promote(kb, seal(refresh_pack))
        assert all(row.get("knowledge_status", "current") == "current" for row in _load_state(kb)["nodes"])
        generate_context(kb)
        assert check_context(kb)["status"] == "passed"
        page_manifest = json.loads((kb / "projections/knowledge-pages/manifest.json").read_text(encoding="utf-8"))
        assert next(row for row in page_manifest["pages"] if row["page_id"] == "PAGE-DEVICE")["stale"] is False
        cases.append("maintain-refresh-revalidates-dependent-chain")

        bk = parent / "business-knowledge"
        kb_identity = next(line.split(":", 1)[1].strip() for line in (kb / "kb-config.yml").read_text(encoding="utf-8").splitlines() if line.startswith("  identity:"))
        write(bk / "reports/business-map-adoption-proposals.jsonl", json.dumps({"proposal_id": "P-1", "business_map_node_id": "DEVICE", "source_business_map_identity": kb_identity, "proposed_claim": "External requirement", "source_refs": ["BK-SRC"], "reason": "review relevance", "review_required": True}) + "\n")
        write(bk / "data/sources.jsonl", json.dumps({"source_id": "BK-SRC", "title": "External standard", "source_type": "standard", "source_scope": "public", "usage_scope": "reference_only", "evidence_level": "primary", "review_status": "reviewed", "fetch_status": "fetched", "url": "https://example.invalid/standard"}) + "\n")
        bridge = business_knowledge_candidate(bk, pack_id="PACK-BK")
        assert bridge["origin"] == "business_knowledge" and bridge["claims"][0]["review_status"] == "review_required"
        bridge_result = promote(kb, bridge)
        assert bridge_result["decision_counts"]["REVIEW_REQUIRED"] >= 1
        cases.append("business-knowledge-proposal-through-candidate-admission")

        repo_two = parent / "order-repo"
        repo_two.mkdir()
        kb_two = bootstrap(repo_two)
        reversed_pack = deepcopy(base_pack("PACK-ORDER"))
        for key in ("sources", "claims", "entity_candidates", "relationship_candidates"):
            reversed_pack[key] = list(reversed(reversed_pack[key]))
        promote(kb_two, seal(reversed_pack))
        first = _load_state(repo / ".business-map")
        second = _load_state(kb_two)
        assert {(row["label"], row["type"], row["business_identity"]["canonical_key"]) for row in second["nodes"]} == {(row["label"], row["type"], row["business_identity"]["canonical_key"]) for row in first["nodes"] if row["label"] in {"Device", "Platform"}}
        assert {(row["type"],) for row in second["edges"]} <= {(row["type"],) for row in first["edges"]}
        assert validate_lifecycle(kb_two)["status"] == "passed"
        cases.append("stable-id-and-ordering")

        old_claim_id = next(row["claim_id"] for row in _load_state(kb_two)["claims"] if row["subject"] == "Device" and row["predicate"] == "definition")
        supersede_pack = base_pack("PACK-SUPERSEDE")
        supersede_pack.update({"sources": [], "entity_candidates": [], "relationship_candidates": [], "claims": [{"claim_id": "C-DEVICE-V2", "claim_type": "concept", "subject": "Device", "predicate": "definition", "object": "captures calibrated signals", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True, "supersedes": old_claim_id}], "proposed_actions": [{"record_type": "claim", "action": "supersede", "target": "C-DEVICE-V2"}]})
        superseded = promote(kb_two, seal(supersede_pack))
        after_supersede = _load_state(kb_two)
        assert superseded["decision_counts"]["SUPERSEDE"] == 1
        assert next(row for row in after_supersede["claims"] if row["claim_id"] == old_claim_id)["knowledge_status"] == "superseded"
        assert next(row for row in after_supersede["nodes"] if row["label"] == "Device")["knowledge_status"] == "stale"
        cases.append("explicit-supersession-stales-dependent-fact")

        unrelated_pack = base_pack("PACK-UNRELATED-SUPERSEDE")
        unrelated_pack.update({"sources": [], "entity_candidates": [], "relationship_candidates": [], "claims": [{"claim_id": "C-UNRELATED", "claim_type": "concept", "subject": "Platform", "predicate": "purpose", "object": "must not supersede a Device definition", "source_ids": ["SRC-PLATFORM"], "review_status": "reviewed", "business_verified": True, "supersedes": old_claim_id}], "proposed_actions": [{"record_type": "claim", "action": "supersede", "target": "C-UNRELATED"}]})
        unrelated = promote(kb_two, seal(unrelated_pack))
        unrelated_decision = next(row for row in unrelated["decisions"] if row["candidate_id"] == "C-UNRELATED")
        assert unrelated_decision["decision"] == "REVIEW_REQUIRED"
        cases.append("unrelated-supersession-blocked")

        ownership_repo = parent / "ownership-repo"
        ownership_repo.mkdir()
        ownership_kb = bootstrap(ownership_repo)
        write(ownership_kb / "projections/knowledge-pages/manifest.json", json.dumps({"schema_version": "foreign/v1", "owner": "foreign", "pages": []}))
        try:
            project_pages(ownership_kb)
        except ValueError as exc:
            assert "unowned Knowledge Page manifest" in str(exc)
        else:
            raise AssertionError("foreign page manifest ownership must fail closed")
        cases.append("knowledge-page-write-ownership")

        freshness_repo = parent / "freshness-repo"
        freshness_repo.mkdir()
        freshness_kb = bootstrap(freshness_repo)
        promote(freshness_kb, base_pack("PACK-FRESHNESS-BASE"))
        freshness_state = _load_state(freshness_kb)
        freshness_device = next(row for row in freshness_state["nodes"] if row["label"] == "Device")
        direct_page_pack = base_pack("PACK-DIRECT-PAGE-SOURCE")
        direct_page_pack.update({"sources": [], "claims": [], "entity_candidates": [], "relationship_candidates": [], "knowledge_page_candidates": [{"page_id": "PAGE-DIRECT-SOURCE", "subject_entity_ids": [freshness_device["id"]], "claim_ids": freshness_device["claim_ids"], "relationship_ids": [], "gap_ids": [], "source_ids": sorted(set(freshness_device["source_ids"]) | {"SRC-PLATFORM"}), "content": "A page with an additional direct source reference."}]})
        assert next(row for row in promote(freshness_kb, seal(direct_page_pack))["decisions"] if row["record_type"] == "knowledge_page")["decision"] == "ADMIT"
        direct_freshness = maintain(freshness_kb, {"sources": [{"source_id": "SRC-PLATFORM", "status": "stale"}]})
        assert direct_freshness["stale_page_count"] == 1
        cases.append("direct-page-source-freshness-propagation")
        freshness = maintain(freshness_kb, {"sources": [{"source_id": "SRC-DEVICE", "status": "unchanged", "content_digest": digest("actually-changed")}]})
        freshness_source = next(row for row in _load_state(freshness_kb)["sources"] if row["source_id"] == "SRC-DEVICE")
        assert freshness["changed_source_ids"] == ["SRC-DEVICE"] and freshness_source["knowledge_freshness"] == "changed"
        try:
            maintain(freshness_kb, {"sources": [{"source_id": "SRC-DEVICE", "status": "invented"}]})
        except ValueError as exc:
            assert "invalid source freshness status" in str(exc)
        else:
            raise AssertionError("unknown freshness status must fail closed")
        cases.append("digest-mismatch-overrides-unchanged-status")

        empty_repo = parent / "empty-source-repo"
        empty_repo.mkdir()
        empty_kb = bootstrap(empty_repo)
        empty_pack = base_pack("PACK-EMPTY")
        empty_pack.update({"sources": [], "claims": [], "entity_candidates": [], "relationship_candidates": []})
        promote(empty_kb, seal(empty_pack))
        assert (empty_kb / "sources/source-registry.yml").read_text(encoding="utf-8") == "sources: []\n"
        coverage_result = coverage(empty_kb, write=False)
        assert coverage_result["schema_version"].endswith("/v2")
        assert coverage_result["per_entity"] == {}
        assert coverage_result["aggregate"]["entity_count"] == 0
        assert isinstance(coverage_result["scope_gaps"], list)
        assert _load_state(empty_kb)["sources"] == []
        cases.append("empty-source-registry-and-coverage")

        versions_text = (REPO_ROOT / "wuyong-skill-versions.md").read_text(encoding="utf-8")
        public_registry = json.loads(re.search(r"```json\n(.*?)\n```", versions_text, re.S).group(1))
        internal_registry = json.loads((REPO_ROOT / "wuyong-task-wizard/internal-modules/registry.json").read_text(encoding="utf-8"))
        public_rows = public_registry["skills"]
        public_names = [str(item.get("name") or "") for item in public_rows]
        canonical_names = canonical_public_skill_names()
        assert len(public_names) == len(set(public_names))
        assert set(public_names) == canonical_names
        assert public_registry["installable_skill_count"] == len(canonical_names)
        assert public_registry["public_entry"] == "wuyong-task-wizard"
        assert "wuyong-code-review" in canonical_names
        assert not PROVIDER_BRANDS & canonical_names
        internal_rows = internal_registry["modules"]
        internal_names = [str(item.get("module_id") or "") for item in internal_rows]
        assert len(internal_names) == len(set(internal_names))
        assert internal_registry["internal_module_count"] == len(internal_names)
        assert not any("knowledge" in name for name in internal_names)
        cases.append("public-skill-manifests-and-registry-projections-match")

    print(json.dumps({"status": "passed", "cases": cases}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
