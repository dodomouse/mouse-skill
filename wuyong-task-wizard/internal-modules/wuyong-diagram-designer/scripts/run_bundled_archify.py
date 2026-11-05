#!/usr/bin/env python3
"""Resolve an authorized Archify installation and invoke its public CLI."""

from __future__ import annotations

import json
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Sequence


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import bundled_archify_entrypoint as resolver  # noqa: E402


WRAPPER_FLAGS = ("--archify-bin", "--archify-root")
ALLOWED_COMMANDS = {
    "check",
    "compare",
    "deliver",
    "doctor",
    "examples",
    "guide",
    "inspect",
    "brands",
    "demo",
    "preview",
    "render",
    "validate",
    "visual-check",
}
MAX_PACKAGE_JSON_BYTES = 1024 * 1024


class ArchifyRunnerError(RuntimeError):
    """The wrapper could not select or start a supported Archify CLI."""


def _consume_location_options(
    argv: Sequence[str],
    environment: Mapping[str, str],
) -> tuple[list[str], str | None, str | None]:
    forwarded: list[str] = []
    cli_values: dict[str, str] = {}
    index = 0
    while index < len(argv):
        item = argv[index]
        matched = False
        for flag in WRAPPER_FLAGS:
            if item == flag:
                if flag in cli_values:
                    raise ArchifyRunnerError(f"{flag} may be supplied only once")
                if index + 1 >= len(argv) or not argv[index + 1]:
                    raise ArchifyRunnerError(f"{flag} requires a non-empty value")
                cli_values[flag] = argv[index + 1]
                index += 2
                matched = True
                break
            prefix = f"{flag}="
            if item.startswith(prefix):
                if flag in cli_values:
                    raise ArchifyRunnerError(f"{flag} may be supplied only once")
                value = item[len(prefix):]
                if not value:
                    raise ArchifyRunnerError(f"{flag} requires a non-empty value")
                cli_values[flag] = value
                index += 1
                matched = True
                break
        if matched:
            continue
        forwarded.append(item)
        index += 1

    if cli_values:
        archify_bin = cli_values.get("--archify-bin")
        archify_root = cli_values.get("--archify-root")
    else:
        archify_bin = environment.get("ARCHIFY_BIN") or None
        archify_root = environment.get("ARCHIFY_ROOT") or None
    if archify_bin and archify_root:
        raise ArchifyRunnerError("select only one of Archify bin or root")
    return forwarded, archify_bin, archify_root


def _load_package(path: Path) -> dict[str, object]:
    try:
        if not path.is_file() or path.is_symlink():
            raise ArchifyRunnerError(f"Archify package metadata is not a regular file: {path}")
        if path.stat().st_size > MAX_PACKAGE_JSON_BYTES:
            raise ArchifyRunnerError(f"Archify package metadata is too large: {path}")
        raw = path.read_bytes()
        if len(raw) > MAX_PACKAGE_JSON_BYTES:
            raise ArchifyRunnerError(f"Archify package metadata is too large: {path}")
        value = json.loads(raw.decode("utf-8"))
    except ArchifyRunnerError:
        raise
    except (OSError, UnicodeError, ValueError) as exc:
        raise ArchifyRunnerError(f"Archify package metadata could not be read: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ArchifyRunnerError(f"Archify package metadata must be an object: {path}")
    return value


def _entry_from_root(configured_root: str | Path) -> Path:
    try:
        root = Path(configured_root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ArchifyRunnerError(f"Archify root could not be resolved: {configured_root}: {exc}") from exc
    if not root.is_dir():
        raise ArchifyRunnerError(f"Archify root is not a directory: {root}")

    package_roots = [candidate for candidate in (root, root / "archify") if (candidate / "package.json").is_file()]
    if len(package_roots) != 1:
        raise ArchifyRunnerError(
            f"Archify root must contain exactly one supported package.json: {root}"
        )
    package_root = package_roots[0].resolve()
    package = _load_package(package_root / "package.json")
    bin_map = package.get("bin") if isinstance(package.get("bin"), dict) else {}
    if (
        package.get("name") != "archify"
        or bin_map.get("archify") != resolver.SUPPORTED_PACKAGE_BIN
    ):
        raise ArchifyRunnerError("Archify package name or public bin entry is unsupported")
    try:
        version = resolver._version_tuple(package.get("version"))
    except resolver.BundledArchifyError as exc:
        raise ArchifyRunnerError(str(exc)) from exc
    if not ((2, 15, 0) <= version < (3, 0, 2) or version in {(3, 1, 0), (3, 2, 0)}):
        raise ArchifyRunnerError("Archify package version is outside the supported range")

    entry = (package_root / "bin" / "archify.mjs").resolve()
    try:
        entry.relative_to(package_root)
    except ValueError as exc:
        raise ArchifyRunnerError("Archify public bin entry escapes its package root") from exc
    if not entry.is_file():
        raise ArchifyRunnerError(f"Archify public bin entry is missing: {entry}")
    return entry


def _node_command(entry: Path, forwarded: Sequence[str]) -> list[str]:
    node = shutil.which("node")
    if not node:
        raise ArchifyRunnerError("Node.js 18 or newer is required to run Archify")
    return [node, str(entry), *forwarded]


def _command_from_bin(configured_bin: str, forwarded: Sequence[str]) -> list[str]:
    raw = Path(configured_bin).expanduser()
    located = shutil.which(configured_bin) if raw.name == configured_bin else None
    candidate = Path(located) if located else raw
    try:
        entry = candidate.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ArchifyRunnerError(f"Archify executable could not be resolved: {configured_bin}: {exc}") from exc
    if not entry.is_file():
        raise ArchifyRunnerError(f"Archify executable is not a file: {entry}")
    suffix = entry.suffix.casefold()
    if suffix in {".cmd", ".bat"}:
        package_root = entry.parent / "node_modules" / "archify"
        return _node_command(_entry_from_root(package_root), forwarded)
    if suffix in {".js", ".mjs", ".cjs"}:
        return _node_command(entry, forwarded)
    return [str(entry), *forwarded]


def _development_override_from_root(configured_root: str | Path) -> dict[str, str]:
    entry = _entry_from_root(configured_root)
    return {
        "provider_id": "archify",
        "runtime_root": str(entry.parent.parent),
        "executable": str(entry),
    }


def _development_override_from_bin(configured_bin: str) -> dict[str, str]:
    raw = Path(configured_bin).expanduser()
    located = shutil.which(configured_bin) if raw.name == configured_bin else None
    candidate = Path(located) if located else raw
    try:
        entry = candidate.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ArchifyRunnerError(
            f"Archify executable could not be resolved: {configured_bin}: {exc}"
        ) from exc
    if not entry.is_file():
        raise ArchifyRunnerError(f"Archify executable is not a file: {entry}")

    # npm launchers are not the audited program identity. Normalize them to
    # the package's public JavaScript entry before asking Provider Hub to bind
    # the exact file, version, source revision, adapter and interpreter.
    if entry.suffix.casefold() in {".cmd", ".bat"} or not entry.suffix:
        package_root = entry.parent / "node_modules" / "archify"
        if not package_root.is_dir():
            package_root = entry.parent.parent
        public_entry = _entry_from_root(package_root)
    elif entry.suffix.casefold() in {".js", ".mjs", ".cjs"}:
        public_entry = _entry_from_root(entry.parent.parent)
        if public_entry.resolve(strict=True) != entry:
            raise ArchifyRunnerError(
                "explicit Archify executable is not the package public bin entry"
            )
    else:
        raise ArchifyRunnerError(
            "explicit Archify executable must identify an audited package public bin entry"
        )
    return {
        "provider_id": "archify",
        "runtime_root": str(public_entry.parent.parent),
        "executable": str(public_entry),
    }


def _select_command(
    forwarded: Sequence[str],
    archify_bin: str | None,
    archify_root: str | None,
) -> list[str]:
    wizard_root = Path(__file__).resolve().parents[3]
    managed_root = wizard_root.parent / ".wuyong-third-party"
    if archify_bin and archify_root:
        raise ArchifyRunnerError("select only one of Archify bin or root")
    managed_candidate_exists = any(
        os.path.lexists(candidate)
        for candidate in (
            managed_root / "provider-runtime.json",
            managed_root / "archify",
        )
    )
    development_override: dict[str, str] | None = None
    if archify_bin or archify_root:
        if managed_candidate_exists:
            raise ArchifyRunnerError(
                "explicit Archify override is forbidden while a managed candidate exists"
            )
        development_override = (
            _development_override_from_bin(archify_bin)
            if archify_bin
            else _development_override_from_root(str(archify_root))
        )

    # Default resolution is owned by Provider Hub.  The installation root is
    # the parent of the installed wuyong-task-wizard directory; the same
    # calculation also works in a repository checkout.
    provider_resolver = wizard_root / "internal-runtime" / "provider-hub" / "provider_resolver.py"
    if not provider_resolver.is_file():
        raise ArchifyRunnerError("Provider Hub resolver is unavailable")
    try:
        spec = importlib.util.spec_from_file_location("_wuyong_archify_provider_resolver", provider_resolver)
        if spec is None or spec.loader is None:
            raise ArchifyRunnerError("Provider Hub resolver could not be loaded")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        runtime = module.resolve_provider(
            wizard_root.parent,
            "archify",
            development_override=development_override,
        )
        executable = Path(str(runtime["executable"])).resolve(strict=True)
        runtime_root = Path(str(runtime["runtime_root"])).resolve(strict=True)
        executable.relative_to(runtime_root)
        interpreter = str(runtime.get("interpreter") or "")
        if interpreter:
            interpreter_path = Path(interpreter).resolve(strict=True)
            return [str(interpreter_path), str(executable), *forwarded]
        return _command_from_bin(str(executable), forwarded)
    except (ImportError, KeyError, OSError, RuntimeError, ValueError) as exc:
        raise ArchifyRunnerError(f"managed Archify Provider is unavailable: {exc}") from exc


def _validate_command(forwarded: Sequence[str]) -> None:
    if not forwarded:
        raise ArchifyRunnerError("an Archify command is required")
    command = forwarded[0]
    if command in {"-h", "--help"}:
        return
    if command not in ALLOWED_COMMANDS:
        allowed = ", ".join(sorted(ALLOWED_COMMANDS))
        raise ArchifyRunnerError(f"unsupported Archify command {command!r}; allowed: {allowed}")


def main(argv: list[str] | None = None) -> int:
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        forwarded, archify_bin, archify_root = _consume_location_options(
            effective_argv,
            os.environ,
        )
        _validate_command(forwarded)
        command = _select_command(forwarded, archify_bin, archify_root)
        child_environment = os.environ.copy()
        for name in ("ARCHIFY_BIN", "ARCHIFY_ROOT", "NODE_OPTIONS", "NODE_PATH"):
            child_environment.pop(name, None)
        child_environment["ARCHIFY_UPDATE_CHECK_DISABLED"] = "1"
        child_environment["NO_UPDATE_NOTIFIER"] = "1"
        completed = subprocess.run(command, shell=False, env=child_environment, check=False)
    except (ArchifyRunnerError, OSError) as exc:
        print(f"Archify invocation failed: {exc}", file=sys.stderr)
        return 2
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
