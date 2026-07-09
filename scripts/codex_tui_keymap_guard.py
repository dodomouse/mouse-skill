#!/usr/bin/env python3
"""Check or fix Codex TUI keymap binding for transcript overlay."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback.
    tomllib = None  # type: ignore[assignment]


GLOBAL_KEYMAP_TABLE_RE = re.compile(r"(?m)^\s*\[tui\.keymap\.global\]\s*(?:#.*)?$")
ANY_TABLE_RE = re.compile(r"(?m)^\s*\[[^\]\n]+\]\s*(?:#.*)?$")
OPEN_TRANSCRIPT_RE = re.compile(r"(?m)^(\s*)open_transcript\s*=.*$")


def default_config_path() -> Path:
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        return Path(codex_home).expanduser() / "config.toml"
    return Path.home() / ".codex" / "config.toml"


def _global_table_span(text: str) -> tuple[int, int, int] | None:
    table = GLOBAL_KEYMAP_TABLE_RE.search(text)
    if not table:
        return None
    next_table = ANY_TABLE_RE.search(text, table.end())
    end = next_table.start() if next_table else len(text)
    return table.start(), table.end(), end


def open_transcript_disabled(text: str) -> bool:
    if tomllib is None:
        return "open_transcript = []" in text
    try:
        data = tomllib.loads(text)
    except Exception:  # noqa: BLE001 - invalid TOML is not a disabled config.
        return False
    value: Any = (
        data.get("tui", {})
        .get("keymap", {})
        .get("global", {})
        .get("open_transcript")
    )
    return value == []


def ensure_open_transcript_disabled(text: str) -> tuple[str, bool]:
    if open_transcript_disabled(text):
        return text, False

    span = _global_table_span(text)
    if span is None:
        prefix = text
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        if prefix and not prefix.endswith("\n\n"):
            prefix += "\n"
        return prefix + "[tui.keymap.global]\nopen_transcript = []\n", True

    _, body_start, body_end = span
    body = text[body_start:body_end]
    match = OPEN_TRANSCRIPT_RE.search(body)
    if match:
        replaced = OPEN_TRANSCRIPT_RE.sub(r"\1open_transcript = []", body, count=1)
        return text[:body_start] + replaced + text[body_end:], True

    insertion = "open_transcript = []\n"
    if body and not body.endswith("\n"):
        insertion = "\n" + insertion
    return text[:body_end] + insertion + text[body_end:], True


def evaluate_config(path: Path, *, fix: bool) -> dict[str, Any]:
    existed = path.exists()
    text = path.read_text(encoding="utf-8") if existed else ""
    disabled_before = open_transcript_disabled(text) if existed else False
    result: dict[str, Any] = {
        "config_path": str(path),
        "config_exists": existed,
        "open_transcript_disabled": disabled_before,
        "changed": False,
        "status": "disabled" if disabled_before else "needs-fix",
    }
    if disabled_before or not fix:
        return result

    new_text, changed = ensure_open_transcript_disabled(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new_text, encoding="utf-8")
    result.update(
        {
            "config_exists": True,
            "open_transcript_disabled": open_transcript_disabled(new_text),
            "changed": changed,
            "status": "fixed" if open_transcript_disabled(new_text) else "error",
        }
    )
    return result


def print_text(result: dict[str, Any]) -> None:
    print(f"config_path={result['config_path']}")
    print(f"config_exists={str(result['config_exists']).lower()}")
    print(f"open_transcript_disabled={str(result['open_transcript_disabled']).lower()}")
    print(f"changed={str(result['changed']).lower()}")
    print(f"status={result['status']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check or fix Codex TUI transcript overlay keymap")
    parser.add_argument("--config", type=Path, default=None, help="Path to Codex config.toml")
    parser.add_argument("--fix", action="store_true", help="Write open_transcript = [] when missing or bound")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    path = (args.config or default_config_path()).expanduser()
    result = evaluate_config(path, fix=args.fix)
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_text(result)
    return 0 if result["status"] in {"disabled", "fixed"} and result["open_transcript_disabled"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
