#!/usr/bin/env python3
"""Validate the fixed external Provider catalog, lock, and compatibility matrix."""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL_ROOT = ROOT / "external-projects"
CATALOG_PATH = EXTERNAL_ROOT / "provider-catalog.json"
LOCK_PATH = EXTERNAL_ROOT / "provider-lock.json"
MATRIX_PATH = EXTERNAL_ROOT / "compatibility-matrix.json"
GRAPHIFY_DOCUMENT_FIXTURE_ROOT = EXTERNAL_ROOT / "fixtures" / "graphify" / "v1"
GRAPHIFY_DOCUMENT_GENERATOR = GRAPHIFY_DOCUMENT_FIXTURE_ROOT / "generate_document_pdf.py"
GRAPHIFY_DOCUMENT_PROJECT = GRAPHIFY_DOCUMENT_FIXTURE_ROOT / "document-project"
GRAPHIFY_DOCUMENT_PDF_SHA256 = "88aa2161c6ac7f9b97b711b53d8340fb00265e527381814e03a8da04f53004da"
GRAPHIFY_DOCUMENT_SYMBOL_ANCHOR = "AcquisitionService.start"
REQUIRED_PROVIDER_IDS = {
    "graphify",
    "code-review-graph",
    "codegraph",
    "archify",
    "xerj",
    "moli",
}
FORBIDDEN_COMMAND_KEYS = {
    "install_command",
    "shell",
    "pre_install_script",
    "post_install_script",
    "arbitrary_argv",
}
CATALOG_REQUIRED_FIELDS = {
    "id",
    "display_name",
    "category",
    "official_urls",
    "source_kind",
    "package_identity",
    "license",
    "capabilities",
    "required_profiles",
    "runtime_kind",
    "executable_identity",
    "language_runtime",
    "minimum_runtime_version",
    "default_network_policy",
    "default_background_policy",
    "state_path_policy",
    "telemetry_policy",
    "update_check_policy",
    "adapter_id",
}
LOCK_REQUIRED_FIELDS = {
    "id",
    "version",
    "source_repository",
    "git_ref",
    "git_commit",
    "git_tree",
    "artifact_kind",
    "artifact_url_or_registry_identity",
    "artifact_sha256_or_registry_integrity",
    "dependency_lock",
    "adapter_version",
    "supported_platforms",
    "supported_architectures",
    "runtime_constraints",
    "activated_at",
    "audit_reference",
}
MATRIX_REQUIRED_FIELDS = {
    "provider_id",
    "provider_version_or_range",
    "adapter_version",
    "mouse_skill_version_or_range",
    "platform",
    "architecture",
    "runtime",
    "supported_capabilities",
    "known_limitations",
    "fixture_set",
    "status",
}
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
INTEGRITY_RE = re.compile(r"^(?:sha256:[0-9a-f]{64}|sha512-[A-Za-z0-9+/]+={0,2})$")
NPM_SRI_RE = re.compile(r"^sha512-[A-Za-z0-9+/]+={0,2}$")

PYTHON_BUILD_DEPENDENCIES = [
    {
        "name": "setuptools",
        "version": "82.0.1",
        "artifact_filename": "setuptools-82.0.1-py3-none-any.whl",
        "artifact_url": (
            "https://files.pythonhosted.org/packages/9d/76/"
            "f789f7a86709c6b087c5a2f52f911838cad707cc613162401badc665acfe/"
            "setuptools-82.0.1-py3-none-any.whl"
        ),
        "sha256": "a59e362652f08dcd477c78bb6e7bd9d80a7995bc73ce773050228a348ce2e5bb",
    }
]

PYTHON_FROZEN_LOCK_EXPECTATIONS = {'graphify': {'package_name': 'graphifyy',
              'version': '0.9.106',
              'requires_python': '>=3.10,<3.15',
              'dependencies': ['networkx>=3.4',
                               'numpy>=1.21',
                               'rapidfuzz>=3.0',
                               'pyyaml>=6.0',
                               "tomli>=2.0.1; python_version < '3.11'",
                               'setuptools==82.0.1',
                               'tree-sitter>=0.25,<0.26',
                               'tree-sitter-python>=0.23,<0.26',
                               'tree-sitter-javascript>=0.23,<0.26',
                               'tree-sitter-typescript>=0.23,<0.25',
                               'tree-sitter-go>=0.23,<0.26',
                               'tree-sitter-rust>=0.23,<0.25',
                               'tree-sitter-java>=0.23,<0.25',
                               'tree-sitter-groovy>=0.1,<0.3',
                               'tree-sitter-c>=0.23,<0.25',
                               'tree-sitter-cpp>=0.23,<0.25',
                               'tree-sitter-ruby>=0.23,<0.25',
                               'tree-sitter-c-sharp>=0.23,<0.25',
                               'tree-sitter-kotlin>=1.0,<2.0',
                               'tree-sitter-scala>=0.23,<0.27',
                               'tree-sitter-php>=0.23,<0.25',
                               'tree-sitter-swift>=0.7,<0.9',
                               'tree-sitter-lua>=0.2,<0.6',
                               'tree-sitter-zig>=1.0,<2.0',
                               'tree-sitter-powershell>=0.26,<0.28',
                               'tree-sitter-elixir>=0.3,<0.5',
                               'tree-sitter-objc>=3.0,<4.0',
                               'tree-sitter-julia>=0.23,<0.25',
                               'tree-sitter-verilog>=1.0,<2.0',
                               'tree-sitter-fortran>=0.6,<0.8',
                               'tree-sitter-bash>=0.23,<0.27',
                               'tree-sitter-json>=0.23,<0.26'],
              'optional_dependencies': {'pdf': ['pypdf>=6.21.4', 'markdownify'],
                                        'office': ['python-docx', 'openpyxl'],
                                        'chinese': ["jieba; python_version < '3.12'",
                                                    'jieba-py>=0.46.12,<1; python_version >= '
                                                    "'3.12'"]},
              'selected_extras': ['pdf', 'office', 'chinese']},
 'code-review-graph': {'package_name': 'code-review-graph',
                       'version': '2.3.9',
                       'requires_python': '>=3.10',
                       'dependencies': ['mcp>=1.0.0,<3',
                                        'fastmcp>=3.2.4,<4',
                                        'anyio>=4.0,<5',
                                        'tree-sitter>=0.23.0,<1',
                                        'tree-sitter-language-pack>=0.3.0,<1',
                                        'pyyaml>=6.0,<7',
                                        'networkx>=3.2,<4',
                                        'watchdog>=4.0.0,<7',
                                        "tomli>=2.0.0,<3; python_version < '3.11'"],
                       'optional_dependencies': {},
                       'selected_extras': []}}


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise TypeError(f"{path.relative_to(ROOT)} must contain a JSON object")
    return payload


def provider_index(items: Any, location: str, problems: list[str]) -> dict[str, dict[str, Any]]:
    if not isinstance(items, list):
        problems.append(f"{location} must be an array")
        return {}
    result: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(items):
        item_location = f"{location}[{index}]"
        if not isinstance(item, dict):
            problems.append(f"{item_location} must be an object")
            continue
        provider_id = item.get("id") or item.get("provider_id")
        if not isinstance(provider_id, str) or not provider_id:
            problems.append(f"{item_location} must contain a non-empty provider id")
        elif provider_id in result:
            problems.append(f"{item_location} duplicates provider id {provider_id!r}")
        else:
            result[provider_id] = item
    return result


def walk_forbidden_keys(value: Any, location: str, problems: list[str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            child_location = f"{location}.{key}"
            if key in FORBIDDEN_COMMAND_KEYS:
                problems.append(f"{child_location} is a forbidden command field")
            walk_forbidden_keys(child, child_location, problems)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            walk_forbidden_keys(child, f"{location}[{index}]", problems)


def safe_existing_file(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    candidate = (ROOT / value).resolve()
    try:
        candidate.relative_to(ROOT.resolve())
    except ValueError:
        return False
    return candidate.is_file()


def resolve_repository_file(value: Any) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = (ROOT / value).resolve()
    try:
        candidate.relative_to(ROOT.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_graphify_document_generator(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location("_wuyong_graphify_document_fixture", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load the Graphify document fixture generator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _normalized_utf8(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _extract_deterministic_pdf_text(payload: bytes) -> str:
    """Decode the fixture's fixed ToUnicode map without a host PDF package."""

    cmap = re.search(rb"beginbfchar\n(?P<body>.*?)\nendbfchar", payload, re.DOTALL)
    content = re.search(rb"BT /F1 12 Tf 36 780 Td <(?P<codes>[0-9A-F]+)> Tj ET", payload)
    if cmap is None or content is None:
        raise ValueError("deterministic PDF lacks its ToUnicode map or text stream")
    mapping = {
        source.decode("ascii"): bytes.fromhex(target.decode("ascii")).decode("utf-16-be")
        for source, target in re.findall(rb"<([0-9A-F]{4})> <([0-9A-F]+)>", cmap.group("body"))
    }
    encoded = content.group("codes").decode("ascii")
    if len(encoded) % 4:
        raise ValueError("deterministic PDF text stream has a partial character code")
    try:
        return "".join(mapping[encoded[index : index + 4]] for index in range(0, len(encoded), 4))
    except KeyError as exc:
        raise ValueError("deterministic PDF text stream references an unmapped character") from exc


def validate_graphify_document_fixture(
    problems: list[str],
    *,
    generator_path: Path = GRAPHIFY_DOCUMENT_GENERATOR,
    document_root: Path = GRAPHIFY_DOCUMENT_PROJECT,
) -> None:
    location = "graphify document fixture"
    try:
        generator = _load_graphify_document_generator(generator_path)
        expected_markdown = {
            "business-rule.md": generator.BUSINESS_RULE_MARKDOWN,
            "workflow.md": generator.WORKFLOW_MARKDOWN,
        }
        for name, expected in expected_markdown.items():
            actual = _normalized_utf8(document_root / name)
            if actual != expected.replace("\r\n", "\n").replace("\r", "\n"):
                problems.append(f"{location} {name} has drifted from the canonical generator")

        pdf = generator.build_pdf()
        generated_sha256 = hashlib.sha256(pdf).hexdigest()
        if generator.EXPECTED_PDF_SHA256 != GRAPHIFY_DOCUMENT_PDF_SHA256:
            problems.append(f"{location} audited PDF digest has drifted")
        if generated_sha256 != GRAPHIFY_DOCUMENT_PDF_SHA256:
            problems.append(f"{location} generated PDF digest is invalid")
        extracted = _extract_deterministic_pdf_text(pdf)
        if "业务规则" not in extracted or "启动采集必须" not in extracted:
            problems.append(f"{location} generated PDF does not preserve its required Chinese text")
        if GRAPHIFY_DOCUMENT_SYMBOL_ANCHOR not in extracted:
            problems.append(f"{location} generated PDF lacks its exact symbol anchor")

        business_rule = _normalized_utf8(document_root / "business-rule.md")
        workflow = _normalized_utf8(document_root / "workflow.md")
        if (
            GRAPHIFY_DOCUMENT_SYMBOL_ANCHOR not in business_rule
            or GRAPHIFY_DOCUMENT_SYMBOL_ANCHOR not in workflow
        ):
            problems.append(f"{location} Markdown lacks its exact symbol anchor")
        source_tree = ast.parse(_normalized_utf8(document_root / "source" / "acquisition_service.py"))
        symbol_present = any(
            isinstance(node, ast.ClassDef)
            and node.name == "AcquisitionService"
            and any(isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == "start" for child in node.body)
            for node in source_tree.body
        )
        if not symbol_present:
            problems.append(f"{location} source lacks AcquisitionService.start")
    except (AttributeError, OSError, UnicodeError, SyntaxError, TypeError, ValueError, RuntimeError) as exc:
        problems.append(f"{location} validation failed: {exc}")


def validate_canonical_requirements_export(
    provider_id: str,
    project_manifest: Path,
    uv_lock: Path,
    selected_extras: list[str],
    problems: list[str],
    location: str,
) -> None:
    """Regenerate the audited requirements projection and reject byte drift."""

    canonical_path = uv_lock.parent / "requirements.locked.txt"
    if (
        not canonical_path.is_file()
        or canonical_path.is_symlink()
        or canonical_path.resolve().parent != uv_lock.resolve().parent
    ):
        problems.append(
            f"{location}.dependency_lock canonical requirements projection is missing or indirect"
        )
        return
    uv = shutil.which("uv")
    if uv is None:
        problems.append(
            f"{location}.dependency_lock canonical requirements drift check requires uv"
        )
        return
    with tempfile.TemporaryDirectory(prefix="wuyong-provider-requirements-") as temporary:
        temporary_root = Path(temporary)
        generated = temporary_root / f"requirements.{provider_id}.txt"
        argv = [
            str(Path(uv).resolve()),
            "export",
            "--frozen",
            "--no-header",
            "--no-dev",
            "--no-emit-project",
        ]
        for extra in selected_extras:
            argv.extend(("--extra", extra))
        argv.extend(("--output-file", str(generated)))
        environment = os.environ.copy()
        environment.update(
            {
                "NO_COLOR": "1",
                "UV_CACHE_DIR": str(temporary_root / "uv-cache"),
                "UV_NO_CONFIG": "1",
                "UV_OFFLINE": "1",
                "UV_NO_PROGRESS": "1",
            }
        )
        try:
            completed = subprocess.run(
                argv,
                cwd=project_manifest.parent,
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            problems.append(
                f"{location}.dependency_lock canonical requirements drift check failed: {exc}"
            )
            return
        if completed.returncode != 0 or not generated.is_file():
            diagnostic = (completed.stderr or completed.stdout).strip().replace("\r", " ").replace("\n", " ")
            problems.append(
                f"{location}.dependency_lock canonical requirements export failed "
                f"(exit={completed.returncode}): {diagnostic[:512]}"
            )
            return
        if generated.read_bytes() != canonical_path.read_bytes():
            problems.append(
                f"{location}.dependency_lock canonical requirements projection has drifted from "
                f"uv export --frozen --no-header --no-dev --no-emit-project"
            )


def parse_string_array(value: str) -> list[str] | None:
    """Parse the deliberately narrow string-array subset used by frozen pyprojects."""
    try:
        parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return None
    if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
        return None
    return parsed


def frozen_pyproject_contract(path: Path) -> dict[str, Any] | None:
    """Read the small repository-owned pyproject without adding a TOML dependency."""
    text = path.read_text(encoding="utf-8")
    project_match = re.search(
        r"(?ms)^\[project\]\s*$\n(?P<body>.*?)(?=^\[[^\n]+\]\s*$|\Z)",
        text,
    )
    if project_match is None:
        return None
    body = project_match.group("body")

    def scalar(key: str) -> str | None:
        match = re.search(rf'(?m)^{re.escape(key)}\s*=\s*"([^"\r\n]+)"\s*$', body)
        return match.group(1) if match else None

    dependencies_match = re.search(r"(?ms)^dependencies\s*=\s*(\[.*?^\])\s*$", body)
    dependencies = (
        parse_string_array(dependencies_match.group(1))
        if dependencies_match is not None
        else None
    )
    optional_dependencies: dict[str, list[str]] = {}
    optional_match = re.search(
        r"(?ms)^\[project\.optional-dependencies\]\s*$\n(?P<body>.*?)(?=^\[[^\n]+\]\s*$|\Z)",
        text,
    )
    if optional_match is not None:
        for match in re.finditer(
            r"(?m)^([A-Za-z0-9_-]+)\s*=\s*(\[[^\r\n]*\])\s*$",
            optional_match.group("body"),
        ):
            parsed = parse_string_array(match.group(2))
            if parsed is None:
                return None
            optional_dependencies[match.group(1)] = parsed
    return {
        "name": scalar("name"),
        "version": scalar("version"),
        "requires-python": scalar("requires-python"),
        "dependencies": dependencies,
        "optional-dependencies": optional_dependencies,
    }


def requirement_name(requirement: str) -> str:
    name = re.split(r"[<>=!~;\[ ]", requirement, maxsplit=1)[0]
    return re.sub(r"[-_.]+", "-", name).lower()


def valid_https_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlparse(value)
    return parsed.scheme == "https" and bool(parsed.netloc)


def missing_fields(item: dict[str, Any], required: set[str]) -> list[str]:
    return sorted(required - item.keys())


def validate_xerj_metadata(catalog: dict[str, Any], lock: dict[str, Any], matrix: dict[str, Any],
                           problems: list[str]) -> None:
    """Reuse the installation authority for platform archive and source identity."""
    original_path = list(sys.path)
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        import provider_manager
        provider_manager.validate_contracts(catalog, lock, matrix, required_provider_ids=("xerj",))
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        problems.append(f"xerj canonical installation contract is invalid: {exc}")
    finally:
        sys.path[:] = original_path


def validate_payloads(
    catalog: dict[str, Any],
    lock: dict[str, Any],
    matrix: dict[str, Any],
    problems: list[str],
    *,
    check_paths: bool,
) -> dict[str, int]:
    if catalog.get("schema_version") != "wuyong-provider-catalog/v1":
        problems.append("provider-catalog.json has an unsupported schema_version")
    if lock.get("schema_version") != "wuyong-provider-lock/v1":
        problems.append("provider-lock.json has an unsupported schema_version")
    if matrix.get("schema_version") != "wuyong-provider-compatibility-matrix/v1":
        problems.append("compatibility-matrix.json has an unsupported schema_version")

    walk_forbidden_keys(catalog, "provider-catalog.json", problems)
    walk_forbidden_keys(lock, "provider-lock.json", problems)

    catalog_items = provider_index(catalog.get("providers"), "catalog.providers", problems)
    lock_items = provider_index(lock.get("providers"), "lock.providers", problems)
    matrix_items = provider_index(matrix.get("entries"), "matrix.entries", problems)

    missing_required = sorted(REQUIRED_PROVIDER_IDS - catalog_items.keys())
    if missing_required:
        problems.append(f"catalog is missing required providers: {missing_required}")
    profile_ids = catalog.get("required_profiles", {}).get("code-intelligence")
    if not isinstance(profile_ids, list) or set(profile_ids) != REQUIRED_PROVIDER_IDS:
        problems.append("code-intelligence profile must contain exactly the required providers")

    if catalog_items.keys() != lock_items.keys():
        problems.append("catalog and active lock provider ids differ")
    if catalog_items.keys() != matrix_items.keys():
        problems.append("catalog and compatibility matrix provider ids differ")

    for provider_id, item in catalog_items.items():
        location = f"catalog.providers[{provider_id}]"
        missing = missing_fields(item, CATALOG_REQUIRED_FIELDS)
        if missing:
            problems.append(f"{location} is missing fields: {missing}")
        urls = item.get("official_urls")
        if not isinstance(urls, list) or not urls or not all(valid_https_url(url) for url in urls):
            problems.append(f"{location}.official_urls must be a non-empty HTTPS URL array")
        for field in ("capabilities", "required_profiles"):
            value = item.get(field)
            if not isinstance(value, list) or not value or len(value) != len(set(value)):
                problems.append(f"{location}.{field} must be a non-empty unique array")
        if item.get("default_background_policy") != "forbidden":
            problems.append(f"{location} must forbid background processes by default")
        if provider_id == "moli" and (
            item.get("runtime_kind") != "verified-native-binary"
            or item.get("language_runtime") != "native"
            or item.get("default_network_policy") != "task-authorized-urls"
            or item.get("capabilities") != ["browser-fetch", "browser-cdp"]
        ):
            problems.append(f"{location} must use the task-authorized native browser contract")
        if provider_id == "xerj" and (
            item.get("runtime_kind") != "verified-native-binary"
            or item.get("language_runtime") != "native"
            or item.get("default_network_policy") != "offline"
            or item.get("capabilities") != ["local-code-search"]
        ):
            problems.append(f"{location} must use the bounded offline native search contract")

    for provider_id, item in lock_items.items():
        location = f"lock.providers[{provider_id}]"
        missing = missing_fields(item, LOCK_REQUIRED_FIELDS)
        if missing:
            problems.append(f"{location} is missing fields: {missing}")
        if not HEX40_RE.fullmatch(str(item.get("git_commit", ""))):
            problems.append(f"{location}.git_commit must be lowercase 40-hex")
        if not HEX40_RE.fullmatch(str(item.get("git_tree", ""))):
            problems.append(f"{location}.git_tree must be lowercase 40-hex")
        if not valid_https_url(item.get("source_repository")):
            problems.append(f"{location}.source_repository must be HTTPS")
        if not valid_https_url(item.get("artifact_url_or_registry_identity")):
            problems.append(f"{location}.artifact_url_or_registry_identity must be HTTPS")
        integrity = item.get("artifact_sha256_or_registry_integrity")
        if not isinstance(integrity, str) or not INTEGRITY_RE.fullmatch(integrity):
            problems.append(f"{location} has an invalid artifact integrity value")
        dependency_lock = item.get("dependency_lock")
        if not isinstance(dependency_lock, dict):
            problems.append(f"{location}.dependency_lock must be an object")
        else:
            dependency_kind = dependency_lock.get("kind")
            release_generated_lock = (
                provider_id == "codegraph"
                and dependency_kind == "wuyong-frozen-package-lock"
            )
            python_frozen_lock = (
                provider_id in PYTHON_FROZEN_LOCK_EXPECTATIONS
                and dependency_kind == "wuyong-frozen-uv-lock"
            )
            if dependency_kind == "wuyong-frozen-package-lock" and not release_generated_lock:
                problems.append(
                    f"{location}.dependency_lock release-generated npm kind is only supported for codegraph"
                )
            if dependency_kind == "wuyong-frozen-uv-lock" and not python_frozen_lock:
                problems.append(
                    f"{location}.dependency_lock repository-frozen uv kind is only supported for Python providers"
                )
            if provider_id in PYTHON_FROZEN_LOCK_EXPECTATIONS and not python_frozen_lock:
                problems.append(
                    f"{location}.dependency_lock must use the repository-frozen uv profile"
                )
            if provider_id == "codegraph" and not release_generated_lock:
                problems.append(
                    f"{location}.dependency_lock must use the release-generated npm profile"
                )
            if provider_id == "archify" and dependency_kind != "upstream-package-lock":
                problems.append(
                    f"{location}.dependency_lock must use the audited upstream package lock"
                )
            if provider_id == "moli" and (
                dependency_kind != "upstream-cargo-lock"
                or dependency_lock.get("runtime_dependency_installation") is not False
                or dependency_lock.get("upstream_repository_path") != "Cargo.lock"
            ):
                problems.append(f"{location}.dependency_lock must retain the audited Cargo lock without runtime dependency installation")
            if provider_id == "xerj" and (
                dependency_kind != "upstream-cargo-lock"
                or dependency_lock.get("runtime_dependency_installation") is not False
                or dependency_lock.get("upstream_repository_path") != "engine/Cargo.lock"
            ):
                problems.append(f"{location}.dependency_lock must retain the audited Cargo lock without runtime dependency installation")
            if (
                not release_generated_lock
                and not python_frozen_lock
                and not HEX40_RE.fullmatch(str(dependency_lock.get("git_blob", "")))
            ):
                problems.append(f"{location}.dependency_lock.git_blob must be lowercase 40-hex")
            if python_frozen_lock:
                for field in ("upstream_project_git_blob", "upstream_lock_git_blob"):
                    if not HEX40_RE.fullmatch(str(dependency_lock.get(field, ""))):
                        problems.append(f"{location}.dependency_lock.{field} must be lowercase 40-hex")
                if dependency_lock.get("upstream_project_path") != "pyproject.toml":
                    problems.append(
                        f"{location}.dependency_lock.upstream_project_path must be pyproject.toml"
                    )
                if dependency_lock.get("upstream_lock_path") != "uv.lock":
                    problems.append(f"{location}.dependency_lock.upstream_lock_path must be uv.lock")
                expected_python_lock = PYTHON_FROZEN_LOCK_EXPECTATIONS[provider_id]
                if dependency_lock.get("selected_extras") != expected_python_lock["selected_extras"]:
                    problems.append(
                        f"{location}.dependency_lock selected extras differ from the audited profile"
                    )
                expected_build_dependencies = PYTHON_BUILD_DEPENDENCIES
                actual_build_dependencies = dependency_lock.get("build_dependencies")
                if actual_build_dependencies != expected_build_dependencies:
                    problems.append(
                        f"{location}.dependency_lock build dependencies differ from the audited profile"
                    )
                elif expected_build_dependencies is not None:
                    for build_dependency in actual_build_dependencies:
                        if (
                            not valid_https_url(build_dependency.get("artifact_url"))
                            or not HEX64_RE.fullmatch(str(build_dependency.get("sha256") or ""))
                            or Path(str(build_dependency.get("artifact_filename") or "")).name
                            != build_dependency.get("artifact_filename")
                        ):
                            problems.append(
                                f"{location}.dependency_lock build dependency identity is invalid"
                            )
            if not HEX64_RE.fullmatch(str(dependency_lock.get("sha256", ""))):
                problems.append(f"{location}.dependency_lock.sha256 must be lowercase 64-hex")
            if dependency_lock.get("frozen_mode_required") is not True:
                problems.append(f"{location}.dependency_lock must require frozen mode")
            if check_paths:
                local_lock = resolve_repository_file(dependency_lock.get("repository_path"))
                if local_lock is None:
                    problems.append(
                        f"{location}.dependency_lock.repository_path must be a repository-local file"
                    )
                elif file_sha256(local_lock) != dependency_lock.get("sha256"):
                    problems.append(f"{location}.dependency_lock SHA-256 does not match its file")
                if python_frozen_lock:
                    project_manifest = resolve_repository_file(dependency_lock.get("project_manifest"))
                    project_manifest_sha256 = str(
                        dependency_lock.get("project_manifest_sha256") or ""
                    )
                    if project_manifest is None or not HEX64_RE.fullmatch(project_manifest_sha256):
                        problems.append(
                            f"{location}.dependency_lock Python project manifest identity is incomplete"
                        )
                    elif file_sha256(project_manifest) != project_manifest_sha256:
                        problems.append(
                            f"{location}.dependency_lock Python project manifest SHA-256 does not match"
                        )
                    else:
                        expected = PYTHON_FROZEN_LOCK_EXPECTATIONS[provider_id]
                        manifest = frozen_pyproject_contract(project_manifest)
                        expected_manifest = {
                            "name": expected["package_name"],
                            "version": expected["version"],
                            "requires-python": expected["requires_python"],
                            "dependencies": expected["dependencies"],
                            "optional-dependencies": expected["optional_dependencies"],
                        }
                        catalog_identity = catalog_items.get(provider_id, {}).get("package_identity")
                        catalog_package_name = (
                            catalog_identity.get("name")
                            if isinstance(catalog_identity, dict)
                            else None
                        )
                        catalog_extras = (
                            catalog_identity.get("selected_extras")
                            if isinstance(catalog_identity, dict)
                            else None
                        )
                        if manifest != expected_manifest:
                            problems.append(
                                f"{location}.dependency_lock Python dependency profile differs from the audited release"
                            )
                        if (
                            catalog_package_name != expected["package_name"]
                            or str(item.get("version") or "") != expected["version"]
                            or catalog_extras != expected["selected_extras"]
                        ):
                            problems.append(
                                f"{location}.dependency_lock Python package identity is inconsistent"
                            )
                        if local_lock is not None:
                            lock_text = local_lock.read_text(encoding="utf-8")
                            locked_package_names = {
                                re.sub(r"[-_.]+", "-", name).lower()
                                for name in re.findall(
                                    r'(?m)^name\s*=\s*"([^"\r\n]+)"\s*$', lock_text
                                )
                            }
                            direct_requirements = list(expected["dependencies"])
                            for values in expected["optional_dependencies"].values():
                                direct_requirements.extend(values)
                            missing_packages = sorted(
                                {
                                    requirement_name(requirement)
                                    for requirement in direct_requirements
                                }
                                - locked_package_names
                            )
                            if len(re.findall(r"(?m)^\[\[package\]\]\s*$", lock_text)) < 2:
                                problems.append(
                                    f"{location}.dependency_lock Python uv lock is empty"
                                )
                            if missing_packages:
                                problems.append(
                                    f"{location}.dependency_lock Python uv lock misses direct packages: {missing_packages}"
                                )
                    if project_manifest is not None and local_lock is not None:
                        validate_canonical_requirements_export(
                            provider_id,
                            project_manifest,
                            local_lock,
                            list(PYTHON_FROZEN_LOCK_EXPECTATIONS[provider_id]["selected_extras"]),
                            problems,
                            location,
                        )
                if release_generated_lock:
                    package_manifest = resolve_repository_file(dependency_lock.get("package_manifest"))
                    package_manifest_sha256 = str(dependency_lock.get("package_manifest_sha256") or "")
                    if package_manifest is None or not HEX64_RE.fullmatch(package_manifest_sha256):
                        problems.append(f"{location}.dependency_lock package manifest identity is incomplete")
                    elif file_sha256(package_manifest) != package_manifest_sha256:
                        problems.append(f"{location}.dependency_lock package manifest SHA-256 does not match")
                    else:
                        package = load_json(package_manifest)
                        lock_payload = load_json(local_lock) if local_lock is not None else {}
                        root_package = (lock_payload.get("packages") or {}).get("") if isinstance(lock_payload, dict) else None
                        catalog_item = catalog_items.get(provider_id, {})
                        package_identity = catalog_item.get("package_identity")
                        executable_identity = catalog_item.get("executable_identity")
                        expected_package_name = (
                            package_identity.get("name")
                            if isinstance(package_identity, dict)
                            else None
                        )
                        expected_executable_name = (
                            executable_identity.get("name")
                            if isinstance(executable_identity, dict)
                            else None
                        )
                        expected_relative_entry = (
                            executable_identity.get("relative_entry")
                            if isinstance(executable_identity, dict)
                            else None
                        )
                        expected_version = str(item.get("version") or "")
                        expected_optional = {
                            f"{expected_package_name}-{system}-{architecture}": expected_version
                            for system in ("darwin", "linux", "win32")
                            for architecture in ("arm64", "x64")
                        }
                        if (
                            not expected_package_name
                            or not expected_executable_name
                            or not expected_relative_entry
                            or package.get("name") != expected_package_name
                            or str(package.get("version") or "") != expected_version
                            or package.get("bin")
                            != {expected_executable_name: expected_relative_entry}
                            or package.get("optionalDependencies") != expected_optional
                            or not isinstance(root_package, dict)
                            or root_package.get("optionalDependencies") != expected_optional
                        ):
                            problems.append(f"{location}.dependency_lock release-generated npm identity is invalid")
                        packages = lock_payload.get("packages") if isinstance(lock_payload, dict) else None
                        if isinstance(packages, dict):
                            for dependency, version in expected_optional.items():
                                locked_dependency = packages.get(f"node_modules/{dependency}")
                                if (
                                    not isinstance(locked_dependency, dict)
                                    or locked_dependency.get("version") != version
                                    or not valid_https_url(locked_dependency.get("resolved"))
                                    or not NPM_SRI_RE.fullmatch(
                                        str(locked_dependency.get("integrity") or "")
                                    )
                                ):
                                    problems.append(f"{location}.dependency_lock is missing exact optional package {dependency}")
        if check_paths and not safe_existing_file(item.get("audit_reference")):
            problems.append(f"{location}.audit_reference must be a repository-local file")

    for provider_id, item in matrix_items.items():
        location = f"matrix.entries[{provider_id}]"
        missing = missing_fields(item, MATRIX_REQUIRED_FIELDS)
        if missing:
            problems.append(f"{location} is missing fields: {missing}")
        locked = lock_items.get(provider_id, {})
        catalog_item = catalog_items.get(provider_id, {})
        if item.get("provider_version_or_range") != locked.get("version"):
            problems.append(f"{location} does not match the active locked version")
        if item.get("adapter_version") != locked.get("adapter_version"):
            problems.append(f"{location} does not match the active adapter version")
        if provider_id in {"xerj", "moli"} and item.get("runtime") != {"native": "platform-binary"}:
            problems.append(f"{location} must use the native platform-binary runtime")
        catalog_capabilities = set(catalog_item.get("capabilities", []))
        matrix_capabilities = set(item.get("supported_capabilities", []))
        if matrix_capabilities != catalog_capabilities:
            problems.append(f"{location} capabilities differ from the catalog")
        if provider_id == "graphify":
            catalog_contract = catalog_item.get("capability_contract")
            matrix_contract = item.get("capability_contract")
            if not isinstance(catalog_contract, dict) or catalog_contract != matrix_contract:
                problems.append(f"{location} Graphify capability contract is missing or differs from the catalog")
            else:
                required_offline = catalog_contract.get("required_offline")
                optional = catalog_contract.get("optional_separately_authorized")
                if (
                    not isinstance(required_offline, list)
                    or not required_offline
                    or not set(required_offline).issubset(matrix_capabilities)
                ):
                    problems.append(f"{location} Graphify required offline capabilities are invalid")
                optional_by_id = {
                    str(entry.get("id") or ""): {
                        "invocation": entry.get("invocation"),
                        "network_policy": entry.get("network_policy"),
                    }
                    for entry in optional or []
                    if isinstance(entry, dict)
                }
                expected_optional = {
                    "model-assisted-semantic-enrichment": {
                        "invocation": "document-extraction",
                        "network_policy": "separately-authorized",
                    },
                    "office-extraction": {
                        "invocation": "document-extraction",
                        "network_policy": "offline",
                    },
                }
                if optional_by_id != expected_optional:
                    problems.append(
                        f"{location} Graphify optional capability authorization and network policies are invalid"
                    )
        if item.get("status") != "supported":
            problems.append(f"{location} is not supported")
        if check_paths and not safe_existing_file(item.get("fixture_set")):
            problems.append(f"{location}.fixture_set must be a repository-local file")

    if "xerj" in catalog_items and "xerj" in lock_items and "xerj" in matrix_items:
        validate_xerj_metadata(catalog, lock, matrix, problems)
    if "moli" in catalog_items and "moli" in lock_items and "moli" in matrix_items:
        original_path = list(sys.path)
        try:
            sys.path.insert(0, str(ROOT / "scripts"))
            import provider_manager
            provider_manager.validate_contracts(catalog, lock, matrix, required_provider_ids=("moli",))
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            problems.append(f"moli canonical installation contract is invalid: {exc}")
        finally:
            sys.path[:] = original_path
    if check_paths:
        validate_graphify_document_fixture(problems)

    return {
        "catalog_providers": len(catalog_items),
        "locked_providers": len(lock_items),
        "compatibility_entries": len(matrix_items),
    }


def run_selftest() -> int:
    catalog = load_json(CATALOG_PATH)
    lock = load_json(LOCK_PATH)
    matrix = load_json(MATRIX_PATH)
    baseline: list[str] = []
    validate_payloads(catalog, lock, matrix, baseline, check_paths=True)
    failures: list[str] = []
    if baseline:
        failures.append(f"valid metadata rejected: {baseline}")

    def graphify_optional_policy_variant(
        payload: dict[str, Any], rows_key: str, id_key: str, capability_id: str, network_policy: str
    ) -> dict[str, Any]:
        candidate = copy.deepcopy(payload)
        graphify = next(row for row in candidate[rows_key] if row[id_key] == "graphify")
        option = next(
            row
            for row in graphify["capability_contract"]["optional_separately_authorized"]
            if row["id"] == capability_id
        )
        option["network_policy"] = network_policy
        return candidate

    office_network_catalog = graphify_optional_policy_variant(
        catalog, "providers", "id", "office-extraction", "separately-authorized"
    )
    office_network_matrix = graphify_optional_policy_variant(
        matrix, "entries", "provider_id", "office-extraction", "separately-authorized"
    )
    model_network_catalog = graphify_optional_policy_variant(
        catalog, "providers", "id", "model-assisted-semantic-enrichment", "offline"
    )
    model_network_matrix = graphify_optional_policy_variant(
        matrix, "entries", "provider_id", "model-assisted-semantic-enrichment", "offline"
    )

    cases: tuple[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any], str], ...] = (
        (
            "arbitrary-command",
            {**copy.deepcopy(catalog), "install_command": "unsafe"},
            copy.deepcopy(lock),
            copy.deepcopy(matrix),
            "forbidden command field",
        ),
        (
            "duplicate-provider",
            {
                **copy.deepcopy(catalog),
                "providers": catalog["providers"] + [copy.deepcopy(catalog["providers"][0])],
            },
            copy.deepcopy(lock),
            copy.deepcopy(matrix),
            "duplicates provider id",
        ),
        (
            "bad-integrity",
            copy.deepcopy(catalog),
            {
                **copy.deepcopy(lock),
                "providers": [
                    {
                        **copy.deepcopy(lock["providers"][0]),
                        "artifact_sha256_or_registry_integrity": "not-an-integrity",
                    },
                    *copy.deepcopy(lock["providers"][1:]),
                ],
            },
            copy.deepcopy(matrix),
            "invalid artifact integrity",
        ),
        (
            "adapter-mismatch",
            copy.deepcopy(catalog),
            copy.deepcopy(lock),
            {
                **copy.deepcopy(matrix),
                "entries": [
                    {**copy.deepcopy(matrix["entries"][0]), "adapter_version": "99.0.0"},
                    *copy.deepcopy(matrix["entries"][1:]),
                ],
            },
            "does not match the active adapter version",
        ),
        (
            "graphify-capability-contract-mismatch",
            copy.deepcopy(catalog),
            copy.deepcopy(lock),
            {
                **copy.deepcopy(matrix),
                "entries": [
                    {
                        **copy.deepcopy(matrix["entries"][0]),
                        "capability_contract": {
                            "required_offline": ["document-extraction"],
                            "optional_separately_authorized": [],
                        },
                    },
                    *copy.deepcopy(matrix["entries"][1:]),
                ],
            },
            "capability contract is missing or differs from the catalog",
        ),
        (
            "graphify-office-network-policy",
            office_network_catalog,
            copy.deepcopy(lock),
            office_network_matrix,
            "optional capability authorization and network policies are invalid",
        ),
        (
            "graphify-model-network-policy",
            model_network_catalog,
            copy.deepcopy(lock),
            model_network_matrix,
            "optional capability authorization and network policies are invalid",
        ),
        (
            "release-lock-kind-on-wrong-provider",
            copy.deepcopy(catalog),
            {
                **copy.deepcopy(lock),
                "providers": [
                    {
                        **copy.deepcopy(lock["providers"][0]),
                        "dependency_lock": {
                            **copy.deepcopy(lock["providers"][0]["dependency_lock"]),
                            "kind": "wuyong-frozen-package-lock",
                        },
                    },
                    *copy.deepcopy(lock["providers"][1:]),
                ],
            },
            copy.deepcopy(matrix),
            "release-generated npm kind is only supported for codegraph",
        ),
        (
            "python-lock-kind-on-wrong-provider",
            copy.deepcopy(catalog),
            {
                **copy.deepcopy(lock),
                "providers": [
                    *copy.deepcopy(lock["providers"][:2]),
                    {
                        **copy.deepcopy(lock["providers"][2]),
                        "dependency_lock": {
                            **copy.deepcopy(lock["providers"][2]["dependency_lock"]),
                            "kind": "wuyong-frozen-uv-lock",
                        },
                    },
                    *copy.deepcopy(lock["providers"][3:]),
                ],
            },
            copy.deepcopy(matrix),
            "repository-frozen uv kind is only supported for Python providers",
        ),
        (
            "python-lock-audited-extras",
            copy.deepcopy(catalog),
            {
                **copy.deepcopy(lock),
                "providers": [
                    {
                        **copy.deepcopy(lock["providers"][0]),
                        "dependency_lock": {
                            **copy.deepcopy(lock["providers"][0]["dependency_lock"]),
                            "selected_extras": [],
                        },
                    },
                    *copy.deepcopy(lock["providers"][1:]),
                ],
            },
            copy.deepcopy(matrix),
            "selected extras differ from the audited profile",
        ),
        (
            "python-lock-upstream-identity",
            copy.deepcopy(catalog),
            {
                **copy.deepcopy(lock),
                "providers": [
                    {
                        **copy.deepcopy(lock["providers"][0]),
                        "dependency_lock": {
                            **copy.deepcopy(lock["providers"][0]["dependency_lock"]),
                            "upstream_lock_git_blob": None,
                        },
                    },
                    *copy.deepcopy(lock["providers"][1:]),
                ],
            },
            copy.deepcopy(matrix),
            "upstream_lock_git_blob must be lowercase 40-hex",
        ),
        (
            "python-build-dependency-identity",
            copy.deepcopy(catalog),
            {
                **copy.deepcopy(lock),
                "providers": [
                    {
                        **copy.deepcopy(lock["providers"][0]),
                        "dependency_lock": {
                            **copy.deepcopy(lock["providers"][0]["dependency_lock"]),
                            "build_dependencies": [
                                {
                                    **copy.deepcopy(
                                        lock["providers"][0]["dependency_lock"][
                                            "build_dependencies"
                                        ][0]
                                    ),
                                    "sha256": "0" * 64,
                                }
                            ],
                        },
                    },
                    *copy.deepcopy(lock["providers"][1:]),
                ],
            },
            copy.deepcopy(matrix),
            "build dependencies differ from the audited profile",
        ),
    )
    xerj_mutations = (
        ("missing-platform", lambda row: row["platform_artifacts"].pop()),
        ("duplicate-platform", lambda row: row["platform_artifacts"].__setitem__(1, copy.deepcopy(row["platform_artifacts"][0]))),
        ("untrusted-release-host", lambda row: row["platform_artifacts"][0].__setitem__("artifact_url_or_registry_identity", "https://example.invalid/xerj.tar.gz")),
        ("missing-executable-digest", lambda row: row["platform_artifacts"][0].pop("executable_sha256")),
        ("escaping-executable", lambda row: row["platform_artifacts"][0].__setitem__("executable_relative_path", "../xerj")),
        ("unbound-default", lambda row: row.__setitem__("artifact_sha256_or_registry_integrity", "sha256:" + "0" * 64)),
    )
    for name, mutate in xerj_mutations:
        candidate_lock = copy.deepcopy(lock)
        mutate(next(row for row in candidate_lock["providers"] if row["id"] == "xerj"))
        problems: list[str] = []
        validate_payloads(copy.deepcopy(catalog), candidate_lock, copy.deepcopy(matrix), problems, check_paths=False)
        if not any("xerj canonical installation contract is invalid" in problem for problem in problems):
            failures.append(f"xerj-{name}: malformed release artifact was not rejected: {problems}")

    moli_mutations = (
        ("missing-platform", lambda row: row["platform_artifacts"].pop()),
        ("duplicate-platform", lambda row: row["platform_artifacts"].__setitem__(1, copy.deepcopy(row["platform_artifacts"][0]))),
        ("untrusted-release-host", lambda row: row["platform_artifacts"][0].__setitem__("artifact_url_or_registry_identity", "https://example.invalid/moli.tar.gz")),
        ("missing-executable-digest", lambda row: row["platform_artifacts"][0].pop("executable_sha256")),
        ("escaping-executable", lambda row: row["platform_artifacts"][0].__setitem__("executable_relative_path", "../moli")),
        ("unbound-default", lambda row: row.__setitem__("artifact_sha256_or_registry_integrity", "sha256:" + "0" * 64)),
    )
    for name, mutate in moli_mutations:
        candidate_lock = copy.deepcopy(lock)
        mutate(next(row for row in candidate_lock["providers"] if row["id"] == "moli"))
        problems = []
        validate_payloads(copy.deepcopy(catalog), candidate_lock, copy.deepcopy(matrix), problems, check_paths=False)
        if not any("moli canonical installation contract is invalid" in problem for problem in problems):
            failures.append(f"moli-{name}: malformed release artifact was not rejected: {problems}")

    crg_build_mutations = (
        ("missing-contract", lambda row: row.pop("build_dependencies")),
        ("empty-contract", lambda row: row["build_dependencies"].clear()),
        ("version-drift", lambda row: row["build_dependencies"][0].__setitem__("version", "83.0.0")),
        ("digest-drift", lambda row: row["build_dependencies"][0].__setitem__("sha256", "0" * 64)),
    )
    for name, mutate in crg_build_mutations:
        candidate_lock = copy.deepcopy(lock)
        crg = next(row for row in candidate_lock["providers"] if row["id"] == "code-review-graph")
        mutate(crg["dependency_lock"])
        problems: list[str] = []
        validate_payloads(copy.deepcopy(catalog), candidate_lock, copy.deepcopy(matrix), problems, check_paths=False)
        if not any("build dependencies differ from the audited profile" in problem for problem in problems):
            failures.append(f"crg-build-{name}: unaudited build dependency was not rejected: {problems}")

    for name, candidate_catalog, candidate_lock, candidate_matrix, expected in cases:
        problems: list[str] = []
        validate_payloads(
            candidate_catalog,
            candidate_lock,
            candidate_matrix,
            problems,
            check_paths=False,
        )
        if not any(expected in problem for problem in problems):
            failures.append(f"{name}: expected {expected!r}, got {problems}")

    if not NPM_SRI_RE.fullmatch(
        "sha512-zSjrLgkE2j2UYsPp6ThlVKL4xoZ1WnMkOfNH8i3XFGNXBS8p500WFA9bh0JJJ+IQx6vhtltTxTTdlVmVICGYsw=="
    ) or NPM_SRI_RE.fullmatch("sha512-not-an-integrity!"):
        failures.append("npm-sri-fullmatch: exact SRI validation is not enforced")

    candidate_lock = copy.deepcopy(lock)
    candidate_matrix = copy.deepcopy(matrix)
    codegraph_lock = next(item for item in candidate_lock["providers"] if item["id"] == "codegraph")
    codegraph_matrix = next(
        item for item in candidate_matrix["entries"] if item["provider_id"] == "codegraph"
    )
    codegraph_lock["version"] = "9.9.9"
    codegraph_matrix["provider_version_or_range"] = "9.9.9"
    dynamic_version_problems: list[str] = []
    validate_payloads(
        copy.deepcopy(catalog),
        candidate_lock,
        candidate_matrix,
        dynamic_version_problems,
        check_paths=True,
    )
    if not any(
        "release-generated npm identity is invalid" in problem
        for problem in dynamic_version_problems
    ):
        failures.append(
            "release-version-binding: package identity did not follow the active locked version"
        )

    fixture_problems: list[str] = []
    validate_graphify_document_fixture(fixture_problems)
    if fixture_problems:
        failures.append(f"graphify-document-fixture: valid fixture rejected: {fixture_problems}")
    with tempfile.TemporaryDirectory(prefix="wuyong-graphify-fixture-drift-") as temporary:
        drifted_root = Path(temporary) / "document-project"
        shutil.copytree(GRAPHIFY_DOCUMENT_PROJECT, drifted_root)
        business_rule = drifted_root / "business-rule.md"
        business_rule.write_text(
            business_rule.read_text(encoding="utf-8") + "drift\n",
            encoding="utf-8",
        )
        drift_problems: list[str] = []
        validate_graphify_document_fixture(drift_problems, document_root=drifted_root)
        if not any("business-rule.md has drifted" in problem for problem in drift_problems):
            failures.append(
                "graphify-document-fixture-drift: modified Markdown was not rejected"
            )

    result = {
        "status": "PASS" if not failures else "FAIL",
        "cases": len(cases) + len(xerj_mutations) + len(moli_mutations) + len(crg_build_mutations) + 5,
        "problems": failures,
    }
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return run_selftest()

    problems: list[str] = []
    counts = {
        "catalog_providers": 0,
        "locked_providers": 0,
        "compatibility_entries": 0,
    }
    try:
        counts = validate_payloads(
            load_json(CATALOG_PATH),
            load_json(LOCK_PATH),
            load_json(MATRIX_PATH),
            problems,
            check_paths=True,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        problems.append(str(exc))
    result = {
        "status": "PASS" if not problems else "FAIL",
        **counts,
        "problems": problems,
    }
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
