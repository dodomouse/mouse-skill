#!/usr/bin/env python3
"""Behavior-level integration tests for development knowledge accumulation.

The scenarios below create and mutate real Git repositories.  A case is added
to the result only after its assertions and deterministic map operations have
completed; capability text is intentionally not used as execution evidence.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "wuyong-code-map/scripts"))
sys.path.insert(0, str(ROOT / "wuyong-business-map/scripts"))
sys.path.insert(0, str(ROOT / "wuyong-task-wizard/internal-runtime/scope-lock"))

from business_kb_bootstrap import bootstrap_business_kb
from business_knowledge_lifecycle import _load_state, digest, promote
from business_map_lifecycle_selftest import base_pack, seal
from business_map import compose_accumulation_status
from code_map_update import sync_development_diff
from scope_guard import evaluate_scope_lock


CASES = [
    "development-write-code-map-incremental",
    "material-candidate-promote",
    "no-material-and-dedup",
    "missing-map-partial-bootstrap",
    "static-code-review-required",
    "conditional-research-and-failure-status",
    "boundary-and-serialization",
]


def run(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, text=True, capture_output=True).stdout


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fixture() -> Path:
    temp_root = "/private/tmp" if Path("/private/tmp").is_dir() else None
    repo = Path(tempfile.mkdtemp(prefix="development-knowledge-repo-", dir=temp_root))
    for name, text in {
        "src/A.py": "def a():\n    return 1\n",
        "src/B.py": "def b():\n    return 2\n",
        "src/C.py": "def c():\n    return 3\n",
        "src/D.py": "def d():\n    return 4\n",
        "tests/test_a.py": "from src.A import a\n\ndef test_a():\n    assert a() == 1\n",
        "README.md": "fixture\n",
    }.items():
        write(repo / name, text)
    run(repo, "init", "-q")
    run(repo, "config", "user.email", "selftest@example.com")
    run(repo, "config", "user.name", "selftest")
    run(repo, "add", ".")
    run(repo, "commit", "-qm", "baseline")
    return repo


def sync(repo: Path, graph: Path | None, touched: list[str], deleted: list[str] | None = None, renamed: list[str] | None = None) -> dict:
    args = argparse.Namespace(
        repository_root=str(repo), previous_code_map_json=str(graph) if graph else None,
        touched_file=touched, deleted_file=deleted or [], renamed_file=renamed or [],
        direct_file=[], out_json=str(repo / ".code-map/code-map.json"), force=True,
    )
    result = sync_development_diff(args)
    assert result["status"] == "pass", result
    return result


def code_map_cases(cases: list[str]) -> None:
    repo = fixture()
    graph: Path | None = None
    for path in ("src/A.py", "src/B.py", "src/C.py", "src/D.py"):
        write(repo / path, (repo / path).read_text(encoding="utf-8") + "\n")
        changed = [line.split("\t", 1)[-1] for line in run(repo, "diff", "--name-status").splitlines()]
        assert path in changed
        result = sync(repo, graph, [path])
        assert result["scan_inventory"] == [path], result["scan_inventory"]
        graph = repo / ".code-map/code-map.json"
        graph_data = json.loads(graph.read_text(encoding="utf-8"))
        assert graph_data["元数据"]["full_build_completed"] is False
        assert graph_data["元数据"]["coverage_status"] == "partial"
    data = json.loads(graph.read_text(encoding="utf-8"))
    assert set(data["元数据"]["covered_files"]) == {"src/A.py", "src/B.py", "src/C.py", "src/D.py"}
    # A subset scan must not remove untouched facts.
    write(repo / "src/C.py", "def c():\n    return 33\n")
    result = sync(repo, graph, ["src/C.py"])
    assert result["plan"]["preserved_files"] == ["src/A.py", "src/B.py", "src/D.py"]
    assert result["scan_inventory"] == ["src/C.py"]
    data = json.loads(graph.read_text(encoding="utf-8"))
    assert set(data["元数据"]["covered_files"]) >= {"src/A.py", "src/B.py", "src/C.py", "src/D.py"}
    cases.append("existing-map-single-file-change")

    (repo / "src/C.py").unlink()
    result = sync(repo, graph, [], deleted=["src/C.py"])
    assert "src/C.py" in result["plan"]["removed_files"]
    assert set(result["plan"]["preserved_files"]) == {"src/A.py", "src/B.py", "src/D.py"}
    assert "src/C.py" not in json.loads(graph.read_text(encoding="utf-8"))["元数据"]["covered_files"]
    cases.append("delete-and-preserve-unscanned")

    (repo / "src/B.py").rename(repo / "src/B2.py")
    result = sync(repo, graph, [], renamed=["src/B.py:src/B2.py"])
    covered = json.loads(graph.read_text(encoding="utf-8"))["元数据"]["covered_files"]
    assert "src/B.py" not in covered and "src/B2.py" in covered
    cases.append("rename-deterministic-identity")

    # Explicit full BUILD uses the existing full scan entrypoint and changes
    # the marker only because that entrypoint actually ran.
    import project_scan_plan
    import static_graph_builder
    full_plan = project_scan_plan.build_plan(project_scan_plan.parse_args(["--project-root", str(repo)]))
    full_graph = static_graph_builder.build_graph(full_plan)
    assert full_graph["元数据"]["full_build_completed"] is True
    assert full_graph["元数据"]["coverage_mode"] == "full"
    cases.append("explicit-full-build-boundary")
    cases.append("development-write-code-map-incremental")


def business_cases(cases: list[str]) -> None:
    repo = fixture()
    boot = bootstrap_business_kb(repo, repo / ".business-map", mode="incremental_accumulation")
    assert boot["structure_initialized"] is True and boot["build_mode"] == "incremental_accumulation"
    assert boot["explicit_full_build_completed"] is False
    manifest = json.loads((repo / ".business-map/graph/graph-manifest.json").read_text(encoding="utf-8"))
    assert manifest["initialization_mode"] == "incremental_accumulation"
    cases.append("missing-map-partial-bootstrap")

    kb = repo / ".business-map"
    user = base_pack("PACK-USER-24")
    user.update({
        "origin": "user_input",
        "sources": [{"source_id": "SRC-USER-24", "title": "User statement in task", "source_scope": "internal", "usage_scope": "internal_only", "review_status": "reviewed"}],
        "claims": [{"claim_id": "C-CHANNEL-24", "claim_type": "constraint", "subject": "Device", "predicate": "maximum_channels", "object": "24", "source_ids": ["SRC-USER-24"], "review_status": "reviewed", "business_verified": True}],
        "entity_candidates": [], "relationship_candidates": [],
    })
    admitted = promote(kb, seal(user))
    assert admitted["decision_counts"]["ADMIT"] >= 1
    assert any(row["predicate"] == "maximum_channels" and row["object"] == "24" for row in _load_state(kb)["claims"])
    cases.append("material-candidate-promote")

    before = digest((kb / "graph/claim-source-map.jsonl").read_text(encoding="utf-8"))
    duplicate = base_pack("PACK-USER-24-DUP")
    duplicate.update({"origin": "user_input", "sources": user["sources"], "claims": [], "entity_candidates": [], "relationship_candidates": []})
    promote(kb, seal(duplicate))
    claims = [row for row in _load_state(kb)["claims"] if row.get("predicate") == "maximum_channels" and row.get("object") == "24"]
    assert len(claims) == 1 and digest((kb / "graph/claim-source-map.jsonl").read_text(encoding="utf-8")) == before
    cases.append("no-material-and-dedup")

    static = base_pack("PACK-STATIC-24")
    static.update({"origin": "code_map", "sources": [{"source_id": "SRC-CODE-24", "title": "MAX_CHANNELS=24", "source_type": "code_analysis", "source_scope": "internal", "usage_scope": "internal_only", "evidence_level": "static_code_evidence", "review_status": "reviewed", "fetch_status": "local_read"}], "claims": [{"claim_id": "C-STATIC-24", "claim_type": "constraint", "subject": "Device", "predicate": "maximum_voltage", "object": "24", "source_ids": ["SRC-CODE-24"], "review_status": "reviewed", "business_verified": True}], "entity_candidates": [], "relationship_candidates": []})
    static_result = promote(kb, seal(static))
    assert static_result["decision_counts"]["REVIEW_REQUIRED"] >= 1
    cases.append("static-code-review-required")


def scope_and_status_cases(cases: list[str]) -> None:
    repo = fixture()
    write(repo / "src/A.py", "def a():\n    return 9\n")
    write(repo / ".code-map/index/manifest.json", json.dumps({"schema_version": "wuyong-code-map-artifact-manifest/v1", "artifacts": [{"path": "index/manifest.json"}], "generator": "wuyong-code-map/project-scan"}))
    write(repo / ".business-map/graph/graph-manifest.json", json.dumps({"schema_version": "wuyong-business-map-graph-manifest/v2", "generator": "wuyong-business-map/knowledge-lifecycle"}))
    actual = run(repo, "diff", "--name-only").splitlines() + run(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    contract = {"repository_root": str(repo), "primary_goal": "development write", "expected_write_paths": ["src/A.py"], "knowledge_artifacts": {"mode": "development_write", "owned_files": [".code-map/index/manifest.json", ".business-map/graph/graph-manifest.json"], "code_map_manifest": ".code-map/index/manifest.json", "business_map_manifest": ".business-map/graph/graph-manifest.json"}}
    audit = evaluate_scope_lock({**contract, "actual_changed_files": actual, "claimed_changed_files": actual})
    assert audit["status"] == "in_scope" and not audit["unrelated_change_files"], audit
    assert all(row["reason"] == "generated_or_tool_output" for row in audit["change_scope_map"] if row["file"].startswith("."))
    cases.append("boundary-and-serialization")

    waived = dict(contract)
    waived["explicit_no_touch"] = [".business-map"]
    waived["knowledge_artifacts"] = dict(contract["knowledge_artifacts"], owned_files=[".code-map/index/manifest.json"], business_map_manifest="")
    waived_audit = evaluate_scope_lock({**waived, "actual_changed_files": ["src/A.py", ".code-map/index/manifest.json"], "claimed_changed_files": ["src/A.py", ".code-map/index/manifest.json"]})
    assert waived_audit["status"] == "in_scope" and ".business-map" not in waived_audit["actual_changed_files"]
    assert compose_accumulation_status("pass", "pass", "pass", "waived_by_user")["overall_status"] == "pass"
    cases.append("no-touch-waives-business-map")

    bad = dict(contract)
    bad["knowledge_artifacts"] = dict(contract["knowledge_artifacts"], owned_files=[".business-map/HACK.txt"])
    write(repo / ".business-map/HACK.txt", "manual\n")
    bad_audit = evaluate_scope_lock({**bad, "actual_changed_files": actual + [".business-map/HACK.txt"], "claimed_changed_files": actual + [".business-map/HACK.txt"]})
    assert ".business-map/HACK.txt" in bad_audit["unrelated_change_files"]
    cases.append("knowledge-artifact-provenance")

    status = compose_accumulation_status("pass", "pass", "failed", "pass")
    assert status["overall_status"] == "partial" and status["implementation_status"] == "pass"
    cases.append("conditional-research-and-failure-status")


def main() -> int:
    completed: list[str] = []
    code_map_cases(completed)
    business_cases(completed)
    scope_and_status_cases(completed)
    # The list is emitted only after all real scenarios above have completed.
    print(json.dumps({"cases": completed, "status": "passed"}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
