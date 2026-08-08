#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
TOOL = HERE / "tool.py"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def run_cli(*arguments: str) -> tuple[int, dict[str, object]]:
    result = subprocess.run(
        [sys.executable, str(TOOL), *arguments],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    try:
        return result.returncode, json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"CLI did not emit JSON: {result.stdout!r} {result.stderr!r}") from exc


def make_directory_link(link: Path, target: Path) -> bool:
    if os.name != "nt":
        link.symlink_to(target, target_is_directory=True)
        return True
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and link.exists()


def main() -> int:
    tool = load("artifact_tool", TOOL)
    gate = load("evidence_gate", HERE / "evidence_compression_gate.py")
    checks = 0

    with tempfile.TemporaryDirectory() as raw:
        repository_root = Path(raw)
        artifact_root = repository_root / "codex_artifact"
        context_root = repository_root / "codex_context"
        artifact = artifact_root / "logs" / "test.txt"
        context = context_root / "summary.md"
        artifact.parent.mkdir(parents=True)
        context.parent.mkdir(parents=True)
        artifact.write_text("ok\n", encoding="utf-8")
        context.write_text("Verified summary linked to artifact a1.\n", encoding="utf-8")
        artifact_bytes = artifact.read_bytes()
        digest = hashlib.sha256(artifact_bytes).hexdigest()
        manifest = {
            "schema_version": "wuyong-artifact-manifest/v1",
            "artifacts": [{
                "artifact_id": "a1",
                "relative_path": "logs/test.txt",
                "sha256": digest,
                "size_bytes": len(artifact_bytes),
                "media_type": "text/plain",
                "redaction_status": "not_required",
                "source_links": [],
            }],
        }
        good_claim = {
            "claim_id": "c1",
            "claim": "test artifact exists",
            "status": "verified",
            "knowledge_class": "verified",
            "evidence_refs": [{"artifact_id": "a1", "sha256": digest}],
            "source_links": [],
            "residual_risk": "none",
        }
        trace = {
            "schema_version": "wuyong-artifact-trace/v1",
            "repository_root": str(repository_root),
            "context_root": str(context_root),
            "artifact_root": str(artifact_root),
        }
        trace.update({field: [] for field in tool.TRACE_LIST_FIELDS})
        trace["raw_artifact_links"] = [{
            "artifact_id": "a1",
            "repo_relative_path": "codex_artifact/logs/test.txt",
            "content_type": "raw_log",
        }]
        trace["context_written"] = [{
            "repo_relative_path": "codex_context/summary.md",
            "content_type": "summary_markdown",
            "artifact_ids": ["a1"],
        }]
        trace["claim_evidence_map"] = [good_claim]

        assert tool.verify_manifest(manifest, artifact_root) == []
        assert tool.validate_trace(trace, manifest) == []
        assert gate.evaluate([good_claim], manifest)["passed"] is True
        checks += 3

        forged_claim = json.loads(json.dumps(good_claim))
        forged_claim["evidence_refs"][0]["artifact_id"] = "missing"
        assert tool.validate_claim_evidence(forged_claim, tool._manifest_index(manifest))
        forged_claim = json.loads(json.dumps(good_claim))
        forged_claim["evidence_refs"][0]["sha256"] = "0" * 64
        assert tool.validate_claim_evidence(forged_claim, tool._manifest_index(manifest))
        checks += 2

        bad_trace = json.loads(json.dumps(trace))
        bad_trace["raw_artifact_links"][0]["repo_relative_path"] = "codex_context/raw.log"
        assert tool.validate_trace(bad_trace, manifest)
        bad_trace = json.loads(json.dumps(trace))
        bad_trace["context_written"][0]["content_type"] = "raw_log"
        assert tool.validate_trace(bad_trace, manifest)
        context.write_text("token=unredacted\n", encoding="utf-8")
        assert any("raw or secret" in item for item in tool.validate_trace(trace, manifest))
        context.write_text("Verified summary linked to artifact a1.\n", encoding="utf-8")
        checks += 3

        manifest_path = repository_root / "manifest.json"
        claims_path = repository_root / "claims.json"
        trace_path = repository_root / "trace.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        claims_path.write_text(json.dumps([good_claim]), encoding="utf-8")
        trace_path.write_text(json.dumps(trace), encoding="utf-8")
        code, result = run_cli(
            "validate-claim-evidence", "--claims", str(claims_path),
            "--manifest", str(manifest_path), "--artifact-root", str(artifact_root),
        )
        assert code == 0 and result["status"] == "PASS"
        code, result = run_cli(
            "validate-trace", "--trace", str(trace_path),
            "--manifest", str(manifest_path), "--artifact-root", str(artifact_root),
        )
        assert code == 0 and result["status"] == "PASS"
        checks += 2

        artifact.write_text("token=unredacted\n", encoding="utf-8")
        payload = artifact.read_bytes()
        manifest["artifacts"][0].update({
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size_bytes": len(payload),
            "redaction_status": "redacted",
        })
        assert any("unredacted secret" in item for item in tool.verify_manifest(manifest, artifact_root))
        manifest["artifacts"][0]["redaction_status"] = "restricted"
        assert any("no verifiable platform capability" in item for item in tool.verify_manifest(manifest, artifact_root))
        checks += 2

        artifact.write_text("ok\n", encoding="utf-8")
        manifest["artifacts"][0].update({
            "sha256": digest, "size_bytes": len(artifact_bytes), "redaction_status": "not_required"
        })
        knowledge = {
            "schema_version": "wuyong-knowledge-proposal/v1",
            "proposal_id": "kp1",
            "material": {"is_material": True, "rationale": "stable project fact"},
            "statements": [{
                "statement": "fact",
                "classification": "verified",
                "source_links": [],
                "manifest_refs": [{"artifact_id": "a1", "sha256": digest}],
                "residual_risk": "none",
            }],
            "status": "proposal_only",
        }
        assert tool.validate_knowledge_proposal(knowledge, manifest) == []
        knowledge["material"]["is_material"] = False
        assert tool.validate_knowledge_proposal(knowledge, manifest)
        knowledge["material"]["is_material"] = True
        knowledge["statements"][0]["manifest_refs"][0]["sha256"] = "0" * 64
        assert tool.validate_knowledge_proposal(knowledge, manifest)
        checks += 3

        for template in (HERE.parent / "templates").glob("*.json"):
            json.loads(template.read_text(encoding="utf-8"))
        proposal_template = json.loads(
            (HERE.parent / "templates" / "knowledge-proposal-template.json").read_text(encoding="utf-8")
        )
        assert tool.validate_knowledge_proposal(proposal_template) == []
        for schema_name in ("knowledge-proposal.schema.json", "correction-proposal.schema.json"):
            proposal_schema = json.loads((HERE.parent / "templates" / schema_name).read_text(encoding="utf-8"))
            assert "requires_user_confirmation" not in proposal_schema.get("properties", {})
            assert "requires_user_confirmation" not in proposal_schema.get("required", [])
        checks += 6

        code, correction = run_cli(
            "propose-correction",
            "--trigger", "user_explicit_request",
            "--project-scope", "fixture-project",
            "--statement", "Keep the stable project rule.",
            "--source-reference", "artifact:a1",
        )
        assert code == 0 and correction["status"] == "PROPOSAL_READY"
        assert correction["written"] is False
        assert correction["proposal"]["status"] == "proposal_only"
        assert "requires_user_confirmation" not in correction["proposal"]
        checks += 4

        linked_root = repository_root / "linked-artifacts"
        assert make_directory_link(linked_root, artifact_root), "cannot create symlink/junction fixture"
        code, result = run_cli(
            "verify-manifest", "--manifest", str(manifest_path), "--artifact-root", str(linked_root)
        )
        assert code == 1 and result["status"] == "FAIL"
        checks += 1

    source = TOOL.read_text(encoding="utf-8")
    for forbidden in (".write_text(", ".write_bytes(", ".mkdir(", "os.replace(", ".unlink("):
        assert forbidden not in source, forbidden
    checks += 1

    print(json.dumps({"status": "PASS", "checks": checks}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
