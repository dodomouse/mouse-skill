#!/usr/bin/env python3
"""Deterministic same-task and verification command guard."""

from __future__ import annotations

import argparse
import json
import re
from typing import Any

CANONICAL_HABIT_SKILL = "wuyong-habit"
HABIT_PROFILE_BY_MODE = {
    "lite": "lite",
    "full": "full",
    "ultra": "ultra",
    "wuyong-habit": "lite",
    "wuyong-habit-lite": "lite",
    "wuyong-habit-full": "full",
    "wuyong-habit-ultra": "ultra",
}


VERIFICATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bpytest\b", re.IGNORECASE),
    re.compile(r"\bnpm\s+test\b", re.IGNORECASE),
    re.compile(r"\bpnpm\s+test\b", re.IGNORECASE),
    re.compile(r"\byarn\s+test\b", re.IGNORECASE),
    re.compile(r"\btypecheck\b", re.IGNORECASE),
    re.compile(r"\bbuild\b", re.IGNORECASE),
    re.compile(r"\bplaywright\b", re.IGNORECASE),
    re.compile(r"\brun_all_checks\b", re.IGNORECASE),
    re.compile(r"跑测试"),
    re.compile(r"完整验收"),
    re.compile(r"全部运行单元测试"),
    re.compile(r"跑全量测试"),
    re.compile(r"重新跑\s*CI", re.IGNORECASE),
    re.compile(r"前端\s*typecheck", re.IGNORECASE),
    re.compile(r"后端测试"),
)

PUBLISH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bgit\s+commit\b", re.IGNORECASE),
    re.compile(r"\bgit\s+push\b", re.IGNORECASE),
    re.compile(r"\bcommit\b", re.IGNORECASE),
    re.compile(r"\bpush\b", re.IGNORECASE),
    re.compile(r"提交"),
    re.compile(r"推送"),
    re.compile(r"发布"),
)

SAME_TASK_REQUIRED_SECTIONS = [
    "Task Context Status",
    "Correction Memory Status",
    "Habit Re-Entry Gate",
    "Resume Execution Gate",
    "Policy Decision Status",
    "Progress Status",
]

BLOCKED_ACTIONS_BEFORE_GATE = [
    "shell execution",
    "test execution",
    "typecheck execution",
    "build execution",
    "browser execution",
    "tmux execution",
    "file writes",
    "commit",
    "push",
]

PUBLISH_PACKAGE_GATE_SECTIONS = [
    "Closeout Sync Report",
    "Runtime Output Sync Gate",
    "Token / Context Savings Metrics",
    "Publish Package Gate",
    "Change Impact Review",
    "Verification Gate",
]

PUBLISH_PACKAGE_GATE_FIELDS = [
    "explicit commit/push instruction counts as confirmation",
    "request extra confirmation only for ambiguous scope or unsafe package boundary",
    "context/artifact/knowledge sync checked before commit",
    "ARTIFACT_ROOT raw evidence is not auto-committed",
    "KNOWLEDGE_ROOT remains proposal-first unless separately authorized",
    "repo-local context/artifact/knowledge files included only when authorized and in allowed paths",
]

POLLABLE_VERIFICATION_PLAN_FIELDS = [
    "commands",
    "polling_interval_seconds <= 30",
    "evidence/log path",
    "timeout/stop condition",
    "no-touch exclusions",
    "progress cadence",
]

RESIDUAL_PROCESS_CLEANUP_FIELDS = [
    "only known task-owned PID/process",
    "unknown process must not be killed",
    "cleanup status can be blocked/partial",
]


def normalize_habit_mode(value: str | None) -> str:
    return str(value or "").strip().lower().removeprefix("$")


def resolve_habit_request(value: str | None, *, default_profile: str = "lite") -> dict[str, Any]:
    normalized = normalize_habit_mode(value)
    profile = HABIT_PROFILE_BY_MODE.get(normalized, default_profile)
    return {
        "canonical_habit_skill": CANONICAL_HABIT_SKILL,
        "habit_profile": profile,
        "legacy_alias_used": bool(normalized and normalized != CANONICAL_HABIT_SKILL),
    }


def text_requested_habit_mode(user_text: str) -> str:
    text = str(user_text or "").lower()
    if "wuyong-habit-ultra" in text or "$wuyong-habit-ultra" in text:
        return "wuyong-habit-ultra"
    if "wuyong-habit-full" in text or "$wuyong-habit-full" in text:
        return "wuyong-habit-full"
    if "wuyong-habit-lite" in text or "$wuyong-habit-lite" in text:
        return "wuyong-habit-lite"
    if "wuyong-habit" in text or "$wuyong-habit" in text:
        return "wuyong-habit"
    return ""


def is_verification_command(user_text: str) -> bool:
    text = str(user_text or "")
    return any(pattern.search(text) for pattern in VERIFICATION_PATTERNS)


def is_publish_command(user_text: str) -> bool:
    text = str(user_text or "")
    return any(pattern.search(text) for pattern in PUBLISH_PATTERNS)


def classify_user_command(
    user_text: str,
    active_task_no: str | None = None,
    wizard_session_active: bool = False,
    inherited_habit_mode: str = "",
) -> dict[str, Any]:
    """Classify whether a command must wait for the resume gate."""

    text = str(user_text or "")
    same_task_context = bool(active_task_no) or bool(wizard_session_active)
    verification = is_verification_command(text)
    publish = is_publish_command(text)
    explicit_habit_mode = text_requested_habit_mode(text)
    normalized_inherited_habit_mode = normalize_habit_mode(inherited_habit_mode)
    requested_for_resolution = explicit_habit_mode or (normalized_inherited_habit_mode if same_task_context else "")
    resolution = resolve_habit_request(requested_for_resolution)
    next_habit_mode = resolution["canonical_habit_skill"] if (same_task_context or explicit_habit_mode) else ""
    next_habit_profile = resolution["habit_profile"] if (same_task_context or explicit_habit_mode) else ""
    next_agent_floor = None
    habit_gate_required = bool(same_task_context or explicit_habit_mode)
    same_task_status = "blocked_until_resume_gate" if same_task_context else "not_required"
    if verification and same_task_context:
        verification_status = "blocked_until_resume_gate"
    elif verification:
        verification_status = "not_required"
    else:
        verification_status = "not_verification"
    if publish:
        publish_status = "blocked_until_publish_package_gate"
    else:
        publish_status = "not_publish"

    required_sections = list(SAME_TASK_REQUIRED_SECTIONS) if same_task_context else []
    if verification and same_task_context:
        required_sections.extend(["Pollable Verification Plan", "Residual Process Cleanup Check"])
    if publish:
        required_sections.extend(PUBLISH_PACKAGE_GATE_SECTIONS)

    blocked_actions = list(BLOCKED_ACTIONS_BEFORE_GATE) if same_task_context else []
    if publish:
        blocked_actions.extend(["git commit", "git push"])

    return {
        "user_text": text,
        "active_task_no": active_task_no or "",
        "wizard_session_active": bool(wizard_session_active),
        "is_verification_command": verification,
        "is_publish_command": publish,
        "habit_gate_required": habit_gate_required,
        "next_habit_mode": next_habit_mode,
        "next_habit_profile": next_habit_profile,
        "canonical_habit_skill": resolution["canonical_habit_skill"] if habit_gate_required else "",
        "legacy_alias_used": bool(resolution.get("legacy_alias_used")) if habit_gate_required else False,
        "next_agent_floor": next_agent_floor,
        "codex_process_name_required": False,
        "codex_process_name_policy": "optional display_name metadata; yongcodex may own task/process naming",
        "codex_process_name_status": "optional" if habit_gate_required else "not_required",
        "habit_gate_args": {
            "requested_mode": explicit_habit_mode,
            "canonical_habit_skill": resolution["canonical_habit_skill"],
            "habit_profile": next_habit_profile,
            "legacy_alias_used": bool(resolution.get("legacy_alias_used")),
            "activation_text": text,
            "inherited_habit_mode": normalized_inherited_habit_mode,
            "same_task_continuation": same_task_context,
            "wizard_latched": bool(wizard_session_active),
            "codex_process_name_required": False,
            "delegation_mode": "single_agent_fallback",
            "fixed_agent_target_status": "not_applicable",
        } if habit_gate_required else {},
        "same_task_command_guard_status": same_task_status,
        "verification_command_guard_status": verification_status,
        "publish_command_guard_status": publish_status,
        "required_status_sections": required_sections,
        "blocked_actions_before_gate": blocked_actions,
        "pollable_verification_plan_required": bool(verification and same_task_context),
        "pollable_verification_plan_required_fields": list(POLLABLE_VERIFICATION_PLAN_FIELDS) if verification and same_task_context else [],
        "residual_process_cleanup_check_required": bool(verification and same_task_context),
        "residual_process_cleanup_required_fields": list(RESIDUAL_PROCESS_CLEANUP_FIELDS) if verification and same_task_context else [],
        "publish_package_gate_required": bool(publish),
        "publish_package_gate_required_fields": list(PUBLISH_PACKAGE_GATE_FIELDS) if publish else [],
        "explicit_publish_instruction_counts_as_confirmation": bool(publish),
        "next_allowed_actions": (
            ["resume/preflight", "publish package sync check", "read-only status inspection", "execute explicitly authorized publish action after gates"]
            if same_task_context or publish
            else ["ordinary handling"]
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify same-task and verification command guard")
    parser.add_argument("user_text")
    parser.add_argument("--active-task-no", default=None)
    parser.add_argument("--wizard-session-active", action="store_true")
    parser.add_argument("--inherited-habit-mode", default="")
    args = parser.parse_args(argv)
    print(
        json.dumps(
            classify_user_command(
                args.user_text,
                args.active_task_no,
                args.wizard_session_active,
                inherited_habit_mode=args.inherited_habit_mode,
            ),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
