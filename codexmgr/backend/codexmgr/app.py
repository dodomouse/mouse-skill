"""FastAPI app for the local-only Codex Manager."""

from __future__ import annotations

from ipaddress import ip_address
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from codexmgr.config import ConfigError, ManagerSettings
from codexmgr.services import runtime_db
from codexmgr.services.safety import SafetyError


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
MUTATING_METHODS = {"POST", "PATCH", "PUT", "DELETE"}


def _safe_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (ValueError, SafetyError, ConfigError)):
        return HTTPException(status_code=400, detail={"status": "FAIL", "error": str(exc)})
    return HTTPException(status_code=500, detail={"status": "FAIL", "error": type(exc).__name__})


def _origin_from_referer(value: str) -> str:
    parsed = urlsplit(value.strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc}"


def _is_allowed_origin(value: str, allowed_origins: list[str]) -> bool:
    if not value:
        return True
    origin = _origin_tuple(value)
    if origin is None:
        return False
    return origin in {_origin_tuple(allowed) for allowed in allowed_origins}


def _origin_tuple(value: str) -> tuple[str, str, int] | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    parsed = urlsplit(raw)
    if not parsed.scheme or not parsed.netloc or not parsed.hostname:
        return None
    if parsed.username or parsed.password:
        return None
    if parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return (scheme, parsed.hostname.lower(), int(port))


def _host_header_hostname(value: str) -> str:
    raw = str(value or "").strip()
    if not raw or any(char in raw for char in "/\\@,"):
        return ""
    try:
        parsed = urlsplit(f"//{raw}")
        _port = parsed.port
    except ValueError:
        return ""
    return (parsed.hostname or "").strip().lower()


def _is_allowed_host_header(value: str) -> bool:
    return _host_header_hostname(value) in LOOPBACK_HOSTS


def _is_loopback_client(value: str) -> bool:
    host = str(value or "").strip().lower()
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _local_origins(port: int) -> list[str]:
    return [f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"]


def create_app(settings: ManagerSettings | None = None, dev_frontend_port: int | None = None) -> FastAPI:
    settings = settings or ManagerSettings.from_inputs()
    dev_frontend_port = dev_frontend_port if dev_frontend_port is not None else settings.dev_frontend_port
    runtime_db.init_db(task_context_root=str(settings.task_context_root), database_path=str(settings.database_path))
    startup_cleanup = runtime_db.cleanup_completed_processes(
        task_context_root=str(settings.task_context_root),
        database_path=str(settings.database_path),
        older_than_seconds=3600,
    )

    app = FastAPI(title="Local Codex Manager", version="0.1.0")
    app.state.settings = settings
    app.state.startup_cleanup = startup_cleanup
    cors_allow_origins = _local_origins(settings.port)
    if dev_frontend_port is not None:
        frontend_port = int(dev_frontend_port)
        cors_allow_origins.extend(_local_origins(frontend_port))
    app.state.cors_allow_origins = list(cors_allow_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_allow_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def enforce_localhost(request: Request, call_next):  # type: ignore[no-untyped-def]
        client_host = request.client.host if request.client else ""
        host_header = request.headers.get("host", "")
        if not _is_loopback_client(client_host):
            return _http_json(403, {"status": "FAIL", "error": "codexmgr only accepts loopback clients"})
        if not _is_allowed_host_header(host_header):
            return _http_json(403, {"status": "FAIL", "error": "codexmgr only accepts localhost Host headers"})
        if request.method.upper() in MUTATING_METHODS:
            origin = request.headers.get("origin", "")
            referer = request.headers.get("referer", "")
            if origin and not _is_allowed_origin(origin, app.state.cors_allow_origins):
                return _http_json(403, {"status": "FAIL", "error": "codexmgr rejected non-local Origin"})
            if referer:
                referer_origin = _origin_from_referer(referer)
                if not referer_origin or not _is_allowed_origin(referer_origin, app.state.cors_allow_origins):
                    return _http_json(403, {"status": "FAIL", "error": "codexmgr rejected non-local Referer"})
        return await call_next(request)

    def common() -> dict[str, str]:
        return {"task_context_root": str(settings.task_context_root), "database_path": str(settings.database_path)}

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "host": settings.host,
            "port": settings.port,
            "startup_cleanup": startup_cleanup,
        }

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        try:
            return runtime_db.settings_summary(settings)
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.get("/api/processes")
    def get_processes(status: str = "", parent_process_id: str = "") -> dict[str, Any]:
        return runtime_db.list_processes(**common(), status=status or None, parent_process_id=parent_process_id or None)

    @app.get("/api/processes/{process_id}")
    def get_process(process_id: str) -> dict[str, Any]:
        try:
            return runtime_db.get_process(process_id, **common())
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.post("/api/processes/register")
    async def post_register(request: Request) -> dict[str, Any]:
        payload = await request.json()
        try:
            return runtime_db.register_process(**common(), **payload)
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.post("/api/processes/{process_id}/heartbeat")
    async def post_heartbeat(process_id: str, request: Request) -> dict[str, Any]:
        payload = await request.json()
        try:
            return runtime_db.heartbeat(**common(), process_id=process_id, **payload)
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.get("/api/processes/{process_id}/progress")
    def get_progress(process_id: str) -> dict[str, Any]:
        return runtime_db.list_progress(**common(), process_id=process_id)

    @app.get("/api/processes/{process_id}/env")
    def get_env(process_id: str) -> dict[str, Any]:
        return runtime_db.get_process_env(process_id, **common())

    @app.get("/api/habit-runs")
    def get_habit_runs(process_id: str = "", task_no: str = "") -> dict[str, Any]:
        return runtime_db.list_habit_runs(**common(), process_id=process_id or None, task_no=task_no or None)

    @app.get("/api/habit-agents")
    def get_habit_agents(habit_run_id: str = "", process_id: str = "") -> dict[str, Any]:
        return runtime_db.list_habit_agents(
            **common(),
            habit_run_id=habit_run_id or None,
            process_id=process_id or None,
        )

    @app.get("/api/tasks")
    def get_tasks(status: str = "") -> dict[str, Any]:
        return runtime_db.list_tasks(**common(), status=status or None)

    @app.post("/api/tasks")
    async def post_task(request: Request) -> dict[str, Any]:
        payload = await request.json()
        try:
            return runtime_db.append_task(**common(), **payload)
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.get("/api/tasks/{queue_id}")
    def get_task(queue_id: str) -> dict[str, Any]:
        return runtime_db.get_task(queue_id, **common())

    @app.patch("/api/tasks/{queue_id}")
    async def patch_task(queue_id: str, request: Request) -> dict[str, Any]:
        try:
            return runtime_db.patch_task(queue_id, await request.json(), **common())
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.post("/api/tasks/{queue_id}/cancel")
    async def cancel_task(queue_id: str, request: Request) -> dict[str, Any]:
        payload = await _optional_json(request)
        return runtime_db.cancel_task(queue_id, **common(), reason=str(payload.get("reason") or "cancelled"))

    @app.post("/api/tasks/{queue_id}/requeue")
    async def requeue_task(queue_id: str, request: Request) -> dict[str, Any]:
        payload = await _optional_json(request)
        return runtime_db.requeue_task(queue_id, **common(), reason=str(payload.get("reason") or "requeued"))

    @app.post("/api/tasks/{queue_id}/assign")
    async def assign_task(queue_id: str, request: Request) -> dict[str, Any]:
        payload = await request.json()
        return runtime_db.assign_task(queue_id, **common(), **payload)

    @app.get("/api/results")
    def get_results() -> dict[str, Any]:
        return runtime_db.list_results(**common())

    @app.get("/api/results/{result_id}")
    def get_result(result_id: str) -> dict[str, Any]:
        return runtime_db.get_result(result_id, **common())

    @app.get("/api/tasks/{queue_id}/result")
    def get_task_result(queue_id: str) -> dict[str, Any]:
        try:
            return runtime_db.get_task_result(queue_id, **common())
        except Exception as exc:  # noqa: BLE001 - API boundary sanitizes errors.
            raise _safe_error(exc) from exc

    @app.post("/api/processes/{process_id}/commands")
    async def post_command(process_id: str, request: Request) -> dict[str, Any]:
        payload = await request.json()
        try:
            return runtime_db.add_control_command(**common(), target_process_id=process_id, **payload)
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.get("/api/processes/{process_id}/commands")
    def get_commands(process_id: str) -> dict[str, Any]:
        return runtime_db.list_commands(**common(), process_id=process_id)

    @app.get("/api/processes/{process_id}/commands/poll")
    def poll_command(process_id: str, role: str = "") -> dict[str, Any]:
        try:
            return runtime_db.poll_command(**common(), process_id=process_id, role=role or None)
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.post("/api/commands/{command_id}/ack")
    async def ack_command(command_id: str, request: Request) -> dict[str, Any]:
        payload = await _optional_json(request)
        try:
            return runtime_db.ack_command(**common(), process_id=_required_process_id(payload), command_id=command_id)
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.post("/api/commands/{command_id}/complete")
    async def complete_command(command_id: str, request: Request) -> dict[str, Any]:
        payload = await _optional_json(request)
        try:
            return runtime_db.complete_command(
                **common(),
                process_id=_required_process_id(payload),
                command_id=command_id,
                result=payload.get("result_json") or payload.get("result") or {},
            )
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.post("/api/commands/{command_id}/fail")
    async def fail_command(command_id: str, request: Request) -> dict[str, Any]:
        payload = await _optional_json(request)
        try:
            return runtime_db.fail_command(
                **common(),
                process_id=_required_process_id(payload),
                command_id=command_id,
                result=payload.get("result_json") or payload.get("result") or {},
            )
        except Exception as exc:  # noqa: BLE001
            raise _safe_error(exc) from exc

    @app.post("/api/commands/{command_id}/cancel")
    def cancel_command(command_id: str) -> dict[str, Any]:
        return runtime_db.cancel_command(**common(), command_id=command_id)

    @app.get("/api/events")
    def get_events(since_id: int = 0) -> dict[str, Any]:
        return runtime_db.list_events(**common(), since_id=since_id)

    return app


async def _optional_json(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _http_json(status_code: int, payload: dict[str, Any]):  # type: ignore[no-untyped-def]
    from starlette.responses import JSONResponse

    return JSONResponse(status_code=status_code, content=payload)


def _required_process_id(payload: dict[str, Any]) -> str:
    process_id = str(payload.get("process_id") or "").strip()
    if not process_id:
        raise ValueError("process_id is required")
    return process_id
