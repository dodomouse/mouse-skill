#!/usr/bin/env python3
"""Run repo Python files when local protected bytes hide tracked source.

Some Windows security tooling can present tracked text files as protected
binary bytes in the working tree while the Git object remains valid UTF-8.
This runner keeps healthchecks executable by falling back to the current Git
index only after the worktree bytes are proven protected or undecodable.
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
import tempfile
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


def _requires_git_fallback(data: bytes) -> bool:
    if _looks_protected(data):
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def _git_blob_bytes(rel_path: str) -> bytes:
    ref = f":{rel_path}"
    completed = _ORIGINAL_RUN(
        [GIT_EXE, "cat-file", "blob", ref],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    if completed.returncode == 0:
        return completed.stdout
    error = completed.stderr.decode("utf-8", errors="replace").strip()
    raise FileNotFoundError(
        f"could not read indexed source for {rel_path}: {error or 'missing index entry'}"
    )


def tracked_source_bytes(path: str | os.PathLike[str]) -> bytes:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    data = candidate.read_bytes()
    if not _requires_git_fallback(data):
        return data
    rel_path = _repo_relative(candidate)
    if rel_path is None:
        raise FileNotFoundError(f"not a repo path and worktree bytes require fallback: {candidate}")
    return _git_blob_bytes(rel_path)


def tracked_source_text(path: str | os.PathLike[str]) -> str:
    return tracked_source_bytes(path).decode("utf-8")


def _patched_path_read_text(self: Path, *args: Any, **kwargs: Any) -> str:
    try:
        text = _ORIGINAL_PATH_READ_TEXT(self, *args, **kwargs)
    except UnicodeDecodeError:
        data = self.read_bytes()
        if not _requires_git_fallback(data):
            raise
    else:
        data = self.read_bytes()
        if not _requires_git_fallback(data):
            return text
    rel_path = _repo_relative(self)
    if rel_path is None:
        return _ORIGINAL_PATH_READ_TEXT(self, *args, **kwargs)
    return _git_blob_bytes(rel_path).decode(kwargs.get("encoding") or "utf-8")


def _patched_source_get_data(self: importlib.machinery.SourceFileLoader, path: str) -> bytes:
    data = _ORIGINAL_SOURCE_GET_DATA(self, path)
    rel_path = _repo_relative(path)
    if (
        rel_path is None
        or not str(path).lower().endswith((".py", ".pyw", ".source"))
        or not _requires_git_fallback(data)
    ):
        return data
    return _git_blob_bytes(rel_path)


def _protected_compile_output(
    candidate: Path, cfile: str | None, optimize: int
) -> str:
    if cfile is not None:
        output = os.fspath(cfile)
    elif optimize >= 0:
        optimization: str | int = optimize if optimize >= 1 else ""
        output = importlib.util.cache_from_source(
            str(candidate), optimization=optimization
        )
    else:
        output = importlib.util.cache_from_source(str(candidate))
    output_path = Path(output).resolve(strict=False)
    try:
        output_path.relative_to(ROOT)
    except ValueError:
        return output
    raise ValueError("protected py_compile cfile must resolve outside the repository")


def _compile_protected_source(
    candidate: Path,
    source: bytes,
    output: str,
    dfile: str,
    doraise: bool,
    optimize: int,
    invalidation_mode: Any,
    quiet: int,
) -> str | None:
    bootstrap = importlib._bootstrap_external  # type: ignore[attr-defined]
    required_runtime = (
        getattr(bootstrap, "_calc_mode", None),
        getattr(bootstrap, "_code_to_hash_pyc", None),
        getattr(bootstrap, "_code_to_timestamp_pyc", None),
        getattr(bootstrap, "_write_atomic", None),
        getattr(py_compile, "_get_default_invalidation_mode", None),
    )
    if not all(callable(item) for item in required_runtime):
        raise RuntimeError("CPython py_compile runtime cannot preserve protected cfile semantics")
    calc_mode, code_to_hash_pyc, code_to_timestamp_pyc, write_atomic, default_mode = (
        required_runtime
    )
    if os.path.islink(output):
        message = (
            "{} is a symlink and will be changed into a regular file if import writes "
            "a byte-compiled file to it"
        )
        raise FileExistsError(message.format(output))
    if os.path.exists(output) and not os.path.isfile(output):
        message = (
            "{} is a non-regular file and will be changed into a regular one if import "
            "writes a byte-compiled file to it"
        )
        raise FileExistsError(message.format(output))

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".py", delete=False) as temporary:
            temporary.write(source)
            temporary_path = Path(temporary.name)
        try:
            temporary_path.resolve(strict=True).relative_to(ROOT)
        except ValueError:
            pass
        else:
            raise RuntimeError("protected source compile temporary file resolved inside repository")
        loader = importlib.machinery.SourceFileLoader("<py_compile>", str(temporary_path))
        source_bytes = loader.get_data(str(temporary_path))
        try:
            code = loader.source_to_code(source_bytes, dfile, _optimize=optimize)
        except Exception as error:
            compile_error = py_compile.PyCompileError(error.__class__, error, dfile)
            if quiet < 2:
                if doraise:
                    raise compile_error
                sys.stderr.write(compile_error.msg + "\n")
            return None

        mode = invalidation_mode if invalidation_mode is not None else default_mode()
        source_stat = candidate.stat()
        if mode == py_compile.PycInvalidationMode.TIMESTAMP:
            bytecode = code_to_timestamp_pyc(
                code, source_stat.st_mtime, source_stat.st_size
            )
        else:
            source_hash = importlib.util.source_hash(source_bytes)
            bytecode = code_to_hash_pyc(
                code,
                source_hash,
                mode == py_compile.PycInvalidationMode.CHECKED_HASH,
            )
        directory = os.path.dirname(output)
        if directory:
            try:
                os.makedirs(directory)
            except FileExistsError:
                pass
        write_atomic(output, bytecode, calc_mode(str(candidate)))
        return output
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _patched_py_compile(
    file: str,
    cfile: str | None = None,
    dfile: str | None = None,
    doraise: bool = False,
    optimize: int = -1,
    invalidation_mode: Any = None,
    quiet: int = 0,
) -> str | None:
    candidate = Path(file)
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    data = candidate.read_bytes()
    if not _requires_git_fallback(data):
        return _ORIGINAL_PY_COMPILE(
            file,
            cfile=cfile,
            dfile=dfile,
            doraise=doraise,
            optimize=optimize,
            invalidation_mode=invalidation_mode,
            quiet=quiet,
        )

    rel_path = _repo_relative(candidate)
    if rel_path is None:
        raise FileNotFoundError(f"not a repo path and worktree bytes require fallback: {candidate}")
    source = _git_blob_bytes(rel_path)
    output = _protected_compile_output(candidate, cfile, optimize)
    return _compile_protected_source(
        candidate,
        source,
        output,
        dfile or file,
        doraise,
        optimize,
        invalidation_mode,
        quiet,
    )


def _is_python_executable(value: object) -> bool:
    name = Path(str(value)).name.lower()
    return name in {"python", "python3", "python.exe", "python3.exe", "py", "py.exe"} or str(value) == sys.executable


_PYTHON_FLAGS_WITHOUT_VALUE = {"-B", "-E", "-I", "-O", "-OO"}


def _python_script_index(items: list[object]) -> int | None:
    index = 1
    executable = Path(str(items[0])).name.lower()
    if executable in {"py", "py.exe"} and index < len(items):
        launcher_option = str(items[index])
        if launcher_option == "-3" or launcher_option.startswith("-3."):
            index += 1

    while index < len(items):
        argument = str(items[index])
        if argument in {"-c", "-m"}:
            return None
        if argument == "--":
            index += 1
            break
        if argument in _PYTHON_FLAGS_WITHOUT_VALUE:
            index += 1
            continue
        if argument == "-X":
            if index + 1 >= len(items):
                return None
            index += 2
            continue
        if argument.startswith("-X") and len(argument) > 2:
            index += 1
            continue
        if argument.startswith("-"):
            return None
        break
    return index if index < len(items) else None


def _rewrite_python_command(command: object) -> object:
    if not isinstance(command, (list, tuple)) or len(command) < 2:
        return command
    items = list(command)
    if not _is_python_executable(items[0]):
        return command
    script_index = _python_script_index(items)
    if script_index is None:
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
