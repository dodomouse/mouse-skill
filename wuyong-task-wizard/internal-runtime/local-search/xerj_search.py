#!/usr/bin/env python3
"""Bounded, ephemeral XERJ source retrieval through a verified installation."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from functools import lru_cache
import hashlib
import fnmatch
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import threading
import time
from typing import Any
import uuid

ADAPTER_VERSION = "1.0.0"
WIZARD = Path(__file__).resolve().parents[2]
MAX_FILES = 128
MAX_BYTES = 4 * 1024 * 1024
MAX_FILE_BYTES = 256 * 1024
MAX_ENTRIES = 4096
SOURCE_SUFFIXES = frozenset(".py .rs .js .mjs .cjs .ts .tsx .jsx .java .kt .go .c .h .cpp .hpp .cs .rb .php .swift .scala .sh .ps1 .sql .md .rst .txt .toml .yaml .yml .json .source .vue .svelte .html .css".split())
SKIP_DIRS = frozenset({"node_modules", "target", "dist", "build", "vendor", "__pycache__", "codex_context", "codex_artifact", "3rd-project"})
SENSITIVE_NAME = re.compile(r"(?:^|[._-])(?:secrets?|credentials?|passwords?|private[-_]?keys?|tokens?)(?:[._-]|$)", re.I)
SENSITIVE_CONTENT = re.compile(
    rb"-----BEGIN (?:[A-Z ]*PRIVATE KEY|OPENSSH)"
    rb"|(?<![A-Za-z0-9_])['\"]?(?:[A-Za-z0-9]+[_-])*(?:api[_-]?key|password|passwd|secret|access[_-]?token|auth[_-]?token|authorization)['\"]?"
    rb"\s*[:=]\s*(?:['\"][^'\"\r\n]+['\"]|[^\s,'\"}\]#]+)"
    rb"|\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16})\b",
    re.I,
)


class SearchError(RuntimeError):
    pass


class BoundaryError(SearchError):
    pass


class CleanupError(SearchError):
    pass


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise SearchError("local search support module is unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _direct(path: Path, root: Path, *, exists: bool = True) -> Path:
    lexical = Path(os.path.abspath(path))
    try:
        parts = lexical.relative_to(root).parts
    except ValueError as exc:
        raise SearchError("source or artifact path escapes workspace") from exc
    current = root
    for part in ("", *parts):
        current = current / part
        if current.is_symlink() or (current.exists() and getattr(current.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
            raise SearchError("source or artifact path contains indirection")
    if exists and not lexical.exists():
        raise SearchError("selected source path is missing")
    return lexical


def _no_touch_patterns(values: list[str] | None) -> list[str]:
    result = []
    for value in values or []:
        raw = str(value).replace("\\", "/")
        if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or ".." in raw.split("/"):
            raise BoundaryError("no_touch must contain workspace-relative paths or globs")
        # Conservative folding also protects case-insensitive workspace volumes.
        pattern = "/".join(part for part in raw.split("/") if part not in {"", "."}).casefold() or "."
        result.append(pattern)
    return result


def _excluded(relative: str, patterns: list[str]) -> bool:
    relative = relative.casefold()
    return any(pattern == "." or relative == pattern or relative.startswith(pattern + "/")
               or fnmatch.fnmatchcase(relative, pattern) for pattern in patterns)


def _check_artifact_no_touch(patterns: list[str]) -> None:
    # A wildcard with no literal prefix may cover any generated index file.
    # Refuse it before mkdir instead of trying to guess upstream filenames.
    for pattern in patterns:
        prefix = re.split(r"[?*\[]", pattern, maxsplit=1)[0]
        if pattern == "." or not prefix or "codex_artifact".startswith(prefix) or prefix.startswith("codex_artifact/"):
            raise BoundaryError("local search artifact root intersects no_touch")


@lru_cache(maxsize=1)
def _source_bridge():
    return _load(WIZARD / "internal-runtime/provider-hub/adapters/graphify_document_bridge.py", "_xerj_source_bridge")


def _read_source(path: Path, workspace: Path) -> bytes:
    """Reuse the reviewed dirfd/Windows-handle reader for both admission and hits."""
    bridge = _source_bridge()
    try:
        with ExitStack() as held:
            if os.name == "nt":
                # No FILE_SHARE_DELETE: keep each parent stable through open/read.
                # Checking the final handle path also rejects an ancestor reparse.
                current = Path(path.anchor)
                for part in path.parts[1:-1]:
                    current = current / part
                    handle = bridge._windows_open_existing(current, directory=True)
                    held.callback(bridge._windows_close_handle, handle)
                    bridge._windows_handle_identity(handle)
                    if Path(os.path.abspath(bridge._windows_final_path(handle))) != current:
                        raise ValueError("source parent is indirect")
            checked, payload, _ = bridge._read_document_bytes(path, workspace, maximum=MAX_FILE_BYTES)
            if checked != path:
                raise ValueError("source path identity changed")
            return payload
    except (OSError, ValueError) as exc:
        raise SearchError("selected source could not be read through pinned handles") from exc


def _pin_windows_directory(path: Path, held: ExitStack) -> tuple[int, int]:
    bridge = _source_bridge()
    handle = bridge._windows_open_existing(path, directory=True)
    held.callback(bridge._windows_close_handle, handle)
    identity = bridge._windows_handle_identity(handle)
    if Path(os.path.abspath(bridge._windows_final_path(handle))) != path:
        raise BoundaryError("artifact directory contains indirection")
    return identity[:2]


def _directory_identity(descriptor: int) -> tuple[int, int]:
    value = os.fstat(descriptor)
    return value.st_dev, value.st_ino


def _clear_artifact_directory(directory: int | Path):
    """Clear an already pinned directory, never rebind its root by name."""
    if os.name != "nt" and (type(directory) is not int or directory < 0):
        raise CleanupError("artifact cleanup requires an opened directory")
    if os.name == "nt":
        for child in directory.iterdir():
            before = child.lstat()
            if stat.S_ISLNK(before.st_mode) or getattr(before, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                if getattr(before, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_DIRECTORY:
                    child.rmdir()
                else:
                    child.unlink()
            elif stat.S_ISDIR(before.st_mode):
                with ExitStack() as held:
                    identity = _pin_windows_directory(child, held)
                    if identity[1] != before.st_ino:
                        raise CleanupError("artifact child changed during cleanup")
                    _clear_artifact_directory(child)
                # Only remove an empty name after releasing its own handle.
                child.rmdir()
            else:
                child.unlink()
        return
    with os.scandir(directory) as entries:
        names = [entry.name for entry in entries]
    for name in names:
        before = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if stat.S_ISDIR(before.st_mode):
            descriptor = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            try:
                identity = _directory_identity(descriptor)
                if identity != (before.st_dev, before.st_ino):
                    raise CleanupError("artifact child changed during cleanup")
                _clear_artifact_directory(descriptor)
                after = os.stat(name, dir_fd=directory, follow_symlinks=False)
                if identity != (after.st_dev, after.st_ino):
                    raise CleanupError("artifact child changed during cleanup")
            finally:
                os.close(descriptor)
            os.rmdir(name, dir_fd=directory)
        else:
            os.unlink(name, dir_fd=directory)


class _ArtifactRun:
    """Keep writes anchored to opened directories, including during path races."""

    def __init__(self, workspace: Path):
        self.workspace = workspace
        self.artifact = workspace / "codex_artifact"
        self.name = "xerj-query-" + uuid.uuid4().hex
        self.path = self.artifact / self.name
        self.parents = ExitStack()
        self.run_handles = ExitStack()
        self.artifact_fd = None
        self.run_fd = None
        self.identity = None
        self.created = False

    def create(self):
        bridge = _source_bridge()
        if os.name == "nt":
            current = Path(self.workspace.anchor)
            for part in self.workspace.parts[1:]:
                current = current / part
                _pin_windows_directory(current, self.parents)
            self.artifact.mkdir(mode=0o700, exist_ok=True)
            _pin_windows_directory(self.artifact, self.parents)
            self.path.mkdir(mode=0o700)
            self.created = True
            self.identity = _pin_windows_directory(self.path, self.run_handles)
        else:
            workspace_fd = bridge._posix_open_directory(self.workspace)
            self.parents.callback(os.close, workspace_fd)
            try:
                os.mkdir("codex_artifact", mode=0o700, dir_fd=workspace_fd)
            except FileExistsError:
                pass
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
            self.artifact_fd = os.open("codex_artifact", flags, dir_fd=workspace_fd)
            self.parents.callback(os.close, self.artifact_fd)
            os.mkdir(self.name, mode=0o700, dir_fd=self.artifact_fd)
            self.created = True
            self.run_fd = os.open(self.name, flags, dir_fd=self.artifact_fd)
            self.run_handles.callback(os.close, self.run_fd)
            self.identity = _directory_identity(self.run_fd)
        self.assert_current()

    def assert_current(self):
        _direct(self.path, self.workspace)
        if os.name == "nt":
            with ExitStack() as held:
                observed = _pin_windows_directory(self.path, held)
        else:
            value = self.path.stat()
            observed = value.st_dev, value.st_ino
        if observed != self.identity:
            raise BoundaryError("artifact directory identity changed")

    def _parent(self, parts: tuple[str, ...], held: ExitStack):
        if os.name == "nt":
            current = self.path
            for part in parts:
                current = current / part
                current.mkdir(mode=0o700, exist_ok=True)
                _pin_windows_directory(current, held)
            return current
        descriptor = self.run_fd
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        for part in parts:
            try:
                os.mkdir(part, mode=0o700, dir_fd=descriptor)
            except FileExistsError:
                pass
            descriptor = os.open(part, flags, dir_fd=descriptor)
            held.callback(os.close, descriptor)
        return descriptor

    def directory(self, name: str) -> tuple[int, int]:
        with ExitStack() as held:
            parent = self._parent((name,), held)
            return (_pin_windows_directory(parent, held) if os.name == "nt"
                    else _directory_identity(parent))

    def write(self, relative: str, data: bytes):
        parts = Path(relative).parts
        if not parts or Path(relative).is_absolute() or ".." in parts:
            raise BoundaryError("invalid projected artifact path")
        with ExitStack() as held:
            parent = self._parent(parts[:-1], held)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            descriptor = (os.open(parent / parts[-1], flags, 0o600) if os.name == "nt"
                          else os.open(parts[-1], flags, 0o600, dir_fd=parent))
            with os.fdopen(descriptor, "wb") as output:
                output.write(data)

    def command(self, executable: str, arguments: list[str], name: str) -> list[str]:
        self.assert_current()
        work_name = "work-" + name
        work_identity = self.directory(work_name)
        # The launcher opens and verifies its cwd itself. The containment
        # supervisor must never follow the mutable artifact pathname for cwd.
        invocation = [executable, arguments, str(self.path), self.identity, work_name, work_identity]
        launcher = "import importlib.util,json,sys; s=importlib.util.spec_from_file_location('_xerj_owned_exec',sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m._owned_exec(*json.loads(sys.argv[2]))"
        return [sys.executable, "-I", "-S", "-B", "-c", launcher, str(Path(__file__).resolve()), json.dumps(invocation)]

    def cleanup(self):
        if not self.created:
            return
        if self.identity is None or (os.name != "nt" and self.run_fd is None):
            raise CleanupError("created artifact directory was not safely opened")
        if os.name == "nt":
            self.assert_current()
            _clear_artifact_directory(self.path)
            self.run_handles.close()
            self.path.rmdir()
        else:
            _clear_artifact_directory(self.run_fd)
            value = os.stat(self.name, dir_fd=self.artifact_fd, follow_symlinks=False)
            if (value.st_dev, value.st_ino) != self.identity:
                raise CleanupError("local search artifact identity changed")
            os.rmdir(self.name, dir_fd=self.artifact_fd)

    def close(self):
        try:
            self.run_handles.close()
        finally:
            self.parents.close()


def _owned_exec(executable: str, arguments: list[str], run: str, run_identity: list[int], work_name: str, work_identity: list[int]):
    """Enter the expected owned directory without following replaced parents."""
    path = Path(run)
    bridge = _source_bridge()
    with ExitStack() as held:
        if os.name == "nt":
            current = Path(path.anchor)
            for part in path.parts[1:]:
                current = current / part
                observed = _pin_windows_directory(current, held)
            if tuple(run_identity) != observed:
                raise BoundaryError("owned run directory changed before exec")
            work = path / work_name
            if _pin_windows_directory(work, held) != tuple(work_identity):
                raise BoundaryError("owned working directory changed before exec")
            os.chdir(work)
        else:
            descriptor = bridge._posix_open_directory(path)
            held.callback(os.close, descriptor)
            if _directory_identity(descriptor) != tuple(run_identity):
                raise BoundaryError("owned run directory changed before exec")
            work_fd = os.open(work_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            held.callback(os.close, work_fd)
            if _directory_identity(work_fd) != tuple(work_identity):
                raise BoundaryError("owned working directory changed before exec")
            os.fchdir(work_fd)
        # All native write paths and temporary locations are relative to this cwd.
        if os.name == "nt":
            # Windows exec is not a POSIX pid-preserving replacement. Wait here
            # with handles held; the native child remains in the inherited Job.
            completed = subprocess.run([executable, *arguments], env=dict(os.environ), stdin=subprocess.DEVNULL, check=False)
            raise SystemExit(completed.returncode)
        os.execve(executable, [executable, *arguments], dict(os.environ))


def _project(workspace: Path, selected: list[str], destination: Path, no_touch: list[str] | None = None, *, writer=None) -> tuple[dict[str, str], dict[str, Any]]:
    """Copy only bounded plain source files; never hand a workspace to autoindex."""
    if not selected or len(selected) > 32:
        raise SearchError("supply between one and 32 task-relevant source paths")
    sources: dict[str, str] = {}
    seen: set[str] = set()
    patterns = _no_touch_patterns(no_touch)
    counts = {"visited_entries": 0, "selected_files": 0, "source_bytes": 0, "excluded": 0, "budget_exhausted": False}
    pending = [_direct(workspace / item, workspace) for item in reversed(selected)]
    while pending:
        path = pending.pop()
        counts["visited_entries"] += 1
        if counts["visited_entries"] > MAX_ENTRIES:
            counts["budget_exhausted"] = True
            break
        relative = path.relative_to(workspace).as_posix()
        if relative in seen:
            continue
        seen.add(relative)
        if _excluded(relative, patterns):
            counts["excluded"] += 1
            continue
        if any(part.startswith(".") or part in SKIP_DIRS or SENSITIVE_NAME.search(part) for part in Path(relative).parts):
            counts["excluded"] += 1
            continue
        try:
            _direct(path, workspace)
        except SearchError:
            counts["excluded"] += 1
            continue
        if path.is_dir():
            # Stop enumeration at the same budget used for file admission.
            children: list[Path] = []
            with os.scandir(path) as entries:
                for entry in entries:
                    if len(children) + len(pending) + counts["visited_entries"] >= MAX_ENTRIES:
                        counts["budget_exhausted"] = True
                        break
                    children.append(Path(entry.path))
            pending.extend(sorted(children, reverse=True))
            continue
        if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
            counts["excluded"] += 1
            continue
        try:
            data = _read_source(path, workspace)
        except SearchError:
            counts["excluded"] += 1
            continue
        if len(data) > MAX_FILE_BYTES or b"\0" in data or SENSITIVE_CONTENT.search(data):
            counts["excluded"] += 1
            continue
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            counts["excluded"] += 1
            continue
        if len(sources) >= MAX_FILES or counts["source_bytes"] + len(data) > MAX_BYTES:
            counts["budget_exhausted"] = True
            break
        if writer is None:
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        else:
            writer("sources/" + relative, data)
        sources[relative] = hashlib.sha256(data).hexdigest()
        counts["selected_files"] += 1
        counts["source_bytes"] += len(data)
    return sources, {**counts, "status": "partial", "authority": "selected-source-projection", "complete_project_coverage": False}


class _Process:
    def __init__(self, containment: Any, argv: list[str], cwd: Path | None, env: dict[str, str], limit: int = 1024 * 1024, *, registry: list | None = None):
        self.process = containment.spawn_contained(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.output = [bytearray(), bytearray()]
        self.overflow = False
        self.threads = []
        self.closed = False
        self.cleanup_failed = False
        if registry is not None:
            registry.append(self)
        for index, stream in enumerate((self.process.stdout, self.process.stderr)):
            def consume(stream=stream, index=index):
                try:
                    while True:
                        chunk = stream.read1(4096) if hasattr(stream, "read1") else stream.read(4096)
                        if not chunk:
                            return
                        remaining = limit - len(self.output[index])
                        self.output[index].extend(chunk[:max(0, remaining)])
                        if len(chunk) > remaining:
                            self.overflow = True
                finally:
                    stream.close()
            thread = threading.Thread(target=consume, daemon=True)
            thread.start()
            self.threads.append(thread)

    def close(self):
        if self.closed:
            return
        if self.cleanup_failed:
            raise CleanupError("owned process cleanup could not be verified")
        try:
            self.process.terminate_tree()
            self.process.wait(timeout=6)
            for thread in self.threads:
                thread.join(timeout=2)
            if any(thread.is_alive() for thread in self.threads):
                raise SearchError("provider output stream did not close")
            self.closed = True
        except Exception as exc:
            self.cleanup_failed = True
            raise CleanupError("owned process cleanup could not be verified") from exc

    def wait(self, deadline: float) -> bytes:
        try:
            while self.process.poll() is None:
                if self.overflow:
                    raise SearchError("provider output exceeded its bound")
                if time.monotonic() >= deadline:
                    raise SearchError("local search time budget exhausted")
                time.sleep(0.03)
            code = self.process.wait(timeout=1)
            for thread in self.threads:
                thread.join(timeout=1)
            if self.overflow:
                raise SearchError("provider output exceeded its bound")
            if code:
                raise SearchError(f"XERJ command failed with exit code {code}")
            return bytes(self.output[0])
        finally:
            self.close()


def _free_port_block() -> int:
    for _ in range(50):
        held: list[socket.socket] = []
        try:
            first = socket.socket()
            held.append(first)
            first.bind(("127.0.0.1", 0))
            base = first.getsockname()[1]
            if base > 65533:
                continue
            for port in (base + 1, base + 2):
                item = socket.socket()
                held.append(item)
                item.bind(("127.0.0.1", port))
            return base
        except OSError:
            pass
        finally:
            for item in held:
                item.close()
    raise SearchError("no free loopback listener block")


def _passages(payload: dict[str, Any], sources: dict[str, str], workspace: Path, projection: Path) -> list[dict[str, Any]]:
    result = []
    if not isinstance(payload, dict) or not isinstance(payload.get("hits", {}), dict):
        raise SearchError("XERJ returned malformed search hits")
    hits = payload.get("hits", {}).get("hits", [])
    if not isinstance(hits, list):
        raise SearchError("XERJ returned malformed search hits")
    for hit in hits[:5]:
        if not isinstance(hit, dict) or not isinstance(hit.get("_source", {}), dict) or not isinstance(hit.get("fields", {}), dict):
            raise SearchError("XERJ returned malformed search hit")
        source = hit.get("_source", {})
        raw = str(source.get("ax_path") or source.get("path") or "")
        candidate = Path(raw)
        if candidate.is_absolute():
            try:
                candidate = candidate.relative_to(projection)
            except ValueError:
                continue
        relative = candidate.as_posix()
        if relative not in sources:
            continue
        try:
            current = _direct(workspace / relative, workspace)
            current_bytes = _read_source(current, workspace)
        except SearchError:
            continue
        if hashlib.sha256(current_bytes).hexdigest() != sources[relative]:
            continue
        fields = hit.get("fields", {}).get("_passage", [])
        passage = fields[0] if isinstance(fields, list) and fields else None
        if isinstance(passage, dict):
            passage = passage.get("text") or passage.get("passage") or passage.get("snippet")
        text = str(passage or source.get("code") or source.get("heading") or source.get("title") or "")
        line = source.get("line") or source.get("start_line")
        result.append({"path": relative, "line": line if isinstance(line, int) and line > 0 else None, "text": text[:1200], "truncated": len(text) > 1200, "source_sha256": sources[relative], "freshness": "current-at-query", "authority": "retrieval-candidate"})
    return result


def retrieve(install_root: Path, workspace_root: Path, query: str, paths: list[str], *, timeout_seconds: float = 45, no_touch: list[str] | None = None, _runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run one retrieval; internal fixture injection is not exposed by the CLI."""
    base: dict[str, Any] = {"schema_version": "wuyong-local-search/v1", "provider": "xerj", "adapter_version": ADAPTER_VERSION, "fallback": "rg-and-targeted-source-read", "passages": [], "network": "owned-loopback-only", "network_enforcement_level": "process-configuration-only", "persistent_index": False, "persistent_service": False, "map_authority": False}
    owned: list[_Process] = []
    run = None
    artifacts = None
    workspace = None
    try:
        if not query.strip() or len(query) > 512 or query.startswith("-"):
            raise SearchError("query must be bounded plain task terms")
        if not 1 <= timeout_seconds <= 90:
            raise SearchError("timeout must be between one and 90 seconds")
        patterns = _no_touch_patterns(no_touch)
        _check_artifact_no_touch(patterns)
        workspace = Path(os.path.abspath(workspace_root))
        _direct(workspace, workspace)
        if not workspace.is_dir():
            raise SearchError("workspace is not a directory")
        if _runtime is None:
            resolver = _load(WIZARD / "internal-runtime/provider-hub/provider_resolver.py", "_xerj_provider_resolver")
            runtime = resolver.resolve_provider(install_root, "xerj", expected_adapter_version=ADAPTER_VERSION)
        else:
            runtime = _runtime
        executable = str(runtime["executable"])
        if runtime.get("interpreter"):
            raise SearchError("XERJ requires a native executable")
        containment = _load(WIZARD / "scripts/wuyong_process_containment.py", "_xerj_containment")
        deadline = time.monotonic() + timeout_seconds
        artifacts = _ArtifactRun(workspace)
        run = artifacts.path
        artifacts.create()
        projection = run / "sources"
        artifacts.directory("sources")
        sources, coverage = _project(workspace, paths, projection, patterns, writer=artifacts.write)
        base["coverage"] = coverage
        if not sources:
            raise SearchError("selected scope contains no admissible source files")
        env = {key: value for key, value in os.environ.items() if key in {"PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "LANG", "LC_ALL"}}
        env.update({"XERJ_CODE_HOME": "../code-home", "TMPDIR": ".", "TEMP": ".", "TMP": ".", "NO_COLOR": "1", "XERJ_DISABLE_FEEDBACK": "true"})
        artifacts.write("xerj.toml", b'[embedding]\nmode = "lexical"\n[cluster]\nenabled = false\n')
        port = _free_port_block()
        endpoint = f"http://127.0.0.1:{port}"
        server = _Process(containment, artifacts.command(executable, ["--config", "../xerj.toml", "--insecure", "--bind", "127.0.0.1", "--port", str(port), "--no-auto-port", "--data-dir", "../data", "--embed-mode", "lexical"], "server"), None, env, 128 * 1024, registry=owned)
        # Only this child can produce the readiness banner. Never attach
        # to a pre-existing server merely because a port answers health.
        while True:
            if server.process.poll() is not None:
                raise SearchError("owned XERJ node exited before readiness")
            if server.overflow or time.monotonic() >= deadline:
                raise SearchError("owned XERJ node did not become ready within budget")
            banner = bytes(server.output[0]).decode("utf-8", errors="replace")
            if re.search(rf"ES-compat\s+127\.0\.0\.1:{port}\b", banner):
                break
            time.sleep(0.03)
        common = ["--url", endpoint, "--prefix", "wuyong"]
        index = _Process(containment, artifacts.command(executable, ["autoindex", "../sources", *common, "--state-dir", "../state", "--no-graph", "--no-semantic", "--max-file-bytes", str(MAX_FILE_BYTES), "--workers", "1", "--max-minutes", "0", "--json", "--progress", "none"], "autoindex"), None, env, registry=owned)
        index.wait(deadline)
        search = _Process(containment, artifacts.command(executable, ["search", *common, "-k", "5", "--json", query], "search"), None, env, registry=owned)
        payload = json.loads(search.wait(deadline))
        passages = _passages(payload, sources, workspace, projection)
        base.update({"status": "ok" if passages else "empty", "passages": passages, "provider_version": runtime.get("active_version"), "installation_id": runtime.get("installation_id"), "provider_source_revision": runtime.get("provider_source_revision"), "lock_digest": runtime.get("lock_digest"), "honest_zero": not passages, "gaps": ["bounded-source-selection", "exclusions-and-unselected-files-are-not-searched"] + ([] if passages else ["zero-hits-do-not-prove-absence"])})
    except (BoundaryError, CleanupError) as exc:
        base.update({"status": "blocked", "reason": str(exc), "passages": []})
    except (SearchError, OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        base.update({"status": "degraded", "reason": str(exc), "passages": [], "gaps": ["local-search-unavailable-use-fallback"]})
    finally:
        cleanup_failed = False
        for child in reversed(owned):
            try:
                child.close()
            except Exception:
                cleanup_failed = True
        # Never remove state while an owned process may still be using it.
        # Preserve diagnostics when process closure or safe removal is unverified.
        if artifacts is not None and not cleanup_failed:
            try:
                artifacts.cleanup()
            except Exception:
                cleanup_failed = True
        if artifacts is not None:
            try:
                artifacts.close()
            except Exception:
                cleanup_failed = True
        if cleanup_failed:
            base.update({"status": "blocked", "reason": "owned process or artifact cleanup could not be verified", "cleanup": "unverified", "passages": [], "retained_artifact_root": str(run) if run is not None else None})
        else:
            base["cleanup"] = "complete"
    return base


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-root", type=Path, default=WIZARD.parent)
    parser.add_argument("--workspace-root", type=Path, required=True)
    parser.add_argument("--query", required=True)
    parser.add_argument("--path", action="append", required=True, help="Task-relevant path relative to workspace; repeat for independent paths")
    parser.add_argument("--no-touch", action="append", default=[], help="Excluded workspace-relative path or glob; applied before source reads")
    parser.add_argument("--timeout-seconds", type=float, default=45)
    args = parser.parse_args()
    result = retrieve(args.install_root, args.workspace_root, args.query, args.path, timeout_seconds=args.timeout_seconds, no_touch=args.no_touch)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 1 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
