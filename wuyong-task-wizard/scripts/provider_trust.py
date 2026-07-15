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
TRUSTED_PLUGIN_ID = "superpowers@openai-curated"
TRUSTED_SUPERPOWERS_REMOTE = "https://github.com/obra/superpowers.git"
TRUSTED_SUPERPOWERS_PLUGIN_VERSION = "5.1.3"
TRUSTED_SUPERPOWERS_LEGACY_VERSION = "6.1.1"
# Compatibility alias for callers that specifically mean the curated plugin.
TRUSTED_SUPERPOWERS_VERSION = TRUSTED_SUPERPOWERS_PLUGIN_VERSION
TRUSTED_SUPERPOWERS_COMMIT = "d884ae04edebef577e82ff7c4e143debd0bbec99"
TRUSTED_SUPERPOWERS_METHOD_SHA256 = {
    "using-superpowers": "55379fe7c1c473a02c61961c822996bff30e1320d6921d9062509bc508482c05",
    "brainstorming": "e14914605f640e0841758e45d0ab2a53243b59b921f929e47921c99668f2e61d",
    "writing-plans": "272e1af349f5062c28dc282b3e21b220d58d683a7314a10c455b7432ec91d845",
    "subagent-driven-development": "41ab239a6ad1c487cd839fdac972a8c9cf0f5e90efa59a63f963767864f0df4c",
    "test-driven-development": "b5b4717b8b761cce15a6cfe9022e33fd959e0894c0c39d72c9cb49c23486c10e",
    "systematic-debugging": "3b20719eca4f0461cb51a195221320d775dcf03b6859271066a03a5132a6ce7a",
    "requesting-code-review": "1017ccdd5bc61fab67c654cf118cbdb520464b313073a0a6b9a6b9aa647a3ad6",
    "receiving-code-review": "647036bbdab7bf2317e14e079595e984c9030f64295e2b4c0fb57dbeb48f25dd",
    "verification-before-completion": "ea52d15aabaf72bc6b558efe2c126f161b53961090ddcd712000273bfe8c7b6c",
    "finishing-a-development-branch": "e6d4a812de900d33c6eacfb40747f99427f25c304a7b7099120f9373b115a47f",
    "writing-skills": "6b8d08fe863318be8480ae8428e169640309fa9208df84bb0510012764454146",
}
TRUSTED_SUPERPOWERS_PLUGIN_METHOD_SHA256 = {
    "using-superpowers": "316e29381219adf0cac62190c67aeabf427d6e6e5f2735541d502b3d339be7aa",
    "brainstorming": "bba47904a7f6bbee3bf8a107ebbe84e65d392be683bbb898ded736b29e415f90",
    "writing-plans": "4fd4627d2c02367879c0307d7249270bed633317ff9be82e926a6d57bf5d331b",
    "subagent-driven-development": "905a2b9be59b734dbe166525ad31dcaaf712a75926135adee1f554557aba5744",
    "test-driven-development": "7dee67b4af6bdccc7a914ca34533184d64592d0f5b23aeae631538168db14994",
    "systematic-debugging": "4999cb851360485eca5074e727bbdd62ef20549c5d5b01216fcbf5831badb473",
    "requesting-code-review": "5a3a44a3667800e2dc836829c6b92fada51e6dc58ac144ec05fe59f47d6bcd84",
    "receiving-code-review": "c9382e92b8f32363566068ecfed19d3b2651eaf40d3942b24840f839dedfc406",
    "verification-before-completion": "ea52d15aabaf72bc6b558efe2c126f161b53961090ddcd712000273bfe8c7b6c",
    "finishing-a-development-branch": "5c8d4b59aedb14c94e2f5d787a3265e858e8f53d4ceffe7ff1c15878a52b0e91",
    "writing-skills": "38ba648975ae6ba512d6695676f146163db61a496b867f716f4bdfb0ee3aca3e",
}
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


def superpowers_skill_path(root: Path, install_kind: str, method: str) -> Path:
    prefix = root / "skills" if install_kind in {"legacy-official-clone", "codex-plugin"} else root
    return prefix / method / "SKILL.md"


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


def validate_superpowers_plugin(
    root_value: Any,
    *,
    codex_home: Path | str,
    anchors: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    trusted = dict(anchors or TRUSTED_SUPERPOWERS_PLUGIN_METHOD_SHA256)
    if not isinstance(root_value, str) or not root_value.strip():
        raise ValueError("installed plugin metadata has no source.path")
    root_input = assert_no_path_indirection(root_value, "Superpowers plugin source root")
    expected_root = assert_no_path_indirection(
        Path(codex_home).expanduser().absolute() / ".tmp" / "plugins" / "plugins" / "superpowers",
        "fixed Superpowers plugin cache root",
    )
    if root_input.resolve(strict=False) != expected_root.resolve(strict=False):
        raise ValueError("Superpowers plugin source.path escaped the fixed Codex plugin cache root")
    if not root_input.is_dir():
        raise ValueError("Superpowers plugin source root is missing")
    manifest_path = assert_no_path_indirection(
        root_input / ".codex-plugin" / "plugin.json", "Superpowers plugin manifest"
    )
    manifest = _read_json_object(manifest_path, "Superpowers plugin manifest")
    if (
        manifest.get("name") != "superpowers"
        or manifest.get("version") != TRUSTED_SUPERPOWERS_PLUGIN_VERSION
        or normal_remote(str(manifest.get("homepage") or ""))
        != normal_remote(TRUSTED_SUPERPOWERS_REMOTE)
        or normal_remote(str(manifest.get("repository") or ""))
        != normal_remote(TRUSTED_SUPERPOWERS_REMOTE)
        or manifest.get("skills") != "./skills/"
        or not isinstance(manifest.get("author"), dict)
        or manifest["author"].get("name") != "Jesse Vincent"
    ):
        raise ValueError("Superpowers plugin manifest identity/version mismatch")
    live_files: dict[str, str] = {}
    for method, anchor_sha256 in trusted.items():
        candidate = assert_no_path_indirection(
            superpowers_skill_path(root_input, "codex-plugin", method),
            f"Superpowers plugin method {method}",
        )
        if not candidate.is_file():
            raise ValueError(f"Superpowers plugin method is missing: {method}")
        if normalized_file_sha256(candidate) != anchor_sha256:
            raise ValueError(f"Superpowers plugin audited content hash mismatch: {method}")
        live_files[method] = sha256_file(candidate)
    observation = {
        "schema_version": "1.0",
        "provider_id": "superpowers",
        "install_kind": "codex-plugin",
        "version": TRUSTED_SUPERPOWERS_PLUGIN_VERSION,
        "root": str(root_input.resolve(strict=False)),
        "catalog_anchor_sha256": catalog_sha256(trusted),
        "live_files": live_files,
        "identity_status": "verified",
        "plugin_manifest_sha256": sha256_file(manifest_path),
    }
    return {
        "root": root_input.resolve(strict=False),
        "receipt_path": manifest_path.resolve(strict=False),
        "receipt_sha256": sha256_file(manifest_path),
        "observation": observation,
    }


def validate_superpowers_receipt(
    receipt_path: Path | str,
    *,
    expected_root: Path | str,
    install_kind: str,
    anchors: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    trusted = dict(anchors or TRUSTED_SUPERPOWERS_METHOD_SHA256)
    if install_kind not in {"legacy-official-copy", "legacy-official-clone"}:
        raise ValueError("unsupported Superpowers legacy install kind")
    root_input = assert_no_path_indirection(expected_root, "Superpowers provider root")
    receipt_input = assert_no_path_indirection(receipt_path, "Superpowers observation receipt")
    root = root_input.resolve(strict=False)
    expected_receipt = (
        root / ".wuyong-provider.json"
        if install_kind == "legacy-official-copy"
        else root.parent / f".{root.name}.wuyong-provider.json"
    )
    if receipt_input.resolve(strict=False) != expected_receipt.resolve(strict=False):
        raise ValueError("Superpowers provider observation receipt escaped its canonical location")
    receipt = _read_json_object(receipt_input, "Superpowers provider observation receipt")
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
        "upgrade_policy",
        "overwrite_policy",
    }
    if set(receipt) != required_fields:
        raise ValueError("Superpowers provider observation receipt fields are not canonical")
    if (
        not root.is_dir()
        or receipt.get("schema_version") != "1.0"
        or receipt.get("provider_id") != "superpowers"
        or normal_remote(str(receipt.get("source") or ""))
        != normal_remote(TRUSTED_SUPERPOWERS_REMOTE)
        or receipt.get("commit") != TRUSTED_SUPERPOWERS_COMMIT
        or receipt.get("version") != TRUSTED_SUPERPOWERS_LEGACY_VERSION
        or receipt.get("install_kind") != install_kind
        or Path(str(receipt.get("root") or "")).expanduser().resolve(strict=False) != root
        or receipt.get("catalog_anchor_sha256") != catalog_sha256(trusted)
        or receipt.get("identity_status") != "verified"
        or receipt.get("upgrade_policy") != "never"
        or receipt.get("overwrite_policy") != "never"
    ):
        raise ValueError("Superpowers provider observation receipt identity mismatch")
    live_files = receipt.get("live_files")
    if not isinstance(live_files, dict) or set(live_files) != set(trusted):
        raise ValueError("Superpowers method catalog is incomplete")
    observed: dict[str, str] = {}
    for method, anchor_sha256 in trusted.items():
        candidate = assert_no_path_indirection(
            superpowers_skill_path(root, install_kind, method), f"Superpowers method {method}"
        )
        if not candidate.is_file():
            raise ValueError(f"Superpowers method is missing: {method}")
        raw_sha256 = sha256_file(candidate)
        if live_files.get(method) != raw_sha256:
            raise ValueError(f"Superpowers receipt live hash mismatch: {method}")
        if normalized_file_sha256(candidate) != anchor_sha256:
            raise ValueError(f"Superpowers audited content hash mismatch: {method}")
        observed[method] = raw_sha256
    return {
        "root": root,
        "receipt_path": receipt_input.resolve(strict=False),
        "receipt_sha256": sha256_file(receipt_input),
        "version": TRUSTED_SUPERPOWERS_LEGACY_VERSION,
        "commit": TRUSTED_SUPERPOWERS_COMMIT,
        "install_kind": install_kind,
        "live_files": observed,
        "catalog_anchor_sha256": catalog_sha256(trusted),
    }


def build_superpowers_provider_receipt(
    root: Path | str,
    install_kind: str,
    *,
    anchors: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    trusted = dict(anchors or TRUSTED_SUPERPOWERS_METHOD_SHA256)
    root_path = assert_no_path_indirection(root, "Superpowers provider root")
    if not root_path.is_dir():
        raise ValueError("Superpowers installer produced a missing root")
    root_path = root_path.resolve(strict=False)
    live_files: dict[str, str] = {}
    for method, anchor_sha256 in trusted.items():
        candidate = assert_no_path_indirection(
            superpowers_skill_path(root_path, install_kind, method), f"Superpowers method {method}"
        )
        if not candidate.is_file():
            raise ValueError(f"Superpowers checkout is missing canonical method: {method}")
        if normalized_file_sha256(candidate) != anchor_sha256:
            raise ValueError(f"Superpowers method does not match audited commit: {method}")
        live_files[method] = sha256_file(candidate)
    return {
        "schema_version": "1.0",
        "provider_id": "superpowers",
        "source": TRUSTED_SUPERPOWERS_REMOTE,
        "commit": TRUSTED_SUPERPOWERS_COMMIT,
        "version": TRUSTED_SUPERPOWERS_LEGACY_VERSION,
        "install_kind": install_kind,
        "root": str(root_path),
        "catalog_anchor_sha256": catalog_sha256(trusted),
        "live_files": live_files,
        "identity_status": "verified",
        "upgrade_policy": "never",
        "overwrite_policy": "never",
    }


def validate_superpowers_provider_observation(
    provider: Mapping[str, Any],
    *,
    codex_home: Path | str,
    home: Path | str | None = None,
) -> dict[str, Any]:
    """Validate a bootstrap Superpowers result against live canonical bytes.

    This is the adapter-facing authority boundary.  Caller-supplied
    ``identity_status``, version, catalog, receipt path, and receipt digest are
    all checked, then the live method tree is independently rehashed.
    """

    install_kind = str(provider.get("install_kind") or "")
    expected_version = (
        TRUSTED_SUPERPOWERS_PLUGIN_VERSION
        if install_kind == "codex-plugin"
        else TRUSTED_SUPERPOWERS_LEGACY_VERSION
    )
    if (
        provider.get("provider_id") != "superpowers"
        or provider.get("status") not in {"present", "installed"}
        or provider.get("identity_status") != "verified"
        or provider.get("installed_version") != expected_version
        or provider.get("version_status") != "audited-equal"
    ):
        raise ValueError("Superpowers provider observation is not canonical and ready")
    receipt_path = assert_no_path_indirection(
        str(provider.get("provider_observation_receipt_path") or ""),
        "Superpowers provider observation receipt",
    )
    expected_digest = str(provider.get("provider_observation_receipt_sha256") or "")
    if re.fullmatch(r"[0-9a-f]{64}", expected_digest) is None:
        raise ValueError("Superpowers provider observation receipt digest is missing")
    if not receipt_path.is_file() or sha256_file(receipt_path) != expected_digest:
        raise ValueError("Superpowers provider observation receipt digest changed")
    codex_root = Path(codex_home).expanduser().absolute().resolve(strict=False)
    if install_kind == "codex-plugin":
        if receipt_path.name != "plugin.json" or receipt_path.parent.name != ".codex-plugin":
            raise ValueError("Superpowers plugin receipt is not the canonical plugin manifest")
        validated = validate_superpowers_plugin(
            str(receipt_path.parents[1]), codex_home=codex_root
        )
        if validated["receipt_sha256"] != expected_digest:
            raise ValueError("Superpowers plugin manifest digest binding changed")
        inline = provider.get("provider_observation")
        if inline is not None and inline != validated["observation"]:
            raise ValueError("Superpowers inline observation does not match canonical live observation")
        return validated["observation"] | {
            "receipt_path": str(validated["receipt_path"]),
            "receipt_sha256": validated["receipt_sha256"],
        }
    receipt = _read_json_object(receipt_path, "Superpowers provider observation receipt")
    root = assert_no_path_indirection(
        str(receipt.get("root") or ""), "Superpowers provider root"
    ).resolve(strict=False)
    if install_kind == "legacy-official-copy":
        allowed_roots = {(codex_root / "skills" / "superpowers").resolve(strict=False)}
    elif install_kind == "legacy-official-clone":
        home_root = Path(home).expanduser().absolute().resolve(strict=False) if home else codex_root.parent
        allowed_roots = {
            (codex_root / "superpowers").resolve(strict=False),
            (home_root / ".codex" / "superpowers").resolve(strict=False),
        }
    else:
        raise ValueError("unsupported Superpowers install kind")
    if root not in allowed_roots:
        raise ValueError("Superpowers provider root escaped canonical install locations")
    validated = validate_superpowers_receipt(
        receipt_path, expected_root=root, install_kind=install_kind
    )
    if validated["receipt_sha256"] != expected_digest:
        raise ValueError("Superpowers provider receipt digest binding changed")
    return {
        "schema_version": "1.0",
        "provider_id": "superpowers",
        "install_kind": install_kind,
        "version": TRUSTED_SUPERPOWERS_LEGACY_VERSION,
        "commit": TRUSTED_SUPERPOWERS_COMMIT,
        "root": str(validated["root"]),
        "catalog_anchor_sha256": validated["catalog_anchor_sha256"],
        "live_files": validated["live_files"],
        "identity_status": "verified",
        "receipt_path": str(validated["receipt_path"]),
        "receipt_sha256": validated["receipt_sha256"],
    }
