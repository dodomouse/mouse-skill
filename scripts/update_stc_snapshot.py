#!/usr/bin/env python3
"""Import and verify a complete STC Git snapshot from a local, read-only checkout."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "3rd-project/simplified-technical-chinese"
MANIFEST = ROOT / "3rd-project/simplified-technical-chinese.upstream.json"
RUNTIME = ROOT / "wuyong-simplified-technical-chinese/scripts/vendor"
UPSTREAM = "https://github.com/mzopedia/simplified-technical-chinese.git"
SCHEMA = "wuyong-simplified-technical-chinese-upstream/v1"
LICENSES = {"code": "MIT", "specification_and_vocabulary": "CC-BY-4.0"}
RUNTIME_FILES = (
    "tools/check.py", "规范.md", "词表.md", "LICENSE", "LICENSE-CC-BY-4.0",
    "tests/test_check.py", "examples/before.md", "examples/after.md",
)


class SnapshotError(ValueError):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def object_id(kind, data):
    return hashlib.sha1(f"{kind} {len(data)}\0".encode() + data).hexdigest()


def git(source, *args):
    result = subprocess.run(["git", "-C", str(source), *args], capture_output=True, check=False)
    if result.returncode:
        raise SnapshotError(result.stderr.decode("utf-8", errors="replace").strip())
    return result.stdout


def safe_path(value):
    if not isinstance(value, str):
        raise SnapshotError("snapshot path must be a string")
    path = PurePosixPath(value)
    if (not value or path.is_absolute() or path.as_posix() != value
            or any(part in {".", ".."} or part.casefold() == ".git" for part in path.parts)
            or "\\" in value or ":" in value or any(ord(c) < 32 or ord(c) == 127 for c in value)
            or unicodedata.normalize("NFC", value) != value
            or any(part.endswith((" ", ".")) for part in path.parts)
            or any(re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part) for part in path.parts)):
        raise SnapshotError(f"unsafe snapshot path: {value!r}")
    return path


def upstream_version(spec):
    match = re.match(r"# 简明技术中文规范（([0-9]+(?:\.[0-9]+)+)）", spec.decode("utf-8"))
    if not match:
        raise SnapshotError("unexpected upstream specification identity/version")
    return match.group(1)


def source_identity(source, ref):
    commit = git(source, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode().strip()
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise SnapshotError("expected a full SHA-1 commit identity")
    version = upstream_version(git(source, "show", f"{commit}:规范.md"))
    if (not git(source, "show", f"{commit}:LICENSE").startswith(b"MIT License\n")
            or not git(source, "show", f"{commit}:LICENSE-CC-BY-4.0").startswith(b"Attribution 4.0 International\n")):
        raise SnapshotError("unexpected upstream licenses; review the new licensing before import")
    return commit, version


def git_tree_id(files):
    """Reconstruct Git tree objects, binding every path, mode and blob to the root."""
    root = {}
    prefixes = {}
    for rel, entry in files.items():
        path = safe_path(rel)
        node = root
        for index, name in enumerate(path.parts):
            prefix = "/".join(path.parts[:index + 1])
            folded = prefix.casefold()
            if folded in prefixes and prefixes[folded] != prefix:
                raise SnapshotError(f"case-colliding Git tree path: {rel}")
            prefixes[folded] = prefix
            if index == len(path.parts) - 1:
                if name in node:
                    raise SnapshotError(f"file/directory path collision: {rel}")
                mode, blob = entry["mode"], entry["git_blob"]
                if mode not in {"100644", "100755"} or not re.fullmatch(r"[a-f0-9]{40}", blob):
                    raise SnapshotError(f"unsupported Git tree entry: {rel}")
                node[name] = (mode, blob)
            else:
                node = node.setdefault(name, {})
                if not isinstance(node, dict):
                    raise SnapshotError(f"file/directory path collision: {rel}")

    def encode(node):
        payload = bytearray()
        for name, value in sorted(node.items(), key=lambda item: (item[0] + ("/" if isinstance(item[1], dict) else "")).encode("utf-8")):
            mode, oid = ("40000", encode(value)) if isinstance(value, dict) else value
            payload.extend(f"{mode} {name}\0".encode("utf-8") + bytes.fromhex(oid))
        return object_id("tree", bytes(payload))
    return encode(root)


def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise SnapshotError(f"not a regular directory: {root}")
    files = {}
    directories = set()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise SnapshotError(f"symlink in snapshot: {path}")
        rel = path.relative_to(root).as_posix()
        safe_path(rel)
        if path.is_file():
            data = path.read_bytes()
            files[rel] = {"sha256": digest(data), "size": len(data)}
        elif path.is_dir():
            directories.add(rel)
        else:
            raise SnapshotError(f"special entry in snapshot: {path}")
    expected_dirs = {parent.as_posix() for rel in files for parent in PurePosixPath(rel).parents if parent.as_posix() != "."}
    if directories != expected_dirs:
        raise SnapshotError(f"unexpected empty directories: {sorted(directories - expected_dirs)}")
    return files


def verify(snapshot=None, manifest_path=None, runtime=None):
    snapshot = snapshot or SNAPSHOT
    manifest_path = manifest_path or MANIFEST
    runtime = runtime or RUNTIME
    if manifest_path.is_symlink():
        raise SnapshotError("manifest must not be a symlink")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (manifest.get("schema_version") != SCHEMA or manifest.get("upstream") != UPSTREAM
            or manifest.get("licenses") != LICENSES
            or not re.fullmatch(r"[a-f0-9]{40}", manifest.get("commit", ""))
            or not re.fullmatch(r"[a-f0-9]{40}", manifest.get("tree", ""))):
        raise SnapshotError("invalid upstream manifest identity")
    commit_object = base64.b64decode(manifest["commit_object_base64"], validate=True)
    if (object_id("commit", commit_object) != manifest["commit"]
            or commit_object.split(b"\n", 1)[0] != f"tree {manifest['tree']}".encode()):
        raise SnapshotError("commit object does not bind the declared commit and tree")
    if git_tree_id(manifest["files"]) != manifest["tree"]:
        raise SnapshotError("file inventory does not match the fixed Git tree")
    actual = inventory(snapshot)
    expected = {p: {k: v[k] for k in ("sha256", "size")} for p, v in manifest["files"].items()}
    if actual != expected:
        changed = sorted(p for p in actual.keys() | expected.keys() if actual.get(p) != expected.get(p))
        raise SnapshotError(f"snapshot integrity mismatch: {changed[:10]}")
    for rel, entry in manifest["files"].items():
        data = (snapshot / rel).read_bytes()
        if object_id("blob", data) != entry["git_blob"]:
            raise SnapshotError(f"invalid Git blob identity: {rel}")
        if os.name != "nt" and bool((snapshot / rel).stat().st_mode & 0o111) != (entry["mode"] == "100755"):
            raise SnapshotError(f"snapshot executable mode mismatch: {rel}")
    if upstream_version((snapshot / "规范.md").read_bytes()) != manifest["version"]:
        raise SnapshotError("version differs from the fixed upstream specification")
    if inventory(runtime) != {name: expected[name] for name in RUNTIME_FILES}:
        raise SnapshotError("distributed payload differs from the fixed upstream snapshot")
    for name in RUNTIME_FILES:
        if os.name != "nt" and bool((runtime / name).stat().st_mode & 0o111) != (manifest["files"][name]["mode"] == "100755"):
            raise SnapshotError(f"distributed executable mode mismatch: {name}")
    return {"status": "pass", "commit": manifest["commit"], "tree": manifest["tree"],
            "upstream_version": manifest["version"], "files": len(actual), "runtime_files": len(RUNTIME_FILES)}


def safe_destination(destination):
    """Reject symlink parents and destination escapes before inspecting or writing them."""
    root = ROOT.resolve()
    try:
        relative = destination.relative_to(root)
    except ValueError as error:
        raise SnapshotError(f"destination outside workspace: {destination}") from error
    if ".." in relative.parts or not relative.parts:
        raise SnapshotError(f"unsafe destination: {destination}")
    node = root
    for part in relative.parts:
        node = node / part
        if node.is_symlink():
            raise SnapshotError(f"symlink destination or parent: {node}")
    if not destination.resolve().is_relative_to(root):
        raise SnapshotError(f"destination outside workspace: {destination}")


def sync(source, ref):
    for path in (SNAPSHOT, MANIFEST, RUNTIME):
        safe_destination(path)
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    lock = SNAPSHOT.parent / ".stc-sync.lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError as error:
        raise SnapshotError(f"active or stale STC updater lock requires manual recovery: {lock}") from error
    try:
        return _sync_locked(source, ref)
    finally:
        lock.rmdir()


def _sync_locked(source, ref):
    commit, version = source_identity(source, ref)
    present = any(p.exists() for p in (SNAPSHOT, MANIFEST, RUNTIME))
    if present:
        verify()  # Do not discard a local snapshot, manifest or distributed-payload edit.
    for parent in (SNAPSHOT.parent, MANIFEST.parent, RUNTIME.parent):
        parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".stc-sync-", dir=SNAPSHOT.parent))
    safe_to_cleanup = True
    try:
        tree = stage / "tree"
        tree.mkdir()
        files = {}
        entries = git(source, "ls-tree", "-rz", commit).split(b"\0")
        for entry in filter(None, entries):
            info, raw_path = entry.split(b"\t", 1)
            mode, kind, blob = info.decode().split()
            rel = raw_path.decode("utf-8")
            safe_path(rel)
            if mode not in {"100644", "100755"} or kind != "blob" or rel in files:
                raise SnapshotError(f"unsupported Git tree entry: {rel}")
            files[rel] = {"mode": mode, "git_blob": blob}
        git_tree_id(files)  # Validate all paths and prefix collisions before writing any entry.
        for rel, entry in files.items():
            data = git(source, "cat-file", "blob", entry["git_blob"])
            target = tree / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(0o755 if entry["mode"] == "100755" else 0o644)
            entry.update(sha256=digest(data), size=len(data))
        runtime = stage / "runtime"
        runtime.mkdir()
        for rel in RUNTIME_FILES:
            target = runtime / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tree / rel, target)
        manifest = stage / "manifest.json"
        manifest.write_text(json.dumps({
            "schema_version": SCHEMA, "upstream": UPSTREAM,
            "source": {"kind": "local_git", "checkout": str(source), "ref": ref},
            "commit": commit, "tree": git(source, "rev-parse", f"{commit}^{{tree}}").decode().strip(),
            "commit_object_base64": base64.b64encode(git(source, "cat-file", "commit", commit)).decode("ascii"),
            "version": version, "licenses": LICENSES, "files": files,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        verify(tree, manifest, runtime)
        if present:
            verify()  # Staging can take time; recheck edits before replacing the prior copy.
        elif any(path.exists() or path.is_symlink() for path in (SNAPSHOT, MANIFEST, RUNTIME)):
            raise SnapshotError("destination appeared during staging; refusing to overwrite new local content")
        replacements = [(tree, SNAPSHOT), (runtime, RUNTIME), (manifest, MANIFEST)]
        installed, backups = [], []
        safe_to_cleanup = False
        try:
            for index, (new, destination) in enumerate(replacements):
                safe_destination(destination)
                if not present and (destination.exists() or destination.is_symlink()):
                    raise SnapshotError(f"destination appeared during publish: {destination}")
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
    parser.add_argument("--source", type=Path, help="local upstream Git checkout, read only; never fetches")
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
                current = verify()
                commit, version = source_identity(args.source.resolve(), args.ref)
                result = {**current, "status": "current" if current["commit"] == commit else "update_available",
                          "candidate_commit": commit, "candidate_version": version}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (SnapshotError, OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"status": "blocked", "error": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
