#!/usr/bin/env python3
"""Turn a canonical read-only Resume result into executable Wizard preflight actions."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
from pathlib import Path
from typing import Any


class ResumePreflightError(ValueError):
    pass


def _action_id(material: dict[str, Any]) -> str:
    encoded = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _command_argv(command: str) -> list[str] | None:
    try:
        argv = shlex.split(command, posix=os.name != "nt")
    except ValueError:
        return None
    if not argv or any(token in {"|", "||", "&&", ";", ">", ">>", "<"} for token in argv):
        return None
    return argv


def build_wizard_preflight_execution(resume_payload: dict[str, Any]) -> dict[str, Any]:
    """Build not-yet-run verification and CAS checkpoint actions for Wizard execution."""

    if resume_payload.get("status") != "ready":
        raise ResumePreflightError("canonical resume result is not ready")
    preflight = resume_payload.get("wizard_preflight")
    if not isinstance(preflight, dict):
        raise ResumePreflightError("canonical wizard_preflight is missing")
    if preflight.get("verification_execution_status") != "not_run":
        raise ResumePreflightError("resume must not claim verification was already executed")
    root = Path(str(resume_payload.get("implementation_root") or ""))
    if not root.is_absolute():
        raise ResumePreflightError("canonical implementation_root must be absolute")
    plan = preflight.get("affected_verification_plan")
    if not isinstance(plan, dict):
        raise ResumePreflightError("affected verification plan is missing")

    actions: list[dict[str, Any]] = []
    commands = [item for item in plan.get("commands") or [] if isinstance(item, str) and item.strip()]
    for index, command in enumerate(commands, start=1):
        argv = _command_argv(command)
        material = {"task_id": resume_payload.get("task_id"), "index": index, "command": command}
        actions.append(
            {
                "action_id": _action_id(material),
                "action_type": "run_affected_verification",
                "execution_status": "not_run",
                "cwd": str(root),
                "command": command,
                "argv": argv or [],
                "adapter_action": "execute-argv" if argv else "discover-safe-project-command",
                "oracle_type": "project-command-contract",
                "must_complete_before_checkpoint": True,
            }
        )
    if not actions:
        material = {"task_id": resume_payload.get("task_id"), "action": "discover"}
        actions.append(
            {
                "action_id": _action_id(material),
                "action_type": "discover_affected_verification",
                "execution_status": "not_run",
                "cwd": str(root),
                "adapter_action": "discover-project-verification",
                "changed_paths": list(
                    (resume_payload.get("workspace_reconciliation") or {}).get("changed_paths") or []
                ),
                "must_complete_before_checkpoint": True,
            }
        )

    checkpoint_material = {
        "task_id": resume_payload.get("task_id"),
        "revision": resume_payload.get("revision"),
        "digest": resume_payload.get("digest"),
        "verification_action_ids": [item["action_id"] for item in actions],
    }
    checkpoint_action = {
        "action_id": _action_id(checkpoint_material),
        "action_type": "checkpoint_after_resume_verification",
        "execution_status": "not_run",
        "driver": "wizard_context_checkpoint.py",
        "expected_revision": resume_payload.get("revision"),
        "expected_digest": resume_payload.get("digest"),
        "requires_action_ids": [item["action_id"] for item in actions],
        "update": {
            "workspace_state": preflight.get("workspace_baseline"),
            "validation_status": "replace_with_real_execution_results",
        },
    }
    return {
        "schema_version": "wizard-resume-preflight-v1",
        "status": "ready_for_wizard_execution",
        "verification_execution_status": "not_run",
        "affected_verification_actions": actions,
        "checkpoint_update_action": checkpoint_action,
        "completion_claim": "unverified_until_actions_complete",
    }
