#!/usr/bin/env python3
"""Behavior-level integration tests for development knowledge accumulation.

The scenarios below create and mutate real Git repositories.  A case is added
to the result only after its assertions and deterministic map operations have
completed; capability text is intentionally not used as execution evidence.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "wuyong-code-map/scripts"))
sys.path.insert(0, str(ROOT / "wuyong-business-map/scripts"))
sys.path.insert(0, str(ROOT / "wuyong-task-wizard/internal-runtime/scope-lock"))

from business_context_projection import check as check_context
from business_kb_bootstrap import bootstrap_business_kb, mark_explicit_full_build
from business_knowledge_lifecycle import LifecycleError, _admission_writer_lock, _load_state, digest, promote
from business_map_lifecycle_selftest import base_pack, seal
from business_map import compose_accumulation_status, finalize_explicit_build_if_successful, project, validate
from code_map import K_EDGES, K_EVIDENCE, K_NODES, validate_map
from code_map_update import sync_development_diff
from scope_guard import ScopeGuardError, create_session, evaluate_scope_lock, register_active_writes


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


def assert_valid_unique_graph(graph: dict) -> None:
    checked = validate_map(graph)
    assert checked["status"] == "pass", checked
    for key in (K_EVIDENCE, K_NODES, K_EDGES):
        ids = [str(item["编号"]) for item in graph[key]]
        assert len(ids) == len(set(ids)), (key, ids)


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
        assert_valid_unique_graph(graph_data)
        assert graph_data["元数据"]["full_build_completed"] is False
        assert graph_data["元数据"]["coverage_status"] == "partial"
    data = json.loads(graph.read_text(encoding="utf-8"))
    assert set(data["元数据"]["covered_files"]) == {"src/A.py", "src/B.py", "src/C.py", "src/D.py"}
    # Repeated same-file accumulation must replace canonical IDs, not append
    # duplicate repository/file/evidence/edge records.
    write(repo / "src/A.py", "def a():\n    return 11\n")
    sync(repo, graph, ["src/A.py"])
    data = json.loads(graph.read_text(encoding="utf-8"))
    assert_valid_unique_graph(data)
    assert set(data["元数据"]["covered_files"]) == {"src/A.py", "src/B.py", "src/C.py", "src/D.py"}
    cases.append("multi-task-and-repeat-id-uniqueness")
    # A subset scan must not remove untouched facts.
    write(repo / "src/C.py", "def c():\n    return 33\n")
    result = sync(repo, graph, ["src/C.py"])
    assert result["plan"]["preserved_files"] == ["src/A.py", "src/B.py", "src/D.py"]
    assert result["scan_inventory"] == ["src/C.py"]
    data = json.loads(graph.read_text(encoding="utf-8"))
    assert_valid_unique_graph(data)
    assert set(data["元数据"]["covered_files"]) >= {"src/A.py", "src/B.py", "src/C.py", "src/D.py"}
    cases.append("existing-map-single-file-change")

    (repo / "src/C.py").unlink()
    result = sync(repo, graph, [], deleted=["src/C.py"])
    assert "src/C.py" in result["plan"]["removed_files"]
    assert set(result["plan"]["preserved_files"]) == {"src/A.py", "src/B.py", "src/D.py"}
    deleted_graph = json.loads(graph.read_text(encoding="utf-8"))
    assert_valid_unique_graph(deleted_graph)
    assert "src/C.py" not in deleted_graph["元数据"]["covered_files"]
    assert "src/C.py" not in json.dumps({key: deleted_graph[key] for key in (K_EVIDENCE, K_NODES, K_EDGES)}, ensure_ascii=False)
    cases.append("delete-and-preserve-unscanned")

    (repo / "src/B.py").rename(repo / "src/B2.py")
    result = sync(repo, graph, [], renamed=["src/B.py:src/B2.py"])
    renamed_graph = json.loads(graph.read_text(encoding="utf-8"))
    assert_valid_unique_graph(renamed_graph)
    covered = renamed_graph["元数据"]["covered_files"]
    assert "src/B.py" not in covered and "src/B2.py" in covered
    assert "src/B.py" not in json.dumps({key: renamed_graph[key] for key in (K_EVIDENCE, K_NODES, K_EDGES)}, ensure_ascii=False)
    cases.append("rename-deterministic-identity")

    # Explicit full BUILD uses the existing full scan entrypoint and changes
    # the marker only because that entrypoint actually ran.
    import project_scan_plan
    import static_graph_builder
    full_plan = project_scan_plan.build_plan(project_scan_plan.parse_args(["--project-root", str(repo)]))
    full_graph = static_graph_builder.build_graph(full_plan)
    assert full_graph["元数据"]["full_build_completed"] is True
    assert full_graph["元数据"]["coverage_mode"] == "full"
    full_path = repo / ".code-map/full-code-map.json"
    write(full_path, json.dumps(full_graph, ensure_ascii=False))
    write(repo / "src/A.py", "def a():\n    return 111\n")
    full_then_incremental = sync(repo, full_path, ["src/A.py"])["updated_graph"]
    assert_valid_unique_graph(full_then_incremental)
    assert full_then_incremental["元数据"]["full_build_completed"] is True
    assert full_then_incremental["元数据"]["coverage_status"] == "full"
    cases.append("explicit-full-build-boundary")

    for key, label in ((K_EVIDENCE, "evidence"), (K_NODES, "node"), (K_EDGES, "edge")):
        invalid = deepcopy(full_then_incremental)
        invalid[key].append(deepcopy(invalid[key][0]))
        rejected = validate_map(invalid)
        assert rejected["status"] == "fail"
        assert any(f"duplicate {label} id:" in problem for problem in rejected["problems"]), rejected
    cases.append("duplicate-id-validator-rejects")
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

    build_repo = fixture()
    build_boot = bootstrap_business_kb(build_repo, build_repo / ".business-map", mode="explicit_build")
    build_kb = build_repo / ".business-map"
    build_admission = promote(build_kb, base_pack("PACK-EXPLICIT-BUILD"))
    build_projection = project(build_kb)
    build_validation = validate(build_kb)
    assert build_admission["execution_status"] == "passed"
    assert build_projection["status"] == "passed"
    assert build_validation["status"] in {"passed", "partial"}
    assert finalize_explicit_build_if_successful(
        build_kb, build_boot, build_admission, build_projection, build_validation
    )
    completed_manifest = json.loads((build_kb / "graph/graph-manifest.json").read_text(encoding="utf-8"))
    assert completed_manifest["explicit_full_build_completed"] is True
    assert check_context(build_kb)["status"] == "passed"
    repeated_boot = bootstrap_business_kb(build_repo, build_kb, mode="incremental_accumulation")
    assert repeated_boot["explicit_full_build_completed"] is True
    assert repeated_boot["initialization_mode"] == "explicit_build"
    cases.append("explicit-build-finalizes-after-project-validate")

    failed_repo = fixture()
    failed_boot = bootstrap_business_kb(failed_repo, failed_repo / ".business-map", mode="explicit_build")
    failed_kb = failed_repo / ".business-map"
    failed_admission = promote(failed_kb, base_pack("PACK-VALIDATE-FAIL"))
    failed_projection = project(failed_kb)
    write(failed_kb / "projections/CONTEXT.md", "manual drift\n")
    failed_validation = validate(failed_kb)
    assert failed_admission["execution_status"] == "passed" and failed_projection["status"] == "passed"
    assert failed_validation["status"] == "failed"
    assert not finalize_explicit_build_if_successful(
        failed_kb, failed_boot, failed_admission, failed_projection, failed_validation
    )
    assert json.loads((failed_kb / "graph/graph-manifest.json").read_text(encoding="utf-8"))["explicit_full_build_completed"] is False
    cases.append("validation-failure-does-not-finalize-build")

    project_fail_repo = fixture()
    project_fail_boot = bootstrap_business_kb(project_fail_repo, project_fail_repo / ".business-map", mode="explicit_build")
    project_fail_kb = project_fail_repo / ".business-map"
    project_fail_admission = promote(project_fail_kb, base_pack("PACK-PROJECT-FAIL"))
    write(project_fail_kb / "projections/knowledge-pages/manifest.json", '{"schema_version":"invalid","owner":"unknown","pages":[]}\n')
    try:
        project(project_fail_kb)
    except LifecycleError:
        project_failure = {"status": "failed"}
    else:
        raise AssertionError("invalid page manifest did not fail PROJECT")
    assert not finalize_explicit_build_if_successful(
        project_fail_kb,
        project_fail_boot,
        project_fail_admission,
        project_failure,
        {"status": "failed"},
    )
    assert json.loads((project_fail_kb / "graph/graph-manifest.json").read_text(encoding="utf-8"))["explicit_full_build_completed"] is False
    cases.append("project-failure-does-not-finalize-build")

    lock_state = _load_state(build_kb)
    with _admission_writer_lock(lock_state, "LOCK-HOLDER", operation="SELFTEST"):
        try:
            mark_explicit_full_build(build_kb)
        except LifecycleError as exc:
            assert "writer" in str(exc).casefold() or "lock" in str(exc).casefold()
        else:
            raise AssertionError("BUILD finalize bypassed the canonical writer lock")
    cases.append("build-finalize-writer-lock-serialized")


def scope_and_status_cases(cases: list[str]) -> None:
    repo = fixture()
    write(repo / "src/A.py", "def a():\n    return 9\n")
    sync(repo, None, ["src/A.py"])
    business_boot = bootstrap_business_kb(repo, repo / ".business-map", mode="incremental_accumulation")
    business_kb = Path(str(business_boot["target_kb_root"]))
    promote(business_kb, base_pack("PACK-SCOPE-REAL"))
    assert project(business_kb)["status"] == "passed"
    actual = run(repo, "diff", "--name-only").splitlines() + run(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    map_files = sorted(path for path in actual if path.startswith((".code-map/", ".business-map/")))
    contract = {"repository_root": str(repo), "primary_goal": "development write", "expected_write_paths": ["src/A.py"], "knowledge_artifacts": {"mode": "development_write", "owned_files": map_files, "code_map_manifest": ".code-map/index/manifest.json", "business_map_manifest": ".business-map/graph/graph-manifest.json"}}
    audit = evaluate_scope_lock({**contract, "actual_changed_files": actual, "claimed_changed_files": actual})
    assert audit["status"] == "in_scope" and not audit["unrelated_change_files"], audit
    assert all(row["reason"] == "generated_or_tool_output" for row in audit["change_scope_map"] if row["file"].startswith((".code-map/", ".business-map/")))
    cases.append("real-map-scope-ownership")

    code_map_path = repo / ".code-map/code-map.json"
    write(code_map_path, code_map_path.read_text(encoding="utf-8") + "\n")
    tampered = evaluate_scope_lock({**contract, "actual_changed_files": [".code-map/code-map.json"], "claimed_changed_files": [".code-map/code-map.json"]})
    assert tampered["unrelated_change_files"] == [".code-map/code-map.json"]
    cases.append("tampered-code-map-ownership-rejected")

    write(repo / ".business-map/graph/HACK.txt", "manual\n")
    hack_contract = deepcopy(contract)
    hack_contract["knowledge_artifacts"]["owned_files"] = [".business-map/graph/HACK.txt"]
    hacked = evaluate_scope_lock({**hack_contract, "actual_changed_files": [".business-map/graph/HACK.txt"], "claimed_changed_files": [".business-map/graph/HACK.txt"]})
    assert hacked["unrelated_change_files"] == [".business-map/graph/HACK.txt"]
    cases.append("business-map-noncanonical-path-rejected")

    code_manifest_path = repo / ".code-map/index/manifest.json"
    code_manifest = json.loads(code_manifest_path.read_text(encoding="utf-8"))
    code_manifest["generator"] = "wuyong-code-map/unknown"
    write(code_manifest_path, json.dumps(code_manifest))
    unknown_code = evaluate_scope_lock({**contract, "actual_changed_files": [".code-map/index/manifest.json"], "claimed_changed_files": [".code-map/index/manifest.json"]})
    assert unknown_code["unrelated_change_files"] == [".code-map/index/manifest.json"]

    business_manifest_path = repo / ".business-map/graph/graph-manifest.json"
    business_manifest = json.loads(business_manifest_path.read_text(encoding="utf-8"))
    business_manifest["generator"] = "wuyong-business-map/unknown"
    write(business_manifest_path, json.dumps(business_manifest))
    unknown_business = evaluate_scope_lock({**contract, "actual_changed_files": [".business-map/graph/graph-manifest.json"], "claimed_changed_files": [".business-map/graph/graph-manifest.json"]})
    assert unknown_business["unrelated_change_files"] == [".business-map/graph/graph-manifest.json"]
    cases.append("unknown-map-generators-rejected")

    outside = deepcopy(contract)
    outside["knowledge_artifacts"]["owned_files"] = ["src/A.py"]
    try:
        evaluate_scope_lock({**outside, "actual_changed_files": ["src/A.py"]})
    except ScopeGuardError:
        pass
    else:
        raise AssertionError("owned_files self-authorized a path outside canonical map roots")
    cases.append("owned-files-is-candidate-not-authority")

    readonly_repo = fixture()
    readonly_before = run(readonly_repo, "status", "--short")
    readonly_status = compose_accumulation_status("pass", "pass", "waived_by_user", "waived_by_user")
    assert readonly_status["overall_status"] == "pass"
    assert run(readonly_repo, "status", "--short") == readonly_before
    assert not (readonly_repo / ".code-map").exists() and not (readonly_repo / ".business-map").exists()
    cases.append("readonly-waives-both-maps")

    no_code_repo = fixture()
    bootstrap_business_kb(no_code_repo, no_code_repo / ".business-map", mode="incremental_accumulation")
    assert not (no_code_repo / ".code-map").exists() and (no_code_repo / ".business-map").is_dir()
    assert compose_accumulation_status("pass", "pass", "waived_by_user", "pass")["overall_status"] == "pass"
    cases.append("no-touch-waives-code-map")

    no_business_repo = fixture()
    write(no_business_repo / "src/A.py", "def a():\n    return 10\n")
    sync(no_business_repo, None, ["src/A.py"])
    assert (no_business_repo / ".code-map").is_dir() and not (no_business_repo / ".business-map").exists()
    assert compose_accumulation_status("pass", "pass", "pass", "waived_by_user")["overall_status"] == "pass"
    cases.append("no-touch-waives-business-map")

    writer_repo = fixture()
    session_root = Path(tempfile.mkdtemp(prefix="development-map-writers-", dir="/private/tmp"))
    writer_contract = {"primary_goal": "serialize map writers", "expected_write_paths": [".code-map/code-map.json"]}
    main_session = create_session(writer_repo, writer_contract, session_root=session_root)
    worker_session = create_session(writer_repo, writer_contract, session_root=session_root)
    main_write = register_active_writes(main_session["scope_session_id"], {"write_paths": [".code-map/code-map.json"], "owner_identity": "main-task"}, session_root=session_root)
    worker_write = register_active_writes(worker_session["scope_session_id"], {"write_paths": [".code-map/code-map.json"], "owner_identity": "worker-1"}, session_root=session_root)
    assert main_write["status"] == "write_set_registered"
    assert worker_write["status"] == "path_conflict" and worker_write["action"] == "serialize"
    cases.append("concurrent-map-writer-serialized")

    # AZ is emitted only after no_touch, readonly and real writer conflict all pass.
    cases.append("boundary-and-serialization")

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
