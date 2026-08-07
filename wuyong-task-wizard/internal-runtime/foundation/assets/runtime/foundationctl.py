#!/usr/bin/env python3
"""Runtime Foundation CLI, including live Verification Gate execution."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import foundationctl_core
import verification_runtime


def _extract_global_options(argv: list[str]) -> list[str]:
    normalized: list[str] = []
    remaining = list(argv)
    for option in ("--format", "--runtime-root", "--artifact-root"):
        if option not in remaining:
            continue
        index = remaining.index(option)
        if index + 1 >= len(remaining):
            break
        value = remaining[index + 1]
        del remaining[index : index + 2]
        normalized.extend([option, value])
    normalized.extend(remaining)
    return normalized


def _requested_domain(argv: list[str]) -> str:
    value_options = {"--format", "--runtime-root", "--artifact-root"}
    skip_value = False
    for item in argv:
        if skip_value:
            skip_value = False
            continue
        if item in value_options:
            skip_value = True
            continue
        if not item.startswith("-"):
            return item
    return ""


def _emit(payload: dict, fmt: str) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("completion_decision", payload.get("status", "UNKNOWN")))
    return 0 if payload.get("completion_decision") == "pass" else 1


def _verification_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="foundationctl.py verification")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--runtime-root", default="")
    parser.add_argument("--artifact-root", default="")
    parser.add_argument("domain", choices=("verification",))
    sub = parser.add_subparsers(dest="verification_cmd", required=True)
    run = sub.add_parser("run-and-evaluate")
    run.add_argument("--contract", required=True)
    run.add_argument("--repository-root", required=True)
    run.add_argument("--cwd", required=True)
    run.add_argument("--evidence-root", default="")
    args = parser.parse_args(_extract_global_options(argv))
    try:
        result = verification_runtime.run_and_evaluate(
            Path(args.contract),
            Path(args.repository_root),
            Path(args.cwd),
            Path(args.evidence_root) if args.evidence_root else None,
            Path(args.artifact_root) if args.artifact_root else None,
        )
    except Exception as exc:
        return _emit(
            {
                "status": "FAIL",
                "completion_decision": "blocked",
                "error_code": "verification_runtime_error",
                "message": str(exc),
            },
            args.format,
        )
    return _emit(result, args.format)


def main() -> int:
    if _requested_domain(sys.argv[1:]) == "verification":
        return _verification_main(sys.argv[1:])
    return foundationctl_core.main()


if __name__ == "__main__":
    raise SystemExit(main())
