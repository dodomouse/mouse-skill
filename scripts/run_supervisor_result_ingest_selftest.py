#!/usr/bin/env python3
"""Focused selftest for manual CLI worker result ingest."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "wuyong-task-wizard"))

from supervisor.config import SupervisorConfig  # noqa: E402
from supervisor.ingest import WorkerResultIngestor  # noqa: E402
from supervisor.models import TaskStatus, utc_now_iso  # noqa: E402
from supervisor.paths import SupervisorPaths  # noqa: E402
from supervisor.scheduler import SupervisorScheduler  # noqa: E402
from supervisor.store import SupervisorStore  # noqa: E402
from supervisor.worker_protocol import WorkerAssignment, read_assignment  # noqa: E402


def make_waiting_session(tmpdir: Path) -> tuple[SupervisorConfig, dict[str, Any], SupervisorPaths, WorkerAssignment, WorkerResultIngestor]:
    config = SupervisorConfig(
        supervisor_enabled=True,
        session_root=tmpdir / "sessions",
        max_workers=5,
        initial_task_count=5,
        dry_run=True,
        worker_adapter="prompt",
        worker_result_wait_timeout_seconds=0,
        worker_result_poll_interval_seconds=0.01,
    )
    started = SupervisorScheduler(ROOT, config).run()
    paths = SupervisorPaths.create(ROOT, config.session_root, session_id=started["session_id"])
    assignment = read_assignment(next(paths.worker_outputs_dir.glob("*/*/assignment.json")))
    ingestor = WorkerResultIngestor(ROOT, config.session_root, started["session_id"])
    return config, started, paths, assignment, ingestor


def valid_worker_result(
    assignment: WorkerAssignment,
    *,
    status: str = "done",
    changed_files: list[str] | None = None,
    summary: str = "manual worker result accepted",
) -> dict[str, Any]:
    command_status = "pass" if status == "done" else "fail"
    return {
        "assignment_id": assignment.assignment_id,
        "session_id": assignment.session_id,
        "task_id": assignment.task_id,
        "runtime_id": assignment.runtime_id,
        "status": status,
        "summary": summary,
        "changed_files": list(changed_files or []),
        "commands": [{"cmd": "manual verification", "status": command_status, "log": assignment.prompt_path}],
        "evidence": [{"kind": "prompt", "path": assignment.prompt_path, "status": "done" if status == "done" else "failed"}],
        "errors": [] if status == "done" else [summary],
        "sub_agent_evidence": [],
        "started_at": utc_now_iso(),
        "finished_at": utc_now_iso(),
        "duration_seconds": 0,
        "metadata": {"source": "manual-cli-selftest"},
    }


def snapshot(paths: SupervisorPaths) -> dict[str, Any]:
    return SupervisorStore(paths.sqlite_path).get_session_snapshot()


def write_result_file(tmpdir: Path, result: dict[str, Any]) -> Path:
    path = tmpdir / "result.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/wuyong_task_wizard.py", *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
        timeout=30,
    )


def parse_cli_json(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    if completed.returncode != 0:
        raise AssertionError(f"command failed: {completed.args}\nstdout={completed.stdout}\nstderr={completed.stderr}")
    return json.loads(completed.stdout)


def test_validate_worker_result_valid_done(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    report = ingestor.validate_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    assert report["status"] == "valid"
    assert report["schema_valid"] is True
    assert report["guardrail_valid"] is True
    assert report["next_action"] == "stage-result"


def test_validate_worker_result_rejects_wrong_assignment(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    result = valid_worker_result(assignment)
    result["assignment_id"] = "wrong-assignment"
    report = ingestor.validate_result(assignment.assignment_id, {"result": result})
    assert report["status"] == "invalid"
    assert report["schema_valid"] is False


def test_validate_worker_result_rejects_forbidden_changed_file(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    result = valid_worker_result(assignment, changed_files=[".wuyong/supervisor/sessions/secret.sqlite"])
    report = ingestor.validate_result(assignment.assignment_id, {"result": result})
    assert report["status"] == "invalid"
    assert "forbidden-path-changed" in {item["code"] for item in report["violations"]}


def test_validate_result_secret_scan_detects_token_equals(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    result = valid_worker_result(assignment)
    result["summary"] = "token=abcdef123456"
    report = ingestor.validate_result(assignment.assignment_id, {"result_text": json.dumps(result)})
    assert report["status"] == "invalid"
    assert report["secret_scan_status"] == "fail"
    assert any(item["kind"] == "token" for item in report["secret_violations"])


def test_stage_worker_result_writes_staging_only(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    target = Path(assignment.result_json_path)
    before = target.read_text(encoding="utf-8")
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    manifest_text = Path(staged["staging_manifest"]).read_text(encoding="utf-8")
    manifest = json.loads(manifest_text)
    assert staged["status"] == "staged"
    assert Path(staged["staged_result_path"]).exists()
    assert manifest["staged_by"] == "manual-cli"
    assert ("web" + "-shell") not in manifest_text
    assert target.read_text(encoding="utf-8") == before


def test_stage_result_rejects_secret_result(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    result = valid_worker_result(assignment)
    result["metadata"]["token"] = "abcdef123456"
    try:
        ingestor.stage_result(assignment.assignment_id, {"result": result})
    except ValueError as exc:
        assert "secret-detected" in str(exc)
        return
    raise AssertionError("stage accepted secret result")


def test_confirm_ingest_moves_result_to_worker_output(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    ingested = ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"])
    target = json.loads(Path(assignment.result_json_path).read_text(encoding="utf-8"))
    assert ingested["status"] == "ingested"
    assert target["status"] == "done"


def test_confirm_ingest_updates_task_done(tmpdir: Path) -> None:
    _config, _started, paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    ingested = ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"])
    states = {item["task_id"]: item["status"] for item in snapshot(paths)["tasks"]}
    assert ingested["task_status"] == TaskStatus.DONE.value
    assert states[assignment.task_id] == TaskStatus.DONE.value


def test_confirm_ingest_records_manual_evidence(tmpdir: Path) -> None:
    _config, _started, paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"])
    evidence = snapshot(paths)["evidence"]
    kinds = [item["kind"] for item in evidence if item["task_id"] == assignment.task_id]
    assert "manual-result-ingest" in kinds
    assert ("web" + "-result-ingest") not in kinds


def test_confirm_ingest_rejects_sha_mismatch(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    try:
        ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256="0" * 64)
    except ValueError:
        return
    raise AssertionError("sha mismatch was accepted")


def test_confirm_ingest_same_sha_is_idempotent(tmpdir: Path) -> None:
    _config, _started, paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"], refresh_report=True)
    before = len(snapshot(paths)["evidence"])
    repeated = ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"], refresh_report=True)
    after = len(snapshot(paths)["evidence"])
    assert repeated["status"] == "already-complete"
    assert after == before


def test_ready_tasks_after_ingest(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"])
    ready = ingestor.ready_tasks()["ready_tasks"]
    assert ready
    assert ready[0]["task_id"] == "T002"


def test_confirm_ingest_manifest_reaches_complete(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    manifest_path = Path(staged["staged_result_path"]).with_name("ingest_manifest.json")
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["state"] == "staged"
    ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["state"] == "complete"
    assert manifest["safe_write"] is True
    assert manifest["real_codex_started"] is False
    assert manifest["worktree_created"] is False
    assert ("web" + "-shell") not in manifest_path.read_text(encoding="utf-8")


def test_confirm_ingest_manifest_records_failure(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    manifest_path = Path(staged["staged_result_path"]).with_name("ingest_manifest.json")
    try:
        ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256="0" * 64)
    except ValueError:
        pass
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["state"] == "failed"
    assert "sha256 mismatch" in manifest["error"]


def test_repair_ingest_completes_legacy_manifest(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    manifest_path = Path(staged["staged_result_path"]).with_name("ingest_manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["staged_by"] = "web" + "-shell"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    repaired = ingestor.repair_ingest(assignment.assignment_id)
    assert repaired["status"] == "repaired"
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["state"] == "complete"


def test_repair_ingest_complete_returns_already_complete(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"])
    repaired = ingestor.repair_ingest(assignment.assignment_id)
    assert repaired["status"] == "already-complete"


def test_repair_ingest_rejects_sha_mismatch(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    staged_path = Path(staged["staged_result_path"])
    data = json.loads(staged_path.read_text(encoding="utf-8"))
    data["summary"] = "changed after stage"
    staged_path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    repaired = ingestor.repair_ingest(assignment.assignment_id)
    assert repaired["status"] == "invalid"
    assert repaired["reason"] == "sha-mismatch"


def test_confirm_ingest_does_not_start_codex_or_create_worktree(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    ingested = ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"])
    assert ingested["real_codex_started"] is False
    assert ingested["codex_subprocess_allowed"] is False
    assert ingested["worktree_created"] is False
    assert ingested["git_write_allowed"] is False
    assert not (tmpdir / "worktrees").exists()


def test_failed_result_appears_in_final_report(tmpdir: Path) -> None:
    _config, _started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    result = valid_worker_result(assignment, status="failed", summary="manual failed result")
    staged = ingestor.stage_result(assignment.assignment_id, {"result": result})
    ingested = ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"], refresh_report=True)
    report = Path(ingested["final_report"]).read_text(encoding="utf-8")
    assert ingested["task_status"] == TaskStatus.FAILED_RECOVERABLE.value
    assert "manual failed result" in report


def test_cli_result_validate_stage_ingest(tmpdir: Path) -> None:
    config, started, paths, assignment, _ingestor = make_waiting_session(tmpdir)
    result_path = write_result_file(tmpdir, valid_worker_result(assignment))
    common = [
        "--session-root",
        str(config.session_root),
        "--session-id",
        started["session_id"],
        "--assignment-id",
        assignment.assignment_id,
        "--result-file",
        str(result_path),
        "--json",
    ]
    validated = parse_cli_json(run_cli(*common, "supervisor", "result", "validate"))
    assert validated["status"] == "valid"
    staged = parse_cli_json(run_cli(*common, "supervisor", "result", "stage"))
    assert staged["status"] == "staged"
    ingested = parse_cli_json(
        run_cli(
            "--session-root",
            str(config.session_root),
            "--session-id",
            started["session_id"],
            "--assignment-id",
            assignment.assignment_id,
            "--staged-result-sha256",
            staged["result_sha256"],
            "--json",
            "supervisor",
            "result",
            "ingest",
        )
    )
    assert ingested["status"] == "ingested"
    assert any(item["kind"] == "manual-result-ingest" for item in snapshot(paths)["evidence"])


def test_cli_result_repair(tmpdir: Path) -> None:
    config, started, _paths, assignment, ingestor = make_waiting_session(tmpdir)
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    manifest_path = Path(staged["staged_result_path"]).with_name("ingest_manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["staged_by"] = "web" + "-shell"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    repaired = parse_cli_json(
        run_cli(
            "--session-root",
            str(config.session_root),
            "--session-id",
            started["session_id"],
            "--assignment-id",
            assignment.assignment_id,
            "--json",
            "supervisor",
            "result",
            "repair",
        )
    )
    assert repaired["status"] == "repaired"


TESTS: tuple[tuple[str, Callable[[Path], None]], ...] = (
    ("test_validate_worker_result_valid_done", test_validate_worker_result_valid_done),
    ("test_validate_worker_result_rejects_wrong_assignment", test_validate_worker_result_rejects_wrong_assignment),
    ("test_validate_worker_result_rejects_forbidden_changed_file", test_validate_worker_result_rejects_forbidden_changed_file),
    ("test_validate_result_secret_scan_detects_token_equals", test_validate_result_secret_scan_detects_token_equals),
    ("test_stage_worker_result_writes_staging_only", test_stage_worker_result_writes_staging_only),
    ("test_stage_result_rejects_secret_result", test_stage_result_rejects_secret_result),
    ("test_confirm_ingest_moves_result_to_worker_output", test_confirm_ingest_moves_result_to_worker_output),
    ("test_confirm_ingest_updates_task_done", test_confirm_ingest_updates_task_done),
    ("test_confirm_ingest_records_manual_evidence", test_confirm_ingest_records_manual_evidence),
    ("test_confirm_ingest_rejects_sha_mismatch", test_confirm_ingest_rejects_sha_mismatch),
    ("test_confirm_ingest_same_sha_is_idempotent", test_confirm_ingest_same_sha_is_idempotent),
    ("test_ready_tasks_after_ingest", test_ready_tasks_after_ingest),
    ("test_confirm_ingest_manifest_reaches_complete", test_confirm_ingest_manifest_reaches_complete),
    ("test_confirm_ingest_manifest_records_failure", test_confirm_ingest_manifest_records_failure),
    ("test_repair_ingest_completes_legacy_manifest", test_repair_ingest_completes_legacy_manifest),
    ("test_repair_ingest_complete_returns_already_complete", test_repair_ingest_complete_returns_already_complete),
    ("test_repair_ingest_rejects_sha_mismatch", test_repair_ingest_rejects_sha_mismatch),
    ("test_confirm_ingest_does_not_start_codex_or_create_worktree", test_confirm_ingest_does_not_start_codex_or_create_worktree),
    ("test_failed_result_appears_in_final_report", test_failed_result_appears_in_final_report),
    ("test_cli_result_validate_stage_ingest", test_cli_result_validate_stage_ingest),
    ("test_cli_result_repair", test_cli_result_repair),
)


def main() -> int:
    checked: list[str] = []
    problems: list[str] = []
    tmpdir = Path(tempfile.mkdtemp(prefix="supervisor-result-ingest-"))
    try:
        for name, func in TESTS:
            case_dir = tmpdir / name
            case_dir.mkdir()
            try:
                func(case_dir)
                checked.append(name)
            except Exception as exc:  # noqa: BLE001 - deterministic selftest report.
                problems.append(f"{name}: {type(exc).__name__}: {exc}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    status = "PASS" if not problems else "FAIL"
    print(f"{status} supervisor result ingest selftest: {len(checked)} cases")
    print("checked:")
    print("\n".join(f"- {item}" for item in checked) if checked else "(none)")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
