#!/usr/bin/env python3
"""Validate per-skill Wuyong capability metadata."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from skill_capability_lib import ROOT, stable_json, validate_capabilities


def run(root: Path = ROOT, use_schema: bool = False, use_sync: bool = False) -> dict[str, Any]:
    return validate_capabilities(root, use_schema=use_schema, use_sync=use_sync)


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"checked_skills_count: {result['checked_skills_count']}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem['severity']} {problem['location']}: {problem['message']}")
    else:
        print("(none)")
    schema = result.get("schema_validation", {})
    if schema.get("enabled"):
        print("schema_validation:")
        print(f"- engine: {schema.get('engine')}")
        print(f"- status: {schema.get('status')}")
        if schema.get("problems"):
            for problem in schema["problems"]:
                print(f"- {problem['severity']} {problem['location']}: {problem['message']}")
        else:
            print("- problems: (none)")
    sync = result.get("sync_validation", {})
    if sync.get("mode") or sync.get("enabled"):
        print("sync_validation:")
        print(f"- status: {sync.get('status')}")
        print(f"- checked_skills_count: {sync.get('checked_skills_count')}")
        if sync.get("problems"):
            for problem in sync["problems"]:
                print(f"- {problem['severity']} {problem['location']}: {problem['message']}")
        else:
            print("- problems: (none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning['severity']} {warning['location']}: {warning['message']}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Wuyong skill capability metadata")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--schema", action="store_true", help="Also validate skill.capability.json files against the JSON Schema")
    parser.add_argument("--sync", action="store_true", help="Also validate metadata_sync source hashes and generated fields")
    parser.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = parser.parse_args()

    result = validate_capabilities(Path(args.root), use_schema=args.schema, use_sync=args.sync)
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
