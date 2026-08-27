#!/usr/bin/env python3
"""Regression tests for task-authorized Code Map scanning."""

from __future__ import annotations

import json
import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SCAN = ROOT / "wuyong-code-map" / "scripts" / "project_scan_result.py"
PLAN = ROOT / "wuyong-code-map" / "scripts" / "project_scan_plan.py"
EXTRACT = ROOT / "wuyong-code-map" / "scripts" / "extract_structure.py"
PROJECT = ROOT / "wuyong-code-map" / "selftests" / "fixtures" / "synthetic-project"


def run_json(arguments: list[str], expected_code: int = 0) -> dict[str, Any]:
    environment = os.environ.copy()
    environment.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    completed = subprocess.run(
        arguments,
        cwd=ROOT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    stdout = completed.stdout.decode("utf-8", errors="replace")
    stderr = completed.stderr.decode("utf-8", errors="replace")
    if completed.returncode != expected_code:
        raise AssertionError(
            f"command returned {completed.returncode}, expected {expected_code}: {arguments}\n"
            f"stdout={stdout}\nstderr={stderr}"
        )
    return json.loads(stdout)


def contains(value: Any, needle: str) -> bool:
    return needle in json.dumps(value, ensure_ascii=False, sort_keys=True)


def load_plan_module() -> Any:
    spec = importlib.util.spec_from_file_location("code_map_project_scan_plan_selftest", PLAN)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    problems: list[str] = []
    symlink_case = "SKIP(platform privilege unavailable)"
    try:
        # The user's generate/update request itself authorizes repository reads.
        result = run_json(
            [sys.executable, str(SCAN), "--project-root", str(PROJECT), "--format", "json"]
        )
        assert result["status"] == "read_only_ready"
        assert result["authorization"]["write_authorized"] is True
        assert result["files_read"]
        assert contains(result["candidates"]["api_endpoints"], "/api/jobs")
        assert contains(result["candidates"]["service_methods"], "JobExecutionService.execute")
        assert contains(result["candidates"]["db_tables"], "job_run")
        assert not result["blocked_reasons"]

        # Explicit no_touch remains a true deterministic boundary.
        blocked = run_json(
            [
                sys.executable,
                str(EXTRACT),
                "--project-root",
                str(PROJECT),
                "--file",
                "src/db/schema.sql",
                "--no-touch-path",
                "src/db/schema.sql",
                "--format",
                "json",
            ],
            expected_code=1,
        )
        assert blocked["status"] == "blocked"
        assert not contains(blocked, "job_run")

        # A compatibility authorization file narrows no_touch but is not a scan grant.
        with tempfile.TemporaryDirectory(prefix="code-map-task-boundary-") as temporary:
            temporary_root = Path(temporary).resolve()
            boundary = temporary_root / "boundary.yml"
            boundary.write_text(
                "禁止触碰路径:\n  - src/db\n排除路径:\n  - .git\n",
                encoding="utf-8",
            )
            narrowed = run_json(
                [
                    sys.executable,
                    str(SCAN),
                    "--project-root",
                    str(PROJECT),
                    "--authorization",
                    str(boundary),
                    "--format",
                    "json",
                ]
            )
            assert narrowed["status"] == "read_only_ready"
            assert "src/db/schema.sql" not in narrowed["files_read"]
            assert not contains(narrowed["candidates"]["db_tables"], "job_run")

        # A current generate task writes project-local .code-map without a
        # separate grant, while no_touch and repository-external targets stay
        # deterministic boundaries.
        with tempfile.TemporaryDirectory(prefix="code-map-task-write-") as temporary:
            temporary_root = Path(temporary).resolve()
            project = temporary_root / "project"
            project.mkdir()
            (project / "source.py").write_text("def work():\n    return 1\n", encoding="utf-8")
            written = run_json(
                [
                    sys.executable,
                    str(PLAN),
                    "--project-root",
                    str(project),
                    "--out-dir",
                    ".code-map",
                    "--format",
                    "json",
                ]
            )
            assert written["status"] == "write_ready"
            assert written["authorization"]["authorization_source"] == "current_task_instruction"
            canonical_root = project / ".code-map"
            for relative in (
                "扫描计划.json",
                "code-map.json",
                "graph/nodes.jsonl",
                "graph/edges.jsonl",
                "index/manifest.json",
            ):
                assert (canonical_root / relative).is_file(), f"missing canonical Code Map artifact: {relative}"
            graph = json.loads((canonical_root / "code-map.json").read_text(encoding="utf-8"))
            assert graph["节点"], "real repository scan must produce at least the repository/file nodes"
            manifest = json.loads((canonical_root / "index/manifest.json").read_text(encoding="utf-8"))
            assert manifest["schema_version"] == "wuyong-code-map-artifact-manifest/v1"
            assert manifest["artifacts"]
            for artifact in manifest["artifacts"]:
                artifact_path = canonical_root / artifact["path"]
                payload = artifact_path.read_bytes()
                assert artifact["bytes"] == len(payload), artifact
                assert artifact["sha256"] == hashlib.sha256(payload).hexdigest(), artifact

            # Task Init consumes this pure bundle inside its own atomic project
            # transaction; the callable must return the same real artifacts
            # without requiring a second target write lifecycle.
            bundle = load_plan_module().build_canonical_artifact_bundle(written)
            assert bundle["code-map.json"] == (canonical_root / "code-map.json").read_bytes()
            assert bundle["index/manifest.json"] == (canonical_root / "index/manifest.json").read_bytes()
            assert bundle["扫描计划.json"] == (canonical_root / "扫描计划.json").read_bytes()

            link_target = project / "link-target"
            link_target.mkdir()
            link_out = project / ".code-map-link"
            try:
                link_out.symlink_to(link_target, target_is_directory=True)
            except OSError:
                pass
            else:
                linked = run_json(
                    [
                        sys.executable,
                        str(PLAN),
                        "--project-root",
                        str(project),
                        "--out-dir",
                        ".code-map-link",
                        "--format",
                        "json",
                    ],
                    expected_code=1,
                )
                assert linked["status"] in {"blocked", "failed"}
                assert not (link_target / "code-map.json").exists()
                symlink_case = "PASS"

            no_touch = run_json(
                [
                    sys.executable,
                    str(PLAN),
                    "--project-root",
                    str(project),
                    "--out-dir",
                    ".code-map-protected",
                    "--no-touch-path",
                    ".code-map-protected",
                    "--format",
                    "json",
                ],
                expected_code=1,
            )
            assert no_touch["status"] == "blocked"
            assert not (project / ".code-map-protected").exists()

            external = temporary_root / "external-map"
            outside_blocked = run_json(
                [
                    sys.executable,
                    str(PLAN),
                    "--project-root",
                    str(project),
                    "--out-dir",
                    str(external),
                    "--format",
                    "json",
                ],
                expected_code=1,
            )
            assert outside_blocked["status"] == "blocked"
            assert not external.exists()
            outside_allowed = run_json(
                [
                    sys.executable,
                    str(PLAN),
                    "--project-root",
                    str(project),
                    "--out-dir",
                    str(external),
                    "--external-root-specified-by-user",
                    "--format",
                    "json",
                ]
            )
            assert outside_allowed["status"] == "write_ready"
            assert (external / "扫描计划.json").is_file()

        assert not (PROJECT / ".code-map").exists()
    except (AssertionError, KeyError, json.JSONDecodeError) as exc:
        problems.append(str(exc))

    if problems:
        print("FAIL code-map project scan result selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"PASS code-map project scan result selftest (canonical artifacts + 7 boundary cases; symlink={symlink_case})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
