#!/usr/bin/env python3
"""Validate wuyong-task-wizard internal module registry and module layout."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
LOADER_PATH = ROOT / "wuyong-task-wizard" / "scripts" / "internal_module_loader.py"


def load_loader() -> Any:
    spec = importlib.util.spec_from_file_location("internal_module_loader", LOADER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {LOADER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"internal_module_count: {result.get('internal_module_count', 0)}")
    print("problems:")
    if result.get("problems"):
        for item in result["problems"]:
            print(f"- {item}")
    else:
        print("(none)")
    print("warnings:")
    if result.get("warnings"):
        for item in result["warnings"]:
            print(f"- {item}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Wuyong internal modules")
    parser.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    loader = load_loader()
    wizard_root = Path(args.root) / "wuyong-task-wizard"
    result = loader.validate_registry(wizard_root)
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
