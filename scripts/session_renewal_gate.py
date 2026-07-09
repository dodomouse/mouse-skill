#!/usr/bin/env python3
"""Deterministic Session Renewal Gate for wuyong-task-wizard."""

from __future__ import annotations

import argparse
import json
import re
from typing import Any


TASK_NO_RE = re.compile(r"^\d{6}$")
HIGH_RISK_PHASES = {
    "implementation",
    "verification",
    "publish",
    "large-diff",
    "supervisor",
    "broker",
    "worker",
}


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _quality_is_high(value: str) -> bool:
    return value.strip().lower() in {"high", "elevated", "required", "unsafe", "risky"}


def evaluate_session_renewal_gate(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded gate decision; never starts a new Codex session."""
    task_no = str(payload.get("task_no") or "")
    observed_count = int(payload.get("observed_context_compression_count") or 0)
    wizard_count = int(payload.get("wizard_compression_count") or 0)
    consecutive = int(payload.get("consecutive_compressed_count") or 0)
    compression_feedback = str(payload.get("compression_feedback") or "")
    phase = str(payload.get("phase") or "")
    quality_risk = str(payload.get("quality_risk") or "low")
    has_task_no = bool(TASK_NO_RE.match(task_no))
    feedback_needs_full = compression_feedback in {"need_full_output", "hidden_details", "summary_insufficient"}
    high_risk_phase = phase in HIGH_RISK_PHASES
    resume_alignment_needed = _as_bool(payload.get("resume_alignment_needed"))
    root_authorized = payload.get("root_authorized", True)
    handoff_write_failed = _as_bool(payload.get("handoff_write_failed"))
    active_runtime_unchecked = _as_bool(payload.get("active_runtime_unchecked"))

    reasons: list[str] = []
    if observed_count >= 2:
        reasons.append("observed-context-compressed-twice")
    if wizard_count >= 2:
        reasons.append("wizard-context-compressed-twice")
    if consecutive >= 2:
        reasons.append("context-compression-status-consecutive-compressed")
    if feedback_needs_full:
        reasons.append("compression-feedback-needs-full-output")
    if high_risk_phase and (observed_count > 0 or wizard_count > 0 or consecutive > 0):
        reasons.append("high-risk-phase-with-compressed-context")
    if _quality_is_high(quality_risk):
        reasons.append("quality-risk-elevated")
    if resume_alignment_needed:
        reasons.append("resume-evidence-acceptance-realignment-needed")

    blocked_reasons: list[str] = []
    if reasons and not has_task_no:
        blocked_reasons.append("missing-6-digit-task-no")
    if reasons and root_authorized is False:
        blocked_reasons.append("missing-root-authorization")
    if reasons and handoff_write_failed:
        blocked_reasons.append("handoff-write-failed")
    if active_runtime_unchecked:
        blocked_reasons.append("active-runtime-state-unchecked")

    if blocked_reasons:
        status = "blocked"
    elif (
        observed_count >= 2
        or wizard_count >= 2
        or consecutive >= 2
        or _quality_is_high(quality_risk)
        or resume_alignment_needed
    ):
        status = "required"
    elif feedback_needs_full or reasons:
        status = "recommended"
    else:
        status = "not_needed"

    renewal_needed = status in {"recommended", "required", "blocked"}
    resume_command = f"使用 $wuyong-task-wizard {task_no}" if has_task_no else ""
    old_session_policy = (
        "handoff-only-no-high-risk-actions"
        if status in {"required", "blocked"}
        else ("may-continue-to-nearest-checkpoint" if status == "recommended" else "normal")
    )
    allowed_next_actions = (
        [
            "write-session-renewal-handoff",
            "refresh-resume-card",
            "pause-or-release-lease",
            "print-short-manual-renewal-steps",
        ]
        if status in {"recommended", "required"}
        else (["create-task-context-or-temporary-handoff"] if status == "blocked" else ["continue-current-session"])
    )
    blocked_actions = (
        [
            "auto-execute-/new",
            "auto-start-new-codex",
            "control-codex-ui",
            "tmux-terminal-browser-session-creation",
            "shell-git-browser-tmux-write-test-build-before-resume-gate",
            "claim-completed-pass-verified-from-handoff",
        ]
        if renewal_needed
        else []
    )

    return {
        "session_renewal_gate": {
            "status": status,
            "reason": blocked_reasons or reasons or ["no-renewal-trigger"],
            "task_no": task_no,
            "task_id": payload.get("task_id", f"task-{task_no}" if has_task_no else ""),
            "current_run": payload.get("current_run", ""),
            "context_epoch": payload.get("context_epoch", ""),
            "observed_context_compression_count": observed_count,
            "wizard_compression_count": wizard_count,
            "quality_risk": quality_risk,
            "handoff_status": "required-before-new-session" if renewal_needed else "not_needed",
            "lease_transition": "paused-for-session-renewal" if status in {"recommended", "required"} else "none",
            "old_session_policy": old_session_policy,
            "new_session_required": status == "required",
            "resume_command": resume_command,
            "allowed_next_actions": allowed_next_actions,
            "blocked_actions": blocked_actions,
            "old_session_short_resume_steps": (
                f"/new\n\n{resume_command}"
                if has_task_no and renewal_needed
                else ""
            ),
        }
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Session Renewal Gate")
    parser.add_argument("--request-json", required=True)
    args = parser.parse_args()
    payload = json.loads(args.request_json)
    print(json.dumps(evaluate_session_renewal_gate(payload), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
