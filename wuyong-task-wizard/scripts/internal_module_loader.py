#!/usr/bin/env python3
"""Lazy loader for the small registered internal capability surface.

Generated working copy: ``internal_module_loader.py``. Ordinary Direct routes
intentionally return zero Module bodies; Scope Lock and Verification runtime
calls are not routed methodology modules.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import posixpath
import re
import shlex
from typing import Any


DIRECT_ROUTES = {
    "healthcheck",
    "bugfix",
    "code-analysis",
    "direct-task",
    "takeover",
    "direct-execution",
}
MAX_REGISTRY_BYTES = 1024 * 1024


def _registry_path(wizard_root: Path) -> Path:
    return wizard_root / "internal-modules" / "registry.json"


def _load_registry(wizard_root: Path) -> dict[str, Any]:
    registry_root = (wizard_root / "internal-modules").resolve()
    path = _registry_path(wizard_root).resolve()
    try:
        path.relative_to(registry_root)
    except ValueError as exc:
        raise ValueError("internal registry path escapes the installed Wizard") from exc
    with path.open("rb") as stream:
        encoded = stream.read(MAX_REGISTRY_BYTES + 1)
    if len(encoded) > MAX_REGISTRY_BYTES:
        raise ValueError(f"internal registry exceeds {MAX_REGISTRY_BYTES} bytes")
    payload = json.loads(encoded.decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("modules"), list):
        raise ValueError("internal registry must contain a modules array")
    return payload


def _module_index(wizard_root: Path) -> dict[str, dict[str, Any]]:
    records = _load_registry(wizard_root)["modules"]
    result: dict[str, dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("module_id"), str):
            raise ValueError("every internal registry record requires module_id")
        module_id = record["module_id"]
        if module_id in result:
            raise ValueError(f"duplicate internal module: {module_id}")
        result[module_id] = record
    return result


def _summary(record: dict[str, Any]) -> dict[str, Any]:
    activation = record.get("activation")
    return {
        "module_id": record.get("module_id"),
        "version": record.get("version"),
        "path": record.get("path"),
        "entry": record.get("entry"),
        "capability": record.get("capability"),
        "role": record.get("role"),
        "risk_level": record.get("risk_level"),
        "routes": list(record.get("routes") or []),
        "dependencies": list(record.get("dependencies") or []),
        "public_discoverable": bool(record.get("public_discoverable", False)),
        "activation": dict(activation) if isinstance(activation, dict) else None,
    }


def command_list(wizard_root: Path) -> dict[str, Any]:
    registry = _load_registry(wizard_root)
    modules = [_summary(record) for record in registry["modules"]]
    return {
        "status": "PASS",
        "internal_module_count": len(modules),
        "module_bodies_loaded": 0,
        "loaded_module_count": 0,
        "modules": modules,
    }


def _dependency_order(
    module_id: str,
    index: dict[str, dict[str, Any]],
    *,
    visiting: set[str] | None = None,
    emitted: set[str] | None = None,
) -> list[str]:
    if module_id not in index:
        raise KeyError(module_id)
    visiting = set() if visiting is None else visiting
    emitted = set() if emitted is None else emitted
    if module_id in visiting:
        raise ValueError(f"dependency cycle at {module_id}")
    if module_id in emitted:
        return []
    visiting.add(module_id)
    ordered: list[str] = []
    for dependency in index[module_id].get("dependencies") or []:
        if not isinstance(dependency, str):
            raise ValueError(f"{module_id}: dependency must be a string")
        ordered.extend(_dependency_order(dependency, index, visiting=visiting, emitted=emitted))
    visiting.remove(module_id)
    emitted.add(module_id)
    ordered.append(module_id)
    return ordered


def _load_record(wizard_root: Path, record: dict[str, Any], reason: str) -> dict[str, Any]:
    entry = wizard_root.parent / str(record["entry"])
    body = entry.read_text(encoding="utf-8")
    activation = record.get("activation")
    return {
        "status": "loaded",
        "module_id": record["module_id"],
        "entry_path": str(entry),
        "load_reason": reason,
        "dependencies_loaded": list(record.get("dependencies") or []),
        "activation": dict(activation) if isinstance(activation, dict) else None,
        "body": body,
    }


def command_resolve(wizard_root: Path, module_id: str) -> dict[str, Any]:
    index = _module_index(wizard_root)
    ordered = _dependency_order(module_id, index)
    records = [_load_record(wizard_root, index[item], f"explicit:{module_id}") for item in ordered]
    return {
        "status": "PASS",
        "module_id": module_id,
        "loaded_module_count": len(records),
        "module_bodies_loaded": len(records),
        "records": records,
    }


def command_show(wizard_root: Path, module_id: str) -> dict[str, Any]:
    index = _module_index(wizard_root)
    if module_id not in index:
        return {"status": "FAIL", "error": "unknown-module", "module_id": module_id}
    record = _summary(index[module_id])
    record["module_bodies_loaded"] = 0
    return {"status": "PASS", "module": record, "module_bodies_loaded": 0}


def command_dependencies(wizard_root: Path, module_id: str) -> dict[str, Any]:
    try:
        ordered = _dependency_order(module_id, _module_index(wizard_root))
    except KeyError:
        return {"status": "FAIL", "error": "unknown-module", "module_id": module_id}
    return {
        "status": "PASS",
        "module_id": module_id,
        "dependencies": ordered[:-1],
        "module_bodies_loaded": 0,
    }


def command_route(wizard_root: Path, route_id: str) -> dict[str, Any]:
    normalized = str(route_id or "").strip().casefold()
    if normalized in DIRECT_ROUTES:
        return {
            "status": "PASS",
            "route_id": route_id,
            "normalized_route_id": normalized,
            "loaded_module_count": 0,
            "module_bodies_loaded": 0,
            "records": [],
        }
    index = _module_index(wizard_root)
    requested = [
        module_id
        for module_id, record in index.items()
        if normalized in {str(item).casefold() for item in record.get("routes") or []}
    ]
    if not requested:
        return {
            "status": "FAIL",
            "error": "unknown-route",
            "route_id": route_id,
            "normalized_route_id": normalized,
            "loaded_module_count": 0,
            "module_bodies_loaded": 0,
            "records": [],
        }
    emitted: set[str] = set()
    ordered: list[str] = []
    for module_id in requested:
        ordered.extend(_dependency_order(module_id, index, emitted=emitted))
    records = [_load_record(wizard_root, index[item], f"route:{normalized}") for item in ordered]
    return {
        "status": "PASS",
        "route_id": route_id,
        "normalized_route_id": normalized,
        "loaded_module_count": len(records),
        "module_bodies_loaded": len(records),
        "records": records,
    }


def _safe_repo_file(repo_root: Path, value: Any) -> tuple[Path | None, str | None]:
    if not isinstance(value, str) or not value.strip():
        return None, "must be a non-empty repository-relative path"
    normalized = str(value).strip().replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("//") or re.match(r"^[A-Za-z]:/", normalized):
        return None, "must be repository-relative"
    normalized = posixpath.normpath(normalized)
    if normalized == ".." or normalized.startswith("../"):
        return None, "escapes the repository root"
    candidate = (repo_root / normalized).resolve()
    try:
        candidate.relative_to(repo_root.resolve())
    except ValueError:
        return None, "escapes the repository root"
    if not candidate.is_file():
        return candidate, "does not exist"
    return candidate, None


def _string_list(value: Any) -> list[str] | None:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        return None
    return [str(item) for item in value]


def _strip_command_token(token: str) -> str:
    value = str(token).strip()
    while len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1].strip()
    return value


def _command_tokens(command: str) -> list[str]:
    try:
        lexer = shlex.shlex(command, posix=False)
        lexer.whitespace_split = True
        lexer.commenters = ""
        return [_strip_command_token(token) for token in lexer if _strip_command_token(token)]
    except ValueError:
        return [_strip_command_token(token) for token in command.split() if _strip_command_token(token)]


def _command_name(token: str) -> str:
    return _strip_command_token(token).replace("\\", "/").rsplit("/", 1)[-1].casefold().removesuffix(".exe")


_SCRIPT_SUFFIXES = {".py", ".pyw", ".sh", ".bash", ".zsh", ".ps1", ".cmd", ".bat"}


def _script_like(token: str) -> bool:
    value = _strip_command_token(token).replace("\\", "/")
    value = value.split("::", 1)[0]
    if not value or "://" in value:
        return False
    suffix = posixpath.splitext(value.casefold())[1]
    return bool(
        suffix in _SCRIPT_SUFFIXES
        or value.startswith(("./", "../", "/", "//"))
        or re.match(r"^[A-Za-z]:/", value)
    )


def _command_file_tokens(command: str) -> list[str]:
    """Return command artifact paths while excluding executables/interpreters."""
    tokens = _command_tokens(command)
    if not tokens:
        return []
    artifacts: list[str] = []
    cursor = 0
    if tokens[0] in {"&", "."} and len(tokens) > 1:
        artifacts.append(tokens[1])
        cursor = 2
    wrappers = {"command", "env", "nice", "nohup", "sudo"}
    while cursor < len(tokens) and _command_name(tokens[cursor]) in wrappers:
        wrapper = _command_name(tokens[cursor])
        cursor += 1
        while cursor < len(tokens):
            item = tokens[cursor]
            if wrapper == "env" and "=" in item and not item.startswith(("/", "\\")):
                cursor += 1
                continue
            if item.startswith("-"):
                cursor += 2 if item.casefold() in {"-u", "--user", "-g", "--group", "-n", "--adjustment"} else 1
                continue
            break
    if cursor >= len(tokens):
        return artifacts
    executable = tokens[cursor]
    executable_name = _command_name(executable)
    args = tokens[cursor + 1 :]

    # An absolute executable/interpreter is not a repository artifact merely
    # because it contains a path separator.  Direct script executables are
    # distinguished by their script suffix.
    executable_suffix = posixpath.splitext(executable.replace("\\", "/").casefold())[1]
    if executable_suffix in _SCRIPT_SUFFIXES:
        artifacts.append(executable)
    if executable_name in {"powershell", "pwsh"}:
        for index, item in enumerate(args):
            lowered = item.casefold()
            if lowered in {"-file", "-f"} and index + 1 < len(args):
                artifacts.append(args[index + 1])
            elif lowered in {"-command", "-c"} and index + 1 < len(args):
                nested = " ".join(args[index + 1 :])
                artifacts.extend(_command_file_tokens(nested))
                break
        return list(dict.fromkeys(artifacts))
    if executable_name == "cmd":
        for index, item in enumerate(args):
            if item.casefold() in {"/c", "/k"} and index + 1 < len(args):
                artifacts.extend(_command_file_tokens(" ".join(args[index + 1 :])))
                break
        return list(dict.fromkeys(artifacts))
    if executable_name in {"sh", "bash", "dash", "zsh"}:
        for index, item in enumerate(args):
            if item == "-c" and index + 1 < len(args):
                artifacts.extend(_command_file_tokens(" ".join(args[index + 1 :])))
                return list(dict.fromkeys(artifacts))
            if not item.startswith("-"):
                artifacts.append(item)
                break
    elif executable_name in {"python", "python2", "python3", "py", "pypy", "pypy3"}:
        skip_next = False
        for item in args:
            if skip_next:
                skip_next = False
                continue
            if item in {"-c", "-m"}:
                skip_next = True
                continue
            if item == "-3" or item.startswith("-"):
                continue
            artifacts.append(item)
            break
    for item in args:
        value = _strip_command_token(item)
        if value.startswith("-") or "://" in value:
            continue
        if _script_like(value) or "/" in value or "\\" in value:
            artifacts.append(value)
    return list(dict.fromkeys(artifacts))


def _command_repo_file(repo_root: Path, value: str) -> tuple[str | None, str | None]:
    raw = _strip_command_token(value).split("::", 1)[0].replace("\\", "/")
    root_text = repo_root.resolve().as_posix().rstrip("/")
    windows_absolute = bool(re.match(r"^[A-Za-z]:/", raw)) or raw.startswith("//")
    posix_absolute = raw.startswith("/") and not raw.startswith("//")
    if windows_absolute:
        comparable_root = root_text.casefold() if os.name == "nt" else root_text
        comparable_raw = raw.casefold() if os.name == "nt" else raw
        prefix = comparable_root + "/"
        if comparable_raw == comparable_root:
            relative = "."
        elif comparable_raw.startswith(prefix):
            relative = raw[len(root_text) + 1 :]
        else:
            return None, "absolute script is outside the repository"
    elif posix_absolute:
        try:
            relative = Path(raw).resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            return None, "absolute script is outside the repository"
    else:
        relative = posixpath.normpath(raw)
    if relative == ".." or relative.startswith("../"):
        return None, "escapes the repository root"
    path = (repo_root / relative).resolve()
    try:
        canonical = path.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return None, "escapes the repository root"
    if not path.is_file():
        return None, "does not exist"
    return canonical.casefold() if os.name == "nt" else canonical, None


def _canonical_declared_paths(repo_root: Path, values: set[str]) -> set[str]:
    canonical: set[str] = set()
    for value in values:
        normalized, error = _command_repo_file(repo_root, value)
        if not error and normalized is not None:
            canonical.add(normalized)
    return canonical


_ACTIVATION_PATH_FIELDS = ("entrypoint", "input_schema", "output_schema")


def _validate_activation_alignment(
    repo_root: Path,
    module_id: str,
    module_root: Path,
    record: dict[str, Any],
    capability: dict[str, Any],
    problems: list[str],
) -> None:
    registry_activation = record.get("activation")
    capability_facade = capability.get("facade")
    if registry_activation is None and capability_facade is None:
        return
    if not isinstance(registry_activation, dict):
        problems.append(f"{module_id}: registry activation must be an object")
        return
    if not isinstance(capability_facade, dict):
        problems.append(f"{module_id}: capability facade must be an object")
        return
    expected_registry_keys = {"kind", *_ACTIVATION_PATH_FIELDS}
    expected_capability_keys = set(_ACTIVATION_PATH_FIELDS)
    if set(registry_activation) != expected_registry_keys:
        problems.append(
            f"{module_id}: registry activation must contain exactly "
            f"{sorted(expected_registry_keys)!r}"
        )
    if set(capability_facade) != expected_capability_keys:
        problems.append(
            f"{module_id}: capability facade must contain exactly "
            f"{sorted(expected_capability_keys)!r}"
        )
    if registry_activation.get("kind") != "python-cli":
        problems.append(f"{module_id}: registry activation kind must be python-cli")

    registry_inventory = {
        "entrypoint": set(_string_list(record.get("scripts", [])) or []),
        "input_schema": set(_string_list(record.get("templates", [])) or []),
        "output_schema": set(_string_list(record.get("templates", [])) or []),
    }
    for field in _ACTIVATION_PATH_FIELDS:
        registry_value = registry_activation.get(field)
        capability_value = capability_facade.get(field)
        if not isinstance(registry_value, str) or not registry_value.strip():
            problems.append(f"{module_id}: registry activation.{field} must be a non-empty string")
            continue
        if capability_value != registry_value:
            problems.append(
                f"{module_id}: registry activation.{field} does not match "
                f"capability facade.{field}"
            )
        path, error = _safe_repo_file(repo_root, registry_value)
        if error or path is None:
            problems.append(f"{module_id}: registry activation.{field} path {registry_value} {error}")
            continue
        if path != module_root and module_root not in path.parents:
            problems.append(
                f"{module_id}: registry activation.{field} path is outside module root: "
                f"{registry_value}"
            )
        if registry_value not in registry_inventory[field]:
            inventory = "scripts" if field == "entrypoint" else "templates"
            problems.append(
                f"{module_id}: registry activation.{field} is omitted from registry {inventory}"
            )
        if field == "entrypoint" and path.suffix.casefold() != ".py":
            problems.append(f"{module_id}: registry activation.entrypoint must be a Python file")
        if field != "entrypoint" and path.suffix.casefold() != ".json":
            problems.append(f"{module_id}: registry activation.{field} must be a JSON schema file")


def _validate_capability_alignment(
    repo_root: Path,
    module_id: str,
    record: dict[str, Any],
    problems: list[str],
) -> None:
    module_value = record.get("path")
    capability_value = record.get("capability")
    if not isinstance(module_value, str) or not isinstance(capability_value, str):
        return
    module_root = (repo_root / module_value).resolve()
    internal_modules_root = (repo_root / "wuyong-task-wizard" / "internal-modules").resolve()
    try:
        module_root.relative_to(internal_modules_root)
    except ValueError:
        problems.append(f"{module_id}: registry module path is outside internal-modules root: {module_value}")
        return
    capability_path, capability_error = _safe_repo_file(repo_root, capability_value)
    if capability_error or capability_path is None:
        return
    for field in ("entry", "capability"):
        value = record.get(field)
        path, error = _safe_repo_file(repo_root, value)
        if error or path is None:
            continue
        if path != module_root and module_root not in path.parents:
            problems.append(f"{module_id}: registry {field} path is outside module root: {value}")
    try:
        capability = json.loads(capability_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        problems.append(f"{module_id}: capability is not readable JSON: {exc}")
        return
    if not isinstance(capability, dict):
        problems.append(f"{module_id}: capability must be a JSON object")
        return

    registry_version = record.get("version")
    if not isinstance(registry_version, str) or not registry_version.strip():
        problems.append(f"{module_id}: registry.version must be a non-empty string")
        registry_version = ""
    else:
        registry_version = registry_version.strip()
    version_path = module_root / "VERSION"
    try:
        file_version = version_path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError) as exc:
        problems.append(f"{module_id}: VERSION is not readable: {exc}")
        file_version = ""
    if not file_version:
        problems.append(f"{module_id}: VERSION must be a non-empty string")
    capability_module = capability.get("module")
    if not isinstance(capability_module, dict):
        problems.append(f"{module_id}: capability module must be an object")
        capability_version = ""
    else:
        capability_version = capability_module.get("version")
        if not isinstance(capability_version, str) or not capability_version.strip():
            problems.append(
                f"{module_id}: capability module.version must be a non-empty string"
            )
            capability_version = ""
        else:
            capability_version = capability_version.strip()
    if (
        registry_version
        and file_version
        and capability_version
        and len({registry_version, file_version, capability_version}) != 1
    ):
        problems.append(
            f"{module_id}: version mismatch: registry.version={registry_version!r}, "
            f"VERSION={file_version!r}, capability module.version={capability_version!r}"
        )

    _validate_activation_alignment(
        repo_root,
        module_id,
        module_root,
        record,
        capability,
        problems,
    )

    routing = capability.get("routing")
    validation = capability.get("validation")
    if not isinstance(routing, dict):
        problems.append(f"{module_id}: capability routing must be an object")
        routing = {}
    if not isinstance(validation, dict):
        problems.append(f"{module_id}: capability validation must be an object")
        validation = {}

    correspondence = {
        "references": "references",
        "templates": "templates",
        "selftests": "scripts",
    }
    capability_lists: dict[str, list[str]] = {}
    for capability_field, registry_field in correspondence.items():
        declared = _string_list(routing.get(capability_field, []))
        if declared is None:
            problems.append(
                f"{module_id}: capability routing.{capability_field} must contain non-empty strings"
            )
            declared = []
        capability_lists[capability_field] = declared
        registered = _string_list(record.get(registry_field, [])) or []
        registered_set = set(registered)
        for value in declared:
            path, error = _safe_repo_file(repo_root, value)
            if error:
                problems.append(
                    f"{module_id}: capability routing.{capability_field} path {value} {error}"
                )
                continue
            # External validation drivers may be capability selftests without
            # being lazy-load scripts.  Module-owned declarations must always
            # be present in the corresponding Registry inventory.
            module_owned = path is not None and (
                path == module_root or module_root in path.parents
            )
            if value not in registered_set and (capability_field != "selftests" or module_owned):
                problems.append(
                    f"{module_id}: capability routing.{capability_field} path omitted from "
                    f"registry {registry_field}: {value}"
                )

    required_files = _string_list(validation.get("required_files", []))
    if required_files is None:
        problems.append(f"{module_id}: capability validation.required_files must contain non-empty strings")
        required_files = []
    for value in required_files:
        _, error = _safe_repo_file(repo_root, value)
        if error:
            problems.append(f"{module_id}: capability required file {value} {error}")
            continue
        required_registry_field = (
            "references" if "/references/" in value else
            "templates" if "/templates/" in value else
            ""
        )
        registered_required = _string_list(record.get(required_registry_field, [])) or []
        if required_registry_field and value not in set(registered_required):
            problems.append(
                f"{module_id}: capability required file omitted from registry "
                f"{required_registry_field}: {value}"
            )

    allowed_external = {
        "references": set(capability_lists["references"]),
        "templates": set(capability_lists["templates"]),
        "scripts": set(capability_lists["selftests"]),
    }
    for registry_field in ("references", "templates", "scripts"):
        registered = _string_list(record.get(registry_field, [])) or []
        for value in registered:
            path, error = _safe_repo_file(repo_root, value)
            if error or path is None:
                continue
            module_owned = path == module_root or module_root in path.parents
            if not module_owned and value not in allowed_external[registry_field]:
                problems.append(
                    f"{module_id}: registry {registry_field} path is outside module root "
                    f"and not capability-declared: {value}"
                )

    capability_commands = _string_list(validation.get("commands", []))
    registry_commands = _string_list(record.get("validation_commands", []))
    if capability_commands is None:
        problems.append(f"{module_id}: capability validation.commands must contain non-empty strings")
        capability_commands = []
    if registry_commands is None:
        return
    declared_command_targets = _canonical_declared_paths(
        repo_root,
        set(capability_lists["selftests"]) | set(required_files),
    )
    for command in capability_commands:
        for value in _command_file_tokens(command):
            canonical, error = _command_repo_file(repo_root, value)
            if error or canonical is None:
                problems.append(f"{module_id}: capability validation command path {value} {error}")
                continue
            declared_command_targets.add(canonical)
    registry_command_targets: set[str] = set()
    canonical_module_root = posixpath.normpath(module_value.replace("\\", "/"))
    if os.name == "nt":
        canonical_module_root = canonical_module_root.casefold()
    for command in registry_commands:
        for value in _command_file_tokens(command):
            canonical, error = _command_repo_file(repo_root, value)
            if error or canonical is None:
                problems.append(f"{module_id}: validation command path {value} {error}")
                continue
            registry_command_targets.add(canonical)
            module_owned = (
                canonical == canonical_module_root
                or canonical.startswith(canonical_module_root + "/")
            )
            if not module_owned and canonical not in declared_command_targets:
                problems.append(
                    f"{module_id}: validation command path is outside module root "
                    f"and not capability-declared: {value}"
                )
    if capability_commands and not registry_commands:
        problems.append(
            f"{module_id}: registry validation_commands drift from capability validation.commands"
        )
    elif capability_commands and registry_commands:
        exact_command = bool(set(capability_commands) & set(registry_commands))
        canonical_selftests = _canonical_declared_paths(
            repo_root,
            set(capability_lists["selftests"]),
        )
        declared_selftest_target = bool(
            registry_command_targets & canonical_selftests
        )
        if not exact_command and not declared_selftest_target:
            problems.append(
                f"{module_id}: registry validation_commands drift from capability validation.commands"
            )


def validate_registry(wizard_root: Path) -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    try:
        registry = _load_registry(wizard_root)
        index = _module_index(wizard_root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"status": "FAIL", "internal_module_count": 0, "problems": [str(exc)], "warnings": []}
    declared = registry.get("internal_module_count")
    if declared != len(index):
        problems.append(f"internal_module_count={declared!r}, actual={len(index)}")
    for module_id, record in index.items():
        for field in ("path", "entry", "capability", "version", "routes", "dependencies"):
            if field not in record:
                problems.append(f"{module_id}: missing {field}")
        for field in ("path", "entry", "capability"):
            value = record.get(field)
            if isinstance(value, str) and not (wizard_root.parent / value).exists():
                problems.append(f"{module_id}: missing {field} path {value}")
        for field in ("references", "templates", "scripts"):
            values = record.get(field, [])
            if not isinstance(values, list):
                problems.append(f"{module_id}: {field} must be a list")
                continue
            for value in values:
                if not isinstance(value, str) or not value.strip():
                    problems.append(f"{module_id}: {field} entries must be non-empty strings")
                elif not (wizard_root.parent / value).is_file():
                    problems.append(f"{module_id}: missing {field} path {value}")
        validation_commands = record.get("validation_commands", [])
        if not isinstance(validation_commands, list) or any(
            not isinstance(value, str) or not value.strip() for value in validation_commands
        ):
            problems.append(f"{module_id}: validation_commands must contain non-empty strings")
        if record.get("public_discoverable") is not False:
            problems.append(f"{module_id}: public_discoverable must be false")
        _validate_capability_alignment(wizard_root.parent, module_id, record, problems)
        try:
            _dependency_order(module_id, index)
        except (KeyError, ValueError) as exc:
            problems.append(f"{module_id}: {exc}")
    actual_dirs = {
        path.name
        for path in (wizard_root / "internal-modules").glob("wuyong-*")
        if path.is_dir() and (path / "MODULE.md").is_file()
    }
    extra = sorted(actual_dirs - set(index))
    missing = sorted(set(index) - actual_dirs)
    if extra:
        problems.append(f"unregistered Module directories: {extra}")
    if missing:
        problems.append(f"registered Module directories missing: {missing}")
    return {
        "status": "FAIL" if problems else "PASS",
        "internal_module_count": len(index),
        "module_bodies_loaded": 0,
        "problems": problems,
        "warnings": warnings,
    }


def _print_text(result: dict[str, Any]) -> None:
    print(result.get("status", "FAIL"))
    for key, value in result.items():
        if key != "status":
            print(f"{key}: {value}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Load Wizard internal capabilities lazily")
    parser.add_argument("command", choices=("list", "show", "resolve", "dependencies", "route", "validate"))
    parser.add_argument("value", nargs="?")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    wizard_root = Path(__file__).resolve().parent.parent
    if args.command == "list":
        result = command_list(wizard_root)
    elif args.command == "validate":
        result = validate_registry(wizard_root)
    elif not args.value:
        result = {"status": "FAIL", "error": "value-required"}
    elif args.command == "show":
        result = command_show(wizard_root, args.value)
    elif args.command == "resolve":
        try:
            result = command_resolve(wizard_root, args.value)
        except KeyError:
            result = {"status": "FAIL", "error": "unknown-module", "module_id": args.value}
    elif args.command == "dependencies":
        result = command_dependencies(wizard_root, args.value)
    else:
        result = command_route(wizard_root, args.value)
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_text(result)
    return 0 if result.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
