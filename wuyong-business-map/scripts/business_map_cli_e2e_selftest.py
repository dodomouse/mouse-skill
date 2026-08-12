#!/usr/bin/env python3
"""CLI argument, exit-code and JSON tests for the Business Map lifecycle facade."""

from __future__ import annotations

import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import tempfile
from pathlib import Path
from typing import Any

from business_knowledge_lifecycle import PACK_SCHEMA, PACK_SCHEMA_V2, digest
from business_map import main as business_map_main


HERE = Path(__file__).resolve().parent
CLI = HERE / "business_map.py"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def dump(path: Path, value: object) -> None:
    write(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def candidate_pack(pack_id: str = "PACK-CLI-BUILD") -> dict[str, Any]:
    sources = [{
        "source_id": "SRC-CLI-DOMAIN",
        "title": "CLI domain specification",
        "source_type": "internal_doc",
        "source_scope": "internal",
        "usage_scope": "internal_only",
        "evidence_level": "business_verified",
        "review_status": "reviewed",
        "fetch_status": "local_read",
        "local_path": "docs/cli-domain.md",
        "content_digest": digest("cli-domain-v1"),
    }]
    claims = [{
        "claim_id": "C-CLI-DOMAIN",
        "claim_type": "concept",
        "subject": "CLI Domain",
        "predicate": "definition",
        "object": "is governed through the Business Map facade",
        "source_ids": ["SRC-CLI-DOMAIN"],
        "review_status": "reviewed",
        "business_verified": True,
    }]
    entities = [{
        "id": "CLI-DOMAIN",
        "type": "BusinessObject",
        "label": "CLI Domain",
        "canonical_key": "cli-domain",
        "claim_ids": ["C-CLI-DOMAIN"],
        "context_priority": "core",
        "context_glossary": {
            "preferred_term": "CLI Domain",
            "short_definition": "A domain governed through the Business Map facade.",
            "claim_id": "C-CLI-DOMAIN",
        },
    }]
    return {
        "candidate_pack_id": pack_id,
        "schema_version": PACK_SCHEMA,
        "producer": "business-map-cli-e2e-selftest",
        "created_at": "2026-08-12T00:00:00Z",
        "scope": {"domain": "cli-e2e"},
        "target_binding": {"target_mode": "portable", "domain": "project"},
        "source_digest": digest(sources),
        "origin": "explicit_build",
        "sources": sources,
        "claims": claims,
        "entity_candidates": entities,
        "relationship_candidates": [],
        "verification_gap_candidates": [],
        "conflict_candidates": [],
        "knowledge_page_candidates": [],
        "proposed_actions": [],
    }


def run_cli(*arguments: str, expected_exit: int = 0) -> dict[str, Any]:
    stdout = StringIO()
    stderr = StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        observed_exit = business_map_main(list(arguments))
    assert observed_exit == expected_exit, (
        f"business_map.py {' '.join(arguments)} exited {observed_exit}, "
        f"expected {expected_exit}\nstdout:\n{stdout.getvalue()}\nstderr:\n{stderr.getvalue()}"
    )
    stream = stdout.getvalue() if stdout.getvalue().strip() else stderr.getvalue()
    result = json.loads(stream)
    assert isinstance(result, dict)
    return result


def main() -> int:
    cases: list[str] = []
    temp_parent = Path("/private/tmp") if Path("/private/tmp").is_dir() else None
    with tempfile.TemporaryDirectory(prefix="business-map-cli-e2e-", dir=temp_parent) as raw:
        root = Path(raw)
        repository = root / "repository"
        repository.mkdir()
        pack_path = root / "build-pack.json"
        dump(pack_path, candidate_pack())

        built = run_cli(
            "build", "--repository-root", str(repository),
            "--candidate-pack", str(pack_path), "--format", "json",
        )
        assert built["status"] == "passed" and built["operation"] == "BUILD"
        assert built["execution_status"] == "passed" and built["knowledge_status"] == "partial"
        assert built["structure_built"] is True and built["coverage_state"]["missing_dimension_count"] > 0
        kb_root = repository / ".business-map"
        cases.append("cli-build-exit-zero")
        cases.append("cli-build-partial-knowledge-status")

        current = run_cli("status", "--kb-root", str(kb_root), "--format", "json")
        assert current["status"] == "passed" and current["operation"] == "STATUS"
        assert current["source_count"] == 1 and current["entity_count"] == 1
        cases.append("cli-status-exit-zero")

        promoted = run_cli(
            "promote", "--kb-root", str(kb_root),
            "--candidate-pack", str(pack_path), "--format", "json",
        )
        assert promoted["status"] == "passed" and promoted["operation"] == "PROMOTE"
        assert promoted["idempotent_replay"] is True
        cases.append("cli-promote-exit-zero")

        projected = run_cli("project", "--kb-root", str(kb_root), "--format", "json")
        assert projected["status"] == "passed" and projected["operation"] == "PROJECT"
        assert projected["context"]["status"] == "passed"
        cases.append("cli-project-exit-zero")

        validated = run_cli("validate", "--kb-root", str(kb_root), "--format", "json")
        assert validated["status"] == "passed" and validated["operation"] == "VALIDATE"
        cases.append("cli-validate-exit-zero")

        knowledge_root = root / "business-knowledge"
        kb_identity = next(line.split(":", 1)[1].strip() for line in (kb_root / "kb-config.yml").read_text(encoding="utf-8").splitlines() if line.startswith("  identity:"))
        write(
            knowledge_root / "reports/business-map-adoption-proposals.jsonl",
            json.dumps({
                "proposal_id": "BK-CLI-PROPOSAL",
            "business_map_node_id": "CLI-DOMAIN",
            "source_business_map_identity": kb_identity,
                "proposed_claim": "An external candidate that requires Business Map review.",
                "source_refs": ["BK-CLI-SOURCE"],
                "reason": "exercise the read-only bridge",
                "review_required": True,
                "created_at": "2026-08-12T00:00:00Z",
            }, sort_keys=True) + "\n",
        )
        write(
            knowledge_root / "data/sources.jsonl",
            json.dumps({
                "source_id": "BK-CLI-SOURCE",
                "title": "External candidate source",
                "source_type": "standard",
                "source_scope": "public",
                "usage_scope": "reference_only",
                "evidence_level": "primary",
                "review_status": "reviewed",
                "fetch_status": "fetched",
                "url": "https://example.invalid/business-map-cli-e2e",
                "created_at": "2026-08-12T00:00:00Z",
            }, sort_keys=True) + "\n",
        )
        bridged_pack = root / "business-knowledge-pack.json"
        bridged = run_cli(
            "promote", "--kb-root", str(kb_root),
            "--business-knowledge-root", str(knowledge_root),
            "--write-candidate-pack", str(bridged_pack), "--format", "json",
        )
        assert bridged["status"] == "passed" and bridged["operation"] == "PROMOTE"
        assert bridged["decision_counts"]["REVIEW_REQUIRED"] >= 1
        persisted_bridge = json.loads(bridged_pack.read_text(encoding="utf-8"))
        assert persisted_bridge["origin"] == "business_knowledge"
        assert persisted_bridge["schema_version"] == PACK_SCHEMA_V2
        assert persisted_bridge["target_binding"] == {
            "target_mode": "bound", "target_kb_identity": kb_identity,
        }
        cases.append("cli-business-knowledge-bridge-exit-zero")
        cases.append("business-knowledge-emits-v2-candidate")

        source_state = root / "source-state.json"
        dump(source_state, {"sources": [{
            "source_id": "SRC-CLI-DOMAIN",
            "status": "changed",
            "content_digest": digest("cli-domain-v2"),
        }]})
        maintained = run_cli(
            "maintain", "--kb-root", str(kb_root),
            "--source-state", str(source_state), "--format", "json",
        )
        assert maintained["status"] == "passed" and maintained["operation"] == "MAINTAIN"
        assert maintained["changed_source_ids"] == ["SRC-CLI-DOMAIN"]
        cases.append("cli-maintain-exit-zero")

        stale_validation = run_cli(
            "validate", "--kb-root", str(kb_root), "--format", "json",
            expected_exit=1,
        )
        assert stale_validation["status"] == "failed"
        cases.append("cli-validate-failure-exit-nonzero")

        invalid_pack = root / "invalid-pack.json"
        dump(invalid_pack, {"candidate_pack_id": "INVALID"})
        invalid = run_cli(
            "promote", "--kb-root", str(kb_root),
            "--candidate-pack", str(invalid_pack), "--format", "json",
            expected_exit=1,
        )
        assert invalid["status"] == "blocked" and invalid["operation"] == "PROMOTE"
        cases.append("cli-promote-failure-exit-nonzero")

    print(json.dumps({"status": "passed", "cases": cases}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
