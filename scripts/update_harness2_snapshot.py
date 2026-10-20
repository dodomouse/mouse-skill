#!/usr/bin/env python3
"""Export an exact local Git commit; never fetch, create refs, or replace a snapshot."""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_ROOT = ROOT / "3rd-project" / "harness2"
MANIFEST_PATH = ROOT / "3rd-project" / "harness2.upstream.json"
MODULE_PATH = ROOT / "wuyong-task-wizard/internal-runtime/harness2-tool/snapshot.py"
_spec = importlib.util.spec_from_file_location("harness2_snapshot_verifier", MODULE_PATH)
if _spec is None or _spec.loader is None:
    raise RuntimeError("Harness2 snapshot verifier is unavailable")
snapshot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(snapshot)
SnapshotError = snapshot.SnapshotError


def _git(source: Path, *arguments: str) -> bytes:
    environment = {
        **os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1",
        "GIT_OPTIONAL_LOCKS": "0",
    }
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(source), *arguments],
        check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=120, env=environment,
    )
    if result.returncode:
        raise SnapshotError(
            f"local Git command failed ({result.returncode}): "
            + result.stderr.decode("utf-8", errors="replace")[-2000:]
        )
    return result.stdout


def _export(source: Path, revision: str, target: Path) -> dict[str, Any]:
    commit = _git(source, "cat-file", "commit", revision)
    if snapshot.git_object_hash("commit", commit) != revision:
        raise SnapshotError("local Git commit identity mismatch")
    tree_match = re.match(rb"tree ([0-9a-f]{40})\n", commit)
    if tree_match is None:
        raise SnapshotError("Git commit does not have a valid root tree")
    tree = tree_match.group(1).decode("ascii")
    entries = _git(source, "ls-tree", "-r", "-z", "--full-tree", revision).split(b"\0")
    records: list[dict[str, Any]] = []
    directories: set[str] = set()
    seen_paths: set[str] = set()
    total = 0
    for entry in entries:
        if not entry:
            continue
        header, raw_name = entry.split(b"\t", 1)
        mode, kind, identity = header.decode("ascii").split(" ")
        name = snapshot.safe_relative(raw_name.decode("utf-8"))
        if mode not in {"100644", "100755"} or kind != "blob":
            raise SnapshotError(f"only regular tracked files are supported: {name}")
        if name.casefold() in seen_paths:
            raise SnapshotError(f"duplicate or case-colliding Git path: {name}")
        seen_paths.add(name.casefold())
        data = _git(source, "cat-file", "blob", identity)
        if snapshot.git_object_hash("blob", data) != identity:
            raise SnapshotError(f"local Git blob identity mismatch: {name}")
        total += len(data)
        if total > snapshot.MAX_TREE_BYTES or len(records) >= snapshot.MAX_FILE_COUNT:
            raise SnapshotError("upstream tree exceeds snapshot limits")
        output = target / name
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            stream.write(data)
        if os.name != "nt":
            output.chmod(0o755 if mode == "100755" else 0o644)
        records.append({
            "path": name, "mode": mode, "bytes": len(data),
            "git_blob": identity, "sha256": hashlib.sha256(data).hexdigest(),
        })
        directories.update(parent.as_posix() for parent in Path(name).parents if str(parent) != ".")
    manifest = {
        "schema_version": snapshot.SCHEMA_VERSION,
        "project": "harness2",
        "upstream": {
            "repository": "google-research/harness2", "url": snapshot.UPSTREAM_URL,
            "commit": revision, "tree": tree,
            "commit_object_base64": base64.b64encode(commit).decode("ascii"),
        },
        "snapshot": {
            "file_count": len(records), "directory_count": len(directories),
            "total_bytes": total, "files": records,
        },
    }
    snapshot.validate_manifest(manifest)
    return manifest


def sync(source_repo: Path, revision: str, root: Path = SNAPSHOT_ROOT,
         manifest_path: Path = MANIFEST_PATH) -> dict[str, Any]:
    """Fresh export or verified same-commit no-op; existing trees are never replaced."""
    if re.fullmatch(r"[0-9a-f]{40}", revision) is None:
        raise SnapshotError("--revision must be a full lowercase 40-character commit identity")
    source = snapshot.plain_path(source_repo)
    root = snapshot.plain_path(root, allow_missing=True)
    manifest_path = snapshot.plain_path(manifest_path, allow_missing=True)
    if root.exists() or manifest_path.exists():
        manifest = snapshot.verify(root, manifest_path)
        if manifest["upstream"]["commit"] != revision:
            raise SnapshotError(
                "an existing snapshot has another revision; automatic replacement is unsupported; "
                "export into a new reviewed destination instead"
            )
        return {"status": "unchanged", "manifest": manifest}
    if not root.parent.is_dir() or not manifest_path.parent.is_dir():
        raise SnapshotError("snapshot and manifest parent directories must already exist")
    with tempfile.TemporaryDirectory(prefix="harness2-snapshot-") as temporary:
        staging = Path(temporary)
        staged_root = staging / "harness2"
        staged_root.mkdir()
        manifest = _export(source, revision, staged_root)
        manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        staged_manifest = staging / "harness2.upstream.json"
        staged_manifest.write_bytes(manifest_bytes)
        snapshot.verify(staged_root, staged_manifest)
        # Exclusive creation claims this fresh destination. A partial failure is
        # retained and rejected by later syncs, never mistaken for a valid install.
        snapshot.plain_path(root.parent)
        snapshot.plain_path(manifest_path.parent)
        root.mkdir()
        for row in manifest["snapshot"]["files"]:
            output = root / row["path"]
            output.parent.mkdir(parents=True, exist_ok=True)
            snapshot.plain_path(output.parent)
            with (staged_root / row["path"]).open("rb") as source_stream, output.open("xb") as destination:
                while chunk := source_stream.read(1024 * 1024):
                    destination.write(chunk)
            if os.name != "nt":
                output.chmod(0o755 if row["mode"] == "100755" else 0o644)
        snapshot.verify(root, staged_manifest)
        with manifest_path.open("xb") as stream:
            stream.write(manifest_bytes)
        snapshot.verify(root, manifest_path)
    return {"status": "created", "manifest": manifest}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("sync", help="fresh local export or verified same-revision no-op")
    export.add_argument("--source-repo", required=True, type=Path)
    export.add_argument("--revision", required=True, help="full Git commit identity")
    commands.add_parser("verify", help="verify every tracked file and the complete Git tree")
    args = parser.parse_args()
    try:
        if args.command == "sync":
            result = sync(args.source_repo, args.revision)
            manifest = result.pop("manifest")
        else:
            manifest = snapshot.verify(SNAPSHOT_ROOT, MANIFEST_PATH)
            result = {"status": "verified"}
        result.update({
            "project": "harness2", "commit": manifest["upstream"]["commit"],
            "tree": manifest["upstream"]["tree"],
            "file_count": manifest["snapshot"]["file_count"],
            "total_bytes": manifest["snapshot"]["total_bytes"],
        })
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (SnapshotError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
