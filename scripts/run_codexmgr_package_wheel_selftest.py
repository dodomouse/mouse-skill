#!/usr/bin/env python3
"""Verify codexmgr schema and migration SQL files are present in built wheels."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "codexmgr" / "backend"
REQUIRE_ENV = "CODEXMGR_REQUIRE_PACKAGE_WHEEL"
REQUIRED_MEMBERS = {
    "codexmgr/schema.sql",
    "codexmgr/migrations/001_init.sql",
}
TAIL_LIMIT = 2000


def required() -> bool:
    return os.environ.get(REQUIRE_ENV) == "1"


def emit(status: str, problems: list[str], *, wheel: str | None = None) -> int:
    message = "wheel contains codexmgr schema package data"
    if status == "SKIP":
        message = "wheel build prerequisites unavailable"
    elif status == "FAIL":
        message = "wheel package data check failed"
    print(f"STATUS={status} codexmgr package wheel selftest: {message}", flush=True)
    print(
        json.dumps(
            {
                "status": status,
                "problems": problems,
                "required_members": sorted(REQUIRED_MEMBERS),
                "wheel": wheel,
                "strict_env": REQUIRE_ENV,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    if status == "FAIL":
        return 1
    return 0


def skip_or_fail(problem: str) -> int:
    return emit("FAIL" if required() else "SKIP", [problem])


def candidate_python_executables() -> list[str]:
    seen: set[str] = set()
    candidates: list[str] = []
    for executable in (sys.executable, "python3.12", "python3.11", "python3.10", "python3"):
        resolved = shutil.which(executable) if executable != sys.executable else executable
        if resolved and resolved not in seen:
            seen.add(resolved)
            candidates.append(resolved)
    return candidates


def python_version(executable: str) -> tuple[int, int, int] | None:
    completed = subprocess.run(
        [
            executable,
            "-c",
            "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')",
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        return None
    try:
        major, minor, micro = completed.stdout.strip().split(".", 2)
    except ValueError:
        return None
    return (int(major), int(minor), int(micro))


def select_build_python() -> str | None:
    for executable in candidate_python_executables():
        version = python_version(executable)
        if version and version >= (3, 10, 0) and pip_available(executable):
            return executable
    return None


def pip_available(executable: str) -> bool:
    completed = subprocess.run(
        [executable, "-m", "pip", "--version"],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    return completed.returncode == 0


def looks_like_missing_build_capability(output: str) -> bool:
    lowered = output.lower()
    markers = (
        "no module named pip",
        "invalid command 'bdist_wheel'",
        "no module named 'wheel'",
        "no module named wheel",
        "error: invalid command 'bdist_wheel'",
    )
    return any(marker in lowered for marker in markers)


def main() -> int:
    if not (BACKEND / "pyproject.toml").exists():
        return emit("FAIL", [f"missing backend pyproject.toml: {BACKEND / 'pyproject.toml'}"])
    build_python = select_build_python()
    if not build_python:
        return skip_or_fail("no Python >=3.10 with pip is available for codexmgr wheel build")

    with tempfile.TemporaryDirectory(prefix="codexmgr-wheel-") as tmp:
        tmp_root = Path(tmp)
        source_dir = tmp_root / "backend-src"
        wheel_dir = tmp_root / "wheelhouse"
        wheel_dir.mkdir()
        shutil.copytree(
            BACKEND,
            source_dir,
            ignore=shutil.ignore_patterns("build", "*.egg-info", "__pycache__", ".pytest_cache"),
        )
        command = [
            build_python,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "--no-build-isolation",
            str(source_dir),
            "-w",
            str(wheel_dir),
        ]
        completed = subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        output = "\n".join(part for part in (completed.stdout, completed.stderr) if part)
        if completed.returncode != 0:
            problem = f"pip wheel failed with exit {completed.returncode}: {output[-TAIL_LIMIT:]}"
            if looks_like_missing_build_capability(output):
                return skip_or_fail(problem)
            return emit("FAIL", [problem])

        wheels = sorted(wheel_dir.glob("*.whl"))
        if len(wheels) != 1:
            return emit("FAIL", [f"expected exactly one wheel, found {[path.name for path in wheels]}"])
        wheel = wheels[0]
        try:
            with zipfile.ZipFile(wheel) as archive:
                members = set(archive.namelist())
        except zipfile.BadZipFile as exc:
            return emit("FAIL", [f"built wheel is not a valid zip archive: {exc}"], wheel=wheel.name)

        missing = sorted(REQUIRED_MEMBERS.difference(members))
        if missing:
            return emit("FAIL", [f"wheel missing package data members: {missing}"], wheel=wheel.name)
        return emit("PASS", [], wheel=wheel.name)


if __name__ == "__main__":
    raise SystemExit(main())
