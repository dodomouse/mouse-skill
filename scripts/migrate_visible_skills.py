#!/usr/bin/env python3
"""Safely remove migrated Wuyong internal Skills from visible install roots."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path
from typing import Any

from wuyong_skill_sets import DISCOVERABLE_SKILLS, INTERNAL_MODULES


ROOT = Path(__file__).resolve().parent.parent
MANAGED_MARKER = ".aiskill-managed.json"
RETIRED_VISIBLE_SKILLS = (
    "wuyong-answer-html",
    "wuyong-check-version",
    "wuyong-habit-ultra",
    "wuyong-loop-task",
    "wuyong-novel-writer",
)
INTERNALIZED_VISIBLE_SKILLS = (
    "wuyong-bugfix-discipline",
    "wuyong-change-impact-reviewer",
    "wuyong-ci-adapter",
    "wuyong-closeout-sync",
    "wuyong-codereview",
    "wuyong-context-budgeter",
    "wuyong-correction-memory",
    "wuyong-diagnose-loop",
    "wuyong-environment-doctor",
    "wuyong-evidence-guardian",
    "wuyong-external-capability-adapter",
    "wuyong-external-reference-intake",
    "wuyong-frontend-business-map",
    "wuyong-habit",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-hmex-intake",
    "wuyong-interface-designer",
    "wuyong-knowledge-distiller",
    "wuyong-knowledge-router",
    "wuyong-operation-guardrails",
    "wuyong-optimize-test",
    "wuyong-runtime-execution",
    "wuyong-runtime-foundation",
    "wuyong-runtime-trace",
    "wuyong-skill-auditor",
    "wuyong-slice-contract",
    "wuyong-task-playdown",
    "wuyong-tdd-slice",
    "wuyong-testcase-normalizer",
    "wuyong-verification-orchestrator",
    "wuyong-vertical-slice-planner",
)


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def visible_roots() -> list[Path]:
    roots: list[Path] = []
    env_root = os.environ.get("AISKILL_SKILLS_ROOT")
    if env_root:
        roots.append(Path(env_root).expanduser())
    home = Path.home()
    roots.append(home / ".agents" / "skills")
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        roots.append(Path(codex_home).expanduser() / "skills")
    roots.append(home / ".codex" / "skills")
    claude_home = os.environ.get("CLAUDE_CONFIG_DIR")
    if claude_home:
        roots.append(Path(claude_home).expanduser() / "skills")
    roots.append(home / ".claude" / "skills")
    gemini_home = os.environ.get("GEMINI_CLI_HOME")
    if gemini_home:
        roots.append(Path(gemini_home).expanduser() / "skills")
    roots.append(home / ".gemini" / "skills")
    userprofile = os.environ.get("USERPROFILE")
    if userprofile:
        profile = Path(userprofile)
        roots.extend([
            profile / ".agents" / "skills",
            profile / ".codex" / "skills",
            profile / ".claude" / "skills",
            profile / ".gemini" / "skills",
        ])
    unique: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        resolved = root.resolve(strict=False)
        key = str(resolved).lower()
        if key not in seen:
            unique.append(resolved)
            seen.add(key)
    return unique


def marker_is_repo_managed(path: Path) -> bool:
    marker = path / MANAGED_MARKER
    if not marker.exists():
        return False
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except Exception:
        return False
    repo_values = {
        str(data.get("repository") or ""),
        str(data.get("repo") or ""),
        str(data.get("repository_full_name") or ""),
    }
    return bool(repo_values & {"aiskill", "dodomouse/aiskill"})


def is_junction(path: Path) -> bool:
    checker = getattr(path, "is_junction", None)
    if checker is None:
        return False
    try:
        return bool(checker())
    except OSError:
        return False


def link_points_to_repo(path: Path) -> bool:
    if not path.is_symlink() and not is_junction(path):
        return False
    try:
        target = path.resolve(strict=False)
    except OSError:
        return False
    try:
        target.relative_to(ROOT.resolve(strict=False))
        return True
    except ValueError:
        return False


def classify(path: Path) -> tuple[str, str]:
    name = path.name
    if name in DISCOVERABLE_SKILLS:
        return "keep", "retained discoverable skill"
    if name in INTERNALIZED_VISIBLE_SKILLS:
        if link_points_to_repo(path):
            return "remove", "internalized repo-managed skill link"
        if marker_is_repo_managed(path):
            return "remove", "internalized repo-managed skill marker present"
        return "manual_review_required", "internalized skill ordinary directory source cannot be confirmed"
    if name in RETIRED_VISIBLE_SKILLS:
        if link_points_to_repo(path):
            return "remove", "retired repo-managed skill link"
        if marker_is_repo_managed(path):
            return "remove", "retired repo-managed skill marker present"
        return "manual_review_required", "retired skill ordinary directory source cannot be confirmed"
    if name not in INTERNAL_MODULES:
        return "ignore", "not a migrated repo-managed internal module"
    if link_points_to_repo(path):
        return "remove", "link to current repository internal module"
    if marker_is_repo_managed(path):
        return "remove", "repo-managed internal module marker present"
    return "manual_review_required", "ordinary internal module directory source cannot be confirmed"


def run(apply: bool) -> dict[str, Any]:
    actions: list[dict[str, Any]] = []
    duplicates: dict[str, list[str]] = {}
    for root in visible_roots():
        if not root.exists():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir() and not child.is_symlink():
                continue
            if not child.name.startswith("wuyong-"):
                continue
            action, reason = classify(child)
            if child.name in DISCOVERABLE_SKILLS:
                duplicates.setdefault(child.name, []).append(str(child))
            record = {
                "path": str(child),
                "name": child.name,
                "action": action,
                "reason": reason,
            }
            if apply and action == "remove":
                if child.is_symlink():
                    child.unlink()
                elif is_junction(child):
                    child.rmdir()
                else:
                    shutil.rmtree(child)
                record["applied"] = True
            else:
                record["applied"] = False
            actions.append(record)
    duplicate_installs = {name: paths for name, paths in duplicates.items() if len(paths) > 1}
    status = "PASS"
    if any(item["action"] == "manual_review_required" for item in actions):
        status = "MANUAL_REVIEW_REQUIRED"
    return {
        "status": status,
        "mode": "apply" if apply else "dry-run",
        "visible_roots": [str(root) for root in visible_roots()],
        "retained_skills": list(DISCOVERABLE_SKILLS),
        "migrated_internal_modules": list(INTERNAL_MODULES),
        "internalized_visible_skills": list(INTERNALIZED_VISIBLE_SKILLS),
        "retired_visible_skills": list(RETIRED_VISIBLE_SKILLS),
        "duplicate_installs": duplicate_installs,
        "actions": actions,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"mode: {result['mode']}")
    for item in result["actions"]:
        print(f"- {item['action']}: {item['path']} ({item['reason']})")
    if result["duplicate_installs"]:
        print("duplicate_installs:")
        for name, paths in result["duplicate_installs"].items():
            print(f"- {name}: {paths}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate visible Wuyong skill installs after internal module convergence"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run(apply=args.apply)
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    if result["status"] == "MANUAL_REVIEW_REQUIRED" and args.apply:
        return 2
    return 0 if result["status"] in {"PASS", "MANUAL_REVIEW_REQUIRED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
