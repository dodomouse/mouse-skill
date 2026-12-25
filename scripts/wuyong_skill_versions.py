#!/usr/bin/env python3
"""List and verify versions for repo-managed Wuyong skills."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from aiskill_core.skill_registry import SkillRegistry, load_version_registry_document
from aiskill_core.skill_registry import read_text as shared_read_text
from aiskill_core.skill_registry import read_tracked_text as shared_read_tracked_text


ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "wuyong-skill-versions.md"
SKILL_MAP_PATH = ROOT / "skill-map.md"


def read_text(path: Path) -> str:
    return shared_read_text(path, root=ROOT)


def read_tracked_text(path: Path) -> str | None:
    """Read tracked text through git when local security tooling protects bytes."""

    return shared_read_tracked_text(path, ROOT)


def load_registry() -> dict[str, Any]:
    return load_version_registry_document(ROOT)


def skill_entries() -> list[dict[str, Any]]:
    return SkillRegistry(ROOT, load_registry()).entries()


def skill_names() -> list[str]:
    """Return discoverable skill names in registry order."""

    return SkillRegistry(ROOT, load_registry()).names()


def skill_paths() -> list[str]:
    """Return discoverable skill paths in registry order."""

    return SkillRegistry(ROOT, load_registry()).paths()


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))


def claude_home() -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(configured).expanduser() if configured else user_home() / ".claude"


def gemini_home() -> Path:
    configured = os.environ.get("GEMINI_CLI_HOME")
    return Path(configured).expanduser() if configured else user_home() / ".gemini"


def user_home() -> Path:
    return Path(os.environ.get("USERPROFILE") or os.environ.get("HOME") or Path.home())


def user_skills_root() -> Path:
    return Path(os.environ.get("AISKILL_SKILLS_ROOT") or user_home() / ".agents" / "skills")


def installed_skills_root() -> Path:
    return user_skills_root()


def known_skill_roots() -> list[Path]:
    candidates = [
        user_skills_root(),
        codex_home() / "skills",
        claude_home() / "skills",
        gemini_home() / "skills",
        user_home() / ".agents" / "skills",
        user_home() / ".codex" / "skills",
        user_home() / ".claude" / "skills",
        user_home() / ".gemini" / "skills",
    ]
    roots: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate.resolve()) if candidate.exists() else str(candidate)
        if key in seen:
            continue
        seen.add(key)
        roots.append(candidate)
    return roots


def visible_skill_roots() -> list[Path]:
    return known_skill_roots()


def installed_skill_dirs(name: str) -> list[Path]:
    dirs: list[Path] = []
    for root in visible_skill_roots():
        skill_dir = root / name
        if skill_dir.exists():
            dirs.append(skill_dir)
    return dirs


def version_at(path: Path) -> str:
    version_file = path / "VERSION"
    if not version_file.exists():
        return "MISSING"
    return read_text(version_file).strip() or "MISSING"


def row_for(entry: dict[str, str]) -> dict[str, str]:
    name = entry["name"]
    repo_path = entry["path"]
    installed_dirs = installed_skill_dirs(name)
    installed_version = version_at(installed_dirs[0]) if installed_dirs else "MISSING"
    return {
        "name": name,
        "repo_version": version_at(ROOT / repo_path),
        "registry_version": str(entry["version"]),
        "installed_version": installed_version,
        "repo_path": repo_path,
    }


def description_text_errors(name: str, description: str) -> list[str]:
    errors: list[str] = []
    if not isinstance(description, str) or not description.strip():
        return [
            f"{name}: missing skill description; missing description; description is missing or required",
            f"{name}: description is empty",
            f"{name}: description cannot be empty",
            f"{name}: missing required description",
            f"{name}: missing non-empty Chinese description",
        ]
    if "\n" in description:
        errors.append(f"{name}: description must be single-line")
    if "??" in description or "\ufffd" in description:
        errors.append(f"{name}: question-mark mojibake; description must contain readable Chinese text")
    elif not re.search(r"[\u4e00-\u9fff]", description):
        errors.append(f"{name}: description must contain readable Chinese text")
    if len(description) > 240:
        errors.append(f"{name}: description must be 240 chars or fewer")
    return errors


def list_rows() -> list[dict[str, str]]:
    return [row_for(entry) for entry in skill_entries()]


def print_table(rows: list[dict[str, str]]) -> None:
    headers = ["name", "repo_version", "registry_version", "installed_version", "repo_path"]
    widths = {
        header: max(len(header), *(len(str(row[header])) for row in rows))
        for header in headers
    }
    print("  ".join(header.ljust(widths[header]) for header in headers))
    print("  ".join("-" * widths[header] for header in headers))
    for row in rows:
        print("  ".join(str(row[header]).ljust(widths[header]) for header in headers))


def names_from_skill_map_inventory() -> set[str]:
    if not SKILL_MAP_PATH.exists():
        return set()
    text = read_text(SKILL_MAP_PATH)
    match = re.search(r"## Skill Inventory\s*(.*?)\s*## Internal Module Inventory", text, flags=re.DOTALL)
    if not match:
        return set()
    return set(re.findall(r"\|\s*`(wuyong-[^`]+)`\s*\|", match.group(1)))


def root_skill_dirs() -> set[str]:
    names: set[str] = set()
    for path in ROOT.glob("wuyong-*"):
        if path.is_dir() and (path / "SKILL.md").exists():
            names.add(path.name)
    return names


def verify_registry(check_installed: bool = False) -> list[str]:
    problems: list[str] = []
    registry = load_registry()
    skills = registry.get("skills", [])
    if registry.get("discoverable_skill_count") != len(skills):
        problems.append("discoverable_skill_count does not match skills length")

    names = [entry.get("name") for entry in skills]
    paths = [entry.get("path") for entry in skills]
    if len(names) != len(set(names)):
        problems.append("duplicate skill names in registry")
    if len(paths) != len(set(paths)):
        problems.append("duplicate skill paths in registry")

    registered_names = {str(name) for name in names}
    registered_paths = {str(path) for path in paths}
    actual_root_skills = root_skill_dirs()
    if actual_root_skills != registered_paths:
        problems.append(
            "discoverable repo skills must match root SKILL.md directories; "
            f"registry paths {sorted(registered_paths)}; root skill dirs {sorted(actual_root_skills)}"
        )

    skill_map_names = names_from_skill_map_inventory()
    if skill_map_names and skill_map_names != registered_names:
        problems.append(
            "skill-map.md skill inventory must match registry; "
            f"inventory {sorted(skill_map_names)}; registry {sorted(registered_names)}"
        )

    for entry in skills:
        name = str(entry.get("name", ""))
        repo_path = str(entry.get("path", ""))
        registry_version = str(entry.get("version", ""))
        skill_dir = ROOT / repo_path
        if not name.startswith("wuyong-"):
            problems.append(f"{name}: skill name must start with wuyong-")
        for required in ("SKILL.md", "VERSION", "skill.capability.json"):
            if not (skill_dir / required).exists():
                problems.append(f"{repo_path}: missing {required}")
        repo_version = version_at(skill_dir)
        if repo_version != registry_version:
            problems.append(f"{name}: VERSION {repo_version} != registry {registry_version}")
        capability_path = skill_dir / "skill.capability.json"
        if capability_path.exists():
            try:
                capability = json.loads(read_text(capability_path))
            except Exception as exc:  # noqa: BLE001 - CLI boundary.
                problems.append(f"{name}: skill.capability.json is not parseable JSON: {exc}")
            else:
                skill_meta = capability.get("skill", {})
                if skill_meta.get("name") != name:
                    problems.append(f"{name}: capability skill.name mismatch")
                if skill_meta.get("path") != repo_path:
                    problems.append(f"{name}: capability skill.path mismatch")
                if str(skill_meta.get("version")) != registry_version:
                    problems.append(f"{name}: capability skill.version mismatch")
        if check_installed:
            installed = [(path, version_at(path)) for path in installed_skill_dirs(name)]
            if len(installed) > 1:
                rendered = ", ".join(f"{path} (VERSION {version})" for path, version in installed)
                problems.append(f"{name}: duplicate installed skill roots: {rendered}")
            if not installed:
                problems.append(f"{name}: installed VERSION MISSING != registry {registry_version}")
            for path, installed_version in installed:
                if installed_version != registry_version:
                    problems.append(f"{name}: installed VERSION {installed_version} != registry {registry_version} at {path}")
    if check_installed:
        from migrate_visible_skills import run as migrated_visible_skills_report

        migration_report = migrated_visible_skills_report(apply=False)
        for item in migration_report.get("actions", []):
            action = item.get("action")
            if action in {"remove", "manual_review_required"}:
                problems.append(
                    "migrated visible skill leftover: "
                    f"{item.get('name')} at {item.get('path')} ({item.get('reason')})"
                )
    return problems


def cmd_list(args: argparse.Namespace) -> int:
    rows = list_rows()
    if args.format == "json":
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print_table(rows)
    return 0


def cmd_names(args: argparse.Namespace) -> int:
    names = skill_names()
    if args.format == "json":
        print(json.dumps(names, ensure_ascii=False, indent=2))
    else:
        print("\n".join(names))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    problems = verify_registry(check_installed=args.check_installed)
    if problems:
        for problem in problems:
            print(problem)
        return 1
    print("OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="List and verify versions for repo-managed wuyong skills")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("--format", choices=("table", "json"), default="table")
    list_parser.set_defaults(func=cmd_list)

    names_parser = subparsers.add_parser("names")
    names_parser.add_argument("--format", choices=("lines", "json"), default="lines")
    names_parser.set_defaults(func=cmd_names)

    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("--check-installed", action="store_true")
    verify_parser.set_defaults(func=cmd_verify)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
