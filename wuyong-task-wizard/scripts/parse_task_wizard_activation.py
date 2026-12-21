#!/usr/bin/env python3
"""Canonical public and legacy Wizard activation normalization."""

from __future__ import annotations

import argparse
import json
import re
import shlex
from pathlib import Path
from typing import Any


TASK_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
CANONICAL_TARGETS = {
    "wuyong-less-ai-tone": ("task-wizard+route_modifier=less-ai-tone", "less-ai-tone"),
    "wuyong-simplified-technical-chinese": ("task-wizard+route_modifier=simplified-technical-chinese", "simplified-technical-chinese"),
    "wuyong-task-wizard": ("task-wizard", None),
    "wuyong-code-map": ("task-wizard+route_modifier=code-map", "code-map"),
    "wuyong-code-review": ("task-wizard+route_modifier=code-review", "code-review"),
    "wuyong-architecture": ("task-wizard+route_modifier=architecture", "architecture"),
    "wuyong-business-map": ("task-wizard+route_modifier=business-map", "business-map"),
    "wuyong-business-knowledge": (
        "task-wizard+route_modifier=business-knowledge",
        "business-knowledge",
    ),
    "wuyong-image": ("task-wizard+route_modifier=image", "image"),
    "wuyong-vedio": ("task-wizard+route_modifier=video", "video"),
    "wuyong-voice": ("task-wizard+route_modifier=voice", "voice"),
    "wuyong-task-resume": ("task-wizard+route_modifier=project-resume", "project-resume"),
    "wuyong-workflow-runtime": ("task-wizard+route_modifier=workflow-runtime", "workflow-runtime"),
}
LEGACY_MAP_PATH = (
    Path(__file__).resolve().parents[1]
    / "internal-modules"
    / "legacy-invocation-map.json"
)
LEGACY_SUPERPOWERS_TERMS = (
    "使用 superpowers",
    "use superpowers",
    "must use superpowers",
    "$superpowers:",
    "/superpowers:",
    "@superpowers:",
)
NEGATIVE_LEGACY_SUPERPOWERS_TERMS = (
    "不要使用 superpowers", "不使用 superpowers", "do not use superpowers", "without superpowers"
)
LEGACY_SUPERPOWERS_NOTICE = "Superpowers 支持已移除，本任务使用 Wizard 内建的严格工程规则执行。"
WINDOWS_RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}


def _load_legacy_aliases() -> dict[str, dict[str, Any]]:
    payload = json.loads(LEGACY_MAP_PATH.read_text(encoding="utf-8"))
    aliases = payload.get("legacy_aliases")
    if not isinstance(aliases, dict):
        raise ValueError("legacy-invocation-map.json must define legacy_aliases")
    return {str(key): value for key, value in aliases.items() if isinstance(value, dict)}


LEGACY_ALIASES = _load_legacy_aliases()
ACTIVATION_NAMES = set(CANONICAL_TARGETS) | set(LEGACY_ALIASES)
ACTIVATION_PREFIXES = ("$", "/", "@")
SKILL_TOKENS = ACTIVATION_NAMES | {
    f"{prefix}{name}"
    for prefix in ACTIVATION_PREFIXES
    for name in ACTIVATION_NAMES
}


def tokenize_activation(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def _activation_name(token: str) -> str | None:
    candidate = token[1:] if token[:1] in {"$", "/", "@"} else token
    return candidate if candidate in ACTIVATION_NAMES else None


def _project_resume_arguments(tokens: list[str]) -> tuple[str | None, str | None]:
    positions = [i for i, token in enumerate(tokens) if _activation_name(token) == "wuyong-task-resume"]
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
    return not any(term in lowered for term in NEGATIVE_LEGACY_SUPERPOWERS_TERMS) and any(
        term in lowered for term in LEGACY_SUPERPOWERS_TERMS
    )


def _normalization_payload(tokens: list[str], *, legacy_superpowers: bool) -> dict[str, Any]:
    names = _unique([name for token in tokens if (name := _activation_name(token)) is not None])
    requested_skills = [name for name in names if name in CANONICAL_TARGETS]
    legacy_names = [name for name in names if name in LEGACY_ALIASES]
    modifiers = [
        modifier
        for name in requested_skills
        for modifier in [CANONICAL_TARGETS[name][1]]
        if modifier is not None
    ]
    for name in legacy_names:
        modifier = LEGACY_ALIASES[name].get("route_modifier")
        if isinstance(modifier, str) and modifier:
            modifiers.append(modifier)
    preferences = [
        str(LEGACY_ALIASES[name]["execution_preference"])
        for name in legacy_names
        if LEGACY_ALIASES[name].get("execution_preference")
    ]
    records: list[dict[str, Any]] = [
        {
            "requested_skill": name,
            "normalization_target": CANONICAL_TARGETS[name][0],
            "status": "canonical" if name == "wuyong-task-wizard" else "compatibility-normalized",
        }
        for name in requested_skills
    ]
    records.extend(
        {
            "legacy_alias": name,
            "normalization_target": str(LEGACY_ALIASES[name].get("normalized_to") or "wuyong-task-wizard"),
            "status": "legacy-normalized",
            "loaded_components": [],
        }
        for name in legacy_names
    )
    if legacy_superpowers:
        records.append(
            {
                "legacy_request": "superpowers",
                "normalization_target": "wizard-strict-execution",
                "status": "compatibility-normalized",
                "loaded_components": [],
            }
        )
    normalized = bool(names) or legacy_superpowers
    return {
        "canonical_entry": "wuyong-task-wizard" if normalized else None,
        "normalization_status": (
            "legacy-normalized"
            if legacy_names or legacy_superpowers
            else (
                "compatibility-normalized"
                if requested_skills and requested_skills != ["wuyong-task-wizard"]
                else ("canonical" if normalized else "not-requested")
            )
        ),
        "requested_skills": requested_skills,
        "legacy_aliases": legacy_names,
        "requested_modifiers": _unique(modifiers),
        "requested_capabilities": [],
        "execution_preference": preferences[-1] if preferences else None,
        "parallelize_only_independent_work": any(
            bool(LEGACY_ALIASES[name].get("parallelize_only_independent_work")) for name in legacy_names
        ),
        "runtime": next(
            (str(LEGACY_ALIASES[name]["runtime"]) for name in reversed(legacy_names) if LEGACY_ALIASES[name].get("runtime")),
            None,
        ),
        "runtime_admission_required": any(
            bool(LEGACY_ALIASES[name].get("runtime_admission_required")) for name in legacy_names
        ),
        "runtime_artifact_created": False,
        "normalization_records": records,
    }


def parse_activation_tokens(tokens: list[str], raw_text: str | None = None) -> dict[str, Any]:
    text = raw_text if raw_text is not None else " ".join(tokens)
    task_id, activation_error = _project_resume_arguments(tokens)
    legacy_superpowers = _legacy_superpowers_requested(text)
    normalization = _normalization_payload(tokens, legacy_superpowers=legacy_superpowers)
    if activation_error is not None:
        normalization.update(
            canonical_entry=None,
            normalization_status="blocked",
            requested_modifiers=[],
            execution_preference=None,
            runtime=None,
            runtime_admission_required=False,
            normalization_records=[{**record, "status": "blocked"} for record in normalization["normalization_records"]],
        )
    return {
        "skill": normalization["canonical_entry"],
        "task_id": task_id,
        "task_id_source": "project-resume-positional" if task_id is not None else None,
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
    parser.add_argument("activation_text")
    args = parser.parse_args()
    print(json.dumps(parse_activation_text(args.activation_text), ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
