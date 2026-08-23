#!/usr/bin/env python3
"""Selftest draft for code-map graph review/update/diff/freshness helpers."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PROJECT_SCAN_PLAN = ROOT / "wuyong-code-map" / "scripts" / "project_scan_plan.py"
STATIC_GRAPH_BUILDER = ROOT / "wuyong-code-map" / "scripts" / "static_graph_builder.py"
CODE_MAP = ROOT / "wuyong-code-map" / "scripts" / "code_map.py"
CODE_MAP_UPDATE = ROOT / "wuyong-code-map" / "scripts" / "code_map_update.py"
CODE_MAP_FRESHNESS_GATE = ROOT / "wuyong-code-map" / "scripts" / "code_map_freshness_gate.py"
DIFF_OVERLAY = ROOT / "wuyong-code-map" / "scripts" / "diff_overlay.py"
GRAPH_REVIEW = ROOT / "wuyong-code-map" / "scripts" / "graph_review.py"
SYNTHETIC_PROJECT = ROOT / "wuyong-code-map" / "selftests" / "fixtures" / "synthetic-project"


def run_cmd(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(args, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def run_json(args: list[str]) -> dict[str, Any]:
    completed = run_cmd(args)
    stdout = decode(completed.stdout)
    stderr = decode(completed.stderr)
    if completed.returncode != 0:
        raise AssertionError(f"command failed ({completed.returncode}): {' '.join(args)}\nstdout={stdout}\nstderr={stderr}")
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON output: {' '.join(args)}\nstdout={stdout}") from exc
    if not isinstance(data, dict):
        raise AssertionError(f"JSON output must be object: {' '.join(args)}")
    return data


def write_auth(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                '项目: "synthetic-project"',
                f'项目根目录: "{SYNTHETIC_PROJECT.as_posix()}"',
                '授权级别: "read_only_authorized"',
                "允许读取路径:",
                f"  - {SYNTHETIC_PROJECT.as_posix()}",
                "禁止触碰路径: []",
                "排除路径:",
                "  - node_modules",
                "  - dist",
                "  - build",
                "  - target",
                "  - .git",
                "  - .venv",
                "  - __pycache__",
                "允许写入代码地图: false",
                '代码地图输出目录: ".code-map"',
                '证据输出目录: ""',
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def assert_all_overlay_candidates_unverified(overlay: dict[str, Any]) -> None:
    candidates = overlay.get("overlay_candidates", [])
    assert_true(bool(candidates), "diff overlay should produce at least one candidate")
    for item in candidates:
        assert_true(item.get("candidate_only") is True, f"overlay candidate must be candidate_only: {item}")
        assert_true(item.get("confidence") == "未验证", f"overlay candidate must remain 未验证: {item}")
        assert_true(item.get("review_blocking_allowed") is False, f"overlay candidate cannot allow blocking review: {item}")
        assert_true(bool(item.get("evidence_id")), f"overlay candidate must include evidence_id: {item}")


def write_ai_update(path: Path) -> None:
    update = {
        "证据": [
            {
                "编号": "证据:ai-update:billing",
                "类型": "AI 推断",
                "来源": "selftest synthetic AI-only update",
                "摘要": "AI-only guessed external billing call candidate.",
            }
        ],
        "节点": [
            {
                "编号": "外部系统:Billing",
                "类型": "外部系统",
                "名称": "Billing",
                "路径或定位符": "synthetic://billing",
                "属性": {"source": "ai-only"},
                "置信度": "已验证",
                "证据编号": "证据:ai-update:billing",
            }
        ],
        "边": [
            {
                "编号": "边:JobExecutionService.execute->Billing",
                "起点节点": "服务方法:JobExecutionService.execute",
                "终点节点": "外部系统:Billing",
                "类型": "调用外部系统",
                "属性": {"source": "ai-only"},
                "置信度": "已验证",
                "证据编号": "证据:ai-update:billing",
            }
        ],
    }
    path.write_text(json.dumps(update, ensure_ascii=False, indent=2), encoding="utf-8")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def write_dependency_project(root: Path, *, changed_target: bool) -> tuple[Path, dict[str, Any]]:
    source_root = root / "src"
    source_root.mkdir(parents=True)
    source_values = {
        "src/a.py": "from .b import target\n\ndef caller_a():\n    return target()\n",
        "src/b.py": "def target():\n    return 'new'\n",
        "src/c.py": "from .b import target\n\ndef caller_c():\n    return target()\n",
    }
    for relative, content in source_values.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    prior_b = "def target():\n    return 'old'\n" if changed_target else source_values["src/b.py"]
    fingerprints = {
        "src/a.py": sha256_text(source_values["src/a.py"]),
        "src/b.py": sha256_text(prior_b),
        "src/c.py": sha256_text(source_values["src/c.py"]),
    }
    evidence = [
        {"编号": f"证据:{name}", "类型": "selftest", "来源": path, "摘要": "reverse dependency fixture"}
        for name, path in (("a", "src/a.py"), ("b", "src/b.py"), ("c", "src/c.py"))
    ]
    nodes = [
        {
            "编号": f"文件:{path}",
            "类型": "文件",
            "名称": path,
            "路径或定位符": path,
            "置信度": "未验证",
            "证据编号": f"证据:{name}",
        }
        for name, path in (("a", "src/a.py"), ("b", "src/b.py"), ("c", "src/c.py"))
    ]
    edges = [
        {
            "编号": f"边:{name}->b:imports",
            "起点节点": f"文件:src/{name}.py",
            "终点节点": "文件:src/b.py",
            "类型": "imports",
            "置信度": "未验证",
            "证据编号": f"证据:{name}",
        }
        for name in ("a", "c")
    ]
    graph = {
        "元数据": {
            "schema_version": "wuyong-code-map.v0.5",
            "file_fingerprints": fingerprints,
            "coverage_mode": "full",
            "coverage_status": "full",
            "full_build_completed": True,
        },
        "说明": "reverse dependency selftest",
        "证据": evidence,
        "节点": nodes,
        "边": edges,
    }
    graph_path = root / "previous-code-map.json"
    graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    return graph_path, graph


def assert_reverse_dependency_and_deletion_receipts(tmp_path: Path) -> None:
    closure_root = tmp_path / "closure-project"
    closure_graph_path, _closure_graph = write_dependency_project(closure_root, changed_target=True)
    closure_output = closure_root / ".code-map" / "code-map.json"
    closure = run_json(
        [
            sys.executable,
            str(CODE_MAP_UPDATE),
            "--development-diff",
            "--repository-root",
            str(closure_root),
            "--previous-code-map-json",
            str(closure_graph_path),
            "--touched-file",
            "src/b.py",
            "--closure-max-files",
            "1",
            "--out-json",
            str(closure_output),
            "--force",
            "--format",
            "json",
        ]
    )
    plan = closure.get("plan", {})
    assert_true(plan.get("seed_files") == ["src/b.py"], f"changed target must be the seed: {plan}")
    assert_true(plan.get("closure_files") == ["src/a.py"], f"depth-one reverse closure must be stable/bounded: {plan}")
    assert_true(plan.get("reparse_files") == ["src/a.py", "src/b.py"], f"reparse set must include seed and closure: {plan}")
    assert_true(plan.get("closure_depth") == 1, f"reverse closure depth must be fixed at one: {plan}")
    assert_true(plan.get("closure_truncated") is True and plan.get("closure_total") == 2, f"bounded closure must report truncation honestly: {plan}")
    assert_true(plan.get("closure_edge_ids") == ["边:a->b:imports"], f"closure edges must be limited to selected closure files: {plan}")
    assert_true(plan.get("closure_edge_total") == 1 and plan.get("closure_edge_limit") == 1, f"closure edge evidence must be independently bounded: {plan}")
    assert_true(plan.get("closure_status") == "partial", f"truncated closure must be partial: {plan}")
    assert_true(any(item.get("code") == "closure_file_limit_reached" for item in plan.get("blind_spots", [])), f"truncated closure must explain its blind spot: {plan}")
    assert_true(closure.get("graph_mutated") is True and closure.get("manifest_mutated") is True, f"changed seed must update graph and manifest: {closure}")

    not_indexed_root = tmp_path / "not-indexed-project"
    not_indexed_graph_path, not_indexed_graph = write_dependency_project(not_indexed_root, changed_target=True)
    not_indexed_graph["元数据"].pop("file_fingerprints")
    not_indexed_graph_path.write_text(json.dumps(not_indexed_graph, ensure_ascii=False, indent=2), encoding="utf-8")
    not_indexed = run_json(
        [
            sys.executable,
            str(CODE_MAP_UPDATE),
            "--development-diff",
            "--repository-root",
            str(not_indexed_root),
            "--previous-code-map-json",
            str(not_indexed_graph_path),
            "--touched-file",
            "src/b.py",
            "--out-json",
            str(not_indexed_root / ".code-map" / "code-map.json"),
            "--force",
            "--format",
            "json",
        ]
    )
    not_indexed_plan = not_indexed.get("plan", {})
    assert_true(not_indexed_plan.get("closure_status") == "not_indexed", f"missing fingerprints cannot be an honest zero: {not_indexed_plan}")
    assert_true(any(item.get("code") == "file_fingerprints_missing" for item in not_indexed_plan.get("blind_spots", [])), f"missing fingerprint blind spot was not reported: {not_indexed_plan}")

    partial_root = tmp_path / "partial-edge-project"
    partial_graph_path, partial_graph = write_dependency_project(partial_root, changed_target=True)
    partial_graph["元数据"].update(coverage_mode="incremental", coverage_status="partial", full_build_completed=False)
    partial_graph["边"] = []
    partial_graph_path.write_text(json.dumps(partial_graph, ensure_ascii=False, indent=2), encoding="utf-8")
    partial = run_json(
        [
            sys.executable,
            str(CODE_MAP_UPDATE),
            "--development-diff",
            "--repository-root",
            str(partial_root),
            "--previous-code-map-json",
            str(partial_graph_path),
            "--touched-file",
            "src/b.py",
            "--out-json",
            str(partial_root / ".code-map" / "code-map.json"),
            "--force",
            "--format",
            "json",
        ]
    )
    partial_plan = partial.get("plan", {})
    assert_true(partial_plan.get("closure_files") == [], f"partial no-edge fixture should have no known closure: {partial_plan}")
    assert_true(partial_plan.get("closure_status") == "partial", f"partial graph without dependency edges cannot claim complete closure: {partial_plan}")
    assert_true(any(item.get("code") == "dependency_edge_coverage_partial" for item in partial_plan.get("blind_spots", [])), f"partial dependency coverage blind spot missing: {partial_plan}")

    missing_fingerprint_delete_root = tmp_path / "missing-fingerprint-delete-project"
    missing_fingerprint_graph_path, missing_fingerprint_graph = write_dependency_project(missing_fingerprint_delete_root, changed_target=False)
    missing_fingerprint_graph["元数据"].pop("file_fingerprints")
    missing_fingerprint_graph_path.write_text(json.dumps(missing_fingerprint_graph, ensure_ascii=False, indent=2), encoding="utf-8")
    (missing_fingerprint_delete_root / "src" / "b.py").unlink()
    missing_fingerprint_delete = run_json(
        [
            sys.executable,
            str(CODE_MAP_UPDATE),
            "--development-diff",
            "--repository-root",
            str(missing_fingerprint_delete_root),
            "--previous-code-map-json",
            str(missing_fingerprint_graph_path),
            "--deleted-file",
            "src/b.py",
            "--out-json",
            str(missing_fingerprint_delete_root / ".code-map" / "code-map.json"),
            "--force",
            "--format",
            "json",
        ]
    )
    missing_delete_plan = missing_fingerprint_delete.get("plan", {})
    assert_true(missing_fingerprint_delete.get("no_op") is False, f"authoritative deletion cannot become no-op without fingerprints: {missing_fingerprint_delete}")
    assert_true(missing_delete_plan.get("seed_files") == ["src/b.py"], f"deleted path must remain a seed without fingerprints: {missing_delete_plan}")
    assert_true(missing_delete_plan.get("closure_status") == "not_indexed", f"missing deletion index must be explicit: {missing_delete_plan}")
    missing_delete_receipt = missing_fingerprint_delete.get("removal_receipt", {})
    assert_true(missing_delete_receipt.get("removed_node_ids") == ["文件:src/b.py"], f"path-owned legacy node was not removed without fingerprints: {missing_delete_receipt}")
    assert_true(missing_delete_receipt.get("removed_edge_ids") == ["边:a->b:imports", "边:c->b:imports"], f"incident legacy edges were not removed without fingerprints: {missing_delete_receipt}")

    deletion_root = tmp_path / "deletion-project"
    deletion_graph_path, _deletion_graph = write_dependency_project(deletion_root, changed_target=False)
    (deletion_root / "src" / "b.py").unlink()
    deletion_output = deletion_root / ".code-map" / "code-map.json"
    deletion = run_json(
        [
            sys.executable,
            str(CODE_MAP_UPDATE),
            "--development-diff",
            "--repository-root",
            str(deletion_root),
            "--previous-code-map-json",
            str(deletion_graph_path),
            "--deleted-file",
            "src/b.py",
            "--out-json",
            str(deletion_output),
            "--force",
            "--format",
            "json",
        ]
    )
    receipt = deletion.get("removal_receipt", {})
    assert_true(receipt.get("planned_before_merge") is True, f"deletions must be planned before merge: {receipt}")
    assert_true(receipt.get("removal_plan_validation") == "pass", f"removal plan must be validated before execution: {receipt}")
    assert_true(str(receipt.get("removal_plan_digest", "")).startswith("sha256:"), f"removal receipt must bind its pre-merge plan: {receipt}")
    assert_true(receipt.get("explicit_incident_edge_removal") is True, f"deletion receipt must be explicit: {receipt}")
    assert_true(receipt.get("removed_node_ids") == ["文件:src/b.py"], f"deleted node receipt is incomplete: {receipt}")
    assert_true(receipt.get("removed_edge_ids") == ["边:a->b:imports", "边:c->b:imports"], f"incident edge receipt is incomplete: {receipt}")
    node_receipt = (receipt.get("removed_nodes") or [{}])[0]
    assert_true(node_receipt.get("incident_edge_ids") == ["边:a->b:imports", "边:c->b:imports"], f"node receipt must enumerate incident edges: {node_receipt}")
    updated = deletion.get("updated_graph") or {}
    remaining_ids = {str(item.get("编号")) for item in updated.get("节点", [])}
    remaining_edges = {str(item.get("编号")) for item in updated.get("边", [])}
    assert_true("文件:src/b.py" not in remaining_ids, f"deleted node remains in graph: {remaining_ids}")
    assert_true(not ({"边:a->b:imports", "边:c->b:imports"} & remaining_edges), f"removed incident edge remains: {remaining_edges}")

    spec = importlib.util.spec_from_file_location("code_map_update_removal_selftest", CODE_MAP_UPDATE)
    assert_true(spec is not None and spec.loader is not None, "cannot load code_map_update for removal-plan negative test")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(CODE_MAP_UPDATE.parent))
    try:
        spec.loader.exec_module(module)
        malformed_patch = {
            "证据": [],
            "节点": [],
            "边": [{"编号": "边:malformed", "起点节点": "文件:src/a.py", "终点节点": "文件:missing.py", "类型": "imports"}],
        }
        try:
            module.merge_development_graph_with_receipt(
                _deletion_graph,
                malformed_patch,
                {"reparse_files": ["src/b.py"], "removed_files": ["src/b.py"]},
            )
        except module.CodeMapUpdateError as exc:
            assert_true("planned graph" in str(exc), f"invalid removal plan failed for the wrong reason: {exc}")
        else:
            raise AssertionError("invalid patch endpoints must fail before legacy merge execution")
    finally:
        sys.path.pop(0)


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    try:
        for path in (PROJECT_SCAN_PLAN, STATIC_GRAPH_BUILDER, CODE_MAP, CODE_MAP_UPDATE, CODE_MAP_FRESHNESS_GATE, DIFF_OVERLAY, GRAPH_REVIEW, SYNTHETIC_PROJECT):
            if not path.exists():
                raise AssertionError(f"missing required path: {path}")

        with tempfile.TemporaryDirectory(prefix="wuyong-code-map-review-") as tmp:
            tmp_path = Path(tmp)
            auth_path = tmp_path / "授权.yaml"
            scan_plan_path = tmp_path / "scan-plan.json"
            graph_path = tmp_path / "code-map.json"
            stale_graph_path = tmp_path / "code-map-stale.json"
            update_path = tmp_path / "ai-update.json"
            updated_graph_path = tmp_path / "code-map-updated.json"
            overlay_path = tmp_path / "diff-overlay.json"
            freshness_path = tmp_path / "freshness.json"
            write_auth(auth_path)

            scan_plan = run_json(
                [
                    sys.executable,
                    str(PROJECT_SCAN_PLAN),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--authorization",
                    str(auth_path),
                    "--format",
                    "json",
                ]
            )
            scan_plan_path.write_text(json.dumps(scan_plan, ensure_ascii=False, indent=2), encoding="utf-8")

            graph = run_json(
                [
                    sys.executable,
                    str(STATIC_GRAPH_BUILDER),
                    "--scan-plan-json",
                    str(scan_plan_path),
                    "--out-json",
                    str(graph_path),
                    "--format",
                    "json",
                ]
            )
            assert_true(graph.get("元数据", {}).get("verification_state") == "candidate_only", "static graph metadata must remain candidate_only")
            for item in graph.get("节点", []) + graph.get("边", []):
                assert_true(item.get("置信度") == "未验证", f"static graph item must remain 未验证: {item}")

            graph["元数据"]["source_commit"] = "old-commit"
            stale_graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")

            query = run_json(
                [
                    sys.executable,
                    str(CODE_MAP),
                    "query-node",
                    "--input",
                    str(stale_graph_path),
                    "--id",
                    "服务方法:JobExecutionService.execute",
                    "--format",
                    "json",
                ]
            )
            assert_true(query.get("review_safety", {}).get("blocking_review_allowed") is False, "query safety must not allow blocking review")

            write_ai_update(update_path)
            update_result = run_json(
                [
                    sys.executable,
                    str(CODE_MAP_UPDATE),
                    "--base-json",
                    str(stale_graph_path),
                    "--update-json",
                    str(update_path),
                    "--out-json",
                    str(updated_graph_path),
                    "--omit-graph",
                    "--format",
                    "json",
                ]
            )
            assert_true(update_result.get("status") == "pass", f"update should pass: {update_result}")
            assert_true(bool(update_result.get("downgraded_verified_items")), "AI-only update must downgrade verified claims")
            updated_graph = json.loads(updated_graph_path.read_text(encoding="utf-8"))
            for item in updated_graph.get("节点", []) + updated_graph.get("边", []):
                if item.get("证据编号") == "证据:ai-update:billing":
                    assert_true(item.get("置信度") == "未验证", f"AI-only item must remain 未验证: {item}")

            overlay = run_json(
                [
                    sys.executable,
                    str(DIFF_OVERLAY),
                    "--code-map-json",
                    str(updated_graph_path),
                    "--changed-symbol",
                    "JobExecutionService.execute",
                    "--format",
                    "json",
                ]
            )
            overlay_path.write_text(json.dumps(overlay, ensure_ascii=False, indent=2), encoding="utf-8")
            assert_true(overlay.get("candidate_only") is True, "diff overlay must be candidate_only")
            assert_true(overlay.get("review_blocking_allowed") is False, "diff overlay must not allow blocking review")
            assert_all_overlay_candidates_unverified(overlay)

            freshness = run_json(
                [
                    sys.executable,
                    str(CODE_MAP_FRESHNESS_GATE),
                    "--code-map-json",
                    str(updated_graph_path),
                    "--current-commit",
                    "new-commit",
                    "--format",
                    "json",
                ]
            )
            freshness_path.write_text(json.dumps(freshness, ensure_ascii=False, indent=2), encoding="utf-8")
            assert_true(freshness.get("freshness_status") == "stale", f"freshness should be stale: {freshness}")
            assert_true(freshness.get("freshness_allows_blocking_review") is False, "stale graph cannot allow blocking review")

            review = run_json(
                [
                    sys.executable,
                    str(GRAPH_REVIEW),
                    "--code-map-json",
                    str(updated_graph_path),
                    "--diff-overlay-json",
                    str(overlay_path),
                    "--freshness-json",
                    str(freshness_path),
                    "--changed-node",
                    "服务方法:JobExecutionService.execute",
                    "--depth",
                    "3",
                    "--format",
                    "json",
                ]
            )
            decision = review.get("review_decision", {})
            assert_true(decision.get("blocking_level_review_allowed") is False, f"review must not allow blocking: {decision}")
            assert_true(decision.get("confirmed_allowed") is False, f"review must not allow confirmed: {decision}")
            assert_true(decision.get("advisory_verdict") != "CONFIRMED", f"stale graph must not produce CONFIRMED: {decision}")
            assert_true(any("stale" in json.dumps(gap, ensure_ascii=False) for gap in review.get("gaps", [])), f"review gaps must mention stale: {review.get('gaps')}")
            for finding in review.get("findings", []):
                assert_true(bool(finding.get("evidence_id")), f"important finding must include evidence_id: {finding}")
                assert_true(finding.get("blocking_allowed") is False, f"finding must not allow blocking: {finding}")

            assert_reverse_dependency_and_deletion_receipts(tmp_path)

            if (SYNTHETIC_PROJECT / ".code-map").exists():
                raise AssertionError("selftest must not write synthetic-project/.code-map")
    except AssertionError as exc:
        problems.append(str(exc))
    return {"status": "fail" if problems else "pass", "problems": problems}


def main() -> int:
    result = run_selftest()
    if result["status"] == "pass":
        print("PASS code-map review/update/diff selftest")
        return 0
    print("FAIL code-map review/update/diff selftest")
    for problem in result["problems"]:
        print(f"- {problem}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
