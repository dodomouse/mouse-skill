#!/usr/bin/env python3
"""Manage Wuyong global task context records."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
REPO_ROOT = SCRIPT_DIR.parent.parent
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from process_liveness import pid_alive
import shared_memory_tool

SCHEMA_VERSION = "0.1"
TASK_NO_RE = re.compile(r"^\d{6}$")
DEFAULT_LEASE_TTL_SECONDS = 8 * 60 * 60
TASK_KB_FILES = (
    "README.md",
    "facts.md",
    "assumptions.md",
    "decisions.md",
    "source-map.md",
    "glossary.md",
    "open-questions.md",
    "reusable-findings.md",
    "correction-notes.md",
)
DEFAULT_TASK_CONTEXT_DIRNAME = "wuyong-task-context"
CUSTOM_TASK_CONTEXT_DIRNAME = "wuyong-context-task"
TASK_CONTEXT_ROOT_DIRNAMES = {
    DEFAULT_TASK_CONTEXT_DIRNAME,
    CUSTOM_TASK_CONTEXT_DIRNAME,
    "task-context",
    f".{DEFAULT_TASK_CONTEXT_DIRNAME}",
    f".{CUSTOM_TASK_CONTEXT_DIRNAME}",
    ".task-context",
}
DEFAULT_ON_DEMAND_SECTIONS = (
    "task-kb/facts.md",
    "task-kb/source-map.md",
    "task-kb/open-questions.md",
    "session-renewal-handoff.md",
    "runtime-output-ledger.md",
    "evidence-manifest.md",
    "artifact-links.md",
)
DEFAULT_COMMON_ROUTE_SKILLS = (
    "wuyong-task-context",
    "wuyong-context-budgeter",
    "wuyong-correction-memory",
)
GLOBAL_ROOT_DEFAULT_KEYS = ("knowledge_root",)
PROJECT_ROOT_DEFAULT_KEYS = ("context_root", "artifact_root")
ROOT_DEFAULT_KEYS = GLOBAL_ROOT_DEFAULT_KEYS
PROJECT_CONTEXT_DIRNAME = "codex_context"
PROJECT_ARTIFACT_DIRNAME = "codex_artifact"
DEFAULT_SCOPE_POLICY = {
    "context_root": "project",
    "artifact_root": "project",
    "knowledge_root": "global",
}
ROOT_SCOPES = {
    "task_context_root": "global",
    "implementation_root": "project",
    **DEFAULT_SCOPE_POLICY,
}


def contract_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value or "").strip().casefold() in {"1", "true", "yes", "required"}


def real_delegation_evidence(wizard_state: dict[str, Any]) -> list[dict[str, str]]:
    raw = wizard_state.get("delegation_evidence", [])
    candidates = [raw] if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    evidence: list[dict[str, str]] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        assignment_id = str(candidate.get("assignment_id", "")).strip()
        runtime_agent_id = str(candidate.get("runtime_agent_id", "")).strip()
        spawn_call_id = str(candidate.get("spawn_call_id", "")).strip()
        combined_runtime_id = str(
            candidate.get("runtime_agent_id_or_spawn_call_id", "")
        ).strip()
        if not assignment_id or not (runtime_agent_id or spawn_call_id or combined_runtime_id):
            continue
        item = {"assignment_id": assignment_id}
        if runtime_agent_id:
            item["runtime_agent_id"] = runtime_agent_id
        if spawn_call_id:
            item["spawn_call_id"] = spawn_call_id
        if combined_runtime_id:
            item["runtime_agent_id_or_spawn_call_id"] = combined_runtime_id
        for key in ("work_unit_id", "status", "result_reference"):
            value = str(candidate.get(key, "")).strip()
            if value:
                item[key] = value
        evidence.append(item)
    return evidence


def delegation_reentry_gate(record: dict[str, Any]) -> dict[str, Any]:
    wizard_state = record.get("wizard_state", {})
    if not isinstance(wizard_state, dict):
        wizard_state = {}
    evidence = real_delegation_evidence(wizard_state)
    real_parallel_required = contract_bool(wizard_state.get("real_parallel_required"))
    if evidence:
        delegation_decision = "real_delegation"
        parallel_mode = "parallel_independent"
        reentry_action = "reuse-confirmed"
    elif real_parallel_required:
        delegation_decision = "blocked"
        parallel_mode = "parallel_independent"
        reentry_action = "blocked-real-parallel-required"
    else:
        delegation_decision = "single_agent_fallback"
        parallel_mode = "single_agent"
        reentry_action = "continue-single-agent"
    return {
        "habit_reentry_required": bool(evidence),
        "previous_habit_status_reusable": bool(evidence),
        "parallel_mode": parallel_mode,
        "real_parallel_required": real_parallel_required,
        "delegation_decision": delegation_decision,
        "delegation_evidence": evidence,
        "compatibility_agent_count": 0,
        "compatibility_agent_target": "not_applicable",
        "reentry_action": reentry_action,
        "continuation_allowed": delegation_decision != "blocked",
    }


LISTABLE_STATUSES = {
    "active",
    "paused",
    "completed",
    "archived",
    "deleted",
    "redacted-stub",
}
DEFAULT_RESUME_POLICY = {
    "default_load_mode": "minimal",
    "max_bootstrap_files": 12,
    "max_bootstrap_bytes": 30000,
    "load_task_kb_full": False,
    "load_raw_evidence": False,
    "load_history_runs": False,
    "on_demand_sections": list(DEFAULT_ON_DEMAND_SECTIONS),
}
MINIMAL_BOOTSTRAP_FILES = (
    "task-record.json",
    "resume-card.md",
    "latest-run.json",
    "lease.json",
    "context-links.json",
)
FORBIDDEN_BOOTSTRAP_LOADS = (
    "raw evidence files",
    "terminal scrollback files",
    "screenshot files",
    "trace files",
    "full task-kb",
    "history runs",
    "archive/self-improving COLD memory",
    "all skill docs",
)
TACO_COMPRESSION_STATUSES = (
    "not_needed",
    "compressed",
    "preserved_due_to_error",
    "needs_full_output",
    "session_renewal_recommended",
    "session_renewal_required",
    "blocked",
)
SESSION_RENEWAL_LEASE_STATUSES = {
    "paused-for-session-renewal",
    "handoff-pending",
    "released",
}
SESSION_RENEWAL_BLOCKED_ACTIONS = (
    "shell",
    "git",
    "browser",
    "tmux",
    "write",
    "test",
    "typecheck",
    "build",
    "commit",
    "push",
)
SESSION_LAUNCH_BLOCKED_ACTIONS = (
    "shell",
    "git",
    "browser",
    "tmux",
    "write files",
    "test",
    "typecheck",
    "build",
    "commit",
    "push",
    "completed",
    "PASS",
    "claim completed",
    "claim PASS",
)
SUPERVISED_LEGACY_BLOCKED_COMMANDS = {
    "checkpoint",
    "closeout",
    "create",
    "delete",
    "import-root",
    "init-root",
    "preflight",
    "record-output",
    "release-lease",
    "restore",
    "resume",
    "session-renewal",
    "set-root-defaults",
}

TASK_NO_LOCK_TIMEOUT_SECONDS = 10.0
TASK_NO_LOCK_STALE_SECONDS = 30.0
_TASK_NO_THREAD_LOCKS_GUARD = threading.Lock()
_TASK_NO_THREAD_LOCKS: dict[str, threading.Lock] = {}


class TaskContextError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def env_flag(name: str) -> bool:
    return str(os.environ.get(name, "")).strip().lower() in {"1", "true", "yes", "on"}


def yongcodex_supervised_active() -> bool:
    return env_flag("YONGCODEX_SUPERVISED")


def legacy_task_context_compat_requested(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "allow_legacy_task_context", False)) or env_flag("WUYONG_TASK_CONTEXT_LEGACY_COMPAT")


def supervised_legacy_command_blocked(args: argparse.Namespace) -> bool:
    command = str(getattr(args, "cmd", ""))
    if command in SUPERVISED_LEGACY_BLOCKED_COMMANDS:
        return True
    if command == "root-defaults" and str(getattr(args, "action", "")) == "import":
        return True
    return False


def supervised_legacy_disabled_payload(command: str, task_no: str = "") -> dict[str, Any]:
    return {
        "status": "blocked",
        "blocked_reason": "yongcodex-supervised-delegated",
        "cmd": command,
        "error": {
            "code": "supervised-legacy-disabled",
            "message": (
                f"{command} is disabled while YONGCODEX_SUPERVISED=1; "
                "use --allow-legacy-task-context, --legacy-task-context-compat, "
                "or WUYONG_TASK_CONTEXT_LEGACY_COMPAT=1 only for explicit legacy compatibility."
            ),
        },
        "blocked_command": command,
        "task_no": task_no,
        "yongcodex_task_no": task_no,
        "aiskill_task_no": "",
        "authority": "yongcodex",
        "yongcodex_supervised": True,
        "task_context_authority": "delegated-to-yongcodex",
        "legacy_aiskill_task_context_status": "disabled-unless-explicit",
        "context_store_owner": "yongcodex",
        "process_replacement_owner": "yongcodex",
        "allowed_next_action": "use-yongcodex-context-store-or-pass-explicit-legacy-compatibility-flag",
        "allowed_compat_override": "--allow-legacy-task-context, --legacy-task-context-compat, or WUYONG_TASK_CONTEXT_LEGACY_COMPAT=1",
    }


def legacy_compatibility_status(enabled: bool) -> dict[str, Any]:
    return {
        "task_context_authority": "delegated-to-yongcodex" if enabled else "legacy-aiskill-task-context",
        "legacy_aiskill_task_context_status": "explicitly-enabled" if enabled else "legacy-compatibility",
        "legacy_compatibility": enabled,
    }


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def now_run_stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def is_task_context_root(path: Path) -> bool:
    return (
        path.name in TASK_CONTEXT_ROOT_DIRNAMES
        or (path / "registry").exists()
        or (path / "tasks").exists()
    )


def resolve_configured_root(value: str) -> Path:
    configured = Path(value).expanduser()
    if is_task_context_root(configured):
        return configured
    return configured / CUSTOM_TASK_CONTEXT_DIRNAME


def resolve_root(explicit: str | None = None) -> Path:
    return Path(resolve_root_details(explicit)["task_context_root"])


def user_home_path() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("HOME") or os.environ.get("USERPROFILE") or str(Path.home())).expanduser()
    return Path(os.environ.get("HOME") or str(Path.home())).expanduser()


def shared_task_context_root() -> Path:
    return user_home_path() / ".wuyong" / "task-context"


def resolve_root_details(explicit: str | None = None, scope: str = "user") -> dict[str, Any]:
    if explicit:
        root = resolve_configured_root(explicit)
        return {
            "source": "argument:--root",
            "scope": "explicit",
            "configured_value": explicit,
            "task_context_root": str(root),
        }
    env_root = os.environ.get("WUYONG_TASK_CONTEXT_ROOT")
    if env_root:
        root = resolve_configured_root(env_root)
        return {
            "source": "env:WUYONG_TASK_CONTEXT_ROOT",
            "scope": "explicit-env",
            "configured_value": env_root,
            "task_context_root": str(root),
        }
    task_context_root = os.environ.get("TASK_CONTEXT_ROOT")
    if task_context_root:
        root = resolve_configured_root(task_context_root)
        return {
            "source": "env:TASK_CONTEXT_ROOT",
            "scope": "explicit-env",
            "configured_value": task_context_root,
            "task_context_root": str(root),
        }
    if scope == "codex-home":
        codex_home_value = os.environ.get("CODEX_HOME") or str(codex_home())
        root = Path(codex_home_value).expanduser() / DEFAULT_TASK_CONTEXT_DIRNAME
        return {
            "source": "scope:codex-home",
            "scope": "codex-home",
            "configured_value": codex_home_value,
            "task_context_root": str(root),
        }
    if scope != "user":
        raise TaskContextError("invalid-root-scope", "root scope must be user or codex-home")
    root = shared_task_context_root()
    legacy_root = codex_home() / DEFAULT_TASK_CONTEXT_DIRNAME
    return {
        "source": "user-scope-default:HOME/.wuyong/task-context",
        "scope": "user",
        "configured_value": str(user_home_path()),
        "task_context_root": str(root),
        "legacy_fallback_root": str(legacy_root),
        "legacy_fallback_exists": legacy_root.exists(),
    }


def legacy_resolve_root_details() -> dict[str, Any]:
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        root = Path(codex_home).expanduser() / DEFAULT_TASK_CONTEXT_DIRNAME
        return {
            "source": "env:CODEX_HOME",
            "scope": "legacy-codex-home",
            "configured_value": codex_home,
            "task_context_root": str(root),
        }
    if os.name == "nt":
        user_home = os.environ.get("USERPROFILE") or os.environ.get("HOME") or str(Path.home())
        source = "home-fallback:USERPROFILE"
    else:
        user_home = str(Path.home())
        source = "home-fallback:HOME"
    root = Path(user_home).expanduser() / ".codex" / DEFAULT_TASK_CONTEXT_DIRNAME
    return {
        "source": source,
        "scope": "legacy-codex-home",
        "configured_value": user_home,
        "task_context_root": str(root),
    }


def codex_home() -> Path:
    value = os.environ.get("CODEX_HOME")
    if value:
        return Path(value).expanduser()
    if os.name == "nt":
        user_home = os.environ.get("USERPROFILE") or os.environ.get("HOME") or str(Path.home())
    else:
        user_home = str(Path.home())
    return Path(user_home).expanduser() / ".codex"


def global_config_dir(task_context_root: Path | None = None) -> Path:
    root = task_context_root.expanduser() if task_context_root is not None else resolve_root()
    return root / "config"


def root_defaults_path(task_context_root: Path | None = None) -> Path:
    return global_config_dir(task_context_root) / "root-defaults.json"


def root_defaults_path_for_task_context_root(task_context_root: Path) -> Path:
    return task_context_root.expanduser() / "config" / "root-defaults.json"


def registry_dir(root: Path) -> Path:
    return root / "registry"


def tasks_dir(root: Path) -> Path:
    return root / "tasks"


def task_dir(root: Path, task_no: str) -> Path:
    assert_task_no(task_no)
    return tasks_dir(root) / task_no


def assert_task_no(task_no: str) -> None:
    if not TASK_NO_RE.match(task_no):
        raise TaskContextError("invalid-task-no", "global task number must be exactly 6 digits")


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{time.time_ns()}")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path, default: Any | None = None) -> Any:
    if not path.exists():
        if default is not None:
            return default
        raise TaskContextError("missing-json", f"required JSON file is missing: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise TaskContextError("corrupt-json", f"JSON file is corrupt: {path}: {exc}") from exc


def task_no_thread_lock(root: Path) -> threading.Lock:
    key = str(root.expanduser().resolve())
    with _TASK_NO_THREAD_LOCKS_GUARD:
        lock = _TASK_NO_THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _TASK_NO_THREAD_LOCKS[key] = lock
        return lock


@contextmanager
def task_no_lock(root: Path):
    lock_path = registry_dir(root) / "task-no.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + TASK_NO_LOCK_TIMEOUT_SECONDS
    fd: int | None = None
    while fd is None:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            payload = {
                "pid": os.getpid(),
                "created_at": now_iso(),
                "created_monotonic": time.monotonic(),
            }
            os.write(fd, json.dumps(payload, sort_keys=True).encode("utf-8"))
        except FileExistsError:
            stale = False
            try:
                data = json.loads(lock_path.read_text(encoding="utf-8"))
                pid = int(data.get("pid") or -1)
                created_text = str(data.get("created_at") or "")
                created_dt = datetime.fromisoformat(created_text) if created_text else None
                age = (datetime.now(timezone.utc).astimezone() - created_dt).total_seconds() if created_dt else 0
                stale = (not pid_alive(pid)) or age > TASK_NO_LOCK_STALE_SECONDS
            except (OSError, ValueError, json.JSONDecodeError):
                stale = True
            if stale:
                try:
                    lock_path.unlink()
                    continue
                except FileNotFoundError:
                    continue
                except OSError:
                    pass
            if time.monotonic() >= deadline:
                raise TaskContextError("task-no-lock-timeout", f"could not acquire task number lock: {lock_path}")
            time.sleep(0.01)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            finally:
                try:
                    lock_path.unlink()
                except FileNotFoundError:
                    pass


def append_jsonl(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n")


def ensure_shared_memory(root: Path) -> dict[str, Any]:
    try:
        shared = shared_memory_tool.init_pool(root)
    except Exception as exc:  # pragma: no cover - defensive status for CLI callers
        return {
            "status": "blocked",
            "blocked_reason": f"shared-memory init failed: {exc}",
            "shared_memory": str(root / "shared-memory"),
        }
    return {
        "status": "ready",
        "shared_memory": str(shared),
        "hot_md": str(shared / "hot.md"),
        "cold_manifest": str(shared / "cold-manifest.json"),
        "raw_evidence_allowed": False,
    }


def init_root(root: Path) -> dict[str, Any]:
    registry_dir(root).mkdir(parents=True, exist_ok=True)
    tasks_dir(root).mkdir(parents=True, exist_ok=True)
    next_path = registry_dir(root) / "next-task-no.json"
    if not next_path.exists():
        atomic_write_json(next_path, {"schema_version": SCHEMA_VERSION, "next_task_no": "000001"})
    for name in ("tasks.index.jsonl", "archived.index.jsonl", "deleted.index.jsonl"):
        path = registry_dir(root) / name
        if not path.exists():
            atomic_write_text(path, "")
    active_path = registry_dir(root) / "active-leases.json"
    if not active_path.exists():
        atomic_write_json(active_path, {"schema_version": SCHEMA_VERSION, "leases": {}})
    readme = root / "README.md"
    if not readme.exists():
        atomic_write_text(
            readme,
            "# Wuyong Task Context Root\n\n"
            "This root stores global task numbers, resume indexes, redacted summaries, "
            "and links to CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT.\n\n"
            "Do not store raw evidence, screenshots, trace files, terminal transcript, "
            "secret material, or large binary artifacts here.\n",
        )
    agents = root / "AGENTS.md"
    if not agents.exists():
        atomic_write_text(
            agents,
            "# AGENTS\n\n"
            "- Use this root only for task registry, resume cards, summaries, and links.\n"
            "- Put raw evidence in ARTIFACT_ROOT.\n"
            "- Put Markdown handoff and evidence manifest in CONTEXT_ROOT.\n"
            "- Put long-term knowledge only through proposal and user confirmation.\n",
        )
    shared_memory = ensure_shared_memory(root)
    return {
        "status": "initialized",
        "task_context_root": str(root),
        "registry": str(registry_dir(root)),
        "shared_memory": shared_memory,
    }


def normalize_slug(value: str | None) -> str:
    raw = (value or "default-project").strip().lower()
    slug = re.sub(r"[^a-z0-9._-]+", "-", raw).strip("-._")
    return slug or "default-project"


def as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def merge_dict(defaults: dict[str, Any], updates: Any) -> dict[str, Any]:
    result = dict(defaults)
    if isinstance(updates, dict):
        for key, value in updates.items():
            if isinstance(result.get(key), dict) and isinstance(value, dict):
                result[key] = merge_dict(result[key], value)
            else:
                result[key] = value
    return result


def normalize_management_task_no(task_no: str) -> str:
    value = str(task_no).strip()
    if re.fullmatch(r"\d{1,6}", value):
        return value.zfill(6)
    raise TaskContextError("invalid-task-no", "task number must be 1 to 6 digits; canonical form is 6 digits")


def clean_root_value(value: Any) -> str:
    return str(value or "").strip()


def default_project_context_root(implementation_root: str | Path) -> Path:
    return Path(str(implementation_root)).expanduser() / PROJECT_CONTEXT_DIRNAME


def default_project_artifact_root(implementation_root: str | Path) -> Path:
    return Path(str(implementation_root)).expanduser() / PROJECT_ARTIFACT_DIRNAME


def root_scope_policy() -> dict[str, str]:
    return dict(DEFAULT_SCOPE_POLICY)


def load_root_defaults_at(path: Path) -> dict[str, Any]:
    path = path.expanduser()
    if not path.exists():
        return {
            "status": "missing",
            "schema_version": SCHEMA_VERSION,
            "config_path": str(path),
            "roots": {},
            "legacy_roots": {},
            "legacy_global_context_root": "",
            "legacy_global_artifact_root": "",
            "default_scope_policy": root_scope_policy(),
            "complete": False,
        }
    data = read_json(path, {})
    roots = data.get("roots", {}) if isinstance(data, dict) else {}
    if not isinstance(roots, dict):
        roots = {}
    legacy_roots = data.get("legacy_roots", {}) if isinstance(data, dict) else {}
    if not isinstance(legacy_roots, dict):
        legacy_roots = {}
    legacy_context = clean_root_value(legacy_roots.get("context_root") or roots.get("context_root"))
    legacy_artifact = clean_root_value(legacy_roots.get("artifact_root") or roots.get("artifact_root"))
    active_roots = {
        key: clean_root_value(roots.get(key))
        for key in GLOBAL_ROOT_DEFAULT_KEYS
        if clean_root_value(roots.get(key))
    }
    normalized_legacy = {
        key: value
        for key, value in {
            "context_root": legacy_context,
            "artifact_root": legacy_artifact,
        }.items()
        if value
    }
    return {
        "status": "loaded",
        "schema_version": str(data.get("schema_version", SCHEMA_VERSION)) if isinstance(data, dict) else SCHEMA_VERSION,
        "config_path": str(path),
        "updated_at": data.get("updated_at", "") if isinstance(data, dict) else "",
        "source_task_no": data.get("source_task_no", "") if isinstance(data, dict) else "",
        "roots": active_roots,
        "legacy_roots": normalized_legacy,
        "legacy_global_context_root": legacy_context,
        "legacy_global_artifact_root": legacy_artifact,
        "default_scope_policy": root_scope_policy(),
        "complete": all(bool(active_roots.get(key)) for key in GLOBAL_ROOT_DEFAULT_KEYS),
    }


def load_root_defaults(task_context_root: Path | None = None) -> dict[str, Any]:
    return load_root_defaults_at(root_defaults_path(task_context_root))


def persist_root_defaults(
    roots: dict[str, Any],
    source_task_no: str = "",
    *,
    legacy_roots: dict[str, Any] | None = None,
    task_context_root: Path | None = None,
) -> dict[str, Any]:
    selected = {
        key: clean_root_value(roots.get(key))
        for key in GLOBAL_ROOT_DEFAULT_KEYS
        if clean_root_value(roots.get(key))
    }
    legacy_selected = {
        key: clean_root_value((legacy_roots or {}).get(key))
        for key in PROJECT_ROOT_DEFAULT_KEYS
        if clean_root_value((legacy_roots or {}).get(key))
    }
    path = root_defaults_path(task_context_root)
    if not selected and not legacy_selected:
        return {
            "status": "skipped",
            "reason": "no active global KNOWLEDGE_ROOT value was set",
            "config_path": str(path),
            "roots": {},
            "legacy_roots": {},
            "default_scope_policy": root_scope_policy(),
            "complete": False,
        }
    existing = load_root_defaults(task_context_root)
    merged = dict(existing.get("roots", {}))
    merged.update(selected)
    merged_legacy = dict(existing.get("legacy_roots", {}))
    merged_legacy.update(legacy_selected)
    data = {
        "schema_version": SCHEMA_VERSION,
        "updated_at": now_iso(),
        "source": "wuyong-task-context",
        "source_task_no": source_task_no,
        "roots": {key: merged[key] for key in GLOBAL_ROOT_DEFAULT_KEYS if merged.get(key)},
        "legacy_roots": {key: merged_legacy[key] for key in PROJECT_ROOT_DEFAULT_KEYS if merged_legacy.get(key)},
        "default_scope_policy": root_scope_policy(),
        "wizard_startup_notice": (
            "已读取 Codex 全局 root 默认值；新任务只自动应用 KNOWLEDGE_ROOT。"
            "CONTEXT_ROOT 和 ARTIFACT_ROOT 默认使用 IMPLEMENTATION_ROOT 下的项目级目录。"
        ),
    }
    atomic_write_json(path, data)
    return {
        "status": "updated",
        "config_path": str(path),
        "roots": data["roots"],
        "legacy_roots": data["legacy_roots"],
        "legacy_global_context_root": data["legacy_roots"].get("context_root", ""),
        "legacy_global_artifact_root": data["legacy_roots"].get("artifact_root", ""),
        "default_scope_policy": root_scope_policy(),
        "deprecated_legacy_root_updates": sorted(legacy_selected),
        "complete": all(bool(data["roots"].get(key)) for key in GLOBAL_ROOT_DEFAULT_KEYS),
    }


def apply_saved_root_defaults(contract: dict[str, Any], task_context_root: Path | None = None) -> dict[str, Any]:
    defaults = load_root_defaults(task_context_root)
    default_roots = defaults.get("roots", {})
    if not default_roots:
        return contract
    updated = dict(contract)
    roots = dict(updated.get("roots", {})) if isinstance(updated.get("roots"), dict) else {}
    for key in GLOBAL_ROOT_DEFAULT_KEYS:
        if not roots.get(key) and default_roots.get(key):
            roots[key] = default_roots[key]
    updated["roots"] = roots
    return updated


def env_root(name: str) -> str:
    return clean_root_value(os.environ.get(name, ""))


def resolve_runtime_roots(contract: dict[str, Any], task_context_root: Path | None = None) -> dict[str, Any]:
    contract_roots = contract.get("roots", {}) if isinstance(contract.get("roots"), dict) else {}
    defaults = load_root_defaults(task_context_root)
    default_roots = defaults.get("roots", {}) if isinstance(defaults.get("roots"), dict) else {}
    legacy_context = clean_root_value(defaults.get("legacy_global_context_root"))
    legacy_artifact = clean_root_value(defaults.get("legacy_global_artifact_root"))

    implementation_root = clean_root_value(contract_roots.get("implementation_root"))
    implementation_source = "explicit:contract" if implementation_root else "missing"
    if not implementation_root and env_root("IMPLEMENTATION_ROOT"):
        implementation_root = env_root("IMPLEMENTATION_ROOT")
        implementation_source = "env:IMPLEMENTATION_ROOT"

    resolved_roots = {
        "implementation_root": implementation_root,
        "context_root": "",
        "artifact_root": "",
        "knowledge_root": "",
    }
    root_sources = {
        "implementation_root": implementation_source,
        "context_root": "missing",
        "artifact_root": "missing",
        "knowledge_root": "missing",
    }

    context_explicit = clean_root_value(contract_roots.get("context_root"))
    artifact_explicit = clean_root_value(contract_roots.get("artifact_root"))
    knowledge_explicit = clean_root_value(contract_roots.get("knowledge_root"))
    context_env = env_root("CONTEXT_ROOT")
    artifact_env = env_root("ARTIFACT_ROOT")
    ignored_context_artifact_overrides = {
        key: value
        for key, value in {
            "context_root_explicit": context_explicit,
            "artifact_root_explicit": artifact_explicit,
            "context_root_env": context_env,
            "artifact_root_env": artifact_env,
            "context_root_legacy_global": legacy_context,
            "artifact_root_legacy_global": legacy_artifact,
        }.items()
        if value
    }

    if implementation_root:
        resolved_roots["context_root"] = str(default_project_context_root(implementation_root))
        root_sources["context_root"] = "project-default:implementation_root/codex_context"
    elif context_explicit:
        root_sources["context_root"] = "explicit:context_root:ignored-project-local-only"
    elif context_env:
        root_sources["context_root"] = "env:CONTEXT_ROOT:ignored-project-local-only"
    elif legacy_context:
        root_sources["context_root"] = "legacy-global:ignored-project-local-only"

    if implementation_root:
        resolved_roots["artifact_root"] = str(default_project_artifact_root(implementation_root))
        root_sources["artifact_root"] = "project-default:implementation_root/codex_artifact"
    elif artifact_explicit:
        root_sources["artifact_root"] = "explicit:artifact_root:ignored-project-local-only"
    elif artifact_env:
        root_sources["artifact_root"] = "env:ARTIFACT_ROOT:ignored-project-local-only"
    elif legacy_artifact:
        root_sources["artifact_root"] = "legacy-global:ignored-project-local-only"

    if knowledge_explicit:
        resolved_roots["knowledge_root"] = knowledge_explicit
        root_sources["knowledge_root"] = "explicit:contract"
    elif env_root("KNOWLEDGE_ROOT"):
        resolved_roots["knowledge_root"] = env_root("KNOWLEDGE_ROOT")
        root_sources["knowledge_root"] = "env:KNOWLEDGE_ROOT"
    elif clean_root_value(default_roots.get("knowledge_root")):
        resolved_roots["knowledge_root"] = clean_root_value(default_roots.get("knowledge_root"))
        root_sources["knowledge_root"] = "global-root-defaults"

    project_runtime_roots = {
        "context_root": resolved_roots["context_root"],
        "artifact_root": resolved_roots["artifact_root"],
        "project_context_dirname": PROJECT_CONTEXT_DIRNAME,
        "project_artifact_dirname": PROJECT_ARTIFACT_DIRNAME,
        "create_project_roots_on_activation": True,
        "do_not_create_project_knowledge_root": True,
        "context_artifact_storage_policy": "project-local-only-no-context-artifact-fallback",
    }
    return {
        "roots": resolved_roots,
        "root_sources": root_sources,
        "root_scopes": dict(ROOT_SCOPES),
        "root_defaults": {
            "active_global_roots": default_roots,
            "default_scope_policy": root_scope_policy(),
            "legacy_global_context_root": legacy_context,
            "legacy_global_artifact_root": legacy_artifact,
            "legacy_global_context_artifact_policy": "ignored-for-new-tasks",
            "env_context_root": context_env,
            "env_artifact_root": artifact_env,
            "env_context_artifact_policy": "project-local-only-no-context-artifact-fallback",
            "explicit_context_artifact_policy": "ignored-for-wizard-project-local-only",
        },
        "project_runtime_roots": project_runtime_roots,
        "ignored_context_artifact_overrides": ignored_context_artifact_overrides,
        "ignored_legacy_global_roots": {
            "context_root": legacy_context,
            "artifact_root": legacy_artifact,
        },
    }


def contract_allows_project_runtime_root_writes(contract: dict[str, Any], redacted: bool) -> tuple[bool, str]:
    if redacted:
        return False, "redacted-stub task does not write project runtime roots"
    runtime_roots = contract.get("runtime_roots", {}) if isinstance(contract.get("runtime_roots"), dict) else {}
    if runtime_roots.get("create_project_roots_on_activation") is False:
        return False, "runtime_roots.create_project_roots_on_activation=false"
    if contract.get("create_project_roots_on_activation") is False:
        return False, "create_project_roots_on_activation=false"
    if contract.get("project_runtime_roots_authorized") is True:
        return True, "project_runtime_roots_authorized=true"
    safety = contract.get("safety_boundary", {}) if isinstance(contract.get("safety_boundary"), dict) else {}
    write_policy = clean_root_value(safety.get("write_policy")).lower()
    blocked_policies = {"readonly", "read-only", "no-write", "blocked", "proposal-only", "redacted-stub"}
    if write_policy in blocked_policies:
        return False, f"write_policy={write_policy}"
    return True, write_policy or "write-policy-allows"


def write_text_if_missing(path: Path, text: str) -> str:
    if path.exists():
        return "existing"
    atomic_write_text(path, text)
    return "created"


def project_context_readme() -> str:
    return (
        "# Project Context Root\n\n"
        "This is the project-level wizard context root for one IMPLEMENTATION_ROOT.\n\n"
        "Store Markdown-only summaries, handoffs, run summaries, decisions, evidence manifests, "
        "artifact links, task-kb notes, runtime-output-ledger entries, closeout sync reports, "
        "docs sync proposals, and knowledge update proposals here.\n\n"
        "Do not store raw logs, screenshots, traces, terminal transcripts, JSON payloads, videos, "
        "binary artifacts, raw evidence, secrets, tokens, cookies, passwords, or private keys here.\n\n"
        "task-kb is task-local temporary knowledge, not long-term knowledge. Long-term knowledge "
        "remains in the global KNOWLEDGE_ROOT and is proposal-first by default.\n"
    )


def project_context_agents() -> str:
    return (
        "# AGENTS\n\n"
        "- Keep this root Markdown-only.\n"
        "- Follow the root layout and task path before writing.\n"
        "- Put raw evidence in ARTIFACT_ROOT and never copy raw logs, screenshots, traces, "
        "terminal transcripts, JSON payloads, videos, binaries, or secrets into this root.\n"
        "- Each run needs a runtime-output-sync.md file.\n"
        "- evidence-manifest.md records only artifact path, hash, command/source, and conclusion metadata.\n"
        "- Do not write unverified, blocked, or partial results as pass.\n"
    )


def project_artifact_readme() -> str:
    return (
        "# Project Artifact Root\n\n"
        "This is the project-level raw evidence and artifact root for one IMPLEMENTATION_ROOT.\n\n"
        "Store logs, screenshots, traces, terminal transcripts, raw output, JSON payloads, videos, "
        "generated artifacts, and artifact manifests here.\n\n"
        "Each run maintains artifact-manifest.json. Do not store secrets, tokens, cookies, passwords, "
        "private keys, or private credentials here.\n\n"
        "CONTEXT_ROOT only links to artifact metadata and must not copy raw payloads.\n"
    )


def project_artifact_agents() -> str:
    return (
        "# AGENTS\n\n"
        "- Put raw evidence only in this artifact root.\n"
        "- artifact-manifest.json records command/source/path/hash/created_at/retention note metadata.\n"
        "- Keep secret, token, cookie, password, and private key material out of this root.\n"
        "- Link this root to CONTEXT_ROOT evidence-manifest.md instead of duplicating raw payloads there.\n"
    )


def ensure_project_runtime_roots(resolved_roots: dict[str, Any]) -> dict[str, Any]:
    roots = resolved_roots.get("roots", {}) if isinstance(resolved_roots.get("roots"), dict) else {}
    sources = resolved_roots.get("root_sources", {}) if isinstance(resolved_roots.get("root_sources"), dict) else {}
    targets = []
    if sources.get("context_root") == "project-default:implementation_root/codex_context" and roots.get("context_root"):
        targets.append(
            (
                "context_root",
                Path(str(roots["context_root"])).expanduser(),
                project_context_readme(),
                project_context_agents(),
            )
        )
    if sources.get("artifact_root") == "project-default:implementation_root/codex_artifact" and roots.get("artifact_root"):
        targets.append(
            (
                "artifact_root",
                Path(str(roots["artifact_root"])).expanduser(),
                project_artifact_readme(),
                project_artifact_agents(),
            )
        )
    if not targets:
        return {
            "status": "not_needed",
            "project_runtime_roots_status": "not_needed",
            "created_roots": [],
            "created_files": [],
            "existing_files": [],
            "root_statuses": {},
            "blocked_reasons": [],
            "blocked_reason": "",
        }

    created_roots: list[str] = []
    created_files: list[str] = []
    existing_files: list[str] = []
    blocked_reasons: list[str] = []
    root_statuses: dict[str, str] = {}
    for key, root_path, readme_text, agents_text in targets:
        try:
            existed = root_path.exists()
            root_path.mkdir(parents=True, exist_ok=True)
            if not existed:
                created_roots.append(str(root_path))
            root_statuses[key] = "ready"
            for filename, text in (("README.md", readme_text), ("AGENTS.md", agents_text)):
                file_path = root_path / filename
                result = write_text_if_missing(file_path, text)
                if result == "created":
                    created_files.append(str(file_path))
                else:
                    existing_files.append(str(file_path))
        except OSError as exc:
            blocked_reasons.append(f"{key}: {root_path}: {exc}")
            root_statuses[key] = "blocked"

    if blocked_reasons and len(blocked_reasons) == len(targets):
        status = "blocked"
    elif blocked_reasons:
        status = "partial"
    else:
        status = "ready"
    return {
        "status": status,
        "project_runtime_roots_status": status,
        "created_roots": created_roots,
        "created_files": created_files,
        "existing_files": existing_files,
        "root_statuses": root_statuses,
        "blocked_reasons": blocked_reasons,
        "blocked_reason": "; ".join(blocked_reasons),
    }


def blocked_project_runtime_roots_status(reason: str) -> dict[str, Any]:
    return {
        "status": "blocked",
        "project_runtime_roots_status": "blocked",
        "created_roots": [],
        "created_files": [],
        "existing_files": [],
        "root_statuses": {},
        "blocked_reasons": [reason],
        "blocked_reason": reason,
    }


def context_links_payload(record: dict[str, Any]) -> dict[str, Any]:
    payload = dict(record.get("links", {}))
    payload["roots"] = record.get("roots", {})
    payload["root_sources"] = record.get("root_sources", {})
    payload["root_scopes"] = record.get("root_scopes", {})
    payload["project_runtime_roots"] = record.get("project_runtime_roots", {})
    payload["project_runtime_roots_status"] = record.get("project_runtime_roots_status", "")
    return payload


def contract_authorizes_context_root(contract: dict[str, Any]) -> bool:
    if contract.get("task_context_root_authorized") is True:
        return True
    if contract.get("authorized_task_context_root") is True:
        return True
    return os.environ.get("WUYONG_TASK_CONTEXT_ROOT_AUTHORIZED") == "1"


def risk_requires_redaction(safety: dict[str, Any], contract: dict[str, Any]) -> bool:
    risk_present = any(
        str(safety.get(key, "unknown")) == "present"
        for key in ("sensitive_material_risk", "secret_risk", "unauthorized_write_risk")
    )
    return risk_present and not contract_authorizes_context_root(contract)


def load_contract(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise TaskContextError("missing-contract", f"contract file is missing: {path}") from exc
    except json.JSONDecodeError as exc:
        raise TaskContextError("invalid-contract", f"contract JSON is invalid: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TaskContextError("invalid-contract", "contract must be a JSON object")
    return data


def task_record_defaults(root: Path, task_no: str, run_id: str) -> dict[str, Any]:
    task_id = f"task-{task_no}"
    stamp = now_iso()
    return {
        "schema_version": SCHEMA_VERSION,
        "global_task_no": task_no,
        "task_id": task_id,
        "status": "active",
        "created_at": stamp,
        "updated_at": stamp,
        "identity": {"project_slug": "", "task_title": "", "task_goal": ""},
        "safety_boundary": {
            "sensitive_material_risk": "unknown",
            "secret_risk": "unknown",
            "raw_evidence_policy": "artifact-root-only",
            "unauthorized_write_risk": "unknown",
            "write_policy": "authorized-roots-only",
        },
        "roots": {
            "task_context_root": str(root),
            "implementation_root": "",
            "context_root": "",
            "artifact_root": "",
            "knowledge_root": "",
        },
        "root_sources": {
            "task_context_root": "",
            "implementation_root": "missing",
            "context_root": "missing",
            "artifact_root": "missing",
            "knowledge_root": "missing",
        },
        "root_scopes": dict(ROOT_SCOPES),
        "root_defaults": {
            "active_global_roots": {},
            "default_scope_policy": root_scope_policy(),
            "legacy_global_context_root": "",
            "legacy_global_artifact_root": "",
            "legacy_global_context_artifact_policy": "ignored-for-new-tasks",
        },
        "project_runtime_roots": {
            "context_root": "",
            "artifact_root": "",
            "project_context_dirname": PROJECT_CONTEXT_DIRNAME,
            "project_artifact_dirname": PROJECT_ARTIFACT_DIRNAME,
            "create_project_roots_on_activation": True,
            "do_not_create_project_knowledge_root": True,
        },
        "project_runtime_roots_status": "not_started",
        "project_runtime_roots_status_detail": {},
        "path_contract": {
            "allowed_paths": [],
            "no_touch_paths": [],
            "target_platform": "unknown",
            "root_layout_status": {"context_root": "", "artifact_root": "", "knowledge_root": ""},
        },
        "resume_policy": dict(DEFAULT_RESUME_POLICY),
        "wizard_state": {
            "active_route_id": "small-task",
            "execution_mode": "lite",
            "habit_mode": "not-required",
            "real_parallel_required": False,
            "delegation_evidence": [],
            "required_route_skills": list(DEFAULT_COMMON_ROUTE_SKILLS),
            "active_route_skills": list(DEFAULT_COMMON_ROUTE_SKILLS),
        },
        "correction_memory": {
            "recall_status": "none found",
            "active_avoidance_checklist": [],
            "capture_status": "none",
            "promotion_required": "no",
        },
        "acceptance": {"criteria": [], "stop_conditions": []},
        "links": {
            "task_context_dir": str(task_dir(root, task_no)),
            "task_kb_dir": "",
            "latest_handoff": "",
            "latest_run_summary": "",
            "latest_closeout": "",
            "runtime_output_ledger": "",
            "latest_runtime_output_sync": "",
            "artifact_run_dir": "",
            "artifact_manifest": "",
            "artifact_root_manifest": "",
            "knowledge_proposal": "",
            "knowledge_root_proposal": "",
            "docs_sync_proposal": "",
        },
        "resume": {
            "latest_run_id": run_id,
            "last_checkpoint_at": "",
            "next_recommended_action": "resume-execution",
            "resume_safety": "safe-to-read",
        },
    }


def apply_contract(record: dict[str, Any], contract: dict[str, Any], redacted: bool) -> dict[str, Any]:
    identity = merge_dict(record["identity"], contract.get("identity", {}))
    roots = merge_dict(record["roots"], contract.get("roots", {}))
    root_sources = merge_dict(record.get("root_sources", {}), contract.get("root_sources", {}))
    root_scopes = merge_dict(record.get("root_scopes", {}), contract.get("root_scopes", {}))
    root_defaults = merge_dict(record.get("root_defaults", {}), contract.get("root_defaults", {}))
    project_runtime_roots = merge_dict(
        record.get("project_runtime_roots", {}),
        contract.get("project_runtime_roots", {}),
    )
    safety = merge_dict(record["safety_boundary"], contract.get("safety_boundary", {}))
    path_contract = merge_dict(record["path_contract"], contract.get("path_contract", {}))
    resume_policy = merge_dict(record["resume_policy"], contract.get("resume_policy", {}))
    wizard_state = merge_dict(record["wizard_state"], contract.get("wizard_state", {}))
    correction_memory = merge_dict(record["correction_memory"], contract.get("correction_memory", {}))
    acceptance = merge_dict(record["acceptance"], contract.get("acceptance", {}))

    identity["project_slug"] = normalize_slug(identity.get("project_slug"))
    path_contract["allowed_paths"] = as_list(path_contract.get("allowed_paths"))
    path_contract["no_touch_paths"] = as_list(path_contract.get("no_touch_paths"))
    resume_policy["on_demand_sections"] = as_list(resume_policy.get("on_demand_sections"))
    wizard_state["required_route_skills"] = as_list(wizard_state.get("required_route_skills"))
    wizard_state["active_route_skills"] = as_list(wizard_state.get("active_route_skills"))
    correction_memory["active_avoidance_checklist"] = as_list(
        correction_memory.get("active_avoidance_checklist")
    )
    acceptance["criteria"] = as_list(acceptance.get("criteria"))
    acceptance["stop_conditions"] = as_list(acceptance.get("stop_conditions"))

    if redacted:
        record["status"] = "redacted-stub"
        identity["task_title"] = "redacted"
        identity["task_goal"] = "redacted"
        path_contract["allowed_paths"] = []
        path_contract["no_touch_paths"] = []
        acceptance["criteria"] = []
        acceptance["stop_conditions"] = []
        safety["write_policy"] = "redacted-stub"
        record["resume"]["next_recommended_action"] = "needs-user-decision"
        record["resume"]["resume_safety"] = "blocked"

    roots["task_context_root"] = record["roots"]["task_context_root"]
    record["identity"] = identity
    record["roots"] = roots
    record["root_sources"] = root_sources
    record["root_scopes"] = root_scopes
    record["root_defaults"] = root_defaults
    record["project_runtime_roots"] = project_runtime_roots
    record["safety_boundary"] = safety
    record["path_contract"] = path_contract
    record["resume_policy"] = resume_policy
    record["wizard_state"] = wizard_state
    record["correction_memory"] = correction_memory
    record["acceptance"] = acceptance
    return record


def allocate_task_no(root: Path) -> str:
    with task_no_thread_lock(root):
        with task_no_lock(root):
            init_root(root)
            next_path = registry_dir(root) / "next-task-no.json"
            data = read_json(next_path)
            current = int(str(data.get("next_task_no", "000001")))
            while current <= 999999:
                task_no = f"{current:06d}"
                candidate = task_dir(root, task_no)
                if not candidate.exists():
                    try:
                        candidate.mkdir(parents=True, exist_ok=False)
                    except FileExistsError:
                        current += 1
                        continue
                    data["next_task_no"] = f"{current + 1:06d}"
                    atomic_write_json(next_path, data)
                    return task_no
                current += 1
    raise TaskContextError("task-no-exhausted", "no 6-digit task numbers remain")


def make_run_id(root: Path, task_no: str) -> str:
    for _ in range(30):
        run_id = f"run-{now_run_stamp()}-jst"
        if not (task_dir(root, task_no) / "runs" / run_id).exists():
            return run_id
        time.sleep(0.05)
    raise TaskContextError("run-id-collision", "could not allocate a unique run_id")


def render_task_card(record: dict[str, Any], run_id: str) -> str:
    safety = record["safety_boundary"]
    identity = record["identity"]
    return (
        "# Task Card\n\n"
        f"- 任务编号: {record['global_task_no']}\n"
        f"- task_id: {record['task_id']}\n"
        f"- 项目: {identity.get('project_slug', '')}\n"
        f"- 标题: {identity.get('task_title', '')}\n"
        f"- 目标: {identity.get('task_goal', '')}\n"
        f"- 当前 run: {run_id}\n"
        f"- 状态: {record['status']}\n"
        f"- 恢复输入: 使用 $wuyong-task-wizard {record['global_task_no']}\n\n"
        "## Safety Boundary\n\n"
        f"- sensitive_material_risk: {safety.get('sensitive_material_risk', '')}\n"
        f"- secret_risk: {safety.get('secret_risk', '')}\n"
        f"- unauthorized_write_risk: {safety.get('unauthorized_write_risk', '')}\n"
        f"- write_policy: {safety.get('write_policy', '')}\n"
    )


def markdown_list(values: Any) -> str:
    items = as_list(values)
    if not items:
        return "- (none)\n"
    return "".join(f"- {item}\n" for item in items)


def render_resume_card(record: dict[str, Any], run_id: str) -> str:
    links = record.get("links", {})
    roots = record.get("roots", {})
    root_sources = record.get("root_sources", {})
    root_scopes = record.get("root_scopes", {})
    path_contract = record.get("path_contract", {})
    wizard_state = record.get("wizard_state", {})
    correction = record.get("correction_memory", {})
    plan = resume_load_plan(record)
    return (
        "# Resume Card\n\n"
        f"- 任务编号: {record['global_task_no']}\n"
        f"- task_id: {record['task_id']}\n"
        f"- 最近 run: {run_id}\n"
        f"- 最近状态: {record['status']}\n"
        f"- 最近 checkpoint: {record['resume'].get('last_checkpoint_at', '')}\n"
        f"- 下一步建议: {record['resume'].get('next_recommended_action', '')}\n"
        f"- 恢复输入: 使用 $wuyong-task-wizard {record['global_task_no']}\n\n"
        "## Roots\n\n"
        f"- TASK_CONTEXT_ROOT: {roots.get('task_context_root', '')}\n"
        f"- IMPLEMENTATION_ROOT: {roots.get('implementation_root', '')}\n"
        f"- CONTEXT_ROOT: {roots.get('context_root', '')}\n"
        f"- ARTIFACT_ROOT: {roots.get('artifact_root', '')}\n"
        f"- KNOWLEDGE_ROOT: {roots.get('knowledge_root', '')}\n\n"
        "## Root Metadata\n\n"
        f"- context_root_source: {root_sources.get('context_root', '')}\n"
        f"- artifact_root_source: {root_sources.get('artifact_root', '')}\n"
        f"- knowledge_root_source: {root_sources.get('knowledge_root', '')}\n"
        f"- context_root_scope: {root_scopes.get('context_root', '')}\n"
        f"- artifact_root_scope: {root_scopes.get('artifact_root', '')}\n"
        f"- knowledge_root_scope: {root_scopes.get('knowledge_root', '')}\n"
        f"- project_runtime_roots_status: {record.get('project_runtime_roots_status', '')}\n\n"
        "## Effective Config\n\n"
        f"- implementation_root: {roots.get('implementation_root', '')}\n"
        f"- task_context_root: {roots.get('task_context_root', '')}\n"
        f"- context_root: {roots.get('context_root', '')}\n"
        f"- artifact_root: {roots.get('artifact_root', '')}\n"
        f"- knowledge_root: {roots.get('knowledge_root', '')}\n"
        "- allowed_paths:\n"
        f"{markdown_list(path_contract.get('allowed_paths'))}"
        "- no_touch_paths:\n"
        f"{markdown_list(path_contract.get('no_touch_paths'))}"
        "\n## Resume Load Plan\n\n"
        f"- mode: {plan.get('mode', 'minimal')}\n"
        f"- max_bootstrap_files: {plan.get('max_bootstrap_files', 12)}\n"
        f"- max_bootstrap_bytes: {plan.get('max_bootstrap_bytes', 30000)}\n"
        f"- raw_evidence_loaded: {str(plan.get('raw_evidence_loaded', False)).lower()}\n"
        f"- task_kb_full_loaded: {str(plan.get('task_kb_full_loaded', False)).lower()}\n"
        f"- history_runs_loaded: {str(plan.get('history_runs_loaded', False)).lower()}\n"
        "- loaded_files:\n"
        f"{markdown_list(plan.get('loaded_files'))}"
        "- deferred_files:\n"
        f"{markdown_list(plan.get('deferred_files'))}"
        "- forbidden_loads:\n"
        f"{markdown_list(plan.get('forbidden_loads'))}"
        "\n## Active Guardrails\n\n"
        f"- active_route_id: {wizard_state.get('active_route_id', '')}\n"
        "- active_route_skills:\n"
        f"{markdown_list(wizard_state.get('active_route_skills'))}"
        "- correction_avoidance_checklist:\n"
        f"{markdown_list(correction.get('active_avoidance_checklist'))}"
        "\n## Loaded Context\n\n"
        f"- task-record: {links.get('task_context_dir', '')}/task-record.json\n"
        f"- latest-run: {links.get('task_context_dir', '')}/latest-run.json\n"
        f"- task-kb location: {links.get('task_kb_dir', '')}\n"
        f"- runtime-output-ledger: {links.get('runtime_output_ledger', '')}\n"
        f"- artifact-manifest: {links.get('artifact_root_manifest') or links.get('artifact_manifest', '')}\n"
        f"- knowledge-proposal: {links.get('knowledge_root_proposal') or links.get('knowledge_proposal', '')}\n"
        "- task-kb full loaded: false\n"
        "- raw evidence loaded: false\n"
        "- history runs loaded: false\n"
    )


def context_task_dir(record: dict[str, Any]) -> Path | None:
    context_root = str(record["roots"].get("context_root", "")).strip()
    if not context_root:
        return None
    return Path(context_root).expanduser() / record["identity"]["project_slug"] / "tasks" / record["task_id"]


def artifact_run_dir(record: dict[str, Any], run_id: str) -> Path | None:
    artifact_root = str(record["roots"].get("artifact_root", "")).strip()
    if not artifact_root:
        return None
    return Path(artifact_root).expanduser() / record["identity"]["project_slug"] / record["task_id"] / run_id


def knowledge_proposal_path(record: dict[str, Any], run_id: str) -> Path | None:
    knowledge_root = str(record["roots"].get("knowledge_root", "")).strip()
    if not knowledge_root:
        return None
    return (
        Path(knowledge_root).expanduser()
        / "proposals"
        / record["identity"]["project_slug"]
        / "tasks"
        / record["task_id"]
        / run_id
        / "knowledge-update-proposal.md"
    )


def runtime_output_entry_id() -> str:
    return "OUT-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")


def append_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)


def create_task_kb(record: dict[str, Any], run_id: str, redacted: bool) -> None:
    if redacted:
        return
    ctask = context_task_dir(record)
    if ctask is None:
        return
    kb = ctask / "task-kb"
    runs = ctask / "runs" / run_id
    kb.mkdir(parents=True, exist_ok=True)
    runs.mkdir(parents=True, exist_ok=True)
    for name in TASK_KB_FILES:
        path = kb / name
        if not path.exists():
            if name == "README.md":
                atomic_write_text(
                    path,
                    "# Task KB\n\n"
                    "This directory stores task-local facts, assumptions, decisions, source notes, "
                    "open questions, reusable findings, and correction notes.\n",
                )
            else:
                title = name.removesuffix(".md").replace("-", " ").title()
                atomic_write_text(path, f"# {title}\n\n")
    markdown_files = {
        "00-task-card.md": render_task_card(record, run_id),
        "01-handoff.md": "# Handoff\n\n",
        "02-run-summary.md": "# Run Summary\n\n",
        "runtime-output-ledger.md": (
            "# Runtime Output Ledger\n\n"
            "Every task output must be routed through the TACO-inspired cleaning boundary before it is "
            "recorded here. Raw payloads stay in ARTIFACT_ROOT; this ledger stores cleaned Markdown, "
            "artifact links, hashes, conclusions and proposal links only.\n\n"
        ),
        "04-closeout.md": "# Closeout\n\n",
        "path-contract.md": "# Path Contract\n\n",
        "evidence-manifest.md": "# Evidence Manifest\n\n",
        "artifact-links.md": "# Artifact Links\n\n",
        "knowledge-update-proposal.md": "# Knowledge Update Proposal\n\n",
        "docs-sync-proposal.md": "# Docs Sync Proposal\n\n",
        "closeout-sync-report.md": "# Closeout Sync Report\n\n",
    }
    for name, text in markdown_files.items():
        path = ctask / name
        if not path.exists():
            atomic_write_text(path, text)
    for name in (
        "run-summary.md",
        "runtime-output-sync.md",
        "commands.md",
        "blockers.md",
        "verification.md",
        "resume-packet.md",
    ):
        path = runs / name
        if not path.exists():
            atomic_write_text(path, f"# {name.removesuffix('.md').replace('-', ' ').title()}\n\n")
    arun = artifact_run_dir(record, run_id)
    if arun is not None:
        arun.mkdir(parents=True, exist_ok=True)
        manifest = arun / "artifact-manifest.json"
        if not manifest.exists():
            atomic_write_json(
                manifest,
                {
                    "schema_version": SCHEMA_VERSION,
                    "task_id": record["task_id"],
                    "run_id": run_id,
                    "taco_cleaning_required": True,
                    "items": [],
                },
            )
        record["links"]["artifact_run_dir"] = str(arun)
        record["links"]["artifact_root_manifest"] = str(manifest)
    kproposal = knowledge_proposal_path(record, run_id)
    if kproposal is not None:
        if not kproposal.exists():
            atomic_write_text(
                kproposal,
                "# Knowledge Update Proposal\n\n"
                "- status: proposal-only\n"
                "- verified_write_requires_numbered_confirmation: true\n"
                "- source: runtime output sync\n"
                "- taco_cleaning_required: true\n\n",
            )
        record["links"]["knowledge_root_proposal"] = str(kproposal)
    record["links"]["task_kb_dir"] = str(kb)
    record["links"]["latest_handoff"] = str(ctask / "01-handoff.md")
    record["links"]["latest_run_summary"] = str(ctask / "02-run-summary.md")
    record["links"]["latest_closeout"] = str(ctask / "04-closeout.md")
    record["links"]["runtime_output_ledger"] = str(ctask / "runtime-output-ledger.md")
    record["links"]["latest_runtime_output_sync"] = str(runs / "runtime-output-sync.md")
    record["links"]["artifact_manifest"] = str(ctask / "evidence-manifest.md")
    record["links"]["knowledge_proposal"] = str(ctask / "knowledge-update-proposal.md")
    record["links"]["docs_sync_proposal"] = str(ctask / "docs-sync-proposal.md")


def make_run_record(record: dict[str, Any], run_id: str, parent_run_id: str = "") -> dict[str, Any]:
    roots = record["roots"]
    stamp = now_iso()
    return {
        "schema_version": SCHEMA_VERSION,
        "global_task_no": record["global_task_no"],
        "task_id": record["task_id"],
        "run_id": run_id,
        "parent_run_id": parent_run_id,
        "started_at": stamp,
        "updated_at": stamp,
        "status": "running",
        "resume_source": {
            "loaded_task_record": True,
            "loaded_resume_card": True,
            "loaded_latest_run": True,
            "loaded_lease": True,
            "loaded_context_links": True,
            "loaded_handoff": False,
            "loaded_run_summary": False,
            "loaded_closeout": False,
            "loaded_evidence_manifest": False,
            "loaded_task_kb": False,
            "loaded_raw_evidence": False,
            "loaded_history_runs": False,
        },
        "safety_checks": {
            "lease_status": "none",
            "implementation_root_exists": bool(roots.get("implementation_root")),
            "git_branch_checked": False,
            "dirty_state_checked": False,
            "safety_boundary_checked": True,
            "allowed_paths_checked": True,
            "no_touch_paths_checked": True,
        },
        "effective_config": effective_config(record),
        "habit_reentry_gate": delegation_reentry_gate(record),
        "closeout": {"printed_task_no": False, "closeout_footer_path": ""},
    }


def update_active_lease_index(root: Path, task_no: str, lease: dict[str, Any] | None) -> None:
    active_path = registry_dir(root) / "active-leases.json"
    data = read_json(active_path, {"schema_version": SCHEMA_VERSION, "leases": {}})
    leases = data.setdefault("leases", {})
    if lease is None or lease.get("status") != "active":
        leases.pop(task_no, None)
    else:
        leases[task_no] = lease
    atomic_write_json(active_path, data)


def write_lease(root: Path, record: dict[str, Any], run_id: str, status: str = "active") -> dict[str, Any]:
    lease = {
        "global_task_no": record["global_task_no"],
        "run_id": run_id,
        "holder": "codex",
        "status": status,
        "started_at": now_iso(),
        "updated_at": now_iso(),
        "implementation_root": record["roots"].get("implementation_root", ""),
    }
    atomic_write_json(task_dir(root, record["global_task_no"]) / "lease.json", lease)
    update_active_lease_index(root, record["global_task_no"], lease if status == "active" else None)
    return lease


def create_task(root: Path, contract_path: Path, root_source: str = "") -> dict[str, Any]:
    contract = load_contract(contract_path)
    resolved_roots = resolve_runtime_roots(contract, root)
    resolved_roots["roots"]["task_context_root"] = str(root)
    resolved_roots["root_sources"]["task_context_root"] = root_source or "resolved:task_context_root"
    contract = dict(contract)
    contract_roots = dict(contract.get("roots", {})) if isinstance(contract.get("roots"), dict) else {}
    contract_roots.update(resolved_roots["roots"])
    contract["roots"] = contract_roots
    contract["root_sources"] = resolved_roots["root_sources"]
    contract["root_scopes"] = resolved_roots["root_scopes"]
    contract["root_defaults"] = resolved_roots["root_defaults"]
    contract["project_runtime_roots"] = resolved_roots["project_runtime_roots"]
    root_init = init_root(root)
    task_no = allocate_task_no(root)
    run_id = make_run_id(root, task_no)
    base_record = task_record_defaults(root, task_no, run_id)
    provisional_safety = merge_dict(base_record["safety_boundary"], contract.get("safety_boundary", {}))
    redacted = risk_requires_redaction(provisional_safety, contract)
    record = apply_contract(base_record, contract, redacted)
    project_defaults_used = any(
        str(resolved_roots["root_sources"].get(key, "")).startswith("project-default:")
        for key in PROJECT_ROOT_DEFAULT_KEYS
    )
    allowed_project_writes, project_write_reason = contract_allows_project_runtime_root_writes(contract, redacted)
    if not project_defaults_used:
        project_runtime_status = ensure_project_runtime_roots(resolved_roots)
    elif allowed_project_writes:
        project_runtime_status = ensure_project_runtime_roots(resolved_roots)
    else:
        project_runtime_status = blocked_project_runtime_roots_status(project_write_reason)
    record["project_runtime_roots_status"] = project_runtime_status["status"]
    record["project_runtime_roots_status_detail"] = project_runtime_status
    tdir = task_dir(root, task_no)
    rdir = tdir / "runs" / run_id
    rdir.mkdir(parents=True, exist_ok=True)

    skip_task_kb_for_blocked_project_roots = (
        project_defaults_used and project_runtime_status.get("status") in {"blocked", "partial"}
    )
    if not redacted and not skip_task_kb_for_blocked_project_roots:
        wizard_layout = wizard_project_runtime_layout(
            record["roots"],
            record["identity"]["project_slug"],
            record["task_id"],
            run_id,
            include_run_artifact_manifest=False,
        )
        wizard_layout_status = init_project_runtime_roots_status(
            dry_run=False,
            context_status=str(wizard_layout.get("context_layout_status", "")),
            artifact_status=str(wizard_layout.get("artifact_layout_status", "")),
            blocked_reasons=wizard_layout.get("blocked_reasons", []),
        )
        record["project_runtime_roots_status_detail"] = {
            **project_runtime_status,
            "wizard_layout_status": wizard_layout_status,
            "wizard_layout": wizard_layout,
        }
        if wizard_layout_status == "ready" and record["project_runtime_roots_status"] == "not_needed":
            record["project_runtime_roots_status"] = "ready"
        elif wizard_layout_status in {"blocked", "partial"}:
            record["project_runtime_roots_status"] = wizard_layout_status
            skip_task_kb_for_blocked_project_roots = True
    create_task_kb(record, run_id, redacted or skip_task_kb_for_blocked_project_roots)
    if not redacted and not skip_task_kb_for_blocked_project_roots:
        activation_status = write_wizard_activation_status(
            record["roots"],
            record["identity"]["project_slug"],
            record["task_id"],
            run_id,
            source="create",
        )
        detail = dict(record.get("project_runtime_roots_status_detail", {}))
        detail["wizard_activation_status"] = activation_status
        record["project_runtime_roots_status_detail"] = detail
        if activation_status.get("status") in {"blocked", "partial"}:
            record["project_runtime_roots_status"] = str(activation_status.get("status"))
    run_record = make_run_record(record, run_id)
    lease = write_lease(root, record, run_id, "active")
    run_record["safety_checks"]["lease_status"] = lease["status"]

    atomic_write_json(tdir / "task-record.json", record)
    atomic_write_text(tdir / "task-card.md", render_task_card(record, run_id))
    atomic_write_text(tdir / "resume-card.md", render_resume_card(record, run_id))
    atomic_write_json(tdir / "latest-run.json", {"run_id": run_id, "run_record": str(rdir / "run-record.json")})
    safe_snapshot = {
        "schema_version": SCHEMA_VERSION,
        "redacted": redacted,
        "identity": record["identity"],
        "safety_boundary": record["safety_boundary"],
        "roots": record["roots"],
        "root_sources": record.get("root_sources", {}),
        "root_scopes": record.get("root_scopes", {}),
        "root_defaults": record.get("root_defaults", {}),
        "project_runtime_roots": record.get("project_runtime_roots", {}),
        "project_runtime_roots_status": record.get("project_runtime_roots_status", ""),
        "project_runtime_roots_status_detail": record.get("project_runtime_roots_status_detail", {}),
        "path_contract": record["path_contract"],
        "resume_policy": record["resume_policy"],
        "wizard_state": record["wizard_state"],
        "acceptance": record["acceptance"],
    }
    atomic_write_json(tdir / "config-snapshot.json", safe_snapshot)
    atomic_write_json(tdir / "context-links.json", context_links_payload(record))
    atomic_write_json(
        tdir / "knowledge-links.json",
        {"knowledge_root": record["roots"].get("knowledge_root", ""), "proposal": record["links"].get("knowledge_proposal", "")},
    )
    atomic_write_json(rdir / "run-record.json", run_record)
    atomic_write_text(rdir / "resume-summary.md", render_resume_card(record, run_id))
    atomic_write_text(rdir / "checkpoint.md", "# Checkpoint\n\n")
    atomic_write_json(rdir / "loaded-files.json", {"loaded": []})
    footer = render_footer(record, run_id, lease["status"])
    atomic_write_text(rdir / "closeout-footer.md", footer)
    append_jsonl(
        tdir / "events.ndjson",
        {"event": "created", "at": now_iso(), "global_task_no": task_no, "run_id": run_id, "redacted": redacted},
    )
    append_jsonl(
        registry_dir(root) / "tasks.index.jsonl",
        {
            "global_task_no": task_no,
            "task_id": record["task_id"],
            "status": record["status"],
            "created_at": record["created_at"],
            "task_record": str(tdir / "task-record.json"),
        },
    )
    root_defaults = (
        persist_root_defaults(
            {"knowledge_root": record["roots"].get("knowledge_root", "")},
            task_no,
            task_context_root=root,
        )
        if not redacted
        else {
            "status": "skipped",
            "reason": "redacted-stub task does not update global root defaults",
            "config_path": str(root_defaults_path(root)),
            "roots": {},
            "legacy_roots": {},
            "default_scope_policy": root_scope_policy(),
            "complete": False,
        }
    )
    return {
        "status": "redacted-stub" if redacted else "created",
        "global_task_no": task_no,
        "task_id": record["task_id"],
        "run_id": run_id,
        "shared_memory": root_init.get("shared_memory", ensure_shared_memory(root)),
        "task_record": str(tdir / "task-record.json"),
        "resume_card": str(tdir / "resume-card.md"),
        "task_kb": record["links"].get("task_kb_dir", ""),
        "resume_command": f"使用 $wuyong-task-wizard {task_no}",
        "roots": record["roots"],
        "root_sources": record.get("root_sources", {}),
        "root_scopes": record.get("root_scopes", {}),
        "project_runtime_roots_status": record.get("project_runtime_roots_status", ""),
        "project_runtime_roots_status_detail": record.get("project_runtime_roots_status_detail", {}),
        "global_root_defaults": root_defaults,
    }


def parse_time(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def current_lease_status(root: Path, task_no: str) -> tuple[str, dict[str, Any] | None]:
    lease_path = task_dir(root, task_no) / "lease.json"
    if not lease_path.exists():
        return "none", None
    lease = read_json(lease_path)
    status = str(lease.get("status", "none"))
    if status != "active":
        return status, lease
    updated = parse_time(str(lease.get("updated_at", "")))
    ttl = int(os.environ.get("WUYONG_TASK_CONTEXT_LEASE_TTL_SECONDS", str(DEFAULT_LEASE_TTL_SECONDS)))
    if updated and datetime.now(updated.tzinfo or timezone.utc) - updated > timedelta(seconds=ttl):
        lease["status"] = "stale"
        atomic_write_json(lease_path, lease)
        update_active_lease_index(root, task_no, None)
        return "stale", lease
    return "active", lease


def bool_path(path_value: str) -> bool:
    return bool(path_value and Path(path_value).expanduser().exists())


def loaded_context(record: dict[str, Any], tdir: Path) -> dict[str, bool]:
    session_renewal = record.get("session_renewal", {})
    session_handoff_loaded = (
        session_renewal.get("status") == "handoff-written"
        and bool(session_renewal.get("handoff_path"))
        and (tdir / "session-renewal-handoff.md").exists()
    )
    return {
        "task_record": (tdir / "task-record.json").exists(),
        "resume_card": (tdir / "resume-card.md").exists(),
        "latest_run": (tdir / "latest-run.json").exists(),
        "lease": (tdir / "lease.json").exists(),
        "context_links": (tdir / "context-links.json").exists(),
        "handoff": session_handoff_loaded,
        "run_summary": False,
        "closeout": False,
        "evidence_manifest": False,
        "task_kb": False,
        "raw_evidence": False,
        "history_runs": False,
        "correction_memory": bool(record.get("correction_memory")),
        "active_route_skills": bool(record.get("wizard_state", {}).get("active_route_skills")),
    }


def effective_config(record: dict[str, Any]) -> dict[str, Any]:
    roots = record.get("roots", {})
    path_contract = record.get("path_contract", {})
    return {
        "implementation_root": roots.get("implementation_root", ""),
        "task_context_root": roots.get("task_context_root", ""),
        "context_root": roots.get("context_root", ""),
        "artifact_root": roots.get("artifact_root", ""),
        "knowledge_root": roots.get("knowledge_root", ""),
        "root_sources": record.get("root_sources", {}),
        "root_scopes": record.get("root_scopes", {}),
        "root_defaults": record.get("root_defaults", {}),
        "project_runtime_roots": record.get("project_runtime_roots", {}),
        "project_runtime_roots_status": record.get("project_runtime_roots_status", ""),
        "project_runtime_roots_status_detail": record.get("project_runtime_roots_status_detail", {}),
        "allowed_paths": path_contract.get("allowed_paths", []),
        "no_touch_paths": path_contract.get("no_touch_paths", []),
    }


def resume_policy(record: dict[str, Any]) -> dict[str, Any]:
    return merge_dict(DEFAULT_RESUME_POLICY, record.get("resume_policy", {}))


def resume_load_plan(record: dict[str, Any]) -> dict[str, Any]:
    policy = resume_policy(record)
    loaded_files = list(MINIMAL_BOOTSTRAP_FILES)
    session_renewal = record.get("session_renewal", {})
    has_session_handoff = session_renewal.get("status") == "handoff-written" and session_renewal.get("handoff_path")
    mode = "minimal+handoff" if has_session_handoff else policy.get("default_load_mode", "minimal")
    if has_session_handoff and "session-renewal-handoff.md" not in loaded_files:
        loaded_files.append("session-renewal-handoff.md")
    return {
        "schema_version": SCHEMA_VERSION,
        "context_budgeter_skill": "wuyong-context-budgeter",
        "mode": mode,
        "max_bootstrap_files": int(policy.get("max_bootstrap_files") or 12),
        "max_bootstrap_bytes": int(policy.get("max_bootstrap_bytes") or 30000),
        "raw_evidence_loaded": False,
        "task_kb_full_loaded": False,
        "history_runs_loaded": False,
        "all_skill_docs_loaded": False,
        "loaded_files": loaded_files,
        "deferred_files": as_list(policy.get("on_demand_sections")),
        "forbidden_loads": list(FORBIDDEN_BOOTSTRAP_LOADS),
        "estimated_bootstrap_bytes": 0,
        "next_on_demand_reads": as_list(policy.get("on_demand_sections")),
        "session_renewal_handoff_loaded": bool(has_session_handoff),
        "session_renewal_handoff": session_renewal.get("handoff_path", "") if has_session_handoff else "",
    }


def self_improving_root(root: Path) -> Path:
    return root / "self-improving"


def read_rule_lines(path: Path, limit: int = 8) -> list[str]:
    if not path.exists():
        return []
    rules: list[str] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(("-", "*")):
            line = line.lstrip("-* ").strip()
        if line:
            rules.append(line[:240])
        if len(rules) >= limit:
            break
    return rules


def markdown_entry_summaries(path: Path, prefix: str, limit: int = 5) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    matches = list(re.finditer(rf"^## {re.escape(prefix)}-[^\n]*\n", text, re.M))
    entries: list[str] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        entries.append(text[match.start() : end])
    rows: list[dict[str, str]] = []
    for entry in entries:
        title = entry.splitlines()[0].removeprefix("## ").strip()
        status = re.search(r"^\*\*Status\*\*:\s*(.*)$", entry, re.M)
        priority = re.search(r"^\*\*Priority\*\*:\s*(.*)$", entry, re.M)
        area = re.search(r"^\*\*Area\*\*:\s*(.*)$", entry, re.M)
        summary = re.search(r"### (?:Summary|Symptom)\n(.*?)(?:\n### |\Z)", entry, re.S)
        rows.append(
            {
                "id": title,
                "status": status.group(1).strip() if status else "",
                "priority": priority.group(1).strip() if priority else "",
                "area": area.group(1).strip() if area else "",
                "summary": re.sub(r"\s+", " ", summary.group(1)).strip()[:240] if summary else "",
            }
        )
    return rows[-limit:]


def self_improving_preflight(root: Path, record: dict[str, Any], action: str = "") -> dict[str, Any]:
    memory_root = self_improving_root(root)
    project = normalize_slug(record.get("identity", {}).get("project_slug") or "")
    route = str(record.get("wizard_state", {}).get("active_route_id", ""))
    hot_path = memory_root / "memory.md"
    project_path = memory_root / "projects" / f"{project}.md"
    domain_candidates = [route.split(".", 1)[0], str(record.get("path_contract", {}).get("target_platform", ""))]
    loaded: list[dict[str, str]] = []
    must_obey: list[str] = []
    hot_rules = read_rule_lines(hot_path)
    if hot_rules:
        loaded.append({"file": str(hot_path), "tier": "HOT", "reason": "default task-start load"})
        must_obey.extend(hot_rules)
    project_rules = read_rule_lines(project_path)
    if project_rules:
        loaded.append({"file": str(project_path), "tier": "WARM", "reason": f"project match: {project}"})
        must_obey.extend(project_rules)
    domain_rules: list[str] = []
    for domain in sorted({normalize_slug(item) for item in domain_candidates if item}):
        domain_path = memory_root / "domains" / f"{domain}.md"
        rules = read_rule_lines(domain_path, limit=4)
        if rules:
            loaded.append({"file": str(domain_path), "tier": "WARM", "reason": f"domain match: {domain}"})
            domain_rules.extend(rules)
            must_obey.extend(rules)
    corrections = [
        row
        for row in markdown_entry_summaries(memory_root / "corrections.md", "CORR", limit=8)
        if row.get("priority", "").lower() in {"high", "critical", "p0", "p1"}
    ][-5:]
    errors = [
        row
        for row in markdown_entry_summaries(memory_root / "errors.md", "ERR", limit=8)
        if row.get("status") in {"", "unresolved", "recurring"}
    ][-5:]
    for row in corrections:
        if row.get("summary"):
            must_obey.append(row["summary"])
    for row in errors:
        if row.get("summary"):
            must_obey.append(f"Recover/avoid unresolved error: {row['summary']}")
    deduped: list[str] = []
    for item in must_obey:
        if item and item not in deduped:
            deduped.append(item)
        if len(deduped) >= 8:
            break
    return {
        "status": "loaded" if memory_root.exists() else "missing",
        "memory_root": str(memory_root),
        "action": action,
        "loaded": loaded,
        "hot_memory": {"rules": len(hot_rules), "path": str(hot_path)},
        "project_memory": {"project": project, "rules": len(project_rules)},
        "domain_memory": {"rules": len(domain_rules)},
        "recent_corrections": corrections,
        "unresolved_errors": errors,
        "cold_loaded": False,
        "must_obey": deduped,
        "summary": (
            f"HOT memory: {len(hot_rules)} rules; project memory: {len(project_rules)} rules; "
            f"recent corrections: {len(corrections)}; unresolved errors: {len(errors)}"
        ),
    }


def resume_task(root: Path, task_no: str) -> dict[str, Any]:
    assert_task_no(task_no)
    shared_memory = ensure_shared_memory(root)
    tdir = task_dir(root, task_no)
    record = read_json(tdir / "task-record.json")
    latest = read_json(tdir / "latest-run.json", {"run_id": ""})
    roots = record.get("roots", {})
    _resume_card = (tdir / "resume-card.md").read_text(encoding="utf-8") if (tdir / "resume-card.md").exists() else ""
    _context_links = read_json(tdir / "context-links.json", {})
    lease_status, lease = current_lease_status(root, task_no)
    safe = lease_status in {"none", "released", "superseded"}
    completed = record.get("status") in {"completed", "archived"}
    latest_run_id = str(latest.get("run_id", ""))
    load_plan = resume_load_plan(record)
    renewal_status = session_renewal_resume_status(record, lease_status, load_plan)
    delegation_gate = delegation_reentry_gate(record)
    delegation_blocked = delegation_gate["delegation_decision"] == "blocked"
    renewal_blocked = renewal_status["status"] in {"blocked", "detected"}
    continuation_allowed = safe and not completed and not renewal_blocked and not delegation_blocked
    new_run_id = (
        materialize_resume_run(root, record, latest_run_id)
        if continuation_allowed
        else ""
    )
    recommended = (
        "completed-review"
        if completed
        else "resume-execution"
        if continuation_allowed
        else "needs-user-decision"
    )
    resume_safety = "safe-to-read" if safe else ("stale-lease" if lease_status == "stale" else "lease-active")
    if renewal_blocked:
        resume_safety = "session-renewal-readonly"
    delegation_gate["continuation_allowed"] = continuation_allowed
    if not continuation_allowed and not delegation_blocked:
        delegation_gate["reentry_action"] = "blocked-by-runtime-state"
    return {
        "status": "loaded",
        "global_task_no": task_no,
        "task_id": record.get("task_id", f"task-{task_no}"),
        "project_slug": record.get("identity", {}).get("project_slug", ""),
        "roots": roots,
        "root_sources": record.get("root_sources", {}),
        "root_scopes": record.get("root_scopes", {}),
        "project_runtime_roots": record.get("project_runtime_roots", {}),
        "project_runtime_roots_status": record.get("project_runtime_roots_status", ""),
        "project_runtime_roots_status_detail": record.get("project_runtime_roots_status_detail", {}),
        "shared_memory": shared_memory,
        "effective_config": effective_config(record),
        "resume_load_plan": load_plan,
        "session_renewal_resume_status": renewal_status,
        "latest_run_id": latest_run_id,
        "new_run_id": new_run_id,
        "lease_status": lease_status,
        "lease": lease or {},
        "resume_safety": resume_safety,
        "recommended_mode": recommended,
        "continuation_allowed": continuation_allowed,
        "loaded_context": loaded_context(record, tdir),
        "habit_reentry_gate": delegation_gate,
        "active_route_skills": record.get("wizard_state", {}).get("active_route_skills", []),
        "correction_memory": record.get("correction_memory", {}),
        "self_improving_preflight": self_improving_preflight(root, record),
        "resume_options": resume_options(record, lease_status),
    }


def command_preflight(root: Path, task_no_input: str, action: str = "") -> dict[str, Any]:
    task_no = normalize_management_task_no(task_no_input)
    resumed = resume_task(root, task_no)
    action_text = action.strip()
    append_jsonl(
        task_dir(root, task_no) / "events.ndjson",
        {"event": "command-preflight", "at": now_iso(), "global_task_no": task_no, "action": action_text},
    )
    return {
        "status": "blocked",
        "global_task_no": task_no,
        "task_id": resumed.get("task_id", f"task-{task_no}"),
        "action": action_text,
        "same_task_command_guard": {
            "guard_status": "blocked_until_resume_gate",
            "reason": (
                "A command inside an existing task context must not run as a plain shell operation; "
                "resume protocol, correction recall, and Habit Re-Entry Gate must be printed first."
            ),
            "command_allowed": False,
        },
        "required_status_sections": [
            "Task Context Status",
            "Context Budget Status",
            "Correction Memory Status",
            "Self-Improving Preflight",
            "Active Route Skills",
            "Habit Re-Entry Gate",
            "Resume Execution Gate",
            "Policy Decision Status",
            "Progress Status",
        ],
        "resume": resumed,
        "self_improving_preflight": resumed.get("self_improving_preflight", {}),
        "progress_contract": {
            "first_progress_update": "before any expected >10s work",
            "recurring_progress_update": "every about 30s during ongoing work",
            "long_wait_after_tool_return": (
                "if a tool / sub-agent / test / build / search wait returns after about 30s "
                "without user-visible progress, emit a progress-cadence update before analysis or closeout"
            ),
            "final_time_report": "total elapsed time and Beijing time in YYYY-MM-DD HH:mm:ss CST",
        },
        "next_allowed_action": (
            "Print the required status sections and ask for or confirm the resume option before executing "
            "the requested command."
        ),
    }


def materialize_resume_run(root: Path, record: dict[str, Any], parent_run_id: str) -> str:
    task_no = record["global_task_no"]
    new_run_id = make_run_id(root, task_no)
    tdir = task_dir(root, task_no)
    rdir = tdir / "runs" / new_run_id
    rdir.mkdir(parents=True, exist_ok=True)
    stamp = now_iso()
    record["resume"]["latest_run_id"] = new_run_id
    record["resume"]["last_checkpoint_at"] = stamp
    run_record = make_run_record(record, new_run_id, parent_run_id=parent_run_id)
    run_record["status"] = "paused"
    run_record["safety_checks"]["lease_status"] = "none"
    atomic_write_json(rdir / "run-record.json", run_record)
    atomic_write_text(rdir / "resume-summary.md", render_resume_card(record, new_run_id))
    atomic_write_text(rdir / "checkpoint.md", "# Checkpoint\n\n- resume protocol loaded context; execution not started.\n")
    loaded = loaded_context(record, tdir)
    atomic_write_json(
        rdir / "loaded-files.json",
        {
            "loaded_context": loaded,
            "resume_load_plan": resume_load_plan(record),
            "task_record": str(tdir / "task-record.json"),
            "resume_card": str(tdir / "resume-card.md"),
        },
    )
    save_record(root, record)
    sync_resume_artifacts(root, record, new_run_id, lease_status="none")
    append_jsonl(
        tdir / "events.ndjson",
        {"event": "resume-loaded", "at": stamp, "parent_run_id": parent_run_id, "run_id": new_run_id},
    )
    return new_run_id


def resume_options(record: dict[str, Any], lease_status: str) -> list[dict[str, str]]:
    if record.get("status") in {"completed", "archived"}:
        return [
            {"id": "1", "label": "只读查看上下文"},
            {"id": "2", "label": "派生后续任务"},
            {"id": "3", "label": "归档任务"},
            {"id": "4", "label": "停止"},
        ]
    if lease_status in {"active", "stale"}:
        return [
            {"id": "1", "label": "只读查看上下文"},
            {"id": "2", "label": "我确认旧 Codex 已停止，接管任务"},
            {"id": "3", "label": "生成接管报告"},
            {"id": "4", "label": "停止"},
        ]
    return [
        {"id": "1", "label": "只读查看上下文"},
        {"id": "2", "label": "恢复执行"},
        {"id": "3", "label": "生成 plan-only"},
        {"id": "4", "label": "关闭或归档任务"},
        {"id": "5", "label": "停止"},
    ]


def load_record(root: Path, task_no: str) -> dict[str, Any]:
    assert_task_no(task_no)
    return read_json(task_dir(root, task_no) / "task-record.json")


def save_record(root: Path, record: dict[str, Any]) -> None:
    record["updated_at"] = now_iso()
    atomic_write_json(task_dir(root, record["global_task_no"]) / "task-record.json", record)


def sync_resume_artifacts(
    root: Path,
    record: dict[str, Any],
    run_id: str,
    *,
    lease_status: str | None = None,
) -> dict[str, str]:
    task_no = record["global_task_no"]
    tdir = task_dir(root, task_no)
    rdir = tdir / "runs" / run_id
    run_record_path = rdir / "run-record.json"
    resume_card_path = tdir / "resume-card.md"
    latest_run_path = tdir / "latest-run.json"
    resume_summary_path = rdir / "resume-summary.md"
    closeout_footer_path = rdir / "closeout-footer.md"

    atomic_write_text(resume_card_path, render_resume_card(record, run_id))
    atomic_write_json(tdir / "context-links.json", context_links_payload(record))
    atomic_write_json(latest_run_path, {"run_id": run_id, "run_record": str(run_record_path)})
    if rdir.exists():
        atomic_write_text(resume_summary_path, render_resume_card(record, run_id))
        if lease_status is not None:
            atomic_write_text(closeout_footer_path, render_footer(record, run_id, lease_status))

    synced = {
        "resume_card": str(resume_card_path),
        "latest_run": str(latest_run_path),
        "resume_summary": str(resume_summary_path),
    }
    if lease_status is not None:
        synced["closeout_footer"] = str(closeout_footer_path)
    return synced


def checkpoint(root: Path, task_no: str, run_id: str, message: str) -> dict[str, Any]:
    record = load_record(root, task_no)
    rdir = task_dir(root, task_no) / "runs" / run_id
    run_record = read_json(rdir / "run-record.json")
    stamp = now_iso()
    text = f"# Checkpoint\n\n- at: {stamp}\n- message: {message or 'checkpoint'}\n"
    atomic_write_text(rdir / "checkpoint.md", text)
    run_record["updated_at"] = stamp
    atomic_write_json(rdir / "run-record.json", run_record)
    record["resume"]["latest_run_id"] = run_id
    record["resume"]["last_checkpoint_at"] = stamp
    save_record(root, record)
    lease_status, _lease = current_lease_status(root, task_no)
    synced = sync_resume_artifacts(root, record, run_id, lease_status=lease_status)
    append_jsonl(task_dir(root, task_no) / "events.ndjson", {"event": "checkpoint", "at": stamp, "run_id": run_id})
    return {
        "status": "checkpointed",
        "global_task_no": task_no,
        "run_id": run_id,
        "checkpoint": str(rdir / "checkpoint.md"),
        **synced,
    }


def render_footer(record: dict[str, Any], run_id: str, lease_status: str) -> str:
    task_no = record["global_task_no"]
    checkpoint_at = record.get("resume", {}).get("last_checkpoint_at", "")
    current_system_time = now_iso()
    return (
        "—— Wuyong Task Context ——\n\n"
        f"- 任务编号：{task_no}\n"
        f"- 恢复输入：使用 $wuyong-task-wizard {task_no}\n"
        f"- task_id：{record.get('task_id', f'task-{task_no}')}\n"
        f"- 当前 run：{run_id}\n"
        f"- 当前状态：{record.get('status', '')}\n"
        f"- 最近 checkpoint：{checkpoint_at}\n"
        f"- 当前系统时间：{current_system_time}\n"
        f"- task-kb：{record.get('links', {}).get('task_kb_dir', '')}\n"
        f"- 下一步建议：{record.get('resume', {}).get('next_recommended_action', '')}\n"
        f"- lease：{lease_status}\n"
    )


def closeout(root: Path, task_no: str, run_id: str, status: str) -> dict[str, Any]:
    record = load_record(root, task_no)
    if status:
        record["status"] = status
    lease_status, _lease = current_lease_status(root, task_no)
    rdir = task_dir(root, task_no) / "runs" / run_id
    run_record = read_json(rdir / "run-record.json")
    stamp = now_iso()
    record["resume"]["latest_run_id"] = run_id
    record["resume"]["last_checkpoint_at"] = stamp
    footer = render_footer(record, run_id, lease_status)
    footer_path = rdir / "closeout-footer.md"
    atomic_write_text(footer_path, footer)
    run_record["updated_at"] = stamp
    run_record["closeout"]["printed_task_no"] = True
    run_record["closeout"]["closeout_footer_path"] = str(footer_path)
    atomic_write_json(rdir / "run-record.json", run_record)
    save_record(root, record)
    synced = sync_resume_artifacts(root, record, run_id, lease_status=lease_status)
    append_jsonl(task_dir(root, task_no) / "events.ndjson", {"event": "closeout", "at": stamp, "run_id": run_id})
    return {
        "status": "closed-out",
        "global_task_no": task_no,
        "run_id": run_id,
        "closeout_footer": str(footer_path),
        "footer": footer,
        **synced,
    }


def record_output(
    root: Path,
    task_no: str,
    run_id: str,
    *,
    title: str,
    output_kind: str,
    summary: str,
    compression_status: str,
    context_path: str = "",
    artifact_path: str = "",
    knowledge_proposal: str = "",
    raw_artifact: str = "",
    redaction_status: str = "checked",
) -> dict[str, Any]:
    if compression_status not in TACO_COMPRESSION_STATUSES:
        raise TaskContextError(
            "invalid-compression-status",
            f"compression_status must be one of: {', '.join(TACO_COMPRESSION_STATUSES)}",
        )
    if not title.strip():
        raise TaskContextError("missing-title", "record-output requires --title")
    if not summary.strip():
        raise TaskContextError("missing-summary", "record-output requires --summary with cleaned Markdown summary")

    record = load_record(root, task_no)
    create_task_kb(record, run_id, redacted=False)
    save_record(root, record)
    links = record.get("links", {})
    entry_id = runtime_output_entry_id()
    stamp = now_iso()
    context_target = context_path or links.get("runtime_output_ledger", "")
    knowledge_target = knowledge_proposal or links.get("knowledge_root_proposal") or links.get("knowledge_proposal", "")
    artifact_target = artifact_path or raw_artifact
    manifest_path = links.get("artifact_root_manifest", "")
    artifact_record = artifact_target or manifest_path or "none"
    ledger_value = str(links.get("runtime_output_ledger", "")).strip()
    run_sync_value = str(links.get("latest_runtime_output_sync", "")).strip()
    if not ledger_value:
        raise TaskContextError("missing-runtime-output-ledger", "CONTEXT_ROOT runtime-output-ledger is not available")
    ledger_path = Path(ledger_value).expanduser()
    run_sync_path = Path(run_sync_value).expanduser() if run_sync_value else None

    block = (
        f"\n## {entry_id} {title.strip()}\n\n"
        f"- at: {stamp}\n"
        f"- run_id: {run_id}\n"
        f"- output_kind: {output_kind or 'task-output'}\n"
        f"- taco_cleaning_status: {compression_status}\n"
        f"- redaction_status: {redaction_status}\n"
        f"- context_record: {context_target}\n"
        f"- artifact_record: {artifact_record}\n"
        f"- knowledge_proposal: {knowledge_target or 'none'}\n"
        f"- raw_artifact: {raw_artifact or artifact_target or 'none'}\n\n"
        "### Cleaned Summary\n\n"
        f"{summary.strip()}\n"
    )
    append_text(ledger_path, block)
    if run_sync_path is not None:
        append_text(run_sync_path, block)

    if manifest_path:
        manifest_file = Path(manifest_path).expanduser()
        manifest = read_json(
            manifest_file,
            {
                "schema_version": SCHEMA_VERSION,
                "task_id": record.get("task_id", ""),
                "run_id": run_id,
                "taco_cleaning_required": True,
                "items": [],
            },
        )
        manifest.setdefault("items", []).append(
            {
                "id": entry_id,
                "at": stamp,
                "kind": output_kind or "task-output",
                "artifact_path": artifact_target,
                "raw_artifact_present": bool(artifact_target),
                "context_record": str(ledger_path),
                "compression_status": compression_status,
                "redaction_status": redaction_status,
            }
        )
        atomic_write_json(manifest_file, manifest)

    if knowledge_target:
        proposal_path = Path(knowledge_target).expanduser()
        append_text(
            proposal_path,
            (
                f"\n## {entry_id} {title.strip()}\n\n"
                "- status: proposal-only\n"
                f"- source_run_id: {run_id}\n"
                f"- taco_cleaning_status: {compression_status}\n"
                "- verified_write_requires_numbered_confirmation: true\n\n"
                "### Candidate Knowledge / Not-Knowledge\n\n"
                f"{summary.strip()}\n"
            ),
        )

    run_record_path = task_dir(root, task_no) / "runs" / run_id / "run-record.json"
    if run_record_path.exists():
        run_record = read_json(run_record_path)
        run_record.setdefault("runtime_outputs", []).append(
            {
                "id": entry_id,
                "title": title.strip(),
                "kind": output_kind or "task-output",
                "context_record": str(ledger_path),
                "artifact_record": artifact_target,
                "knowledge_proposal": knowledge_target,
                "compression_status": compression_status,
                "redaction_status": redaction_status,
            }
        )
        run_record["updated_at"] = stamp
        atomic_write_json(run_record_path, run_record)

    synced = sync_resume_artifacts(root, record, run_id)
    append_jsonl(
        task_dir(root, task_no) / "events.ndjson",
        {
            "event": "runtime-output-recorded",
            "at": stamp,
            "run_id": run_id,
            "output_id": entry_id,
            "compression_status": compression_status,
        },
    )
    return {
        "status": "recorded",
        "global_task_no": task_no,
        "run_id": run_id,
        "output_id": entry_id,
        "context_record": str(ledger_path),
        "runtime_output_sync": str(run_sync_path) if run_sync_path is not None else "",
        "artifact_manifest": manifest_path,
        "knowledge_proposal": knowledge_target,
        "taco_cleaning_status": compression_status,
        **synced,
    }


def render_session_renewal_handoff(
    record: dict[str, Any],
    run_id: str,
    *,
    reason: str,
    context_epoch: str,
    observed_count: int,
    wizard_count: int,
    next_step: str,
) -> str:
    task_no = record["global_task_no"]
    roots = record.get("roots", {})
    path_contract = record.get("path_contract", {})
    safety = record.get("safety_boundary", {})
    wizard_state = record.get("wizard_state", {})
    links = record.get("links", {})
    return (
        "# Session Renewal Handoff\n\n"
        "## Identity\n"
        f"- task_no: {task_no}\n"
        f"- task_id: {record.get('task_id', f'task-{task_no}')}\n"
        f"- previous_run_id: {run_id}\n"
        f"- handoff_reason: {reason or 'context-compressed-twice'}\n"
        f"- context_epoch: {context_epoch}\n"
        f"- observed_context_compression_count: {observed_count}\n"
        f"- wizard_compression_count: {wizard_count}\n"
        f"- generated_at: {now_iso()}\n\n"
        "## Current Goal\n\n"
        f"{record.get('identity', {}).get('task_goal', '')}\n\n"
        "## Current State\n"
        "- completed: summarize from latest run; do not claim completed from this handoff\n"
        "- in_progress: session renewal handoff\n"
        f"- pending: {record.get('resume', {}).get('next_recommended_action', '')}\n"
        f"- active_route_id: {wizard_state.get('active_route_id', '')}\n"
        f"- active_route_skills: {', '.join(as_list(wizard_state.get('active_route_skills')))}\n"
        f"- habit_mode: {wizard_state.get('habit_mode', '')}\n"
        f"- supervisor_mode: {wizard_state.get('supervisor_mode', 'not-requested')}\n\n"
        "## Safety Boundary\n"
        f"- implementation_root: {roots.get('implementation_root', '')}\n"
        f"- task_context_root: {roots.get('task_context_root', '')}\n"
        f"- context_root: {roots.get('context_root', '')}\n"
        f"- artifact_root: {roots.get('artifact_root', '')}\n"
        f"- knowledge_root: {roots.get('knowledge_root', '')}\n"
        f"- allowed_paths: {', '.join(as_list(path_contract.get('allowed_paths')))}\n"
        f"- no_touch_paths: {', '.join(as_list(path_contract.get('no_touch_paths')))}\n"
        f"- write_policy: {safety.get('write_policy', 'authorized-roots-only')}\n"
        "- git_policy: no commit or push from session renewal handoff\n\n"
        "## Changed Files / Diff Summary\n\n"
        "只写摘要，不贴完整 diff。新会话恢复后先只读检查 git status 和 diff summary。\n\n"
        "## Evidence Links\n"
        f"- runtime_output_sync: {links.get('latest_runtime_output_sync', '')}\n"
        f"- evidence_manifest: {links.get('evidence_manifest', '')}\n"
        f"- artifact_manifest: {links.get('artifact_root_manifest', '')}\n"
        "- raw_logs: artifact links only; do not paste raw body\n"
        "- screenshots: artifact links only\n"
        "- test_outputs: artifact links or bounded summary only\n\n"
        "## Verification State\n"
        "- last_commands: see latest run summary or runtime output sync\n"
        "- last_results: see latest run summary or runtime output sync\n"
        "- acceptance_matrix_status: must be rechecked after resume\n"
        "- known_failures: see latest run summary\n"
        "- unverified_items: resume gate must recompute\n\n"
        "## Active Process / Worker State\n"
        "- long_running_commands: read-only inventory required after resume\n"
        "- browser: read-only inventory required after resume\n"
        "- tmux: read-only inventory required after resume\n"
        "- broker: read-only broker status check required if supervisor/broker was active\n"
        "- workers: read-only worker state check required if workers were active\n"
        "- lease: paused-for-session-renewal or released by task-context metadata\n\n"
        "## Next Minimum Step\n\n"
        f"{next_step or 'Run Resume Execution Gate, then inspect lease/process/worker state read-only.'}\n\n"
        "## Forbidden Next Steps\n\n"
        "- 这个 handoff 不是 completed / PASS / verified，不能当作完成证据。\n"
        "- Do not execute shell, git, browser, tmux, or writes before Resume Execution Gate.\n"
        "- Do not paste raw evidence into Markdown context.\n\n"
        "## Minimal Resume Command\n\n"
        f"使用 $wuyong-task-wizard {task_no}\n"
    )


def session_renewal_resume_status(record: dict[str, Any], lease_status: str, load_plan: dict[str, Any]) -> dict[str, Any]:
    task_no = str(record.get("global_task_no", ""))
    session_renewal = record.get("session_renewal")
    if not isinstance(session_renewal, dict) or session_renewal.get("status") != "handoff-written":
        return {
            "section_title": "Session Renewal Resume Status",
            "status": "not_detected",
            "task_no": task_no,
            "task_id": record.get("task_id", f"task-{task_no}" if task_no else ""),
            "requires_extra_parameters": False,
            "resume_load_mode": load_plan.get("mode", "minimal"),
            "allowed_next_actions": ["continue-standard-resume-gate"],
            "blocked_actions": [],
        }
    active_runtime_needs_inventory = lease_status not in {"none", "released", "superseded"}
    return {
        "section_title": "Session Renewal Resume Status",
        "status": "blocked" if active_runtime_needs_inventory else "detected",
        "task_no": task_no,
        "task_id": record.get("task_id", f"task-{task_no}"),
        "handoff_path": session_renewal.get("handoff_path", ""),
        "run_handoff_path": session_renewal.get("run_handoff_path", ""),
        "previous_run_id": session_renewal.get("previous_run_id", ""),
        "new_session_resume_command": session_renewal.get("new_session_resume_command", ""),
        "requires_extra_parameters": False,
        "lease_status": lease_status,
        "active_process_inventory_status": "required-readonly" if active_runtime_needs_inventory else "pending-readonly",
        "resume_load_mode": "minimal+handoff",
        "minimal_handoff_load_plan": {
            "loaded_files": load_plan.get("loaded_files", []),
            "deferred_files": load_plan.get("deferred_files", []),
            "raw_evidence_loaded": False,
            "task_kb_full_loaded": False,
            "history_runs_loaded": False,
            "all_skill_docs_loaded": False,
        },
        "raw_evidence_loaded": False,
        "task_kb_full_loaded": False,
        "history_runs_loaded": False,
        "allowed_next_actions": [
            "resume-execution-gate",
            "task-context-status",
            "context-budget-status",
            "context-compression-status",
            "habit-re-entry-gate",
            "active-route-skills-revalidation",
            "lease-status-check",
            "readonly-active-runtime-inventory",
            "read-next-minimum-step-from-handoff",
            "enforce-forbidden-next-steps-from-handoff",
        ],
        "blocked_actions": [
            *SESSION_RENEWAL_BLOCKED_ACTIONS,
            "write-files",
            "claim-completed-pass-verified-from-handoff",
        ],
    }


def session_launch_request_payload(root: Path, record: dict[str, Any], run_id: str, generated_at: str, *, legacy_compatibility: bool = False) -> dict[str, Any]:
    task_no = str(record.get("global_task_no", ""))
    task_id = record.get("task_id", f"task-{task_no}" if task_no else "")
    roots = record.get("roots", {}) if isinstance(record.get("roots"), dict) else {}
    implementation_root = roots.get("implementation_root", "")
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "codex-session-renewal-launch-request",
        "task_no": task_no,
        "yongcodex_task_no": "",
        "aiskill_task_no": task_no if legacy_compatibility else "",
        "authority": "yongcodex" if legacy_compatibility else "legacy-aiskill",
        "task_id": task_id,
        "previous_run_id": run_id,
        "resume_command": f"使用 $wuyong-task-wizard {task_no}",
        "prompt": f"使用 $wuyong-task-wizard {task_no}",
        "cwd": implementation_root,
        "roots": {
            "task_context_root": roots.get("task_context_root") or str(root),
            "context_root": roots.get("context_root", ""),
            "artifact_root": roots.get("artifact_root", ""),
            "knowledge_root": roots.get("knowledge_root", ""),
        },
        "resume_load_mode_expected": "minimal+handoff",
        "safe_to_launch": bool(implementation_root),
        "launch_mode": "external-launcher-only",
        "preferred_launcher": "yongcodex",
        **legacy_compatibility_status(legacy_compatibility),
        "context_store_owner": "yongcodex" if legacy_compatibility else "legacy-aiskill-task-context",
        "process_replacement_owner": "yongcodex" if legacy_compatibility else "legacy-aiskill-task-context",
        "blocked_actions_before_resume_gate": list(SESSION_LAUNCH_BLOCKED_ACTIONS),
        "handoff_is_completion": False,
        "launch_request_is_completion": False,
        "raw_evidence_included": False,
        "full_chat_history_included": False,
        "terminal_transcript_included": False,
        "generated_at": generated_at,
    }


def session_renewal_handoff(
    root: Path,
    task_no: str,
    run_id: str,
    *,
    reason: str,
    context_epoch: str,
    observed_count: int,
    wizard_count: int,
    lease_transition: str,
    next_step: str,
    legacy_compatibility: bool = False,
) -> dict[str, Any]:
    if lease_transition not in SESSION_RENEWAL_LEASE_STATUSES:
        raise TaskContextError(
            "invalid-lease-transition",
            f"lease_transition must be one of: {', '.join(sorted(SESSION_RENEWAL_LEASE_STATUSES))}",
        )
    record = load_record(root, task_no)
    tdir = task_dir(root, task_no)
    if not run_id:
        run_id = str(read_json(tdir / "latest-run.json", {"run_id": ""}).get("run_id", ""))
    if not run_id:
        raise TaskContextError("missing-run-id", "session-renewal requires --run-id or latest-run.json")
    rdir = tdir / "runs" / run_id
    if not rdir.exists():
        raise TaskContextError("missing-run", f"run directory not found for {run_id}")
    stamp = now_iso()
    handoff_path = tdir / "session-renewal-handoff.md"
    run_handoff_path = rdir / "session-renewal-handoff.md"
    handoff = render_session_renewal_handoff(
        record,
        run_id,
        reason=reason,
        context_epoch=context_epoch,
        observed_count=observed_count,
        wizard_count=wizard_count,
        next_step=next_step,
    )
    atomic_write_text(handoff_path, handoff)
    atomic_write_text(run_handoff_path, handoff)

    lease_path = tdir / "lease.json"
    lease = read_json(lease_path, {})
    if lease:
        lease["status"] = lease_transition
        lease["updated_at"] = stamp
        lease["session_renewal"] = True
        atomic_write_json(lease_path, lease)
    update_active_lease_index(root, task_no, None)

    record["session_renewal"] = {
        "status": "handoff-written",
        "reason": reason or "context-compressed-twice",
        "handoff_path": str(handoff_path),
        "run_handoff_path": str(run_handoff_path),
        "previous_run_id": run_id,
        "new_session_resume_command": f"使用 $wuyong-task-wizard {task_no}",
        "lease_transition": lease_transition,
        "observed_context_compression_count": observed_count,
        "wizard_compression_count": wizard_count,
        "context_epoch": context_epoch,
        "generated_at": stamp,
    }
    record["resume"]["latest_run_id"] = run_id
    record["resume"]["last_checkpoint_at"] = stamp
    record["resume"]["next_recommended_action"] = "session-renewal-resume"
    record["resume"]["resume_safety"] = "session-renewal-readonly"
    save_record(root, record)
    launch_request_path = tdir / "session-launch-request.json"
    launch_request = session_launch_request_payload(root, record, run_id, stamp, legacy_compatibility=legacy_compatibility)
    atomic_write_json(launch_request_path, launch_request)
    synced = sync_resume_artifacts(root, record, run_id, lease_status=lease_transition)
    append_jsonl(
        tdir / "events.ndjson",
        {
            "event": "session-renewal-handoff",
            "at": stamp,
            "run_id": run_id,
            "handoff_path": str(handoff_path),
            "session_launch_request_path": str(launch_request_path),
            "lease_transition": lease_transition,
        },
    )
    return {
        "status": "handoff-written",
        "global_task_no": task_no,
        "task_id": record.get("task_id", f"task-{task_no}"),
        "run_id": run_id,
        "handoff_path": str(handoff_path),
        "run_handoff_path": str(run_handoff_path),
        "session_launch_request_path": str(launch_request_path),
        "new_session_resume_command": f"使用 $wuyong-task-wizard {task_no}",
        "lease_transition": lease_transition,
        "resume_load_plan": resume_load_plan(record),
        "handoff_is_completion": False,
        "launch_request_is_completion": False,
        **legacy_compatibility_status(legacy_compatibility),
        "old_session_short_resume_steps": f"/new\n\n使用 $wuyong-task-wizard {task_no}",
        **synced,
    }


def print_footer(root: Path, task_no: str) -> str:
    record = load_record(root, task_no)
    latest = read_json(task_dir(root, task_no) / "latest-run.json", {"run_id": ""})
    lease_status, _lease = current_lease_status(root, task_no)
    return render_footer(record, str(latest.get("run_id", "")), lease_status)


def release_lease(root: Path, task_no: str, run_id: str) -> dict[str, Any]:
    record = load_record(root, task_no)
    lease_path = task_dir(root, task_no) / "lease.json"
    lease = read_json(lease_path)
    if run_id and lease.get("run_id") != run_id:
        raise TaskContextError("lease-conflict", "run_id does not match current lease")
    lease["status"] = "released"
    lease["updated_at"] = now_iso()
    atomic_write_json(lease_path, lease)
    update_active_lease_index(root, task_no, None)
    record["resume"]["resume_safety"] = "safe-to-read"
    save_record(root, record)
    return {"status": "released", "global_task_no": task_no, "run_id": run_id, "lease": str(lease_path)}


def validate(root: Path, task_no: str) -> dict[str, Any]:
    record = load_record(root, task_no)
    tdir = task_dir(root, task_no)
    latest = read_json(tdir / "latest-run.json")
    run_id = latest.get("run_id", "")
    required = {
        "task-record.json": tdir / "task-record.json",
        "resume-card.md": tdir / "resume-card.md",
        "latest-run.json": tdir / "latest-run.json",
        "lease.json": tdir / "lease.json",
        "run-record.json": tdir / "runs" / run_id / "run-record.json",
    }
    missing = [name for name, path in required.items() if not path.exists()]
    return {
        "status": "PASS" if not missing else "FAIL",
        "global_task_no": task_no,
        "task_id": record.get("task_id", ""),
        "missing": missing,
        "loaded_context": loaded_context(record, tdir),
    }


def read_task_index_record(root: Path, task_no: str) -> dict[str, Any]:
    assert_task_no(task_no)
    tdir = task_dir(root, task_no)
    record = read_json(tdir / "task-record.json")
    latest = read_json(tdir / "latest-run.json", {"run_id": ""})
    identity = record.get("identity", {})
    return {
        "global_task_no": task_no,
        "task_id": record.get("task_id", f"task-{task_no}"),
        "status": record.get("status", ""),
        "project_slug": identity.get("project_slug", ""),
        "task_title": identity.get("task_title", ""),
        "task_goal": identity.get("task_goal", ""),
        "created_at": record.get("created_at", ""),
        "updated_at": record.get("updated_at", ""),
        "latest_run_id": latest.get("run_id", ""),
        "resume_command": f"使用 $wuyong-task-wizard {task_no}",
        "task_record": str(tdir / "task-record.json"),
    }


def list_tasks(
    root: Path,
    *,
    status_filter: str,
    project: str,
    limit: int,
    sort_key: str,
) -> dict[str, Any]:
    init_root(root)
    rows: list[dict[str, Any]] = []
    for path in sorted(tasks_dir(root).iterdir()):
        if not path.is_dir() or not re.fullmatch(r"\d{6}", path.name):
            continue
        try:
            row = read_task_index_record(root, path.name)
        except TaskContextError:
            continue
        status = str(row.get("status", ""))
        if status_filter == "managed" and status == "deleted":
            continue
        if status_filter not in {"managed", "all"} and status != status_filter:
            continue
        if project and row.get("project_slug") != project:
            continue
        rows.append(row)

    if sort_key == "task_no":
        rows.sort(key=lambda item: str(item.get("global_task_no", "")), reverse=True)
    else:
        rows.sort(key=lambda item: str(item.get(sort_key, "")), reverse=True)
    if limit > 0:
        rows = rows[:limit]
    return {
        "status": "listed",
        "task_context_root": str(root),
        "status_filter": status_filter,
        "project": project,
        "count": len(rows),
        "tasks": rows,
    }


def render_task_table(data: dict[str, Any]) -> str:
    rows = data.get("tasks", [])
    if not rows:
        return f"TASK_CONTEXT_ROOT: {data.get('task_context_root', '')}\n(no managed tasks)\n"
    headers = ("task_no", "status", "project", "updated_at", "title")
    rendered_rows = [
        {
            "task_no": str(row.get("global_task_no", "")),
            "status": str(row.get("status", "")),
            "project": str(row.get("project_slug", "")),
            "updated_at": str(row.get("updated_at", "")),
            "title": str(row.get("task_title", "")),
        }
        for row in rows
    ]
    widths = {
        header: max(len(header), *(len(row[header]) for row in rendered_rows))
        for header in headers
    }
    lines = [f"TASK_CONTEXT_ROOT: {data.get('task_context_root', '')}"]
    lines.append("  ".join(header.ljust(widths[header]) for header in headers))
    lines.append("  ".join("-" * widths[header] for header in headers))
    for row in rendered_rows:
        lines.append("  ".join(row[header].ljust(widths[header]) for header in headers))
    return "\n".join(lines) + "\n"


def show_task(root: Path, task_no_input: str) -> dict[str, Any]:
    task_no = normalize_management_task_no(task_no_input)
    record = load_record(root, task_no)
    tdir = task_dir(root, task_no)
    latest = read_json(tdir / "latest-run.json", {"run_id": ""})
    lease_status, lease = current_lease_status(root, task_no)
    return {
        "status": "shown",
        "global_task_no": task_no,
        "task_id": record.get("task_id", f"task-{task_no}"),
        "task_status": record.get("status", ""),
        "identity": record.get("identity", {}),
        "roots": record.get("roots", {}),
        "root_sources": record.get("root_sources", {}),
        "root_scopes": record.get("root_scopes", {}),
        "project_runtime_roots": record.get("project_runtime_roots", {}),
        "project_runtime_roots_status": record.get("project_runtime_roots_status", ""),
        "project_runtime_roots_status_detail": record.get("project_runtime_roots_status_detail", {}),
        "effective_config": effective_config(record),
        "latest_run_id": latest.get("run_id", ""),
        "lease_status": lease_status,
        "lease": lease or {},
        "resume_command": f"使用 $wuyong-task-wizard {task_no}",
        "context_links": read_json(tdir / "context-links.json", {}),
        "resume_load_plan": resume_load_plan(record),
        "deletion": record.get("deletion", {}),
    }


def value_with_source(env_name: str, fallback_value: str = "", fallback_source: str = "missing") -> tuple[str, str]:
    env_value = str(os.environ.get(env_name, "")).strip()
    if env_value:
        return env_value, f"env:{env_name}"
    if fallback_value:
        return fallback_value, fallback_source
    return "", "missing"


def count_task_dirs(root: Path) -> int:
    base = tasks_dir(root)
    if not base.exists():
        return 0
    return sum(1 for path in base.iterdir() if path.is_dir() and TASK_NO_RE.match(path.name))


def summarize_root_defaults_candidate(
    task_context_root: Path,
    *,
    source: str,
) -> dict[str, Any]:
    root = task_context_root.expanduser()
    defaults_path = root_defaults_path_for_task_context_root(root)
    defaults = load_root_defaults_at(defaults_path)
    roots = defaults.get("roots", {}) if isinstance(defaults.get("roots"), dict) else {}
    knowledge_root = clean_root_value(roots.get("knowledge_root"))
    managed_count = count_task_dirs(root)
    return {
        "task_context_root": str(root),
        "root_defaults_path": str(defaults_path),
        "root_defaults_status": defaults.get("status", "missing"),
        "knowledge_root": knowledge_root,
        "managed_task_count": managed_count,
        "source": source,
        "usable_for_import": bool(knowledge_root),
        "import_requires_confirmation": True,
    }


def legacy_root_candidates(current_root: Path) -> list[dict[str, Any]]:
    candidates: list[tuple[Path, str]] = []
    seen: set[str] = {str(current_root.expanduser())}
    home = user_home_path()
    home_default = home / ".codex" / DEFAULT_TASK_CONTEXT_DIRNAME
    candidates.append((home_default, "home-default:~/.codex/wuyong-task-context"))

    current_codex_home = codex_home()
    default_codex_home = home / ".codex"
    if current_codex_home != default_codex_home:
        candidates.append((current_codex_home / DEFAULT_TASK_CONTEXT_DIRNAME, "profile-split-candidate:CODEX_HOME/wuyong-task-context"))

    for env_name in ("WUYONG_TASK_CONTEXT_ROOT", "TASK_CONTEXT_ROOT"):
        value = clean_root_value(os.environ.get(env_name))
        if value:
            candidates.append((resolve_configured_root(value), f"env:{env_name}"))

    summarized: list[dict[str, Any]] = []
    for root, source in candidates:
        resolved = root.expanduser()
        key = str(resolved)
        if key in seen:
            continue
        seen.add(key)
        summarized.append(summarize_root_defaults_candidate(resolved, source=source))
    return summarized


def root_defaults_doctor(root: Path, root_resolution: dict[str, str]) -> dict[str, Any]:
    current_defaults = load_root_defaults(root)
    current_roots = current_defaults.get("roots", {}) if isinstance(current_defaults.get("roots"), dict) else {}
    env_knowledge_root = env_root("KNOWLEDGE_ROOT")
    default_knowledge_root = clean_root_value(current_roots.get("knowledge_root"))
    if env_knowledge_root:
        current_knowledge_root = env_knowledge_root
        knowledge_root_source = "env:KNOWLEDGE_ROOT"
    elif default_knowledge_root:
        current_knowledge_root = default_knowledge_root
        knowledge_root_source = "global-root-defaults"
    else:
        current_knowledge_root = ""
        knowledge_root_source = "missing"

    candidates = legacy_root_candidates(root)
    profile_split_detected = (
        not current_knowledge_root
        and any(candidate.get("usable_for_import") or candidate.get("managed_task_count", 0) for candidate in candidates)
    )
    if current_knowledge_root:
        status = "ok"
        recommendation = "当前 profile 已有 KNOWLEDGE_ROOT；保持 proposal-first，不直接写 verified knowledge。"
    elif profile_split_detected:
        status = "profile-split-detected"
        recommendation = (
            "当前共享 task context root 下 root-defaults 缺失或没有 knowledge_root；已发现旧 CODEX_HOME task context/root-defaults 候选。"
            "如确认要复用旧 KNOWLEDGE_ROOT，请显式运行 root-defaults import --from-root <old_task_context_root> --keys knowledge_root --confirmed。"
        )
    else:
        status = "missing"
        recommendation = (
            "当前共享 task context root 没有可用 KNOWLEDGE_ROOT。请先设置 KNOWLEDGE_ROOT、运行 set-root-defaults，"
            "或确认从旧 task context root 导入 knowledge_root。"
        )

    return {
        "status": status,
        "current_codex_home": str(codex_home()),
        "current_task_context_root": str(root),
        "current_root_defaults_path": str(root_defaults_path(root)),
        "current_root_defaults_status": current_defaults.get("status", "missing"),
        "current_knowledge_root": current_knowledge_root,
        "knowledge_root_source": knowledge_root_source,
        "env_knowledge_root": env_knowledge_root,
        "legacy_candidates": candidates,
        "profile_split_detected": profile_split_detected,
        "managed_task_count_current": count_task_dirs(root),
        "safe_actions": [
            "root-defaults doctor --format json",
            "root-defaults import --from-root <old_task_context_root> --keys knowledge_root --confirmed --format json",
            "set-root-defaults --knowledge-root <path>",
            "resolve-runtime-roots --implementation-root <path> --no-ensure-project-roots --format json",
        ],
        "blocked_actions": [
            "auto_import_legacy_root_defaults",
            "auto_migrate_legacy_context_root",
            "auto_migrate_legacy_artifact_root",
            "write_verified_knowledge_without_confirmation",
            "claim_knowledge_synced_when_knowledge_root_missing",
        ],
        "recommendation": recommendation,
        "task_context_root_resolution": root_resolution,
    }


def normalize_import_keys(values: list[str] | None) -> list[str]:
    if not values:
        return ["knowledge_root"]
    keys: list[str] = []
    for value in values:
        for item in str(value).split(","):
            key = item.strip()
            if key:
                keys.append(key)
    return keys


def import_root_defaults_from_legacy(args: argparse.Namespace, current_root: Path) -> dict[str, Any]:
    requested_keys = normalize_import_keys(getattr(args, "keys", None))
    unsupported_keys = [key for key in requested_keys if key != "knowledge_root"]
    if unsupported_keys:
        return {
            "status": "blocked",
            "blocked_reason": "only knowledge_root can be imported; legacy context_root/artifact_root remain display-only",
            "requested_keys": requested_keys,
            "unsupported_keys": unsupported_keys,
            "imported_keys": [],
            "skipped_keys": sorted(set(unsupported_keys + list(PROJECT_ROOT_DEFAULT_KEYS))),
            "current_root_defaults_path": str(root_defaults_path(current_root)),
        }
    if not getattr(args, "confirmed", False):
        return {
            "status": "blocked",
            "blocked_reason": "needs_user_confirmation",
            "requested_keys": requested_keys,
            "imported_keys": [],
            "skipped_keys": list(PROJECT_ROOT_DEFAULT_KEYS),
            "current_root_defaults_path": str(root_defaults_path(current_root)),
            "confirmation_required": True,
        }
    from_root = clean_root_value(getattr(args, "from_root", ""))
    if not from_root:
        return {
            "status": "blocked",
            "blocked_reason": "--from-root is required",
            "requested_keys": requested_keys,
            "imported_keys": [],
            "skipped_keys": list(PROJECT_ROOT_DEFAULT_KEYS),
            "current_root_defaults_path": str(root_defaults_path(current_root)),
        }
    source_root = resolve_configured_root(from_root)
    source_defaults = load_root_defaults_at(root_defaults_path_for_task_context_root(source_root))
    source_roots = source_defaults.get("roots", {}) if isinstance(source_defaults.get("roots"), dict) else {}
    source_legacy = source_defaults.get("legacy_roots", {}) if isinstance(source_defaults.get("legacy_roots"), dict) else {}
    knowledge_root = clean_root_value(source_roots.get("knowledge_root"))
    skipped_keys = [
        key
        for key in PROJECT_ROOT_DEFAULT_KEYS
        if clean_root_value(source_roots.get(key)) or clean_root_value(source_legacy.get(key))
    ]
    if not knowledge_root:
        return {
            "status": "blocked",
            "blocked_reason": "source root-defaults has no knowledge_root",
            "source_task_context_root": str(source_root),
            "source_root_defaults_path": str(root_defaults_path_for_task_context_root(source_root)),
            "source_root_defaults_status": source_defaults.get("status", "missing"),
            "requested_keys": requested_keys,
            "imported_keys": [],
            "skipped_keys": sorted(set(skipped_keys)),
            "current_root_defaults_path": str(root_defaults_path(current_root)),
        }
    persisted = persist_root_defaults({"knowledge_root": knowledge_root}, task_context_root=current_root)
    return {
        "status": "imported",
        "source_task_context_root": str(source_root),
        "source_root_defaults_path": str(root_defaults_path_for_task_context_root(source_root)),
        "source_root_defaults_status": source_defaults.get("status", "missing"),
        "imported_keys": ["knowledge_root"],
        "skipped_keys": sorted(set(skipped_keys + list(PROJECT_ROOT_DEFAULT_KEYS))),
        "current_root_defaults_path": persisted.get("config_path", str(root_defaults_path(current_root))),
        "knowledge_root": knowledge_root,
        "creates_knowledge_root_directory": False,
        "verified_knowledge_write_allowed": False,
        "proposal_first": True,
    }


def show_runtime_roots(root: Path, root_resolution: dict[str, str]) -> dict[str, Any]:
    defaults = load_root_defaults(root)
    cwd = os.getcwd()
    implementation_root, implementation_source = value_with_source(
        "IMPLEMENTATION_ROOT",
        cwd,
        "current_working_directory",
    )
    resolved = resolve_runtime_roots({"roots": {"implementation_root": implementation_root}}, root)
    resolved["roots"]["task_context_root"] = str(root)
    resolved["root_sources"]["task_context_root"] = str(root_resolution.get("source", ""))
    resolved["root_sources"]["implementation_root"] = implementation_source
    roots = {
        "task_context_root": str(root),
        "implementation_root": resolved["roots"].get("implementation_root", ""),
        "context_root": resolved["roots"].get("context_root", ""),
        "artifact_root": resolved["roots"].get("artifact_root", ""),
        "knowledge_root": resolved["roots"].get("knowledge_root", ""),
    }
    root_sources = resolved["root_sources"]
    root_exists = {
        key: bool_path(str(value))
        for key, value in roots.items()
        if key in {"task_context_root", "implementation_root", "context_root", "artifact_root", "knowledge_root"}
    }
    return {
        "status": "shown",
        "scope": "runtime_roots",
        "roots": roots,
        "root_sources": root_sources,
        "root_scopes": resolved.get("root_scopes", {}),
        "root_defaults": resolved.get("root_defaults", {}),
        "project_runtime_roots": resolved.get("project_runtime_roots", {}),
        "ignored_context_artifact_overrides": resolved.get("ignored_context_artifact_overrides", {}),
        "ignored_legacy_global_roots": resolved.get("ignored_legacy_global_roots", {}),
        "task_context_root_resolution": root_resolution,
        "global_root_defaults": defaults,
        "environment_variables": {
            "CODEX_HOME": os.environ.get("CODEX_HOME", ""),
            "TASK_CONTEXT_ROOT": os.environ.get("TASK_CONTEXT_ROOT", ""),
            "WUYONG_TASK_CONTEXT_ROOT": os.environ.get("WUYONG_TASK_CONTEXT_ROOT", ""),
            "IMPLEMENTATION_ROOT": os.environ.get("IMPLEMENTATION_ROOT", ""),
            "CONTEXT_ROOT": os.environ.get("CONTEXT_ROOT", ""),
            "ARTIFACT_ROOT": os.environ.get("ARTIFACT_ROOT", ""),
            "KNOWLEDGE_ROOT": os.environ.get("KNOWLEDGE_ROOT", ""),
        },
        "paths": {
            "current_working_directory": cwd,
            "registry_dir": str(registry_dir(root)),
            "tasks_dir": str(tasks_dir(root)),
            "root_defaults_config": str(root_defaults_path(root)),
        },
        "exists": {
            "task_context_root": root.exists(),
            "registry_dir": registry_dir(root).exists(),
            "tasks_dir": tasks_dir(root).exists(),
            "root_defaults_config": root_defaults_path(root).exists(),
            "implementation_root": root_exists.get("implementation_root", False),
            "context_root": root_exists.get("context_root", False),
            "artifact_root": root_exists.get("artifact_root", False),
            "knowledge_root": root_exists.get("knowledge_root", False),
        },
        "root_exists": root_exists,
        "managed_task_count": count_task_dirs(root),
        "legacy_task_context_roots": legacy_root_candidates(root),
        "legacy_task_context_root_detected": any(candidate.get("managed_task_count", 0) for candidate in legacy_root_candidates(root)),
        "legacy_root_defaults_detected": any(candidate.get("root_defaults_status") == "loaded" for candidate in legacy_root_candidates(root)),
        "migration_command": (
            f"python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py import-root --from <old-root> --to {root} "
            "--pause-active --dry-run"
        ),
        "task_show_usage": "使用 $wuyong-task-context show <task_no>",
    }


def merge_cli_runtime_root_args(contract: dict[str, Any], args: argparse.Namespace) -> tuple[dict[str, Any], set[str]]:
    updated = dict(contract)
    roots = dict(updated.get("roots", {})) if isinstance(updated.get("roots"), dict) else {}
    explicit_argument_keys: set[str] = set()
    for attr, key in (
        ("implementation_root", "implementation_root"),
        ("context_root", "context_root"),
        ("artifact_root", "artifact_root"),
        ("knowledge_root", "knowledge_root"),
    ):
        value = clean_root_value(getattr(args, attr, ""))
        if value:
            roots[key] = value
            explicit_argument_keys.add(key)
    updated["roots"] = roots
    return updated, explicit_argument_keys


def readonly_project_runtime_roots_status() -> dict[str, Any]:
    return {
        "status": "not_needed",
        "project_runtime_roots_status": "not_needed",
        "created_roots": [],
        "created_files": [],
        "existing_files": [],
        "root_statuses": {},
        "blocked_reasons": [],
        "blocked_reason": "",
    }


def runtime_roots_status_from_resolution(
    resolved: dict[str, Any],
    *,
    ensure_project_roots: bool,
) -> dict[str, Any]:
    roots = resolved.get("roots", {}) if isinstance(resolved.get("roots"), dict) else {}
    sources = resolved.get("root_sources", {}) if isinstance(resolved.get("root_sources"), dict) else {}
    if not clean_root_value(roots.get("implementation_root")):
        return blocked_project_runtime_roots_status("implementation_root missing; project runtime roots cannot be resolved")
    if not ensure_project_roots:
        return readonly_project_runtime_roots_status()
    project_default_needed = any(
        sources.get(key, "").startswith("project-default:")
        for key in PROJECT_ROOT_DEFAULT_KEYS
    )
    if not project_default_needed:
        return readonly_project_runtime_roots_status()
    return ensure_project_runtime_roots(resolved)


def normalized_root_source(source: str) -> str:
    if source.startswith("explicit:"):
        return "explicit"
    if source.startswith("env:KNOWLEDGE_ROOT"):
        return "env"
    if source == "global-root-defaults":
        return "global-root-defaults"
    if source.startswith("env:"):
        return "env"
    return "missing"


def runtime_root_proposal_status(
    resolved: dict[str, Any],
    runtime_status: dict[str, Any],
    *,
    ensure_project_roots: bool,
) -> dict[str, Any]:
    roots = resolved.get("roots", {}) if isinstance(resolved.get("roots"), dict) else {}
    sources = resolved.get("root_sources", {}) if isinstance(resolved.get("root_sources"), dict) else {}
    context_root = clean_root_value(roots.get("context_root"))
    knowledge_root = clean_root_value(roots.get("knowledge_root"))
    context_exists = bool_path(context_root)
    project_runtime_status = clean_root_value(
        runtime_status.get("project_runtime_roots_status") or runtime_status.get("status")
    )
    context_ready_after_ensure = ensure_project_roots and project_runtime_status in {"ready", "not_needed"}
    context_proposal_possible = bool(context_root) and (context_exists or context_ready_after_ensure)
    if context_proposal_possible:
        context_blocked_reason = ""
        context_status = "ready"
    elif not context_root:
        context_blocked_reason = "CONTEXT_ROOT missing"
        context_status = "missing"
    elif not ensure_project_roots and not context_exists:
        context_blocked_reason = "CONTEXT_ROOT missing and --no-ensure-project-roots was used"
        context_status = "missing"
    else:
        context_blocked_reason = clean_root_value(runtime_status.get("blocked_reason")) or "CONTEXT_ROOT not ready"
        context_status = "blocked"

    knowledge_root_status = "configured" if knowledge_root else "missing"
    knowledge_root_source = normalized_root_source(clean_root_value(sources.get("knowledge_root")))
    knowledge_proposal_possible = bool(knowledge_root)
    knowledge_blocked_reason = "" if knowledge_root else "KNOWLEDGE_ROOT missing in shared task context root defaults"

    return {
        "knowledge_root_status": knowledge_root_status,
        "knowledge_root_source": knowledge_root_source,
        "knowledge_proposal_possible": knowledge_proposal_possible,
        "knowledge_proposal_blocked_reason": knowledge_blocked_reason,
        "verified_knowledge_write_allowed": False,
        "context_root_status": context_status,
        "context_proposal_possible": context_proposal_possible,
        "context_proposal_blocked_reason": context_blocked_reason,
    }


def resolve_runtime_roots_command(root: Path, root_resolution: dict[str, str], args: argparse.Namespace) -> dict[str, Any]:
    contract: dict[str, Any] = {}
    if args.contract:
        contract = load_contract(Path(args.contract))
    contract, explicit_argument_keys = merge_cli_runtime_root_args(contract, args)
    resolved = resolve_runtime_roots(contract, root)
    resolved["roots"]["task_context_root"] = str(root)
    resolved["root_sources"]["task_context_root"] = str(root_resolution.get("source", ""))
    for key in explicit_argument_keys:
        if resolved["root_sources"].get(key) == "explicit:contract":
            resolved["root_sources"][key] = "explicit:argument"

    runtime_status = runtime_roots_status_from_resolution(
        resolved,
        ensure_project_roots=bool(args.ensure_project_roots),
    )
    proposal_status = runtime_root_proposal_status(
        resolved,
        runtime_status,
        ensure_project_roots=bool(args.ensure_project_roots),
    )
    root_defaults = resolved.get("root_defaults", {}) if isinstance(resolved.get("root_defaults"), dict) else {}
    status = runtime_status.get("status", "ready")
    if status == "not_needed":
        status = "ready"
    return {
        "status": status,
        "roots": resolved.get("roots", {}),
        "root_sources": resolved.get("root_sources", {}),
        "root_scopes": resolved.get("root_scopes", {}),
        "project_runtime_roots": resolved.get("project_runtime_roots", {}),
        "ignored_context_artifact_overrides": resolved.get("ignored_context_artifact_overrides", {}),
        "project_runtime_roots_status": runtime_status.get("project_runtime_roots_status", runtime_status.get("status", "")),
        "created_roots": runtime_status.get("created_roots", []),
        "created_files": runtime_status.get("created_files", []),
        "existing_files": runtime_status.get("existing_files", []),
        "blocked_reason": runtime_status.get("blocked_reason", ""),
        "blocked_reasons": runtime_status.get("blocked_reasons", []),
        "root_statuses": runtime_status.get("root_statuses", {}),
        **proposal_status,
        "default_scope_policy": root_scope_policy(),
        "root_defaults": root_defaults,
        "legacy_global_context_root": root_defaults.get("legacy_global_context_root", ""),
        "legacy_global_artifact_root": root_defaults.get("legacy_global_artifact_root", ""),
        "legacy_global_context_artifact_policy": root_defaults.get(
            "legacy_global_context_artifact_policy",
            "ignored-for-new-tasks",
        ),
        "task_context_root_resolution": root_resolution,
        "ensure_project_roots": bool(args.ensure_project_roots),
        "helper_semantics": {
            "allocates_task_number": False,
            "show_is_readonly": True,
            "creates_project_roots_only_with_ensure_project_roots": True,
            "creates_project_knowledge_root": False,
        },
    }


def normalize_project_slug(value: str | None, implementation_root: str | Path | None = None) -> str:
    if clean_root_value(value):
        return normalize_slug(value)
    if implementation_root:
        name = Path(str(implementation_root)).expanduser().name
        if name:
            return normalize_slug(name)
    return normalize_slug("")


def markdown_stub(title: str, body: str = "") -> str:
    return f"# {title}\n\n{body.strip() + chr(10) if body.strip() else ''}"


def wizard_context_registry_text(name: str) -> str:
    titles = {
        "open_tasks.md": "Open Tasks",
        "closed_tasks.md": "Closed Tasks",
        "projects.md": "Projects",
        "root-layout.md": "Root Layout",
    }
    return markdown_stub(titles.get(name, name.removesuffix(".md").replace("-", " ").title()))


def wizard_context_template_text(name: str) -> str:
    titles = {
        "README.md": "Templates",
        "task-card.template.md": "Task Card Template",
        "handoff.template.md": "Handoff Template",
        "run-summary.template.md": "Run Summary Template",
        "decision.template.md": "Decision Template",
        "closeout.template.md": "Closeout Template",
        "evidence-manifest.template.md": "Evidence Manifest Template",
        "artifact-links.template.md": "Artifact Links Template",
        "path-contract.template.md": "Path Contract Template",
        "runtime-output-sync.template.md": "Runtime Output Sync Template",
        "root-layout-decision.template.md": "Root Layout Decision Template",
        "runtime-output-ledger.template.md": "Runtime Output Ledger Template",
    }
    if name == "evidence-manifest.template.md":
        return markdown_stub(
            titles[name],
            "Record only artifact path, hash, command/source, conclusion, and redaction status. "
            "Raw evidence stays in ARTIFACT_ROOT.",
        )
    if name == "artifact-links.template.md":
        return markdown_stub(titles[name], "Link to ARTIFACT_ROOT metadata without copying raw payloads.")
    if name == "runtime-output-sync.template.md":
        return markdown_stub(titles[name], "Append TACO-cleaned Markdown summaries for one run only.")
    if name == "runtime-output-ledger.template.md":
        return markdown_stub(titles[name], "Append task-level cleaned output records and artifact links.")
    return markdown_stub(titles.get(name, name.removesuffix(".md").replace("-", " ").title()))


def artifact_manifest_template_json() -> str:
    return json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "project_slug": "<project_slug>",
            "task_id": "<task_id>",
            "run_id": "<run_id>",
            "artifacts": [],
            "raw_evidence_policy": "artifact-root-only",
            "secret_policy": "no-secret-token-cookie-password-private-key",
        },
        ensure_ascii=False,
        indent=2,
    ) + "\n"


def empty_artifact_manifest(project_slug: str, task_id: str, run_id: str) -> str:
    return json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "project_slug": project_slug,
            "task_id": task_id,
            "run_id": run_id,
            "artifacts": [],
            "raw_evidence_policy": "artifact-root-only",
            "secret_policy": "no-secret-token-cookie-password-private-key",
            "created_by": "wuyong-task-context init-project-runtime-roots",
            "runtime_status": {
                "wizard_activation_status": "initialized",
                "source": "init-project-runtime-roots",
            },
        },
        ensure_ascii=False,
        indent=2,
    ) + "\n"


def context_task_file_text(name: str) -> str:
    texts = {
        "00-task-card.md": markdown_stub("Task Card"),
        "01-handoff.md": markdown_stub("Handoff"),
        "02-run-summary.md": markdown_stub("Run Summary"),
        "04-closeout.md": markdown_stub("Closeout"),
        "runtime-output-ledger.md": (
            "# Runtime Output Ledger\n\n"
            "Append TACO-cleaned Markdown output records here. Raw payloads stay in ARTIFACT_ROOT.\n"
        ),
        "path-contract.md": markdown_stub("Path Contract"),
        "evidence-manifest.md": (
            "# Evidence Manifest\n\n"
            "Record artifact path, hash, command/source, conclusion, and redaction status only. "
            "Do not copy raw payloads here.\n"
        ),
        "artifact-links.md": markdown_stub("Artifact Links"),
        "knowledge-update-proposal.md": (
            "# Knowledge Update Proposal\n\n"
            "- status: proposal-only\n"
            "- verified_write_requires_numbered_confirmation: true\n"
        ),
        "docs-sync-proposal.md": markdown_stub("Docs Sync Proposal"),
        "closeout-sync-report.md": markdown_stub("Closeout Sync Report"),
    }
    return texts.get(name, markdown_stub(name.removesuffix(".md").replace("-", " ").title()))


def context_run_file_text(name: str) -> str:
    texts = {
        "run-summary.md": markdown_stub("Run Summary"),
        "commands.md": markdown_stub("Commands"),
        "blockers.md": markdown_stub("Blockers"),
        "verification.md": markdown_stub("Verification", "- status: pending\n"),
        "resume-packet.md": markdown_stub("Resume Packet"),
        "runtime-output-sync.md": (
            "# Runtime Output Sync\n\n"
            "Append TACO-cleaned run output records here. Raw payloads stay in ARTIFACT_ROOT.\n"
        ),
    }
    return texts.get(name, markdown_stub(name.removesuffix(".md").replace("-", " ").title()))


def context_root_layout_plan(
    context_root: Path,
    project_slug: str,
    task_id: str = "",
    run_id: str = "",
) -> tuple[list[Path], list[tuple[Path, str]]]:
    registry = context_root / "registry"
    templates = context_root / "templates"
    task_templates = templates / "task"
    wizard_templates = templates / "wizard"
    indexes = context_root / "indexes"
    archived = context_root / "archived"
    legacy = context_root / "legacy"
    project = context_root / project_slug
    project_kb = project / "project-kb"
    project_tasks = project / "tasks"
    dirs = [
        context_root,
        registry,
        templates,
        task_templates,
        wizard_templates,
        indexes,
        archived,
        legacy,
        project,
        project_kb,
        project_tasks,
    ]
    files: list[tuple[Path, str]] = [
        (context_root / "README.md", project_context_readme()),
        (context_root / "AGENTS.md", project_context_agents()),
        *[(registry / name, wizard_context_registry_text(name)) for name in (
            "open_tasks.md",
            "closed_tasks.md",
            "projects.md",
            "root-layout.md",
        )],
        (templates / "README.md", wizard_context_template_text("README.md")),
        *[(task_templates / name, wizard_context_template_text(name)) for name in (
            "README.md",
            "task-card.template.md",
            "handoff.template.md",
            "run-summary.template.md",
            "decision.template.md",
            "closeout.template.md",
            "evidence-manifest.template.md",
            "artifact-links.template.md",
            "path-contract.template.md",
            "runtime-output-sync.template.md",
        )],
        *[(wizard_templates / name, wizard_context_template_text(name)) for name in (
            "README.md",
            "root-layout-decision.template.md",
            "runtime-output-ledger.template.md",
        )],
        *[(indexes / name, markdown_stub(name.removesuffix(".md").replace("-", " ").title())) for name in (
            "task-index.md",
            "artifact-index.md",
            "evidence-index.md",
            "knowledge-proposal-index.md",
        )],
        (archived / "README.md", markdown_stub("Archived Context")),
        (legacy / "legacy-index.md", markdown_stub("Legacy Index")),
        (project / "README.md", markdown_stub(f"Project Context: {project_slug}")),
        (project / "project-index.md", markdown_stub("Project Index")),
        (project_kb / "README.md", markdown_stub("Project KB", "Project-level notes only; task process notes stay in tasks/<task_id>/task-kb/.")),
        (project_tasks / "README.md", markdown_stub("Tasks")),
    ]
    if task_id:
        ctask = project_tasks / task_id
        task_kb = ctask / "task-kb"
        runs = ctask / "runs"
        dirs.extend([ctask, task_kb, runs])
        files.extend((ctask / name, context_task_file_text(name)) for name in (
            "00-task-card.md",
            "01-handoff.md",
            "02-run-summary.md",
            "04-closeout.md",
            "runtime-output-ledger.md",
            "path-contract.md",
            "evidence-manifest.md",
            "artifact-links.md",
            "knowledge-update-proposal.md",
            "docs-sync-proposal.md",
            "closeout-sync-report.md",
        ))
        files.extend((task_kb / name, markdown_stub(name.removesuffix(".md").replace("-", " ").title())) for name in TASK_KB_FILES)
        files.append((runs / "README.md", markdown_stub("Runs")))
        if run_id:
            run_dir = runs / run_id
            dirs.append(run_dir)
            files.extend((run_dir / name, context_run_file_text(name)) for name in (
                "run-summary.md",
                "commands.md",
                "blockers.md",
                "verification.md",
                "resume-packet.md",
                "runtime-output-sync.md",
            ))
    return dirs, files


def artifact_root_layout_plan(
    artifact_root: Path,
    project_slug: str,
    task_id: str = "",
    run_id: str = "",
    *,
    include_run_manifest: bool = True,
) -> tuple[list[Path], list[tuple[Path, str]]]:
    registry = artifact_root / "registry"
    templates = artifact_root / "templates"
    project = artifact_root / project_slug
    dirs = [artifact_root, registry, templates, project]
    files: list[tuple[Path, str]] = [
        (artifact_root / "README.md", project_artifact_readme()),
        (artifact_root / "AGENTS.md", project_artifact_agents()),
        (registry / "projects.md", markdown_stub("Projects")),
        (registry / "artifact-index.md", markdown_stub("Artifact Index")),
        (registry / "root-layout.md", markdown_stub("Root Layout")),
        (templates / "artifact-manifest.template.json", artifact_manifest_template_json()),
        (templates / "run-readme.template.md", markdown_stub("Run Artifact README")),
        (project / "README.md", markdown_stub(f"Project Artifacts: {project_slug}")),
    ]
    if task_id:
        task_dir_path = project / task_id
        dirs.append(task_dir_path)
        files.append((task_dir_path / "README.md", markdown_stub(f"Artifacts for {task_id}")))
        if run_id:
            run_dir = task_dir_path / run_id
            dirs.extend(
                [
                    run_dir,
                    run_dir / "logs",
                    run_dir / "screenshots",
                    run_dir / "traces",
                    run_dir / "result-json",
                    run_dir / "raw-output",
                    run_dir / "videos",
                    run_dir / "generated",
                ]
            )
            files.extend(
                [
                    (run_dir / "README.md", markdown_stub(f"Artifacts for {run_id}")),
                ]
            )
            if include_run_manifest:
                files.append((run_dir / "artifact-manifest.json", empty_artifact_manifest(project_slug, task_id, run_id)))
    return dirs, files


def wizard_activation_status_block(
    *,
    project_slug: str,
    task_id: str,
    run_id: str,
    source: str,
    stamp: str,
) -> str:
    return (
        f"\n## Wizard Activation {stamp}\n\n"
        "- wizard_activation_status: initialized\n"
        f"- source: {source}\n"
        f"- project_slug: {project_slug or 'default-project'}\n"
        f"- task_id: {task_id or 'not_allocated'}\n"
        f"- run_id: {run_id or 'not_allocated'}\n"
        "- context_root_write: ready\n"
        "- artifact_root_write: ready\n"
        "- raw_evidence_policy: artifact-root-only\n"
        "- publish_package_default: exclude codex_context/ and codex_artifact/\n"
    )


def write_wizard_activation_status(
    roots: dict[str, Any],
    project_slug: str,
    task_id: str = "",
    run_id: str = "",
    *,
    source: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    context_root_value = clean_root_value(roots.get("context_root"))
    artifact_root_value = clean_root_value(roots.get("artifact_root"))
    if not context_root_value or not artifact_root_value:
        missing = []
        if not context_root_value:
            missing.append("context_root missing")
        if not artifact_root_value:
            missing.append("artifact_root missing")
        return {
            "status": "blocked",
            "blocked_reasons": missing,
            "blocked_reason": "; ".join(missing),
            "written_files": [],
            "planned_files": [],
        }

    project = normalize_project_slug(project_slug)
    context_root = Path(context_root_value).expanduser()
    artifact_root = Path(artifact_root_value).expanduser()
    stamp = now_iso()
    block = wizard_activation_status_block(
        project_slug=project,
        task_id=task_id,
        run_id=run_id,
        source=source,
        stamp=stamp,
    )
    planned_files = [str(context_root / project / "wizard-status.md")]
    if task_id:
        planned_files.append(str(context_root / project / "tasks" / task_id / "runtime-output-ledger.md"))
    if task_id and run_id:
        planned_files.append(str(context_root / project / "tasks" / task_id / "runs" / run_id / "runtime-output-sync.md"))
        planned_files.append(str(artifact_root / project / task_id / run_id / "artifact-manifest.json"))
    if dry_run:
        return {
            "status": "dry-run",
            "blocked_reasons": [],
            "blocked_reason": "",
            "written_files": [],
            "planned_files": planned_files,
        }

    written_files: list[str] = []
    blocked_reasons: list[str] = []
    try:
        project_status = context_root / project / "wizard-status.md"
        append_text(project_status, block)
        written_files.append(str(project_status))
        if task_id:
            ledger = context_root / project / "tasks" / task_id / "runtime-output-ledger.md"
            append_text(ledger, block)
            written_files.append(str(ledger))
        if task_id and run_id:
            run_sync = context_root / project / "tasks" / task_id / "runs" / run_id / "runtime-output-sync.md"
            append_text(run_sync, block)
            written_files.append(str(run_sync))
            manifest_path = artifact_root / project / task_id / run_id / "artifact-manifest.json"
            manifest = read_json(
                manifest_path,
                {
                    "schema_version": SCHEMA_VERSION,
                    "project_slug": project,
                    "task_id": task_id,
                    "run_id": run_id,
                    "artifacts": [],
                    "raw_evidence_policy": "artifact-root-only",
                    "secret_policy": "no-secret-token-cookie-password-private-key",
                },
            )
            manifest["runtime_status"] = {
                "wizard_activation_status": "initialized",
                "source": source,
                "updated_at": stamp,
                "context_status_record": str(run_sync),
                "publish_package_default": "exclude codex_context/ and codex_artifact/",
            }
            atomic_write_json(manifest_path, manifest)
            written_files.append(str(manifest_path))
    except OSError as exc:
        blocked_reasons.append(str(exc))

    status = "blocked" if blocked_reasons and not written_files else ("partial" if blocked_reasons else "ready")
    return {
        "status": status,
        "blocked_reasons": blocked_reasons,
        "blocked_reason": "; ".join(blocked_reasons),
        "written_files": written_files,
        "planned_files": planned_files,
    }


def apply_layout_plan(
    dirs: list[Path],
    files: list[tuple[Path, str]],
    *,
    dry_run: bool,
) -> dict[str, Any]:
    created_dirs: list[str] = []
    created_files: list[str] = []
    existing_dirs: list[str] = []
    existing_files: list[str] = []
    planned_dirs = [str(path) for path in dirs]
    planned_files = [str(path) for path, _text in files]
    blocked_reasons: list[str] = []
    if dry_run:
        return {
            "status": "dry-run",
            "created_dirs": created_dirs,
            "created_files": created_files,
            "existing_dirs": existing_dirs,
            "existing_files": existing_files,
            "planned_dirs": planned_dirs,
            "planned_files": planned_files,
            "blocked_reasons": blocked_reasons,
        }
    for path in dirs:
        try:
            if path.exists():
                existing_dirs.append(str(path))
            else:
                path.mkdir(parents=True, exist_ok=True)
                created_dirs.append(str(path))
        except OSError as exc:
            blocked_reasons.append(f"dir: {path}: {exc}")
    for path, text in files:
        try:
            if path.exists():
                existing_files.append(str(path))
            else:
                atomic_write_text(path, text)
                created_files.append(str(path))
        except OSError as exc:
            blocked_reasons.append(f"file: {path}: {exc}")
    status = "partial" if blocked_reasons else "ready"
    return {
        "status": status,
        "created_dirs": created_dirs,
        "created_files": created_files,
        "existing_dirs": existing_dirs,
        "existing_files": existing_files,
        "planned_dirs": planned_dirs,
        "planned_files": planned_files,
        "blocked_reasons": blocked_reasons,
    }


def merge_unique(*values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for items in values:
        for item in items:
            if item not in seen:
                seen.add(item)
                result.append(item)
    return result


def combine_layout_results(context_result: dict[str, Any], artifact_result: dict[str, Any]) -> dict[str, Any]:
    created_dirs = merge_unique(context_result.get("created_dirs", []), artifact_result.get("created_dirs", []))
    created_files = merge_unique(context_result.get("created_files", []), artifact_result.get("created_files", []))
    existing_dirs = [
        item
        for item in merge_unique(context_result.get("existing_dirs", []), artifact_result.get("existing_dirs", []))
        if item not in set(created_dirs)
    ]
    existing_files = [
        item
        for item in merge_unique(context_result.get("existing_files", []), artifact_result.get("existing_files", []))
        if item not in set(created_files)
    ]
    blocked_reasons = merge_unique(context_result.get("blocked_reasons", []), artifact_result.get("blocked_reasons", []))
    return {
        "created_dirs": created_dirs,
        "created_files": created_files,
        "existing_dirs": existing_dirs,
        "existing_files": existing_files,
        "planned_dirs": merge_unique(context_result.get("planned_dirs", []), artifact_result.get("planned_dirs", [])),
        "planned_files": merge_unique(context_result.get("planned_files", []), artifact_result.get("planned_files", [])),
        "blocked_reasons": blocked_reasons,
    }


def wizard_project_runtime_layout(
    roots: dict[str, Any],
    project_slug: str,
    task_id: str = "",
    run_id: str = "",
    *,
    dry_run: bool = False,
    include_run_artifact_manifest: bool = True,
) -> dict[str, Any]:
    context_root_value = clean_root_value(roots.get("context_root"))
    artifact_root_value = clean_root_value(roots.get("artifact_root"))
    if not context_root_value:
        context_result = {
            "status": "blocked",
            "created_dirs": [],
            "created_files": [],
            "existing_dirs": [],
            "existing_files": [],
            "planned_dirs": [],
            "planned_files": [],
            "blocked_reasons": ["context_root missing"],
        }
    else:
        context_dirs, context_files = context_root_layout_plan(
            Path(context_root_value).expanduser(),
            project_slug,
            task_id,
            run_id,
        )
        context_result = apply_layout_plan(context_dirs, context_files, dry_run=dry_run)
    if not artifact_root_value:
        artifact_result = {
            "status": "blocked",
            "created_dirs": [],
            "created_files": [],
            "existing_dirs": [],
            "existing_files": [],
            "planned_dirs": [],
            "planned_files": [],
            "blocked_reasons": ["artifact_root missing"],
        }
    else:
        artifact_dirs, artifact_files = artifact_root_layout_plan(
            Path(artifact_root_value).expanduser(),
            project_slug,
            task_id,
            run_id,
            include_run_manifest=include_run_artifact_manifest,
        )
        artifact_result = apply_layout_plan(artifact_dirs, artifact_files, dry_run=dry_run)
    combined = combine_layout_results(context_result, artifact_result)
    combined["context_layout_status"] = context_result["status"]
    combined["artifact_layout_status"] = artifact_result["status"]
    return combined


def merge_base_runtime_status(layout_result: dict[str, Any], runtime_status: dict[str, Any]) -> dict[str, Any]:
    created_dirs = merge_unique(runtime_status.get("created_roots", []), layout_result.get("created_dirs", []))
    created_files = merge_unique(runtime_status.get("created_files", []), layout_result.get("created_files", []))
    existing_files = [
        item
        for item in merge_unique(runtime_status.get("existing_files", []), layout_result.get("existing_files", []))
        if item not in set(created_files)
    ]
    existing_dirs = [item for item in layout_result.get("existing_dirs", []) if item not in set(created_dirs)]
    blocked_reasons = merge_unique(runtime_status.get("blocked_reasons", []), layout_result.get("blocked_reasons", []))
    return {
        **layout_result,
        "created_dirs": created_dirs,
        "created_files": created_files,
        "existing_dirs": existing_dirs,
        "existing_files": existing_files,
        "blocked_reasons": blocked_reasons,
    }


def init_project_runtime_roots_status(
    *,
    dry_run: bool,
    context_status: str,
    artifact_status: str,
    blocked_reasons: list[str],
) -> str:
    if blocked_reasons:
        if context_status == "blocked" and artifact_status == "blocked":
            return "blocked"
        return "partial"
    if dry_run:
        return "dry-run"
    return "ready"


def init_project_runtime_roots_output(
    *,
    root_resolution: dict[str, str],
    resolved: dict[str, Any],
    project_slug: str,
    task_id: str = "",
    run_id: str = "",
    status: str,
    context_layout_status: str,
    artifact_layout_status: str,
    created_dirs: list[str] | None = None,
    created_files: list[str] | None = None,
    existing_dirs: list[str] | None = None,
    existing_files: list[str] | None = None,
    planned_dirs: list[str] | None = None,
    planned_files: list[str] | None = None,
    blocked_reasons: list[str] | None = None,
    shared_memory: dict[str, Any] | None = None,
    wizard_activation_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root_defaults = resolved.get("root_defaults", {}) if isinstance(resolved.get("root_defaults"), dict) else {}
    reasons = blocked_reasons or []
    return {
        "status": status,
        "command": "init-project-runtime-roots",
        "roots": resolved.get("roots", {}),
        "root_sources": resolved.get("root_sources", {}),
        "root_scopes": resolved.get("root_scopes", {}),
        "ignored_context_artifact_overrides": resolved.get("ignored_context_artifact_overrides", {}),
        "project_slug": project_slug,
        "task_id": task_id,
        "run_id": run_id,
        "context_layout_status": context_layout_status,
        "artifact_layout_status": artifact_layout_status,
        "created_dirs": created_dirs or [],
        "created_files": created_files or [],
        "existing_dirs": existing_dirs or [],
        "existing_files": existing_files or [],
        "planned_dirs": planned_dirs or [],
        "planned_files": planned_files or [],
        "blocked_reasons": reasons,
        "blocked_reason": "; ".join(reasons),
        "default_scope_policy": root_scope_policy(),
        "root_defaults": root_defaults,
        "legacy_global_context_root": root_defaults.get("legacy_global_context_root", ""),
        "legacy_global_artifact_root": root_defaults.get("legacy_global_artifact_root", ""),
        "legacy_global_context_artifact_policy": root_defaults.get(
            "legacy_global_context_artifact_policy",
            "ignored-for-new-tasks",
        ),
        "task_context_root_resolution": root_resolution,
        "codex_knowledge_created": False,
        "shared_memory": shared_memory or {},
        "wizard_activation_status": wizard_activation_status or {},
    }


def init_project_runtime_roots_command(
    root: Path,
    root_resolution: dict[str, str],
    args: argparse.Namespace,
) -> dict[str, Any]:
    shared_memory = ensure_shared_memory(root)
    contract: dict[str, Any] = {}
    if args.contract:
        contract = load_contract(Path(args.contract))
    contract, explicit_argument_keys = merge_cli_runtime_root_args(contract, args)
    resolved = resolve_runtime_roots(contract, root)
    resolved["roots"]["task_context_root"] = str(root)
    resolved["root_sources"]["task_context_root"] = str(root_resolution.get("source", ""))
    for key in explicit_argument_keys:
        if resolved["root_sources"].get(key) == "explicit:contract":
            resolved["root_sources"][key] = "explicit:argument"

    implementation_root = clean_root_value(resolved.get("roots", {}).get("implementation_root"))
    project_slug = normalize_project_slug(args.project_slug, implementation_root)
    task_id = clean_root_value(args.task_id)
    run_id = clean_root_value(args.run_id)
    if run_id and not task_id:
        return init_project_runtime_roots_output(
            root_resolution=root_resolution,
            resolved=resolved,
            project_slug=project_slug,
            task_id=task_id,
            run_id=run_id,
            status="blocked",
            context_layout_status="blocked",
            artifact_layout_status="blocked",
            blocked_reasons=["run_id requires task_id"],
            shared_memory=shared_memory,
        )
    if not implementation_root:
        return init_project_runtime_roots_output(
            root_resolution=root_resolution,
            resolved=resolved,
            project_slug=project_slug if args.project_slug else "",
            task_id=task_id,
            run_id=run_id,
            status="blocked",
            context_layout_status="blocked",
            artifact_layout_status="blocked",
            blocked_reasons=["implementation_root missing; project runtime roots cannot be initialized"],
            shared_memory=shared_memory,
        )

    dry_run = bool(args.dry_run)
    runtime_status = readonly_project_runtime_roots_status() if dry_run else ensure_project_runtime_roots(resolved)
    layout_result = wizard_project_runtime_layout(
        resolved.get("roots", {}),
        project_slug,
        task_id,
        run_id,
        dry_run=dry_run,
    )
    merged = merge_base_runtime_status(layout_result, runtime_status)
    activation_status = (
        write_wizard_activation_status(
            resolved.get("roots", {}),
            project_slug,
            task_id,
            run_id,
            source="init-project-runtime-roots",
            dry_run=dry_run,
        )
        if not merged.get("blocked_reasons")
        else {
            "status": "blocked",
            "blocked_reasons": merged.get("blocked_reasons", []),
            "blocked_reason": "; ".join(merged.get("blocked_reasons", [])),
            "written_files": [],
            "planned_files": [],
        }
    )
    merged["blocked_reasons"] = merge_unique(
        merged.get("blocked_reasons", []),
        activation_status.get("blocked_reasons", []),
    )
    if activation_status.get("written_files"):
        merged["created_files"] = merge_unique(merged.get("created_files", []), activation_status.get("written_files", []))
    status = init_project_runtime_roots_status(
        dry_run=dry_run,
        context_status=str(layout_result.get("context_layout_status", "")),
        artifact_status=str(layout_result.get("artifact_layout_status", "")),
        blocked_reasons=merged.get("blocked_reasons", []),
    )
    return init_project_runtime_roots_output(
        root_resolution=root_resolution,
        resolved=resolved,
        project_slug=project_slug,
        task_id=task_id,
        run_id=run_id,
        status=status,
        context_layout_status=str(layout_result.get("context_layout_status", "")),
        artifact_layout_status=str(layout_result.get("artifact_layout_status", "")),
        created_dirs=merged.get("created_dirs", []),
        created_files=merged.get("created_files", []),
        existing_dirs=merged.get("existing_dirs", []),
        existing_files=merged.get("existing_files", []),
        planned_dirs=merged.get("planned_dirs", []),
        planned_files=merged.get("planned_files", []),
        blocked_reasons=merged.get("blocked_reasons", []),
        shared_memory=shared_memory,
        wizard_activation_status=activation_status,
    )


def update_lease_for_delete_or_restore(root: Path, task_no: str, status: str) -> str:
    lease_path = task_dir(root, task_no) / "lease.json"
    if not lease_path.exists():
        update_active_lease_index(root, task_no, None)
        return "none"
    lease = read_json(lease_path)
    lease["status"] = status
    lease["updated_at"] = now_iso()
    atomic_write_json(lease_path, lease)
    update_active_lease_index(root, task_no, None)
    return status


def delete_task(root: Path, task_no_input: str) -> dict[str, Any]:
    task_no = normalize_management_task_no(task_no_input)
    record = load_record(root, task_no)
    previous_status = str(record.get("status", ""))
    if previous_status == "deleted":
        return {
            "status": "deleted",
            "global_task_no": task_no,
            "task_id": record.get("task_id", f"task-{task_no}"),
            "already_deleted": True,
            "restore_command": f"使用 $wuyong-task-context restore {task_no}",
        }
    stamp = now_iso()
    latest = read_json(task_dir(root, task_no) / "latest-run.json", {"run_id": ""})
    record["status"] = "deleted"
    record["deletion"] = {
        "deleted_at": stamp,
        "previous_status": previous_status or "paused",
        "restore_command": f"使用 $wuyong-task-context restore {task_no}",
        "task_dir": str(task_dir(root, task_no)),
    }
    record["resume"]["next_recommended_action"] = "restore-or-readonly"
    record["resume"]["resume_safety"] = "deleted"
    save_record(root, record)
    lease_status = update_lease_for_delete_or_restore(root, task_no, "deleted")
    run_id = str(latest.get("run_id", ""))
    if run_id:
        sync_resume_artifacts(root, record, run_id, lease_status=lease_status)
    append_jsonl(
        task_dir(root, task_no) / "events.ndjson",
        {"event": "deleted", "at": stamp, "global_task_no": task_no, "previous_status": previous_status},
    )
    append_jsonl(
        registry_dir(root) / "deleted.index.jsonl",
        {
            "global_task_no": task_no,
            "task_id": record.get("task_id", f"task-{task_no}"),
            "deleted_at": stamp,
            "previous_status": previous_status,
            "task_record": str(task_dir(root, task_no) / "task-record.json"),
        },
    )
    return {
        "status": "deleted",
        "global_task_no": task_no,
        "task_id": record.get("task_id", f"task-{task_no}"),
        "previous_status": previous_status,
        "task_dir": str(task_dir(root, task_no)),
        "restore_available": True,
        "restore_command": f"使用 $wuyong-task-context restore {task_no}",
    }


def restore_task(root: Path, task_no_input: str) -> dict[str, Any]:
    task_no = normalize_management_task_no(task_no_input)
    record = load_record(root, task_no)
    current_status = str(record.get("status", ""))
    if current_status != "deleted":
        return {
            "status": "not-deleted",
            "global_task_no": task_no,
            "task_id": record.get("task_id", f"task-{task_no}"),
            "task_status": current_status,
            "resume_command": f"使用 $wuyong-task-wizard {task_no}",
        }
    deletion = record.get("deletion", {}) if isinstance(record.get("deletion"), dict) else {}
    previous_status = str(deletion.get("previous_status") or "paused")
    restored_status = previous_status if previous_status in {"completed", "paused", "redacted-stub", "archived"} else "paused"
    stamp = now_iso()
    latest = read_json(task_dir(root, task_no) / "latest-run.json", {"run_id": ""})
    deletion["restored_at"] = stamp
    deletion["restored_status"] = restored_status
    record["deletion"] = deletion
    record["status"] = restored_status
    record["resume"]["next_recommended_action"] = "resume-execution"
    record["resume"]["resume_safety"] = "safe-to-read"
    save_record(root, record)
    lease_status = update_lease_for_delete_or_restore(root, task_no, "released")
    run_id = str(latest.get("run_id", ""))
    if run_id:
        sync_resume_artifacts(root, record, run_id, lease_status=lease_status)
    append_jsonl(
        task_dir(root, task_no) / "events.ndjson",
        {"event": "restored", "at": stamp, "global_task_no": task_no, "restored_status": restored_status},
    )
    return {
        "status": "restored",
        "global_task_no": task_no,
        "task_id": record.get("task_id", f"task-{task_no}"),
        "restored_status": restored_status,
        "resume_command": f"使用 $wuyong-task-wizard {task_no}",
    }


IMPORT_ALLOWED_TOP_LEVELS = {"tasks", "resume", "self-improving", "config"}
IMPORT_SAFE_SUFFIXES = {".json", ".jsonl", ".ndjson", ".md", ".txt"}
IMPORT_FORBIDDEN_KEY_RE = re.compile(
    r"(?i)(auth\.json|token|secret|password|session|cookie|credential|authorization|api[_-]?key|private[_-]?key)"
)
IMPORT_RAW_COMPONENTS = {
    "raw",
    "raw-evidence",
    "raw_evidence",
    "screenshots",
    "screenshot",
    "traces",
    "trace",
    "videos",
    "video",
    "terminal-transcript",
    "terminal_transcript",
}


def safe_import_file(relative_path: Path) -> tuple[bool, str]:
    parts = [part for part in relative_path.parts if part not in {"", "."}]
    if not parts or parts[0] not in IMPORT_ALLOWED_TOP_LEVELS:
        return False, "outside-allowed-task-context-internal-set"
    lowered = [part.lower() for part in parts]
    if any(IMPORT_FORBIDDEN_KEY_RE.search(part) for part in lowered):
        return False, "sensitive-name-blocked"
    if any(part in IMPORT_RAW_COMPONENTS for part in lowered):
        return False, "raw-evidence-name-blocked"
    if relative_path.suffix.lower() not in IMPORT_SAFE_SUFFIXES:
        return False, "unsupported-file-type"
    return True, ""


def planned_tree_files(base: Path, top_level: str) -> tuple[list[Path], list[dict[str, str]]]:
    root = base / top_level
    if not root.exists():
        return [], []
    files: list[Path] = []
    skipped: list[dict[str, str]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(base)
        if path.is_symlink():
            skipped.append({"path": str(rel), "reason": "symlink-skipped"})
            continue
        allowed, reason = safe_import_file(rel)
        if allowed:
            files.append(rel)
        else:
            skipped.append({"path": str(rel), "reason": reason})
    return files, skipped


def copy_safe_relative_files(source_root: Path, target_root: Path, relative_files: list[Path]) -> list[str]:
    copied: list[str] = []
    for rel in relative_files:
        src = source_root / rel
        dst = target_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(str(rel))
    return copied


def pause_migrated_task_if_needed(root: Path, task_no: str, *, pause_active: bool) -> tuple[bool, str]:
    tdir = task_dir(root, task_no)
    changed = False
    stamp = now_iso()
    lease_path = tdir / "lease.json"
    if lease_path.exists():
        lease = read_json(lease_path, {})
        status = str(lease.get("status", ""))
        if status in {"active", "running"} and pause_active:
            lease["status"] = "paused"
            lease["paused_at"] = stamp
            lease["pause_reason"] = "import-root migration"
            atomic_write_json(lease_path, lease)
            changed = True
    record_path = tdir / "task-record.json"
    if record_path.exists():
        record = read_json(record_path, {})
        status = str(record.get("status", ""))
        if status in {"active", "running"} and pause_active:
            record["status"] = "paused"
            record["updated_at"] = stamp
            record["migration"] = {
                "imported_at": stamp,
                "active_lease_transition": "paused",
            }
            atomic_write_json(record_path, record)
            changed = True
    return changed, str(lease_path)


def rebuild_registry_from_tasks(root: Path) -> dict[str, Any]:
    registry_dir(root).mkdir(parents=True, exist_ok=True)
    active_leases: dict[str, Any] = {}
    task_lines: list[str] = []
    deleted_lines: list[str] = []
    max_no = 0
    for path in sorted(tasks_dir(root).glob("[0-9][0-9][0-9][0-9][0-9][0-9]")):
        if not path.is_dir():
            continue
        task_no = path.name
        max_no = max(max_no, int(task_no))
        try:
            row = read_task_index_record(root, task_no)
        except TaskContextError:
            continue
        line = json.dumps(row, ensure_ascii=False, sort_keys=True)
        if str(row.get("status", "")) == "deleted":
            deleted_lines.append(line)
        else:
            task_lines.append(line)
        lease_path = path / "lease.json"
        if lease_path.exists():
            try:
                lease = read_json(lease_path, {})
            except TaskContextError:
                lease = {}
            if isinstance(lease, dict) and lease.get("status") == "active":
                active_leases[task_no] = lease
    atomic_write_text(registry_dir(root) / "tasks.index.jsonl", ("\n".join(task_lines) + "\n") if task_lines else "")
    atomic_write_text(registry_dir(root) / "deleted.index.jsonl", ("\n".join(deleted_lines) + "\n") if deleted_lines else "")
    archived = registry_dir(root) / "archived.index.jsonl"
    if not archived.exists():
        atomic_write_text(archived, "")
    next_no = min(max_no + 1, 1000000)
    atomic_write_json(
        registry_dir(root) / "next-task-no.json",
        {"schema_version": SCHEMA_VERSION, "next_task_no": f"{next_no:06d}"},
    )
    atomic_write_json(registry_dir(root) / "active-leases.json", {"schema_version": SCHEMA_VERSION, "leases": active_leases})
    return {
        "registry_strategy": "rebuilt-from-task-records",
        "indexed_task_count": len(task_lines) + len(deleted_lines),
        "active_lease_count": len(active_leases),
        "next_task_no": f"{next_no:06d}",
    }


def resolve_import_source_root(value: str) -> Path:
    direct = Path(value).expanduser()
    if is_task_context_root(direct):
        return direct
    configured = resolve_configured_root(value)
    if configured.exists():
        return configured
    return direct


def import_root_command(args: argparse.Namespace) -> dict[str, Any]:
    source_root = resolve_import_source_root(args.from_root)
    target_root = Path(args.to_root).expanduser()
    dry_run = bool(args.dry_run)
    confirmed = str(args.confirm or "") == "import"
    if not dry_run and not confirmed:
        return {
            "status": "blocked",
            "blocked_reason": "needs --confirm import or --dry-run",
            "source_root": str(source_root),
            "target_root": str(target_root),
        }
    if not source_root.exists():
        return {
            "status": "blocked",
            "blocked_reason": "source root does not exist",
            "source_root": str(source_root),
            "target_root": str(target_root),
        }

    source_task_dirs = sorted(path for path in tasks_dir(source_root).glob("[0-9][0-9][0-9][0-9][0-9][0-9]") if path.is_dir())
    conflicts = [
        {
            "task_no": path.name,
            "source": str(path),
            "target": str(task_dir(target_root, path.name)),
            "reason": "target-task-number-exists",
        }
        for path in source_task_dirs
        if task_dir(target_root, path.name).exists()
    ]
    importable_task_nos = [path.name for path in source_task_dirs if not task_dir(target_root, path.name).exists()]
    active_task_nos: list[str] = []
    for task_no in importable_task_nos:
        lease_path = task_dir(source_root, task_no) / "lease.json"
        if lease_path.exists():
            try:
                lease = read_json(lease_path, {})
            except TaskContextError:
                lease = {}
            if isinstance(lease, dict) and str(lease.get("status", "")) in {"active", "running"}:
                active_task_nos.append(task_no)
    if active_task_nos and not args.pause_active:
        return {
            "status": "blocked",
            "blocked_reason": "active leases require --pause-active",
            "source_root": str(source_root),
            "target_root": str(target_root),
            "active_task_nos": active_task_nos,
            "conflicts": conflicts,
        }

    relative_files: list[Path] = []
    skipped_files: list[dict[str, str]] = []
    for top_level in ("tasks", "resume", "self-improving", "config"):
        files, skipped = planned_tree_files(source_root, top_level)
        skipped_files.extend(skipped)
        for rel in files:
            if rel.parts[0] == "tasks" and len(rel.parts) > 1 and rel.parts[1] not in importable_task_nos:
                continue
            target = target_root / rel
            if target.exists():
                conflicts.append({"path": str(rel), "reason": "target-file-exists"})
                continue
            relative_files.append(rel)

    plan = {
        "source_root": str(source_root),
        "target_root": str(target_root),
        "dry_run": dry_run,
        "pause_active": bool(args.pause_active),
        "importable_task_count": len(importable_task_nos),
        "importable_task_nos": importable_task_nos,
        "active_task_nos_to_pause": active_task_nos,
        "planned_file_count": len(relative_files),
        "conflicts": conflicts,
        "skipped_files": skipped_files[:100],
        "skipped_file_count": len(skipped_files),
        "raw_evidence_policy": "not-copied",
        "credential_policy": "auth-json-token-cookie-session-private-key-not-read-or-copied",
        "registry_strategy": "rebuild-or-append-without-overwrite",
    }
    if dry_run:
        return {"status": "dry-run", **plan}

    init_root(target_root)
    copied = copy_safe_relative_files(source_root, target_root, relative_files)
    paused: list[dict[str, str]] = []
    for task_no in importable_task_nos:
        changed, lease_path = pause_migrated_task_if_needed(target_root, task_no, pause_active=bool(args.pause_active))
        if changed:
            paused.append({"task_no": task_no, "lease": lease_path, "status": "paused"})
    registry_result = rebuild_registry_from_tasks(target_root)
    status = "imported" if not conflicts else "partial-conflicts"
    return {
        "status": status,
        **plan,
        "dry_run": False,
        "copied_file_count": len(copied),
        "paused_active_leases": paused,
        "registry": registry_result,
    }


def emit_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Wuyong task context tool")
    parser.add_argument("--root", help="Explicit TASK_CONTEXT_ROOT parent or root override")
    parser.add_argument(
        "--scope",
        choices=("user", "codex-home"),
        default="user",
        help="Default task-context root scope when --root and env overrides are absent",
    )
    parser.add_argument(
        "--allow-legacy-task-context",
        "--legacy-task-context-compat",
        dest="allow_legacy_task_context",
        action="store_true",
        help="Allow legacy aiskill task-context writes while YONGCODEX_SUPERVISED=1 is active.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-root")
    p_create = sub.add_parser("create")
    p_create.add_argument("--contract", required=True)
    p_resume = sub.add_parser("resume")
    p_resume.add_argument("task_no")
    p_preflight = sub.add_parser("preflight")
    p_preflight.add_argument("task_no")
    p_preflight.add_argument("--action", default="")
    p_checkpoint = sub.add_parser("checkpoint")
    p_checkpoint.add_argument("task_no")
    p_checkpoint.add_argument("--run-id", required=True)
    p_checkpoint.add_argument("--message", default="")
    p_closeout = sub.add_parser("closeout")
    p_closeout.add_argument("task_no")
    p_closeout.add_argument("--run-id", required=True)
    p_closeout.add_argument("--status", default="")
    p_record_output = sub.add_parser("record-output")
    p_record_output.add_argument("task_no")
    p_record_output.add_argument("--run-id", required=True)
    p_record_output.add_argument("--title", required=True)
    p_record_output.add_argument("--kind", default="task-output")
    p_record_output.add_argument("--summary", required=True)
    p_record_output.add_argument("--compression-status", required=True, choices=TACO_COMPRESSION_STATUSES)
    p_record_output.add_argument("--context-path", default="")
    p_record_output.add_argument("--artifact-path", default="")
    p_record_output.add_argument("--knowledge-proposal", default="")
    p_record_output.add_argument("--raw-artifact", default="")
    p_record_output.add_argument("--redaction-status", default="checked")
    p_session_renewal = sub.add_parser("session-renewal")
    p_session_renewal.add_argument("task_no")
    p_session_renewal.add_argument("--run-id", default="")
    p_session_renewal.add_argument("--reason", default="context-compressed-twice")
    p_session_renewal.add_argument("--context-epoch", default="")
    p_session_renewal.add_argument("--observed-count", type=int, default=0)
    p_session_renewal.add_argument("--wizard-count", type=int, default=0)
    p_session_renewal.add_argument(
        "--lease-transition",
        choices=sorted(SESSION_RENEWAL_LEASE_STATUSES),
        default="paused-for-session-renewal",
    )
    p_session_renewal.add_argument("--next-step", default="")
    p_footer = sub.add_parser("print-footer")
    p_footer.add_argument("task_no")
    p_release = sub.add_parser("release-lease")
    p_release.add_argument("task_no")
    p_release.add_argument("--run-id", required=True)
    p_validate = sub.add_parser("validate")
    p_validate.add_argument("task_no")
    p_list = sub.add_parser("list")
    p_list.add_argument("--status", default="managed", choices=("managed", "all", *sorted(LISTABLE_STATUSES)))
    p_list.add_argument("--project", default="")
    p_list.add_argument("--limit", type=int, default=50)
    p_list.add_argument("--sort", choices=("updated_at", "created_at", "task_no"), default="updated_at")
    p_list.add_argument("--format", choices=("table", "json"), default="table")
    p_show = sub.add_parser("show")
    p_show.add_argument("task_no", nargs="?")
    p_resolve_roots = sub.add_parser("resolve-runtime-roots")
    p_resolve_roots.add_argument("--implementation-root", default="")
    p_resolve_roots.add_argument("--context-root", default="")
    p_resolve_roots.add_argument("--artifact-root", default="")
    p_resolve_roots.add_argument("--knowledge-root", default="")
    p_resolve_roots.add_argument("--contract", default="")
    p_resolve_roots.add_argument("--ensure-project-roots", dest="ensure_project_roots", action="store_true")
    p_resolve_roots.add_argument("--no-ensure-project-roots", dest="ensure_project_roots", action="store_false")
    p_resolve_roots.add_argument("--format", choices=("json",), default="json")
    p_resolve_roots.set_defaults(ensure_project_roots=False)
    p_init_project_roots = sub.add_parser("init-project-runtime-roots")
    p_init_project_roots.add_argument("--implementation-root", default="")
    p_init_project_roots.add_argument("--context-root", default="")
    p_init_project_roots.add_argument("--artifact-root", default="")
    p_init_project_roots.add_argument("--knowledge-root", default="")
    p_init_project_roots.add_argument("--contract", default="")
    p_init_project_roots.add_argument("--project-slug", default="")
    p_init_project_roots.add_argument("--task-id", default="")
    p_init_project_roots.add_argument("--run-id", default="")
    p_init_project_roots.add_argument("--dry-run", action="store_true")
    p_init_project_roots.add_argument("--format", choices=("json",), default="json")
    p_delete = sub.add_parser("delete")
    p_delete.add_argument("task_no")
    p_restore = sub.add_parser("restore")
    p_restore.add_argument("task_no")
    p_import_root = sub.add_parser("import-root")
    p_import_root.add_argument("--from", dest="from_root", required=True)
    p_import_root.add_argument("--to", dest="to_root", required=True)
    p_import_root.add_argument("--pause-active", action="store_true")
    p_import_root.add_argument("--dry-run", action="store_true")
    p_import_root.add_argument("--confirm", default="")
    p_defaults = sub.add_parser("root-defaults")
    p_defaults.add_argument("action", nargs="?", choices=("doctor", "import"))
    p_defaults.add_argument("--from-root", dest="from_root", default="")
    p_defaults.add_argument("--keys", nargs="*", default=None)
    p_defaults.add_argument("--confirmed", action="store_true")
    p_defaults.add_argument("--format", choices=("json", "table"), default="json")
    p_set_defaults = sub.add_parser("set-root-defaults")
    p_set_defaults.add_argument("--context-root", default="")
    p_set_defaults.add_argument("--artifact-root", default="")
    p_set_defaults.add_argument("--knowledge-root", required=True)
    return parser


def run(args: argparse.Namespace) -> int:
    root_resolution = resolve_root_details(args.root, args.scope)
    if yongcodex_supervised_active() and not legacy_task_context_compat_requested(args) and supervised_legacy_command_blocked(args):
        emit_json(supervised_legacy_disabled_payload(str(args.cmd), str(getattr(args, "task_no", "") or "")))
        return 1
    root = Path(root_resolution["task_context_root"])
    if args.cmd == "init-root":
        emit_json(init_root(root))
    elif args.cmd == "create":
        emit_json(create_task(root, Path(args.contract), root_source=str(root_resolution.get("source", ""))))
    elif args.cmd == "resume":
        emit_json(resume_task(root, args.task_no))
    elif args.cmd == "preflight":
        emit_json(command_preflight(root, args.task_no, args.action))
    elif args.cmd == "checkpoint":
        emit_json(checkpoint(root, args.task_no, args.run_id, args.message))
    elif args.cmd == "closeout":
        emit_json(closeout(root, args.task_no, args.run_id, args.status))
    elif args.cmd == "record-output":
        emit_json(
            record_output(
                root,
                args.task_no,
                args.run_id,
                title=args.title,
                output_kind=args.kind,
                summary=args.summary,
                compression_status=args.compression_status,
                context_path=args.context_path,
                artifact_path=args.artifact_path,
                knowledge_proposal=args.knowledge_proposal,
                raw_artifact=args.raw_artifact,
                redaction_status=args.redaction_status,
            )
        )
    elif args.cmd == "session-renewal":
        emit_json(
            session_renewal_handoff(
                root,
                args.task_no,
                args.run_id,
                reason=args.reason,
                context_epoch=args.context_epoch,
                observed_count=args.observed_count,
                wizard_count=args.wizard_count,
                lease_transition=args.lease_transition,
                next_step=args.next_step,
                legacy_compatibility=args.allow_legacy_task_context,
            )
        )
    elif args.cmd == "print-footer":
        print(print_footer(root, args.task_no))
    elif args.cmd == "release-lease":
        emit_json(release_lease(root, args.task_no, args.run_id))
    elif args.cmd == "validate":
        result = validate(root, args.task_no)
        emit_json(result)
        return 0 if result["status"] == "PASS" else 1
    elif args.cmd == "list":
        result = list_tasks(
            root,
            status_filter=args.status,
            project=args.project,
            limit=args.limit,
            sort_key=args.sort,
        )
        if args.format == "json":
            emit_json(result)
        else:
            print(render_task_table(result), end="")
    elif args.cmd == "show":
        if args.task_no:
            emit_json(show_task(root, args.task_no))
        else:
            emit_json(show_runtime_roots(root, root_resolution))
    elif args.cmd == "resolve-runtime-roots":
        emit_json(resolve_runtime_roots_command(root, root_resolution, args))
    elif args.cmd == "init-project-runtime-roots":
        emit_json(init_project_runtime_roots_command(root, root_resolution, args))
    elif args.cmd == "delete":
        emit_json(delete_task(root, args.task_no))
    elif args.cmd == "restore":
        emit_json(restore_task(root, args.task_no))
    elif args.cmd == "import-root":
        emit_json(import_root_command(args))
    elif args.cmd == "root-defaults":
        if args.action == "doctor":
            result = root_defaults_doctor(root, root_resolution)
            emit_json(result)
            return 0
        if args.action == "import":
            result = import_root_defaults_from_legacy(args, root)
            emit_json(result)
            return 0
        result = load_root_defaults(root)
        if args.format == "json":
            emit_json(result)
        else:
            print(f"config_path: {result.get('config_path', '')}")
            roots = result.get("roots", {})
            for key in ROOT_DEFAULT_KEYS:
                print(f"{key}: {roots.get(key, '')}")
            print(f"legacy_global_context_root: {result.get('legacy_global_context_root', '')}")
            print(f"legacy_global_artifact_root: {result.get('legacy_global_artifact_root', '')}")
            print(f"default_scope_policy: {json.dumps(result.get('default_scope_policy', {}), ensure_ascii=False)}")
    elif args.cmd == "set-root-defaults":
        emit_json(
            persist_root_defaults(
                {
                    "knowledge_root": args.knowledge_root,
                },
                legacy_roots={
                    "context_root": args.context_root,
                    "artifact_root": args.artifact_root,
                },
                task_context_root=root,
            )
        )
    else:
        raise TaskContextError("unknown-command", str(args.cmd))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except TaskContextError as exc:
        emit_json({"status": "error", "error": {"code": exc.code, "message": exc.message}})
        return 1
    except OSError as exc:
        emit_json({"status": "error", "error": {"code": "os-error", "message": str(exc)}})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
