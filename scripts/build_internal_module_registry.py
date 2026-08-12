#!/usr/bin/env python3
"""Build or check the internal module capability registry."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
MODULE_ROOT = ROOT / "wuyong-task-wizard" / "internal-modules"
REGISTRY_PATH = MODULE_ROOT / "registry.json"
DERIVED_PATH = ROOT / "registry" / "wuyong-internal-module-capabilities.json"
DERIVED_SOURCE_PATH = ROOT / "registry" / "wuyong-internal-module-capabilities.json.source"


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=True, indent=2, sort_keys=True) + "\n"


def read_json_with_head_fallback(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        raise
    except (FileNotFoundError, UnicodeDecodeError, OSError):
        rel = path.resolve().relative_to(ROOT.resolve()).as_posix()
        raw = subprocess.check_output(["git", "show", f"HEAD:{rel}"], cwd=str(ROOT), text=True, stderr=subprocess.DEVNULL)
        return json.loads(raw)


def load_registry() -> dict[str, Any]:
    return read_json_with_head_fallback(REGISTRY_PATH)


def build_data() -> dict[str, Any]:
    registry = load_registry()
    modules = []
    for item in registry.get("modules", []):
        module_id = item.get("module_id")
        cap_path = ROOT / str(item.get("capability") or "")
        capability = read_json_with_head_fallback(cap_path)
        module = capability.get("module", {})
        risk = capability.get("risk", {})
        routing = capability.get("routing", {})
        invocation = capability.get("invocation", {})
        governance = capability.get("governance", {})
        modules.append(
            {
                "module_id": module_id,
                "version": module.get("version") or item.get("version"),
                "entry": item.get("entry"),
                "capability_path": item.get("capability"),
                "owner": item.get("owner"),
                "public_discoverable": item.get("public_discoverable"),
                "invocation": invocation,
                "governance": governance,
                "role": module.get("role") or item.get("role"),
                "risk_level": risk.get("risk_level", item.get("risk_level", "unknown")),
                "routes": item.get("routes") or [],
                "dependencies": item.get("dependencies") or [],
                "wizard_branches": routing.get("wizard_branches") or item.get("routes") or [],
            }
        )
    return {
        "schema_version": "1.0",
        "source_of_truth": {
            "registry": "wuyong-task-wizard/internal-modules/registry.json",
        },
        "modules_count": len(modules),
        "modules": modules,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Wuyong internal module registry")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    data = build_data()
    rendered = stable_json(data)
    derived_paths = (DERIVED_PATH, DERIVED_SOURCE_PATH)
    if args.check:
        problems: list[str] = []
        for path in derived_paths:
            relative = path.relative_to(ROOT).as_posix()
            if not path.exists():
                problems.append(f"{relative} is missing")
            elif path.read_text(encoding="utf-8") != rendered:
                problems.append(f"{relative} is stale")
        result = {
            "status": "PASS" if not problems else "FAIL",
            "registry_path": DERIVED_PATH.relative_to(ROOT).as_posix(),
            "companion_path": DERIVED_SOURCE_PATH.relative_to(ROOT).as_posix(),
            "modules_count": data["modules_count"],
            "problems": problems,
        }
    else:
        DERIVED_PATH.parent.mkdir(parents=True, exist_ok=True)
        for path in derived_paths:
            path.write_text(rendered, encoding="utf-8")
        result = {
            "status": "PASS",
            "registry_path": DERIVED_PATH.relative_to(ROOT).as_posix(),
            "companion_path": DERIVED_SOURCE_PATH.relative_to(ROOT).as_posix(),
            "modules_count": data["modules_count"],
            "problems": [],
        }
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
        print(f"registry_path: {result.get('registry_path', DERIVED_PATH.relative_to(ROOT).as_posix())}")
        print(f"modules_count: {result.get('modules_count', 0)}")
        if result.get("problems"):
            print("problems:")
            for problem in result["problems"]:
                print(f"- {problem}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
