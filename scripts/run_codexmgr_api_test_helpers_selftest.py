#!/usr/bin/env python3
"""Selftest codexmgr API TestClient dependency helper behavior."""

from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from typing import Any, Callable

from codexmgr_api_test_helpers import (
    REQUIRE_API_TEST_DEPS_ENV,
    load_api_test_deps,
    load_api_test_deps_from_importers,
)


FALLBACK_ENV = "CODEXMGR_API_HELPER_SELFTEST_FALLBACK"


def capture_exit(func: Callable[[], Any]) -> tuple[int | None, str]:
    buffer = StringIO()
    with redirect_stdout(buffer):
        try:
            func()
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
            return code, buffer.getvalue()
    return None, buffer.getvalue()


def with_env(overrides: dict[str, str | None], func: Callable[[], Any]) -> tuple[int | None, str]:
    previous = {key: os.environ.get(key) for key in overrides}
    try:
        for key, value in overrides.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        return capture_exit(func)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def external_missing_importer() -> Any:
    raise ModuleNotFoundError("No module named 'fastapi'", name="fastapi")


def internal_missing_importer() -> tuple[Any, Any, Any]:
    raise ImportError("synthetic codexmgr internal failure", name="codexmgr.synthetic")


def dummy_test_client_importer() -> object:
    return object()


def dummy_internal_importer() -> tuple[str, str, str]:
    return "create_app", "ManagerSettings", "ConfigError"


def synthetic_load(
    *,
    test_client_importer: Callable[[], Any],
    internal_importer: Callable[[], tuple[Any, Any, Any]],
) -> Any:
    return load_api_test_deps_from_importers(
        script_path=Path(__file__).resolve(),
        fallback_env_var=FALLBACK_ENV,
        test_client_importer=test_client_importer,
        internal_importer=internal_importer,
    )


def run_selftest() -> list[str]:
    problems: list[str] = []

    code, output = with_env(
        {REQUIRE_API_TEST_DEPS_ENV: None, FALLBACK_ENV: "1"},
        lambda: synthetic_load(
            test_client_importer=external_missing_importer,
            internal_importer=dummy_internal_importer,
        ),
    )
    if code != 0 or not output.startswith("SKIP codexmgr API TestClient dependencies missing: fastapi"):
        problems.append(f"external dependency missing should SKIP with exit 0, got code={code} output={output!r}")

    code, output = with_env(
        {REQUIRE_API_TEST_DEPS_ENV: "1", FALLBACK_ENV: "1"},
        lambda: synthetic_load(
            test_client_importer=external_missing_importer,
            internal_importer=dummy_internal_importer,
        ),
    )
    if code != 1 or not output.startswith("FAIL codexmgr API TestClient dependencies missing: fastapi"):
        problems.append(f"strict external dependency missing should FAIL with exit 1, got code={code} output={output!r}")

    code, output = with_env(
        {REQUIRE_API_TEST_DEPS_ENV: None, FALLBACK_ENV: "1"},
        lambda: synthetic_load(
            test_client_importer=dummy_test_client_importer,
            internal_importer=internal_missing_importer,
        ),
    )
    if code != 1 or not output.startswith("FAIL codexmgr internal import failed: codexmgr.synthetic"):
        problems.append(f"internal ImportError should FAIL with exit 1, got code={code} output={output!r}")

    deps = synthetic_load(
        test_client_importer=dummy_test_client_importer,
        internal_importer=dummy_internal_importer,
    )
    if deps.create_app != "create_app" or deps.ManagerSettings != "ManagerSettings" or deps.ConfigError != "ConfigError":
        problems.append("synthetic successful imports returned unexpected dependency object")

    return problems


def run_real_dependency_load() -> tuple[str, list[str]]:
    problems: list[str] = []
    code, output = with_env(
        {FALLBACK_ENV: "1"},
        lambda: load_api_test_deps(script_path=Path(__file__).resolve(), fallback_env_var=FALLBACK_ENV),
    )
    if code == 0 and output.startswith("SKIP codexmgr API TestClient dependencies missing:"):
        if os.environ.get(REQUIRE_API_TEST_DEPS_ENV) == "1":
            return "FAIL", ["real dependency load skipped while strict API deps mode is enabled"]
        return "SKIP", []
    if code is not None:
        return "FAIL", [f"real dependency load exited with code={code} output={output!r}"]

    real_deps = load_api_test_deps(script_path=Path(__file__).resolve(), fallback_env_var=FALLBACK_ENV)
    for attr in ("create_app", "ManagerSettings", "TestClient", "ConfigError"):
        if getattr(real_deps, attr, None) is None:
            problems.append(f"real dependency load missing {attr}")
    return ("PASS" if not problems else "FAIL"), problems


def main() -> int:
    synthetic_problems = run_selftest()
    synthetic_status = "PASS" if not synthetic_problems else "FAIL"
    real_status, real_problems = run_real_dependency_load()
    problems = [*synthetic_problems, *real_problems]

    if synthetic_status == "FAIL" or real_status == "FAIL":
        status = "FAIL"
    elif real_status == "SKIP":
        status = "SKIP"
    else:
        status = "PASS"

    if status == "SKIP":
        print("SKIP codexmgr API test helpers selftest: real dependency load skipped; synthetic coverage passed")
    else:
        print(f"{status} codexmgr API test helpers selftest")
    print(
        json.dumps(
            {
                "status": status,
                "synthetic_status": synthetic_status,
                "real_dependency_load": real_status,
                "problems": problems,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 1 if status == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
