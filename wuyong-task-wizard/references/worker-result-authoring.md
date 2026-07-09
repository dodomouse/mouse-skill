# Worker Result Authoring Guide

V5.8 uses `result.json` as the manual handoff from an independent local worker or a human reviewer back into the local Supervisor session. It is single-machine only and handled through CLI result commands. It does not start Codex, create worktrees, commit, push, create PRs, or write outside the session directory.

## Required Shape

```json
{
  "assignment_id": "assignment-T001-worker-001",
  "session_id": "20260512-000000",
  "task_id": "T001",
  "runtime_id": "worker-001",
  "status": "done",
  "summary": "Implemented the assigned local change.",
  "changed_files": ["src/example.py"],
  "commands": [
    {"cmd": "python -m pytest tests/test_example.py", "status": "pass", "log": "all tests passed"}
  ],
  "evidence": [
    {"kind": "test-log", "path": "worker_outputs/T001/worker-001/test.log", "status": "done"}
  ],
  "errors": [],
  "sub_agent_evidence": [],
  "started_at": "2026-05-12T00:00:00Z",
  "finished_at": "2026-05-12T00:01:00Z",
  "duration_seconds": 60,
  "metadata": {}
}
```

## Status Values

- `done`: the task is complete. `commands` and `evidence` must be non-empty.
- `failed`: the task failed after a real attempt. The ingest path records a TaskQueue failure event and updates the task to the appropriate failed state.
- `blocked`: the task cannot proceed without human input or missing context.
- `waiting_worker_result`: keep the task waiting for another manual worker result.
- `manual_launch_required`: equivalent to waiting for a manually launched worker.

## Field Guidance

- `assignment_id`, `session_id`, `task_id`, and `runtime_id` must exactly match the assignment.
- `summary` should be short and factual.
- `changed_files` should list repo-relative paths changed by the worker. Forbidden paths and non-Markdown `codex_context` files are rejected.
- `commands` should include only commands actually run. Do not claim validation passed unless the command really ran.
- `evidence` should point to local session evidence files or concise textual evidence metadata.
- `errors` should describe failure causes without private credentials or sensitive raw logs.
- `sub_agent_evidence` is allowed only when a worker used task-local runtime sub-agents inside assignment boundaries. Do not claim runtime sub-agents are Supervisor worker processes.

## Safety Rules

- Do not put secrets, API keys, cookies, passwords, access credentials, private keys, or private session material in `result.json`.
- Do not include sensitive absolute paths.
- Do not include raw `.env` content.
- Do not modify `codex_context` non-Markdown files.
- Do not use this as a submit-result platform for remote workers.

V5.8 validates, scans, stages, ingests, and repairs only inside the local session directory. High-confidence sensitive markers are rejected before staging and checked again before ingest.
