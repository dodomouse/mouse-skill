#!/usr/bin/env python3
"""Deterministic user-interaction gate for Direct Execution."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from typing import Any, Iterator, Mapping
import uuid


MAX_USER_INTERACTIONS = 10
SESSION_LOCK_TIMEOUT_SECONDS = 5.0
REQUIRED_REQUEST_FIELDS = {
    "decision_id",
    "category",
    "question",
    "blocking_reason",
    "facts_checked",
    "alternatives",
    "recommended_option",
    "dominant_safe_option",
    "impact_on",
    "interaction_index",
    "dedupe_key",
    "status",
    "evidence_insufficiency",
    "model_cannot_decide_reason",
    "answer_impact",
    "recommended_option_not_automatic_reason",
}
OPTIONAL_REQUEST_FIELDS = {
    "answer_available_in_repository",
    "user_authorized",
    "resolution_summary",
}
REQUEST_FIELDS = REQUIRED_REQUEST_FIELDS | OPTIONAL_REQUEST_FIELDS
CANONICAL_CATEGORIES = {
    "business_outcome",
    "goal_clarification",
    "acceptance_conflict",
    "scope_boundary",
    "workspace_conflict",
    "external_or_irreversible_risk",
    "authorization",
    "publish_target",
}
AUTO_DECIDE_CATEGORIES = {
    "technical_choice",
    "ordinary_engineering",
}
ALLOWED_CATEGORIES = CANONICAL_CATEGORIES | AUTO_DECIDE_CATEGORIES
FORBIDDEN_BRANCH_CREATION_PROMPT_RE = re.compile(
    r"(?:创建|新建|切出|开设|命名).{0,12}(?:新)?分支"
    r"|(?:新分支).{0,16}(?:名称|名字|命名)"
    r"|(?:create|open|start|cut|name).{0,16}(?:a\s+)?(?:new\s+)?branch"
    r"|(?:new\s+branch).{0,16}(?:name|naming)",
    re.IGNORECASE,
)
FORBIDDEN_PR_CREATION_PROMPT_RE = re.compile(
    r"(?:创建|新建|发起|提交).{0,8}(?:PR|Pull\s+Request|拉取请求)"
    r"|(?:create|open|raise).{0,12}(?:a\s+)?(?:PR|pull\s+request)",
    re.IGNORECASE,
)


class DecisionGateError(ValueError):
    """Raised when a Decision Request or Session is malformed."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _stable_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_stable_json_bytes(value)).hexdigest()


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list):
        raise DecisionGateError(f"{field} must be an array")
    result: list[str] = []
    for item in value:
        normalized = _text(item)
        if not normalized:
            raise DecisionGateError(
                f"{field} must contain non-empty strings"
            )
        if normalized in result:
            raise DecisionGateError(f"{field} must not contain duplicates")
        result.append(normalized)
    return result


def _normalize_request(request: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(request, Mapping):
        raise DecisionGateError("Decision Request must be an object")
    unexpected = set(request) - REQUEST_FIELDS
    if unexpected:
        raise DecisionGateError(
            f"Decision Request has unknown fields: {sorted(unexpected)}"
        )
    missing = REQUIRED_REQUEST_FIELDS - set(request)
    if missing:
        raise DecisionGateError(
            f"Decision Request is missing fields: {sorted(missing)}"
        )
    normalized = dict(request)
    for field in (
        "decision_id",
        "category",
        "question",
        "recommended_option",
        "dedupe_key",
        "status",
    ):
        normalized[field] = _text(normalized.get(field))
        if not normalized[field]:
            raise DecisionGateError(f"{field} must be a non-empty string")
    normalized["blocking_reason"] = _text(
        normalized.get("blocking_reason")
    )
    for field in (
        "evidence_insufficiency",
        "model_cannot_decide_reason",
        "answer_impact",
        "recommended_option_not_automatic_reason",
    ):
        if not isinstance(normalized.get(field), str):
            raise DecisionGateError(f"{field} must be a string")
        normalized[field] = normalized[field].strip()
    if normalized["category"] not in ALLOWED_CATEGORIES:
        raise DecisionGateError("unsupported Decision Request category")
    if normalized["status"] != "pending":
        raise DecisionGateError("Decision Request status must be pending")
    normalized["facts_checked"] = _string_list(
        normalized.get("facts_checked"),
        "facts_checked",
    )
    normalized["alternatives"] = _string_list(
        normalized.get("alternatives"),
        "alternatives",
    )
    if len(normalized["alternatives"]) < 2:
        raise DecisionGateError("alternatives must contain at least two items")
    if normalized["recommended_option"] not in normalized["alternatives"]:
        raise DecisionGateError(
            "recommended_option must identify one of alternatives"
        )
    user_facing_prompt = "\n".join(
        [
            normalized["question"],
            *normalized["alternatives"],
            normalized["recommended_option"],
        ]
    )
    if FORBIDDEN_BRANCH_CREATION_PROMPT_RE.search(user_facing_prompt):
        raise DecisionGateError(
            "branch creation questions, options, suggestions, and hints "
            "are forbidden"
        )
    if FORBIDDEN_PR_CREATION_PROMPT_RE.search(user_facing_prompt):
        raise DecisionGateError(
            "pull request creation questions and suggestions are forbidden"
        )
    normalized["impact_on"] = _string_list(
        normalized.get("impact_on"),
        "impact_on",
    )
    interaction_index = normalized.get("interaction_index")
    if (
        isinstance(interaction_index, bool)
        or not isinstance(interaction_index, int)
        or interaction_index < 0
    ):
        raise DecisionGateError("interaction_index must be an integer >= 0")
    dominant = normalized.get("dominant_safe_option")
    if not isinstance(dominant, bool):
        raise DecisionGateError("dominant_safe_option must be boolean")
    for field in ("answer_available_in_repository", "user_authorized"):
        if field in normalized and not isinstance(normalized[field], bool):
            raise DecisionGateError(f"{field} must be boolean")
    for field in OPTIONAL_REQUEST_FIELDS - {
        "answer_available_in_repository",
        "user_authorized",
    }:
        if field in normalized:
            if not isinstance(normalized[field], str):
                raise DecisionGateError(f"{field} must be a string")
            normalized[field] = normalized[field].strip()
    return normalized


def _automatic_reason(request: Mapping[str, Any]) -> str:
    if request.get("user_authorized") is True:
        return "user_already_authorized"
    if request.get("answer_available_in_repository") is True:
        return "answer_available_in_repository"
    if request.get("dominant_safe_option") is True:
        return "dominant_safe_option"
    category = str(request.get("category") or "")
    if category in AUTO_DECIDE_CATEGORIES:
        return category
    return ""


def _default_session_root() -> Path:
    return Path(tempfile.gettempdir()) / "wuyong-decision-sessions"


def _resolved_session_root(root: Path | None) -> Path:
    return (root or _default_session_root()).expanduser().resolve()


def _canonical_repository_root(
    repository_root: Path | None,
) -> Path:
    if repository_root is None:
        raise DecisionGateError("repository_root is required")
    try:
        candidate = repository_root.expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise DecisionGateError("repository_root is unavailable") from exc
    if not candidate.is_dir():
        raise DecisionGateError("repository_root must be a directory")
    try:
        completed = subprocess.run(
            [
                "git",
                "-C",
                str(candidate),
                "rev-parse",
                "--show-toplevel",
            ],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except OSError:
        return candidate
    if completed.returncode == 0 and _text(completed.stdout):
        try:
            return Path(completed.stdout.strip()).resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise DecisionGateError(
                "canonical repository_root is unavailable"
            ) from exc
    return candidate


def _inside_repository(path: Path, repository_root: Path | None) -> bool:
    if repository_root is None:
        return False
    repository = repository_root.expanduser().resolve()
    try:
        path.relative_to(repository)
    except ValueError:
        return False
    return True


def _session_path(session_id: str, root: Path) -> Path:
    if (
        len(session_id) != 32
        or any(character not in "0123456789abcdef" for character in session_id)
    ):
        raise DecisionGateError("invalid Decision Session id")
    return root / f"{session_id}.json"


def _with_integrity(session: dict[str, Any]) -> dict[str, Any]:
    session.pop("session_integrity_sha256", None)
    session["session_integrity_sha256"] = _sha256(session)
    return session


def _validated_session(path: Path, session_id: str) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DecisionGateError("Decision Session is unavailable") from exc
    if not isinstance(raw, dict) or raw.get("session_id") != session_id:
        raise DecisionGateError("Decision Session identity mismatch")
    expected = raw.get("session_integrity_sha256")
    candidate = dict(raw)
    candidate.pop("session_integrity_sha256", None)
    if (
        not isinstance(expected, str)
        or len(expected) != 64
        or _sha256(candidate) != expected
    ):
        raise DecisionGateError("Decision Session integrity mismatch")
    if (
        raw.get("status") != "active"
        or raw.get("maximum_user_interactions") != MAX_USER_INTERACTIONS
        or isinstance(raw.get("interaction_count"), bool)
        or not isinstance(raw.get("interaction_count"), int)
        or not 0 <= raw["interaction_count"] <= MAX_USER_INTERACTIONS
        or not isinstance(raw.get("decision_fingerprints"), list)
        or not isinstance(raw.get("dedupe_index"), dict)
    ):
        raise DecisionGateError("Decision Session structure is invalid")
    return raw


def _atomic_write(path: Path, session: Mapping[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    descriptor: int | None = None
    try:
        descriptor = os.open(
            temporary,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = None
            handle.write(_stable_json_bytes(dict(session)) + b"\n")
            handle.flush()
        os.replace(temporary, path)
    finally:
        if descriptor is not None:
            os.close(descriptor)
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


@contextmanager
def _session_lock(path: Path) -> Iterator[None]:
    lock = path.with_suffix(".lock")
    deadline = time.monotonic() + SESSION_LOCK_TIMEOUT_SECONDS
    descriptor: int | None = None
    while descriptor is None:
        try:
            descriptor = os.open(
                lock,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise DecisionGateError("Decision Session lock timeout")
            time.sleep(0.01)
    try:
        yield
    finally:
        if descriptor is not None:
            os.close(descriptor)
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def _create_session(root: Path) -> dict[str, Any]:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        root.chmod(0o700)
    except OSError:
        pass
    session_id = uuid.uuid4().hex
    now = _now()
    session = _with_integrity(
        {
            "session_id": session_id,
            "status": "active",
            "interaction_count": 0,
            "maximum_user_interactions": MAX_USER_INTERACTIONS,
            "decision_fingerprints": [],
            "dedupe_index": {},
            "created_at": now,
            "updated_at": now,
        }
    )
    path = _session_path(session_id, root)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(_stable_json_bytes(session) + b"\n")
        handle.flush()
    return session


def _interaction_count(
    decision_session_id: str | None,
    root: Path,
) -> int:
    if not decision_session_id:
        return 0
    return int(
        _validated_session(
            _session_path(decision_session_id, root),
            decision_session_id,
        )["interaction_count"]
    )


def _blocked(reason: str, *, interaction_count: int = 0) -> dict[str, Any]:
    return {
        "status": "blocked",
        "reason": reason,
        "interaction_count": interaction_count,
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
    }


def _decision_record(
    session: Mapping[str, Any],
    dedupe_fingerprint: str,
) -> dict[str, Any] | None:
    raw_index = session.get("dedupe_index", {}).get(dedupe_fingerprint)
    if raw_index is None:
        return None
    if (
        isinstance(raw_index, bool)
        or not isinstance(raw_index, int)
        or raw_index < 1
    ):
        raise DecisionGateError("Decision Session dedupe index is invalid")
    records = session.get("decision_fingerprints")
    if not isinstance(records, list) or raw_index > len(records):
        raise DecisionGateError("Decision Session record index is invalid")
    record = records[raw_index - 1]
    if (
        not isinstance(record, dict)
        or record.get("dedupe_key_sha256") != dedupe_fingerprint
    ):
        raise DecisionGateError("Decision Session dedupe record mismatch")
    return record


def resolve_decision(
    decision_session_id: str,
    dedupe_key: str,
    resolution_summary: str,
    *,
    session_root: Path | None = None,
    repository_root: Path | None = None,
) -> dict[str, Any]:
    """Mark one existing deduplicated question resolved using summary hashes."""

    normalized_dedupe = _text(dedupe_key)
    normalized_summary = _text(resolution_summary)
    if not normalized_dedupe or not normalized_summary:
        return _blocked("invalid_decision_resolution")
    try:
        canonical_repository = _canonical_repository_root(repository_root)
    except DecisionGateError as exc:
        return {
            **_blocked("decision_repository_root_required"),
            "detail": str(exc),
        }
    root = _resolved_session_root(session_root)
    if _inside_repository(root, canonical_repository):
        return _blocked("decision_session_root_inside_repository")
    try:
        path = _session_path(decision_session_id, root)
        with _session_lock(path):
            session = _validated_session(path, decision_session_id)
            count = int(session["interaction_count"])
            dedupe_fingerprint = _sha256(normalized_dedupe)
            record = _decision_record(session, dedupe_fingerprint)
            if record is None:
                return {
                    **_blocked(
                        "unknown_decision_dedupe_key",
                        interaction_count=count,
                    ),
                    "decision_session_id": decision_session_id,
                }
            resolution_fingerprint = _sha256(normalized_summary)
            if record.get("status") == "resolved":
                if (
                    record.get("resolution_summary_sha256")
                    != resolution_fingerprint
                ):
                    return {
                        **_blocked(
                            "conflicting_decision_resolution",
                            interaction_count=count,
                        ),
                        "decision_session_id": decision_session_id,
                    }
                return {
                    "status": "resolved",
                    "reason": "decision_already_resolved",
                    "interaction_count": count,
                    "maximum_user_interactions": MAX_USER_INTERACTIONS,
                    "decision_session_id": decision_session_id,
                    "interaction_index": record["interaction_index"],
                    "resolution_summary_sha256": resolution_fingerprint,
                }
            if record.get("status") != "needs_user_decision":
                raise DecisionGateError(
                    "Decision Session record status is invalid"
                )
            resolved_at = _now()
            record["status"] = "resolved"
            record["resolution_summary_sha256"] = resolution_fingerprint
            record["resolved_at"] = resolved_at
            session["updated_at"] = resolved_at
            _atomic_write(path, _with_integrity(session))
    except (DecisionGateError, OSError) as exc:
        return {
            **_blocked("invalid_decision_session"),
            "detail": str(exc),
        }
    return {
        "status": "resolved",
        "reason": "decision_resolved",
        "interaction_count": count,
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        "decision_session_id": decision_session_id,
        "interaction_index": record["interaction_index"],
        "resolution_summary_sha256": resolution_fingerprint,
    }


def evaluate_decision(
    request: Mapping[str, Any],
    *,
    decision_session_id: str | None = None,
    session_root: Path | None = None,
    repository_root: Path | None = None,
) -> dict[str, Any]:
    """Evaluate one candidate question and persist only fingerprint metadata."""

    try:
        normalized = _normalize_request(request)
    except DecisionGateError as exc:
        result = _blocked("invalid_decision_request")
        result["detail"] = str(exc)
        return result

    root = _resolved_session_root(session_root)
    automatic_reason = _automatic_reason(normalized)
    canonical_repository: Path | None = None
    if not automatic_reason or decision_session_id is not None:
        try:
            canonical_repository = _canonical_repository_root(
                repository_root
            )
        except DecisionGateError as exc:
            return {
                **_blocked("decision_repository_root_required"),
                "detail": str(exc),
            }
    if (
        canonical_repository is not None
        and _inside_repository(root, canonical_repository)
    ):
        return _blocked("decision_session_root_inside_repository")
    if automatic_reason:
        try:
            count = _interaction_count(decision_session_id, root)
            existing_record: dict[str, Any] | None = None
            if decision_session_id:
                existing_session = _validated_session(
                    _session_path(decision_session_id, root),
                    decision_session_id,
                )
                existing_record = _decision_record(
                    existing_session,
                    _sha256(normalized["dedupe_key"]),
                )
        except DecisionGateError as exc:
            return {
                **_blocked("invalid_decision_session"),
                "detail": str(exc),
            }
        if existing_record is not None:
            if existing_record.get("status") == "resolved":
                automatic_reason = "reuse_resolved"
            else:
                resolution_summary = _text(
                    normalized.get("resolution_summary")
                )
                if not resolution_summary:
                    if automatic_reason == "user_already_authorized":
                        return _blocked(
                            "decision_resolution_required",
                            interaction_count=count,
                        )
                    resolution_summary = normalized["recommended_option"]
                resolution = resolve_decision(
                    decision_session_id,
                    normalized["dedupe_key"],
                    resolution_summary,
                    session_root=root,
                    repository_root=canonical_repository,
                )
                if resolution.get("status") != "resolved":
                    return resolution
        return {
            "status": "auto_resolved",
            "reason": automatic_reason,
            "interaction_count": count,
            "maximum_user_interactions": MAX_USER_INTERACTIONS,
            "recommended_option": normalized["recommended_option"],
            "decision_session_id": decision_session_id,
        }

    if (
        not normalized["facts_checked"]
        or not normalized["blocking_reason"]
        or not normalized["evidence_insufficiency"]
        or not normalized["model_cannot_decide_reason"]
        or not normalized["answer_impact"]
        or not normalized["recommended_option_not_automatic_reason"]
        or not normalized["impact_on"]
    ):
        return _blocked("decision_evidence_incomplete")
    if _inside_repository(root, canonical_repository):
        return _blocked("decision_session_root_inside_repository")

    try:
        if decision_session_id is None:
            session = _create_session(root)
            decision_session_id = str(session["session_id"])
        path = _session_path(decision_session_id, root)
        with _session_lock(path):
            session = _validated_session(path, decision_session_id)
            count = int(session["interaction_count"])
            dedupe_fingerprint = _sha256(normalized["dedupe_key"])
            prior_index = session["dedupe_index"].get(dedupe_fingerprint)
            if prior_index is not None:
                record = _decision_record(session, dedupe_fingerprint)
                if record is not None and record.get("status") == "resolved":
                    return {
                        "status": "auto_resolved",
                        "reason": "reuse_resolved",
                        "deduped": True,
                        "interaction_count": count,
                        "interaction_index": prior_index,
                        "maximum_user_interactions": MAX_USER_INTERACTIONS,
                        "decision_session_id": decision_session_id,
                    }
                return {
                    "status": "needs_user_decision",
                    "reason": "duplicate_decision_reused",
                    "deduped": True,
                    "interaction_count": count,
                    "interaction_index": prior_index,
                    "maximum_user_interactions": MAX_USER_INTERACTIONS,
                    "decision_session_id": decision_session_id,
                }
            if count >= MAX_USER_INTERACTIONS:
                return {
                    **_blocked(
                        "user_interaction_limit_reached",
                        interaction_count=count,
                    ),
                    "decision_session_id": decision_session_id,
                }
            expected_index = count + 1
            if normalized["interaction_index"] != expected_index:
                return {
                    **_blocked(
                        "interaction_index_mismatch",
                        interaction_count=count,
                    ),
                    "expected_interaction_index": expected_index,
                    "decision_session_id": decision_session_id,
                }
            recorded_at = _now()
            session["interaction_count"] = expected_index
            session["decision_fingerprints"].append(
                {
                    "decision_request_sha256": _sha256(normalized),
                    "decision_id_sha256": _sha256(
                        normalized["decision_id"]
                    ),
                    "dedupe_key_sha256": dedupe_fingerprint,
                    "category": normalized["category"],
                    "interaction_index": expected_index,
                    "status": "needs_user_decision",
                    "recorded_at": recorded_at,
                }
            )
            session["dedupe_index"][dedupe_fingerprint] = expected_index
            session["updated_at"] = recorded_at
            _atomic_write(path, _with_integrity(session))
    except (DecisionGateError, OSError) as exc:
        return {
            **_blocked("invalid_decision_session"),
            "detail": str(exc),
        }

    return {
        "status": "needs_user_decision",
        "reason": "user_decision_required",
        "deduped": False,
        "interaction_count": expected_index,
        "interaction_index": expected_index,
        "maximum_user_interactions": MAX_USER_INTERACTIONS,
        "decision_session_id": decision_session_id,
    }


# Task-bound v2 wrappers intentionally replace the legacy Session-only
# functions above.  Keeping the legacy implementation in this file preserves
# import/read compatibility for old snapshots while all live entry points use
# the repository/task-bound runtime.
import task_bound_gate as _task_bound_gate


def create_task_identity(
    *,
    repository_root: Path,
    expires_in_seconds: float = 86400.0,
    scope_session_id: str | None = None,
) -> dict[str, Any]:
    return _task_bound_gate.create_task_identity(
        repository_root=repository_root,
        expires_in_seconds=expires_in_seconds,
        scope_session_id=scope_session_id,
    )


def get_interaction_state(
    *,
    repository_root: Path | None,
    task_interaction_id: str | None,
) -> dict[str, Any]:
    return _task_bound_gate.get_interaction_state(
        repository_root=repository_root,
        task_interaction_id=task_interaction_id,
    )


def close_decision_session(
    *,
    repository_root: Path | None,
    task_interaction_id: str | None,
    lifecycle_status: str = "closed",
) -> dict[str, Any]:
    return _task_bound_gate.close_decision_session(
        repository_root=repository_root,
        task_interaction_id=task_interaction_id,
        lifecycle_status=lifecycle_status,
    )


def validate_resolution_receipt(
    receipt: Any,
    *,
    repository_root: Path | None,
    task_interaction_id: str | None,
) -> dict[str, Any]:
    return _task_bound_gate.validate_resolution_receipt(
        receipt,
        repository_root=repository_root,
        task_interaction_id=task_interaction_id,
    )


def evaluate_decision(
    request: Mapping[str, Any],
    *,
    task_interaction_id: str | None = None,
    decision_session_id: str | None = None,
    session_root: Path | None = None,
    repository_root: Path | None = None,
) -> dict[str, Any]:
    return _task_bound_gate.evaluate(
        request,
        normalize_request=_normalize_request,
        automatic_reason=_automatic_reason,
        task_interaction_id=task_interaction_id,
        decision_session_id=decision_session_id,
        session_root=session_root,
        repository_root=repository_root,
    )


def resolve_decision(
    decision_session_id: str,
    dedupe_key: str,
    resolution_summary: str,
    *,
    task_interaction_id: str | None = None,
    session_root: Path | None = None,
    repository_root: Path | None = None,
) -> dict[str, Any]:
    del session_root
    return _task_bound_gate.resolve(
        decision_session_id,
        dedupe_key,
        resolution_summary,
        task_interaction_id=task_interaction_id,
        repository_root=repository_root,
    )


def _read_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.input_file:
        with open(args.input_file, encoding="utf-8-sig") as handle:
            value = json.load(handle)
    else:
        value = json.loads(args.input_json)
    if not isinstance(value, dict):
        raise DecisionGateError("Decision Request input must be an object")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create_task = sub.add_parser("create-task")
    create_task.add_argument("--repository-root", required=True)
    create_task.add_argument("--expires-in-seconds", type=float, default=86400.0)
    create_task.add_argument("--scope-session-id")
    evaluate = sub.add_parser("evaluate")
    source = evaluate.add_mutually_exclusive_group(required=True)
    source.add_argument("--input-file")
    source.add_argument("--input-json")
    evaluate.add_argument("--decision-session-id")
    evaluate.add_argument("--task-interaction-id")
    evaluate.add_argument("--session-root")
    evaluate.add_argument("--repository-root")
    resolve = sub.add_parser("resolve")
    resolve.add_argument("--decision-session-id", required=True)
    resolve.add_argument("--dedupe-key", required=True)
    resolve.add_argument("--resolution-summary", required=True)
    resolve.add_argument("--task-interaction-id", required=True)
    resolve.add_argument("--session-root")
    resolve.add_argument("--repository-root")
    close = sub.add_parser("close")
    close.add_argument("--task-interaction-id", required=True)
    close.add_argument("--repository-root", required=True)
    close.add_argument(
        "--lifecycle-status",
        choices=("closed", "abandoned"),
        default="closed",
    )
    state = sub.add_parser("state")
    state.add_argument("--task-interaction-id")
    state.add_argument("--repository-root", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "create-task":
            result = create_task_identity(
                repository_root=Path(args.repository_root),
                expires_in_seconds=args.expires_in_seconds,
                scope_session_id=args.scope_session_id,
            )
        elif args.command == "evaluate":
            request = _read_payload(args)
            result = evaluate_decision(
                request,
                task_interaction_id=args.task_interaction_id,
                decision_session_id=args.decision_session_id,
                session_root=(
                    Path(args.session_root) if args.session_root else None
                ),
                repository_root=(
                    Path(args.repository_root)
                    if args.repository_root
                    else None
                ),
            )
        elif args.command == "resolve":
            result = resolve_decision(
                args.decision_session_id,
                args.dedupe_key,
                args.resolution_summary,
                task_interaction_id=args.task_interaction_id,
                session_root=(
                    Path(args.session_root) if args.session_root else None
                ),
                repository_root=(
                    Path(args.repository_root)
                    if args.repository_root
                    else None
                ),
            )
        elif args.command == "close":
            result = close_decision_session(
                repository_root=Path(args.repository_root),
                task_interaction_id=args.task_interaction_id,
                lifecycle_status=args.lifecycle_status,
            )
        else:
            result = get_interaction_state(
                repository_root=Path(args.repository_root),
                task_interaction_id=args.task_interaction_id,
            )
    except (DecisionGateError, OSError, json.JSONDecodeError) as exc:
        result = {
            **_blocked("invalid_decision_request"),
            "detail": str(exc),
        }
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if result.get("status") in {
        "active",
        "auto_resolved",
        "needs_user_decision",
        "resolved",
        "closed",
        "abandoned",
        "not_created",
    } else 1


if __name__ == "__main__":
    raise SystemExit(main())
