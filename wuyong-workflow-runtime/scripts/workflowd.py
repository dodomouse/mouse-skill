#!/usr/bin/env python3
from __future__ import annotations

import argparse
import errno
import json
import os
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any


RAW_EVIDENCE_POLICY = "artifact-root-only"
DEFAULT_DRIVER = "auto-host-readonly"


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        repo_root = Path(__file__).resolve().parents[2]
        try:
            rel_path = path.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            raise
        for ref in (f":{rel_path}", f"HEAD:{rel_path}"):
            proc = subprocess.run(["git", "show", ref], cwd=repo_root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            if proc.returncode == 0:
                return proc.stdout
        raise


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


def emit(payload: dict[str, Any], fmt: str) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    ok = {
        "workflowd_started",
        "already-running",
        "background_runtime_unsupported",
        "workflowd_status",
        "workflowd_stopped",
        "not-running",
        "attached",
        "workflowd_tick_complete",
        "workflowd_run_once_complete",
        "workflowd_run_once_busy",
        "auto_agent_driver_required",
        "host_capability_required",
        "planning_required",
    }
    return 0 if payload.get("status") in ok else 1


def fail(code: str, message: str, fmt: str, recoverability: str = "inspect-input") -> int:
    return emit({"status": "FAIL", "error_code": code, "message": message, "recoverability": recoverability}, fmt)


def workflowd_dir(runtime_root: Path) -> Path:
    return runtime_root / "workflowd"


def state_path(runtime_root: Path) -> Path:
    return workflowd_dir(runtime_root) / "workflowd-state.json"


def pid_path(runtime_root: Path) -> Path:
    return workflowd_dir(runtime_root) / "workflowd.pid"


def lock_path(runtime_root: Path) -> Path:
    return workflowd_dir(runtime_root) / "workflowd.lock"


def workflow_run_lock_path(workflow_state: Path) -> Path:
    return workflow_state.with_name(f"{workflow_state.name}.workflowd.run.lock")


def _lock_is_busy(exc: OSError) -> bool:
    if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
        return True
    return os.name == "nt" and int(getattr(exc, "winerror", 0) or 0) in {33, 36}


def _validate_workflow_run_parent_descriptor(path: Path, fd: int) -> None:
    parent = path.parent
    parent_lstat = parent.lstat()
    descriptor_stat = os.fstat(fd)
    if stat.S_ISLNK(parent_lstat.st_mode) or not stat.S_ISDIR(descriptor_stat.st_mode):
        raise ValueError(f"workflow run lock parent is indirect or non-directory: {parent}")
    parent_stat = parent.stat()
    if (parent_stat.st_dev, parent_stat.st_ino) != (descriptor_stat.st_dev, descriptor_stat.st_ino):
        raise ValueError(f"workflow run lock parent changed during open: {parent}")
    if descriptor_stat.st_uid != os.geteuid():
        raise ValueError(f"workflow run lock parent owner mismatch: {parent}")
    if stat.S_IMODE(descriptor_stat.st_mode) & 0o022:
        raise ValueError(f"workflow run lock parent is writable by others: {parent}")


def _open_workflow_run_parent(path: Path) -> int:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path.parent), flags)
    try:
        _validate_workflow_run_parent_descriptor(path, fd)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _validate_workflow_run_lock_descriptor(path: Path, fd: int) -> None:
    path_lstat = path.lstat()
    descriptor_stat = os.fstat(fd)
    if stat.S_ISLNK(path_lstat.st_mode) or not stat.S_ISREG(descriptor_stat.st_mode):
        raise ValueError(f"workflow run lock is indirect or non-regular: {path}")
    path_stat = path.stat()
    if (path_stat.st_dev, path_stat.st_ino) != (descriptor_stat.st_dev, descriptor_stat.st_ino):
        raise ValueError(f"workflow run lock path changed during open: {path}")
    if descriptor_stat.st_nlink != 1:
        raise ValueError(f"workflow run lock must have exactly one link: {path}")
    if os.name != "nt":
        if descriptor_stat.st_uid != os.geteuid():
            raise ValueError(f"workflow run lock owner mismatch: {path}")
        if stat.S_IMODE(descriptor_stat.st_mode) & 0o022:
            raise ValueError(f"workflow run lock is writable by others: {path}")


def _open_workflow_run_lock(path: Path) -> int:
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        fd = os.open(str(path), flags)
    try:
        _validate_workflow_run_lock_descriptor(path, fd)
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def workflow_single_run_claim(workflow_state: Path):
    path = workflow_run_lock_path(workflow_state)
    path.parent.mkdir(parents=True, exist_ok=True)
    parent_fd: int | None = None
    fd: int | None = None
    parent_acquired = False
    acquired = False
    release_errors: list[BaseException] = []
    try:
        if os.name != "nt":
            import fcntl

            parent_fd = _open_workflow_run_parent(path)
            try:
                fcntl.flock(parent_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                parent_acquired = True
            except OSError as exc:
                if not _lock_is_busy(exc):
                    raise
            if not parent_acquired:
                yield False
                return
            _validate_workflow_run_parent_descriptor(path, parent_fd)
        fd = _open_workflow_run_lock(path)
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
            os.fsync(fd)
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError as exc:
            if not _lock_is_busy(exc):
                raise
        if acquired:
            _validate_workflow_run_lock_descriptor(path, fd)
        yield acquired
    finally:
        active_error = sys.exc_info()[0] is not None
        if acquired and fd is not None:
            try:
                _validate_workflow_run_lock_descriptor(path, fd)
            except BaseException as exc:  # noqa: BLE001 - preserve cleanup of both advisory locks.
                release_errors.append(exc)
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except BaseException as exc:  # noqa: BLE001 - continue releasing the parent claim.
                release_errors.append(exc)
        if fd is not None:
            try:
                os.close(fd)
            except BaseException as exc:  # noqa: BLE001 - continue releasing the parent claim.
                release_errors.append(exc)
        if parent_acquired and parent_fd is not None:
            try:
                _validate_workflow_run_parent_descriptor(path, parent_fd)
            except BaseException as exc:  # noqa: BLE001 - still unlock and close the descriptor.
                release_errors.append(exc)
            try:
                import fcntl

                fcntl.flock(parent_fd, fcntl.LOCK_UN)
            except BaseException as exc:  # noqa: BLE001 - still close the descriptor.
                release_errors.append(exc)
        if parent_fd is not None:
            try:
                os.close(parent_fd)
            except BaseException as exc:  # noqa: BLE001 - report after all cleanup attempts.
                release_errors.append(exc)
        if release_errors and not active_error:
            raise release_errors[0]


def stop_path(runtime_root: Path) -> Path:
    return workflowd_dir(runtime_root) / "workflowd.stop"


def auto_driver_path() -> Path:
    return Path(__file__).resolve().with_name("auto_agent_driver.py")


def orchestrator_path() -> Path:
    return Path(__file__).resolve().with_name("workflow_orchestrator.py")


def process_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        return _windows_pid_running(pid)
    probe = subprocess.run(
        ["kill", "-0", str(pid)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return probe.returncode == 0


def _windows_pid_running(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    error_access_denied = 5
    process_query_limited_information = 0x1000
    still_active = 259

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        return ctypes.get_last_error() == error_access_denied
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return True
        return exit_code.value == still_active
    finally:
        kernel32.CloseHandle(handle)


def read_daemon_state(runtime_root: Path) -> dict[str, Any]:
    path = state_path(runtime_root)
    if not path.exists():
        return {}
    payload = load_json(path)
    return payload if isinstance(payload, dict) else {}


def save_daemon_state(runtime_root: Path, payload: dict[str, Any]) -> None:
    payload["updated_at"] = time.time()
    write_json(state_path(runtime_root), payload)


def run_json(cmd: list[str]) -> tuple[int, dict[str, Any]]:
    proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if proc.returncode != 0:
        payload.setdefault("status", "FAIL")
        payload.setdefault("stderr", proc.stderr.strip())
        payload.setdefault("command", " ".join(cmd))
    return proc.returncode, payload


def active_paths(payload: dict[str, Any]) -> list[str]:
    values = payload.get("active_workflows", [])
    if not isinstance(values, list):
        return []
    return [str(item) for item in values if str(item)]


def attach_workflow(workflow_state: Path, runtime_root: Path, driver: str) -> dict[str, Any]:
    runtime_root = runtime_root.resolve()
    workflow_state = workflow_state.resolve()
    if not workflow_state.exists():
        return {
            "status": "planning_required",
            "error_code": "workflow_state_missing",
            "message": str(workflow_state),
            "recoverability": "plan-or-run-dry-workflow-first",
        }
    payload = read_daemon_state(runtime_root)
    workflows = active_paths(payload)
    if str(workflow_state) not in workflows:
        workflows.append(str(workflow_state))
    payload.update(
        {
            "status": "attached",
            "runtime_root": str(runtime_root),
            "driver": payload.get("driver") or driver,
            "active_workflows": workflows,
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
            "auto_commit_policy": "forbidden",
            "auto_push_policy": "forbidden",
            "blocked_reason": payload.get("blocked_reason", ""),
        }
    )
    save_daemon_state(runtime_root, payload)
    return {
        "status": "attached",
        "workflow_state": str(workflow_state),
        "runtime_root": str(runtime_root),
        "active_workflows": workflows,
        "driver": payload["driver"],
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
    }


def pending_prompt_items(
    workflow_state: dict[str, Any],
    state_file: Path,
    delegation_packet: dict[str, Any],
) -> list[dict[str, str]]:
    root = Path(workflow_state.get("workflow_root") or state_file.parent)
    items: list[dict[str, str]] = []
    worker_results = workflow_state.get("worker_results", {})
    worker_results = worker_results if isinstance(worker_results, dict) else {}
    latest_assignments: dict[str, dict[str, Any]] = {}
    assignments = workflow_state.get("worker_assignments", {})
    if isinstance(assignments, dict):
        for assignment in assignments.values():
            if not isinstance(assignment, dict):
                continue
            work_unit_id = str(assignment.get("work_unit_id") or "")
            sequence = int(assignment.get("sequence") or 0)
            if work_unit_id and (work_unit_id not in latest_assignments or sequence >= int(latest_assignments[work_unit_id].get("sequence") or 0)):
                latest_assignments[work_unit_id] = assignment
    packet_workers = {
        str(item.get("work_unit_id") or ""): item
        for item in delegation_packet.get("pending_worker_prompts", [])
        if isinstance(item, dict) and str(item.get("work_unit_id") or "")
    }
    for unit in workflow_state.get("work_units", []):
        if not isinstance(unit, dict):
            continue
        work_unit_id = str(unit.get("work_unit_id") or "")
        if not work_unit_id or work_unit_id in worker_results:
            continue
        assignment = latest_assignments.get(work_unit_id, {})
        assignment_status = str(assignment.get("status") or "")
        if assignment and (assignment.get("result_ingested") or assignment_status in {"inflight", "completed", "stale"} or not assignment.get("requeue_allowed")):
            continue
        packet_item = packet_workers.get(work_unit_id, {})
        prompt = str(packet_item.get("prompt_path") or "")
        assignment_id = str(packet_item.get("assignment_id") or "")
        if prompt and assignment_id:
            items.append(
                {
                    "kind": "worker",
                    "run_id": str(packet_item.get("run_id") or ""),
                    "spawn_request_id": str(packet_item.get("spawn_request_id") or ""),
                    "work_unit_id": work_unit_id,
                    "assignment_id": assignment_id,
                    "result_reference": str(packet_item.get("result_reference") or ""),
                    "prompt": prompt,
                    "expected_result": str(packet_item.get("result_destination_path") or root / "incoming" / "worker_results" / f"{work_unit_id}.json"),
                    "schema": "worker-result",
                    "prompt_contract": "assignment-bound",
                }
            )
    verifier_results = workflow_state.get("verifier_results", {})
    verifier_results = verifier_results if isinstance(verifier_results, dict) else {}
    verifier_prompts = workflow_state.get("verifier_prompts", {})
    verifier_prompts = verifier_prompts if isinstance(verifier_prompts, dict) else {}
    for verifier_id, prompt in verifier_prompts.items():
        verifier_id_text = str(verifier_id)
        if verifier_id_text in verifier_results:
            continue
        items.append(
            {
                "kind": "verifier",
                "work_unit_id": verifier_id_text,
                "prompt": str(prompt),
                "expected_result": str(root / "incoming" / "verifiers" / f"{verifier_id_text}.json"),
                "schema": "verifier-result",
            }
        )
    return items


def count_pending_results(workflow_state: dict[str, Any]) -> int:
    workers = workflow_state.get("work_units", [])
    worker_results = workflow_state.get("worker_results", {})
    verifier_prompts = workflow_state.get("verifier_prompts", {})
    verifier_results = workflow_state.get("verifier_results", {})
    if not isinstance(workers, list):
        workers = []
    if not isinstance(worker_results, dict):
        worker_results = {}
    if not isinstance(verifier_prompts, dict):
        verifier_prompts = {}
    if not isinstance(verifier_results, dict):
        verifier_results = {}
    worker_count = len([u for u in workers if isinstance(u, dict) and str(u.get("work_unit_id") or "") not in worker_results])
    verifier_count = len([key for key in verifier_prompts if str(key) not in verifier_results])
    return worker_count + verifier_count


def maybe_emit_prompts(workflow_state_path: Path, workflow_state: dict[str, Any]) -> dict[str, Any] | None:
    if workflow_state.get("status") != "planned":
        return None
    if workflow_state.get("worker_prompts"):
        return None
    rc, payload = run_json([sys.executable, str(orchestrator_path()), "emit-worker-prompts", "--workflow-state", str(workflow_state_path), "--format", "json"])
    return payload if rc == 0 else payload


def auto_driver_prompt_command(
    command_name: str,
    item: dict[str, str],
    driver: str,
    runtime_root: Path,
    *,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
) -> list[str]:
    command = [
            sys.executable,
            str(auto_driver_path()),
            command_name,
            "--prompt",
            item["prompt"],
            "--expected-result",
            item["expected_result"],
            "--result-schema",
            item["schema"],
            "--driver",
            driver,
            "--runtime-root",
            str(runtime_root),
            "--format",
            "json",
    ]
    if item.get("kind") == "worker" and item.get("assignment_id"):
        command.extend(
            [
                "--expected-run-id",
                item.get("run_id", ""),
                "--expected-spawn-request-id",
                item.get("spawn_request_id", ""),
                "--expected-assignment-id",
                item["assignment_id"],
                "--expected-work-unit-id",
                item.get("work_unit_id", ""),
                "--expected-result-reference",
                item.get("result_reference", ""),
            ]
        )
    if runtime_agent_id:
        command.extend(["--expected-runtime-agent-id", runtime_agent_id])
    if spawn_call_id:
        command.extend(["--expected-spawn-call-id", spawn_call_id])
    return command


def prepare_auto_execution(
    item: dict[str, str],
    driver: str,
    runtime_root: Path,
) -> dict[str, Any]:
    return run_json(
        auto_driver_prompt_command(
            "prepare-prompt",
            item,
            driver,
            runtime_root,
        )
    )[1]


def auto_execute_prompt(
    item: dict[str, str],
    driver: str,
    runtime_root: Path,
    *,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
) -> dict[str, Any]:
    return run_json(
        auto_driver_prompt_command(
            "run-prompt",
            item,
            driver,
            runtime_root,
            runtime_agent_id=runtime_agent_id,
            spawn_call_id=spawn_call_id,
        )
    )[1]


def record_dispatched_assignment(
    workflow_state_path: Path,
    item: dict[str, str],
    *,
    runtime_agent_id: str = "",
    spawn_call_id: str = "",
) -> dict[str, Any]:
    command = [
        sys.executable,
        str(orchestrator_path()),
        "record-worker-assignment-event",
        "--workflow-state",
        str(workflow_state_path),
        "--event",
        "dispatched",
        "--work-unit-id",
        item["work_unit_id"],
        "--assignment-id",
        item["assignment_id"],
        "--dispatch-method",
        "auto-driver",
        "--format",
        "json",
    ]
    if runtime_agent_id:
        command.extend(["--runtime-agent-id", runtime_agent_id])
    if spawn_call_id:
        command.extend(["--spawn-call-id", spawn_call_id])
    return run_json(command)[1]


def dispatch_auto_prompt(
    workflow_state_path: Path,
    item: dict[str, str],
    driver: str,
    runtime_root: Path,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    prepared = prepare_auto_execution(item, driver, runtime_root)
    if prepared.get("status") != "agent_execution_prepared":
        return prepared, None
    runtime_agent_id = str(prepared.get("runtime_agent_id") or "")
    spawn_call_id = str(prepared.get("spawn_call_id") or "")
    if bool(runtime_agent_id) == bool(spawn_call_id):
        return (
            {
                "status": "agent_execution_blocked",
                "error_code": "invalid_prepared_agent_identity",
                "message": "prepared execution requires exactly one runtime_agent_id or spawn_call_id",
                "recoverability": "repair-auto-agent-driver",
                "verified_completion": False,
            },
            None,
        )
    assignment_event: dict[str, Any] | None = None
    if item.get("kind") == "worker":
        assignment_event = record_dispatched_assignment(
            workflow_state_path,
            item,
            runtime_agent_id=runtime_agent_id,
            spawn_call_id=spawn_call_id,
        )
        if assignment_event.get("status") != "assignment_event_recorded":
            return (
                {
                    "status": "agent_execution_blocked",
                    "error_code": str(
                        assignment_event.get("error_code")
                        or "assignment_bind_failed"
                    ),
                    "message": str(
                        assignment_event.get("message")
                        or "Foundation bind and workflow mirror failed"
                    ),
                    "recoverability": str(
                        assignment_event.get("recoverability")
                        or "repair-assignment-binding-and-retry"
                    ),
                    "runtime_agent_id": runtime_agent_id,
                    "spawn_call_id": spawn_call_id,
                    "verified_completion": False,
                },
                assignment_event,
            )
    return (
        auto_execute_prompt(
            item,
            driver,
            runtime_root,
            runtime_agent_id=runtime_agent_id,
            spawn_call_id=spawn_call_id,
        ),
        assignment_event,
    )


def ingest_ready_result(workflow_state_path: Path, item: dict[str, str]) -> dict[str, Any]:
    command = "ingest-worker-result" if item["kind"] == "worker" else "ingest-verifier-result"
    return run_json(
        [
            sys.executable,
            str(orchestrator_path()),
            command,
            "--workflow-state",
            str(workflow_state_path),
            "--result",
            item["expected_result"],
            "--format",
            "json",
        ]
    )[1]


def retry_awaiting_worker_results(
    workflow_state_path: Path,
    delegation_packet: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    ingested: list[dict[str, Any]] = []
    awaiting = delegation_packet.get("awaiting_worker_results", [])
    if not isinstance(awaiting, list):
        return ingested, None
    for raw_item in awaiting:
        if not isinstance(raw_item, dict):
            continue
        assignment_status = str(raw_item.get("assignment_status") or "")
        if assignment_status == "stale" or assignment_status not in {"inflight", "completed"}:
            continue
        result_path = Path(str(raw_item.get("result_destination_path") or ""))
        if not result_path.is_file():
            continue
        intake_result = ingest_ready_result(
            workflow_state_path,
            {
                "kind": "worker",
                "expected_result": str(result_path),
            },
        )
        ingested.append(intake_result)
        if intake_result.get("status") == "FAIL":
            return ingested, {
                "status": "workflowd_result_intake_failed",
                "failed_step": "retry-awaiting-worker-result",
                "result": intake_result,
            }
    return ingested, None


def deterministic_state_step(workflow_state_path: Path, workflow_state: dict[str, Any]) -> dict[str, Any] | None:
    status = str(workflow_state.get("status") or "")
    worker_results = workflow_state.get("worker_results", {})
    work_units = workflow_state.get("work_units", [])
    worker_results = worker_results if isinstance(worker_results, dict) else {}
    work_units = work_units if isinstance(work_units, list) else []
    workers_complete = len(worker_results) == len(work_units)
    if workers_complete and status == "worker_results_collected" and not workflow_state.get("finding_index_path"):
        return run_json([sys.executable, str(orchestrator_path()), "build-finding-index", "--workflow-state", str(workflow_state_path), "--format", "json"])[1]
    if workers_complete and workflow_state.get("finding_index_path") and not workflow_state.get("verifier_prompts"):
        return run_json([sys.executable, str(orchestrator_path()), "build-verifier-wave", "--workflow-state", str(workflow_state_path), "--format", "json"])[1]
    if status in {"verifier_results_collected", "verifier_results_partial"} and not workflow_state.get("synthesis_path"):
        run_json([sys.executable, str(orchestrator_path()), "build-evidence-ledger", "--workflow-state", str(workflow_state_path), "--format", "json"])
        run_json([sys.executable, str(orchestrator_path()), "build-conflict-matrix", "--workflow-state", str(workflow_state_path), "--format", "json"])
        return run_json([sys.executable, str(orchestrator_path()), "synthesize", "--workflow-state", str(workflow_state_path), "--format", "json"])[1]
    return None


def loop_step(workflow_state_path: Path, workflow_state: dict[str, Any]) -> dict[str, Any] | None:
    if not workflow_state.get("loop_policy"):
        return None
    rc, status = run_json([sys.executable, str(orchestrator_path()), "loop-status", "--workflow-state", str(workflow_state_path), "--format", "json"])
    if rc != 0:
        return status
    action = str(status.get("next_action") or "")
    latest = str(status.get("latest_iteration") or "")
    if action == "initialize-loop":
        return run_json([sys.executable, str(orchestrator_path()), "initialize-loop", "--workflow-state", str(workflow_state_path), "--format", "json"])[1]
    if action == "plan-next-iteration":
        return run_json([sys.executable, str(orchestrator_path()), "plan-next-iteration", "--workflow-state", str(workflow_state_path), "--format", "json"])[1]
    if action == "export-loop-delegation" and latest:
        return run_json([sys.executable, str(orchestrator_path()), "export-loop-delegation", "--workflow-state", str(workflow_state_path), "--iteration-id", latest, "--format", "json"])[1]
    if action == "evaluate-loop-iteration" and latest:
        return run_json([sys.executable, str(orchestrator_path()), "evaluate-loop-iteration", "--workflow-state", str(workflow_state_path), "--iteration-id", latest, "--format", "json"])[1]
    if action == "synthesize-loop":
        return run_json([sys.executable, str(orchestrator_path()), "synthesize-loop", "--workflow-state", str(workflow_state_path), "--format", "json"])[1]
    return None


def run_once(workflow_state_path: Path, runtime_root: Path, driver: str) -> dict[str, Any]:
    runtime_root = runtime_root.resolve()
    workflow_state_path = workflow_state_path.resolve()
    if not workflow_state_path.exists():
        return {
            "status": "planning_required",
            "error_code": "workflow_state_missing",
            "message": str(workflow_state_path),
            "recoverability": "plan-or-run-dry-workflow-first",
        }
    claimed_execution_started = False
    try:
        with workflow_single_run_claim(workflow_state_path) as acquired:
            if not acquired:
                return {
                    "status": "workflowd_run_once_busy",
                    "error_code": "workflow_single_run_claim_busy",
                    "message": str(workflow_state_path),
                    "recoverability": "retry-after-active-run",
                    "workflow_state": str(workflow_state_path),
                    "workflow_run_lock": str(workflow_run_lock_path(workflow_state_path)),
                    "driver": driver,
                    "pending_agents": 0,
                    "pending_results": 0,
                    "ingested_results": [],
                    "assignment_events": [],
                    "driver_results": [],
                    "deterministic_step": {},
                    "loop_step": {},
                    "blocked_reason": "workflow_single_run_claim_busy",
                    "next_action": "retry-after-active-run",
                    "recommended_command": "",
                    "raw_evidence_policy": RAW_EVIDENCE_POLICY,
                    "verified_completion": False,
                }
            claimed_execution_started = True
            return _run_once_claimed(workflow_state_path, runtime_root, driver)
    except (OSError, ValueError) as exc:
        if claimed_execution_started:
            raise
        return {
            "status": "workflowd_run_once_claim_failed",
            "error_code": "workflow_single_run_claim_failed",
            "message": str(exc),
            "recoverability": "repair-workflow-run-lock-and-retry",
            "workflow_state": str(workflow_state_path),
            "workflow_run_lock": str(workflow_run_lock_path(workflow_state_path)),
            "driver": driver,
            "pending_agents": 0,
            "pending_results": 0,
            "ingested_results": [],
            "assignment_events": [],
            "driver_results": [],
            "deterministic_step": {},
            "loop_step": {},
            "blocked_reason": "workflow_single_run_claim_failed",
            "next_action": "repair-workflow-run-lock-and-retry",
            "recommended_command": "",
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
            "verified_completion": False,
        }


def _run_once_claimed(workflow_state_path: Path, runtime_root: Path, driver: str) -> dict[str, Any]:
    runtime_root = runtime_root.resolve()
    workflow_state_path = workflow_state_path.resolve()
    if not workflow_state_path.exists():
        return {
            "status": "planning_required",
            "error_code": "workflow_state_missing",
            "message": str(workflow_state_path),
            "recoverability": "plan-or-run-dry-workflow-first",
        }
    workflow_state = load_json(workflow_state_path)
    if not isinstance(workflow_state, dict):
        return {"status": "planning_required", "error_code": "workflow_state_invalid", "message": str(workflow_state_path)}
    emitted = maybe_emit_prompts(workflow_state_path, workflow_state)
    if emitted:
        workflow_state = load_json(workflow_state_path)
    packet_rc, delegation_packet = run_json(
        [sys.executable, str(orchestrator_path()), "export-host-delegation-packet", "--workflow-state", str(workflow_state_path), "--format", "json"]
    )
    packet_status = str(delegation_packet.get("status") or "") if isinstance(delegation_packet, dict) else ""
    if packet_rc != 0 or packet_status != "host_delegation_packet_ready":
        return {
            "status": "workflowd_packet_export_failed",
            "error_code": "host_delegation_packet_export_failed",
            "message": str(delegation_packet.get("message") or "host delegation packet export failed") if isinstance(delegation_packet, dict) else "host delegation packet export failed",
            "recoverability": str(delegation_packet.get("recoverability") or "inspect-workflow-state-and-retry") if isinstance(delegation_packet, dict) else "inspect-workflow-state-and-retry",
            "workflow_state": str(workflow_state_path),
            "driver": driver,
            "packet_exit_code": packet_rc,
            "packet_status": packet_status,
            "packet_error_code": str(delegation_packet.get("error_code") or "") if isinstance(delegation_packet, dict) else "",
            "pending_agents": 0,
            "pending_results": count_pending_results(workflow_state),
            "ingested_results": [],
            "assignment_events": [],
            "driver_results": [],
            "deterministic_step": {},
            "loop_step": {},
            "blocked_reason": "workflowd_packet_export_failed",
            "next_action": "retry-host-delegation-packet-export",
            "recommended_command": "",
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
            "verified_completion": False,
        }
    driver_results: list[dict[str, Any]] = []
    ingested_results: list[dict[str, Any]] = []
    assignment_events: list[dict[str, Any]] = []
    blocked_reason = ""
    retried_results, step_failure = retry_awaiting_worker_results(workflow_state_path, delegation_packet)
    ingested_results.extend(retried_results)
    if retried_results:
        workflow_state = load_json(workflow_state_path)
    prompt_items = pending_prompt_items(workflow_state, workflow_state_path, delegation_packet) if step_failure is None else []
    for item in prompt_items:
        result, assignment_event = dispatch_auto_prompt(
            workflow_state_path,
            item,
            driver,
            runtime_root,
        )
        driver_results.append({"work_unit_id": item["work_unit_id"], "kind": item["kind"], "driver_result": result})
        if assignment_event is not None:
            assignment_events.append({"work_unit_id": item["work_unit_id"], "assignment_event": assignment_event})
            if assignment_event.get("status") != "assignment_event_recorded":
                step_failure = {
                    "status": "workflowd_assignment_event_failed",
                    "failed_step": "record-worker-assignment-event",
                    "result": assignment_event,
                }
                break
        if result.get("status") == "agent_result_ready":
            intake_result = ingest_ready_result(workflow_state_path, item)
            ingested_results.append(intake_result)
            if intake_result.get("status") == "FAIL":
                step_failure = {
                    "status": "workflowd_result_intake_failed",
                    "failed_step": "ingest-worker-result" if item["kind"] == "worker" else "ingest-verifier-result",
                    "result": intake_result,
                }
                break
        elif result.get("status") in {"host_capability_required", "agent_execution_blocked"} and not blocked_reason:
            blocked_reason = str(result.get("status"))
    workflow_state = load_json(workflow_state_path)
    if step_failure:
        failure_result = step_failure.get("result") if isinstance(step_failure.get("result"), dict) else {}
        failure_status = str(step_failure.get("status") or "workflowd_run_once_failed")
        return {
            "status": failure_status,
            "error_code": str(failure_result.get("error_code") or "workflowd_step_failed"),
            "message": str(failure_result.get("message") or step_failure.get("failed_step") or "workflowd step failed"),
            "recoverability": str(failure_result.get("recoverability") or "inspect-failed-step-and-retry"),
            "failed_step": str(step_failure.get("failed_step") or ""),
            "workflow_state": str(workflow_state_path),
            "driver": driver,
            "pending_agents": len(prompt_items),
            "pending_results": count_pending_results(workflow_state),
            "ingested_results": ingested_results,
            "assignment_events": assignment_events,
            "driver_results": driver_results,
            "deterministic_step": {},
            "loop_step": {},
            "blocked_reason": failure_status,
            "next_action": "repair-awaiting-result-and-retry" if step_failure.get("failed_step") == "retry-awaiting-worker-result" else "inspect-failed-step-and-retry",
            "recommended_command": "",
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
            "verified_completion": False,
        }
    deterministic = deterministic_state_step(workflow_state_path, workflow_state)
    workflow_state = load_json(workflow_state_path)
    loop = loop_step(workflow_state_path, workflow_state)
    next_action = run_json([sys.executable, str(orchestrator_path()), "next-action", "--workflow-state", str(workflow_state_path), "--format", "json"])[1]
    status_value = "auto_agent_driver_required" if blocked_reason else "workflowd_run_once_complete"
    return {
        "status": status_value,
        "workflow_state": str(workflow_state_path),
        "driver": driver,
        "pending_agents": len(prompt_items),
        "pending_results": count_pending_results(workflow_state),
        "ingested_results": ingested_results,
        "assignment_events": assignment_events,
        "driver_results": driver_results,
        "deterministic_step": deterministic or {},
        "loop_step": loop or {},
        "blocked_reason": blocked_reason,
        "next_action": next_action.get("next_action", ""),
        "recommended_command": next_action.get("recommended_command", ""),
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
        "verified_completion": False,
    }


def status(runtime_root: Path) -> dict[str, Any]:
    runtime_root = runtime_root.resolve()
    payload = read_daemon_state(runtime_root)
    pid = int(payload.get("pid") or 0) if payload else 0
    workflows = active_paths(payload)
    pending = 0
    for item in workflows:
        path = Path(item)
        if path.exists():
            state = load_json(path)
            if isinstance(state, dict):
                pending += count_pending_results(state)
    return {
        "status": "workflowd_status",
        "running": process_running(pid),
        "pid": pid,
        "active_workflows": workflows,
        "last_tick": payload.get("last_tick", ""),
        "driver": payload.get("driver", DEFAULT_DRIVER),
        "blocked_reason": payload.get("blocked_reason", ""),
        "pending_agents": pending,
        "pending_results": pending,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
        "runtime_root": str(runtime_root),
    }


def start(args: argparse.Namespace) -> dict[str, Any]:
    runtime_root = Path(args.runtime_root).resolve()
    workflow_state = Path(args.workflow_state).resolve()
    current = read_daemon_state(runtime_root)
    pid = int(current.get("pid") or 0) if current else 0
    if process_running(pid):
        return {**status(runtime_root), "status": "already-running"}
    attach = attach_workflow(workflow_state, runtime_root, args.driver)
    if attach.get("status") != "attached":
        return attach
    if os.name == "nt":
        return {
            "status": "background_runtime_unsupported",
            "runtime_root": str(runtime_root),
            "workflow_state": str(workflow_state),
            "driver": args.driver,
            "recoverability": "use-run-once-or-external-scheduler-tick",
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
        }
    workflowd_dir(runtime_root).mkdir(parents=True, exist_ok=True)
    stop = stop_path(runtime_root)
    if stop.exists():
        stop.unlink()
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "_daemon-loop",
        "--runtime-root",
        str(runtime_root),
        "--driver",
        args.driver,
        "--format",
        "json",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    payload = read_daemon_state(runtime_root)
    payload.update(
        {
            "status": "workflowd_started",
            "pid": proc.pid,
            "driver": args.driver,
            "runtime_root": str(runtime_root),
            "active_workflows": active_paths(payload),
            "started_at": time.time(),
            "last_tick": "",
            "blocked_reason": "",
            "raw_evidence_policy": RAW_EVIDENCE_POLICY,
        }
    )
    save_daemon_state(runtime_root, payload)
    write_json(lock_path(runtime_root), {"pid": proc.pid, "runtime_root": str(runtime_root), "created_at": time.time()})
    pid_path(runtime_root).write_text(str(proc.pid) + "\n", encoding="utf-8")
    return {**status(runtime_root), "status": "workflowd_started", "workflow_state": str(workflow_state)}


def stop(runtime_root: Path) -> dict[str, Any]:
    runtime_root = runtime_root.resolve()
    payload = read_daemon_state(runtime_root)
    pid = int(payload.get("pid") or 0) if payload else 0
    if not process_running(pid):
        return {"status": "not-running", "pid": pid, "runtime_root": str(runtime_root), "raw_evidence_policy": RAW_EVIDENCE_POLICY}
    stop_path(runtime_root).parent.mkdir(parents=True, exist_ok=True)
    stop_path(runtime_root).write_text("stop\n", encoding="utf-8")
    payload["stop_requested"] = True
    payload["blocked_reason"] = ""
    save_daemon_state(runtime_root, payload)
    return {"status": "workflowd_stopped", "pid": pid, "runtime_root": str(runtime_root), "raw_evidence_policy": RAW_EVIDENCE_POLICY}


def tick(runtime_root: Path, driver: str) -> dict[str, Any]:
    runtime_root = runtime_root.resolve()
    payload = read_daemon_state(runtime_root)
    results: list[dict[str, Any]] = []
    blocked_reason = ""
    failed_result: dict[str, Any] | None = None
    for item in active_paths(payload):
        result = run_once(Path(item), runtime_root, driver or str(payload.get("driver") or DEFAULT_DRIVER))
        results.append(result)
        if result.get("blocked_reason") and not blocked_reason:
            blocked_reason = str(result.get("blocked_reason"))
        if str(result.get("status") or "").endswith("_failed"):
            failed_result = result
            break
    payload["last_tick"] = time.time()
    payload["blocked_reason"] = blocked_reason
    payload["driver"] = driver or payload.get("driver") or DEFAULT_DRIVER
    save_daemon_state(runtime_root, payload)
    return {
        "status": "workflowd_tick_failed" if failed_result else "workflowd_tick_complete",
        "error_code": str((failed_result or {}).get("error_code") or ""),
        "message": str((failed_result or {}).get("message") or ""),
        "recoverability": str((failed_result or {}).get("recoverability") or ""),
        "runtime_root": str(runtime_root),
        "active_workflows": active_paths(payload),
        "results": results,
        "blocked_reason": blocked_reason,
        "raw_evidence_policy": RAW_EVIDENCE_POLICY,
        "verified_completion": False,
    }


def daemon_loop(runtime_root: Path, driver: str) -> int:
    runtime_root = runtime_root.resolve()
    payload = read_daemon_state(runtime_root)
    payload.update({"pid": os.getpid(), "driver": driver, "runtime_root": str(runtime_root), "raw_evidence_policy": RAW_EVIDENCE_POLICY})
    save_daemon_state(runtime_root, payload)
    while not stop_path(runtime_root).exists():
        tick(runtime_root, driver)
        time.sleep(2.0)
    payload = read_daemon_state(runtime_root)
    payload["stopped_at"] = time.time()
    payload["pid"] = 0
    payload["stop_requested"] = False
    save_daemon_state(runtime_root, payload)
    return 0


def main() -> int:
    argv = sys.argv[1:]
    if "--format" in argv:
        idx = argv.index("--format")
        if idx + 1 < len(argv):
            value = argv[idx + 1]
            del argv[idx : idx + 2]
            argv = ["--format", value, *argv]
    parser = argparse.ArgumentParser(prog="workflowd.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    sub = parser.add_subparsers(dest="cmd")

    start_cmd = sub.add_parser("start")
    start_cmd.add_argument("--workflow-state", required=True)
    start_cmd.add_argument("--runtime-root", required=True)
    start_cmd.add_argument("--driver", default=DEFAULT_DRIVER)

    run_once_cmd = sub.add_parser("run-once")
    run_once_cmd.add_argument("--workflow-state", required=True)
    run_once_cmd.add_argument("--runtime-root", required=True)
    run_once_cmd.add_argument("--driver", default=DEFAULT_DRIVER)

    status_cmd = sub.add_parser("status")
    status_cmd.add_argument("--runtime-root", required=True)

    stop_cmd = sub.add_parser("stop")
    stop_cmd.add_argument("--runtime-root", required=True)

    tick_cmd = sub.add_parser("tick")
    tick_cmd.add_argument("--runtime-root", required=True)
    tick_cmd.add_argument("--driver", default=DEFAULT_DRIVER)

    attach_cmd = sub.add_parser("attach")
    attach_cmd.add_argument("--workflow-state", required=True)
    attach_cmd.add_argument("--runtime-root", required=True)
    attach_cmd.add_argument("--driver", default=DEFAULT_DRIVER)

    loop_cmd = sub.add_parser("_daemon-loop")
    loop_cmd.add_argument("--runtime-root", required=True)
    loop_cmd.add_argument("--driver", default=DEFAULT_DRIVER)

    args = parser.parse_args(argv)
    try:
        if args.cmd == "start":
            return emit(start(args), args.format)
        if args.cmd == "run-once":
            return emit(run_once(Path(args.workflow_state), Path(args.runtime_root), args.driver), args.format)
        if args.cmd == "status":
            return emit(status(Path(args.runtime_root)), args.format)
        if args.cmd == "stop":
            return emit(stop(Path(args.runtime_root)), args.format)
        if args.cmd == "tick":
            return emit(tick(Path(args.runtime_root), args.driver), args.format)
        if args.cmd == "attach":
            return emit(attach_workflow(Path(args.workflow_state), Path(args.runtime_root), args.driver), args.format)
        if args.cmd == "_daemon-loop":
            return daemon_loop(Path(args.runtime_root), args.driver)
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return fail("workflowd_exception", str(exc), args.format)
    return fail("unknown_command", "Unsupported workflowd command", args.format)


if __name__ == "__main__":
    raise SystemExit(main())
