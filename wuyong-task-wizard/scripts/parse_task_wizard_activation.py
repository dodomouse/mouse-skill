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
TASK_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
STRUCTURED_TASK_NO_RE = re.compile(
    r"\b(?P<key>task_no|yongcodex_task_no|aiskill_task_no)\s*[:=：]\s*(?P<value>\d{6})\b"
)
STRUCTURED_VALUE_RE = re.compile(
    r"\b(?P<key>authority|task_context_authority|legacy_aiskill_task_context_status|yongcodex_supervised)"
    r"\s*[:=：]\s*(?P<value>[^，,\s]+)"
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
    "wuyong-task-resume": (
        "task-wizard+route_modifier=project-resume",
        "project-resume",
        None,
    ),
    "wuyong-workflow-runtime": (
        "task-wizard+route_modifier=workflow-runtime",
        "workflow-runtime",
        None,
    ),
    "wuyong-loop-task": ("task-wizard+route_modifier=bounded-loop", "bounded-loop", None),
    "wuyong-habit-ultra": ("task-wizard+habit_profile=ultra", None, "ultra"),
}
SKILL_TOKENS = set(ACTIVATION_TARGETS) | {f"${name}" for name in ACTIVATION_TARGETS}
LEGACY_SUPERPOWERS_TERMS = (
    "使用 superpowers",
    "use superpowers",
    "must use superpowers",
    "$superpowers:",
)
NEGATIVE_LEGACY_SUPERPOWERS_TERMS = (
    "不要使用 superpowers",
    "不使用 superpowers",
    "do not use superpowers",
    "without superpowers",
)
LEGACY_SUPERPOWERS_NOTICE = (
    "Superpowers 支持已移除，本任务使用 Wizard 内建的严格工程规则执行。"
)
WINDOWS_RESERVED_NAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}


def tokenize_activation(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def _structured_task_numbers(text: str) -> dict[str, str]:
    return {
        match.group("key"): match.group("value")
        for match in STRUCTURED_TASK_NO_RE.finditer(text)
    }


def _structured_values(text: str) -> dict[str, str]:
    return {
        match.group("key"): match.group("value").strip()
        for match in STRUCTURED_VALUE_RE.finditer(text)
    }


def _text_without_structured_fields(text: str) -> str:
    return STRUCTURED_VALUE_RE.sub(" ", STRUCTURED_TASK_NO_RE.sub(" ", text))


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on"}


def _registered_skill_name(token: str) -> str | None:
    candidate = token[1:] if token.startswith("$") else token
    return candidate if candidate in ACTIVATION_TARGETS else None


def _project_resume_arguments(tokens: list[str]) -> tuple[str | None, str | None]:
    positions = [
        index
        for index, token in enumerate(tokens)
        if _registered_skill_name(token) == "wuyong-task-resume"
    ]
    if not positions:
        return None, None
    if len(positions) != 1 or positions[0] != 0 or len(tokens) not in {1, 2}:
        return None, "project-resume-unexpected-arguments"
    if len(tokens) == 1:
        return None, None

    task_id = tokens[1]
    if (
        not TASK_ID_PATTERN.fullmatch(task_id)
        or task_id in {".", ".."}
        or task_id.endswith(".")
        or task_id.casefold() in WINDOWS_RESERVED_NAMES
    ):
        return None, "project-resume-invalid-task-id"
    return task_id, None


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _legacy_superpowers_requested(text: str) -> bool:
    lowered = text.lower()
    if any(term in lowered for term in NEGATIVE_LEGACY_SUPERPOWERS_TERMS):
        return False
    return any(term in lowered for term in LEGACY_SUPERPOWERS_TERMS)


def _normalization_payload(tokens: list[str], *, legacy_superpowers: bool) -> dict[str, Any]:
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
    normalized = bool(requested_skills) or legacy_superpowers
    compatibility = legacy_superpowers or any(
        name != "wuyong-task-wizard" for name in requested_skills
    )
    records: list[dict[str, str]] = [
        {
            "requested_skill": name,
            "normalization_target": ACTIVATION_TARGETS[name][0],
            "status": "canonical" if name == "wuyong-task-wizard" else "compatibility-normalized",
        }
        for name in requested_skills
    ]
    if legacy_superpowers:
        records.append(
            {
                "legacy_request": "superpowers",
                "normalization_target": "wizard-strict-execution",
                "status": "compatibility-normalized",
            }
        )
    return {
        "canonical_entry": "wuyong-task-wizard" if normalized else None,
        "normalization_status": (
            "legacy-normalized"
            if legacy_superpowers
            else (
                "compatibility-normalized"
                if compatibility
                else ("canonical" if normalized else "not-requested")
            )
        ),
        "requested_skills": requested_skills,
        "requested_modifiers": requested_modifiers,
        "requested_capabilities": [],
        "requested_habit_profile": requested_profiles[-1] if requested_profiles else "not-required",
        "normalization_records": records,
    }


def parse_activation_tokens(tokens: list[str], raw_text: str | None = None) -> dict[str, Any]:
    text = raw_text if raw_text is not None else " ".join(tokens)
    task_id, activation_error = _project_resume_arguments(tokens)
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
        task_no = aiskill_task_no
        task_no_source = "aiskill_task_no"
    elif yongcodex_supervised and yongcodex_task_no:
        task_no = None
        task_no_source = "yongcodex_task_no"
    else:
        task_no = positional_task_no or task_numbers.get("task_no")
        task_no_source = "positional" if positional_task_no else ("task_no" if task_no else None)

    legacy_superpowers = _legacy_superpowers_requested(text)
    normalization = _normalization_payload(tokens, legacy_superpowers=legacy_superpowers)
    if activation_error is not None:
        normalization.update(
            {
                "canonical_entry": None,
                "normalization_status": "blocked",
                "requested_modifiers": [],
                "requested_habit_profile": "not-required",
                "normalization_records": [
                    {**record, "status": "blocked"}
                    for record in normalization["normalization_records"]
                ],
            }
        )
        task_no = None
        task_no_source = None
        yongcodex_task_no = None
        aiskill_task_no = None
    elif task_id is not None:
        task_no = None
        task_no_source = None
        yongcodex_task_no = None
        aiskill_task_no = None
    return {
        "skill": normalization["canonical_entry"],
        "supervisor_requested": bool(supervisor_flags),
        "activation_flag": supervisor_flags[0] if supervisor_flags else None,
        "open_task_queue_requested": bool(open_task_queue_flags),
        "open_task_queue_disabled": bool(close_task_queue_flags),
        "open_task_queue_flag": open_task_queue_flags[0] if open_task_queue_flags else None,
        "task_no": task_no,
        "task_no_source": task_no_source,
        "task_id": task_id,
        "task_id_source": "project-resume-positional" if task_id is not None else None,
        "yongcodex_task_no": yongcodex_task_no,
        "aiskill_task_no": aiskill_task_no,
        "authority": "yongcodex" if yongcodex_supervised else (authority or "legacy-aiskill"),
        "task_context_authority": task_context_authority,
        "legacy_aiskill_task_context_status": legacy_status,
        "yongcodex_supervised": yongcodex_supervised,
        "unknown_flags": unknown_flags,
        "activation_error": activation_error,
        "legacy_request": "superpowers" if legacy_superpowers else None,
        "normalized_to": "wizard-strict-execution" if legacy_superpowers else None,
        "external_provider_called": False,
        "legacy_notice": LEGACY_SUPERPOWERS_NOTICE if legacy_superpowers else None,
        **normalization,
    }


def parse_activation_text(text: str) -> dict[str, Any]:
    return parse_activation_tokens(tokenize_activation(text), raw_text=text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse a wuyong-task-wizard activation string")
    parser.add_argument("activation_text", help="Activation text to parse")
    args = parser.parse_args()
    print(
        json.dumps(
            parse_activation_text(args.activation_text),
            ensure_ascii=True,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
