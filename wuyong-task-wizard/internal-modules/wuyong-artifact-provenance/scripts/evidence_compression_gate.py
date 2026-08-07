#!/usr/bin/env python3
"""Compatibility CLI delegating claim checks to the canonical validator."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any


TOOL_PATH = Path(__file__).resolve().with_name("tool.py")


def _tool() -> Any:
    spec = importlib.util.spec_from_file_location("_wuyong_artifact_claim_validator", TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("canonical artifact provenance validator is unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def evaluate(
    claims: list[dict[str, Any]],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    tool = _tool()
    index = tool._manifest_index(manifest)
    problems: list[str] = []
    for claim in claims:
        problems.extend(tool.validate_claim_evidence(claim, index))
    return {"passed": not problems, "problems": problems}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate claim evidence through the canonical provenance validator")
    parser.add_argument("--claims-file", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--artifact-root", required=True)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args(argv)
    tool = _tool()
    try:
        claims_value = tool.secure_read_json_value(
            Path(args.claims_file), label="claim evidence", limit=tool.METADATA_FILE_LIMIT
        )
        claims = claims_value if isinstance(claims_value, list) else [claims_value]
        manifest = tool.secure_read_json(
            Path(args.manifest), label="artifact manifest", limit=tool.METADATA_FILE_LIMIT
        )
        problems = tool.verify_manifest(manifest, Path(args.artifact_root))
        if not all(isinstance(item, dict) for item in claims):
            problems.append("claim evidence must be an object or object array")
        else:
            problems.extend(evaluate(claims, manifest)["problems"])
        result = {"passed": not problems, "problems": problems}
    except Exception as exc:  # noqa: BLE001 - deterministic CLI boundary.
        result = {"passed": False, "problems": [f"{type(exc).__name__}: {exc}"]}
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("# Evidence Compression Gate\n")
        print(f"* passed: {str(result['passed']).lower()}")
        print(f"* problems: {json.dumps(result['problems'], ensure_ascii=False)}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
