#!/usr/bin/env python3
"""Validate active external-project metadata and local-owner references."""

from __future__ import annotations

import argparse
import copy
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL_ROOT = ROOT / "external-projects"
REGISTRY_PATH = EXTERNAL_ROOT / "registry.json"
PUBLIC_REGISTRY_PATH = ROOT / "wuyong-skill-versions.md"
INTERNAL_REGISTRY_PATH = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"
RETIRED_NAMES = {
    "wuyong-business-knowledge-manager",
    "wuyong-closeout-sync",
    "wuyong-evidence-guardian",
    "wuyong-knowledge-router",
    "wuyong-loop-task",
    "wuyong-task-playdown",
}
LOCAL_PATH_PREFIXES = (
    "external-projects/",
    "scripts/",
    "templates/",
    "upstream-audits/",
    "wuyong-",
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise TypeError(f"{path.relative_to(ROOT)} must contain a JSON object")
    return payload


def public_skill_names() -> set[str]:
    text = PUBLIC_REGISTRY_PATH.read_text(encoding="utf-8-sig")
    matches = re.findall(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if len(matches) != 1:
        raise ValueError("wuyong-skill-versions.md must contain one fenced JSON registry")
    payload = json.loads(matches[0])
    return {
        str(item["name"])
        for item in payload.get("skills", [])
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }


def internal_module_names() -> set[str]:
    payload = load_json(INTERNAL_REGISTRY_PATH)
    return {
        str(item["module_id"])
        for item in payload.get("modules", [])
        if isinstance(item, dict) and isinstance(item.get("module_id"), str)
    }


def repository_path(value: str) -> Path | None:
    candidate = (ROOT / value).resolve()
    try:
        candidate.relative_to(ROOT.resolve())
    except ValueError:
        return None
    return candidate


def normalize_repository_url(value: str) -> str:
    return value.strip().rstrip("/").removesuffix(".git").casefold()


def repository_slug(value: str) -> str | None:
    parsed = urlparse(value)
    if parsed.scheme and parsed.netloc:
        path = parsed.path
    elif "/" in value and "://" not in value:
        path = value
    else:
        return None
    normalized = path.strip("/").removesuffix(".git")
    return normalized.casefold() if normalized else None


def provider_repository_urls(provider: dict[str, Any]) -> set[str]:
    candidates: list[Any] = list(provider.get("official_urls", []))
    candidates.append(provider.get("source_repository"))
    source = provider.get("source")
    if isinstance(source, dict):
        candidates.extend((source.get("git_url"), source.get("source_repo")))
    canonical = provider.get("canonical_identity")
    if isinstance(canonical, dict):
        candidates.extend((canonical.get("git_url"), canonical.get("source_repo")))
    return {
        normalize_repository_url(value)
        for value in candidates
        if isinstance(value, str) and value.startswith(("https://", "http://"))
    }


def iter_sha256_values(value: Any, path: str = "provider"):
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if key == "sha256" or key.endswith("_sha256"):
                if isinstance(child, dict):
                    for digest_key, digest in child.items():
                        yield f"{child_path}.{digest_key}", digest
                else:
                    yield child_path, child
            else:
                yield from iter_sha256_values(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_sha256_values(child, f"{path}[{index}]")


def validate_provider_binding(
    project: dict[str, Any],
    provider: dict[str, Any],
    location: str,
    problems: list[str],
) -> None:
    upstream_url = project.get("upstream_url")
    upstream_repo = project.get("upstream_repo")
    provider_urls = provider_repository_urls(provider)
    if not isinstance(upstream_url, str) or normalize_repository_url(upstream_url) not in provider_urls:
        problems.append(f"{location}: upstream_url does not match provider provenance")

    expected_slug = repository_slug(upstream_repo) if isinstance(upstream_repo, str) else None
    provider_slugs = {
        slug
        for value in provider_urls
        if (slug := repository_slug(value)) is not None
    }
    if expected_slug is None or expected_slug not in provider_slugs:
        problems.append(f"{location}: upstream_repo does not match provider provenance")

    digest_count = 0
    for digest_path, digest in iter_sha256_values(provider):
        digest_count += 1
        if not isinstance(digest, str) or SHA256_RE.fullmatch(digest) is None:
            problems.append(f"{location}: {digest_path} must be lowercase 64-hex SHA-256")
    if digest_count == 0:
        problems.append(f"{location}: provider provenance has no SHA-256 digest")

    source = provider.get("source")
    if not isinstance(source, dict) or "wheel_sha256" not in source:
        return
    distribution = source.get("distribution")
    version = source.get("version")
    wheel_sha256 = source.get("wheel_sha256")
    locked_wheels = source.get("locked_wheels")
    matching_wheels = [
        item
        for item in locked_wheels
        if isinstance(item, dict)
        and item.get("distribution") == distribution
        and item.get("version") == version
    ] if isinstance(locked_wheels, list) else []
    if len(matching_wheels) != 1 or matching_wheels[0].get("sha256") != wheel_sha256:
        problems.append(f"{location}: wheel_sha256 does not match the pinned distribution/version lock")


def validate_registry(problems: list[str]) -> int:
    registry = load_json(REGISTRY_PATH)
    projects = registry.get("projects")
    if not isinstance(projects, list):
        problems.append("registry.json: projects must be an array")
        return 0

    allowed_owners = public_skill_names() | internal_module_names()
    provider_cache: dict[Path, dict[str, dict[str, Any]]] = {}
    seen_ids: set[str] = set()

    for index, project in enumerate(projects):
        location = f"registry.json:projects[{index}]"
        if not isinstance(project, dict):
            problems.append(f"{location}: project must be an object")
            continue
        project_id = project.get("id")
        if not isinstance(project_id, str) or not project_id:
            problems.append(f"{location}: id must be a non-empty string")
        elif project_id in seen_ids:
            problems.append(f"{location}: duplicate id {project_id!r}")
        else:
            seen_ids.add(project_id)

        related = project.get("related_local_skills")
        if not isinstance(related, list) or not related:
            problems.append(f"{location}: related_local_skills must be a non-empty array")
        else:
            if len(related) != len(set(related)):
                problems.append(f"{location}: related_local_skills contains duplicates")
            for owner in related:
                if not isinstance(owner, str) or owner not in allowed_owners:
                    problems.append(f"{location}: unknown current owner {owner!r}")

        audit = project.get("upstream_audit")
        if audit is not None:
            audit_path = repository_path(audit) if isinstance(audit, str) else None
            if audit_path is None:
                problems.append(f"{location}: upstream_audit must be a safe repository-relative path")
            elif not audit_path.is_file():
                problems.append(f"{location}: upstream_audit does not exist: {audit}")

        provenance_registry = project.get("provenance_registry")
        provenance_provider_id = project.get("provenance_provider_id")
        if (provenance_registry is None) != (provenance_provider_id is None):
            problems.append(f"{location}: provenance registry and provider id must appear together")
        elif provenance_registry is not None:
            provenance_path = (
                repository_path(provenance_registry)
                if isinstance(provenance_registry, str)
                else None
            )
            if provenance_path is None:
                problems.append(f"{location}: provenance_registry must be a safe repository-relative path")
            elif not provenance_path.is_file():
                problems.append(f"{location}: provenance registry does not exist: {provenance_registry}")
            elif not isinstance(provenance_provider_id, str):
                problems.append(f"{location}: provenance_provider_id must be a string")
            else:
                if provenance_path not in provider_cache:
                    payload = load_json(provenance_path)
                    provider_cache[provenance_path] = {
                        str(item["id"]): item
                        for item in payload.get("providers", [])
                        if isinstance(item, dict) and isinstance(item.get("id"), str)
                    }
                if provenance_provider_id not in provider_cache[provenance_path]:
                    problems.append(
                        f"{location}: provider {provenance_provider_id!r} is absent from {provenance_registry}"
                    )
                else:
                    validate_provider_binding(
                        project,
                        provider_cache[provenance_path][provenance_provider_id],
                        location,
                        problems,
                    )
    return len(projects)


def validate_active_docs(problems: list[str]) -> int:
    documents = sorted(EXTERNAL_ROOT.glob("*.md"))
    for path in documents:
        text = path.read_text(encoding="utf-8-sig")
        for retired in sorted(RETIRED_NAMES):
            if retired in text:
                problems.append(f"{path.name}: retired current owner remains: {retired}")
        for value in re.findall(r"`([^`\r\n]+)`", text):
            if not value.startswith(LOCAL_PATH_PREFIXES) or "/" not in value:
                continue
            candidate = repository_path(value.rstrip("/"))
            if candidate is None or not candidate.exists():
                problems.append(f"{path.name}: missing repository-local reference: {value}")
    return len(documents)


def run_repository_check(
    arguments: list[str],
    failures: list[str],
    name: str,
    *,
    timeout_seconds: int = 180,
) -> None:
    try:
        completed = subprocess.run(
            [sys.executable, *arguments],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        failures.append(f"{name} exceeded its bounded {timeout_seconds}s timeout")
        return
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()[-2000:]
        failures.append(f"{name} failed with exit {completed.returncode}: {detail}")


def run_selftest() -> int:
    digest_a = "a" * 64
    provider = {
        "id": "sample",
        "official_urls": ["https://github.com/example/project/"],
        "canonical_identity": {"source_repo": "https://github.com/example/project.git"},
        "source": {
            "distribution": "sample-dist",
            "version": "1.0.0",
            "wheel_sha256": digest_a,
            "locked_wheels": [
                {"distribution": "sample-dist", "version": "1.0.0", "sha256": digest_a}
            ],
        },
    }
    project = {
        "upstream_url": "https://github.com/example/project",
        "upstream_repo": "example/project",
    }
    baseline: list[str] = []
    validate_provider_binding(project, provider, "baseline", baseline)
    failures: list[str] = []
    if baseline:
        failures.append(f"valid provider binding rejected: {baseline}")

    cases = (
        (
            "url-mismatch",
            {**project, "upstream_url": "https://github.com/example/other"},
            provider,
            "upstream_url does not match provider provenance",
        ),
        (
            "repository-mismatch",
            {**project, "upstream_repo": "example/other"},
            provider,
            "upstream_repo does not match provider provenance",
        ),
        (
            "invalid-digest",
            project,
            {**provider, "source": {**provider["source"], "wheel_sha256": "not-a-digest"}},
            "must be lowercase 64-hex SHA-256",
        ),
        (
            "wheel-digest-mismatch",
            project,
            {
                **provider,
                "source": {
                    **provider["source"],
                    "locked_wheels": [
                        {"distribution": "sample-dist", "version": "1.0.0", "sha256": "b" * 64}
                    ],
                },
            },
            "wheel_sha256 does not match the pinned distribution/version lock",
        ),
    )
    for name, candidate_project, candidate_provider, expected in cases:
        problems: list[str] = []
        validate_provider_binding(
            copy.deepcopy(candidate_project),
            copy.deepcopy(candidate_provider),
            name,
            problems,
        )
        if not any(expected in problem for problem in problems):
            failures.append(f"{name}: expected negative finding {expected!r}, got {problems}")
    manager_timeout_seconds = 2900 if sys.platform == "win32" else 2700
    for arguments, name in (
        (["external-projects/validate_provider_metadata.py", "--selftest"], "Provider metadata selftest"),
        (["wuyong-task-wizard/internal-runtime/provider-hub/selftests/test_provider_hub.py"], "Provider Hub selftest"),
        (["-X", "utf8", "-B", "wuyong-code-review/selftests/code_review_selftest.py"], "code review selftest"),
        (["scripts/provider_routing_selftest.py"], "Provider routing selftest"),
        (["-B", "test/test_xerj_install.py"], "XERJ native installation selftest"),
        (["-B", "test/test_moli_install.py"], "Moli native installation selftest"),
        (["-B", "test/test_moli_browser.py"], "Moli browser routing and lifecycle selftest"),
        (["-B", "wuyong-task-wizard/internal-runtime/local-search/selftest.py"], "XERJ local search selftest"),
        (["-B", "scripts/provider_side_effect_probe.py", "selftest"], "Provider side-effect probe selftest"),
        (
            ["scripts/sync_provider_runtime_sources.py.source", "--check", "--format", "json"],
            "Provider runtime source sync selftest",
        ),
        # This full transaction suite is intentionally last: the quick contract
        # checks fail first, while the long suite retains a bounded allowance
        # that still fits the outer full-check timeout under Windows load.
        (["scripts/provider_manager_selftest.py"], "Provider manager selftest"),
    ):
        run_repository_check(
            arguments,
            failures,
            name,
            timeout_seconds=manager_timeout_seconds if name == "Provider manager selftest" else 180,
        )
    result = {
        "status": "PASS" if not failures else "FAIL",
        "cases": len(cases) + 10,
        "problems": failures,
    }
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true", help="run targeted provider-binding regressions")
    args = parser.parse_args()
    if args.selftest:
        return run_selftest()

    problems: list[str] = []
    try:
        project_count = validate_registry(problems)
        document_count = validate_active_docs(problems)
        run_repository_check(
            ["external-projects/validate_provider_metadata.py"],
            problems,
            "Provider metadata validation",
        )
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        problems.append(str(exc))
        project_count = 0
        document_count = 0
    result = {
        "status": "PASS" if not problems else "FAIL",
        "project_count": project_count,
        "document_count": document_count,
        "problems": problems,
    }
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
