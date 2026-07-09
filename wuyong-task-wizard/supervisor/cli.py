"""CLI entry for the local wuyong-task-wizard supervisor control plane."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

SCRIPT_ROOT_CANDIDATES = (
    Path(__file__).resolve().parents[1] / "scripts",
    Path(__file__).resolve().parents[2] / "scripts",
)
for scripts_root in SCRIPT_ROOT_CANDIDATES:
    if scripts_root.exists() and str(scripts_root) not in sys.path:
        sys.path.insert(0, str(scripts_root))
CODEXMGR_BACKEND = Path(__file__).resolve().parents[2] / "codexmgr" / "backend"
if CODEXMGR_BACKEND.exists() and str(CODEXMGR_BACKEND) not in sys.path:
    sys.path.insert(0, str(CODEXMGR_BACKEND))

from parse_task_wizard_activation import parse_activation_tokens  # noqa: E402
from wizard_task_queue import default_editor_template_path, default_task_context_root, normalize_task_context_root, open_editor_result, queue_path  # noqa: E402

from .config import SupervisorConfig
from .daemon import DaemonLite
from .dashboard import Dashboard
from .ingest import WorkerResultIngestor
from .paths import SupervisorPaths
from .profile import ProfileManager
from .protocol import build_supervisor_gate, format_supervisor_gate
from .scheduler import SupervisorScheduler
from .store import SupervisorStore


MENU = """我会作为统一任务向导工作。请先选择你要做什么：

1. 健康检查
2. 修 bug
3. 分析代码
4. 开发小项目 / 小任务
5. 开发大项目 / 长任务
6. 承接已有 Codex / 无上下文任务
"""

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="wuyong-task-wizard local CLI")
    parser.add_argument("-s", "--supervisor", action="store_true", help="enable local Supervisor Control Plane")
    parser.add_argument("--dry-run", action="store_true", default=None, help="run safe mock/prompt-only mode")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run")
    parser.add_argument("--gate-only", action="store_true", help="print supervisor activation gate without creating a session")
    parser.add_argument("--session-root", default=None)
    parser.add_argument("--session-id", default=None)
    parser.add_argument("--task-context-root", default=None, help="task context root for the startup wizard management page")
    parser.add_argument("--codexmgr-db", default=None, help="codexmgr SQLite database path")
    parser.add_argument("--no-codexmgr", action="store_true", help="skip best-effort codexmgr process registration")
    parser.add_argument("-w", "--open-task-queue", action="store_true", default=None, help="open the local Wizard management page on startup")
    parser.add_argument("--no-open-task-queue", action="store_false", dest="open_task_queue", help="do not open the local Wizard management page")
    parser.add_argument("--profile", default="default", help="local supervisor project profile name")
    parser.add_argument("--assignment-id", default=None, help="worker assignment id for supervisor result commands")
    parser.add_argument("--result-file", default=None, help="worker result JSON file for validate/stage")
    parser.add_argument("--replace", action="store_true", help="replace existing staged worker result")
    parser.add_argument("--staged-result-sha256", default=None, help="expected staged worker result sha256 for ingest")
    parser.add_argument("--rerun-validation", action="store_true", help="rerun assignment validation commands during result ingest")
    parser.add_argument("--refresh-report", action="store_true", help="refresh evidence index and final report")
    parser.add_argument("--max-workers", type=int, default=None)
    parser.add_argument("--tasks", type=int, default=None, help="initial synthetic task count")
    parser.add_argument("--worker-adapter", choices=("mock", "codex", "prompt"), default=None)
    parser.add_argument("--task", default=None, help="root task title")
    parser.add_argument("--task-title", default=None, help="root task title")
    parser.add_argument("--task-no", default=None, help="global six-digit task number")
    parser.add_argument("--task-file", default=None, help="JSON task graph input")
    parser.add_argument("--playdown-file", default=None, help="JSON playdown graph input")
    parser.add_argument("--json", action="store_true", help="print JSON result")
    parser.add_argument(
        "command",
        nargs="*",
        help="optional supervisor subcommand: supervisor start|status|resume|doctor|daemon start|status|stop|result validate|stage|ingest|repair|profile init|list|show",
    )
    return parser


def config_from_args(args: argparse.Namespace) -> SupervisorConfig:
    base = SupervisorConfig.from_env()
    task_no = args.task_no if getattr(args, "task_no", None) else None
    task_context_root = (
        normalize_task_context_root(Path(args.task_context_root).expanduser())
        if args.task_context_root
        else default_task_context_root()
    )
    codexmgr_db = args.codexmgr_db or str(task_context_root / "codexmgr" / "codexmgr.sqlite3")
    metadata = {
        "task_no": task_no or "",
        "task_context_root": str(task_context_root),
        "broker_root": str(task_context_root / "broker"),
        "codexmgr_db": codexmgr_db,
        "supervisor_domain_id": f"sup-{task_no}" if task_no else "",
        "broker_domain_id": f"broker-{task_no}" if task_no else "",
    }
    return base.with_overrides(
        supervisor_enabled=bool(args.supervisor or (args.command and args.command[0] == "supervisor")),
        session_root=Path(args.session_root) if args.session_root else None,
        max_workers=args.max_workers,
        initial_task_count=args.tasks,
        worker_adapter=args.worker_adapter,
        task_title=args.task_title or args.task,
        task_no=args.task_no,
        task_file=Path(args.task_file) if args.task_file else None,
        playdown_file=Path(args.playdown_file) if args.playdown_file else None,
        dry_run=args.dry_run,
        metadata={**base.metadata, **metadata},
    )


def split_command_tokens(tokens: list[str]) -> tuple[list[str], str | None]:
    parsed = parse_activation_tokens(tokens)
    task_no = parsed.get("task_no")
    remaining = [token for token in tokens if token != task_no]
    return remaining, str(task_no) if task_no else None


def resolve_session_id(repo_root: Path, session_root: Path, provided: str | None) -> str | None:
    if provided and provided != "latest":
        return provided
    probe = SupervisorPaths.create(repo_root, session_root, session_id="latest")
    if not probe.session_root.exists():
        return None
    candidates = sorted(
        [path.name for path in probe.session_root.iterdir() if path.is_dir()],
        reverse=True,
    )
    return candidates[0] if candidates else None


def supervisor_gate(args: argparse.Namespace, repo_root: Path, task_no: str | None) -> dict[str, Any]:
    config = config_from_args(args)
    return build_supervisor_gate(config, repo_root, task_no=task_no)


def run_supervisor(args: argparse.Namespace, repo_root: Path, mode: str) -> dict[str, Any]:
    config = config_from_args(args)
    if mode == "status":
        session_id = resolve_session_id(repo_root, config.session_root, args.session_id)
        if not session_id:
            return {"status": "missing", "session_id": args.session_id or "latest", "paths": {"session_root": str(config.session_root)}}
        paths = SupervisorPaths.create(repo_root, config.session_root, session_id=session_id)
        store = SupervisorStore(paths.sqlite_path)
        if not paths.sqlite_path.exists():
            return {"status": "missing", "session_id": session_id, "paths": paths.to_dict()}
        snapshot = store.get_session_snapshot()
        final = any(session.get("status") == "success" for session in snapshot.get("sessions", []))
        return {"status": "ok", "session_id": session_id, "status_text": Dashboard(paths).render_status(snapshot, final=final), "paths": paths.to_dict()}
    if mode == "doctor":
        session_id = resolve_session_id(repo_root, config.session_root, args.session_id) or (args.session_id or "latest")
        paths = SupervisorPaths.create(repo_root, config.session_root, session_id=session_id)
        return {
            "status": "ok" if paths.session_root.exists() else "missing",
            "session_id": session_id,
            "session_root": str(paths.session_root),
            "sqlite_exists": paths.sqlite_path.exists(),
            "recommendations": ["use unique session_root per project", "workers must not write supervisor_state.sqlite"],
        }
    if mode == "resume" and args.session_id in {None, "latest"}:
        session_id = resolve_session_id(repo_root, config.session_root, args.session_id)
        if not session_id:
            return {"status": "missing", "session_id": args.session_id or "latest", "paths": {"session_root": str(config.session_root)}}
        args.session_id = session_id
    metadata = dict(config.metadata)
    if getattr(args, "task_no", None):
        metadata["task_no"] = args.task_no
        config = config.with_overrides(task_no=args.task_no)
    scheduler = SupervisorScheduler(
        repo_root,
        config.with_overrides(supervisor_enabled=True, dry_run=True if config.worker_adapter != "codex" else config.dry_run, metadata=metadata),
        args.session_id,
    )
    if mode == "resume":
        return add_supervisor_safety_fields(scheduler.resume(), scheduler.config)
    result = scheduler.run()
    result["menu_text"] = MENU
    result["task_no"] = getattr(args, "task_no", None)
    result["resume_protocol_required"] = bool(getattr(args, "task_no", None))
    result["supervisor_gate"] = supervisor_gate(args, repo_root, getattr(args, "task_no", None))
    return add_supervisor_safety_fields(result, scheduler.config)


def add_supervisor_safety_fields(result: dict[str, Any], config: SupervisorConfig) -> dict[str, Any]:
    result.update(
        {
            "safe_mode": bool(config.dry_run and config.worker_adapter == "mock" and not config.allow_codex_subprocess),
            "dry_run": bool(config.dry_run),
            "worker_adapter": config.worker_adapter,
            "real_codex_started": False,
            "codex_subprocess_allowed": bool(config.allow_codex_subprocess),
            "worktree_created": False,
            "git_write_allowed": False,
        }
    )
    return result


def should_open_task_queue_editor(args: argparse.Namespace, mode: str) -> bool:
    if mode != "start":
        return False
    if args.gate_only and args.open_task_queue is not True:
        return False
    if args.json and args.open_task_queue is not True:
        return False
    env_value = os.environ.get("WUYONG_TASK_QUEUE_AUTO_OPEN", "").strip().lower()
    if args.open_task_queue is False:
        return False
    if env_value in {"0", "false", "no", "off"} and args.open_task_queue is not True:
        return False
    if args.open_task_queue is True or env_value in {"1", "true", "yes", "on", "force"}:
        return True
    return bool(sys.stdout.isatty())


def maybe_open_task_queue_editor(args: argparse.Namespace, mode: str) -> dict[str, Any] | None:
    if not should_open_task_queue_editor(args, mode):
        return None
    task_context_root = Path(args.task_context_root).expanduser() if args.task_context_root else None
    if task_context_root is None:
        from wizard_task_queue import default_task_context_root  # noqa: PLC0415

        task_context_root = default_task_context_root()
    path = queue_path(str(task_context_root), args.task_no or "")
    try:
        return open_editor_result(
            path=path,
            task_no=args.task_no or "",
            template_path=default_editor_template_path(),
            no_open=False,
        )
    except Exception as exc:  # noqa: BLE001 - startup should report queue editor failure without hiding the menu.
        return {
            "status": "failed",
            "queue_path": str(path),
            "error": f"{type(exc).__name__}: {exc}",
            "browser_open_attempted": False,
            "http_server_started": False,
            "browser_facing_endpoint_started": False,
        }


def maybe_register_codexmgr_process(args: argparse.Namespace, mode: str) -> dict[str, Any]:
    if args.no_codexmgr:
        return {
            "codexmgr_connection_required": True,
            "codexmgr_connection_status": "skipped",
            "reason": "--no-codexmgr",
        }
    if mode not in {"start", "resume"}:
        return {
            "codexmgr_connection_required": False,
            "codexmgr_connection_status": "skipped",
            "reason": f"mode={mode}",
        }
    try:
        from codexmgr.services import runtime_db  # noqa: PLC0415

        registered = runtime_db.register_process(
            task_context_root=args.task_context_root,
            database_path=args.codexmgr_db,
            role="supervisor" if args.supervisor else "wizard",
            wizard_enabled=True,
            habit_enabled=True,
            habit_mode="lite",
            supervisor_enabled=bool(args.supervisor),
            cwd=str(Path.cwd()),
            runtime={
                "source": "wuyong-task-wizard",
                "mode": mode,
                "task_no": getattr(args, "task_no", None) or "",
                "supervisor_domain_id": f"sup-{args.task_no}" if getattr(args, "task_no", None) else "",
                "broker_domain_id": f"broker-{args.task_no}" if getattr(args, "task_no", None) else "",
                "supervisor_requested": bool(args.supervisor),
                "reattach": {
                    "task_no": getattr(args, "task_no", None) or "",
                    "supervisor_domain_id": f"sup-{args.task_no}" if getattr(args, "task_no", None) else "",
                    "broker_domain_id": f"broker-{args.task_no}" if getattr(args, "task_no", None) else "",
                    "source_version": "supervisor-reattach.v1",
                },
            },
        )
        return {
            "codexmgr_connection_required": True,
            "codexmgr_connection_status": "connected",
            "process_id": registered["process_id"],
            "process_no": registered["process_no"],
            "database": registered["database"],
        }
    except Exception as exc:  # noqa: BLE001 - wizard menu must remain visible if codexmgr is unavailable.
        return {
            "codexmgr_connection_required": True,
            "codexmgr_connection_status": "failed",
            "blocked_reason": f"{type(exc).__name__}: {exc}",
        }


def run_daemon(args: argparse.Namespace, repo_root: Path, daemon_mode: str) -> dict[str, Any]:
    config = config_from_args(args)
    daemon = DaemonLite(repo_root, config.session_root)
    if daemon_mode == "start":
        return daemon.start(config)
    if daemon_mode == "status":
        return daemon.status()
    if daemon_mode == "stop":
        return daemon.stop()
    raise ValueError(f"unknown daemon command: {daemon_mode}")


def run_result(args: argparse.Namespace, repo_root: Path, result_mode: str) -> dict[str, Any]:
    config = config_from_args(args)
    if not args.session_id:
        raise ValueError("--session-id is required for supervisor result commands")
    if not args.assignment_id:
        raise ValueError("--assignment-id is required for supervisor result commands")
    ingestor = WorkerResultIngestor(repo_root, config.session_root, args.session_id)
    if result_mode in {"validate", "stage"}:
        if not args.result_file:
            raise ValueError("--result-file is required for validate/stage")
        result_text = Path(args.result_file).read_text(encoding="utf-8")
        payload = {"result_text": result_text}
        if result_mode == "validate":
            return ingestor.validate_result(args.assignment_id, payload)
        return ingestor.stage_result(args.assignment_id, payload, replace=bool(args.replace))
    if result_mode == "ingest":
        if not args.staged_result_sha256:
            raise ValueError("--staged-result-sha256 is required for ingest")
        return ingestor.confirm_ingest(
            args.assignment_id,
            staged_result_sha256=args.staged_result_sha256,
            rerun_validation=bool(args.rerun_validation),
            refresh_report=bool(args.refresh_report),
        )
    if result_mode == "repair":
        return ingestor.repair_ingest(args.assignment_id)
    raise ValueError(f"unknown supervisor result command: {result_mode}")


def run_profile(args: argparse.Namespace, repo_root: Path, profile_mode: str) -> dict[str, Any]:
    manager = ProfileManager(repo_root)
    if profile_mode == "init":
        return manager.init_profile(args.profile, session_root=args.session_root)
    if profile_mode == "list":
        result = manager.list_profiles()
        result["status"] = "ok"
        return result
    if profile_mode == "show":
        result = manager.show_profile(args.profile)
        result["status"] = "ok"
        return result
    raise ValueError(f"unknown supervisor profile command: {profile_mode}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_root = Path.cwd()
    mode = "start"
    args.command, task_no = split_command_tokens(args.command)
    args.task_no = args.task_no or task_no
    if args.command:
        if args.command[0] != "supervisor":
            parser.error(f"unknown command: {' '.join(args.command)}")
        if len(args.command) > 1:
            mode = args.command[1]
        if mode == "daemon":
            daemon_mode = args.command[2] if len(args.command) > 2 else "status"
            if daemon_mode not in {"start", "status", "stop"}:
                parser.error(f"unknown supervisor daemon command: {daemon_mode}")
        elif mode == "result":
            result_mode = args.command[2] if len(args.command) > 2 else "validate"
            if result_mode not in {"validate", "stage", "ingest", "repair"}:
                parser.error(f"unknown supervisor result command: {result_mode}")
        elif mode == "profile":
            profile_mode = args.command[2] if len(args.command) > 2 else "list"
            if profile_mode not in {"init", "list", "show"}:
                parser.error(f"unknown supervisor profile command: {profile_mode}")
        elif mode not in {"start", "status", "resume", "doctor"}:
            parser.error(f"unknown supervisor command: {mode}")
        args.supervisor = True
    codexmgr_status = maybe_register_codexmgr_process(args, mode)
    queue_editor_status = maybe_open_task_queue_editor(args, mode)
    if not args.supervisor:
        if task_no:
            print(f"Task Context Resume Required\n- task_no: {task_no}\n- supervisor_requested: false")
            print(f"- codexmgr_connection_status: {codexmgr_status.get('codexmgr_connection_status')}")
            if queue_editor_status:
                print(f"- task_queue_editor: {queue_editor_status.get('editor_url')}")
            return 0
        if queue_editor_status:
            print(f"task_queue_editor: {queue_editor_status.get('editor_url')}")
        print(f"codexmgr_connection_status: {codexmgr_status.get('codexmgr_connection_status')}")
        print(MENU)
        return 0
    if mode == "start" and args.gate_only:
        result = supervisor_gate(args, repo_root, task_no)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(format_supervisor_gate(result))
        return 0
    try:
        if mode == "daemon":
            result = run_daemon(args, repo_root, daemon_mode)
        elif mode == "result":
            result = run_result(args, repo_root, result_mode)
        elif mode == "profile":
            result = run_profile(args, repo_root, profile_mode)
        else:
            result = run_supervisor(args, repo_root, mode)
    except KeyboardInterrupt:
        return 130
    except (LookupError, ValueError, sqlite3.Error, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        if queue_editor_status and isinstance(result, dict):
            result["task_queue_editor"] = queue_editor_status
        if codexmgr_status and isinstance(result, dict):
            result["codexmgr"] = codexmgr_status
        if result.get("_already_printed"):
            return 0 if result.get("status") not in {"failed", "missing"} else 1
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        if result.get("_already_printed"):
            return 0 if result.get("status") not in {"failed", "missing"} else 1
        if result.get("status") == "manual-launch-required":
            print(format_supervisor_gate(result))
            return 0
        if args.supervisor:
            if queue_editor_status:
                print(f"task_queue_editor: {queue_editor_status.get('editor_url')}")
            print(f"codexmgr_connection_status: {codexmgr_status.get('codexmgr_connection_status')}")
            print(MENU)
        if "status_text" in result:
            print(result["status_text"])
        print(f"session: {result.get('session_id', '')}")
        paths = result.get("paths") or {}
        if paths:
            print(f"sqlite: {paths.get('sqlite')}")
            print(f"evidence: {paths.get('evidence')}")
            print(f"final_report: {paths.get('final_report')}")
    return 0 if result.get("status") not in {"failed", "missing"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
