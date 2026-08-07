#!/usr/bin/env python3
"""Bind global and Task/Scope reviews to one fixed Git diff.

The bundle owns Git evidence construction.  Semantic reviewers may annotate
generated hunks, but cannot manufacture their fingerprints or task-diff
identity.  The two review directions remain independent and are merged only by
the pass-eligibility rule.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping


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
    if kind == "local":
        return ["diff", "--no-ext-diff", "--unified=3", "--binary", "HEAD", "--"], kind
    if kind == "branch":
        base = str(review_target.get("base_ref") or "").strip()
        if not base:
            raise ValueError("branch review requires base_ref")
        return [
            "diff",
            "--no-ext-diff",
            "--unified=3",
            "--binary",
            f"{base}...HEAD",
            "--",
        ], kind
    if kind == "commit":
        commit = str(review_target.get("commit_ref") or "HEAD").strip()
        return [
            "diff",
            "--no-ext-diff",
            "--unified=3",
            "--binary",
            f"{commit}^",
            commit,
            "--",
        ], kind
    raise ValueError(f"unsupported review target kind: {kind}")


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


def split_diff_hunks(diff_text: str) -> list[tuple[str, str]]:
    current_file = ""
    current_hunk: list[str] = []
    result: list[tuple[str, str]] = []
    for line in diff_text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if current_file and current_hunk:
                result.append((current_file, "".join(current_hunk)))
            current_hunk = []
            parts = line.rstrip("\n").split(" b/", 1)
            current_file = parts[1] if len(parts) == 2 else ""
        elif line.startswith("@@ "):
            if current_file and current_hunk:
                result.append((current_file, "".join(current_hunk)))
            current_hunk = [line]
        elif current_hunk:
            current_hunk.append(line)
    if current_file and current_hunk:
        result.append((current_file, "".join(current_hunk)))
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


def serialized_payload(value: Any) -> bool:
    if value is None or isinstance(
        value, (Mapping, list, tuple, str, int, float, bool)
    ):
        return True
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return False
    return True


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
    authorized = {
        str(item.get("file") or ""): str(item.get("status") or "") == "in_scope"
        for item in (
            scope_audit.get("file_results")
            if isinstance(scope_audit.get("file_results"), list)
            else []
        )
        if isinstance(item, Mapping)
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
                "authorized_path": authorized.get(str(actual.get("file") or ""), False),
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
    trusted_host_review_registry: Any = None,
    trusted_host_review_verifier: Any = None,
    host_review_receipt: Any = None,
) -> dict[str, Any]:
    review_target = package.get("review_target")
    review_target = dict(review_target) if isinstance(review_target, Mapping) else {}
    scope_audit = package.get("scope_audit")
    scope_audit = dict(scope_audit) if isinstance(scope_audit, Mapping) else {}
    task_diff_sha256 = scope_task_diff_sha256(scope_audit)
    evidence = build_diff_evidence(
        repository_root,
        review_target,
        authoritative_task_diff_sha256=task_diff_sha256,
    )
    annotations = package.get("semantic_diff_evidence")
    if isinstance(annotations, Mapping):
        annotations = annotations.get("annotations")
    semantic_hunks = bind_semantic_annotations(evidence, annotations, scope_audit)
    task_payload = {
        "task_contract": package.get("task_contract"),
        "scope_audit": scope_audit,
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
        for key in ("high_risk", "publish_preparation", "user_requested_full", "full_required")
    )
    provenance_helper = load_independent_review_provenance()
    independent_normalization = (
        provenance_helper.normalize_independent_review_requirement(package)
    )
    independent_required = independent_normalization["required"]
    canonical_root, repository_identity, project_slug = canonical_repository_bindings(
        repository_root
    )
    scope_session_id = str(scope_audit.get("scope_session_id") or "").strip()
    task_identity = str(scope_audit.get("task_id") or scope_session_id).strip()
    review_result_hash = provenance_helper.review_result_sha256(global_review_result)
    bindings = provenance_helper.ExpectedIndependentReviewBindings(
        repository_root=canonical_root,
        repository_identity=repository_identity,
        project_slug=project_slug,
        task_identity=task_identity,
        scope_session_id=scope_session_id,
        git_diff_sha256=str(evidence.get("git_diff_sha256") or ""),
        task_diff_sha256=task_diff_sha256,
        changed_files=tuple(evidence.get("changed_files", [])),
        review_result_sha256=review_result_hash,
        review_status=global_status,
    )
    trusted_context = None
    verifier_registration = None
    authority_reasons: list[str] = []
    verifier_type = provenance_helper.HostReviewVerifier
    if independent_required:
        if trusted_host_review_verifier is None:
            authority_reasons.append("host_review_verifier_missing")
        elif not isinstance(trusted_host_review_verifier, verifier_type):
            authority_reasons.append("host_review_verifier_untrusted")
        elif (
            verifier_registration := provenance_helper._registered_host_verifier(
                trusted_host_review_verifier,
                trusted_host_review_registry,
            )
        ) is None:
            authority_reasons.append("host_review_verifier_not_registered")
        elif host_review_receipt is None:
            authority_reasons.append("host_review_receipt_missing")
        elif serialized_payload(host_review_receipt):
            authority_reasons.append("serialized_host_review_receipt_not_authority")
        else:
            verifier = trusted_host_review_verifier
            expected_verifier_bindings = {
                "repository_root": canonical_root,
                "repository_identity": repository_identity,
                "project_slug": project_slug,
                "task_identity": task_identity,
                "scope_session_id": scope_session_id,
            }
            for field, expected_value in expected_verifier_bindings.items():
                if getattr(verifier_registration, field) != expected_value:
                    authority_reasons.append(f"host_verifier_{field}_mismatch")
                if getattr(verifier, field) != getattr(verifier_registration, field):
                    authority_reasons.append(f"host_verifier_{field}_self_report_mismatch")
            if verifier.canonical_artifact_root != verifier_registration.canonical_artifact_root:
                authority_reasons.append("host_verifier_artifact_root_self_report_mismatch")
            if not authority_reasons:
                try:
                    trusted_context = verifier.verify_and_issue_context(
                        host_review_receipt, bindings
                    )
                except (OSError, TypeError, ValueError):
                    authority_reasons.append("host_review_verification_failed")
    expected_artifact_root = (
        verifier_registration.canonical_artifact_root
        if verifier_registration is not None
        else canonical_root
    )
    provenance_result = provenance_helper.validate_trusted_independent_review_context(
        trusted_context,
        required=independent_required,
        expected_git_diff_sha256=bindings.git_diff_sha256,
        expected_task_diff_sha256=bindings.task_diff_sha256,
        expected_scope_session_id=bindings.scope_session_id,
        expected_changed_files=bindings.changed_files,
        expected_review_result_sha256=bindings.review_result_sha256,
        expected_review_status=bindings.review_status,
        expected_repository_root=bindings.repository_root,
        expected_repository_identity=bindings.repository_identity,
        expected_project_slug=bindings.project_slug,
        expected_task_identity=bindings.task_identity,
        expected_artifact_root=expected_artifact_root,
    )
    if independent_required and authority_reasons:
        provenance_result = dict(provenance_result)
        provenance_result["reasons"] = sorted(
            set(provenance_result["reasons"]) | set(authority_reasons)
        )
    provenance_result = dict(provenance_result)
    provenance_result["normalization_sources"] = list(
        independent_normalization["normalization_sources"]
    )
    if (
        independent_required
        and trusted_context is None
        and global_review_result.get("independent_review_provenance") is not None
    ):
        provenance_result = dict(provenance_result)
        provenance_result["reasons"] = sorted(
            set(provenance_result["reasons"])
            | {"serialized_provenance_not_authority"}
        )
    changed_files_match = set(evidence["changed_files"]) == set(
        item
        for item in scope_audit.get("actual_changed_files", [])
        if isinstance(item, str)
    )
    task_executed = True
    pass_eligible = bool(
        global_status == "pass"
        and task_result["compliance_status"] == "compliant"
        and task_result["combined_review"]["pass_eligible"]
        and changed_files_match
        and provenance_result["pass_eligible"]
    )
    final_status = (
        "pass"
        if pass_eligible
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
    if independent_required and not provenance_result["pass_eligible"]:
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
        "changed_files_match_scope_audit": changed_files_match,
        "full_review_required": full_required,
        "independent_review_required": independent_required,
        "independent_review_normalization_sources": list(
            independent_normalization["normalization_sources"]
        ),
        "independent_review_provenance": provenance_result,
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
