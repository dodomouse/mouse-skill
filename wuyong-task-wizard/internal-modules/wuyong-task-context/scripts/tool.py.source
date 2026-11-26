#!/usr/bin/env python3
"""Minimal project-local Task Context root adapter.

This adapter never allocates task identifiers and never implements a queue,
lease lifecycle, or a second task state machine. Canonical snapshot/CAS work is
implemented by ``project_context_snapshot.py`` and
``wizard_context_checkpoint.py`` after Managed Workflow admission.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any


PROJECT_SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
WINDOWS_RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}
PROJECT_LOCAL_POLICY = "project-local-only-no-context-artifact-fallback"


def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    attributes = int(getattr(info, "st_file_attributes", 0))
    marker = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    return bool(marker and attributes & marker)


def _existing_ancestors(path: Path) -> list[Path]:
    current = path.absolute()
    result: list[Path] = []
    while True:
        if current.exists() or current.is_symlink():
            result.append(current)
        if current.parent == current:
            break
        current = current.parent
    return list(reversed(result))


def _validate_implementation_root(raw: str | None) -> tuple[Path | None, list[str]]:
    if not raw:
        return None, ["implementation_root is required"]
    root = Path(raw).expanduser()
    if not root.is_absolute():
        return None, ["implementation_root must be absolute"]
    problems = [
        f"reparse or symlink ancestor is not allowed: {ancestor}"
        for ancestor in _existing_ancestors(root)
        if _is_reparse(ancestor)
    ]
    if not root.exists():
        problems.append("implementation_root must already exist")
    elif not root.is_dir():
        problems.append("implementation_root must be a directory")
    return (root if not problems else None), problems


def _validate_slug(value: str | None) -> str:
    slug = str(value or "").strip()
    if (
        not PROJECT_SLUG_RE.fullmatch(slug)
        or slug in {".", ".."}
        or slug.endswith(".")
        or slug.casefold() in WINDOWS_RESERVED_NAMES
    ):
        raise ValueError("project_slug must be a safe portable identifier")
    return slug


def _root_payload(
    implementation_root: Path | None,
    *,
    explicit_context: str | None,
    explicit_artifact: str | None,
) -> dict[str, Any]:
    env_context = os.environ.get("CONTEXT_ROOT", "")
    env_artifact = os.environ.get("ARTIFACT_ROOT", "")
    if implementation_root is None:
        roots = {"implementation_root": "", "context_root": "", "artifact_root": ""}
        sources = {
            "implementation_root": "missing",
            "context_root": "env:CONTEXT_ROOT:ignored-project-local-only" if env_context else "blocked",
            "artifact_root": "env:ARTIFACT_ROOT:ignored-project-local-only" if env_artifact else "blocked",
        }
    else:
        roots = {
            "implementation_root": str(implementation_root),
            "context_root": str(implementation_root / "codex_context"),
            "artifact_root": str(implementation_root / "codex_artifact"),
        }
        sources = {
            "implementation_root": "explicit",
            "context_root": "project-default:implementation_root/codex_context",
            "artifact_root": "project-default:implementation_root/codex_artifact",
        }
    return {
        "roots": roots,
        "root_sources": sources,
        "root_defaults": {
            "env_context_artifact_policy": PROJECT_LOCAL_POLICY,
            "resume_bootstrap": "minimal",
        },
        "ignored_context_artifact_overrides": {
            "context_root_explicit": str(explicit_context or ""),
            "artifact_root_explicit": str(explicit_artifact or ""),
            "context_root_env": env_context,
            "artifact_root_env": env_artifact,
        },
        "legacy_global_context_artifact_policy": "unsupported",
    }


def resolve_status(args: argparse.Namespace) -> dict[str, Any]:
    implementation_root, problems = _validate_implementation_root(args.implementation_root)
    payload = _root_payload(
        implementation_root,
        explicit_context=args.context_root,
        explicit_artifact=args.artifact_root,
    )
    payload.update(
        status="ready" if not problems else "blocked",
        problems=problems,
        writes_performed=False,
        task_id_allocated=False,
        runtime_artifacts_created=False,
    )
    return payload


def _load_windows_storage() -> Any:
    path = Path(__file__).with_name("windows_snapshot_storage.py")
    spec = importlib.util.spec_from_file_location("_task_context_windows_root_storage", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load Windows secure root adapter")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _secure_mkdir_posix(implementation_root: Path, names: list[str]) -> None:
    required = ("O_DIRECTORY", "O_NOFOLLOW")
    if os.name != "posix" or any(not hasattr(os, name) for name in required):
        raise RuntimeError("unsupported secure runtime-root platform")
    traverse_flags = getattr(os, "O_SEARCH", os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    leaf_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    parts = implementation_root.parts
    descriptor = os.open(parts[0], traverse_flags if len(parts) > 1 else leaf_flags)
    try:
        for index, part in enumerate(parts[1:], 1):
            child = os.open(part, leaf_flags if index == len(parts) - 1 else traverse_flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        for name in names:
            try:
                os.mkdir(name, mode=0o700, dir_fd=descriptor)
            except FileExistsError:
                pass
            child = os.open(name, leaf_flags, dir_fd=descriptor)
            try:
                if not stat.S_ISDIR(os.fstat(child).st_mode):
                    raise ValueError(f"runtime root is not a directory: {name}")
            finally:
                os.close(child)
    finally:
        os.close(descriptor)


def _secure_mkdir_windows(implementation_root: Path, names: list[str]) -> None:
    storage = _load_windows_storage()
    anchor = Path(implementation_root.anchor)
    descriptor, _ = storage.open_root(anchor, create_children=False)
    try:
        for part in implementation_root.parts[1:]:
            child, _ = storage.open_child_directory(
                descriptor,
                part,
                create=False,
                create_children=True,
            )
            if child is None:
                raise FileNotFoundError(f"implementation_root component is missing: {part}")
            storage.close_directory(descriptor)
            descriptor = child
        for name in names:
            child, _ = storage.open_child_directory(descriptor, name, create=True)
            if child is None:
                raise RuntimeError(f"failed to create runtime root: {name}")
            storage.close_directory(child)
    finally:
        storage.close_directory(descriptor)


def _secure_create_runtime_roots(implementation_root: Path) -> None:
    names = ["codex_context", "codex_artifact"]
    if os.name == "nt":
        _secure_mkdir_windows(implementation_root, names)
    else:
        _secure_mkdir_posix(implementation_root, names)


def init_status(args: argparse.Namespace) -> dict[str, Any]:
    payload = resolve_status(args)
    if payload["status"] != "ready":
        return payload
    try:
        project_slug = _validate_slug(args.project_slug)
        roots = payload["roots"]
        context_root = Path(roots["context_root"])
        artifact_root = Path(roots["artifact_root"])
        _secure_create_runtime_roots(Path(roots["implementation_root"]))
        payload.update(
            status="ready",
            project_slug=project_slug,
            writes_performed=True,
            created_roots=[str(context_root), str(artifact_root)],
            codex_knowledge_created=False,
            existing_readme_preserved=True,
            existing_agents_preserved=True,
        )
    except Exception as exc:
        payload.update(status="blocked", problems=[f"{type(exc).__name__}: {exc}"])
    return payload


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--implementation-root")
    parser.add_argument("--context-root")
    parser.add_argument("--artifact-root")
    parser.add_argument("--format", choices=("json",), default="json")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="deprecated host registry hint; never used as context/artifact fallback")
    sub = parser.add_subparsers(dest="command", required=True)
    resolve = sub.add_parser("resolve-runtime-roots")
    _add_common(resolve)
    resolve.add_argument("--no-ensure-project-roots", action="store_true")
    resolve.set_defaults(func=resolve_status)
    init = sub.add_parser("init-project-runtime-roots")
    _add_common(init)
    init.add_argument("--project-slug", required=True)
    init.set_defaults(func=init_status)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    result = args.func(args)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.get("status") == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
