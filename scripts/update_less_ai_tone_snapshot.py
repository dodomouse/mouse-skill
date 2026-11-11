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
GUIDES = {'shuorenhua': {'repository': 'https://github.com/MrGeDiao/shuorenhua',
                'commit': '39809cea2d8c006ff590ae7168ba0e9ed4565143',
                'version': '2.7.0',
                'copyright': 'Copyright (c) 2026 MrGeDiao',
                'files': [['LICENSE',
                           'LICENSE',
                           'd26eebf6104e9770ca097771022767da18fc07ca73a542469d2748b2e3186878'],
                          ['skills/shuorenhua/SKILL.md',
                           'upstream-skill.md',
                           '77ee3abea23a5ad4a376c38b8ee6137462c3d855e77be41c10f5539313f73615'],
                          ['skills/shuorenhua/references/editing-guide.md',
                           'references/editing-guide.md',
                           'c4ce2a4b43f967fc18f688b486908751563c0503263a28ea7a5b65bfe04d94b6'],
                          ['skills/shuorenhua/references/examples.md',
                           'references/examples.md',
                           '5acdcb3625996727774475b943194fe669a7af18191b0ec956fcbb323975c6c1'],
                          ['skills/shuorenhua/references/revision.md',
                           'references/revision.md',
                           '86527315cbfb0a8ad65f726e78b78cb3fd221a643ed6ea19a78373ed6ffb4b53']]},
 'humanizer': {'repository': 'https://github.com/blader/humanizer',
               'commit': 'b48c832f0f809c1b5658edbb838c2521b72f2413',
               'version': '4.0.0',
               'copyright': 'Copyright (c) 2025 Siqi Chen',
               'files': [['SKILL.md',
                          'upstream-skill.md',
                          '804a119e924ac30295b298213e0b71b3e38b2667b8ef4fb7b69e9246369b9045'],
                         ['LICENSE',
                          'LICENSE',
                          '4ac4810254ab36d45419141aeb8e69bf50652cfafe5b2dab947d06d44e5cbf96']]}}
PREVIOUS_GUIDE_BUNDLE_SHA256 = {'shuorenhua': '906212244fa2518ef38118cafa11ae13d518d876d917f849f65ea0776474dd6b', 'humanizer': '01a7c48a37930c02669c9d02dd1ee2e3dee96db8de3a8bdcf221dffaf6508d84'}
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


def _guide_bundle(identity: str, pin: dict) -> dict:
    if identity == "shuorenhua":
        return {"schema_version": "wuyong-native-zh-source-bundle/v1", "source_id": identity,
                **{k: pin[k] for k in ("repository", "commit", "version", "copyright")},
                "license": "MIT", "digest_policy": "lf-normalized-utf8", "discoverable": False,
                "files": [{"source_path": source, "local_path": target, "lf_sha256": sha,
                           "role": "license" if target == "LICENSE" else "runtime_instruction"}
                          for source, target, sha in pin["files"]]}
    return {"schema_version": "wuyong-upstream-source-bundle/v1",
            "source": {"id": identity, **{k: pin[k] for k in ("repository", "commit", "version")},
                       "license": "MIT", "copyright": pin["copyright"]},
            "digest_policy": "lf-normalized-utf8",
            "files": [{"source": source, "path": target, "sha256": sha,
                       "commit": pin["commit"], "version": pin["version"], "license": "MIT"}
                      for source, target, sha in pin["files"]]}


def verify_guides() -> dict:
    directory = SKILL / "scripts"
    original_path = list(sys.path)
    try:
        sys.path.insert(0, str(directory))
        import guide_sources
        import en_operations
        import zh_operations
        sources = guide_sources.verify(SKILL)
        en_operations.verify_bundle()
        zh_operations._load("shuorenhua")
        for identity, pin in GUIDES.items():
            packaged = json.loads(read_text(directory / "vendor" / identity / "source.bundle.json"))
            if packaged != _guide_bundle(identity, pin):
                raise SnapshotError(f"{identity}: packaged guide differs from the fixed synchronization contract")
        return {"status": "pass", "sources": sources["sources"], "source_checkout_required": False}
    finally:
        sys.path[:] = original_path


def sync_guides(source_roots: dict[str, Path]) -> dict:
    """Synchronize the two fixed editing sources from verified local Git objects."""
    writes = {}
    document = json.loads(read_text(SKILL / "guides.lock.json"))
    for identity, pin in GUIDES.items():
        vendor = SKILL / "scripts/vendor" / identity
        old_text = read_text(vendor / "source.bundle.json")
        current_bundle = json.dumps(_guide_bundle(identity, pin), ensure_ascii=False, indent=2) + "\n"
        if digest(old_text) not in {PREVIOUS_GUIDE_BUNDLE_SHA256[identity], digest(current_bundle)}:
            raise SnapshotError(f"{identity}: existing source manifest was modified")
        old = json.loads(old_text)
        allowed = {target for _source, target, _sha in pin["files"]}
        for item in old["files"]:
            target = item.get("local_path", item.get("path"))
            sha = item.get("lf_sha256", item.get("sha256"))
            if target not in allowed or digest(read_text(vendor / target)) != sha:
                raise SnapshotError(f"{identity}: existing local resource changed; refusing to overwrite")
        source_root = source_roots[identity].resolve(strict=True)
        observed = git(source_root, "rev-parse", "--verify", pin["commit"] + "^{commit}").decode().strip()
        if observed != pin["commit"]:
            raise SnapshotError(f"{identity}: fixed source commit unavailable")
        contents = {}
        for source, target, sha in pin["files"]:
            raw = git(source_root, "show", pin["commit"] + ":" + source)
            if len(raw) > MAX_FILE_BYTES:
                raise SnapshotError(f"{identity}: source resource exceeds its byte budget")
            text = normalize(raw.decode("utf-8"))
            if digest(text) != sha:
                raise SnapshotError(f"{identity}: source resource identity mismatch: {source}")
            contents[source] = text
            writes[vendor / target] = text
        license_text = contents["LICENSE"]
        if not license_text.startswith("MIT License\n") or pin["copyright"] not in license_text:
            raise SnapshotError(f"{identity}: audited MIT attribution missing")
        notice = SKILL / f"assets/licenses/{identity}-MIT.txt"
        entry = next(row for row in document["sources"] if row["id"] == identity)
        old_license = next(item for item in old["files"] if item.get("local_path", item.get("path")) == "LICENSE")
        if digest(read_text(notice)) != old_license.get("lf_sha256", old_license.get("sha256")):
            raise SnapshotError(f"{identity}: local license notice changed")
        entry.update({k: pin[k] for k in ("repository", "commit", "version", "copyright")})
        entry["license_sha256"] = digest(license_text)
        entry["reviewed_files"] = [{"path": source,
                                    "url": f"https://raw.githubusercontent.com/{pin['repository'].removeprefix('https://github.com/')}/{pin['commit']}/{source}",
                                    "sha256": sha} for source, _target, sha in pin["files"]]
        writes[notice] = license_text
        writes[vendor / "source.bundle.json"] = json.dumps(_guide_bundle(identity, pin), ensure_ascii=False, indent=2) + "\n"
    writes[SKILL / "guides.lock.json"] = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    for path in writes:
        safe_target(path)
    for path, text in writes.items():
        _write(path, text)
    return {**verify_guides(), "operation": "sync-guides"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify", help="verify packaged resources without the source checkout")
    commands.add_parser("verify-guides", help="verify the fixed Chinese and English editing sources")
    guides = commands.add_parser("sync-guides", help="sync the fixed editing guides from two local Git object stores")
    guides.add_argument("--shuorenhua-source-root", required=True, type=Path)
    guides.add_argument("--humanizer-source-root", required=True, type=Path)
    update = commands.add_parser("sync", help="read only the fixed Git blobs from a local checkout")
    update.add_argument("--source-root", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            result = verify()
        elif args.command == "verify-guides":
            result = verify_guides()
        elif args.command == "sync-guides":
            result = sync_guides({"shuorenhua": args.shuorenhua_source_root, "humanizer": args.humanizer_source_root})
        else:
            result = sync(args.source_root)
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "blocked", "detail": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
