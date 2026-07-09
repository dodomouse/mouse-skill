#!/usr/bin/env python3
"""Path boundary normalization and command exclusion helpers."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any


_DRIVE_RE = re.compile(r"^[A-Za-z]:($|/)")
_ABS_POSIX_RE = re.compile(r"^/")


def _is_unc_path(value: str) -> bool:
    text = str(value or "").strip()
    return (text.startswith("\\\\") and not text.startswith("\\\\?\\")) or (text.startswith("//") and not text.startswith("///"))


def _has_drive_prefix(path: str) -> bool:
    return bool(_DRIVE_RE.match(path))


def _normalize_drive(path: str) -> str:
    if _has_drive_prefix(path):
        return path[0].lower() + path[1:]
    return path


def _lexical_parts(parts: tuple[str, ...]) -> list[str]:
    normalized: list[str] = []
    for part in parts:
        if part in {"", "."}:
            continue
        normalized.append(part)
    return normalized


def _normalize_existing_path(text: str) -> str | None:
    if _is_unc_path(text):
        return None
    try:
        candidate = Path(text)
        if candidate.exists():
            return _normalize_drive(candidate.resolve(strict=False).as_posix())
    except OSError:
        return None
    return None


def _normalize_windows_lexical(text: str) -> str:
    path = PureWindowsPath(text)
    anchor = path.anchor.replace("\\", "/").rstrip("/")
    if anchor.startswith("//"):
        prefix = "//" + anchor.lstrip("/")
    else:
        prefix = _normalize_drive(anchor)
    parts = _lexical_parts(path.parts[1:] if path.anchor else path.parts)
    suffix = "/".join(parts)
    if prefix and suffix:
        return f"{prefix}/{suffix}"
    return prefix or suffix


def _normalize_posix_lexical(text: str) -> str:
    path = PurePosixPath(text)
    prefix = "/" if path.is_absolute() else ""
    parts = _lexical_parts(path.parts[1:] if path.is_absolute() else path.parts)
    suffix = "/".join(parts)
    if prefix and suffix:
        return prefix + suffix
    return prefix or suffix


def normalize_path(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    is_unc = _is_unc_path(text)
    existing = _normalize_existing_path(text)
    if existing is not None:
        return existing
    slash_text = text.replace("\\", "/")
    while not is_unc and slash_text.startswith("./"):
        slash_text = slash_text[2:]
    if is_unc:
        normalized = _normalize_windows_lexical(text)
        return "//" + normalized.lstrip("/")
    if _has_drive_prefix(slash_text) or "\\" in text:
        return _normalize_windows_lexical(text)
    return _normalize_posix_lexical(slash_text)


def _exclude_glob(path: str) -> str:
    normalized = normalize_path(path)
    if not normalized:
        return ""
    if "*" in normalized:
        return normalized
    return normalized.rstrip("/") + "/**"


def _base_for_ignore(path: str) -> str:
    normalized = normalize_path(path)
    if "**" in normalized:
        return normalized.split("**", 1)[0].rstrip("/")
    if "*" in normalized:
        return normalized.split("*", 1)[0].rstrip("/")
    return normalized.rstrip("/")


def _comparison_key(path: str) -> str:
    base = _base_for_ignore(path)
    if _has_drive_prefix(base):
        return base.lower()
    return base


def _path_scope(path: str) -> tuple[str, str, tuple[str, ...]]:
    base = _comparison_key(path).rstrip("/")
    if base.startswith("//"):
        parts = tuple(part.lower() for part in base.lstrip("/").split("/") if part)
        root = "/".join(parts[:2]) if len(parts) >= 2 else "/".join(parts)
        return ("unc", root, parts[2:])
    if _has_drive_prefix(base):
        drive = base[:2].lower()
        parts = tuple(part for part in base[2:].lstrip("/").split("/") if part)
        return ("windows-absolute", drive, tuple(part.lower() for part in parts))
    if _ABS_POSIX_RE.match(base):
        parts = tuple(part for part in base.lstrip("/").split("/") if part)
        return ("posix-absolute", "/", parts)
    parts = tuple(part for part in base.split("/") if part)
    return ("relative", "", parts)


def _parts_overlap(left: tuple[str, ...], right: tuple[str, ...]) -> bool:
    return left == right or left[: len(right)] == right or right[: len(left)] == left


def _is_prefix(path: str, base: str) -> bool:
    if not path or not base:
        return False
    path_kind, path_root, path_parts = _path_scope(path)
    base_kind, base_root, base_parts = _path_scope(base)
    if path_kind != base_kind or path_root != base_root:
        return False
    return _parts_overlap(path_parts, base_parts)


def _has_escape(path: str) -> bool:
    return path == ".." or path.startswith("../") or "/../" in path or path.endswith("/..")


def _add_input_violations(paths: list[str], path_list: str, violations: list[dict[str, str]], warnings: list[str]) -> None:
    for path in paths:
        if _has_escape(path):
            violations.append({"code": "path-escape", "path_list": path_list, "path": path})
        if path.startswith("//"):
            violations.append({"code": "unc-path-not-allowed", "path_list": path_list, "path": path})
            warnings.append(f"UNC path is not allowed without an explicit boundary exception: {path}")


def evaluate_path_boundary(allowed_paths: list[str], no_touch_paths: list[str]) -> dict[str, Any]:
    allowed = [normalize_path(path) for path in allowed_paths if normalize_path(path)]
    no_touch = [normalize_path(path) for path in no_touch_paths if normalize_path(path)]
    violations: list[dict[str, str]] = []
    warnings: list[str] = []
    if not allowed:
        violations.append({"code": "empty-allowed-paths", "message": "allowed_paths must be explicit before writes or broad scans"})
    _add_input_violations(allowed, "allowed_paths", violations, warnings)
    _add_input_violations(no_touch, "no_touch_paths", violations, warnings)
    for blocked in no_touch:
        for allowed_path in allowed:
            if _is_prefix(blocked, allowed_path):
                violations.append({"code": "allowed-no-touch-overlap", "allowed_path": allowed_path, "no_touch_path": blocked})
    rg_args: list[str] = []
    find_prune_args: list[str] = []
    pytest_ignore_args: list[str] = []
    artifact_scan_exclusions: list[str] = []
    for blocked in no_touch:
        glob = _exclude_glob(blocked)
        base = _base_for_ignore(blocked)
        if glob:
            rg_args.extend(["-g", f"!{glob}"])
            find_prune_args.extend(["-path", glob, "-prune", "-o"])
            artifact_scan_exclusions.append(glob)
        if base:
            pytest_ignore_args.extend(["--ignore", base])
    return {
        "allowed_paths": allowed,
        "no_touch_paths": no_touch,
        "rg_args": rg_args,
        "find_prune_args": find_prune_args,
        "pytest_ignore_args": pytest_ignore_args,
        "artifact_scan_exclusions": artifact_scan_exclusions,
        "violations": violations,
        "warnings": warnings,
        "boundary_status": "blocked" if violations else "ready",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate path boundary helpers")
    parser.add_argument("--allowed-path", action="append", default=[])
    parser.add_argument("--no-touch-path", action="append", default=[])
    args = parser.parse_args(argv)
    print(json.dumps(evaluate_path_boundary(args.allowed_path, args.no_touch_path), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
