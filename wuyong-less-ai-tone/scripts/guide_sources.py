#!/usr/bin/env python3
"""Verify bundled guidance metadata and MIT notices without network access."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import unicodedata

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parent.parent
MAX_BYTES = 64 * 1024
PINS = {
    "shuorenhua": ("https://github.com/MrGeDiao/shuorenhua",
                   "9b91ed9464b944258c5031993c5e7d5d4e9637a8", "2.6.1", "editorial-boundaries.md"),
    "humanizer": ("https://github.com/blader/humanizer",
                  "0ef9fe5bc3572734fd3ae6c448fe00a30cd5dcf0", "3.1.0", "english-prose.md"),
    "humanizer-zh": ("https://github.com/op7418/Humanizer-zh",
                     "f4518a8eab97b8bfebc66a89d34320a89bef6930", "revision-2026-09-23", "editorial-boundaries.md"),
}


class GuidanceError(ValueError):
    pass


def normalize(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def digest(text: str) -> str:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def relative_path(value: object) -> str:
    if (not isinstance(value, str) or not value or len(value) > 1024
            or "\\" in value or ":" in value
            or any(ord(character) < 32 for character in value)
            or unicodedata.normalize("NFC", value) != value):
        raise GuidanceError("invalid relative resource path")
    path = PurePosixPath(value)
    if (path.is_absolute() or path.as_posix() != value
            or any(part in {".", ".."} for part in path.parts)):
        raise GuidanceError("resource paths must stay inside this skill")
    return value


def _indirect(path: Path) -> bool:
    value = path.lstat()
    return (stat.S_ISLNK(value.st_mode)
            or bool(getattr(value, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)))


def read_resource(root: Path, relative: str) -> str:
    relative_path(relative)
    root = Path(os.path.abspath(root))
    target = root / relative
    for node in (target, *target.parents):
        if os.path.lexists(node) and _indirect(node):
            raise GuidanceError("resource links and indirect directories are not allowed")
    if not root.is_dir() or not target.is_file():
        raise GuidanceError(f"missing regular resource: {relative}")
    with target.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise GuidanceError(f"resource exceeds its 64 KiB budget: {relative}")
    text = raw.decode("utf-8")
    if "\x00" in text:
        raise GuidanceError("NUL is not allowed in guidance resources")
    return normalize(text)


def _unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise GuidanceError("duplicate manifest field")
        result[key] = value
    return result


def _bad_constant(_value: str) -> None:
    raise GuidanceError("non-standard JSON number in manifest")


def _sha(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def verify(root: Path = ROOT) -> dict:
    document = json.loads(read_resource(root, "guides.lock.json"),
                          object_pairs_hook=_unique_object, parse_constant=_bad_constant)
    if (not isinstance(document, dict)
            or set(document) != {"schema_version", "digest_policy", "sources"}
            or document.get("schema_version") != "wuyong-less-ai-tone-guides/v1"
            or document.get("digest_policy") != "lf-normalized-utf8"):
        raise GuidanceError("unsupported guidance manifest schema or digest policy")
    sources = document["sources"]
    if not isinstance(sources, list) or len(sources) != len(PINS):
        raise GuidanceError("manifest must contain exactly the three audited sources")
    checked = []
    seen = set()
    fields = {"id", "repository", "commit", "version", "license", "copyright",
              "reviewed_files", "license_file", "license_sha256", "adoption_reference", "role"}
    for source in sources:
        if not isinstance(source, dict) or set(source) != fields:
            raise GuidanceError("unexpected guidance source fields")
        identity = source["id"]
        if not isinstance(identity, str) or identity not in PINS or identity in seen:
            raise GuidanceError("unknown or duplicate guidance identity")
        seen.add(identity)
        repository, commit, version, reference = PINS[identity]
        if (source["repository"] != repository or source["commit"] != commit
                or source["version"] != version or source["license"] != "MIT"
                or source["role"] != "integrated-operation"
                or source["adoption_reference"] != f"references/{reference}"):
            raise GuidanceError(f"guidance identity, adoption or role mismatch: {identity}")
        notice = source["copyright"]
        if not isinstance(notice, str) or not notice or "Copyright" not in notice:
            raise GuidanceError("copyright attribution must be recorded verbatim")
        license_path = relative_path(source["license_file"])
        if license_path != f"assets/licenses/{identity}-MIT.txt" or not _sha(source["license_sha256"]):
            raise GuidanceError("license path or digest does not match the bundled resource")
        license_text = read_resource(root, license_path)
        if digest(license_text) != source["license_sha256"]:
            raise GuidanceError(f"license digest mismatch: {identity}")
        if (not license_text.startswith("MIT License\n") or notice not in license_text
                or "Permission is hereby granted, free of charge" not in license_text
                or "THE SOFTWARE IS PROVIDED" not in license_text):
            raise GuidanceError(f"MIT permission or copyright notice is incomplete: {identity}")
        reviewed = source["reviewed_files"]
        if not isinstance(reviewed, list) or not 1 <= len(reviewed) <= 16:
            raise GuidanceError("reviewed_files must be a bounded nonempty list")
        reviewed_paths = set()
        for item in reviewed:
            if not isinstance(item, dict) or set(item) != {"path", "url", "sha256"}:
                raise GuidanceError("unexpected reviewed file fields")
            path = relative_path(item["path"])
            if path in reviewed_paths or not _sha(item["sha256"]):
                raise GuidanceError("reviewed source paths or digests are invalid")
            reviewed_paths.add(path)
            expected_url = f"https://raw.githubusercontent.com/{repository.removeprefix('https://github.com/')}/{commit}/{path}"
            if item["url"] != expected_url:
                raise GuidanceError("reviewed source URL must reference the pinned repository and commit")
        license_review = next((item for item in reviewed if item["path"] == "LICENSE"), None)
        if license_review is None or license_review["sha256"] != source["license_sha256"]:
            raise GuidanceError("bundled notice must match the reviewed upstream LICENSE digest")
        checked.append({"id": identity, "commit": commit, "license": "MIT",
                        "license_file": license_path, "reviewed_files": len(reviewed)})
    return {"status": "pass", "scope": "local_source_metadata_and_bundled_MIT_notice_integrity_only",
            "sources": checked, "remote_freshness": "unverified",
            "remote_source_content": "not_fetched_or_verified_offline",
            "semantic_efficacy": "unverified", "network_access": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("verify",))
    parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = verify()
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as exc:
        print(json.dumps({"status": "blocked", "detail": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
