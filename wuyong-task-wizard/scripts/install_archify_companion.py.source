#!/usr/bin/env python3
"""Legacy Archify installer facade backed by the managed Provider runtime.

The historical command installed one repository snapshot. That operation can
no longer be made atomic with the required five-Provider bundle, so this
compatibility entry is deliberately verification-only: the canonical root
installer must commit the Provider bundle before a Skill installer calls it.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any


WIZARD_ROOT = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = WIZARD_ROOT.parent
DEFAULT_SOURCE = REPOSITORY_ROOT / "3rd-project" / "archify"
DEFAULT_MANIFEST = REPOSITORY_ROOT / "3rd-project" / "archify.upstream.json"
PROVIDER_IDS = ("graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli")
RESOLVER_PATH = WIZARD_ROOT / "internal-runtime" / "provider-hub" / "provider_resolver.py"


class InstallError(RuntimeError):
    """The legacy request cannot be satisfied by the managed Provider bundle."""


def _load_provider_resolver() -> ModuleType:
    if not RESOLVER_PATH.is_file() or RESOLVER_PATH.is_symlink():
        raise InstallError(f"Provider Hub resolver is unavailable: {RESOLVER_PATH}")
    spec = importlib.util.spec_from_file_location(
        "_wuyong_archify_companion_provider_resolver", RESOLVER_PATH
    )
    if spec is None or spec.loader is None:
        raise InstallError(f"Provider Hub resolver could not be loaded: {RESOLVER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise InstallError(
            f"Provider Hub resolver could not be loaded: {type(exc).__name__}: {exc}"
        ) from exc
    if not callable(getattr(module, "resolve_provider", None)):
        raise InstallError("Provider Hub resolver has no resolve_provider entry")
    return module


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))


def _validate_legacy_arguments(source: Path, manifest_path: Path, mode: str) -> None:
    if mode not in {"link", "copy"}:
        raise InstallError(f"unsupported Archify install mode: {mode}")
    if not _same_path(source, DEFAULT_SOURCE) or not _same_path(
        manifest_path, DEFAULT_MANIFEST
    ):
        raise InstallError(
            "custom Archify snapshot installation is retired; run the root Provider "
            "Manager with its active Catalog, Lock, and Compatibility Matrix"
        )


def install_companion(
    skills_root: Path,
    source: Path = DEFAULT_SOURCE,
    manifest_path: Path = DEFAULT_MANIFEST,
    *,
    mode: str = "copy",
) -> dict[str, Any]:
    """Verify the already committed atomic Provider group for an old caller.

    ``source``, ``manifest_path`` and ``mode`` remain accepted so existing
    platform installers do not need an argument migration. They never select
    another artifact or start a second installation transaction.
    """

    _validate_legacy_arguments(Path(source), Path(manifest_path), mode)
    root = Path(os.path.abspath(Path(skills_root).expanduser()))
    if not root.is_dir() or root.is_symlink():
        raise InstallError(f"managed Provider installation root is unavailable: {root}")
    resolver = _load_provider_resolver()
    resolved: dict[str, dict[str, Any]] = {}
    installation_id = ""
    for provider_id in PROVIDER_IDS:
        try:
            runtime = resolver.resolve_provider(root, provider_id)
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise InstallError(
                "the complete managed Provider group must be installed before public "
                f"Skills; {provider_id} is unavailable: {exc}"
            ) from exc
        if not isinstance(runtime, dict) or runtime.get("id") != provider_id:
            raise InstallError(f"Provider Hub returned an invalid runtime: {provider_id}")
        current_installation_id = str(runtime.get("installation_id") or "")
        if not current_installation_id:
            raise InstallError(f"Provider runtime has no installation identity: {provider_id}")
        if installation_id and current_installation_id != installation_id:
            raise InstallError("managed Providers do not belong to one atomic installation")
        installation_id = current_installation_id
        resolved[provider_id] = runtime

    archify = resolved["archify"]
    return {
        "status": "ready",
        "provider_id": "archify",
        "path": str(archify["runtime_root"]),
        "install_kind": "managed-provider",
        "commit": str(archify.get("provider_source_revision") or ""),
        "version": str(archify.get("active_version") or ""),
        "installation_id": installation_id,
        "provider_group": list(PROVIDER_IDS),
        "writes": [],
        "legacy_arguments": {
            "source": str(source),
            "manifest": str(manifest_path),
            "mode": mode,
            "effect": "verification-only",
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify managed Archify for a legacy companion caller."
    )
    parser.add_argument("--skills-root", required=True)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--mode", choices=("link", "copy"), default="copy")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = install_companion(
            Path(args.skills_root),
            Path(args.source),
            Path(args.manifest),
            mode=args.mode,
        )
        if args.format == "json":
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        else:
            print(
                "Archify managed Provider ready: "
                f"{result['path']} (commit={result['commit']}, "
                f"installation_id={result['installation_id']})"
            )
        return 0
    except InstallError as exc:
        if args.format == "json":
            print(
                json.dumps(
                    {"status": "blocked", "reason": str(exc)},
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
        else:
            print(f"Archify companion compatibility check blocked: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
