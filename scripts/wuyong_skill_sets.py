"""Shared skill/module sets for the Wuyong skill repository."""

from __future__ import annotations

import json
from pathlib import Path

from wuyong_skill_versions import skill_names


ROOT = Path(__file__).resolve().parent.parent
INTERNAL_MODULE_REGISTRY = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"


def load_internal_module_ids_from_registry(path: Path = INTERNAL_MODULE_REGISTRY) -> tuple[str, ...]:
    registry = json.loads(path.read_text(encoding="utf-8-sig"))
    modules = registry.get("modules")
    if not isinstance(modules, list):
        raise ValueError("internal module registry must contain a modules list")
    module_ids: list[str] = []
    for item in modules:
        if not isinstance(item, dict):
            raise ValueError("internal module registry modules entries must be objects")
        module_id = item.get("module_id")
        if not isinstance(module_id, str) or not module_id:
            raise ValueError("internal module registry entry is missing module_id")
        module_ids.append(module_id)
    return tuple(module_ids)


PUBLIC_INSTALLABLE_SKILLS = tuple(skill_names())
# Compatibility alias: the version registry is public/installable inventory;
# model discovery is read from each skill.capability.json invocation block.
DISCOVERABLE_SKILLS = PUBLIC_INSTALLABLE_SKILLS

PUBLIC_ENTRY_SKILL = "wuyong-task-wizard"

INTERNAL_MODULES = load_internal_module_ids_from_registry()

REPO_MANAGED_WUYONG_NAMES = PUBLIC_INSTALLABLE_SKILLS + INTERNAL_MODULES
