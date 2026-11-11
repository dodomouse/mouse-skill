#!/usr/bin/env python3
"""Seal and verify the explicitly requested real Provider platform acceptance.

This is a consumer of the installer, E2E and independent probe contracts.  It
neither installs Providers nor implements recovery.  Ordinary optional E2E
keeps its SKIP behaviour; this required-result consumer always rejects SKIP.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = ("graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli")
CAPABILITIES = {
    ("graphify", "code-extraction"), ("graphify", "document-extraction"),
    ("code-review-graph", "build"), ("code-review-graph", "diff-impact"),
    ("codegraph", "index"), ("codegraph", "symbol-search"),
    ("archify", "validate"), ("archify", "deliver"),
}
SMOKE_CAPABILITIES = {("codegraph", "index"), ("codegraph", "symbol-search"), ("archify", "validate")}
REQUIRED_REPORTS = (
    "source-provenance.json", "command-results.json", "provider-e2e.json", "provider-real-recovery.json",
    "provider-runtime-first.json", "provider-runtime-second.json",
    "provider-runtime-final.json", "provider-install-receipt.json",
    "provider-installed-identity.json", *[f"installation/provider-{provider}-receipt.json" for provider in PROVIDERS],
    "provider-list.json", "provider-doctor.json",
    *[f"provider-resolve-{provider}.json" for provider in PROVIDERS],
    "provider-same-lock-noop.json", "provider-idempotency.json",
    "global-side-effect-baseline.json", "global-side-effect-comparison.json",
)
MAX_JSON_BYTES = 32 * 1024 * 1024
MAX_ARTIFACT_BYTES = 256 * 1024 * 1024
MAX_ARTIFACT_FILES = 10000
PROVENANCE_SCHEMA = "wuyong-provider-platform-provenance/v1"
MANIFEST_SCHEMA = "wuyong-provider-acceptance-artifacts/v1"
CONSUMER_FILES = {"scripts/provider_acceptance.py", "test/test_provider_acceptance.py"}
RECOVERY_FILES = {"scripts/provider_recovery_e2e.py", "test/test_provider_recovery_e2e.py"}
# These two test fixtures are outside the installed payload and real E2E drivers.
# Their deltas require a separately captured, successful complete formal full run.
FORMAL_TEST_FILES = {"scripts/run_install_scope_selftest.py", "scripts/run_healthcheck_parallel_selftest.py"}
EXCLUDED_SOURCE_ROOTS = {"codex_context", "codex_artifact"}


class AcceptanceError(RuntimeError):
    pass


def require(condition: Any, detail: str) -> None:
    if not condition:
        raise AcceptanceError(detail)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_digest(value: Any) -> str:
    return "sha256:" + digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def _load(name: str, root: Path = ROOT) -> Any:
    spec = importlib.util.spec_from_file_location("_acceptance_" + name, root / "scripts" / (name + ".py"))
    require(spec is not None and spec.loader is not None, f"cannot load {name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _indirect(path: Path) -> bool:
    if path.is_symlink():
        return True
    attributes = getattr(path.lstat(), "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _direct(path: Path, root: Path, *, directory: bool = False, nonempty: bool = True) -> Path:
    path = Path(os.path.abspath(path))
    root = Path(os.path.abspath(root))
    require(path == root or root in path.parents, f"path escapes artifact root: {path}")
    # Check every component, including ancestors of the root (junctions on Windows).
    for parent in [*reversed(path.parents), path]:
        try:
            indirect = _indirect(parent)
        except OSError as exc:
            raise AcceptanceError(f"required artifact path unavailable: {parent}") from exc
        require(not indirect, f"indirect artifact path: {parent}")
    require(path.is_dir() if directory else path.is_file(), f"required {'directory' if directory else 'file'} missing: {path}")
    if not directory:
        size = path.stat().st_size
        require((size > 0 or not nonempty) and size <= MAX_ARTIFACT_BYTES, f"empty or oversized required artifact: {path}")
    return path


def _read_json(path: Path, root: Path) -> dict[str, Any]:
    _direct(path, root)
    require(path.stat().st_size <= MAX_JSON_BYTES, f"JSON exceeds bound: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise AcceptanceError(f"invalid required JSON: {path}") from exc
    require(isinstance(value, dict), f"required JSON is not an object: {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    _direct(path.parent, path.parent, directory=True)
    if path.exists() or path.is_symlink():
        _direct(path, path.parent, nonempty=False)
    encoded = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    require(len(encoded) <= MAX_JSON_BYTES, "acceptance JSON exceeds bound")
    path.write_bytes(encoded)


def _git(repository: Path, *args: str) -> bytes:
    run = subprocess.run(["git", "-C", str(repository), *args], capture_output=True, timeout=30, check=False)
    require(run.returncode == 0, f"Git source identity query failed: {' '.join(args[:2])} (exit {run.returncode})")
    return run.stdout


def _git_object(kind: str, data: bytes) -> str:
    return hashlib.sha1(kind.encode() + b" " + str(len(data)).encode() + b"\0" + data).hexdigest()


def _tree_identity(rows: list[dict[str, Any]]) -> str:
    tree: dict[str, Any] = {}
    for row in rows:
        node = tree
        parts = row["path"].split("/")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = (row["mode"], row["git_oid"])
    def encode(node: dict[str, Any]) -> str:
        items = []
        for name, value in node.items():
            if isinstance(value, dict):
                items.append((name + "/", b"40000 " + os.fsencode(name) + b"\0" + bytes.fromhex(encode(value))))
            else:
                mode, oid = value
                items.append((name, mode.encode() + b" " + os.fsencode(name) + b"\0" + bytes.fromhex(oid)))
        return _git_object("tree", b"".join(payload for _, payload in sorted(items, key=lambda item: os.fsencode(item[0]))))
    return encode(tree)


def source_identity(repository: Path) -> dict[str, Any]:
    """Hash actual tracked + nonignored untracked bytes, without touching the index.

    The worktree Git tree includes candidate source files before commit.  HEAD's
    tree is recorded separately and is never substituted for worktree contents.
    Runtime evidence directories are not product source and are excluded.
    """
    repository = repository.resolve(strict=True)
    entries: dict[str, str] = {}
    for raw in _git(repository, "ls-files", "--stage", "-z").split(b"\0"):
        if not raw:
            continue
        metadata, name = raw.split(b"\t", 1)
        mode, oid, stage = metadata.decode().split()
        require(stage == "0" and mode != "160000", "unmerged index or unsupported submodule in source identity")
        entries[os.fsdecode(name)] = mode
    for raw in _git(repository, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0"):
        if raw:
            entries.setdefault(os.fsdecode(raw), "")
    rows = []
    total = 0
    for name, index_mode in sorted(entries.items()):
        if name.split("/", 1)[0] in EXCLUDED_SOURCE_ROOTS:
            continue
        path = repository / name
        if not os.path.lexists(path):
            continue
        # Read links as Git blobs; never follow a source symlink outside the repo.
        if path.is_symlink():
            payload, mode = os.fsencode(os.readlink(path)), "120000"
        else:
            require(path.is_file(), f"source is not a file: {name}")
            payload = path.read_bytes()
            # Windows cannot faithfully expose executable bits; the Git index is
            # the installed source contract for tracked files on that platform.
            mode = index_mode if os.name == "nt" and index_mode else ("100755" if path.stat().st_mode & 0o111 else "100644")
        total += len(payload)
        require(len(rows) < 100000 and total <= 2 * 1024**3, "source identity exceeds bound")
        rows.append({"path": name, "mode": mode, "bytes": len(payload), "sha256": digest(payload), "git_oid": _git_object("blob", payload)})
    head_rows = []
    for raw in _git(repository, "ls-tree", "-r", "-z", "HEAD").split(b"\0"):
        if not raw:
            continue
        metadata, name = raw.split(b"\t", 1)
        mode, kind, oid = metadata.decode().split()
        name = os.fsdecode(name)
        if name.split("/", 1)[0] not in EXCLUDED_SOURCE_ROOTS:
            require(kind == "blob", "unsupported non-blob in HEAD source projection")
            head_rows.append({"path": name, "mode": mode, "git_oid": oid})
    projection_tree = _tree_identity(rows)
    return {
        "head_sha": _git(repository, "rev-parse", "HEAD").decode().strip(),
        "head_tree": _git(repository, "rev-parse", "HEAD^{tree}").decode().strip(),
        "head_source_projection_tree": _tree_identity(head_rows),
        "source_projection_tree": projection_tree, "excluded_source_roots": sorted(EXCLUDED_SOURCE_ROOTS),
        "worktree_tree": projection_tree, "worktree_tree_scope": "source-projection",
        "content_sha256": canonical_digest(rows),
        "file_count": len(rows), "files": rows,
    }


def host_identity() -> dict[str, Any]:
    node = shutil.which("node")
    require(node, "Node is required for real Provider acceptance provenance")
    version = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=15, check=False)
    require(version.returncode == 0 and re.fullmatch(r"v\d+\.\d+\.\d+", version.stdout.strip()), "cannot record Node version")
    return {"os": platform.system(), "release": platform.release(), "version": platform.version(),
            "arch": platform.machine(), "python": platform.python_version(), "python_executable": str(Path(sys.executable).resolve()),
            "node": version.stdout.strip(), "node_executable": str(Path(node).resolve()), "host": platform.node()}


def _ci_identity() -> dict[str, str] | None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return None
    keys = {"head_sha": "GITHUB_SHA", "run_id": "GITHUB_RUN_ID", "run_attempt": "GITHUB_RUN_ATTEMPT", "job": "GITHUB_JOB", "repository": "GITHUB_REPOSITORY", "job_name": "WUYONG_E2E_JOB_NAME"}
    result = {key: os.environ.get(variable, "") for key, variable in keys.items()}
    require(all(result.values()), "CI provenance variables are incomplete")
    require(re.fullmatch(r"[0-9a-f]{40}", result["head_sha"]) and result["run_id"].isdigit() and result["run_attempt"].isdigit(), "invalid actual CI identity")
    return result


def capture(repository: Path, root: Path) -> dict[str, Any]:
    e2e = _load("provider_e2e", repository)
    rows = e2e._public_skill_rows(repository)
    source = source_identity(repository)
    ci = _ci_identity()
    require(ci is None or ci["head_sha"] == source["head_sha"], "CI SHA differs from checkout HEAD")
    return {"schema_version": PROVENANCE_SCHEMA, "captured_at": datetime.now(timezone.utc).isoformat(),
            "artifact_root": str(root.resolve(strict=True)), "source": source, "host": host_identity(), "ci": ci,
            "provider_lock_digest": canonical_digest(json.loads((repository / "external-projects/provider-lock.json").read_text())),
            "public_skills": list(rows),
            "public_skill_payloads": {row["name"]: e2e._skill_payload_identity(repository / row["path"]) for row in rows}}


def _file_reference(path: Path, root: Path) -> dict[str, Any]:
    _direct(path, root, nonempty=False)
    payload = path.read_bytes()
    return {"path": path.relative_to(root).as_posix(), "bytes": len(payload), "sha256": digest(payload)}


def seal(repository: Path, root: Path, install_root: Path) -> dict[str, Any]:
    """Copy bounded final installation evidence, then bind every retained file."""
    e2e = _load("provider_e2e", repository)
    receipt = e2e._installation_receipt(install_root)
    managed = install_root / ".wuyong-third-party"
    for source, destination in (("provider-runtime.json", "provider-runtime-final.json"), ("provider-install-receipt.json", "provider-install-receipt.json")):
        payload = _read_json(managed / source, managed)
        _write_json(root / destination, payload)
    identity = {"status": "PASS", "installation_id": receipt["installation_id"], "installed_root": str(install_root.resolve(strict=True)),
                "skills": {row["name"]: e2e._skill_payload_identity(install_root / row["name"]) for row in receipt["skills"]}}
    _write_json(root / "provider-installed-identity.json", identity)
    installation = root / "installation"
    installation.mkdir(exist_ok=True)
    _direct(installation, root, directory=True)
    runtime = _read_json(managed / "provider-runtime.json", managed)
    providers = _exact_rows(runtime.get("providers"), "id", PROVIDERS, "final runtime")
    for provider, row in providers.items():
        payload = _read_json(Path(row["install_receipt"]), managed)
        _write_json(installation / f"provider-{provider}-receipt.json", payload)
    # Capture bounded transaction diagnostics without traversing Provider envs or
    # caches.  Diagnostic presence never substitutes for required PASS reports.
    diagnostics = [*managed.glob("provider-install-failure-*.json"), managed / "provider-rollback-receipt.json",
                   managed / "previous-install" / "snapshot.json"]
    require(len(diagnostics) <= 100, "too many transaction diagnostics to retain")
    for path in diagnostics:
        if path.exists():
            payload = _read_json(path, managed)
            _write_json(installation / ("previous-install-snapshot.json" if path.name == "snapshot.json" else path.name), payload)
    files = []
    total = 0
    for path in sorted(root.rglob("*")):
        _direct(path, root, directory=path.is_dir(), nonempty=False)
        if path.is_dir() or path.name in {"provider-artifact-manifest.json", "provider-acceptance.json"}:
            continue
        entry = _file_reference(path, root)
        total += entry["bytes"]
        require(len(files) < MAX_ARTIFACT_FILES and total <= MAX_ARTIFACT_BYTES, "acceptance artifact tree exceeds bound")
        files.append(entry)
    return {"schema_version": MANIFEST_SCHEMA, "status": "sealed", "installation_id": receipt["installation_id"], "files": files, "total_bytes": total}


class Evidence:
    def __init__(self, root: Path, provenance: dict[str, Any]):
        self.root = root
        self.original = PurePosixPath(str(provenance["artifact_root"]).replace("\\", "/"))
        self.files: dict[str, dict[str, Any]] = {}

    def path(self, raw: Any) -> Path:
        require(isinstance(raw, str) and raw, "empty artifact reference")
        path = PurePosixPath(raw.replace("\\", "/"))
        require(".." not in path.parts, f"artifact reference contains traversal: {raw}")
        is_absolute = path.is_absolute() or bool(re.match(r"^[A-Za-z]:/", str(path)))
        if is_absolute:
            try:
                path = path.relative_to(self.original)
            except ValueError as exc:
                raise AcceptanceError(f"artifact reference escapes original root: {raw}") from exc
        require(path.parts and ":" not in path.parts[0], f"invalid artifact reference: {raw}")
        result = self.root.joinpath(*path.parts)
        _direct(result, self.root)
        return result

    def ref(self, row: Any) -> Path:
        require(isinstance(row, dict) and row.get("path") and re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256", ""))), "artifact reference lacks path or digest")
        path = self.path(row["path"])
        payload = path.read_bytes()
        require(digest(payload) == row["sha256"], f"artifact digest mismatch: {row['path']}")
        if "bytes" in row:
            require(row["bytes"] == len(payload), f"artifact size mismatch: {row['path']}")
        return path

    def json(self, name: str | dict[str, Any]) -> dict[str, Any]:
        path = self.ref(name) if isinstance(name, dict) else self.path(name)
        return _read_json(path, self.root)

    def check_references(self, value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                self.check_references(item)
        elif isinstance(value, dict):
            if "path" in value and "sha256" in value:
                self.ref(value)
            for item in value.values():
                self.check_references(item)


def _exact_rows(rows: Any, key: str, ids: Any, label: str) -> dict[str, Any]:
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), f"missing {label} rows")
    result = {row.get(key): row for row in rows}
    require(len(result) == len(rows) and set(result) == set(ids), f"incomplete or duplicate {label}")
    return result


def _provider_identity(row: dict[str, Any], locked: dict[str, Any]) -> None:
    for observed, expected in (("active_version", "version"), ("provider_source_revision", "git_commit"), ("adapter_version", "adapter_version")):
        require(row.get(observed) == locked[expected], f"Provider {locked['id']} identity mismatch: {observed}")
    require(row.get("execution_protocol") != "fixture-json-v1", "fixture Provider cannot satisfy real acceptance")


def _receipt(row: dict[str, Any], provider: str, capability: str, installation_id: str, lock: dict[str, Any], lock_digest: str) -> None:
    expected = {"schema_version": "wuyong-provider-receipt/v1", "provider_id": provider, "capability": capability,
                "installation_id": installation_id, "provider_version": lock[provider]["version"],
                "provider_source_revision": lock[provider]["git_commit"], "adapter_version": lock[provider]["adapter_version"],
                "lock_digest": lock_digest, "status": "success", "exit_code": 0, "truncated": False,
                "background_processes_started": False, "network_policy": "offline"}
    require(all(row.get(key) == value for key, value in expected.items()), f"unsuccessful or mismatched {provider}/{capability} receipt")
    require(str(row.get("run_id", "")).startswith("provider-run:"), "Provider receipt lacks run identity")


def _cli(listing: dict[str, Any] | None, doctor: dict[str, Any], resolutions: dict[str, Any], lock: dict[str, Any], installation_id: str, lock_digest: str, evidence: Evidence) -> None:
    if listing is not None:
        require(listing.get("status") == "pass" and listing.get("installation_id") == installation_id, "installed list failed or has stale installation ID")
        _exact_rows(listing.get("providers"), "id", PROVIDERS, "installed list")
    require(doctor.get("status") == "pass", "installed doctor did not pass")
    evidence.check_references(doctor)
    checks = _exact_rows(doctor.get("checks"), "provider_id", PROVIDERS, "installed doctor")
    require(set(resolutions) == set(PROVIDERS), "missing Provider resolution")
    for provider in PROVIDERS:
        check = checks[provider]
        require(check.get("status") == "pass" and check.get("resolution") == "managed", f"doctor did not run managed {provider}")
        _receipt(check.get("receipt", {}), provider, "handshake", installation_id, lock, lock_digest)
        health = check.get("health", {})
        health_keys = {"bounded_complete_output", "handshake_identity_matches", "handshake_success", "identity_checked",
                       "network_observation_honest", "no_background_process", "runtime_resolved"}
        require(health.get("schema_version") == "wuyong-provider-health/v1" and health.get("provider_id") == provider
                and health.get("provider_version") == lock[provider]["version"] and health.get("status") == "healthy"
                and isinstance(health.get("checks"), dict) and set(health["checks"]) == health_keys
                and all(value is True for value in health["checks"].values()), f"doctor health checks incomplete: {provider}")
        artifacts = check["receipt"].get("artifacts")
        require(isinstance(artifacts, list) and all(isinstance(row, dict) for row in artifacts), f"doctor artifact list missing: {provider}")
        if provider == "graphify":
            require(len(artifacts) == 2 and {row.get("kind") for row in artifacts} == {"provider-raw-output", "provider-candidate-bundle"},
                    "Graphify doctor required raw/candidate artifacts missing")
        for artifact in artifacts:
            require(isinstance(artifact.get("kind"), str) and artifact["kind"], "doctor artifact kind missing")
            evidence.ref(artifact)
        # Doctor has a persistent artifact-root option. Its original receipt
        # remains the evidence; historical deleted/outside temporary refs fail.
        resolved = resolutions[provider]
        require(resolved.get("status") == "pass", f"resolve did not pass: {provider}")
        runtime = resolved.get("provider", {})
        require(runtime.get("id") == provider and runtime.get("resolution") == "managed" and runtime.get("installation_id") == installation_id, f"resolve identity is invalid: {provider}")
        _provider_identity(runtime, lock[provider])
        require(runtime.get("lock_digest", lock_digest) == lock_digest, "resolved Provider Lock mismatch")
        for key in ("executable_sha256",):
            require(re.fullmatch(r"[0-9a-f]{64}", str(runtime.get(key, ""))), f"resolve lacks executable identity: {provider}")


def _capabilities(report: dict[str, Any], lock: dict[str, Any], lock_digest: str, *, smoke: bool = False) -> dict[tuple[str, str], Any]:
    require(report.get("status") == "PASS" and report.get("installation_id"), "real E2E result must be PASS with installation ID")
    checks = report.get("checks")
    require(isinstance(checks, list) and checks and all(isinstance(row, dict) for row in checks), "empty or malformed real E2E checks")
    mapped = {(row.get("provider"), row.get("capability")): row for row in checks}
    required = SMOKE_CAPABILITIES if smoke else CAPABILITIES
    require(len(mapped) == len(checks) and set(mapped) == required, "missing, duplicate or unexpected required Provider capabilities")
    for (provider, capability), row in mapped.items():
        if smoke:
            require(row.get("status") == "PASS", f"recovery capability incomplete: {provider}/{capability}")
        _receipt(row.get("receipt", {}), provider, capability, report["installation_id"], lock, lock_digest)
    if smoke:
        query, archify = mapped[("codegraph", "symbol-search")], mapped[("archify", "validate")]
        require(query.get("matched_symbol") == "execute" and query.get("relative_file") and query.get("start_line", 0) > 0,
                "recovery CodeGraph source-located query missing")
        require(archify.get("checks_passed", 0) > 0 and archify.get("composition_status") == "pass", "recovery Archify validation missing")
    return mapped


def _xerj_search(report: dict[str, Any], evidence: Evidence, lock: dict[str, Any], lock_digest: str) -> None:
    """Verify the separate retrieval contract against retained source bytes."""
    result = report.get("xerj_search")
    require(isinstance(result, dict), "XERJ local search result missing")
    expected = {"schema_version": "wuyong-local-search/v1", "provider": "xerj", "status": "ok",
                "cleanup": "complete", "installation_id": report.get("installation_id"),
                "provider_version": lock["xerj"]["version"], "provider_source_revision": lock["xerj"]["git_commit"],
                "adapter_version": lock["xerj"]["adapter_version"], "lock_digest": lock_digest}
    require(all(result.get(key) == value for key, value in expected.items()), "XERJ identity, query or cleanup incomplete")
    persisted = report.get("persisted_artifacts", [])
    require(isinstance(persisted, list), "XERJ persisted artifact list missing")
    summaries = [row for row in persisted if isinstance(row, dict)
                 and str(row.get("path", "")).replace("\\", "/").endswith("/xerj-search-summary.json")]
    require(len(summaries) == 1 and evidence.json(summaries[0]) == result,
            "XERJ persisted summary missing, duplicated or different from result")
    raw_root = report.get("xerj_source_root")
    require(isinstance(raw_root, str) and raw_root, "XERJ source root missing")
    source_root = PurePosixPath(raw_root.replace("\\", "/"))
    passages = result.get("passages")
    require(isinstance(passages, list) and passages, "XERJ real query returned no passages")
    for row in passages:
        require(isinstance(row, dict), "XERJ passage malformed")
        path = row.get("path")
        require(isinstance(path, str) and path and not PurePosixPath(path.replace("\\", "/")).is_absolute()
                and ".." not in PurePosixPath(path.replace("\\", "/")).parts
                and not re.match(r"^[A-Za-z]:", path), "XERJ passage path escapes source root")
        source = evidence.path(str(source_root / path.replace("\\", "/")))
        require(_hex_digest(row.get("source_sha256")) and row["source_sha256"] == digest(source.read_bytes()),
                "XERJ passage source digest differs from retained source")
        require(isinstance(row.get("text"), str) and row["text"].strip()
                and row.get("freshness") == "current-at-query" and row.get("authority") == "retrieval-candidate",
                "XERJ passage lacks candidate boundary or source text")


def _moli_browser(report: dict[str, Any], evidence: Evidence, lock: dict[str, Any], lock_digest: str) -> None:
    """Require actual rendered output, retained bytes and managed identity."""
    result = report.get("moli_fetch")
    require(isinstance(result, dict), "Moli browser fetch result missing")
    expected = {"schema_version": "wuyong-moli-browser-smoke/v1", "provider": "moli", "status": "PASS",
                "cleanup": "complete", "installation_id": report.get("installation_id"),
                "provider_version": lock["moli"]["version"], "provider_source_revision": lock["moli"]["git_commit"],
                "adapter_version": lock["moli"]["adapter_version"], "lock_digest": lock_digest,
                "exit_code": 0, "background_processes_started": False, "javascript_marker": "MOLI-JS-READY"}
    require(all(result.get(key) == value for key, value in expected.items()), "Moli identity, browser execution or cleanup incomplete")
    persisted = report.get("persisted_artifacts", [])
    summaries = [row for row in persisted if isinstance(row, dict)
                 and str(row.get("path", "")).replace("\\", "/").endswith("/moli-browser-summary.json")]
    require(len(summaries) == 1 and evidence.json(summaries[0]) == result, "Moli persisted summary missing or mismatched")
    source, output = evidence.ref(result.get("source")), evidence.ref(result.get("output"))
    source_bytes, output_bytes = source.read_bytes(), output.read_bytes()
    require(b"MOLI-JS-READY" not in source_bytes and b"not-rendered" in source_bytes
            and b"<script>" in source_bytes, "Moli fixture does not require JavaScript rendering")
    require(b"MOLI-JS-READY" in output_bytes and b"not-rendered" not in output_bytes,
            "Moli retained output lacks the rendered JavaScript result")


def _real_e2e(report: dict[str, Any], evidence: Evidence, lock: dict[str, Any], lock_digest: str, provenance_hash: str) -> None:
    checks = _capabilities(report, lock, lock_digest)
    _xerj_search(report, evidence, lock, lock_digest)
    _moli_browser(report, evidence, lock, lock_digest)
    require(report.get("source_provenance_sha256") == provenance_hash, "E2E is not bound to the captured source")
    documents = checks[("graphify", "document-extraction")]
    require(documents.get("source_anchors") is True and documents.get("chinese_text") is True and documents.get("markdown_candidates", 0) > 0 and documents.get("pdf_candidates", 0) > 0 and documents.get("semantic_enrichment") == "not-requested", "Graphify Markdown/PDF or Chinese/location assertions missing")
    require(checks[("graphify", "code-extraction")].get("candidate_nodes", 0) > 0 and checks[("graphify", "code-extraction")].get("candidate_edges", 0) > 0, "empty Graphify code candidates")
    require(checks[("codegraph", "symbol-search")].get("matched_symbol") == "execute" and checks[("codegraph", "symbol-search")].get("start_line", 0) > 0, "real CodeGraph symbol query missing")
    require(checks[("archify", "validate")].get("checks_passed", 0) > 0 and checks[("archify", "validate")].get("composition_status") == "pass" and checks[("archify", "deliver")].get("checks_passed", 0) > 0, "Archify validation/delivery incomplete")
    persisted = report.get("persisted_artifacts")
    require(isinstance(persisted, list) and len(persisted) >= 6, "required E2E durable artifacts missing")
    evidence.check_references(persisted)
    evidence.ref(report.get("persisted_summary"))
    # Re-read actual raw receipts and candidate bundles, rather than trusting a
    # summary boolean that claims candidate admission was checked.
    expected_runs = {row["receipt"]["run_id"]: key for key, row in checks.items()}
    raw_root = report.get("raw_provider_artifacts")
    require(isinstance(raw_root, str), "raw Provider artifacts were not retained")
    normalized = PurePosixPath(raw_root.replace("\\", "/"))
    try:
        relative = normalized.relative_to(evidence.original)
    except ValueError as exc:
        raise AcceptanceError("raw Provider artifact directory escapes root") from exc
    raw_path = evidence.root.joinpath(*relative.parts)
    _direct(raw_path, evidence.root, directory=True)
    found = {}
    for path in raw_path.rglob("provider-receipt.json"):
        receipt = _read_json(path, evidence.root)
        if receipt.get("run_id") not in expected_runs:
            continue
        require(receipt["run_id"] not in found, "duplicate raw Provider receipt")
        provider, capability = expected_runs[receipt["run_id"]]
        _receipt(receipt, provider, capability, report["installation_id"], lock, lock_digest)
        evidence.check_references(receipt.get("artifacts", []))
        for artifact in receipt.get("artifacts", []):
            if artifact.get("kind") == "provider-project-index":
                raw_state = PurePosixPath(str(artifact.get("path", "")).replace("\\", "/"))
                try:
                    state_relative = raw_state.relative_to(evidence.original)
                except ValueError as exc:
                    raise AcceptanceError("Provider project state escaped artifact root") from exc
                _direct(evidence.root.joinpath(*state_relative.parts), evidence.root, directory=True)
                state = evidence.json(artifact.get("state_receipt"))
                require(state.get("status") == "current" and state.get("provider_id") == provider and state.get("installation_id") == report["installation_id"], "Provider project state receipt missing or stale")
        if (provider, capability) == ("code-review-graph", "build"):
            indexes = [row for row in receipt.get("artifacts", []) if row.get("kind") == "provider-project-index"]
            require(len(indexes) == 1, "code-review-graph build project index missing")
            database = evidence.path(str(PurePosixPath(indexes[0]["path"].replace("\\", "/")) / "graph.db"))
            require(database.stat().st_size > 0 and checks[(provider, capability)].get("graph_database_bytes") == database.stat().st_size
                    and checks[(provider, capability)].get("state_status") == "current", "code-review-graph build database evidence incomplete")
            found[receipt["run_id"]] = receipt
            continue
        bundles = [row for row in receipt.get("artifacts", []) if row.get("kind") == "provider-candidate-bundle"]
        require(len(bundles) == 1, f"raw candidate bundle missing: {provider}/{capability}")
        bundle = evidence.json(bundles[0])
        require(bundle.get("provider_receipt_id") == receipt["run_id"] and bundle.get("provider_id") == provider, "candidate bundle identity mismatch")
        candidates = [row for key in ("candidate_nodes", "candidate_edges", "candidate_impacts", "candidate_test_gaps") for row in bundle.get(key, [])]
        require(all(row.get("wuyong_status") == "candidate" and row.get("provider_raw_verification_status") != "verified" for row in candidates), "candidate admission boundary bypassed")
        if (provider, capability) == ("code-review-graph", "diff-impact"):
            nodes, impacts, gaps = (bundle.get(key) for key in ("candidate_nodes", "candidate_impacts", "candidate_test_gaps"))
            require(isinstance(nodes, list) and nodes and isinstance(impacts, list) and impacts and isinstance(gaps, list) and gaps,
                    "raw code-review-graph diff candidates/impacts/test gaps are incomplete")
            require(receipt.get("input_revision") == {"base": "HEAD~1", "head": "HEAD"}, "raw code-review-graph diff revision boundary missing")
            require(any(str(node.get("name", "")).casefold() == "execute" and evidence.path(node.get("file_path")).name == "service.py" for node in nodes),
                    "raw code-review-graph diff changed execute source symbol missing")
            summary = checks[(provider, capability)]
            require(summary.get("actual_changed_files") == ["service.py"] and summary.get("matched_symbol") == "execute"
                    and [summary.get(key) for key in ("candidate_nodes", "candidate_impacts", "candidate_test_gaps")] == [len(nodes), len(impacts), len(gaps)],
                    "code-review-graph diff summary differs from actual candidates")
        if (provider, capability) == ("graphify", "document-extraction"):
            nodes = bundle.get("candidate_nodes", [])
            md = [row for row in nodes if str(row.get("source_file", "")).endswith(".md")]
            pdf = [row for row in nodes if str(row.get("source_file", "")).endswith(".pdf")]
            require(md and pdf and any("采集业务规则" in str(row.get("label", "")) for row in md) and any("业务规则" in str(row.get("text_excerpt", "")) for row in pdf), "raw Graphify Chinese Markdown/PDF candidates missing")
            observations = {row.get("id"): row for row in bundle.get("evidence_observations", []) if row.get("kind") == "provider-source-document"}
            require(len(observations) == 3, "Graphify source observations incomplete")
            for candidate in candidates:
                require(candidate.get("provider_extraction_status") == "extracted", "Graphify extraction boundary missing")
                source = evidence.path(candidate.get("source_file"))
                reference = candidate.get("source_reference", {})
                require(reference.get("workspace_relative_path") == source.name and re.fullmatch(r"P[1-9][0-9]*" if source.suffix == ".pdf" else r"L[1-9][0-9]*", str(reference.get("locator", ""))), "Graphify source locator invalid")
                matching = [observations[key] for key in candidate.get("evidence_ids", []) if key in observations]
                require(len(matching) == 1 and matching[0].get("provider_receipt_id") == receipt["run_id"] and matching[0].get("content_sha256") == digest(source.read_bytes()) and evidence.path(matching[0].get("source_path")) == source, "Graphify source digest/evidence binding invalid")
        found[receipt["run_id"]] = receipt
    require(set(found) == set(expected_runs), "not all eight raw capability receipts were retained")


def _hex_digest(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _recovery_identity(value: dict[str, Any], lock: dict[str, Any], lock_digest: str,
                       skills: dict[str, Any], installation_id: str) -> None:
    require(value.get("installation_id") == installation_id and value.get("lock_digest") == lock_digest,
            "recovery identity lacks its installation or canonical Lock")
    providers = _exact_rows(value.get("providers"), "id", PROVIDERS, "recovery identity Providers")
    for provider, row in providers.items():
        _provider_identity(row, lock[provider])
        require(_hex_digest(row.get("executable_sha256")) and
                (row.get("interpreter_sha256") == "" if provider in {"xerj", "moli"} else _hex_digest(row.get("interpreter_sha256"))),
                f"recovery identity lacks actual Provider file digests: {provider}")
        if provider == "codegraph":
            for key in ("library_entry_sha256", "library_interpreter_sha256", "platform_package_manifest_sha256",
                        "platform_launcher_sha256", "platform_cli_entry_sha256", "platform_kernel_sha256"):
                require(_hex_digest(row.get(key)), f"recovery CodeGraph identity missing: {key}")
    observed_skills = value.get("skills")
    require(isinstance(observed_skills, dict) and set(observed_skills) == set(skills), "recovery identity public Skill set incomplete")
    def file_identity(raw: Any) -> bool:
        return isinstance(raw, list) and len(raw) == 2 and all(type(number) is int and number >= 0 for number in raw) and raw[1] > 0
    for name, row in observed_skills.items():
        require(isinstance(row, dict) and row.get("payload") == skills[name] and file_identity(row.get("root_identity"))
                and type(row.get("root_mode")) is int and 0 <= row["root_mode"] <= 0o7777
                and _hex_digest(row.get("marker_sha256")), f"recovery identity Skill payload/file identity incomplete: {name}")
    metadata = value.get("metadata")
    require(isinstance(metadata, dict) and set(metadata) == {"provider-runtime.json", "provider-install-receipt.json"},
            "recovery identity metadata set incomplete")
    for name, row in metadata.items():
        require(isinstance(row, dict) and _hex_digest(row.get("sha256")) and file_identity(row.get("identity"))
                and type(row.get("mode")) is int and 0 <= row["mode"] <= 0o7777,
                f"recovery identity metadata file identity incomplete: {name}")


def _smoke_artifacts(report: dict[str, Any], evidence: Evidence, lock: dict[str, Any], lock_digest: str) -> None:
    evidence.check_references(report)
    expected = {row["receipt"]["run_id"]: row for row in report["checks"]}
    # Recovery's existing summary deliberately removes ephemeral paths. Locate
    # retained raw outputs by receipt identity; no new producer format is needed.
    found = {}
    for relative in evidence.files:
        if not relative.endswith("/provider-receipt.json"):
            continue
        receipt = evidence.json(relative)
        run_id = receipt.get("run_id")
        if run_id not in expected:
            continue
        require(run_id not in found, "duplicate recovery raw receipt identity")
        row = expected[run_id]
        provider, capability = row["provider"], row["capability"]
        _receipt(receipt, provider, capability, report["installation_id"], lock, lock_digest)
        evidence.check_references(receipt.get("artifacts", []))
        summarized = [{key: item[key] for key in ("kind", "sha256", "canonical") if key in item}
                      for item in receipt.get("artifacts", [])]
        claimed = [{key: item[key] for key in ("kind", "sha256", "canonical") if key in item}
                   for item in row["receipt"].get("artifacts", [])]
        require(summarized == claimed, "recovery summary artifacts differ from actual receipt")
        candidates = [item for item in receipt.get("artifacts", []) if item.get("kind") == "provider-candidate-bundle"]
        require(len(candidates) == 1, "recovery raw candidate bundle missing")
        bundle = evidence.json(candidates[0])
        require(bundle.get("provider_receipt_id") == run_id and bundle.get("provider_id") == provider,
                "recovery candidate bundle identity mismatch")
        if capability == "index":
            raw = [item for item in receipt.get("artifacts", []) if item.get("kind") == "provider-raw-output"]
            require(len(raw) == 1, "recovery raw index result missing")
            indexed = evidence.json(raw[0])
            require(indexed.get("status") == "success" and indexed.get("filesIndexed", 0) > 0 and indexed.get("nodesCreated", 0) > 0,
                    "recovery raw index did not create files/nodes")
        elif capability == "symbol-search":
            matches = [node for node in bundle.get("candidate_nodes", []) if str(node.get("name") or node.get("label") or "").casefold() == "execute"
                       and node.get("file_path") == "service.js" and type(node.get("start_line")) is int and node["start_line"] > 0
                       and node.get("wuyong_status") == "candidate"]
            require(matches, "recovery raw source-located CodeGraph symbol candidates missing")
        elif capability == "validate":
            validation = bundle.get("validation_receipt", {})
            require(validation.get("ok") is True and validation.get("checks") and all(item.get("ok") is True for item in validation["checks"])
                    and validation.get("composition", {}).get("status") == "pass"
                    and validation.get("composition", {}).get("summary", {}).get("errors") == 0, "recovery raw Archify validation incomplete")
        found[run_id] = receipt
    require(set(found) == set(expected), "required recovery raw capability artifacts missing")


def _snapshot_contract(snapshot: dict[str, Any], probe: Any, host: dict[str, Any]) -> None:
    expected_keys = {"schema_version", "repository", "home", "process_path_sha256", "persistent_path", "python", "npm",
                     "configuration_roots", "configuration_files", "git_hooks", "effective_git_hooks", "powershell_profiles", "provider_named_processes"}
    require(set(snapshot) == expected_keys and snapshot.get("schema_version") == probe.SCHEMA_VERSION,
            "independent side-effect snapshot field set is incomplete")
    require(all(isinstance(snapshot.get(key), str) and snapshot[key] for key in ("repository", "home"))
            and _hex_digest(snapshot.get("process_path_sha256")), "independent host/path identity incomplete")
    python = snapshot.get("python")
    require(isinstance(python, dict) and set(python) == {"executable", "base_prefix", "user_base", "user_site", "packages"}
            and all(isinstance(python.get(key), str) and python[key] for key in ("executable", "base_prefix", "user_base", "user_site")),
            "independent Python collector is incomplete")
    npm = snapshot.get("npm")
    require(isinstance(npm, dict) and npm.get("status") == "available" and all(isinstance(npm.get(key), str) and npm[key] for key in ("executable", "root")),
            "independent npm collector is unavailable/incomplete")
    for label, packages in (("Python", python.get("packages")), ("npm", npm.get("packages"))):
        require(isinstance(packages, list) and all(isinstance(row, dict) and set(row) == {"name", "version"}
                and isinstance(row["name"], str) and row["name"] and isinstance(row["version"], str) and row["version"] for row in packages),
                f"independent {label} package collector is malformed")
    roots = snapshot.get("configuration_roots")
    require(isinstance(roots, dict) and set(roots) == {"home", "appdata", "localappdata"} and roots["home"] == snapshot["home"]
            and all(isinstance(value, str) and value for value in roots.values()), "independent configuration roots missing")
    expected_configuration = {*("home:" + value for value in probe.HOME_CONFIGURATION_PATHS),
                              *("appdata:" + value for value in probe.ROAMING_CONFIGURATION_PATHS),
                              *("localappdata:" + value for value in probe.LOCAL_CONFIGURATION_PATHS)}
    configuration = snapshot.get("configuration_files")
    require(isinstance(configuration, dict) and set(configuration) == expected_configuration,
            "independent configuration file coverage incomplete")
    def hash_record(row: Any) -> bool:
        if not isinstance(row, dict):
            return False
        if row.get("status") == "file":
            return type(row.get("bytes")) is int and row["bytes"] >= 0 and _hex_digest(row.get("sha256"))
        return row.get("status") in {"missing", "indirect", "wrong-type", "oversized"}
    require(all(hash_record(row) for row in configuration.values()), "independent configuration file result malformed")
    hooks = snapshot.get("git_hooks")
    require(isinstance(hooks, dict) and all(hash_record(row) for row in hooks.values()), "independent Git hook hashes malformed")
    effective = snapshot.get("effective_git_hooks")
    require(isinstance(effective, dict) and effective.get("status") == "available" and effective.get("path")
            and effective.get("directory_status") in {"missing", "directory", "indirect", "wrong-type"}
            and isinstance(effective.get("files"), dict) and all(hash_record(row) for row in effective["files"].values())
            and effective.get("core_hooks_path", {}).get("status") in {"configured", "unset"}
            and _hex_digest(effective.get("core_hooks_path", {}).get("sha256")), "independent effective Git hooks unavailable/incomplete")
    processes = snapshot.get("provider_named_processes")
    require(isinstance(processes, list) and all(isinstance(row, dict) and type(row.get("pid")) is int and row["pid"] > 0
            and isinstance(row.get("name"), str) and row["name"] for row in processes), "independent process snapshot malformed")
    persistent = snapshot.get("persistent_path")
    profiles = snapshot.get("powershell_profiles")
    if host["os"] == "Windows":
        require(isinstance(persistent, dict) and persistent.get("kind") == "windows-registry"
                and all(persistent.get(key, {}).get("status") in {"missing", "present"} for key in ("current-user", "local-machine")),
                "independent Windows persistent PATH unavailable")
        require(isinstance(profiles, dict) and set(profiles) == {"powershell", "pwsh"}
                and any(row.get("status") == "available" for row in profiles.values()), "independent PowerShell profile capture unavailable")
        names = {"AllUsersAllHosts", "AllUsersCurrentHost", "CurrentUserAllHosts", "CurrentUserCurrentHost"}
        for row in profiles.values():
            require(row.get("status") in {"available", "unavailable"}, "invalid PowerShell collector state")
            if row.get("status") == "available":
                require(row.get("executable") and set(row.get("profiles", {})) == names
                        and all(item.get("path") and hash_record(item) for item in row["profiles"].values()), "PowerShell profile hashes incomplete")
    else:
        require(persistent == {"kind": "profile-hashes"} and profiles == {"status": "not-applicable"},
                "independent POSIX persistent profile collector incomplete")


def _recovery(report: dict[str, Any], evidence: Evidence, lock: dict[str, Any], lock_digest: str, provenance_hash: str, skills: dict[str, Any]) -> None:
    require(report.get("status") == "PASS" and report.get("source_provenance_sha256") == provenance_hash, "real recovery must PASS and bind current source")
    require(report.get("installation_id"), "real recovery lacks its baseline installation chain")
    require(evidence.ref(report.get("source_provenance")) == evidence.root / "source-provenance.json", "real recovery provenance reference does not bind its stage root")
    scenarios = _exact_rows(report.get("scenarios"), "id", ("R0", "R1", "R2", "R3", "R4"), "real recovery scenarios")
    baseline = evidence.json(scenarios["R0"].get("identity_before"))
    restored = {}
    stages = {"R1": "provider-stage-before-publication", "R2": "cross-verification-after-provider-and-skill-commit", "R3": "previous-snapshot-promoted"}
    for name in ("R0", "R1", "R2", "R3", "R4"):
        row = scenarios[name]
        require(row.get("executed") is True and row.get("status") == "PASS" and row.get("stage") and row.get("recovery_status") == "pass", f"real scenario unexecuted/incomplete: {name}")
        failing = name in stages
        require(row.get("expected_failure") is failing and type(row.get("exit_code")) is int and ((row["exit_code"] != 0) if failing else row["exit_code"] == 0), f"missing actual expected failure/exit: {name}")
        require(row.get("installation_id_before") == report["installation_id"] and row.get("installation_id_after"), f"missing or unrelated recovery installation identities: {name}")
        if failing:
            require(row.get("stage") == stages[name] and row.get("expected_error") and row.get("stage_evidence"), f"no real failure-stage evidence: {name}")
            stage = evidence.json(row["stage_evidence"])
            command = evidence.json(row.get("failure_command"))
            require(command.get("exit_code") == row["exit_code"] and command.get("process_tree_closed") is True and not command.get("error"), f"failure command did not complete as recorded: {name}")
            if name in {"R1", "R2"}:
                require(stage.get("status") == "blocked", f"failure-stage result was a no-op or success: {name}")
                try:
                    failure = json.loads(stage.get("error") or "{}")
                except (TypeError, ValueError) as exc:
                    raise AcceptanceError(f"invalid actual failure receipt: {name}") from exc
                expected_error = "injected provider stage failure: graphify" if name == "R1" else "injected cross verification failure"
                require(failure.get("schema_version") == "wuyong-provider-install-failure/v1" and failure.get("status") == "rolled-back" and failure.get("rollback_problems") == [] and expected_error in str(failure.get("error")) and failure.get("installation_id") != row["installation_id_before"], f"actual installer recovery receipt/stage mismatch: {name}")
                if name == "R1":
                    require(row.get("public_skills_update_started") is False, "R1 public Skills began updating before Provider publication")
                    empty = evidence.json(row.get("empty_root_failure"))
                    require(type(empty.get("exit_code")) is int and empty["exit_code"] != 0 and empty.get("process_tree_closed") is True, "R1 empty-root actual failure missing")
                    empty_output = evidence.json(empty.get("outputs", {}).get("stdout"))
                    require(empty_output.get("status") == "blocked", "R1 empty-root falsely succeeded")
            else:
                journal = stage.get("journal", {})
                require(stage.get("interrupted") is True and stage.get("pause", {}).get("state") == "previous-snapshot-promoted" and journal.get("state") == "snapshot-promoted" and journal.get("previous_snapshot_present") is True and journal.get("initial_installation_present") is True and journal.get("transaction_id") and row.get("process_tree_closed") is True, "R3 did not reach the real historical-snapshot interruption window")
                reentry = evidence.json(row.get("recovery_command"))
                require(reentry.get("exit_code") == 0 and reentry.get("process_tree_closed") is True and not reentry.get("error"), "R3 formal root reentry did not complete")
        before = evidence.json(row.get("identity_before"))
        after = evidence.json(row.get("identity_after"))
        _recovery_identity(before, lock, lock_digest, skills, row["installation_id_before"])
        _recovery_identity(after, lock, lock_digest, skills, row["installation_id_after"])
        require(before == baseline and before.get("installation_id") == row["installation_id_before"] == row["installation_id_after"], f"recovery baseline or installation chain changed: {name}")
        normalized, inode_changes = copy.deepcopy(after), []
        snapshot = name in {"R3", "R4"}
        if snapshot:
            locations = [("metadata", item, "identity") for item in ("provider-runtime.json", "provider-install-receipt.json")]
            locations += [("skills", item, "root_identity") for item in skills]
            for group, item, field in locations:
                old_inode, new_inode = before[group][item][field][1], normalized[group][item][field][1]
                if old_inode != new_inode:
                    inode_changes.append({"path": f"{group}/{item}/{field}", "before": old_inode, "after": new_inode})
                    normalized[group][item][field][1] = old_inode
        require(row.get("identity_restoration") == ("historical-snapshot-reconstruction" if snapshot else "exact")
                and row.get("inode_changes") == sorted(inode_changes, key=lambda item: item["path"]), f"unproved snapshot inode reconstruction: {name}")
        require(before == normalized, f"old Provider+Skill content/modes/device/identity was not restored: {name}")
        if name == "R4":
            require(after == restored["R3"], "R4 changed the restored R3 installation identity")
        restored[name] = after
        post = row.get("post_recovery", {})
        require(post.get("status") == "PASS", f"post-recovery usability missing: {name}")
        doctor = evidence.json(post.get("doctor"))
        resolutions = {provider: evidence.json(reference) for provider, reference in post.get("resolutions", {}).items()}
        _cli(None, doctor, resolutions, lock, row["installation_id_after"], lock_digest, evidence)
        smoke = evidence.json(post.get("capability_e2e"))
        _capabilities(smoke, lock, lock_digest, smoke=True)
        _xerj_search(smoke, evidence, lock, lock_digest)
        _moli_browser(smoke, evidence, lock, lock_digest)
        _smoke_artifacts(smoke, evidence, lock, lock_digest)
        require(smoke["installation_id"] == row["installation_id_after"], f"post-recovery query ran a different installation: {name}")


def _source_correspondence(tested: dict[str, Any], current: dict[str, Any],
                           allowed: set[str], label: str) -> list[dict[str, Any]]:
    """Separate immutable tested source from the current report consumer.

    Callers grant only the exact role-specific paths backed by independently
    executed later stages. Every permitted content delta remains explicit.
    """
    require(isinstance(tested.get("files"), list) and tested["files"], f"{label} source manifest is empty")
    before = {row["path"]: row for row in tested["files"]}
    after = {row["path"]: row for row in current["files"]}
    require(len(before) == len(tested["files"]) and len(after) == len(current["files"]), "duplicate source manifest paths")
    changed = []
    for path in sorted(set(before) | set(after)):
        old, new = before.get(path), after.get(path)
        if old == new:
            continue
        require(path in allowed and old is not None and new is not None and old.get("mode") == new.get("mode"),
                f"{label} source differs from current actual worktree outside the acceptance-consumer/stage boundary: {path}")
        changed.append({"path": path, "before": old, "after": new})
    if not changed:
        require(tested.get("content_sha256") == current.get("content_sha256") and tested.get("worktree_tree") == current.get("worktree_tree"),
                f"{label} source content/tree digest differs from current actual worktree")
    return changed


def _formal_full_plan(repository: Path, os_name: str) -> dict[str, bool]:
    original_path = list(sys.path)
    try:
        sys.path.insert(0, str(repository / "scripts"))
        runner = _load("run_all_checks", repository)
    finally:
        sys.path[:] = original_path
    target = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(os_name)
    require(target, "formal full has an unsupported target platform")
    plan = runner.derive_platform_checks(runner.default_checks(False, False), target)
    return {**{runner.normalize_check_spec(item).name: runner.normalize_check_spec(item).required for item in plan},
            "all-skill-selftests": True}


def _formal_full(reference: str, evidence: Evidence, repository: Path, initial: dict[str, Any],
                 current: dict[str, Any]) -> dict[str, Any]:
    proof = evidence.json(reference)
    require(set(proof) == {"source_before", "source_after", "result", "command"}, "formal full proof requires exactly four bounded references")
    paths = {key: evidence.ref(value) for key, value in proof.items()}
    values = {key: evidence.json(value) for key, value in proof.items()}
    before, after = values["source_before"], values["source_after"]
    for key, stage in (("source_before", before), ("source_after", after)):
        require(stage.get("schema_version") == PROVENANCE_SCHEMA and all(stage.get(field) == initial.get(field)
                for field in ("host", "ci", "provider_lock_digest", "public_skills", "public_skill_payloads")),
                "formal full source platform/Lock/Skill mismatch")
        relative = paths[key].parent.relative_to(evidence.root).as_posix()
        require(PurePosixPath(str(stage.get("artifact_root", "")).replace("\\", "/")) == evidence.original / relative,
                "formal full source artifact root escapes its captured directory")
    require(before["source"] == after["source"], "formal full source changed during execution")
    source_delta = _source_correspondence(before["source"], current, CONSUMER_FILES, "formal full")
    command, result = values["command"], values["result"]
    argv = command.get("command", [])
    require(isinstance(argv, list) and all(isinstance(item, str) for item in argv)
            and any(PurePosixPath(item.replace("\\", "/")).name in {"run_all_checks.py.source", "run_all_checks_protected.py"} for item in argv)
            and any(argv[index:index + 2] == ["--mode", "full"] for index in range(len(argv)))
            and type(command.get("exit_code")) is int and command["exit_code"] == 0
            and command.get("output_truncated") is False and not command.get("timed_out"), "formal full command failed or is not the formal full entry")
    require(command.get("head_sha") == before["source"]["head_sha"] and command.get("architecture") == initial["host"]["arch"],
            "formal full command source/architecture mismatch")
    for key in ("stdout", "stderr"):
        filename = command.get(key)
        require(isinstance(filename, str) and filename and PurePosixPath(filename).name == filename and "\\" not in filename,
                "formal full command log reference must be a direct filename")
        path = _direct(paths["command"].parent / filename, evidence.root, nonempty=False)
        require(path.relative_to(evidence.root).as_posix() in evidence.files, "formal full command log missing from sealed artifacts")
        if key == "stdout":
            require(path == paths["result"], "formal full result is not the actual command stdout")
    try:
        times = [datetime.fromisoformat(value) for value in (before["captured_at"], command["started_at"], command["finished_at"], after["captured_at"])]
        require(all(value.tzinfo is not None for value in times) and times == sorted(times), "formal full source captures do not bracket the actual command")
    except (KeyError, TypeError, ValueError) as exc:
        raise AcceptanceError("formal full timestamps missing or malformed") from exc
    require(result.get("status") == "PASS" and result.get("required_checks_complete") is True,
            "formal full result is incomplete or non-PASS")
    expected = _formal_full_plan(repository, initial["host"]["os"])
    checks = _exact_rows(result.get("checks"), "name", expected, "formal full canonical platform checks")
    for name, required in expected.items():
        row = checks[name]
        require(row.get("required") is required, f"formal full required check was reclassified: {name}")
        if required:
            require(row.get("status") == "PASS" and type(row.get("returncode")) is int and row["returncode"] == 0,
                    f"formal full required check did not pass: {name}")
    metadata = result.get("metadata", {})
    require(metadata.get("python_version") == initial["host"]["python"] and metadata.get("platform") == command.get("os")
            and metadata.get("registry_skill_count") == len(initial["public_skills"]), "formal full result host/Registry identity mismatch")
    coverage = result.get("coverage", {})
    require(coverage.get("required", {}).get("complete") is True and coverage["required"].get("incomplete") == []
            and coverage["required"].get("applicable") == sum(expected.values())
            and coverage["required"].get("passed") == sum(expected.values())
            and coverage.get("reconciliation", {}).get("complete") is True, "formal full required coverage reconciliation failed")
    return {"evidence": proof, "status": "PASS", "check_count": len(checks),
            "tested_source_projection_tree": before["source"]["worktree_tree"], "source_delta": source_delta}


def validate(repository: Path, root: Path, *, install_root: Path | None = None, expected_head: str | None = None,
             expected_ci: dict[str, str] | None = None, recovery_report: str = "provider-real-recovery.json",
             formal_full_evidence: str | None = None) -> dict[str, Any]:
    provenance = _read_json(root / "source-provenance.json", root)
    require(provenance.get("schema_version") == PROVENANCE_SCHEMA, "unknown platform provenance schema")
    evidence = Evidence(root, provenance)
    manifest = evidence.json("provider-artifact-manifest.json")
    require(manifest.get("schema_version") == MANIFEST_SCHEMA and manifest.get("status") == "sealed", "required artifact manifest is not sealed")
    files = manifest.get("files")
    require(isinstance(files, list) and 0 < len(files) <= MAX_ARTIFACT_FILES, "empty or oversized artifact manifest")
    total = 0
    for row in files:
        path = evidence.ref(row) if row.get("bytes") else _direct(root / str(row.get("path")), root, nonempty=False)
        require(row.get("bytes") != 0 or digest(path.read_bytes()) == row.get("sha256"), "empty diagnostic digest mismatch")
        name = path.relative_to(root).as_posix()
        require(name not in evidence.files, "duplicate artifact manifest entry")
        evidence.files[name] = row
        total += len(path.read_bytes()) if os.name == "nt" else path.stat().st_size
    require(total == manifest.get("total_bytes") and total <= MAX_ARTIFACT_BYTES, "artifact manifest total is invalid")
    required_paths = {name: recovery_report if name == "provider-real-recovery.json" else name for name in REQUIRED_REPORTS}
    require(set(required_paths.values()) <= set(evidence.files), "required named report missing from artifact manifest")
    reports = {name: evidence.json(path) for name, path in required_paths.items()}
    observed_source = source_identity(repository)
    source = provenance.get("source", {})
    staged_recovery = recovery_report != "provider-real-recovery.json"
    initial_paths = CONSUMER_FILES | (RECOVERY_FILES if staged_recovery else set()) | (FORMAL_TEST_FILES if formal_full_evidence else set())
    source_delta = _source_correspondence(source, observed_source, initial_paths, "installation/E2E")
    require(expected_head is None or observed_source.get("head_sha") == expected_head, "old source SHA cannot satisfy requested acceptance")
    # HEAD includes tracked archived evidence. Compare Git trees only over the
    # same declared source projection; retain HEAD's complete tree separately.
    if source.get("head_sha") != observed_source["head_sha"]:
        require(observed_source.get("head_source_projection_tree", observed_source["head_tree"]) == observed_source.get("worktree_tree"),
                "changed HEAD does not commit the exact validation source projection")
    host = provenance.get("host", {})
    require(all(host.get(key) for key in ("os", "release", "version", "arch", "python", "node", "host")), "platform/host/dependency provenance is incomplete")
    ci = provenance.get("ci")
    actual_ci = expected_ci if expected_ci is not None else _ci_identity()
    require(ci == actual_ci, "CI identity does not match actual/explicitly expected run, attempt, job and SHA")
    if ci is not None:
        require(ci.get("head_sha") == source["head_sha"], "CI head SHA differs from tested source")
    if install_root is not None:
        require(host == host_identity(), "native host identity differs from captured evidence")
    lock_payload = json.loads((repository / "external-projects/provider-lock.json").read_text(encoding="utf-8"))
    lock_digest = canonical_digest(lock_payload)
    lock = _exact_rows(lock_payload["providers"], "id", PROVIDERS, "canonical Provider Lock")
    require(provenance.get("provider_lock_digest") == lock_digest, "stale Provider Lock provenance")
    e2e = _load("provider_e2e", repository)
    skills = list(e2e._public_skill_rows(repository))
    require(provenance.get("public_skills") == skills, "public Skill registry provenance drift")
    receipt = reports["provider-install-receipt.json"]
    require(receipt.get("status") == "success" and receipt.get("installation_id") == manifest.get("installation_id"), "final installation receipt missing or stale")
    installation_id = receipt["installation_id"]
    require(receipt.get("provider_install_order") == list(PROVIDERS), "final receipt Provider order mismatch")
    installed_providers = _exact_rows(receipt.get("providers"), "id", PROVIDERS, "installation receipt Providers")
    for provider, row in installed_providers.items():
        require(row.get("health_status") == "healthy", f"installation receipt unhealthy Provider: {provider}")
        provider_receipt = reports[f"installation/provider-{provider}-receipt.json"]
        require(provider_receipt.get("installation_id") == installation_id and provider_receipt.get("provider_id") == provider and provider_receipt.get("lock_digest") == lock_digest and provider_receipt.get("provider_version") == lock[provider]["version"] and provider_receipt.get("provider_source_revision") == lock[provider]["git_commit"] and provider_receipt.get("adapter_version") == lock[provider]["adapter_version"], f"sealed Provider install identity mismatch: {provider}")
    skill_rows = receipt.get("skills", [])
    require([(r.get("name"), r.get("path"), r.get("version")) for r in skill_rows] == [(r["name"], r["path"], r["version"]) for r in skills], "installed public Skill set differs from canonical registry")
    cross = receipt.get("cross_verification", {})
    commands = ["list", "doctor", *[f"resolve {provider}" for provider in PROVIDERS]]
    require(cross.get("status") == "pass" and cross.get("public_skill_count") == len(skills) and cross.get("provider_ids") == list(PROVIDERS) and cross.get("provider_brands_public") is False and cross.get("old_archify_path_compatible") is True, "installation cross verification incomplete")
    cli_checks = cross.get("provider_cli_checks", [])
    require([r.get("command") for r in cli_checks] == commands and all(r.get("exit_code") == 0 and not r.get("timed_out") and not r.get("truncated") and not r.get("background_processes_started") for r in cli_checks), "installation cross CLI checks incomplete or unsuccessful")
    require(receipt.get("skill_install_started_after_provider_commit") is True, "public Skill ordering evidence missing")
    legacy = _exact_rows(receipt.get("legacy_providers", {}).get("providers"), "provider_id", ("cli-anything",), "legacy dependencies")
    require(legacy["cli-anything"].get("required") is True and legacy["cli-anything"].get("status") in {"present", "installed"}, "complete installation skipped required legacy dependencies")
    identity = reports["provider-installed-identity.json"]
    require(identity.get("status") == "PASS" and identity.get("installation_id") == installation_id and identity.get("skills") == provenance.get("public_skill_payloads"), "installed Skill payload differs from captured source")
    if install_root is not None:
        require(e2e._installation_receipt(install_root) == receipt, "live final installation differs from sealed receipt")
        require(identity["skills"] == {row["name"]: e2e._skill_payload_identity(install_root / row["name"]) for row in skills}, "live installed Skill payload drift")
    runtime_identities = []
    for name in ("provider-runtime-first.json", "provider-runtime-second.json", "provider-runtime-final.json"):
        runtime = reports[name]
        require(runtime.get("lock_digest") == lock_digest, f"runtime Lock mismatch: {name}")
        providers = _exact_rows(runtime.get("providers"), "id", PROVIDERS, name)
        identity_keys = ("active_version", "provider_source_revision", "adapter_version", "executable_sha256", "interpreter_sha256", "library_entry_sha256", "library_interpreter_sha256", "platform_package_manifest_sha256", "platform_launcher_sha256", "platform_cli_entry_sha256", "platform_kernel_sha256")
        for provider, row in providers.items():
            _provider_identity(row, lock[provider])
        runtime_identities.append({provider: {key: row.get(key) for key in identity_keys} for provider, row in providers.items()})
    require(runtime_identities[0] == runtime_identities[1] == runtime_identities[2], "Provider file identity changed across repeat/recovery")
    noop = reports["provider-same-lock-noop.json"]
    require(noop.get("operation") == "same-lock-no-op" and noop.get("writes") == [], "same-lock operation did not prove a write-free no-op")
    require(reports["provider-idempotency.json"].get("status") == "PASS" and reports["provider-idempotency.json"].get("provider_identity_stable") is True, "idempotency assertion missing")
    # The initial CLI/E2E results can predate deliberate forced reinstall; bind
    # them to their own real installation ID, and bind final state via recovery.
    command_report = reports["command-results.json"]
    expected_exits = {"root-dry-run": 0, "fresh-root-check": "nonzero", "fresh-provider-check": "nonzero", "root-install-first": 0,
                      "provider-e2e": 0, "root-install-second": 0, "same-lock-noop": 0, "root-check-final": 0,
                      "provider-manager-selftest": 0, "real-recovery": 0, "side-effect-compare": 0}
    require(command_report.get("status") == "PASS", "required command result set did not PASS")
    commands = _exact_rows(command_report.get("commands"), "name", expected_exits, "required commands")
    for name, command in commands.items():
        code = command.get("exit_code")
        expected = expected_exits[name]
        require(type(code) is int and (code != 0 if expected == "nonzero" else code == expected) and command.get("timed_out") is False and command.get("output_truncated") is False and isinstance(command.get("argv"), list) and command["argv"], f"required command failed/timed out/incomplete: {name}")
        evidence.check_references({key: command[key] for key in ("stdout", "stderr") if key in command})
    initial_id = reports["provider-list.json"].get("installation_id")
    _cli(reports["provider-list.json"], reports["provider-doctor.json"], {provider: reports[f"provider-resolve-{provider}.json"] for provider in PROVIDERS}, lock, initial_id, lock_digest, evidence)
    provenance_hash = digest((root / "source-provenance.json").read_bytes())
    _real_e2e(reports["provider-e2e.json"], evidence, lock, lock_digest, provenance_hash)
    require(reports["provider-e2e.json"]["installation_id"] == initial_id, "initial capability and CLI installation IDs differ")
    recovery_evidence, recovery_provenance, recovery_hash = evidence, provenance, provenance_hash
    recovery_delta = source_delta
    if staged_recovery:
        recovery_path = evidence.path(recovery_report)
        require(recovery_path.parent != root, "stage-specific recovery report requires a dedicated child artifact directory")
        recovery_provenance = _read_json(recovery_path.parent / "source-provenance.json", root)
        require(recovery_provenance.get("schema_version") == PROVENANCE_SCHEMA
                and recovery_provenance.get("host") == host and recovery_provenance.get("ci") == ci
                and recovery_provenance.get("provider_lock_digest") == lock_digest
                and recovery_provenance.get("public_skill_payloads") == provenance["public_skill_payloads"], "recovery-stage provenance platform/Lock/Skill mismatch")
        stage_relative = recovery_path.parent.relative_to(root).as_posix()
        declared_stage_root = PurePosixPath(str(recovery_provenance.get("artifact_root", "")).replace("\\", "/"))
        require(declared_stage_root == evidence.original / stage_relative, "recovery-stage original artifact root escapes the enclosing evidence root")
        recovery_delta = _source_correspondence(recovery_provenance.get("source", {}), observed_source,
                                              CONSUMER_FILES | (FORMAL_TEST_FILES if formal_full_evidence else set()), "recovery")
        recovery_evidence = Evidence(recovery_path.parent, recovery_provenance)
        prefix = recovery_path.parent.relative_to(root).as_posix() + "/"
        recovery_evidence.files = {name[len(prefix):]: row for name, row in evidence.files.items() if name.startswith(prefix)}
        recovery_hash = digest((recovery_path.parent / "source-provenance.json").read_bytes())
    _recovery(reports["provider-real-recovery.json"], recovery_evidence, lock, lock_digest, recovery_hash, provenance["public_skill_payloads"])
    formal_full = _formal_full(formal_full_evidence, evidence, repository, provenance, observed_source) if formal_full_evidence else None
    final_scenario = next(row for row in reports["provider-real-recovery.json"]["scenarios"] if row["id"] == "R4")
    require(final_scenario["installation_id_after"] == installation_id, "final recovery and installation receipt IDs differ")
    baseline = reports["global-side-effect-baseline.json"]
    comparison = reports["global-side-effect-comparison.json"]
    require(comparison.get("schema_version") == "wuyong-provider-side-effect-comparison/v1" and comparison.get("baseline_sha256") == digest((root / "global-side-effect-baseline.json").read_bytes()), "independent side-effect baseline binding missing")
    current = comparison.get("current_snapshot")
    require(isinstance(current, dict) and {"python", "npm", "configuration_files", "git_hooks", "effective_git_hooks", "provider_named_processes"} <= set(current), "independent current side-effect snapshot missing")
    probe = _load("provider_side_effect_probe", repository)
    _snapshot_contract(baseline, probe, host)
    _snapshot_contract(current, probe, host)
    recomputed = probe.compare(baseline, current)
    require(recomputed["status"] == "pass" and all(comparison.get(key) == value for key, value in recomputed.items()), "independent side-effect compare incomplete or failed")
    if ci is not None and host["os"] == "Linux":
        probe = evidence.json("network-namespace-probe.json")
        require(probe.get("status") == "PASS" and probe.get("outbound_connection") == "blocked", "strict Linux network namespace evidence missing")
        _real_e2e(evidence.json("provider-e2e-network-namespace.json"), evidence, lock, lock_digest, provenance_hash)
    return {"schema_version": "wuyong-provider-platform-acceptance/v1", "status": "PASS",
            "source_sha": observed_source["head_sha"], "captured_head_sha": source["head_sha"],
            "validated_head_tree": observed_source["head_tree"], "tested_source_projection_tree": source["worktree_tree"],
            "validation_source_projection_tree": observed_source["worktree_tree"], "source_content_sha256": source["content_sha256"],
            "excluded_source_roots": sorted(EXCLUDED_SOURCE_ROOTS),
            "tested_installation_source": source, "tested_recovery_source": recovery_provenance["source"],
            "validation_source": observed_source,
            "installation_source_delta": source_delta, "recovery_source_delta": recovery_delta,
            "formal_full": formal_full,
            "host": host, "ci": ci, "installation_id": installation_id, "provider_lock_digest": lock_digest,
            "required_capabilities": len(CAPABILITIES), "recovery_scenarios": ["R0", "R1", "R2", "R3", "R4"],
            "required_reports": list(required_paths.values()), "verified_artifact_files": len(files), "independent_side_effect_compare": "pass"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "seal", "validate"))
    parser.add_argument("--repository", type=Path, default=ROOT)
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--install-root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--expected-head")
    parser.add_argument("--recovery-report", default="provider-real-recovery.json", help="artifact-root-relative recovery result; child directory has its own immutable provenance")
    parser.add_argument("--formal-full-evidence", help="artifact-root-relative four-reference proof for a separately captured complete formal full run")
    parser.add_argument("--expected-run-id")
    parser.add_argument("--expected-run-attempt")
    parser.add_argument("--expected-job")
    parser.add_argument("--expected-job-name")
    parser.add_argument("--expected-repository", default="dodomouse/mouse-skill")
    args = parser.parse_args(argv)
    defaults = {"capture": "source-provenance.json", "seal": "provider-artifact-manifest.json", "validate": "provider-acceptance.json"}
    root = Path(os.path.abspath(args.artifact_root))
    try:
        _direct(root, root, directory=True)
        output = args.output or root / defaults[args.action]
        require(root in Path(os.path.abspath(output)).parents, "acceptance output escapes artifact root")
        if args.action == "capture":
            require(not output.exists(), "source provenance already exists; do not relabel an earlier run")
            result = capture(args.repository, root)
        elif args.action == "seal":
            require(args.install_root is not None, "seal requires --install-root")
            result = seal(args.repository, root, args.install_root)
        else:
            expected_ci = None
            if any((args.expected_run_id, args.expected_run_attempt, args.expected_job, args.expected_job_name)):
                require(all((args.expected_run_id, args.expected_run_attempt, args.expected_job, args.expected_job_name, args.expected_head)), "downloaded CI verification requires SHA, run ID, attempt and job")
                expected_ci = {"head_sha": args.expected_head, "run_id": args.expected_run_id, "run_attempt": args.expected_run_attempt, "job": args.expected_job, "repository": args.expected_repository, "job_name": args.expected_job_name}
            result = validate(args.repository, root, install_root=args.install_root, expected_head=args.expected_head, expected_ci=expected_ci,
                              recovery_report=args.recovery_report, formal_full_evidence=args.formal_full_evidence)
        _write_json(output, result)
        print(json.dumps({key: value for key, value in result.items() if key not in {"files", "source", "public_skill_payloads", "tested_installation_source", "tested_recovery_source", "validation_source"}}, ensure_ascii=False, sort_keys=True))
        return 0
    except (AcceptanceError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        failure = {"status": "FAIL", "action": args.action, "detail": str(exc)}
        if args.action == "validate" and root.is_dir():
            try:
                _write_json(root / "provider-acceptance.json", failure)
            except (AcceptanceError, OSError):
                pass
        print(json.dumps(failure, ensure_ascii=False, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
