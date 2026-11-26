#!/usr/bin/env python3
"""Reviewed offline document bridge for the locked Graphify distribution.

Graphify 0.9.106 deliberately makes ``--code-only`` skip documents, while its
regular ``extract`` command sends documents to a model backend.  This bridge
uses only the distribution's deterministic local extractors: Graphify's own
Markdown graph extractor and its PDF text reader.  It never performs semantic
enrichment and writes only the bounded structured output requested by the
Provider Hub.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.metadata
import json
import os
import stat
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

EXPECTED_DISTRIBUTION = "graphifyy"
EXPECTED_VERSION = "0.9.106"
MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdx", ".qmd"}
PDF_SUFFIXES = {".pdf"}
MAX_DOCUMENT_INPUT_BYTES = 50 * 1024 * 1024
MAX_REQUEST_BYTES = 1024 * 1024


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _source_id(path: Path, workspace: Path) -> str:
    relative = path.relative_to(workspace).as_posix()
    digest = hashlib.sha256(relative.encode("utf-8")).hexdigest()[:20]
    return f"evidence:graphify-document:{digest}"


def _is_indirect(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction) and is_junction():
        return True
    try:
        attributes = int(getattr(path.lstat(), "st_file_attributes", 0))
    except OSError:
        return False
    reparse = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    return bool(reparse and attributes & reparse)


def _checked_document_input(
    path: Path,
    workspace: Path,
    *,
    maximum: int | None = None,
) -> Path:
    """Return one direct, regular, bounded document below ``workspace``."""

    maximum = MAX_DOCUMENT_INPUT_BYTES if maximum is None else maximum
    lexical = Path(os.path.abspath(path))
    workspace_lexical = Path(os.path.abspath(workspace))
    if not _inside(lexical, workspace_lexical):
        raise ValueError(f"document input escapes the workspace: {path}")
    current = workspace_lexical
    if _is_indirect(current):
        raise ValueError(f"document workspace is indirect: {workspace}")
    for part in lexical.relative_to(workspace_lexical).parts:
        current = current / part
        if _is_indirect(current):
            raise ValueError(f"document input is indirect: {current}")
    resolved = lexical.resolve(strict=True)
    workspace_resolved = workspace_lexical.resolve(strict=True)
    if not resolved.is_file() or not _inside(resolved, workspace_resolved):
        raise ValueError(f"document input is not a direct workspace file: {path}")
    size = resolved.stat().st_size
    if size > maximum:
        raise ValueError(
            f"document input exceeds byte limit={maximum}: {resolved}"
        )
    return resolved


def _posix_open_directory(path: Path) -> int:
    """Open an absolute directory one component at a time without following links."""

    no_follow = int(getattr(os, "O_NOFOLLOW", 0))
    directory = int(getattr(os, "O_DIRECTORY", 0))
    if not no_follow or not directory or os.open not in os.supports_dir_fd:
        raise ValueError("document bridge requires POSIX dirfd and O_NOFOLLOW support")
    lexical = Path(os.path.abspath(path))
    if lexical.anchor != os.sep:
        raise ValueError(f"document directory is not an absolute POSIX path: {path}")
    cloexec = int(getattr(os, "O_CLOEXEC", 0))
    traverse_flags = int(getattr(os, "O_SEARCH", os.O_RDONLY)) | no_follow | directory | cloexec
    leaf_flags = os.O_RDONLY | no_follow | directory | cloexec
    parts = lexical.parts[1:]
    descriptor = os.open(os.sep, traverse_flags if parts else leaf_flags)
    try:
        for index, part in enumerate(parts):
            flags = leaf_flags if index == len(parts) - 1 else traverse_flags
            child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _windows_final_path(handle: int) -> str:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_final_path = kernel32.GetFinalPathNameByHandleW
    get_final_path.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_ulong]
    get_final_path.restype = ctypes.c_ulong
    size = get_final_path(ctypes.c_void_p(handle), None, 0, 0)
    if not size:
        raise ctypes.WinError(ctypes.get_last_error())
    buffer = ctypes.create_unicode_buffer(size + 1)
    observed = get_final_path(ctypes.c_void_p(handle), buffer, len(buffer), 0)
    if not observed or observed >= len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    value = buffer.value
    if value.startswith("\\\\?\\UNC\\"):
        return "\\\\" + value[8:]
    if value.startswith("\\\\?\\"):
        return value[4:]
    return value


def _windows_open_existing(path: Path, *, directory: bool) -> int:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_void_p,
    ]
    create_file.restype = ctypes.c_void_p
    file_read_attributes = 0x0080
    generic_read = 0x80000000
    share_read_write = 0x00000001 | 0x00000002
    open_existing = 3
    backup_semantics = 0x02000000
    open_reparse_point = 0x00200000
    handle = create_file(
        str(path),
        file_read_attributes if directory else generic_read,
        share_read_write,
        None,
        open_existing,
        open_reparse_point | (backup_semantics if directory else 0),
        None,
    )
    invalid = ctypes.c_void_p(-1).value
    if handle in (None, invalid):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(handle)


def _windows_close_handle(handle: int) -> None:
    if not ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(ctypes.c_void_p(handle)):
        raise ctypes.WinError(ctypes.get_last_error())


def _windows_handle_identity(handle: int) -> tuple[int, int, int]:
    from ctypes import wintypes

    class ByHandleFileInformation(ctypes.Structure):
        _fields_ = [
            ("attributes", wintypes.DWORD),
            ("creation_time_low", wintypes.DWORD),
            ("creation_time_high", wintypes.DWORD),
            ("access_time_low", wintypes.DWORD),
            ("access_time_high", wintypes.DWORD),
            ("write_time_low", wintypes.DWORD),
            ("write_time_high", wintypes.DWORD),
            ("volume_serial", wintypes.DWORD),
            ("size_high", wintypes.DWORD),
            ("size_low", wintypes.DWORD),
            ("link_count", wintypes.DWORD),
            ("file_index_high", wintypes.DWORD),
            ("file_index_low", wintypes.DWORD),
        ]

    info = ByHandleFileInformation()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_info = kernel32.GetFileInformationByHandle
    get_info.argtypes = [ctypes.c_void_p, ctypes.POINTER(ByHandleFileInformation)]
    get_info.restype = wintypes.BOOL
    if not get_info(ctypes.c_void_p(handle), ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if int(info.attributes) & 0x00000400:
        raise ValueError("document path resolved to a Windows reparse point")
    return (
        int(info.volume_serial),
        (int(info.file_index_high) << 32) | int(info.file_index_low),
        int(info.link_count),
    )


def _pin_document_workspace(workspace: Path, expected: os.stat_result) -> dict[str, Any]:
    lexical = Path(os.path.abspath(workspace))
    if os.name == "nt":
        handle = _windows_open_existing(lexical, directory=True)
        try:
            identity = _windows_handle_identity(handle)
            final_path = Path(os.path.abspath(_windows_final_path(handle)))
            expected_path = lexical.resolve(strict=True)
            if (
                _is_indirect(lexical)
                or not final_path.is_dir()
                or final_path != expected_path
                or int(expected.st_ino) != identity[1]
            ):
                raise ValueError(f"document workspace is indirect or unavailable: {workspace}")
            return {"kind": "windows", "handle": handle, "identity": identity, "final_path": final_path}
        except BaseException:
            _windows_close_handle(handle)
            raise
    descriptor = _posix_open_directory(lexical)
    opened = os.fstat(descriptor)
    if not stat.S_ISDIR(opened.st_mode) or _document_identity(opened) != _document_identity(expected):
        os.close(descriptor)
        raise ValueError(f"document workspace changed while it was opened: {workspace}")
    return {"kind": "posix", "descriptor": descriptor, "identity": _document_identity(opened)}


def _close_workspace_pin(pin: Mapping[str, Any]) -> None:
    if pin.get("kind") == "windows":
        _windows_close_handle(int(pin["handle"]))
    else:
        os.close(int(pin["descriptor"]))


def _open_document_handle(path: Path, workspace: Path, pin: Mapping[str, Any]) -> int:
    """Open one file through the pinned workspace without following indirection."""

    relative = Path(os.path.abspath(path)).relative_to(Path(os.path.abspath(workspace)))
    if not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise ValueError(f"document input has an invalid workspace-relative path: {path}")
    if pin.get("kind") == "windows":
        current = _windows_open_existing(Path(os.path.abspath(workspace)), directory=True)
        try:
            if _windows_handle_identity(current) != pin.get("identity"):
                raise ValueError("document workspace identity changed before file open")
        finally:
            _windows_close_handle(current)
        handle = _windows_open_existing(Path(os.path.abspath(path)), directory=False)
        try:
            identity = _windows_handle_identity(handle)
            final_path = Path(os.path.abspath(_windows_final_path(handle)))
            workspace_final = Path(pin["final_path"])
            if not _inside(final_path, workspace_final) or identity[2] != 1:
                raise ValueError(f"document input escaped its pinned workspace or is linked: {path}")
            import msvcrt

            descriptor = msvcrt.open_osfhandle(
                handle,
                os.O_RDONLY | int(getattr(os, "O_BINARY", 0)),
            )
            handle = -1
            return descriptor
        finally:
            if handle >= 0:
                _windows_close_handle(handle)

    # Re-open the lexical workspace stepwise to detect an ancestor replacement,
    # then traverse from the already pinned workspace descriptor.
    observed_workspace = _posix_open_directory(Path(os.path.abspath(workspace)))
    try:
        if _document_identity(os.fstat(observed_workspace)) != pin.get("identity"):
            raise ValueError("document workspace identity changed before file open")
    finally:
        os.close(observed_workspace)
    descriptor = os.dup(int(pin["descriptor"]))
    directory_flags = (
        os.O_RDONLY
        | int(getattr(os, "O_DIRECTORY"))
        | int(getattr(os, "O_NOFOLLOW"))
        | int(getattr(os, "O_CLOEXEC", 0))
    )
    try:
        for part in relative.parts[:-1]:
            child = os.open(part, directory_flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        file_descriptor = os.open(
            relative.parts[-1],
            os.O_RDONLY | int(getattr(os, "O_NOFOLLOW")) | int(getattr(os, "O_CLOEXEC", 0)),
            dir_fd=descriptor,
        )
        return file_descriptor
    finally:
        os.close(descriptor)


def _document_identity(value: os.stat_result) -> tuple[int, int, int, int]:
    return (
        int(value.st_dev),
        int(value.st_ino),
        int(value.st_size),
        int(getattr(value, "st_mtime_ns", int(value.st_mtime * 1_000_000_000))),
    )


def _read_document_bytes(
    path: Path,
    workspace: Path,
    *,
    maximum: int | None = None,
) -> tuple[Path, bytes, str]:
    """Read and hash the same verified file-descriptor payload exactly once."""

    maximum = MAX_DOCUMENT_INPUT_BYTES if maximum is None else maximum
    workspace_lexical = Path(os.path.abspath(workspace))
    if _is_indirect(workspace_lexical) or not workspace_lexical.is_dir():
        raise ValueError(f"document workspace is indirect or unavailable: {workspace}")
    workspace_expected = os.lstat(workspace_lexical)
    checked = _checked_document_input(path, workspace_lexical, maximum=maximum)
    pin = _pin_document_workspace(workspace_lexical, workspace_expected)
    try:
        expected = os.lstat(checked)
        if not stat.S_ISREG(expected.st_mode) or expected.st_nlink != 1:
            raise ValueError(f"document input is linked or not a regular file: {checked}")
        descriptor = _open_document_handle(checked, workspace_lexical, pin)
        try:
            opened = os.fstat(descriptor)
            if (
                not stat.S_ISREG(opened.st_mode)
                or opened.st_nlink != 1
                or _document_identity(opened) != _document_identity(expected)
            ):
                raise ValueError(f"document input changed between validation and open: {checked}")
            if opened.st_size > maximum:
                raise ValueError(f"document input exceeds byte limit={maximum}: {checked}")
            with os.fdopen(descriptor, "rb", closefd=True) as handle:
                descriptor = -1
                payload = handle.read(maximum + 1)
                after = os.fstat(handle.fileno())
            if len(payload) > maximum:
                raise ValueError(f"document input grew beyond byte limit={maximum}: {checked}")
            if _document_identity(after) != _document_identity(opened) or len(payload) != opened.st_size:
                raise ValueError(f"document input changed while it was read: {checked}")
        finally:
            if descriptor >= 0:
                os.close(descriptor)
    finally:
        _close_workspace_pin(pin)
    return checked, payload, hashlib.sha256(payload).hexdigest()


def _write_snapshot(root: Path, relative: Path, payload: bytes) -> Path:
    destination = root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    return destination


def _checked_artifact_root(value: Any) -> Path:
    root = Path(os.path.abspath(str(value or "")))
    if not str(value or "") or _is_indirect(root) or not root.is_dir():
        raise ValueError(f"Graphify artifact_root is indirect or unavailable: {root}")
    current = Path(root.anchor)
    for part in root.parts[1:]:
        current = current / part
        if _is_indirect(current):
            raise ValueError(f"Graphify artifact_root ancestry is indirect: {current}")
    expected = os.lstat(root)
    if not stat.S_ISDIR(expected.st_mode):
        raise ValueError(f"Graphify artifact_root is not a directory: {root}")
    pin = _pin_document_workspace(root, expected)
    _close_workspace_pin(pin)
    return root


def _checked_output_path(path: Path, artifact_root: Path) -> Path:
    output = Path(os.path.abspath(path))
    root = Path(os.path.abspath(artifact_root))
    if not _inside(output, root) or output == root:
        raise ValueError(f"Graphify output escapes artifact_root: {output}")
    current = root
    for part in output.relative_to(root).parts[:-1]:
        current = current / part
        if _is_indirect(current) or not current.is_dir():
            raise ValueError(f"Graphify output parent is indirect or unavailable: {current}")
    if _is_indirect(output) or output.exists():
        raise ValueError(f"Graphify output already exists or is indirect: {output}")
    resolved_parent = output.parent.resolve(strict=True)
    resolved_root = root.resolve(strict=True)
    if not _inside(resolved_parent, resolved_root):
        raise ValueError(f"Graphify output parent escapes artifact_root: {output.parent}")
    return output


def _write_output(path: Path, artifact_root: Path, payload: bytes) -> None:
    output = _checked_output_path(path, artifact_root)
    with output.open("xb") as handle:
        opened = os.fstat(handle.fileno())
        if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
            raise ValueError(f"Graphify output is linked or not a regular file: {output}")
        resolved = output.resolve(strict=True)
        if _is_indirect(output) or not _inside(resolved, artifact_root.resolve(strict=True)):
            raise ValueError(f"Graphify output escaped artifact_root while opening: {output}")
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())


def _original_snapshot_path(value: Any, snapshot_root: Path, workspace: Path) -> str:
    """Translate a Graphify-emitted snapshot path back to its workspace file."""

    if not isinstance(value, str) or not value:
        return str(value or "")
    candidate = Path(value).resolve(strict=False)
    try:
        relative = candidate.relative_to(snapshot_root.resolve(strict=True))
    except ValueError:
        return value
    original = (workspace / relative).resolve(strict=False)
    if not _inside(original, workspace):
        raise ValueError("Graphify document reference escaped the workspace")
    return str(original)


def _iter_documents(request: Mapping[str, Any]) -> Iterable[Path]:
    workspace = Path(str(request["workspace_root"])).resolve(strict=True)
    scope = request["scope"]
    include = list(scope.get("include") or [])
    roots = [workspace / item for item in include] if include else [workspace]
    blocked = [workspace / item for item in [*scope.get("exclude", []), *scope.get("no_touch", [])]]
    maximum = int(request["limits"]["max_files"])
    count = 0

    for root in roots:
        if _is_indirect(root):
            raise ValueError(f"document include root is indirect: {root}")
        root = root.resolve(strict=True)
        if not _inside(root, workspace):
            raise ValueError(f"document include root escapes the workspace: {root}")
        candidates: Iterable[Path]
        if root.is_file():
            candidates = [root]
        else:
            found: list[Path] = []
            for current, directories, files in os.walk(root, topdown=True, followlinks=False):
                current_path = Path(current)
                directories[:] = sorted(
                    name
                    for name in directories
                    if not _is_indirect(current_path / name)
                    and not any(_inside((current_path / name).resolve(), item.resolve(strict=False)) for item in blocked)
                    and name not in {".git", ".codegraph", ".codegraph-wuyong"}
                )
                found.extend(current_path / name for name in sorted(files))
            candidates = found
        for candidate in candidates:
            suffix = candidate.suffix.casefold()
            if suffix not in MARKDOWN_SUFFIXES | PDF_SUFFIXES:
                continue
            resolved = _checked_document_input(candidate, workspace)
            if any(_inside(resolved, item.resolve(strict=False)) for item in blocked):
                continue
            count += 1
            if count > maximum:
                raise ValueError(f"document input exceeds max_files={maximum}")
            yield resolved


def _markdown(
    snapshot_path: Path,
    source_path: Path,
    workspace: Path,
    snapshot_root: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from graphify.extractors.base import _file_stem, _make_id
    from graphify.extractors.markdown import extract_markdown

    raw = extract_markdown(snapshot_path)
    if raw.get("error"):
        raise ValueError(f"Graphify Markdown extraction failed for {source_path}: {raw['error']}")
    evidence_id = _source_id(source_path, workspace)
    relative = source_path.relative_to(workspace).as_posix()
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    id_map: dict[str, str] = {}
    stable_ids: set[str] = set()
    for value in raw.get("nodes", []):
        item = dict(value)
        raw_id = str(item.get("id") or "")
        if item.get("node_kind") == "page":
            stable_id = _make_id(str(source_path))
        else:
            stable_id = _make_id(_file_stem(source_path), str(item.get("label") or ""))
            if stable_id in stable_ids:
                location = str(item.get("source_location") or "")
                stable_id = _make_id(
                    _file_stem(source_path),
                    str(item.get("label") or ""),
                    location.removeprefix("L") or location,
                )
        if not raw_id or stable_id in stable_ids:
            raise ValueError(f"Graphify Markdown node identity is invalid for {source_path}")
        id_map[raw_id] = stable_id
        stable_ids.add(stable_id)
        item["id"] = stable_id
        item.setdefault("confidence", "EXTRACTED")
        item["source_file"] = str(source_path)
        item.setdefault("source_location", "L1")
        item["source_reference"] = {
            "workspace_relative_path": relative,
            "locator": str(item["source_location"]),
        }
        item["evidence_ids"] = [evidence_id]
        nodes.append(item)
    for value in raw.get("edges", []):
        item = dict(value)
        item["source"] = id_map.get(str(item.get("source") or ""), str(item.get("source") or ""))
        item.setdefault("confidence", "EXTRACTED")
        item["source_file"] = str(source_path)
        if "target_file" in item:
            item["target_file"] = _original_snapshot_path(
                item["target_file"], snapshot_root, workspace
            )
            item["target"] = _make_id(item["target_file"])
        else:
            item["target"] = id_map.get(str(item.get("target") or ""), str(item.get("target") or ""))
        item.setdefault("source_location", "L1")
        item["source_reference"] = {
            "workspace_relative_path": relative,
            "locator": str(item["source_location"]),
        }
        item["evidence_ids"] = [evidence_id]
        edges.append(item)
    return nodes, edges


def _pdf(
    snapshot_path: Path,
    source_path: Path,
    workspace: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from graphify.detect import extract_pdf_text
    from pypdf import PdfReader

    # Calling the Graphify entry is intentional: it applies the locked
    # distribution's file-size and PDF handling policy.  Per-page reads below
    # add source anchors that its aggregate helper does not retain.
    aggregate = extract_pdf_text(snapshot_path)
    reader = PdfReader(str(snapshot_path))
    page_texts = [page.extract_text() or "" for page in reader.pages]
    if aggregate.strip() and not any(text.strip() for text in page_texts):
        raise ValueError(f"Graphify extracted PDF text but page anchors were unavailable: {source_path}")
    evidence_id = _source_id(source_path, workspace)
    relative = source_path.relative_to(workspace).as_posix()
    document_id = "pdf:" + hashlib.sha256(relative.encode("utf-8")).hexdigest()[:24]
    nodes: list[dict[str, Any]] = [{
        "id": document_id,
        "label": source_path.name,
        "file_type": "paper",
        "node_kind": "document",
        "source_file": str(source_path),
        "source_location": "P1",
        "source_reference": {"workspace_relative_path": relative, "locator": "P1"},
        "confidence": "EXTRACTED",
        "evidence_ids": [evidence_id],
    }]
    edges: list[dict[str, Any]] = []
    for number, text in enumerate(page_texts, 1):
        clean = " ".join(text.split())
        page_id = f"{document_id}:page:{number}"
        nodes.append({
            "id": page_id,
            "label": clean[:160] or f"{source_path.name} page {number}",
            "file_type": "paper",
            "node_kind": "page",
            "text_excerpt": clean[:1000],
            "source_file": str(source_path),
            "source_location": f"P{number}",
            "source_reference": {"workspace_relative_path": relative, "locator": f"P{number}"},
            "confidence": "EXTRACTED",
            "evidence_ids": [evidence_id],
        })
        edges.append({
            "source": document_id,
            "target": page_id,
            "relation": "contains",
            "source_file": str(source_path),
            "source_location": f"P{number}",
            "source_reference": {"workspace_relative_path": relative, "locator": f"P{number}"},
            "confidence": "EXTRACTED",
            "evidence_ids": [evidence_id],
        })
    return nodes, edges


def run(request: Mapping[str, Any]) -> dict[str, Any]:
    if importlib.metadata.version(EXPECTED_DISTRIBUTION) != EXPECTED_VERSION:
        raise ValueError("managed Graphify distribution identity mismatch")
    if request.get("capability") != "document-extraction" or request.get("network_policy") != "offline":
        raise ValueError("Graphify document bridge accepts only offline document-extraction")
    workspace = Path(str(request["workspace_root"])).resolve(strict=True)
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []
    document_paths = list(_iter_documents(request))
    documents = [_read_document_bytes(path, workspace) for path in document_paths]
    with tempfile.TemporaryDirectory(prefix="graphify-document-snapshot-") as snapshot_raw:
        snapshot_root = Path(snapshot_raw).resolve(strict=True)
        snapshots = {
            source_path: _write_snapshot(
                snapshot_root, source_path.relative_to(workspace), payload
            )
            for source_path, payload, _digest in documents
        }
        for source_path, _payload, content_sha256 in documents:
            snapshot_path = snapshots[source_path]
            document_nodes, document_edges = (
                _markdown(snapshot_path, source_path, workspace, snapshot_root)
                if source_path.suffix.casefold() in MARKDOWN_SUFFIXES
                else _pdf(snapshot_path, source_path, workspace)
            )
            evidence_id = _source_id(source_path, workspace)
            nodes.extend(document_nodes)
            edges.extend(document_edges)
            observations.append({
                "id": evidence_id,
                "kind": "provider-source-document",
                "source_path": str(source_path),
                "locator": "document",
                "content_sha256": content_sha256,
            })
    result = {
        "nodes": nodes,
        "edges": edges,
        "impacts": [],
        "test_gaps": [],
        "communities": [],
        "code_business_links": [],
        "evidence_observations": observations,
        "confidence": [],
        "unresolved_identities": [],
        "warnings": [],
        "document_extraction": {
            "files": len(documents),
            "markdown": sum(path.suffix.casefold() in MARKDOWN_SUFFIXES for path, _payload, _digest in documents),
            "pdf": sum(path.suffix.casefold() in PDF_SUFFIXES for path, _payload, _digest in documents),
            "semantic_enrichment": "not-requested",
        },
    }
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True).encode("utf-8")
    if len(encoded) > int(request["limits"]["max_output_bytes"]):
        raise ValueError("Graphify document output exceeds max_output_bytes")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    request_path = Path(os.path.abspath(args.request))
    request_path, initial_request, initial_digest = _read_document_bytes(
        request_path,
        request_path.parent,
        maximum=MAX_REQUEST_BYTES,
    )
    request = json.loads(initial_request.decode("utf-8-sig"))
    artifact_root = _checked_artifact_root(request.get("artifact_root"))
    request_path, verified_request, verified_digest = _read_document_bytes(
        request_path,
        artifact_root,
        maximum=MAX_REQUEST_BYTES,
    )
    if initial_digest != verified_digest or initial_request != verified_request:
        raise ValueError("Graphify Provider request changed while its artifact_root was validated")
    output_path = _checked_output_path(Path(args.output), artifact_root)
    result = run(request)
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True).encode("utf-8")
    _write_output(output_path, artifact_root, encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
