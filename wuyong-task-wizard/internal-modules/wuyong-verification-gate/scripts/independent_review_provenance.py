#!/usr/bin/env python3
"""Fail-closed provenance validation for required independent reviews."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import weakref
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence


PROVENANCE_SCHEMA_VERSION = "wuyong-independent-review-provenance/v1"
VALIDATION_SCHEMA_VERSION = "wuyong-independent-review-provenance-validation/v1"
TRIGGER_FIELDS = (
    "high_risk",
    "publish_preparation",
    "user_requested_full",
    "full_required",
    "independent_review_required",
)
IDENTITY_SOURCES = {"host_agent_adapter", "verification_gate_runtime"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{15,127}$")
EVIDENCE_SCHEMA_VERSION = "wuyong-independent-review-evidence/v1"
_TRUSTED_FACTORY_AUTHORITY = object()


@dataclass(frozen=True, slots=True)
class TrustedIndependentReviewContext:
    """Host-validated, process-local authority for one independent review.

    The object intentionally contains ``Path`` and an opaque authority token,
    so it is not a serialized transport contract. This is a trusted in-process
    boundary, not an external cryptographic attestation.
    """

    reviewer_id: str
    reviewer_source: str
    implementer_id: str
    implementer_source: str
    context_sha256: str
    git_diff_sha256: str
    task_diff_sha256: str
    scope_session_id: str
    changed_files: tuple[str, ...]
    evidence_id: str
    evidence_status: str
    evidence_owner_id: str
    evidence_owner_source: str
    review_result_sha256: str
    artifact_root: Path
    artifact_path: Path
    artifact_sha256: str
    repository_root: Path
    repository_identity: str
    project_slug: str
    task_identity: str
    host_receipt_digest: str
    receipt_digest: str
    _authority: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._authority is not _TRUSTED_FACTORY_AUTHORITY:
            raise TypeError("TrustedIndependentReviewContext requires host-only factory")


@dataclass(frozen=True, slots=True)
class ExpectedIndependentReviewBindings:
    repository_root: Path
    repository_identity: str
    project_slug: str
    task_identity: str
    scope_session_id: str
    git_diff_sha256: str
    task_diff_sha256: str
    changed_files: tuple[str, ...]
    review_result_sha256: str
    review_status: str


@dataclass(frozen=True, slots=True)
class _HostVerifierRegistration:
    canonical_artifact_root: Path
    repository_root: Path
    repository_identity: str
    project_slug: str
    task_identity: str
    scope_session_id: str


class HostReviewRegistry:
    """Host-owned, process-local registry for one repository/task binding.

    The registry is deliberately an object passed by the trusted host.  There is
    no module-global production registry and no serialized registration form.
    """

    __slots__ = ("_registration", "_verifiers")

    def __init__(
        self,
        *,
        canonical_artifact_root: Path,
        repository_root: Path,
        repository_identity: str,
        project_slug: str,
        task_identity: str,
        scope_session_id: str,
    ) -> None:
        artifact_root = canonical_artifact_root.resolve(strict=True)
        repo_root = repository_root.resolve(strict=True)
        if not artifact_root.is_dir():
            raise ValueError("canonical_artifact_root must be a directory")
        if not repo_root.is_dir():
            raise ValueError("repository_root must be a directory")
        if not HEX64.fullmatch(repository_identity):
            raise ValueError("repository_identity must be a lowercase SHA-256")
        if not project_slug:
            raise ValueError("project_slug is required")
        if not task_identity:
            raise ValueError("task_identity is required")
        if not SESSION_ID.fullmatch(scope_session_id):
            raise ValueError("scope_session_id is invalid")
        self._registration = _HostVerifierRegistration(
            canonical_artifact_root=artifact_root,
            repository_root=repo_root,
            repository_identity=repository_identity,
            project_slug=project_slug,
            task_identity=task_identity,
            scope_session_id=scope_session_id,
        )
        self._verifiers: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()

    def register(self, verifier: "HostReviewVerifier") -> None:
        if not isinstance(verifier, HostReviewVerifier):
            raise TypeError("verifier must implement HostReviewVerifier")
        registration = self._registration
        expected = {
            "canonical_artifact_root": registration.canonical_artifact_root,
            "repository_root": registration.repository_root,
            "repository_identity": registration.repository_identity,
            "project_slug": registration.project_slug,
            "task_identity": registration.task_identity,
            "scope_session_id": registration.scope_session_id,
        }
        for field, value in expected.items():
            if getattr(verifier, field) != value:
                raise ValueError(f"host verifier {field} does not match registry")
        self._verifiers[verifier] = registration

    def registration_for(
        self, verifier: object
    ) -> _HostVerifierRegistration | None:
        try:
            registration = self._verifiers.get(verifier)
        except (TypeError, ValueError):
            return None
        return (
            registration
            if isinstance(registration, _HostVerifierRegistration)
            else None
        )

    def __reduce__(self) -> Any:
        raise TypeError("HostReviewRegistry cannot be serialized")


def _registered_host_verifier(
    verifier: object,
    registry: HostReviewRegistry | None,
) -> _HostVerifierRegistration | None:
    """Read the explicit host-owned registry; serialized callers have none."""

    if not isinstance(registry, HostReviewRegistry):
        return None
    return registry.registration_for(verifier)


class HostReviewVerifier(ABC):
    """Trusted host adapter contract; no production default verifier exists."""

    def __init__(
        self,
        *,
        canonical_artifact_root: Path,
        repository_root: Path,
        repository_identity: str,
        project_slug: str,
        task_identity: str,
        scope_session_id: str,
    ) -> None:
        self._canonical_artifact_root = canonical_artifact_root
        self._repository_root = repository_root
        self._repository_identity = repository_identity
        self._project_slug = project_slug
        self._task_identity = task_identity
        self._scope_session_id = scope_session_id

    @property
    def canonical_artifact_root(self) -> Path:
        return self._canonical_artifact_root

    @property
    def repository_root(self) -> Path:
        return self._repository_root

    @property
    def repository_identity(self) -> str:
        return self._repository_identity

    @property
    def project_slug(self) -> str:
        return self._project_slug

    @property
    def task_identity(self) -> str:
        return self._task_identity

    @property
    def scope_session_id(self) -> str:
        return self._scope_session_id

    @abstractmethod
    def verify_and_issue_context(
        self,
        host_receipt: object,
        bindings: ExpectedIndependentReviewBindings,
    ) -> TrustedIndependentReviewContext:
        """Authenticate a host receipt and issue a context, or raise ValueError."""

    def _issue_context(
        self,
        *,
        bindings: ExpectedIndependentReviewBindings,
        reviewer_id: str,
        reviewer_source: str,
        implementer_id: str,
        implementer_source: str,
        context_sha256: str,
        evidence_id: str,
        evidence_status: str,
        evidence_owner_id: str,
        evidence_owner_source: str,
        artifact_path: Path,
        artifact_sha256: str,
        host_receipt_digest: str,
    ) -> TrustedIndependentReviewContext:
        payload = _receipt_payload(
            reviewer_id=reviewer_id,
            reviewer_source=reviewer_source,
            implementer_id=implementer_id,
            implementer_source=implementer_source,
            context_sha256=context_sha256,
            git_diff_sha256=bindings.git_diff_sha256,
            task_diff_sha256=bindings.task_diff_sha256,
            scope_session_id=bindings.scope_session_id,
            changed_files=bindings.changed_files,
            evidence_id=evidence_id,
            evidence_status=evidence_status,
            evidence_owner_id=evidence_owner_id,
            evidence_owner_source=evidence_owner_source,
            review_result_sha256_value=bindings.review_result_sha256,
            artifact_root=self.canonical_artifact_root,
            artifact_path=artifact_path,
            artifact_sha256=artifact_sha256,
            repository_root=bindings.repository_root,
            repository_identity=bindings.repository_identity,
            project_slug=bindings.project_slug,
            task_identity=bindings.task_identity,
            host_receipt_digest=host_receipt_digest,
        )
        return TrustedIndependentReviewContext(
            reviewer_id=reviewer_id,
            reviewer_source=reviewer_source,
            implementer_id=implementer_id,
            implementer_source=implementer_source,
            context_sha256=context_sha256,
            git_diff_sha256=bindings.git_diff_sha256,
            task_diff_sha256=bindings.task_diff_sha256,
            scope_session_id=bindings.scope_session_id,
            changed_files=bindings.changed_files,
            evidence_id=evidence_id,
            evidence_status=evidence_status,
            evidence_owner_id=evidence_owner_id,
            evidence_owner_source=evidence_owner_source,
            review_result_sha256=bindings.review_result_sha256,
            artifact_root=self.canonical_artifact_root,
            artifact_path=artifact_path,
            artifact_sha256=artifact_sha256,
            repository_root=bindings.repository_root,
            repository_identity=bindings.repository_identity,
            project_slug=bindings.project_slug,
            task_identity=bindings.task_identity,
            host_receipt_digest=host_receipt_digest,
            receipt_digest=_canonical_sha256(payload),
            _authority=_TRUSTED_FACTORY_AUTHORITY,
        )


def _canonical_sha256(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def review_result_sha256(global_review_result: Mapping[str, Any]) -> str:
    """Hash the review result without its recursively embedded provenance."""

    result = dict(global_review_result)
    result.pop("independent_review_provenance", None)
    return _canonical_sha256(result)


def fresh_minimal_context_sha256(
    *,
    git_diff_sha256: str,
    task_diff_sha256: str,
    scope_session_id: str,
    included_files: Sequence[str],
) -> str:
    return _canonical_sha256(
        {
            "source": "verification_gate_review_bundle",
            "git_diff_sha256": git_diff_sha256,
            "task_diff_sha256": task_diff_sha256,
            "scope_session_id": scope_session_id,
            "included_files": sorted(set(included_files)),
            "full_history_loaded": False,
            "raw_evidence_loaded_by_link_only": True,
        }
    )


def _is_symlink_or_reparse(path: Path) -> bool:
    try:
        metadata = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(metadata.st_mode):
        return True
    attributes = getattr(metadata, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(reparse_flag and attributes & reparse_flag)


def _resolve_artifact_path(artifact_root: Path, reference: str) -> tuple[Path, Path]:
    if not reference or "\\" in reference:
        raise ValueError("review_evidence_reference_invalid")
    relative = Path(reference)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("review_evidence_reference_outside_artifact_root")
    lexical_root = artifact_root.absolute()
    if any(
        ancestor.exists() and _is_symlink_or_reparse(ancestor)
        for ancestor in (lexical_root, *lexical_root.parents)
    ):
        raise ValueError("artifact_root_ancestor_symlink_or_reparse_forbidden")
    if not artifact_root.is_dir() or _is_symlink_or_reparse(artifact_root):
        raise ValueError("artifact_root_invalid_or_linked")
    current = artifact_root
    for part in relative.parts:
        current = current / part
        if not current.exists():
            raise ValueError("review_evidence_artifact_missing")
        if _is_symlink_or_reparse(current):
            raise ValueError("review_evidence_symlink_or_reparse_forbidden")
    resolved_root = artifact_root.resolve(strict=True)
    resolved_path = current.resolve(strict=True)
    try:
        resolved_path.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("review_evidence_reference_outside_artifact_root") from exc
    if not resolved_path.is_file():
        raise ValueError("review_evidence_artifact_not_file")
    return resolved_root, resolved_path


def _read_evidence_document(path: Path, expected_sha256: str) -> Mapping[str, Any]:
    content = path.read_bytes()
    if stable_sha256(content) != expected_sha256:
        raise ValueError("review_evidence_artifact_sha256_mismatch")
    try:
        document = json.loads(content.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("review_evidence_artifact_json_invalid") from exc
    if not isinstance(document, Mapping):
        raise ValueError("review_evidence_artifact_shape_invalid")
    return document


def stable_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_independent_review_evidence_document(
    *,
    evidence_id: str,
    reviewer_id: str,
    reviewer_source: str,
    owner_id: str,
    owner_source: str,
    context_sha256: str,
    git_diff_sha256: str,
    task_diff_sha256: str,
    scope_session_id: str,
    review_result_sha256_value: str,
    status: str,
) -> dict[str, Any]:
    return {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "evidence_id": evidence_id,
        "reviewer_identity": {"id": reviewer_id, "source": reviewer_source},
        "owner_identity": {"id": owner_id, "source": owner_source},
        "context_sha256": context_sha256,
        "git_diff_sha256": git_diff_sha256,
        "task_diff_sha256": task_diff_sha256,
        "scope_session_id": scope_session_id,
        "review_result_sha256": review_result_sha256_value,
        "status": status,
    }


def _receipt_payload(
    *,
    reviewer_id: str,
    reviewer_source: str,
    implementer_id: str,
    implementer_source: str,
    context_sha256: str,
    git_diff_sha256: str,
    task_diff_sha256: str,
    scope_session_id: str,
    changed_files: Sequence[str],
    evidence_id: str,
    evidence_status: str,
    evidence_owner_id: str,
    evidence_owner_source: str,
    review_result_sha256_value: str,
    artifact_root: Path,
    artifact_path: Path,
    artifact_sha256: str,
    repository_root: Path,
    repository_identity: str,
    project_slug: str,
    task_identity: str,
    host_receipt_digest: str,
) -> dict[str, Any]:
    return {
        "authority": "verification_gate_host_factory/v1",
        "reviewer_identity": {"id": reviewer_id, "source": reviewer_source},
        "implementer_identity": {"id": implementer_id, "source": implementer_source},
        "context_sha256": context_sha256,
        "git_diff_sha256": git_diff_sha256,
        "task_diff_sha256": task_diff_sha256,
        "scope_session_id": scope_session_id,
        "changed_files": sorted(set(changed_files)),
        "evidence_id": evidence_id,
        "evidence_status": evidence_status,
        "evidence_owner": {
            "id": evidence_owner_id,
            "source": evidence_owner_source,
        },
        "review_result_sha256": review_result_sha256_value,
        "artifact_root": str(artifact_root),
        "artifact_reference": artifact_path.relative_to(artifact_root).as_posix(),
        "artifact_sha256": artifact_sha256,
        "repository_root": str(repository_root),
        "repository_identity": repository_identity,
        "project_slug": project_slug,
        "task_identity": task_identity,
        "host_receipt_digest": host_receipt_digest,
    }


def normalize_independent_review_requirement(
    package: Mapping[str, Any],
) -> dict[str, Any]:
    """Normalize legacy booleans as upgrade-only signals with provenance."""

    sources: list[str] = []
    if package.get("independent_review_required") is True:
        sources.append("independent_review_required")
    options = package.get("global_review_options")
    options = options if isinstance(options, Mapping) else {}
    sources.extend(
        f"global_review_options.{field}"
        for field in TRIGGER_FIELDS
        if options.get(field) is True
    )
    return {
        "required": bool(sources),
        "normalization_sources": sources,
    }


def independent_review_required(package: Mapping[str, Any]) -> bool:
    """Compatibility projection for callers that only consume the boolean."""

    return bool(normalize_independent_review_requirement(package)["required"])


def _identity(value: Any, prefix: str, reasons: list[str]) -> tuple[str, str]:
    if not isinstance(value, Mapping):
        reasons.append(f"{prefix}_identity_missing")
        return "", ""
    identity = str(value.get("id") or "").strip()
    source = str(value.get("source") or "").strip()
    if set(value) - {"id", "source"}:
        reasons.append(f"{prefix}_identity_unexpected_fields")
    if not identity:
        reasons.append(f"{prefix}_identity_missing")
    if source not in IDENTITY_SOURCES:
        reasons.append(f"{prefix}_identity_source_untrusted")
    return identity, source


def _valid_repo_path(path: str) -> bool:
    parts = path.split("/")
    return bool(path) and "\\" not in path and not path.startswith("/") and ".." not in parts


def _reject_unexpected_fields(
    value: Mapping[str, Any],
    allowed: set[str],
    reason: str,
    reasons: list[str],
) -> None:
    if set(value) - allowed:
        reasons.append(reason)


def validate_serialized_independent_review_provenance(
    provenance: Any,
    *,
    required: bool,
    expected_git_diff_sha256: str,
    expected_task_diff_sha256: str,
    expected_scope_session_id: str,
    expected_changed_files: Sequence[str],
    expected_review_result_sha256: str,
    expected_review_status: str,
) -> dict[str, Any]:
    """Validate serialized structure without granting completion authority."""

    if not required and provenance is None:
        return {
            "schema_version": VALIDATION_SCHEMA_VERSION,
            "required": False,
            "status": "not_provided_untrusted",
            "schema_valid": True,
            "authority": "none",
            "pass_eligible": False,
            "reasons": [],
        }

    reasons: list[str] = []
    if not isinstance(provenance, Mapping):
        return {
            "schema_version": VALIDATION_SCHEMA_VERSION,
            "required": required,
            "status": "schema_invalid_untrusted",
            "schema_valid": False,
            "authority": "none",
            "pass_eligible": False,
            "reasons": ["independent_review_provenance_missing"],
        }

    if provenance.get("schema_version") != PROVENANCE_SCHEMA_VERSION:
        reasons.append("provenance_schema_version_invalid")
    _reject_unexpected_fields(
        provenance,
        {
            "schema_version",
            "reviewer_identity",
            "implementer_identity",
            "fresh_minimal_context",
            "fixed_diff",
            "review_evidence",
        },
        "provenance_unexpected_fields",
        reasons,
    )
    reviewer_id, reviewer_source = _identity(
        provenance.get("reviewer_identity"), "reviewer", reasons
    )
    implementer_id, implementer_source = _identity(
        provenance.get("implementer_identity"), "implementer", reasons
    )
    if reviewer_id and implementer_id and reviewer_id == implementer_id:
        reasons.append("reviewer_not_independent")
    if provenance.get("relationship") is not None or provenance.get("independent") is not None:
        reasons.append("caller_relationship_assertion_forbidden")

    fixed_diff = provenance.get("fixed_diff")
    if not isinstance(fixed_diff, Mapping):
        reasons.append("fixed_diff_provenance_missing")
        fixed_diff = {}
    _reject_unexpected_fields(
        fixed_diff,
        {"source", "git_diff_sha256", "task_diff_sha256", "scope_session_id"},
        "fixed_diff_unexpected_fields",
        reasons,
    )
    if fixed_diff.get("source") != "fixed_git_diff":
        reasons.append("fixed_diff_source_invalid")
    if not HEX64.fullmatch(expected_git_diff_sha256):
        reasons.append("expected_git_diff_sha256_invalid")
    elif fixed_diff.get("git_diff_sha256") != expected_git_diff_sha256:
        reasons.append("git_diff_sha256_mismatch")
    if not HEX64.fullmatch(expected_task_diff_sha256):
        reasons.append("expected_task_diff_sha256_invalid")
    elif fixed_diff.get("task_diff_sha256") != expected_task_diff_sha256:
        reasons.append("task_diff_sha256_mismatch")
    if not SESSION_ID.fullmatch(expected_scope_session_id):
        reasons.append("expected_scope_session_id_invalid")
    elif fixed_diff.get("scope_session_id") != expected_scope_session_id:
        reasons.append("scope_session_id_mismatch")

    context = provenance.get("fresh_minimal_context")
    if not isinstance(context, Mapping):
        reasons.append("fresh_minimal_context_missing")
        context = {}
    _reject_unexpected_fields(
        context,
        {
            "source",
            "context_sha256",
            "included_files",
            "full_history_loaded",
            "raw_evidence_loaded_by_link_only",
        },
        "fresh_minimal_context_unexpected_fields",
        reasons,
    )
    if context.get("source") != "verification_gate_review_bundle":
        reasons.append("fresh_minimal_context_source_invalid")
    if context.get("full_history_loaded") is not False:
        reasons.append("fresh_minimal_context_loaded_full_history")
    if context.get("raw_evidence_loaded_by_link_only") is not True:
        reasons.append("fresh_minimal_context_raw_evidence_not_link_only")
    supplied_files = context.get("included_files")
    expected_files = sorted(set(expected_changed_files))
    if (
        not isinstance(supplied_files, list)
        or any(not isinstance(path, str) or not _valid_repo_path(path) for path in supplied_files)
        or sorted(set(supplied_files)) != expected_files
    ):
        reasons.append("fresh_minimal_context_files_mismatch")
    expected_context_sha256 = fresh_minimal_context_sha256(
        git_diff_sha256=expected_git_diff_sha256,
        task_diff_sha256=expected_task_diff_sha256,
        scope_session_id=expected_scope_session_id,
        included_files=expected_files,
    )
    if context.get("context_sha256") != expected_context_sha256:
        reasons.append("fresh_minimal_context_sha256_mismatch")

    evidence = provenance.get("review_evidence")
    if not isinstance(evidence, Mapping):
        reasons.append("review_evidence_missing")
        evidence = {}
    _reject_unexpected_fields(
        evidence,
        {
            "evidence_id",
            "reference",
            "owner_id",
            "owner_source",
            "review_result_sha256",
            "artifact_sha256",
            "status",
        },
        "review_evidence_unexpected_fields",
        reasons,
    )
    if not str(evidence.get("evidence_id") or "").strip():
        reasons.append("review_evidence_id_missing")
    if not str(evidence.get("reference") or "").strip():
        reasons.append("review_evidence_reference_missing")
    if evidence.get("owner_id") != reviewer_id or evidence.get("owner_source") != reviewer_source:
        reasons.append("review_evidence_owner_mismatch")
    if evidence.get("review_result_sha256") != expected_review_result_sha256:
        reasons.append("review_evidence_result_sha256_mismatch")
    if not HEX64.fullmatch(str(evidence.get("artifact_sha256") or "")):
        reasons.append("review_evidence_artifact_sha256_invalid")
    if evidence.get("status") != expected_review_status or expected_review_status != "pass":
        reasons.append("review_evidence_status_not_pass")

    reasons = sorted(set(reasons))
    schema_valid = not reasons
    return {
        "schema_version": VALIDATION_SCHEMA_VERSION,
        "required": required,
        "status": (
            "schema_valid_untrusted" if schema_valid else "schema_invalid_untrusted"
        ),
        "schema_valid": schema_valid,
        "authority": "none",
        "pass_eligible": False,
        "reasons": reasons,
        "reviewer_identity": {
            "id": reviewer_id,
            "source": reviewer_source,
        },
        "implementer_identity": {
            "id": implementer_id,
            "source": implementer_source,
        },
        "expected_context_sha256": expected_context_sha256,
        "expected_review_result_sha256": expected_review_result_sha256,
    }


def validate_independent_review_provenance(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Deprecated untrusted wrapper; never a completion decision."""

    result = validate_serialized_independent_review_provenance(*args, **kwargs)
    return {**result, "deprecated_untrusted": True, "pass_eligible": False}


def create_trusted_independent_review_context(*args: Any, **kwargs: Any) -> None:
    """Disabled compatibility symbol; serialized callers cannot mint authority."""

    del args, kwargs
    raise RuntimeError("public_context_factory_disabled")


def validate_trusted_independent_review_context(
    trusted_context: Any,
    *,
    required: bool,
    expected_git_diff_sha256: str,
    expected_task_diff_sha256: str,
    expected_scope_session_id: str,
    expected_changed_files: Sequence[str],
    expected_review_result_sha256: str,
    expected_review_status: str,
    expected_repository_root: Path,
    expected_repository_identity: str,
    expected_project_slug: str,
    expected_task_identity: str,
    expected_artifact_root: Path,
) -> dict[str, Any]:
    if not required:
        return {
            "schema_version": VALIDATION_SCHEMA_VERSION,
            "required": False,
            "status": "not_required",
            "pass_eligible": True,
            "reasons": [],
            "authority": "not_required",
        }
    if trusted_context is None:
        return {
            "schema_version": VALIDATION_SCHEMA_VERSION,
            "required": True,
            "status": "inconclusive",
            "pass_eligible": False,
            "reasons": ["trusted_independent_review_context_missing"],
            "authority": "missing",
        }
    if (
        not isinstance(trusted_context, TrustedIndependentReviewContext)
        or trusted_context._authority is not _TRUSTED_FACTORY_AUTHORITY
    ):
        return {
            "schema_version": VALIDATION_SCHEMA_VERSION,
            "required": True,
            "status": "inconclusive",
            "pass_eligible": False,
            "reasons": ["trusted_independent_review_context_untrusted"],
            "authority": "untrusted",
        }

    context = trusted_context
    reasons: list[str] = []
    if context.reviewer_id == context.implementer_id:
        reasons.append("reviewer_not_independent")
    if context.git_diff_sha256 != expected_git_diff_sha256:
        reasons.append("git_diff_sha256_mismatch")
    if context.task_diff_sha256 != expected_task_diff_sha256:
        reasons.append("task_diff_sha256_mismatch")
    if context.scope_session_id != expected_scope_session_id:
        reasons.append("scope_session_id_mismatch")
    if list(context.changed_files) != sorted(set(expected_changed_files)):
        reasons.append("fresh_minimal_context_files_mismatch")
    if context.review_result_sha256 != expected_review_result_sha256:
        reasons.append("review_evidence_result_sha256_mismatch")
    if context.repository_root != expected_repository_root:
        reasons.append("repository_root_binding_mismatch")
    if context.repository_identity != expected_repository_identity:
        reasons.append("repository_identity_binding_mismatch")
    if context.project_slug != expected_project_slug:
        reasons.append("project_slug_binding_mismatch")
    if context.task_identity != expected_task_identity:
        reasons.append("task_identity_binding_mismatch")
    if context.artifact_root != expected_artifact_root:
        reasons.append("artifact_root_binding_mismatch")
    if context.evidence_status != expected_review_status or expected_review_status != "pass":
        reasons.append("review_evidence_status_not_pass")
    if (
        context.evidence_owner_id != context.reviewer_id
        or context.evidence_owner_source != context.reviewer_source
    ):
        reasons.append("review_evidence_owner_mismatch")

    try:
        reference = context.artifact_path.relative_to(context.artifact_root).as_posix()
        resolved_root, resolved_path = _resolve_artifact_path(
            context.artifact_root, reference
        )
        if resolved_root != context.artifact_root or resolved_path != context.artifact_path:
            reasons.append("review_evidence_artifact_path_changed")
        document = _read_evidence_document(resolved_path, context.artifact_sha256)
        expected_document = build_independent_review_evidence_document(
            evidence_id=context.evidence_id,
            reviewer_id=context.reviewer_id,
            reviewer_source=context.reviewer_source,
            owner_id=context.evidence_owner_id,
            owner_source=context.evidence_owner_source,
            context_sha256=context.context_sha256,
            git_diff_sha256=context.git_diff_sha256,
            task_diff_sha256=context.task_diff_sha256,
            scope_session_id=context.scope_session_id,
            review_result_sha256_value=context.review_result_sha256,
            status=context.evidence_status,
        )
        if dict(document) != expected_document:
            reasons.append("review_evidence_artifact_content_mismatch")
    except (OSError, ValueError) as exc:
        reasons.append(str(exc))

    try:
        receipt_payload = _receipt_payload(
            reviewer_id=context.reviewer_id,
            reviewer_source=context.reviewer_source,
            implementer_id=context.implementer_id,
            implementer_source=context.implementer_source,
            context_sha256=context.context_sha256,
            git_diff_sha256=context.git_diff_sha256,
            task_diff_sha256=context.task_diff_sha256,
            scope_session_id=context.scope_session_id,
            changed_files=context.changed_files,
            evidence_id=context.evidence_id,
            evidence_status=context.evidence_status,
            evidence_owner_id=context.evidence_owner_id,
            evidence_owner_source=context.evidence_owner_source,
            review_result_sha256_value=context.review_result_sha256,
            artifact_root=context.artifact_root,
            artifact_path=context.artifact_path,
            artifact_sha256=context.artifact_sha256,
            repository_root=context.repository_root,
            repository_identity=context.repository_identity,
            project_slug=context.project_slug,
            task_identity=context.task_identity,
            host_receipt_digest=context.host_receipt_digest,
        )
        if context.receipt_digest != _canonical_sha256(receipt_payload):
            reasons.append("trusted_independent_review_receipt_digest_mismatch")
    except (OSError, ValueError):
        reasons.append("trusted_independent_review_receipt_binding_invalid")

    reasons = sorted(set(reasons))
    return {
        "schema_version": VALIDATION_SCHEMA_VERSION,
        "required": True,
        "status": "pass" if not reasons else "inconclusive",
        "pass_eligible": not reasons,
        "reasons": reasons,
        "authority": "trusted_in_process_host_factory",
        "receipt_digest": context.receipt_digest,
        "artifact_sha256": context.artifact_sha256,
        "reviewer_identity": {
            "id": context.reviewer_id,
            "source": context.reviewer_source,
        },
        "implementer_identity": {
            "id": context.implementer_id,
            "source": context.implementer_source,
        },
    }
