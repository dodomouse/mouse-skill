#!/usr/bin/env python3
"""Shared standard-library helpers for wuyong-code-map CLIs."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
from pathlib import Path
from typing import Any


DEFAULT_EXCLUDES = ["node_modules", "dist", "build", "target", ".git", ".venv", "__pycache__"]
TEXT_EXTENSIONS = {
    ".bat",
    ".cmd",
    ".conf",
    ".cs",
    ".css",
    ".dockerfile",
    ".go",
    ".gql",
    ".graphql",
    ".java",
    ".js",
    ".json",
    ".jsx",
    ".kt",
    ".md",
    ".php",
    ".proto",
    ".ps1",
    ".py",
    ".rb",
    ".rs",
    ".sh",
    ".sql",
    ".tf",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
}


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def load_json(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"JSON top-level must be object: {path}")
    return data


def write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def stable_hash(*parts: Any, length: int = 16) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(str(part).encode("utf-8", errors="replace"))
        digest.update(b"\0")
    return digest.hexdigest()[:length]


def normalize_path(value: str | Path) -> str:
    return str(value).replace("\\", "/").strip()


def parse_scalar(value: str) -> Any:
    value = value.strip()
    if value == "[]":
        return []
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    return value


def parse_minimal_yaml(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = {}
    current_key: str | None = None
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        stripped = line.strip()
        if stripped.startswith("- ") and current_key:
            data.setdefault(current_key, []).append(parse_scalar(stripped[2:]))
            continue
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value == "":
            data[key] = []
            current_key = key
        else:
            data[key] = parse_scalar(value)
            current_key = None
    return data


def load_json_or_yaml(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(path)
    if source.suffix.lower() == ".json":
        return load_json(source)
    return parse_minimal_yaml(source)


def as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if isinstance(value, str) and value:
        return [value]
    return []


def resolve_policy_paths(project_root: Path, values: list[str]) -> list[Path]:
    result: list[Path] = []
    for value in values:
        path = Path(value)
        if not path.is_absolute():
            path = project_root / path
        result.append(path.resolve(strict=False))
    return result


def is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def is_under_any(path: Path, roots: list[Path]) -> bool:
    return any(path == root or is_relative_to(path, root) for root in roots)


def matches_named_exclude(relative: Path, excludes: set[str]) -> bool:
    return any(part in excludes for part in relative.parts)


def load_code_mapignore(project_root: Path, explicit_path: str | None = None) -> list[str]:
    path = Path(explicit_path) if explicit_path else project_root / ".code-mapignore"
    if not path.is_file():
        return []
    patterns: list[str] = []
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        patterns.append(line)
    return patterns


def matches_ignore(relative: str, patterns: list[str]) -> bool:
    rel = normalize_path(relative)
    for pattern in patterns:
        normalized = normalize_path(pattern)
        if fnmatch.fnmatch(rel, normalized) or fnmatch.fnmatch(Path(rel).name, normalized):
            return True
        if normalized.endswith("/") and rel.startswith(normalized.rstrip("/") + "/"):
            return True
    return False


def language_for_path(relative: str) -> str:
    rel = normalize_path(relative)
    lower = rel.lower()
    suffix = Path(lower).suffix
    name = Path(lower).name
    if name == "dockerfile" or lower.endswith(".dockerfile"):
        return "Docker"
    if suffix == ".py":
        return "Python"
    if suffix in {".ts", ".tsx"}:
        return "TypeScript"
    if suffix in {".js", ".jsx"}:
        return "JavaScript"
    if suffix == ".go":
        return "Go"
    if suffix == ".java":
        return "Java"
    if suffix == ".rs":
        return "Rust"
    if suffix == ".sh":
        return "Shell"
    if suffix == ".ps1":
        return "PowerShell"
    if suffix in {".bat", ".cmd"}:
        return "Batch"
    if suffix == ".sql":
        return "SQL"
    if suffix == ".md":
        return "Markdown"
    if suffix in {".yaml", ".yml"}:
        return "YAML"
    if suffix == ".json":
        return "JSON"
    if suffix == ".toml":
        return "TOML"
    if suffix == ".tf":
        return "Terraform"
    if suffix in {".graphql", ".gql"}:
        return "GraphQL"
    if suffix == ".proto":
        return "Protobuf"
    return "Unknown"


def category_for_path(relative: str) -> str:
    rel = normalize_path(relative)
    lower = rel.lower()
    name = Path(lower).name
    if "/tests/" in f"/{lower}" or any(token in lower for token in (".test.", ".spec.", ".e2e.")):
        return "test"
    if name in {"readme.md", "agents.md", "claude.md"} or lower.startswith("docs/"):
        return "governance"
    if name in {"package.json", "pyproject.toml", "pom.xml", "build.gradle", "cargo.toml", "go.mod"}:
        return "manifest"
    if name in {"dockerfile", "docker-compose.yml", "docker-compose.yaml"} or ".github/workflows/" in lower:
        return "automation"
    if lower.endswith((".tf", ".tfvars")):
        return "terraform"
    if lower.endswith((".graphql", ".gql", ".proto")):
        return "schema"
    if lower.endswith((".yaml", ".yml", ".json")) and ("openapi" in lower or "swagger" in lower):
        return "api-schema"
    if lower.startswith("src/") or "/src/" in f"/{lower}":
        return "source"
    if lower.endswith(".sql"):
        return "database"
    return "other"


def is_text_candidate(path: Path) -> bool:
    lower = path.name.lower()
    return path.suffix.lower() in TEXT_EXTENSIONS or lower == "dockerfile"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_text_limited(path: Path, max_bytes: int = 500_000) -> str:
    data = path.read_bytes()
    if len(data) > max_bytes:
        data = data[:max_bytes]
    return data.decode("utf-8-sig", errors="replace")


def safe_relative(path: Path, root: Path) -> str:
    return normalize_path(path.resolve(strict=False).relative_to(root.resolve(strict=False)))


def aggregate_fingerprint(rows: list[dict[str, Any]]) -> str:
    compact = [
        {
            "path": item.get("path"),
            "fingerprint_sha256": item.get("fingerprint_sha256"),
            "size_bytes": item.get("size_bytes"),
        }
        for item in sorted(rows, key=lambda row: str(row.get("path", "")))
    ]
    return hashlib.sha256(dump_json(compact).encode("utf-8")).hexdigest()
