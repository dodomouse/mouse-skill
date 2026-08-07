#!/usr/bin/env python3
"""Validate artifact provenance and build proposal-only correction payloads."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


EVIDENCE_STATUSES = {"completed", "verified", "used", "satisfied"}
KNOWLEDGE_CLASSES = {"verified", "assumption", "not_knowledge"}
CORRECTION_TRIGGERS = {
    "user_explicit_correction",
    "repeated_error",
    "stable_project_gotcha",
    "user_explicit_request",
}
TRACE_LIST_FIELDS = {
    "tools_used", "commands_run", "files_read", "files_written", "agent_evidence",
    "route_skill_evidence", "policy_decisions", "verification_evidence", "blocked_items",
    "raw_artifact_links", "context_written", "context_events", "claim_evidence_map",
}
TRACE_EVENT_FIELDS = {
    "task_id", "run_id", "agent_id", "item_id", "event_type", "content_type", "risk_level",
    "source_reference", "artifact_link", "reason", "timestamp",
}
TRACE_EVENT_TYPES = {
    "artifact_captured", "artifact_verified", "claim_linked", "evidence_redacted",
    "evidence_recalled", "correction_proposed",
}
RAW_KEYS = {"raw_payload", "payload", "raw_log", "terminal_transcript", "screenshot_payload", "trace_payload"}
RAW_MARKERS = ("BEGIN RAW LOG", "BEGIN RAW JSON", "BEGIN RAW SCREENSHOT", "SHOULD-NOT-LEAK")
ASSIGNMENT_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|authorization|cookie|private[_-]?key)\b"
    r"\s*[:=]\s*(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
PRIVATE_KEY_RE = re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----", re.S)
CONTROL_FILE_LIMIT = 64 * 1024
METADATA_FILE_LIMIT = 16 * 1024 * 1024
ARTIFACT_FILE_LIMIT = 512 * 1024 * 1024
RAW_CONTENT_TYPES = {"raw_log", "trace", "screenshot", "recording", "json_dump", "binary"}
CONTEXT_CONTENT_TYPES = {"summary_markdown", "manifest_json", "handoff_markdown", "link_index_json"}
TEXT_MEDIA_TYPES = {
    "application/json", "application/javascript", "application/xml",
    "application/yaml", "application/x-yaml",
}


class ProvenanceBoundaryError(ValueError):
    """A provenance path or authorization boundary failed closed."""


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def emit(payload: dict[str, Any], code: int = 0) -> int:
    print(stable_json(payload), end="")
    return code


def _task_context_secure_reader() -> Any:
    adapter_path = (
        Path(__file__).resolve().parents[2]
        / "wuyong-task-context"
        / "scripts"
        / "secure_control_file.py"
    )
    spec = importlib.util.spec_from_file_location("_wuyong_artifact_secure_reader", adapter_path)
    if spec is None or spec.loader is None:
        raise ProvenanceBoundaryError(f"secure anchored reader is unavailable: {adapter_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def secure_read_bytes(path: Path, *, limit: int, label: str) -> bytes:
    """Read bytes through Task Context's anchored, identity-revalidated descriptor."""
    try:
        return _task_context_secure_reader().read_secure_bytes(path, limit=limit, label=label)
    except Exception as exc:  # noqa: BLE001 - normalize the shared adapter boundary.
        raise ProvenanceBoundaryError(str(exc)) from exc


def secure_read_json_value(path: Path, *, label: str, limit: int = CONTROL_FILE_LIMIT) -> Any:
    encoded = secure_read_bytes(path, limit=limit, label=label)
    try:
        return json.loads(encoded.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProvenanceBoundaryError(f"{label} must be UTF-8 JSON") from exc


def secure_read_json(path: Path, *, label: str, limit: int = CONTROL_FILE_LIMIT) -> dict[str, Any]:
    value = secure_read_json_value(path, label=label, limit=limit)
    if not isinstance(value, dict):
        raise ProvenanceBoundaryError(f"{label} must be a JSON object")
    return value


def _canonical_absolute(value: str, *, label: str) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ProvenanceBoundaryError(f"{label} must be a non-empty absolute path")
    if not os.path.isabs(value) or os.path.normpath(value) != value:
        raise ProvenanceBoundaryError(f"{label} must use canonical absolute syntax")
    path = Path(value)
    if any(part in {"", ".", ".."} for part in path.parts[1:]):
        raise ProvenanceBoundaryError(f"{label} contains an unsafe segment")
    return path


def _path_key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(os.fspath(path)))


def _is_at_or_below(path: Path, root: Path) -> bool:
    try:
        return os.path.commonpath([_path_key(path), _path_key(root)]) == _path_key(root)
    except ValueError:
        return False


def redact_text(value: str) -> str:
    value = PRIVATE_KEY_RE.sub("[REDACTED PRIVATE KEY]", value)
    value = BEARER_RE.sub("Bearer [REDACTED]", value)
    return ASSIGNMENT_SECRET_RE.sub(lambda match: f"{match.group(1)}=[REDACTED]", value)


def secret_locations(value: Any, path: str = "$") -> list[str]:
    problems: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            child = f"{path}.{key}"
            if str(key).lower() in RAW_KEYS:
                problems.append(f"{child}: raw payload key is forbidden")
            problems.extend(secret_locations(item, child))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            problems.extend(secret_locations(item, f"{path}[{index}]"))
    elif isinstance(value, str):
        if redact_text(value) != value:
            problems.append(f"{path}: secret-like value is forbidden")
        for marker in RAW_MARKERS:
            if marker in value:
                problems.append(f"{path}: raw payload marker is forbidden")
    return problems


def evidence_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, list):
        return any(evidence_present(item) for item in value)
    if isinstance(value, dict):
        return any(evidence_present(item) for item in value.values())
    return bool(str(value).strip())


def _repo_relative_path(value: Any, *, root_name: str) -> tuple[str | None, str | None]:
    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        return None, "path must be a non-empty repo-relative POSIX path"
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        return None, "path must be canonical and may not traverse"
    if not path.parts or path.parts[0] != root_name:
        return None, f"path must be below {root_name}/"
    return path.as_posix(), None


def _validated_roots(trace: dict[str, Any]) -> tuple[dict[str, Path], list[str]]:
    problems: list[str] = []
    roots: dict[str, Path] = {}
    for field in ("repository_root", "context_root", "artifact_root"):
        try:
            roots[field] = _canonical_absolute(str(trace.get(field, "")), label=field)
        except ProvenanceBoundaryError as exc:
            problems.append(str(exc))
    if len(roots) == 3:
        if _path_key(roots["context_root"]) != _path_key(roots["repository_root"] / "codex_context"):
            problems.append("context_root must equal repository_root/codex_context")
        if _path_key(roots["artifact_root"]) != _path_key(roots["repository_root"] / "codex_artifact"):
            problems.append("artifact_root must equal repository_root/codex_artifact")
    return roots, problems


def _manifest_index(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("artifact_id")): item
        for item in manifest.get("artifacts", [])
        if isinstance(item, dict) and item.get("artifact_id")
    }


def validate_claim_evidence(
    claim: dict[str, Any],
    manifest_index: dict[str, dict[str, Any]],
) -> list[str]:
    problems = secret_locations(claim)
    required = {
        "claim_id", "claim", "status", "knowledge_class", "evidence_refs",
        "source_links", "residual_risk",
    }
    if set(claim) != required:
        problems.append("claim fields must exactly match claim-evidence schema")
    if not str(claim.get("claim_id", "")).strip() or not str(claim.get("claim", "")).strip():
        problems.append("claim_id and claim are required")
    status = claim.get("status")
    knowledge_class = claim.get("knowledge_class")
    if status not in {"verified", "assumption", "unverified", "blocked", "waived_by_user"}:
        problems.append("claim status is invalid")
    if knowledge_class not in KNOWLEDGE_CLASSES:
        problems.append("claim knowledge_class is invalid")
    if status == "verified" and knowledge_class != "verified":
        problems.append("verified claim must use verified knowledge_class")
    refs = claim.get("evidence_refs")
    if not isinstance(refs, list):
        refs = []
        problems.append("evidence_refs must be a list")
    for index, ref in enumerate(refs):
        if not isinstance(ref, dict) or set(ref) != {"artifact_id", "sha256"}:
            problems.append(f"evidence_refs[{index}] must bind artifact_id and sha256")
            continue
        artifact = manifest_index.get(str(ref.get("artifact_id", "")))
        if artifact is None:
            problems.append(f"evidence_refs[{index}] artifact_id is absent from manifest")
        elif ref.get("sha256") != artifact.get("sha256"):
            problems.append(f"evidence_refs[{index}] sha256 does not match manifest")
    links = claim.get("source_links")
    if not isinstance(links, list):
        links = []
        problems.append("source_links must be a list")
    for index, link in enumerate(links):
        if (
            not isinstance(link, dict)
            or set(link) != {"uri", "sha256"}
            or not str(link.get("uri", "")).strip()
            or not re.fullmatch(r"[0-9a-f]{64}", str(link.get("sha256", "")))
        ):
            problems.append(f"source_links[{index}] must bind uri and sha256")
    if status == "verified" and not refs and not links:
        problems.append("verified claim requires manifest evidence or a digested source link")
    if not isinstance(claim.get("residual_risk"), str):
        problems.append("residual_risk must be a string")
    return problems


def validate_trace(
    trace: dict[str, Any],
    manifest: dict[str, Any] | None = None,
) -> list[str]:
    problems = secret_locations(trace)
    if trace.get("schema_version") != "wuyong-artifact-trace/v1":
        problems.append("schema_version must be wuyong-artifact-trace/v1")
    roots, root_problems = _validated_roots(trace)
    problems.extend(root_problems)
    for field in TRACE_LIST_FIELDS:
        if field not in trace:
            problems.append(f"missing trace field: {field}")
        elif not isinstance(trace[field], list):
            problems.append(f"{field} must be a list")
    manifest_index = _manifest_index(manifest or {})
    for claim in trace.get("claim_evidence_map", []):
        if not isinstance(claim, dict):
            problems.append("claim_evidence_map item must be an object")
            continue
        problems.extend(validate_claim_evidence(claim, manifest_index))
    for index, link in enumerate(trace.get("raw_artifact_links", [])):
        if not isinstance(link, dict) or set(link) != {"artifact_id", "repo_relative_path", "content_type"}:
            problems.append(f"raw_artifact_links[{index}] has invalid shape")
            continue
        relative, error = _repo_relative_path(link.get("repo_relative_path"), root_name="codex_artifact")
        if error:
            problems.append(f"raw_artifact_links[{index}]: {error}")
        artifact = manifest_index.get(str(link.get("artifact_id", "")))
        if artifact is None:
            problems.append(f"raw_artifact_links[{index}] is absent from manifest")
        elif relative and relative.removeprefix("codex_artifact/") != artifact.get("relative_path"):
            problems.append(f"raw_artifact_links[{index}] path does not match manifest")
        if link.get("content_type") not in RAW_CONTENT_TYPES:
            problems.append(f"raw_artifact_links[{index}] content_type is not raw")
    for index, item in enumerate(trace.get("context_written", [])):
        if not isinstance(item, dict) or set(item) != {"repo_relative_path", "content_type", "artifact_ids"}:
            problems.append(f"context_written[{index}] has invalid shape")
            continue
        relative, error = _repo_relative_path(item.get("repo_relative_path"), root_name="codex_context")
        if error:
            problems.append(f"context_written[{index}]: {error}")
        if item.get("content_type") not in CONTEXT_CONTENT_TYPES:
            problems.append(f"context_written[{index}] content_type is not bounded context")
        ids = item.get("artifact_ids")
        if not isinstance(ids, list) or any(str(value) not in manifest_index for value in ids):
            problems.append(f"context_written[{index}] artifact_ids must reference manifest")
        if relative and "context_root" in roots:
            candidate = roots["repository_root"].joinpath(*PurePosixPath(relative).parts)
            try:
                content = secure_read_bytes(candidate, limit=METADATA_FILE_LIMIT, label=f"context_written[{index}]")
                text = content.decode("utf-8")
            except (ProvenanceBoundaryError, UnicodeDecodeError) as exc:
                problems.append(f"context_written[{index}] cannot be securely read as UTF-8: {exc}")
            else:
                if secret_locations(text) or any(marker in text for marker in RAW_MARKERS):
                    problems.append(f"context_written[{index}] contains raw or secret material")
    for index, event in enumerate(trace.get("context_events", [])):
        if not isinstance(event, dict):
            problems.append(f"context_events[{index}] must be an object")
            continue
        extras = sorted(set(event) - TRACE_EVENT_FIELDS)
        if extras:
            problems.append(f"context_events[{index}] has non-metadata fields: {extras}")
        if event.get("event_type") not in TRACE_EVENT_TYPES:
            problems.append(f"context_events[{index}].event_type is invalid")
        if not str(event.get("timestamp", "")).strip():
            problems.append(f"context_events[{index}].timestamp is required")
    return problems


def validate_knowledge_proposal(
    proposal: dict[str, Any],
    manifest: dict[str, Any] | None = None,
) -> list[str]:
    problems = secret_locations(proposal)
    if proposal.get("schema_version") != "wuyong-knowledge-proposal/v1":
        problems.append("schema_version must be wuyong-knowledge-proposal/v1")
    if proposal.get("status") != "proposal_only" or proposal.get("requires_user_confirmation") is not True:
        problems.append("knowledge output must remain proposal_only and require user confirmation")
    if not str(proposal.get("proposal_id", "")).strip():
        problems.append("proposal_id is required")
    material = proposal.get("material")
    if (
        not isinstance(material, dict)
        or set(material) != {"is_material", "rationale"}
        or material.get("is_material") is not True
        or not str(material.get("rationale", "")).strip()
    ):
        problems.append("knowledge proposal requires a material=true rationale")
    statements = proposal.get("statements")
    if not isinstance(statements, list) or not statements:
        return [*problems, "statements must be a non-empty list"]
    manifest_index = _manifest_index(manifest or {})
    for index, statement in enumerate(statements):
        if not isinstance(statement, dict):
            problems.append(f"statements[{index}] must be an object")
            continue
        expected_fields = {
            "statement", "classification", "source_links", "manifest_refs", "residual_risk"
        }
        if set(statement) != expected_fields:
            problems.append(f"statements[{index}] has invalid fields")
        if not str(statement.get("statement", "")).strip():
            problems.append(f"statements[{index}].statement is required")
        classification = statement.get("classification")
        if classification not in KNOWLEDGE_CLASSES:
            problems.append(f"statements[{index}].classification is invalid")
        links = statement.get("source_links")
        if not isinstance(links, list):
            links = []
            problems.append(f"statements[{index}].source_links must be a list")
        for link_index, link in enumerate(links):
            if (
                not isinstance(link, dict)
                or set(link) != {"uri", "sha256"}
                or not str(link.get("uri", "")).strip()
                or not re.fullmatch(r"[0-9a-f]{64}", str(link.get("sha256", "")))
            ):
                problems.append(f"statements[{index}].source_links[{link_index}] is not digest-bound")
        refs = statement.get("manifest_refs")
        if not isinstance(refs, list):
            refs = []
            problems.append(f"statements[{index}].manifest_refs must be a list")
        for ref_index, ref in enumerate(refs):
            if not isinstance(ref, dict) or set(ref) != {"artifact_id", "sha256"}:
                problems.append(f"statements[{index}].manifest_refs[{ref_index}] is invalid")
                continue
            artifact = manifest_index.get(str(ref.get("artifact_id", "")))
            if artifact is None or artifact.get("sha256") != ref.get("sha256"):
                problems.append(f"statements[{index}].manifest_refs[{ref_index}] does not match manifest")
        if classification == "verified" and not links and not refs:
            problems.append(f"statements[{index}] verified knowledge needs digest-bound provenance")
        if not isinstance(statement.get("residual_risk"), str) or not statement.get("residual_risk").strip():
            problems.append(f"statements[{index}].residual_risk must be a non-empty string")
    return problems


def safe_artifact_path(root: Path, relative: str) -> tuple[Path | None, str | None]:
    """Validate lexical containment; secure_read_bytes owns all filesystem checks."""
    if not isinstance(relative, str) or not relative.strip() or "\x00" in relative:
        return None, "artifact path must be a non-empty relative path"
    candidate_rel = Path(relative)
    if candidate_rel.is_absolute() or any(part in {"", ".", ".."} for part in candidate_rel.parts):
        return None, "artifact path must be canonical and relative without '.' or '..'"
    try:
        root_path = _canonical_absolute(os.fspath(root), label="artifact_root")
    except ProvenanceBoundaryError as exc:
        return None, str(exc)
    candidate = root_path.joinpath(*candidate_rel.parts)
    if not _is_at_or_below(candidate, root_path):
        return None, f"artifact escapes root: {relative}"
    return candidate, None


def verify_manifest(manifest: dict[str, Any], root: Path) -> list[str]:
    problems = secret_locations(manifest)
    if manifest.get("schema_version") != "wuyong-artifact-manifest/v1":
        problems.append("schema_version must be wuyong-artifact-manifest/v1")
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list):
        return [*problems, "artifacts must be a list"]
    seen: set[str] = set()
    for index, entry in enumerate(artifacts):
        if not isinstance(entry, dict):
            problems.append(f"artifacts[{index}] must be an object")
            continue
        artifact_id = str(entry.get("artifact_id", ""))
        if not artifact_id or artifact_id in seen:
            problems.append(f"artifacts[{index}] has missing or duplicate artifact_id")
        seen.add(artifact_id)
        relative = str(entry.get("relative_path", ""))
        candidate, error = safe_artifact_path(root, relative)
        if error:
            problems.append(error)
            continue
        assert candidate is not None
        expected_size = entry.get("size_bytes")
        if not isinstance(expected_size, int) or isinstance(expected_size, bool) or expected_size < 0:
            problems.append(f"{artifact_id}: size_bytes must be a non-negative integer")
            continue
        if expected_size > ARTIFACT_FILE_LIMIT:
            problems.append(f"{artifact_id}: artifact exceeds secure verification limit")
            continue
        try:
            payload = secure_read_bytes(
                candidate,
                limit=expected_size,
                label=f"artifact {artifact_id}",
            )
        except ProvenanceBoundaryError as exc:
            problems.append(f"{artifact_id}: {exc}")
            continue
        digest = hashlib.sha256(payload).hexdigest()
        if entry.get("sha256") != digest:
            problems.append(f"{artifact_id}: sha256 mismatch")
        if expected_size != len(payload):
            problems.append(f"{artifact_id}: size_bytes mismatch")
        redaction_status = entry.get("redaction_status")
        if redaction_status not in {"not_required", "redacted", "restricted"}:
            problems.append(f"{artifact_id}: invalid redaction_status")
        if redaction_status == "restricted":
            problems.append(
                f"{artifact_id}: restricted access has no verifiable platform capability"
            )
        media_type = str(entry.get("media_type", "")).casefold()
        if media_type.startswith("text/") or media_type in TEXT_MEDIA_TYPES:
            try:
                artifact_text = payload.decode("utf-8")
            except UnicodeDecodeError:
                problems.append(f"{artifact_id}: textual artifact must be UTF-8 for redaction verification")
            else:
                secret_problems = secret_locations(artifact_text)
                if secret_problems:
                    problems.append(f"{artifact_id}: artifact contains unredacted secret material")
        source_links = entry.get("source_links")
        if not isinstance(source_links, list):
            problems.append(f"{artifact_id}: source_links must be a list")
        else:
            for link_index, link in enumerate(source_links):
                if (
                    not isinstance(link, dict)
                    or set(link) != {"uri", "sha256"}
                    or not str(link.get("uri", "")).strip()
                    or not re.fullmatch(r"[0-9a-f]{64}", str(link.get("sha256", "")))
                ):
                    problems.append(
                        f"{artifact_id}: source_links[{link_index}] must bind uri and sha256"
                    )
    return problems


def correction_fingerprint(project_scope: str, statement: str) -> str:
    normalized = " ".join(statement.casefold().split())
    return hashlib.sha256(f"{project_scope.strip().casefold()}\0{normalized}".encode("utf-8")).hexdigest()


def validate_correction_args(args: argparse.Namespace) -> list[str]:
    problems: list[str] = []
    if args.trigger not in CORRECTION_TRIGGERS:
        problems.append("unsupported correction trigger")
    if args.trigger == "repeated_error" and args.occurrence_count < 2:
        problems.append("repeated_error requires occurrence_count >= 2")
    if args.trigger == "stable_project_gotcha" and not args.stable:
        problems.append("stable_project_gotcha requires --stable")
    if not args.source_reference.strip():
        problems.append("source_reference is required")
    if not args.project_scope.strip() or not args.statement.strip():
        problems.append("project_scope and statement are required")
    return problems



def build_correction_proposal(args: argparse.Namespace) -> dict[str, Any]:
    problems = validate_correction_args(args)
    if problems:
        return {"status": "BLOCKED", "problems": problems, "written": False}
    fingerprint = correction_fingerprint(args.project_scope, args.statement)
    proposal = {
        "schema_version": "wuyong-correction-proposal/v1",
        "proposal_id": f"correction-{fingerprint[:16]}",
        "fingerprint": fingerprint,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "trigger": args.trigger,
        "occurrence_count": args.occurrence_count,
        "stable": bool(args.stable),
        "project_scope": args.project_scope.strip(),
        "statement": redact_text(args.statement.strip()),
        "source_reference": redact_text(args.source_reference.strip()),
        "knowledge_class": "assumption",
        "status": "proposal_only",
        "requires_user_confirmation": True,
        "allowed_promotion_targets": ["AGENTS.md managed section", ".agent/gotchas.md", "project correction records"],
        "direct_rule_write": False,
    }
    return {
        "status": "PROPOSAL_READY",
        "proposal_id": proposal["proposal_id"],
        "proposal": proposal,
        "written": False,
        "persistence_authority": "canonical-policy-and-scope-adapter",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Artifact provenance validator")
    sub = parser.add_subparsers(dest="command", required=True)
    trace = sub.add_parser("validate-trace")
    trace.add_argument("--trace", required=True)
    trace.add_argument("--manifest", required=True)
    trace.add_argument("--artifact-root", required=True)
    claims = sub.add_parser("validate-claim-evidence")
    claims.add_argument("--claims", required=True)
    claims.add_argument("--manifest", required=True)
    claims.add_argument("--artifact-root", required=True)
    knowledge = sub.add_parser("validate-knowledge-proposal")
    knowledge.add_argument("--proposal", required=True)
    knowledge.add_argument("--manifest")
    knowledge.add_argument("--artifact-root")
    manifest = sub.add_parser("verify-manifest")
    manifest.add_argument("--manifest", required=True)
    manifest.add_argument("--artifact-root", required=True)
    correction = sub.add_parser("propose-correction")
    correction.add_argument("--trigger", required=True, choices=sorted(CORRECTION_TRIGGERS))
    correction.add_argument("--project-scope", required=True)
    correction.add_argument("--statement", required=True)
    correction.add_argument("--source-reference", required=True)
    correction.add_argument("--occurrence-count", type=int, default=1)
    correction.add_argument("--stable", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "validate-trace":
            manifest_value = secure_read_json(Path(args.manifest), label="artifact manifest", limit=METADATA_FILE_LIMIT)
            problems = verify_manifest(manifest_value, Path(args.artifact_root))
            problems.extend(validate_trace(
                secure_read_json(Path(args.trace), label="trace", limit=METADATA_FILE_LIMIT),
                manifest_value,
            ))
            return emit({"status": "FAIL" if problems else "PASS", "problems": problems}, 1 if problems else 0)
        if args.command == "validate-claim-evidence":
            manifest_value = secure_read_json(Path(args.manifest), label="artifact manifest", limit=METADATA_FILE_LIMIT)
            problems = verify_manifest(manifest_value, Path(args.artifact_root))
            claims_value = secure_read_json_value(Path(args.claims), label="claim evidence", limit=METADATA_FILE_LIMIT)
            claim_items = claims_value if isinstance(claims_value, list) else [claims_value]
            if not all(isinstance(item, dict) for item in claim_items):
                problems.append("claim evidence must be an object or object array")
            else:
                index = _manifest_index(manifest_value)
                for item in claim_items:
                    problems.extend(validate_claim_evidence(item, index))
            return emit({"status": "FAIL" if problems else "PASS", "problems": problems}, 1 if problems else 0)
        if args.command == "validate-knowledge-proposal":
            proposal = secure_read_json(Path(args.proposal), label="knowledge proposal", limit=METADATA_FILE_LIMIT)
            manifest_value = None
            problems: list[str] = []
            if bool(args.manifest) != bool(args.artifact_root):
                problems.append("--manifest and --artifact-root must be supplied together")
            elif args.manifest:
                manifest_value = secure_read_json(Path(args.manifest), label="artifact manifest", limit=METADATA_FILE_LIMIT)
                problems.extend(verify_manifest(manifest_value, Path(args.artifact_root)))
            problems.extend(validate_knowledge_proposal(proposal, manifest_value))
            return emit({"status": "FAIL" if problems else "PASS", "problems": problems}, 1 if problems else 0)
        if args.command == "verify-manifest":
            manifest = secure_read_json(Path(args.manifest), label="artifact manifest", limit=METADATA_FILE_LIMIT)
            problems = verify_manifest(manifest, Path(args.artifact_root))
            return emit({"status": "FAIL" if problems else "PASS", "problems": problems}, 1 if problems else 0)
        result = build_correction_proposal(args)
        return emit(result, 0 if result["status"] == "PROPOSAL_READY" else 1)
    except Exception as exc:  # noqa: BLE001 - deterministic CLI boundary.
        return emit({"status": "FAIL", "reason": f"{type(exc).__name__}: {exc}"}, 1)


if __name__ == "__main__":
    raise SystemExit(main())
