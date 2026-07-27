#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


SUPPORTED_PATTERNS = {
    "fan-out-and-synthesize",
    "adversarial-verification",
    "generate-and-filter",
    "tournament",
    "loop-until-done-skeleton",
    "commit-range-scan",
    "branch-matrix-scan",
    "diagnose-fix-verify-skeleton",
}
MENU_BRANCHES = {"1", "2", "3", "4", "5", "6"}
NO_WORKFLOW_TASK_KINDS = {"blank-startup", "menu", "clarification", "plan-only"}
WRITE_TASK_KINDS = {"bugfix", "small-task", "large-playdown"}
BRANCH_BY_TASK_KIND = {
    "healthcheck": "1",
    "bugfix": "2",
    "code-analysis": "3",
    "small-task": "4",
    "large-playdown": "5",
    "takeover": "6",
}

NON_EXECUTABLE_TASK_KINDS = {"", "blank", "blank-startup", "startup", "menu", "clarification", "question", "plan", "plan-only"}
FULL_RUNTIME_TASK_KINDS = {"workflow-state-resume", "artifact-repair", "bounded-loop", "multi-wave", "finding-verification"}
PUBLISH_TASK_KINDS = {"publish", "commit", "push", "pr"}
PROFILE_VALUES = {"lite", "full", "ultra", "auto", "not-required"}
SATISFIED_TEST_ORACLE_STATUSES = {"pass", "waived_by_user"}
REQUIRED_SLICE_BOUNDARIES = (
    "slice_id",
    "primary_goal",
    "primary_output",
    "allowed_reads",
    "allowed_writes",
    "allowed_files",
    "no_touch",
    "max_change_budget",
    "verification_command",
    "done_when",
    "stop_when",
    "evidence_required",
)
CHECKPOINT_ADMISSION_SCHEMA_VERSION = "wuyong-checkpoint-admission/v1"
WORKFLOW_CHECKPOINT_BINDING_SCHEMA_VERSION = "wuyong-workflow-checkpoint-binding/v1"
CHECKPOINT_CONTEXT_ARGUMENTS = (
    "route_packet",
    "implementation_root",
    "project_slug",
    "task_id",
)
CHECKPOINT_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
CHECKPOINT_PATH_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
WINDOWS_RESERVED_NAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}
CHECKPOINT_DIGEST_DOMAINS = {
    "implementation_root": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:implementation-root",
    "route": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:route",
    "slice_contract": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:slice-contract",
    "intent": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:intent",
    "decision": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:decision",
    "binding": f"{CHECKPOINT_ADMISSION_SCHEMA_VERSION}:binding",
}
MAX_CHECKPOINT_CONTROL_FILE_BYTES = 2 * 1024 * 1024


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        repo_root = Path(__file__).resolve().parents[2]
        try:
            rel_path = path.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            raise
        for ref in (f":{rel_path}", f"HEAD:{rel_path}"):
            proc = subprocess.run(["git", "show", ref], cwd=repo_root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            if proc.returncode == 0:
                return proc.stdout
        raise


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


def _require_checkpoint_object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _require_secure_checkpoint_read_platform() -> None:
    missing: list[str] = []
    for name in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
        if not hasattr(os, name):
            missing.append(name)
    supports_dir_fd = getattr(os, "supports_dir_fd", set())
    supports_follow_symlinks = getattr(os, "supports_follow_symlinks", set())
    if os.open not in supports_dir_fd:
        missing.append("open(dir_fd)")
    if os.stat not in supports_dir_fd:
        missing.append("stat(dir_fd)")
    if os.stat not in supports_follow_symlinks:
        missing.append("stat(follow_symlinks)")
    if missing:
        raise ValueError(
            "secure checkpoint control-file reads are unsupported on this platform: "
            + ", ".join(missing)
        )


def _canonical_checkpoint_file_parts(
    path: str | os.PathLike[str],
    label: str,
) -> tuple[str, ...]:
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise ValueError(f"{label} path must be a non-empty filesystem path")
    if raw.startswith("//"):
        raise ValueError(
            f"{label} path must use a canonical absolute path with one leading separator"
        )
    absolute = raw if os.path.isabs(raw) else os.path.join(os.getcwd(), raw)
    canonical = os.path.normpath(absolute)
    if (
        absolute != canonical
        or not canonical.startswith(os.sep)
        or canonical.startswith(os.sep * 2)
    ):
        raise ValueError(
            f"{label} path must use canonical absolute path syntax"
        )
    parts = Path(canonical).parts
    if len(parts) < 2 or any(part in {"", ".", ".."} for part in parts[1:]):
        raise ValueError(f"{label} path must name a canonical file")
    return tuple(parts[1:])


def _checkpoint_directory_open_flags() -> int:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    return flags


def _checkpoint_directory_identity(item: os.stat_result) -> tuple[int, int]:
    return item.st_dev, item.st_ino


def _checkpoint_file_identity(
    item: os.stat_result,
) -> tuple[int, int, int, int, int]:
    return (
        item.st_dev,
        item.st_ino,
        item.st_size,
        item.st_mtime_ns,
        item.st_ctime_ns,
    )


def _read_secure_checkpoint_control_file(
    path: str | os.PathLike[str],
    label: str,
) -> str:
    _require_secure_checkpoint_read_platform()
    parts = _canonical_checkpoint_file_parts(path, label)
    directory_descriptors: list[int] = []
    directory_links: list[tuple[int, str, int, tuple[int, int]]] = []
    file_descriptor: int | None = None
    try:
        root_descriptor = os.open(os.sep, _checkpoint_directory_open_flags())
        directory_descriptors.append(root_descriptor)
        parent_descriptor = root_descriptor
        for part in parts[:-1]:
            path_before = os.stat(
                part,
                dir_fd=parent_descriptor,
                follow_symlinks=False,
            )
            child_descriptor = os.open(
                part,
                _checkpoint_directory_open_flags(),
                dir_fd=parent_descriptor,
            )
            directory_descriptors.append(child_descriptor)
            opened = os.fstat(child_descriptor)
            if (
                not stat.S_ISDIR(path_before.st_mode)
                or not stat.S_ISDIR(opened.st_mode)
                or _checkpoint_directory_identity(path_before)
                != _checkpoint_directory_identity(opened)
            ):
                raise ValueError(
                    f"{label} parent changed during secure open"
                )
            directory_links.append(
                (
                    parent_descriptor,
                    part,
                    child_descriptor,
                    _checkpoint_directory_identity(opened),
                )
            )
            parent_descriptor = child_descriptor

        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        file_descriptor = os.open(
            parts[-1],
            flags,
            dir_fd=parent_descriptor,
        )
        opened_before = os.fstat(file_descriptor)
        path_before = os.stat(
            parts[-1],
            dir_fd=parent_descriptor,
            follow_symlinks=False,
        )
        if (
            not stat.S_ISREG(opened_before.st_mode)
            or not stat.S_ISREG(path_before.st_mode)
        ):
            raise ValueError(f"{label} must be a regular file")
        if _checkpoint_file_identity(opened_before) != _checkpoint_file_identity(
            path_before
        ):
            raise ValueError(
                f"{label} changed or was replaced during secure open"
            )
        if opened_before.st_size > MAX_CHECKPOINT_CONTROL_FILE_BYTES:
            raise ValueError(
                f"{label} exceeds {MAX_CHECKPOINT_CONTROL_FILE_BYTES} bytes"
            )

        chunks: list[bytes] = []
        remaining = MAX_CHECKPOINT_CONTROL_FILE_BYTES + 1
        while remaining > 0:
            chunk = os.read(file_descriptor, min(64 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        encoded = b"".join(chunks)
        if len(encoded) > MAX_CHECKPOINT_CONTROL_FILE_BYTES:
            raise ValueError(
                f"{label} exceeds {MAX_CHECKPOINT_CONTROL_FILE_BYTES} bytes"
            )

        opened_after = os.fstat(file_descriptor)
        path_after = os.stat(
            parts[-1],
            dir_fd=parent_descriptor,
            follow_symlinks=False,
        )
        if (
            _checkpoint_file_identity(opened_before)
            != _checkpoint_file_identity(opened_after)
            or _checkpoint_file_identity(opened_after)
            != _checkpoint_file_identity(path_after)
        ):
            raise ValueError(
                f"{label} changed or was replaced during secure read"
            )
        for (
            ancestor_descriptor,
            part,
            child_descriptor,
            identity_before,
        ) in reversed(directory_links):
            child_after = os.fstat(child_descriptor)
            path_after = os.stat(
                part,
                dir_fd=ancestor_descriptor,
                follow_symlinks=False,
            )
            if (
                not stat.S_ISDIR(child_after.st_mode)
                or not stat.S_ISDIR(path_after.st_mode)
                or identity_before != _checkpoint_directory_identity(child_after)
                or identity_before != _checkpoint_directory_identity(path_after)
            ):
                raise ValueError(
                    f"{label} parent changed or was replaced during secure read"
                )
        try:
            return encoded.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"{label} must contain valid UTF-8") from exc
    except ValueError:
        raise
    except OSError as exc:
        raise ValueError(f"cannot securely read {label}") from exc
    finally:
        if file_descriptor is not None:
            os.close(file_descriptor)
        for descriptor in reversed(directory_descriptors):
            os.close(descriptor)


def load_checkpoint_json_object(
    path: str | os.PathLike[str],
    label: str,
) -> dict[str, Any]:
    def reject_constant(value: str) -> None:
        raise ValueError(f"{label} must contain only finite JSON numbers, got {value}")

    def reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"{label} contains duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        value = json.loads(
            _read_secure_checkpoint_control_file(path, label),
            parse_constant=reject_constant,
            object_pairs_hook=reject_duplicate_pairs,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{label} is not valid JSON at line {exc.lineno}, column {exc.colno}"
        ) from exc
    return _require_checkpoint_object(value, label)


def canonical_checkpoint_json(value: Any) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError(
            "checkpoint admission values must contain only finite JSON-compatible data"
        ) from exc


def checkpoint_digest(domain: str, value: Any) -> str:
    if not isinstance(domain, str) or not domain:
        raise ValueError("checkpoint digest domain must be a non-empty string")
    material = domain.encode("utf-8") + b"\0" + canonical_checkpoint_json(value).encode(
        "utf-8"
    )
    return hashlib.sha256(material).hexdigest()


def checkpoint_context_requested(
    route_packet: str | None,
    implementation_root: str | None,
    project_slug: str | None,
    task_id: str | None,
) -> bool:
    values = (route_packet, implementation_root, project_slug, task_id)
    supplied = tuple(value is not None for value in values)
    if any(supplied) and not all(supplied):
        missing = [
            f"--{name.replace('_', '-')}"
            for name, present in zip(CHECKPOINT_CONTEXT_ARGUMENTS, supplied)
            if not present
        ]
        raise ValueError(
            "checkpoint context arguments are all-or-none; missing " + ", ".join(missing)
        )
    return all(supplied)


def _validate_checkpoint_identifier(
    value: Any,
    label: str,
    *,
    path_identifier: bool = False,
) -> str:
    pattern = (
        CHECKPOINT_PATH_IDENTIFIER_PATTERN
        if path_identifier
        else CHECKPOINT_IDENTIFIER_PATTERN
    )
    if not isinstance(value, str) or not pattern.fullmatch(value):
        maximum = 80 if path_identifier else 128
        raise ValueError(
            f"{label} must be a 1-{maximum} character safe identifier containing only "
            "letters, digits, '.', '_' and '-'"
        )
    if value in {".", ".."} or value.endswith("."):
        raise ValueError(f"{label} cannot be a traversal segment or end with '.'")
    if path_identifier and value.casefold() in WINDOWS_RESERVED_NAMES:
        raise ValueError(f"{label} cannot be a reserved filesystem name")
    return value


def _resolve_checkpoint_implementation_root(value: Any) -> Path:
    if not isinstance(value, (str, Path)):
        raise ValueError("implementation_root must be an explicit absolute path")
    candidate = Path(value)
    if not candidate.is_absolute():
        raise ValueError("implementation_root must be an explicit absolute path")
    try:
        resolved = candidate.resolve(strict=True)
    except (FileNotFoundError, OSError) as exc:
        raise ValueError("implementation_root must already exist and resolve safely") from exc
    if not resolved.is_dir():
        raise ValueError("implementation_root must be a directory")
    return resolved


def _validate_checkpoint_route_packet(route_packet: dict[str, Any]) -> str:
    route_id = _validate_checkpoint_identifier(
        route_packet.get("primary_route_id"),
        "route primary_route_id",
    )
    expected = {
        "status": "ok",
        "execution_mode": "managed-workflow",
        "workflow_control_required": True,
        "workflow_control_gate_status": "pending-admission",
        "task_persistence_required": True,
        "runtime_artifacts": "project-local-on-admission",
    }
    inconsistent = [
        field for field, value in expected.items() if route_packet.get(field) != value
    ]
    if inconsistent:
        raise ValueError(
            "checkpoint route packet is inconsistent with managed admission: "
            + ", ".join(inconsistent)
        )
    return route_id


def _validate_checkpoint_decision(decision: dict[str, Any]) -> None:
    if decision.get("workflow_admission_version") != "v2":
        raise ValueError("checkpoint workflow control decision must retain admission v2")
    if decision.get("status") not in {"contract-required", "full-runtime"}:
        raise ValueError(
            "checkpoint workflow control decision must be contract-required or full-runtime"
        )
    if (
        decision.get("boundary_status") != "satisfied"
        or decision.get("missing_boundaries") != []
        or decision.get("workflow_control_execution_ready") is not True
    ):
        raise ValueError(
            "checkpoint workflow control decision is not ready for managed persistence"
        )


def build_checkpoint_admission(
    *,
    route_packet: dict[str, Any],
    implementation_root: str | Path,
    project_slug: str,
    task_id: str,
    slice_contract: dict[str, Any],
    intent: dict[str, Any],
    workflow_control_decision: dict[str, Any],
) -> dict[str, str]:
    route_packet = _require_checkpoint_object(route_packet, "route packet")
    slice_contract = _require_checkpoint_object(slice_contract, "slice contract")
    intent = _require_checkpoint_object(intent, "intent")
    workflow_control_decision = _require_checkpoint_object(
        workflow_control_decision,
        "workflow control decision",
    )
    route_id = _validate_checkpoint_route_packet(route_packet)
    _validate_checkpoint_decision(workflow_control_decision)
    root = _resolve_checkpoint_implementation_root(implementation_root)
    normalized_project_slug = _validate_checkpoint_identifier(
        project_slug,
        "project_slug",
        path_identifier=True,
    )
    normalized_task_id = _validate_checkpoint_identifier(
        task_id,
        "task_id",
        path_identifier=True,
    )
    slice_id = _validate_checkpoint_identifier(
        slice_contract.get("slice_id"),
        "slice_id",
    )
    binding_material = {
        "schema_version": CHECKPOINT_ADMISSION_SCHEMA_VERSION,
        "project_slug": normalized_project_slug,
        "implementation_root_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["implementation_root"],
            str(root),
        ),
        "task_id": normalized_task_id,
        "route_id": route_id,
        "route_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["route"],
            route_packet,
        ),
        "slice_id": slice_id,
        "slice_contract_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["slice_contract"],
            slice_contract,
        ),
        "intent_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["intent"],
            intent,
        ),
        "decision_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["decision"],
            workflow_control_decision,
        ),
    }
    return {
        **binding_material,
        "binding_sha256": checkpoint_digest(
            CHECKPOINT_DIGEST_DOMAINS["binding"],
            binding_material,
        ),
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def emit(payload: dict[str, Any], fmt: str) -> int:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    ok = {
        "workflow_control_decided",
        "not_applicable_non_executable",
        "no-runtime-artifact",
        "workflow_route_classified",
        "workflow_pattern_recommended",
        "wizard_workflow_route_packet_ready",
        "wizard_workflow_compiled",
        "wizard_workflow_run_dry_ready",
        "wizard_workflow_resume_ready",
        "auto_workflow_prepared",
        "auto_workflow_started",
        "host_capability_required",
        "planning_required",
    }
    return 0 if payload.get("status") in ok else 1


def fail(code: str, message: str, fmt: str, recoverability: str = "inspect-input") -> int:
    return emit({"status": "FAIL", "error_code": code, "message": message, "recoverability": recoverability}, fmt)


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def string_list(value: Any) -> list[str]:
    return [str(item) for item in as_list(value) if str(item)]


def unique_strings(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = str(value).strip()
        if not item or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def dependency_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return unique_strings(string_list(value))
    text = str(value or "").strip()
    if not text or text.lower() == "none":
        return []
    items: list[str] = []
    for raw in text.split(","):
        item = raw.strip()
        item = item.replace(" when present", "").replace(" if present", "").strip()
        if item and item.lower() != "none":
            items.append(item)
    return unique_strings(items)


def worktree_id_for(work_unit_id: str) -> str:
    return f"wt-{safe_id(work_unit_id)}"


def short_hash(payload: Any, length: int = 12) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def safe_id(value: str) -> str:
    result = "".join(ch if ch.isalnum() else "-" for ch in value).strip("-").lower()
    return result or "workflow-route"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def compiler_path() -> Path:
    return Path(__file__).resolve().with_name("workflow_pattern_compiler.py")


def orchestrator_path() -> Path:
    return Path(__file__).resolve().with_name("workflow_orchestrator.py")


def is_under(path: Path, parent: Path) -> bool:
    resolved_path = path.resolve()
    resolved_parent = parent.resolve()
    return resolved_path == resolved_parent or resolved_parent in resolved_path.parents


def wizard_next_action_record(
    kind: str,
    label_zh: str,
    *,
    recommended_command: str = "",
    requires_user_confirmation: bool = False,
    requires_foundation: bool = False,
    requires_refs: bool = False,
    writes_artifacts: bool = False,
    writes_codex_context: bool = False,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "label_zh": label_zh,
        "recommended_command": recommended_command,
        "requires_user_confirmation": requires_user_confirmation,
        "requires_foundation": requires_foundation,
        "requires_refs": requires_refs,
        "executes_workflow": False,
        "spawns_agents": False,
        "writes_codex_context": writes_codex_context,
        "writes_artifacts": writes_artifacts,
    }


def blocked_next_action(message: str = "需要先处理阻塞条件。") -> dict[str, Any]:
    return wizard_next_action_record(
        "blocked",
        message,
        requires_user_confirmation=True,
        writes_artifacts=False,
    )


def path_guard_failure(path: Path, runtime_root: Path, message: str) -> dict[str, Any]:
    return {
        "status": "planning_required",
        "error_code": "output_outside_runtime_root",
        "message": message,
        "path": str(path),
        "runtime_root": str(runtime_root),
        "recoverability": "use-runtime-artifact-root-or-explicit-override",
        "execution_claim": "not_executed",
        "wizard_next_action_record": blocked_next_action("输出路径不在允许的 runtime artifact root 内。"),
    }


def validate_output_path(path: Path, runtime_root: Path, allow_outside: bool) -> dict[str, Any] | None:
    resolved_path = path.resolve()
    resolved_runtime_root = runtime_root.resolve()
    if is_under(resolved_path, resolved_runtime_root):
        return None
    if not allow_outside:
        return path_guard_failure(
            resolved_path,
            resolved_runtime_root,
            "output path must stay under runtime_root unless --allow-output-outside-runtime-root is set",
        )
    parts = set(resolved_path.parts)
    if "codex_context" in parts:
        return path_guard_failure(resolved_path, resolved_runtime_root, "output override cannot write to codex_context")
    if ".git" in parts:
        return path_guard_failure(resolved_path, resolved_runtime_root, "output override cannot write to .git")
    skill_source = repo_root() / "wuyong-workflow-runtime"
    if is_under(resolved_path, skill_source):
        return path_guard_failure(resolved_path, resolved_runtime_root, "output override cannot write to workflow skill source")
    temp_root = Path(tempfile.gettempdir()).resolve()
    artifact_root = resolved_runtime_root.parent
    if is_under(resolved_path, temp_root) or is_under(resolved_path, artifact_root):
        return None
    if is_under(resolved_path, repo_root()):
        return path_guard_failure(resolved_path, resolved_runtime_root, "output override cannot write to repo source paths")
    return None


def load_optional_json(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    payload = load_json(Path(path))
    return payload if isinstance(payload, dict) else {}


def load_slice_contract(path: str | None) -> tuple[dict[str, Any], list[str]]:
    if not path:
        return {}, ["slice_contract"]
    slice_path = Path(path)
    if not slice_path.exists():
        return {}, ["slice_contract"]
    payload = load_json(slice_path)
    if not isinstance(payload, dict):
        return {}, ["slice_contract_object"]
    missing = [field for field in ("slice_id", "primary_goal", "primary_output") if not payload.get(field)]
    return payload, missing


def selected_menu_branch(intent: dict[str, Any]) -> str:
    branch, _ = selected_menu_branch_with_status(intent)
    return branch


def selected_menu_branch_with_status(intent: dict[str, Any]) -> tuple[str, str]:
    branch = str(intent.get("selected_menu_branch") or "")
    if branch in MENU_BRANCHES:
        return branch, "explicit"
    task_kind = str(intent.get("task_kind") or "unknown")
    if task_kind in BRANCH_BY_TASK_KIND:
        return BRANCH_BY_TASK_KIND[task_kind], "inferred_from_task_kind"
    return "6", "defaulted_unknown_to_takeover"


def explicit_skill_calls(intent: dict[str, Any]) -> set[str]:
    values = [
        item
        for key in ("explicit_skill_calls", "requested_skills")
        for item in as_list(intent.get(key))
    ]
    return {str(item) for item in values if str(item)}


def explicit_loop_requested(intent: dict[str, Any]) -> bool:
    calls = explicit_skill_calls(intent)
    requested_skill = str(intent.get("requested_skill") or "")
    route_modifiers = {
        str(item)
        for key in ("route_modifier", "requested_modifiers")
        for item in as_list(intent.get(key))
        if str(item)
    }
    return bool(
        intent.get("user_requested_loop")
        or intent.get("explicit_loop_intent")
        or "wuyong-loop-task" in calls
        or requested_skill == "wuyong-loop-task"
        or "bounded-loop" in route_modifiers
    )


def requested_habit_profile(intent: dict[str, Any]) -> str:
    calls = explicit_skill_calls(intent)
    route_modifier = str(intent.get("route_modifier") or "")
    if intent.get("user_requested_habit_ultra") or intent.get("user_requested_ultra") or "wuyong-habit-ultra" in calls or route_modifier == "ultra-workflow":
        return "ultra"
    if intent.get("user_requested_habit_full") or "wuyong-habit-full" in calls:
        return "full"
    if intent.get("user_requested_habit_lite") or "wuyong-habit-lite" in calls:
        return "lite"
    return "none"


def explicit_delegation_requested(intent: dict[str, Any]) -> bool:
    profile = requested_habit_profile(intent)
    text = " ".join(
        str(intent.get(key) or "")
        for key in ("user_text", "matched_intent", "request", "prompt")
    ).lower()
    return bool(
        profile in {"lite", "full", "ultra"}
        or intent.get("user_requested_multi_agent")
        or intent.get("user_requested_parallel")
        or intent.get("user_requested_parallel_verification")
        or intent.get("user_requested_verifier")
        or intent.get("user_requested_tournament")
        or intent.get("user_requested_loop")
        or any(
            token in text
            for token in (
                "multi-agent",
                "multi agent",
                "多 agent",
                "多 agents",
                "并发",
                "并行",
                "尽可能并发",
                "自动并发",
                "自动补位",
                "继续启动",
                "agent 完成后继续启动",
                "parallel",
            )
        )
    )


def explicit_workflow_requested(intent: dict[str, Any]) -> bool:
    route_modifier = str(intent.get("route_modifier") or "")
    calls = explicit_skill_calls(intent)
    text = " ".join(
        str(intent.get(key) or "")
        for key in ("user_text", "matched_intent", "request", "prompt")
    ).lower()
    return bool(
        intent.get("user_requested_workflow")
        or intent.get("user_requested_workflow_runtime")
        or intent.get("user_requested_auto_workflow")
        or intent.get("user_requested_ref_analysis")
        or explicit_loop_requested(intent)
        or str(intent.get("task_type") or "").lower() == "execution"
        or "wuyong-workflow-runtime" in calls
        or "wuyong-runtime-execution" in calls
        or route_modifier in {"workflow-runtime", "ultra-workflow"}
        or "workflow runtime" in text
        or "runtime execution" in text
        or "aiskill.runtime_bridge.execute" in text
    )


def explicit_runtime_execution_requested(intent: dict[str, Any]) -> bool:
    route_modifier = str(intent.get("route_modifier") or "")
    calls = explicit_skill_calls(intent)
    text = " ".join(
        str(intent.get(key) or "")
        for key in ("user_text", "matched_intent", "request", "prompt")
    ).lower()
    return bool(
        str(intent.get("task_type") or "").lower() == "execution"
        or intent.get("user_requested_runtime_execution")
        or intent.get("user_requested_runtime_execution_layer")
        or "wuyong-runtime-execution" in calls
        or route_modifier == "runtime-execution"
        or "wuyong-runtime-execution" in text
        or "runtime execution" in text
        or "runtime execution layer" in text
        or "aiskill.runtime_bridge.execute" in text
        or "execute work_unit" in text
    )


def executable_source(unit: dict[str, Any]) -> dict[str, Any]:
    nested = unit.get("runtime_execution")
    return nested if isinstance(nested, dict) else unit


def is_executable_work_unit(unit: dict[str, Any]) -> bool:
    source = executable_source(unit)
    return bool(
        isinstance(source, dict)
        and (source.get("id") or source.get("work_unit_id"))
        and source.get("action")
        and "target" in source
        and isinstance(source.get("params"), dict)
    )


def executable_work_unit_count(executable_work_units: list[dict[str, Any]]) -> int:
    return sum(1 for unit in executable_work_units if is_executable_work_unit(unit))


def executable_work_unit_ids(executable_work_units: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for unit in executable_work_units:
        if not is_executable_work_unit(unit):
            continue
        source = executable_source(unit)
        unit_id = str(source.get("work_unit_id") or source.get("id") or "")
        if unit_id and unit_id not in ids:
            ids.append(unit_id)
    return ids


def provided_executable_work_units(intent: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in ("executable_work_units", "materialized_executable_work_units"):
        for item in as_list(intent.get(key)):
            if isinstance(item, dict) and is_executable_work_unit(item):
                rows.append(item)
    for item in provided_materialized_work_units(intent):
        if is_executable_work_unit(item):
            rows.append(item)
    return rows


def runtime_execution_layer_record(intent: dict[str, Any], executable_work_units: list[dict[str, Any]]) -> dict[str, Any]:
    requested = explicit_runtime_execution_requested(intent)
    executable_count = executable_work_unit_count(executable_work_units)
    status = "disabled"
    if requested:
        status = "ready" if executable_count else "planning_required"
    return {
        "status": status,
        "requested": requested,
        "skill": "wuyong-runtime-execution",
        "hook": "workflow-runtime.after_decompose",
        "bridge_call": "aiskill.runtime_bridge.execute(work_unit)",
        "work_unit_schema": "id/action/target/params",
        "executable_work_unit_count": executable_count,
        "executable_work_unit_ids": executable_work_unit_ids(executable_work_units),
        "execution_claim": "not_executed",
        "raw_evidence_policy": "artifact-root-only",
        "observation_required": [
            "backend_state",
            "frontend_state",
            "electron_state",
            "logs",
            "api_response",
            "process_state",
        ],
        "result_required_fields": ["success", "state_change", "observation", "evidence"],
        "completion_requires": [
            "runtime execution occurred",
            "system state changed",
            "observation captured",
            "independent verifier confirmed",
        ],
    }


def expected_deliverables(intent: dict[str, Any]) -> list[str]:
    return string_list(intent.get("expected_deliverables"))


def provided_materialized_work_units(intent: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in as_list(intent.get("materialized_work_units")):
        if isinstance(item, dict):
            rows.append(item)
    return rows


def multi_deliverable_task(intent: dict[str, Any]) -> bool:
    return bool(intent.get("multi_deliverable_task") or len(expected_deliverables(intent)) >= 2)


def deliverable_has(intent: dict[str, Any], *needles: str) -> bool:
    haystack = " ".join(expected_deliverables(intent)).lower()
    return any(needle in haystack for needle in needles)


def work_unit_descriptor(
    work_unit_id: str,
    role: str,
    scope: str,
    expected_output: str,
    verification_hint: str,
    *,
    slice_contract: dict[str, Any],
    dependency: str = "none",
    resource_class: str = "readonly",
    risk_level: str = "medium",
    can_run_parallel: bool = True,
    conflict_boundary: str = "read-only",
) -> dict[str, Any]:
    allowed_reads = string_list(slice_contract.get("allowed_reads"))
    allowed_writes = string_list(slice_contract.get("allowed_writes") or slice_contract.get("allowed_files"))
    allowed_paths = unique_strings([*allowed_reads, *allowed_writes]) or ["."]
    depends_on = dependency_list(dependency)
    unit: dict[str, Any] = {
        "work_unit_id": work_unit_id,
        "role": role,
        "scope": scope,
        "scope_key": scope,
        "resource_class": resource_class,
        "state": "ready",
        "status": "ready",
        "depends_on": depends_on,
        "allowed_paths": allowed_paths,
        "no_touch_paths": string_list(slice_contract.get("no_touch")),
        "risk_level": risk_level,
        "allowed_reads": allowed_reads,
        "allowed_writes": allowed_writes,
        "expected_output": expected_output,
        "verification_hint": verification_hint,
        "dependency": dependency,
        "can_run_parallel": can_run_parallel,
        "conflict_boundary": conflict_boundary,
    }
    if resource_class == "write_candidate":
        unit["worktree_id"] = worktree_id_for(work_unit_id)
        unit["write_paths"] = allowed_writes or string_list(slice_contract.get("allowed_files")) or allowed_paths
    return unit


def finalize_work_unit_dependencies(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unit_ids = {str(unit.get("work_unit_id") or "") for unit in units}
    for unit in units:
        raw_dependency = str(unit.get("dependency") or "")
        depends_on = dependency_list(unit.get("depends_on")) if "depends_on" in unit else dependency_list(raw_dependency)
        if "when present" in raw_dependency or "if present" in raw_dependency:
            depends_on = [dependency for dependency in depends_on if dependency in unit_ids]
        if "implementation-worker" in unit_ids and unit.get("work_unit_id") in {"integration-worker", "verifier-worker"}:
            depends_on.append("implementation-worker")
        unit["depends_on"] = unique_strings(depends_on)
    return units



ULTRA_WORKFLOW_MAX_EXPLICIT_TARGET = 16
ULTRA_SEMANTIC_DIMENSIONS: list[tuple[str, str, str, str]] = [
    (
        "instruction-analysis",
        "instruction and route analysis",
        "trace wizard route, habit profile, workflow runtime, and user constraints",
        "route/profile/runtime constraints are explicit and sourced",
    ),
    (
        "materialization-policy",
        "work unit materialization policy",
        "inspect why work units can be split or must be downshifted",
        "materialization count is justified by independent scope or constraint evidence",
    ),
    (
        "concurrency-gate",
        "habit concurrency gate",
        "inspect capacity, conflict, dependency, and first-wave spawn limits",
        "downshift causes are concrete and not a silent fallback",
    ),
    (
        "runtime-capability",
        "runtime capability and spawn driver gate",
        "inspect host delegation capability, spawn evidence, and refill requirements",
        "real delegation requirements are separated from role-only planning",
    ),
    (
        "verification-design",
        "verification and regression design",
        "define acceptance, negative, and regression checks for the active slice",
        "verification is runnable or explicitly marked as blocked/unverified",
    ),
    (
        "boundary-risk",
        "path boundary and ownership risk",
        "inspect allowed/no-touch boundaries, publish risk, and ownership gates",
        "findings name affected boundaries and excluded paths",
    ),
    (
        "compatibility-scan",
        "compatibility and legacy behavior scan",
        "inspect lite/full/ultra and route compatibility impacts",
        "compatibility findings distinguish intended behavior from regression risk",
    ),
    (
        "evidence-lifecycle",
        "evidence lifecycle and closeout scan",
        "inspect evidence placement, context/artifact split, and completion claims",
        "raw evidence stays artifact-root-only and completion claims remain evidence-backed",
    ),
]


def positive_int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def ultra_workflow_materialization_target(_intent: dict[str, Any]) -> int:
    """Compatibility helper; profiles no longer synthesize a unit count."""

    return 0


def should_expand_ultra_workflow_units(_intent: dict[str, Any]) -> bool:
    """Ultra uses supplied or deliverable-derived independent units only."""

    return False


def ultra_scope_candidates(slice_contract: dict[str, Any]) -> list[str]:
    return unique_strings(
        [
            *string_list(slice_contract.get("allowed_reads")),
            *string_list(slice_contract.get("allowed_files")),
            *string_list(slice_contract.get("allowed_writes")),
        ]
    ) or ["."]


def ultra_shard_descriptor(
    work_unit_id: str,
    role: str,
    scope: str,
    expected_output: str,
    verification_hint: str,
    *,
    slice_contract: dict[str, Any],
    allowed_paths: list[str],
    scope_key: str,
    risk_level: str = "low",
) -> dict[str, Any]:
    allowed_reads = string_list(slice_contract.get("allowed_reads"))
    unit = work_unit_descriptor(
        work_unit_id,
        role,
        scope,
        expected_output,
        verification_hint,
        slice_contract=slice_contract,
        resource_class="readonly",
        risk_level=risk_level,
        can_run_parallel=True,
        conflict_boundary="read-only semantic shard",
    )
    unit["allowed_paths"] = unique_strings(allowed_paths) or unique_strings([*allowed_reads, *string_list(slice_contract.get("allowed_files"))]) or ["."]
    unit["allowed_reads"] = [path for path in unit["allowed_paths"] if path in allowed_reads] or allowed_reads
    unit["allowed_writes"] = []
    unit["scope_key"] = scope_key
    unit["dedupe_key"] = scope_key
    unit["dependency"] = "none"
    unit["depends_on"] = []
    return unit


def expand_ultra_workflow_units(units: list[dict[str, Any]], slice_contract: dict[str, Any], intent: dict[str, Any]) -> None:
    target = ultra_workflow_materialization_target(intent)
    if target <= 0 or len(units) >= target:
        return
    existing_ids = {str(unit.get("work_unit_id") or "") for unit in units}
    existing_scope_keys = {str(unit.get("scope_key") or "") for unit in units}

    def add(candidate: dict[str, Any]) -> None:
        if len(units) >= target:
            return
        unit_id = str(candidate.get("work_unit_id") or "")
        scope_key = str(candidate.get("scope_key") or "")
        if not unit_id or not scope_key or unit_id in existing_ids or scope_key in existing_scope_keys:
            return
        units.append(candidate)
        existing_ids.add(unit_id)
        existing_scope_keys.add(scope_key)

    for index, scope in enumerate(ultra_scope_candidates(slice_contract), start=1):
        safe_scope = safe_id(scope)
        add(
            ultra_shard_descriptor(
                f"ultra-scope-{index}-worker",
                "ultra-semantic-scope-analysis",
                f"analyze independent allowed scope: {scope}",
                f"bounded findings for allowed scope {scope}",
                "scope-specific findings cite allowed paths and avoid no-touch paths",
                slice_contract=slice_contract,
                allowed_paths=[scope],
                scope_key=f"ultra-scope:{safe_scope}",
            )
        )

    all_allowed_paths = unique_strings(
        [
            *string_list(slice_contract.get("allowed_reads")),
            *string_list(slice_contract.get("allowed_files")),
            *string_list(slice_contract.get("allowed_writes")),
        ]
    ) or ["."]
    for dimension_id, label, scope, verification_hint in ULTRA_SEMANTIC_DIMENSIONS:
        add(
            ultra_shard_descriptor(
                f"ultra-{dimension_id}-worker",
                f"ultra-{dimension_id}",
                scope,
                f"bounded findings for {label}",
                verification_hint,
                slice_contract=slice_contract,
                allowed_paths=all_allowed_paths,
                scope_key=f"ultra-dimension:{dimension_id}",
            )
        )

def suggested_work_units(slice_contract: dict[str, Any], intent: dict[str, Any]) -> list[dict[str, Any]]:
    materialized = provided_materialized_work_units(intent)
    if materialized:
        return finalize_work_unit_dependencies(materialized)
    if not (explicit_delegation_requested(intent) or explicit_workflow_requested(intent) or multi_deliverable_task(intent)):
        return []
    units: list[dict[str, Any]] = []

    def add(unit: dict[str, Any]) -> None:
        if not any(existing.get("work_unit_id") == unit["work_unit_id"] for existing in units):
            units.append(unit)

    if deliverable_has(intent, "fact", "facts", "summary", "analysis", "scan", "source"):
        add(
            work_unit_descriptor(
                "facts-worker",
                "facts-extraction",
                "extract bounded facts from allowed reads",
                "facts summary with source refs",
                "source refs present and no raw evidence in codex_context",
                slice_contract=slice_contract,
            )
        )
    if deliverable_has(intent, "diagram", "svg", "image", "artifact", "chart"):
        add(
            work_unit_descriptor(
                "artifact-worker",
                "artifact-generation",
                "generate requested diagram or artifact from extracted facts",
                "diagram or artifact draft",
                "artifact path plus render/structure check",
                slice_contract=slice_contract,
            )
        )
    if deliverable_has(intent, "fix", "implementation", "code", "patch", "修复", "实现", "代码"):
        add(
            work_unit_descriptor(
                "implementation-worker",
                "bounded-implementation",
                "prepare a bounded implementation candidate inside the active slice",
                "candidate implementation notes or patch plan within allowed files",
                "candidate remains inside allowed/no-touch boundaries and still needs Verification Gate",
                slice_contract=slice_contract,
                dependency="facts-worker when present",
                resource_class="write_candidate",
                conflict_boundary="allowed write boundary",
            )
        )
    if deliverable_has(intent, "markdown", "doc", "document", "report", "integration", "written", "explanation"):
        add(
            work_unit_descriptor(
                "integration-worker",
                "markdown-integration",
                "integrate facts and artifacts into final written output",
                "integrated markdown/report",
                "links to facts and artifacts are preserved",
                slice_contract=slice_contract,
                dependency="facts-worker, artifact-worker when present",
                resource_class="integration",
                can_run_parallel=False,
                conflict_boundary="single integration target",
            )
        )
    if deliverable_has(intent, "verification", "verifier", "test", "audit"):
        add(
            work_unit_descriptor(
                "verifier-worker",
                "independent-verification",
                "independently verify the deliverable and evidence links",
                "verification findings",
                "Verification Gate still required",
                slice_contract=slice_contract,
                dependency="facts-worker, artifact-worker, integration-worker when present",
                resource_class="verification",
            )
        )
    if deliverable_has(intent, "audit", "auditor", "review", "reviewer"):
        add(
            work_unit_descriptor(
                "auditor-worker",
                "independent-auditor",
                "audit final output and delegation evidence boundaries",
                "auditor findings",
                "auditor records evidence gaps without claiming execution",
                slice_contract=slice_contract,
                dependency="facts-worker, integration-worker when present",
                resource_class="readonly",
                can_run_parallel=True,
                conflict_boundary="read-only audit",
            )
        )
    if should_expand_ultra_workflow_units(intent):
        expand_ultra_workflow_units(units, slice_contract, intent)
    if not units:
        add(
            work_unit_descriptor(
                "facts-worker",
                "facts-extraction",
                "extract bounded facts from allowed reads",
                "facts summary with source refs",
                "source refs present and no raw evidence in codex_context",
                slice_contract=slice_contract,
            )
        )
        add(
            work_unit_descriptor(
                "integration-worker",
                "integration",
                "integrate independent findings into the requested output",
                "integrated output draft",
                "integration cites worker outputs",
                slice_contract=slice_contract,
                dependency="facts-worker",
                resource_class="integration",
                can_run_parallel=False,
                conflict_boundary="single integration target",
            )
        )
        add(
            work_unit_descriptor(
                "verifier-worker",
                "independent-verification",
                "verify the output against the acceptance criteria",
                "verification findings",
                "Verification Gate still required",
                slice_contract=slice_contract,
                dependency="integration-worker",
                resource_class="verification",
            )
        )
    return finalize_work_unit_dependencies(units)


def delegation_decision_hint(slice_contract: dict[str, Any], intent: dict[str, Any]) -> dict[str, Any]:
    explicit_delegation = explicit_delegation_requested(intent)
    explicit_workflow = explicit_workflow_requested(intent)
    profile = requested_habit_profile(intent)
    if profile == "none" and explicit_workflow:
        profile = "auto"
    units = suggested_work_units(slice_contract, intent)
    should_materialize = bool(explicit_delegation or explicit_workflow or multi_deliverable_task(intent) or len(units) >= 2)
    no_spawn_requires_downshift = bool(explicit_delegation or explicit_workflow or len(units) >= 2)
    continuous_required = False  # fixed-pool refill policy retired
    return {
        "explicit_delegation_intent": explicit_delegation,
        "explicit_workflow_intent": explicit_workflow,
        "continuous_refill_required": continuous_required,
        "requested_habit_profile": profile,
        "canonical_habit_skill": "wuyong-habit",
        "normalized_habit_profile": profile if profile != "none" else "",
        "workflow_route_requested": explicit_workflow,
        "multi_deliverable_task": multi_deliverable_task(intent),
        "expected_deliverables": expected_deliverables(intent),
        "should_materialize_work_units": should_materialize,
        "materializable_work_unit_count": len(units),
        "suggested_work_unit_count": len(units),
        "silent_no_spawn_allowed": not no_spawn_requires_downshift,
        "no_spawn_requires_downshift_record": no_spawn_requires_downshift,
        "no_refill_requires_downshift_record": continuous_required,
        "evidence_requirement": "runtime_agent_id or spawn_call_id for real delegation; role-only checklist is not evidence",
    }


def continuous_refill_policy(_intent: dict[str, Any]) -> dict[str, Any]:
    """Parse-compatible tombstone; workflow no longer maintains an agent pool."""

    return {
        "status": "retired",
        "enabled": False,
        "maintain_until_exhausted": False,
        "no_refill_requires_downshift_record": False,
        "reason": "fixed profile targets and continuous refill are retired",
    }


def forced_wizard_workflow_mode(intent: dict[str, Any]) -> bool:
    requested_mode = str(intent.get("workflow_execution_mode") or "")
    route_modifier = str(intent.get("route_modifier") or "")
    task_kind = str(intent.get("task_kind") or "")
    return bool(
        not requested_mode
        and not route_modifier
        and task_kind not in NO_WORKFLOW_TASK_KINDS
        and intent.get("user_requested_workflow")
        and not intent.get("user_requested_auto_workflow")
        and not intent.get("user_requested_auto_agents")
        and not intent.get("user_requested_background_runtime")
    )


def auto_authorization_source(intent: dict[str, Any], *, forced_wizard: bool = False) -> str:
    if forced_wizard:
        return "explicit-workflow-skill"
    route_modifier = str(intent.get("route_modifier") or "")
    if route_modifier in {"workflow-runtime", "ultra-workflow"}:
        return "route_modifier-workflow-runtime"
    if intent.get("explicit_user_confirmation"):
        return "explicit-user-confirmation"
    return "explicit-workflow-skill"


def auto_workflow_policy(intent: dict[str, Any]) -> dict[str, Any]:
    requested_mode = str(intent.get("workflow_execution_mode") or "")
    allowed_modes = {"manual", "managed-auto-readonly", "managed-auto-within-contract", "managed-auto-gated"}
    explicit = explicit_workflow_requested(intent)
    forced_wizard = forced_wizard_workflow_mode(intent)
    mode = requested_mode if requested_mode in allowed_modes else "manual"
    if explicit and mode == "manual" and forced_wizard:
        mode = "managed-auto-readonly"
    if explicit and mode == "manual" and bool(intent.get("user_requested_auto_workflow")):
        mode = "managed-auto-readonly"
    if explicit and mode == "manual" and str(intent.get("route_modifier") or "") in {"workflow-runtime", "ultra-workflow"}:
        mode = "managed-auto-readonly"
    if bool(intent.get("allow_auto_write_within_contract")):
        mode = "managed-auto-within-contract"
    auto_enabled = mode.startswith("managed-auto")
    return {
        "workflow_execution_mode": mode,
        "workflow_auto_authorization_source": auto_authorization_source(intent, forced_wizard=forced_wizard) if auto_enabled else "",
        "auto_background_runtime": bool(intent.get("user_requested_background_runtime")),
        "auto_agent_execution": bool(intent.get("user_requested_auto_agents") or auto_enabled),
        "auto_write_policy": "within-contract-gated" if mode == "managed-auto-within-contract" else "explicit-confirmation-required" if mode == "managed-auto-gated" else "blocked",
        "auto_commit_policy": "forbidden",
        "auto_push_policy": "forbidden",
        "user_requested_auto_workflow": bool(intent.get("user_requested_auto_workflow")),
        "user_requested_background_runtime": bool(intent.get("user_requested_background_runtime")),
        "user_requested_auto_agents": bool(intent.get("user_requested_auto_agents") or auto_enabled),
        "allow_auto_write_within_contract": bool(intent.get("allow_auto_write_within_contract")),
    }


def apply_auto_policy_to_contract(path: Path, intent: dict[str, Any]) -> dict[str, Any]:
    contract = load_json(path)
    if not isinstance(contract, dict):
        return {}
    policy = auto_workflow_policy(intent)
    contract.update(
        {
            "workflow_execution_mode": policy["workflow_execution_mode"],
            "workflow_auto_authorization_source": policy["workflow_auto_authorization_source"],
            "auto_background_runtime": policy["auto_background_runtime"],
            "auto_agent_execution": policy["auto_agent_execution"],
            "auto_write_policy": policy["auto_write_policy"],
            "auto_commit_policy": "forbidden",
            "auto_push_policy": "forbidden",
        }
    )
    write_json(path, contract)
    return policy


def _contract_status(value: Any, primary_key: str) -> str:
    if isinstance(value, dict):
        value = value.get(primary_key, value.get("status"))
    return str(value or "").strip().lower().replace("-", "_")


def policy_decision_status(slice_contract: dict[str, Any], intent: dict[str, Any]) -> str:
    value = intent.get("policy_decision")
    if value in (None, "", {}):
        value = slice_contract.get("policy_decision")
    status = _contract_status(value, "decision")
    if status == "needs_confirmation":
        return "needs_user_decision"
    return status


def test_oracle_contract_status(slice_contract: dict[str, Any], intent: dict[str, Any]) -> str:
    value = intent.get("test_oracle_contract")
    if value in (None, "", {}):
        value = slice_contract.get("test_oracle_contract")
    return _contract_status(value, "status")


def behavior_write_requires_test_oracle(intent: dict[str, Any]) -> bool:
    task_kind = str(intent.get("task_kind") or "").strip().lower()
    return bool(intent.get("behavior_write")) or (not bool(intent.get("readonly", False)) and task_kind in WRITE_TASK_KINDS)


def route_boundaries(slice_contract: dict[str, Any], intent: dict[str, Any]) -> tuple[list[str], list[str]]:
    required = list(REQUIRED_SLICE_BOUNDARIES)
    behavior_write = behavior_write_requires_test_oracle(intent)
    required.append("policy_decision")
    if behavior_write:
        required.append("test_oracle_contract")
    missing: list[str] = []
    for field in REQUIRED_SLICE_BOUNDARIES:
        if field not in slice_contract:
            missing.append(field)
            continue
        value = slice_contract[field]
        if field in {"allowed_writes", "allowed_files"} and not behavior_write:
            continue
        if value in (None, "", []):
            missing.append(field)
    if policy_decision_status(slice_contract, intent) != "allow":
        missing.append("policy_decision")
    if behavior_write and test_oracle_contract_status(slice_contract, intent) not in SATISFIED_TEST_ORACLE_STATUSES:
        missing.append("test_oracle_contract")
    return sorted(set(required)), sorted(set(missing))


def _materialized_unit_count(slice_contract: dict[str, Any], intent: dict[str, Any]) -> int:
    explicit = int(intent.get("independent_work_unit_count") or 0)
    materialized = provided_materialized_work_units(intent)
    return max(explicit, len(materialized), int(slice_contract.get("materialized_work_unit_count") or 0))


def _requested_profile(intent: dict[str, Any], status: str) -> str:
    explicit = requested_habit_profile(intent)
    if explicit in {"lite", "full", "ultra"}:
        return explicit
    if status in {"contract-required", "full-runtime"}:
        return "auto"
    return "not-required"


def _habit_binding(requested: str, intent: dict[str, Any]) -> tuple[str, str]:
    if requested == "not-required":
        return "not-required", "not-required"
    resolution = intent.get("canonical_habit_resolution")
    if not isinstance(resolution, dict):
        return "not-required", "pending"
    authority = str(resolution.get("canonical_habit_skill") or "")
    resolved = str(resolution.get("habit_profile") or "")
    if authority == "wuyong-habit" and resolved in {"lite", "full", "ultra"} and (requested == "auto" or resolved == requested):
        return resolved, "resolved"
    return "not-required", "pending"


def workflow_control_decision(slice_contract: dict[str, Any], intent: dict[str, Any]) -> dict[str, Any] | None:
    task_kind = str(intent.get("task_kind") or "").strip().lower()
    if task_kind in NON_EXECUTABLE_TASK_KINDS:
        return None
    required, missing = route_boundaries(slice_contract, intent) if slice_contract else ([], ["slice_contract"])
    unit_count = _materialized_unit_count(slice_contract, intent)
    explicit_workflow = explicit_workflow_requested(intent)
    explicit_loop = explicit_loop_requested(intent) or task_kind == "bounded-loop"
    workflow_resume = bool(intent.get("workflow_state_present")) or task_kind in FULL_RUNTIME_TASK_KINDS
    if missing:
        status = "blocked"
        reason = "missing or unsatisfied workflow admission contracts: " + ", ".join(missing)
    elif workflow_resume or explicit_loop:
        status = "full-runtime"
        reason = "workflow state, bounded loop, multi-wave, or finding verification requires persisted runtime state"
    elif explicit_workflow or unit_count >= 2 or bool(intent.get("repository_wide")):
        status = "contract-required"
        reason = "multiple independent work units or explicit workflow intent requires a reviewable contract"
    else:
        status = "control-only"
        reason = "single bounded slice can execute under admission control without workflow artifacts"
    requested = _requested_profile(intent, status)
    resolved, binding = _habit_binding(requested, intent)
    compile_required = status in {"contract-required", "full-runtime"}
    return {
        "status": status,
        "reason": reason,
        "boundary_status": "blocked" if missing else "satisfied",
        "required_boundaries": required,
        "missing_boundaries": missing,
        "materialized_work_unit_count": unit_count,
        "compile_required": compile_required,
        "foundation_required": status == "full-runtime",
        "artifact_persistence_required": compile_required,
        "requested_habit_profile": requested,
        "resolved_habit_profile": resolved,
        "habit_profile_authority": "wuyong-habit",
        "habit_profile_binding_status": binding,
        "workflow_control_execution_ready": status != "blocked" and binding != "pending",
        "serial_critical_section": task_kind in PUBLISH_TASK_KINDS,
        "workflow_admission_version": "v2",
    }


def bind_habit_resolution(decision: dict[str, Any], habit_resolution: dict[str, Any]) -> dict[str, Any]:
    updated = dict(decision)
    requested = str(updated.get("requested_habit_profile") or "not-required")
    authority = str(habit_resolution.get("canonical_habit_skill") or "")
    resolved = str(habit_resolution.get("habit_profile") or "")
    if requested == "not-required":
        updated["resolved_habit_profile"] = "not-required"
        updated["habit_profile_binding_status"] = "not-required"
    elif authority == "wuyong-habit" and resolved in {"lite", "full", "ultra"} and (requested == "auto" or resolved == requested):
        updated["resolved_habit_profile"] = resolved
        updated["habit_profile_binding_status"] = "resolved"
    else:
        updated["resolved_habit_profile"] = "not-required"
        updated["habit_profile_binding_status"] = "pending"
    updated["workflow_control_execution_ready"] = (
        updated.get("status") != "blocked"
        and updated.get("boundary_status") == "satisfied"
        and updated["habit_profile_binding_status"] != "pending"
    )
    return updated


def classify_payload(slice_contract_path: str | None, intent_path: str | None) -> dict[str, Any]:
    slice_contract, _ = load_slice_contract(slice_contract_path)
    intent = load_optional_json(intent_path)
    branch, branch_status = selected_menu_branch_with_status(intent)
    decision = workflow_control_decision(slice_contract, intent)
    explicit_runtime_execution = explicit_runtime_execution_requested(intent)
    if decision is None:
        required: list[str] = []
        missing_boundaries: list[str] = []
        legacy_route_recommendation = "no-workflow"
        reason = "non-executable route does not require workflow compilation"
    else:
        required = list(decision["required_boundaries"])
        missing_boundaries = list(decision["missing_boundaries"])
        if decision["status"] == "control-only":
            legacy_route_recommendation = "no-workflow"
        elif decision["status"] in {"contract-required", "full-runtime"}:
            legacy_route_recommendation = "use-workflow"
        else:
            legacy_route_recommendation = "blocked"
        reason = str(decision["reason"])
    route_recommendation = legacy_route_recommendation
    safe_to_compile = bool(
        decision
        and decision["status"] in {"contract-required", "full-runtime"}
        and decision["boundary_status"] == "satisfied"
        and decision["workflow_control_execution_ready"]
    )
    route_modifier = "none"
    optional_route_skills: list[str] = []
    if route_recommendation == "use-workflow":
        route_modifier = "ultra-workflow" if requested_habit_profile(intent) == "ultra" else "workflow-runtime"
        optional_route_skills = ["wuyong-workflow-runtime", "wuyong-runtime-foundation"]
        if explicit_runtime_execution:
            optional_route_skills.append("wuyong-runtime-execution")
    warnings: list[str] = []
    if branch_status == "defaulted_unknown_to_takeover":
        warnings.append("selected_menu_branch=6 仅为保持 1-6 输出的 fallback，不代表自动 takeover 执行。")
    if route_recommendation == "no-workflow":
        next_record = wizard_next_action_record("continue_without_workflow", "继续使用普通 wizard 路由。")
    elif route_recommendation == "use-workflow":
        next_record = wizard_next_action_record("compile_workflow_contract", "可在当前 active slice 内编译 workflow contract。")
    else:
        next_record = blocked_next_action("需要先补齐 active slice 边界或输入。")
    delegation_hint = delegation_decision_hint(slice_contract, intent)
    units = suggested_work_units(slice_contract, intent)
    executable_units = provided_executable_work_units(intent)
    refill_policy = continuous_refill_policy(intent)
    runtime_execution_layer = runtime_execution_layer_record(intent, executable_units)
    return {
        "status": "workflow_route_classified",
        "route_recommendation": route_recommendation,
        "legacy_route_recommendation": legacy_route_recommendation,
        "workflow_control_decision": decision,
        "selected_menu_branch": branch,
        "branch_inference_status": branch_status,
        "route_modifier": route_modifier,
        "optional_route_skills": optional_route_skills,
        "reason": reason,
        "warnings": warnings,
        "required_boundaries": required,
        "missing_boundaries": missing_boundaries,
        "safe_to_compile": safe_to_compile,
        "safe_to_delegate": False,
        "delegation_decision_hint": delegation_hint,
        "continuous_refill": refill_policy,
        "runtime_execution_layer": runtime_execution_layer,
        "suggested_work_units": units,
        "no_spawn_requires_downshift_record": delegation_hint["no_spawn_requires_downshift_record"],
        **auto_workflow_policy(intent),
        "wizard_next_action_record": next_record,
        "execution_claim": "not_executed",
    }


def recommend_payload(slice_contract_path: str | None, intent_path: str | None) -> dict[str, Any]:
    slice_contract, _ = load_slice_contract(slice_contract_path)
    intent = load_optional_json(intent_path)
    preferred = str(intent.get("preferred_pattern") or "")
    task_kind = str(intent.get("task_kind") or "unknown")
    readonly = bool(intent.get("readonly", False))
    risk = str(intent.get("risk_level") or "low").lower()
    pattern = "none"
    reason = "当前 route 不需要 workflow pattern。"
    requires_ref_matrix = False
    requires_loop_planner = False
    requires_verifier_wave = False
    explicit_workflow = explicit_workflow_requested(intent)
    explicit_runtime_execution = explicit_runtime_execution_requested(intent)
    explicit_delegation = explicit_delegation_requested(intent)
    deliverable_hint = multi_deliverable_task(intent)
    if task_kind in NO_WORKFLOW_TASK_KINDS and not (explicit_workflow or explicit_runtime_execution):
        pattern = "none"
        reason = "启动、菜单、澄清或 plan-only 阶段不推荐 workflow pattern。"
    elif preferred in SUPPORTED_PATTERNS:
        pattern = preferred
        reason = "intent 指定了受支持 pattern。"
    elif explicit_loop_requested(intent):
        pattern = "loop-until-done-skeleton"
        reason = "用户请求 loop until done，推荐 host-mediated loop planner skeleton。"
        requires_loop_planner = True
    elif intent.get("user_requested_ref_analysis") or intent.get("has_refs"):
        pattern = "branch-matrix-scan" if str(intent.get("ref_shape") or "").lower() == "branch-matrix" else "commit-range-scan"
        reason = "readonly ref / commit / branch 分析推荐通用 ref matrix workflow。"
        requires_ref_matrix = True
    elif intent.get("user_requested_tournament"):
        pattern = "tournament"
        reason = "候选方案排名或 tournament intent 推荐 tournament plan。"
    elif intent.get("user_requested_verification") or risk == "high" or task_kind == "audit":
        pattern = "adversarial-verification"
        reason = "高风险或 adversarial verification intent 推荐 finding-level verifier wave。"
        requires_verifier_wave = True
    elif explicit_runtime_execution:
        pattern = "diagnose-fix-verify-skeleton"
        reason = "runtime execution intent 推荐 diagnose-fix-verify skeleton，先物化可执行 work_unit，再由 runtime execution layer 执行并由 verifier 独立确认。"
        requires_verifier_wave = True
    elif "diagnose" in str(intent.get("task_kind") or "").lower() or "fix" in str(slice_contract.get("primary_goal") or "").lower():
        pattern = "diagnose-fix-verify-skeleton"
        reason = "诊断 / candidate fix / verify intent 推荐 gated skeleton。"
    elif intent.get("candidate_comparison"):
        pattern = "generate-and-filter"
        reason = "候选生成与过滤 intent 推荐 generate-and-filter。"
    elif deliverable_hint and (explicit_workflow or explicit_delegation or readonly):
        pattern = "fan-out-and-synthesize"
        reason = "多 deliverable 或显式 delegation/workflow intent 推荐 fan-out-and-synthesize。"
    elif readonly or task_kind == "code-analysis":
        pattern = "fan-out-and-synthesize"
        reason = "read-only analysis 或多 scope 分析推荐 fan-out-and-synthesize。"
    skeleton = pattern in {"loop-until-done-skeleton", "diagnose-fix-verify-skeleton", "tournament"}
    next_record = (
        wizard_next_action_record("continue_without_workflow", "当前 route 不需要 workflow pattern。")
        if pattern == "none"
        else wizard_next_action_record("compile_workflow_contract", "可按推荐 pattern 编译 workflow contract。")
    )
    delegation_hint = delegation_decision_hint(slice_contract, intent)
    units = suggested_work_units(slice_contract, intent)
    executable_units = provided_executable_work_units(intent)
    refill_policy = continuous_refill_policy(intent)
    runtime_execution_layer = runtime_execution_layer_record(intent, executable_units)
    return {
        "status": "workflow_pattern_recommended",
        "pattern": pattern,
        "skeleton_only": skeleton,
        "reason": reason,
        "requires_ref_matrix": requires_ref_matrix,
        "requires_loop_planner": requires_loop_planner,
        "requires_verifier_wave": requires_verifier_wave,
        "delegation_decision_hint": delegation_hint,
        "continuous_refill": refill_policy,
        "runtime_execution_layer": runtime_execution_layer,
        "suggested_work_units": units,
        "no_spawn_requires_downshift_record": delegation_hint["no_spawn_requires_downshift_record"],
        "wizard_next_action_record": next_record,
        "execution_claim": "not_executed",
    }


def foundation_status(implementation_root: Path) -> str:
    ctl = implementation_root / "codex_context" / "wuyong-runtime-foundation" / "foundationctl.py"
    return "available" if ctl.exists() else "missing"


def command_text(parts: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in parts)


def compiler_profile_binding(decision: Any) -> dict[str, str]:
    payload = decision if isinstance(decision, dict) else {}
    return {
        "requested_habit_profile": str(payload.get("requested_habit_profile") or "auto"),
        "resolved_habit_profile": str(payload.get("resolved_habit_profile") or "not-required"),
        "habit_profile_binding_status": str(payload.get("habit_profile_binding_status") or "pending"),
    }


def compiler_command(
    *,
    slice_contract: Path,
    pattern: str,
    workflow_id: str,
    output: Path,
    refs: Path | None = None,
    work_units: Path | None = None,
    max_iterations: int = 3,
    requested_habit_profile: str = "full",
    resolved_habit_profile: str = "not-required",
    habit_profile_binding_status: str = "pending",
) -> list[str]:
    profile_args = [
        "--requested-habit-profile",
        requested_habit_profile,
        "--resolved-habit-profile",
        resolved_habit_profile,
        "--habit-profile-binding-status",
        habit_profile_binding_status,
    ]
    if refs:
        return [
            sys.executable,
            str(compiler_path()),
            "compile-ref-matrix-analysis",
            "--slice-contract",
            str(slice_contract),
            "--refs",
            str(refs),
            "--workflow-id",
            workflow_id,
            "--output",
            str(output),
            *profile_args,
            "--format",
            "json",
        ]
    if work_units:
        return [
            sys.executable,
            str(compiler_path()),
            "compile-from-work-units",
            "--slice-contract",
            str(slice_contract),
            "--work-units",
            str(work_units),
            "--pattern",
            pattern,
            "--workflow-id",
            workflow_id,
            "--output",
            str(output),
            *profile_args,
            "--format",
            "json",
        ]
    cmd = [
        sys.executable,
        str(compiler_path()),
        "compile-from-slice",
        "--slice-contract",
        str(slice_contract),
        "--pattern",
        pattern,
        "--workflow-id",
        workflow_id,
        "--output",
        str(output),
    ]
    cmd.extend(profile_args)
    if pattern == "loop-until-done-skeleton":
        cmd.extend(["--max-iterations", str(max_iterations)])
    cmd.extend(["--format", "json"])
    return cmd


def run_json(cmd: list[str]) -> tuple[int, dict[str, Any]]:
    proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if proc.returncode != 0:
        payload.setdefault("status", "FAIL")
        payload.setdefault("stderr", proc.stderr.strip())
        payload.setdefault("command", command_text(cmd))
    return proc.returncode, payload


def route_packet_markdown(payload: dict[str, Any]) -> str:
    commands = "\n".join(f"- `{cmd}`" for cmd in payload.get("recommended_commands", [])) or "- -"
    artifacts = "\n".join(f"- `{key}`: `{value}`" for key, value in payload.get("artifact_paths", {}).items()) or "- -"
    forbidden = "\n".join(f"- {item}" for item in payload.get("forbidden_operations", [])) or "- -"
    missing_refs = ", ".join(str(item) for item in payload.get("missing_refs", [])) or "-"
    provided_inputs = payload.get("provided_inputs", {})
    provided = "\n".join(
        f"- `{key}`: `{value if value not in (None, '') else '-'}`"
        for key, value in provided_inputs.items()
    ) or "- -"
    next_action = payload.get("wizard_next_action_record", {})
    runtime_execution = payload.get("runtime_execution_layer", {})
    return (
        "# Wizard Workflow Route Packet / 向导工作流路由包\n\n"
        f"- route_id: `{payload.get('route_id', '')}`\n"
        f"- slice_id: `{payload.get('slice_id', '')}`\n"
        f"- selected_menu_branch: `{payload.get('selected_menu_branch', '')}`\n"
        f"- branch_inference_status: `{payload.get('branch_inference_status', '')}`\n"
        f"- route_recommendation: `{payload.get('route_recommendation', '')}`\n"
        f"- route_modifier: `{payload.get('route_modifier', '')}`\n"
        f"- recommended_pattern: `{payload.get('recommended_pattern', '')}`\n"
        f"- foundation_status: `{payload.get('foundation_status', '')}`\n"
        f"- workflow_contract_status: `{payload.get('workflow_contract_status', '')}`\n"
        f"- safe_to_compile: `{payload.get('safe_to_compile', False)}`\n"
        f"- safe_to_delegate: `{payload.get('safe_to_delegate', False)}`\n"
        f"- next_action: `{payload.get('next_action', '')}`\n"
        f"- workflow_execution_mode: `{payload.get('workflow_execution_mode', 'manual')}`\n"
        f"- workflow_auto_authorization_source: `{payload.get('workflow_auto_authorization_source', '')}`\n"
        f"- auto_background_runtime: `{payload.get('auto_background_runtime', False)}`\n"
        f"- auto_agent_execution: `{payload.get('auto_agent_execution', False)}`\n"
        f"- auto_write_policy: `{payload.get('auto_write_policy', 'blocked')}`\n"
        f"- auto_commit_policy: `{payload.get('auto_commit_policy', 'forbidden')}`\n"
        f"- auto_push_policy: `{payload.get('auto_push_policy', 'forbidden')}`\n"
        f"- auto_agent_driver_status: `{payload.get('auto_agent_driver_status', '')}`\n"
        f"- runtime_execution_layer_status: `{runtime_execution.get('status', 'disabled')}`\n"
        f"- runtime_execution_skill: `{runtime_execution.get('skill', 'wuyong-runtime-execution')}`\n"
        f"- runtime_execution_bridge_call: `{runtime_execution.get('bridge_call', 'aiskill.runtime_bridge.execute(work_unit)')}`\n"
        f"- runtime_executable_work_unit_count: `{runtime_execution.get('executable_work_unit_count', 0)}`\n"
        f"- runtime_executable_work_unit_ids: `{', '.join(runtime_execution.get('executable_work_unit_ids', [])) or '-'}`\n"
        f"- runtime_execution_claim: `{runtime_execution.get('execution_claim', 'not_executed')}`\n"
        f"- explicit_delegation_intent: `{payload.get('delegation_decision_hint', {}).get('explicit_delegation_intent', False)}`\n"
        f"- explicit_workflow_intent: `{payload.get('delegation_decision_hint', {}).get('explicit_workflow_intent', False)}`\n"
        f"- continuous_refill_required: `{payload.get('delegation_decision_hint', {}).get('continuous_refill_required', False)}`\n"
        f"- continuous_refill_enabled: `{payload.get('continuous_refill', {}).get('enabled', False)}`\n"
        f"- continuous_refill_target_profile: `{payload.get('continuous_refill', {}).get('target_profile', '')}`\n"
        f"- continuous_refill_baseline_target: `{payload.get('continuous_refill', {}).get('baseline_refill_target', '')}`\n"
        f"- should_materialize_work_units: `{payload.get('delegation_decision_hint', {}).get('should_materialize_work_units', False)}`\n"
        f"- silent_no_spawn_allowed: `{payload.get('delegation_decision_hint', {}).get('silent_no_spawn_allowed', True)}`\n"
        f"- no_spawn_requires_downshift_record: `{payload.get('no_spawn_requires_downshift_record', False)}`\n"
        f"- wizard_next_action_kind: `{next_action.get('kind', '')}`\n"
        f"- wizard_next_action_label_zh: `{next_action.get('label_zh', '')}`\n"
        f"- missing_refs: `{missing_refs}`\n"
        f"- execution_claim: `{payload.get('execution_claim', 'not_executed')}`\n"
        f"- raw_evidence_policy: `{payload.get('raw_evidence_policy', 'artifact-root-only')}`\n\n"
        "## Provided Inputs\n\n"
        f"{provided}\n\n"
        "## 推荐命令\n\n"
        f"{commands}\n\n"
        "## Artifact 路径\n\n"
        f"{artifacts}\n\n"
        "## 禁止操作\n\n"
        f"{forbidden}\n\n"
        "## Policy Marker\n\n"
        "- 这个 route packet 不是 Verification Gate，也不替代 evidence。\n"
        "- 本摘要不包含 Slice Contract 长文、提示全文、worker 输出、raw result 或 raw evidence。\n"
    )


def build_route_packet(args: argparse.Namespace) -> dict[str, Any]:
    slice_contract, _ = load_slice_contract(args.slice_contract)
    classified = classify_payload(args.slice_contract, args.intent)
    decision = classified.get("workflow_control_decision")
    control_status = str(decision.get("status")) if isinstance(decision, dict) else "not-required"
    if control_status not in {"contract-required", "full-runtime"}:
        if decision is None:
            status = "not_applicable_non_executable"
            reason = "non-executable route does not require runtime artifacts"
        elif control_status == "blocked":
            status = "blocked"
            reason = str(decision.get("reason") or "workflow admission is blocked")
        else:
            status = "no-runtime-artifact"
            reason = "workflow admission did not authorize runtime artifact persistence"
        return {
            "status": status,
            "workflow_control_status": control_status,
            "route_packet_created": False,
            "artifact_paths": {},
            "execution_claim": "not_executed",
            "reason": reason,
            "missing_boundaries": list(decision.get("missing_boundaries", [])) if isinstance(decision, dict) else [],
        }
    profile_binding = compiler_profile_binding(classified.get("workflow_control_decision"))
    recommended = recommend_payload(args.slice_contract, args.intent)
    intent = load_optional_json(args.intent)
    implementation_root = Path(args.implementation_root).resolve()
    runtime_root = Path(args.runtime_root).resolve()
    output_root = Path(args.output_root).resolve()
    guard_failure = validate_output_path(output_root, runtime_root, bool(getattr(args, "allow_output_outside_runtime_root", False)))
    if guard_failure:
        return guard_failure
    slice_id = str(slice_contract.get("slice_id") or "slice")
    foundation = foundation_status(implementation_root)
    pattern = str(recommended.get("pattern") or "none")
    refs_path = Path(args.refs).resolve() if getattr(args, "refs", None) else None
    work_units_path = Path(args.work_units).resolve() if getattr(args, "work_units", None) else None
    max_iterations = int(getattr(args, "max_iterations", 3) or 3)
    auto_policy = auto_workflow_policy(intent)
    forced_wizard = forced_wizard_workflow_mode(intent)
    delegation_hint = delegation_decision_hint(slice_contract, intent)
    units = suggested_work_units(slice_contract, intent)
    executable_units = provided_executable_work_units(intent)
    refill_policy = continuous_refill_policy(intent)
    runtime_execution_layer = runtime_execution_layer_record(intent, executable_units)
    route_material = {
        "slice_id": slice_id,
        "recommended_pattern": pattern,
        "route_recommendation": classified["route_recommendation"],
        "selected_menu_branch": classified["selected_menu_branch"],
        "branch_inference_status": classified["branch_inference_status"],
        "refs": str(refs_path) if refs_path else "",
        "work_units": str(work_units_path) if work_units_path else "",
        "max_iterations": max_iterations,
        "preferred_pattern": str(intent.get("preferred_pattern") or ""),
        "user_requested_workflow": bool(intent.get("user_requested_workflow")),
        "user_requested_ref_analysis": bool(intent.get("user_requested_ref_analysis")),
        "user_requested_loop": bool(intent.get("user_requested_loop")),
        "user_requested_verification": bool(intent.get("user_requested_verification")),
        "user_requested_tournament": bool(intent.get("user_requested_tournament")),
        "user_requested_auto_workflow": auto_policy["user_requested_auto_workflow"],
        "user_requested_background_runtime": auto_policy["user_requested_background_runtime"],
        "user_requested_auto_agents": auto_policy["user_requested_auto_agents"],
        "user_requested_runtime_execution": bool(runtime_execution_layer["requested"]),
        "workflow_execution_mode": auto_policy["workflow_execution_mode"],
        "allow_auto_write_within_contract": auto_policy["allow_auto_write_within_contract"],
        "explicit_skill_calls": sorted(explicit_skill_calls(intent)),
        "expected_deliverables": expected_deliverables(intent),
        "delegation_decision_hint": delegation_hint,
        "continuous_refill": refill_policy,
        "runtime_execution_layer": runtime_execution_layer,
    }
    route_id = f"route-{safe_id(slice_id)}-{short_hash(route_material)}"
    route_root = output_root / route_id
    contract_output = route_root / "workflow-contract.json"
    recommended_commands: list[str] = []
    missing_refs: list[str] = []
    workflow_contract_status = "not_created"
    next_action = "continue_without_workflow"
    if classified["safe_to_compile"] and pattern != "none":
        workflow_contract_status = "compile_ready"
        if recommended.get("requires_ref_matrix"):
            if refs_path:
                cmd = compiler_command(
                    slice_contract=Path(args.slice_contract),
                    pattern=pattern,
                    workflow_id=f"wf-{safe_id(slice_id)}",
                    output=contract_output,
                    refs=refs_path,
                    max_iterations=max_iterations,
                    **profile_binding,
                )
                recommended_commands.append(command_text(cmd))
                next_action = "compile-from-wizard"
            else:
                next_action = "provide_refs"
                missing_refs.append("refs")
        else:
            cmd = compiler_command(
                slice_contract=Path(args.slice_contract),
                pattern=pattern,
                workflow_id=f"wf-{safe_id(slice_id)}",
                output=contract_output,
                work_units=work_units_path,
                max_iterations=max_iterations,
                **profile_binding,
            )
            recommended_commands.append(command_text(cmd))
            next_action = "compile-from-wizard"
        if work_units_path and not any("compile-from-work-units" in item for item in recommended_commands):
            cmd = compiler_command(
                slice_contract=Path(args.slice_contract),
                pattern=pattern,
                workflow_id=f"wf-{safe_id(slice_id)}-work-units",
                output=route_root / "workflow-contract-from-work-units.json",
                work_units=work_units_path,
                max_iterations=max_iterations,
                **profile_binding,
            )
            recommended_commands.append(command_text(cmd))
    if foundation == "missing" and classified["route_recommendation"] == "use-workflow":
        next_action = "init_project_runtime_foundation"
    if auto_policy["workflow_execution_mode"].startswith("managed-auto") and not forced_wizard and next_action == "compile-from-wizard":
        next_action = "prepare-auto-workflow"
        prepare_cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "prepare-auto-workflow",
            "--slice-contract",
            str(Path(args.slice_contract)),
            "--intent",
            str(Path(args.intent)),
            "--implementation-root",
            str(implementation_root),
            "--runtime-root",
            str(runtime_root),
            "--output",
            str(contract_output),
            "--format",
            "json",
        ]
        if auto_policy["auto_background_runtime"]:
            prepare_cmd.append("--start-background-runtime")
        recommended_commands.insert(0, command_text(prepare_cmd))
    recommended_command = recommended_commands[0] if recommended_commands else ""
    next_record_by_action = {
        "continue_without_workflow": wizard_next_action_record("continue_without_workflow", "继续普通 wizard 路由。", writes_artifacts=True),
        "provide_refs": wizard_next_action_record("provide_refs", "请先提供 refs 输入文件。", requires_refs=True, writes_artifacts=True),
        "compile-from-wizard": wizard_next_action_record(
            "compile_workflow_contract",
            "可从 wizard route 编译 workflow contract。",
            recommended_command=recommended_command,
            writes_artifacts=True,
        ),
        "prepare-auto-workflow": wizard_next_action_record(
            "prepare_auto_workflow",
            "可准备 explicit auto workflow contract，并在 run-dry 后进入 auto-run。",
            recommended_command=recommended_command,
            requires_foundation=True,
            writes_artifacts=True,
        ),
        "init_project_runtime_foundation": wizard_next_action_record(
            "init_foundation",
            "需要用户授权初始化 project-local foundation。",
            requires_user_confirmation=True,
            requires_foundation=True,
            writes_codex_context=True,
            writes_artifacts=True,
        ),
    }
    next_record = next_record_by_action.get(next_action, blocked_next_action())
    payload = {
        "status": "wizard_workflow_route_packet_ready",
        "route_id": route_id,
        "route_material": route_material,
        "slice_id": slice_id,
        "selected_menu_branch": classified["selected_menu_branch"],
        "branch_inference_status": classified["branch_inference_status"],
        "route_modifier": classified["route_modifier"],
        "optional_route_skills": classified["optional_route_skills"],
        "route_recommendation": classified["route_recommendation"],
        "recommended_pattern": pattern,
        "foundation_status": foundation,
        "workflow_contract_status": workflow_contract_status,
        "safe_to_compile": classified["safe_to_compile"],
        "safe_to_delegate": False,
        "next_action": next_action,
        "delegation_decision_hint": delegation_hint,
        "continuous_refill": refill_policy,
        "runtime_execution_layer": runtime_execution_layer,
        "suggested_work_units": units,
        "no_spawn_requires_downshift_record": delegation_hint["no_spawn_requires_downshift_record"],
        **auto_policy,
        "auto_agent_driver_status": "host_capability_required" if auto_policy["workflow_execution_mode"].startswith("managed-auto") else "not-required",
        "missing_refs": missing_refs,
        "provided_inputs": {
            "refs": str(refs_path) if refs_path else "",
            "work_units": str(work_units_path) if work_units_path else "",
            "max_iterations": max_iterations,
        },
        "recommended_commands": recommended_commands,
        "wizard_next_action_record": next_record,
        "artifact_paths": {
            "route_packet_json": str(route_root / "wizard_workflow_route_packet.json"),
            "route_packet_md": str(route_root / "wizard_workflow_route_packet.md"),
        },
        "forbidden_operations": [
            "启动 agents",
            "启用 external-agent-driver",
            "worker commit",
            "worker push",
            "mock runtime execution",
            "simulate runtime execution",
            "runtime success without state_change",
            "runtime success without observation",
            "把 raw evidence 写入 codex_context",
            "把 route packet 当作 Verification Gate",
        ],
        "execution_claim": "not_executed",
        "raw_evidence_policy": "artifact-root-only",
        "classification": classified,
        "pattern_recommendation": recommended,
    }
    json_path = route_root / "wizard_workflow_route_packet.json"
    md_path = route_root / "wizard_workflow_route_packet.md"
    write_json(json_path, payload)
    write_text(md_path, route_packet_markdown(payload))
    payload["route_packet_path"] = str(json_path)
    payload["route_packet_md_path"] = str(md_path)
    payload["artifact_paths"]["route_packet_json"] = str(json_path)
    payload["artifact_paths"]["route_packet_md"] = str(md_path)
    write_json(json_path, payload)
    return payload


def compile_from_wizard(args: argparse.Namespace) -> dict[str, Any]:
    slice_contract, _ = load_slice_contract(args.slice_contract)
    classified = classify_payload(args.slice_contract, args.intent)
    decision = classified.get("workflow_control_decision")
    if isinstance(decision, dict) and decision.get("status") == "control-only":
        return {
            "status": "planning_required",
            "error_code": "workflow_compile_not_required",
            "route_recommendation": classified["route_recommendation"],
            "missing_boundaries": classified["missing_boundaries"],
            "wizard_next_action_record": wizard_next_action_record(
                "continue_without_workflow", "control-only route does not compile a workflow contract."
            ),
            "execution_claim": "not_executed",
        }
    recommended = recommend_payload(args.slice_contract, args.intent)
    pattern = str(recommended.get("pattern") or "none")
    if classified["route_recommendation"] != "use-workflow" or not classified["safe_to_compile"] or pattern == "none":
        return {
            "status": "planning_required",
            "route_recommendation": classified["route_recommendation"],
            "recommended_pattern": pattern,
            "missing_boundaries": classified["missing_boundaries"],
            "wizard_next_action_record": blocked_next_action("需要先补齐 active slice 边界。"),
            "execution_claim": "not_executed",
        }
    if recommended.get("requires_ref_matrix") and not args.refs:
        return {
            "status": "planning_required",
            "route_recommendation": classified["route_recommendation"],
            "recommended_pattern": pattern,
            "missing_inputs": ["refs"],
            "next_action": "provide_refs",
            "wizard_next_action_record": wizard_next_action_record("provide_refs", "请先提供 refs 输入文件。", requires_refs=True),
            "execution_claim": "not_executed",
        }
    output = Path(args.output).resolve()
    runtime_root = Path(args.runtime_root).resolve()
    guard_failure = validate_output_path(output, runtime_root, bool(getattr(args, "allow_output_outside_runtime_root", False)))
    if guard_failure:
        return guard_failure
    workflow_id = f"wf-wizard-{safe_id(str(slice_contract.get('slice_id') or 'slice'))}-{short_hash({'pattern': pattern, 'output': str(output)})}"
    cmd = compiler_command(
        slice_contract=Path(args.slice_contract),
        pattern=pattern,
        workflow_id=workflow_id,
        output=output,
        refs=Path(args.refs) if args.refs else None,
        work_units=Path(args.work_units) if args.work_units else None,
        max_iterations=args.max_iterations,
        **compiler_profile_binding(decision),
    )
    rc, compiled = run_json(cmd)
    if rc != 0:
        return {
            "status": "FAIL",
            "error_code": "compile_from_wizard_failed",
            "compiler_result": compiled,
            "wizard_next_action_record": blocked_next_action("workflow contract 编译失败，需要检查输入。"),
            "execution_claim": "not_executed",
        }
    intent = load_optional_json(args.intent)
    forced_wizard = forced_wizard_workflow_mode(intent)
    auto_policy = apply_auto_policy_to_contract(output, intent)
    compiled_contract = load_json(output)
    runtime_execution_layer = compiled_contract.get("runtime_execution_layer", runtime_execution_layer_record(intent, []))
    auto_next_action_enabled = auto_policy.get("workflow_execution_mode", "manual").startswith("managed-auto") and not forced_wizard
    payload: dict[str, Any] = {
        "status": "wizard_workflow_compiled",
        "workflow_id": workflow_id,
        "workflow_contract_path": str(output),
        "route_recommendation": classified["route_recommendation"],
        "recommended_pattern": pattern,
        "compiler_result": compiled,
        "after_decompose_hooks": compiled_contract.get("after_decompose_hooks", []),
        "runtime_execution_layer": runtime_execution_layer,
        **auto_policy,
        "auto_agent_driver_status": "host_capability_required" if auto_next_action_enabled else "not-required",
        "wizard_next_action_record": wizard_next_action_record(
            "auto_run" if auto_next_action_enabled else "run_dry",
            "可在 run-dry 后执行 auto-run 或 background runtime。" if auto_next_action_enabled else "可在 foundation 可用后执行 run-dry 生成 host delegation packet。",
            writes_artifacts=True,
        ),
        "execution_claim": "not_executed",
        "next_action": "validate-contract",
    }
    if args.run_dry:
        foundation = foundation_status(Path(args.implementation_root).resolve())
        if foundation == "missing":
            return {
                **payload,
                "status": "planning_required",
                "error_code": "foundation_code_root_missing",
                "foundation_status": "missing",
                "next_action": "init_project_runtime_foundation",
                "workflow_contract_path": str(output),
                "wizard_next_action_record": wizard_next_action_record(
                    "init_foundation",
                    "需要用户授权初始化 project-local foundation 后再 run-dry。",
                    requires_user_confirmation=True,
                    requires_foundation=True,
                    writes_codex_context=True,
                    writes_artifacts=True,
                ),
                "execution_claim": "not_executed",
            }
        dry_cmd = [
            sys.executable,
            str(orchestrator_path()),
            "run-dry",
            "--contract",
            str(output),
            "--implementation-root",
            str(Path(args.implementation_root).resolve()),
            "--runtime-root",
            str(Path(args.runtime_root).resolve()),
            "--format",
            "json",
        ]
        rc, dry = run_json(dry_cmd)
        if rc != 0:
            return {
                "status": "FAIL",
                "error_code": "wizard_run_dry_failed",
                "run_dry_result": dry,
                "wizard_next_action_record": blocked_next_action("run-dry 失败，需要检查 workflow state。"),
                "execution_claim": "not_executed",
            }
        payload.update(
            {
                "status": "wizard_workflow_run_dry_ready",
                "run_dry_result": dry,
                "workflow_state": dry.get("workflow_state", ""),
                "host_delegation_packet_path": dry.get("host_delegation_packet_path", ""),
                "host_delegation_packet_md_path": dry.get("host_delegation_packet_md_path", ""),
                "result_intake_manifest_path": dry.get("result_intake_manifest_path", ""),
                "result_intake_manifest_md_path": dry.get("result_intake_manifest_md_path", ""),
                "next_action": "start-background-runtime" if auto_next_action_enabled and auto_policy.get("auto_background_runtime") else "auto-run" if auto_next_action_enabled else dry.get("next_action", "host_delegate_workers"),
                "wizard_next_action_record": wizard_next_action_record(
                    "auto_run" if auto_next_action_enabled else "host_delegate_workers",
                    "可执行 auto-run；没有真实 backend 时必须返回 host_capability_required。" if auto_next_action_enabled else "等待 host-mediated worker delegation。",
                    recommended_command=(
                        f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py start-background-runtime --workflow-state {shlex.quote(str(dry.get('workflow_state', '')))} --driver auto-host-readonly --format json"
                        if auto_next_action_enabled and auto_policy.get("auto_background_runtime")
                        else f"python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py auto-run --workflow-state {shlex.quote(str(dry.get('workflow_state', '')))} --driver auto-host-readonly --max-ticks 1 --format json"
                        if auto_next_action_enabled
                        else dry.get("recommended_command", "")
                    ),
                    requires_foundation=True,
                    writes_artifacts=True,
                ),
            }
        )
    return payload


def prepare_auto_workflow(args: argparse.Namespace) -> dict[str, Any]:
    intent = load_optional_json(args.intent)
    intent["user_requested_auto_workflow"] = True
    if "user_requested_auto_agents" not in intent:
        intent["user_requested_auto_agents"] = True
    temp_intent = Path(args.output).resolve().parent / "auto-workflow-intent.json"
    write_json(temp_intent, intent)
    compile_args = argparse.Namespace(
        slice_contract=args.slice_contract,
        intent=str(temp_intent),
        implementation_root=args.implementation_root,
        runtime_root=args.runtime_root,
        output=args.output,
        refs=getattr(args, "refs", None),
        work_units=getattr(args, "work_units", None),
        run_dry=True,
        max_iterations=getattr(args, "max_iterations", 3),
        allow_output_outside_runtime_root=False,
    )
    compiled = compile_from_wizard(compile_args)
    auto_packet = {
        "status": "auto_workflow_prepared" if compiled.get("status") in {"wizard_workflow_run_dry_ready", "planning_required"} else compiled.get("status", "FAIL"),
        "prepare_status": compiled.get("status", ""),
        "workflow_contract_path": compiled.get("workflow_contract_path", str(Path(args.output).resolve())),
        "workflow_state": compiled.get("workflow_state", ""),
        "workflow_execution_mode": compiled.get("workflow_execution_mode", "managed-auto-readonly"),
        "workflow_auto_authorization_source": compiled.get("workflow_auto_authorization_source", "explicit-workflow-skill"),
        "auto_background_runtime": compiled.get("auto_background_runtime", bool(intent.get("user_requested_background_runtime"))),
        "auto_agent_execution": compiled.get("auto_agent_execution", True),
        "auto_write_policy": compiled.get("auto_write_policy", "blocked"),
        "auto_commit_policy": "forbidden",
        "auto_push_policy": "forbidden",
        "auto_agent_driver_status": compiled.get("auto_agent_driver_status", "host_capability_required"),
        "run_dry_result": compiled.get("run_dry_result", {}),
        "next_action": compiled.get("next_action", "auto-run"),
        "wizard_next_action_record": compiled.get("wizard_next_action_record", wizard_next_action_record("auto_run", "可执行 auto-run。", writes_artifacts=True)),
        "execution_claim": "not_executed",
        "verified_completion": False,
        "raw_evidence_policy": "artifact-root-only",
    }
    if getattr(args, "start_background_runtime", False) and auto_packet.get("workflow_state"):
        started = start_auto_workflow(
            argparse.Namespace(
                workflow_state=auto_packet["workflow_state"],
                driver="auto-host-readonly",
                background=True,
            )
        )
        auto_packet["start_background_runtime_result"] = started
        auto_packet["next_action"] = started.get("next_action", auto_packet["next_action"])
    return auto_packet


def start_auto_workflow(args: argparse.Namespace) -> dict[str, Any]:
    state_path = Path(args.workflow_state).resolve()
    command = "start-background-runtime" if getattr(args, "background", False) else "auto-run"
    cmd = [
        sys.executable,
        str(orchestrator_path()),
        command,
        "--workflow-state",
        str(state_path),
        "--driver",
        args.driver,
        "--format",
        "json",
    ]
    if command == "auto-run":
        cmd.extend(["--max-ticks", "1"])
    rc, result = run_json(cmd)
    if rc != 0 and result.get("status") not in {"host_capability_required", "auto_agent_driver_required", "planning_required", "background_runtime_unsupported"}:
        return {
            "status": "FAIL",
            "error_code": "start_auto_workflow_failed",
            "start_result": result,
            "wizard_next_action_record": blocked_next_action("auto workflow 启动失败，需要检查 workflow state。"),
            "execution_claim": "not_executed",
            "verified_completion": False,
        }
    status = result.get("status", "")
    if status in {"host_capability_required", "auto_agent_driver_required"}:
        outer_status = "host_capability_required"
        next_action = "configure-auto-agent-driver"
    elif status == "background_runtime_unsupported":
        outer_status = "planning_required"
        next_action = "use-run-once-or-external-scheduler-tick"
    else:
        outer_status = "auto_workflow_started"
        next_action = result.get("next_action", "inspect-auto-workflow")
    return {
        "status": outer_status,
        "workflow_state": str(state_path),
        "driver": args.driver,
        "start_result": result,
        "next_action": next_action,
        "wizard_next_action_record": wizard_next_action_record(
            "configure_auto_agent_driver" if outer_status == "host_capability_required" else "inspect_auto_workflow",
            "没有真实 auto agent backend 时需要配置 driver 或改用 host delegation。" if outer_status == "host_capability_required" else "检查 auto workflow 状态。",
            writes_artifacts=True,
        ),
        "execution_claim": "not_executed",
        "verified_completion": False,
        "raw_evidence_policy": "artifact-root-only",
    }


def resume_from_wizard(args: argparse.Namespace) -> dict[str, Any]:
    state_path = Path(args.workflow_state).resolve()
    commands = {
        "audit": [sys.executable, str(orchestrator_path()), "audit-workflow", "--workflow-state", str(state_path), "--format", "json"],
        "resume": [sys.executable, str(orchestrator_path()), "export-resume-packet", "--workflow-state", str(state_path), "--format", "json"],
        "next_action": [sys.executable, str(orchestrator_path()), "next-action", "--workflow-state", str(state_path), "--format", "json"],
    }
    rc_audit, audit = run_json(commands["audit"])
    if rc_audit != 0:
        return {
            "status": "FAIL",
            "error_code": "workflow_audit_failed",
            "audit_result": audit,
            "wizard_next_action_record": blocked_next_action("workflow audit 失败，需要检查 state。"),
            "execution_claim": "not_executed",
        }
    rc_resume, resume = run_json(commands["resume"])
    if rc_resume != 0:
        return {
            "status": "FAIL",
            "error_code": "resume_packet_failed",
            "resume_result": resume,
            "wizard_next_action_record": blocked_next_action("resume packet 生成失败，需要检查 state。"),
            "execution_claim": "not_executed",
        }
    rc_next, next_action = run_json(commands["next_action"])
    if rc_next != 0:
        return {
            "status": "FAIL",
            "error_code": "next_action_failed",
            "next_action_result": next_action,
            "wizard_next_action_record": blocked_next_action("next-action 生成失败，需要检查 state。"),
            "execution_claim": "not_executed",
        }
    raw_next_action = str(next_action.get("next_action", resume.get("recommended_next_action", "")))
    resume_kind_map = {
        "host_delegate_workers": "host_delegate_workers",
        "host_delegate_verifiers": "host_delegate_verifiers",
        "verification_gate": "verification_gate",
        "audit-workflow": "inspect_audit",
    }
    record_kind = resume_kind_map.get(raw_next_action, "resume_workflow")
    return {
        "status": "wizard_workflow_resume_ready",
        "workflow_id": resume.get("workflow_id", ""),
        "run_id": resume.get("run_id", ""),
        "resume_readiness": resume.get("resume_readiness", audit.get("resume_readiness", "")),
        "audit_status": audit.get("audit_status", ""),
        "next_action": raw_next_action,
        "recommended_command": next_action.get("recommended_command", resume.get("recommended_command", "")),
        "resume_packet_path": resume.get("resume_packet_path", ""),
        "resume_packet_md_path": resume.get("resume_packet_md_path", ""),
        "workflow_audit_path": audit.get("workflow_audit_path", ""),
        "wizard_next_action_record": wizard_next_action_record(
            record_kind,
            "按 resume packet 和 next-action 继续当前 workflow。",
            recommended_command=next_action.get("recommended_command", resume.get("recommended_command", "")),
            writes_artifacts=True,
        ),
        "execution_claim": "not_executed",
    }


def main() -> int:
    argv = sys.argv[1:]
    if "--format" in argv:
        idx = argv.index("--format")
        if idx + 1 < len(argv):
            value = argv[idx + 1]
            del argv[idx : idx + 2]
            argv = ["--format", value, *argv]
    parser = argparse.ArgumentParser(prog="workflow_wizard_bridge.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    sub = parser.add_subparsers(dest="cmd")

    admit = sub.add_parser("admit-route")
    admit.add_argument("--slice-contract", required=True)
    admit.add_argument("--intent", required=True)
    admit.add_argument("--route-packet")
    admit.add_argument("--implementation-root")
    admit.add_argument("--project-slug")
    admit.add_argument("--task-id")

    classify = sub.add_parser("classify-route")
    classify.add_argument("--slice-contract", required=True)
    classify.add_argument("--intent", required=True)
    classify.add_argument("--output", required=False)

    recommend = sub.add_parser("recommend-pattern")
    recommend.add_argument("--slice-contract", required=True)
    recommend.add_argument("--intent", required=True)

    packet = sub.add_parser("build-wizard-route-packet")
    packet.add_argument("--slice-contract", required=True)
    packet.add_argument("--intent", required=True)
    packet.add_argument("--implementation-root", required=True)
    packet.add_argument("--runtime-root", required=True)
    packet.add_argument("--output-root", required=True)
    packet.add_argument("--refs", required=False)
    packet.add_argument("--work-units", required=False)
    packet.add_argument("--max-iterations", type=int, default=3)
    packet.add_argument("--allow-output-outside-runtime-root", action="store_true")

    compile_cmd = sub.add_parser("compile-from-wizard")
    compile_cmd.add_argument("--slice-contract", required=True)
    compile_cmd.add_argument("--intent", required=True)
    compile_cmd.add_argument("--implementation-root", required=True)
    compile_cmd.add_argument("--runtime-root", required=True)
    compile_cmd.add_argument("--output", required=True)
    compile_cmd.add_argument("--refs", required=False)
    compile_cmd.add_argument("--work-units", required=False)
    compile_cmd.add_argument("--run-dry", action="store_true")
    compile_cmd.add_argument("--max-iterations", type=int, default=3)
    compile_cmd.add_argument("--allow-output-outside-runtime-root", action="store_true")

    prepare = sub.add_parser("prepare-auto-workflow")
    prepare.add_argument("--slice-contract", required=True)
    prepare.add_argument("--intent", required=True)
    prepare.add_argument("--implementation-root", required=True)
    prepare.add_argument("--runtime-root", required=True)
    prepare.add_argument("--output", required=True)
    prepare.add_argument("--refs", required=False)
    prepare.add_argument("--work-units", required=False)
    prepare.add_argument("--max-iterations", type=int, default=3)
    prepare.add_argument("--start-background-runtime", action="store_true")

    start_auto = sub.add_parser("start-auto-workflow")
    start_auto.add_argument("--workflow-state", required=True)
    start_auto.add_argument("--driver", default="auto-host-readonly")
    start_auto.add_argument("--background", action="store_true")

    resume = sub.add_parser("resume-from-wizard")
    resume.add_argument("--workflow-state", required=True)

    args = parser.parse_args(argv)
    try:
        if args.cmd == "admit-route":
            with_checkpoint_context = checkpoint_context_requested(
                args.route_packet,
                args.implementation_root,
                args.project_slug,
                args.task_id,
            )
            if with_checkpoint_context:
                slice_contract = load_checkpoint_json_object(
                    args.slice_contract,
                    "slice contract",
                )
                intent = load_checkpoint_json_object(args.intent, "intent")
                route_packet = load_checkpoint_json_object(
                    args.route_packet,
                    "route packet",
                )
            else:
                slice_contract = load_json(Path(args.slice_contract))
                intent = load_json(Path(args.intent))
                route_packet = None
            decision = workflow_control_decision(slice_contract, intent)
            payload = {
                "status": "not_applicable_non_executable" if decision is None else "workflow_control_decided",
                "workflow_control_decision": decision,
                "executes_workflow": False,
                "spawns_agents": False,
                "writes_artifacts": False,
            }
            if with_checkpoint_context:
                payload["checkpoint_admission"] = build_checkpoint_admission(
                    route_packet=route_packet,
                    implementation_root=args.implementation_root,
                    project_slug=args.project_slug,
                    task_id=args.task_id,
                    slice_contract=slice_contract,
                    intent=intent,
                    workflow_control_decision=decision,
                )
            return emit(
                payload,
                args.format,
            )
        if args.cmd == "classify-route":
            payload = classify_payload(args.slice_contract, args.intent)
            if args.output:
                write_json(Path(args.output), payload)
            return emit(payload, args.format)
        if args.cmd == "recommend-pattern":
            return emit(recommend_payload(args.slice_contract, args.intent), args.format)
        if args.cmd == "build-wizard-route-packet":
            return emit(build_route_packet(args), args.format)
        if args.cmd == "compile-from-wizard":
            return emit(compile_from_wizard(args), args.format)
        if args.cmd == "prepare-auto-workflow":
            return emit(prepare_auto_workflow(args), args.format)
        if args.cmd == "start-auto-workflow":
            return emit(start_auto_workflow(args), args.format)
        if args.cmd == "resume-from-wizard":
            return emit(resume_from_wizard(args), args.format)
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return fail("workflow_wizard_bridge_exception", str(exc), args.format)
    return fail("unknown_command", "Unsupported workflow_wizard_bridge command", args.format)


if __name__ == "__main__":
    raise SystemExit(main())
