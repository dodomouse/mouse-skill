#!/usr/bin/env python3
"""Targeted regressions for provider-neutral external graph intake."""

from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

from unified_graph_adapter import IR


SCRIPT_DIR = Path(__file__).resolve().parent
INTAKE = SCRIPT_DIR / "external_graph_provider_intake.py"
SCHEMA = SCRIPT_DIR.parent / "templates" / "external-graph-provider-intake.schema.json"


def run_json(args: list[str], allowed_codes: set[int] = {0}) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run(
        args,
        cwd=str(SCRIPT_DIR.parent.parent),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode not in allowed_codes:
        raise AssertionError(
            f"command failed ({completed.returncode}): {' '.join(args)}\n"
            f"stdout={completed.stdout.decode('utf-8', errors='replace')}\n"
            f"stderr={completed.stderr.decode('utf-8', errors='replace')}"
        )
    value = json.loads(completed.stdout.decode("utf-8"))
    if not isinstance(value, dict):
        raise AssertionError("intake output must be an object")
    return value


def write_manifest(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def make_manifest(digest: str) -> dict[str, Any]:
    return {
        "schema_version": "wuyong-external-graph-provider-intake/v1",
        "provider": {
            "id": "sample-static-graph",
            "upstream_url": "https://github.com/example/sample-static-graph",
            "source_revision": "2c6dae32643572ee528eb9b77dbcc17f58f3a8c9",
            "artifact_digest": digest,
            "captured_at": "2026-08-22T12:00:00+08:00",
            "extractor_version": "0.1.0",
        },
        "coverage": {
            "path_scope": ["src"],
            "languages": ["python"],
            "node_types": ["function"],
            "edge_types": ["calls"],
        },
        "capabilities": [
            {"name": "calls", "status": "partial", "summary": "Static call candidates only."}
        ],
        "gaps": [
            {"id": "dynamic-dispatch", "summary": "Dynamic dispatch is not resolved.", "impact": "high"}
        ],
        "target": {"graph_id": "sample-code-map", "namespace": "sample", "base_revision": 0},
        "candidates": {
            "nodes": [
                {"canonical_key": "src/a.py:a", "type": "function", "label": "a", "source_path": "src/a.py", "locator": "src/a.py:1"},
                {"canonical_key": "src/b.py:b", "type": "function", "label": "b", "source_path": "src/b.py", "locator": "src/b.py:1"},
            ],
            "edges": [
                {
                    "canonical_key": "a-calls-b",
                    "type": "calls",
                    "source_key": "src/a.py:a",
                    "target_key": "src/b.py:b",
                    "source_path": "src/a.py",
                    "locator": "src/a.py:2",
                }
            ],
        },
    }


def assert_candidate_only(result: dict[str, Any]) -> None:
    if result.get("status") != "pass":
        raise AssertionError(f"valid intake failed: {result}")
    if result.get("candidate_status") != "unverified" or result.get("review_blocking_allowed") is not False:
        raise AssertionError(f"intake must remain non-blocking unverified candidate: {result}")
    if result.get("upstream_executed") is not False or result.get("upstream_vendored") is not False:
        raise AssertionError(f"intake must not execute or vendor provider: {result}")
    changeset = result.get("graph_changeset") or {}
    if changeset.get("new_revision") != changeset.get("base_revision", -1) + 1:
        raise AssertionError(f"changeset revision is invalid: {changeset}")
    facts = list(changeset.get("add_nodes", [])) + list(changeset.get("add_edges", []))
    if not facts:
        raise AssertionError("selftest changeset must contain candidate facts")
    for fact in facts:
        if fact.get("verification_status") != "unverified":
            raise AssertionError(f"provider fact was not downgraded: {fact}")
        if fact.get("confidence") != "low" or fact.get("freshness") != "unknown":
            raise AssertionError(f"provider fact confidence/freshness is unsafe: {fact}")
        properties = fact.get("properties") or {}
        if properties.get("candidate_only") is not True or properties.get("review_blocking_allowed") is not False:
            raise AssertionError(f"provider fact lacks candidate safety markers: {fact}")


def main() -> int:
    problems: list[str] = []
    try:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        if schema.get("properties", {}).get("schema_version", {}).get("const") != "wuyong-external-graph-provider-intake/v1":
            raise AssertionError("provider intake schema version drifted")
        with tempfile.TemporaryDirectory(prefix="external-graph-provider-intake-") as tmp:
            root = Path(tmp)
            sentinel = root / "provider-executed"
            artifact = root / "provider-output.bin"
            artifact.write_bytes(f"#!/bin/sh\ntouch '{sentinel}'\n".encode("utf-8"))
            artifact.chmod(0o755)
            digest = "sha256:" + hashlib.sha256(artifact.read_bytes()).hexdigest()
            manifest = make_manifest(digest)
            manifest_path = root / "manifest.json"
            write_manifest(manifest_path, manifest)

            first = run_json([sys.executable, str(INTAKE), "--manifest", str(manifest_path), "--artifact", str(artifact)])
            second = run_json([sys.executable, str(INTAKE), "--manifest", str(manifest_path), "--artifact", str(artifact)])
            assert_candidate_only(first)
            if first != second:
                raise AssertionError("same pinned manifest/artifact must yield deterministic output")
            if sentinel.exists():
                raise AssertionError("provider artifact was executed")
            empty_graph = IR.GraphDocument("sample-code-map", "sample", "code")
            first_applied = IR.apply_changeset(empty_graph, first["graph_changeset"]).graph
            if first.get("changeset_semantics") != "initial_add" or first.get("base_graph_digest") != "":
                raise AssertionError("revision-zero intake did not declare initial-add semantics")
            base_graph_path = root / "base-graph.json"
            base_graph_path.write_text(json.dumps(first_applied.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

            reordered_manifest = copy.deepcopy(manifest)
            reordered_manifest["candidates"]["nodes"].reverse()
            reordered_path = root / "manifest-reordered.json"
            write_manifest(reordered_path, reordered_manifest)
            reordered = run_json([sys.executable, str(INTAKE), "--manifest", str(reordered_path), "--artifact", str(artifact)])
            if reordered != first:
                raise AssertionError("canonical manifest/candidate hashing must ignore input array order")

            changed_candidates = copy.deepcopy(manifest)
            changed_candidates["candidates"]["nodes"][0]["label"] = "a changed"
            changed_candidates["target"]["base_revision"] = 1
            changed_candidates_path = root / "manifest-changed-candidates.json"
            write_manifest(changed_candidates_path, changed_candidates)
            changed = run_json([sys.executable, str(INTAKE), "--manifest", str(changed_candidates_path), "--artifact", str(artifact), "--base-graph", str(base_graph_path)])
            if changed.get("artifact_digest") != first.get("artifact_digest") or changed.get("source_revision") != first.get("source_revision"):
                raise AssertionError("candidate identity regression did not preserve the same pinned artifact/revision")
            if changed.get("candidate_digest") == first.get("candidate_digest") or changed.get("manifest_digest") == first.get("manifest_digest"):
                raise AssertionError("different normalized candidates must change manifest/candidate digests")
            first_changeset = first.get("graph_changeset") or {}
            changed_changeset = changed.get("graph_changeset") or {}
            first_evidence = (first_changeset.get("add_evidence") or [{}])[0]
            changed_evidence = (changed_changeset.get("add_evidence") or [{}])[0]
            if changed_evidence.get("id") == first_evidence.get("id"):
                raise AssertionError("different candidates with the same artifact/revision must change evidence observation identity")
            if changed_changeset.get("changeset_id") == first_changeset.get("changeset_id"):
                raise AssertionError("different candidates with the same artifact/revision must change changeset identity")
            if changed.get("changeset_semantics") != "delta_against_base_graph" or changed.get("base_graph_digest") != IR.graph_digest(first_applied):
                raise AssertionError("second provider snapshot is not bound to its exact base graph")
            if changed_changeset.get("add_nodes") or changed_changeset.get("add_edges"):
                raise AssertionError("existing provider facts must be updates, not conflicting add operations")
            if len(changed_changeset.get("update_nodes", [])) != 2 or len(changed_changeset.get("update_edges", [])) != 1:
                raise AssertionError("provider delta did not classify existing candidate facts as updates")
            second_applied = IR.apply_changeset(first_applied, changed_changeset).graph
            changed_node = next(item for item in second_applied.nodes if item.properties.get("canonical_key") == "src/a.py:a")
            if changed_node.label != "a changed" or second_applied.revision != 2:
                raise AssertionError("provider delta was not applicable to the declared previous revision")

            changed_extractor = copy.deepcopy(manifest)
            changed_extractor["provider"]["extractor_version"] = "0.1.1"
            changed_extractor["target"]["base_revision"] = 1
            changed_extractor_path = root / "manifest-changed-extractor.json"
            write_manifest(changed_extractor_path, changed_extractor)
            extractor_result = run_json([sys.executable, str(INTAKE), "--manifest", str(changed_extractor_path), "--artifact", str(artifact), "--base-graph", str(base_graph_path)])
            extractor_changeset = extractor_result.get("graph_changeset") or {}
            extractor_evidence = (extractor_changeset.get("add_evidence") or [{}])[0]
            if extractor_result.get("candidate_digest") != first.get("candidate_digest"):
                raise AssertionError("provider extractor version must not rewrite candidate content digest")
            if extractor_evidence.get("id") == first_evidence.get("id") or extractor_changeset.get("changeset_id") == first_changeset.get("changeset_id"):
                raise AssertionError("provider extractor_version must bind evidence and changeset identity")
            if extractor_evidence.get("extractor_version") != "intake-v1/provider:0.1.1":
                raise AssertionError("evidence must expose the provider-bound extractor identity")

            missing_base = copy.deepcopy(manifest)
            missing_base["target"]["base_revision"] = 1
            missing_base_path = root / "manifest-missing-base.json"
            write_manifest(missing_base_path, missing_base)
            missing_base_result = run_json(
                [sys.executable, str(INTAKE), "--manifest", str(missing_base_path), "--artifact", str(artifact)],
                allowed_codes={1},
            )
            if "requires --base-graph" not in json.dumps(missing_base_result, ensure_ascii=False):
                raise AssertionError("non-zero provider revision without a base graph did not fail closed")

            negative_cases: list[tuple[str, dict[str, Any], str]] = []
            bad_digest = copy.deepcopy(manifest)
            bad_digest["provider"]["artifact_digest"] = "sha256:" + "0" * 64
            negative_cases.append(("digest", bad_digest, "digest mismatch"))
            bad_revision = copy.deepcopy(manifest)
            bad_revision["provider"]["source_revision"] = "main"
            negative_cases.append(("revision", bad_revision, "fixed 40- or 64-hex revision"))
            bad_coverage = copy.deepcopy(manifest)
            bad_coverage["coverage"]["edge_types"] = []
            negative_cases.append(("coverage", bad_coverage, "outside declared coverage"))
            bad_endpoint = copy.deepcopy(manifest)
            bad_endpoint["candidates"]["edges"][0]["target_key"] = "missing"
            negative_cases.append(("endpoint", bad_endpoint, "endpoints must be declared"))
            provider_claim = copy.deepcopy(manifest)
            provider_claim["candidates"]["nodes"][0]["verification_status"] = "verified"
            negative_cases.append(("provider-verified-claim", provider_claim, "unknown fields"))
            for name, candidate, expected in negative_cases:
                candidate_path = root / f"{name}.json"
                write_manifest(candidate_path, candidate)
                result = run_json(
                    [sys.executable, str(INTAKE), "--manifest", str(candidate_path), "--artifact", str(artifact)],
                    allowed_codes={1},
                )
                if result.get("status") != "failed" or expected not in json.dumps(result, ensure_ascii=False):
                    raise AssertionError(f"{name} negative case did not fail safely: {result}")
                if result.get("upstream_executed") is not False or result.get("graph_changeset") is not None:
                    raise AssertionError(f"{name} negative case leaked unsafe output: {result}")
    except (AssertionError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        problems.append(str(exc))
    result = {"status": "PASS" if not problems else "FAIL", "problems": problems}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
