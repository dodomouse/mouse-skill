#!/usr/bin/env python3
"""Business Map Knowledge Lifecycle hardening acceptance selftest."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from business_context_projection import ProjectionError, check as check_context
from _business_kb_common import extract_json_from_markdown
from business_kb_bootstrap import bootstrap_business_kb
from business_knowledge_lifecycle import (
    CURRENT_PACK_SCHEMA,
    PACK_SCHEMA,
    PACK_SCHEMA_V1,
    PACK_SCHEMA_V2,
    LifecycleError,
    _load_state,
    coverage,
    digest,
    maintain,
    promote,
    validate_pack,
)
from business_map import project, status as business_map_status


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
    "committed-old-pack-no-republish",
    "committed-replay-without-staging",
    "committed-decision-repair",
    "legacy-v1-committed-replay",
    "legacy-v1-deterministic-migration",
    "ambiguous-v1-migration-blocked",
    "kb-wide-writer-lock",
    "unified-conflict-registry-status-count",
    "duplicate-claim-conflict-reuses-conflict-id",
    "conflict-claim-authority-fails-closed",
    "legacy-pre-transaction-v1-read",
    "v2-decision-without-transaction-blocked",
    "legacy-pre-transaction-tamper-blocked",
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


def test_committed_terminal_replay(parent: Path) -> None:
    kb_root = _bootstrap(parent, "committed-terminal")
    pack_a = _base_pack("PACK-TERMINAL-A")
    first = promote(kb_root, deepcopy(pack_a))
    snapshot_a = _canonical_snapshot(kb_root)
    assert first["idempotent_replay"] is False

    pack_b = _empty_pack("PACK-TERMINAL-B")
    pack_b["sources"] = [_source("SRC-LATER-STATE")]
    promote(kb_root, _seal(pack_b))
    snapshot_b = _canonical_snapshot(kb_root)
    assert snapshot_b != snapshot_a

    replay = promote(kb_root, deepcopy(pack_a))
    assert replay["idempotent_replay"] is True, replay
    assert replay["changed_canonical_artifacts"] == [], replay
    assert _canonical_snapshot(kb_root) == snapshot_b
    tx_path = kb_root / "admission/transactions/PACK-TERMINAL-A/transaction.json"
    assert json.loads(tx_path.read_text(encoding="utf-8"))["status"] == "committed"
    historical = json.loads((kb_root / "admission/decisions/PACK-TERMINAL-A.json").read_text(encoding="utf-8"))
    assert replay["decisions"] == historical["decisions"]


def test_committed_replay_without_staging(parent: Path) -> None:
    kb_root = _bootstrap(parent, "committed-no-staging")
    pack = _base_pack("PACK-NO-STAGING")
    promote(kb_root, deepcopy(pack))
    staging = kb_root / "admission/transactions/PACK-NO-STAGING/staging"
    shutil.rmtree(staging)
    before = _canonical_snapshot(kb_root)
    replay = promote(kb_root, deepcopy(pack))
    assert replay["idempotent_replay"] is True, replay
    assert replay["changed_canonical_artifacts"] == [], replay
    assert _canonical_snapshot(kb_root) == before
    assert not staging.exists()


def test_committed_decision_repair(parent: Path) -> None:
    kb_root = _bootstrap(parent, "committed-decision-repair")
    pack = _base_pack("PACK-DECISION-REPAIR")
    promote(kb_root, deepcopy(pack))
    decision_path = kb_root / "admission/decisions/PACK-DECISION-REPAIR.json"
    expected_decision = json.loads(decision_path.read_text(encoding="utf-8"))
    before = _canonical_snapshot(kb_root)
    decision_path.unlink()
    replay = promote(kb_root, deepcopy(pack))
    assert replay["idempotent_replay"] is True, replay
    assert replay["changed_canonical_artifacts"] == [], replay
    assert json.loads(decision_path.read_text(encoding="utf-8")) == expected_decision
    assert _canonical_snapshot(kb_root) == before


def _legacy_v1_pack(pack_id: str) -> dict[str, Any]:
    pack = {
        "candidate_pack_id": pack_id,
        "schema_version": PACK_SCHEMA_V1,
        "producer": "business-knowledge-hardening-selftest-v1",
        "created_at": "2026-08-12T00:00:00Z",
        "scope": {"domain": "fixture"},
        "source_digest": digest([]),
        "origin": "explicit_build",
        "sources": [_source("SRC-LEGACY")],
        "claims": [{
            "claim_id": "C-LEGACY", "claim_type": "concept",
            "subject": "LegacyDevice", "predicate": "definition",
            "object": "legacy device", "source_ids": ["SRC-LEGACY"],
            "review_status": "reviewed", "business_verified": True,
        }],
        "entity_candidates": [{
            "id": "LEGACY-DEVICE", "type": "BusinessObject",
            "label": "Legacy Device", "canonical_key": "legacy-device",
            "claim_ids": ["C-LEGACY"],
        }],
        "relationship_candidates": [],
        "verification_gap_candidates": [],
        "conflict_candidates": [],
        "knowledge_page_candidates": [],
        "proposed_actions": [],
    }
    return _seal(pack)


def _write_pre_transaction_admission(
    kb_root: Path, pack: Mapping[str, Any], *, decision_overrides: Mapping[str, Any] | None = None,
) -> tuple[Path, Path]:
    pack_id = str(pack["candidate_pack_id"])
    candidate_path = kb_root / f"admission/candidates/{pack_id}.json"
    decision_path = kb_root / f"admission/decisions/{pack_id}.json"
    decision = {
        "schema_version": "wuyong-business-map/knowledge-admission-decision/v1",
        "candidate_pack_id": pack_id,
        "candidate_pack_digest": digest(pack),
        "decisions": [{
            "decision": "ADMIT", "record_type": "claim", "candidate_id": "C-LEGACY",
            "canonical_id": "CLM-legacy-historical", "reason": "historical reviewed admission",
        }],
        "changed_canonical_artifacts": ["graph/claims.json"],
    }
    if decision_overrides:
        decision.update(decision_overrides)
    _write(candidate_path, json.dumps(pack, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    _write(decision_path, json.dumps(decision, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return candidate_path, decision_path


def test_legacy_pre_transaction_v1_read(parent: Path) -> None:
    kb_root = _bootstrap(parent, "legacy-pre-transaction-read")
    pack = _legacy_v1_pack("PACK-LEGACY-PRE-TRANSACTION")
    candidate_path, decision_path = _write_pre_transaction_admission(kb_root, pack)
    candidate_before = candidate_path.read_bytes()
    decision_before = decision_path.read_bytes()
    canonical_before = _canonical_snapshot(kb_root)
    tx_root = kb_root / "admission/transactions/PACK-LEGACY-PRE-TRANSACTION"
    assert not tx_root.exists()

    result = promote(kb_root, deepcopy(pack))
    assert result["execution_status"] == "passed", result
    assert result["idempotent_replay"] is True, result
    assert result["historical_read_only"] is True, result
    assert result["legacy_pre_transaction"] is True, result
    assert result["candidate_schema_version"] == PACK_SCHEMA_V1, result
    assert result["changed_canonical_artifacts"] == [], result
    assert "transaction" not in result, result
    assert candidate_path.read_bytes() == candidate_before
    assert decision_path.read_bytes() == decision_before
    assert _canonical_snapshot(kb_root) == canonical_before
    assert not tx_root.exists()


def test_v2_decision_without_transaction_blocked(parent: Path) -> None:
    kb_root = _bootstrap(parent, "v2-decision-without-transaction")
    pack = _empty_pack("PACK-V2-NO-TRANSACTION")
    candidate_path, decision_path = _write_pre_transaction_admission(kb_root, pack)
    before = _canonical_snapshot(kb_root)
    try:
        promote(kb_root, deepcopy(pack))
    except LifecycleError as exc:
        assert "admission Decision has no transaction provenance" in str(exc), exc
    else:
        raise AssertionError("v2 Decision without transaction entered legacy compatibility")
    assert candidate_path.is_file() and decision_path.is_file()
    assert _canonical_snapshot(kb_root) == before
    assert not (kb_root / "admission/transactions/PACK-V2-NO-TRANSACTION").exists()


def test_legacy_pre_transaction_tamper_blocked(parent: Path) -> None:
    cases = {
        "identity": {"candidate_pack_id": "PACK-WRONG-IDENTITY"},
        "digest": {"candidate_pack_digest": digest("wrong Candidate")},
        "missing-digest": {"candidate_pack_digest": None},
        "modern-v1": {
            "candidate_schema_version": PACK_SCHEMA_V1,
            "admitted_as_schema_version": PACK_SCHEMA_V2,
            "legacy_migration_applied": True,
        },
    }
    for suffix, overrides in cases.items():
        pack_id = f"PACK-LEGACY-TAMPER-{suffix.upper()}"
        kb_root = _bootstrap(parent, f"legacy-pre-transaction-tamper-{suffix}")
        pack = _legacy_v1_pack(pack_id)
        candidate_path, decision_path = _write_pre_transaction_admission(
            kb_root, pack, decision_overrides=overrides,
        )
        candidate_before = candidate_path.read_bytes()
        decision_before = decision_path.read_bytes()
        canonical_before = _canonical_snapshot(kb_root)
        try:
            promote(kb_root, deepcopy(pack))
        except LifecycleError as exc:
            if suffix == "identity":
                assert "Decision identity mismatch" in str(exc), exc
            elif suffix == "digest":
                assert "Candidate digest mismatch" in str(exc), exc
            elif suffix == "modern-v1":
                assert "invalid legacy historical Decision format" in str(exc), exc
            else:
                assert "lacks sufficient provenance" in str(exc), exc
        else:
            raise AssertionError(f"tampered pre-transaction Decision was accepted: {suffix}")
        assert candidate_path.read_bytes() == candidate_before
        assert decision_path.read_bytes() == decision_before
        assert _canonical_snapshot(kb_root) == canonical_before
        assert not (kb_root / f"admission/transactions/{pack_id}").exists()

    strict_root = _bootstrap(parent, "legacy-pre-transaction-modern-candidate")
    strict_pack = _empty_pack("PACK-MODERN-SHAPE-LABELED-V1")
    strict_pack["schema_version"] = PACK_SCHEMA_V1
    candidate_path, decision_path = _write_pre_transaction_admission(strict_root, strict_pack)
    strict_before = _canonical_snapshot(strict_root)
    try:
        promote(strict_root, deepcopy(strict_pack))
    except LifecycleError as exc:
        assert "admission Decision has no transaction provenance" in str(exc), exc
    else:
        raise AssertionError("modern strict Candidate labeled v1 entered pre-transaction compatibility")
    assert candidate_path.is_file() and decision_path.is_file()
    assert _canonical_snapshot(strict_root) == strict_before
    assert not (strict_root / "admission/transactions/PACK-MODERN-SHAPE-LABELED-V1").exists()


def test_legacy_v1_compatibility(parent: Path) -> None:
    assert CURRENT_PACK_SCHEMA == PACK_SCHEMA_V2
    kb_root = _bootstrap(parent, "legacy-v1")
    pack = _legacy_v1_pack("PACK-LEGACY-V1")
    assert validate_pack(pack) == []
    strict_v2 = deepcopy(pack)
    strict_v2["schema_version"] = PACK_SCHEMA_V2
    assert any("target_binding" in error for error in validate_pack(strict_v2))
    admitted = promote(kb_root, deepcopy(pack))
    assert admitted["candidate_schema_version"] == PACK_SCHEMA_V1, admitted
    assert admitted["admitted_schema_version"] == PACK_SCHEMA_V2, admitted
    assert admitted["legacy_migration_applied"] is True, admitted
    stored_candidate = json.loads((kb_root / "admission/candidates/PACK-LEGACY-V1.json").read_text(encoding="utf-8"))
    assert stored_candidate["schema_version"] == PACK_SCHEMA_V1
    assert "target_binding" not in stored_candidate
    assert "namespace" not in stored_candidate["entity_candidates"][0]
    decision = json.loads((kb_root / "admission/decisions/PACK-LEGACY-V1.json").read_text(encoding="utf-8"))
    transaction = json.loads((kb_root / "admission/transactions/PACK-LEGACY-V1/transaction.json").read_text(encoding="utf-8"))
    for record in (decision, transaction):
        assert record["candidate_schema_version"] == PACK_SCHEMA_V1, record
        assert record["admitted_as_schema_version"] == PACK_SCHEMA_V2, record
        assert record["legacy_migration_applied"] is True, record
        assert record["migration_metadata"]["original_schema_version"] == PACK_SCHEMA_V1, record
        assert record["migration_metadata"]["normalized_candidate_schema_version"] == PACK_SCHEMA_V2, record

    before = _canonical_snapshot(kb_root)
    replay = promote(kb_root, deepcopy(pack))
    assert replay["idempotent_replay"] is True, replay
    assert replay["legacy_migration_applied"] is True, replay
    assert replay["changed_canonical_artifacts"] == [], replay
    assert _canonical_snapshot(kb_root) == before

    # Simulate a committed pre-v2 artifact that has no new provenance fields
    # and no transaction-embedded Decision. Historical replay must remain
    # readable without treating it as a new v2 admission.
    decision_path = kb_root / "admission/decisions/PACK-LEGACY-V1.json"
    tx_path = kb_root / "admission/transactions/PACK-LEGACY-V1/transaction.json"
    legacy_decision = json.loads(decision_path.read_text(encoding="utf-8"))
    legacy_tx = json.loads(tx_path.read_text(encoding="utf-8"))
    for key in ("candidate_schema_version", "admitted_as_schema_version", "legacy_migration_applied", "migration_metadata"):
        legacy_decision.pop(key, None)
        legacy_tx.pop(key, None)
    legacy_tx.pop("committed_decision", None)
    _write(decision_path, json.dumps(legacy_decision, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    legacy_tx["decision_digest"] = "sha256:" + __import__("hashlib").sha256(decision_path.read_bytes()).hexdigest()
    _write(tx_path, json.dumps(legacy_tx, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    replay = promote(kb_root, deepcopy(pack))
    assert replay["idempotent_replay"] is True and replay["changed_canonical_artifacts"] == [], replay
    assert replay["candidate_schema_version"] == PACK_SCHEMA_V1, replay
    assert replay["admitted_schema_version"] == PACK_SCHEMA_V1, replay
    assert _canonical_snapshot(kb_root) == before


def test_ambiguous_v1_migration(parent: Path) -> None:
    kb_root = _bootstrap(parent, "legacy-v1-ambiguous")
    pack = _legacy_v1_pack("PACK-LEGACY-AMBIGUOUS")
    # v1 did not type proposed actions. Reusing a target across record kinds
    # makes deterministic inference impossible and therefore must fail closed.
    pack["entity_candidates"][0]["id"] = "C-LEGACY"
    pack["proposed_actions"] = [{"action": "defer", "target": "C-LEGACY"}]
    before = _canonical_snapshot(kb_root)
    try:
        promote(kb_root, pack)
    except LifecycleError as exc:
        assert "legacy candidate requires explicit migration input" in str(exc), exc
    else:
        raise AssertionError("ambiguous v1 Candidate was silently migrated")
    assert _canonical_snapshot(kb_root) == before
    assert not (kb_root / "admission/candidates/PACK-LEGACY-AMBIGUOUS.json").exists()


def test_writer_lock(parent: Path) -> None:
    kb_root = _bootstrap(parent, "writer-lock")
    lock_path = kb_root / "admission/.writer-lock"
    _write(lock_path, json.dumps({
        "pid": os.getpid(), "host": socket.gethostname(),
        "started_at": "2026-08-12T00:00:00Z", "operation": "PROMOTE",
        "candidate_pack_id": "PACK-LOCK-HOLDER",
    }))
    before = _canonical_snapshot(kb_root)
    try:
        promote(kb_root, _empty_pack("PACK-LOCK-CONTENDER"))
    except LifecycleError as exc:
        assert "writer lock is active" in str(exc), exc
    else:
        raise AssertionError("concurrent writer attempt was not blocked")
    assert _canonical_snapshot(kb_root) == before
    assert lock_path.exists()
    try:
        project(kb_root)
    except LifecycleError as exc:
        assert "writer lock is active" in str(exc), exc
    else:
        raise AssertionError("PROJECT was not blocked by the KB-wide writer lock")
    assert _canonical_snapshot(kb_root) == before
    lock_path.unlink()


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


def test_unified_conflict_registry(parent: Path) -> None:
    kb_root = _bootstrap(parent, "unified-conflicts")
    promote(kb_root, _base_pack("PACK-CONFLICT-REGISTRY-BASE"))
    claim_pack = _predicate_pack("PACK-REGISTRY-CLAIM", [{
        "claim_id": "C-REGISTRY-CLAIM", "claim_type": "concept",
        "subject": "Device", "predicate": "definition", "object": "conflicting registry value",
        "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True,
    }])
    claim_result = promote(kb_root, claim_pack)
    claim_decision = next(
        item for item in claim_result["decisions"]
        if item.get("record_type") == "claim" and item.get("candidate_id") == "C-REGISTRY-CLAIM"
    )
    assert claim_decision["decision"] == "CONFLICT" and claim_decision.get("conflict_id"), claim_decision
    collection = {
        "entity": "entity_candidates",
        "relationship": "relationship_candidates",
        "verification_gap": "verification_gap_candidates",
    }
    expected_types = {
        "claim": "claim_value",
        "entity": "entity_identity",
        "relationship": "relationship",
        "verification_gap": "verification",
    }
    decision_conflict_ids: set[str] = {claim_decision["conflict_id"]}
    for record_type, target_collection in collection.items():
        state = _load_state(kb_root)
        candidate_id, candidate = _action_candidate(record_type, "conflict", "REGISTRY", state)
        pack = _empty_pack(f"PACK-REGISTRY-{record_type.upper()}")
        pack[target_collection] = [candidate]
        result = promote(kb_root, _seal(pack))
        row = next(
            item for item in result["decisions"]
            if item.get("record_type") == record_type and item.get("candidate_id") == candidate_id
        )
        assert row["decision"] == "CONFLICT", (record_type, row)
        assert row.get("conflict_id"), (record_type, row)
        decision_conflict_ids.add(row["conflict_id"])

    conflicts, errors = extract_json_from_markdown(kb_root / "index/conflicts.md")
    assert not errors, errors
    registry_by_id = {row["conflict_id"]: row for row in conflicts}
    assert decision_conflict_ids <= set(registry_by_id), (decision_conflict_ids, registry_by_id)
    observed_types = {registry_by_id[item]["conflict_type"] for item in decision_conflict_ids}
    assert observed_types == set(expected_types.values()), observed_types
    for conflict_id in decision_conflict_ids:
        row = registry_by_id[conflict_id]
        assert row["status"] != "closed" and row["review_status"] == "conflict", row
        assert row.get("candidate_ids") and row.get("created_from_candidate_pack"), row
    unresolved_count = sum(1 for row in conflicts if row.get("status") != "closed")
    observed_status = business_map_status(kb_root)
    assert observed_status["conflict_count"] == unresolved_count == len(decision_conflict_ids), observed_status


def _claim_conflict_pack(
    pack_id: str, *, candidate_id: str = "DUP-CONFLICT", explicit: bool = False,
    subject: str = "Device", predicate: str = "definition", value: str = "conflicting definition",
) -> dict[str, Any]:
    claim = {
        "claim_id": candidate_id, "claim_type": "concept",
        "subject": subject, "predicate": predicate, "object": value,
        "source_ids": ["SRC-DEVICE"], "review_status": "reviewed", "business_verified": True,
    }
    if explicit:
        claim["proposed_action"] = "conflict"
    return _predicate_pack(pack_id, [claim])


def _claim_decision_row(result: Mapping[str, Any], candidate_id: str) -> dict[str, Any]:
    rows = [
        row for row in result.get("decisions", [])
        if row.get("record_type") == "claim" and row.get("candidate_id") == candidate_id
    ]
    assert len(rows) == 1, (candidate_id, result)
    return rows[0]


def _write_conflicts(kb_root: Path, rows: list[dict[str, Any]]) -> None:
    _write(
        kb_root / "index/conflicts.md",
        "# Conflicts\n\n```json\n" + json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True) + "\n```\n",
    )


def test_duplicate_claim_conflict_authority(parent: Path) -> None:
    kb_root = _bootstrap(parent, "duplicate-conflict-authority")
    promote(kb_root, _base_pack("PACK-DUP-CONFLICT-BASE"))
    decision_a = _claim_decision_row(
        promote(kb_root, _claim_conflict_pack("PACK-DUP-CONFLICT-A", candidate_id="DUP-CONFLICT-A")),
        "DUP-CONFLICT-A",
    )
    assert decision_a["decision"] == "CONFLICT" and decision_a.get("conflict_id"), decision_a
    conflict_id = decision_a["conflict_id"]
    conflicts_before, errors = extract_json_from_markdown(kb_root / "index/conflicts.md")
    assert not errors, errors
    unresolved_before = sum(row.get("status") != "closed" for row in conflicts_before)
    status_before = business_map_status(kb_root)["conflict_count"]
    assert sum(row.get("conflict_id") == conflict_id for row in conflicts_before) == 1
    legacy_authority = next(row for row in conflicts_before if row.get("conflict_id") == conflict_id)
    legacy_authority.pop("conflict_type")
    _write_conflicts(kb_root, conflicts_before)

    decision_b = _claim_decision_row(
        promote(kb_root, _claim_conflict_pack("PACK-DUP-CONFLICT-B", candidate_id="DUP-CONFLICT-B")),
        "DUP-CONFLICT-B",
    )
    assert decision_b["decision"] == "CONFLICT" and decision_b.get("conflict_id") == conflict_id, decision_b
    conflicts_after, errors = extract_json_from_markdown(kb_root / "index/conflicts.md")
    assert not errors, errors
    assert sum(row.get("conflict_id") == conflict_id for row in conflicts_after) == 1
    assert sum(row.get("status") != "closed" for row in conflicts_after) == unresolved_before
    assert business_map_status(kb_root)["conflict_count"] == status_before

    explicit_root = _bootstrap(parent, "duplicate-explicit-conflict-authority")
    promote(explicit_root, _base_pack("PACK-EXPLICIT-CONFLICT-BASE"))
    explicit_a = _claim_decision_row(
        promote(explicit_root, _claim_conflict_pack(
            "PACK-EXPLICIT-CONFLICT-A", candidate_id="EXPLICIT-CONFLICT-A", explicit=True,
            subject="Explicit Subject", predicate="definition", value="explicit conflict value",
        )),
        "EXPLICIT-CONFLICT-A",
    )
    explicit_id = explicit_a.get("conflict_id")
    assert explicit_a["decision"] == "CONFLICT" and explicit_id, explicit_a
    explicit_b = _claim_decision_row(
        promote(explicit_root, _claim_conflict_pack(
            "PACK-EXPLICIT-CONFLICT-B", candidate_id="EXPLICIT-CONFLICT-B", explicit=True,
            subject="Explicit Subject", predicate="definition", value="explicit conflict value",
        )),
        "EXPLICIT-CONFLICT-B",
    )
    assert explicit_b["decision"] == "CONFLICT" and explicit_b.get("conflict_id") == explicit_id, explicit_b
    explicit_rows, errors = extract_json_from_markdown(explicit_root / "index/conflicts.md")
    assert not errors, errors
    assert sum(row.get("conflict_id") == explicit_id for row in explicit_rows) == 1
    assert business_map_status(explicit_root)["conflict_count"] == 1


def test_conflict_claim_authority_fail_closed(parent: Path) -> None:
    missing_root = _bootstrap(parent, "missing-conflict-authority")
    promote(missing_root, _base_pack("PACK-MISSING-CONFLICT-BASE"))
    first = _claim_decision_row(
        promote(missing_root, _claim_conflict_pack("PACK-MISSING-CONFLICT-A", candidate_id="MISSING-CONFLICT-A")),
        "MISSING-CONFLICT-A",
    )
    conflicts, errors = extract_json_from_markdown(missing_root / "index/conflicts.md")
    assert not errors, errors
    _write_conflicts(missing_root, [row for row in conflicts if row.get("conflict_id") != first["conflict_id"]])
    try:
        promote(missing_root, _claim_conflict_pack("PACK-MISSING-CONFLICT-B", candidate_id="MISSING-CONFLICT-B"))
    except LifecycleError as exc:
        assert "canonical conflict claim has no unresolved Conflict Registry record" in str(exc), exc
    else:
        raise AssertionError("conflict Claim without canonical authority was not blocked")

    multiple_root = _bootstrap(parent, "multiple-conflict-authorities")
    promote(multiple_root, _base_pack("PACK-MULTIPLE-CONFLICT-BASE"))
    first = _claim_decision_row(
        promote(multiple_root, _claim_conflict_pack("PACK-MULTIPLE-CONFLICT-A", candidate_id="MULTIPLE-CONFLICT-A")),
        "MULTIPLE-CONFLICT-A",
    )
    conflicts, errors = extract_json_from_markdown(multiple_root / "index/conflicts.md")
    assert not errors, errors
    authority = next(row for row in conflicts if row.get("conflict_id") == first["conflict_id"])
    duplicate_authority = deepcopy(authority)
    duplicate_authority["conflict_id"] = f"{first['conflict_id']}-DUPLICATE"
    _write_conflicts(multiple_root, [*conflicts, duplicate_authority])
    try:
        promote(multiple_root, _claim_conflict_pack("PACK-MULTIPLE-CONFLICT-B", candidate_id="MULTIPLE-CONFLICT-B"))
    except LifecycleError as exc:
        assert "canonical conflict claim maps to multiple unresolved conflicts" in str(exc), exc
    else:
        raise AssertionError("conflict Claim with ambiguous canonical authority was not blocked")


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
        test_committed_terminal_replay(parent)
        test_committed_replay_without_staging(parent)
        test_committed_decision_repair(parent)
        test_legacy_pre_transaction_v1_read(parent)
        test_v2_decision_without_transaction_blocked(parent)
        test_legacy_pre_transaction_tamper_blocked(parent)
        test_legacy_v1_compatibility(parent)
        test_ambiguous_v1_migration(parent)
        test_writer_lock(parent)
        test_predicate_semantics(parent)
        test_namespace_identity(parent)
        test_action_matrix(parent)
        test_unified_conflict_registry(parent)
        test_duplicate_claim_conflict_authority(parent)
        test_conflict_claim_authority_fail_closed(parent)
        test_duplicate_decisions(parent)
        test_conflict_context(parent)
        test_target_binding(parent)
        test_coverage(parent)
    print(json.dumps({"status": "passed", "cases": CASES}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
