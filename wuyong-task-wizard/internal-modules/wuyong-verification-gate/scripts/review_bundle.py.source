#!/usr/bin/env python3
"""Bind global and Task/Scope reviews to one fixed Git diff.

The bundle owns Git evidence construction.  Semantic reviewers may annotate
generated hunks, but cannot manufacture their fingerprints or task-diff
identity.  The two review directions remain independent and are merged only by
the pass-eligibility rule.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Mapping


WIZARD_ROOT = Path(__file__).resolve().parents[3]
SCOPE_RUNTIME_ROOT = WIZARD_ROOT / "internal-runtime" / "scope-lock"


def _load_source_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical runtime source: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_scope_guard() -> Any:
    """Load the canonical Scope owner, reusing the active Runtime instance."""

    existing = sys.modules.get("wuyong_scope_guard")
    if existing is not None:
        return existing
    _load_source_module(
        "wuyong_git_scope", SCOPE_RUNTIME_ROOT / "git_scope.py.source"
    )
    return _load_source_module(
        "wuyong_scope_guard", SCOPE_RUNTIME_ROOT / "scope_guard.py.source"
    )


def stable_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run_git(repository_root: Path, args: list[str], *, binary: bool = False) -> bytes:
    completed = subprocess.run(
        ["git", *args],
        cwd=repository_root,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed: "
            f"{completed.stderr.decode('utf-8', errors='replace').strip()}"
        )
    return completed.stdout if binary else completed.stdout


def load_task_scope_review():
    path = Path(__file__).with_name("task_scope_review.py")
    spec = importlib.util.spec_from_file_location("wuyong_task_scope_review", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_independent_review_provenance():
    import independent_review_provenance

    return independent_review_provenance


def target_diff_args(review_target: Mapping[str, Any]) -> tuple[list[str], str]:
    kind = str(review_target.get("kind") or "local")
    if kind != "local":
        raise ValueError("review_target.kind must be local")
    return ["diff", "--no-ext-diff", "--unified=3", "--binary", "HEAD", "--"], kind


def file_bytes(repository_root: Path, revision: str | None, path: str) -> bytes:
    if revision is None:
        candidate = repository_root / path
        return candidate.read_bytes() if candidate.is_file() else b""
    completed = subprocess.run(
        ["git", "show", f"{revision}:{path}"],
        cwd=repository_root,
        capture_output=True,
        check=False,
    )
    return completed.stdout if completed.returncode == 0 else b""


_QUOTED_GIT_PATH = re.compile(r'"(?:[^"\\]|\\.)*"')
_FILE_LEVEL_DIFF_PREFIXES = (
    "old mode ",
    "new mode ",
    "new file mode ",
    "deleted file mode ",
    "Binary files ",
    "GIT binary patch",
)


def _decode_git_path(value: str) -> str:
    raw = value.rstrip("\r\n")
    if raw.startswith('"'):
        if not _QUOTED_GIT_PATH.fullmatch(raw):
            return ""
        try:
            decoded = ast.literal_eval(raw)
        except (SyntaxError, ValueError):
            return ""
        if not isinstance(decoded, str):
            return ""
        try:
            # Git C-quotes non-ASCII UTF-8 bytes as octal escapes.  Recover the
            # original Unicode spelling when every decoded code point is a byte.
            raw = decoded.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            raw = decoded
    return raw


def _normalize_diff_path(value: str) -> str:
    raw = unicodedata.normalize("NFC", value.strip()).replace("\\", "/")
    if (
        not raw
        or "\x00" in raw
        or any(ord(character) < 32 or ord(character) == 127 for character in raw)
        or raw.startswith("/")
        or re.match(r"^[A-Za-z]:", raw)
        or "://" in raw
    ):
        return ""
    parts = PurePosixPath(raw).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        return ""
    return "/".join(parts)


def _prefixed_diff_path(value: str, prefix: str) -> str:
    decoded = _decode_git_path(value)
    if not decoded.startswith(prefix):
        return ""
    return _normalize_diff_path(decoded[len(prefix):])


def _diff_header_paths(line: str) -> tuple[str, str]:
    payload = line.removeprefix("diff --git ").rstrip("\r\n")
    quoted = re.fullmatch(
        rf"({_QUOTED_GIT_PATH.pattern}) ({_QUOTED_GIT_PATH.pattern})",
        payload,
    )
    if quoted:
        return (
            _prefixed_diff_path(quoted.group(1), "a/"),
            _prefixed_diff_path(quoted.group(2), "b/"),
        )
    if not payload.startswith("a/"):
        return "", ""
    candidates: list[tuple[str, str]] = []
    offset = 0
    while True:
        separator = payload.find(" b/", offset)
        if separator < 0:
            break
        source = _normalize_diff_path(payload[2:separator])
        target = _normalize_diff_path(payload[separator + 3:])
        if source and target:
            candidates.append((source, target))
        offset = separator + 1
    matching = [candidate for candidate in candidates if candidate[0] == candidate[1]]
    if matching:
        return matching[-1]
    if len(candidates) == 1:
        return candidates[0]
    return "", ""


def _metadata_diff_path(line: str, prefix: str) -> str:
    return _normalize_diff_path(_decode_git_path(line[len(prefix):]))


def split_diff_hunks(diff_text: str) -> list[tuple[str, str]]:
    """Return text hunks plus file-level evidence for every valid diff section."""

    result: list[tuple[str, str]] = []
    section: dict[str, Any] | None = None
    current_hunk: list[str] = []

    def finish_hunk() -> None:
        nonlocal current_hunk
        if section is not None and current_hunk:
            section["hunks"].append("".join(current_hunk))
        current_hunk = []

    def set_relation_path(key: str, path: str) -> None:
        if section is None:
            return
        if not path or section.get(key) is not None:
            section["invalid"] = True
            return
        section[key] = path

    def finish_section() -> None:
        nonlocal section
        finish_hunk()
        if section is None or section["invalid"]:
            section = None
            return
        source = section["source"]
        target = section["target"]
        if not source or not target:
            section = None
            return
        rename_from = section.get("rename_from")
        rename_to = section.get("rename_to")
        copy_from = section.get("copy_from")
        copy_to = section.get("copy_to")
        if any(value is not None for value in (rename_from, rename_to)):
            if (
                not rename_from
                or not rename_to
                or copy_from is not None
                or copy_to is not None
                or source != rename_from
                or target != rename_to
            ):
                section = None
                return
            paths = [rename_from, rename_to]
        elif any(value is not None for value in (copy_from, copy_to)):
            if (
                not copy_from
                or not copy_to
                or source != copy_from
                or target != copy_to
            ):
                section = None
                return
            # A copy changes only the target.  The source path is useful
            # metadata, but adding it to changed_files would disagree with
            # Git/Scope and make a valid copy look like an extra modification.
            paths = [copy_to]
        elif source == target:
            paths = [target]
        else:
            section = None
            return

        metadata = "".join(section["metadata"])
        hunks = list(section["hunks"])
        file_level_change = bool(rename_from or copy_from) or any(
            line.startswith(_FILE_LEVEL_DIFF_PREFIXES)
            for line in section["metadata"]
        )
        if hunks:
            result.extend((target, hunk) for hunk in hunks)
            if file_level_change:
                result.extend(
                    (path, metadata) for path in dict.fromkeys(paths)
                )
        elif file_level_change:
            result.extend((path, metadata) for path in dict.fromkeys(paths))
        section = None

    for line in diff_text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            finish_section()
            source, target = _diff_header_paths(line)
            section = {
                "source": source,
                "target": target,
                "metadata": [line],
                "hunks": [],
                "rename_from": None,
                "rename_to": None,
                "copy_from": None,
                "copy_to": None,
                "invalid": not source or not target,
            }
        elif section is None:
            continue
        elif line.startswith("@@ "):
            finish_hunk()
            current_hunk = [line]
        elif current_hunk:
            current_hunk.append(line)
        else:
            section["metadata"].append(line)
            for prefix, key in (
                ("rename from ", "rename_from"),
                ("rename to ", "rename_to"),
                ("copy from ", "copy_from"),
                ("copy to ", "copy_to"),
            ):
                if line.startswith(prefix):
                    set_relation_path(key, _metadata_diff_path(line, prefix))
                    break
    finish_section()
    return result


def synthetic_untracked_hunk(repository_root: Path, path: str) -> str:
    content = file_bytes(repository_root, None, path).decode("utf-8", errors="replace")
    lines = content.splitlines(keepends=True)
    header = f"@@ -0,0 +1,{len(lines)} @@\n"
    return header + "".join(
        "+" + line if line.endswith("\n") else "+" + line + "\n"
        for line in lines
    )


def build_diff_evidence(
    repository_root: Path,
    review_target: Mapping[str, Any],
    *,
    authoritative_task_diff_sha256: str,
) -> dict[str, Any]:
    repository_root = repository_root.resolve(strict=True)
    args, kind = target_diff_args(review_target)
    diff_bytes = run_git(repository_root, args, binary=True)
    diff_text = diff_bytes.decode("utf-8", errors="replace")
    hunks = split_diff_hunks(diff_text)
    if kind == "local":
        untracked = run_git(
            repository_root,
            ["ls-files", "--others", "--exclude-standard", "-z"],
            binary=True,
        ).decode("utf-8", errors="surrogateescape")
        for path in [item for item in untracked.split("\0") if item]:
            hunks.append((path, synthetic_untracked_hunk(repository_root, path)))
    before_revision = "HEAD"
    records: list[dict[str, Any]] = []
    for path, content in hunks:
        before = file_bytes(repository_root, before_revision, path)
        after = file_bytes(repository_root, None, path)
        content_sha = stable_sha256(content.encode("utf-8"))
        hunk_id = "hunk-" + stable_sha256(
            path.encode("utf-8") + b"\0" + content.encode("utf-8")
        )[:16]
        records.append(
            {
                "file": path,
                "hunk_id": hunk_id,
                "task_diff_sha256": authoritative_task_diff_sha256,
                "file_before_fingerprint": stable_sha256(before),
                "file_after_fingerprint": stable_sha256(after),
                "hunk_content_sha256": content_sha,
            }
        )
    return {
        "source": "fixed_git_diff",
        "review_target": dict(review_target),
        "git_diff_sha256": stable_sha256(diff_bytes),
        "task_diff_sha256": authoritative_task_diff_sha256,
        "changed_files": sorted({item["file"] for item in records}),
        "hunks": records,
    }


def scope_task_diff_sha256(scope_audit: Mapping[str, Any]) -> str:
    value = str(scope_audit.get("task_diff_sha256") or "").strip().lower()
    if value:
        return value
    actual_diff = scope_audit.get("actual_diff")
    if isinstance(actual_diff, Mapping):
        return str(actual_diff.get("task_diff_sha256") or "").strip().lower()
    return ""


def _lower_hex(value: Any, length: int) -> bool:
    text = str(value or "").strip()
    return (
        len(text) == length
        and text == text.lower()
        and all(character in "0123456789abcdef" for character in text)
    )


def _scope_repository_identity(repository_root: Path) -> str:
    canonical_root = repository_root.resolve(strict=True)
    material = str(canonical_root).casefold() if os.name == "nt" else str(canonical_root)
    return stable_sha256(
        json.dumps(
            material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    )


def _task_binding_from_scope_audit(
    scope_audit: Mapping[str, Any],
) -> dict[str, Any]:
    contract = scope_audit.get("scope_contract")
    kernel = contract.get("task_scope_kernel") if isinstance(contract, Mapping) else None
    if not isinstance(kernel, Mapping):
        raise ValueError("Scope audit task kernel is missing")
    kernel_sha256 = str(kernel.get("kernel_sha256") or "").strip().lower()
    goal = str(kernel.get("primary_goal") or "").strip()
    acceptance = kernel.get("user_acceptance")
    if (
        not kernel_sha256.startswith("sha256:")
        or not _lower_hex(kernel_sha256[7:], 64)
        or not goal
        or not isinstance(acceptance, list)
        or not all(
            isinstance(item, Mapping)
            and set(item) == {"id", "criterion"}
            and str(item.get("id") or "").strip()
            and str(item.get("criterion") or "").strip()
            for item in acceptance
        )
    ):
        raise ValueError("Scope audit task binding is invalid")
    return {
        "task_kernel_sha256": kernel_sha256,
        "expected_primary_goal": goal,
        "expected_acceptance_criteria": [dict(item) for item in acceptance],
    }


def _strict_scope_replay_inputs(
    claimed_scope_audit: Mapping[str, Any],
    *,
    repository_root: Path,
    session_id: str,
) -> dict[str, Any]:
    marker = object()
    raw = claimed_scope_audit.get("scope_review_inputs", marker)
    derived_binding = _task_binding_from_scope_audit(claimed_scope_audit)
    if raw is marker:
        legacy_map = claimed_scope_audit.get("change_scope_map", [])
        if not isinstance(legacy_map, list) or not all(
            isinstance(item, Mapping) for item in legacy_map
        ):
            raise ValueError("legacy Scope audit change_scope_map is invalid")
        if any(item.get("reason") == "required_support" for item in legacy_map):
            raise ValueError(
                "legacy Scope audit with required_support has no replayable inputs"
            )
        raw = {
            "claimed_changed_files": claimed_scope_audit.get(
                "claimed_changed_files", []
            ),
            "change_scope_map": legacy_map,
            "support_evidence_catalog": {},
        }
    elif not isinstance(raw, Mapping):
        raise ValueError("scope_review_inputs must be an object")

    version = raw.get("schema_version")
    if version is None:
        required = {
            "claimed_changed_files",
            "change_scope_map",
            "support_evidence_catalog",
        }
        if set(raw) != required:
            raise ValueError("legacy scope_review_inputs fields are invalid")
        task_binding = derived_binding
    else:
        required = {
            "schema_version",
            "audit_phase",
            "scope_session_id",
            "scope_contract_sha256",
            "repository_identity_sha256",
            "task_binding",
            "claimed_changed_files",
            "change_scope_map",
            "support_evidence_catalog",
        }
        if set(raw) != required:
            raise ValueError("scope_review_inputs fields are invalid")
        if version != "wuyong-scope-review-input/v1":
            raise ValueError("scope_review_inputs schema version is unsupported")
        if raw.get("audit_phase") != "pre_verification":
            raise ValueError("scope_review_inputs must bind pre_verification")
        if str(raw.get("scope_session_id") or "").strip().lower() != session_id:
            raise ValueError("scope_review_inputs Scope Session does not match")
        contract_hash = str(raw.get("scope_contract_sha256") or "").strip().lower()
        if not _lower_hex(contract_hash, 64) or contract_hash != str(
            claimed_scope_audit.get("scope_contract_sha256") or ""
        ).strip().lower():
            raise ValueError("scope_review_inputs Scope contract does not match")
        repository_identity = str(
            raw.get("repository_identity_sha256") or ""
        ).strip().lower()
        if (
            not _lower_hex(repository_identity, 64)
            or repository_identity != _scope_repository_identity(repository_root)
            or repository_identity
            != str(
                claimed_scope_audit.get("repository_identity_sha256") or ""
            ).strip().lower()
        ):
            raise ValueError("scope_review_inputs repository does not match")
        raw_binding = raw.get("task_binding")
        if not isinstance(raw_binding, Mapping) or set(raw_binding) != {
            "task_kernel_sha256",
            "expected_primary_goal",
            "expected_acceptance_criteria",
        }:
            raise ValueError("scope_review_inputs task binding fields are invalid")
        task_binding = {
            "task_kernel_sha256": str(
                raw_binding.get("task_kernel_sha256") or ""
            ).strip().lower(),
            "expected_primary_goal": str(
                raw_binding.get("expected_primary_goal") or ""
            ).strip(),
            "expected_acceptance_criteria": raw_binding.get(
                "expected_acceptance_criteria"
            ),
        }
        if task_binding != derived_binding:
            raise ValueError("scope_review_inputs task binding does not match")

    claimed_files = raw.get("claimed_changed_files")
    change_map = raw.get("change_scope_map")
    catalog = raw.get("support_evidence_catalog")
    if not isinstance(claimed_files, list) or not all(
        isinstance(item, str) for item in claimed_files
    ):
        raise ValueError("scope_review_inputs claimed_changed_files is invalid")
    if not isinstance(change_map, list) or not all(
        isinstance(item, Mapping) for item in change_map
    ):
        raise ValueError("scope_review_inputs change_scope_map is invalid")
    if not isinstance(catalog, Mapping) or not all(
        isinstance(key, str) and isinstance(value, Mapping)
        for key, value in catalog.items()
    ):
        raise ValueError("scope_review_inputs support_evidence_catalog is invalid")
    return {
        "claimed_changed_files": list(claimed_files),
        "change_scope_map": [dict(item) for item in change_map],
        "support_evidence_catalog": {
            str(key): dict(value) for key, value in catalog.items()
        },
        "task_binding": task_binding,
    }


def resolve_trusted_scope_audit(
    claimed_scope_audit: Mapping[str, Any],
    *,
    repository_root: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Recompute one live Scope audit through the canonical Scope owner.

    Serialized Scope fields remain diagnostic claims.  They cannot authorize a
    review bundle, because a caller could otherwise choose both the diff digest
    and the changed-file set that the independent-review receipt binds.
    """

    reasons: list[str] = []
    claim_mismatches: list[str] = []
    diagnostic_error = ""
    session_id = str(claimed_scope_audit.get("scope_session_id") or "").strip().lower()
    if not _lower_hex(session_id, 32):
        reasons.append("current Scope session is missing or invalid")
    resolved: Any = None
    if _lower_hex(session_id, 32):
        try:
            replay_inputs = _strict_scope_replay_inputs(
                claimed_scope_audit,
                repository_root=repository_root,
                session_id=session_id,
            )
            resolved = load_scope_guard().audit_diff(
                session_id,
                claimed_changed_files=replay_inputs["claimed_changed_files"],
                change_scope_map=replay_inputs["change_scope_map"],
                support_evidence_catalog=replay_inputs[
                    "support_evidence_catalog"
                ],
                scope_contract_sha256=str(
                    claimed_scope_audit.get("scope_contract_sha256") or ""
                ),
                phase="pre_verification",
                expected_repository_root=repository_root,
                expected_primary_goal=replay_inputs["task_binding"][
                    "expected_primary_goal"
                ],
                expected_acceptance_criteria=replay_inputs["task_binding"][
                    "expected_acceptance_criteria"
                ],
                require_verification_binding=True,
            )
        except Exception as exc:
            reasons.append("canonical live Scope audit could not be recomputed")
            diagnostic_error = f"{type(exc).__name__}: {exc}"
    if not isinstance(resolved, Mapping):
        if _lower_hex(session_id, 32) and not reasons:
            reasons.append("canonical Scope owner did not return a live audit")
        trusted: dict[str, Any] = {}
    else:
        trusted = dict(resolved)

    if trusted:
        if str(trusted.get("scope_session_id") or "").strip().lower() != session_id:
            reasons.append("live Scope audit belongs to another session")
        if trusted.get("status") != "in_scope":
            reasons.append("live Scope audit is not in scope")
        verification_binding = trusted.get("verification_session_binding")
        if (
            not isinstance(verification_binding, Mapping)
            or verification_binding.get("status") != "bound"
            or verification_binding.get("matches") is not True
        ):
            reasons.append("live Scope audit is not bound to the current task")
        trusted_identity = str(
            trusted.get("repository_identity_sha256") or ""
        ).strip().lower()
        if trusted_identity != _scope_repository_identity(repository_root):
            reasons.append("live Scope audit belongs to another repository")

        trusted_contract = str(trusted.get("scope_contract_sha256") or "").strip()
        claimed_contract = str(
            claimed_scope_audit.get("scope_contract_sha256") or ""
        ).strip()
        if claimed_contract != trusted_contract:
            claim_mismatches.append(
                "serialized and live Scope contracts do not match"
            )

        trusted_diff = scope_task_diff_sha256(trusted)
        claimed_diff = scope_task_diff_sha256(claimed_scope_audit)
        if not _lower_hex(trusted_diff, 64):
            reasons.append("live Scope task diff is missing or invalid")
        if claimed_diff != trusted_diff:
            claim_mismatches.append(
                "serialized and live Scope task diffs do not match"
            )
        trusted_actual = trusted.get("actual_diff")
        if (
            not isinstance(trusted_actual, Mapping)
            or str(trusted_actual.get("task_diff_sha256") or "").strip().lower()
            != trusted_diff
        ):
            reasons.append("live Scope audit does not bind its actual diff")

        trusted_files = sorted(
            item
            for item in trusted.get("actual_changed_files", [])
            if isinstance(item, str)
        )
        claimed_files = sorted(
            item
            for item in claimed_scope_audit.get("actual_changed_files", [])
            if isinstance(item, str)
        )
        if claimed_files != trusted_files:
            claim_mismatches.append(
                "serialized and live Scope changed files do not match"
            )

    binding = {
        "status": "verified" if trusted and not reasons else "unverified",
        "authority": (
            "canonical_live_scope_audit"
            if trusted and not reasons
            else "unverified_serialized_scope_audit"
        ),
        "pass_eligible": bool(trusted and not reasons),
        "reasons": reasons,
        "diagnostic_claim_mismatches": claim_mismatches,
        "diagnostic_error": diagnostic_error,
    }
    return trusted, binding


def canonical_repository_bindings(repository_root: Path) -> tuple[Path, str, str]:
    top_level = run_git(
        repository_root.resolve(strict=True),
        ["rev-parse", "--show-toplevel"],
        binary=True,
    ).decode("utf-8", errors="strict").strip()
    canonical_root = Path(top_level).resolve(strict=True)
    git_dir = run_git(
        canonical_root,
        ["rev-parse", "--absolute-git-dir"],
        binary=True,
    ).decode("utf-8", errors="strict").strip()
    identity = stable_sha256(
        (str(canonical_root) + "\0" + str(Path(git_dir).resolve(strict=True))).encode(
            "utf-8"
        )
    )
    return canonical_root, identity, canonical_root.name


def bind_semantic_annotations(
    evidence: Mapping[str, Any],
    annotations: Any,
    scope_audit: Mapping[str, Any],
) -> list[dict[str, Any]]:
    raw_annotations = [
        dict(item) for item in annotations if isinstance(item, Mapping)
    ] if isinstance(annotations, list) else []
    by_key = {
        (str(item.get("file") or ""), str(item.get("hunk_id") or "")): item
        for item in raw_annotations
    }
    bound: list[dict[str, Any]] = []
    for actual in evidence.get("hunks", []):
        annotation = by_key.get(
            (str(actual.get("file") or ""), str(actual.get("hunk_id") or "")),
            {},
        )
        bound.append(
            {
                **dict(actual),
                "marker": str(annotation.get("marker") or "unknown"),
                "acceptance_id": str(annotation.get("acceptance_id") or ""),
                "summary": str(annotation.get("summary") or ""),
                "tags": (
                    list(annotation.get("tags"))
                    if isinstance(annotation.get("tags"), list)
                    else []
                ),
                "review_source": str(annotation.get("review_source") or ""),
                "out_of_scope_reference": str(
                    annotation.get("out_of_scope_reference") or ""
                ),
            }
        )
    return bound


def run_review_bundle(
    package: Mapping[str, Any],
    *,
    repository_root: Path,
    global_review_result: Mapping[str, Any],
    trusted_review_receipt_resolver: Callable[[str], Any] | None = None,
    trusted_task_identity_ref: str = "",
    trusted_implementer_identity_ref: str = "",
) -> dict[str, Any]:
    review_target = package.get("review_target")
    review_target = dict(review_target) if isinstance(review_target, Mapping) else {}
    scope_audit = package.get("scope_audit")
    scope_audit = dict(scope_audit) if isinstance(scope_audit, Mapping) else {}
    if str(scope_audit.get("workspace_mode") or "git").strip() == "filesystem":
        reason = (
            "fixed filesystem review evidence is unavailable; "
            "use the Verification Gate self-review fallback"
        )
        helper = load_task_scope_review()
        global_status = helper.normalized_global_review_status(
            global_review_result
        )
        independent_normalization = (
            load_independent_review_provenance().normalize_independent_review_recommendation(
                package
            )
        )
        review_options = package.get("global_review_options")
        review_options = (
            dict(review_options) if isinstance(review_options, Mapping) else {}
        )
        task_diff_sha256 = scope_task_diff_sha256(scope_audit)
        return {
            "schema_version": "wuyong-review-bundle/v1",
            "status": "inconclusive",
            "pass_eligible": False,
            "task_scope_helper_executed": False,
            "review_target": review_target,
            "global_review": {
                "status": global_status,
                "result": dict(global_review_result),
            },
            "task_scope_review": {
                "status": "not_executed",
                "compliance_status": "inconclusive",
                "reason": reason,
            },
            "semantic_diff_evidence": {
                "source": "fixed_filesystem_diff_unavailable",
                "task_diff_sha256": task_diff_sha256,
                "changed_files": [],
                "hunks": [],
            },
            "scope_audit_binding": {
                "status": "unverified",
                "authority": "filesystem_review_unavailable",
                "pass_eligible": False,
                "reasons": [reason],
                "diagnostic_claim_mismatches": [],
                "diagnostic_error": "",
            },
            "changed_files_match_scope_audit": False,
            "full_review_required": any(
                review_options.get(key) is True
                for key in ("user_requested_full", "full_required")
            ),
            "independent_review_recommended": independent_normalization[
                "recommended"
            ],
            "independent_review_mandatory": package.get(
                "independent_review_mandatory"
            )
            is True,
            "independent_review_normalization_sources": list(
                independent_normalization["normalization_sources"]
            ),
            "independent_review_evidence": {
                "status": "unverified",
                "pass_eligible": False,
                "reasons": [reason],
            },
        }
    trusted_scope_audit, scope_binding = resolve_trusted_scope_audit(
        scope_audit,
        repository_root=repository_root,
    )
    authoritative_scope_audit = (
        trusted_scope_audit
        if trusted_scope_audit
        else {
            "status": "blocked",
            "reason": "canonical_live_scope_unavailable",
            "scope_session_id": str(
                scope_audit.get("scope_session_id") or ""
            ),
            "actual_changed_files": [],
            "change_scope_map": [],
        }
    )
    task_diff_sha256 = scope_task_diff_sha256(
        authoritative_scope_audit
    )
    evidence = build_diff_evidence(
        repository_root,
        review_target,
        authoritative_task_diff_sha256=task_diff_sha256,
    )
    annotations = package.get("semantic_diff_evidence")
    if isinstance(annotations, Mapping):
        annotations = annotations.get("annotations")
    semantic_hunks = bind_semantic_annotations(
        evidence, annotations, authoritative_scope_audit
    )
    task_payload = {
        "task_contract": package.get("task_contract"),
        "scope_audit": authoritative_scope_audit,
        "verification_audit": package.get("verification_audit"),
        "semantic_diff_evidence": evidence,
        "semantic_hunks": semantic_hunks,
        "global_review_result": dict(global_review_result),
    }
    helper = load_task_scope_review()
    task_result = helper.review_task_scope(task_payload, fixture_id="review-bundle")
    global_status = helper.normalized_global_review_status(global_review_result)
    options = package.get("global_review_options")
    options = dict(options) if isinstance(options, Mapping) else {}
    full_required = any(
        options.get(key) is True
        for key in ("user_requested_full", "full_required")
    )
    provenance_helper = load_independent_review_provenance()
    independent_normalization = (
        provenance_helper.normalize_independent_review_recommendation(package)
    )
    independent_recommended = independent_normalization["recommended"]
    independent_mandatory = package.get("independent_review_mandatory") is True
    structured_review = package.get("independent_review_evidence")
    if not isinstance(structured_review, Mapping):
        structured_review = global_review_result.get("independent_review_evidence")
    provenance_result = provenance_helper.normalize_structured_review_evidence(
        structured_review,
        required=independent_recommended,
        mandatory=independent_mandatory,
        expected_task_diff_sha256=task_diff_sha256,
        scope_session_id=str(
            authoritative_scope_audit.get("scope_session_id") or ""
        ),
        trusted_review_receipt_resolver=trusted_review_receipt_resolver,
        trusted_task_identity_ref=trusted_task_identity_ref,
        trusted_implementer_identity_ref=trusted_implementer_identity_ref,
    )
    provenance_result["normalization_sources"] = list(
        independent_normalization["normalization_sources"]
    )
    changed_files_match = set(evidence["changed_files"]) == set(
        item
        for item in authoritative_scope_audit.get("actual_changed_files", [])
        if isinstance(item, str)
    )
    if not changed_files_match:
        scope_binding["status"] = "unverified"
        scope_binding["pass_eligible"] = False
        if "fixed Git diff does not match the live Scope changed files" not in scope_binding["reasons"]:
            scope_binding["reasons"].append(
                "fixed Git diff does not match the live Scope changed files"
            )
    task_executed = True
    pass_eligible = bool(
        global_status == "pass"
        and scope_binding["pass_eligible"]
        and changed_files_match
        and task_result["compliance_status"] == "compliant"
        and task_result["combined_review"]["pass_eligible"]
        and (provenance_result["pass_eligible"] or not independent_mandatory)
    )
    final_status = (
        "pass"
        if pass_eligible
        else "inconclusive"
        if not scope_binding["pass_eligible"]
        else "fail"
        if global_status == "fail"
        or task_result["compliance_status"] == "non_compliant"
        else "inconclusive"
    )
    if full_required and (
        not isinstance(package.get("task_contract"), Mapping)
        or not isinstance(package.get("verification_audit"), Mapping)
    ):
        final_status = "inconclusive"
        pass_eligible = False
    if independent_mandatory and not provenance_result["pass_eligible"]:
        final_status = "inconclusive"
        pass_eligible = False
    return {
        "schema_version": "wuyong-review-bundle/v1",
        "status": final_status,
        "pass_eligible": pass_eligible,
        "task_scope_helper_executed": task_executed,
        "review_target": review_target,
        "global_review": {
            "status": global_status,
            "result": dict(global_review_result),
        },
        "task_scope_review": task_result,
        "semantic_diff_evidence": evidence,
        "scope_audit_binding": scope_binding,
        "changed_files_match_scope_audit": changed_files_match,
        "full_review_required": full_required,
        "independent_review_recommended": independent_recommended,
        "independent_review_mandatory": independent_mandatory,
        "independent_review_normalization_sources": list(
            independent_normalization["normalization_sources"]
        ),
        "independent_review_evidence": provenance_result,
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run combined Codex review bundle")
    parser.add_argument("--input", required=True)
    parser.add_argument("--repository-root", required=True)
    parser.add_argument("--global-review-result", required=True)
    parser.add_argument("--format", choices=("json",), default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        package = json.loads(Path(args.input).read_text(encoding="utf-8"))
        global_result = json.loads(
            Path(args.global_review_result).read_text(encoding="utf-8")
        )
        if not isinstance(package, Mapping) or not isinstance(global_result, Mapping):
            raise ValueError("review bundle inputs must be JSON objects")
        result = run_review_bundle(
            package,
            repository_root=Path(args.repository_root),
            global_review_result=global_result,
        )
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(
            json.dumps(
                {"status": "fail", "pass_eligible": False, "error": str(exc)},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["pass_eligible"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
