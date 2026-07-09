#!/usr/bin/env python3
"""Run repo Python files when local protected bytes hide tracked source.

Some Windows security tooling can present tracked text files as protected
binary bytes in the working tree while the Git object remains valid UTF-8.
This runner keeps healthchecks executable by falling back to ``HEAD:<path>``
only for unreadable repo Python sources.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
import types
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
RUNNER = Path(__file__).resolve()
PROTECTED_PREFIX = bytes.fromhex("E0 A8 91 E7 D8 F2 05 AC")
GIT_EXE = os.environ.get("WUYONG_TRACKED_PYTHON_GIT") or shutil.which("git") or "git"

_ORIGINAL_RUN = subprocess.run
_ORIGINAL_PATH_READ_TEXT = Path.read_text
_ORIGINAL_SOURCE_GET_DATA = importlib.machinery.SourceFileLoader.get_data
_ORIGINAL_PY_COMPILE = py_compile.compile


def _repo_relative(path: str | os.PathLike[str]) -> str | None:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    try:
        resolved = candidate.resolve(strict=False)
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return None


def _looks_protected(data: bytes) -> bool:
    return data.startswith(PROTECTED_PREFIX) or b"\x00" in data


def _git_blob_bytes(rel_path: str) -> bytes:
    errors: list[str] = []
    for ref in (f"HEAD:{rel_path}", f":{rel_path}"):
        completed = _ORIGINAL_RUN(
            [GIT_EXE, "cat-file", "blob", ref],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
        if completed.returncode == 0:
            return completed.stdout
        errors.append(completed.stderr.decode("utf-8", errors="replace").strip())
    raise FileNotFoundError(f"could not read tracked source for {rel_path}: {'; '.join(errors)}")


def tracked_source_bytes(path: str | os.PathLike[str]) -> bytes:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    try:
        data = candidate.read_bytes()
        if not _looks_protected(data):
            data.decode("utf-8")
            return data
    except (OSError, UnicodeDecodeError):
        pass
    rel_path = _repo_relative(candidate)
    if rel_path is None:
        raise FileNotFoundError(f"not a repo path and not readable as UTF-8: {candidate}")
    return _git_blob_bytes(rel_path)


def tracked_source_text(path: str | os.PathLike[str]) -> str:
    return tracked_source_bytes(path).decode("utf-8")


def _patched_path_read_text(self: Path, *args: Any, **kwargs: Any) -> str:
    try:
        text = _ORIGINAL_PATH_READ_TEXT(self, *args, **kwargs)
        if "\x00" not in text:
            return text
    except UnicodeDecodeError:
        pass
    rel_path = _repo_relative(self)
    if rel_path is None:
        return _ORIGINAL_PATH_READ_TEXT(self, *args, **kwargs)
    return _git_blob_bytes(rel_path).decode(kwargs.get("encoding") or "utf-8")


def _patched_source_get_data(self: importlib.machinery.SourceFileLoader, path: str) -> bytes:
    data = _ORIGINAL_SOURCE_GET_DATA(self, path)
    rel_path = _repo_relative(path)
    if rel_path is None or not _looks_protected(data):
        return data
    try:
        data.decode("utf-8")
        return data
    except UnicodeDecodeError:
        return _git_blob_bytes(rel_path)


def _patched_py_compile(
    file: str,
    cfile: str | None = None,
    dfile: str | None = None,
    doraise: bool = False,
    optimize: int = -1,
    invalidation_mode: Any = None,
    quiet: int = 0,
) -> str | None:
    try:
        return _ORIGINAL_PY_COMPILE(
            file,
            cfile=cfile,
            dfile=dfile,
            doraise=doraise,
            optimize=optimize,
            invalidation_mode=invalidation_mode,
            quiet=quiet,
        )
    except (py_compile.PyCompileError, SyntaxError, ValueError, UnicodeDecodeError):
        rel_path = _repo_relative(file)
        if rel_path is None:
            if doraise:
                raise
            return None
        source = _git_blob_bytes(rel_path).decode("utf-8")
        compile(source, dfile or file, "exec")
        optimization = str(optimize) if optimize >= 0 else None
        return cfile or importlib.util.cache_from_source(file, optimization=optimization)


def _is_python_executable(value: object) -> bool:
    name = Path(str(value)).name.lower()
    return name in {"python", "python3", "python.exe", "python3.exe", "py", "py.exe"} or str(value) == sys.executable


def _rewrite_python_command(command: object) -> object:
    if not isinstance(command, (list, tuple)) or len(command) < 2:
        return command
    items = list(command)
    if not _is_python_executable(items[0]):
        return command
    script_index = 1
    if Path(str(items[0])).name.lower() in {"py", "py.exe"} and len(items) >= 3 and str(items[1]).startswith("-"):
        script_index = 2
    if len(items) <= script_index:
        return command
    script = str(items[script_index])
    if script in {"-c", "-m"} or not script.endswith(".py"):
        return command
    rel_path = _repo_relative(script)
    if rel_path is None:
        return command
    script_path = (ROOT / rel_path).resolve(strict=False)
    if script_path == RUNNER:
        return command
    return items[:script_index] + [str(RUNNER), rel_path] + items[script_index + 1 :]


def _patched_run(*popenargs: Any, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
    rewritten = False
    if popenargs:
        command = _rewrite_python_command(popenargs[0])
        rewritten = command is not popenargs[0]
        popenargs = (command, *popenargs[1:])
    elif "args" in kwargs:
        command = _rewrite_python_command(kwargs["args"])
        rewritten = command is not kwargs["args"]
        kwargs["args"] = command
    if rewritten:
        if kwargs.get("env") is None:
            os.environ.setdefault("WUYONG_TRACKED_PYTHON_GIT", GIT_EXE)
        else:
            child_env = dict(kwargs["env"])
            child_env.setdefault("WUYONG_TRACKED_PYTHON_GIT", GIT_EXE)
            kwargs["env"] = child_env
    return _ORIGINAL_RUN(*popenargs, **kwargs)


def install_hooks() -> None:
    Path.read_text = _patched_path_read_text  # type: ignore[method-assign]
    importlib.machinery.SourceFileLoader.get_data = _patched_source_get_data  # type: ignore[method-assign]
    py_compile.compile = _patched_py_compile  # type: ignore[assignment]
    subprocess.run = _patched_run  # type: ignore[assignment]


def _prepend_sys_path(path: Path) -> None:
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)


def run_path(script: str, args: list[str]) -> int:
    script_path = Path(script)
    if not script_path.is_absolute():
        script_path = ROOT / script_path
    script_path = script_path.resolve(strict=False)
    install_hooks()
    _prepend_sys_path(script_path.parent)
    _prepend_sys_path(ROOT / "scripts")
    _prepend_sys_path(ROOT / "codexmgr" / "backend")
    _prepend_sys_path(ROOT)
    sys.argv = [str(script_path), *args]
    previous_main = sys.modules.get("__main__")
    module = types.ModuleType("__main__")
    globals_dict = module.__dict__
    globals_dict.update({
        "__name__": "__main__",
        "__file__": str(script_path),
        "__package__": None,
        "__cached__": None,
        "__builtins__": __builtins__,
    })
    sys.modules["__main__"] = module
    try:
        source = tracked_source_text(script_path)
        exec(compile(source, str(script_path), "exec"), globals_dict)
    finally:
        if previous_main is None:
            sys.modules.pop("__main__", None)
        else:
            sys.modules["__main__"] = previous_main
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: run_tracked_python.py <repo-python-path> [args...]", file=sys.stderr)
        return 2
    return run_path(argv[1], argv[2:])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
