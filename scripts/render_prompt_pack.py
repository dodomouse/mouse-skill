#!/usr/bin/env python3
"""Render copy-ready prompt packs with optional synthetic profile variables."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from validate_profile import load_profile, validate_profile_file


ROOT = Path(__file__).resolve().parent.parent
INDEX_PATH = ROOT / "prompt-packs" / "index.md"
PROMPT_HEADING = "## Prompt"
PLACEHOLDER_RE = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
TASK_WIZARD_DEFAULTS = {
    "USER_REQUEST": "用户还没有提供具体任务。",
    "PROFILE_HINT": "unknown",
    "KNOWN_PATHS": "暂未提供",
    "KNOWN_MATERIALS": "暂未提供",
}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def extract_json_document(text: str) -> str:
    if text.lstrip().startswith("{"):
        return text
    fence = "```json"
    start = text.find(fence)
    if start == -1:
        raise ValueError(f"{INDEX_PATH.relative_to(ROOT).as_posix()} must contain a ```json fenced block")
    json_start = text.find("\n", start)
    if json_start == -1:
        raise ValueError(f"{INDEX_PATH.relative_to(ROOT).as_posix()} has an unterminated ```json fence")
    end = text.find("```", json_start + 1)
    if end == -1:
        raise ValueError(f"{INDEX_PATH.relative_to(ROOT).as_posix()} has an unterminated ```json fenced block")
    return text[json_start + 1 : end].strip()


def load_index() -> dict[str, Any]:
    return json.loads(extract_json_document(read_text(INDEX_PATH)))


def prompt_packs(index: dict[str, Any]) -> list[dict[str, Any]]:
    packs = index.get("prompt_packs")
    if not isinstance(packs, list):
        raise ValueError("prompt-packs/index.md must contain prompt_packs array")
    return packs


def pack_by_name(index: dict[str, Any], name: str) -> dict[str, Any]:
    for pack in prompt_packs(index):
        if pack.get("name") == name:
            return pack
    raise KeyError(f"unknown prompt pack: {name}")


def pack_path(pack: dict[str, Any]) -> Path:
    path_value = pack.get("path")
    if not isinstance(path_value, str) or not path_value:
        raise ValueError(f"prompt pack {pack.get('name', '<unknown>')} is missing path")
    return ROOT / path_value


def extract_prompt(markdown: str) -> str:
    lines = markdown.splitlines()
    for index, line in enumerate(lines):
        if line.strip() == PROMPT_HEADING:
            return "\n".join(lines[index + 1 :]).lstrip() + "\n"
    raise ValueError("prompt pack is missing ## Prompt section")


def placeholders(text: str) -> set[str]:
    return set(PLACEHOLDER_RE.findall(text))


def parse_vars(items: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"--var must use KEY=VALUE format: {item}")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"--var key is empty: {item}")
        values[key] = value
    return values


def resolve_profile_path(path_value: str) -> Path:
    path = Path(path_value)
    if path.is_absolute():
        return path
    return ROOT / path


def load_profile_variables(path_value: str) -> tuple[dict[str, str], dict[str, str]]:
    path = resolve_profile_path(path_value)
    validation = validate_profile_file(path)
    if validation["status"] != "PASS":
        raise ValueError("profile validation failed: " + "; ".join(validation["problems"]))
    profile = load_profile(path)
    prompt_variables = profile.get("prompt_variables")
    if not isinstance(prompt_variables, dict):
        raise ValueError("profile prompt_variables must be an object")
    variables = {str(key): str(value) for key, value in prompt_variables.items()}
    return variables, {
        "path": path_value,
        "profile_name": str(profile.get("profile_name") or ""),
    }


def render_pack(name: str, variables: dict[str, str], profile_info: dict[str, str] | None = None) -> dict[str, Any]:
    index = load_index()
    pack = pack_by_name(index, name)
    path = pack_path(pack)
    if not path.exists():
        raise FileNotFoundError(f"prompt pack file does not exist: {path.relative_to(ROOT).as_posix()}")
    prompt = extract_prompt(read_text(path))
    required = sorted(placeholders(prompt))
    missing = [key for key in required if key not in variables]
    if missing:
        raise ValueError("missing variables: " + ", ".join(missing))
    rendered = prompt
    for key in required:
        rendered = rendered.replace("{{" + key + "}}", variables[key])
    result: dict[str, Any] = {
        "name": name,
        "variables": {key: variables[key] for key in required},
        "rendered_prompt": rendered,
    }
    if profile_info is not None:
        result["profile"] = profile_info
    return result


def list_packs(format_name: str) -> None:
    index = load_index()
    rows = [
        {
            "name": str(pack.get("name", "")),
            "description": str(pack.get("description", "")),
            "variables": list(pack.get("variables", [])),
        }
        for pack in prompt_packs(index)
    ]
    if format_name == "json":
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    for row in rows:
        variables = ", ".join(row["variables"]) if row["variables"] else "-"
        print(f"{row['name']}\t{row['description']}\tvariables: {variables}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Wuyong prompt packs")
    parser.add_argument("--list", action="store_true", help="List available prompt packs")
    parser.add_argument("--name", help="Prompt pack name to render")
    parser.add_argument("--profile", help="Path to profile JSON for prompt variables")
    parser.add_argument("--var", action="append", default=[], help="Template variable in KEY=VALUE format")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    try:
        if args.list:
            list_packs(args.format)
            return 0
        if not args.name:
            parser.error("either --list or --name is required")
        profile_variables: dict[str, str] = {}
        profile_info: dict[str, str] | None = None
        if args.profile:
            profile_variables, profile_info = load_profile_variables(args.profile)
        variables = profile_variables | parse_vars(args.var)
        if args.name == "task-wizard":
            variables = TASK_WIZARD_DEFAULTS | variables
        result = render_pack(args.name, variables, profile_info=profile_info)
        if args.format == "json":
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(result["rendered_prompt"], end="")
        return 0
    except Exception as exc:  # noqa: BLE001 - command-line boundary.
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
