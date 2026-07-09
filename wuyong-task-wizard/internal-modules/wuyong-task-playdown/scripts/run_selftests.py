from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any


SKILL_DIR = Path(__file__).resolve().parents[1]
TOOL = SKILL_DIR / "scripts" / "tool.py"
DEFAULT_ARTIFACT_ROOT = SKILL_DIR / "selftests" / "_artifacts"
WORKER_ID = "workerA"
WORKER_MODE = "one_shot_file_bus"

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


class SelftestError(RuntimeError):
    pass


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def timestamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def text_write(path: Path, content: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    if executable:
        path.chmod(path.stat().st_mode | 0o755)


def json_load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sh_join(parts: list[str]) -> str:
    import shlex

    return " ".join(shlex.quote(str(part)) for part in parts)


def parse_json_block(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not match:
        raise SelftestError(f"JSON code block not found: {path}")
    return json.loads(match.group(1))


def render_task_markdown(spec: dict[str, Any]) -> str:
    return f"""# {spec["task_id"]} {spec["title"]}

## Task Spec JSON

```json
{json.dumps(spec, ensure_ascii=False, indent=2)}
```

## Goal

- {spec.get("goal", "")}

## PASS Criteria

- {spec.get("pass_criteria", "")}
"""


def render_gate_markdown(spec: dict[str, Any]) -> str:
    checks = "\n".join(f"- {item}" for item in spec.get("acceptance_criteria", []))
    verification = "\n".join(f"- {item}" for item in spec.get("verification", []))
    return f"""# {spec["task_id"]} Gate

## PASS Gate

{checks}

## Verification

{verification}

## Failure Rule

- Worker result alone is not PASS. Supervisor must evaluate gate_status, task_execution_status, and blockers.
"""


def phase_protocol() -> dict[str, str]:
    return {
        "phase_1_prepare": "validate inputs, dependencies, and path boundaries",
        "phase_2_execute": "perform only the current task",
        "phase_3_finalize": "write report, evidence, and exactly one result.json",
    }


def default_failure_policy() -> dict[str, Any]:
    return {"max_ralph_rounds": 3, "env_failure_status": "ENV_BLOCKED"}


def worker_exit_policy() -> dict[str, bool]:
    return {"exit_after_result": True, "do_not_poll_next_task": True}


class Recorder:
    def __init__(self, case_name: str, case_id: str, case_root: Path) -> None:
        self.case_name = case_name
        self.case_id = case_id
        self.case_root = case_root
        self.commands: list[str] = []
        self.result_paths: dict[str, str] = {}
        self.evidence_paths: list[str] = []
        self.wave_paths: dict[str, str] = {}
        self.failure_reason = ""

    def command(self, command: list[str]) -> None:
        line = sh_join(command)
        self.commands.append(line)
        print(f"[COMMAND] {line}")

    def result(self, label: str, path: Path) -> None:
        self.result_paths[label] = str(path.resolve())

    def evidence(self, path: Path) -> None:
        value = str(path.resolve())
        if value not in self.evidence_paths:
            self.evidence_paths.append(value)

    def wave(self, wave: str, path: Path) -> None:
        self.wave_paths[wave] = str(path.resolve())


class SupervisorHarness:
    def __init__(self, case_name: str, case_root: Path, recorder: Recorder) -> None:
        self.case_name = case_name
        self.case_root = case_root.resolve()
        self.recorder = recorder
        self.implementation_root = self.case_root / "implementation"
        self.context_root = self.case_root / "context"
        self.knowledge_root = self.case_root / "knowledge"
        self.artifact_root = self.case_root / "artifacts"
        self.plan_root = self.implementation_root / "playdown"
        self.state_path = self.plan_root / "serial_state.json"
        self.worker_bus_root = self.plan_root / "worker_bus" / WORKER_ID

    def run_tool(self, *args: str) -> dict[str, Any]:
        command = [sys.executable, str(TOOL), *args]
        self.recorder.command(command)
        completed = subprocess.run(
            command,
            cwd=str(SKILL_DIR.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if completed.returncode != 0:
            raise SelftestError(
                f"tool.py {' '.join(args[:1])} failed with code {completed.returncode}: {completed.stderr.strip()}"
            )
        stdout = completed.stdout.strip()
        if not stdout:
            return {}
        try:
            return json.loads(stdout)
        except json.JSONDecodeError:
            return {"stdout": stdout}

    def init(self, plan_name: str) -> None:
        for path in (self.implementation_root, self.context_root, self.knowledge_root, self.artifact_root):
            path.mkdir(parents=True, exist_ok=True)
        text_write(self.knowledge_root / "README.md", f"# Selftest Knowledge\n\ncase={self.case_name}\n")
        self.run_tool(
            "init",
            "--state",
            str(self.state_path),
            "--plan-name",
            plan_name,
            "--implementation-root",
            str(self.implementation_root),
            "--context-root",
            str(self.context_root),
            "--knowledge-root",
            str(self.knowledge_root),
            "--artifact-root",
            str(self.artifact_root),
        )

    def ingest_task_plan(self, tasks: list[dict[str, Any]], plan_name: str) -> None:
        payload = {"plan_name": plan_name, "execution_allowed": False, "tasks": tasks}
        task_plan = self.plan_root / "TASK_PLAN-input.md"
        text_write(task_plan, "# TASK_PLAN\n\n```json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```\n")
        self.run_tool("ingest-task-plan", "--state", str(self.state_path), "--task-plan", str(task_plan))
        self.run_tool("set-execution-allowed", "--state", str(self.state_path), "--allowed", "true")

    @contextmanager
    def supervisor_state_lock(self):
        lock_path = self.plan_root / "locks" / "serial.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"owner": "selftest-supervisor", "pid": os.getpid(), "acquired_at": utc_now()}
        while True:
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
                break
            except FileExistsError:
                age = time.time() - lock_path.stat().st_mtime
                if age > 60:
                    lock_path.unlink(missing_ok=True)
                    continue
                raise SelftestError(f"serial.lock exists and is not stale: {lock_path}")
        try:
            yield
        finally:
            lock_path.unlink(missing_ok=True)

    def update_state(self, mutator) -> None:
        with self.supervisor_state_lock():
            data = json_load(self.state_path)
            mutator(data)
            data["updated_at"] = utc_now()
            json_dump(self.state_path, data)

    def set_current_task(self, task_id: str, status: str = "running") -> None:
        def mutate(data: dict[str, Any]) -> None:
            data["current_task"] = task_id
            data["next_task"] = task_id
            data["status"] = status

        self.update_state(mutate)

    def add_task_spec(self, spec: dict[str, Any]) -> None:
        text_write(self.plan_root / "serial_tasks" / f"{spec['task_id']}.md", render_task_markdown(spec))
        text_write(self.plan_root / "gates" / f"{spec['task_id']}.gate.md", render_gate_markdown(spec))
        text_write(self.plan_root / "prompts" / f"{spec['task_id']}.md", f"# {spec['task_id']} {spec['title']}\n")

    def update_existing_task_kind(self, task_id: str, task_kind: str) -> None:
        path = self.plan_root / "serial_tasks" / f"{task_id}.md"
        spec = parse_json_block(path)
        spec["task_kind"] = task_kind
        self.add_task_spec(spec)

    def create_wave(self, wave_type: str) -> str:
        output = self.run_tool("create-wave", "--state", str(self.state_path), "--wave-type", wave_type)
        wave = str(output["wave"])
        self.recorder.wave(wave, self.plan_root / "waves" / wave)
        return wave

    def diagnose_wave(self, wave: str | None = None) -> dict[str, Any]:
        args = ["diagnose-wave", "--state", str(self.state_path)]
        if wave:
            args.extend(["--wave", wave])
        return self.run_tool(*args)

    def dispatch(self, task_id: str) -> dict[str, Any]:
        return self.run_tool("dispatch-worker-task", "--state", str(self.state_path), "--task-id", task_id)

    def accept_worker_result(self, result: dict[str, Any], next_task: str = "") -> None:
        report_path = str(result["report_path"])
        blockers = result.get("blockers") or []
        if result["status"] == "DONE":
            self.run_tool(
                "pass-task",
                "--state",
                str(self.state_path),
                "--task-id",
                result["task_id"],
                "--summary",
                result["summary"],
                "--report-path",
                report_path,
                "--next-task",
                next_task,
                "--gate-status",
                result.get("gate_status", "pass"),
                "--task-execution-status",
                result["task_execution_status"],
                "--blockers-json",
                json.dumps(blockers, ensure_ascii=False),
                "--wave",
                result["wave"],
            )
        else:
            self.run_tool(
                "fail-task",
                "--state",
                str(self.state_path),
                "--task-id",
                result["task_id"],
                "--summary",
                result["summary"],
                "--report-path",
                report_path,
                "--failure-type",
                result.get("failure_type", "ENV_BLOCKED"),
                "--gate-status",
                result.get("gate_status", "fail"),
                "--task-execution-status",
                result["task_execution_status"],
                "--blockers-json",
                json.dumps(blockers, ensure_ascii=False),
                "--wave",
                result["wave"],
            )
        self._clear_worker_running_task(result["task_id"])

    def _clear_worker_running_task(self, task_id: str) -> None:
        running = self.worker_bus_root / "inbox" / "running" / f"{task_id}.task.json"
        if running.exists():
            archive = self.worker_bus_root / "logs" / task_id / f"{task_id}.task.json"
            archive.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(running), str(archive))
        json_dump(
            self.worker_bus_root / "worker_state.json",
            {
                "worker_id": WORKER_ID,
                "worker_mode": WORKER_MODE,
                "status": "IDLE",
                "current_task": None,
                "updated_at": utc_now(),
            },
        )
        json_dump(
            self.worker_bus_root / "heartbeat.json",
            {
                "worker": WORKER_ID,
                "worker_mode": WORKER_MODE,
                "status": "IDLE",
                "task_id": None,
                "updated_at": utc_now(),
            },
        )

    def final_blocker_audit(self) -> dict[str, Any]:
        return self.run_tool("final-blocker-audit", "--state", str(self.state_path))

    def write_final_summary(self, playdown_status: str, summary: str) -> dict[str, Any]:
        return self.run_tool(
            "write-final-summary",
            "--state",
            str(self.state_path),
            "--playdown-status",
            playdown_status,
            "--summary",
            summary,
        )

    def write_decision_request(self, blocker_id: str, affected_tasks: list[str], reason: str) -> dict[str, Any]:
        return self.run_tool(
            "write-decision-request",
            "--state",
            str(self.state_path),
            "--blocker-id",
            blocker_id,
            "--affected-tasks",
            ",".join(affected_tasks),
            "--reason",
            reason,
            "--options",
            "1. provide approval; 2. change constraints; 3. stop execution",
            "--recommendation",
            "Pause and wait for explicit user decision.",
        )

    def write_recovery_index(self, rows: list[dict[str, Any]]) -> None:
        path = self.plan_root / "recovery" / "recovery_index.csv"
        fieldnames = [
            "recovery_task_id",
            "task_kind",
            "source_blocker_id",
            "blocker_signature",
            "affected_tasks",
            "wave",
            "status",
        ]
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                payload = dict(row)
                if isinstance(payload.get("affected_tasks"), list):
                    payload["affected_tasks"] = "|".join(payload["affected_tasks"])
                writer.writerow(payload)


def initial_tasks() -> list[dict[str, Any]]:
    base: list[dict[str, Any]] = []
    titles = {
        "T001": "Create selftest workspace inputs",
        "T002": "Prepare build source",
        "T003": "Build with required profile",
        "T004": "Run validation suite",
        "T005": "Package artifact",
        "T006": "Publish artifact when enabled",
    }
    for index in range(1, 7):
        task_id = f"T{index:03d}"
        base.append(
            {
                "task_id": task_id,
                "title": titles[task_id],
                "owner": WORKER_ID,
                "goal": f"Run {task_id} in the selftest task chain.",
                "pass_criteria": f"{task_id} writes report, evidence, and result.json.",
                "acceptance_criteria": [
                    "Worker uses prepare / execute / finalize phase reporting.",
                    "Worker writes exactly one result.json and exits.",
                ],
                "verification": [
                    f"Inspect wave result for {task_id}.",
                    f"Inspect context evidence for {task_id}.",
                ],
                "weight": 10,
            }
        )
    return base


def recovery_task_spec(harness: SupervisorHarness, blocker: dict[str, Any], wave: str) -> dict[str, Any]:
    task_id = "R002-001"
    return {
        "task_id": task_id,
        "title": "Repair missing build profile",
        "status": "PENDING",
        "depends_on": [],
        "blocks": ["T003", "T004", "T005", "T006"],
        "unlocks": ["T003"],
        "owner": WORKER_ID,
        "knowledge_inputs": [str(harness.knowledge_root)],
        "allowed_paths": [
            str(harness.implementation_root / "workspace" / "config"),
            str(harness.context_root / "reports" / task_id),
            str(harness.context_root / "evidence" / task_id),
            str(harness.worker_bus_root),
        ],
        "forbidden_paths": [
            str(harness.plan_root / "serial_state.json"),
            str(harness.plan_root / "task_index.csv"),
            str(harness.plan_root / "gates"),
            str(harness.plan_root / "locks" / "serial.lock"),
        ],
        "acceptance_criteria": ["workspace/config/build-profile.json exists with publish=false."],
        "verification": ["Read workspace/config/build-profile.json."],
        "evidence_requirements": [f"Store repair evidence under {harness.context_root / 'evidence' / task_id}"],
        "affected_tasks": ["T003", "T004", "T005", "T006"],
        "source_blocker_ids": [blocker["blocker_id"]],
        "failure_policy": default_failure_policy(),
        "worker_exit_policy": worker_exit_policy(),
        "task_kind": "repair",
        "phase_protocol": phase_protocol(),
        "goal": "Create the missing build profile required by T003.",
        "pass_criteria": "Build profile exists and downstream tasks can be rerun.",
        "next_task": "",
        "weight": 10,
        "wave": wave,
    }


def append_event(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def claim_task(task_path: Path, running_dir: Path) -> tuple[dict[str, Any], Path]:
    running_dir.mkdir(parents=True, exist_ok=True)
    running_path = running_dir / task_path.name
    shutil.move(str(task_path), str(running_path))
    return json_load(running_path), running_path


def write_progress(bus_root: Path, task_id: str, stage: str, progress_pct: int, action: str) -> None:
    json_dump(
        bus_root / "progress" / f"{task_id}.progress.json",
        {
            "task_id": task_id,
            "worker": WORKER_ID,
            "worker_mode": WORKER_MODE,
            "status": "RUNNING" if progress_pct < 100 else "DONE",
            "stage": stage,
            "progress_pct": progress_pct,
            "current_action": action,
            "updated_at": utc_now(),
            "evidence": [],
            "knowledge_used": [],
            "blocking_issue": None,
        },
    )


def build_phase_report(
    execute_status: str,
    commands: list[str],
    changed_files: list[str],
    evidence: list[str],
    verification: list[str],
) -> dict[str, Any]:
    return {
        "prepare": {
            "status": "pass",
            "checks": [
                "task.json claimed from inbox/pending",
                "allowed paths checked",
                "serial_state.json not opened for writing by Worker",
            ],
        },
        "execute": {
            "status": execute_status,
            "commands": commands,
            "changed_files": changed_files,
            "evidence": evidence,
        },
        "finalize": {
            "verification": verification,
            "cleanup": ["worker exits after writing result.json"],
            "result_written": True,
        },
    }


def simulate_worker_once(harness: SupervisorHarness, task_id: str, behavior: str) -> dict[str, Any]:
    dispatch = harness.dispatch(task_id)
    pending_path = Path(dispatch["task_json"])
    task_payload, running_path = claim_task(pending_path, harness.worker_bus_root / "inbox" / "running")
    wave = task_payload["wave"]
    task_kind = task_payload.get("task_kind", "normal")
    report_dir = Path(task_payload["report_dir"])
    evidence_dir = Path(task_payload["evidence_dir"])
    report_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)

    heartbeat = {
        "worker": WORKER_ID,
        "worker_mode": WORKER_MODE,
        "status": "RUNNING",
        "task_id": task_id,
        "updated_at": utc_now(),
    }
    json_dump(harness.worker_bus_root / "heartbeat.json", heartbeat)
    json_dump(
        harness.worker_bus_root / "worker_state.json",
        {
            "worker_id": WORKER_ID,
            "worker_mode": WORKER_MODE,
            "status": "RUNNING",
            "current_task": task_id,
            "updated_at": utc_now(),
        },
    )

    events_path = harness.worker_bus_root / "events" / f"{task_id}.events.jsonl"
    append_event(events_path, {"event": "claimed", "task_id": task_id, "task_json": str(running_path), "at": utc_now()})
    write_progress(harness.worker_bus_root, task_id, "phase_1_prepare", 20, "validated task inputs")

    workspace = harness.implementation_root / "workspace"
    config_path = workspace / "config" / "build-profile.json"
    commands = [f"selftest-worker {task_id} {behavior}"]
    changed_files: list[str] = []
    evidence_files: list[str] = []
    blockers: list[dict[str, Any]] = []
    verification: list[str] = []
    status = "DONE"
    gate_status = "pass"
    task_execution_status = "success"
    execute_status = "success"
    failure_type = ""
    summary = f"{task_id} completed"
    verification_result = "PASS"

    write_progress(harness.worker_bus_root, task_id, "phase_2_execute", 60, f"running {behavior}")
    if behavior == "bootstrap":
        source = workspace / "src" / "input.txt"
        text_write(source, "selftest-input=true\n")
        changed_files.append(str(source))
        summary = "Workspace inputs created"
    elif behavior == "prepare_source":
        source = workspace / "src" / "app.txt"
        text_write(source, "buildable-source=true\n")
        changed_files.append(str(source))
        summary = "Build source prepared"
    elif behavior == "build":
        if not config_path.exists():
            status = "FAILED"
            gate_status = "fail"
            task_execution_status = "blocked"
            execute_status = "blocked"
            failure_type = "MISSING_PRECONDITION"
            verification_result = "FAIL"
            summary = "T003 blocked because workspace/config/build-profile.json is missing"
            blocker = {
                "blocker_id": "B003",
                "signature": "missing_file:workspace/config/build-profile.json:required_build_profile",
                "category": "missing_file",
                "normalized_target": "workspace/config/build-profile.json",
                "normalized_reason": "required_build_profile",
                "resolution_status": "recoverable",
                "severity": "high",
                "affected_tasks": ["T003", "T004", "T005", "T006"],
                "evidence": [],
            }
            blockers.append(blocker)
        else:
            output = workspace / "build" / "output.txt"
            text_write(output, "build=ok\n")
            changed_files.append(str(output))
            summary = "Build completed with repaired profile"
    elif behavior == "repair_profile":
        config_path.parent.mkdir(parents=True, exist_ok=True)
        json_dump(config_path, {"profile": "selftest", "publish": False, "created_by": "R002-001"})
        changed_files.append(str(config_path))
        summary = "R002-001 created workspace/config/build-profile.json"
    elif behavior == "validate":
        validation = workspace / "validation" / "T004.txt"
        text_write(validation, "validation=pass\n")
        changed_files.append(str(validation))
        summary = "Validation suite passed"
    elif behavior == "package":
        package = workspace / "dist" / "artifact.txt"
        text_write(package, "artifact=ready\n")
        changed_files.append(str(package))
        summary = "Package artifact created"
    elif behavior == "publish_skip":
        profile = json_load(config_path)
        if profile.get("publish") is not False:
            raise SelftestError("T006 expected publish=false in build-profile.json")
        status = "DONE"
        gate_status = "skipped"
        task_execution_status = "skipped"
        execute_status = "success"
        summary = "T006 validly skipped because publish=false"
        verification.append("publish=false skip policy confirmed")
    elif behavior == "final_blocked":
        status = "FAILED"
        gate_status = "fail"
        task_execution_status = "blocked"
        execute_status = "blocked"
        failure_type = "ENV_BLOCKED"
        verification_result = "FAIL"
        summary = "Blocked by forbidden external business repository path"
        blockers.append(
            {
                "blocker_id": "B900",
                "signature": "forbidden_path:D:/example-private-workspace/private_project/example-private-client",
                "category": "forbidden_path",
                "normalized_target": "D:/example-private-workspace/private_project/example-private-client",
                "normalized_reason": "outside_selftest_workspace",
                "resolution_status": "final_blocked",
                "severity": "high",
                "affected_tasks": [task_id],
                "evidence": [],
            }
        )
    elif behavior == "needs_decision":
        status = "FAILED"
        gate_status = "fail"
        task_execution_status = "blocked"
        execute_status = "blocked"
        failure_type = "ENV_BLOCKED"
        verification_result = "FAIL"
        summary = "Blocked because user must choose one mutually exclusive recovery route"
        blockers.append(
            {
                "blocker_id": "B700",
                "signature": "decision_required:T001:choose_recovery_route",
                "category": "decision_required",
                "normalized_target": "T001",
                "normalized_reason": "choose_recovery_route",
                "resolution_status": "needs_user_decision",
                "severity": "medium",
                "affected_tasks": [task_id],
                "evidence": [],
            }
        )
    else:
        raise SelftestError(f"Unknown worker behavior: {behavior}")

    evidence_path = evidence_dir / f"{task_id}.evidence.json"
    json_dump(
        evidence_path,
        {
            "task_id": task_id,
            "behavior": behavior,
            "changed_files": changed_files,
            "blockers": blockers,
            "generated_at": utc_now(),
        },
    )
    evidence_files.append(str(evidence_path))
    for blocker in blockers:
        blocker.setdefault("evidence", []).append(str(evidence_path))
    verification.append(f"Evidence written: {evidence_path}")
    harness.recorder.evidence(evidence_path)

    report_path = report_dir / "report.md"
    text_write(
        report_path,
        f"""# {task_id} Report

- wave: {wave}
- task_kind: {task_kind}
- behavior: {behavior}
- status: {status}
- task_execution_status: {task_execution_status}
- summary: {summary}
""",
    )

    write_progress(harness.worker_bus_root, task_id, "phase_3_finalize", 95, "writing result.json")
    result = {
        "task_id": task_id,
        "worker": WORKER_ID,
        "worker_mode": WORKER_MODE,
        "wave": wave,
        "task_kind": task_kind,
        "status": status,
        "gate_status": gate_status,
        "task_execution_status": task_execution_status,
        "summary": summary,
        "phase_report": build_phase_report(execute_status, commands, changed_files, evidence_files, verification),
        "changed_files": changed_files,
        "commands": commands,
        "evidence": evidence_files,
        "knowledge_used": [str(harness.knowledge_root)],
        "verification_result": verification_result,
        "blockers": blockers,
        "failure_type": failure_type,
        "failure_reason": summary if status != "DONE" else None,
        "next_suggestion": "Supervisor should evaluate gate and next wave.",
        "finished_at": utc_now(),
        "worker_exit": "EXIT_AFTER_RESULT",
        "report_path": str(report_path),
    }
    outbox = "done" if status == "DONE" else "failed"
    result_path = harness.worker_bus_root / "outbox" / outbox / f"{task_id}.result.json"
    wave_result_path = harness.plan_root / "waves" / wave / "results" / f"{task_id}.result.json"
    json_dump(result_path, result)
    json_dump(wave_result_path, result)
    append_event(events_path, {"event": "result_written", "task_id": task_id, "result": str(result_path), "at": utc_now()})
    write_progress(harness.worker_bus_root, task_id, "phase_3_finalize", 100, "result.json written and worker exits")
    harness.recorder.result(f"{wave}:{task_id}", wave_result_path)
    return result


def run_recovery_wave(case_root: Path) -> dict[str, Any]:
    recorder = Recorder("recovery_wave", CASE_IDS["recovery_wave"], case_root)
    harness = SupervisorHarness("recovery_wave", case_root, recorder)
    harness.init("PD-E2E-001 recovery-wave")
    harness.ingest_task_plan(initial_tasks(), "PD-E2E-001 recovery-wave")

    for task_id, behavior, next_task in (
        ("T001", "bootstrap", "T002"),
        ("T002", "prepare_source", "T003"),
    ):
        result = simulate_worker_once(harness, task_id, behavior)
        harness.accept_worker_result(result, next_task=next_task)

    t003_initial = simulate_worker_once(harness, "T003", "build")
    harness.accept_worker_result(t003_initial)
    harness.diagnose_wave("wave_001_initial")

    recovery_wave = harness.create_wave("recovery")
    blocker = t003_initial["blockers"][0]
    recovery_spec = recovery_task_spec(harness, blocker, recovery_wave)
    harness.add_task_spec(recovery_spec)
    harness.write_recovery_index(
        [
            {
                "recovery_task_id": "R002-001",
                "task_kind": "repair",
                "source_blocker_id": blocker["blocker_id"],
                "blocker_signature": blocker["signature"],
                "affected_tasks": ["T003", "T004", "T005", "T006"],
                "wave": recovery_wave,
                "status": "PENDING",
            }
        ]
    )
    harness.set_current_task("R002-001")
    repair_result = simulate_worker_once(harness, "R002-001", "repair_profile")
    harness.accept_worker_result(repair_result)
    harness.write_recovery_index(
        [
            {
                "recovery_task_id": "R002-001",
                "task_kind": "repair",
                "source_blocker_id": blocker["blocker_id"],
                "blocker_signature": blocker["signature"],
                "affected_tasks": ["T003", "T004", "T005", "T006"],
                "wave": recovery_wave,
                "status": "PASS",
            }
        ]
    )
    harness.diagnose_wave(recovery_wave)

    rerun_wave = harness.create_wave("rerun")
    for rerun_task in ("T003", "T004", "T005", "T006"):
        harness.update_existing_task_kind(rerun_task, "rerun")
    harness.set_current_task("T003")
    for task_id, behavior, next_task in (
        ("T003", "build", "T004"),
        ("T004", "validate", "T005"),
        ("T005", "package", "T006"),
        ("T006", "publish_skip", ""),
    ):
        result = simulate_worker_once(harness, task_id, behavior)
        harness.accept_worker_result(result, next_task=next_task)

    harness.diagnose_wave(rerun_wave)
    final = harness.write_final_summary(
        "completed_success",
        "PD-E2E-001 completed after recovery wave and rerun wave.",
    )

    summary_path = Path(final["final_summary"])
    print(f"[GENERATED_DIR] {case_root}")
    print(f"[FINAL_SUMMARY] {summary_path}")
    print("[PASS] PD-E2E-001 recovery_wave generated")
    return case_manifest(recorder, harness, summary_path)


def single_task_plan(title: str) -> list[dict[str, Any]]:
    return [
        {
            "task_id": "T001",
            "title": title,
            "owner": WORKER_ID,
            "goal": "Produce a controlled blocker in a selftest workspace.",
            "pass_criteria": "Worker writes one result.json and exits.",
            "acceptance_criteria": [
                "Worker uses prepare / execute / finalize phase reporting.",
                "Worker writes blocker with expected resolution_status.",
            ],
            "verification": ["Inspect result.json, diagnosis.json, and final_summary.json."],
            "weight": 100,
        }
    ]


def run_final_blocked(case_root: Path) -> dict[str, Any]:
    recorder = Recorder("final_blocked", CASE_IDS["final_blocked"], case_root)
    harness = SupervisorHarness("final_blocked", case_root, recorder)
    harness.init("PD-E2E-002 final-blocked")
    harness.ingest_task_plan(single_task_plan("Create final blocked blocker"), "PD-E2E-002 final-blocked")
    result = simulate_worker_once(harness, "T001", "final_blocked")
    harness.accept_worker_result(result)
    harness.diagnose_wave("wave_001_initial")
    harness.final_blocker_audit()
    final = harness.write_final_summary(
        "completed_with_final_blockers",
        "PD-E2E-002 completed with audited final blockers and no recovery task.",
    )
    summary_path = Path(final["final_summary"])
    print(f"[GENERATED_DIR] {case_root}")
    print(f"[FINAL_SUMMARY] {summary_path}")
    print("[PASS] PD-E2E-002 final_blocked generated")
    return case_manifest(recorder, harness, summary_path)


def run_needs_user_decision(case_root: Path) -> dict[str, Any]:
    recorder = Recorder("needs_user_decision", CASE_IDS["needs_user_decision"], case_root)
    harness = SupervisorHarness("needs_user_decision", case_root, recorder)
    harness.init("PD-E2E-003 needs-user-decision")
    harness.ingest_task_plan(single_task_plan("Create needs user decision blocker"), "PD-E2E-003 needs-user-decision")
    result = simulate_worker_once(harness, "T001", "needs_decision")
    harness.accept_worker_result(result)
    harness.diagnose_wave("wave_001_initial")
    harness.write_decision_request(
        "B700",
        ["T001"],
        "User must choose a recovery route before automatic execution can continue.",
    )
    final = harness.write_final_summary(
        "paused_needs_user_decision",
        "PD-E2E-003 paused and waiting for user decision.",
    )
    summary_path = Path(final["final_summary"])
    print(f"[GENERATED_DIR] {case_root}")
    print(f"[FINAL_SUMMARY] {summary_path}")
    print("[PASS] PD-E2E-003 needs_user_decision generated")
    return case_manifest(recorder, harness, summary_path)


def case_manifest(recorder: Recorder, harness: SupervisorHarness, summary_path: Path) -> dict[str, Any]:
    return {
        "case_id": recorder.case_id,
        "case_name": recorder.case_name,
        "case_root": str(harness.case_root),
        "implementation_root": str(harness.implementation_root),
        "context_root": str(harness.context_root),
        "knowledge_root": str(harness.knowledge_root),
        "artifact_root": str(harness.artifact_root),
        "plan_root": str(harness.plan_root),
        "state_path": str(harness.state_path),
        "commands": recorder.commands,
        "result_paths": recorder.result_paths,
        "evidence_paths": recorder.evidence_paths,
        "wave_paths": recorder.wave_paths,
        "final_summary": str(summary_path.resolve()),
        "result": "PASS",
    }


RUNNERS = {
    "recovery_wave": run_recovery_wave,
    "final_blocked": run_final_blocked,
    "needs_user_decision": run_needs_user_decision,
}


def select_cases(raw: str) -> tuple[str, ...]:
    if raw not in CASE_ALIASES:
        choices = ", ".join(sorted(CASE_ALIASES))
        raise SelftestError(f"Unsupported case {raw!r}. Expected one of: {choices}")
    return CASE_ALIASES[raw]


def prepare_workspace(workspace_root: Path, clean: bool) -> Path:
    if clean and workspace_root.exists():
        shutil.rmtree(workspace_root)
    workspace_root.mkdir(parents=True, exist_ok=True)
    return workspace_root.resolve()


def assert_init_requires_artifact_root(workspace_root: Path) -> dict[str, Any]:
    case_root = workspace_root / "missing_artifact_root"
    implementation_root = case_root / "implementation"
    context_root = case_root / "context"
    knowledge_root = case_root / "knowledge"
    state_path = implementation_root / "playdown" / "serial_state.json"
    for path in (implementation_root, context_root, knowledge_root):
        path.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(TOOL),
        "init",
        "--state",
        str(state_path),
        "--plan-name",
        "missing-artifact-root",
        "--implementation-root",
        str(implementation_root),
        "--context-root",
        str(context_root),
        "--knowledge-root",
        str(knowledge_root),
    ]
    completed = subprocess.run(command, cwd=str(SKILL_DIR.parent), capture_output=True, text=True, encoding="utf-8", check=False)
    if completed.returncode == 0:
        raise SelftestError("tool.py init without --artifact-root unexpectedly succeeded")
    if "--artifact-root" not in completed.stderr:
        raise SelftestError("tool.py init without --artifact-root did not report missing --artifact-root")
    print("[PASS] init without --artifact-root is blocked")
    return {
        "case_name": "missing_artifact_root",
        "command": sh_join(command),
        "returncode": completed.returncode,
        "result": "PASS",
    }


def write_latest_pointer(workspace_root: Path, manifest_path: Path) -> None:
    latest = DEFAULT_ARTIFACT_ROOT / "latest.json"
    latest.parent.mkdir(parents=True, exist_ok=True)
    json_dump(
        latest,
        {
            "workspace_root": str(workspace_root.resolve()),
            "manifest": str(manifest_path.resolve()),
            "updated_at": utc_now(),
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run wuyong-task-playdown E2E selftests")
    parser.add_argument("--case", default="all", choices=sorted(CASE_ALIASES))
    parser.add_argument("--workspace-root", default="")
    parser.add_argument("--no-clean", action="store_true", help="Do not clear --workspace-root before running")
    args = parser.parse_args()

    started = time.time()
    cases = select_cases(args.case)
    workspace_root = (
        Path(args.workspace_root).expanduser()
        if args.workspace_root
        else DEFAULT_ARTIFACT_ROOT / f"run-{timestamp()}"
    )
    workspace_root = prepare_workspace(workspace_root, clean=not args.no_clean)
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": utc_now(),
        "workspace_root": str(workspace_root),
        "case_filter": args.case,
        "negative_checks": {},
        "cases": {},
    }

    print(f"[RUN] case={args.case}")
    print(f"[GENERATED_DIR] {workspace_root}")
    try:
        manifest["negative_checks"]["missing_artifact_root"] = assert_init_requires_artifact_root(workspace_root)
        for case_name in cases:
            case_root = workspace_root / case_name
            manifest["cases"][case_name] = RUNNERS[case_name](case_root)
        manifest["duration_sec"] = round(time.time() - started, 3)
        manifest_path = workspace_root / "selftest-manifest.json"
        json_dump(manifest_path, manifest)
        if not args.workspace_root:
            write_latest_pointer(workspace_root, manifest_path)
        print(f"[MANIFEST] {manifest_path}")
        print("[PASS] run_selftests completed")
        return 0
    except Exception as exc:
        manifest["duration_sec"] = round(time.time() - started, 3)
        manifest["failure_reason"] = str(exc)
        manifest_path = workspace_root / "selftest-manifest.failed.json"
        json_dump(manifest_path, manifest)
        print(f"[FAIL] {exc}", file=sys.stderr)
        print(f"[MANIFEST] {manifest_path}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
