#!/usr/bin/env python3
"""用现有进程树约束执行受审查的 Provider adapter。"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import threading
import uuid
import hashlib
import shutil
import stat
from pathlib import Path
from typing import Any, Mapping

HERE = Path(__file__).resolve().parent
ADAPTER_DIR = HERE / "adapters"
WIZARD_ROOT = HERE.parents[1]
CONTAINMENT = WIZARD_ROOT / "scripts" / "wuyong_process_containment.py"


class ProviderRunError(RuntimeError):
    pass


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _contained_descendants_live(process: Any) -> bool:
    """Observe descendants after the waited foreground process has exited."""
    reported = getattr(process, "background_processes_started", None)
    if reported is True:
        return True
    # The POSIX supervisor reports and closes its separate target group before
    # wait() returns.  A false observation is authoritative only when that new
    # protocol exposed the admitted target group; older handles retain the
    # process-group fallback below.  Windows continues to query the live Job.
    if isinstance(reported, bool) and getattr(process, "target_process_group", None) is not None:
        return reported
    if os.name == "nt":
        job = getattr(process, "_windows_job", None)
        handle = getattr(job, "_handle", None)
        wait_empty = getattr(job, "_wait_empty", None)
        if handle is None or not callable(wait_empty):
            return False
        return not bool(wait_empty(handle, timeout_seconds=0.0))
    try:
        os.killpg(process.pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _assert_direct_path(path: Path, root: Path, *, kind: str = "any") -> Path:
    root_lexical = Path(os.path.abspath(root))
    path_lexical = Path(os.path.abspath(path))
    if not _inside(path_lexical, root_lexical):
        raise ProviderRunError(f"path escapes its allowed root: {path}")
    current = root_lexical
    if current.is_symlink() or (os.name == "nt" and current.exists() and getattr(current.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ProviderRunError(f"allowed root became indirect: {root_lexical}")
    for part in path_lexical.relative_to(root_lexical).parts:
        current = current / part
        if current.is_symlink() or (os.name == "nt" and current.exists() and getattr(current.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ProviderRunError(f"path became indirect: {current}")
    resolved = path_lexical.resolve(strict=kind != "any")
    if not _inside(resolved, root_lexical.resolve(strict=True)):
        raise ProviderRunError(f"resolved path escapes its allowed root: {path}")
    if kind == "file" and not resolved.is_file():
        raise ProviderRunError(f"expected a regular file: {path}")
    if kind == "directory" and not resolved.is_dir():
        raise ProviderRunError(f"expected a directory: {path}")
    return resolved


def _validated_diagram_artifacts(bundle: Mapping[str, Any], run_dir: Path, artifact_root: Path, maximum: int) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    total = 0
    root = artifact_root.resolve(strict=True)
    for item in bundle.get("diagram_artifacts", []) or []:
        if not isinstance(item, Mapping) or not item.get("path"):
            raise ValueError("Archify reported a malformed artifact")
        raw = Path(str(item["path"]))
        lexical = Path(os.path.abspath(raw if raw.is_absolute() else artifact_root / raw))
        if not _inside(lexical, root):
            raise ValueError("Archify artifact escapes artifact_root")
        current = root
        for part in lexical.relative_to(root).parts:
            current = current / part
            if current.is_symlink() or (os.name == "nt" and current.exists() and getattr(current.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError("Archify artifact path contains indirection")
        resolved = lexical.resolve(strict=True)
        if not resolved.is_file() or not _inside(resolved, root):
            raise ValueError("Archify artifact is not a direct regular file")
        total += resolved.stat().st_size
        if total > maximum:
            raise ValueError("Archify artifact set exceeds max_output_bytes")
        result.append({"path": str(resolved), "kind": str(item.get("kind") or "diagram-output"), "sha256": hashlib.sha256(resolved.read_bytes()).hexdigest()})
    return result


def _observe_git_revision(workspace: str, requested_head: str) -> tuple[str, str, str]:
    git = shutil.which("git")
    if not git:
        return "", "unavailable", "unknown"
    safe_env = {key: value for key, value in os.environ.items() if key in {"SYSTEMROOT", "WINDIR", "PATH"}}
    try:
        head_run = subprocess.run([git, "-C", workspace, "rev-parse", "--verify", "HEAD"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, check=False, env=safe_env)
        if head_run.returncode != 0 or len(head_run.stdout) > 128:
            return "", "not-a-git-worktree", "unknown"
        head = head_run.stdout.decode("ascii").strip().lower()
        dirty_run = subprocess.run([git, "-C", workspace, "diff-index", "--quiet", "HEAD", "--"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False, env=safe_env)
        if dirty_run.returncode not in {0, 1}:
            return head, "observation-failed", "unknown"
        untracked_process = subprocess.Popen([git, "-C", workspace, "ls-files", "--others", "--exclude-standard", "--directory", "--no-empty-directory"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=safe_env)
        try:
            untracked = bool(untracked_process.stdout.read(1)) if untracked_process.stdout else False
        finally:
            if untracked_process.poll() is None:
                untracked_process.terminate()
            try:
                untracked_process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                untracked_process.kill()
        tracked = dirty_run.returncode == 1
        state = "dirty-" + "-and-".join(name for present, name in ((tracked, "tracked"), (untracked, "untracked")) if present) if tracked or untracked else "clean"
        requested = requested_head.strip()
        if requested.casefold() in {"worktree", "working-tree", "workspace"}:
            return requested, state, "current"
        if not requested:
            return head if state == "clean" else f"worktree:{head}:{state}", state, "current" if state == "clean" else "stale"
        ref_run = subprocess.run([git, "-C", workspace, "rev-parse", "--verify", "--end-of-options", f"{requested}^{{commit}}"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, check=False, env=safe_env)
        if ref_run.returncode != 0 or len(ref_run.stdout) > 128:
            return head, state, "stale"
        requested_commit = ref_run.stdout.decode("ascii").strip().lower()
        if requested_commit == head and state == "clean":
            return requested, state, "current"
        return f"worktree:{head}:{state}" if state != "clean" else head, state, "stale"
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return "", "observation-failed", "unknown"


def _provider_reported_truncation(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, Mapping):
        shown, total = value.get("shown"), value.get("total")
        if isinstance(shown, int) and isinstance(total, int) and total > shown:
            return True
        return any(_provider_reported_truncation(item) for item in value.values())
    if isinstance(value, list):
        return any(_provider_reported_truncation(item) for item in value)
    return False


_CANDIDATE_PATH_FIELDS = frozenset(
    {
        "source_path",
        "file_path",
        "source_file",
        "target_path",
        "target_file",
        "workspace_relative_path",
        "path",
        "file",
        "sourcePath",
        "filePath",
        "sourceFile",
        "targetPath",
        "targetFile",
        "workspaceRelativePath",
    }
)


def _candidate_item_paths(value: Any, workspace: Path) -> set[str]:
    if isinstance(value, Mapping):
        found: set[str] = set()
        for key in _CANDIDATE_PATH_FIELDS:
            item = value.get(key)
            if not isinstance(item, str) or not item:
                continue
            raw = Path(item)
            candidate = raw if raw.is_absolute() else workspace / raw
            found.add(os.path.normcase(str(candidate.resolve(strict=False))))
        for nested in value.values():
            found.update(_candidate_item_paths(nested, workspace))
        return found
    if isinstance(value, list):
        found: set[str] = set()
        for nested in value:
            found.update(_candidate_item_paths(nested, workspace))
        return found
    return set()


def _bound_candidate_bundle(bundle: dict[str, Any], limits: Mapping[str, int], workspace: Path) -> tuple[bool, list[str]]:
    truncated = _provider_reported_truncation(bundle.get("truncation"))
    warnings: list[str] = []
    nodes = list(bundle.get("candidate_nodes") or [])
    if len(nodes) > limits["max_nodes"]:
        bundle["candidate_nodes"] = nodes[:limits["max_nodes"]]
        bundle.setdefault("truncation", {})["candidate_nodes"] = {"shown": limits["max_nodes"], "total": len(nodes), "truncated": True}
        truncated = True
        warnings.append("candidate nodes exceeded max_nodes")
    list_keys = ("candidate_nodes", "candidate_edges", "candidate_impacts", "candidate_test_gaps", "candidate_communities", "candidate_code_business_links", "evidence_observations")
    paths = sorted({path for key in list_keys for item in bundle.get(key, []) if isinstance(item, Mapping) for path in _candidate_item_paths(item, workspace)})
    if len(paths) > limits["max_files"]:
        allowed = set(paths[:limits["max_files"]])
        for key in list_keys:
            bundle[key] = [item for item in bundle.get(key, []) if not _candidate_item_paths(item, workspace) or _candidate_item_paths(item, workspace).issubset(allowed)]
        bundle.setdefault("truncation", {})["source_files"] = {"shown": limits["max_files"], "total": len(paths), "truncated": True}
        truncated = True
        warnings.append("candidate files exceeded max_files")
    if _provider_reported_truncation(bundle.get("truncation")):
        warnings.append("provider reported truncated results")
    return truncated, sorted(set(warnings))


def _validate_candidate_paths(bundle: Mapping[str, Any], request: Mapping[str, Any]) -> None:
    workspace = Path(str(request["workspace_root"])).resolve(strict=True)
    scope = request["scope"]
    included = [workspace / value for value in scope.get("include", [])]
    blocked = [workspace / value for value in [*scope.get("exclude", []), *scope.get("no_touch", [])]]

    def inspect(value: Any) -> None:
        if isinstance(value, Mapping):
            for key, child in value.items():
                if key in _CANDIDATE_PATH_FIELDS:
                    if not isinstance(child, str) or not child:
                        raise ValueError("provider candidate path field must be a non-empty string")
                    raw = Path(child)
                    if not raw.is_absolute() and ".." in raw.parts:
                        raise ValueError("provider candidate contains path traversal")
                    candidate = raw if raw.is_absolute() else workspace / raw
                    direct = _assert_direct_path(candidate, workspace, kind="any")
                    if included and not any(_inside(direct, root) for root in included):
                        raise ValueError("provider candidate path is outside requested include scope")
                    if any(_inside(direct, root) for root in blocked):
                        raise ValueError("provider candidate path enters exclude/no_touch scope")
                    continue
                inspect(child)
        elif isinstance(value, list):
            for child in value:
                inspect(child)
    for key in ("candidate_nodes", "candidate_edges", "candidate_impacts", "candidate_test_gaps", "candidate_communities", "candidate_code_business_links", "evidence_observations"):
        inspect(bundle.get(key, []))


def _validate_state_tree(
    root: Path,
    allowed_root: Path,
    maximum_entries: int,
    maximum_bytes: int,
) -> None:
    _assert_direct_path(root, allowed_root, kind="directory")
    entries = 0
    total_bytes = 0
    for current, directories, files in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        for name in [*directories, *files]:
            candidate = current_path / name
            kind = "directory" if name in directories else "file"
            direct = _assert_direct_path(candidate, allowed_root, kind=kind)
            entries += 1
            if entries > maximum_entries:
                raise ProviderRunError("provider project index exceeds the entry limit")
            if kind == "file":
                total_bytes += direct.stat().st_size
                if total_bytes > maximum_bytes:
                    raise ProviderRunError("provider project index exceeds max_output_bytes")


def _bounded_input_files(request: Mapping[str, Any], provider_id: str, capability: str) -> None:
    producers = {"graphify": {"code-extraction", "document-extraction"}, "code-review-graph": {"build", "update"}, "codegraph": {"index"}}
    if capability not in producers.get(provider_id, set()):
        return
    workspace = Path(str(request["workspace_root"]))
    scope = request["scope"]
    includes = list(scope.get("include") or [])
    roots = [workspace / value for value in includes] if includes else [workspace]
    excluded = [workspace / value for value in [*scope.get("exclude", []), *scope.get("no_touch", [])]]
    artifact = Path(str(request["artifact_root"]))
    count = 0
    def accept_file(candidate: Path) -> None:
        nonlocal count
        _assert_direct_path(candidate, workspace, kind="file")
        count += 1
        if count > int(request["limits"]["max_files"]):
            raise ProviderRunError(f"provider input exceeds max_files={request['limits']['max_files']}")
    for root in roots:
        if root.is_file():
            accept_file(root)
            continue
        _assert_direct_path(root, workspace, kind="directory")
        for current, directories, files in os.walk(root, topdown=True, followlinks=False):
            current_path = Path(current)
            kept = []
            for name in directories:
                candidate = current_path / name
                if name in {".git", ".codegraph", ".codegraph-wuyong"} or any(_inside(candidate, item) for item in excluded) or _inside(candidate, artifact):
                    continue
                _assert_direct_path(candidate, workspace, kind="directory")
                kept.append(name)
            directories[:] = kept
            for name in files:
                candidate = current_path / name
                if any(_inside(candidate, item) for item in excluded) or _inside(candidate, artifact):
                    continue
                accept_file(candidate)


def _workspace_fingerprint(request: Mapping[str, Any]) -> str:
    workspace = Path(str(request["workspace_root"]))
    scope = request["scope"]
    includes = list(scope.get("include") or [])
    roots = [workspace / value for value in includes] if includes else [workspace]
    excluded = [workspace / value for value in [*scope.get("exclude", []), *scope.get("no_touch", [])]]
    artifact = Path(str(request["artifact_root"]))
    maximum_files = int(request["limits"]["max_files"])
    maximum_bytes = min(max(int(request["limits"]["max_output_bytes"]) * 16, 16 * 1024 * 1024), 256 * 1024 * 1024)
    candidates: list[Path] = []
    for root in roots:
        if root.is_file():
            candidates.append(root)
            continue
        _assert_direct_path(root, workspace, kind="directory")
        for current, directories, files in os.walk(root, topdown=True, followlinks=False):
            current_path = Path(current)
            kept = []
            for name in directories:
                candidate = current_path / name
                if name in {".git", ".codegraph", ".codegraph-wuyong"} or any(_inside(candidate, item) for item in excluded) or _inside(candidate, artifact):
                    continue
                _assert_direct_path(candidate, workspace, kind="directory")
                kept.append(name)
            directories[:] = kept
            for name in files:
                candidate = current_path / name
                if not any(_inside(candidate, item) for item in excluded) and not _inside(candidate, artifact):
                    candidates.append(candidate)
                    if len(candidates) > maximum_files:
                        raise ProviderRunError(f"workspace observation exceeds max_files={maximum_files}")
    digest = hashlib.sha256()
    total = 0
    for candidate in sorted(candidates, key=lambda item: str(item.relative_to(workspace)).casefold()):
        direct = _assert_direct_path(candidate, workspace, kind="file")
        relative = str(direct.relative_to(workspace.resolve(strict=True))).replace("\\", "/")
        digest.update(relative.encode("utf-8") + b"\0")
        with direct.open("rb") as handle:
            while chunk := handle.read(65536):
                total += len(chunk)
                if total > maximum_bytes:
                    raise ProviderRunError(f"workspace observation exceeds bounded byte budget={maximum_bytes}")
                digest.update(chunk)
        digest.update(b"\0")
    return f"sha256:{digest.hexdigest()}:files={len(candidates)}:bytes={total}"


_STATE_PRODUCERS = {"graphify": {"code-extraction"}, "code-review-graph": {"build", "update"}, "codegraph": {"index"}}
_STATE_CONSUMERS = {"graphify": {"community", "path", "explain", "query"}, "code-review-graph": {"detect-changes", "diff-impact", "affected-flows", "minimal-context", "test-gaps", "architecture-overview"}, "codegraph": {"symbol-search", "node-source", "callers", "callees", "impact", "explore", "file-structure", "status"}}
_COMPATIBILITY_CAPABILITY = {
    "graphify": {"code-extraction": "code-graph-extraction", "document-extraction": "document-extraction", "community": "community-candidates", "path": "path-query", "explain": "explain-query", "query": "bounded-query"},
    "code-review-graph": {"build": "graph-build", "update": "graph-update", "detect-changes": "change-detection", "diff-impact": "diff-impact", "affected-flows": "affected-flow-candidates", "minimal-context": "minimal-review-context", "test-gaps": "test-gap-candidates", "architecture-overview": "architecture-overview-candidates"},
    "codegraph": {"index": "code-index", "symbol-search": "symbol-search", "node-source": "node-source", "callers": "callers", "callees": "callees", "impact": "impact-query", "explore": "code-exploration", "file-structure": "file-structure", "status": "index-status"},
    "archify": {"guide": "diagram-guide", "validate": "diagram-validate", "deliver": "diagram-deliver", "visual-check": "diagram-visual-check", "compare": "architecture-compare", "architecture-delta": "architecture-compare", "diagram": "architecture-diagram"},
}


def _state_binding(request: Mapping[str, Any], runtime: Mapping[str, Any], adapter_version: str, observed_revision: str, working_tree_state: str, workspace_fingerprint: str) -> dict[str, Any]:
    revision = request.get("revision") if isinstance(request.get("revision"), Mapping) else {}
    return {"schema_version": "wuyong-provider-state/v1", "provider_id": request["provider_id"], "provider_version": runtime.get("active_version"), "provider_source_revision": runtime.get("provider_source_revision") or runtime.get("source_revision"), "adapter_version": adapter_version, "installation_id": runtime.get("installation_id"), "lock_digest": runtime.get("lock_digest"), "workspace_root": request["workspace_root"], "scope": request["scope"], "input_revision": {"head": str(revision.get("head") or "")}, "observed_revision": observed_revision, "working_tree_state": working_tree_state, "workspace_fingerprint": workspace_fingerprint, "status": "current"}


def _check_state_ownership(path: Path, expected: Mapping[str, Any], root: Path) -> None:
    _assert_direct_path(path, root, kind="file")
    value = json.loads(path.read_text(encoding="utf-8"))
    ownership = ("schema_version", "provider_id", "provider_version", "provider_source_revision", "adapter_version", "installation_id", "lock_digest", "workspace_root")
    if not isinstance(value, dict) or any(value.get(key) != expected.get(key) for key in ownership):
        raise ProviderRunError("provider project index ownership is absent or incompatible")


class _StateRunLease:
    def __init__(self, root: Path, allowed_root: Path, owner: Mapping[str, Any]) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.root = _assert_direct_path(root, allowed_root, kind="directory")
        self.coordination = self.root / ".wuyong-provider-run.coordination"
        self.marker = self.root / ".wuyong-provider-run.active.json"
        flags = os.O_RDWR
        try:
            descriptor = os.open(self.coordination, flags | os.O_CREAT | os.O_EXCL, 0o600)
            os.write(descriptor, b"\0")
        except FileExistsError:
            existing = _assert_direct_path(self.coordination, allowed_root, kind="file")
            existing_stat = existing.stat()
            if existing_stat.st_nlink != 1 or not stat.S_ISREG(existing_stat.st_mode):
                raise ProviderRunError("Provider coordination file is linked or not regular")
            descriptor = os.open(existing, flags | getattr(os, "O_NOFOLLOW", 0))
            opened_stat = os.fstat(descriptor)
            if opened_stat.st_nlink != 1 or not stat.S_ISREG(opened_stat.st_mode) or not os.path.samestat(existing_stat, opened_stat):
                os.close(descriptor)
                raise ProviderRunError("Provider coordination file identity changed while opening")
        self.handle = os.fdopen(descriptor, "r+b", buffering=0)
        opened_stat = os.fstat(self.handle.fileno())
        if opened_stat.st_nlink != 1 or not stat.S_ISREG(opened_stat.st_mode):
            self.handle.close()
            self.handle = None
            raise ProviderRunError("Provider coordination file is linked or not regular")
        self.handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError) as exc:
            self.handle.close()
            raise ProviderRunError("another Provider producer owns this project index") from exc
        self.token = uuid.uuid4().hex
        if self.marker.exists():
            _assert_direct_path(self.marker, allowed_root, kind="file")
            if self.marker.stat().st_nlink != 1:
                self.release(unlink_marker=False)
                raise ProviderRunError("Provider producer marker is linked")
            try:
                stale = json.loads(self.marker.read_text(encoding="utf-8"))
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                self.release(unlink_marker=False)
                raise ProviderRunError("Provider producer marker is malformed") from exc
            expected_marker = {"schema_version": "wuyong-provider-run-lease/v1", "provider_id": owner.get("provider_id"), "workspace_root": owner.get("workspace_root"), "installation_id": owner.get("installation_id")}
            if any(stale.get(key) != value for key, value in expected_marker.items()):
                self.release(unlink_marker=False)
                raise ProviderRunError("Provider producer marker ownership is unknown")
            self.marker.unlink()
        marker_payload = {"schema_version": "wuyong-provider-run-lease/v1", "provider_id": owner.get("provider_id"), "workspace_root": owner.get("workspace_root"), "installation_id": owner.get("installation_id"), "token": self.token}
        descriptor = os.open(self.marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(marker_payload, stream, ensure_ascii=False, sort_keys=True)

    def release(self, *, unlink_marker: bool = True) -> None:
        if getattr(self, "handle", None) is None:
            return
        if unlink_marker and self.marker.is_file() and not self.marker.is_symlink():
            try:
                payload = json.loads(self.marker.read_text(encoding="utf-8"))
                if payload.get("token") == self.token:
                    self.marker.unlink()
            except (OSError, ValueError, json.JSONDecodeError):
                pass
        try:
            self.handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        finally:
            self.handle.close()
            self.handle = None

    def __del__(self) -> None:
        try:
            self.release()
        except Exception:
            pass


def _check_state_sidecar(path: Path, expected: Mapping[str, Any], root: Path) -> None:
    _assert_direct_path(path, root, kind="file")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or any(value.get(key) != expected.get(key) for key in expected):
        raise ProviderRunError("provider project index is missing, stale, or incompatible")


def _write_state_sidecar(path: Path, payload: Mapping[str, Any], root: Path) -> None:
    _assert_direct_path(path.parent, root, kind="directory")
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    _assert_direct_path(temporary, root, kind="file")
    os.replace(temporary, path)


def _crg_registry_observation(workspace: Path, expected_state: Path, registry: Path) -> tuple[Path, str]:
    if not registry.exists():
        return registry, "missing"
    if registry.is_symlink() or not registry.is_file() or registry.stat().st_size > 4 * 1024 * 1024:
        raise ProviderRunError("code-review-graph registry is indirect or exceeds the read limit")
    raw = registry.read_bytes()
    value = json.loads(raw.decode("utf-8"))
    workspace_identity = str(workspace.resolve(strict=True)).casefold()
    expected_identity = str(expected_state.resolve(strict=False)).casefold()

    def inspect(item: Any) -> None:
        if isinstance(item, Mapping):
            strings = {str(value).casefold() for key, value in item.items() if key in {"path", "repo", "repo_path", "root", "workspace"} and isinstance(value, str)}
            if workspace_identity in strings and isinstance(item.get("data_dir"), str):
                actual = str(Path(item["data_dir"]).resolve(strict=False)).casefold()
                if actual != expected_identity:
                    raise ProviderRunError("code-review-graph registry redirects this workspace outside the managed state path")
            for child in item.values():
                inspect(child)
        elif isinstance(item, list):
            for child in item:
                inspect(child)
    inspect(value)
    return registry, "sha256:" + hashlib.sha256(raw).hexdigest()


def _load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ProviderRunError(f"cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _adapter(provider_id: str) -> Any:
    names = {"graphify": "graphify_adapter.py", "code-review-graph": "code_review_graph_adapter.py", "codegraph": "codegraph_adapter.py", "archify": "archify_adapter.py", "xerj": "xerj_adapter.py", "moli": "moli_adapter.py"}
    if provider_id not in names:
        raise ProviderRunError(f"unknown provider: {provider_id}")
    if str(ADAPTER_DIR) not in sys.path:
        sys.path.insert(0, str(ADAPTER_DIR))
    return _load(ADAPTER_DIR / names[provider_id], f"_wuyong_{provider_id.replace('-', '_')}_adapter")


def _drain(stream: Any, target: bytearray, shared: dict[str, Any]) -> None:
    while True:
        chunk = stream.read(65536)
        if not chunk:
            return
        with shared["lock"]:
            remaining = shared["remaining"]
            if remaining > 0:
                accepted = chunk[:remaining]
                target.extend(accepted)
                shared["remaining"] -= len(accepted)
            if len(chunk) > max(remaining, 0):
                shared["truncated"] = True


def _run_provider_impl(request: Mapping[str, Any], runtime: Mapping[str, Any], state_leases: list[_StateRunLease]) -> dict[str, Any]:
    adapter = _adapter(str(request.get("provider_id")))
    checked = adapter.validate_request(request, adapter.PROVIDER_ID)
    if runtime.get("id") != adapter.PROVIDER_ID:
        raise ProviderRunError("resolved runtime identity does not match request")
    if runtime.get("health_status") not in {"healthy", "pass"}:
        raise ProviderRunError("resolved runtime is not healthy")
    if runtime.get("resolution") not in {"managed", "legacy-managed", "explicit-development-override"}:
        raise ProviderRunError("runtime was not produced by the Provider Hub resolver")
    if runtime.get("resolution") in {"managed", "legacy-managed"}:
        resolver = _load(HERE / "provider_resolver.py", "_wuyong_provider_runner_resolver")
        verified_runtime = resolver.resolve_provider(runtime.get("install_root") or "", adapter.PROVIDER_ID, expected_version=str(runtime.get("active_version") or ""), expected_adapter_version=str(runtime.get("adapter_version") or ""))
        if Path(str(verified_runtime["executable"])).resolve(strict=True) != Path(str(runtime.get("executable") or "")).resolve(strict=True):
            raise ProviderRunError("resolved runtime executable changed before execution")
        runtime = verified_runtime
    elif runtime.get("resolution") == "explicit-development-override":
        resolver = _load(HERE / "provider_resolver.py", "_wuyong_provider_runner_override_resolver")
        verified_runtime = resolver.resolve_provider(runtime.get("install_root") or "", adapter.PROVIDER_ID, expected_version=str(runtime.get("active_version") or ""), expected_adapter_version=str(runtime.get("adapter_version") or ""), development_override=runtime)
        if Path(str(verified_runtime["executable"])).resolve(strict=True) != Path(str(runtime.get("executable") or "")).resolve(strict=True):
            raise ProviderRunError("development override executable changed before execution")
        runtime = verified_runtime
    matrix_capability = _COMPATIBILITY_CAPABILITY.get(adapter.PROVIDER_ID, {}).get(checked["capability"])
    if runtime.get("resolution") == "managed" and checked["capability"] != "handshake" and matrix_capability not in set(runtime.get("supported_capabilities") or []):
        raise ProviderRunError("provider capability is not supported by the active compatibility matrix")
    runtime_root = Path(str(runtime.get("runtime_root") or "")).resolve(strict=True)
    managed_executable = Path(str(runtime.get("executable") or "")).resolve(strict=True)
    try:
        managed_executable.relative_to(runtime_root)
    except ValueError as exc:
        raise ProviderRunError("managed executable escapes its runtime root") from exc
    limits = checked["limits"]
    _bounded_input_files(checked, adapter.PROVIDER_ID, checked["capability"])
    artifact_root = Path(checked["artifact_root"])
    state_identity = {"workspace_root": checked["workspace_root"].casefold(), "scope": checked["scope"]}
    workspace_key = hashlib.sha256(json.dumps(state_identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]
    provider_state_root = artifact_root / "provider-state" / adapter.PROVIDER_ID / workspace_key
    prospective_state_root = Path(checked["workspace_root"]) / ".codegraph-wuyong" if adapter.PROVIDER_ID == "codegraph" else provider_state_root
    state_root_preexisting = prospective_state_root.exists()
    run_id = "provider-run:" + uuid.uuid4().hex
    run_dir = artifact_root / "providers" / adapter.PROVIDER_ID / run_id.replace(":", "-")
    run_dir.mkdir(parents=True, exist_ok=False)
    artifact_root = _assert_direct_path(artifact_root, artifact_root, kind="directory")
    run_dir = _assert_direct_path(run_dir, artifact_root, kind="directory")
    state_capability = checked["capability"] in (_STATE_PRODUCERS.get(adapter.PROVIDER_ID, set()) | _STATE_CONSUMERS.get(adapter.PROVIDER_ID, set()))
    if adapter.PROVIDER_ID != "codegraph" and state_capability:
        provider_state_root.mkdir(parents=True, exist_ok=True)
        provider_state_root = _assert_direct_path(provider_state_root, artifact_root, kind="directory")
    else:
        codegraph_state = Path(checked["workspace_root"]) / ".codegraph-wuyong"
        if codegraph_state.exists():
            _assert_direct_path(codegraph_state, Path(checked["workspace_root"]), kind="directory")
    request_path = run_dir / "request.json"
    output_path = run_dir / "provider-output.json"
    request_path.write_text(json.dumps(checked, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    adapter_runtime = {**dict(runtime), "provider_state_root": str(provider_state_root)}
    argv = adapter.build_argv(adapter_runtime, request_path, output_path)
    if not isinstance(argv, list) or not argv or not all(isinstance(item, str) for item in argv):
        raise ProviderRunError("adapter returned invalid argv")
    executable = Path(argv[0]).resolve(strict=True)
    # Python fixtures have the interpreter first; the managed script remains argv[1].
    managed = managed_executable
    if executable != managed and (len(argv) < 2 or Path(argv[1]).resolve(strict=True) != managed):
        graphify_bridge = (ADAPTER_DIR / "graphify_document_bridge.py").resolve(strict=True)
        graphify_interpreter = Path(str(runtime.get("interpreter") or "")).resolve(strict=True)
        graphify_document_argv = (
            adapter.PROVIDER_ID == "graphify"
            and checked["capability"] == "document-extraction"
            and len(argv) == 6
            and executable == graphify_interpreter
            and Path(argv[1]).resolve(strict=True) == graphify_bridge
            and argv[2] == "--request"
            and Path(argv[3]).resolve(strict=True) == request_path.resolve(strict=True)
            and argv[4] == "--output"
            and Path(argv[5]).resolve(strict=False) == output_path.resolve(strict=False)
        )
        codegraph_index_argv = False
        if adapter.PROVIDER_ID == "codegraph" and checked["capability"] == "index":
            codegraph_bridge = (ADAPTER_DIR / "codegraph_index_bridge.cjs").resolve(strict=True)
            module = Path(str(runtime.get("library_entry") or "")).resolve(strict=True)
            library_interpreter = Path(str(runtime.get("library_interpreter") or "")).resolve(strict=True)
            try:
                module.relative_to(runtime_root)
                library_interpreter.relative_to(runtime_root)
            except ValueError as exc:
                raise ProviderRunError("CodeGraph managed library entry or interpreter escapes its runtime root") from exc
            codegraph_index_argv = (
                len(argv) == 4
                and executable == library_interpreter
                and Path(argv[1]).resolve(strict=True) == codegraph_bridge
                and Path(argv[2]).resolve(strict=True) == module
            )
        crg_build_argv = (
            adapter.PROVIDER_ID == "code-review-graph"
            and checked["capability"] in {"build", "update"}
            and len(argv) == 5
            and executable == Path(str(runtime.get("interpreter") or "")).resolve(strict=True)
            and Path(argv[1]).resolve(strict=True) == (ADAPTER_DIR / "code_review_graph_adapter.py").resolve(strict=True)
            and argv[2] == checked["capability"]
            and argv[3] == checked["workspace_root"]
            and argv[4] == str((checked.get("revision") or {}).get("base") or "")
        )
        if not (graphify_document_argv or codegraph_index_argv or crg_build_argv):
            raise ProviderRunError("adapter did not use the managed executable or a reviewed Provider library bridge")
    containment = _load(CONTAINMENT, "_wuyong_provider_process_containment")
    env = {key: value for key, value in os.environ.items() if key in {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "PYTHONUTF8", "LANG", "LC_ALL"}}
    provider_home = artifact_root / "provider-home" / adapter.PROVIDER_ID / workspace_key
    provider_home.mkdir(parents=True, exist_ok=True)
    _assert_direct_path(provider_home, artifact_root, kind="directory")
    provider_temp = run_dir / "tmp"
    provider_temp.mkdir()
    _assert_direct_path(provider_temp, artifact_root, kind="directory")
    env.update({"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPYCACHEPREFIX": str(provider_temp / "pycache"), "NO_COLOR": "1", "HOME": str(provider_home), "USERPROFILE": str(provider_home), "TEMP": str(provider_temp), "TMP": str(provider_temp), "TMPDIR": str(provider_temp)})
    if checked["network_policy"] == "offline":
        env.update({"WUYONG_PROVIDER_NETWORK": "offline", "ARCHIFY_UPDATE_CHECK_DISABLED": "1"})
    if adapter.PROVIDER_ID == "graphify":
        env.update({"GRAPHIFY_QUERY_LOG_DISABLE": "1"})
    elif adapter.PROVIDER_ID == "code-review-graph":
        crg_home = provider_state_root / "crg-home"
        crg_home.mkdir(parents=True, exist_ok=True)
        _assert_direct_path(crg_home, artifact_root, kind="directory")
        env.update({"CRG_DATA_DIR": str(provider_state_root), "CRG_HOME": str(crg_home)})
    elif adapter.PROVIDER_ID == "codegraph":
        codegraph_install = provider_state_root / "managed-sdk-fallback"
        codegraph_install.mkdir(parents=True, exist_ok=True)
        _assert_direct_path(codegraph_install, artifact_root, kind="directory")
        # The upstream CLI and workers explicitly enable Node compilation caches.
        # Disable that optional output without widening Provider artifact bounds.
        env.update({"CODEGRAPH_DIR": ".codegraph-wuyong", "CODEGRAPH_INSTALL_DIR": str(codegraph_install), "CODEGRAPH_NO_DAEMON": "1", "CODEGRAPH_NO_WATCH": "1", "CODEGRAPH_NO_PROMPT_HOOK": "1", "CODEGRAPH_NO_DOWNLOAD": "1", "CODEGRAPH_TELEMETRY": "0", "DO_NOT_TRACK": "1", "CODEGRAPH_BROWSER": "none", "NODE_DISABLE_COMPILE_CACHE": "1"})
    requested_head = str((checked.get("revision") or {}).get("head") or "")
    before_revision, before_tree_state, before_freshness = _observe_git_revision(checked["workspace_root"], requested_head)
    before_fingerprint = _workspace_fingerprint(checked) if state_capability else ""
    if requested_head.casefold() in {"worktree", "working-tree", "workspace"} and before_fingerprint:
        before_revision = "worktree:" + before_fingerprint.split(":", 2)[1]
        # A bounded filesystem fingerprint is the revision oracle for an
        # explicit WORKTREE request, including directories that are not Git
        # worktrees.  The post-run comparison below still marks it stale if
        # any in-scope input changes while the Provider executes.
        before_freshness = "current"
    state_root = Path(checked["workspace_root"]) / ".codegraph-wuyong" if adapter.PROVIDER_ID == "codegraph" else provider_state_root
    state_allowed_root = Path(checked["workspace_root"]) if adapter.PROVIDER_ID == "codegraph" else artifact_root
    state_sidecar = state_root / "wuyong-provider-state.json"
    expected_state = _state_binding(checked, runtime, adapter.ADAPTER_VERSION, before_revision, before_tree_state, before_fingerprint)
    producer_capability = checked["capability"] in _STATE_PRODUCERS.get(adapter.PROVIDER_ID, set())
    if producer_capability and state_root_preexisting:
        if not state_sidecar.is_file():
            raise ProviderRunError("refusing to replace a Provider state directory without a valid ownership marker")
        _validate_state_tree(
            state_root,
            state_allowed_root,
            int(limits["max_files"]) + int(limits["max_nodes"]) + 100,
            int(limits["max_output_bytes"]),
        )
        _check_state_ownership(state_sidecar, expected_state, state_allowed_root)
        _write_state_sidecar(state_sidecar, {**expected_state, "status": "building"}, state_allowed_root)
    state_lease = _StateRunLease(state_root, state_allowed_root, expected_state) if producer_capability else None
    if state_lease is not None:
        state_leases.append(state_lease)
    if runtime.get("execution_protocol") != "fixture-json-v1" and checked["capability"] in _STATE_CONSUMERS.get(adapter.PROVIDER_ID, set()):
        _validate_state_tree(
            state_root,
            state_allowed_root,
            int(limits["max_files"]) + int(limits["max_nodes"]) + 100,
            int(limits["max_output_bytes"]),
        )
        _check_state_sidecar(state_sidecar, expected_state, state_allowed_root)
    crg_registry = None
    crg_registry_before = ""
    if adapter.PROVIDER_ID == "code-review-graph":
        crg_registry, crg_registry_before = _crg_registry_observation(Path(checked["workspace_root"]), provider_state_root, provider_state_root / "crg-home" / "registry.json")
    process = containment.spawn_contained(argv, cwd=checked["workspace_root"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    maximum = limits["max_output_bytes"]
    stdout, stderr = bytearray(), bytearray()
    output_budget = {"remaining": maximum, "truncated": False, "lock": threading.Lock()}
    threads = [threading.Thread(target=_drain, args=(process.stdout, stdout, output_budget), daemon=True), threading.Thread(target=_drain, args=(process.stderr, stderr, output_budget), daemon=True)]
    for thread in threads:
        thread.start()
    timed_out = False
    containment_failed = False
    background_process_observed = False
    containment_warnings: list[str] = []
    try:
        exit_code = process.wait(timeout=limits["timeout_seconds"])
    except subprocess.TimeoutExpired:
        timed_out = True
        process.terminate_tree()
        try:
            exit_code = process.wait(timeout=3)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            raise ProviderRunError("provider process tree did not terminate") from exc
    finally:
        # The contained job/process-group can still own descendants after its
        # direct child exits. Always close the full tree before issuing a receipt.
        if not timed_out:
            for thread in threads:
                thread.join(timeout=0.25)
            if _contained_descendants_live(process):
                background_process_observed = True
                containment_failed = True
                containment_warnings.append("contained background descendant remained after direct provider exit")
            if any(thread.is_alive() for thread in threads):
                background_process_observed = True
                containment_failed = True
                containment_warnings.append("output pipe remained open after direct provider exit; background descendant suspected")
        try:
            process.terminate_tree()
        except Exception as exc:
            containment_failed = True
            containment_warnings.append(f"process-tree termination failed: {exc}")
        for thread in threads:
            thread.join(timeout=2)
        if any(thread.is_alive() for thread in threads):
            containment_failed = True
            containment_warnings.append("provider output pipes remained open after tree termination")
            for stream in (process.stdout, process.stderr):
                if stream:
                    stream.close()
            for thread in threads:
                thread.join(timeout=1)
    _assert_direct_path(run_dir, artifact_root, kind="directory")
    (run_dir / "stdout.txt").write_bytes(bytes(stdout))
    _assert_direct_path(run_dir, artifact_root, kind="directory")
    (run_dir / "stderr.txt").write_bytes(bytes(stderr))
    receipt_module = _load(HERE / "provider_receipt.py", "_wuyong_provider_receipt")
    truncated = bool(output_budget["truncated"])
    warnings: list[str] = list(containment_warnings)
    if truncated:
        warnings.append(f"combined bounded output truncated at {maximum} bytes")
    status = "timeout" if timed_out else ("success" if exit_code == 0 and not containment_failed else "failed")
    try:
        _validate_state_tree(
            provider_temp,
            artifact_root,
            int(limits["max_files"]) + int(limits["max_nodes"]) + 100,
            int(limits["max_output_bytes"]),
        )
        temporary_bytes = sum(path.stat().st_size for path in provider_temp.rglob("*") if path.is_file())
        if temporary_bytes > maximum:
            raise ProviderRunError("provider temporary files exceed max_output_bytes")
        shutil.rmtree(provider_temp)
    except (OSError, ProviderRunError) as exc:
        status = "invalid-output"
        warnings.append(f"cannot validate or clean Provider temporary state: {exc}")
    if crg_registry is not None:
        try:
            _registry_path, crg_registry_after = _crg_registry_observation(Path(checked["workspace_root"]), provider_state_root, crg_registry)
            if crg_registry_after != crg_registry_before:
                status = "invalid-output"
                warnings.append("code-review-graph changed the user registry")
        except (OSError, ValueError, json.JSONDecodeError, ProviderRunError) as exc:
            status = "invalid-output"
            warnings.append(str(exc))
    if output_path.is_symlink() or (output_path.exists() and not output_path.is_file()):
        status = "invalid-output"
        warnings.append("provider structured output is not a direct regular file")
    elif output_path.exists():
        try:
            _assert_direct_path(output_path, artifact_root, kind="file")
        except ProviderRunError as exc:
            status = "invalid-output"
            warnings.append(str(exc))
    if output_path.is_file() and output_path.stat().st_size > maximum:
        status = "invalid-output"
        warnings.append(f"provider structured output exceeds {maximum} bytes")
    if (
        (status == "success" or adapter.PROVIDER_ID == "archify")
        and not (adapter.PROVIDER_ID == "archify" and checked["capability"] == "handshake")
        and not output_path.is_file()
        and not output_path.is_symlink()
        and hasattr(adapter, "collect_output")
    ):
        try:
            collected = adapter.collect_output(checked, output_path, bytes(stdout).decode("utf-8"), provider_state_root)
            if isinstance(collected, Mapping) and (collected.get("background_processes_started") is True or isinstance(collected.get("child_pid"), int)):
                background_process_observed = True
                containment_failed = True
                containment_warnings.append("provider output reported a background descendant")
            if collected is not None:
                output_path.write_text(json.dumps(collected, ensure_ascii=False), encoding="utf-8")
        except (OSError, UnicodeError, TypeError, ValueError, json.JSONDecodeError) as exc:
            status = "invalid-output"
            warnings.append(f"cannot collect provider output: {exc}")
    optional_output = set(getattr(adapter, "OUTPUT_OPTIONAL_CAPABILITIES", set()))
    if output_path.is_file() and output_path.stat().st_size > maximum:
        status = "invalid-output"
        warnings.append(f"collected provider output exceeds {maximum} bytes")
    if status == "success" and not output_path.is_file() and not output_path.is_symlink() and checked["capability"] not in optional_output:
        try:
            decoded = bytes(stdout).decode("utf-8")
            parsed_stdout = json.loads(decoded)
            if not isinstance(parsed_stdout, dict):
                raise ValueError("provider JSON output must be an object")
            output_path.write_text(json.dumps(parsed_stdout, ensure_ascii=False), encoding="utf-8")
        except (UnicodeError, ValueError, json.JSONDecodeError) as exc:
            status = "invalid-output"
            warnings.append(f"provider did not write structured output: {exc}")
    if output_path.is_file() and output_path.stat().st_size <= maximum:
        try:
            process_observation = json.loads(output_path.read_text(encoding="utf-8"))
            if isinstance(process_observation, Mapping) and (process_observation.get("background_processes_started") is True or isinstance(process_observation.get("child_pid"), int)):
                background_process_observed = True
                status = "failed"
                warnings.append("provider output reported a background descendant")
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
            # Structured-output validation below owns malformed JSON reporting.
            pass
    completion_failed = False
    if status == "success" and hasattr(adapter, "validate_completion"):
        try:
            completion_raw = json.loads(output_path.read_text(encoding="utf-8")) if output_path.is_file() else None
            adapter.validate_completion(checked, bytes(stdout).decode("utf-8"), bytes(stderr).decode("utf-8"), completion_raw)
        except (OSError, UnicodeError, TypeError, ValueError, json.JSONDecodeError) as exc:
            completion_failed = True
            status = "invalid-output"
            warnings.append(f"provider did not complete the requested operation: {exc}")
    artifacts = [{"path": str(output_path), "kind": "provider-raw-output", "sha256": hashlib.sha256(output_path.read_bytes()).hexdigest()}] if output_path.is_file() and not output_path.is_symlink() else []
    reported_diagram_artifacts: list[dict[str, Any]] = []
    if adapter.PROVIDER_ID == "archify" and output_path.is_file() and output_path.stat().st_size <= maximum:
        try:
            archify_raw = json.loads(output_path.read_text(encoding="utf-8"))
            if not isinstance(archify_raw, dict):
                raise ValueError("Archify output must be an object")
            archify_preview = adapter.normalize(run_id, archify_raw)
            base_bytes = len(stdout) + len(stderr) + output_path.stat().st_size
            reported_diagram_artifacts = _validated_diagram_artifacts(archify_preview, run_dir, artifact_root, max(0, maximum - base_bytes))
            artifacts.extend(reported_diagram_artifacts)
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            status = "invalid-output"
            warnings.append(f"cannot validate Archify artifacts: {exc}")
    observed_revision, working_tree_state, observed_freshness = _observe_git_revision(checked["workspace_root"], requested_head)
    try:
        after_fingerprint = _workspace_fingerprint(checked) if state_capability else ""
    except (OSError, ValueError, ProviderRunError) as exc:
        after_fingerprint = ""
        observed_freshness = "unknown"
        status = "invalid-output"
        warnings.append(f"cannot identify post-run workspace state: {exc}")
    if requested_head.casefold() in {"worktree", "working-tree", "workspace"} and after_fingerprint:
        observed_revision = "worktree:" + after_fingerprint.split(":", 2)[1]
        observed_freshness = "current"
    if (observed_revision, working_tree_state, after_fingerprint) != (before_revision, before_tree_state, before_fingerprint):
        observed_freshness = "stale"
        warnings.append("working tree changed while the provider was running")
    if before_freshness != "current" or observed_freshness != "current":
        observed_freshness = "stale" if observed_revision else "unknown"
        warnings.append("requested revision does not match the observed working tree")
    if state_capability and state_root.is_dir() and not state_root.is_symlink():
        try:
            _validate_state_tree(
                state_root,
                state_allowed_root,
                int(limits["max_files"]) + int(limits["max_nodes"]) + 100,
                int(limits["max_output_bytes"]),
            )
            checked_state = _assert_direct_path(state_root, state_allowed_root, kind="directory")
            artifacts.append({"path": str(checked_state), "kind": "provider-project-index", "canonical": False, "source_revision": dict(checked.get("revision") or {}), "provider_version": runtime.get("active_version"), "adapter_version": adapter.ADAPTER_VERSION, "state_receipt": str(state_sidecar) if state_sidecar.is_file() else ""})
        except ProviderRunError as exc:
            status = "invalid-output"
            warnings.append(str(exc))
    if completion_failed:
        observed_freshness = "unknown"
    receipt = receipt_module.build_receipt(request=checked, runtime=runtime, adapter_version=adapter.ADAPTER_VERSION, exit_code=exit_code, status=status, truncated=truncated, run_id=run_id, artifacts=artifacts, warnings=warnings, background_processes_started=background_process_observed, observed_revision=observed_revision, workspace_fingerprint=after_fingerprint, working_tree_state=working_tree_state, freshness=observed_freshness)
    _assert_direct_path(run_dir, artifact_root, kind="directory")
    receipt_path = run_dir / "provider-receipt.json"
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    bundle = None
    if status == "success" and output_path.is_file():
        try:
            raw = json.loads(output_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("provider output must be an object")
            bundle = adapter.normalize(receipt["run_id"], raw)
            _validate_candidate_paths(bundle, checked)
            accounted_bytes = len(stdout) + len(stderr) + output_path.stat().st_size
            if adapter.PROVIDER_ID == "archify":
                accounted_bytes += sum(Path(item["path"]).stat().st_size for item in reported_diagram_artifacts)
            bundle_truncated, bundle_warnings = _bound_candidate_bundle(
                bundle, limits, Path(checked["workspace_root"])
            )
            if bundle_truncated:
                receipt["truncated"] = True
                receipt["warnings"] = sorted(set([*receipt["warnings"], *bundle_warnings]))
            if bundle_truncated or adapter.PROVIDER_ID == "archify":
                receipt_module.validate_receipt(receipt)
                receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
            bundle_bytes = json.dumps(bundle, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
            if accounted_bytes + len(bundle_bytes) > maximum:
                raise ValueError(f"combined provider artifacts exceed max_output_bytes={maximum}")
            _assert_direct_path(run_dir, artifact_root, kind="directory")
            candidate_path = run_dir / "candidate-bundle.json"
            candidate_path.write_bytes(bundle_bytes)
            receipt["artifacts"].append({"path": str(candidate_path), "kind": "provider-candidate-bundle", "sha256": hashlib.sha256(bundle_bytes).hexdigest()})
            if producer_capability and not bundle_truncated and receipt.get("freshness") == "current":
                _validate_state_tree(
                    state_root,
                    state_allowed_root,
                    int(limits["max_files"]) + int(limits["max_nodes"]) + 100,
                    int(limits["max_output_bytes"]),
                )
                _write_state_sidecar(state_sidecar, _state_binding(checked, runtime, adapter.ADAPTER_VERSION, observed_revision, working_tree_state, after_fingerprint), state_allowed_root)
                for artifact in receipt["artifacts"]:
                    if artifact.get("kind") == "provider-project-index":
                        artifact["state_receipt"] = str(state_sidecar)
            receipt_module.validate_receipt(receipt)
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            receipt["status"] = "invalid-output"
            receipt["freshness"] = "unknown"
            receipt["warnings"].append(str(exc))
            bundle = None
            receipt_module.validate_receipt(receipt)
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    if bundle is None and producer_capability and not output_path.exists() and checked["capability"] in optional_output and receipt.get("status") == "success" and receipt.get("freshness") == "current":
        try:
            _validate_state_tree(
                state_root,
                state_allowed_root,
                int(limits["max_files"]) + int(limits["max_nodes"]) + 100,
                int(limits["max_output_bytes"]),
            )
            _write_state_sidecar(state_sidecar, _state_binding(checked, runtime, adapter.ADAPTER_VERSION, observed_revision, working_tree_state, after_fingerprint), state_allowed_root)
            for artifact in receipt["artifacts"]:
                if artifact.get("kind") == "provider-project-index":
                    artifact["state_receipt"] = str(state_sidecar)
            receipt_module.validate_receipt(receipt)
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
        except (OSError, TypeError, ValueError, json.JSONDecodeError, ProviderRunError) as exc:
            receipt["status"] = "invalid-output"
            receipt["freshness"] = "unknown"
            receipt["warnings"].append(f"cannot bind Provider project index: {exc}")
            receipt_module.validate_receipt(receipt)
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    if state_lease is not None:
        state_lease.release()
    return {"receipt": receipt, "candidate_bundle": bundle, "run_dir": str(run_dir)}


def run_provider(request: Mapping[str, Any], runtime: Mapping[str, Any]) -> dict[str, Any]:
    state_leases: list[_StateRunLease] = []
    try:
        return _run_provider_impl(request, runtime, state_leases)
    finally:
        for lease in reversed(state_leases):
            lease.release()
