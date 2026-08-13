#!/usr/bin/env python3
"""Create a minimal project-local Business Map knowledge base without approval rituals.

The current task instruction is the authorization for project-local creation.  The
only interactive condition exposed by this helper is a genuine target-root
ambiguity.  Existing files are never overwritten.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Callable, Iterable


IGNORED_DIRECTORY_NAMES = {
    ".git",
    "codex_artifact",
    "codex_context",
    "node_modules",
    "output",
    "upstream-audits",
}

BOOTSTRAP_FILES = {
    "kb-config.yml": """target_kb:
  root: .
  identity: project-business-map
  namespace: project
  name: project-business-map
  domain_name: project
  primary_language: zh-CN
  narrative_format: mixed
  source_registry_path: sources/source-registry.yml
  claim_map_path: graph/claim-source-map.jsonl
  ontology_path: graph/ontology.yml
  nodes_path: graph/nodes.jsonl
  edges_path: graph/edges.jsonl
  graph_manifest_path: graph/graph-manifest.json
  claim_index_path: index/claims.md
  source_index_path: index/sources.md
  knowledge_index_path: README.md
  changelog_path: CHANGELOG.md
  verification_gap_index_path: index/verification-gaps.md
  conflict_log_path: index/conflicts.md
  todo_or_questions_path: index/todo-or-questions.md
  candidate_root_path: admission/candidates
  admission_decision_root_path: admission/decisions
  admission_transaction_root_path: admission/transactions
  context_projection_path: projections/CONTEXT.md
  knowledge_page_root_path: projections/knowledge-pages
  knowledge_page_manifest_path: projections/knowledge-pages/manifest.json
  knowledge_page_index_path: index/knowledge-pages.md
  knowledge_coverage_path: index/knowledge-coverage.json

knowledge_lifecycle:
  initialization_mode: explicit_build
  explicit_full_build_completed: false

business_scope:
  business_objects: []
  products: []
  services: []
  processes: []
  scenarios: []

policies:
  raw_artifact_policy: raw-artifact-outside-narrative
  claim_requires_source: true
  partial_source_requires_review: true
""",
    "sources/source-registry.yml": "sources: []\n",
    "graph/claim-source-map.jsonl": "",
    "graph/ontology.yml": """node_types:
  - KnowledgePage
  - Source
  - Claim
  - BusinessObject
  - Module
  - Feature
  - VerificationGap

edge_types:
  - cites
  - derived_from
  - supports
  - needs_review
  - part_of

claim_predicates:
  definition:
    cardinality: single
""",
    "graph/nodes.jsonl": "",
    "graph/edges.jsonl": "",
    "graph/graph-manifest.json": json.dumps(
        {
            "bootstrap_version": 1,
            "initialization_mode": "explicit_build",
            "explicit_full_build_completed": False,
            "claim_map": "claim-source-map.jsonl",
            "edges": "edges.jsonl",
            "generator": "wuyong-business-map/bootstrap",
            "nodes": "nodes.jsonl",
            "ontology": "ontology.yml",
            "source_registry": "../sources/source-registry.yml",
        },
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    + "\n",
    "README.md": """# Project Business Map

This project-local knowledge base was initialized by `wuyong-business-map`.
Sources, claims and graph records remain empty until evidence is ingested.
""",
    "CHANGELOG.md": "# Business Map Changelog\n",
    "index/claims.md": "# Claims\n",
    "index/sources.md": "# Sources\n",
    "index/verification-gaps.md": "# Verification Gaps\n",
    "index/conflicts.md": "# Conflicts\n",
    "index/todo-or-questions.md": "# Todo or Questions\n",
}
REPARSE_POINT_ATTRIBUTE = 0x400


class BootstrapBoundaryError(ValueError):
    """The requested root is outside the authorized repository boundary."""


class BootstrapAmbiguityError(ValueError):
    """More than one equally credible existing Business Map root exists."""


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        attributes = getattr(os.lstat(path), "st_file_attributes", 0)
    except FileNotFoundError:
        return False
    return bool(attributes & REPARSE_POINT_ATTRIBUTE)


def _reject_link_components(path: Path) -> None:
    absolute = path.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if current.exists() and _is_link_or_reparse(current):
            raise BootstrapBoundaryError(
                f"Business Map output contains symlink/reparse/junction: {current}"
            )


def _existing_config_roots(repository_root: Path) -> list[Path]:
    roots: list[Path] = []
    for current, directories, files in os.walk(repository_root):
        directories[:] = sorted(
            name
            for name in directories
            if name not in IGNORED_DIRECTORY_NAMES and not name.startswith(".")
        )
        current_path = Path(current)
        if "kb-config.yml" in files:
            roots.append(current_path.resolve())
    hidden_default = repository_root / ".business-map" / "kb-config.yml"
    if hidden_default.is_file():
        _reject_link_components(hidden_default.parent)
        roots.append(hidden_default.parent.resolve())
    return sorted(set(roots), key=lambda item: item.as_posix())


def resolve_target_root(
    repository_root: Path,
    requested_root: Path | None = None,
    *,
    external_root_specified_by_user: bool = False,
) -> tuple[Path, str]:
    repository_root = repository_root.resolve(strict=True)
    if not repository_root.is_dir():
        raise BootstrapBoundaryError("repository root must be a directory")

    if requested_root is not None:
        candidate = requested_root
        if not candidate.is_absolute():
            candidate = repository_root / candidate
        _reject_link_components(candidate)
        candidate = candidate.resolve(strict=False)
        if not _is_within(candidate, repository_root) and not external_root_specified_by_user:
            raise BootstrapBoundaryError(
                "repository-external knowledge root requires a path in the current user request"
            )
        return candidate, "explicit-root"

    candidates = _existing_config_roots(repository_root)
    if len(candidates) == 1:
        if not _is_within(candidates[0], repository_root):
            raise BootstrapBoundaryError(
                "existing Business Map config resolves outside the repository"
            )
        return candidates[0], "single-existing-config"
    if len(candidates) > 1:
        raise BootstrapAmbiguityError(
            "multiple equally credible Business Map roots: "
            + ", ".join(path.as_posix() for path in candidates)
        )
    default_candidate = repository_root / ".business-map"
    _reject_link_components(default_candidate)
    default_root = default_candidate.resolve(strict=False)
    if not _is_within(default_root, repository_root):
        raise BootstrapBoundaryError(
            "default Business Map root resolves outside the repository"
        )
    return default_root, "project-default"


def _atomic_create(path: Path, content: str, validate: Callable[[Path], None]) -> bool:
    validate(path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    validate(path.parent)
    validate(path)
    if path.exists() and _is_link_or_reparse(path):
        raise BootstrapBoundaryError(
            f"refusing to preserve symlink/reparse/junction artifact: {path}"
        )
    if path.exists():
        return False
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        validate(path.parent)
        try:
            os.link(temporary, path)
        except FileExistsError:
            return False
        except OSError:
            # Some filesystems do not support hard links. Exclusive creation
            # preserves the non-overwrite contract in that fallback.
            try:
                validate(path.parent)
                destination = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                return False
            try:
                with os.fdopen(destination, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(content)
                    handle.flush()
                    os.fsync(handle.fileno())
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        validate(path)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def bootstrap_business_kb(
    repository_root: Path,
    requested_root: Path | None = None,
    *,
    external_root_specified_by_user: bool = False,
    no_touch_paths: Iterable[Path] = (),
    mode: str = "explicit_build",
) -> dict[str, object]:
    if mode not in {"explicit_build", "incremental_accumulation"}:
        raise ValueError("mode must be explicit_build or incremental_accumulation")
    repository_root = repository_root.resolve(strict=True)
    root, selection_reason = resolve_target_root(
        repository_root,
        requested_root,
        external_root_specified_by_user=external_root_specified_by_user,
    )
    normalized_no_touch: list[Path] = []
    for value in no_touch_paths:
        candidate = value if value.is_absolute() else repository_root / value
        normalized_no_touch.append(candidate.resolve(strict=False))
    resolved_root = root.resolve(strict=False)
    intended_destinations = [
        (root / relative_path).resolve(strict=False) for relative_path in BOOTSTRAP_FILES
    ]
    if any(not _is_within(destination, resolved_root) for destination in intended_destinations):
        raise BootstrapBoundaryError(
            "Business Map output path escapes the selected knowledge root"
        )
    for boundary in normalized_no_touch:
        if _is_within(root.resolve(strict=False), boundary) or any(
            _is_within(destination, boundary) for destination in intended_destinations
        ):
            raise BootstrapBoundaryError(
                f"Business Map target intersects no_touch path: {boundary}"
            )

    def validate_destination(path: Path) -> None:
        _reject_link_components(path)
        resolved = path.resolve(strict=False)
        current_root = root.resolve(strict=False)
        if current_root != resolved_root:
            raise BootstrapBoundaryError("Business Map selected root changed during bootstrap")
        if not (resolved == resolved_root or _is_within(resolved, resolved_root)):
            raise BootstrapBoundaryError("Business Map output escaped the selected knowledge root")
        if not external_root_specified_by_user and not _is_within(resolved, repository_root):
            raise BootstrapBoundaryError("Business Map output escaped the repository root")
        if any(_is_within(resolved, boundary) for boundary in normalized_no_touch):
            raise BootstrapBoundaryError(f"Business Map output intersects no_touch path: {resolved}")

    created: list[str] = []
    existing: list[str] = []
    project_key = repository_root.name.strip().casefold() or "project"
    # Generate the canonical identity once and persist it in kb-config.yml.
    # A repository basename is suitable as a namespace hint but is not a
    # globally unique identity: two unrelated repositories commonly share the
    # same directory name.  A path-derived identity would avoid that collision
    # only by making repository moves change identity.  The persisted UUID is
    # location-independent, while _atomic_create preserves an existing config
    # (and therefore its identity) on every later bootstrap.
    project_identity = f"kb-{uuid.uuid4().hex}"
    bootstrap_files = dict(BOOTSTRAP_FILES)
    bootstrap_files["kb-config.yml"] = (
        bootstrap_files["kb-config.yml"]
        .replace("identity: project-business-map", f"identity: {project_identity}", 1)
        .replace("namespace: project", f"namespace: {project_key}", 1)
        .replace("name: project-business-map", f"name: {repository_root.name or 'project-business-map'}", 1)
        .replace("initialization_mode: explicit_build", f"initialization_mode: {mode}", 1)
    )
    manifest_seed = json.loads(bootstrap_files["graph/graph-manifest.json"])
    manifest_seed["initialization_mode"] = mode
    manifest_seed["explicit_full_build_completed"] = False
    bootstrap_files["graph/graph-manifest.json"] = json.dumps(manifest_seed, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    try:
        for relative_path, content in bootstrap_files.items():
            destination = root / relative_path
            if _atomic_create(destination, content, validate_destination):
                created.append(relative_path)
            else:
                existing.append(relative_path)
    except BaseException:
        # Roll back only files created by this invocation.  Pre-existing user
        # files remain untouched.  Task Init additionally wraps the domain
        # outputs in its project-level transaction.
        for relative_path in reversed(created):
            (root / relative_path).unlink(missing_ok=True)
        for directory in sorted(
            {((root / relative_path).parent) for relative_path in created},
            key=lambda item: len(item.parts),
            reverse=True,
        ):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise
    manifest_path = root / "graph/graph-manifest.json"
    persisted_state: dict[str, object] = {}
    if manifest_path.is_file():
        try:
            persisted = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(persisted, dict):
                persisted_state = persisted
        except (OSError, ValueError):
            persisted_state = {}
    effective_mode = persisted_state.get("initialization_mode", mode)
    explicit_completed = persisted_state.get("explicit_full_build_completed", False)
    return {
        "status": "pass",
        "target_kb_root": str(root),
        "selection_reason": selection_reason,
        "created": created,
        "existing_preserved": existing,
        "user_interactions": 0,
        "transaction_scope": "in-process rollback; Task Init provides project-level atomic integration",
        "next_action": "ingest-evidence-and-build-claims",
        "structure_initialized": True,
        "knowledge_status": "partial",
        "build_mode": effective_mode,
        "initialization_mode": effective_mode,
        "explicit_full_build": explicit_completed is True,
        "explicit_full_build_completed": explicit_completed if isinstance(explicit_completed, bool) else None,
    }


def mark_explicit_full_build(kb_root: Path) -> dict[str, object]:
    """Atomically finalize explicit BUILD under the canonical writer lock."""
    from business_knowledge_lifecycle import (
        LifecycleError,
        _admission_writer_lock,
        _atomic_write,
        _load_state,
        stable_json,
    )

    state = _load_state(kb_root)
    manifest_path = state["paths"]["manifest"]
    with _admission_writer_lock(state, "BUILD_FINALIZE", operation="BUILD_FINALIZE"):
        data = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
        if not isinstance(data, dict):
            raise LifecycleError("graph manifest must be an object")
        if data.get("generator") not in {
            "wuyong-business-map/bootstrap",
            "wuyong-business-map/knowledge-lifecycle",
        }:
            raise LifecycleError("graph manifest is not owned by Business Map")
        data["initialization_mode"] = "explicit_build"
        data["explicit_full_build_completed"] = True
        _atomic_write(manifest_path, stable_json(data))
        return data


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository-root", required=True, type=Path)
    parser.add_argument("--kb-root", type=Path)
    parser.add_argument(
        "--external-root-specified-by-user",
        action="store_true",
        help="The current user request explicitly supplied this repository-external root.",
    )
    parser.add_argument(
        "--no-touch-path",
        action="append",
        default=[],
        type=Path,
        help="Repository-relative or absolute no_touch boundary; may be repeated.",
    )
    parser.add_argument("--format", choices=("json",), default="json")
    parser.add_argument("--mode", choices=("explicit_build", "incremental_accumulation"), default="explicit_build")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        result = bootstrap_business_kb(
            args.repository_root,
            args.kb_root,
            external_root_specified_by_user=args.external_root_specified_by_user,
            no_touch_paths=args.no_touch_path,
            mode=args.mode,
        )
    except BootstrapAmbiguityError as exc:
        result = {
            "status": "needs_user_decision",
            "reason": "target-root-ambiguity",
            "message": str(exc),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    except BootstrapBoundaryError as exc:
        result = {"status": "blocked", "reason": "repository-boundary", "message": str(exc)}
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
