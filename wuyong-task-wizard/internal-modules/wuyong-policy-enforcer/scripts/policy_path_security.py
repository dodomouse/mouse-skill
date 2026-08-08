#!/usr/bin/env python3
"""Deterministic credential-path boundary for Policy Enforcer."""

from __future__ import annotations

from pathlib import Path


SENSITIVE_PATH_PARTS = {
    ".env",
    "secret",
    "secrets",
    "token",
    "tokens",
    "private_key",
    "private-key",
    "credential",
    "credentials",
}


def is_sensitive_path(path: Path | str) -> bool:
    value = Path(str(path))
    parts = {part.lower() for part in value.parts}
    stems = {Path(part).stem.lower() for part in value.parts}
    name = value.name.lower()
    public_env_template = name in {
        ".env.example",
        ".env.sample",
        ".env.template",
        ".env.defaults",
    }
    return bool(
        not public_env_template
        and (
        parts.intersection(SENSITIVE_PATH_PARTS)
        or stems.intersection(SENSITIVE_PATH_PARTS)
        or name.startswith(".env")
        or "private_key" in name
        or "private-key" in name
        or "credential" in name
        )
    )
