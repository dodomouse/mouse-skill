#!/usr/bin/env python3
"""Read a project-local task snapshot through the canonical Wizard tool."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


CANONICAL_TOOL_PARTS = (
    "wuyong-task-wizard",
    "internal-modules",
    "wuyong-task-context",
    "scripts",
    "project_context_snapshot.py",
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Resume only from <implementation-root>/codex_context by delegating "
            "to the sibling wuyong-task-wizard snapshot tool."
        )
    )
    parser.add_argument(
        "--implementation-root",
        required=True,
        help="Absolute current project root; no environment or global fallback is used.",
    )
    parser.add_argument(
        "--project-slug",
        required=True,
        help="Exact safe project namespace under ROOT/codex_context.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    resume = subparsers.add_parser("resume", help="Load one resumable project task.")
    resume.add_argument(
        "--task-id",
        help="Exact task id; omit only for canonical unambiguous project-local selection.",
    )

    subparsers.add_parser("list", help="List resumable tasks in this project only.")

    validate = subparsers.add_parser("validate", help="Validate one project-local snapshot.")
    validate.add_argument(
        "--task-id",
        help="Exact task id; omit to validate all canonical project-local snapshots.",
    )
    return parser


def _resolve_project_root(raw_root: str) -> tuple[Path | None, str | None]:
    root_arg = Path(raw_root)
    if not root_arg.is_absolute():
        return None, "implementation_root_must_be_absolute"
    try:
        root = root_arg.resolve(strict=True)
    except (FileNotFoundError, OSError):
        return None, "implementation_root_not_found"
    if not root.is_dir():
        return None, "implementation_root_not_directory"

    context_arg = root / "codex_context"
    try:
        context_root = context_arg.resolve(strict=True)
    except (FileNotFoundError, OSError):
        return None, "project_codex_context_not_found"
    if not context_root.is_dir():
        return None, "project_codex_context_not_directory"
    try:
        context_root.relative_to(root)
    except ValueError:
        return None, "project_codex_context_escapes_implementation_root"
    return root, None


def _canonical_tool() -> Path:
    skill_root = Path(__file__).resolve().parent.parent
    install_root = skill_root.parent
    return install_root.joinpath(*CANONICAL_TOOL_PARTS)


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    implementation_root, error = _resolve_project_root(args.implementation_root)
    if error:
        print(f"blocked: {error}", file=sys.stderr)
        return 3
    assert implementation_root is not None

    canonical_tool = _canonical_tool()
    if not canonical_tool.is_file():
        print(f"blocked: sibling_wizard_snapshot_tool_missing: {canonical_tool}", file=sys.stderr)
        return 4

    command = [
        sys.executable,
        str(canonical_tool),
        "--implementation-root",
        str(implementation_root),
        "--project-slug",
        args.project_slug,
        args.command,
    ]
    task_id = getattr(args, "task_id", None)
    if task_id:
        command.extend(("--task-id", task_id))

    result = subprocess.run(command, cwd=str(implementation_root), check=False)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
