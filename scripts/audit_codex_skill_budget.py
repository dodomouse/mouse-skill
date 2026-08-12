#!/usr/bin/env python3
"""Estimate Codex-visible Wuyong skill index budget."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from wuyong_skill_sets import PUBLIC_INSTALLABLE_SKILLS, INTERNAL_MODULES
from wuyong_skill_versions import skill_names
from context_governance import audit as context_governance_audit


ROOT = Path(__file__).resolve().parent.parent
LEGACY_RECOMMENDED_DISCOVERABLE = 7
MAX_DESCRIPTION_CHARS = 100
RECOMMENDED_INDEX_CHARS = 2500


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def frontmatter_description(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not match:
        return ""
    for line in match.group(1).splitlines():
        if line.startswith("description:"):
            return line.split(":", 1)[1].strip().strip('"').strip("'")
    return ""


def run_audit() -> dict[str, Any]:
    context_governance = context_governance_audit(ROOT)
    registry_skill_names = skill_names()
    repo_skill_names = sorted(
        path.name
        for path in ROOT.glob("wuyong-*")
        if path.is_dir() and (path / "SKILL.md").exists()
    )
    duplicate_names = sorted({name for name in repo_skill_names if repo_skill_names.count(name) > 1})
    descriptions = []
    for name in registry_skill_names:
        skill_path = ROOT / name / "SKILL.md"
        description = frontmatter_description(skill_path)
        descriptions.append(
            {
                "name": name,
                "description_chars": len(description),
                "path_chars": len(f"{name}/SKILL.md"),
                "description": description,
            }
        )
    total_description_chars = sum(item["description_chars"] for item in descriptions)
    total_name_chars = sum(len(name) for name in registry_skill_names)
    estimated_path_chars = sum(item["path_chars"] for item in descriptions)
    estimated_total_index_chars = total_description_chars + total_name_chars + estimated_path_chars
    module_registry_path = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"
    module_count = 0
    declared_module_count = None
    baseline_description_chars = total_description_chars
    if module_registry_path.exists():
        registry = json.loads(module_registry_path.read_text(encoding="utf-8"))
        modules = registry.get("modules", [])
        declared_module_count = registry.get("internal_module_count")
        module_count = len(modules)
        for item in modules:
            when_to_load = item.get("when_to_load") or []
            if when_to_load:
                baseline_description_chars += len(str(when_to_load[0]))
            else:
                baseline_description_chars += len(str(item.get("module_id") or ""))
    legacy_skill_count = len(registry_skill_names) + module_count
    legacy_estimated_index_chars = baseline_description_chars + sum(len(name) for name in registry_skill_names) + sum(len(name) for name in INTERNAL_MODULES)
    reduction_percentage = 0.0
    if legacy_estimated_index_chars:
        reduction_percentage = round((legacy_estimated_index_chars - estimated_total_index_chars) / legacy_estimated_index_chars * 100, 2)
    problems: list[str] = []
    warnings: list[str] = []
    if tuple(registry_skill_names) != tuple(PUBLIC_INSTALLABLE_SKILLS):
        problems.append(
            "PUBLIC_INSTALLABLE_SKILLS must match registry order; "
            f"registry {registry_skill_names}; shared set {list(PUBLIC_INSTALLABLE_SKILLS)}"
        )
    if sorted(registry_skill_names) != repo_skill_names:
        problems.append(
            "root discoverable skill directories must match registry; "
            f"registry {sorted(registry_skill_names)}; root skill dirs {repo_skill_names}"
        )
    if declared_module_count is None:
        problems.append("internal module registry must declare internal_module_count")
    elif module_count != int(declared_module_count):
        problems.append(f"internal module count mismatch: declared {declared_module_count}; found {module_count}")
    for item in descriptions:
        if item["description_chars"] > MAX_DESCRIPTION_CHARS:
            warnings.append(f"{item['name']} description exceeds {MAX_DESCRIPTION_CHARS} chars")
    if estimated_total_index_chars > RECOMMENDED_INDEX_CHARS:
        warnings.append(f"estimated index chars exceed recommended {RECOMMENDED_INDEX_CHARS}")
    problems.extend(context_governance.get("problems", []))
    return {
        "status": "FAIL" if problems else ("WARN" if warnings else "PASS"),
        "context_governance": context_governance,
        "estimate_note": "This is a repository-side character estimate, not Codex tokenizer output.",
        "public_installable_skill_count": len(registry_skill_names),
        "discoverable_skill_count": len(registry_skill_names),
        "discoverable_skill_policy": {
            "source_of_truth": "wuyong-skill-versions.md",
            "legacy_recommended_discoverable": LEGACY_RECOMMENDED_DISCOVERABLE,
            "legacy_target_is_fail_condition": False,
            "note": "V8.2 allows the current registry count; the legacy target is advisory only.",
        },
        "skill_names": registry_skill_names,
        "internal_module_count": module_count,
        "total_description_chars": total_description_chars,
        "total_name_chars": total_name_chars,
        "estimated_path_chars": estimated_path_chars,
        "estimated_total_index_chars": estimated_total_index_chars,
        "duplicate_names": duplicate_names,
        "top_contributors": sorted(descriptions, key=lambda item: item["description_chars"], reverse=True),
        "legacy_estimate": {
            "skill_count": legacy_skill_count,
            "description_chars": baseline_description_chars,
            "estimated_index_chars": legacy_estimated_index_chars,
        },
        "reduction_percentage": reduction_percentage,
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    for key in (
        "public_installable_skill_count",
        "internal_module_count",
        "total_description_chars",
        "estimated_total_index_chars",
        "reduction_percentage",
    ):
        print(f"{key}: {result.get(key)}")
    policy = result.get("discoverable_skill_policy") or {}
    if policy:
        print(f"legacy_recommended_discoverable: {policy.get('legacy_recommended_discoverable')} (advisory)")
    if result.get("problems"):
        print("problems:")
        for problem in result["problems"]:
            print(f"- {problem}")
    if result.get("warnings"):
        print("warnings:")
        for warning in result["warnings"]:
            print(f"- {warning}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Codex skill context budget estimate")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_audit()
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result["status"] in {"PASS", "WARN"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
