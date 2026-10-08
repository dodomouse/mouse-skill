#!/usr/bin/env python3
"""Import a complete, immutable Git tree and its standalone CLI from a local checkout."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "3rd-project/answer-me-with-html"
MANIFEST = ROOT / "3rd-project/answer-me-with-html.upstream.json"
RUNTIME = ROOT / "wuyong-answer-html/scripts/vendor"
UPSTREAM = "https://github.com/QingYunA/answer-me-with-html.git"
BUNDLE = "skills/answer-me-with-html/scripts/am.mjs"
RUNTIME_FILES = {"am.mjs": BUNDLE, "LICENSE": "LICENSE"}


class SnapshotError(ValueError):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(source, *args):
    result = subprocess.run(["git", "-C", str(source), *args], capture_output=True, check=False)
    if result.returncode:
        raise SnapshotError(result.stderr.decode("utf-8", errors="replace").strip())
    return result.stdout


def safe_path(value):
    path = PurePosixPath(value)
    if (not value or path.is_absolute() or path.as_posix() != value
            or any(part in {".", "..", ".git"} for part in path.parts)
            or "\\" in value or ":" in value or "\0" in value):
        raise SnapshotError(f"unsafe snapshot path: {value!r}")
    return path


def source_identity(source, ref):
    commit = git(source, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode().strip()
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise SnapshotError("expected a full SHA-1 commit identity")
    package = json.loads(git(source, "show", f"{commit}:package.json"))
    if package.get("name") != "answer-me-with-html" or package.get("license") != "MIT":
        raise SnapshotError("unexpected upstream package identity/license")
    return commit, package["version"]


def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise SnapshotError(f"not a regular directory: {root}")
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise SnapshotError(f"symlink in snapshot: {path}")
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            safe_path(rel)
            data = path.read_bytes()
            files[rel] = {"sha256": digest(data), "size": len(data)}
        elif not path.is_dir():
            raise SnapshotError(f"special entry in snapshot: {path}")
    return files


def verify(snapshot=None, manifest_path=None, runtime=None):
    snapshot = snapshot or SNAPSHOT
    manifest_path = manifest_path or MANIFEST
    runtime = runtime or RUNTIME
    if manifest_path.is_symlink():
        raise SnapshotError("manifest must not be a symlink")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (manifest.get("schema_version") != "wuyong-answer-html-upstream/v1"
            or manifest.get("upstream") != UPSTREAM
            or not re.fullmatch(r"[a-f0-9]{40}", manifest.get("commit", ""))):
        raise SnapshotError("invalid upstream manifest identity")
    actual = inventory(snapshot)
    expected = {p: {k: v[k] for k in ("sha256", "size")} for p, v in manifest["files"].items()}
    if actual != expected:
        different = sorted(p for p in actual.keys() | expected.keys() if actual.get(p) != expected.get(p))
        raise SnapshotError(f"snapshot integrity mismatch: {different[:10]}")
    for rel, entry in manifest["files"].items():
        data = (snapshot / safe_path(rel)).read_bytes()
        blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if blob != entry["git_blob"] or entry["mode"] not in {"100644", "100755"}:
            raise SnapshotError(f"invalid Git blob identity: {rel}")
        if os.name != "nt" and bool((snapshot / rel).stat().st_mode & 0o111) != (entry["mode"] == "100755"):
            raise SnapshotError(f"snapshot executable mode mismatch: {rel}")
    runtime_expected = {name: expected[source] for name, source in RUNTIME_FILES.items()}
    if inventory(runtime) != runtime_expected:
        raise SnapshotError("installed bundle/license differs from the fixed upstream snapshot")
    return {"status": "pass", "commit": manifest["commit"], "upstream_version": manifest["version"],
            "files": len(actual), "runtime_sha256": runtime_expected["am.mjs"]["sha256"]}


def sync(source, ref):
    commit, version = source_identity(source, ref)
    # Never discard a local snapshot or installed-bundle edit during an upgrade.
    if any(p.exists() or p.is_symlink() for p in (SNAPSHOT, MANIFEST, RUNTIME)):
        verify()
    for parent in (SNAPSHOT.parent, RUNTIME.parent):
        if parent.is_symlink() or not parent.resolve().is_relative_to(ROOT):
            raise SnapshotError(f"unsafe destination parent: {parent}")
        parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".answer-html-sync-", dir=SNAPSHOT.parent))
    safe_to_cleanup = True
    try:
        tree = stage / "tree"
        tree.mkdir()
        files = {}
        seen = set()
        entries = git(source, "ls-tree", "-rz", commit).split(b"\0")
        for entry in filter(None, entries):
            info, raw_path = entry.split(b"\t", 1)
            mode, kind, blob = info.decode().split()
            rel = raw_path.decode("utf-8")
            path = safe_path(rel)
            if mode not in {"100644", "100755"} or kind != "blob" or rel.casefold() in seen:
                raise SnapshotError(f"unsupported Git tree entry: {rel}")
            seen.add(rel.casefold())
            data = git(source, "cat-file", "blob", blob)
            target = tree / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(0o755 if mode == "100755" else 0o644)
            files[rel] = {"mode": mode, "git_blob": blob, "sha256": digest(data), "size": len(data)}
        runtime = stage / "runtime"
        runtime.mkdir()
        for name, rel in RUNTIME_FILES.items():
            shutil.copy2(tree / rel, runtime / name)
        manifest = stage / "manifest.json"
        manifest.write_text(json.dumps({"schema_version": "wuyong-answer-html-upstream/v1", "upstream": UPSTREAM,
            "commit": commit, "tree": git(source, "rev-parse", f"{commit}^{{tree}}").decode().strip(),
            "version": version, "license": "MIT", "files": files}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        verify(tree, manifest, runtime)
        replacements = [(tree, SNAPSHOT), (runtime, RUNTIME), (manifest, MANIFEST)]
        installed, backups = [], []
        safe_to_cleanup = False
        try:
            for index, (new, destination) in enumerate(replacements):
                if destination.exists():
                    backup = stage / f"backup-{index}"
                    destination.rename(backup)
                    backups.append((backup, destination))
                new.rename(destination)
                installed.append(destination)
            result = verify()
            safe_to_cleanup = True
            return result
        except BaseException as original:
            try:
                for destination in reversed(installed):
                    if destination.is_dir():
                        shutil.rmtree(destination)
                    else:
                        destination.unlink()
                for backup, destination in reversed(backups):
                    backup.rename(destination)
                safe_to_cleanup = True
            except BaseException as rollback:
                raise SnapshotError(f"publish failed: {original}; rollback failed: {rollback}; backups retained at {stage}") from rollback
            raise
    finally:
        if safe_to_cleanup:
            shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("sync", "check", "verify"))
    parser.add_argument("--source", type=Path, help="local upstream Git checkout, read only")
    parser.add_argument("--ref", default="HEAD", help="existing commit/ref in that checkout")
    args = parser.parse_args()
    try:
        if args.command == "verify":
            result = verify()
        else:
            if not args.source:
                parser.error("--source is required for check/sync")
            if args.command == "sync":
                result = sync(args.source.resolve(), args.ref)
            else:
                local = verify()
                commit, version = source_identity(args.source.resolve(), args.ref)
                result = {**local, "status": "current" if local["commit"] == commit else "update_available",
                          "candidate_commit": commit, "candidate_version": version}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (SnapshotError, OSError, ValueError, KeyError) as error:
        print(json.dumps({"status": "blocked", "error": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
