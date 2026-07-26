#!/usr/bin/env python3
"""Read-only Test Evidence helper owned by wuyong-task-wizard."""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = "2.0"
DEFAULT_SCAN_LIMIT = 20_000
MAX_READ_BYTES = 1_000_000
SUPPORTED_LAYOUTS = (
    "test/",
    "tests/",
    "src/test/java/",
    "src/test/kotlin/",
    "*.spec.ts",
    "*.test.ts",
    "*.spec.js / *.test.js",
    "test_*.py / *_test.py",
    "*_test.go",
    "Rust inline #[test]/#[cfg(test)]",
    "CMake add_test targets",
    "*.Tests projects",
)
TRUSTED_VERIFICATION_SOURCES = {"host", "runtime-foundation", "verification-gate"}
TRUSTED_EVIDENCE_PREFIXES = (
    "artifact:",
    "codex_artifact/",
    "host-command-result:",
    "runtime-evidence:",
)
EXCLUDED_PARTS = {
    ".git",
    ".hg",
    ".svn",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    "vendor",
    "vendored",
    "dist",
    "build",
    "generated",
    "codex_artifact",
    "codex_context",
}
BEHAVIOR_EXTENSIONS = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".css",
    ".go",
    ".h",
    ".html",
    ".hpp",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".kts",
    ".py",
    ".rs",
    ".scss",
    ".sh",
    ".sql",
    ".ts",
    ".tsx",
    ".vue",
    ".ps1",
}
BEHAVIOR_DIRS = {
    "app",
    "backend",
    "client",
    "core",
    "electron",
    "frontend",
    "runtime",
    "server",
    "src",
}
DOC_EXTENSIONS = {
    ".adoc",
    ".gif",
    ".jpeg",
    ".jpg",
    ".md",
    ".png",
    ".rst",
    ".svg",
    ".txt",
    ".webp",
}
DOC_DIRS = {"codex_artifact", "codex_context", "docs", "output"}
NEEDS_CLASSIFICATION_NAMES = {
    "build.gradle",
    "build.gradle.kts",
    "cargo.lock",
    "docker-compose.yaml",
    "docker-compose.yml",
    "dockerfile",
    "go.mod",
    "go.sum",
    "package-lock.json",
    "package.json",
    "pnpm-lock.yaml",
    "pom.xml",
    "pyproject.toml",
    "uv.lock",
    "yarn.lock",
}
SENSITIVE_TERMS = {
    "admin",
    "auth",
    "authentication",
    "jwt",
    "migration",
    "migrations",
    "oauth",
    "parser",
    "parsing",
    "permission",
    "permissions",
    "rbac",
    "sanitizer",
    "security",
    "session",
    "token",
    "validation",
    "validator",
}
NEGATIVE_TERMS = {
    "denied",
    "failure",
    "forbidden",
    "invalid",
    "malformed",
    "negative",
    "reject",
    "rollback",
    "unauthorized",
}
RUST_TEST_RE = re.compile(
    r"#\s*\[\s*test\s*\]|#\s*\[\s*cfg\s*\(\s*test\s*\)\s*\]",
    flags=re.IGNORECASE,
)
CMAKE_ADD_TEST_RE = re.compile(r"\badd_test\s*\((.*?)\)", flags=re.IGNORECASE | re.DOTALL)
DOTNET_TEST_PROJECT_RE = re.compile(
    r"<IsTestProject>\s*true\s*</IsTestProject>|"
    r"Microsoft\.NET\.Test\.Sdk|"
    r"<ProjectCapability[^>]+Include=[\"']TestContainer[\"']",
    flags=re.IGNORECASE,
)
DOTNET_TEST_SOURCE_EXTENSIONS = {".cs", ".csx", ".fs", ".fsx", ".vb"}


class EvidenceError(Exception):
    """A deterministic input or boundary failure."""

    def __init__(self, reason: str, *, field: str | None = None, details: Any = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.field = field
        self.details = details


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def emit(payload: dict[str, Any], output_format: str) -> None:
    if output_format == "json":
        print(stable_json(payload), end="")
    else:
        print(payload.get("result") or payload.get("status") or "unknown")


def normalize_rel_path(value: str) -> str:
    raw = value.replace("\\", "/").strip()
    if not raw:
        raise EvidenceError("empty_path_not_allowed", field="path")
    if Path(raw).is_absolute():
        raise EvidenceError("absolute_path_not_allowed", field="path", details=value)
    while raw.startswith("./"):
        raw = raw[2:]
    parts = [part for part in raw.strip("/").split("/") if part and part != "."]
    if not parts or any(part == ".." for part in parts):
        raise EvidenceError("parent_path_segment_not_allowed", field="path", details=value)
    return "/".join(parts)


def validate_root(value: str) -> Path:
    root = Path(value).resolve(strict=False)
    if not root.exists():
        raise EvidenceError("implementation_root_missing", field="implementation_root", details=str(root))
    if not root.is_dir():
        raise EvidenceError("implementation_root_not_directory", field="implementation_root", details=str(root))
    return root


def resolve_inside(root: Path, relative: str, *, must_exist: bool = False) -> Path:
    normalized = normalize_rel_path(relative)
    candidate = (root / normalized).resolve(strict=False)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise EvidenceError("path_resolves_outside_implementation_root", field="path", details=normalized) from exc
    if must_exist and not candidate.is_file():
        raise EvidenceError("changed_file_not_found", field="path", details=normalized)
    return candidate


def parse_json_array(raw: str | None, field: str) -> list[Any]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise EvidenceError("invalid_json", field=field, details=str(exc)) from exc
    if not isinstance(value, list):
        raise EvidenceError("expected_json_array", field=field)
    return value


def parse_json_object(raw: str | None, field: str) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise EvidenceError("invalid_json", field=field, details=str(exc)) from exc
    if not isinstance(value, dict):
        raise EvidenceError("expected_json_object", field=field)
    return value


def normalize_test_reference_id(value: str) -> str:
    reference = value.strip()
    for prefix in ("dotnet-project:", "rust-inline:"):
        if reference.startswith(prefix):
            return f"{prefix}{normalize_rel_path(reference[len(prefix):])}"
    if reference.startswith("cmake-target:"):
        target = reference[len("cmake-target:"):].strip()
        if not target or any(character in target for character in "\r\n"):
            raise EvidenceError("invalid_cmake_target_reference", field="source_test_mapping_json")
        return f"cmake-target:{target}"
    return normalize_rel_path(reference)


def safe_read_text(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_READ_BYTES:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def relative_to(root: Path, path: Path) -> str:
    return path.resolve(strict=False).relative_to(root).as_posix()


def _walk_files(root: Path, scan_limit: int) -> tuple[list[Path], bool]:
    files: list[Path] = []
    truncated = False
    for current, directories, filenames in os.walk(root):
        directories[:] = [
            name
            for name in directories
            if name.lower() not in EXCLUDED_PARTS
        ]
        current_path = Path(current)
        for filename in filenames:
            path = current_path / filename
            try:
                resolved = path.resolve(strict=False)
                resolved.relative_to(root)
                relative = path.relative_to(root)
            except ValueError:
                continue
            if any(part.lower() in EXCLUDED_PARTS for part in relative.parts):
                continue
            files.append(path)
            if len(files) >= scan_limit:
                truncated = True
                return files, truncated
    return files, truncated


def is_under(relative: str, prefix: str) -> bool:
    lower = relative.lower()
    normalized_prefix = prefix.lower().rstrip("/")
    return lower == normalized_prefix or lower.startswith(f"{normalized_prefix}/")


def is_script_test(relative: str) -> bool:
    lower = relative.lower()
    return lower.endswith(
        (
            ".spec.cjs",
            ".spec.js",
            ".spec.jsx",
            ".spec.mjs",
            ".spec.ts",
            ".spec.tsx",
            ".test.cjs",
            ".test.js",
            ".test.jsx",
            ".test.mjs",
            ".test.ts",
            ".test.tsx",
        )
    )


def is_go_test(relative: str) -> bool:
    return relative.lower().endswith("_test.go")


def is_python_test(relative: str) -> bool:
    name = Path(relative).name.lower()
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def is_dotnet_test_project(relative: str) -> bool:
    path = Path(relative)
    if path.suffix.lower() != ".csproj":
        return False
    return path.stem.lower().endswith(".tests") or any(
        part.lower().endswith(".tests") for part in path.parts[:-1]
    )


def is_dotnet_test_source(relative: str) -> bool:
    return Path(relative).suffix.lower() in DOTNET_TEST_SOURCE_EXTENSIONS


def dotnet_project_declares_tests(path: Path) -> bool:
    return path.suffix.lower() == ".csproj" and bool(
        DOTNET_TEST_PROJECT_RE.search(safe_read_text(path))
    )


DotnetProjectRoots = dict[str, dict[str, list[str]]]


def dotnet_project_roots(root: Path, files: Iterable[Path]) -> DotnetProjectRoots:
    roots: DotnetProjectRoots = {}
    for path in files:
        relative = relative_to(root, path)
        if path.suffix.lower() != ".csproj":
            continue
        project_root = Path(relative).parent.as_posix()
        projects = roots.setdefault(project_root, {"all": [], "test": []})
        projects["all"].append(relative)
        if is_dotnet_test_project(relative) or dotnet_project_declares_tests(path):
            projects["test"].append(relative)
    return roots


def nearby_dotnet_project_roots(root: Path, paths: Iterable[Path]) -> DotnetProjectRoots:
    candidates: dict[str, Path] = {}
    for path in paths:
        current = path.parent
        while True:
            try:
                current.relative_to(root)
            except ValueError:
                break
            try:
                projects = current.glob("*.csproj")
                for project in projects:
                    candidates[str(project.resolve(strict=False))] = project
            except OSError:
                pass
            if current == root:
                break
            current = current.parent
    return dotnet_project_roots(root, candidates.values())


def is_native_test_file(relative: str, dotnet_roots: DotnetProjectRoots) -> bool:
    if is_under(relative, "test") or is_under(relative, "tests"):
        return True
    if is_under(relative, "src/test/java") or is_under(relative, "src/test/kotlin"):
        return True
    if is_script_test(relative) or is_go_test(relative) or is_python_test(relative):
        return True
    if is_dotnet_test_project(relative):
        return True
    if (
        is_dotnet_test_source(relative)
        and any(part.lower().endswith(".tests") for part in Path(relative).parts[:-1])
    ):
        return True
    for project_root, projects in dotnet_roots.items():
        unambiguous_test_project = (
            len(projects["all"]) == 1 and len(projects["test"]) == 1
        )
        if not unambiguous_test_project:
            continue
        if is_dotnet_test_source(relative) and (
            project_root == "." or is_under(relative, project_root)
        ):
            return True
    return False


def rust_inline_reference(root: Path, path: Path) -> dict[str, Any] | None:
    relative = relative_to(root, path)
    if path.suffix.lower() != ".rs" or not RUST_TEST_RE.search(safe_read_text(path)):
        return None
    return {
        "id": f"rust-inline:{relative}",
        "kind": "inline",
        "path": relative,
        "locator": "#[test]|#[cfg(test)]",
        "source": "rust-source",
    }


def cmake_target_references(root: Path, path: Path) -> list[dict[str, Any]]:
    if path.name.lower() != "cmakelists.txt":
        return []
    relative = relative_to(root, path)
    result: list[dict[str, Any]] = []
    for raw_arguments in CMAKE_ADD_TEST_RE.findall(safe_read_text(path)):
        flattened = re.sub(r"\s+", " ", raw_arguments.strip())
        try:
            arguments = shlex.split(flattened, posix=True)
        except ValueError:
            arguments = flattened.split()
        if not arguments:
            continue
        if arguments[0].upper() == "NAME" and len(arguments) >= 2:
            name = arguments[1]
        else:
            name = arguments[0]
        name = name.strip("\"'")
        if not name:
            continue
        result.append(
            {
                "id": f"cmake-target:{name}",
                "kind": "target",
                "path": relative,
                "locator": name,
                "source": "cmake-add_test",
            }
        )
    return result


def references_for_paths(
    root: Path,
    paths: Iterable[Path],
    dotnet_roots: DotnetProjectRoots,
) -> list[dict[str, Any]]:
    references: list[dict[str, Any]] = []
    for path in paths:
        if not path.is_file():
            continue
        relative = relative_to(root, path)
        if is_dotnet_test_project(relative) or dotnet_project_declares_tests(path):
            references.append(
                {
                    "id": f"dotnet-project:{relative}",
                    "kind": "project",
                    "path": relative,
                    "locator": Path(relative).stem,
                    "source": "dotnet-tests-project",
                }
            )
        elif is_native_test_file(relative, dotnet_roots):
            references.append(
                {
                    "id": relative,
                    "kind": "file",
                    "path": relative,
                    "source": "native-layout",
                }
            )
        inline = rust_inline_reference(root, path)
        if inline is not None:
            references.append(inline)
        references.extend(cmake_target_references(root, path))
    unique: dict[str, dict[str, Any]] = {}
    for reference in references:
        unique.setdefault(str(reference["id"]), reference)
    return [unique[key] for key in sorted(unique)]


def discovered_locations(references: list[dict[str, Any]]) -> list[dict[str, str]]:
    locations: dict[tuple[str, str], dict[str, str]] = {}
    for reference in references:
        path = str(reference.get("path") or "")
        if is_under(path, "src/test/java"):
            key = ("directory", "src/test/java")
        elif is_under(path, "src/test/kotlin"):
            key = ("directory", "src/test/kotlin")
        elif is_under(path, "tests"):
            key = ("directory", "tests")
        elif is_under(path, "test"):
            key = ("directory", "test")
        elif is_script_test(path):
            key = ("pattern", "*.spec.*|*.test.*")
        elif is_go_test(path):
            key = ("pattern", "*_test.go")
        elif is_python_test(path):
            key = ("pattern", "test_*.py|*_test.py")
        else:
            key = (str(reference["kind"]), path)
        locations.setdefault(key, {"kind": key[0], "path": key[1], "source": str(reference["source"])})
    return [locations[key] for key in sorted(locations)]


def discover_runner_hints(root: Path, files: Iterable[Path]) -> tuple[list[dict[str, str]], list[str]]:
    hints: dict[tuple[str, str], dict[str, str]] = {}
    configs: set[str] = set()

    def add(runner: str, config: str, command: str) -> None:
        configs.add(config)
        hints[(runner, config)] = {
            "runner": runner,
            "config": config,
            "command_hint": command,
            "source": "project-config",
            "evidence_status": "not-run",
        }

    for path in files:
        relative = relative_to(root, path)
        lower = relative.lower()
        name = path.name.lower()
        if name in {"pytest.ini", "tox.ini"}:
            add("pytest", relative, "pytest")
        elif name in {"pyproject.toml", "setup.cfg"} and "pytest" in safe_read_text(path).lower():
            add("pytest", relative, "pytest")
        elif name == "package.json":
            try:
                package = json.loads(safe_read_text(path))
            except (json.JSONDecodeError, TypeError):
                package = {}
            scripts = package.get("scripts") if isinstance(package, dict) else {}
            if isinstance(scripts, dict) and isinstance(scripts.get("test"), str):
                add("package-script", relative, "npm test")
        elif re.fullmatch(r"(vitest|jest)\.config\..+", name):
            runner = "vitest" if name.startswith("vitest") else "jest"
            add(runner, relative, f"npx {runner}")
        elif name == "pom.xml":
            add("maven", relative, "mvn test")
        elif name in {"build.gradle", "build.gradle.kts"}:
            add("gradle", relative, "gradle test")
        elif name == "go.mod":
            add("go", relative, "go test ./...")
        elif name == "cargo.toml":
            add("cargo", relative, "cargo test")
        elif name == "cmakelists.txt":
            add("ctest", relative, "ctest --test-dir <build-dir>")
        elif path.suffix.lower() == ".csproj" and (
            is_dotnet_test_project(relative) or dotnet_project_declares_tests(path)
        ):
            add("dotnet", relative, f"dotnet test {relative}")
        elif lower.endswith(".sln"):
            add("dotnet", relative, f"dotnet test {relative}")
    return [hints[key] for key in sorted(hints)], sorted(configs)


def discover(root: Path, scan_limit: int) -> dict[str, Any]:
    files, truncated = _walk_files(root, scan_limit)
    project_roots = dotnet_project_roots(root, files)
    references = references_for_paths(root, files, project_roots)
    runner_hints, project_configs = discover_runner_hints(root, files)
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "discovered",
        "result": "unverified",
        "implementation_root": str(root),
        "supported_layouts": list(SUPPORTED_LAYOUTS),
        "test_locations": discovered_locations(references),
        "test_references": references,
        "runner_hints": runner_hints,
        "project_test_configs": project_configs,
        "scan": {
            "files_examined": len(files),
            "limit": scan_limit,
            "truncated": truncated,
        },
        "mutated_files": [],
        "completion_authority": "Verification Gate",
        "task_completed": False,
        "evidence_trust": "reference-only-not-verified",
    }


def classify_changed_file(relative: str, actual_reference_ids: set[str]) -> str:
    lower = relative.lower()
    path = Path(lower)
    parts = [part.lower() for part in path.parts]
    if relative in actual_reference_ids or f"dotnet-project:{relative}" in actual_reference_ids:
        return "test"
    if lower == "cmakelists.txt" or lower.endswith("/cmakelists.txt"):
        return "test-config"
    if parts and parts[0] in DOC_DIRS:
        return "not-applicable"
    if path.suffix.lower() in DOC_EXTENSIONS:
        return "not-applicable"
    if path.name.lower() in NEEDS_CLASSIFICATION_NAMES:
        return "needs-classification"
    if "migration" in parts or "migrations" in parts:
        return "behavior"
    if path.suffix.lower() in BEHAVIOR_EXTENSIONS:
        return "behavior"
    if any(part in BEHAVIOR_DIRS for part in parts):
        return "behavior"
    return "needs-classification"


def normalize_changed_files(root: Path, raw: str) -> tuple[list[str], list[Path]]:
    values = parse_json_array(raw, "changed_files_json")
    if not all(isinstance(item, str) for item in values):
        raise EvidenceError("expected_string_array", field="changed_files_json")
    relative_paths: list[str] = []
    resolved_paths: list[Path] = []
    for value in values:
        relative = normalize_rel_path(value)
        path = resolve_inside(root, relative)
        relative_paths.append(relative)
        resolved_paths.append(path)
    return list(dict.fromkeys(relative_paths)), list(dict.fromkeys(resolved_paths))


def parse_mappings(raw: str | None, behavior_sources: set[str]) -> list[dict[str, Any]]:
    values = parse_json_array(raw, "source_test_mapping_json")
    mappings: list[dict[str, Any]] = []
    for item in values:
        if not isinstance(item, dict):
            raise EvidenceError("mapping_must_be_object", field="source_test_mapping_json")
        source = normalize_rel_path(str(item.get("source_file") or ""))
        if source not in behavior_sources:
            raise EvidenceError(
                "mapping_source_outside_behavior_changes",
                field="source_test_mapping_json",
                details=source,
            )
        raw_refs = item.get("test_refs") or item.get("test_files") or []
        if not isinstance(raw_refs, list) or not all(isinstance(value, str) and value.strip() for value in raw_refs):
            raise EvidenceError("test_refs_must_be_string_array", field="source_test_mapping_json")
        raw_acceptance = item.get("acceptance") or []
        if isinstance(raw_acceptance, str):
            acceptance = [raw_acceptance]
        elif isinstance(raw_acceptance, list) and all(isinstance(value, str) for value in raw_acceptance):
            acceptance = raw_acceptance
        else:
            raise EvidenceError("acceptance_must_be_string_array", field="source_test_mapping_json")
        raw_verification_ids = item.get("verification_ids") or []
        if not isinstance(raw_verification_ids, list) or not all(
            isinstance(value, str) and value.strip() for value in raw_verification_ids
        ):
            raise EvidenceError("verification_ids_must_be_string_array", field="source_test_mapping_json")
        mappings.append(
            {
                "source_file": source,
                "test_refs": list(dict.fromkeys(normalize_test_reference_id(str(value)) for value in raw_refs)),
                "case_type": str(item.get("case_type") or "behavior"),
                "acceptance": list(dict.fromkeys(acceptance)),
                "verification_ids": list(dict.fromkeys(str(value).strip() for value in raw_verification_ids)),
            }
        )
    return mappings


def parse_verification(raw: str | None) -> list[dict[str, Any]]:
    values = parse_json_array(raw, "verification_json")
    receipts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in values:
        if not isinstance(item, dict):
            raise EvidenceError("verification_receipt_must_be_object", field="verification_json")
        receipt_id = str(item.get("id") or "").strip()
        command = str(item.get("command") or "").strip()
        evidence = str(item.get("evidence") or "").strip()
        source = str(item.get("source") or "").strip()
        exit_code = item.get("exit_code")
        if not receipt_id or receipt_id in seen:
            raise EvidenceError("verification_id_missing_or_duplicate", field="verification_json", details=receipt_id)
        if not command:
            raise EvidenceError("verification_command_missing", field="verification_json", details=receipt_id)
        if not isinstance(exit_code, int) or isinstance(exit_code, bool):
            raise EvidenceError("verification_exit_code_missing", field="verification_json", details=receipt_id)
        if source not in TRUSTED_VERIFICATION_SOURCES:
            raise EvidenceError("untrusted_verification_source", field="verification_json", details=source)
        if not evidence:
            raise EvidenceError("verification_evidence_missing", field="verification_json", details=receipt_id)
        if not evidence.startswith(TRUSTED_EVIDENCE_PREFIXES):
            raise EvidenceError("unsupported_evidence_reference", field="verification_json", details=receipt_id)
        if source == "host" and not evidence.startswith("host-command-result:"):
            raise EvidenceError("host_source_requires_host_receipt", field="verification_json", details=receipt_id)
        if source == "runtime-foundation" and not evidence.startswith(("runtime-evidence:", "artifact:")):
            raise EvidenceError("runtime_source_requires_runtime_receipt", field="verification_json", details=receipt_id)
        seen.add(receipt_id)
        receipts.append(
            {
                "id": receipt_id,
                "command": command,
                "exit_code": exit_code,
                "evidence": evidence,
                "source": source,
                "status": "pass" if exit_code == 0 else "failed",
            }
        )
    return receipts


def parse_waiver(raw: str | None, required_scope: set[str]) -> dict[str, Any] | None:
    waiver = parse_json_object(raw, "waiver_json")
    if waiver is None:
        return None
    raw_scope = waiver.get("scope") or []
    if not isinstance(raw_scope, list) or not all(isinstance(value, str) for value in raw_scope):
        raise EvidenceError("waiver_scope_must_be_string_array", field="waiver_json")
    scope = {normalize_rel_path(value) for value in raw_scope}
    missing_scope = sorted(required_scope - scope)
    gaps: list[str] = []
    if not scope or missing_scope:
        gaps.append("missing_waived_scope")
    if not str(waiver.get("reason") or "").strip():
        gaps.append("missing_waiver_reason")
    if waiver.get("user_confirmed") is not True:
        gaps.append("missing_user_waiver_confirmation")
    if gaps:
        raise EvidenceError("invalid_test_waiver", field="waiver_json", details=gaps)
    return {
        "scope": sorted(scope),
        "reason": str(waiver["reason"]).strip(),
        "user_confirmed": True,
        "missing_scope": [],
    }


def source_requires_negative(source: str) -> bool:
    parts = {part for part in re.split(r"[/_.\\-]+", source.lower()) if part}
    return bool(parts & SENSITIVE_TERMS)


def mapping_has_negative(mapping: dict[str, Any]) -> bool:
    material = " ".join(
        [
            str(mapping.get("case_type") or ""),
            *[str(item) for item in mapping.get("acceptance", [])],
            *[str(item) for item in mapping.get("test_refs", [])],
        ]
    ).lower()
    return any(term in material for term in NEGATIVE_TERMS)


def evaluate(
    root: Path,
    changed_files: list[str],
    changed_paths: list[Path],
    *,
    mapping_json: str | None,
    verification_json: str | None,
    waiver_json: str | None,
    slice_type: str,
    scan_limit: int,
) -> tuple[int, dict[str, Any]]:
    # Normal write slices inspect only their changed paths. Full repository
    # discovery is explicit via ``discover`` and never a startup requirement.
    local_dotnet_roots = nearby_dotnet_project_roots(root, changed_paths)
    actual_references = references_for_paths(root, changed_paths, local_dotnet_roots)
    actual_reference_ids = {str(item["id"]) for item in actual_references}
    classifications = {
        relative: classify_changed_file(relative, actual_reference_ids)
        for relative in changed_files
    }
    behavior_sources = {
        relative for relative, classification in classifications.items() if classification == "behavior"
    }
    needs_classification = sorted(
        relative
        for relative, classification in classifications.items()
        if classification == "needs-classification"
    )
    waiver_required_scope = (
        behavior_sources
        | set(needs_classification)
        | {
            relative
            for relative, classification in classifications.items()
            if classification in {"test", "test-config"}
        }
    )
    waiver = parse_waiver(waiver_json, waiver_required_scope)
    mappings = parse_mappings(mapping_json, behavior_sources)
    receipts = parse_verification(verification_json)

    base = {
        "schema_version": SCHEMA_VERSION,
        "implementation_root": str(root),
        "changed_files": changed_files,
        "classifications": classifications,
        "behavior_sources": sorted(behavior_sources),
        "actual_test_updates": actual_references,
        "source_test_mappings": mappings,
        "verification": receipts,
        "waiver": waiver,
        "supported_layouts": list(SUPPORTED_LAYOUTS),
        "scan": {
            "files_examined": len(changed_paths),
            "limit": scan_limit,
            "truncated": False,
            "scope": "changed-files-only",
        },
        "mutated_files": [],
        "completion_authority": "Verification Gate",
        "task_completed": False,
        "evidence_trust": "reference-only-not-verified",
    }

    if waiver is not None:
        return 1, {
            **base,
            "status": "waiver-recorded",
            "result": "unverified",
            "coverage_status": "waiver-recorded",
            "verification_status": "unverified",
            "waiver_status": "recorded",
            "waiver_trust": "caller-asserted-not-authenticated",
            "fully_verified": False,
            "gaps": ["verification_gate_must_authenticate_user_waiver"],
        }

    test_only_change = bool(actual_references) or any(
        classification in {"test", "test-config"}
        for classification in classifications.values()
    )
    if not behavior_sources and not needs_classification and test_only_change:
        if not receipts:
            return 1, {
                **base,
                "status": "needs-verification",
                "result": "unverified",
                "coverage_status": "test-only",
                "verification_status": "unverified",
                "fully_verified": False,
                "gaps": ["verification_command_not_recorded"],
            }
        if any(receipt["exit_code"] != 0 for receipt in receipts):
            return 1, {
                **base,
                "status": "verification-failed",
                "result": "partial",
                "coverage_status": "test-only",
                "verification_status": "failed",
                "fully_verified": False,
                "gaps": ["verification_command_failed"],
            }
        return 1, {
            **base,
            "status": "evidence-recorded",
            "result": "unverified",
            "coverage_status": "test-only",
            "verification_status": "recorded",
            "fully_verified": False,
            "gaps": ["verification_gate_required"],
        }

    if not behavior_sources and not needs_classification:
        return 0, {
            **base,
            "status": "not-applicable",
            # Test Evidence is not a completion authority. A non-behavior
            # change only makes this coverage check inapplicable; returning
            # ``pass`` would invite callers to mistake it for task completion.
            "result": "not-applicable",
            "coverage_status": "not-applicable",
            "verification_status": "not-applicable",
            "fully_verified": False,
            "gaps": [],
        }

    gaps: list[str] = []
    mapped_sources = {str(mapping["source_file"]) for mapping in mappings}
    missing_sources = sorted(behavior_sources - mapped_sources)
    mapped_refs = {
        str(reference)
        for mapping in mappings
        for reference in mapping.get("test_refs", [])
    }
    refs_not_changed = sorted(mapped_refs - actual_reference_ids)
    empty_mappings = sorted(
        str(mapping["source_file"]) for mapping in mappings if not mapping.get("test_refs")
    )
    mappings_without_acceptance = sorted(
        str(mapping["source_file"]) for mapping in mappings if not mapping.get("acceptance")
    )
    if behavior_sources and not actual_references:
        gaps.append("missing_test_cochange")
    if missing_sources or empty_mappings:
        gaps.append("missing_source_test_mapping")
    if refs_not_changed:
        gaps.append("mapped_test_not_in_actual_test_updates")
    if mappings_without_acceptance:
        gaps.append("missing_acceptance_mapping")
    if needs_classification:
        gaps.append("needs_classification")
    if slice_type == "bugfix":
        missing_regression = [
            source
            for source in sorted(behavior_sources)
            if not any(
                mapping["source_file"] == source
                and str(mapping.get("case_type") or "").lower() in {"regression", "regression-negative"}
                for mapping in mappings
            )
        ]
        if missing_regression:
            gaps.append("missing_regression_case")
    missing_negative = [
        source
        for source in sorted(behavior_sources)
        if source_requires_negative(source)
        and not any(
            mapping["source_file"] == source and mapping_has_negative(mapping)
            for mapping in mappings
        )
    ]
    if missing_negative:
        gaps.append("missing_negative_case")
    gaps = list(dict.fromkeys(gaps))

    coverage_status = "mapped" if not gaps else "gap"
    if gaps:
        return 1, {
            **base,
            "status": "test-gap",
            "result": "partial",
            "coverage_status": coverage_status,
            "verification_status": "not-evaluated",
            "fully_verified": False,
            "missing_source_mappings": missing_sources,
            "mapped_refs_not_in_actual_updates": refs_not_changed,
            "mappings_without_acceptance": mappings_without_acceptance,
            "missing_negative_sources": sorted(missing_negative),
            "gaps": gaps,
        }

    receipts_by_id = {str(receipt["id"]): receipt for receipt in receipts}
    required_receipt_ids = {
        str(receipt_id)
        for mapping in mappings
        for receipt_id in mapping.get("verification_ids", [])
    }
    mappings_without_receipts = sorted(
        str(mapping["source_file"])
        for mapping in mappings
        if not mapping.get("verification_ids")
    )
    missing_receipts = sorted(required_receipt_ids - set(receipts_by_id))
    if mappings_without_receipts or missing_receipts:
        verification_gaps = ["missing_acceptance_evidence"]
        return 1, {
            **base,
            "status": "needs-verification",
            "result": "unverified",
            "coverage_status": coverage_status,
            "verification_status": "unverified",
            "fully_verified": False,
            "mappings_without_verification": mappings_without_receipts,
            "missing_verification_receipts": missing_receipts,
            "gaps": verification_gaps,
        }

    failed_receipts = sorted(
        receipt_id
        for receipt_id in required_receipt_ids
        if receipts_by_id[receipt_id]["exit_code"] != 0
    )
    if failed_receipts:
        return 1, {
            **base,
            "status": "verification-failed",
            "result": "partial",
            "coverage_status": coverage_status,
            "verification_status": "failed",
            "fully_verified": False,
            "failed_verification_receipts": failed_receipts,
            "gaps": ["verification_command_failed"],
        }

    # This helper records references but cannot authenticate host execution.
    # Only the separate Verification Gate may inspect real command output and
    # promote this candidate to a completed PASS.
    return 1, {
        **base,
        "status": "evidence-recorded",
        "result": "unverified",
        "coverage_status": coverage_status,
        "verification_status": "recorded",
        "fully_verified": False,
        "gaps": ["verification_gate_required"],
    }


def command_discover(args: argparse.Namespace) -> int:
    root = validate_root(args.implementation_root)
    emit(discover(root, args.scan_limit), args.format)
    return 0


def command_check(args: argparse.Namespace) -> int:
    root = validate_root(args.implementation_root)
    changed_files, changed_paths = normalize_changed_files(root, args.changed_files_json)
    exit_code, payload = evaluate(
        root,
        changed_files,
        changed_paths,
        mapping_json=args.source_test_mapping_json,
        verification_json=args.verification_json,
        waiver_json=args.waiver_json,
        slice_type=args.slice_type,
        scan_limit=args.scan_limit,
    )
    emit(payload, args.format)
    return exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Wizard internal read-only Test Evidence helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover_parser = subparsers.add_parser("discover")
    discover_parser.add_argument("--implementation-root", required=True)
    discover_parser.add_argument("--scan-limit", type=int, default=DEFAULT_SCAN_LIMIT)
    discover_parser.add_argument("--format", choices=("json", "text"), default="text")
    discover_parser.set_defaults(func=command_discover)

    for command in ("check", "record"):
        check_parser = subparsers.add_parser(command)
        check_parser.add_argument("--implementation-root", required=True)
        check_parser.add_argument("--changed-files-json", required=True)
        check_parser.add_argument("--source-test-mapping-json", default="[]")
        check_parser.add_argument("--verification-json", default="[]")
        check_parser.add_argument("--waiver-json")
        check_parser.add_argument(
            "--slice-type",
            choices=("bugfix", "small-task", "vertical-slice", "test-complement", "publish-package", "other"),
            default="other",
        )
        check_parser.add_argument("--scan-limit", type=int, default=DEFAULT_SCAN_LIMIT)
        check_parser.add_argument("--format", choices=("json", "text"), default="text")
        check_parser.set_defaults(func=command_check)
    return parser


def blocked_payload(exc: EvidenceError) -> dict[str, Any]:
    gaps = exc.details if isinstance(exc.details, list) else [exc.reason]
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "blocked",
        "result": "blocked",
        "field": exc.field,
        "reason": exc.reason,
        "details": exc.details,
        "gaps": gaps,
        "mutated_files": [],
        "completion_authority": "Verification Gate",
        "task_completed": False,
        "fully_verified": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "scan_limit", DEFAULT_SCAN_LIMIT) <= 0:
        emit(
            blocked_payload(EvidenceError("scan_limit_must_be_positive", field="scan_limit")),
            getattr(args, "format", "json"),
        )
        return 2
    try:
        return int(args.func(args))
    except EvidenceError as exc:
        emit(blocked_payload(exc), getattr(args, "format", "json"))
        return 2
    except OSError as exc:
        emit(
            blocked_payload(
                EvidenceError(
                    "filesystem_observation_failed",
                    details={"type": type(exc).__name__, "message": str(exc)},
                )
            ),
            getattr(args, "format", "json"),
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
