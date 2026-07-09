#!/usr/bin/env python3
"""Shared helpers for codexmgr API TestClient selftests."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Callable


ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "codexmgr" / "backend"
INSTALL_HINT = 'python3 -m pip install -e "codexmgr/backend[test]"'
REQUIRE_API_TEST_DEPS_ENV = "CODEXMGR_REQUIRE_API_TEST_DEPS"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@dataclass(frozen=True)
class ApiTestDeps:
    create_app: Any
    ManagerSettings: Any
    TestClient: Any
    ConfigError: Any | None = None


def _import_test_client() -> Any:
    from fastapi.testclient import TestClient  # noqa: PLC0415

    return TestClient


def _import_codexmgr_api() -> tuple[Any, Any, Any]:
    from codexmgr.app import create_app  # noqa: PLC0415
    from codexmgr.config import ConfigError, ManagerSettings  # noqa: PLC0415

    return create_app, ManagerSettings, ConfigError


def load_api_test_deps(*, script_path: str | Path, fallback_env_var: str) -> ApiTestDeps:
    """Load FastAPI TestClient dependencies or exit with a deterministic skip/fail."""

    return load_api_test_deps_from_importers(
        script_path=script_path,
        fallback_env_var=fallback_env_var,
        test_client_importer=_import_test_client,
        internal_importer=_import_codexmgr_api,
    )


def load_api_test_deps_from_importers(
    *,
    script_path: str | Path,
    fallback_env_var: str,
    test_client_importer: Callable[[], Any],
    internal_importer: Callable[[], tuple[Any, Any, Any]],
) -> ApiTestDeps:
    try:
        TestClient = test_client_importer()
    except ImportError as exc:
        _rerun_with_windows_launcher(script_path=script_path, fallback_env_var=fallback_env_var)
        _exit_missing_api_test_deps(exc)

    try:
        create_app, ManagerSettings, ConfigError = internal_importer()
    except ImportError as exc:
        _exit_internal_import_error(exc)

    return ApiTestDeps(
        create_app=create_app,
        ManagerSettings=ManagerSettings,
        TestClient=TestClient,
        ConfigError=ConfigError,
    )


def _rerun_with_windows_launcher(*, script_path: str | Path, fallback_env_var: str) -> None:
    if os.name != "nt" or os.environ.get(fallback_env_var):
        return
    env = os.environ.copy()
    env[fallback_env_var] = "1"
    try:
        completed = subprocess.run(
            ["py", "-3", str(Path(script_path)), *sys.argv[1:]],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
            env=env,
        )
    except OSError:
        return
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    raise SystemExit(completed.returncode)


def _exit_missing_api_test_deps(exc: ImportError) -> None:
    required = os.environ.get(REQUIRE_API_TEST_DEPS_ENV) == "1"
    status = "FAIL" if required else "SKIP"
    missing = getattr(exc, "name", None) or exc.__class__.__name__
    print(f'{status} codexmgr API TestClient dependencies missing: {missing}; install with {INSTALL_HINT}')
    print(
        json.dumps(
            {
                "status": status,
                "missing_dependency": missing,
                "install_hint": INSTALL_HINT,
                "require_env": REQUIRE_API_TEST_DEPS_ENV,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    raise SystemExit(1 if required else 0) from exc


def _exit_internal_import_error(exc: ImportError) -> None:
    missing = getattr(exc, "name", None) or exc.__class__.__name__
    print(f"FAIL codexmgr internal import failed: {missing}")
    print(
        json.dumps(
            {
                "status": "FAIL",
                "missing_dependency": missing,
                "error": str(exc),
                "reason": "codexmgr internal imports must not be skipped as optional API test dependencies",
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    raise SystemExit(1) from exc
