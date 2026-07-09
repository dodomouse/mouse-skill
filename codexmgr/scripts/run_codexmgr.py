#!/usr/bin/env python3
"""Run the local-only Codex Manager FastAPI server."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.config import ManagerSettings  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run local-only codexmgr backend")
    parser.add_argument("--task-context-root", default=None)
    parser.add_argument("--codexmgr-db", "--database", dest="database_path", default=None)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--serve-frontend", action="store_true", help="serve codexmgr/frontend/dist if it already exists")
    parser.add_argument("--dev-frontend-port", type=int, default=None, help="allow local Vite dev origin on this port")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = ManagerSettings.from_inputs(
            task_context_root=args.task_context_root,
            database_path=args.database_path,
            host=args.host,
            port=args.port,
            dev_frontend_port=args.dev_frontend_port,
        )
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2, sort_keys=True), file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "status": "starting",
                "host": settings.host,
                "port": settings.port,
                "database_path": str(settings.database_path),
                "task_context_root": str(settings.task_context_root),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    from codexmgr.app import create_app
    import uvicorn

    app = create_app(settings)
    if args.serve_frontend:
        dist = ROOT / "frontend" / "dist"
        if dist.exists():
            from starlette.staticfiles import StaticFiles

            app.mount("/", StaticFiles(directory=dist, html=True), name="codexmgr-frontend")
        else:
            print(
                json.dumps(
                    {
                        "status": "frontend_not_served",
                        "reason": "codexmgr/frontend/dist does not exist; run npm run build manually if needed",
                        "dist": str(dist),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
