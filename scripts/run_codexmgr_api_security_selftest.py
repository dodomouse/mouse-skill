#!/usr/bin/env python3
"""Selftest codexmgr API mutating endpoint and payload safety boundaries."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from codexmgr_api_test_helpers import ROOT, load_api_test_deps


deps = load_api_test_deps(
    script_path=Path(__file__).resolve(),
    fallback_env_var="CODEXMGR_API_SECURITY_SELFTEST_PY_FALLBACK",
)
create_app = deps.create_app
ManagerSettings = deps.ManagerSettings
TestClient = deps.TestClient


FORBIDDEN_COMMAND_TYPES = (
    "shell",
    "git",
    "tmux",
    "browser",
    "write_file",
    "test",
    "commit",
    "push",
    "run_test",
)


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-api-security-") as raw:
        root = Path(raw) / "root"
        settings = ManagerSettings.from_inputs(task_context_root=str(root), port=8766)
        app = create_app(settings)
        client = TestClient(
            app,
            client=("127.0.0.1", 50000),
            headers={"host": "127.0.0.1:8766"},
            raise_server_exceptions=False,
        )

        created = client.post(
            "/api/tasks",
            json={"title": "safe mutation", "description": "allowed baseline mutation"},
        )
        if created.status_code != 200:
            problems.append(f"valid task mutation failed: {created.status_code}")
            queue_id = "missing"
        else:
            queue_id = str(created.json().get("queue_id") or "")

        updated = client.patch(
            f"/api/tasks/{queue_id}",
            json={"priority": 10, "status_reason": "api-security mutation baseline"},
        )
        if updated.status_code != 200:
            problems.append(f"valid task update mutation failed: {updated.status_code}")

        registered = client.post(
            "/api/processes/register",
            json={"role": "worker", "cwd": str(ROOT)},
        )
        if registered.status_code != 200:
            problems.append(f"register process failed before command test: {registered.status_code}")
            process_id = "missing"
        else:
            process_id = str(registered.json().get("process_id") or "")

        for command_type in FORBIDDEN_COMMAND_TYPES:
            forbidden_command = client.post(
                f"/api/processes/{process_id}/commands",
                json={"command_type": command_type, "command": {}},
            )
            if forbidden_command.status_code != 400:
                problems.append(
                    f"forbidden command_type was not blocked: {command_type}={forbidden_command.status_code}"
                )

        allowed_command = client.post(
            f"/api/processes/{process_id}/commands",
            json={"command_type": "broadcast_note", "command": {"message": "safe note"}},
        )
        if allowed_command.status_code != 200:
            problems.append(f"safe broadcast_note command was rejected: {allowed_command.status_code}")

        raw_payload = client.post(
            "/api/tasks",
            json={
                "title": "raw",
                "description": "raw blocked",
                "payload": {"raw_log": "full transcript"},
            },
        )
        if raw_payload.status_code != 400:
            problems.append(f"raw payload metadata was not blocked: {raw_payload.status_code}")

        secret_payload = client.post(
            "/api/tasks",
            json={
                "title": "secret",
                "description": "secret blocked",
                "payload": {"api_key": "not-a-real-key"},
            },
        )
        if secret_payload.status_code != 400:
            problems.append(f"secret metadata was not blocked: {secret_payload.status_code}")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
