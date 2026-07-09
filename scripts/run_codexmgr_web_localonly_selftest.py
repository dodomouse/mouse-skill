#!/usr/bin/env python3
"""Selftest codexmgr web bind, local-only, and CORS boundaries."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from codexmgr_api_test_helpers import load_api_test_deps


deps = load_api_test_deps(
    script_path=Path(__file__).resolve(),
    fallback_env_var="CODEXMGR_WEB_SELFTEST_PY_FALLBACK",
)
create_app = deps.create_app
ConfigError = deps.ConfigError
ManagerSettings = deps.ManagerSettings
TestClient = deps.TestClient


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="codexmgr-web-") as raw:
        root = Path(raw) / "root"
        settings = ManagerSettings.from_inputs(task_context_root=str(root))
        if settings.host != "127.0.0.1":
            problems.append(f"default host is not localhost: {settings.host}")
        localhost_settings = ManagerSettings.from_inputs(task_context_root=str(root), host="localhost")
        if localhost_settings.host != "127.0.0.1":
            problems.append("localhost was not normalized to 127.0.0.1")
        try:
            ManagerSettings.from_inputs(task_context_root=str(root), host="0.0.0.0")
            problems.append("0.0.0.0 was not rejected")
        except ConfigError:
            pass
        try:
            ManagerSettings.from_inputs(task_context_root=str(root), port=70000)
            problems.append("invalid backend port was not rejected")
        except ConfigError:
            pass
        try:
            ManagerSettings.from_inputs(task_context_root=str(root), dev_frontend_port=70000)
            problems.append("invalid dev frontend port was not rejected")
        except ConfigError:
            pass
        app = create_app(settings)
        client = TestClient(
            app,
            client=("127.0.0.1", 50000),
            headers={"host": "127.0.0.1:8766"},
            raise_server_exceptions=False,
        )
        if client.get("/api/health").status_code != 200:
            problems.append("/api/health should be available to localhost")
        if client.get("/api/settings").status_code != 200:
            problems.append("/api/settings should be available to localhost without token")
        uppercase_host_client = TestClient(
            app,
            client=("127.0.0.1", 50000),
            headers={"host": "LOCALHOST:8766"},
            raise_server_exceptions=False,
        )
        if uppercase_host_client.get("/api/health").status_code != 200:
            problems.append("/api/health should accept case-insensitive localhost Host")
        ipv6_client = TestClient(
            app,
            client=("::1", 50000),
            headers={"host": "[::1]:8766"},
            raise_server_exceptions=False,
        )
        if ipv6_client.get("/api/health").status_code != 200:
            problems.append("/api/health should be available to IPv6 localhost")
        if client.get("/api/health", headers={"host": "evil.example:8766"}).status_code != 403:
            problems.append("/api/health accepted non-localhost Host header")
        remote_client = TestClient(
            app,
            client=("192.168.1.20", 50000),
            headers={"host": "127.0.0.1:8766"},
        )
        if remote_client.get("/api/settings").status_code != 403:
            problems.append("/api/settings accepted non-loopback client")
        local_origin_post = client.post(
            "/api/tasks",
            headers={"origin": "http://127.0.0.1:8766"},
            json={"title": "local origin", "description": "allowed"},
        )
        if local_origin_post.status_code != 200:
            problems.append("local Origin POST was rejected")
        evil_origin_post = client.post(
            "/api/tasks",
            headers={"origin": "http://evil.example"},
            json={"title": "evil origin", "description": "blocked"},
        )
        if evil_origin_post.status_code != 403:
            problems.append("evil Origin POST was not rejected")
        evil_referer_post = client.post(
            "/api/tasks",
            headers={"referer": "http://evil.example/attack"},
            json={"title": "evil referer", "description": "blocked"},
        )
        if evil_referer_post.status_code != 403:
            problems.append("evil Referer POST was not rejected")
        dev_settings = ManagerSettings.from_inputs(task_context_root=str(root), dev_frontend_port=5173)
        dev_app = create_app(dev_settings)
        origins = set(dev_app.state.cors_allow_origins)
        expected_dev_origins = {"http://127.0.0.1:5173", "http://localhost:5173"}
        if not expected_dev_origins.issubset(origins):
            problems.append(f"dev CORS origins missing: {origins}")
        if "http://127.0.0.1:9999" in origins or "*" in origins:
            problems.append(f"unsafe CORS origin allowed: {origins}")
        base_origins = set(app.state.cors_allow_origins)
        if "http://127.0.0.1:5173" in base_origins:
            problems.append("dev CORS origin enabled without explicit dev_frontend_port")
        dev_client = TestClient(
            dev_app,
            client=("127.0.0.1", 50000),
            headers={"host": "127.0.0.1:8766"},
        )
        dev_origin_post = dev_client.post(
            "/api/tasks",
            headers={"origin": "http://127.0.0.1:5173"},
            json={"title": "dev origin", "description": "allowed"},
        )
        if dev_origin_post.status_code != 200:
            problems.append("explicit dev frontend Origin POST was rejected")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
