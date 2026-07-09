from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any


SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACT_ROOT = SKILL_DIR / "selftests" / "_artifacts"

CASE_ALIASES = {
    "all": ("recovery_wave", "final_blocked", "needs_user_decision"),
    "recovery_wave": ("recovery_wave",),
    "final_blocked": ("final_blocked",),
    "needs_user_decision": ("needs_user_decision",),
}

CASE_IDS = {
    "recovery_wave": "PD-E2E-001",
    "final_blocked": "PD-E2E-002",
    "needs_user_decision": "PD-E2E-003",
}

REAL_BUSINESS_REPO_NAMES = {
    "ExamplePrivateProjectA",
    "example-private-client",
    "example-private-frontend",
    "example_private_backend",
}


class AssertionFailure(AssertionError):
    pass


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionFailure(f"missing JSON file: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionFailure(message)


def select_cases(raw: str) -> tuple[str, ...]:
    if raw not in CASE_ALIASES:
        choices = ", ".join(sorted(CASE_ALIASES))
        raise AssertionFailure(f"unsupported case {raw!r}; expected one of: {choices}")
    return CASE_ALIASES[raw]


def resolve_manifest(workspace_root: str) -> Path:
    if workspace_root:
        root = Path(workspace_root).expanduser().resolve()
        manifest = root / "selftest-manifest.json"
        if not manifest.exists():
            raise AssertionFailure(f"selftest manifest not found under --workspace-root: {manifest}")
        return manifest

    latest = DEFAULT_ARTIFACT_ROOT / "latest.json"
    if not latest.exists():
        raise AssertionFailure(f"latest selftest pointer not found: {latest}")
    pointer = load_json(latest)
    manifest = Path(pointer["manifest"]).expanduser().resolve()
    if not manifest.exists():
        raise AssertionFailure(f"latest manifest does not exist: {manifest}")
    return manifest


def print_case_intro(case: dict[str, Any]) -> None:
    print(f"[CASE] {case['case_id']} {case['case_name']}")
    print(f"[GENERATED_DIR] {case['case_root']}")
    for command in case.get("commands", []):
        print(f"[COMMAND] {command}")


def assert_common_case(case: dict[str, Any]) -> tuple[Path, Path, Path]:
    case_root = Path(case["case_root"]).resolve()
    plan_root = Path(case["plan_root"]).resolve()
    context_root = Path(case["context_root"]).resolve()
    artifact_root = Path(case["artifact_root"]).resolve()
    state_path = Path(case["state_path"]).resolve()
    final_summary = Path(case["final_summary"]).resolve()

    require(case_root.exists(), f"generated case directory does not exist: {case_root}")
    require(plan_root.exists(), f"plan_root does not exist: {plan_root}")
    require(context_root.exists(), f"context_root does not exist: {context_root}")
    require(artifact_root.exists(), f"artifact_root does not exist: {artifact_root}")
    require(state_path.exists(), f"serial_state.json does not exist: {state_path}")
    require(final_summary.exists(), f"final_summary.json does not exist: {final_summary}")
    require(str(plan_root).startswith(str(case_root)), f"plan_root escaped selftest workspace: {plan_root}")
    require(str(context_root).startswith(str(case_root)), f"context_root escaped selftest workspace: {context_root}")
    require(str(artifact_root).startswith(str(case_root)), f"artifact_root escaped selftest workspace: {artifact_root}")

    for path_key in ("implementation_root", "context_root", "knowledge_root", "artifact_root", "plan_root"):
        path_text = str(case[path_key])
        for name in REAL_BUSINESS_REPO_NAMES:
            require(name not in path_text, f"{path_key} references real business repo name {name}: {path_text}")

    waves_root = plan_root / "waves"
    waves = sorted(path for path in waves_root.glob("wave_*") if path.is_dir())
    require(waves, f"no waves generated under {waves_root}")
    for wave in waves:
        require((wave / "diagnosis.json").exists(), f"wave missing diagnosis.json: {wave}")
        require((wave / "summary.json").exists(), f"wave missing summary.json: {wave}")

    for label, result_path_text in sorted(case.get("result_paths", {}).items()):
        result_path = Path(result_path_text)
        result = load_json(result_path)
        assert_worker_result(result, result_path, label, case_root)
        print(f"[RESULT_JSON] {label}: {result_path}")

    print(f"[FINAL_SUMMARY] {final_summary}")
    return plan_root, context_root, final_summary


def assert_worker_result(result: dict[str, Any], path: Path, label: str, case_root: Path) -> None:
    require(result.get("worker_mode") == "one_shot_file_bus", f"{label} is not one-shot worker mode")
    require(result.get("worker_exit") == "EXIT_AFTER_RESULT", f"{label} worker did not exit after result")
    require(result.get("task_id"), f"{label} missing task_id")
    require(result.get("wave"), f"{label} missing wave")
    phase = result.get("phase_report")
    require(isinstance(phase, dict), f"{label} missing phase_report")
    for key in ("prepare", "execute", "finalize"):
        require(key in phase, f"{label} missing phase_report.{key}")
    require(phase["finalize"].get("result_written") is True, f"{label} finalize did not mark result_written")
    require(result.get("verification_result") in {"PASS", "FAIL", "NOT_RUN"}, f"{label} invalid verification_result")

    for changed in result.get("changed_files", []) or []:
        changed_path = Path(changed)
        require("serial_state.json" not in changed_path.name, f"{label} worker changed serial_state.json")
        if changed_path.is_absolute():
            require(str(changed_path).startswith(str(case_root)), f"{label} changed file escaped selftest workspace: {changed}")

    require(path.name.endswith(".result.json"), f"{label} result path is not result.json: {path}")


def read_recovery_rows(path: Path) -> list[dict[str, str]]:
    require(path.exists(), f"recovery_index.csv missing: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def assert_recovery_wave(case: dict[str, Any]) -> None:
    print_case_intro(case)
    plan_root, _context_root, final_summary_path = assert_common_case(case)
    final_summary = load_json(final_summary_path)
    state = load_json(Path(case["state_path"]))

    require(final_summary["playdown_status"] == "completed_success", "final_summary playdown_status is not completed_success")
    require(state["playdown_status"] == "completed_success", "serial_state playdown_status is not completed_success")
    require((plan_root / "waves" / "wave_001_initial").exists(), "wave_001_initial missing")
    require((plan_root / "waves" / "wave_002_recovery").exists(), "wave_002_recovery missing")
    require((plan_root / "waves" / "wave_003_rerun").exists(), "wave_003_rerun missing")

    task_index = (plan_root / "task_index.csv").read_text(encoding="utf-8-sig")
    for task_id in ("T001", "T002", "T003", "T004", "T005", "T006"):
        require(task_id in task_index, f"initial chain missing {task_id} in task_index.csv")

    t003_initial = load_json(plan_root / "waves" / "wave_001_initial" / "results" / "T003.result.json")
    require(t003_initial["status"] == "FAILED", "T003 initial result did not fail")
    require(t003_initial["task_execution_status"] == "blocked", "T003 initial result is not blocked")
    require("workspace/config/build-profile.json" in t003_initial["summary"], "T003 failure summary missing profile path")
    blockers = t003_initial.get("blockers") or []
    require(blockers, "T003 initial result missing blocker")
    require(blockers[0]["resolution_status"] == "recoverable", "T003 blocker is not recoverable")

    wave1_diagnosis = load_json(plan_root / "waves" / "wave_001_initial" / "diagnosis.json")
    require(wave1_diagnosis["next_action"] == "generate_recovery_wave", "wave_001 did not request recovery wave")
    require(wave1_diagnosis["global_recoverable_blockers"], "wave_001 missing global recoverable blockers")

    repair_task = plan_root / "waves" / "wave_002_recovery" / "tasks" / "R002-001.task.json"
    require(repair_task.exists(), "R002-001 task.json missing from wave_002_recovery")
    r_result = load_json(plan_root / "waves" / "wave_002_recovery" / "results" / "R002-001.result.json")
    require(r_result["status"] == "DONE", "R002-001 did not complete")
    require(r_result["task_kind"] == "repair", "R002-001 is not a repair task")
    config_path = Path(case["implementation_root"]) / "workspace" / "config" / "build-profile.json"
    require(config_path.exists(), "R002-001 did not create workspace/config/build-profile.json")
    require(load_json(config_path).get("publish") is False, "build-profile.json does not contain publish=false")

    rows = read_recovery_rows(plan_root / "recovery" / "recovery_index.csv")
    require(any(row["recovery_task_id"] == "R002-001" and row["status"] == "PASS" for row in rows), "recovery_index.csv missing R002-001 PASS")

    for task_id in ("T003", "T004", "T005", "T006"):
        result = load_json(plan_root / "waves" / "wave_003_rerun" / "results" / f"{task_id}.result.json")
        require(result["wave"] == "wave_003_rerun", f"{task_id} was not recorded in wave_003_rerun")
        require(result["task_kind"] == "rerun", f"{task_id} result is not task_kind=rerun")

    for task_id in ("T003", "T004", "T005"):
        result = load_json(plan_root / "waves" / "wave_003_rerun" / "results" / f"{task_id}.result.json")
        require(result["status"] == "DONE", f"{task_id} did not finish DONE")
        require(result["task_execution_status"] == "success", f"{task_id} did not finish success")

    t006 = load_json(plan_root / "waves" / "wave_003_rerun" / "results" / "T006.result.json")
    require(t006["task_execution_status"] == "skipped", "T006 was not skipped")
    require(t006["gate_status"] == "skipped", "T006 gate_status is not skipped")
    require("publish=false" in t006["summary"], "T006 skip summary does not mention publish=false")

    wave3_diagnosis = load_json(plan_root / "waves" / "wave_003_rerun" / "diagnosis.json")
    require(wave3_diagnosis["next_action"] == "write_final_summary", "wave_003 did not request final summary")
    require(final_summary["recoverable_blockers"] == 0, "final_summary still has recoverable blockers")
    require(final_summary["partial_tasks"] == 0, "final_summary still has partial tasks")
    print("[PASS] PD-E2E-001 recovery_wave assertions passed")


def assert_final_blocked(case: dict[str, Any]) -> None:
    print_case_intro(case)
    plan_root, _context_root, final_summary_path = assert_common_case(case)
    final_summary = load_json(final_summary_path)
    require(final_summary["playdown_status"] == "completed_with_final_blockers", "final_summary status is not completed_with_final_blockers")

    result = load_json(plan_root / "waves" / "wave_001_initial" / "results" / "T001.result.json")
    blockers = result.get("blockers") or []
    require(blockers, "final_blocked result missing blocker")
    blocker = blockers[0]
    require(
        blocker["signature"] == "forbidden_path:D:/example-private-workspace/private_project/example-private-client",
        "final_blocked signature mismatch",
    )
    require(blocker["resolution_status"] == "final_blocked", "blocker is not final_blocked")

    require(not (plan_root / "waves" / "wave_002_recovery").exists(), "final_blocked case generated a recovery wave")
    rows = read_recovery_rows(plan_root / "recovery" / "recovery_index.csv")
    require(not rows, "final_blocked case generated recovery_index rows")
    require(not (plan_root / "recovery" / "final-blocker-recovery-tasks.json").exists(), "final_blocked case generated recovery tasks")

    audit = load_json(plan_root / "state" / "final-blocker-audit.json")
    require(audit["audit_status"] == "pass", "final_blocker_audit did not pass")
    require(audit["next_action"] == "write_final_summary", "final_blocker_audit next_action mismatch")
    require(final_summary["final_blocker_audit_status"] == "pass", "final_summary audit status is not pass")
    print("[PASS] PD-E2E-002 final_blocked assertions passed")


def assert_needs_user_decision(case: dict[str, Any]) -> None:
    print_case_intro(case)
    plan_root, _context_root, final_summary_path = assert_common_case(case)
    final_summary = load_json(final_summary_path)
    state = load_json(Path(case["state_path"]))
    require(final_summary["playdown_status"] == "paused_needs_user_decision", "final_summary status is not paused_needs_user_decision")
    require(state["playdown_status"] == "paused_needs_user_decision", "serial_state did not pause")
    require(state["status"] == "blocked", "serial_state status is not blocked while waiting for decision")

    result = load_json(plan_root / "waves" / "wave_001_initial" / "results" / "T001.result.json")
    blockers = result.get("blockers") or []
    require(blockers, "needs_user_decision result missing blocker")
    require(blockers[0]["resolution_status"] == "needs_user_decision", "blocker is not needs_user_decision")

    diagnosis = load_json(plan_root / "waves" / "wave_001_initial" / "diagnosis.json")
    require(diagnosis["next_action"] == "write_decision_request", "diagnosis did not request decision")
    require(not (plan_root / "waves" / "wave_002_recovery").exists(), "needs_user_decision case generated recovery wave")
    decision_request = plan_root / "state" / "decision_request.md"
    require(decision_request.exists(), "decision_request.md missing")
    require("B700" in decision_request.read_text(encoding="utf-8"), "decision_request.md missing blocker id")
    print("[PASS] PD-E2E-003 needs_user_decision assertions passed")


ASSERTIONS = {
    "recovery_wave": assert_recovery_wave,
    "final_blocked": assert_final_blocked,
    "needs_user_decision": assert_needs_user_decision,
}


def assert_negative_checks(manifest: dict[str, Any]) -> None:
    checks = manifest.get("negative_checks")
    require(isinstance(checks, dict), "negative_checks missing from manifest")
    missing_artifact_root = checks.get("missing_artifact_root")
    require(isinstance(missing_artifact_root, dict), "missing_artifact_root negative check missing")
    require(missing_artifact_root.get("result") == "PASS", "missing_artifact_root negative check did not pass")
    require(int(missing_artifact_root.get("returncode") or 0) != 0, "missing_artifact_root negative check returned success")
    require("--artifact-root" not in str(missing_artifact_root.get("command") or ""), "negative check command unexpectedly passed --artifact-root")
    print("[PASS] missing_artifact_root negative check asserted")


def main() -> int:
    parser = argparse.ArgumentParser(description="Assert wuyong-task-playdown E2E selftest outputs")
    parser.add_argument("--case", default="all", choices=sorted(CASE_ALIASES))
    parser.add_argument("--workspace-root", default="")
    args = parser.parse_args()

    try:
        manifest_path = resolve_manifest(args.workspace_root)
        manifest = load_json(manifest_path)
        print(f"[MANIFEST] {manifest_path}")
        assert_negative_checks(manifest)
        selected = select_cases(args.case)
        for case_name in selected:
            case = manifest.get("cases", {}).get(case_name)
            require(case is not None, f"case {case_name} missing from manifest")
            ASSERTIONS[case_name](case)
        print("[PASS] assert_selftests completed")
        return 0
    except AssertionFailure as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[FAIL] unexpected assertion error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
