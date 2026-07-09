#!/usr/bin/env python3
"""Validate one Wuyong prompt rendering profile."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
ROOT_TO_VARIABLE = {
    "implementation_root": "IMPLEMENTATION_ROOT",
    "context_root": "CONTEXT_ROOT",
    "artifact_root": "ARTIFACT_ROOT",
    "knowledge_root": "KNOWLEDGE_ROOT",
}
REQUIRED_PROMPT_VARIABLES = {
    "PROJECT",
    "IMPLEMENTATION_ROOT",
    "CONTEXT_ROOT",
    "ARTIFACT_ROOT",
    "KNOWLEDGE_ROOT",
}
SECRET_LIKE_PATTERNS = (
    "token",
    "password",
    "cookie",
    "private_key",
    "sk-",
    "ghp_",
)
REAL_PATH_PATTERNS = (
    r"D:\example-private-workspace",
    "/Users/example-user",
    "github.com/example-org/private_context",
    "private_context/private_project",
    "ExamplePrivateProjectA",
    "ExamplePrivateProjectB",
)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_profile(path: Path) -> dict[str, Any]:
    return json.loads(read_text(path))


def iter_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        strings: list[str] = []
        for item in value:
            strings.extend(iter_strings(item))
        return strings
    if isinstance(value, dict):
        strings = []
        for item in value.values():
            strings.extend(iter_strings(item))
        return strings
    return []


def validate_profile_data(data: dict[str, Any], raw_text: str = "") -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []

    schema_version = data.get("schema_version")
    profile_name = str(data.get("profile_name") or "")
    roots = data.get("roots")
    defaults = data.get("defaults")
    prompt_variables = data.get("prompt_variables")

    if schema_version != 1:
        problems.append("schema_version must be 1")
    if not profile_name:
        problems.append("profile_name must be non-empty")
    if not isinstance(roots, dict):
        problems.append("roots must be an object")
        roots = {}
    if not isinstance(defaults, dict):
        problems.append("defaults must be an object")
        defaults = {}
    if not isinstance(prompt_variables, dict):
        problems.append("prompt_variables must be an object")
        prompt_variables = {}

    for key, variable in ROOT_TO_VARIABLE.items():
        value = roots.get(key)
        if not isinstance(value, str) or not value:
            problems.append(f"roots.{key} must be non-empty")
            continue
        prompt_value = prompt_variables.get(variable)
        if prompt_value != value:
            problems.append(f"prompt_variables.{variable} must match roots.{key}")

    for variable in REQUIRED_PROMPT_VARIABLES:
        value = prompt_variables.get(variable)
        if not isinstance(value, str) or not value:
            problems.append(f"prompt_variables.{variable} must be non-empty")

    if defaults.get("allow_raw_evidence_in_context") is not False:
        problems.append("defaults.allow_raw_evidence_in_context must be false")

    text_to_scan = raw_text or json.dumps(data, ensure_ascii=False, sort_keys=True)
    lowered = text_to_scan.lower()
    for pattern in SECRET_LIKE_PATTERNS:
        if pattern.lower() in lowered:
            problems.append(f"secret-like pattern found: {pattern}")
    for pattern in REAL_PATH_PATTERNS:
        if pattern in text_to_scan:
            problems.append(f"forbidden real path or project pattern found: {pattern}")

    for string_value in iter_strings(data):
        if "\n" in string_value:
            warnings.append("profile contains a multi-line string")

    return {
        "status": "FAIL" if problems else "PASS",
        "profile_name": profile_name,
        "problems": problems,
        "warnings": warnings,
    }


def validate_profile_file(path: Path) -> dict[str, Any]:
    try:
        raw_text = read_text(path)
        data = json.loads(raw_text)
    except Exception as exc:  # noqa: BLE001 - CLI validation boundary.
        return {
            "status": "FAIL",
            "profile_name": "",
            "problems": [f"profile is not parseable JSON: {exc}"],
            "warnings": [],
        }
    if not isinstance(data, dict):
        return {
            "status": "FAIL",
            "profile_name": "",
            "problems": ["profile JSON must be an object"],
            "warnings": [],
        }
    return validate_profile_data(data, raw_text=raw_text)


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"profile_name: {result.get('profile_name', '')}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Wuyong prompt rendering profile")
    parser.add_argument("profile", help="Path to profile JSON")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    result = validate_profile_file(Path(args.profile))
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
