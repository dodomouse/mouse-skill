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
SKILL_TOKENS = {"$wuyong-task-wizard", "wuyong-task-wizard"}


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
    skill_requested = any(token in SKILL_TOKENS for token in tokens) or any(token in text for token in SKILL_TOKENS)

    return {
        "skill": "wuyong-task-wizard" if skill_requested else None,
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
