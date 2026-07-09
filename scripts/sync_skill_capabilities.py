#!/usr/bin/env python3
"""Synchronize deterministic skill capability metadata fields.

This is a development/release tool. It never runs from wuyong-task-wizard at
runtime and it does not infer manual risk, routing, trigger, or notes fields.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from skill_capability_lib import ROOT, stable_json, sync_capabilities


def print_text(result: dict) -> None:
    print(result["status"])
    print(f"mode: {result['mode']}")
    print(f"checked_skills_count: {result['checked_skills_count']}")
    print("skills:")
    for skill in result["skills"]:
        print(f"- {skill['name']}: {skill['status']} {skill.get('source_hash', '')}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem['severity']} {problem['location']}: {problem['message']}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning['severity']} {warning['location']}: {warning['message']}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check or update deterministic Wuyong capability metadata fields")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Report capability sync drift without writing files")
    mode.add_argument("--write", action="store_true", help="Update deterministic generated fields and metadata_sync hashes")
    parser.add_argument("--skill", help="Limit sync to one registered skill name")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = parser.parse_args()

    write = bool(args.write)
    result = sync_capabilities(Path(args.root), skill_name=args.skill, write=write)
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
