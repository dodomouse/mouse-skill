#!/usr/bin/env python3
"""Validate repository Python scripts are UTF-8 text and compile cleanly."""

from __future__ import annotations

import py_compile
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir


ROOT = Path(__file__).resolve().parents[1]


def iter_python_files() -> list[Path]:
    try:
        tracked = subprocess.run(
            ["git", "ls-files", "*.py"],
            cwd=ROOT,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        untracked = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard", "*.py"],
            cwd=ROOT,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return sorted(
            path
            for path in ROOT.rglob("*.py")
            if path.is_file()
            and ".git" not in path.parts
            and "codex_context" not in path.parts
            and "codex_artifact" not in path.parts
        )
    repo_paths = [rel for rel in [*tracked.stdout.splitlines(), *untracked.stdout.splitlines()] if rel]
    return sorted({path for rel in repo_paths if (path := ROOT / rel).is_file()})


def main() -> int:
    failures: list[str] = []
    python_files = iter_python_files()
    compile_parent = Path(gettempdir()).resolve()
    if compile_parent == ROOT or ROOT in compile_parent.parents:
        print("FAIL: Python compile temporary directory resolves inside the repository")
        print(f"- temporary root: {compile_parent}")
        return 1
    # PYTHONDONTWRITEBYTECODE only disables implicit import caches.  An
    # explicit py_compile.compile() still writes its output, so always direct
    # compile artifacts to an owned temporary directory outside the repo.
    with TemporaryDirectory(
        prefix="wuyong-python-compile-", dir=compile_parent
    ) as temporary:
        compile_root = Path(temporary)
        for index, path in enumerate(python_files):
            rel = path.relative_to(ROOT).as_posix()
            data = path.read_bytes()
            if b"\0" in data:
                failures.append(f"{rel}: contains null bytes")
                continue
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as exc:
                failures.append(f"{rel}: not valid UTF-8 ({exc})")
                continue
            try:
                py_compile.compile(
                    str(path),
                    cfile=str(compile_root / f"{index}.pyc"),
                    dfile=rel,
                    doraise=True,
                )
            except py_compile.PyCompileError as exc:
                message = str(exc).splitlines()[0]
                failures.append(f"{rel}: compile failed ({message})")

    if failures:
        print("FAIL: Python script encoding integrity check failed")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print(f"PASS: checked {len(python_files)} Python scripts for UTF-8 and compile integrity")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
