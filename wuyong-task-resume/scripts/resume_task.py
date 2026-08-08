#!/usr/bin/env python3
"""Read a project-local task snapshot through the canonical Wizard tool."""

from __future__ import annotations

import argparse
import importlib.machinery
import importlib.util
import json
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
CANONICAL_BRIDGE_PARTS = (
    "wuyong-task-wizard",
    "internal-modules",
    "wuyong-task-context",
    "scripts",
    "wizard_resume_preflight_bridge.py",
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
        help="Exact task id; omit for canonical deterministic project-local dominance selection.",
    )
    resume.add_argument("--current-workflow-id")
    resume.add_argument("--current-run-id")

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


def _canonical_preflight_bridge() -> Path:
    skill_root = Path(__file__).resolve().parent.parent
    return skill_root.parent.joinpath(*CANONICAL_BRIDGE_PARTS)


def _consume_resume_preflight(payload: dict[str, object]) -> dict[str, object]:
    bridge_path = _canonical_preflight_bridge()
    if not bridge_path.is_file():
        raise RuntimeError(f"sibling_wizard_resume_preflight_bridge_missing: {bridge_path}")
    loader = importlib.machinery.SourceFileLoader("wizard_resume_preflight_bridge", str(bridge_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise RuntimeError("cannot load canonical Wizard resume preflight bridge")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    payload["wizard_preflight_execution"] = module.build_wizard_preflight_execution(payload)
    return payload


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
    if args.command == "resume":
        if args.current_workflow_id:
            command.extend(("--current-workflow-id", args.current_workflow_id))
        if args.current_run_id:
            command.extend(("--current-run-id", args.current_run_id))

    result = subprocess.run(
        command,
        cwd=str(implementation_root),
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        return result.returncode
    if args.command != "resume":
        sys.stdout.write(result.stdout)
        return 0
    try:
        payload = json.loads(result.stdout)
        if not isinstance(payload, dict):
            raise RuntimeError("canonical resume output is not an object")
        if payload.get("status") == "ready":
            payload = _consume_resume_preflight(payload)
    except (json.JSONDecodeError, RuntimeError, ValueError) as exc:
        print(f"blocked: resume_preflight_bridge_failed: {exc}", file=sys.stderr)
        return 4
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
