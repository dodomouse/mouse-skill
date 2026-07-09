#!/usr/bin/env python3
"""Plan or scaffold an agent-friendly project from repo templates."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_ROOT = ROOT / "templates" / "agent-friendly-project"
SUPPORTED_STACKS = ("generic", "python", "node")
DEFAULT_NO_TOUCH_PATHS = (".env", ".env.*", "secrets/**", "credentials/**", ".git/**")
DEFAULT_ALLOWED_PATHS = (
    "README.md",
    "AGENTS.md",
    "CLAUDE.md",
    "docs/**",
    "src/**",
    "tests/**",
    ".github/workflows/**",
    "project.agent-profile.json",
)
STACK_VALIDATION_COMMANDS = {
    "generic": ("echo validation-not-configured",),
    "python": ("python3 -m pytest",),
    "node": ("npm test",),
}
STACK_CI_COMMANDS = {
    "generic": ("echo validation-not-configured",),
    "python": ("python3 -m pytest",),
    "node": ("npm test",),
}
SENSITIVE_MARKERS = ("sk-", "ghp_", "BEGIN PRIVATE KEY", "{{")
REQUIRED_TEMPLATE_PLACEHOLDERS = (
    "{{PROJECT_NAME}}",
    "{{PROJECT_SLUG}}",
    "{{TARGET_STACK}}",
    "{{VALIDATION_COMMANDS}}",
    "{{ALLOWED_PATHS}}",
    "{{NO_TOUCH_PATHS}}",
)


class ProjectStarterError(ValueError):
    """Raised when requested project starter action is blocked."""


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def normalize_slug(value: str) -> str:
    slug = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", slug):
        raise ProjectStarterError("project_slug must use lowercase letters, numbers, and hyphens")
    return slug


def validate_stack(value: str) -> str:
    stack = value.strip().lower()
    if stack not in SUPPORTED_STACKS:
        raise ProjectStarterError("target_stack must be one of: " + ", ".join(SUPPORTED_STACKS))
    return stack


def ensure_safe_values(values: list[str]) -> None:
    joined = "\n".join(values)
    for marker in SENSITIVE_MARKERS:
        if marker in joined:
            raise ProjectStarterError(f"input contains blocked sensitive marker: {marker}")


def list_value(items: list[str] | tuple[str, ...] | None, defaults: tuple[str, ...]) -> list[str]:
    return list(items) if items else list(defaults)


def markdown_list(items: list[str]) -> str:
    return "\n".join(f"- `{item}`" for item in items)


def yaml_run_lines(items: list[str]) -> str:
    if not items:
        return "          echo validation-not-configured"
    return "\n".join(f"          {item}" for item in items)


def render_template(path: Path, values: dict[str, Any]) -> str:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        replacements = {
            "{{PROJECT_NAME}}": json.dumps(values["project_name"], ensure_ascii=False),
            "{{PROJECT_SLUG}}": json.dumps(values["project_slug"], ensure_ascii=False),
            "{{TARGET_STACK}}": json.dumps(values["target_stack"], ensure_ascii=False),
            "{{VALIDATION_COMMANDS}}": stable_json(values["validation_commands"]).replace("\n", "\n  "),
            "{{ALLOWED_PATHS}}": stable_json(values["allowed_paths"]).replace("\n", "\n  "),
            "{{NO_TOUCH_PATHS}}": stable_json(values["no_touch_paths"]).replace("\n", "\n  "),
        }
    elif path.suffix in {".yml", ".yaml"}:
        replacements = {
            "{{PROJECT_NAME}}": values["project_name"],
            "{{PROJECT_SLUG}}": values["project_slug"],
            "{{TARGET_STACK}}": values["target_stack"],
            "{{VALIDATION_COMMANDS}}": yaml_run_lines(values["validation_commands"]),
            "{{ALLOWED_PATHS}}": ", ".join(values["allowed_paths"]),
            "{{NO_TOUCH_PATHS}}": ", ".join(values["no_touch_paths"]),
        }
    else:
        replacements = {
            "{{PROJECT_NAME}}": values["project_name"],
            "{{PROJECT_SLUG}}": values["project_slug"],
            "{{TARGET_STACK}}": values["target_stack"],
            "{{VALIDATION_COMMANDS}}": markdown_list(values["validation_commands"]),
            "{{ALLOWED_PATHS}}": markdown_list(values["allowed_paths"]),
            "{{NO_TOUCH_PATHS}}": markdown_list(values["no_touch_paths"]),
        }
    for marker, replacement in replacements.items():
        text = text.replace(marker, replacement)
    if "{{" in text or "}}" in text:
        raise ProjectStarterError(f"unresolved placeholder in {path.relative_to(ROOT).as_posix()}")
    return text


def template_files(include_claude: bool) -> list[tuple[str, str]]:
    files = [
        ("README.template.md", "README.md"),
        ("AGENTS.template.md", "AGENTS.md"),
        ("ARCHITECTURE.template.md", "docs/ARCHITECTURE.md"),
        ("TESTING.template.md", "docs/TESTING.md"),
        ("OPERATIONS.template.md", "docs/OPERATIONS.md"),
        ("DECISIONS.template.md", "docs/DECISIONS.md"),
        ("project.agent-profile.template.json", "project.agent-profile.json"),
        ("ci-github-actions.template.yml", ".github/workflows/ci.yml"),
    ]
    if include_claude:
        files.insert(2, ("CLAUDE.template.md", "CLAUDE.md"))
    return files


def build_values(args: argparse.Namespace) -> dict[str, Any]:
    project_name = args.project_name.strip()
    if not project_name:
        raise ProjectStarterError("project_name is required")
    project_slug = normalize_slug(args.project_slug)
    target_stack = validate_stack(args.target_stack)
    allowed_paths = list_value(args.allowed_path, DEFAULT_ALLOWED_PATHS)
    no_touch_paths = list_value(args.no_touch_path, DEFAULT_NO_TOUCH_PATHS)
    validation_commands = list_value(args.validation_command, STACK_VALIDATION_COMMANDS[target_stack])
    ensure_safe_values([project_name, project_slug, target_stack, *allowed_paths, *no_touch_paths, *validation_commands])
    return {
        "project_name": project_name,
        "project_slug": project_slug,
        "target_stack": target_stack,
        "allowed_paths": allowed_paths,
        "no_touch_paths": no_touch_paths,
        "validation_commands": validation_commands,
        "ci_commands": list(STACK_CI_COMMANDS[target_stack]),
        "include_claude": not getattr(args, "without_claude", False),
    }


def project_tree(include_claude: bool) -> list[str]:
    files = [target for _, target in template_files(include_claude)]
    files.extend(["src/.gitkeep", "tests/.gitkeep"])
    return sorted(files)


def plan(args: argparse.Namespace) -> dict[str, Any]:
    values = build_values(args)
    return {
        "status": "PASS",
        "mode": "plan-only",
        "project_name": values["project_name"],
        "project_slug": values["project_slug"],
        "target_stack": values["target_stack"],
        "writes": [],
        "recommended_files": project_tree(values["include_claude"]),
        "allowed_paths": values["allowed_paths"],
        "no_touch_paths": values["no_touch_paths"],
        "validation_commands": values["validation_commands"],
        "policy": {
            "overwrite_existing_files": False,
            "git_init": False,
            "commit_allowed": False,
            "push_allowed": False,
            "pr_creation_allowed": False,
        },
    }


def render_plan_markdown(result: dict[str, Any]) -> str:
    files = "\n".join(f"- `{item}`" for item in result["recommended_files"])
    validation = "\n".join(f"- `{item}`" for item in result["validation_commands"])
    no_touch = "\n".join(f"- `{item}`" for item in result["no_touch_paths"])
    return f"""# Agent-Friendly Project Plan

## Project

- project_name: {result["project_name"]}
- project_slug: {result["project_slug"]}
- target_stack: {result["target_stack"]}

## Project Structure

{files}

## Validation Commands

{validation}

## No-Touch Paths

{no_touch}

## Execution Policy

- plan_mode_writes: none
- scaffold_requires_confirmation: true
- overwrite_existing_files: false
- git_init: false
- commit_allowed: false
- push_allowed: false
- pr_creation_allowed: false
"""


def ensure_empty_target(target_dir: Path) -> None:
    if target_dir.exists() and any(target_dir.iterdir()):
        raise ProjectStarterError("target_dir exists and is not empty")


def safe_destination(target_dir: Path, relative: str) -> Path:
    path = (target_dir / relative).resolve()
    target_resolved = target_dir.resolve()
    if not (path == target_resolved or target_resolved in path.parents):
        raise ProjectStarterError(f"destination escapes target_dir: {relative}")
    if path.exists():
        raise ProjectStarterError(f"refusing to overwrite existing file: {relative}")
    return path


def scaffold(args: argparse.Namespace) -> dict[str, Any]:
    if not args.confirmed:
        raise ProjectStarterError("scaffold requires --confirmed")
    values = build_values(args)
    target_dir = Path(args.target_dir).expanduser()
    target_dir = target_dir.resolve()
    ensure_safe_values([str(target_dir)])
    ensure_empty_target(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    written: list[str] = []
    for source_name, target_name in template_files(values["include_claude"]):
        source = TEMPLATE_ROOT / source_name
        if not source.exists():
            raise ProjectStarterError(f"missing template: {source.relative_to(ROOT).as_posix()}")
        destination = safe_destination(target_dir, target_name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(render_template(source, values), encoding="utf-8")
        written.append(target_name)

    for relative in ("src/.gitkeep", "tests/.gitkeep"):
        destination = safe_destination(target_dir, relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("", encoding="utf-8")
        written.append(relative)

    return {
        "status": "PASS",
        "mode": "scaffold-authorized",
        "project_name": values["project_name"],
        "project_slug": values["project_slug"],
        "target_stack": values["target_stack"],
        "target_dir": str(target_dir),
        "written_files": sorted(written),
        "policy": {
            "confirmed": True,
            "overwrite_existing_files": False,
            "git_init": False,
            "commit_allowed": False,
            "push_allowed": False,
            "pr_creation_allowed": False,
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Plan or scaffold an agent-friendly project")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "scaffold"):
        sub = subparsers.add_parser(name)
        sub.add_argument("--project-name", required=True)
        sub.add_argument("--project-slug", required=True)
        sub.add_argument("--target-stack", default="generic")
        sub.add_argument("--allowed-path", action="append", default=[])
        sub.add_argument("--no-touch-path", action="append", default=[])
        sub.add_argument("--validation-command", action="append", default=[])
        sub.add_argument("--without-claude", action="store_true")
        if name == "plan":
            sub.add_argument("--format", choices=("json", "markdown"), default="json")
        else:
            sub.add_argument("--target-dir", required=True)
            sub.add_argument("--confirmed", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            result = plan(args)
            if args.format == "markdown":
                print(render_plan_markdown(result), end="")
            else:
                print(stable_json(result))
            return 0
        result = scaffold(args)
        print(stable_json(result))
        return 0
    except ProjectStarterError as exc:
        print(stable_json({"status": "BLOCKED", "reason": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
