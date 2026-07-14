#!/usr/bin/env python3
"""Parse task-wizard activation text without writing runtime state."""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
from typing import Any


TASK_NO_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
STRUCTURED_TASK_NO_RE = re.compile(
    r"\b(?P<key>task_no|yongcodex_task_no|aiskill_task_no)\s*[:=：]\s*(?P<value>\d{6})\b"
)
STRUCTURED_VALUE_RE = re.compile(
    r"\b(?P<key>authority|task_context_authority|legacy_aiskill_task_context_status|yongcodex_supervised)\s*[:=：]\s*(?P<value>[^；;\s]+)"
)
SUPERVISOR_FLAGS = ("-s", "--supervisor")
OPEN_TASK_QUEUE_FLAGS = ("-w", "--open-task-queue")
CLOSE_TASK_QUEUE_FLAGS = ("--no-open-task-queue",)
KNOWN_FLAGS = SUPERVISOR_FLAGS + OPEN_TASK_QUEUE_FLAGS + CLOSE_TASK_QUEUE_FLAGS
ACTIVATION_TARGETS = {
    "wuyong-task-wizard": ("task-wizard", None, None),
    "wuyong-code-map": ("task-wizard+route_modifier=code-map", "code-map", None),
    "wuyong-business-map": ("task-wizard+route_modifier=business-map", "business-map", None),
    "wuyong-check-version": ("task-wizard+route_modifier=check-version", "check-version", None),
    "wuyong-workflow-runtime": ("task-wizard+route_modifier=workflow-runtime", "workflow-runtime", None),
    "wuyong-optimize-test": ("task-wizard+route_modifier=test-cochange", "test-cochange", None),
    "wuyong-loop-task": ("task-wizard+route_modifier=bounded-loop", "bounded-loop", None),
    "wuyong-habit-ultra": ("task-wizard+habit_profile=ultra", None, "ultra"),
}
SKILL_TOKENS = set(ACTIVATION_TARGETS) | {f"${name}" for name in ACTIVATION_TARGETS}


def tokenize_activation(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def _structured_task_numbers(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for match in STRUCTURED_TASK_NO_RE.finditer(text):
        values[match.group("key")] = match.group("value")
    return values


def _structured_values(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for match in STRUCTURED_VALUE_RE.finditer(text):
        values[match.group("key")] = match.group("value").strip()
    return values


def _text_without_structured_fields(text: str) -> str:
    text = STRUCTURED_TASK_NO_RE.sub(" ", text)
    return STRUCTURED_VALUE_RE.sub(" ", text)


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on"}


def _registered_skill_name(token: str) -> str | None:
    candidate = token[1:] if token.startswith("$") else token
    return candidate if candidate in ACTIVATION_TARGETS else None


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _normalization_payload(tokens: list[str]) -> dict[str, Any]:
    requested_skills = _unique(
        [name for token in tokens if (name := _registered_skill_name(token)) is not None]
    )
    requested_modifiers = _unique(
        [
            modifier
            for name in requested_skills
            for modifier in [ACTIVATION_TARGETS[name][1]]
            if modifier is not None
        ]
    )
    requested_profiles = [
        profile
        for name in requested_skills
        for profile in [ACTIVATION_TARGETS[name][2]]
        if profile is not None
    ]
    normalized = bool(requested_skills)
    compatibility = any(name != "wuyong-task-wizard" for name in requested_skills)
    return {
        "canonical_entry": "wuyong-task-wizard" if normalized else None,
        "normalization_status": (
            "compatibility-normalized" if compatibility else ("canonical" if normalized else "not-requested")
        ),
        "requested_skills": requested_skills,
        "requested_modifiers": requested_modifiers,
        "requested_capabilities": [],
        "requested_habit_profile": requested_profiles[-1] if requested_profiles else "not-required",
        "normalization_records": [
            {
                "requested_skill": name,
                "normalization_target": ACTIVATION_TARGETS[name][0],
                "status": "canonical" if name == "wuyong-task-wizard" else "compatibility-normalized",
            }
            for name in requested_skills
        ],
    }


def parse_activation_tokens(tokens: list[str], raw_text: str | None = None) -> dict[str, Any]:
    text = raw_text if raw_text is not None else " ".join(tokens)
    task_numbers = _structured_task_numbers(text)
    values = _structured_values(text)
    task_context_authority = values.get("task_context_authority", "")
    authority = values.get("authority", "")
    legacy_status = values.get("legacy_aiskill_task_context_status", "")
    yongcodex_supervised = (
        _truthy(values.get("yongcodex_supervised"))
        or task_context_authority == "delegated-to-yongcodex"
        or authority == "yongcodex"
        or os.environ.get("YONGCODEX_SUPERVISED") == "1"
    )
    supervisor_flags = [token for token in tokens if token in SUPERVISOR_FLAGS]
    open_task_queue_flags = [token for token in tokens if token in OPEN_TASK_QUEUE_FLAGS]
    close_task_queue_flags = [token for token in tokens if token in CLOSE_TASK_QUEUE_FLAGS]
    unknown_flags = [
        token
        for token in tokens
        if token.startswith("-") and token not in KNOWN_FLAGS and token not in SKILL_TOKENS
    ]
    positional_text = _text_without_structured_fields(text)
    task_match = TASK_NO_RE.search(positional_text)
    positional_task_no = task_match.group(1) if task_match else None
    yongcodex_task_no = task_numbers.get("yongcodex_task_no") or (
        task_numbers.get("task_no") if yongcodex_supervised else None
    )
    if yongcodex_supervised and not yongcodex_task_no and positional_task_no:
        yongcodex_task_no = positional_task_no
    aiskill_task_no = task_numbers.get("aiskill_task_no")
    if aiskill_task_no:
        legacy_task_no = aiskill_task_no
        task_no_source = "aiskill_task_no"
    elif yongcodex_supervised and yongcodex_task_no:
        legacy_task_no = None
        task_no_source = "yongcodex_task_no"
    else:
        legacy_task_no = positional_task_no or task_numbers.get("task_no")
        task_no_source = "positional" if positional_task_no else ("task_no" if legacy_task_no else None)
    normalization = _normalization_payload(tokens)
    skill_requested = bool(normalization["requested_skills"])

    return {
        "skill": normalization["canonical_entry"] if skill_requested else None,
        "supervisor_requested": bool(supervisor_flags),
        "activation_flag": supervisor_flags[0] if supervisor_flags else None,
        "open_task_queue_requested": bool(open_task_queue_flags),
        "open_task_queue_disabled": bool(close_task_queue_flags),
        "open_task_queue_flag": open_task_queue_flags[0] if open_task_queue_flags else None,
        "task_no": legacy_task_no,
        "task_no_source": task_no_source,
        "yongcodex_task_no": yongcodex_task_no,
        "aiskill_task_no": aiskill_task_no,
        "authority": "yongcodex" if yongcodex_supervised else (authority or "legacy-aiskill"),
        "task_context_authority": task_context_authority,
        "legacy_aiskill_task_context_status": legacy_status,
        "yongcodex_supervised": yongcodex_supervised,
        "unknown_flags": unknown_flags,
        **normalization,
    }


def parse_activation_text(text: str) -> dict[str, Any]:
    return parse_activation_tokens(tokenize_activation(text), raw_text=text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse a wuyong-task-wizard activation string")
    parser.add_argument("activation_text", help="Activation text to parse")
    args = parser.parse_args()
    print(json.dumps(parse_activation_text(args.activation_text), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
