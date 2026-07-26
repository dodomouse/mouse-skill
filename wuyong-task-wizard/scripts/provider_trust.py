#!/usr/bin/env python3
"""Canonical live-provider trust anchors and independent validators.

This module ships inside ``wuyong-task-wizard`` so installed adapters do not
depend on the source repository's root ``scripts`` directory.  Receipts and
host metadata are evidence only: every validator independently rehashes the
live provider files against fixed, audited content anchors.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any, Mapping


FILE_ATTRIBUTE_REPARSE_POINT = 0x400
TRUSTED_CLI_REMOTE = "https://github.com/HKUDS/CLI-Anything.git"
TRUSTED_CLI_VERSION = "0.4.0"
TRUSTED_CLI_REF = "v0.4.0"
TRUSTED_CLI_COMMIT = "dc7392489222dbcc520817609290755d6dd8b0bb"
TRUSTED_CLI_SENTINEL_SHA256 = {
    "SKILL.md": "fb650312aed69b5a9d307a35f6630634affba1b1ffb2f35c216e017c26158cee",
    "references/HARNESS.md": "498f728a90ac6702febeae0b15390bb444ad31f1f43e05bdb1caadac434ff711",
}
TRUSTED_CLI_INSTALLER_SHA256 = {
    "codex-skill/scripts/install.ps1": "46dd3b37d46fa1705bd230ff9b9bedf49103667a88b92e49856f020a7dff2598",
    "codex-skill/scripts/install.sh": "d66b6928276a5f75a6adb27e6c6a4610eaf6048fe106c6bffafadb6adc951b62",
}


def normal_remote(value: str) -> str:
    return value.strip().rstrip("/").removesuffix(".git").lower()


def catalog_sha256(catalog: Mapping[str, str]) -> str:
    encoded = json.dumps(
        dict(catalog), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_file_sha256(path: Path) -> str:
    payload = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(payload).hexdigest()


def _absolute_unresolved(value: str | Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return Path(os.path.abspath(os.fspath(path)))


def _component_is_indirect(component: Path) -> bool:
    try:
        metadata = os.lstat(component)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(metadata.st_mode) or bool(
        int(getattr(metadata, "st_file_attributes", 0)) & FILE_ATTRIBUTE_REPARSE_POINT
    )


def assert_no_path_indirection(value: str | Path, label: str) -> Path:
    path = _absolute_unresolved(value)
    for component in [*reversed(path.parents), path]:
        try:
            os.lstat(component)
        except FileNotFoundError:
            break
        if _component_is_indirect(component):
            raise ValueError(f"{label} contains symlink, junction, or reparse component: {component}")
    return path


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    path = assert_no_path_indirection(path, label)
    if not path.is_file():
        raise ValueError(f"{label} is missing or not a regular file: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f"invalid {label}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{label} must be a JSON object")
    return payload


def validate_cli_provider_receipt(
    receipt_path: Path | str,
    *,
    expected_root: Path | str | None = None,
    anchors: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Independently rehash a canonical CLI-Anything installation receipt."""

    trusted = dict(anchors or TRUSTED_CLI_SENTINEL_SHA256)
    receipt_input = assert_no_path_indirection(receipt_path, "CLI-Anything receipt")
    root_input = assert_no_path_indirection(
        expected_root if expected_root is not None else receipt_input.parent,
        "CLI-Anything install root",
    )
    receipt_file = receipt_input.resolve(strict=False)
    root = root_input.resolve(strict=False)
    if receipt_file != root / ".wuyong-provider.json":
        raise ValueError("CLI-Anything receipt escaped its canonical install root")
    if not root.is_dir():
        raise ValueError("CLI-Anything install root is missing")
    receipt = _read_json_object(receipt_file, "CLI-Anything provider receipt")
    required_fields = {
        "schema_version",
        "provider_id",
        "source",
        "commit",
        "version",
        "install_kind",
        "root",
        "catalog_anchor_sha256",
        "live_files",
        "identity_status",
        "skill_sha256",
        "harness_sha256",
        "upgrade_policy",
        "overwrite_policy",
    }
    if set(receipt) != required_fields:
        raise ValueError("CLI-Anything provider receipt fields are not canonical")
    if (
        receipt.get("schema_version") != "1.0"
        or receipt.get("provider_id") != "cli-anything"
        or normal_remote(str(receipt.get("source") or "")) != normal_remote(TRUSTED_CLI_REMOTE)
        or receipt.get("commit") != TRUSTED_CLI_COMMIT
        or receipt.get("version") != TRUSTED_CLI_VERSION
        or receipt.get("install_kind") != "codex-skill"
        or Path(str(receipt.get("root") or "")).expanduser().resolve(strict=False) != root
        or receipt.get("catalog_anchor_sha256") != catalog_sha256(trusted)
        or receipt.get("identity_status") != "verified"
        or receipt.get("upgrade_policy") != "never"
        or receipt.get("overwrite_policy") != "never"
    ):
        raise ValueError(f"CLI-Anything provider receipt identity mismatch at {root}")
    live_files = receipt.get("live_files")
    if not isinstance(live_files, dict) or set(live_files) != set(trusted):
        raise ValueError("CLI-Anything live-file catalog is incomplete")
    observed: dict[str, str] = {}
    for relative, anchor_sha256 in trusted.items():
        candidate = assert_no_path_indirection(root / relative, f"CLI-Anything sentinel {relative}")
        if not candidate.is_file():
            raise ValueError(f"CLI-Anything sentinel is missing: {relative}")
        raw_sha256 = sha256_file(candidate)
        if live_files.get(relative) != raw_sha256:
            raise ValueError(f"CLI-Anything receipt live hash mismatch: {relative}")
        if normalized_file_sha256(candidate) != anchor_sha256:
            raise ValueError(f"CLI-Anything audited content hash mismatch: {relative}")
        observed[relative] = raw_sha256
    if receipt.get("skill_sha256") != observed["SKILL.md"]:
        raise ValueError("CLI-Anything SKILL.md receipt hash mismatch")
    if receipt.get("harness_sha256") != observed["references/HARNESS.md"]:
        raise ValueError("CLI-Anything HARNESS.md receipt hash mismatch")
    if not re.search(r"(?m)^name:\s*cli-anything\s*$", (root / "SKILL.md").read_text(encoding="utf-8")):
        raise ValueError("CLI-Anything frontmatter identity mismatch")
    return {
        "root": root,
        "receipt_path": receipt_file,
        "receipt_sha256": sha256_file(receipt_file),
        "version": TRUSTED_CLI_VERSION,
        "commit": TRUSTED_CLI_COMMIT,
        "live_files": observed,
        "catalog_anchor_sha256": catalog_sha256(trusted),
    }
def build_cli_provider_receipt(
    root: Path | str, *, anchors: Mapping[str, str] | None = None
) -> dict[str, Any]:
    trusted = dict(anchors or TRUSTED_CLI_SENTINEL_SHA256)
    root_path = assert_no_path_indirection(root, "CLI-Anything install root")
    if not root_path.is_dir():
        raise ValueError("CLI-Anything installer produced a missing root")
    root_path = root_path.resolve(strict=False)
    live_files: dict[str, str] = {}
    for relative, anchor_sha256 in trusted.items():
        candidate = assert_no_path_indirection(root_path / relative, f"CLI-Anything sentinel {relative}")
        if not candidate.is_file():
            raise ValueError(f"CLI-Anything installer did not materialize canonical sentinel: {relative}")
        if normalized_file_sha256(candidate) != anchor_sha256:
            raise ValueError(f"CLI-Anything installed sentinel does not match audited commit: {relative}")
        live_files[relative] = sha256_file(candidate)
    return {
        "schema_version": "1.0",
        "provider_id": "cli-anything",
        "source": TRUSTED_CLI_REMOTE,
        "commit": TRUSTED_CLI_COMMIT,
        "version": TRUSTED_CLI_VERSION,
        "install_kind": "codex-skill",
        "root": str(root_path),
        "catalog_anchor_sha256": catalog_sha256(trusted),
        "live_files": live_files,
        "identity_status": "verified",
        "skill_sha256": live_files["SKILL.md"],
        "harness_sha256": live_files["references/HARNESS.md"],
        "upgrade_policy": "never",
        "overwrite_policy": "never",
    }
