#!/usr/bin/env python3
"""显式运行锁定外部 Provider 的真实、短生命周期验收。

只有 ``WUYONG_EXTERNAL_PROVIDER_E2E=1`` 时才运行；普通自测不会联网、不会
安装 Provider，也不会调用任何上游安装、Hook、MCP 或后台进程命令。
"""

from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MAX_PERSISTED_JSON_BYTES = 1024 * 1024
MAX_PERSISTED_HTML_BYTES = 2 * 1024 * 1024
MAX_DURABLE_FILES = 1000
MAX_DURABLE_BYTES = 32 * 1024 * 1024
FORBIDDEN_PUBLIC_PROVIDER_SKILLS = {
    "wuyong-graphify",
    "wuyong-code-review-graph",
    "wuyong-codegraph",
    "wuyong-archify",
    "wuyong-xerj",
    "wuyong-moli",
}
GRAPHIFY_IDENTITY = {
    "active_version": "0.9.106",
    "provider_source_revision": "35d1d2038b9e9d470f117bf8f2473d415b5f5358",
    "adapter_version": "1.1.3",
    "distribution": "graphifyy",
}


def _public_skill_rows(root: Path = ROOT) -> tuple[dict[str, str], ...]:
    registry_path = root / "wuyong-skill-versions.md"
    text = registry_path.read_text(encoding="utf-8")
    matches = re.findall(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if len(matches) != 1:
        raise RuntimeError("wuyong-skill-versions.md must contain exactly one fenced JSON registry")
    try:
        registry = json.loads(matches[0])
    except json.JSONDecodeError as exc:
        raise RuntimeError("wuyong-skill-versions.md contains invalid registry JSON") from exc
    if not isinstance(registry, dict) or registry.get("schema_version") != "2.0":
        raise RuntimeError("public Skill registry schema is unsupported")
    raw_rows = registry.get("skills")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise RuntimeError("public Skill registry has no ordered Skill rows")
    rows: list[dict[str, str]] = []
    for index, raw in enumerate(raw_rows):
        if not isinstance(raw, dict):
            raise RuntimeError(f"public Skill registry row {index} is not an object")
        row = {key: raw.get(key) for key in ("name", "path", "version", "description")}
        if any(not isinstance(value, str) or not value.strip() for value in row.values()):
            raise RuntimeError(f"public Skill registry row {index} is incomplete")
        if row["name"] != row["path"] or not row["name"].startswith("wuyong-"):
            raise RuntimeError(f"public Skill registry row {index} has an invalid name/path")
        rows.append({key: str(value) for key, value in row.items()})
    names = tuple(row["name"] for row in rows)
    if len(set(names)) != len(names):
        raise RuntimeError("public Skill registry contains duplicate names")
    if registry.get("installable_skill_count") != len(rows) or registry.get("discoverable_skill_count") != len(rows):
        raise RuntimeError("public Skill registry counts do not match its ordered rows")
    if registry.get("registry_scope") != "public_installable_skills":
        raise RuntimeError("public Skill registry scope is not installable Skills")
    if registry.get("public_entry") != "wuyong-task-wizard" or "wuyong-task-wizard" not in names:
        raise RuntimeError("public Skill registry does not retain the Wizard entry")
    if "wuyong-code-review" not in names:
        raise RuntimeError("public Skill registry does not contain wuyong-code-review")
    exposed = sorted(set(names) & FORBIDDEN_PUBLIC_PROVIDER_SKILLS)
    if exposed:
        raise RuntimeError(f"Provider brands entered the public Skill registry: {exposed}")
    for row in rows:
        skill_root = root / row["path"]
        for required in ("SKILL.md", "VERSION", "skill.capability.json"):
            path = skill_root / required
            if _is_indirect(path) or not path.is_file():
                raise RuntimeError(f"public Skill registry entry is incomplete: {row['name']}/{required}")
        if (skill_root / "VERSION").read_text(encoding="utf-8").strip() != row["version"]:
            raise RuntimeError(f"public Skill version disagrees with its registry row: {row['name']}")
    return tuple(rows)


def _is_indirect(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        attributes = int(getattr(path.lstat(), "st_file_attributes", 0))
    except OSError:
        return False
    reparse = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    return bool(reparse and attributes & reparse)


def _installed_hub(install_root: Path | str) -> Path:
    root = Path(os.path.abspath(install_root))
    if _is_indirect(root) or not root.is_dir():
        raise RuntimeError(f"installed Skill root is indirect or unavailable: {root}")
    if root.resolve(strict=True) == ROOT.resolve(strict=True):
        raise RuntimeError("real Provider E2E requires an installed Skill root, not the repository root")
    current = root
    for part in ("wuyong-task-wizard", "internal-runtime", "provider-hub"):
        current = current / part
        if _is_indirect(current) or not current.is_dir():
            raise RuntimeError(f"installed Provider Hub path is indirect or unavailable: {current}")
    hub = current.resolve(strict=True)
    for relative in (
        "provider_resolver.py",
        "provider_runner.py",
        "adapters/graphify_adapter.py",
        "adapters/graphify_document_bridge.py",
    ):
        candidate = hub / relative
        if _is_indirect(candidate) or not candidate.is_file():
            raise RuntimeError(f"installed Provider Hub component is unavailable: {candidate}")
    return hub


def _load(hub: Path, filename: str, module_name: str) -> Any:
    if str(hub) not in sys.path:
        sys.path.insert(0, str(hub))
    path = hub / filename
    if _is_indirect(path) or not path.is_file():
        raise RuntimeError(f"installed Provider Hub component is unavailable: {filename}")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load Provider Hub component: {filename}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _request(provider_id: str, capability: str, workspace: Path, artifacts: Path, **options: str) -> dict[str, Any]:
    return {
        "schema_version": "wuyong-provider-request/v1",
        "provider_id": provider_id,
        "capability": capability,
        "workspace_root": str(workspace.resolve(strict=True)),
        "revision": {"base": "", "head": "WORKTREE"},
        "scope": {"include": [], "exclude": [], "no_touch": []},
        "limits": {
            "max_files": 10000,
            "max_nodes": 50000,
            "max_output_bytes": 16 * 1024 * 1024,
            "timeout_seconds": 300,
        },
        "network_policy": "offline",
        "background_policy": "forbidden",
        "artifact_root": str(artifacts.resolve(strict=True)),
        "provider_options": options,
    }


def _validate_run_receipt(
    receipt: dict[str, Any],
    request: dict[str, Any],
    installation_id: str,
) -> None:
    expected = {
        "schema_version": "wuyong-provider-receipt/v1",
        "provider_id": request["provider_id"],
        "capability": request["capability"],
        "installation_id": installation_id,
        "status": "success",
        "exit_code": 0,
        "network_policy": "offline",
        "network_observation": "not-requested",
        "network_enforcement_level": "process-configuration-only",
        "background_processes_started": False,
        "truncated": False,
    }
    mismatches = {
        key: {"expected": value, "actual": receipt.get(key)}
        for key, value in expected.items()
        if receipt.get(key) != value
    }
    if mismatches:
        raise RuntimeError(
            f"{request['provider_id']} {request['capability']} receipt contract mismatch: {mismatches}"
        )
    if receipt.get("input_revision") != request.get("revision"):
        raise RuntimeError(
            f"{request['provider_id']} {request['capability']} receipt changed the requested revision"
        )
    if not str(receipt.get("run_id") or "").startswith("provider-run:"):
        raise RuntimeError(f"{request['provider_id']} {request['capability']} receipt lacks a run identity")
    if not str(receipt.get("lock_digest") or "").startswith("sha256:"):
        raise RuntimeError(f"{request['provider_id']} {request['capability']} receipt lacks a lock digest")


def _run(
    runner: Any,
    resolver: Any,
    install_root: Path,
    request: dict[str, Any],
    installation_id: str,
) -> dict[str, Any]:
    runtime = resolver.resolve_provider(install_root, request["provider_id"])
    if runtime.get("resolution") != "managed":
        raise RuntimeError(f"{request['provider_id']} E2E did not resolve a managed Provider")
    if runtime.get("execution_protocol") == "fixture-json-v1":
        raise RuntimeError(f"{request['provider_id']} E2E refused a fixture execution protocol")
    if request["provider_id"] == "graphify":
        mismatches = {
            key: {"expected": expected, "actual": runtime.get(key)}
            for key, expected in GRAPHIFY_IDENTITY.items()
            if runtime.get(key) != expected
        }
        if mismatches:
            raise RuntimeError(f"Graphify managed identity mismatch: {mismatches}")
    result = runner.run_provider(request, runtime)
    receipt = result["receipt"]
    _validate_run_receipt(receipt, request, installation_id)
    if request["provider_id"] == "graphify":
        receipt_identity = {
            "provider_version": GRAPHIFY_IDENTITY["active_version"],
            "provider_source_revision": GRAPHIFY_IDENTITY["provider_source_revision"],
            "adapter_version": GRAPHIFY_IDENTITY["adapter_version"],
        }
        if any(receipt.get(key) != value for key, value in receipt_identity.items()):
            raise RuntimeError("Graphify Provider Receipt does not retain the exact managed identity")
    return result


def _inside(path: Path, root: Path) -> bool:
    try:
        return os.path.commonpath((os.path.normcase(str(path)), os.path.normcase(str(root)))) == os.path.normcase(str(root))
    except ValueError:
        return False


def _direct_file(raw_path: str | Path, allowed_root: Path, *, maximum: int) -> Path:
    lexical = Path(os.path.abspath(raw_path))
    resolved_root = allowed_root.resolve(strict=True)
    if _is_indirect(lexical) or not lexical.is_file():
        raise RuntimeError(f"artifact is not a direct regular file: {lexical}")
    resolved = lexical.resolve(strict=True)
    if resolved != lexical or not _inside(resolved, resolved_root):
        raise RuntimeError(f"artifact escapes its allowed root: {lexical}")
    size = resolved.stat().st_size
    if size <= 0 or size > maximum:
        raise RuntimeError(f"artifact size is outside the E2E bound: {lexical} ({size} bytes)")
    return resolved


def _json_file(raw_path: str | Path, allowed_root: Path, *, maximum: int = MAX_PERSISTED_JSON_BYTES) -> dict[str, Any]:
    path = _direct_file(raw_path, allowed_root, maximum=maximum)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid bounded JSON artifact: {path}") from exc
    if not isinstance(value, dict):
        raise RuntimeError(f"JSON artifact is not an object: {path}")
    return value


def _skill_payload_identity(root: Path) -> dict[str, Any]:
    ignored = {
        ".aiskill-managed.json",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        "_artifacts",
        ".DS_Store",
    }
    rows: list[dict[str, Any]] = []
    total = 0
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root)
        if _is_indirect(path):
            raise RuntimeError(f"installed public Skill contains indirection: {path}")
        if any(part in ignored for part in relative.parts):
            continue
        if path.is_dir():
            continue
        if not path.is_file():
            raise RuntimeError(f"installed public Skill contains a special object: {path}")
        path_before = path.lstat()
        digest = hashlib.sha256()
        observed = 0
        with path.open("rb") as handle:
            before = os.fstat(handle.fileno())
            # Windows CRT fstat exposes the low 32 bits of the volume ID.
            device_mask = 0xFFFFFFFF if os.name == "nt" else -1
            if (
                not stat.S_ISREG(before.st_mode)
                or (before.st_dev & device_mask, before.st_ino) != (path_before.st_dev & device_mask, path_before.st_ino)
            ):
                raise RuntimeError(f"installed public Skill file changed before identity read: {path}")
            # Size and bytes must describe the same opened stream.  A protected
            # filesystem's pathname view can include a storage wrapper.
            size = before.st_size
            if size < 0 or total + size > 512 * 1024 * 1024:
                raise RuntimeError("installed public Skill identity exceeds the E2E bound")
            while chunk := handle.read(65536):
                observed += len(chunk)
                if observed > size or total + observed > 512 * 1024 * 1024:
                    raise RuntimeError(f"installed public Skill file grew during identity check: {path}")
                digest.update(chunk)
            after = os.fstat(handle.fileno())
            path_after = path.lstat()
            if (
                observed != size
                or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                or (path_before.st_dev, path_before.st_ino, path_before.st_mtime_ns)
                != (path_after.st_dev, path_after.st_ino, path_after.st_mtime_ns)
                or not stat.S_ISREG(path_after.st_mode)
                or _is_indirect(path)
            ):
                raise RuntimeError(f"installed public Skill file changed during identity check: {path}")
        total += size
        rows.append(
            {
                "path": relative.as_posix(),
                "bytes": size,
                "sha256": digest.hexdigest(),
            }
        )
        if len(rows) > 100_000:
            raise RuntimeError("installed public Skill identity exceeds the E2E bound")
    manifest_digest = "sha256:" + hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "file_count": len(rows),
        "total_bytes": total,
        "manifest_digest": manifest_digest,
    }


def _artifact_by_kind(receipt: dict[str, Any], kind: str) -> dict[str, Any]:
    matches = [item for item in receipt.get("artifacts") or [] if item.get("kind") == kind]
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one {kind} artifact, got {len(matches)}")
    return matches[0]


def _receipt_summary(receipt: dict[str, Any]) -> dict[str, Any]:
    """Keep the executable contract without retaining ephemeral artifact paths."""
    keys = (
        "schema_version",
        "run_id",
        "provider_id",
        "provider_version",
        "provider_source_revision",
        "adapter_version",
        "installation_id",
        "lock_digest",
        "capability",
        "input_revision",
        "working_tree_state",
        "observed_revision",
        "workspace_fingerprint",
        "exit_code",
        "freshness",
        "truncated",
        "network_policy",
        "network_observation",
        "network_enforcement_level",
        "background_processes_started",
        "status",
    )
    return {
        **{key: receipt.get(key) for key in keys},
        "artifacts": [
            {
                key: item.get(key)
                for key in ("kind", "sha256", "canonical")
                if key in item
            }
            for item in receipt.get("artifacts") or []
        ],
        "warning_count": len(receipt.get("warnings") or []),
    }


def _candidate_bundle(result: dict[str, Any], provider_id: str) -> dict[str, Any]:
    bundle = result.get("candidate_bundle")
    receipt = result["receipt"]
    if not isinstance(bundle, dict):
        raise RuntimeError(f"{provider_id} did not return a structured candidate bundle")
    if (
        bundle.get("schema_version") != "wuyong-provider-candidate-bundle/v1"
        or bundle.get("provider_id") != provider_id
        or bundle.get("provider_receipt_id") != receipt.get("run_id")
    ):
        raise RuntimeError(f"{provider_id} candidate bundle is not bound to its Provider Receipt")
    return bundle


def _installation_receipt(install_root: Path) -> dict[str, Any]:
    managed = install_root / ".wuyong-third-party"
    receipt = _json_file(managed / "provider-install-receipt.json", managed)
    expected_skill_rows = _public_skill_rows()
    expected_skill_names = tuple(row["name"] for row in expected_skill_rows)
    if (
        receipt.get("schema_version") != "wuyong-provider-install-receipt/v1"
        or receipt.get("status") != "success"
        or not receipt.get("installation_id")
    ):
        raise RuntimeError("managed Provider installation receipt is not successful")
    if receipt.get("global_side_effects") != []:
        raise RuntimeError("managed Provider installation reports global side effects")
    expected_order = ["graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli"]
    if receipt.get("provider_install_order") != expected_order:
        raise RuntimeError("managed Provider installation order does not match the required group")
    installed = {item.get("id"): item for item in receipt.get("providers") or []}
    if set(installed) != set(expected_order) or any(item.get("health_status") != "healthy" for item in installed.values()):
        raise RuntimeError("managed Provider installation receipt does not contain all required healthy Providers")
    skill_rows = receipt.get("skills")
    if (
        not isinstance(skill_rows, list)
        or not all(isinstance(item, dict) for item in skill_rows)
        or tuple(
            (
                str(item.get("name") or ""),
                str(item.get("path") or ""),
                str(item.get("version") or ""),
            )
            for item in skill_rows
        )
        != tuple((row["name"], row["path"], row["version"]) for row in expected_skill_rows)
    ):
        raise RuntimeError("managed Provider installation receipt does not bind the canonical public Skills")
    for row in skill_rows:
        name = str(row.get("name") or "")
        target = install_root / name
        if _is_indirect(target) or not target.is_dir():
            raise RuntimeError(f"installed public Skill is indirect or unavailable: {name}")
        for required in ("SKILL.md", "VERSION", "skill.capability.json"):
            _direct_file(target / required, target, maximum=8 * 1024 * 1024)
        version = (target / "VERSION").read_text(encoding="utf-8").strip()
        if version != row.get("version") or row.get("path") != name:
            raise RuntimeError(f"installed public Skill version/path disagrees with its receipt: {name}")
        if row.get("install_kind") not in {"copy-transaction", "copy-fallback-transaction"}:
            raise RuntimeError(f"real Provider E2E requires a copied public Skill: {name}")
        marker = _json_file(target / ".aiskill-managed.json", target)
        source_identity = marker.get("source_identity")
        if (
            marker.get("schema_version") != "1.0"
            or marker.get("repository") != "dodomouse/aiskill"
            or marker.get("skill_name") != name
            or marker.get("install_kind") != "copy-transaction"
            or not isinstance(source_identity, dict)
            or set(source_identity) != {"file_count", "total_bytes", "manifest_digest"}
            or not str(source_identity.get("manifest_digest") or "").startswith("sha256:")
        ):
            raise RuntimeError(f"installed public Skill marker is malformed: {name}")
        if source_identity != _skill_payload_identity(target):
            raise RuntimeError(f"installed public Skill payload disagrees with its managed marker: {name}")
    cross = receipt.get("cross_verification")
    checks = cross.get("provider_cli_checks") if isinstance(cross, dict) else None
    expected_commands = ["list", "doctor", *[f"resolve {item}" for item in expected_order]]
    if (
        not isinstance(cross, dict)
        or cross.get("status") != "pass"
        or cross.get("public_skill_count") != len(expected_skill_names)
        or cross.get("provider_brands_public") is not False
        or cross.get("provider_ids") != expected_order
        or not isinstance(checks, list)
        or len(checks) != len(expected_commands)
        or [row.get("command") for row in checks if isinstance(row, dict)] != expected_commands
        or any(
            row.get("exit_code") != 0
            or row.get("timed_out")
            or row.get("truncated")
            or row.get("background_processes_started")
            for row in checks
            if isinstance(row, dict)
        )
        or not all(isinstance(row, dict) for row in checks)
    ):
        raise RuntimeError("managed installation receipt lacks a successful final cross verification")
    return receipt


def _document_source_observations(
    bundle: dict[str, Any],
    receipt: dict[str, Any],
    project: Path,
) -> dict[str, dict[str, Any]]:
    expected_paths = {"business-rule.md", "workflow.md", "business-rule.pdf"}
    expected_hashes = {
        relative: hashlib.sha256((project / relative).read_bytes()).hexdigest()
        for relative in expected_paths
    }
    observations: dict[str, dict[str, Any]] = {}
    for observation in bundle.get("evidence_observations") or []:
        if observation.get("kind") != "provider-source-document":
            continue
        source = _direct_file(observation.get("source_path") or "", project, maximum=50 * 1024 * 1024)
        relative = source.relative_to(project.resolve(strict=True)).as_posix()
        if (
            relative not in expected_paths
            or relative in observations
            or observation.get("locator") != "document"
            or observation.get("content_sha256") != expected_hashes[relative]
            or observation.get("provider_receipt_id") != receipt.get("run_id")
            or not str(observation.get("id") or "").startswith("evidence:graphify-document:")
        ):
            raise RuntimeError("Graphify document observation identity or content digest is invalid")
        observations[relative] = observation
    if set(observations) != expected_paths:
        raise RuntimeError("Graphify did not emit one exact source observation per Markdown/PDF fixture")
    return observations


def _validate_document_candidates(
    bundle: dict[str, Any],
    receipt: dict[str, Any],
    project: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    nodes = bundle.get("candidate_nodes") or []
    edges = bundle.get("candidate_edges") or []
    observations = _document_source_observations(bundle, receipt, project)
    for candidate in [*nodes, *edges]:
        if (
            candidate.get("wuyong_status") != "candidate"
            or candidate.get("provider_extraction_status") != "extracted"
            or candidate.get("provider_raw_verification_status") == "verified"
        ):
            raise RuntimeError("Graphify document candidate crossed the Wuyong admission boundary")
        source = _direct_file(candidate.get("source_file") or "", project, maximum=50 * 1024 * 1024)
        relative = source.relative_to(project.resolve(strict=True)).as_posix()
        reference = candidate.get("source_reference")
        if not isinstance(reference, dict) or reference.get("workspace_relative_path") != relative:
            raise RuntimeError("Graphify document candidate source path and source reference disagree")
        locator = str(reference.get("locator") or "")
        expected_locator = r"P[1-9][0-9]*" if relative.endswith(".pdf") else r"L[1-9][0-9]*"
        if relative not in observations or re.fullmatch(expected_locator, locator) is None:
            raise RuntimeError("Graphify document candidate has an invalid source locator")
        if observations[relative]["id"] not in set(candidate.get("evidence_ids") or []):
            raise RuntimeError("Graphify document candidate is not bound to its source observation")
    return nodes, edges


def _replacement_race_check(bridge: Any) -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-graphify-race-selftest-") as raw:
        workspace = Path(raw).resolve(strict=True)
        source = workspace / "source.md"
        replacement = workspace / "replacement.md"
        source.write_text("# original\n", encoding="utf-8")
        replacement.write_text("# replacement\n", encoding="utf-8")
        original_open = bridge._open_document_handle

        def replace_before_open(path: Path, workspace_root: Path, pin: dict[str, Any]) -> int:
            os.replace(replacement, path)
            return original_open(path, workspace_root, pin)

        bridge._open_document_handle = replace_before_open
        try:
            try:
                bridge._read_document_bytes(source, workspace)
            except ValueError as exc:
                if not any(message in str(exc) for message in (
                    "changed between validation and open",
                    "document workspace identity changed before file open",
                )):
                    raise
            else:
                raise AssertionError("Graphify document replacement race was accepted")
        finally:
            bridge._open_document_handle = original_open


def _make_directory_indirection(link: Path, target: Path) -> None:
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except OSError as symlink_error:
        if os.name != "nt":
            raise AssertionError("cannot create the directory-symlink race fixture") from symlink_error
    completed = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=10,
        text=True,
    )
    if completed.returncode != 0 or not link.is_dir():
        raise AssertionError(
            "cannot create the directory-junction race fixture: "
            + (completed.stderr.strip() or completed.stdout.strip())[:500]
        )


def _ancestor_replacement_race_check(bridge: Any) -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-graphify-ancestor-race-") as raw:
        fixture = Path(raw).resolve(strict=True)
        workspace = fixture / "workspace"
        documents = workspace / "documents"
        saved = workspace / "documents-original"
        outside = fixture / "outside"
        documents.mkdir(parents=True)
        outside.mkdir()
        source = documents / "source.md"
        source.write_text("# original\n", encoding="utf-8")
        (outside / "source.md").write_text("# outside\n", encoding="utf-8")
        original_open = bridge._open_document_handle
        swapped = False

        def replace_ancestor(path: Path, workspace_root: Path, pin: dict[str, Any]) -> int:
            nonlocal swapped
            os.replace(documents, saved)
            _make_directory_indirection(documents, outside)
            swapped = True
            return original_open(path, workspace_root, pin)

        bridge._open_document_handle = replace_ancestor
        try:
            try:
                bridge._read_document_bytes(source, workspace)
            except (OSError, ValueError):
                if not swapped:
                    raise AssertionError("Graphify ancestor race fixture did not reach the replacement point")
            else:
                raise AssertionError("Graphify document ancestor replacement race was accepted")
        finally:
            bridge._open_document_handle = original_open
            if documents.is_symlink():
                documents.unlink()
            elif documents.exists():
                os.rmdir(documents)
            if saved.exists():
                os.replace(saved, documents)


def _artifact_path_contract_check(bridge: Any) -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-graphify-artifact-path-") as raw:
        fixture = Path(raw).resolve(strict=True)
        artifact_root = fixture / "artifacts"
        outside = fixture / "outside"
        artifact_root.mkdir()
        outside.mkdir()
        checked_root = bridge._checked_artifact_root(artifact_root)
        # The parent has to exist and remain direct before the output is accepted.
        (artifact_root / "run").mkdir()
        accepted = bridge._checked_output_path(artifact_root / "run" / "output.json", checked_root)
        if accepted != artifact_root / "run" / "output.json":
            raise AssertionError("Graphify output path normalization changed a valid artifact path")
        try:
            bridge._checked_output_path(outside / "output.json", checked_root)
        except ValueError as exc:
            if "escapes artifact_root" not in str(exc):
                raise
        else:
            raise AssertionError("Graphify output path accepted an artifact-root escape")
        indirect = artifact_root / "indirect"
        _make_directory_indirection(indirect, outside)
        try:
            try:
                bridge._checked_output_path(indirect / "output.json", checked_root)
            except ValueError as exc:
                if "indirect" not in str(exc):
                    raise
            else:
                raise AssertionError("Graphify output path accepted an indirect parent")
        finally:
            if indirect.is_symlink():
                indirect.unlink()
            else:
                os.rmdir(indirect)


def _skill_identity_handle_selftest() -> int:
    from unittest import mock

    checks = 0
    with tempfile.TemporaryDirectory(prefix="e2e-skill-identity-") as raw:
        base = Path(raw).resolve(strict=True)
        root = base / "skill"
        root.mkdir()
        payload = root / "payload.bin"
        original_open = Path.open
        for change in ("grow", "shrink", "same-size"):
            payload.write_bytes(b"a" * 131072)
            original_time = payload.stat().st_mtime_ns

            class ChangingReader:
                def __init__(self, stream):
                    self.stream, self.changed = stream, False

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    self.stream.close()

                def fileno(self):
                    return self.stream.fileno()

                def read(self, size):
                    data = self.stream.read(size)
                    if not self.changed:
                        self.changed = True
                        with original_open(payload, "r+b") as writer:
                            if change == "grow":
                                writer.seek(0, 2)
                                writer.write(b"b")
                            elif change == "shrink":
                                writer.truncate(1)
                            else:
                                writer.write(b"b")
                        os.utime(payload, ns=(original_time, original_time + 1_000_000_000))
                    return data

            def changing_open(path, mode="r", *args, **kwargs):
                stream = original_open(path, mode, *args, **kwargs)
                return ChangingReader(stream) if path == payload and mode == "rb" else stream

            with mock.patch.object(Path, "open", changing_open):
                try:
                    _skill_payload_identity(root)
                except RuntimeError as exc:
                    assert "during identity check" in str(exc), str(exc)
                else:
                    raise AssertionError(f"Skill identity accepted a real {change} during its read")
            checks += 1
        payload.write_bytes(b"original")
        replacement = base / "replacement.bin"
        replacement.write_bytes(b"replacement")

        def replacing_open(path, mode="r", *args, **kwargs):
            if path == payload and mode == "rb":
                os.replace(replacement, payload)
            return original_open(path, mode, *args, **kwargs)

        with mock.patch.object(Path, "open", replacing_open):
            try:
                _skill_payload_identity(root)
            except RuntimeError as exc:
                assert "changed before identity read" in str(exc), str(exc)
            else:
                raise AssertionError("Skill identity accepted a replaced pathname")
        checks += 1
        with payload.open("wb") as handle:
            handle.truncate(512 * 1024 * 1024 + 1)
        try:
            _skill_payload_identity(root)
        except RuntimeError as exc:
            assert "E2E bound" in str(exc), str(exc)
        else:
            raise AssertionError("Skill identity accepted a real file exceeding 512 MiB")
        payload.unlink()
        checks += 1
        outside = base / "outside"
        outside.mkdir()
        (outside / "sentinel.bin").write_bytes(b"preserve")
        link = root / "__pycache__"
        _make_directory_indirection(link, outside)
        try:
            _skill_payload_identity(root)
        except RuntimeError as exc:
            assert "indirection" in str(exc), str(exc)
        else:
            raise AssertionError("ignored Skill directory hid a real indirect path")
        finally:
            if os.name == "nt":
                link.rmdir()
            else:
                link.unlink()
        assert (outside / "sentinel.bin").read_bytes() == b"preserve"
        checks += 1
    return checks


def _deterministic_selftest() -> dict[str, Any]:
    checks = _skill_identity_handle_selftest()
    public_skill_rows = _public_skill_rows()
    public_skill_names = tuple(row["name"] for row in public_skill_rows)
    public_skill_versions = {row["name"]: row["version"] for row in public_skill_rows}
    if "wuyong-task-wizard" not in public_skill_names or "wuyong-code-review" not in public_skill_names:
        raise AssertionError("canonical public Skill registry lacks its required public entries")
    if set(public_skill_names) & FORBIDDEN_PUBLIC_PROVIDER_SKILLS:
        raise AssertionError("canonical public Skill registry exposes Provider brands")
    checks += 1
    bridge_path = (
        ROOT
        / "wuyong-task-wizard"
        / "internal-runtime"
        / "provider-hub"
        / "adapters"
        / "graphify_document_bridge.py"
    )
    bridge = _load(bridge_path.parent, bridge_path.name, "_wuyong_graphify_document_bridge_selftest")
    _replacement_race_check(bridge)
    checks += 1
    _ancestor_replacement_race_check(bridge)
    checks += 1
    _artifact_path_contract_check(bridge)
    checks += 1

    try:
        _installed_hub(ROOT)
    except RuntimeError as exc:
        if "repository root" not in str(exc):
            raise
    else:
        raise AssertionError("real Provider E2E accepted the repository root")
    checks += 1

    class FixtureResolver:
        @staticmethod
        def resolve_provider(_install_root: Path, provider_id: str) -> dict[str, Any]:
            return {
                "id": provider_id,
                "resolution": "managed",
                "execution_protocol": "fixture-json-v1",
            }

    try:
        _run(
            object(),
            FixtureResolver(),
            Path("unused"),
            {"provider_id": "graphify"},
            "unused",
        )
    except RuntimeError as exc:
        if "fixture execution protocol" not in str(exc):
            raise
    else:
        raise AssertionError("real Provider E2E accepted a fixture execution protocol")
    checks += 1

    with tempfile.TemporaryDirectory(prefix="wuyong-installed-skill-selftest-") as raw:
        install_root = Path(raw).resolve(strict=True)
        managed = install_root / ".wuyong-third-party"
        managed.mkdir()
        skill_rows = []
        for name in public_skill_names:
            target = install_root / name
            target.mkdir()
            (target / "SKILL.md").write_text("fixture\n", encoding="utf-8")
            (target / "VERSION").write_text(public_skill_versions[name] + "\n", encoding="utf-8")
            (target / "skill.capability.json").write_text("{}\n", encoding="utf-8")
            source_identity = _skill_payload_identity(target)
            (target / ".aiskill-managed.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "repository": "dodomouse/aiskill",
                        "skill_name": name,
                        "install_kind": "copy-transaction",
                        "source_path": str(ROOT / name),
                        "source_identity": source_identity,
                    }
                ),
                encoding="utf-8",
            )
            skill_rows.append(
                {
                    "name": name,
                    "path": name,
                    "version": public_skill_versions[name],
                    "install_kind": "copy-transaction",
                }
            )
        provider_ids = ["graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli"]
        provider_rows = [
            {"id": provider_id, "health_status": "healthy"}
            for provider_id in provider_ids
        ]
        checks_rows = [
            {
                "command": command,
                "exit_code": 0,
                "timed_out": False,
                "truncated": False,
                "background_processes_started": False,
            }
            for command in ["list", "doctor", *[f"resolve {item}" for item in provider_ids]]
        ]
        receipt = {
            "schema_version": "wuyong-provider-install-receipt/v1",
            "installation_id": "selftest-installation",
            "status": "success",
            "global_side_effects": [],
            "provider_install_order": provider_ids,
            "providers": provider_rows,
            "skills": skill_rows,
            "cross_verification": {
                "status": "pass",
                "provider_ids": provider_ids,
                "public_skill_count": len(public_skill_names),
                "provider_brands_public": False,
                "provider_cli_checks": checks_rows,
            },
        }
        receipt_path = managed / "provider-install-receipt.json"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        assert _installation_receipt(install_root)["installation_id"] == "selftest-installation"
        receipt["cross_verification"]["provider_cli_checks"][0]["command"] = "unrelated-success"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        try:
            _installation_receipt(install_root)
        except RuntimeError as exc:
            if "final cross verification" not in str(exc):
                raise
        else:
            raise AssertionError("real Provider E2E accepted substituted cross-verification commands")
        receipt["cross_verification"]["provider_cli_checks"][0]["command"] = "list"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        bad_marker = install_root / public_skill_names[-1] / ".aiskill-managed.json"
        bad_marker.write_text("{}", encoding="utf-8")
        try:
            _installation_receipt(install_root)
        except RuntimeError as exc:
            if "marker is malformed" not in str(exc):
                raise
        else:
            raise AssertionError("real Provider E2E accepted a malformed public Skill marker")
    checks += 3

    with tempfile.TemporaryDirectory(prefix="wuyong-public-registry-selftest-") as raw:
        fixture_root = Path(raw).resolve(strict=True)
        fixture_rows = [dict(row) for row in public_skill_rows]
        fixture_rows.append(
            {
                "name": "wuyong-graphify",
                "path": "wuyong-graphify",
                "version": "0.0.0",
                "description": "invalid public Provider fixture",
            }
        )
        fixture_registry = {
            "schema_version": "2.0",
            "registry_scope": "public_installable_skills",
            "public_entry": "wuyong-task-wizard",
            "installable_skill_count": len(fixture_rows),
            "discoverable_skill_count": len(fixture_rows),
            "skills": fixture_rows,
        }
        (fixture_root / "wuyong-skill-versions.md").write_text(
            "```json\n" + json.dumps(fixture_registry) + "\n```\n",
            encoding="utf-8",
        )
        try:
            _public_skill_rows(fixture_root)
        except RuntimeError as exc:
            if "Provider brands" not in str(exc):
                raise
        else:
            raise AssertionError("public Skill registry accepted a Provider brand")
    checks += 1
    return {"checks": checks, "status": "PASS"}


def _git_call(git: str, workspace: Path, args: list[str], *, input_bytes: bytes | None = None) -> str:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"SYSTEMROOT", "WINDIR", "PATH", "TMP", "TEMP", "TMPDIR"}
    }
    environment.update({
        "GIT_AUTHOR_NAME": "Wuyong Provider E2E",
        "GIT_AUTHOR_EMAIL": "provider-e2e@example.invalid",
        "GIT_COMMITTER_NAME": "Wuyong Provider E2E",
        "GIT_COMMITTER_EMAIL": "provider-e2e@example.invalid",
        "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
    })
    process = subprocess.run(
        [git, "--git-dir", str(workspace / ".git"), "--work-tree", str(workspace), *args],
        input=input_bytes,
        stdin=None if input_bytes is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=30,
        env=environment,
    )
    if len(process.stdout) > 8192 or len(process.stderr) > 8192:
        raise RuntimeError(f"git fixture command exceeded its output bound: {args[0]}")
    if process.returncode != 0:
        detail = process.stderr.decode("utf-8", errors="replace")[:2048]
        raise RuntimeError(f"git fixture command failed ({args[0]}): {detail}")
    return process.stdout.decode("ascii", errors="strict").strip()


def _create_review_fixture(workspace: Path) -> tuple[str, str]:
    git = shutil.which("git")
    if not git:
        raise RuntimeError("git is required for the code-review-graph E2E fixture")
    git_path = str(Path(git).resolve(strict=True))
    git_dir = workspace / ".git"
    (git_dir / "objects" / "info").mkdir(parents=True)
    (git_dir / "objects" / "pack").mkdir()
    (git_dir / "refs" / "heads").mkdir(parents=True)
    (git_dir / "refs" / "tags").mkdir()
    (git_dir / "HEAD").write_bytes(("0" * 40 + "\n").encode("ascii"))
    (git_dir / "config").write_bytes(
        b"[core]\n\trepositoryformatversion = 0\n\tfilemode = false\n\tbare = false\n\tautocrlf = false\n"
    )
    base_source = b"def execute(value):\n    return value\n"
    head_source = (
        b"def execute(value):\n"
        b"    if value is None:\n"
        b"        return \"\"\n"
        b"    return value.strip()\n"
    )
    base_blob = _git_call(git_path, workspace, ["hash-object", "-w", "--stdin"], input_bytes=base_source)
    base_tree = _git_call(
        git_path,
        workspace,
        ["mktree"],
        input_bytes=f"100644 blob {base_blob}\tservice.py\n".encode("ascii"),
    )
    base_commit = _git_call(git_path, workspace, ["commit-tree", base_tree], input_bytes=b"base\n")
    head_blob = _git_call(git_path, workspace, ["hash-object", "-w", "--stdin"], input_bytes=head_source)
    head_tree = _git_call(
        git_path,
        workspace,
        ["mktree"],
        input_bytes=f"100644 blob {head_blob}\tservice.py\n".encode("ascii"),
    )
    head_commit = _git_call(
        git_path,
        workspace,
        ["commit-tree", head_tree, "-p", base_commit],
        input_bytes=b"head\n",
    )
    (git_dir / "HEAD").write_bytes((head_commit + "\n").encode("ascii"))
    (workspace / "service.py").write_bytes(head_source)
    _git_call(git_path, workspace, ["read-tree", head_commit])
    _git_call(git_path, workspace, ["update-index", "--refresh"])
    if _git_call(git_path, workspace, ["status", "--porcelain", "--untracked-files=all"]):
        raise RuntimeError("code-review-graph E2E fixture is not clean")
    changed = _git_call(git_path, workspace, ["diff", "--name-only", "HEAD~1", "HEAD"])
    if changed.splitlines() != ["service.py"]:
        raise RuntimeError(f"code-review-graph E2E fixture has an unexpected diff: {changed!r}")
    symbolic = subprocess.run(
        [git_path, "-C", str(workspace), "symbolic-ref", "-q", "HEAD"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=10,
    )
    if symbolic.returncode != 1 or symbolic.stdout:
        raise RuntimeError("code-review-graph E2E fixture unexpectedly created a branch")
    return base_commit, head_commit


def _durable_artifact_root() -> Path | None:
    configured = os.environ.get("WUYONG_E2E_ARTIFACT_ROOT")
    if not configured:
        return None
    lexical = Path(os.path.abspath(configured))
    if _is_indirect(lexical) or not lexical.is_dir() or lexical.resolve(strict=True) != lexical:
        raise RuntimeError(f"WUYONG_E2E_ARTIFACT_ROOT is indirect or unavailable: {lexical}")
    return Path(tempfile.mkdtemp(prefix="provider-e2e-", dir=str(lexical)))


def _write_bounded_json(root: Path, filename: str, value: Any) -> dict[str, Any]:
    payload = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if len(payload) > MAX_PERSISTED_JSON_BYTES:
        raise RuntimeError(f"persisted E2E JSON exceeds its bound: {filename}")
    target = root / filename
    target.write_bytes(payload)
    return {"path": str(target), "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


def _copy_bounded_html(root: Path, source: Path) -> dict[str, Any]:
    payload = source.read_bytes()
    if len(payload) <= 256 or len(payload) > MAX_PERSISTED_HTML_BYTES:
        raise RuntimeError("Archify HTML is outside the persisted artifact bound")
    target = root / "archify-web-app.html"
    target.write_bytes(payload)
    return {"path": str(target), "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


def _bounded_tree_summary(root: Path) -> dict[str, Any]:
    files = 0
    total = 0
    for item in root.rglob("*"):
        if _is_indirect(item):
            raise RuntimeError(f"durable E2E artifacts contain an indirect path: {item}")
        if item.is_dir():
            continue
        if not item.is_file():
            raise RuntimeError(f"durable E2E artifacts contain an unsupported object: {item}")
        files += 1
        total += item.stat().st_size
        if files > MAX_DURABLE_FILES or total > MAX_DURABLE_BYTES:
            raise RuntimeError(
                f"durable E2E artifact tree exceeds its bound: files={files}, bytes={total}"
            )
    return {"path": str(root), "files": files, "bytes": total}


def _document_fixture_module() -> Any:
    fixture = ROOT / "external-projects" / "fixtures" / "graphify" / "v1" / "generate_document_pdf.py"
    spec = importlib.util.spec_from_file_location("_wuyong_graphify_document_fixture", fixture)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load deterministic Graphify document fixture generator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _moli_fetch_smoke(install_root: Path, resolver: Any, workspace: Path, artifacts: Path) -> dict[str, Any]:
    """Exercise the installed native browser against an owned loopback JS page."""
    runtime = resolver.resolve_provider(install_root, "moli")
    if runtime.get("resolution") != "managed" or runtime.get("execution_protocol") == "fixture-json-v1":
        raise RuntimeError("Moli smoke requires the real managed browser")
    root = artifacts / "moli-browser"
    root.mkdir()
    for name in ("home", "temp"):
        (root / name).mkdir()
    source = root / "fixture.html"
    source.write_text('<!doctype html><title>Moli smoke</title><p id="result">not-rendered</p>'
                      '<script>document.getElementById("result").textContent=["MOLI","JS","READY"].join("-")</script>', encoding="utf-8")
    source_bytes = source.read_bytes()
    containment = _load(install_root / "wuyong-task-wizard/scripts", "wuyong_process_containment.py", "_moli_smoke_containment")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(source_bytes)))
            self.end_headers()
            self.wfile.write(source_bytes)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    environment = {key: value for key, value in os.environ.items() if key in {"PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "LANG"}}
    environment.update({"HOME": str(root / "home"), "USERPROFILE": str(root / "home"),
                        "TMPDIR": str(root / "temp"), "TEMP": str(root / "temp"), "TMP": str(root / "temp"),
                        "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
    process = None
    output, errors = root / "stdout.md", root / "stderr.txt"
    try:
        with output.open("xb") as stdout, errors.open("xb") as stderr:
            process = containment.spawn_contained([runtime["executable"], "fetch", "--fail", "--dump", "markdown", "--wait", "done",
                                                   f"http://127.0.0.1:{server.server_port}/fixture"],
                                                  cwd=workspace, env=environment, stdout=stdout, stderr=stderr)
            exit_code = process.wait(timeout=45)
            background = process.background_processes_started
            process.terminate_tree()
        if exit_code != 0 or background or output.stat().st_size > MAX_PERSISTED_JSON_BYTES or errors.stat().st_size > MAX_PERSISTED_JSON_BYTES:
            raise RuntimeError("Moli real browser fetch failed or exceeded its bounds")
        rendered = output.read_text(encoding="utf-8")
        if "MOLI-JS-READY" not in rendered or "not-rendered" in rendered:
            raise RuntimeError("Moli did not render the JavaScript fixture")
    finally:
        try:
            if process is not None:
                process.terminate_tree()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
            if thread.is_alive():
                raise RuntimeError("Moli fixture server did not stop")

    def reference(path):
        payload = path.read_bytes()
        return {"path": str(path), "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}

    return {"schema_version": "wuyong-moli-browser-smoke/v1", "provider": "moli", "status": "PASS", "cleanup": "complete",
            "installation_id": runtime["installation_id"], "provider_version": runtime["active_version"],
            "provider_source_revision": runtime["provider_source_revision"], "adapter_version": runtime["adapter_version"],
            "lock_digest": runtime["lock_digest"], "exit_code": exit_code, "background_processes_started": background,
            "javascript_marker": "MOLI-JS-READY", "source": reference(source), "output": reference(output)}


def main() -> int:
    if sys.argv[1:] == ["--selftest"]:
        print(json.dumps(_deterministic_selftest(), ensure_ascii=True, sort_keys=True))
        return 0
    if os.environ.get("WUYONG_EXTERNAL_PROVIDER_E2E") != "1":
        print(json.dumps({"status": "SKIP", "reason": "set WUYONG_EXTERNAL_PROVIDER_E2E=1"}))
        return 0
    if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1":
        raise RuntimeError("real Provider E2E refuses WUYONG_PROVIDER_TEST_MODE")
    if len(sys.argv) != 2:
        raise SystemExit("usage: provider_e2e.py <installed-skill-root>")
    install_root = Path(os.path.abspath(sys.argv[1]))
    installed_hub = _installed_hub(install_root)
    resolver = _load(installed_hub, "provider_resolver.py", "_wuyong_provider_resolver_e2e")
    runner = _load(installed_hub, "provider_runner.py", "_wuyong_provider_runner_e2e")
    installed_bridge = _load(
        installed_hub / "adapters",
        "graphify_document_bridge.py",
        "_wuyong_graphify_document_bridge_e2e",
    )
    installed_search = _load(
        installed_hub.parent / "local-search",
        "xerj_search.py",
        "_wuyong_xerj_search_e2e",
    )
    if Path(resolver.__file__).resolve(strict=True).parent != installed_hub or Path(runner.__file__).resolve(strict=True).parent != installed_hub:
        raise RuntimeError("Provider E2E did not load the installed Provider Hub")
    if Path(installed_bridge.__file__).resolve(strict=True).parent != installed_hub / "adapters":
        raise RuntimeError("Provider E2E did not load the installed Graphify document bridge")
    _replacement_race_check(installed_bridge)
    install_receipt = _installation_receipt(install_root)
    installation_id = str(install_receipt["installation_id"])
    durable_root = _durable_artifact_root()
    provenance_digest = None
    if durable_root is not None and (durable_root.parent / "source-provenance.json").is_file():
        provenance_path = _direct_file(str(durable_root.parent / "source-provenance.json"), durable_root.parent, maximum=8 * 1024 * 1024)
        provenance_digest = hashlib.sha256(provenance_path.read_bytes()).hexdigest()

    results: list[dict[str, Any]] = []
    persisted: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="wuyong-provider-e2e-") as raw:
        temporary = Path(raw).resolve(strict=True) if durable_root is None else durable_root / "fixture-runtime"
        if durable_root is not None:
            temporary.mkdir()
        project = temporary / "project"
        artifacts = temporary / "artifacts"
        project.mkdir()
        artifacts.mkdir()
        (project / "service.py").write_text(
            "from helper import normalize\n\ndef execute(value):\n    return normalize(value)\n",
            encoding="utf-8",
        )
        (project / "helper.py").write_text(
            "def normalize(value):\n    return value.strip().lower()\n",
            encoding="utf-8",
        )
        _document_fixture_module().write_document_project(project)

        moli_fetch = _moli_fetch_smoke(install_root, resolver, project, artifacts)

        xerj_search = installed_search.retrieve(
            install_root, project, "execute normalize", ["service.py", "helper.py"],
            timeout_seconds=60,
        )
        expected_source = hashlib.sha256((project / "service.py").read_bytes()).hexdigest()
        if (
            xerj_search.get("status") != "ok"
            or xerj_search.get("cleanup") != "complete"
            or xerj_search.get("installation_id") != installation_id
            or not any(
                row.get("path") == "service.py"
                and row.get("source_sha256") == expected_source
                and row.get("authority") == "retrieval-candidate"
                for row in xerj_search.get("passages", [])
            )
            or list((project / "codex_artifact").glob("xerj-query-*"))
        ):
            raise RuntimeError(f"XERJ real retrieval or cleanup failed: {xerj_search}")

        graphify = _run(
            runner,
            resolver,
            install_root,
            _request("graphify", "code-extraction", project, artifacts),
            installation_id,
        )
        graphify_bundle = _candidate_bundle(graphify, "graphify")
        graphify_nodes = graphify_bundle.get("candidate_nodes") or []
        graphify_edges = graphify_bundle.get("candidate_edges") or []
        if not graphify_nodes or not graphify_edges:
            raise RuntimeError("Graphify real code extraction produced no nodes or no edges")
        if any(
            candidate.get("wuyong_status") != "candidate"
            or candidate.get("provider_raw_verification_status") == "verified"
            for candidate in [*graphify_nodes, *graphify_edges]
        ):
            raise RuntimeError("Graphify code candidate crossed the Wuyong admission boundary")
        results.append({
            "provider": "graphify",
            "capability": "code-extraction",
            "receipt": _receipt_summary(graphify["receipt"]),
            "candidate_nodes": len(graphify_nodes),
            "candidate_edges": len(graphify_edges),
            "global_side_effects": install_receipt["global_side_effects"],
        })
        graphify_documents = _run(
            runner,
            resolver,
            install_root,
            _request("graphify", "document-extraction", project, artifacts),
            installation_id,
        )
        document_bundle = _candidate_bundle(graphify_documents, "graphify")
        document_receipt = graphify_documents["receipt"]
        document_nodes, document_edges = _validate_document_candidates(
            document_bundle, document_receipt, project
        )
        markdown_nodes = [node for node in document_nodes if str(node.get("source_file") or "").endswith(".md")]
        pdf_nodes = [node for node in document_nodes if str(node.get("source_file") or "").endswith(".pdf")]
        if not markdown_nodes or not pdf_nodes or not document_edges:
            raise RuntimeError("Graphify real document extraction produced an empty Markdown/PDF candidate set")
        if not any("\u91c7\u96c6\u4e1a\u52a1\u89c4\u5219" in str(node.get("label") or "") for node in markdown_nodes):
            raise RuntimeError("Graphify Markdown extraction damaged the Chinese fixture")
        if not any("\u4e1a\u52a1\u89c4\u5219" in str(node.get("text_excerpt") or "") for node in pdf_nodes):
            raise RuntimeError("Graphify PDF extraction damaged the Chinese fixture")
        raw_document_artifact = _artifact_by_kind(document_receipt, "provider-raw-output")
        raw_document = _json_file(raw_document_artifact.get("path") or "", artifacts)
        extraction = raw_document.get("document_extraction")
        if extraction != {
            "files": 3,
            "markdown": 2,
            "pdf": 1,
            "semantic_enrichment": "not-requested",
        }:
            raise RuntimeError("Graphify raw document extraction summary is incomplete or unexpected")
        results.append({
            "provider": "graphify",
            "capability": "document-extraction",
            "receipt": _receipt_summary(document_receipt),
            "markdown_candidates": len(markdown_nodes),
            "pdf_candidates": len(pdf_nodes),
            "source_anchors": True,
            "chinese_text": True,
            "semantic_enrichment": extraction["semantic_enrichment"],
            "global_side_effects": install_receipt["global_side_effects"],
        })

        review_workspace = temporary / "review-project"
        review_workspace.mkdir()
        base_commit, head_commit = _create_review_fixture(review_workspace)
        review_request = _request("code-review-graph", "build", review_workspace, artifacts)
        review_request["revision"] = {"base": "HEAD~1", "head": "HEAD"}
        review = _run(runner, resolver, install_root, review_request, installation_id)
        review_receipt = review["receipt"]
        if review_receipt.get("freshness") != "current" or review_receipt.get("working_tree_state") != "clean":
            raise RuntimeError("code-review-graph build did not bind a clean, current revision")
        state_artifact = _artifact_by_kind(review_receipt, "provider-project-index")
        state_root = Path(os.path.abspath(str(state_artifact.get("path") or "")))
        if (
            _is_indirect(state_root)
            or not state_root.is_dir()
            or state_root.resolve(strict=True) != state_root
            or not _inside(state_root, artifacts.resolve(strict=True))
        ):
            raise RuntimeError("code-review-graph build state escaped the E2E artifact root")
        state_receipt_path = str(state_artifact.get("state_receipt") or "")
        state_receipt = _json_file(state_receipt_path, state_root)
        if (
            state_receipt.get("schema_version") != "wuyong-provider-state/v1"
            or state_receipt.get("provider_id") != "code-review-graph"
            or state_receipt.get("installation_id") != installation_id
            or state_receipt.get("status") != "current"
            or state_receipt.get("workspace_root") != str(review_workspace.resolve(strict=True))
            or (state_receipt.get("input_revision") or {}).get("head") != "HEAD"
        ):
            raise RuntimeError("code-review-graph build state receipt is not bound to the fixture revision")
        graph_database = _direct_file(state_root / "graph.db", state_root, maximum=16 * 1024 * 1024)
        results.append({
            "provider": "code-review-graph",
            "capability": "build",
            "receipt": _receipt_summary(review_receipt),
            "graph_database_bytes": graph_database.stat().st_size,
            "state_status": state_receipt["status"],
            "base_commit": base_commit,
            "head_commit": head_commit,
            "global_side_effects": install_receipt["global_side_effects"],
        })
        delta_request = _request("code-review-graph", "diff-impact", review_workspace, artifacts)
        delta_request["revision"] = {"base": "HEAD~1", "head": "HEAD"}
        delta = _run(runner, resolver, install_root, delta_request, installation_id)
        delta_bundle = _candidate_bundle(delta, "code-review-graph")
        delta_nodes = delta_bundle.get("candidate_nodes") or []
        delta_impacts = delta_bundle.get("candidate_impacts") or []
        delta_test_gaps = delta_bundle.get("candidate_test_gaps") or []
        matching_delta_nodes = [
            node
            for node in delta_nodes
            if str(node.get("name") or "").casefold() == "execute"
            and Path(str(node.get("file_path") or "")).resolve(strict=True) == (review_workspace / "service.py").resolve(strict=True)
        ]
        if not matching_delta_nodes or not delta_impacts or not delta_test_gaps:
            raise RuntimeError("code-review-graph diff omitted the changed execute symbol, impacts, or test-gap candidates")
        if any(candidate.get("wuyong_status") != "candidate" for candidate in [*delta_nodes, *delta_impacts, *delta_test_gaps]):
            raise RuntimeError("code-review-graph diff candidate crossed the Wuyong admission boundary")
        results.append({
            "provider": "code-review-graph",
            "capability": "diff-impact",
            "receipt": _receipt_summary(delta["receipt"]),
            "actual_changed_files": ["service.py"],
            "candidate_nodes": len(delta_nodes),
            "candidate_impacts": len(delta_impacts),
            "candidate_test_gaps": len(delta_test_gaps),
            "matched_symbol": "execute",
            "global_side_effects": install_receipt["global_side_effects"],
        })

        codegraph_project = temporary / "codegraph-project"
        codegraph_project.mkdir()
        (codegraph_project / "service.js").write_bytes(
            b"export function execute(value) { return value.trim().toLowerCase(); }\n"
        )
        codegraph = _run(
            runner,
            resolver,
            install_root,
            _request("codegraph", "index", codegraph_project, artifacts),
            installation_id,
        )
        codegraph_output_artifact = _artifact_by_kind(codegraph["receipt"], "provider-raw-output")
        codegraph_index_output = _json_file(codegraph_output_artifact["path"], Path(codegraph["run_dir"]))
        if (
            codegraph_index_output.get("status") != "success"
            or int(codegraph_index_output.get("filesIndexed") or 0) < 1
            or int(codegraph_index_output.get("nodesCreated") or 0) < 1
        ):
            raise RuntimeError("CodeGraph index did not produce a nonempty structured index")
        # The normal index operation has no fixture query. The independent
        # symbol-search below must find execute with its real file and line.
        results.append({
            "provider": "codegraph",
            "capability": "index",
            "receipt": _receipt_summary(codegraph["receipt"]),
            "files_indexed": codegraph_index_output["filesIndexed"],
            "nodes_created": codegraph_index_output["nodesCreated"],
            "edges_created": codegraph_index_output["edgesCreated"],
            "global_side_effects": install_receipt["global_side_effects"],
        })
        codegraph_state_receipt_path = codegraph_project / ".codegraph-wuyong" / "wuyong-provider-state.json"
        if not codegraph_state_receipt_path.is_file():
            state_entries = sorted(
                str(item.relative_to(codegraph_project))
                for item in (codegraph_project / ".codegraph-wuyong").rglob("*")
            ) if (codegraph_project / ".codegraph-wuyong").is_dir() else []
            raise RuntimeError(
                "CodeGraph index did not retain its Wuyong state receipt: "
                f"entries={state_entries}, receipt={codegraph['receipt']}"
            )
        codegraph_state = _json_file(
            codegraph_state_receipt_path,
            codegraph_project / ".codegraph-wuyong",
        )
        if codegraph_state.get("status") != "current" or codegraph_state.get("installation_id") != installation_id:
            raise RuntimeError("CodeGraph state receipt is not current or not installation-bound")
        query = _request("codegraph", "symbol-search", codegraph_project, artifacts, query="execute")
        query_result = _run(runner, resolver, install_root, query, installation_id)
        query_bundle = _candidate_bundle(query_result, "codegraph")
        symbol_matches = [
            node
            for node in query_bundle.get("candidate_nodes") or []
            if str(node.get("name") or node.get("label") or "").casefold() == "execute"
            and node.get("file_path") == "service.js"
            and isinstance(node.get("start_line"), int)
            and node["start_line"] > 0
            and (codegraph_project / node["file_path"]).resolve(strict=True).is_file()
        ]
        if not symbol_matches:
            raise RuntimeError("CodeGraph symbol-search did not return execute with a real relative file and line")
        if any(node.get("wuyong_status") != "candidate" for node in symbol_matches):
            raise RuntimeError("CodeGraph symbol candidate crossed the Wuyong admission boundary")
        results.append({
            "provider": "codegraph",
            "capability": "symbol-search",
            "receipt": _receipt_summary(query_result["receipt"]),
            "matched_symbol": "execute",
            "relative_file": symbol_matches[0]["file_path"],
            "start_line": symbol_matches[0]["start_line"],
            "global_side_effects": install_receipt["global_side_effects"],
        })

        diagram_source = ROOT / "3rd-project" / "archify" / "archify" / "examples" / "web-app.architecture.json"
        diagram_workspace = temporary / "diagram"
        diagram_workspace.mkdir()
        shutil.copy2(diagram_source, diagram_workspace / "input.json")
        validate = _request(
            "archify", "validate", diagram_workspace, artifacts,
            diagram_type="architecture", input_path="input.json",
        )
        validate_result = _run(runner, resolver, install_root, validate, installation_id)
        validate_bundle = _candidate_bundle(validate_result, "archify")
        validation = validate_bundle.get("validation_receipt") or {}
        validation_checks = validation.get("checks") or []
        composition = validation.get("composition") or {}
        if (
            validation.get("ok") is not True
            or not validation_checks
            or any(check.get("ok") is not True for check in validation_checks)
            or composition.get("status") != "pass"
            or (composition.get("summary") or {}).get("errors") != 0
        ):
            raise RuntimeError("Archify validate did not return a complete passing validation result")
        results.append({
            "provider": "archify",
            "capability": "validate",
            "receipt": _receipt_summary(validate_result["receipt"]),
            "checks_passed": len(validation_checks),
            "composition_status": composition["status"],
            "global_side_effects": install_receipt["global_side_effects"],
        })
        deliver = _request(
            "archify", "deliver", diagram_workspace, artifacts,
            diagram_type="architecture", input_path="input.json", output_path="web-app.html",
        )
        deliver_result = _run(runner, resolver, install_root, deliver, installation_id)
        deliver_bundle = _candidate_bundle(deliver_result, "archify")
        deliver_validation = deliver_bundle.get("validation_receipt") or {}
        if (
            int(deliver_validation.get("checkCount") or 0) < 1
            or deliver_validation.get("checksPassed") != deliver_validation.get("checkCount")
            or deliver_validation.get("compositionStatus") != "pass"
            or deliver_validation.get("errors") != 0
        ):
            raise RuntimeError("Archify deliver did not retain its passing validation result")
        diagram_artifacts = deliver_bundle.get("diagram_artifacts") or []
        diagram_receipt_artifact = _artifact_by_kind(deliver_result["receipt"], "diagram-output")
        if len(diagram_artifacts) != 1 or diagram_artifacts[0].get("path") != diagram_receipt_artifact.get("path"):
            raise RuntimeError("Archify deliver candidate and receipt disagree about the diagram artifact")
        delivered_html = _direct_file(
            str(diagram_receipt_artifact.get("path") or ""),
            artifacts,
            maximum=MAX_PERSISTED_HTML_BYTES,
        )
        html_payload = delivered_html.read_bytes()
        if (
            hashlib.sha256(html_payload).hexdigest() != diagram_receipt_artifact.get("sha256")
            or b"<!DOCTYPE html" not in html_payload[:1024]
            or b"<svg" not in html_payload
        ):
            raise RuntimeError("Archify deliver HTML content or digest is invalid")
        results.append({
            "provider": "archify",
            "capability": "deliver",
            "receipt": _receipt_summary(deliver_result["receipt"]),
            "html_bytes": len(html_payload),
            "html_sha256": diagram_receipt_artifact["sha256"],
            "checks_passed": deliver_validation["checksPassed"],
            "global_side_effects": install_receipt["global_side_effects"],
        })

        if durable_root is not None:
            persisted.append(_write_bounded_json(durable_root, "graphify-code-summary.json", {
                "candidate_nodes": len(graphify_nodes),
                "candidate_edges": len(graphify_edges),
                "run_id": graphify["receipt"]["run_id"],
            }))
            persisted.append(_write_bounded_json(durable_root, "graphify-document-summary.json", {
                "markdown_candidates": len(markdown_nodes),
                "pdf_candidates": len(pdf_nodes),
                "source_references": [node.get("source_reference") for node in [*markdown_nodes, *pdf_nodes][:20]],
                "run_id": document_receipt["run_id"],
            }))
            persisted.append(_write_bounded_json(durable_root, "code-review-graph-delta-summary.json", {
                "base": "HEAD~1",
                "head": "HEAD",
                "base_commit": base_commit,
                "head_commit": head_commit,
                "actual_changed_files": ["service.py"],
                "candidate_nodes": delta_nodes[:20],
                "candidate_impacts": delta_impacts[:20],
                "candidate_test_gaps": delta_test_gaps[:20],
                "run_id": delta["receipt"]["run_id"],
            }))
            persisted.append(_write_bounded_json(durable_root, "codegraph-symbol-summary.json", {
                "index": codegraph_index_output,
                "matches": symbol_matches[:20],
                "run_id": query_result["receipt"]["run_id"],
            }))
            persisted.append(_write_bounded_json(durable_root, "archify-validation-summary.json", {
                "validate": {key: value for key, value in validation.items() if key != "input"},
                "deliver": deliver_validation,
                "run_ids": [validate_result["receipt"]["run_id"], deliver_result["receipt"]["run_id"]],
            }))
            persisted.append(_copy_bounded_html(durable_root, delivered_html))
            persisted.append(_write_bounded_json(durable_root, "xerj-search-summary.json", xerj_search))
            persisted.append(_write_bounded_json(durable_root, "moli-browser-summary.json", moli_fetch))

    summary = {
        "status": "PASS",
        "source_provenance_sha256": provenance_digest,
        "installation_id": installation_id,
        "installed_hub": str(installed_hub),
        "global_side_effects": install_receipt["global_side_effects"],
        "checks": results,
        "xerj_search": xerj_search,
        "xerj_source_root": str(project),
        "moli_fetch": moli_fetch,
        "persisted_artifacts": persisted,
    }
    if durable_root is not None:
        summary["durable_tree"] = _bounded_tree_summary(durable_root)
        summary["raw_provider_artifacts"] = str((durable_root / "fixture-runtime" / "artifacts" / "providers").resolve(strict=True))
        summary_artifact = _write_bounded_json(durable_root, "provider-e2e-summary.json", summary)
        persisted.append(summary_artifact)
        summary["persisted_summary"] = summary_artifact
        _bounded_tree_summary(durable_root)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
