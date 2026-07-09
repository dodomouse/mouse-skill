#!/usr/bin/env python3
"""Selftest for Codex TUI transcript overlay keymap guard."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))


def main() -> int:
    problems: list[str] = []
    try:
        from codex_tui_keymap_guard import (
            ensure_open_transcript_disabled,
            open_transcript_disabled,
        )
    except Exception as exc:  # noqa: BLE001 - report deterministic missing guard.
        print("FAIL codex tui keymap guard selftest")
        print("problems:")
        print(f"- missing or invalid codex_tui_keymap_guard.py: {type(exc).__name__}: {exc}")
        return 1

    empty_config = "model = \"gpt-5\"\n"
    patched, changed = ensure_open_transcript_disabled(empty_config)
    if not changed or "[tui.keymap.global]" not in patched or "open_transcript = []" not in patched:
        problems.append("missing keymap table must be patched with open_transcript = []")
    if not open_transcript_disabled(patched):
        problems.append("patched missing keymap table must parse as disabled")

    second, changed_again = ensure_open_transcript_disabled(patched)
    if changed_again or second.count("[tui.keymap.global]") != 1 or second.count("open_transcript = []") != 1:
        problems.append("patch must be idempotent")

    existing_binding = "[tui.keymap.global]\nopen_transcript = \"ctrl-t\"\nfoo = \"bar\"\n"
    replaced, replaced_changed = ensure_open_transcript_disabled(existing_binding)
    if not replaced_changed or "open_transcript = \"ctrl-t\"" in replaced:
        problems.append("existing open_transcript binding must be replaced")
    if "foo = \"bar\"" not in replaced:
        problems.append("other keymap entries must be preserved")

    existing_table = "[tui.keymap.global]\nfoo = \"bar\"\n\n[tui.keymap.composer]\nesc = []\n"
    appended, appended_changed = ensure_open_transcript_disabled(existing_table)
    if not appended_changed or appended.find("open_transcript = []") > appended.find("[tui.keymap.composer]"):
        problems.append("missing key must be appended inside tui.keymap.global")

    with tempfile.TemporaryDirectory(prefix="codex-tui-keymap-") as tmp:
        config_path = Path(tmp) / "config.toml"
        check = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "codex_tui_keymap_guard.py"),
                "--config",
                str(config_path),
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if check.returncode == 0:
            problems.append("missing config must fail check mode until --fix is used")
        if config_path.exists():
            problems.append("check mode must not create config file")

        bound_config = Path(tmp) / "bound-config.toml"
        original_bound_text = "[tui.keymap.global]\nopen_transcript = \"ctrl-t\"\n"
        bound_config.write_text(original_bound_text, encoding="utf-8")
        bound_check = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "codex_tui_keymap_guard.py"),
                "--config",
                str(bound_config),
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if bound_check.returncode == 0:
            problems.append("bound config must fail check mode until --fix is used")
        if bound_config.read_text(encoding="utf-8") != original_bound_text:
            problems.append("check mode must not rewrite an existing bound config")

        fix = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "codex_tui_keymap_guard.py"),
                "--config",
                str(config_path),
                "--fix",
                "--format",
                "json",
            ],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if fix.returncode != 0:
            problems.append(f"fix mode must succeed, got returncode={fix.returncode}")
        if not config_path.exists() or not open_transcript_disabled(config_path.read_text(encoding="utf-8")):
            problems.append("fix mode must write disabled open_transcript config")
        try:
            payload = json.loads(fix.stdout)
        except json.JSONDecodeError as exc:
            problems.append(f"fix mode must emit JSON: {exc}")
        else:
            if payload.get("status") != "fixed" or payload.get("open_transcript_disabled") is not True:
                problems.append("fix mode JSON must report fixed disabled config")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} codex tui keymap guard selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
