#!/usr/bin/env python3
"""Sync or verify the fixed, non-discoverable Lieflat capability resources."""
from __future__ import annotations

import argparse
import hashlib
import importlib.machinery
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "wuyong-less-ai-tone"
LOCK_PATH = SKILL / "upstream.lock.json"
COMMIT = "53160078a04926d98de57a233549612d1b89bdc9"
UPSTREAM = {
    "name": "lieflat-less-ai-tone",
    "url": "https://github.com/larashero3-dotcom/lieflat-less-ai-tone",
    "commit": COMMIT,
    "license": "CC-BY-NC-4.0",
    "copyright": "Copyright (c) 2026 shiujan",
}
# Fixed mappings and identities prevent a modified lock from selecting files or
# silently replacing the audited release. Updating the pin is a reviewed edit.
FILES = (
    ("SKILL.md", "scripts/vendor/lieflat-less-ai-tone/upstream-skill.md",
     "fae729fd94273517d793e6c4c31b05a66b39b962bf4bb146459020c84c3e7c8f"),
    ("DETECT.md", "scripts/vendor/lieflat-less-ai-tone/detection-protocol.md",
     "ca1fb1979c0344d9bb1ec4ecd1ae0719f4c808f473c2a8284ab768c710966d61"),
    ("scripts/detect.py", "scripts/vendor/lieflat-less-ai-tone/detect.py",
     "0f5c4fede3c11a574c2394f7a8470ef6cb70777ea32eb407bb1c837dd0d9ec6a"),
    ("references/semantic-criteria.md", "scripts/vendor/lieflat-less-ai-tone/semantic-criteria.md",
     "bdb00c7452c407853968e8ecbf7fdc7d7529971cf0656beb552f4c1167b79638"),
    ("scripts/report.py", "scripts/vendor/lieflat-less-ai-tone/report.py",
     "77dea89bac8a27d42e75d700e9fd0237906d85fa09d528db8a5cad2e3149795c"),
    ("scripts/compare-human-ai.py", "scripts/vendor/lieflat-less-ai-tone/compare-human-ai.py",
     "aca850a2a2ee56b7469c4327ef37105708e590fe744004f16672f81acbdde701"),
    ("scripts/check-translationese.py", "scripts/vendor/lieflat-less-ai-tone/check-translationese.py",
     "09233c35e5f2e341f301265482a1a3e124dcd32d312102d86447f0c5bc0667bf"),
    ("scripts/check-structure.py", "scripts/vendor/lieflat-less-ai-tone/check-structure.py",
     "287fc3bbc8299bdadb1b9ad660b3c3b7ed6a030259b3398bb05bc23cc0b9a7ec"),
    ("RESEARCH.md", "scripts/vendor/lieflat-less-ai-tone/research.md",
     "89d27fda5f5bf6c29820669459285ef696bbe8c025a4fa78ad74ca84029055b4"),
    ("LICENSE", "scripts/vendor/lieflat-less-ai-tone/LICENSE",
     "e4f5e51b1851ab7ab1146d4285b50ca7065a9797bc58c321bb3d793daa0a99f6"),
)
MAX_FILE_BYTES = 1024 * 1024


class SnapshotError(ValueError):
    pass


def normalize(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def digest(text: str) -> str:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def manifest() -> dict:
    return {
        "schema_version": "wuyong-less-ai-tone-upstream/v1",
        "upstream": dict(UPSTREAM),
        "digest_policy": "lf-normalized-utf8",
        "files": [{"source": source, "path": target, "sha256": expected}
                  for source, target, expected in FILES],
    }


def bundle_manifest() -> dict:
    identity = {"id": "lieflat", "repository": UPSTREAM["url"], "commit": COMMIT,
                "version": "v2", "license": UPSTREAM["license"], "copyright": UPSTREAM["copyright"]}
    by_name = {Path(target).name: (source, expected) for source, target, expected in FILES}
    order = ("upstream-skill.md", "detection-protocol.md", "semantic-criteria.md", "detect.py", "report.py",
             "compare-human-ai.py", "check-translationese.py", "check-structure.py", "research.md", "LICENSE")
    return {"schema_version": "wuyong-upstream-source-bundle/v1", "source": identity,
            "digest_policy": "lf-normalized-utf8",
            "files": [{"source": by_name[path][0], "path": path, "sha256": by_name[path][1],
                       "commit": COMMIT, "version": "v2", "license": UPSTREAM["license"]} for path in order]}


def _indirect(path: Path) -> bool:
    value = path.lstat()
    return (stat.S_ISLNK(value.st_mode)
            or bool(getattr(value, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)))


def safe_target(path: Path) -> Path:
    """Reject indirect paths before reading or creating the fixed resources."""
    relative = path.relative_to(ROOT)
    current = ROOT
    for part in relative.parts:
        current = current / part
        if os.path.lexists(current) and _indirect(current):
            raise SnapshotError(f"indirect path is not allowed: {current}")
    return path


def read_text(path: Path, *, python_source: bool = False) -> str:
    safe_target(path)
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise SnapshotError(f"missing or oversized regular resource: {path}")
    if python_source:
        # Python's loader exposes logical source on protected Windows hosts;
        # it only reads here and does not import or execute the vendor module.
        text = importlib.machinery.SourceFileLoader(
            "lieflat_resource_identity", str(path)
        ).get_source("lieflat_resource_identity")
        if text is None:
            raise SnapshotError(f"cannot read logical Python source: {path}")
    else:
        text = path.read_bytes().decode("utf-8")
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        raise SnapshotError(f"oversized logical resource: {path}")
    return normalize(text)


def verify() -> dict:
    observed = json.loads(read_text(LOCK_PATH))
    if observed != manifest():
        raise SnapshotError("upstream lock does not match the audited identity and fixed capability paths")
    checked = []
    for source, target, expected in FILES:
        actual = digest(read_text(SKILL / target, python_source=source.endswith(".py")))
        if actual != expected:
            raise SnapshotError(f"resource digest mismatch: {target}")
        checked.append({"path": target, "sha256": actual})
    vendor = safe_target(SKILL / "scripts/vendor/lieflat-less-ai-tone")
    if json.loads(read_text(vendor / "source.bundle.json")) != bundle_manifest():
        raise SnapshotError("Lieflat capability source bundle does not match the fixed snapshot")
    if (vendor / "SKILL.md").exists():
        raise SnapshotError("the vendor directory must not contain upstream SKILL.md")
    return {"status": "pass", "upstream": UPSTREAM, "files": checked,
            "digest_policy": "lf-normalized-utf8", "source_checkout_required": False}


def git(source_root: Path, *args: str) -> bytes:
    environment = dict(os.environ)
    environment["GIT_NO_LAZY_FETCH"] = "1"
    environment["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        ["git", "-c", "protocol.allow=never", "-C", str(source_root), *args], capture_output=True,
        timeout=30, check=False, shell=False, env=environment,
    )
    if result.returncode:
        raise SnapshotError(result.stderr.decode("utf-8", errors="replace").strip())
    return result.stdout


def source_files(source_root: Path) -> dict[str, str]:
    source_root = source_root.resolve(strict=True)
    if not source_root.is_dir():
        raise SnapshotError("source-root must be a local Git directory")
    actual_commit = git(source_root, "rev-parse", "--verify", f"{COMMIT}^{{commit}}").decode("ascii").strip()
    if actual_commit != COMMIT:
        raise SnapshotError("the fixed upstream commit is unavailable")
    content = {}
    for source, target, expected in FILES:
        raw = git(source_root, "show", f"{COMMIT}:{source}")
        if len(raw) > MAX_FILE_BYTES:
            raise SnapshotError(f"oversized source blob: {source}")
        text = normalize(raw.decode("utf-8"))
        if digest(text) != expected:
            raise SnapshotError(f"fixed upstream source digest mismatch: {source}")
        content[target] = text
    return content


def _write(path: Path, text: str) -> None:
    safe_target(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_target(path)
    descriptor, raw_path = tempfile.mkstemp(prefix=f".{path.stem}-", suffix=path.suffix, dir=path.parent)
    temporary = Path(raw_path)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        safe_target(path)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def sync(source_root: Path) -> dict:
    # Read and validate every fixed Git blob and every destination before any
    # mutation. Never trust the source working tree, caller file lists or URLs.
    content = source_files(source_root)
    for target in content:
        safe_target(SKILL / target)
    safe_target(LOCK_PATH)
    bundle_path = safe_target(SKILL / "scripts/vendor/lieflat-less-ai-tone/source.bundle.json")
    for target, text in content.items():
        _write(SKILL / target, text)
    _write(LOCK_PATH, json.dumps(manifest(), ensure_ascii=False, indent=2) + "\n")
    _write(bundle_path, json.dumps(bundle_manifest(), ensure_ascii=False, indent=2) + "\n")
    result = verify()
    result["operation"] = "sync"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify", help="verify packaged resources without the source checkout")
    update = commands.add_parser("sync", help="read only the fixed Git blobs from a local checkout")
    update.add_argument("--source-root", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = verify() if args.command == "verify" else sync(args.source_root)
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "blocked", "detail": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
