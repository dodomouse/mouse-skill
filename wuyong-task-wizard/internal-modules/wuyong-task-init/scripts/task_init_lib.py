#!/usr/bin/env python3
"""Deterministic project initialization primitives for wuyong-task-init."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


MODULE_ROOT = Path(__file__).resolve().parents[1]
SOURCE_REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
TEMPLATE_ROOT = MODULE_ROOT / "templates"
MODULE_ID = "wuyong-task-init"
MODULE_VERSION = (MODULE_ROOT / "VERSION").read_text(encoding="utf-8").strip()
SCHEMA_VERSION = "1.0"
MANAGED_SECTION_VERSION = "1.1"

PROFILE_PATH = "project.agent-profile.json"
SCOPE_PATH = "project.scope-policy.yaml"
VERIFICATION_PATH = "project.verification-profile.yaml"
COMMAND_PATH = "project.command-catalog.yaml"
MANIFEST_PATH = "project.init-manifest.json"
MINIMAL_ARTIFACT_PATHS = (
    PROFILE_PATH,
    SCOPE_PATH,
    VERIFICATION_PATH,
    COMMAND_PATH,
    MANIFEST_PATH,
)

AGENTS_BEGIN = "<!-- BEGIN WUYONG TASK INIT MANAGED SECTION -->"
AGENTS_END = "<!-- END WUYONG TASK INIT MANAGED SECTION -->"

DEFAULT_EXCLUDED_NAMES = {
    ".git",
    ".venv",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "node_modules",
    "target",
}
DEFAULT_PROTECTED_PATHS = [
    ".git/",
    ".env",
    ".env.*",
    "credentials/",
    "secrets/",
]
TARGET_GENERATED_PREFIXES = (
    ".code-map/",
    "docs/knowledge/",
)
TARGET_GENERATED_FILES = {
    "AGENTS.md",
    *MINIMAL_ARTIFACT_PATHS,
}
BUILD_FILENAMES = {
    "Cargo.toml",
    "CMakeLists.txt",
    "Gemfile",
    "Makefile",
    "Package.swift",
    "build.gradle",
    "build.gradle.kts",
    "go.mod",
    "package-lock.json",
    "package.json",
    "pnpm-lock.yaml",
    "pom.xml",
    "pyproject.toml",
    "requirements.txt",
    "setup.cfg",
    "setup.py",
    "yarn.lock",
}
SOURCE_DIR_NAMES = {
    "app",
    "apps",
    "cmd",
    "lib",
    "modules",
    "packages",
    "services",
    "src",
}
TEST_DIR_NAMES = {"test", "tests", "__tests__"}
GLOSSARY_FILENAMES = {
    "domain-glossary.md",
    "domain-language.md",
    "glossary.md",
    "terminology.md",
    "ubiquitous-language.md",
}
DOMAIN_CONTEXT_FILENAMES = {
    "business-context.md",
    "context.md",
    "domain-context.md",
    "domain-concepts.md",
    "domain-description.md",
    "domain-model.md",
    "domain-overview.md",
    "domain.md",
    "业务术语.md",
    "术语表.md",
    "领域模型.md",
    "领域概览.md",
    "领域说明.md",
}
DECISION_DIRECTORY_NAMES = {
    "adr",
    "adrs",
    "architecture-decision-records",
    "decisions",
}
DECISION_RECORD_CONDITIONS = (
    "durable_impact",
    "real_alternatives_and_tradeoffs",
    "future_rationale_value",
)
LANGUAGE_EXTENSIONS = {
    ".c": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".cs": "C#",
    ".go": "Go",
    ".java": "Java",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".php": "PHP",
    ".py": "Python",
    ".rb": "Ruby",
    ".rs": "Rust",
    ".scala": "Scala",
    ".swift": "Swift",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
}
KNOWN_FRAMEWORKS = {
    "angular",
    "django",
    "express",
    "fastapi",
    "flask",
    "next",
    "nuxt",
    "react",
    "spring",
    "svelte",
    "vue",
}


class TaskInitError(RuntimeError):
    """Stable, user-facing task-init failure."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        exit_code: int = 2,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.exit_code = exit_code


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def json_bytes(value: Any) -> bytes:
    return stable_json(value).encode("utf-8")


def yaml_bytes(value: Any) -> bytes:
    # JSON is a strict subset of YAML 1.2 and keeps this module dependency-free.
    return json_bytes(value)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def digest_mapping(values: dict[str, str]) -> str:
    payload = "\n".join(f"{key}\0{values[key]}" for key in sorted(values))
    return sha256_bytes(payload.encode("utf-8"))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def load_json_object(path: Path, *, code: str = "invalid_json") -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise TaskInitError("missing_file", f"required file is missing: {path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise TaskInitError(code, f"cannot parse JSON file {path}: {exc}", exit_code=4) from exc
    if not isinstance(value, dict):
        raise TaskInitError(code, f"top-level value must be an object: {path}", exit_code=4)
    return value


def load_yaml_object(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8-sig")
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        try:
            import yaml  # type: ignore[import-not-found]
        except ImportError as exc:
            raise TaskInitError(
                "yaml_parser_unavailable",
                f"{path} is not JSON-compatible YAML and PyYAML is unavailable",
                exit_code=4,
            ) from exc
        try:
            value = yaml.safe_load(text)
        except Exception as exc:  # noqa: BLE001 - normalized below.
            raise TaskInitError("invalid_yaml", f"cannot parse YAML file {path}: {exc}", exit_code=4) from exc
    if not isinstance(value, dict):
        raise TaskInitError("invalid_yaml", f"top-level value must be an object: {path}", exit_code=4)
    return value


def normalize_project_root(raw: str, *, require_exists: bool = True) -> Path:
    if not raw or raw.startswith("~") or not os.path.isabs(raw):
        raise TaskInitError("project_root_not_absolute", "project_root must be an absolute path")
    if os.path.normpath(raw) != raw:
        raise TaskInitError("project_root_not_normalized", "project_root must be normalized")
    path = Path(raw)
    if require_exists and not path.is_dir():
        raise TaskInitError("project_root_missing", f"project_root is not a directory: {raw}")
    if path.exists() and path.is_symlink():
        raise TaskInitError("project_root_symlink", "project_root must not be a symlink")
    return path


def normalize_relative_path(raw: str, *, allow_dot: bool = True) -> str:
    value = raw.replace("\\", "/")
    if not value:
        raise TaskInitError("empty_relative_path", "relative path must not be empty")
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise TaskInitError("absolute_policy_path", f"policy path must be relative: {raw}")
    parts = PurePosixPath(value).parts
    if ".." in parts:
        raise TaskInitError("path_traversal", f"policy path must not contain '..': {raw}")
    normalized = PurePosixPath(value).as_posix()
    if normalized == "." and allow_dot:
        return "."
    if normalized != value.rstrip("/") or normalized in {"", "."}:
        raise TaskInitError("unnormalized_policy_path", f"policy path is not normalized: {raw}")
    return normalized


def normalize_policy_list(values: Iterable[str], *, default: list[str] | None = None) -> list[str]:
    raw_values = list(values)
    if not raw_values and default is not None:
        raw_values = list(default)
    return sorted(dict.fromkeys(normalize_relative_path(item) for item in raw_values))


def relative_to_root(path: Path, root: Path) -> str:
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise TaskInitError("path_escape", f"path escapes project root: {path}") from exc
    return relative.as_posix() or "."


def path_matches(relative: str, rule: str) -> bool:
    if rule == ".":
        return True
    cleaned = rule.rstrip("/")
    return relative == cleaned or relative.startswith(cleaned + "/")


def path_is_blocked(relative: str, rules: Iterable[str]) -> bool:
    return any(path_matches(relative, rule) for rule in rules)


def path_is_allowed(relative: str, allowed: Iterable[str]) -> bool:
    return any(path_matches(relative, rule) or path_matches(rule, relative) for rule in allowed)


def checked_project_input(
    project_root: Path,
    relative: str,
    *,
    allow_dot: bool = False,
) -> Path:
    """Return a project input only after lexical, symlink, and resolved checks."""

    normalized = normalize_relative_path(relative, allow_dot=allow_dot)
    path = project_root if normalized == "." else project_root / normalized
    relative_to_root(path, project_root)
    current = project_root
    if normalized != ".":
        for component in PurePosixPath(normalized).parts:
            current = current / component
            if current.is_symlink():
                raise TaskInitError(
                    "input_symlink_forbidden",
                    f"project input path contains a symlink component: {normalized}",
                )
            if not current.exists():
                break
    try:
        path.resolve(strict=False).relative_to(project_root.resolve())
    except (OSError, ValueError) as exc:
        raise TaskInitError(
            "input_path_escape",
            f"project input resolves outside the project root: {normalized}",
        ) from exc
    return path


def checked_project_tree_files(project_root: Path, relative_root: str) -> list[Path]:
    """Enumerate an input tree without following or silently accepting symlinks."""

    root = checked_project_input(project_root, relative_root)
    if not root.exists() or not root.is_dir():
        return []
    files: list[Path] = []
    for current, directories, filenames in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        current_relative = relative_to_root(current_path, project_root)
        checked_project_input(project_root, current_relative, allow_dot=True)
        kept: list[str] = []
        for name in sorted(directories):
            child_relative = relative_to_root(current_path / name, project_root)
            child = checked_project_input(project_root, child_relative)
            if child.exists() and child.is_dir():
                kept.append(name)
        directories[:] = kept
        for name in sorted(filenames):
            child_relative = relative_to_root(current_path / name, project_root)
            child = checked_project_input(project_root, child_relative)
            if child.is_file():
                files.append(child)
    return files


def is_task_init_generated(relative: str) -> bool:
    if relative in TARGET_GENERATED_FILES:
        return True
    if relative.startswith("AGENTS.md.wuyong-task-init-backup-"):
        return True
    return any(relative.startswith(prefix) for prefix in TARGET_GENERATED_PREFIXES)


def validate_policy_boundaries(
    allowed: list[str],
    no_touch: list[str],
    unreadable: list[str],
) -> None:
    for allowed_path in allowed:
        for blocked in [*no_touch, *unreadable]:
            if path_matches(allowed_path, blocked):
                raise TaskInitError(
                    "unreadable_path_conflict",
                    "an allowed path is inside a no-touch or unreadable path",
                    details={"allowedPath": allowed_path, "blockedPath": blocked},
                )


def validate_business_map_root_policy(
    project_root: Path,
    business_map_root: str,
    no_touch: list[str],
    unreadable: list[str],
) -> None:
    checked_project_input(project_root, business_map_root)
    reserved = sorted(
        {
            *SOURCE_DIR_NAMES,
            *TEST_DIR_NAMES,
            *DEFAULT_EXCLUDED_NAMES,
            *DEFAULT_PROTECTED_PATHS,
            *BUILD_FILENAMES,
            *MINIMAL_ARTIFACT_PATHS,
            "AGENTS.md",
            ".code-map",
            *no_touch,
            *unreadable,
        }
    )
    for conflict in reserved:
        normalized_conflict = conflict.rstrip("/")
        if "*" in normalized_conflict:
            continue
        if path_matches(business_map_root, normalized_conflict) or path_matches(
            normalized_conflict,
            business_map_root,
        ):
            raise TaskInitError(
                "business_map_root_conflict",
                "business-map root overlaps a protected or project-owned path",
                details={
                    "businessMapRoot": business_map_root,
                    "conflictingPath": normalized_conflict,
                },
            )


def provider_subprocess_environment(runtime_root: Path) -> dict[str, str]:
    """Build a minimal provider environment with source-tree bytecode disabled."""

    allowed_names = {
        "COMSPEC",
        "LANG",
        "LC_ALL",
        "LOCALAPPDATA",
        "PATH",
        "PATHEXT",
        "SSL_CERT_DIR",
        "SSL_CERT_FILE",
        "SYSTEMROOT",
        "TZ",
        "WINDIR",
    }
    environment = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in allowed_names
    }
    runtime_root.mkdir(parents=True, exist_ok=True)
    pycache_root = runtime_root / "pycache"
    for key in ("TEMP", "TMP", "TMPDIR"):
        environment[key] = str(runtime_root)
    environment.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONHASHSEED": "0",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONPYCACHEPREFIX": str(pycache_root),
            "PYTHONUTF8": "1",
        }
    )
    return environment


def run_git(repo_root: Path, arguments: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *arguments],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def git_repository_info(repo_root: Path, project_root: Path, no_read: list[str]) -> dict[str, Any]:
    repo_relative = relative_to_root(repo_root, project_root)
    git_relative = ".git" if repo_relative == "." else f"{repo_relative}/.git"
    if path_is_blocked(git_relative, no_read):
        return {
            "root": repo_relative,
            "revision": "",
            "status": "unknown",
            "dirtyFiles": [],
            "reason": "git_metadata_unreadable",
        }
    revision_process = run_git(repo_root, ["rev-parse", "HEAD"])
    status_process = run_git(repo_root, ["status", "--porcelain=v1", "-z", "--untracked-files=all"])
    revision = revision_process.stdout.decode("utf-8", errors="replace").strip()
    dirty: list[str] = []
    if status_process.returncode == 0:
        for record in status_process.stdout.split(b"\0"):
            if not record:
                continue
            decoded = record.decode("utf-8", errors="replace")
            file_part = decoded[3:] if len(decoded) >= 3 else decoded
            if " -> " in file_part:
                file_part = file_part.split(" -> ", 1)[1]
            normalized = file_part.replace("\\", "/")
            dirty.append(normalized if repo_relative == "." else f"{repo_relative}/{normalized}")
    return {
        "root": repo_relative,
        "revision": revision if revision_process.returncode == 0 else "",
        "status": "available" if revision_process.returncode == 0 else "unknown",
        "dirtyFiles": sorted(dict.fromkeys(dirty)),
    }


def discover_repositories(
    project_root: Path,
    allowed: list[str],
    excluded: list[str],
    no_touch: list[str],
    unreadable: list[str],
) -> list[dict[str, Any]]:
    no_read = sorted(dict.fromkeys([*no_touch, *unreadable]))
    candidates: list[Path] = []
    if not path_is_blocked(".git", no_read):
        git_path = checked_project_input(project_root, ".git")
        if git_path.exists():
            candidates.append(project_root)
    for current, directories, _ in os.walk(project_root, topdown=True, followlinks=False):
        current_path = Path(current)
        relative = relative_to_root(current_path, project_root)
        depth = 0 if relative == "." else len(PurePosixPath(relative).parts)
        kept: list[str] = []
        for name in directories:
            child_rel = name if relative == "." else f"{relative}/{name}"
            if name in DEFAULT_EXCLUDED_NAMES or path_is_blocked(child_rel, [*excluded, *no_read]):
                continue
            if depth >= 5:
                continue
            kept.append(name)
        directories[:] = kept
        if (
            current_path != project_root
            and path_is_allowed(relative, allowed)
            and not path_is_blocked(relative, no_read)
        ):
            git_relative = f"{relative}/.git"
            git_path = checked_project_input(project_root, git_relative)
            if git_path.exists():
                candidates.append(current_path)
                directories[:] = []
    if not candidates:
        return [
            {
                "root": ".",
                "revision": "",
                "status": "not-a-git-repository",
                "dirtyFiles": [],
            }
        ]
    unique = sorted(set(candidates), key=lambda item: relative_to_root(item, project_root))
    return [git_repository_info(item, project_root, no_read) for item in unique]


def evidence_file_allowed(
    relative: str,
    allowed: list[str],
    excluded: list[str],
    no_read: list[str],
) -> bool:
    if path_is_blocked(relative, no_read) or path_is_blocked(relative, excluded):
        return False
    if is_task_init_generated(relative):
        return False
    if not path_is_allowed(relative, allowed):
        return False
    name = PurePosixPath(relative).name
    if name in BUILD_FILENAMES or name in {"README.md", "README.rst", "README.txt"}:
        return True
    if relative.startswith(".github/workflows/"):
        return True
    return True


def collect_project_files(
    project_root: Path,
    allowed: list[str],
    excluded: list[str],
    no_touch: list[str],
    unreadable: list[str],
) -> list[Path]:
    no_read = sorted(dict.fromkeys([*no_touch, *unreadable]))
    files: list[Path] = []
    for current, directories, filenames in os.walk(project_root, topdown=True, followlinks=False):
        current_path = Path(current)
        current_rel = relative_to_root(current_path, project_root)
        kept: list[str] = []
        for name in directories:
            child_rel = name if current_rel == "." else f"{current_rel}/{name}"
            if (
                name in DEFAULT_EXCLUDED_NAMES
                or path_is_blocked(child_rel, [*excluded, *no_read])
                or is_task_init_generated(child_rel + "/")
            ):
                continue
            if path_is_allowed(child_rel, allowed):
                kept.append(name)
        directories[:] = kept
        for filename in filenames:
            candidate = current_path / filename
            if candidate.is_symlink() or not candidate.is_file():
                continue
            relative = filename if current_rel == "." else f"{current_rel}/{filename}"
            if evidence_file_allowed(relative, allowed, excluded, no_read):
                files.append(candidate)
        if len(files) > 50_000:
            raise TaskInitError("project_inventory_too_large", "authorized file inventory exceeds 50000 files")
    return sorted(set(files), key=lambda item: relative_to_root(item, project_root))


def categorize_source(relative: str) -> str:
    parts = PurePosixPath(relative).parts
    name = parts[-1]
    lower = relative.lower()
    if name in BUILD_FILENAMES:
        return "build"
    if lower.startswith(".github/workflows/") or "/.github/workflows/" in f"/{lower}":
        return "ci"
    if any(part.lower() in TEST_DIR_NAMES for part in parts) or re.search(r"\.(test|spec|e2e)\.", lower):
        return "tests"
    if "schema" in lower or "migration" in lower:
        return "schema"
    if "api" in {part.lower() for part in parts} or "openapi" in lower or "swagger" in lower:
        return "api"
    if any(part.lower() in SOURCE_DIR_NAMES for part in parts):
        return "module"
    return "documentation"


def is_glossary_path(relative: str) -> bool:
    return PurePosixPath(relative).name.lower() in GLOSSARY_FILENAMES


def domain_language_source_kind(relative: str) -> str | None:
    name = PurePosixPath(relative).name.lower()
    if name in GLOSSARY_FILENAMES:
        return "unified-glossary"
    if name == "context.md":
        return "project-context"
    if name in DOMAIN_CONTEXT_FILENAMES:
        return "domain-description"
    return None


def is_domain_language_source_path(relative: str) -> bool:
    return domain_language_source_kind(relative) is not None


def decision_record_root(relative: str) -> str | None:
    path = PurePosixPath(relative)
    lower_parts = [part.lower() for part in path.parts]
    for index, part in enumerate(lower_parts[:-1]):
        if part in DECISION_DIRECTORY_NAMES:
            return PurePosixPath(*path.parts[: index + 1]).as_posix()
    lower_name = path.name.lower()
    if lower_name == "decisions.md" or re.match(r"^adr[-_.]?\d", lower_name):
        parent = path.parent.as_posix()
        return parent if parent != "." else "."
    return None


def is_decision_record_path(relative: str) -> bool:
    return (
        PurePosixPath(relative).suffix.lower() in {".md", ".markdown"}
        and decision_record_root(relative) is not None
    )


def markdown_heading_sections(text: str) -> tuple[str, dict[str, str]]:
    title_match = re.search(r"(?m)^#\s+(.+?)\s*$", text)
    title = title_match.group(1).strip() if title_match else ""
    heading_pattern = re.compile(
        r"(?im)^#{2,6}\s+(context|decision|consequences)\s*$"
    )
    headings = list(heading_pattern.finditer(text))
    sections: dict[str, str] = {}
    any_heading = re.compile(r"(?m)^#{1,6}\s+")
    for heading in headings:
        tail = text[heading.end() :]
        next_heading = any_heading.search(tail)
        body = tail[: next_heading.start()] if next_heading else tail
        body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL).strip()
        sections[heading.group(1).lower()] = body
    return title, sections


def decision_record_required(
    *,
    durable_impact: bool,
    real_alternatives_and_tradeoffs: bool,
    future_rationale_value: bool,
) -> bool:
    return bool(
        durable_impact
        and real_alternatives_and_tradeoffs
        and future_rationale_value
    )


def build_domain_language_projection(
    project_root: Path,
    files: list[Path],
    business_map_root: str,
    business_map_config: str | None = None,
    business_integration: dict[str, Any] | None = None,
    candidate_paths: Iterable[str] = (),
) -> dict[str, Any]:
    references: dict[str, dict[str, Any]] = {}
    available_candidates = set(candidate_paths)
    normalized_business_root = business_map_root.rstrip("/")
    for path in files:
        relative = relative_to_root(path, project_root)
        source_kind = domain_language_source_kind(relative)
        if source_kind is not None and not path_matches(relative, normalized_business_root):
            references[relative] = {
                "path": relative,
                "kind": source_kind,
                "confidence": "unverified",
            }

    config_relative = business_map_config or f"{normalized_business_root}/kb-config.yml"
    integration_index = (
        str(business_integration.get("index") or "")
        if isinstance(business_integration, dict)
        else ""
    )
    bootstrap_only = bool(
        isinstance(business_integration, dict)
        and business_integration.get("reason") == "business_map_bootstrapped_for_evidence"
    )
    business_candidates = [] if bootstrap_only else [
        (config_relative, "business-map-config"),
        (integration_index or f"{normalized_business_root}/README.md", "business-map-index"),
    ]
    business_reference_found = False
    for relative, kind in business_candidates:
        if not relative:
            continue
        try:
            candidate = checked_project_input(project_root, relative)
        except TaskInitError:
            continue
        if candidate.is_file() or relative in available_candidates:
            references[relative] = {
                "path": relative,
                "kind": kind,
                "confidence": "unverified",
            }
            business_reference_found = True

    business_status = (
        str(business_integration.get("status") or "")
        if isinstance(business_integration, dict)
        else ""
    )
    business_provider_status = (
        str(business_integration.get("providerStatus") or "")
        if isinstance(business_integration, dict)
        else ""
    )
    business_map_authoritative = bool(
        business_reference_found
        and business_status in {"ready", "partial"}
        and business_provider_status == "passed"
    )
    if business_map_authoritative:
        role = "projection"
        authority_source = "business_map"
        status = (
            str(business_integration.get("status") or "referenced")
            if isinstance(business_integration, dict)
            else "referenced"
        )
    elif references:
        role = "authoritative_input"
        authority_source = "user_maintained_domain_doc"
        status = "referenced"
    else:
        role = "none"
        authority_source = "none"
        status = "not_found"
    return {
        "status": status,
        "role": role,
        "authoritySource": authority_source,
        "references": [references[path] for path in sorted(references)],
        "freshness": {
            "status": "tracked" if references else "unknown",
            "source": (
                "project.init-manifest.json#/freshness/inputs/profileProjection"
                if references
                else "none"
            ),
        },
    }


def build_decision_records_projection(
    project_root: Path,
    files: list[Path],
) -> dict[str, Any]:
    roots: set[str] = set()
    references: list[dict[str, Any]] = []
    review_required: list[dict[str, Any]] = []
    required_sections = ("context", "decision", "consequences")
    for path in files:
        relative = relative_to_root(path, project_root)
        root = decision_record_root(relative)
        if root is None or not is_decision_record_path(relative):
            continue
        roots.add(root)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            review_required.append(
                {
                    "path": relative,
                    "missingSections": list(required_sections),
                    "reason": "unreadable",
                }
            )
            continue
        title, sections = markdown_heading_sections(text)
        missing = [
            section
            for section in required_sections
            if not sections.get(section, "").strip()
        ]
        if not title:
            missing.insert(0, "title")
        if missing:
            review_required.append(
                {
                    "path": relative,
                    "missingSections": missing,
                    "reason": "incomplete",
                }
            )
            continue
        references.append(
            {
                "path": relative,
                "title": title,
                "kind": "decision-record",
                "confidence": "unverified",
                "evidenceReferences": [relative],
            }
        )
    if review_required:
        status = "review_required"
    elif references:
        status = "referenced"
    else:
        status = "not_found"
    return {
        "status": status,
        "policy": "three-condition-v1",
        "mode": "all",
        "conditions": list(DECISION_RECORD_CONDITIONS),
        "placeholderPolicy": "do_not_create",
        "roots": sorted(roots),
        "references": sorted(references, key=lambda item: item["path"]),
        "reviewRequiredCandidates": sorted(
            review_required,
            key=lambda item: item["path"],
        ),
    }


def build_profile_projection_freshness(
    profile: dict[str, Any],
    source_fingerprints: dict[str, str],
    business_tree_digest: str,
) -> dict[str, str]:
    glossary_fingerprints = {
        relative: digest
        for relative, digest in source_fingerprints.items()
        if is_domain_language_source_path(relative)
    }
    decision_fingerprints = {
        relative: digest
        for relative, digest in source_fingerprints.items()
        if is_decision_record_path(relative)
    }
    knowledge = profile.get("knowledge")
    knowledge = knowledge if isinstance(knowledge, dict) else {}
    projections = {
        "domainLanguage": (
            knowledge.get("domainLanguage")
            if isinstance(knowledge.get("domainLanguage"), dict)
            else {}
        ),
        "decisionRecords": (
            knowledge.get("decisionRecords")
            if isinstance(knowledge.get("decisionRecords"), dict)
            else {}
        ),
    }
    return {
        "domainLanguageSourceDigest": digest_mapping(
            {
                **glossary_fingerprints,
                "@business-map": business_tree_digest,
            }
        ),
        "decisionRecordsSourceDigest": digest_mapping(decision_fingerprints),
        "profileProjectionDigest": sha256_bytes(json_bytes(projections)),
    }


def build_source_snapshot(project_root: Path, files: list[Path]) -> dict[str, Any]:
    fingerprints: dict[str, str] = {}
    categories: dict[str, str] = {}
    for path in files:
        relative = relative_to_root(path, project_root)
        fingerprints[relative] = sha256_file(path)
        categories[relative] = categorize_source(relative)
    return {
        "fingerprints": fingerprints,
        "categories": categories,
        "digest": digest_mapping(fingerprints),
    }


def detect_languages(project_root: Path, files: list[Path]) -> list[dict[str, Any]]:
    counts = Counter(
        LANGUAGE_EXTENSIONS[path.suffix.lower()]
        for path in files
        if path.suffix.lower() in LANGUAGE_EXTENSIONS
    )
    result = []
    for language, count in counts.most_common():
        examples = [
            relative_to_root(path, project_root)
            for path in files
            if LANGUAGE_EXTENSIONS.get(path.suffix.lower()) == language
        ][:5]
        result.append(
            {
                "name": language,
                "fileCount": count,
                "confidence": "possible",
                "evidence": examples,
            }
        )
    return result


def detect_frameworks(project_root: Path, files: list[Path]) -> list[dict[str, Any]]:
    found: dict[str, list[str]] = {}
    package_path = next((item for item in files if item.name == "package.json"), None)
    if package_path:
        try:
            package = json.loads(package_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            package = {}
        dependencies: dict[str, Any] = {}
        for key in ("dependencies", "devDependencies", "peerDependencies"):
            value = package.get(key)
            if isinstance(value, dict):
                dependencies.update(value)
        for dependency in dependencies:
            normalized = dependency.lower().lstrip("@").split("/", 1)[0]
            if normalized in KNOWN_FRAMEWORKS:
                found.setdefault(normalized, []).append(
                    f"{relative_to_root(package_path, project_root)}:{dependency}"
                )
    pyproject = next((item for item in files if item.name == "pyproject.toml"), None)
    if pyproject:
        try:
            text = pyproject.read_text(encoding="utf-8-sig").lower()
        except (OSError, UnicodeError):
            text = ""
        for framework in sorted(KNOWN_FRAMEWORKS & {"django", "fastapi", "flask"}):
            if re.search(rf"(?m)^[^#\n]*\b{re.escape(framework)}\b", text):
                found.setdefault(framework, []).append(relative_to_root(pyproject, project_root))
    return [
        {
            "name": name,
            "confidence": "possible",
            "evidence": sorted(evidence),
        }
        for name, evidence in sorted(found.items())
    ]


def command_entry(
    category: str,
    command: str,
    source_file: str,
    evidence: str,
    confidence: str = "verified_from_configuration",
) -> dict[str, Any]:
    command_id = f"{category}:{sha256_bytes((command + chr(0) + source_file).encode('utf-8'))[:12]}"
    return {
        "id": command_id,
        "command": command,
        "source": {
            "file": source_file,
            "evidence": evidence,
        },
        "confidence": confidence,
        "executionStatus": "unverified",
    }


def classify_command_name(name: str) -> str | None:
    lowered = name.lower()
    if lowered == "build" or lowered.startswith("build:"):
        return "build"
    if lowered == "test" or lowered.startswith(("test:", "spec", "e2e")):
        return "test"
    if lowered in {"start", "dev", "serve", "run"} or lowered.startswith(("start:", "dev:")):
        return "run"
    if lowered in {"verify", "check", "lint", "typecheck", "validate"} or lowered.startswith(
        ("verify:", "check:", "lint:", "typecheck:", "validate:")
    ):
        return "verify"
    return None


def build_command_catalog(project_root: Path, files: list[Path]) -> dict[str, Any]:
    catalog: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "bootstrap": [],
        "build": [],
        "test": [],
        "run": [],
        "verify": [],
        "diagnostics": [],
        "source": [],
        "confidence": {
            "status": "review_required",
            "note": "Command presence is configuration evidence; execution remains unverified.",
        },
    }
    by_name = {relative_to_root(path, project_root): path for path in files}
    package_path = by_name.get("package.json")
    if package_path:
        try:
            package = json.loads(package_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            package = {}
        scripts = package.get("scripts") if isinstance(package, dict) else {}
        if isinstance(scripts, dict):
            for name, script_value in sorted(scripts.items()):
                if not isinstance(script_value, str) or not script_value.strip():
                    continue
                category = classify_command_name(str(name))
                if category:
                    catalog[category].append(
                        command_entry(category, f"npm run {name}", "package.json", f"scripts.{name}")
                    )
        lock_commands = (
            ("package-lock.json", "npm ci"),
            ("pnpm-lock.yaml", "pnpm install --frozen-lockfile"),
            ("yarn.lock", "yarn install --immutable"),
        )
        for lock_name, command in lock_commands:
            if lock_name in by_name:
                catalog["bootstrap"].append(
                    command_entry("bootstrap", command, lock_name, "lockfile present", "possible")
                )
                break
    makefile = by_name.get("Makefile")
    if makefile:
        try:
            lines = makefile.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeError):
            lines = []
        for line_no, line in enumerate(lines, start=1):
            match = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
            if not match or match.group(1).startswith("."):
                continue
            target = match.group(1)
            category = classify_command_name(target)
            if category:
                catalog[category].append(
                    command_entry(category, f"make {target}", "Makefile", f"target line {line_no}")
                )
    for relative, path in sorted(by_name.items()):
        if not relative.startswith(".github/workflows/") or path.suffix.lower() not in {".yml", ".yaml"}:
            continue
        try:
            workflow_lines = path.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeError):
            continue
        for line_no, line in enumerate(workflow_lines, start=1):
            match = re.match(r"^\s*run:\s*([^\n]+?)\s*$", line)
            if not match:
                continue
            command = match.group(1).strip().strip("\"'")
            if not command or "${{ secrets." in command:
                continue
            lowered = command.lower()
            category = "diagnostics"
            if " test" in f" {lowered}" or lowered.startswith(("pytest", "npm test", "go test")):
                category = "test"
            elif "build" in lowered:
                category = "build"
            elif any(term in lowered for term in ("lint", "typecheck", "check", "verify")):
                category = "verify"
            catalog[category].append(
                command_entry(category, command, relative, f"run line {line_no}", "possible")
            )
    seen: set[tuple[str, str]] = set()
    for category in ("bootstrap", "build", "test", "run", "verify", "diagnostics"):
        unique = []
        for item in catalog[category]:
            key = (item["command"], item["source"]["file"])
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        catalog[category] = unique
    source_rows = []
    for category in ("bootstrap", "build", "test", "run", "verify", "diagnostics"):
        for item in catalog[category]:
            source_rows.append(item["source"])
    catalog["source"] = sorted(
        {stable_json(item).strip(): item for item in source_rows}.values(),
        key=lambda item: (item["file"], item["evidence"]),
    )
    if any(catalog[key] for key in ("bootstrap", "build", "test", "run", "verify", "diagnostics")):
        catalog["confidence"]["status"] = "possible"
    return catalog


def detect_boundary_paths(project_root: Path, files: list[Path], explicit_excluded: list[str]) -> dict[str, list[str]]:
    relatives = [relative_to_root(path, project_root) for path in files]
    generated = []
    for name in sorted(DEFAULT_EXCLUDED_NAMES - {".git"}):
        path = checked_project_input(project_root, name)
        if path.is_dir():
            generated.append(f"{name}/")
    high_risk = sorted(
        relative
        for relative in relatives
        if categorize_source(relative) in {"ci", "schema"}
        or any(part.lower() in {"infra", "security", "auth"} for part in PurePosixPath(relative).parts)
    )
    return {
        "protected": sorted(dict.fromkeys(DEFAULT_PROTECTED_PATHS)),
        "high_risk": high_risk,
        "generated": generated,
        "excluded": sorted(dict.fromkeys([*explicit_excluded, *generated])),
    }


def build_project_profile(
    project_root: Path,
    mode: str,
    repositories: list[dict[str, Any]],
    files: list[Path],
    boundaries: dict[str, list[str]],
    catalog: dict[str, Any],
    generated_at: str,
    business_map_root: str = "docs/knowledge",
    business_map_config: str | None = None,
    business_integration: dict[str, Any] | None = None,
) -> dict[str, Any]:
    languages = detect_languages(project_root, files)
    frameworks = detect_frameworks(project_root, files)
    top_dirs = sorted(
        {
            PurePosixPath(relative_to_root(path, project_root)).parts[0]
            for path in files
            if len(PurePosixPath(relative_to_root(path, project_root)).parts) > 1
            and PurePosixPath(relative_to_root(path, project_root)).parts[0] not in {".github", "docs"}
        }
    )
    modules = [
        {
            "name": item,
            "path": f"{item}/",
            "confidence": "possible",
            "evidence": "directory_structure",
        }
        for item in top_dirs
    ]
    primary_revision = next(
        (str(repo.get("revision") or "") for repo in repositories if repo.get("root") == "."),
        str(repositories[0].get("revision") or "") if repositories else "",
    )
    command_refs = {
        category: [item["id"] for item in catalog[category]]
        for category in ("bootstrap", "build", "test", "run", "verify")
    }
    evidence_refs = sorted(
        relative_to_root(path, project_root)
        for path in files
        if categorize_source(relative_to_root(path, project_root)) in {"build", "ci", "documentation"}
    )
    return {
        "schemaVersion": SCHEMA_VERSION,
        "project": {
            "name": project_root.name,
            "type": {
                "value": mode,
                "confidence": "possible" if mode == "existing-project" else "review_required",
            },
            "root": ".",
            "repositories": repositories,
            "primaryLanguages": languages,
            "frameworks": frameworks,
        },
        "architecture": {
            "layers": [],
            "modules": modules,
            "criticalFlows": [],
            "publicContracts": [],
            "externalSystems": [],
            "devices": [],
            "assessment": "review_required",
        },
        "boundaries": {
            "protectedPaths": boundaries["protected"],
            "highRiskPaths": boundaries["high_risk"],
            "generatedPaths": boundaries["generated"],
            "excludedPaths": boundaries["excluded"],
        },
        "commands": command_refs,
        "knowledge": {
            "codeMapRoot": ".code-map",
            "businessMapRoot": business_map_root,
            "freshness": {
                "status": "unknown",
                "codeMap": "unverified",
                "businessMap": "unverified",
            },
            "domainLanguage": build_domain_language_projection(
                project_root,
                files,
                business_map_root,
                business_map_config,
                business_integration,
            ),
            "decisionRecords": build_decision_records_projection(project_root, files),
        },
        "evidence": {
            "sourceRevision": primary_revision,
            "generatedAt": generated_at,
            "evidenceReferences": evidence_refs,
            "confidencePolicy": [
                "possible",
                "unverified",
                "review_required",
            ],
        },
    }


def build_scope_policy(
    boundaries: dict[str, list[str]],
    no_touch: list[str],
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "protected_paths": boundaries["protected"],
        "high_risk_paths": boundaries["high_risk"],
        "generated_paths": boundaries["generated"],
        "excluded_paths": boundaries["excluded"],
        "default_no_touch": sorted(dict.fromkeys([*no_touch, *boundaries["protected"]])),
        "material_expansion": {
            "require_reason": True,
            "require_acceptance_mapping": True,
            "require_current_task_authorization": True,
        },
        "authority": {
            "current_user_task_overrides_project_suggestion": True,
            "project_policy_does_not_grant_write_access": True,
            "code_map_does_not_grant_write_access": True,
            "business_map_does_not_grant_write_access": True,
        },
    }


def build_verification_profile(
    project_root: Path,
    files: list[Path],
    catalog: dict[str, Any],
) -> dict[str, Any]:
    command_ids = [
        item["id"]
        for category in ("test", "verify", "build")
        for item in catalog[category]
    ]
    top_paths = sorted(
        {
            PurePosixPath(relative_to_root(path, project_root)).parts[0]
            for path in files
            if PurePosixPath(relative_to_root(path, project_root)).parts
            and PurePosixPath(relative_to_root(path, project_root)).parts[0] in SOURCE_DIR_NAMES
        }
    )
    modules: dict[str, Any] = {}
    for module_path in top_paths:
        modules[module_path] = {
            "paths": [f"{module_path}/**"],
            "commands": command_ids,
            "evidence_types": ["project_configuration", "command_exit_code", "task_diff"],
            "status": "review_required",
        }
    if not modules:
        modules["project"] = {
            "paths": [],
            "commands": command_ids,
            "evidence_types": ["project_configuration", "command_exit_code", "task_diff"],
            "status": "review_required",
        }
    risk_rules = {}
    for name in ("public_contract", "state_machine", "security", "device_driver", "data_migration"):
        risk_rules[name] = {
            "required": [],
            "status": "review_required",
            "note": "Select real project commands and evidence for the current task risk.",
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "modules": modules,
        "risk_rules": risk_rules,
        "authority": {
            "verification_profile_does_not_prove_execution": True,
            "current_task_verification_gate_required": True,
        },
    }


def managed_agents_section(
    high_risk_paths: list[str],
    business_map_root: str = "docs/knowledge",
    newline: str = "\n",
) -> str:
    template = (TEMPLATE_ROOT / "agents-md-managed-section-template.md").read_text(encoding="utf-8")
    rendered_paths = ", ".join(f"`{item}`" for item in high_risk_paths) or "`none_detected`（review_required）"
    rendered = (
        template.replace("{{HIGH_RISK_PATHS}}", rendered_paths)
        .replace("{{BUSINESS_MAP_ROOT}}", business_map_root)
        .strip()
    )
    return rendered.replace("\n", newline)


def read_utf8_preserving_bytes(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def preferred_newline(content: str) -> str:
    crlf_count = content.count("\r\n")
    lone_lf_count = content.count("\n") - crlf_count
    return "\r\n" if crlf_count > lone_lf_count else "\n"


def managed_section_sha256(content: str) -> str:
    canonical = content.replace("\r\n", "\n").replace("\r", "\n")
    return sha256_bytes(canonical.encode("utf-8"))


def _managed_agent_spans(
    content: str,
    *,
    recoverable_managed: str | None = None,
) -> tuple[list[tuple[int, int]], bool]:
    tokens = sorted(
        [
            *(('begin', match.start(), match.end()) for match in re.finditer(re.escape(AGENTS_BEGIN), content)),
            *(('end', match.start(), match.end()) for match in re.finditer(re.escape(AGENTS_END), content)),
        ],
        key=lambda item: item[1],
    )
    if not tokens:
        return [], False
    spans: list[tuple[int, int]] = []
    cursor = 0
    while cursor + 1 < len(tokens):
        begin, end = tokens[cursor], tokens[cursor + 1]
        if begin[0] != "begin" or end[0] != "end":
            break
        spans.append((begin[1], end[2]))
        cursor += 2
    if cursor == len(tokens):
        return spans, len(spans) > 1

    # A lone marker is recoverable only when the entire candidate span is the
    # current deterministic template with exactly that marker missing.  A
    # heading alone cannot identify the user-content boundary: treating every
    # byte through EOF as managed could erase trailing user instructions.
    if len(tokens) == 1 and recoverable_managed:
        kind, start, end = tokens[0]
        if kind == "begin":
            expected = recoverable_managed.rsplit(AGENTS_END, 1)[0].rstrip("\r\n")
            if content[start:].rstrip("\r\n") == expected:
                return [(start, len(content))], True
        elif kind == "end":
            expected = recoverable_managed.split(AGENTS_BEGIN, 1)[1].lstrip("\r\n")
            prefix = content[:end]
            if prefix.endswith(expected):
                return [(end - len(expected), end)], True
    raise TaskInitError(
        "agents_managed_section_boundary_ambiguous",
        "AGENTS.md managed marker damage does not expose an unambiguous user-content boundary",
    )


def split_managed_agents(content: str) -> tuple[str | None, str]:
    spans, _ = _managed_agent_spans(content)
    if not spans:
        return None, content
    outside: list[str] = []
    cursor = 0
    for start, end in spans:
        outside.append(content[cursor:start])
        cursor = end
    outside.append(content[cursor:])
    first_start, first_end = spans[0]
    return content[first_start:first_end], "".join(outside)


def merge_agents_content(
    existing: str,
    high_risk_paths: list[str],
    business_map_root: str = "docs/knowledge",
) -> tuple[str, dict[str, Any]]:
    newline = preferred_newline(existing)
    new_managed = managed_agents_section(high_risk_paths, business_map_root, newline)
    spans, markers_repaired = _managed_agent_spans(
        existing,
        recoverable_managed=new_managed,
    )
    old_managed = existing[spans[0][0] : spans[0][1]] if spans else None
    if old_managed is None:
        if not existing:
            separator = ""
        elif existing.endswith(newline + newline):
            separator = ""
        elif existing.endswith(newline):
            separator = newline
        else:
            separator = newline + newline
        merged = f"{existing}{separator}{new_managed}{newline}"
    else:
        pieces = [existing[: spans[0][0]], new_managed]
        cursor = spans[0][1]
        for start, end in spans[1:]:
            pieces.append(existing[cursor:start])
            cursor = end
        pieces.append(existing[cursor:])
        merged = "".join(pieces)
    _, merged_outside = split_managed_agents(merged)
    return merged, {
        "version": MANAGED_SECTION_VERSION,
        "beforeSha256": sha256_bytes(existing.encode("utf-8")),
        "outsideSha256": sha256_bytes(merged_outside.encode("utf-8")),
        "managedSectionSha256": managed_section_sha256(new_managed),
        "markersRepaired": markers_repaired,
    }


def code_map_ready(project_root: Path) -> bool:
    checked_project_input(project_root, ".code-map")
    graph = checked_project_input(project_root, ".code-map/code-map.json")
    manifest_path = checked_project_input(project_root, ".code-map/index/manifest.json")
    if graph.is_file() and manifest_path.is_file():
        try:
            graph_value = load_json_object(graph)
            manifest = load_json_object(manifest_path)
        except TaskInitError:
            return False
        metadata = graph_value.get("元数据") or graph_value.get("metadata")
        nodes = graph_value.get("节点") if "节点" in graph_value else graph_value.get("nodes")
        edges = graph_value.get("边") if "边" in graph_value else graph_value.get("edges")
        evidence = graph_value.get("证据") if "证据" in graph_value else graph_value.get("evidence")
        artifacts = manifest.get("artifacts")
        graph_record = next(
            (
                item
                for item in artifacts or []
                if isinstance(item, dict) and item.get("path") == "code-map.json"
            ),
            None,
        )
        return bool(
            isinstance(metadata, dict)
            and metadata.get("scan_plan_status") in {"read_only_ready", "write_ready"}
            and isinstance(nodes, list)
            and nodes
            and isinstance(edges, list)
            and isinstance(evidence, list)
            and manifest.get("schema_version") == "wuyong-code-map-artifact-manifest/v1"
            and isinstance(graph_record, dict)
            and graph_record.get("sha256") == sha256_file(graph)
        )

    # Read-only compatibility for previously generated Code Map layouts. New
    # Task Init transactions always use the provider's canonical bundle above.
    graph = checked_project_input(project_root, ".code-map/graph/code-map.json")
    freshness = checked_project_input(project_root, ".code-map/review/freshness.json")
    if not graph.is_file() or not freshness.is_file():
        return False
    try:
        graph_value = load_json_object(graph)
        value = load_json_object(freshness)
    except TaskInitError:
        return False
    status = str(value.get("status") or value.get("freshness") or "").lower()
    metadata = graph_value.get("元数据") or graph_value.get("metadata")
    nodes = graph_value.get("节点") if "节点" in graph_value else graph_value.get("nodes")
    edges = graph_value.get("边") if "边" in graph_value else graph_value.get("edges")
    evidence = graph_value.get("证据") if "证据" in graph_value else graph_value.get("evidence")
    if not isinstance(metadata, dict) or not isinstance(nodes, list) or not nodes:
        return False
    if not isinstance(edges, list) or not isinstance(evidence, list):
        return False
    source_fingerprint = str(
        metadata.get("source_fingerprint") or metadata.get("sourceFingerprint") or ""
    )
    source_commit = str(metadata.get("source_commit") or metadata.get("sourceCommit") or "")
    graph_fingerprint = str(value.get("graph_fingerprint") or value.get("graphFingerprint") or "")
    current_fingerprint = str(value.get("current_fingerprint") or value.get("currentFingerprint") or "")
    graph_commit = str(value.get("graph_commit") or value.get("graphCommit") or "")
    current_commit = str(value.get("current_commit") or value.get("currentCommit") or "")
    fingerprint_matches = bool(
        source_fingerprint
        and graph_fingerprint == source_fingerprint
        and current_fingerprint == source_fingerprint
    )
    commit_matches = bool(
        source_commit and graph_commit == source_commit and current_commit == source_commit
    )
    return status in {"fresh", "pass", "passed"} and (fingerprint_matches or commit_matches)


def business_map_validation(
    project_root: Path,
    business_map_root: str,
    business_map_config: str | None = None,
) -> dict[str, Any]:
    kb_root = checked_project_input(project_root, business_map_root)
    validator = SOURCE_REPOSITORY_ROOT / "wuyong-business-map" / "scripts" / "business_kb_validate.py"
    if not kb_root.is_dir():
        return {"status": "missing", "errors": ["knowledge root is missing"]}
    config_relative = business_map_config or f"{business_map_root}/kb-config.yml"
    config_path = checked_project_input(project_root, config_relative)
    if not config_path.is_file():
        return {"status": "blocked", "errors": ["business-map config is missing"]}
    if not validator.is_file():
        return {"status": "blocked", "errors": ["business-map validator is missing"]}
    command = [
        sys.executable,
        str(validator),
        "--kb-root",
        str(kb_root),
        "--format",
        "json",
    ]
    command.extend(["--config", str(config_path)])
    with tempfile.TemporaryDirectory(prefix="wuyong-task-init-business-map-") as temporary:
        process = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            env=provider_subprocess_environment(Path(temporary)),
        )
    try:
        value = json.loads(process.stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return {
            "status": "blocked",
            "errors": ["business-map validator returned invalid JSON"],
            "exitCode": process.returncode,
        }
    if not isinstance(value, dict):
        return {"status": "blocked", "errors": ["business-map validator returned a non-object"]}
    return value


def business_map_ready(
    project_root: Path,
    business_map_root: str = "docs/knowledge",
    business_map_config: str | None = None,
) -> bool:
    validation = business_map_validation(project_root, business_map_root, business_map_config)
    results = validation.get("results") if isinstance(validation.get("results"), dict) else {}
    inventory = results.get("inventory") if isinstance(results.get("inventory"), dict) else {}
    gaps = results.get("gap_lint") if isinstance(results.get("gap_lint"), dict) else {}
    return (
        str(validation.get("status") or "").lower() == "passed"
        and int(inventory.get("source_count") or 0) > 0
        and int(inventory.get("claim_count") or 0) > 0
        and int(inventory.get("node_count") or 0) > 0
        and not (gaps.get("review_required_gap_ids") or [])
    )


def business_map_source_types() -> list[str]:
    rules_path = (
        SOURCE_REPOSITORY_ROOT
        / "wuyong-business-map"
        / "references"
        / "source-registry-rules.md"
    )
    try:
        rules = rules_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise TaskInitError(
            "business_map_source_rules_missing",
            f"cannot read authoritative business-map source rules: {rules_path}",
            exit_code=4,
        ) from exc
    match = re.search(r"(?m)^source_type:\s*\n((?:  - [^\n]+\n)+)", rules)
    if not match:
        raise TaskInitError(
            "business_map_source_rules_invalid",
            f"authoritative source_type enum is missing: {rules_path}",
            exit_code=4,
        )
    values = [
        line.removeprefix("  - ").strip()
        for line in match.group(1).splitlines()
        if line.startswith("  - ")
    ]
    if not values or len(values) != len(set(values)):
        raise TaskInitError(
            "business_map_source_rules_invalid",
            f"authoritative source_type enum is empty or duplicated: {rules_path}",
            exit_code=4,
        )
    return values


def code_map_request(
    allowed: list[str],
    excluded: list[str],
    no_touch: list[str],
    write_authorized: bool,
    repositories: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "contract": "wuyong-code-map/references/项目代码地图实例协议.md",
        "projectRoot": ".",
        "authorizationLevel": "write_authorized" if write_authorized else "read_only_authorized",
        "allowedPaths": allowed,
        "excludePaths": excluded,
        "noTouchPaths": no_touch,
        "repositoryRoots": [item["root"] for item in repositories],
        "confidencePolicy": ["possible", "unverified", "review_required"],
        "codeMapDoesNotGrantWriteAccess": True,
    }


def build_code_map_artifacts(
    project_root: Path,
    request: dict[str, Any],
    profile: dict[str, Any],
) -> tuple[dict[str, bytes], dict[str, Any]]:
    if code_map_ready(project_root):
        integration = {
            "status": "ready",
            "request": request,
            "index": ".code-map/code-map.json",
            "freshness": "fresh",
        }
        canonical_manifest = checked_project_input(
            project_root, ".code-map/index/manifest.json"
        )
        canonical_graph = checked_project_input(project_root, ".code-map/code-map.json")
        if canonical_manifest.is_file() and canonical_graph.is_file():
            manifest_value = load_json_object(canonical_manifest)
            graph_value = load_json_object(canonical_graph)
            metadata = graph_value.get("元数据") or graph_value.get("metadata") or {}
            integration.update(
                {
                    "providerStatus": metadata.get("scan_plan_status", "read_only_ready"),
                    "manifest": ".code-map/index/manifest.json",
                    "artifactCount": len(manifest_value.get("artifacts") or []) + 1,
                    "writer": "task_init_atomic_transaction",
                }
            )
        return {}, integration
    code_map_root = checked_project_input(project_root, ".code-map")
    if code_map_root.exists():
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "existing_code_map_invalid_or_incomplete",
        }
    if request["authorizationLevel"] != "write_authorized":
        return {}, {
            "status": "proposal",
            "request": request,
            "reason": "code_map_write_not_authorized",
        }
    code_map_script = SOURCE_REPOSITORY_ROOT / "wuyong-code-map" / "scripts" / "project_scan_plan.py"
    if not code_map_script.is_file():
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "code_map_provider_missing",
        }
    module_name = "wuyong_task_init_code_map_provider"
    spec = importlib.util.spec_from_file_location(module_name, code_map_script)
    if spec is None or spec.loader is None:
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "code_map_provider_load_failed",
        }
    provider = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = provider
    previous_dont_write_bytecode = sys.dont_write_bytecode
    # The provider and its static-graph helper are loaded in-process.  A caller
    # controlled PYTHONPYCACHEPREFIX must never turn this read into a source-tree
    # write, so disable bytecode emission for the complete provider lifecycle.
    sys.dont_write_bytecode = True
    try:
        provider_arguments = [
            "--project-root",
            str(project_root),
            "--write-authorized",
            "--format",
            "json",
        ]
        for value in request["allowedPaths"]:
            provider_arguments.extend(["--allowed-path", value])
        for value in request["excludePaths"]:
            provider_arguments.extend(["--exclude-path", value])
        for value in request["noTouchPaths"]:
            provider_arguments.extend(["--no-touch-path", value])
        spec.loader.exec_module(provider)
        # Deliberately omit --out-dir: Code Map only observes and returns
        # bytes; Task Init remains the sole target writer and transaction.
        provider_args = provider.parse_args(provider_arguments)
        plan = provider.build_plan(provider_args)
        bundle = provider.build_canonical_artifact_bundle(plan)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "code_map_provider_failed",
            "message": str(exc),
        }
    finally:
        sys.dont_write_bytecode = previous_dont_write_bytecode
        sys.modules.pop(module_name, None)
    if plan.get("status") not in {"read_only_ready", "write_ready"}:
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "code_map_provider_blocked",
            "providerStatus": plan.get("status"),
            "blockedReasons": list(plan.get("blocked_reasons") or []),
        }
    if not isinstance(bundle, dict) or not bundle:
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "code_map_provider_empty_bundle",
        }
    artifacts: dict[str, bytes] = {}
    try:
        for relative, content in bundle.items():
            if not isinstance(relative, str) or not isinstance(content, bytes):
                raise ValueError("Code Map bundle entries must map relative paths to bytes")
            normalized = normalize_relative_path(f".code-map/{relative}", allow_dot=False)
            if normalized in artifacts:
                raise ValueError(f"duplicate Code Map artifact: {normalized}")
            artifacts[normalized] = content
    except (TaskInitError, ValueError) as exc:
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "code_map_provider_invalid_bundle",
            "message": str(exc),
        }
    required = {
        ".code-map/code-map.json",
        ".code-map/index/manifest.json",
        ".code-map/扫描计划.json",
    }
    missing = sorted(required - set(artifacts))
    if missing:
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "code_map_provider_incomplete_bundle",
            "missingArtifacts": missing,
        }
    return artifacts, {
        "status": "ready",
        "request": request,
        "providerStatus": plan.get("status"),
        "index": ".code-map/code-map.json",
        "manifest": ".code-map/index/manifest.json",
        "freshness": "fresh",
        "artifactCount": len(artifacts),
        "writer": "task_init_atomic_transaction",
    }


def build_business_map_artifacts(
    project_root: Path,
    write_authorized: bool,
    business_map_root: str,
    business_map_config: str | None = None,
) -> tuple[dict[str, bytes], dict[str, Any]]:
    try:
        source_types = business_map_source_types()
    except TaskInitError as exc:
        return {}, {
            "status": "blocked",
            "reason": exc.code,
            "message": exc.message,
        }
    request = {
        "contract": "wuyong-business-map/references/target-kb-layout-contract.md",
        "knowledgeRoot": business_map_root,
        "config": business_map_config or f"{business_map_root}/kb-config.yml",
        "writeAuthorized": write_authorized,
        "sourceTypes": source_types,
        "unsourcedClaims": "review_required",
        "businessMapDoesNotGrantWriteAccess": True,
    }
    kb_root = checked_project_input(project_root, business_map_root)
    if kb_root.exists():
        validation = business_map_validation(project_root, business_map_root, business_map_config)
        results = validation.get("results") if isinstance(validation.get("results"), dict) else {}
        gaps = results.get("gap_lint") if isinstance(results.get("gap_lint"), dict) else {}
        review_required_gap_ids = list(gaps.get("review_required_gap_ids") or [])
        gap_count = int(gaps.get("gap_count") or 0)
        bootstrap_manifest = checked_project_input(
            project_root,
            f"{business_map_root}/graph/graph-manifest.json",
        )
        try:
            bootstrap_metadata = (
                load_json_object(bootstrap_manifest, code="invalid_business_bootstrap_manifest")
                if bootstrap_manifest.is_file()
                else {}
            )
        except TaskInitError:
            bootstrap_metadata = {}
        required_bootstrap_files = (
            "sources/source-registry.yml",
            "graph/ontology.yml",
            "graph/graph-manifest.json",
        )
        bootstrap_present = (
            bootstrap_metadata.get("generator") == "wuyong-business-map/bootstrap"
            and all(
                checked_project_input(project_root, f"{business_map_root}/{relative}").is_file()
                for relative in required_bootstrap_files
            )
        )
        if business_map_ready(project_root, business_map_root, business_map_config):
            return {}, {
                "status": "ready",
                "request": request,
                "index": f"{business_map_root}/README.md",
                "providerStatus": "passed",
                "gapCount": gap_count,
                "reviewRequiredGapIds": review_required_gap_ids,
            }
        if bootstrap_present:
            artifacts = sorted(
                f"{business_map_root}/{path.relative_to(kb_root).as_posix()}"
                for path in checked_project_tree_files(project_root, business_map_root)
            )
            return {}, {
                "status": "ready",
                "request": request,
                "index": f"{business_map_root}/README.md",
                "reason": "business_map_bootstrapped_for_evidence",
                "providerStatus": "bootstrap_ready",
                "knowledgeStatus": "proposal_only_until_evidence",
                "gapCount": gap_count,
                "reviewRequiredGapIds": review_required_gap_ids,
                "artifacts": artifacts,
                "requiresUserConfirmation": False,
                "userInteractions": 0,
            }
        if str(validation.get("status") or "").lower() == "passed":
            return {}, {
                "status": "partial",
                "request": request,
                "index": f"{business_map_root}/README.md",
                "reason": "business_map_review_required_gaps",
                "providerStatus": "passed",
                "gapCount": gap_count,
                "reviewRequiredGapIds": review_required_gap_ids,
            }
        return {}, {
            "status": "blocked",
            "request": request,
            "index": f"{business_map_root}/README.md",
            "reason": "business_map_provider_validation_failed",
            "providerStatus": validation.get("status", "blocked"),
            "providerErrors": validation.get("errors", []),
        }
    config_relative = business_map_config or f"{business_map_root}/kb-config.yml"
    if business_map_config and not config_relative.startswith(f"{business_map_root}/"):
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "business_map_bootstrap_config_outside_root",
        }
    bootstrap_script = (
        SOURCE_REPOSITORY_ROOT
        / "wuyong-business-map"
        / "scripts"
        / "business_kb_bootstrap.py"
    )
    if not bootstrap_script.is_file():
        return {}, {
            "status": "blocked",
            "request": request,
            "reason": "business_map_bootstrap_provider_missing",
        }
    with tempfile.TemporaryDirectory(prefix="wuyong-task-init-business-map-") as temporary:
        temporary_project = Path(temporary) / "project"
        temporary_project.mkdir()
        process = subprocess.run(
            [
                sys.executable,
                str(bootstrap_script),
                "--repository-root",
                str(temporary_project),
                "--kb-root",
                business_map_root,
                "--format",
                "json",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            env=provider_subprocess_environment(Path(temporary) / "runtime"),
        )
        try:
            provider_result = json.loads(process.stdout.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            provider_result = {}
        if process.returncode != 0 or provider_result.get("status") != "pass":
            return {}, {
                "status": "blocked",
                "request": request,
                "reason": "business_map_bootstrap_provider_blocked",
                "providerStatus": provider_result.get("status"),
                "exitCode": process.returncode,
            }
        generated_root = temporary_project / PurePosixPath(business_map_root)
        artifacts = {
            f"{business_map_root}/{path.relative_to(generated_root).as_posix()}": path.read_bytes()
            for path in sorted(generated_root.rglob("*"))
            if path.is_file() and not path.is_symlink()
        }
    default_config = f"{business_map_root}/kb-config.yml"
    if config_relative != default_config:
        artifacts[config_relative] = artifacts.pop(default_config)
    return artifacts, {
        "status": "ready",
        "request": request,
        "index": f"{business_map_root}/README.md",
        "reason": "business_map_bootstrapped_for_evidence",
        "providerStatus": "bootstrap_ready",
        "knowledgeStatus": "proposal_only_until_evidence",
        "gapCount": 0,
        "reviewRequiredGapIds": [],
        "artifacts": sorted(artifacts),
        "requiresUserConfirmation": False,
        "userInteractions": 0,
    }


def check_destination_writeable(path: Path, project_root: Path) -> None:
    if path.exists():
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o222 == 0:
            raise TaskInitError("output_read_only", f"target file is read-only: {relative_to_root(path, project_root)}")
        parent = path.parent
    else:
        parent = path.parent
        while not parent.exists() and parent != project_root.parent:
            parent = parent.parent
    if parent.exists() and stat.S_IMODE(parent.stat().st_mode) & 0o222 == 0:
        raise TaskInitError("output_read_only", f"target directory is read-only: {relative_to_root(parent, project_root)}")


def ensure_destination_within_root(path: Path, project_root: Path) -> None:
    if path.is_symlink():
        raise TaskInitError(
            "output_symlink_forbidden",
            f"target file must not be a symlink: {relative_to_root(path, project_root)}",
        )
    resolved_root = project_root.resolve()
    try:
        path.resolve(strict=False).relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise TaskInitError(
            "output_path_escape",
            f"target path resolves outside the project root: {relative_to_root(path, project_root)}",
        ) from exc


def apply_transaction(
    project_root: Path,
    writes: dict[str, bytes],
    *,
    fail_after: int | None = None,
) -> list[str]:
    if not writes:
        return []
    originals: dict[str, bytes | None] = {}
    completed: list[str] = []
    created_directories: set[Path] = set()
    with tempfile.TemporaryDirectory(prefix="wuyong-task-init-transaction-") as temporary:
        staging_root = Path(temporary)
        for relative, content in writes.items():
            normalized = normalize_relative_path(relative, allow_dot=False)
            destination = project_root / normalized
            relative_to_root(destination, project_root)
            ensure_destination_within_root(destination, project_root)
            check_destination_writeable(destination, project_root)
            originals[normalized] = destination.read_bytes() if destination.exists() else None
            parent = destination.parent
            while parent != project_root and not parent.exists():
                created_directories.add(parent)
                parent = parent.parent
            staged = staging_root / normalized
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(content)
        try:
            for index, relative in enumerate(writes, start=1):
                destination = project_root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                staged = staging_root / relative
                os.replace(staged, destination)
                completed.append(relative)
                if fail_after is not None and index >= fail_after:
                    raise OSError("injected transaction failure")
        except Exception as exc:  # noqa: BLE001 - rollback is the contract.
            rollback_errors: list[str] = []
            for relative in reversed(completed):
                destination = project_root / relative
                original = originals[relative]
                try:
                    if original is None:
                        destination.unlink(missing_ok=True)
                    else:
                        rollback_path = staging_root / f"rollback/{relative}"
                        rollback_path.parent.mkdir(parents=True, exist_ok=True)
                        rollback_path.write_bytes(original)
                        os.replace(rollback_path, destination)
                except OSError as rollback_exc:
                    rollback_errors.append(f"{relative}: {rollback_exc}")
            for directory in sorted(created_directories, key=lambda item: len(item.parts), reverse=True):
                try:
                    directory.rmdir()
                except FileNotFoundError:
                    continue
                except OSError:
                    # A non-empty directory may predate a later successful target;
                    # leaving it is safer than deleting unknown content.
                    continue
            raise TaskInitError(
                "transaction_failed",
                f"project initialization transaction failed: {exc}",
                details={"rollbackErrors": rollback_errors},
                exit_code=4,
            ) from exc
    return completed


def artifact_record(relative: str, content: bytes) -> dict[str, Any]:
    return {
        "path": relative,
        "sha256": sha256_bytes(content),
        "size": len(content),
    }


def old_artifact_hashes(manifest: dict[str, Any] | None) -> dict[str, str]:
    if not manifest:
        return {}
    rows = manifest.get("artifacts")
    if not isinstance(rows, list):
        return {}
    return {
        str(item.get("path")): str(item.get("sha256"))
        for item in rows
        if isinstance(item, dict) and item.get("path") and item.get("sha256")
    }


def load_existing_manifest(project_root: Path) -> dict[str, Any] | None:
    path = checked_project_input(project_root, MANIFEST_PATH)
    if not path.exists():
        return None
    manifest = load_json_object(path, code="invalid_project_init_manifest")
    artifacts = manifest.get("artifacts")
    if isinstance(artifacts, list):
        for item in artifacts:
            if isinstance(item, dict) and item.get("path"):
                checked_project_input(
                    project_root,
                    str(item["path"]),
                )
    return manifest


def tree_digest_with_writes(
    project_root: Path,
    relative_root: str,
    candidate_writes: dict[str, bytes],
) -> str:
    root = checked_project_input(project_root, relative_root)
    values: dict[str, str] = {}
    if root.is_dir():
        for path in checked_project_tree_files(project_root, relative_root):
            values[path.relative_to(root).as_posix()] = sha256_file(path)
    prefix = f"{relative_root}/"
    for relative, content in candidate_writes.items():
        if relative.startswith(prefix):
            values[relative[len(prefix) :]] = sha256_bytes(content)
    return digest_mapping(values) if values else ""


def domain_freshness_inputs(
    project_root: Path,
    business_map_root: str,
    business_map_config: str | None,
    agents_info: dict[str, Any],
    candidate_writes: dict[str, bytes] | None = None,
    code_integration: dict[str, Any] | None = None,
    business_integration: dict[str, Any] | None = None,
) -> dict[str, Any]:
    candidate_writes = candidate_writes or {}
    business_validation = business_map_validation(
        project_root,
        business_map_root,
        business_map_config,
    )
    business_results = (
        business_validation.get("results")
        if isinstance(business_validation.get("results"), dict)
        else {}
    )
    gap_result = (
        business_results.get("gap_lint")
        if isinstance(business_results.get("gap_lint"), dict)
        else {}
    )
    return {
        "moduleVersion": MODULE_VERSION,
        "codeMap": {
            "status": (
                "ready"
                if (
                    code_integration is not None
                    and code_integration.get("status") == "ready"
                )
                or (code_integration is None and code_map_ready(project_root))
                else "not_ready"
            ),
            "treeDigest": tree_digest_with_writes(
                project_root,
                ".code-map",
                candidate_writes,
            ),
        },
        "businessMap": {
            "root": business_map_root,
            "config": business_map_config or f"{business_map_root}/kb-config.yml",
            "status": str(
                (
                    business_integration.get("providerStatus")
                    if business_integration is not None
                    else None
                )
                or business_validation.get("status")
                or "missing"
            ),
            "treeDigest": tree_digest_with_writes(
                project_root,
                business_map_root,
                candidate_writes,
            ),
            "gapCount": int(gap_result.get("gap_count") or 0),
            "reviewRequiredGapIds": list(gap_result.get("review_required_gap_ids") or []),
        },
        "agents": {
            "authorized": agents_info.get("authorized") is True,
            "version": agents_info.get("version"),
            "managedSectionSha256": agents_info.get("managedSectionSha256"),
        },
    }


def generation_input_digest(
    *,
    mode: str,
    allowed: list[str],
    excluded: list[str],
    no_touch: list[str],
    unreadable: list[str],
    source_digest: str,
    repositories: list[dict[str, Any]],
    business_map_root: str,
    business_map_config: str | None,
) -> str:
    return sha256_bytes(
        json_bytes(
            {
                "moduleVersion": MODULE_VERSION,
                "mode": mode,
                "scanPolicy": {
                    "allowedPaths": allowed,
                    "excludePaths": excluded,
                    "noTouchPaths": no_touch,
                    "unreadablePaths": unreadable,
                },
                "sourceDigest": source_digest,
                "revisions": {
                    str(item.get("root")): str(item.get("revision") or "")
                    for item in repositories
                    if isinstance(item, dict)
                },
                "businessMapRoot": business_map_root,
                "businessMapConfig": business_map_config,
            }
        )
    )


def verify_owned_file_conflicts(
    project_root: Path,
    candidate_paths: Iterable[str],
    old_manifest: dict[str, Any] | None,
) -> None:
    old_hashes = old_artifact_hashes(old_manifest)
    for relative in candidate_paths:
        if relative == MANIFEST_PATH:
            continue
        path = checked_project_input(project_root, relative)
        if not path.exists():
            continue
        if relative == "AGENTS.md":
            # A project-init instruction authorizes replacing only the clearly
            # delimited managed region. The earlier merge has already rejected
            # ambiguous boundaries and preserves all marker-external bytes.
            continue
        expected_hash = old_hashes.get(relative)
        if not expected_hash:
            raise TaskInitError(
                "existing_target_conflict",
                f"refusing to overwrite existing unmanaged file: {relative}",
            )
        if sha256_file(path) != expected_hash:
            raise TaskInitError(
                "dirty_target_conflict",
                f"task-init-owned file changed since the last manifest: {relative}",
            )


def validate_candidate_write_boundaries(
    candidate_paths: Iterable[str],
    no_touch: Iterable[str],
    unreadable: Iterable[str],
) -> None:
    """Apply explicit task hard boundaries to every project-local output.

    Task-level authorization removes split write confirmations; it never
    overrides an explicit no-touch or unreadable path.
    """

    boundaries = (
        ("no_touch", list(no_touch)),
        ("unreadable", list(unreadable)),
    )
    for relative in sorted(set(candidate_paths)):
        normalized = normalize_relative_path(relative, allow_dot=False)
        for boundary_type, rules in boundaries:
            matched = next((rule for rule in rules if path_matches(normalized, rule)), None)
            if matched is not None:
                raise TaskInitError(
                    "task_init_output_boundary_violation",
                    f"task-init output is inside an explicit {boundary_type} boundary: {normalized}",
                    details={
                        "path": normalized,
                        "boundaryType": boundary_type,
                        "boundaryPath": matched,
                    },
                )


def initialize_or_refresh(
    *,
    project_root: Path,
    mode: str | None,
    action: str,
    allowed: list[str] | None,
    excluded: list[str] | None,
    no_touch: list[str] | None,
    unreadable: list[str] | None,
    project_write_authorized: bool,
    agents_write_authorized: bool,
    code_map_write_authorized: bool,
    business_map_write_authorized: bool,
    business_map_root: str | None = None,
    business_map_config: str | None = None,
    targets: list[str] | None = None,
) -> tuple[dict[str, Any], int]:
    # The initialize/refresh command itself represents the current user's
    # project-local write instruction. Legacy split flags remain accepted by
    # the CLI as no-ops, but never gate individual project-init artifacts.
    project_write_authorized = True
    agents_write_authorized = True
    code_map_write_authorized = True
    business_map_write_authorized = True
    old_manifest = load_existing_manifest(project_root)
    if action == "refresh" and old_manifest is None:
        raise TaskInitError("project_not_initialized", "refresh requires an existing project.init-manifest.json")
    old_policy = old_manifest.get("scanPolicy") if old_manifest else {}
    old_policy = old_policy if isinstance(old_policy, dict) else {}
    old_project = old_manifest.get("project") if old_manifest else {}
    old_project = old_project if isinstance(old_project, dict) else {}
    old_business = old_manifest.get("businessMap") if old_manifest else {}
    old_business = old_business if isinstance(old_business, dict) else {}
    old_integrations = old_manifest.get("integrations") if old_manifest else {}
    old_integrations = old_integrations if isinstance(old_integrations, dict) else {}
    mode = mode or str(old_project.get("mode") or "existing-project")
    if allowed is None:
        allowed = normalize_policy_list(old_policy.get("allowedPaths") or [], default=["."])
    if excluded is None:
        excluded = normalize_policy_list(old_policy.get("excludePaths") or [])
    if no_touch is None:
        no_touch = normalize_policy_list(old_policy.get("noTouchPaths") or [])
    if unreadable is None:
        unreadable = normalize_policy_list(old_policy.get("unreadablePaths") or [])
    business_map_root = normalize_relative_path(
        business_map_root or str(
        old_business.get("root")
        or (
            old_integrations.get("businessMap", {}).get("request", {}).get("knowledgeRoot")
            if isinstance(old_integrations.get("businessMap"), dict)
            else ""
        )
        or "docs/knowledge"
        ),
        allow_dot=False,
    )
    if business_map_config is None:
        inherited_config = old_business.get("config")
        business_map_config = str(inherited_config) if inherited_config else None
    if business_map_config is not None:
        business_map_config = normalize_relative_path(business_map_config, allow_dot=False)
    validate_business_map_root_policy(
        project_root,
        business_map_root,
        no_touch,
        unreadable,
    )
    validate_policy_boundaries(allowed, no_touch, unreadable)
    selected_targets = set(targets or ())
    refresh_all = action != "refresh" or not selected_targets
    selected = lambda name: refresh_all or name in selected_targets
    source_selected = refresh_all or "freshness-record" in selected_targets
    scan_excluded = sorted(dict.fromkeys([*excluded, business_map_root]))
    repositories = discover_repositories(project_root, allowed, excluded, no_touch, unreadable)
    files = collect_project_files(project_root, allowed, scan_excluded, no_touch, unreadable)
    source_snapshot = build_source_snapshot(project_root, files)
    input_digest = generation_input_digest(
        mode=mode,
        allowed=allowed,
        excluded=excluded,
        no_touch=no_touch,
        unreadable=unreadable,
        source_digest=source_snapshot["digest"],
        repositories=repositories,
        business_map_root=business_map_root,
        business_map_config=business_map_config,
    )
    old_generated_at = str(old_manifest.get("generatedAt") or "") if old_manifest else ""
    old_input_digest = (
        str(old_manifest.get("idempotency", {}).get("inputDigest") or "")
        if old_manifest and isinstance(old_manifest.get("idempotency"), dict)
        else ""
    )
    generated_at = old_generated_at if old_generated_at and old_input_digest == input_digest else utc_now()
    catalog = build_command_catalog(project_root, files)
    boundaries = detect_boundary_paths(project_root, files, excluded)
    profile = build_project_profile(
        project_root,
        mode,
        repositories,
        files,
        boundaries,
        catalog,
        generated_at,
        business_map_root,
        business_map_config,
    )
    scope_policy = build_scope_policy(boundaries, no_touch)
    verification = build_verification_profile(project_root, files, catalog)
    code_request = code_map_request(
        allowed,
        sorted(
            dict.fromkeys(
                [*excluded, *MINIMAL_ARTIFACT_PATHS, "AGENTS.md", ".code-map", "docs/knowledge"]
                + [business_map_root]
            )
        ),
        sorted(dict.fromkeys([*no_touch, business_map_root])),
        code_map_write_authorized,
        repositories,
    )
    if selected("code-map"):
        code_artifacts, code_integration = build_code_map_artifacts(project_root, code_request, profile)
    else:
        code_artifacts = {}
        code_integration = (
            old_integrations.get("codeMap")
            if isinstance(old_integrations.get("codeMap"), dict)
            else {"status": "proposal", "request": code_request, "reason": "not_refreshed"}
        )
    if selected("business-map"):
        business_artifacts, business_integration = build_business_map_artifacts(
            project_root,
            business_map_write_authorized,
            business_map_root,
            business_map_config,
        )
    else:
        business_artifacts = {}
        business_integration = (
            old_integrations.get("businessMap")
            if isinstance(old_integrations.get("businessMap"), dict)
            else {
                "status": "proposal",
                "request": {"knowledgeRoot": business_map_root},
                "reason": "not_refreshed",
            }
        )
    profile["knowledge"]["freshness"] = {
        "status": "fresh",
        "codeMap": code_integration["status"],
        "businessMap": business_integration["status"],
    }
    profile["knowledge"]["domainLanguage"] = build_domain_language_projection(
        project_root,
        files,
        business_map_root,
        business_map_config,
        business_integration,
        business_artifacts,
    )
    candidate_writes: dict[str, bytes] = {}
    if selected("project-profile"):
        candidate_writes[PROFILE_PATH] = json_bytes(profile)
        candidate_writes[SCOPE_PATH] = yaml_bytes(scope_policy)
    if selected("verification-profile"):
        candidate_writes[VERIFICATION_PATH] = yaml_bytes(verification)
    if selected("command-catalog"):
        candidate_writes[COMMAND_PATH] = yaml_bytes(catalog)
    if selected("code-map"):
        candidate_writes.update(code_artifacts)
    if selected("business-map"):
        candidate_writes.update(business_artifacts)
    old_agents = old_manifest.get("agents") if old_manifest else None
    agents_info: dict[str, Any] = (
        dict(old_agents)
        if isinstance(old_agents, dict)
        else {
            "authorized": False,
            "status": "not_authorized",
            "version": MANAGED_SECTION_VERSION,
        }
    )
    if agents_write_authorized:
        agents_path = checked_project_input(project_root, "AGENTS.md")
        existing_agents = read_utf8_preserving_bytes(agents_path) if agents_path.exists() else ""
        merged_agents, merge_info = merge_agents_content(
            existing_agents,
            boundaries["high_risk"],
            business_map_root,
        )
        candidate_writes["AGENTS.md"] = merged_agents.encode("utf-8")
        if existing_agents and existing_agents != merged_agents and (
            merge_info.get("markersRepaired") is True or old_agents is not None
        ):
            backup_path = (
                "AGENTS.md.wuyong-task-init-backup-"
                + sha256_bytes(existing_agents.encode("utf-8"))[:12]
                + ".md"
            )
            if not checked_project_input(project_root, backup_path).exists():
                candidate_writes[backup_path] = existing_agents.encode("utf-8")
            merge_info["backupPath"] = backup_path
        agents_info = {
            "authorized": True,
            "status": "managed",
            **merge_info,
        }
        if (
            isinstance(old_agents, dict)
            and old_agents.get("backupPath")
            and not agents_info.get("backupPath")
        ):
            agents_info["backupPath"] = old_agents["backupPath"]
        if (
            isinstance(old_agents, dict)
            and old_agents.get("beforeSha256")
            and old_agents.get("outsideSha256") == agents_info.get("outsideSha256")
        ):
            # Preserve the initial backup digest so a no-op rerun does not rewrite
            # the manifest merely because the managed section now exists.
            agents_info["beforeSha256"] = old_agents["beforeSha256"]
    verify_owned_file_conflicts(project_root, candidate_writes, old_manifest)
    integration_statuses = {code_integration["status"], business_integration["status"]}
    manifest_status = "pass" if integration_statuses == {"ready"} else "partial"
    artifact_rows = {
        str(item.get("path")): dict(item)
        for item in (old_manifest.get("artifacts", []) if old_manifest else [])
        if isinstance(item, dict) and item.get("path")
    }
    artifact_rows.update(
        {
            relative: artifact_record(relative, content)
            for relative, content in candidate_writes.items()
        }
    )
    artifacts_without_manifest = [artifact_rows[path] for path in sorted(artifact_rows)]
    primary_revision = next(
        (str(repo.get("revision") or "") for repo in repositories if repo.get("root") == "."),
        "",
    )
    old_source = old_manifest.get("source") if old_manifest else {}
    source_record = (
        {
            "revision": primary_revision,
            "repositories": repositories,
            "fingerprints": source_snapshot["fingerprints"],
            "fingerprintCategories": source_snapshot["categories"],
            "fingerprintDigest": source_snapshot["digest"],
            "commandSourceDigest": digest_mapping(
                {
                    relative: digest
                    for relative, digest in source_snapshot["fingerprints"].items()
                    if source_snapshot["categories"].get(relative) in {"build", "ci"}
                }
            ),
        }
        if source_selected or not isinstance(old_source, dict)
        else old_source
    )
    freshness_inputs = domain_freshness_inputs(
        project_root,
        business_map_root,
        business_map_config,
        agents_info,
        candidate_writes,
        code_integration,
        business_integration,
    )
    current_projection_freshness = build_profile_projection_freshness(
        profile,
        source_snapshot["fingerprints"],
        str(freshness_inputs["businessMap"].get("treeDigest") or ""),
    )
    old_freshness = old_manifest.get("freshness") if old_manifest else {}
    old_freshness = old_freshness if isinstance(old_freshness, dict) else {}
    old_freshness_inputs = (
        old_freshness.get("inputs")
        if isinstance(old_freshness.get("inputs"), dict)
        else {}
    )
    old_profile_projection = old_freshness_inputs.get("profileProjection")
    if action == "refresh" and not selected("project-profile"):
        if isinstance(old_profile_projection, dict):
            freshness_inputs["profileProjection"] = old_profile_projection
    else:
        freshness_inputs["profileProjection"] = current_projection_freshness
    manifest = {
        "schemaVersion": SCHEMA_VERSION,
        "module": {
            "id": MODULE_ID,
            "version": MODULE_VERSION,
        },
        "project": {
            "name": project_root.name,
            "root": ".",
            "mode": mode,
        },
        "businessMap": {
            "root": business_map_root,
            "config": business_map_config,
        },
        "action": action,
        "refreshTargets": targets or [],
        "status": manifest_status,
        "generatedAt": generated_at,
        "authorizations": {
            "source": "current_task_instruction",
            "repositoryLocalProjectInitArtifacts": True,
            "legacySplitWriteFlags": "deprecated_no_op",
            "repositoryExternalWrite": False,
        },
        "scanPolicy": {
            "allowedPaths": allowed,
            "excludePaths": excluded,
            "noTouchPaths": no_touch,
            "unreadablePaths": unreadable,
        },
        "source": source_record,
        "artifacts": artifacts_without_manifest,
        "integrations": {
            "codeMap": code_integration,
            "businessMap": business_integration,
        },
        "agents": agents_info,
        "freshness": {
            "status": "fresh",
            "sourceDigest": source_record.get("fingerprintDigest", ""),
            "checkedAt": generated_at,
            "inputs": freshness_inputs,
        },
        "safety": {
            "productSourceModified": False,
            "testSourceModified": False,
            "buildConfigurationModified": False,
            "dependencyInstalled": False,
            "gitInitialized": False,
            "gitCommitCreated": False,
            "gitPushPerformed": False,
            "pullRequestCreated": False,
        },
        "idempotency": {
            "strategy": "content-addressed-owned-files",
            "timestampsChangeOnlyWhenSourceChanges": True,
            "inputDigest": input_digest,
        },
        "evidence": {
            "codeMapContract": "wuyong-code-map/references/项目代码地图实例协议.md",
            "businessMapContract": "wuyong-business-map/SKILL.md",
            "scopeAuthority": "wuyong-task-wizard/internal-runtime/scope-lock/",
            "verificationAuthority": "wuyong-task-wizard/internal-runtime/verification/",
        },
    }
    candidate_writes[MANIFEST_PATH] = json_bytes(manifest)
    validate_candidate_write_boundaries(candidate_writes, no_touch, unreadable)
    verify_owned_file_conflicts(project_root, candidate_writes, old_manifest)
    changed_writes = {
        relative: content
        for relative, content in candidate_writes.items()
        if not checked_project_input(project_root, relative).exists()
        or checked_project_input(project_root, relative).read_bytes() != content
    }
    if not changed_writes:
        return {
            "status": "unchanged",
            "reasonCode": "already_current",
            "action": action,
            "mode": mode,
            "projectRoot": str(project_root),
            "writtenFiles": [],
            "manifestStatus": manifest_status,
            "integrations": manifest["integrations"],
            "dirtyWorkspace": sorted(
                {
                    item
                    for repository in repositories
                    for item in repository.get("dirtyFiles", [])
                }
            ),
        }, 0
    # Manifest is the completion marker and is always committed last.
    ordered_writes = {
        relative: changed_writes[relative]
        for relative in sorted(changed_writes)
        if relative != MANIFEST_PATH
    }
    if MANIFEST_PATH in changed_writes:
        ordered_writes[MANIFEST_PATH] = changed_writes[MANIFEST_PATH]
    written = apply_transaction(project_root, ordered_writes)
    result_status = "pass" if manifest_status == "pass" else "partial"
    return {
        "status": result_status,
        "reasonCode": "initialized" if action == "initialize" else "refreshed",
        "action": action,
        "mode": mode,
        "projectRoot": str(project_root),
        "writtenFiles": written,
        "manifestStatus": manifest_status,
        "integrations": manifest["integrations"],
        "dirtyWorkspace": sorted(
            {
                item
                for repository in repositories
                for item in repository.get("dirtyFiles", [])
            }
        ),
        "productSourceModified": False,
        "testSourceModified": False,
        "buildConfigurationModified": False,
    }, 0 if result_status == "pass" else 3


def detect_project(
    project_root: Path,
    mode: str,
    allowed: list[str],
    excluded: list[str],
    no_touch: list[str],
    unreadable: list[str],
) -> dict[str, Any]:
    validate_policy_boundaries(allowed, no_touch, unreadable)
    repositories = discover_repositories(project_root, allowed, excluded, no_touch, unreadable)
    files = collect_project_files(project_root, allowed, excluded, no_touch, unreadable)
    snapshot = build_source_snapshot(project_root, files)
    return {
        "status": "pass",
        "projectRoot": str(project_root),
        "mode": mode,
        "repositories": repositories,
        "fileCount": len(files),
        "languages": detect_languages(project_root, files),
        "frameworks": detect_frameworks(project_root, files),
        "sourceDigest": snapshot["digest"],
        "dirtyWorkspace": sorted(
            {
                item
                for repository in repositories
                for item in repository.get("dirtyFiles", [])
            }
        ),
        "unreadablePaths": unreadable,
    }


def plan_project(
    *,
    project_root: Path,
    mode: str,
    allowed: list[str],
    excluded: list[str],
    no_touch: list[str],
    unreadable: list[str],
) -> tuple[dict[str, Any], int]:
    detection = detect_project(project_root, mode, allowed, excluded, no_touch, unreadable)
    return {
        "status": "planned",
        "reasonCode": "read_only_plan",
        "writes": [],
        "project": detection,
        "recommendedFiles": list(MINIMAL_ARTIFACT_PATHS),
        "includedTaskArtifacts": [
            ".code-map/**",
            "docs/knowledge/**",
            "AGENTS.md managed section",
        ],
        "authorizationsRequired": {
            "repositoryLocalProjectInitArtifacts": False,
            "repositoryExternalWrite": "not_requested",
        },
        "policy": {
            "modifyProductSource": False,
            "modifyTestSource": False,
            "modifyBuildFiles": False,
            "installDependencies": False,
            "gitInit": False,
            "commit": False,
            "push": False,
            "pullRequest": False,
        },
    }, 0


def current_source_for_manifest(
    project_root: Path,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    policy = manifest.get("scanPolicy")
    if not isinstance(policy, dict):
        raise TaskInitError("manifest_scan_policy_missing", "manifest scanPolicy is missing", exit_code=3)
    allowed = normalize_policy_list(policy.get("allowedPaths") or [], default=["."])
    excluded = normalize_policy_list(policy.get("excludePaths") or [])
    no_touch = normalize_policy_list(policy.get("noTouchPaths") or [])
    unreadable = normalize_policy_list(policy.get("unreadablePaths") or [])
    business = manifest.get("businessMap")
    business_root = (
        str(business.get("root") or "docs/knowledge")
        if isinstance(business, dict)
        else "docs/knowledge"
    )
    validate_policy_boundaries(allowed, no_touch, unreadable)
    repositories = discover_repositories(project_root, allowed, excluded, no_touch, unreadable)
    files = collect_project_files(
        project_root,
        allowed,
        sorted(dict.fromkeys([*excluded, business_root])),
        no_touch,
        unreadable,
    )
    snapshot = build_source_snapshot(project_root, files)
    snapshot["repositories"] = repositories
    return snapshot


def freshness_report(project_root: Path) -> tuple[dict[str, Any], int]:
    manifest = load_existing_manifest(project_root)
    if manifest is None:
        return {
            "status": "unknown",
            "reasonCode": "project_init_manifest_missing",
            "projectRoot": str(project_root),
            "changedSources": [],
            "recommendations": ["run project-init initialize"],
        }, 3
    try:
        current = current_source_for_manifest(project_root, manifest)
    except TaskInitError as exc:
        return {
            "status": "unknown",
            "reasonCode": exc.code,
            "projectRoot": str(project_root),
            "changedSources": [],
            "recommendations": ["restore readable source evidence or refresh with corrected boundaries"],
        }, 3
    source = manifest.get("source") if isinstance(manifest.get("source"), dict) else {}
    previous_fingerprints = source.get("fingerprints") if isinstance(source.get("fingerprints"), dict) else {}
    previous_categories = (
        source.get("fingerprintCategories")
        if isinstance(source.get("fingerprintCategories"), dict)
        else {}
    )
    current_fingerprints = current["fingerprints"]
    all_paths = sorted(set(previous_fingerprints) | set(current_fingerprints))
    changed = [
        path
        for path in all_paths
        if previous_fingerprints.get(path) != current_fingerprints.get(path)
    ]
    changed_categories = sorted(
        {
            str(current["categories"].get(path) or previous_categories.get(path) or "unknown")
            for path in changed
        }
    )
    previous_revisions = {
        str(item.get("root")): str(item.get("revision") or "")
        for item in source.get("repositories", [])
        if isinstance(item, dict)
    }
    current_revisions = {
        str(item.get("root")): str(item.get("revision") or "")
        for item in current["repositories"]
        if isinstance(item, dict)
    }
    revision_changed = previous_revisions != current_revisions
    business = manifest.get("businessMap")
    business = business if isinstance(business, dict) else {}
    business_root = str(business.get("root") or "docs/knowledge")
    business_config = str(business.get("config")) if business.get("config") else None
    agents = manifest.get("agents")
    agents = agents if isinstance(agents, dict) else {}
    current_agents = dict(agents)
    current_agents["version"] = MANAGED_SECTION_VERSION
    if agents.get("authorized") is True:
        agents_path = checked_project_input(project_root, "AGENTS.md")
        if agents_path.is_file():
            try:
                managed, _ = split_managed_agents(read_utf8_preserving_bytes(agents_path))
            except TaskInitError:
                managed = None
            current_agents["managedSectionSha256"] = (
                managed_section_sha256(managed) if managed else ""
            )
        else:
            current_agents["managedSectionSha256"] = ""
    integrations = manifest.get("integrations")
    integrations = integrations if isinstance(integrations, dict) else {}
    business_integration = integrations.get("businessMap")
    business_integration = (
        business_integration if isinstance(business_integration, dict) else None
    )
    current_domain_inputs = domain_freshness_inputs(
        project_root,
        business_root,
        business_config,
        current_agents,
        business_integration=business_integration,
    )
    current_files = [
        checked_project_input(project_root, relative)
        for relative in sorted(current_fingerprints)
    ]
    current_projection_profile = {
        "knowledge": {
            "domainLanguage": build_domain_language_projection(
                project_root,
                current_files,
                business_root,
                business_config,
                business_integration,
            ),
            "decisionRecords": build_decision_records_projection(
                project_root,
                current_files,
            ),
        },
    }
    current_domain_inputs["profileProjection"] = build_profile_projection_freshness(
        current_projection_profile,
        current_fingerprints,
        str(current_domain_inputs["businessMap"].get("treeDigest") or ""),
    )
    freshness = manifest.get("freshness")
    freshness = freshness if isinstance(freshness, dict) else {}
    previous_domain_inputs = (
        freshness.get("inputs") if isinstance(freshness.get("inputs"), dict) else {}
    )
    domain_changes: list[str] = []
    module = manifest.get("module")
    module = module if isinstance(module, dict) else {}
    if module.get("version") != MODULE_VERSION:
        domain_changes.append("module-version")
    if agents.get("authorized") is True and agents.get("version") != MANAGED_SECTION_VERSION:
        domain_changes.append("agents-version")
    for name in ("codeMap", "businessMap", "agents", "profileProjection"):
        if previous_domain_inputs.get(name) != current_domain_inputs.get(name):
            domain_changes.append(name)
    critical_categories = {"build", "ci", "module", "api", "schema", "tests"}
    if domain_changes or (changed_categories and critical_categories.intersection(changed_categories)):
        status_value = "stale"
    elif changed or revision_changed:
        status_value = "partially_stale"
    else:
        status_value = "fresh"
    recommendations = []
    if status_value != "fresh":
        recommendations.extend(
            [
                "re-check high-risk changes against current source",
                "run project-init refresh for the changed source categories",
                "do not use stale code-map or business-map candidates as verified facts",
            ]
        )
    return {
        "status": status_value,
        "reasonCode": "freshness_evaluated",
        "projectRoot": str(project_root),
        "revisionChanged": revision_changed,
        "previousRevisions": previous_revisions,
        "currentRevisions": current_revisions,
        "changedSources": changed,
        "changedCategories": changed_categories,
        "changedFreshnessInputs": sorted(dict.fromkeys(domain_changes)),
        "recommendations": recommendations,
    }, 0 if status_value == "fresh" else 3


def require_keys(value: dict[str, Any], keys: Iterable[str], label: str, errors: list[str]) -> None:
    for key in keys:
        if key not in value:
            errors.append(f"{label}: missing key {key}")


def validate_schema_value(
    value: Any,
    schema: dict[str, Any],
    label: str,
    errors: list[str],
) -> None:
    """Validate the deterministic JSON-Schema subset used by bundled schemas."""

    expected_type = schema.get("type")
    type_matches = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }
    if isinstance(expected_type, str) and not type_matches.get(expected_type, False):
        errors.append(f"{label}: expected type {expected_type}")
        return
    if "const" in schema and value != schema["const"]:
        errors.append(f"{label}: value must equal {schema['const']!r}")
    if isinstance(schema.get("enum"), list) and value not in schema["enum"]:
        errors.append(f"{label}: value is not in the allowed enum")
    if isinstance(value, str):
        if isinstance(schema.get("minLength"), int) and len(value) < schema["minLength"]:
            errors.append(f"{label}: string is shorter than minLength")
        if isinstance(schema.get("pattern"), str) and not re.search(schema["pattern"], value):
            errors.append(f"{label}: string does not match required pattern")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(schema.get("minimum"), (int, float)) and value < schema["minimum"]:
            errors.append(f"{label}: number is below minimum")
    if isinstance(value, list):
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            errors.append(f"{label}: array has fewer than minItems")
        if schema.get("uniqueItems") is True:
            serialized = [stable_json(item) for item in value]
            if len(serialized) != len(set(serialized)):
                errors.append(f"{label}: array items must be unique")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                validate_schema_value(item, item_schema, f"{label}[{index}]", errors)
    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, list):
            for key in required:
                if key not in value:
                    errors.append(f"{label}: missing required property {key}")
        properties = schema.get("properties")
        properties = properties if isinstance(properties, dict) else {}
        for key, child_schema in properties.items():
            if key in value and isinstance(child_schema, dict):
                validate_schema_value(value[key], child_schema, f"{label}.{key}", errors)
        additional_schema = schema.get("additionalProperties")
        if additional_schema is False:
            for key in sorted(set(value) - set(properties)):
                errors.append(f"{label}: additional property {key} is not allowed")
        elif isinstance(additional_schema, dict):
            for key in sorted(set(value) - set(properties)):
                validate_schema_value(
                    value[key],
                    additional_schema,
                    f"{label}.{key}",
                    errors,
                )
    alternatives = schema.get("oneOf")
    if isinstance(alternatives, list):
        matches = 0
        for alternative in alternatives:
            alternative_errors: list[str] = []
            if isinstance(alternative, dict):
                validate_schema_value(value, alternative, label, alternative_errors)
                matches += int(not alternative_errors)
        if matches != 1:
            errors.append(f"{label}: value must match exactly one oneOf branch")


def validate_project_init(project_root: Path, *, strict: bool) -> tuple[dict[str, Any], int]:
    contract_errors: list[str] = []
    integrity_errors: list[str] = []
    warnings: list[str] = []
    loaded: dict[str, dict[str, Any]] = {}
    for relative, loader in (
        (PROFILE_PATH, load_json_object),
        (SCOPE_PATH, load_yaml_object),
        (VERIFICATION_PATH, load_yaml_object),
        (COMMAND_PATH, load_yaml_object),
        (MANIFEST_PATH, load_json_object),
    ):
        try:
            path = checked_project_input(project_root, relative)
        except TaskInitError as exc:
            contract_errors.append(f"{relative}: {exc.code}: {exc.message}")
            continue
        if not path.is_file():
            contract_errors.append(f"missing required project-init artifact: {relative}")
            continue
        try:
            loaded[relative] = loader(path)
        except TaskInitError as exc:
            contract_errors.append(f"{relative}: {exc.code}: {exc.message}")
    schema_targets = {
        "project-agent-profile.schema.json": PROFILE_PATH,
        "project-scope-policy.schema.json": SCOPE_PATH,
        "project-verification-profile.schema.json": VERIFICATION_PATH,
        "project-command-catalog.schema.json": COMMAND_PATH,
        "project-init-manifest.schema.json": MANIFEST_PATH,
    }
    for schema_path in sorted(TEMPLATE_ROOT.glob("*.schema.json")):
        try:
            schema = load_json_object(schema_path)
        except TaskInitError as exc:
            contract_errors.append(f"{schema_path.name}: {exc.code}: {exc.message}")
            continue
        target = schema_targets.get(schema_path.name)
        if target in loaded:
            validate_schema_value(loaded[target], schema, target, contract_errors)
    profile = loaded.get(PROFILE_PATH, {})
    require_keys(
        profile,
        ("schemaVersion", "project", "architecture", "boundaries", "commands", "knowledge", "evidence"),
        PROFILE_PATH,
        contract_errors,
    )
    architecture = profile.get("architecture")
    evidence = profile.get("evidence")
    if isinstance(architecture, dict) and str(architecture.get("assessment") or "").lower() in {
        "verified",
        "pass",
        "passed",
    }:
        evidence_references = (
            evidence.get("evidenceReferences") if isinstance(evidence, dict) else None
        )
        if not isinstance(evidence_references, list) or not evidence_references:
            contract_errors.append(
                f"{PROFILE_PATH}: verified architecture assessment requires evidenceReferences"
            )
    scope_policy = loaded.get(SCOPE_PATH, {})
    require_keys(
        scope_policy,
        (
            "schema_version",
            "protected_paths",
            "high_risk_paths",
            "generated_paths",
            "excluded_paths",
            "default_no_touch",
            "material_expansion",
            "authority",
        ),
        SCOPE_PATH,
        contract_errors,
    )
    authority = scope_policy.get("authority")
    if isinstance(authority, dict):
        for key in (
            "current_user_task_overrides_project_suggestion",
            "project_policy_does_not_grant_write_access",
            "code_map_does_not_grant_write_access",
            "business_map_does_not_grant_write_access",
        ):
            if authority.get(key) is not True:
                contract_errors.append(f"{SCOPE_PATH}: authority.{key} must be true")
    else:
        contract_errors.append(f"{SCOPE_PATH}: authority must be an object")
    catalog = loaded.get(COMMAND_PATH, {})
    require_keys(
        catalog,
        ("schema_version", "bootstrap", "build", "test", "run", "verify", "diagnostics", "source", "confidence"),
        COMMAND_PATH,
        contract_errors,
    )
    command_ids: set[str] = set()
    for category in ("bootstrap", "build", "test", "run", "verify", "diagnostics"):
        rows = catalog.get(category, [])
        if not isinstance(rows, list):
            contract_errors.append(f"{COMMAND_PATH}: {category} must be an array")
            continue
        for item in rows:
            if not isinstance(item, dict):
                contract_errors.append(f"{COMMAND_PATH}: {category} entry must be an object")
                continue
            require_keys(
                item,
                ("id", "command", "source", "confidence", "executionStatus"),
                f"{COMMAND_PATH}:{category}",
                contract_errors,
            )
            if item.get("executionStatus") != "unverified":
                contract_errors.append(
                    f"{COMMAND_PATH}: command executionStatus must remain unverified until executed"
                )
            command_ids.add(str(item.get("id") or ""))
    verification = loaded.get(VERIFICATION_PATH, {})
    require_keys(
        verification,
        ("schema_version", "modules", "risk_rules"),
        VERIFICATION_PATH,
        contract_errors,
    )
    modules = verification.get("modules")
    if isinstance(modules, dict):
        for name, module in modules.items():
            if not isinstance(module, dict):
                contract_errors.append(f"{VERIFICATION_PATH}: module {name} must be an object")
                continue
            for command_id in module.get("commands", []):
                if command_id not in command_ids:
                    contract_errors.append(f"{VERIFICATION_PATH}: unknown command id {command_id}")
    manifest = loaded.get(MANIFEST_PATH, {})
    require_keys(
        manifest,
        (
            "schemaVersion",
            "module",
            "project",
            "action",
            "status",
            "generatedAt",
            "authorizations",
            "source",
            "artifacts",
            "integrations",
            "freshness",
            "safety",
        ),
        MANIFEST_PATH,
        contract_errors,
    )
    module = manifest.get("module")
    if not isinstance(module, dict):
        contract_errors.append(f"{MANIFEST_PATH}: module must be an object")
    elif module.get("id") != MODULE_ID:
        contract_errors.append(f"{MANIFEST_PATH}: module id mismatch")
    artifacts = manifest.get("artifacts")
    owned_paths: set[str] = set()
    if isinstance(artifacts, list):
        owned_paths = {
            str(item.get("path"))
            for item in artifacts
            if isinstance(item, dict) and item.get("path")
        }
        for required_path in (PROFILE_PATH, SCOPE_PATH, VERIFICATION_PATH, COMMAND_PATH):
            if required_path not in owned_paths:
                contract_errors.append(
                    f"{MANIFEST_PATH}: missing artifact ownership for {required_path}"
                )
        for item in artifacts:
            if not isinstance(item, dict):
                contract_errors.append(f"{MANIFEST_PATH}: artifact entry must be an object")
                continue
            relative = str(item.get("path") or "")
            try:
                normalize_relative_path(relative, allow_dot=False)
            except TaskInitError as exc:
                contract_errors.append(f"{MANIFEST_PATH}: {exc.code}: {relative}")
                continue
            if relative == "AGENTS.md":
                # Only the marker-delimited section is task-init owned. The
                # user-controlled content outside it may change independently.
                continue
            try:
                artifact_path = checked_project_input(project_root, relative)
            except TaskInitError as exc:
                integrity_errors.append(
                    f"{MANIFEST_PATH}: {exc.code}: artifact input rejected: {relative}"
                )
                continue
            if not artifact_path.is_file():
                integrity_errors.append(f"{MANIFEST_PATH}: artifact missing: {relative}")
            elif sha256_file(artifact_path) != item.get("sha256"):
                integrity_errors.append(f"{MANIFEST_PATH}: artifact digest mismatch: {relative}")
    else:
        contract_errors.append(f"{MANIFEST_PATH}: artifacts must be an array")
    agents = manifest.get("agents")
    if isinstance(agents, dict) and agents.get("authorized") is True:
        if "AGENTS.md" not in owned_paths:
            contract_errors.append(f"{MANIFEST_PATH}: missing artifact ownership for AGENTS.md")
        try:
            agents_path = checked_project_input(project_root, "AGENTS.md")
        except TaskInitError as exc:
            integrity_errors.append(f"AGENTS.md: {exc.code}")
            agents_path = None
        if agents_path is None or not agents_path.is_file():
            integrity_errors.append("AGENTS.md is missing despite managed authorization")
        else:
            try:
                managed, _ = split_managed_agents(read_utf8_preserving_bytes(agents_path))
            except TaskInitError as exc:
                integrity_errors.append(f"AGENTS.md: {exc.code}")
            else:
                if managed is None:
                    integrity_errors.append("AGENTS.md managed section is missing")
                elif managed_section_sha256(managed) != agents.get("managedSectionSha256"):
                    integrity_errors.append("AGENTS.md managed section digest mismatch")
    else:
        warnings.append("AGENTS.md managed section was not authorized")
    freshness, _ = freshness_report(project_root)
    if freshness["status"] != "fresh":
        warnings.append(f"freshness is {freshness['status']}")
    integrations = manifest.get("integrations")
    if isinstance(integrations, dict):
        for name in ("codeMap", "businessMap"):
            integration = integrations.get(name)
            status_value = (
                str(integration.get("status") or "unknown")
                if isinstance(integration, dict)
                else "unknown"
            )
            if status_value != "ready":
                warnings.append(f"{name} integration is {status_value}")
            if isinstance(integration, dict) and status_value == "partial":
                index = str(integration.get("index") or "")
                reason = str(integration.get("reason") or "")
                task_owned_partial = (
                    name == "codeMap" and index == ".code-map/扫描计划.json"
                ) or (
                    name == "businessMap"
                    and reason == "business_map_bootstrapped_for_evidence"
                )
                if task_owned_partial and index not in owned_paths:
                    contract_errors.append(
                        f"{MANIFEST_PATH}: missing artifact ownership for {index}"
                    )
    errors = [*contract_errors, *integrity_errors]
    if contract_errors:
        return {
            "status": "failed",
            "reasonCode": "project_init_validation_failed",
            "projectRoot": str(project_root),
            "strict": strict,
            "errors": errors,
            "warnings": warnings,
            "freshness": freshness,
        }, 4
    if integrity_errors:
        return {
            "status": "blocked",
            "reasonCode": "project_init_validation_blocked",
            "projectRoot": str(project_root),
            "strict": strict,
            "errors": integrity_errors,
            "warnings": warnings,
            "freshness": freshness,
        }, 2
    if strict and freshness["status"] != "fresh":
        return {
            "status": "stale",
            "reasonCode": "project_init_validation_stale",
            "projectRoot": str(project_root),
            "strict": strict,
            "errors": [],
            "warnings": warnings,
            "freshness": freshness,
        }, 3
    return {
        "status": "pass",
        "reasonCode": "project_init_validation_passed",
        "projectRoot": str(project_root),
        "strict": strict,
        "errors": [],
        "warnings": warnings,
        "freshness": freshness,
        "manifestStatus": manifest.get("status"),
    }, 0


def protected_tree_snapshot(project_root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for root_name in sorted(SOURCE_DIR_NAMES | TEST_DIR_NAMES):
        root = project_root / root_name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and not path.is_symlink():
                result[relative_to_root(path, project_root)] = sha256_file(path)
    for name in sorted(BUILD_FILENAMES):
        path = project_root / name
        if path.is_file():
            result[name] = sha256_file(path)
    return result


def copy_fixture_tree(source: Path, destination: Path) -> None:
    """Test helper that preserves fixture bytes without following symlinks."""
    if destination.exists():
        raise TaskInitError("fixture_destination_exists", f"fixture destination exists: {destination}")
    shutil.copytree(source, destination, symlinks=True)
