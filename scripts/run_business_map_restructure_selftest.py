#!/usr/bin/env python3
"""Validate the business-map promotion and frontend adapter demotion."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
COMPANY_KB_ROOT = Path("D:/workspace/company-knowledge")


def read_json_from_fenced_registry(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    marker = "```json"
    start = text.index(marker) + len(marker)
    end = text.index("```", start)
    return json.loads(text[start:end].strip())


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition: bool, problems: list[str], message: str) -> None:
    if not condition:
        problems.append(message)


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []

    skill_registry = read_json_from_fenced_registry(ROOT / "wuyong-skill-versions.md")
    skills = {item["name"]: item for item in skill_registry["skills"]}
    require("wuyong-business-map" in skills, problems, "wuyong-business-map must be discoverable")
    require(
        "wuyong-frontend-business-map" not in skills,
        problems,
        "wuyong-frontend-business-map must not be a discoverable skill",
    )
    if "wuyong-business-map" in skills:
        require(
            skills["wuyong-business-map"]["path"] == "wuyong-business-map",
            problems,
            "wuyong-business-map registry path must be root-level wuyong-business-map",
        )

    business_skill = ROOT / "wuyong-business-map"
    require((business_skill / "SKILL.md").exists(), problems, "wuyong-business-map/SKILL.md is missing")
    require((business_skill / "VERSION").exists(), problems, "wuyong-business-map/VERSION is missing")
    require(
        (business_skill / "skill.capability.json").exists(),
        problems,
        "wuyong-business-map/skill.capability.json is missing",
    )

    if (business_skill / "SKILL.md").exists():
        skill_text = (business_skill / "SKILL.md").read_text(encoding="utf-8")
        for marker in (
            "name: wuyong-business-map",
            "默认允许联网搜索公开资料",
            "source_id",
            "No-vendor",
        ):
            require(marker in skill_text, problems, f"wuyong-business-map/SKILL.md missing marker: {marker}")

    if (business_skill / "skill.capability.json").exists():
        capability = load_json(business_skill / "skill.capability.json")
        require(capability.get("skill", {}).get("name") == "wuyong-business-map", problems, "business map capability name mismatch")
        require(capability.get("skill", {}).get("path") == "wuyong-business-map", problems, "business map capability path mismatch")
        require(capability.get("risk", {}).get("may_access_network") is True, problems, "business map must allow public network research by default")
        require(
            "wuyong-frontend-business-map" in capability.get("scheduling", {}).get("compatible_modules", []),
            problems,
            "business map must list frontend business map as an internal compatible module",
        )

    module_registry = load_json(ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json")
    modules = {item["module_id"]: item for item in module_registry["modules"]}
    require(
        "wuyong-frontend-business-map" in modules,
        problems,
        "wuyong-frontend-business-map must be registered as an internal module",
    )
    require(
        "wuyong-business-knowledge-manager" not in modules,
        problems,
        "legacy wuyong-business-knowledge-manager must not remain the canonical internal module",
    )
    if "wuyong-frontend-business-map" in modules:
        frontend_module = modules["wuyong-frontend-business-map"]
        require(frontend_module.get("public_discoverable") is False, problems, "frontend module must not be public discoverable")
        require(
            frontend_module.get("entry") == "wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/MODULE.md",
            problems,
            "frontend module entry path mismatch",
        )

    require(
        not (ROOT / "wuyong-frontend-business-map" / "SKILL.md").exists(),
        problems,
        "root wuyong-frontend-business-map skill entry must be removed",
    )

    company_files = [
        COMPANY_KB_ROOT / "README.md",
        COMPANY_KB_ROOT / "AGENTS.md",
        COMPANY_KB_ROOT / "10_知识库" / "08_project-specific_SonoDAQ业务知识库" / "91_知识图谱" / "graph-manifest.json",
    ]
    for path in company_files:
        require(path.exists(), problems, f"company-knowledge file missing: {path}")
    for path in company_files[:2]:
        if path.exists():
            text = path.read_text(encoding="utf-8")
            require("wuyong-business-map" in text, problems, f"{path} must mention wuyong-business-map")
    graph_manifest = company_files[2]
    if graph_manifest.exists():
        manifest = load_json(graph_manifest)
        require(manifest.get("generated_by") == "wuyong-business-map", problems, "business graph manifest generated_by must be wuyong-business-map")
        require(
            manifest.get("legacy_generated_by") == "wuyong-business-knowledge-manager",
            problems,
            "business graph manifest must preserve legacy_generated_by",
        )

    return {
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
        "checked": {
            "skills": sorted(skills),
            "internal_modules_checked": sorted(name for name in modules if "business-map" in name or "business-knowledge" in name),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["status"])
        if result["problems"]:
            print("problems:")
            for problem in result["problems"]:
                print(f"- {problem}")
        else:
            print("problems: (none)")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
