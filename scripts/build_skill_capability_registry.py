#!/usr/bin/env python3
"""Build or check the derived Wuyong skill capability registry."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from skill_capability_lib import (
    CAPABILITY_REGISTRY,
    ROOT,
    build_registry_data,
    normalized_json_data,
    read_existing_capability_registry_generated_at,
    read_text,
    stable_json,
)


def compare_registry(root: Path, expected: dict[str, Any]) -> list[str]:
    path = root / CAPABILITY_REGISTRY
    if not path.exists():
        return [f"{CAPABILITY_REGISTRY} is missing"]
    try:
        current = json.loads(read_text(path))
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return [f"{CAPABILITY_REGISTRY} is not parseable JSON: {exc}"]
    if normalized_json_data(current) != normalized_json_data(expected):
        return [f"{CAPABILITY_REGISTRY} is not up to date"]
    return []


def without_generated_at(data: dict[str, Any]) -> dict[str, Any]:
    copy = dict(data)
    copy.pop("generated_at", None)
    return copy


UNREGISTERED_SKILL_RE = re.compile(r"unregistered skill:? ([A-Za-z0-9_-]+)")
INTERNAL_MODULE_REGISTRY = Path("wuyong-task-wizard/internal-modules/registry.json")


def load_internal_module_ids(root: Path) -> set[str]:
    path = root / INTERNAL_MODULE_REGISTRY
    if not path.exists():
        return set()
    try:
        registry = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return set()
    modules = registry.get("modules", [])
    if not isinstance(modules, list):
        return set()
    return {module.get("module_id") for module in modules if isinstance(module, dict) and module.get("module_id")}


def drift_status(items: list[dict[str, Any]]) -> str:
    if any(item.get("severity") == "error" for item in items):
        return "FAIL"
    if any(item.get("severity") == "warning" for item in items):
        return "WARN"
    return "PASS"


def allow_registered_internal_module_references(root: Path, registry: dict[str, Any]) -> None:
    internal_module_ids = load_internal_module_ids(root)
    if not internal_module_ids:
        return
    drift = registry.get("drift", {})
    items = drift.get("items", [])
    if not isinstance(items, list):
        return
    kept_items: list[dict[str, Any]] = []
    for item in items:
        message = str(item.get("message", ""))
        match = UNREGISTERED_SKILL_RE.search(message)
        if match and match.group(1) in internal_module_ids:
            continue
        kept_items.append(item)
    drift["items"] = kept_items
    drift["status"] = drift_status(kept_items)


def run(root: Path, check: bool = False, preserve_generated_at: bool = True) -> dict[str, Any]:
    existing_generated_at = read_existing_capability_registry_generated_at(root)
    generated_at = existing_generated_at if check and existing_generated_at else None
    registry = build_registry_data(root, generated_at=generated_at)
    allow_registered_internal_module_references(root, registry)
    problems = compare_registry(root, registry) if check else []
    if not check:
        output_path = root / CAPABILITY_REGISTRY
        if preserve_generated_at and output_path.exists() and existing_generated_at:
            try:
                current = json.loads(read_text(output_path))
            except Exception:
                current = {}
            if without_generated_at(current) == without_generated_at(registry):
                registry["generated_at"] = existing_generated_at
            else:
                registry = build_registry_data(root)
                allow_registered_internal_module_references(root, registry)
        output_path = root / CAPABILITY_REGISTRY
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(stable_json(registry), encoding="utf-8")
    drift_status = registry["drift"]["status"]
    sync_status = registry.get("sync", {}).get("status", "UNKNOWN")
    status = "FAIL" if problems or drift_status == "FAIL" or sync_status != "PASS" else ("WARN" if drift_status == "WARN" else "PASS")
    return {
        "status": status,
        "check": check,
        "registry_path": CAPABILITY_REGISTRY,
        "drift": registry["drift"],
        "sync": registry.get("sync", {}),
        "problems": problems,
        "skills_count": len(registry["skills"]),
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"registry_path: {result['registry_path']}")
    print(f"skills_count: {result['skills_count']}")
    print(f"drift_status: {result['drift']['status']}")
    print(f"sync_status: {result.get('sync', {}).get('status', 'UNKNOWN')}")
    stale_skills = result.get("sync", {}).get("stale_skills", [])
    print("sync_stale_skills:")
    if stale_skills:
        for skill in stale_skills:
            print(f"- {skill}")
    else:
        print("(none)")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("drift_items:")
    if result["drift"]["items"]:
        for item in result["drift"]["items"]:
            print(f"- {item['severity']} {item['location']}: {item['message']}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Wuyong skill capability registry")
    parser.add_argument("--check", action="store_true", help="Do not write; fail if generated registry differs")
    parser.add_argument(
        "--preserve-generated-at",
        action="store_true",
        default=True,
        help="Preserve generated_at when the derived registry content is otherwise unchanged",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = parser.parse_args()

    result = run(Path(args.root), check=args.check, preserve_generated_at=args.preserve_generated_at)
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
