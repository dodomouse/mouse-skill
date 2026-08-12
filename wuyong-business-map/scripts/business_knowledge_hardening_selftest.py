#!/usr/bin/env python3
"""Business Map Knowledge Lifecycle hardening acceptance selftest."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from business_context_projection import ProjectionError, check as check_context
from _business_kb_common import extract_json_from_markdown
from business_kb_bootstrap import bootstrap_business_kb
from business_knowledge_lifecycle import (
    PACK_SCHEMA,
    LifecycleError,
    _load_state,
    coverage,
    digest,
    maintain,
    promote,
    validate_pack,
)
from business_map import project


TARGET_ID = "project-business-map"
CHECKPOINTS = (
    "candidate_persisted",
    "staging_built",
    "publish_first_file",
    "pages_published",
    "before_decision",
)
CASES = [
    "direct-source-update-invalidates-dependencies",
    "prospective-validation-preserves-canonical",
    "transaction-failure-retry-equivalence",
    "multi-valued-predicate-coexists",
    "single-valued-predicate-temporal-conflict",
    "namespace-aware-entity-identity",
    "candidate-action-matrix-effects",
    "duplicate-decision-reflects-canonical-state",
    "automatic-claim-conflict-context-ambiguity",
    "candidate-target-binding",
    "per-entity-scope-coverage",
]
CANONICAL_PREFIXES = (
    "sources/",
    "graph/",
    "index/",
    "projections/",
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _bootstrap(parent: Path, name: str, *, identity: str = TARGET_ID) -> Path:
    repository = parent / name
    repository.mkdir()
    result = bootstrap_business_kb(repository, repository / ".business-map")
    assert result["status"] == "pass", result
    kb_root = Path(str(result["target_kb_root"]))
    config_path = kb_root / "kb-config.yml"
    config = config_path.read_text(encoding="utf-8")
    if re.search(r"(?m)^  identity:", config):
        config = re.sub(r"(?m)^  identity:.*$", f"  identity: {identity}", config, count=1)
    else:
        config = config.replace("target_kb:\n  root: .\n", f"target_kb:\n  root: .\n  identity: {identity}\n", 1)
    if re.search(r"(?m)^  namespace:", config):
        config = re.sub(r"(?m)^  namespace:.*$", "  namespace: fixture", config, count=1)
    else:
        config = config.replace(f"  identity: {identity}\n", f"  identity: {identity}\n  namespace: fixture\n", 1)
    _write(config_path, config)
    return kb_root


def _source(source_id: str, version: str = "v1") -> dict[str, Any]:
    slug = source_id.removeprefix("SRC-").casefold()
    return {
        "source_id": source_id,
        "title": f"{source_id} specification",
        "source_type": "internal_doc",
        "source_scope": "internal",
        "usage_scope": "internal_only",
        "evidence_level": "business_verified",
        "review_status": "reviewed",
        "fetch_status": "local_read",
        "local_path": f"docs/{slug}.md",
        "version": version,
        "content_digest": digest(f"{source_id}:{version}"),
    }


def _empty_pack(pack_id: str, *, target_id: str = TARGET_ID, origin: str = "explicit_maintain") -> dict[str, Any]:
    return {
        "candidate_pack_id": pack_id,
        "schema_version": PACK_SCHEMA,
        "producer": "business-knowledge-hardening-selftest",
        "created_at": "2026-08-12T00:00:00Z",
        "scope": {"domain": "fixture"},
        "target_binding": {"target_mode": "bound", "target_kb_identity": target_id},
        "source_digest": digest([]),
        "origin": origin,
        "sources": [],
        "claims": [],
        "entity_candidates": [],
        "relationship_candidates": [],
        "verification_gap_candidates": [],
        "conflict_candidates": [],
        "knowledge_page_candidates": [],
        "proposed_actions": [],
    }


def _seal(pack: dict[str, Any]) -> dict[str, Any]:
    pack["source_digest"] = digest(pack["sources"])
    return pack


def _base_pack(pack_id: str = "PACK-BASE") -> dict[str, Any]:
    pack = _empty_pack(pack_id, origin="explicit_build")
    pack["sources"] = [_source("SRC-DEVICE"), _source("SRC-PLATFORM")]
    pack["claims"] = [
        {
            "claim_id": "C-DEVICE",
            "claim_type": "concept",
            "subject": "Device",
            "predicate": "definition",
            "object": "captures signals",
            "source_ids": ["SRC-DEVICE"],
            "review_status": "reviewed",
            "business_verified": True,
        },
        {
            "claim_id": "C-PLATFORM",
            "claim_type": "concept",
            "subject": "Platform",
            "predicate": "definition",
            "object": "operates devices",
            "source_ids": ["SRC-PLATFORM"],
            "review_status": "reviewed",
            "business_verified": True,
        },
        {
            "claim_id": "C-REL",
            "claim_type": "workflow",
            "subject": "Device",
            "predicate": "part_of",
            "object": "Platform",
            "source_ids": ["SRC-DEVICE", "SRC-PLATFORM"],
            "review_status": "reviewed",
            "business_verified": True,
        },
    ]
    pack["entity_candidates"] = [
        {
            "id": "DEVICE",
            "type": "BusinessObject",
            "label": "Device",
            "namespace": "hardware",
            "canonical_key": "device",
            "claim_ids": ["C-DEVICE"],
            "context_priority": "core",
            "context_glossary": {
                "preferred_term": "Device",
                "short_definition": "A business device that captures signals.",
                "claim_id": "C-DEVICE",
            },
        },
        {
            "id": "PLATFORM",
            "type": "BusinessObject",
            "label": "Platform",
            "namespace": "software",
            "canonical_key": "platform",
            "claim_ids": ["C-PLATFORM"],
            "context_priority": "core",
            "context_glossary": {
                "preferred_term": "Platform",
                "short_definition": "The business platform that operates devices.",
                "claim_id": "C-PLATFORM",
            },
        },
    ]
    pack["relationship_candidates"] = [
        {
            "id": "DEVICE-PART-OF-PLATFORM",
            "source": "DEVICE",
            "target": "PLATFORM",
            "type": "part_of",
            "claim_ids": ["C-REL"],
        }
    ]
    pack["ontology_updates"] = {
        "node_types": [],
        "edge_types": [],
        "claim_predicates": {
            "definition": {"cardinality": "single", "value_semantics": "exclusive"},
            "current_firmware": {"cardinality": "single", "value_semantics": "exclusive"},
            "supports_interface": {"cardinality": "multi", "value_semantics": "set"},
        },
    }
    return _seal(pack)


def _decision(result: Mapping[str, Any], record_type: str, candidate_id: str) -> str:
    matches = [
        row["decision"]
        for row in result.get("decisions", [])
        if row.get("record_type") == record_type and row.get("candidate_id") == candidate_id
    ]
    assert len(matches) == 1, (record_type, candidate_id, result)
    return str(matches[0])


def _canonical_snapshot(kb_root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(item for item in kb_root.rglob("*") if item.is_file()):
        relative = path.relative_to(kb_root).as_posix()
        if relative.startswith(CANONICAL_PREFIXES):
            result[relative] = digest(path.read_bytes().hex())
    return result


def _state_row(rows: list[dict[str, Any]], key: str, value: str) -> dict[str, Any]:
    return next(row for row in rows if str(row.get(key)) == value)


def _page_pack(kb_root: Path, pack_id: str = "PACK-PAGE") -> dict[str, Any]:
    state = _load_state(kb_root)
    device = next(row for row in state["nodes"] if row.get("label") == "Device")
    claim = next(row for row in state["claims"] if row.get("subject") == "Device" and row.get("predicate") == "definition")
    pack = _empty_pack(pack_id)
    pack["knowledge_page_candidates"] = [{
        "page_id": "PAGE-DEVICE",
        "subject_entity_ids": [device["id"]],
        "claim_ids": [claim["claim_id"]],
        "relationship_ids": [],
        "gap_ids": [],
        "source_ids": ["SRC-DEVICE"],
        "content": "# Device\n\nReviewed device knowledge.",
        "proposed_action": "add",
    }]
    return _seal(pack)


def test_direct_source_update(parent: Path) -> None:
    kb_root = _bootstrap(parent, "freshness")
    promote(kb_root, _base_pack())
    promote(kb_root, _page_pack(kb_root))
    project(kb_root)
    update = _empty_pack("PACK-SOURCE-UPDATE")
    changed = _source("SRC-DEVICE", "v2")
    changed["proposed_action"] = "update"
    update["sources"] = [changed]
    result = promote(kb_root, _seal(update))
    assert _decision(result, "source", "SRC-DEVICE") == "SUPERSEDE"
    state = _load_state(kb_root)
    device_claims = [row for row in state["claims"] if "SRC-DEVICE" in row.get("source_ids", [])]
    assert device_claims and all(row.get("knowledge_status") == "stale" for row in device_claims)
    assert all(row.get("review_status") == "review_required" for row in device_claims)
    device = next(row for row in state["nodes"] if row.get("label") == "Device")
    platform = next(row for row in state["nodes"] if row.get("label") == "Platform")
    assert device.get("knowledge_status") == "stale"
    assert platform.get("knowledge_status") == "current"
    assert state["edges"] and state["edges"][0].get("knowledge_status") == "stale"
    page_manifest = json.loads((kb_root / "projections/knowledge-pages/manifest.json").read_text(encoding="utf-8"))
    assert page_manifest["pages"][0]["stale"] is True
    try:
        context_check = check_context(kb_root)
    except ProjectionError:
        pass
    else:
        assert context_check["status"] == "failed", context_check

    unrelated = _empty_pack("PACK-UNRELATED-REFRESH")
    unrelated_source = _source("SRC-DEVICE", "v3")
    unrelated_source["proposed_action"] = "update"
    unrelated["sources"] = [unrelated_source]
    unrelated["claims"] = [deepcopy(_base_pack()["claims"][1])]
    promote(kb_root, _seal(unrelated))
    unrelated_state = _load_state(kb_root)
    assert next(row for row in unrelated_state["claims"] if row.get("subject") == "Platform").get("knowledge_status") == "current"
    assert all(row.get("knowledge_status") == "stale" for row in unrelated_state["claims"] if "SRC-DEVICE" in row.get("source_ids", []))

    refresh = _empty_pack("PACK-SAME-PACK-REFRESH")
    refreshed_source = _source("SRC-DEVICE", "v4")
    refreshed_source["proposed_action"] = "update"
    refresh["sources"] = [refreshed_source]
    refresh["claims"] = [deepcopy(_base_pack()["claims"][0])]
    promote(kb_root, _seal(refresh))
    refreshed = _load_state(kb_root)
    definition = next(row for row in refreshed["claims"] if row.get("subject") == "Device" and row.get("predicate") == "definition")
    relationship_claim = next(row for row in refreshed["claims"] if row.get("predicate") == "part_of")
    assert definition.get("knowledge_status") == "current" and definition.get("review_status") == "reviewed"
    assert relationship_claim.get("knowledge_status") == "stale" and relationship_claim.get("review_status") == "review_required"
    assert next(row for row in refreshed["nodes"] if row.get("label") == "Device").get("knowledge_status") == "current"
    assert refreshed["edges"][0].get("knowledge_status") == "stale"
    page_manifest = json.loads((kb_root / "projections/knowledge-pages/manifest.json").read_text(encoding="utf-8"))
    assert page_manifest["pages"][0]["stale"] is True


def test_prospective_validation(parent: Path) -> None:
    kb_root = _bootstrap(parent, "prospective")
    promote(kb_root, _base_pack())
    project(kb_root)
    before = _canonical_snapshot(kb_root)
    invalid_packs: list[dict[str, Any]] = []
    invalid_type = _empty_pack("PACK-INVALID-SOURCE-TYPE")
    invalid_type["sources"] = [{**_source("SRC-INVALID-TYPE"), "source_type": "invented_type"}]
    invalid_packs.append(_seal(invalid_type))
    leakage = _empty_pack("PACK-RESTRICTED-PUBLIC")
    leakage["sources"] = [{**_source("SRC-LEAK"), "source_scope": "restricted", "usage_scope": "public_output_allowed"}]
    invalid_packs.append(_seal(leakage))
    invalid_ontology = _empty_pack("PACK-INVALID-ONTOLOGY", origin="explicit_build")
    invalid_ontology["ontology_updates"] = {
        "node_types": [],
        "edge_types": [],
        "claim_predicates": {"broken": {"cardinality": "invented"}},
    }
    invalid_packs.append(_seal(invalid_ontology))
    invalid_relation = _empty_pack("PACK-INVALID-RELATION", origin="explicit_build")
    invalid_relation["relationship_candidates"] = [{
        "id": "INVALID-RELATION", "source": "missing-source", "target": "missing-target",
        "type": "invented_relation", "claim_ids": ["C-REL"],
    }]
    invalid_packs.append(_seal(invalid_relation))
    for pack in invalid_packs:
        try:
            result = promote(kb_root, pack)
        except LifecycleError:
            pass
        else:
            assert result.get("execution_status", result.get("status")) in {"blocked", "failed"}, result
        assert _canonical_snapshot(kb_root) == before, pack["candidate_pack_id"]


def test_transaction_recovery(parent: Path) -> None:
    for checkpoint in CHECKPOINTS:
        suffix = checkpoint.replace("_", "-")
        clean_kb = _bootstrap(parent, f"transaction-clean-{suffix}")
        kb_root = _bootstrap(parent, f"transaction-retry-{suffix}")
        if checkpoint == "pages_published":
            promote(clean_kb, _base_pack("PACK-TRANSACTION-BASE"))
            promote(kb_root, _base_pack("PACK-TRANSACTION-BASE"))
            clean_pack = _page_pack(clean_kb, "PACK-TRANSACTION")
            retry_pack = _page_pack(kb_root, "PACK-TRANSACTION")
        else:
            clean_pack = _base_pack("PACK-TRANSACTION")
            retry_pack = deepcopy(clean_pack)
        promote(clean_kb, deepcopy(clean_pack))
        try:
            promote(kb_root, retry_pack, failure_injection=checkpoint)
        except LifecycleError:
            pass
        else:
            raise AssertionError(f"failure injection did not fail at {checkpoint}")
        recovered = promote(kb_root, deepcopy(retry_pack))
        assert recovered.get("execution_status", recovered.get("status")) in {"passed", "pass"}, recovered
        project(clean_kb)
        project(kb_root)
        assert _canonical_snapshot(kb_root) == _canonical_snapshot(clean_kb), checkpoint
        assert (kb_root / "admission/decisions/PACK-TRANSACTION.json").read_text(encoding="utf-8") == (clean_kb / "admission/decisions/PACK-TRANSACTION.json").read_text(encoding="utf-8")
        transaction = json.loads((kb_root / "admission/transactions/PACK-TRANSACTION/transaction.json").read_text(encoding="utf-8"))
        assert transaction["status"] == "committed", (checkpoint, transaction)


def _predicate_pack(pack_id: str, claims: list[dict[str, Any]]) -> dict[str, Any]:
    pack = _empty_pack(pack_id)
    pack["claims"] = claims
    return _seal(pack)


def test_predicate_semantics(parent: Path) -> None:
    kb_root = _bootstrap(parent, "predicates")
    promote(kb_root, _base_pack())
    multi = _predicate_pack("PACK-MULTI", [
        {"claim_id": "C-USB", "claim_type": "compatibility", "subject": "Device", "predicate": "supports_interface", "object": "USB", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True},
        {"claim_id": "C-ETHERNET", "claim_type": "compatibility", "subject": "Device", "predicate": "supports_interface", "object": "Ethernet", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True},
    ])
    result = promote(kb_root, multi)
    assert {_decision(result, "claim", item) for item in ("C-USB", "C-ETHERNET")} == {"ADMIT"}
    assert not [row for row in _load_state(kb_root)["claims"] if row.get("predicate") == "supports_interface" and row.get("knowledge_status") == "conflict"]

    temporal = _predicate_pack("PACK-TEMPORAL", [
        {"claim_id": "C-FW-OLD", "claim_type": "configuration", "subject": "HistoricalDevice", "predicate": "current_firmware", "object": "1.0", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True, "valid_to": "2026-01-01"},
        {"claim_id": "C-FW-NEW", "claim_type": "configuration", "subject": "HistoricalDevice", "predicate": "current_firmware", "object": "2.0", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True, "valid_from": "2026-01-01"},
        {"claim_id": "C-LIVE-1", "claim_type": "configuration", "subject": "Device", "predicate": "current_firmware", "object": "1.0", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True, "valid_from": "2026-01-01"},
        {"claim_id": "C-LIVE-2", "claim_type": "configuration", "subject": "Device", "predicate": "current_firmware", "object": "2.0", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True, "valid_from": "2026-06-01"},
    ])
    result = promote(kb_root, temporal)
    assert _decision(result, "claim", "C-FW-OLD") == "ADMIT"
    assert _decision(result, "claim", "C-FW-NEW") == "ADMIT"
    assert _decision(result, "claim", "C-LIVE-1") == "ADMIT"
    assert _decision(result, "claim", "C-LIVE-2") == "CONFLICT"


def test_namespace_identity(parent: Path) -> None:
    kb_root = _bootstrap(parent, "namespace")
    promote(kb_root, _base_pack())
    pack = _predicate_pack("PACK-NAMESPACE-CLAIMS", [
        {"claim_id": "C-HW-CHANNEL", "claim_type": "concept", "subject": "HardwareChannel", "predicate": "definition", "object": "hardware channel", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True},
        {"claim_id": "C-SW-CHANNEL", "claim_type": "concept", "subject": "SoftwareChannel", "predicate": "definition", "object": "software channel", "source_ids": ["SRC-PLATFORM"], "review_status": "reviewed", "business_verified": True},
    ])
    pack["entity_candidates"] = [
        {"id": "HW-CHANNEL", "namespace": "hardware", "type": "BusinessObject", "label": "Channel", "canonical_key": "channel", "claim_ids": ["C-HW-CHANNEL"]},
        {"id": "SW-CHANNEL", "namespace": "software", "type": "BusinessObject", "label": "Channel", "canonical_key": "channel", "claim_ids": ["C-SW-CHANNEL"]},
    ]
    result = promote(kb_root, _seal(pack))
    ids = {row["canonical_id"] for row in result["decisions"] if row["record_type"] == "entity"}
    assert len(ids) == 2
    nodes = _load_state(kb_root)["nodes"]
    channels = [row for row in nodes if row.get("business_identity", {}).get("canonical_key") == "channel"]
    assert {row["business_identity"]["namespace"] for row in channels} == {"hardware", "software"}
    reuse = _empty_pack("PACK-NAMESPACE-REUSE")
    reuse["entity_candidates"] = [{"id": "HW-CHANNEL-AGAIN", "namespace": "hardware", "type": "BusinessObject", "label": "Channel", "canonical_key": "channel", "claim_ids": []}]
    reused = promote(kb_root, _seal(reuse))
    assert _decision(reused, "entity", "HW-CHANNEL-AGAIN") == "ADMIT"
    assert len([row for row in _load_state(kb_root)["nodes"] if row.get("business_identity", {}).get("canonical_key") == "channel"]) == 2


def _action_candidate(record_type: str, action: str, suffix: str, state: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    device = next(row for row in state["nodes"] if row.get("label") == "Device")
    platform = next(row for row in state["nodes"] if row.get("label") == "Platform")
    claim = next(row for row in state["claims"] if row.get("subject") == "Device" and row.get("predicate") == "definition")
    candidate_id = f"ACTION-{record_type.upper()}-{suffix}"
    candidates = {
        "source": {**_source(candidate_id), "proposed_action": action},
        "claim": {"claim_id": candidate_id, "claim_type": "concept", "subject": candidate_id, "predicate": "definition", "object": "action fixture", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True, "proposed_action": action},
        "entity": {"id": candidate_id, "namespace": "fixture", "type": "BusinessObject", "label": candidate_id, "canonical_key": candidate_id.casefold(), "claim_ids": [claim["claim_id"]], "proposed_action": action},
        "relationship": {"id": candidate_id, "source": platform["id"], "target": device["id"], "type": "part_of", "claim_ids": [claim["claim_id"]], "proposed_action": action},
        "verification_gap": {"gap_id": candidate_id, "reason": "action fixture gap", "claim_ids": [claim["claim_id"]], "source_ids": ["SRC-DEVICE"], "proposed_action": action},
        "knowledge_page": {"page_id": candidate_id, "subject_entity_ids": [device["id"]], "claim_ids": [claim["claim_id"]], "relationship_ids": [], "gap_ids": [], "source_ids": ["SRC-DEVICE"], "content": "Action fixture page.", "proposed_action": action},
    }
    return candidate_id, candidates[record_type]


def test_action_matrix(parent: Path) -> None:
    kb_root = _bootstrap(parent, "actions")
    promote(kb_root, _base_pack())
    collection = {
        "source": "sources",
        "claim": "claims",
        "entity": "entity_candidates",
        "relationship": "relationship_candidates",
        "verification_gap": "verification_gap_candidates",
        "knowledge_page": "knowledge_page_candidates",
    }
    for record_type in collection:
        for action, expected in (("defer", "REVIEW_REQUIRED"), ("reject", "REJECT"), ("update", "REVIEW_REQUIRED")):
            suffix = f"{action.upper()}-{len(record_type)}"
            state = _load_state(kb_root)
            candidate_id, candidate = _action_candidate(record_type, action, suffix, state)
            pack = _empty_pack(f"PACK-{candidate_id}")
            pack[collection[record_type]] = [candidate]
            result = promote(kb_root, _seal(pack))
            assert _decision(result, record_type, candidate_id) == expected
            refreshed = _load_state(kb_root)
            if record_type == "source":
                assert candidate_id not in {row.get("source_id") for row in refreshed["sources"]}
            elif record_type == "claim":
                assert candidate_id not in {row.get("claim_id") for row in refreshed["claims"]}
            elif record_type == "entity":
                assert candidate_id not in {row.get("id") for row in refreshed["nodes"]}
            elif record_type == "relationship":
                assert candidate_id not in {row.get("id") for row in refreshed["edges"]}
            elif record_type == "verification_gap":
                assert candidate_id not in {row.get("gap_id") for row in refreshed["gaps"]}
            else:
                assert not (kb_root / f"projections/knowledge-pages/{candidate_id}.md").exists()

    unsupported = {
        "source": "conflict",
        "entity": "supersede",
        "relationship": "supersede",
        "knowledge_page": "conflict",
    }
    state = _load_state(kb_root)
    for record_type, action in unsupported.items():
        candidate_id, candidate = _action_candidate(record_type, action, "UNSUPPORTED", state)
        pack = _empty_pack(f"PACK-UNSUPPORTED-{record_type.upper()}")
        pack[collection[record_type]] = [candidate]
        assert validate_pack(_seal(pack)), (record_type, action)

    for record_type in ("claim", "entity", "relationship", "verification_gap"):
        state = _load_state(kb_root)
        candidate_id, candidate = _action_candidate(record_type, "conflict", "CONFLICT", state)
        pack = _empty_pack(f"PACK-CONFLICT-{record_type.upper()}")
        pack[collection[record_type]] = [candidate]
        result = promote(kb_root, _seal(pack))
        observed_decision = _decision(result, record_type, candidate_id)
        assert observed_decision == "CONFLICT", (record_type, observed_decision, result)
        canonical_id = next(
            row.get("canonical_id")
            for row in result["decisions"]
            if row.get("record_type") == record_type and row.get("candidate_id") == candidate_id
        )
        refreshed = _load_state(kb_root)
        rows = {
            "claim": refreshed["claims"],
            "entity": refreshed["nodes"],
            "relationship": refreshed["edges"],
            "verification_gap": refreshed["gaps"],
        }[record_type]
        id_key = {"claim": "claim_id", "entity": "id", "relationship": "id", "verification_gap": "gap_id"}[record_type]
        admitted = next((row for row in rows if row.get(id_key) == canonical_id), None)
        assert not admitted or not (
            admitted.get("review_status") == "reviewed"
            and admitted.get("knowledge_status", "current") == "current"
        ), (record_type, admitted)

    missing_source_supersede = _empty_pack("PACK-ACTION-SOURCE-SUPERSEDE-MISSING")
    missing_source_supersede["sources"] = [{**_source("SRC-SUPERSEDE-MISSING"), "proposed_action": "supersede", "supersedes": "SRC-NOT-THERE"}]
    result = promote(kb_root, _seal(missing_source_supersede))
    assert _decision(result, "source", "SRC-SUPERSEDE-MISSING") == "REVIEW_REQUIRED"
    assert not any(row.get("source_id") == "SRC-SUPERSEDE-MISSING" for row in _load_state(kb_root)["sources"])

    updated = _predicate_pack("PACK-ACTION-CLAIM-UPDATE", [{"claim_id": "C-DEVICE-UPDATE", "claim_type": "spec", "subject": "Device", "predicate": "definition", "object": "captures signals", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True, "notes": "reviewed update", "proposed_action": "update"}])
    result = promote(kb_root, updated)
    canonical_id = next(item["canonical_id"] for item in result["decisions"] if item["record_type"] == "claim")
    assert _decision(result, "claim", "C-DEVICE-UPDATE") == "ADMIT"
    stored = next(row for row in _load_state(kb_root)["claims"] if row.get("claim_id") == canonical_id)
    assert stored.get("claim_type") == "spec" and stored.get("notes") == "reviewed update", stored


def test_duplicate_decisions(parent: Path) -> None:
    kb_root = _bootstrap(parent, "duplicates")
    promote(kb_root, _base_pack())
    reviewed = _predicate_pack("PACK-DUP-REVIEWED", [{"claim_id": "DUP-REVIEWED", "claim_type": "purpose", "subject": "Device", "predicate": "purpose", "object": "capture", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True}])
    assert _decision(promote(kb_root, reviewed), "claim", "DUP-REVIEWED") == "ADMIT"
    reviewed["candidate_pack_id"] = "PACK-DUP-REVIEWED-AGAIN"
    assert _decision(promote(kb_root, reviewed), "claim", "DUP-REVIEWED") == "ADMIT"

    conflict = _predicate_pack("PACK-DUP-CONFLICT", [{"claim_id": "DUP-CONFLICT", "claim_type": "concept", "subject": "Device", "predicate": "definition", "object": "conflicting definition", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True}])
    assert _decision(promote(kb_root, conflict), "claim", "DUP-CONFLICT") == "CONFLICT"
    conflict["candidate_pack_id"] = "PACK-DUP-CONFLICT-AGAIN"
    assert _decision(promote(kb_root, conflict), "claim", "DUP-CONFLICT") == "CONFLICT"

    review = _predicate_pack("PACK-DUP-REVIEW", [{"claim_id": "DUP-REVIEW", "claim_type": "concept", "subject": "ReviewSubject", "predicate": "definition", "object": "needs review", "source_ids": ["SRC-DEVICE"], "review_status": "review_required"}])
    assert _decision(promote(kb_root, review), "claim", "DUP-REVIEW") == "REVIEW_REQUIRED"
    review["candidate_pack_id"] = "PACK-DUP-REVIEW-AGAIN"
    assert _decision(promote(kb_root, review), "claim", "DUP-REVIEW") == "REVIEW_REQUIRED"

    old_purpose = next(row for row in _load_state(kb_root)["claims"] if row.get("subject") == "Device" and row.get("predicate") == "purpose")
    superseding = _predicate_pack("PACK-DUP-SUPERSEDE", [{"claim_id": "DUP-SUPERSEDING", "claim_type": "purpose", "subject": "Device", "predicate": "purpose", "object": "acquire signals", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True, "supersedes": old_purpose["claim_id"], "proposed_action": "supersede"}])
    assert _decision(promote(kb_root, superseding), "claim", "DUP-SUPERSEDING") == "SUPERSEDE"
    superseded_reuse = _predicate_pack("PACK-DUP-SUPERSEDED-REUSE", [{"claim_id": "DUP-SUPERSEDED-REUSE", "claim_type": "purpose", "subject": "Device", "predicate": "purpose", "object": "capture", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True}])
    assert _decision(promote(kb_root, superseded_reuse), "claim", "DUP-SUPERSEDED-REUSE") == "REVIEW_REQUIRED"

    maintain(kb_root, {"sources": [{"source_id": "SRC-PLATFORM", "status": "stale"}]})
    stale_claim = next(row for row in _load_state(kb_root)["claims"] if row.get("subject") == "Platform")
    stale = _predicate_pack("PACK-DUP-STALE", [{key: value for key, value in stale_claim.items() if key not in {"knowledge_status", "refresh_required"}}])
    stale["claims"][0]["review_status"] = "review_required"
    assert _decision(promote(kb_root, stale), "claim", stale["claims"][0]["claim_id"]) == "REVIEW_REQUIRED"


def test_conflict_context(parent: Path) -> None:
    kb_root = _bootstrap(parent, "conflict-context")
    promote(kb_root, _base_pack())
    conflict = _predicate_pack("PACK-CONTEXT-CONFLICT", [{"claim_id": "C-DEVICE-CONFLICT", "claim_type": "concept", "subject": "Device", "predicate": "definition", "object": "routes packets", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True}])
    result = promote(kb_root, conflict)
    assert _decision(result, "claim", "C-DEVICE-CONFLICT") == "CONFLICT"
    project(kb_root)
    context = (kb_root / "projections/CONTEXT.md").read_text(encoding="utf-8")
    assert "# Important Ambiguities" in context
    assert "Device" in context and "definition" in context, context
    assert "captures signals" in context and "routes packets" in context, context

    indirect_root = _bootstrap(parent, "conflict-indirect-subject")
    indirect = _base_pack("PACK-CONTEXT-INDIRECT-BASE")
    indirect["claims"][0]["subject"] = "InternalSensorSubject"
    indirect["entity_candidates"][0]["label"] = "Friendly Sensor"
    promote(indirect_root, _seal(indirect))
    conflict = _predicate_pack("PACK-CONTEXT-INDIRECT-CONFLICT", [{"claim_id": "C-INDIRECT-CONFLICT", "claim_type": "concept", "subject": "InternalSensorSubject", "predicate": "definition", "object": "routes packets", "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True}])
    result = promote(indirect_root, conflict)
    candidate_claim_id = next(item["canonical_id"] for item in result["decisions"] if item["record_type"] == "claim")
    conflict_rows, _ = extract_json_from_markdown(indirect_root / "index/conflicts.md")
    conflict_row = next(row for row in conflict_rows if row.get("candidate_claim_id") == candidate_claim_id)
    assert conflict_row.get("entity_ids"), conflict_row
    project(indirect_root)
    context = (indirect_root / "projections/CONTEXT.md").read_text(encoding="utf-8")
    assert "Friendly Sensor" in context and "captures signals" in context and "routes packets" in context, context


def test_target_binding(parent: Path) -> None:
    same_a = parent / "same-parent-a" / "same"
    same_b = parent / "same-parent-b" / "same"
    same_a.mkdir(parents=True)
    same_b.mkdir(parents=True)
    same_a_root = Path(str(bootstrap_business_kb(same_a, same_a / ".business-map")["target_kb_root"]))
    same_b_root = Path(str(bootstrap_business_kb(same_b, same_b / ".business-map")["target_kb_root"]))
    same_a_config = same_a_root.joinpath("kb-config.yml").read_text(encoding="utf-8")
    same_b_config = same_b_root.joinpath("kb-config.yml").read_text(encoding="utf-8")
    same_a_identity = re.search(r"(?m)^  identity:\s*(\S+)", same_a_config).group(1)
    same_b_identity = re.search(r"(?m)^  identity:\s*(\S+)", same_b_config).group(1)
    assert same_a_identity != same_b_identity
    same_a_moved = parent / "same-a-moved"
    shutil.move(str(same_a), same_a_moved)
    bootstrap_business_kb(same_a_moved, same_a_moved / ".business-map")
    moved_identity = re.search(r"(?m)^  identity:\s*(\S+)", same_a_moved.joinpath(".business-map/kb-config.yml").read_text(encoding="utf-8")).group(1)
    assert moved_identity == same_a_identity

    kb_a = _bootstrap(parent, "kb-a")
    pack = _base_pack("PACK-KB-A")
    promote(kb_a, pack)
    moved = parent / "kb-a-moved"
    shutil.move(str(kb_a.parent), moved)
    moved_kb = moved / ".business-map"
    portable_location_pack = _empty_pack("PACK-KB-A-MOVED")
    result = promote(moved_kb, portable_location_pack)
    assert result.get("execution_status", result.get("status")) in {"passed", "pass"}

    kb_b = _bootstrap(parent, "kb-b", identity="other-business-map")
    before = _canonical_snapshot(kb_b)
    try:
        result = promote(kb_b, deepcopy(pack))
    except LifecycleError:
        pass
    else:
        assert result.get("execution_status", result.get("status")) in {"blocked", "failed"}, result
    assert _canonical_snapshot(kb_b) == before

    bridge = _empty_pack("PACK-BUSINESS-KNOWLEDGE-WRONG-SOURCE", origin="business_knowledge")
    bridge["source_business_map_identity"] = "other-business-map"
    before = _canonical_snapshot(moved_kb)
    try:
        result = promote(moved_kb, bridge)
    except LifecycleError:
        pass
    else:
        assert result.get("execution_status", result.get("status")) in {"blocked", "failed"}, result
    assert _canonical_snapshot(moved_kb) == before


def test_coverage(parent: Path) -> None:
    kb_root = _bootstrap(parent, "coverage")
    pack = _base_pack()
    next(row for row in pack["entity_candidates"] if row.get("label") == "Platform")["coverage_not_applicable"] = ["workflow"]
    promote(kb_root, _seal(pack))
    config_path = kb_root / "kb-config.yml"
    config = config_path.read_text(encoding="utf-8")
    config = config.replace("  processes: []", "  processes:\n    - onboarding")
    _write(config_path, config)
    result = coverage(kb_root, write=False)
    assert set(result) >= {"per_entity", "aggregate", "scope_gaps"}, result
    device_id = next(row["id"] for row in _load_state(kb_root)["nodes"] if row.get("label") == "Device")
    dimensions = result["per_entity"][device_id]["dimensions"]
    assert dimensions["purpose"] == "missing"
    assert dimensions["business_rules"] == "missing"
    assert dimensions["verification"] == "reviewed"
    assert dimensions["source_coverage"] == "reviewed"
    platform = next(row for row in _load_state(kb_root)["nodes"] if row.get("label") == "Platform")
    assert result["per_entity"][platform["id"]]["dimensions"]["workflow"] == "not_applicable"
    aggregate = result["aggregate"]
    assert aggregate["entity_count"] == 2
    assert aggregate["missing_dimension_count"] > 0
    assert any("process" in json.dumps(item, ensure_ascii=False).casefold() for item in result["scope_gaps"])


def main() -> int:
    schema = json.loads((Path(__file__).resolve().parent.parent / "templates/knowledge-candidate-pack.schema.json").read_text(encoding="utf-8"))
    from business_knowledge_lifecycle import ACTION_MATRIX
    assert {key: set(value) for key, value in schema["x-action-matrix"].items()} == ACTION_MATRIX
    malformed = _empty_pack("PACK-SCHEMA-EQUIVALENCE")
    malformed["target_binding"]["unexpected"] = True
    malformed["sources"] = [{"title": "bad", "review_status": "reviewed", "source_type": "invented_type"}]
    malformed["claims"] = ["not-an-object"]
    assert validate_pack(_seal(malformed))
    temporary_parent = Path("/private/tmp") if Path("/private/tmp").is_dir() else None
    with tempfile.TemporaryDirectory(prefix="business-knowledge-hardening-", dir=temporary_parent) as raw:
        parent = Path(raw)
        test_direct_source_update(parent)
        test_prospective_validation(parent)
        test_transaction_recovery(parent)
        test_predicate_semantics(parent)
        test_namespace_identity(parent)
        test_action_matrix(parent)
        test_duplicate_decisions(parent)
        test_conflict_context(parent)
        test_target_binding(parent)
        test_coverage(parent)
    print(json.dumps({"status": "passed", "cases": CASES}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
