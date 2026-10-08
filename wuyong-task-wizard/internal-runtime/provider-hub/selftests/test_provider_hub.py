#!/usr/bin/env python3
"""Provider Hub、候选接入、freshness 与 Business Map 采纳边界自测。"""

from __future__ import annotations

import importlib.util
import hashlib
import json
import os
import subprocess
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
REPO = HUB.parents[2]
PROJECT_INTELLIGENCE = HUB.parent / "project-intelligence"


def load(path: Path, name: str):
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def process_is_live(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        observed = subprocess.run(
            ["ps", "-p", str(pid), "-o", "stat="],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    state = observed.stdout.strip()
    return observed.returncode == 0 and bool(state) and not state.startswith("Z")


def request(provider_id: str, capability: str, workspace: Path, artifacts: Path, timeout: int = 10, maximum: int = 1024 * 1024):
    return {"schema_version": "wuyong-provider-request/v1", "provider_id": provider_id, "capability": capability, "workspace_root": str(workspace), "revision": {"base": "a", "head": "b"}, "scope": {"include": ["src"], "exclude": [], "no_touch": ["vendor"]}, "limits": {"max_files": 100, "max_nodes": 1000, "max_output_bytes": maximum, "timeout_seconds": timeout}, "network_policy": "offline", "background_policy": "forbidden", "artifact_root": str(artifacts)}


def locked_provider(provider_id: str):
    lock = json.loads((REPO / "external-projects" / "provider-lock.json").read_text(encoding="utf-8"))
    return next(row for row in lock["providers"] if row["id"] == provider_id)


def create_runtime(install: Path, provider_id: str = "codegraph"):
    identity = locked_provider(provider_id)
    version, source_revision = identity["version"], identity["git_commit"]
    managed = install / ".wuyong-third-party"
    runtime = managed / "providers" / provider_id / "fixture"
    runtime.mkdir(parents=True)
    source = HERE / "fixtures" / ("fake_provider.cjs" if provider_id == "codegraph" else "fake_provider.py")
    executable = runtime / source.name
    executable.write_bytes(source.read_bytes())
    if provider_id == "codegraph":
        # The real package enables this optional cache in its CLI and workers.
        # Assert the policy inside the child, including Node's actual API when
        # available, while retaining every existing fixture output and check.
        compile_cache_guard = (
            "if (process.env.NODE_DISABLE_COMPILE_CACHE !== '1') "
            "throw new Error('CodeGraph compile cache policy was not passed to the child');\n"
            "{ const api = require('node:module'); "
            "if (typeof api.enableCompileCache === 'function' && "
            "api.enableCompileCache().status !== api.constants.compileCacheStatus.DISABLED) "
            "throw new Error('CodeGraph compile cache was not disabled'); }\n"
        )
        executable.write_bytes(compile_cache_guard.encode("utf-8") + executable.read_bytes())
    if provider_id != "codegraph":
        (runtime / "bytecode_probe.py").write_text("VALUE = 'import-ok'\n", encoding="utf-8")
        bytecode_guard = (
            "import os, sys\nimport bytecode_probe\n"
            "assert bytecode_probe.VALUE == 'import-ok'\n"
            "assert os.environ.get('PYTHONDONTWRITEBYTECODE') == '1'\n"
            "assert sys.dont_write_bytecode\n"
        )
        executable.write_bytes(bytecode_guard.encode("utf-8") + executable.read_bytes())
    if provider_id in {"graphify", "code-review-graph"}:
        distribution = "graphifyy" if provider_id == "graphify" else "code-review-graph"
        package_name = "graphify" if provider_id == "graphify" else "code_review_graph"
        distribution_directory = (
            f"graphifyy-{version}.dist-info"
            if provider_id == "graphify"
            else f"code_review_graph-{version}.dist-info"
        )
        site_packages = runtime / "venv" / "Lib" / "site-packages"
        package_root = site_packages / package_name
        package_root.mkdir(parents=True)
        (package_root / "__init__.py").write_text("FIXTURE = True\n", encoding="utf-8")
        (package_root / "payload.py").write_text("def value():\n    return 'fixture'\n", encoding="utf-8")
        dist_info = site_packages / distribution_directory
        dist_info.mkdir()
        (dist_info / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {distribution}\nVersion: {version}\n",
            encoding="utf-8",
        )
        entrypoint = "graphify = graphify.__main__:main" if provider_id == "graphify" else "code-review-graph = code_review_graph.cli:main"
        (dist_info / "entry_points.txt").write_text(
            f"[console_scripts]\n{entrypoint}\n", encoding="utf-8"
        )
    library_entry = runtime / "dist" / "index.js"
    library_entry.parent.mkdir()
    library_entry.write_text("module.exports = {};\n", encoding="utf-8")
    library_interpreter = runtime / ("bundled-node.exe" if os.name == "nt" else "bundled-node")
    platform_root = runtime / "node_modules" / "@colbymchenry" / "codegraph-platform-fixture"
    platform_root.mkdir(parents=True)
    platform_identities = {
        "platform_package_manifest": platform_root / "package.json",
        "platform_launcher": platform_root / ("codegraph.exe" if os.name == "nt" else "codegraph"),
        "platform_cli_entry": platform_root / "dist" / "cli.js",
        "platform_kernel": platform_root / "dist" / "codegraph-kernel.node",
    }
    platform_identities["platform_package_manifest"].write_text(
        json.dumps({"name": "@colbymchenry/codegraph-platform-fixture", "version": version}),
        encoding="utf-8",
    )
    platform_identities["platform_launcher"].write_bytes(b"fixture-codegraph-launcher\n")
    platform_identities["platform_cli_entry"].parent.mkdir(parents=True)
    platform_identities["platform_cli_entry"].write_text("export const fixture = true;\n", encoding="utf-8")
    platform_identities["platform_kernel"].write_bytes(b"fixture-codegraph-kernel\n")
    receipt = runtime / "install-receipt.json"
    executable_sha256 = hashlib.sha256(executable.read_bytes()).hexdigest()
    library_entry_sha256 = hashlib.sha256(library_entry.read_bytes()).hexdigest()
    interpreter = Path(shutil.which("node") if provider_id == "codegraph" else sys.executable).resolve(strict=True)
    shutil.copy2(interpreter, library_interpreter)
    interpreter_sha256 = hashlib.sha256(interpreter.read_bytes()).hexdigest()
    library_interpreter_sha256 = hashlib.sha256(library_interpreter.read_bytes()).hexdigest()
    platform_identity_digests = {
        f"{name}_sha256": hashlib.sha256(path.read_bytes()).hexdigest()
        for name, path in platform_identities.items()
    }
    platform_package = f"@colbymchenry/codegraph-platform-fixture@{version}"
    platform_package_integrity = "sha512-fixture-platform-package-integrity"
    catalog = json.loads((REPO / "external-projects" / "provider-catalog.json").read_text(encoding="utf-8"))
    lock = json.loads((REPO / "external-projects" / "provider-lock.json").read_text(encoding="utf-8"))
    adapter_version = str(
        next(row for row in lock["providers"] if row["id"] == provider_id)["adapter_version"]
    )
    compatibility = json.loads((REPO / "external-projects" / "compatibility-matrix.json").read_text(encoding="utf-8"))
    for row in compatibility.get("entries", []):
        if row.get("provider_id") == "codegraph" and "code-index" not in row.get("supported_capabilities", []):
            row.setdefault("supported_capabilities", []).append("code-index")
    digest = lambda value: "sha256:" + hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    catalog_digest, lock_digest, compatibility_digest = digest(catalog), digest(lock), digest(compatibility)
    metadata = managed / "metadata"
    metadata.mkdir()
    for name, value in (("provider-catalog.json", catalog), ("provider-lock.json", lock), ("compatibility-matrix.json", compatibility)):
        (metadata / name).write_text(json.dumps(value), encoding="utf-8")
    receipt.write_text(json.dumps({"schema_version": "wuyong-provider-stage-receipt/v1", "provider_id": provider_id, "provider_version": version, "provider_source_revision": source_revision, "adapter_version": adapter_version, "installation_id": "fixture-install", "catalog_digest": catalog_digest, "lock_digest": lock_digest, "executable_sha256": executable_sha256, "interpreter_sha256": interpreter_sha256, "library_entry_sha256": library_entry_sha256, "library_interpreter_sha256": library_interpreter_sha256, "platform_package": platform_package, "platform_package_integrity": platform_package_integrity, **platform_identity_digests, "status": "healthy"}), encoding="utf-8")
    manifest = {"schema_version": "wuyong-provider-runtime/v1", "installation_id": "fixture-install", "catalog_digest": catalog_digest, "lock_digest": lock_digest, "compatibility_digest": compatibility_digest, "identity_metadata": {"catalog": str((metadata / "provider-catalog.json").relative_to(managed)), "lock": str((metadata / "provider-lock.json").relative_to(managed)), "compatibility": str((metadata / "compatibility-matrix.json").relative_to(managed))}, "providers": [{"id": provider_id, "active_version": version, "runtime_root": str(runtime.relative_to(managed)), "executable": str(executable.relative_to(managed)), "executable_sha256": executable_sha256, "interpreter": str(interpreter), "interpreter_sha256": interpreter_sha256, "library_entry": str(library_entry.relative_to(managed)), "library_entry_sha256": library_entry_sha256, "library_interpreter": str(library_interpreter.relative_to(managed)), "library_interpreter_sha256": library_interpreter_sha256, "platform_package": platform_package, "platform_package_integrity": platform_package_integrity, **{name: str(path.relative_to(managed)) for name, path in platform_identities.items()}, **platform_identity_digests, "provider_source_revision": source_revision, "execution_protocol": "fixture-json-v1", "adapter_version": adapter_version, "install_receipt": str(receipt.relative_to(managed)), "health_status": "healthy", "installed_at": "fixture"}]}
    (managed / "provider-runtime.json").write_text(json.dumps(manifest), encoding="utf-8")
    return executable


def python_distribution_fixture_identity(runtime: Path, provider_id: str, version: str) -> dict[str, str]:
    package_name = "graphify" if provider_id == "graphify" else "code_review_graph"
    distribution_name = "graphifyy" if provider_id == "graphify" else "code-review-graph"
    site_packages = runtime / "venv" / "Lib" / "site-packages"
    package_root = site_packages / package_name
    dist_info = next(site_packages.glob("*.dist-info"))
    metadata = dist_info / "METADATA"
    entry_points = dist_info / "entry_points.txt"
    payload = {
        path.relative_to(site_packages).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(package_root.rglob("*"), key=lambda item: item.as_posix())
        if path.is_file() and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"}
    }
    return {
        "distribution": distribution_name,
        "package_root": package_name,
        "metadata_sha256": hashlib.sha256(metadata.read_bytes()).hexdigest(),
        "entry_points_sha256": hashlib.sha256(entry_points.read_bytes()).hexdigest(),
        "payload_sha256": hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
    }


def create_abandoned_verification_diagnostic(install_root: Path) -> tuple[Path, Path]:
    managed_root = install_root / ".wuyong-third-party"
    transaction_id = "a" * 32
    transaction_root = managed_root / f".transaction-{transaction_id[:12]}"
    work_root = transaction_root / "s" / "g"
    work_root.mkdir(parents=True)
    for name in ("legacy-stage", "skill-stage"):
        (transaction_root / name).mkdir()
    released_root = transaction_root / "released-install-lock"
    released_root.mkdir()
    marker_names = (
        ".wuyong-provider-transaction.json",
        ".wuyong-provider-transaction.secondary.json",
    )
    for name in marker_names:
        (transaction_root / name).write_text("{}", encoding="utf-8")
    failure = {
        "schema_version": "wuyong-provider-install-failure/v1",
        "installation_id": transaction_id,
        "status": "rolled-back",
        "target_root": str(install_root),
    }
    failure_bytes = (json.dumps(failure, sort_keys=True) + "\n").encode("utf-8")
    local_failure = transaction_root / "failure-receipt.json"
    local_failure.write_bytes(failure_bytes)
    durable_failure = managed_root / f"provider-install-failure-{transaction_id}.json"
    durable_failure.write_bytes(failure_bytes)
    local_metadata = local_failure.lstat()
    slot_identities = {
        name: [
            int((transaction_root / name).lstat().st_dev),
            int((transaction_root / name).lstat().st_ino),
        ]
        for name in marker_names
    }
    root_metadata = transaction_root.lstat()
    released_metadata = released_root.lstat()
    owner = {
        "schema_version": "wuyong-provider-install-owner/v1",
        "transaction_id": transaction_id,
        "target_root": str(install_root),
        "transaction_root": str(transaction_root),
        "transaction_root_identity": [int(root_metadata.st_dev), int(root_metadata.st_ino)],
        "lock_root_identity": [int(released_metadata.st_dev), int(released_metadata.st_ino)],
        "lock_nonce": "b" * 32,
        "journal_slot_identities": slot_identities,
    }
    (released_root / "owner.json").write_text(json.dumps(owner, sort_keys=True), encoding="utf-8")
    failure_identity = {
        "bytes": len(failure_bytes),
        "device": int(local_metadata.st_dev),
        "inode": int(local_metadata.st_ino),
        "sha256": hashlib.sha256(failure_bytes).hexdigest(),
    }
    intent = {
        "compatibility_mode": "pre-verification-output-intent/v1",
        "deletion_authority": False,
        "phase": "abandoned-interrupted-output",
        "provider_id": "graphify",
        "remaining_stage_cleanup_identity": {"manifest_digest": "sha256:" + "c" * 64},
        "stage_directory": "g",
        "verification_output_identity": {"manifest_digest": "sha256:" + "d" * 64},
        "work_root": str(work_root),
    }
    for generation, name in enumerate(reversed(marker_names), start=1):
        state = "abandoned-provider-verification" if generation == 2 else "cleanup-started"
        marker = {
            "schema_version": "wuyong-provider-install-transaction/v1",
            "transaction_id": transaction_id,
            "target_root": str(install_root),
            "transaction_root": str(transaction_root),
            "transaction_root_identity": owner["transaction_root_identity"],
            "lock_nonce": owner["lock_nonce"],
            "journal_generation": generation,
            "immutable_owner": owner,
            "state": state,
        }
        if state == "abandoned-provider-verification":
            marker["provider_verification_intent"] = intent
            marker["failure_receipt_identity"] = failure_identity
        (transaction_root / name).write_text(json.dumps(marker, sort_keys=True), encoding="utf-8")
    return transaction_root, durable_failure


def test_codegraph_upgrade(runner, root: Path) -> int:
    """1.6.2 definition output and normal-index/fixture bridge separation."""
    root.mkdir(parents=True)
    adapter = runner._adapter("codegraph")
    definitions = {
        "symbol": "normalize",
        "ambiguous": True,
        "limit": 20,
        # The top-level union loses IDs and must not override definitions.
        "callers": [{"name": "execute", "filePath": "service.js", "startLine": 2}],
        "definitions": [
            {"definition": {"id": "function:normalize-js", "name": "normalize", "filePath": "helper.js", "startLine": 1},
             "callers": [{"id": "function:execute-js", "name": "execute", "filePath": "service.js", "startLine": 2}, {"id": "file:helper.js", "name": "helper.js", "filePath": "helper.js", "startLine": 1}],
             "affected": [{"id": "function:execute-js", "name": "execute", "filePath": "service.js", "startLine": 2}],
             "edges": [{"source": "function:execute-js", "target": "function:normalize-js", "kind": "calls", "line": 2, "column": 12}, {"source": "function:execute-js", "target": "function:normalize-js", "kind": "calls", "line": 3, "column": 12}, {"source": "file:helper.js", "target": "function:normalize-js", "kind": "references", "line": 2, "column": 19}],
             "truncated": True},
            {"definition": {"id": "function:normalize-py", "name": "normalize", "filePath": "helper.py", "startLine": 1},
             "callers": [{"id": "file:service.py", "name": "service.py", "filePath": "service.py", "startLine": 1}],
             "edges": [{"source": "file:service.py", "target": "function:normalize-py", "kind": "imports", "line": 1, "column": 0}]},
        ],
    }
    bundle = adapter.normalize("receipt:cg-definition", definitions)
    assert {item["provider_node_id"] for item in bundle["candidate_nodes"]} == {"function:normalize-js", "function:execute-js", "file:helper.js", "function:normalize-py", "file:service.py"}
    assert {item["type"] for item in bundle["candidate_edges"]} == {"calls", "references", "imports"}
    assert len(bundle["candidate_edges"]) == 4 and len({item["provider_edge_id"] for item in bundle["candidate_edges"]}) == 4
    assert all(item["to"].startswith("function:") for item in bundle["candidate_edges"])
    assert bundle["candidate_impacts"][0]["provider_local_identity"] == "function:execute-js"
    assert bundle["normalization_warnings"] and runner._provider_reported_truncation(bundle["truncation"])
    assert all(item["wuyong_status"] == "candidate" for item in bundle["candidate_nodes"])
    legacy = adapter.normalize("receipt:cg-legacy", {"symbol": "entry", "callees": [{"name": "helper", "filePath": "same.js", "startLine": 1}, {"name": "helper", "filePath": "same.js", "startLine": 8}]})
    assert len(legacy["candidate_nodes"]) == 2 and len(legacy["candidate_edges"]) == 2
    malformed = json.loads(json.dumps(definitions))
    malformed["definitions"][0]["edges"][0].pop("source")
    try:
        adapter.normalize("receipt:cg-malformed", malformed)
        raise AssertionError("CodeGraph definition edge without source was accepted")
    except ValueError:
        pass
    collision = json.loads(json.dumps(definitions))
    collision["definitions"][1]["definition"].update(id="function:normalize-js", filePath="different.js")
    try:
        adapter.normalize("receipt:cg-collision", collision)
        raise AssertionError("CodeGraph definition node identity collision was accepted")
    except ValueError:
        pass
    shape_checks = 0
    for field in ("nodes", "edges", "impacts"):
        for malformed_value in ({"id": "not-an-array"}, ["not-an-object"], None):
            malformed = json.loads(json.dumps(definitions))
            malformed[field] = malformed_value
            try:
                adapter.normalize("receipt:cg-invalid-array", malformed)
                raise AssertionError(f"CodeGraph definitions accepted malformed {field}")
            except ValueError as exc:
                assert f"{field} must be an object array" in str(exc), exc
            shape_checks += 1
    existing_impact = json.loads(json.dumps(definitions))
    existing_impact["impacts"] = [{"summary": "existing normalized candidate without node identity"}]
    preserved = adapter.normalize("receipt:cg-existing-impact", existing_impact)
    assert preserved["candidate_impacts"][0]["summary"] == existing_impact["impacts"][0]["summary"]
    assert len(preserved["candidate_impacts"]) == 2
    shape_checks += 1
    # Exercise the real bridge argv contract against a bounded public API stub.
    # Actual 1.6.2 library + native grammar checks are in upgrade evidence.
    workspace = root / "project-without-execute"
    workspace.mkdir()
    module = root / "library.cjs"
    module.write_text(
        "module.exports = { isInitialized: () => false, recreate: async () => { throw Error('unexpected recreate'); }, "
        "init: async () => ({ indexAll: async () => ({success:true, filesIndexed:1, nodesCreated:2, edgesCreated:0}), "
        "getNodesByName: (query) => query === 'compose' ? [{name:'compose'}] : [], destroy: async () => {} }) };\n",
        encoding="utf-8",
    )
    bridge = HUB / "adapters" / "codegraph_index_bridge.cjs"
    prefix = [str(Path(shutil.which("node")).resolve()), str(bridge), str(module), str(workspace)]
    generic = subprocess.run(prefix, cwd=workspace, text=True, capture_output=True, timeout=15)
    assert generic.returncode == 0, generic.stderr
    assert json.loads(generic.stdout)["status"] == "success" and "query" not in json.loads(generic.stdout)
    query = subprocess.run([*prefix, "--fixture-query", "compose"], cwd=workspace, text=True, capture_output=True, timeout=15)
    assert query.returncode == 0 and json.loads(query.stdout)["matchedNames"] == ["compose"], query.stderr
    missing = subprocess.run([*prefix, "--fixture-query", "execute"], cwd=workspace, text=True, capture_output=True, timeout=15)
    assert missing.returncode != 0 and "did not return the indexed fixture symbol" in missing.stderr
    malformed_args = subprocess.run([*prefix, "--wrong-option", "compose"], cwd=workspace, text=True, capture_output=True, timeout=15)
    assert malformed_args.returncode != 0 and "invalid fixture query arguments" in malformed_args.stderr
    return 12 + shape_checks


def test_crg_completion(runner, resolver, root: Path) -> int:
    """Exit-zero partial results must never create or preserve current state."""
    root.mkdir()
    workspace = root / "project"
    workspace.mkdir()
    (workspace / "sample.py").write_text("def sample():\n    return 1\n", encoding="utf-8")
    install = root / "install"
    install.mkdir()
    executable = create_runtime(install, "code-review-graph")
    original_program = executable.read_text(encoding="utf-8")
    managed = install / ".wuyong-third-party"
    version = locked_provider("code-review-graph")["version"]
    identity_key = ("code-review-graph", version)
    audited_identity = resolver._PYTHON_DISTRIBUTION_IDENTITIES[identity_key]
    resolver._PYTHON_DISTRIBUTION_IDENTITIES[identity_key] = python_distribution_fixture_identity(executable.parent, "code-review-graph", version)
    original_load = runner._load
    runner._load = lambda path, name: resolver if Path(path).name == "provider_resolver.py" else original_load(path, name)
    cases = [
        ("build", {"status": "ok", "warnings": ["optional enrichment unavailable"]}, "", "Warning: optional enrichment unavailable", False),
        ("update", {"status": "partial", "errors": [{"file": "sample.py", "error": "parse failed"}]}, "", "", True),
        ("build", {"status": "ok", "errors": [{"file": "sample.py", "error": "parse failed"}]}, "", "", True),
        ("build", {"status": "partial", "postprocess_failed": True}, "", "", True),
        ("update", {"status": "ok", "postprocess_contended": True}, "", "", True),
        ("build", {"status": "ok"}, "Errors: 1", "", True),
        ("update", {"status": "ok"}, "", "Warning: 1 file(s) failed to parse and were not updated: sample.py", True),
        ("build", {"status": "error", "summary": "update failed"}, "", "", True),
        ("diff-impact", {"status": "partial", "nodes": [], "edges": []}, "", "", False),
    ]
    try:
        for index, (capability, raw, stdout, stderr, incomplete) in enumerate(cases):
            # The first success and following partial update share state, so
            # both a fresh index and invalidation of an existing one are tested.
            artifacts = root / ("shared-state" if index <= 1 else f"artifacts-{index}")
            executable.write_text(original_program + "\nimport sys\n" +
                f"Path(args.output).write_text({json.dumps(json.dumps(raw))}, encoding='utf-8')\n" +
                f"print({stdout!r})\nprint({stderr!r}, file=sys.stderr)\n", encoding="utf-8")
            digest = hashlib.sha256(executable.read_bytes()).hexdigest()
            manifest_path = managed / "provider-runtime.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["providers"][0]["executable_sha256"] = digest
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            receipt_path = executable.parent / "install-receipt.json"
            install_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            install_receipt["executable_sha256"] = digest
            receipt_path.write_text(json.dumps(install_receipt), encoding="utf-8")
            runtime = resolver.resolve_provider(install, "code-review-graph")
            checked = request("code-review-graph", capability, workspace, artifacts)
            checked["revision"] = {"base": "HEAD~1", "head": "WORKTREE"}
            checked["scope"] = {"include": [], "exclude": [], "no_touch": []}
            result = runner.run_provider(checked, runtime)
            receipt = result["receipt"]
            assert receipt["exit_code"] == 0, receipt
            if incomplete:
                assert receipt["status"] == "invalid-output" and receipt["freshness"] == "unknown", receipt
                assert result["candidate_bundle"] is None, result
                for sidecar in artifacts.glob("provider-state/code-review-graph/*/wuyong-provider-state.json"):
                    assert json.loads(sidecar.read_text(encoding="utf-8"))["status"] != "current"
            else:
                assert receipt["status"] == "success", receipt
                if capability == "build":
                    assert receipt["freshness"] == "current", receipt
                    sidecars = list(artifacts.glob("provider-state/code-review-graph/*/wuyong-provider-state.json"))
                    assert len(sidecars) == 1 and json.loads(sidecars[0].read_text())["status"] == "current"
    finally:
        runner._load = original_load
        resolver._PYTHON_DISTRIBUTION_IDENTITIES[identity_key] = audited_identity
    return len(cases)


def main() -> int:
    # All checked-in schemas remain machine-readable.
    for path in [*(HUB / "schemas").glob("*.json"), *(PROJECT_INTELLIGENCE / "schemas").glob("*.json")]:
        json.loads(path.read_text(encoding="utf-8"))
    catalog = load(HUB / "provider_catalog.py", "test_catalog")
    try:
        catalog._reject_commands({"install_command": "bad"})
        raise AssertionError("arbitrary command field was accepted")
    except catalog.CatalogError:
        pass
    resolver = load(HUB / "provider_resolver.py", "test_resolver")
    base = load(HUB / "adapters" / "base.py", "base")
    runner = load(HUB / "provider_runner.py", "test_runner")
    reported_background = type(
        "ReportedBackground",
        (),
        {"background_processes_started": True, "target_process_group": 731},
    )()
    reported_clean = type(
        "ReportedClean",
        (),
        {"background_processes_started": False, "target_process_group": 732},
    )()
    assert runner._contained_descendants_live(reported_background) is True
    assert runner._contained_descendants_live(reported_clean) is False
    with tempfile.TemporaryDirectory() as raw:
        temp = Path(raw).resolve(strict=True)
        crg_completion_checks = test_crg_completion(runner, resolver, temp / "crg-completion")
        codegraph_upgrade_checks = test_codegraph_upgrade(runner, temp / "codegraph-upgrade")
        (temp / "src").mkdir()
        (temp / "src" / "fixture.py").write_text("def fixture():\n    return 1\n", encoding="utf-8")
        install = temp / "install"
        install.mkdir()
        executable = create_runtime(install)
        resolved = resolver.resolve_provider(install, "codegraph", expected_version=locked_provider("codegraph")["version"], expected_adapter_version=locked_provider("codegraph")["adapter_version"])
        assert Path(resolved["executable"]) == executable.resolve()
        for identity_name in (
            "library_entry",
            "platform_package_manifest",
            "platform_launcher",
            "platform_cli_entry",
            "platform_kernel",
        ):
            identity_path = Path(resolved[identity_name])
            original_identity = identity_path.read_bytes()
            identity_path.write_bytes(original_identity + b"tampered")
            try:
                resolver.resolve_provider(install, "codegraph")
                raise AssertionError(f"tampered CodeGraph {identity_name} was accepted")
            except resolver.ResolutionError:
                pass
            finally:
                identity_path.write_bytes(original_identity)
        index_request = request("codegraph", "index", temp, temp / "index-argv")
        index_request["scope"] = {"include": [], "exclude": [], "no_touch": []}
        index_request_path = temp / "index-request.json"
        index_request_path.write_text(json.dumps(index_request), encoding="utf-8")
        native_index_runtime = {key: value for key, value in resolved.items() if key != "execution_protocol"}
        index_argv = runner._adapter("codegraph").build_argv(native_index_runtime, index_request_path, temp / "unused-index-output.json")
        assert Path(index_argv[0]) == Path(resolved["library_interpreter"]) and Path(index_argv[2]) == Path(resolved["library_entry"])
        manifest_path = install / ".wuyong-third-party" / "provider-runtime.json"
        manifest_original = manifest_path.read_text(encoding="utf-8")
        mismatched = json.loads(manifest_original)
        mismatched["providers"][0]["active_version"] = "totally-wrong"
        manifest_path.write_text(json.dumps(mismatched), encoding="utf-8")
        try:
            resolver.resolve_provider(install, "codegraph")
            raise AssertionError("runtime version outside the active lock was accepted")
        except resolver.ResolutionError:
            pass
        manifest_path.write_text(manifest_original, encoding="utf-8")
        mismatched = json.loads(manifest_original)
        mismatched["providers"][0]["library_interpreter_sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(mismatched), encoding="utf-8")
        try:
            resolver.resolve_provider(install, "codegraph")
            raise AssertionError("tampered CodeGraph library_interpreter identity was accepted")
        except resolver.ResolutionError:
            pass
        manifest_path.write_text(manifest_original, encoding="utf-8")
        graphify_install = temp / "graphify-install"
        graphify_install.mkdir()
        graphify_executable = create_runtime(graphify_install, "graphify")
        graphify_runtime_root = graphify_executable.parent
        graphify_version = locked_provider("graphify")["version"]
        graphify_identity_key = ("graphify", graphify_version)
        audited_identity = resolver._PYTHON_DISTRIBUTION_IDENTITIES[graphify_identity_key]
        resolver._PYTHON_DISTRIBUTION_IDENTITIES[graphify_identity_key] = python_distribution_fixture_identity(
            graphify_runtime_root, "graphify", graphify_version
        )
        graphify_payload = graphify_runtime_root / "venv" / "Lib" / "site-packages" / "graphify" / "payload.py"
        graphify_original = graphify_payload.read_bytes()
        try:
            resolved_graphify = resolver.resolve_provider(graphify_install, "graphify")
            assert resolved_graphify["distribution"] == "graphifyy"
            assert resolved_graphify["distribution_root"].endswith("graphify")
            previous_bytecode = os.environ.get("PYTHONDONTWRITEBYTECODE")
            bytecode_runner_load = runner._load
            os.environ["PYTHONDONTWRITEBYTECODE"] = "0"
            runner._load = lambda path, name: (
                resolver if Path(path).name == "provider_resolver.py" else bytecode_runner_load(path, name)
            )
            try:
                python_run = runner.run_provider(
                    request("graphify", "code-extraction", temp, temp / "python-bytecode-artifacts"),
                    resolved_graphify,
                )
                assert python_run["receipt"]["status"] == "success", python_run["receipt"]
                assert python_run["candidate_bundle"]["candidate_nodes"][0]["label"] == "Start acquisition"
                assert os.environ["PYTHONDONTWRITEBYTECODE"] == "0"
                python_run_dir = Path(python_run["run_dir"])
                assert not (python_run_dir / "tmp" / "pycache").exists()
                assert not list(python_run_dir.rglob("*.pyc"))
                assert not (graphify_runtime_root / "__pycache__").exists()
            finally:
                runner._load = bytecode_runner_load
                if previous_bytecode is None:
                    os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
                else:
                    os.environ["PYTHONDONTWRITEBYTECODE"] = previous_bytecode
            graphify_payload.write_bytes(graphify_original + b"# tampered\n")
            try:
                resolver.resolve_provider(graphify_install, "graphify")
                raise AssertionError("tampered Graphify site-packages payload was accepted")
            except resolver.ResolutionError as exc:
                assert "payload digest mismatch" in str(exc)
            graphify_artifacts = temp / "graphify-tampered-run"
            graphify_artifacts.mkdir()
            original_runner_load = runner._load
            runner._load = lambda path, name: (
                resolver if Path(path).name == "provider_resolver.py" else original_runner_load(path, name)
            )
            try:
                runner.run_provider(
                    request("graphify", "code-extraction", temp, graphify_artifacts),
                    resolved_graphify,
                )
                raise AssertionError("runner accepted a tampered Graphify distribution payload")
            except resolver.ResolutionError as exc:
                assert "payload digest mismatch" in str(exc)
            finally:
                runner._load = original_runner_load
        finally:
            graphify_payload.write_bytes(graphify_original)
            resolver._PYTHON_DISTRIBUTION_IDENTITIES[graphify_identity_key] = audited_identity
        # Prepared fake Providers can bypass the real distribution check only
        # under explicit test mode and only when the Manager-bound small-tree
        # identity remains exact.
        fixture_root = temp / "prepared-fixture-contract"
        fixture_root.mkdir()
        fixture_executable = fixture_root / "fixture.py"
        fixture_executable.write_text("print('fixture')\n", encoding="utf-8")
        fixture_marker = fixture_root / "provider-package.json"
        fixture_marker.write_text(
            json.dumps({
                "schema_version": "wuyong-prepared-provider/v1",
                "provider_id": "graphify",
                "version": graphify_version,
                "source_revision": "fixture-revision",
                "executable": "fixture.py",
                "interpreter": "python",
            }),
            encoding="utf-8",
        )
        fixture_receipt = {"detail": {"payload_identity": resolver._fixture_payload_identity(fixture_root)}}
        previous_test_mode = os.environ.pop("WUYONG_PROVIDER_TEST_MODE", None)
        try:
            assert resolver._checked_prepared_fixture(
                fixture_root, fixture_executable, "graphify", graphify_version, "fixture-revision", fixture_receipt
            ) is None
            os.environ["WUYONG_PROVIDER_TEST_MODE"] = "1"
            invalid_fixture_receipt = {"detail": {"payload_identity": {"manifest_digest": "sha256:wrong"}}}
            try:
                resolver._checked_prepared_fixture(
                    fixture_root, fixture_executable, "graphify", graphify_version, "fixture-revision", invalid_fixture_receipt
                )
                raise AssertionError("identity-mismatched prepared fixture bypassed Python distribution checks")
            except resolver.ResolutionError as exc:
                assert "payload identity mismatch" in str(exc)
            assert resolver._checked_prepared_fixture(
                fixture_root, fixture_executable, "graphify", graphify_version, "fixture-revision", fixture_receipt
            )["distribution"] == "test-fixture"
        finally:
            if previous_test_mode is None:
                os.environ.pop("WUYONG_PROVIDER_TEST_MODE", None)
            else:
                os.environ["WUYONG_PROVIDER_TEST_MODE"] = previous_test_mode
        cli = REPO / "wuyong-task-wizard" / "scripts" / "provider_cli.py"
        listed = subprocess.run([sys.executable, str(cli), "--install-root", str(install), "list"], text=True, encoding="utf-8", capture_output=True, check=False)
        assert listed.returncode == 0 and json.loads(listed.stdout)["providers"][0]["id"] == "codegraph"
        resolved_cli = subprocess.run([sys.executable, str(cli), "--install-root", str(install), "resolve", "codegraph"], text=True, encoding="utf-8", capture_output=True, check=False)
        assert resolved_cli.returncode == 0 and json.loads(resolved_cli.stdout)["provider"]["resolution"] == "managed"
        # A managed manifest blocks silent fallback to global PATH/override.
        try:
            resolver.resolve_provider(install, "graphify", development_override={"provider_id": "graphify", "runtime_root": str(temp), "executable": str(executable)})
            raise AssertionError("managed absence fell back to override")
        except resolver.ResolutionError:
            pass
        unsafe = request("codegraph", "status", temp, temp / "unsafe")
        unsafe["scope"]["include"] = ["../escape"]
        try:
            base.validate_request(unsafe, "codegraph")
            raise AssertionError("path traversal was accepted")
        except base.AdapterError:
            pass
        unsafe_option = request("archify", "validate", temp, temp / "unsafe-option")
        unsafe_option["provider_options"] = {"diagram_type": "architecture", "input_path": "vendor/secret.json", "output_path": "../escape.html"}
        try:
            base.validate_request(unsafe_option, "archify")
            raise AssertionError("no_touch/output traversal was accepted")
        except base.AdapterError:
            pass
        unsafe_artifact = request("graphify", "code-extraction", temp, temp / "vendor" / "artifacts")
        try:
            base.validate_request(unsafe_artifact, "graphify")
            raise AssertionError("artifact_root overlapping no_touch was accepted")
        except base.AdapterError:
            pass
        unsafe_git_artifact = request("graphify", "code-extraction", temp, temp / ".git" / "provider-artifacts")
        try:
            base.validate_request(unsafe_git_artifact, "graphify")
            raise AssertionError("artifact_root inside Git metadata was accepted")
        except base.AdapterError:
            pass
        missing_revision = request("codegraph", "status", temp, temp / "missing-revision")
        missing_revision.pop("revision")
        try:
            base.validate_request(missing_revision, "codegraph")
            raise AssertionError("stateful Provider request without a revision was accepted")
        except base.AdapterError:
            pass
        oversized_query = request("codegraph", "impact", temp, temp / "oversized-query")
        oversized_query["provider_options"] = {"query": "x" * 4097}
        try:
            base.validate_request(oversized_query, "codegraph")
            raise AssertionError("oversized provider option was accepted")
        except base.AdapterError:
            pass
        codegraph_scope = request("codegraph", "file-structure", temp, temp / "unsafe-codegraph")
        codegraph_scope["scope"] = {"include": [], "exclude": [], "no_touch": ["src/secret"]}
        codegraph_scope["provider_options"] = {"path": "src"}
        codegraph_request = temp / "codegraph-scope.json"
        codegraph_request.write_text(json.dumps(codegraph_scope), encoding="utf-8")
        try:
            runner._adapter("codegraph").build_argv({"executable": str(executable), "interpreter": sys.executable, "runtime_root": str(executable.parent)}, codegraph_request, temp / "unused.json")
            raise AssertionError("CodeGraph file query accepted a no_touch scope it cannot enforce")
        except base.AdapterError:
            pass
        graphify_document = request("graphify", "document-extraction", temp, temp / "offline-doc")
        graphify_request = temp / "graphify-document.json"
        graphify_request.write_text(json.dumps(graphify_document), encoding="utf-8")
        graphify_document_argv = runner._adapter("graphify").build_argv(
            {"executable": str(executable), "interpreter": sys.executable, "provider_state_root": str(temp / "graphify-state")},
            graphify_request,
            temp / "unused-doc.json",
        )
        assert Path(graphify_document_argv[1]).name == "graphify_document_bridge.py"
        assert graphify_document_argv[2:5:2] == ["--request", "--output"]
        assert not ({"install", "upgrade", "daemon", "watch", "mcp"} & {item.casefold() for item in graphify_document_argv})
        native_cases = [
            ("graphify", "code-extraction", {}),
            ("code-review-graph", "diff-impact", {}),
            ("codegraph", "impact", {"query": "Service.start"}),
            ("archify", "deliver", {"diagram_type": "architecture", "input_path": "diagram.json", "output_path": "out.html"}),
        ]
        for index, (provider_id, capability, options) in enumerate(native_cases):
            native_request = request(provider_id, capability, temp, temp / f"native-{index}")
            if provider_id in {"code-review-graph", "codegraph"}:
                native_request["scope"] = {"include": [], "exclude": [], "no_touch": []}
            if options:
                native_request["provider_options"] = options
            request_path = temp / f"native-request-{index}.json"
            request_path.write_text(json.dumps(native_request), encoding="utf-8")
            native_runtime = {"executable": str(executable), "interpreter": sys.executable, "provider_state_root": str(temp / f"native-state-{index}")}
            argv = runner._adapter(provider_id).build_argv(native_runtime, request_path, temp / f"native-output-{index}.json")
            assert not ({"install", "upgrade", "daemon", "watch", "mcp"} & {item.casefold() for item in argv})
            if provider_id == "archify":
                assert str(temp / "native-3" / "out.html") in argv
        success = runner.run_provider(request("codegraph", "node-source", temp, temp / "artifacts-success"), resolved)
        assert success["receipt"]["status"] == "success"
        node = success["candidate_bundle"]["candidate_nodes"][0]
        assert node["wuyong_status"] == "candidate" and node["confidence_ceiling"] == "possible"
        assert success["candidate_bundle"]["candidate_communities"][0]["auto_admit"] is False
        non_git_producer_request = request("codegraph", "index", temp, temp / "artifacts-non-git-producer")
        non_git_producer_request["revision"] = {"base": "", "head": "WORKTREE"}
        non_git_producer = runner.run_provider(non_git_producer_request, resolved)
        assert non_git_producer["receipt"]["status"] == "success" and non_git_producer["receipt"]["freshness"] == "current", non_git_producer["receipt"]
        assert non_git_producer["receipt"]["observed_revision"].startswith("worktree:"), non_git_producer["receipt"]
        produced_state = json.loads((temp / ".codegraph-wuyong" / "wuyong-provider-state.json").read_text(encoding="utf-8"))
        assert produced_state["status"] == "current" and produced_state["observed_revision"] == non_git_producer["receipt"]["observed_revision"]
        non_git_consumer_request = request("codegraph", "node-source", temp, temp / "artifacts-non-git-consumer")
        non_git_consumer_request["revision"] = {"base": "", "head": "WORKTREE"}
        non_git_consumer = runner.run_provider(non_git_consumer_request, resolved)
        assert non_git_consumer["receipt"]["status"] == "success" and non_git_consumer["receipt"]["freshness"] == "current", non_git_consumer["receipt"]
        assert non_git_consumer["receipt"]["observed_revision"] == non_git_producer["receipt"]["observed_revision"]
        code_candidate_adapter = load(REPO / "wuyong-code-map" / "scripts" / "provider_candidate_adapter.py", "test_code_candidate_adapter")
        observed_receipt = dict(success["receipt"], freshness="current", observed_revision="b")
        adapted = code_candidate_adapter.adapt(success["candidate_bundle"], observed_receipt, code_revision="b")
        assert adapted["candidate_only"] is True and adapted["candidates"][0]["verification_status"] == "unverified"
        tampered_bundle = json.loads(json.dumps(success["candidate_bundle"]))
        tampered_bundle["candidate_nodes"][0]["label"] = "tampered"
        try:
            code_candidate_adapter.adapt(tampered_bundle, observed_receipt, code_revision="b")
            raise AssertionError("candidate bundle content was not bound to its receipt")
        except ValueError:
            pass
        handshake_receipt = {**observed_receipt, "capability": "handshake"}
        try:
            code_candidate_adapter.adapt(success["candidate_bundle"], handshake_receipt, code_revision="b")
            raise AssertionError("handshake receipt supplied Code Map candidates")
        except ValueError:
            pass
        malicious_receipt = {**observed_receipt, "background_processes_started": True}
        try:
            code_candidate_adapter.adapt(success["candidate_bundle"], malicious_receipt, code_revision="b")
            raise AssertionError("background provider receipt was adopted")
        except ValueError:
            pass
        forged_bundle = json.loads(json.dumps(success["candidate_bundle"]))
        forged_bundle["candidate_nodes"][0]["verification_status"] = "verified"
        try:
            code_candidate_adapter.adapt(forged_bundle, observed_receipt, code_revision="b")
            raise AssertionError("forged nested candidate authority was adopted")
        except ValueError:
            pass
        duplicate_bundle = dict(success["candidate_bundle"])
        duplicate_bundle["evidence_observations"] = [*duplicate_bundle["evidence_observations"], dict(duplicate_bundle["evidence_observations"][0])]
        try:
            code_candidate_adapter.adapt(duplicate_bundle, observed_receipt, code_revision="b")
            raise AssertionError("duplicated provider evidence identity was adopted")
        except ValueError:
            pass
        stale_receipt = dict(success["receipt"], freshness="stale", observed_revision="b")
        try:
            code_candidate_adapter.adapt(success["candidate_bundle"], stale_receipt, code_revision="b")
            raise AssertionError("stale provider result was accepted")
        except ValueError:
            pass
        malformed = runner.run_provider(request("codegraph", "callers", temp, temp / "artifacts-malformed"), resolved)
        assert malformed["receipt"]["status"] == "invalid-output"
        truncated = runner.run_provider(request("codegraph", "status", temp, temp / "artifacts-truncated", maximum=1024), resolved)
        assert truncated["receipt"]["truncated"] is True
        truncated_dir = Path(truncated["run_dir"])
        assert (truncated_dir / "stdout.txt").stat().st_size + (truncated_dir / "stderr.txt").stat().st_size <= 1024
        timeout = runner.run_provider(request("codegraph", "symbol-search", temp, temp / "artifacts-timeout", timeout=1), resolved)
        assert timeout["receipt"]["status"] == "timeout"
        background_executable = executable.parent / "fake_background_provider.cjs"
        background_executable.write_bytes((HERE / "fixtures" / "fake_background_provider.cjs").read_bytes())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["providers"][0]["executable"] = str(background_executable.relative_to(install / ".wuyong-third-party"))
        manifest["providers"][0]["executable_sha256"] = hashlib.sha256(background_executable.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        receipt_path = executable.parent / "install-receipt.json"
        receipt_payload = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt_payload["executable_sha256"] = hashlib.sha256(background_executable.read_bytes()).hexdigest()
        receipt_path.write_text(json.dumps(receipt_payload), encoding="utf-8")
        background_runtime = resolver.resolve_provider(install, "codegraph")
        background = runner.run_provider(request("codegraph", "handshake", temp, temp / "artifacts-background"), background_runtime)
        assert background["receipt"]["status"] == "failed" and background["receipt"]["background_processes_started"] is True, background["receipt"]
        closed_background_executable = executable.parent / "fake_closed_stdio_background_provider.cjs"
        closed_background_executable.write_bytes((HERE / "fixtures" / "fake_closed_stdio_background_provider.cjs").read_bytes())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["providers"][0]["executable"] = str(closed_background_executable.relative_to(install / ".wuyong-third-party"))
        manifest["providers"][0]["executable_sha256"] = hashlib.sha256(closed_background_executable.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        receipt_payload = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt_payload["executable_sha256"] = hashlib.sha256(closed_background_executable.read_bytes()).hexdigest()
        receipt_path.write_text(json.dumps(receipt_payload), encoding="utf-8")
        closed_background_runtime = resolver.resolve_provider(install, "codegraph")
        closed_background = runner.run_provider(request("codegraph", "handshake", temp, temp / "artifacts-closed-background"), closed_background_runtime)
        assert closed_background["receipt"]["status"] == "failed", closed_background["receipt"]
        assert closed_background["receipt"]["background_processes_started"] is True, closed_background["receipt"]
        assert any("contained background descendant" in warning for warning in closed_background["receipt"]["warnings"]), closed_background["receipt"]
        closed_child_pid = int((Path(closed_background["run_dir"]) / "closed-child.pid").read_text(encoding="utf-8"))
        for _ in range(60):
            if not process_is_live(closed_child_pid):
                break
            time.sleep(0.05)
        assert not process_is_live(closed_child_pid), f"closed-stdio Provider descendant survived: {closed_child_pid}"
        # Historical Archify location is accepted only with identity receipt.
        legacy_install = temp / "legacy"
        legacy = legacy_install / ".wuyong-third-party" / "archify"
        shutil.copytree(REPO / "3rd-project" / "archify", legacy)
        shutil.copy2(REPO / "3rd-project" / "archify.upstream.json", legacy.parent / "archify.upstream.json")
        assert resolver.resolve_provider(legacy_install, "archify")["resolution"] == "legacy-managed"
        abandoned_root, abandoned_failure = create_abandoned_verification_diagnostic(legacy_install)
        assert resolver.resolve_provider(legacy_install, "archify")["resolution"] == "legacy-managed"
        abandoned_marker = abandoned_root / ".wuyong-provider-transaction.json"
        marker_bytes = abandoned_marker.read_bytes()
        marker = json.loads(marker_bytes)
        marker["provider_verification_intent"]["phase"] = "running"
        abandoned_marker.write_text(json.dumps(marker, sort_keys=True), encoding="utf-8")
        try:
            resolver.resolve_provider(legacy_install, "archify")
            raise AssertionError("tampered abandoned Provider diagnostic was ignored")
        except resolver.ResolutionError as exc:
            assert "managed Provider candidate is incomplete" in str(exc)
        abandoned_marker.write_bytes(marker_bytes)
        failure_bytes = abandoned_failure.read_bytes()
        abandoned_failure.write_bytes(failure_bytes + b"tampered")
        try:
            resolver.resolve_provider(legacy_install, "archify")
            raise AssertionError("identity-mismatched Provider failure receipt was ignored")
        except resolver.ResolutionError as exc:
            assert "managed Provider candidate is incomplete" in str(exc)
        abandoned_failure.write_bytes(failure_bytes)
        assert resolver.resolve_provider(legacy_install, "archify")["resolution"] == "legacy-managed"
        shutil.rmtree(abandoned_root)
        abandoned_failure.unlink()
        # Any new Provider Manager footprint makes a missing runtime manifest
        # an incomplete atomic bundle.  It must not be hidden by the otherwise
        # valid historical Archify installation.
        new_style_footprints = [
            (legacy.parent / "providers", True),
            (legacy / ".wuyong-provider-receipt.json", False),
            (legacy.parent / "metadata", True),
            (legacy.parent / ".provider-install.lock", True),
            (legacy.parent / ".transaction-interrupted", True),
        ]
        for footprint, directory in new_style_footprints:
            if directory:
                footprint.mkdir(parents=True)
            else:
                footprint.write_text("{}\n", encoding="utf-8")
            try:
                resolver.resolve_provider(legacy_install, "archify")
                raise AssertionError(
                    f"new managed footprint was masked by legacy Archify: {footprint}"
                )
            except resolver.ResolutionError as exc:
                assert "managed Provider candidate is incomplete" in str(exc)
            finally:
                if directory:
                    footprint.rmdir()
                else:
                    footprint.unlink()
        # A broken manifest must be observed through lexists and fail closed.
        broken_manifest = legacy.parent / "provider-runtime.json"
        try:
            os.symlink(legacy.parent / "missing-runtime-target.json", broken_manifest)
        except OSError:
            pass
        else:
            try:
                resolver.resolve_provider(legacy_install, "archify")
                raise AssertionError("broken managed runtime link was masked by legacy Archify")
            except resolver.ResolutionError:
                pass
            finally:
                broken_manifest.unlink()
        assert resolver.resolve_provider(legacy_install, "archify")["resolution"] == "legacy-managed"
        # Half-installed runtime and missing integrity manifest fail closed.
        (legacy.parent / "archify.upstream.json").unlink()
        try:
            resolver.resolve_provider(legacy_install, "archify")
            raise AssertionError("incomplete legacy runtime was accepted")
        except resolver.ResolutionError:
            pass
        # Real provider output shapes remain candidates and retain truncation.
        codegraph_adapter = runner._adapter("codegraph")
        query_output = codegraph_adapter.collect_output({"capability": "symbol-search"}, temp / "unused", json.dumps([{"node": {"id": "n1", "name": "start", "filePath": "src/a.py"}, "score": 0.9}]), temp)
        query_bundle = codegraph_adapter.normalize("receipt:cg", query_output)
        assert query_bundle["candidate_nodes"][0]["provider_node_id"] == "n1" and query_bundle["candidate_nodes"][0]["file_path"] == "src/a.py"
        callers_bundle = codegraph_adapter.normalize("receipt:cg", {"symbol": "target", "callers": [{"name": "caller", "filePath": "src/a.py", "startLine": 3}]})
        assert callers_bundle["candidate_nodes"][0]["provider_node_id"] and callers_bundle["candidate_edges"]
        impact_bundle = codegraph_adapter.normalize("receipt:cg", {"affected": [{"name": "affected", "filePath": "src/a.py", "startLine": 4}], "risk_score": 0.9})
        assert impact_bundle["candidate_impacts"][0]["file_path"] == "src/a.py" and impact_bundle["candidate_impacts"][0]["provider_risk_score"] == 0.9
        crg_adapter = runner._adapter("code-review-graph")
        crg_bundle = crg_adapter.normalize("receipt:crg", {"changed_functions": [{"name": "changed", "file_path": "src/a.py"}], "affected_flows": [{"name": "flow"}], "review_priorities": [{"name": "priority"}], "risk_score": 0.8, "functions_truncated": True})
        assert crg_bundle["candidate_nodes"] and len(crg_bundle["candidate_impacts"]) == 3 and runner._provider_reported_truncation(crg_bundle["truncation"])
        assert runner._provider_reported_truncation({"shown": 1, "total": 2}) is True
        raw_boundary = base.normalize_bundle("graphify", "receipt:bound", {"nodes": [{"id": "n", "status": "verified", "verification_status": "verified"}], "evidence_observations": [{"id": "raw", "provider_receipt_id": "forged"}]})
        assert raw_boundary["candidate_nodes"][0]["wuyong_status"] == "candidate" and raw_boundary["evidence_observations"][0]["provider_receipt_id"] == "receipt:bound"
        raw_ranked = base.normalize_bundle("graphify", "receipt:ranked", {"impacts": [{"id": "i", "confidence": "verified", "risk_score": 1.0}]})
        assert "confidence" not in raw_ranked["candidate_impacts"][0] and raw_ranked["candidate_impacts"][0]["provider_raw_confidence"] == "verified" and raw_ranked["candidate_impacts"][0]["provider_raw_risk_score"] == 1.0
        deduplicated = base.normalize_bundle("graphify", "receipt:duplicate", {"nodes": [{"id": "n"}, {"id": "n"}]})
        assert len(deduplicated["candidate_nodes"]) == 1 and deduplicated["normalization_warnings"]
        try:
            base.normalize_bundle("graphify", "receipt:collision", {"nodes": [{"id": "n", "label": "one"}, {"id": "n", "label": "two"}]})
            raise AssertionError("provider-local identity collision was accepted")
        except ValueError:
            pass
        try:
            base.normalize_bundle("graphify", "receipt:malformed", {"nodes": {"id": "not-an-array"}})
            raise AssertionError("malformed provider output shape was accepted")
        except ValueError:
            pass
        camel_path_bundle = {"candidate_nodes": [{"filePath": "../escape.py"}], "candidate_edges": [], "candidate_impacts": [], "candidate_test_gaps": [], "candidate_code_business_links": []}
        try:
            runner._validate_candidate_paths(camel_path_bundle, base.validate_request(request("graphify", "code-extraction", temp, temp / "camel-path"), "graphify"))
            raise AssertionError("camelCase candidate path traversal was accepted")
        except ValueError:
            pass
        path_workspace = temp / "candidate-path-workspace"
        (path_workspace / "src").mkdir(parents=True)
        (path_workspace / "vendor").mkdir()
        source_candidate = path_workspace / "src" / "source.md"
        target_candidate = path_workspace / "src" / "target.md"
        protected_candidate = path_workspace / "vendor" / "protected.md"
        outside_candidate = temp / "outside-target.md"
        for path in (source_candidate, target_candidate, protected_candidate, outside_candidate):
            path.write_text("fixture\n", encoding="utf-8")
        candidate_request = request(
            "graphify", "document-extraction", path_workspace, temp / "candidate-path-artifacts"
        )
        candidate_request["scope"] = {"include": ["src"], "exclude": [], "no_touch": ["vendor"]}
        checked_candidate_request = base.validate_request(candidate_request, "graphify")
        runner._validate_candidate_paths(
            {"candidate_edges": [{"source_file": str(source_candidate), "target_file": str(target_candidate)}]},
            checked_candidate_request,
        )
        nested_scope_request = request(
            "graphify", "document-extraction", path_workspace, temp / "nested-candidate-path-artifacts"
        )
        nested_scope_request["scope"] = {"include": [], "exclude": [], "no_touch": ["vendor"]}
        checked_nested_scope_request = base.validate_request(nested_scope_request, "graphify")
        for reference in (
            {"workspace_relative_path": "../outside-target.md", "locator": "L1"},
            {"workspace_relative_path": "vendor/protected.md", "locator": "L1"},
            {"workspaceRelativePath": "../outside-target.md", "locator": "L1"},
        ):
            try:
                runner._validate_candidate_paths(
                    {"candidate_nodes": [{"source_file": str(source_candidate), "source_reference": reference}]},
                    checked_nested_scope_request,
                )
                raise AssertionError("unsafe nested source_reference path was accepted")
            except (ValueError, runner.ProviderRunError):
                pass
        for bad_target, label in (
            (str(outside_candidate), "outside-workspace"),
            (str(protected_candidate), "no_touch"),
        ):
            try:
                runner._validate_candidate_paths(
                    {"candidate_edges": [{"source_file": str(source_candidate), "target_file": bad_target}]},
                    checked_candidate_request,
                )
                raise AssertionError(f"{label} Graphify target_file was accepted")
            except (ValueError, runner.ProviderRunError):
                pass
        linked_target = path_workspace / "src" / "linked-target.md"
        try:
            os.symlink(outside_candidate, linked_target)
        except OSError:
            pass
        else:
            try:
                runner._validate_candidate_paths(
                    {"candidate_edges": [{"source_file": str(source_candidate), "target_file": str(linked_target)}]},
                    checked_candidate_request,
                )
                raise AssertionError("indirect Graphify target_file was accepted")
            except (ValueError, runner.ProviderRunError):
                pass
            finally:
                # This negative candidate-path fixture must not become an
                # unrelated document input for the later byte-budget checks.
                assert linked_target.is_symlink()
                linked_target.unlink()
        path_bounded_bundle = {
            "candidate_nodes": [],
            "candidate_edges": [{
                "source_file": str(source_candidate),
                "target_file": str(target_candidate),
                "source_reference": {"workspace_relative_path": "src/source.md", "locator": "L1"},
            }],
            "candidate_impacts": [],
            "candidate_test_gaps": [],
            "candidate_communities": [],
            "candidate_code_business_links": [],
            "evidence_observations": [],
        }
        path_truncated, _ = runner._bound_candidate_bundle(
            path_bounded_bundle, {"max_files": 1, "max_nodes": 100}, path_workspace
        )
        assert path_truncated and path_bounded_bundle["truncation"]["source_files"] == {
            "shown": 1,
            "total": 2,
            "truncated": True,
        }
        try:
            runner._validate_candidate_paths(
                {"candidate_nodes": [{"target_file": {"path": "src/target.md"}}]},
                checked_candidate_request,
            )
            raise AssertionError("non-string candidate path field was accepted")
        except ValueError:
            pass
        document_bridge = load(
            HUB / "adapters" / "graphify_document_bridge.py", "test_graphify_document_input_budget"
        )
        oversized_document = path_workspace / "src" / "oversized.md"
        original_document_limit = document_bridge.MAX_DOCUMENT_INPUT_BYTES
        document_bridge.MAX_DOCUMENT_INPUT_BYTES = 64
        try:
            oversized_document.write_bytes(b"x" * 65)
            try:
                list(document_bridge._iter_documents(checked_candidate_request))
                raise AssertionError("oversized Markdown input reached Graphify parsing")
            except ValueError as exc:
                assert "byte limit=64" in str(exc)
            oversized_document.write_bytes(b"x" * 64)
            assert oversized_document.resolve(strict=True) in list(
                document_bridge._iter_documents(checked_candidate_request)
            )
        finally:
            document_bridge.MAX_DOCUMENT_INPUT_BYTES = original_document_limit
        (temp / "src" / "second.py").write_text("x = 1\n", encoding="utf-8")
        bounded = request("graphify", "code-extraction", temp, temp / "bounded-input")
        bounded["limits"]["max_files"] = 1
        try:
            runner._bounded_input_files(bounded, "graphify", "code-extraction")
            raise AssertionError("provider input exceeding max_files was accepted")
        except runner.ProviderRunError:
            pass
        (temp / "src" / "second.py").unlink()
        state_root = temp / "state-test"
        state_root.mkdir()
        state_sidecar = state_root / "wuyong-provider-state.json"
        state_expected = runner._state_binding(request("codegraph", "status", temp, temp / "state-artifacts"), resolved, "1.0.0", "WORKTREE", "dirty-untracked", "sha256:test")
        different_base = request("codegraph", "status", temp, temp / "state-artifacts")
        different_base["revision"]["base"] = "different-review-base"
        assert runner._state_binding(different_base, resolved, "1.0.0", "WORKTREE", "dirty-untracked", "sha256:test") == state_expected
        runner._write_state_sidecar(state_sidecar, state_expected, state_root)
        runner._check_state_ownership(state_sidecar, state_expected, state_root)
        runner._check_state_sidecar(state_sidecar, state_expected, state_root)
        try:
            runner._check_state_sidecar(state_sidecar, {**state_expected, "workspace_fingerprint": "sha256:changed"}, state_root)
            raise AssertionError("stale provider index sidecar was accepted")
        except runner.ProviderRunError:
            pass
        runner._write_state_sidecar(state_sidecar, {**state_expected, "status": "building"}, state_root)
        try:
            runner._check_state_sidecar(state_sidecar, state_expected, state_root)
            raise AssertionError("incomplete producer state was accepted by a consumer")
        except runner.ProviderRunError:
            pass
        outside_diagram = temp / "outside.html"
        outside_diagram.write_text("outside", encoding="utf-8")
        diagram_root = temp / "diagram-artifacts"
        diagram_run = diagram_root / "providers" / "archify" / "run"
        diagram_run.mkdir(parents=True)
        try:
            runner._validated_diagram_artifacts({"diagram_artifacts": [{"path": str(outside_diagram)}]}, diagram_run, diagram_root, 1024)
            raise AssertionError("Archify artifact outside artifact_root was accepted")
        except ValueError:
            pass
        archify_adapter = runner._adapter("archify")
        archify_handshake = request("archify", "handshake", temp, diagram_root)
        handshake_request_path = temp / "archify-handshake.json"
        handshake_request_path.write_text(json.dumps(archify_handshake), encoding="utf-8")
        handshake_argv = archify_adapter.build_argv({"executable": str(executable), "interpreter": "node"}, handshake_request_path, temp / "unused")
        assert handshake_argv == ["node", str(executable), "doctor"]
        guide_raw = {"mode": "recommendation", "confidence": "medium", "scenario": "architecture"}
        guide_bundle = archify_adapter.normalize("receipt:guide", guide_raw)
        assert guide_bundle["provider_confidence"] == [{"kind": "scenario-recommendation", "value": "medium"}]
        assert guide_bundle["guide_result"] == guide_raw and guide_bundle["candidate_nodes"] == []
        compare_output = diagram_root / "delta.html"
        compare_receipt = diagram_root / "delta.receipt.json"
        compare_output.write_text("<html></html>", encoding="utf-8")
        compare_receipt.write_text("{}", encoding="utf-8")
        compare_request = request("archify", "compare", temp, diagram_root)
        compare_request["provider_options"] = {"base_path": "src/base.json", "head_path": "src/head.json", "output_path": "delta.html"}
        compare_raw = archify_adapter.collect_output(compare_request, temp / "unused", json.dumps({"artifact": {"sha256": "x", "bytes": 13}}), temp)
        compare_bundle = archify_adapter.normalize("receipt:archify", compare_raw)
        assert {item["path"] for item in compare_bundle["diagram_artifacts"]} == {str(compare_output), str(compare_receipt)}
        visual_input = diagram_root / "view.html"
        visual_input.write_text("<html></html>", encoding="utf-8")
        visual_receipt = diagram_root / "view.visual-check.json"
        visual_contact = diagram_root / "view.visual-check.html"
        visual_capture = diagram_root / "view.visual-check.1280x720.light.png"
        for path in (visual_receipt, visual_contact, visual_capture):
            path.write_bytes(b"x")
        visual_request = request("archify", "visual-check", temp, diagram_root)
        visual_request["provider_options"] = {"input_path": "view.html"}
        visual_raw = {"artifact": {"path": str(visual_input)}, "sidecars": {"receipt": visual_receipt.name}, "captures": {"contactSheet": visual_contact.name, "screenshots": [{"file": visual_capture.name}]}}
        visual_collected = archify_adapter.collect_output(visual_request, temp / "unused", json.dumps(visual_raw), temp)
        visual_bundle = archify_adapter.normalize("receipt:visual", visual_collected)
        assert len(visual_bundle["diagram_artifacts"]) == 3
    freshness = load(PROJECT_INTELLIGENCE / "freshness.py", "test_freshness")
    assert freshness.evaluate({"code_observation_revision": "old"}, current_code_revision="new")["freshness"] == "stale"
    assert freshness.evaluate({"code_observation_revision": "r1", "status": "verified"}, current_code_revision="r1")["status"] == "review_required"
    linker = load(PROJECT_INTELLIGENCE / "semantic_linker.py", "test_semantic_linker")
    links = linker.link_candidates([{"id": "biz", "label": "start acquisition", "evidence_ids": ["business-evidence"], "claim_id": "claim"}], [{"id": "code", "label": "start acquisition", "evidence_refs": ["code-evidence"]}], code_revision="r1")
    assert links[0]["status"] == "review_required"
    selector = load(HUB / "provider_selector.py", "test_selector")
    assert selector.select("diff-impact", {"code-review-graph": {}, "codegraph": {}})["secondary"] == "codegraph"
    assert selector.select("document-extraction", {"graphify": {}})["primary"] == "graphify"
    assert selector.select("document-extraction", {})["status"] == "unavailable"
    graphify_adapter = load(HUB / "adapters" / "graphify_adapter.py", "test_graphify_capability_profile")
    provider_catalog = json.loads((REPO / "external-projects" / "provider-catalog.json").read_text(encoding="utf-8"))
    graphify_catalog = next(row for row in provider_catalog["providers"] if row["id"] == "graphify")
    graphify_contract = graphify_catalog["capability_contract"]
    assert set(graphify_contract["required_offline"]) == graphify_adapter.REQUIRED_OFFLINE_CAPABILITIES
    assert {
        row["id"] for row in graphify_contract["optional_separately_authorized"]
    } == graphify_adapter.OPTIONAL_SEPARATELY_AUTHORIZED_CAPABILITIES
    provider_e2e = load(REPO / "scripts" / "provider_e2e.py", "test_provider_e2e_installed_hub")
    with tempfile.TemporaryDirectory() as installed_raw:
        installed_root = Path(installed_raw)
        installed_hub = installed_root / "wuyong-task-wizard" / "internal-runtime" / "provider-hub"
        (installed_hub / "adapters").mkdir(parents=True)
        (installed_hub / "provider_resolver.py").write_text("ORIGIN = 'installed'\n", encoding="utf-8")
        (installed_hub / "provider_runner.py").write_text("ORIGIN = 'installed'\n", encoding="utf-8")
        (installed_hub / "adapters" / "graphify_adapter.py").write_text("# installed fixture\n", encoding="utf-8")
        (installed_hub / "adapters" / "graphify_document_bridge.py").write_text("# installed fixture\n", encoding="utf-8")
        assert provider_e2e._installed_hub(installed_root) == installed_hub.resolve(strict=True)
        installed_module = provider_e2e._load(
            installed_hub, "provider_resolver.py", "test_installed_resolver_origin"
        )
        assert installed_module.ORIGIN == "installed"
        missing_install = installed_root / "missing-install"
        try:
            provider_e2e._installed_hub(missing_install)
            raise AssertionError("Provider E2E fell back to the repository Hub")
        except RuntimeError:
            pass
        indirect_install = installed_root / "indirect-install"
        try:
            os.symlink(installed_root, indirect_install, target_is_directory=True)
        except OSError:
            pass
        else:
            try:
                provider_e2e._installed_hub(indirect_install)
                raise AssertionError("Provider E2E accepted an indirect installed Skill root")
            except RuntimeError:
                pass
    composite = load(PROJECT_INTELLIGENCE / "composite_projection.py", "test_composite")
    ir = composite._load_ir()
    code_graph = ir.GraphDocument(graph_id="code", namespace="code", graph_kind="code").to_dict()
    business_graph = ir.GraphDocument(graph_id="business", namespace="business", graph_kind="business").to_dict()
    projection = composite.build_projection(code_graph, business_graph, links)
    assert projection["non_authoritative"] is True and len(projection["sources"]) == 2
    stale_projection = composite.build_projection(code_graph, business_graph, [{**links[0], "status": "admitted", "code_observation_revision": "old"}])
    assert stale_projection["links"][0]["status"] == "review_required" and stale_projection["links"][0]["freshness"] == "stale"
    stale_business_projection = composite.build_projection(code_graph, business_graph, [{**links[0], "status": "admitted", "code_observation_revision": code_graph["revision"], "business_observation_revision": "old"}])
    assert stale_business_projection["links"][0]["status"] == "review_required" and stale_business_projection["links"][0]["freshness"] == "stale"
    admission = load(REPO / "wuyong-business-map" / "scripts" / "code_business_link_admission.py", "test_admission")
    candidate = {"relationship_id": "x", "type": "implemented_by", "from": {"map": "business-map", "id": "biz"}, "to": {"map": "code-map", "id": "code"}, "claim_id": "claim", "evidence_ids": ["business-evidence", "code-evidence"], "code_observation_revision": "r1", "freshness": "current", "status": "candidate", "provider_confidence": 0.99}
    checks = {"schema_version": "wuyong-code-business-admission-checks/v1", "relationship_id": "x", "code_revision": "r1", "candidate_digest": admission.candidate_digest(candidate), "results": {"identity": "pass", "ontology": "pass", "source": "pass", "conflict": "pass", "evidence": "pass"}, "evidence_sides": {"business-evidence": "business", "code-evidence": "code"}, "manual_review_completed": True}
    assert admission.decide(candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"})["decision"] == "REVIEW_REQUIRED"
    assert admission.decide({**candidate, "relationship_id": ""}, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"})["decision"] == "REJECT"
    assert admission.decide({**candidate, "status": "verified"}, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"})["decision"] == "REJECT"
    admitted = admission.decide(candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, admission_checks=checks)
    assert admitted["decision"] == "ADMIT" and admitted["relationship"]["status"] == "admitted"
    mutated_candidate = {**candidate, "type": "tested_by"}
    assert admission.decide(mutated_candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, admission_checks=checks)["decision"] == "REVIEW_REQUIRED"
    injected_candidate = {**candidate, "arbitrary_authority": {"verification_status": "verified"}, "provider_receipt_ids": ["forged:verified-receipt"]}
    assert admission.decide(injected_candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, admission_checks=checks)["decision"] == "REJECT"
    receipt_injected_candidate = {**candidate, "provider_receipt_ids": ["forged:verified-receipt"]}
    assert admission.decide(receipt_injected_candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, admission_checks=checks)["decision"] == "REVIEW_REQUIRED"
    candidate["code_observation_revision"] = "old"
    assert admission.decide(candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, admission_checks=checks)["decision"] == "REVIEW_REQUIRED"
    candidate["code_observation_revision"] = "r1"
    conflict = {"relationship_id": "old-link", "type": "implemented_by", "from": {"map": "business-map", "id": "biz"}, "to": {"map": "code-map", "id": "old-code"}, "status": "admitted"}
    assert admission.decide(candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, existing_links=[conflict], admission_checks=checks)["decision"] == "CONFLICT"
    candidate["supersedes"] = "old-link"
    checks["candidate_digest"] = admission.candidate_digest(candidate)
    superseded = admission.decide(candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, existing_links=[conflict], admission_checks=checks)
    assert superseded["decision"] == "SUPERSEDE" and superseded["superseded_relationship"]["status"] == "superseded"
    unrelated = {"relationship_id": "unrelated", "type": "tested_by", "from": {"map": "business-map", "id": "other"}, "to": {"map": "code-map", "id": "old-code"}, "status": "admitted"}
    candidate["supersedes"] = "unrelated"
    checks["candidate_digest"] = admission.candidate_digest(candidate)
    assert admission.decide(candidate, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, existing_links=[unrelated], admission_checks=checks)["decision"] == "REVIEW_REQUIRED"
    collision = {"relationship_id": "x", "type": "tested_by", "from": {"map": "business-map", "id": "biz"}, "to": {"map": "code-map", "id": "code"}, "status": "admitted"}
    assert admission.decide({**candidate, "supersedes": ""}, current_code_revision="r1", known_business_ids={"biz"}, known_code_ids={"code"}, existing_links=[collision], admission_checks=checks)["decision"] == "CONFLICT"
    # Project indexes are bounded by bytes as well as entries.  Exercise both
    # providers whose native state is a database/index rather than the bounded
    # Graphify JSON output, including the exact-limit boundary.
    byte_limit_root = Path(tempfile.mkdtemp())
    try:
        for provider_id in ("code-review-graph", "codegraph"):
            state_root = byte_limit_root / f"{provider_id}-state-byte-limit"
            state_root.mkdir()
            state_file = state_root / "graph.db"
            state_file.write_bytes(b"x" * 64)
            runner._validate_state_tree(
                state_root, byte_limit_root, maximum_entries=10, maximum_bytes=64
            )
            state_file.write_bytes(b"x" * 65)
            try:
                runner._validate_state_tree(
                    state_root, byte_limit_root, maximum_entries=10, maximum_bytes=64
                )
                raise AssertionError(f"oversized {provider_id} state was accepted")
            except runner.ProviderRunError as exc:
                assert "max_output_bytes" in str(exc)
    finally:
        shutil.rmtree(byte_limit_root)
    lock_root = Path(tempfile.mkdtemp()).resolve(strict=True)
    try:
        lock_owner = {"provider_id": "codegraph", "workspace_root": str(lock_root), "installation_id": "fixture-install"}
        first_lease = runner._StateRunLease(lock_root / "state", lock_root, lock_owner)
        try:
            runner._StateRunLease(lock_root / "state", lock_root, lock_owner)
            raise AssertionError("concurrent Provider producer acquired the same state")
        except runner.ProviderRunError:
            pass
        first_lease.release()
        second_lease = runner._StateRunLease(lock_root / "state", lock_root, lock_owner)
        second_lease.release()
        outside = lock_root / "outside.bin"
        outside.write_bytes(b"")
        linked_state = lock_root / "linked-state"
        linked_state.mkdir()
        os.link(outside, linked_state / ".wuyong-provider-run.coordination")
        try:
            runner._StateRunLease(linked_state, lock_root, lock_owner)
            raise AssertionError("hard-linked Provider coordination file was accepted")
        except runner.ProviderRunError:
            pass
        assert outside.stat().st_size == 0
    finally:
        shutil.rmtree(lock_root)
    print(json.dumps({"status": "pass", "checks": 139 + crg_completion_checks + codegraph_upgrade_checks}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
