#!/usr/bin/env python3
"""Full-flow selftest for the wuyong-code-map understanding foundation."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "wuyong-code-map"
SYNTHETIC_PROJECT = SKILL / "selftests" / "fixtures" / "synthetic-project"
PROJECT_SCAN_PLAN = SKILL / "scripts" / "project_scan_plan.py"
PROJECT_SCAN_RESULT = SKILL / "scripts" / "project_scan_result.py"
STATIC_GRAPH_BUILDER = SKILL / "scripts" / "static_graph_builder.py"
CODE_MAP = SKILL / "scripts" / "code_map.py"
FRESHNESS_GATE = SKILL / "scripts" / "code_map_freshness_gate.py"
DIFF_OVERLAY = SKILL / "scripts" / "diff_overlay.py"
GRAPH_REVIEW = SKILL / "scripts" / "graph_review.py"
CODE_MAP_UPDATE = SKILL / "scripts" / "code_map_update.py"
EXPORT_EXPLORER = SKILL / "scripts" / "export_explorer_data.py"
EXPORT_DASHBOARD = SKILL / "scripts" / "export_dashboard_html.py"
GUIDED_TOUR = SKILL / "scripts" / "guided_tour.py"
BUILD_SHARE_PACK = SKILL / "scripts" / "build_share_pack.py"


def run_cmd(args: list[str], allowed_codes: set[int] | None = None) -> subprocess.CompletedProcess[bytes]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run(args, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    allowed = allowed_codes or {0}
    if completed.returncode not in allowed:
        stdout = completed.stdout.decode("utf-8", errors="replace")
        stderr = completed.stderr.decode("utf-8", errors="replace")
        raise AssertionError(f"command failed ({completed.returncode}): {' '.join(args)}\nstdout={stdout}\nstderr={stderr}")
    return completed


def run_json(args: list[str], allowed_codes: set[int] | None = None) -> dict[str, Any]:
    completed = run_cmd(args, allowed_codes=allowed_codes)
    stdout = completed.stdout.decode("utf-8", errors="replace")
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
                "禁止触碰路径:",
                "  - .code-map",
                "排除路径:",
                "  - node_modules",
                "  - dist",
                "  - build",
                "  - target",
                "  - .git",
                "  - .venv",
                "  - __pycache__",
                "允许写入代码地图: false",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def assert_contains(data: Any, needle: str, label: str) -> None:
    text = json.dumps(data, ensure_ascii=False, sort_keys=True)
    if needle not in text:
        raise AssertionError(f"{label} missing {needle}; got {text}")


def assert_file(path: Path, *, nonempty: bool = True) -> None:
    if not path.is_file():
        raise AssertionError(f"missing output file: {path}")
    if nonempty and not path.read_text(encoding="utf-8", errors="replace").strip():
        raise AssertionError(f"empty output file: {path}")


def assert_no_raw_share_pack(share_dir: Path) -> None:
    forbidden_names = {"raw", "raw-evidence", "local-scratch", "scratch", "intermediate", "diff-overlay"}
    for path in share_dir.rglob("*"):
        rel_parts = {part.lower() for part in path.relative_to(share_dir).parts}
        if forbidden_names & rel_parts:
            raise AssertionError(f"share pack contains forbidden path: {path}")
    manifest = json.loads((share_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("policy", {}).get("raw_evidence_included") is not False:
        raise AssertionError(f"share pack manifest must exclude raw evidence: {manifest}")


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    try:
        for path in (
            PROJECT_SCAN_PLAN,
            PROJECT_SCAN_RESULT,
            STATIC_GRAPH_BUILDER,
            CODE_MAP,
            FRESHNESS_GATE,
            DIFF_OVERLAY,
            GRAPH_REVIEW,
            CODE_MAP_UPDATE,
            EXPORT_EXPLORER,
            EXPORT_DASHBOARD,
            GUIDED_TOUR,
            BUILD_SHARE_PACK,
            SYNTHETIC_PROJECT,
        ):
            if not path.exists():
                raise AssertionError(f"missing required path: {path}")

        with tempfile.TemporaryDirectory(prefix="wuyong-code-map-full-flow-") as tmp:
            tmp_path = Path(tmp)
            auth_path = tmp_path / "授权.yaml"
            scan_plan_path = tmp_path / "scan-plan.json"
            scan_result_path = tmp_path / "scan-result.json"
            code_map_json = tmp_path / "code-map.json"
            explorer_json = tmp_path / "explorer-data.json"
            dashboard_html = tmp_path / "dashboard.html"
            tour_md = tmp_path / "guided-tour.md"
            share_dir = tmp_path / "share-pack"
            builder_dir = tmp_path / "builder-output"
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
            if scan_plan.get("status") != "read_only_ready":
                raise AssertionError(f"scan-plan must be read_only_ready: {scan_plan}")
            scan_plan_path.write_text(json.dumps(scan_plan, ensure_ascii=False, indent=2), encoding="utf-8")

            scan_result = run_json(
                [
                    sys.executable,
                    str(PROJECT_SCAN_RESULT),
                    "--project-root",
                    str(SYNTHETIC_PROJECT),
                    "--authorization",
                    str(auth_path),
                    "--format",
                    "json",
                ]
            )
            if scan_result.get("status") != "read_only_ready" or not scan_result.get("fingerprint"):
                raise AssertionError(f"scan-result must include fingerprint: {scan_result}")
            scan_result_path.write_text(json.dumps(scan_result, ensure_ascii=False, indent=2), encoding="utf-8")

            graph = run_json(
                [
                    sys.executable,
                    str(STATIC_GRAPH_BUILDER),
                    "--scan-plan-json",
                    str(scan_plan_path),
                    "--structure-result-json",
                    str(scan_result_path),
                    "--scan-result-json",
                    str(scan_result_path),
                    "--out-json",
                    str(code_map_json),
                    "--out-dir",
                    str(builder_dir),
                    "--format",
                    "json",
                ]
            )
            assert_contains(graph.get("元数据", {}), scan_result["fingerprint"], "graph metadata source fingerprint")
            assert_contains(graph.get("节点", []), "JobExecutionService.execute", "graph nodes")
            for relative in ("index/symbols.jsonl", "index/imports.jsonl", "index/config.jsonl", "graph/code-map.sqlite"):
                assert_file(builder_dir / relative, nonempty=relative not in {"index/imports.jsonl", "index/config.jsonl"})

            validate = run_json([sys.executable, str(CODE_MAP), "validate", "--input", str(code_map_json), "--format", "json"])
            if validate.get("status") != "pass":
                raise AssertionError(f"generated graph must validate: {validate}")

            for command in (
                ["search", "--query", "JobExecutionService"],
                ["upstream", "--node-id", "服务方法:JobExecutionService.execute"],
                ["downstream", "--node-id", "服务方法:JobExecutionService.execute"],
                ["tests", "--node-id", "服务方法:JobExecutionService.execute"],
                ["gaps"],
            ):
                run_json([sys.executable, str(CODE_MAP), *command, "--input", str(code_map_json), "--format", "json"])

            freshness = run_json(
                [
                    sys.executable,
                    str(FRESHNESS_GATE),
                    "--code-map-json",
                    str(code_map_json),
                    "--scan-result-json",
                    str(scan_result_path),
                    "--strict",
                    "--format",
                    "json",
                ]
            )
            if freshness.get("freshness_status") != "fresh":
                raise AssertionError(f"freshness must be fresh: {freshness}")
            freshness_path = tmp_path / "freshness.json"
            freshness_path.write_text(json.dumps(freshness, ensure_ascii=False, indent=2), encoding="utf-8")

            stale = run_json(
                [
                    sys.executable,
                    str(FRESHNESS_GATE),
                    "--code-map-json",
                    str(code_map_json),
                    "--current-fingerprint",
                    "stale-fingerprint",
                    "--strict",
                    "--format",
                    "json",
                ],
                allowed_codes={1},
            )
            if stale.get("freshness_status") != "stale" or stale.get("blocking_review_allowed") is not False:
                raise AssertionError(f"stale graph must block blocking review: {stale}")

            overlay = run_json(
                [
                    sys.executable,
                    str(DIFF_OVERLAY),
                    "--code-map-json",
                    str(code_map_json),
                    "--changed-symbol",
                    "JobExecutionService.execute",
                    "--format",
                    "json",
                ]
            )
            if overlay.get("review_blocking_allowed") is not False or overlay.get("candidate_only") is not True:
                raise AssertionError(f"diff overlay must remain candidate-only: {overlay}")
            overlay_path = tmp_path / "diff-overlay.json"
            overlay_path.write_text(json.dumps(overlay, ensure_ascii=False, indent=2), encoding="utf-8")

            review = run_json(
                [
                    sys.executable,
                    str(GRAPH_REVIEW),
                    "--code-map-json",
                    str(code_map_json),
                    "--diff-overlay-json",
                    str(overlay_path),
                    "--freshness-json",
                    str(freshness_path),
                    "--format",
                    "json",
                ]
            )
            if review.get("review_decision", {}).get("blocking_level_review_allowed") is not False:
                raise AssertionError(f"graph review must not allow blocking review: {review}")

            update_plan = run_json(
                [
                    sys.executable,
                    str(CODE_MAP_UPDATE),
                    "--previous-code-map-json",
                    str(code_map_json),
                    "--scan-result-json",
                    str(scan_result_path),
                    "--plan-only",
                    "--format",
                    "json",
                ]
            )
            if update_plan.get("needs_rebuild") is not False:
                raise AssertionError(f"same fingerprint should not need rebuild: {update_plan}")

            graph_before = code_map_json.read_bytes()
            graph_mtime_before = code_map_json.stat().st_mtime_ns
            project_manifest = SYNTHETIC_PROJECT / ".code-map" / "index" / "manifest.json"
            development_noop = run_json(
                [
                    sys.executable,
                    str(CODE_MAP_UPDATE),
                    "--development-diff",
                    "--repository-root",
                    str(SYNTHETIC_PROJECT),
                    "--previous-code-map-json",
                    str(code_map_json),
                    "--touched-file",
                    "src/services/JobExecutionService.ts",
                    "--out-json",
                    str(code_map_json),
                    "--force",
                    "--format",
                    "json",
                ]
            )
            if development_noop.get("no_op") is not True:
                raise AssertionError(f"same-hash development diff must be no-op: {development_noop}")
            if development_noop.get("graph_mutated") is not False or development_noop.get("manifest_mutated") is not False:
                raise AssertionError(f"same-hash no-op cannot mutate graph/manifest: {development_noop}")
            if development_noop.get("plan", {}).get("seed_files") != []:
                raise AssertionError(f"same-hash no-op must have no seed files: {development_noop}")
            if code_map_json.read_bytes() != graph_before or code_map_json.stat().st_mtime_ns != graph_mtime_before:
                raise AssertionError("same-hash development diff rewrote graph output")
            if project_manifest.exists():
                raise AssertionError("same-hash development diff created a project manifest")

            run_cmd([sys.executable, str(EXPORT_EXPLORER), "--code-map-json", str(code_map_json), "--output", str(explorer_json), "--format", "json"])
            assert_file(explorer_json)
            explorer = json.loads(explorer_json.read_text(encoding="utf-8"))
            if explorer.get("policy", {}).get("projection_is_fact_source") is not False:
                raise AssertionError(f"explorer data must not be fact source: {explorer.get('policy')}")

            run_cmd([sys.executable, str(EXPORT_DASHBOARD), "--explorer-data-json", str(explorer_json), "--output", str(dashboard_html)])
            assert_file(dashboard_html)
            dashboard_text = dashboard_html.read_text(encoding="utf-8", errors="replace")
            if "https://" in dashboard_text or "http://" in dashboard_text:
                raise AssertionError("dashboard must not reference remote CDN or remote assets")

            run_cmd([sys.executable, str(GUIDED_TOUR), "--explorer-data-json", str(explorer_json), "--output", str(tour_md), "--format", "markdown"])
            assert_file(tour_md)
            assert_contains(tour_md.read_text(encoding="utf-8"), "不生成新事实", "guided tour policy")

            share_result = run_json(
                [
                    sys.executable,
                    str(BUILD_SHARE_PACK),
                    "--code-map-json",
                    str(code_map_json),
                    "--output-dir",
                    str(share_dir),
                    "--force",
                ]
            )
            if share_result.get("status") != "pass":
                raise AssertionError(f"share pack build failed: {share_result}")
            for relative in ("README.md", ".gitignore", "manifest.json", "explorer-data.json", "dashboard.html", "guided-tour.md"):
                assert_file(share_dir / relative)
            assert_no_raw_share_pack(share_dir)

            if (SYNTHETIC_PROJECT / ".code-map").exists():
                raise AssertionError("full-flow selftest must not write synthetic-project/.code-map")
    except AssertionError as exc:
        problems.append(str(exc))
    return {"status": "fail" if problems else "pass", "problems": problems}


def main() -> int:
    result = run_selftest()
    if result["status"] == "pass":
        print("PASS code-map full flow selftest")
        return 0
    print("FAIL code-map full flow selftest")
    for problem in result["problems"]:
        print(f"- {problem}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
