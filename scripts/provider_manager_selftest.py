#!/usr/bin/env python3
"""No-network transaction and safety tests for provider_manager.py."""

from __future__ import annotations

import contextlib
import copy
import ast
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from unittest import mock

import provider_manager as manager

# macOS exposes its temporary root through /var -> /private/var. Safety tests
# require real directory ancestry so their deliberate race remains the oracle.
tempfile.tempdir = str(Path(tempfile.gettempdir()).resolve())


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def provider_transaction_cli() -> list[str]:
    """Run the real transaction CLI with unrelated resource setup mocked.

    The dedicated Diagram Design integration suite verifies its real archive,
    default orchestration and uninstall. These prepared-Provider interruption
    fixtures must remain offline, including fresh child-process installs.
    """
    scripts = str(Path(manager.__file__).resolve(strict=True).parent)
    program = (
        "import sys\n"
        f"sys.path.insert(0, {scripts!r})\n"
        "import run_tracked_python\n"
        "run_tracked_python.install_hooks()\n"
        "from unittest import mock\n"
        "import provider_manager as manager\n"
        "with mock.patch.object(manager, '_diagram_design_resources', return_value=None), "
        "mock.patch('urllib.request.urlopen', side_effect=AssertionError('transaction fixture must stay offline')):\n"
        "    raise SystemExit(manager.main(sys.argv[1:]))\n"
    )
    return [sys.executable, "-B", "-c", program]


def check_provider_cli_resource_isolation(root: Path) -> int:
    target = root / "resource-isolation-plan"
    result = subprocess.run(
        [*provider_transaction_cli(), "dry-run", "--target-root", str(target), "--install-skills", "--format", "json"],
        cwd=manager.ROOT, capture_output=True, text=True, check=False, timeout=30,
    )
    check(result.returncode == 0, f"offline transaction CLI harness failed: {result.stderr or result.stdout}")
    report = json.loads(result.stdout)
    check("diagram_design_resources" not in report, "transaction CLI harness invoked unrelated design resource setup")
    check(not target.exists(), "transaction CLI dry-run wrote an installation target")
    return 1


def observe_interruption_pause(process: object, ready: Path) -> tuple[bool, float, int | None]:
    started = time.monotonic()
    deadline = started + manager.DEFAULT_TIMEOUT_SECONDS
    while time.monotonic() < deadline and not ready.is_file() and process.poll() is None:
        time.sleep(0.1)
    exit_before_cleanup = process.poll()
    return ready.is_file() and exit_before_cleanup is None, time.monotonic() - started, exit_before_cleanup


def interrupt_at_pause(
    argv: list[str], *, environment: dict[str, str], ready: Path, pause: str
) -> tuple[int, str, str]:
    # Reuse the finite Provider command budget: measured snapshot promotion can
    # legitimately take longer than 60 seconds. File output avoids inherited
    # pipe EOF extending teardown; the canonical boundary owns the whole tree.
    module_spec = importlib.util.spec_from_file_location(
        "_provider_selftest_interrupt_containment", manager.PROCESS_CONTAINMENT
    )
    check(module_spec is not None and module_spec.loader is not None, "interruption containment is unavailable")
    containment = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(containment)
    with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
        process = containment.spawn_contained(
            argv, cwd=manager.ROOT, env=environment, stdout=stdout_file, stderr=stderr_file
        )
        try:
            reached, elapsed, exit_before_cleanup = observe_interruption_pause(process, ready)
        finally:
            process.terminate_tree()
            process.wait(timeout=30)
        outputs = []
        for stream in (stdout_file, stderr_file):
            stream.seek(0)
            raw = stream.read(manager.MAX_OUTPUT_BYTES + 1)
            check(len(raw) <= manager.MAX_OUTPUT_BYTES, "interruption output exceeded the capture budget")
            outputs.append(raw.decode("utf-8", errors="replace"))
        stdout, stderr = outputs
        check(
            reached,
            f"child did not reach interruption point: {pause}; pid={process.pid}; "
            f"waited={elapsed:.1f}s; limit={manager.DEFAULT_TIMEOUT_SECONDS}s; "
            f"timed_out={exit_before_cleanup is None}; exit_before_cleanup={exit_before_cleanup}; "
            f"exit={process.returncode}; "
            f"stdout={manager._bounded_verification_diagnostic(stdout, 2048)!r}; "
            f"stderr={manager._bounded_verification_diagnostic(stderr, 2048)!r}",
        )
        return int(process.returncode or -1), stdout, stderr


def check_interruption_wait_budget(root: Path) -> int:
    clock = [0.0]
    process = mock.Mock()
    process.poll.return_value = None
    ready = mock.Mock()
    ready.is_file.side_effect = lambda: clock[0] >= 71
    with mock.patch.object(time, "monotonic", side_effect=lambda: clock[0]), mock.patch.object(
        time, "sleep", side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)
    ):
        reached, elapsed, exit_before_cleanup = observe_interruption_pause(process, ready)
    check(reached and 71 <= elapsed < manager.DEFAULT_TIMEOUT_SECONDS and exit_before_cleanup is None,
          "legitimate 71-second snapshot promotion exceeded the interruption wait budget")

    for scenario in ("ready", "early-exit", "timeout"):
        ready_path = root / f"wait-budget-{scenario}.json"
        identity_path = root / f"wait-budget-{scenario}-identities.json"
        program = (
            "import json,os,pathlib,subprocess,sys,time\n"
            f"scenario={scenario!r}\n"
            "child=subprocess.Popen([sys.executable,'-B','-c','import time; time.sleep(60)'])\n"
            f"pathlib.Path({str(identity_path)!r}).write_text(json.dumps([os.getpid(),child.pid]))\n"
            "print('interruption-output',flush=True)\n"
            "if scenario == 'early-exit': sys.exit(7)\n"
            f"if scenario == 'ready': pathlib.Path({str(ready_path)!r}).write_text('ready')\n"
            "time.sleep(60)\n"
        )
        started = time.monotonic()
        with mock.patch.object(manager, "DEFAULT_TIMEOUT_SECONDS", 2):
            try:
                result = interrupt_at_pause(
                    [sys.executable, "-B", "-c", program],
                    environment=dict(os.environ), ready=ready_path, pause=scenario,
                )
            except AssertionError as exc:
                check(scenario != "ready", f"ready interruption child was rejected: {exc}")
                detail = str(exc)
                check("interruption-output" in detail, "failed interruption lost captured output")
                expected = "exit_before_cleanup=7" if scenario == "early-exit" else "timed_out=True"
                check(expected in detail, f"failed interruption lost its original cause: {detail}")
            else:
                check(scenario == "ready" and result[0] != 0 and "interruption-output" in result[1],
                      "interruption failure was accepted or ready output was lost")
        check(time.monotonic() - started < 40, "interruption cleanup exceeded its finite budget")
        for pid in json.loads(identity_path.read_text(encoding="utf-8")):
            status, _identity = manager._inspect_process_start_identity(pid)
            check(status == "absent", f"interruption cleanup left an owned process alive: {scenario}, pid={pid}")
    return 4


def check_cache_lease_contention(root: Path) -> int:
    cache = manager._provider_cache
    lease_root = root / "cache-lease-contention"
    with cache.cache_operation_lease(lease_root, create=True):
        with cache.cache_operation_lease(lease_root):
            pass
    marker = lease_root / cache.CACHE_LEASE_NAME
    original_bytes = marker.read_bytes()
    os.utime(marker, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    original_mtime = marker.stat().st_mtime_ns
    prefix = (
        "import json,sys,time\nfrom pathlib import Path\n"
        f"sys.path.insert(0,{str(manager.ROOT / 'scripts')!r})\n"
        "import provider_cache as cache\n"
    )
    for create in (False, True):
        program = prefix + (
            "started=time.monotonic()\n"
            "try:\n"
            f"    with cache.cache_operation_lease(Path({str(lease_root)!r}),create={create!r},timeout_seconds=.2):\n"
            "        raise AssertionError('contending process entered held cache lease')\n"
            "except cache.CacheError as exc:\n"
            "    assert 'timed out waiting for controlled cache operation lease' in str(exc),str(exc)\n"
            "    elapsed=time.monotonic()-started\n"
            "    assert .15 <= elapsed < 3,elapsed\n"
            "    print(json.dumps({'status':'expected-timeout','elapsed':elapsed}))\n"
        )
        with cache.cache_operation_lease(lease_root):
            result = manager._run_bounded([sys.executable, "-B", "-c", program], cwd=root, timeout=5)
        check(result.returncode == 0 and not result.timed_out and not result.background_processes_started,
              f"real cache lease contention did not wait and time out safely (create={create}): {result}")
        check(json.loads(result.stdout)["status"] == "expected-timeout", "cache contention lost its timeout evidence")

    attempted = root / "cache-lease-child-attempted"
    acquired = root / "cache-lease-child-acquired"
    program = prefix + (
        f"Path({str(attempted)!r}).write_text('attempted')\n"
        f"with cache.cache_operation_lease(Path({str(lease_root)!r}),timeout_seconds=3):\n"
        f"    Path({str(acquired)!r}).write_text('acquired')\n"
    )
    observations = []
    failures = []

    def waiting_child() -> None:
        try:
            observations.append(manager._run_bounded([sys.executable, "-B", "-c", program], cwd=root, timeout=5))
        except BaseException as exc:
            failures.append(exc)

    thread = threading.Thread(target=waiting_child, daemon=True)
    try:
        with cache.cache_operation_lease(lease_root):
            thread.start()
            deadline = time.monotonic() + 3
            while not attempted.is_file() and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.02)
            check(attempted.is_file(), "real cache lease waiter did not start")
            time.sleep(.1)
            check(not acquired.exists() and thread.is_alive(), "real cache waiter bypassed or failed before release")
    finally:
        thread.join(timeout=10)
    check(not thread.is_alive() and not failures and len(observations) == 1,
          f"real cache lease waiter did not finish after release: {failures}")
    result = observations[0]
    check(result.returncode == 0 and not result.timed_out and not result.background_processes_started and acquired.is_file(),
          f"real cache waiter did not acquire after release: {result}")
    check(marker.read_bytes() == original_bytes and marker.stat().st_mtime_ns == original_mtime,
          "existing valid cache lease marker was rewritten during acquisition")

    for create in (False, True):
        malformed_root = root / f"cache-lease-malformed-{create}"
        malformed_root.mkdir()
        malformed = malformed_root / cache.CACHE_LEASE_NAME
        malformed.write_bytes(b"broken-marker")
        try:
            with cache.cache_operation_lease(malformed_root, create=create, timeout_seconds=.2):
                pass
        except cache.CacheError as exc:
            check("content is invalid" in str(exc), f"malformed cache lease used an unrelated rejection: {exc}")
        else:
            raise AssertionError("malformed cache lease was overwritten or accepted")
        check(malformed.read_bytes() == b"broken-marker", "malformed cache lease evidence was changed")
    return 6


@contextlib.contextmanager
def test_environment() -> object:
    previous = os.environ.get("WUYONG_PROVIDER_TEST_MODE")
    os.environ["WUYONG_PROVIDER_TEST_MODE"] = "1"
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("WUYONG_PROVIDER_TEST_MODE", None)
        else:
            os.environ["WUYONG_PROVIDER_TEST_MODE"] = previous


def make_prepared(root: Path, specs: list[manager.ProviderSpec] | None = None) -> None:
    if specs is None:
        _catalog, _lock, _compatibility, specs = manager.load_contracts()
    program = (
        "import json,sys\n"
        "action=sys.argv[1] if len(sys.argv)>1 else 'missing'\n"
        "provider=sys.argv[2] if len(sys.argv)>2 else 'missing'\n"
        "print(json.dumps({'provider':provider,'action':action,'status':'ok'}))\n"
    )
    node_program = (
        "const action=process.argv[2] || 'missing';\n"
        "const provider=process.argv[3] || 'missing';\n"
        "console.log(JSON.stringify({provider,action,status:'ok'}));\n"
    )
    for spec in specs:
        provider = root / spec.provider_id
        (provider / "bin").mkdir(parents=True)
        uses_node = spec.provider_id in {"codegraph", "archify"}
        executable = provider / "bin" / ("provider.js" if uses_node else "provider.py")
        provider_program = node_program if uses_node else program
        if spec.provider_id in {"xerj", "moli"}:
            provider_program = (
                "import sys\n"
                f"if len(sys.argv)>1 and sys.argv[1]=='--version': print('{spec.provider_id} {spec.version}'); sys.exit(0)\n"
                + program
            )
        executable.write_text(provider_program, encoding="utf-8")
        metadata = {
            "schema_version": "wuyong-prepared-provider/v1",
            "provider_id": spec.provider_id,
            "version": spec.version,
            "source_revision": spec.lock["git_commit"],
            "executable": executable.relative_to(provider).as_posix(),
            "interpreter": "node" if uses_node else "python",
        }
        if spec.provider_id == "codegraph":
            library = provider / "bin" / "library.js"
            library.write_text("module.exports = {};\n", encoding="utf-8")
            metadata["library_entry"] = library.relative_to(provider).as_posix()
            metadata["library_entry_sha256"] = hashlib.sha256(library.read_bytes()).hexdigest()
        (provider / "provider-package.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


def install_args(target: Path, prepared: Path, fail_at: str = "") -> object:
    return manager.build_parser().parse_args(
        [
            "install",
            "--target-root",
            str(target),
            "--prepared-provider-root",
            str(prepared),
            "--install-skills",
            "--install-mode",
            "copy",
            "--skip-legacy-providers",
            "--format",
            "json",
            "--fail-at",
            fail_at,
        ]
    )


def check_generation_upgrade(root: Path) -> int:
    """Upgrade real copied Skills and prepared Providers across adapter versions."""
    root.mkdir(parents=True)
    repository = root / "repository"
    repository.mkdir()
    current_skills = manager._parse_public_skills()
    original_registry = manager.VERSION_REGISTRY.read_text(encoding="utf-8")
    import re
    registry = json.loads(re.search(r"```json\s*(\{.*?\})\s*```", original_registry, re.DOTALL).group(1))
    catalog, old_lock, old_compatibility, _ = manager.load_contracts()
    current_compatibility = copy.deepcopy(old_compatibility)
    adapter_names = {"graphify": "graphify_adapter.py", "code-review-graph": "code_review_graph_adapter.py", "codegraph": "codegraph_adapter.py", "archify": "archify_adapter.py", "xerj": "xerj_adapter.py", "moli": "moli_adapter.py"}
    for row in current_skills:
        shutil.copytree(manager.ROOT / row["path"], repository / row["path"], ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache", "_artifacts", ".DS_Store"))
    (repository / "scripts").mkdir()
    shutil.copy2(manager.ROOT / "scripts/migrate_visible_skills.py", repository / "scripts/migrate_visible_skills.py")
    contracts = repository / "external-projects"
    contracts.mkdir()
    shutil.copytree(manager.ROOT / "external-projects/fixtures", contracts / "fixtures")
    architecture_fixture = Path("3rd-project/archify/archify/examples/web-app.architecture.json")
    (repository / architecture_fixture).parent.mkdir(parents=True)
    shutil.copy2(manager.ROOT / architecture_fixture, repository / architecture_fixture)
    for name, value in ((manager.CATALOG_PATH.name, catalog), (manager.LOCK_PATH.name, old_lock), (manager.COMPATIBILITY_PATH.name, old_compatibility)):
        (contracts / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    adapter_root = repository / "wuyong-task-wizard/internal-runtime/provider-hub/adapters"
    current_adapters = {key: (adapter_root / name).read_text(encoding="utf-8") for key, name in adapter_names.items()}
    xerj_search_path = repository / "wuyong-task-wizard/internal-runtime/local-search/xerj_search.py"
    current_xerj_search = xerj_search_path.read_text(encoding="utf-8")
    xerj_search_path.write_text(re.sub(r'ADAPTER_VERSION = "[^"]+"', 'ADAPTER_VERSION = "0.9.0"', current_xerj_search), encoding="utf-8")
    old_lock = copy.deepcopy(old_lock)
    old_compatibility = copy.deepcopy(old_compatibility)
    for row in old_lock["providers"]:
        row["adapter_version"] = "0.9.0"
        path = adapter_root / adapter_names[row["id"]]
        path.write_text(re.sub(r'ADAPTER_VERSION = "[^"]+"', 'ADAPTER_VERSION = "0.9.0"', current_adapters[row["id"]]), encoding="utf-8")
    for row in old_compatibility["entries"]:
        row["adapter_version"] = "0.9.0"
        # The retained generation owns its compatibility contract; current
        # production ranges may intentionally exclude this historical Skill.
        row["mouse_skill_version_or_range"] = ">=4.26.0 <5.0.0"
    for name, value in ((manager.LOCK_PATH.name, old_lock), (manager.COMPATIBILITY_PATH.name, old_compatibility)):
        (contracts / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    original_versions = {}
    for row in registry["skills"]:
        if row["name"] in {"wuyong-task-wizard", "wuyong-code-review"}:
            original_versions[row["name"]] = row["version"]
            row["version"] = "4.26.0" if row["name"] == "wuyong-task-wizard" else "0.1.0"
            (repository / row["path"] / "VERSION").write_text(row["version"] + "\n", encoding="utf-8")
    registry_path = repository / manager.VERSION_REGISTRY.name
    registry_path.write_text("```json\n" + json.dumps(registry, indent=2) + "\n```\n", encoding="utf-8")
    target = root / "installed"
    old_prepared = root / "old-prepared"
    old_prepared.mkdir()
    with test_environment(), mock.patch.multiple(manager, ROOT=repository, CATALOG_PATH=contracts / manager.CATALOG_PATH.name,
            LOCK_PATH=contracts / manager.LOCK_PATH.name, COMPATIBILITY_PATH=contracts / manager.COMPATIBILITY_PATH.name,
            VERSION_REGISTRY=registry_path, CONTRACT_TRANSACTION_ROOT=contracts):
        old_specs = manager.validate_contracts(catalog, old_lock, old_compatibility)
        make_prepared(old_prepared, old_specs)
        old_receipt = manager.install(install_args(target, old_prepared))
        check(old_receipt["status"] == "success", "old-generation fixture installation failed")
        old_runtime_path = target / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST
        old_runtime_bytes = old_runtime_path.read_bytes()
        old_skill_version = (target / "wuyong-task-wizard/VERSION").read_bytes()
        direct_target = root / "direct-installed"
        direct_old = manager.install(install_args(direct_target, old_prepared))
        direct_managed = direct_target / manager.MANAGED_DIRECTORY
        direct_runtime = direct_managed / manager.RUNTIME_MANIFEST
        direct_runtime_before = direct_runtime.read_bytes()
        direct_receipt_before = (direct_managed / manager.INSTALL_RECEIPT).read_bytes()
        direct_metadata_before = manager._tree_identity(direct_managed / "metadata")
        check(
            manager._generation_provider_ids(json.loads(direct_runtime_before)) == manager.PROVIDER_IDS,
            "direct upgrade fixture does not contain the complete Provider generation",
        )
        # Evolve only repository sources/contracts. The installed generation
        # stays intact, reproducing the real old-copy/new-source upgrade.
        for key, name in adapter_names.items():
            (adapter_root / name).write_text(current_adapters[key], encoding="utf-8")
        xerj_search_path.write_text(current_xerj_search, encoding="utf-8")
        registry_path.write_text(original_registry, encoding="utf-8")
        for name, version in original_versions.items():
            (repository / name / "VERSION").write_text(version + "\n", encoding="utf-8")
        new_skills = manager._parse_public_skills()
        active = manager._active_installation(target, new_skills)
        check(active is not None and active["installation_id"] == old_receipt["installation_id"], "old generation was rejected by new source versions")
        resolver = manager._load_provider_resolver()
        try:
            resolver.resolve_provider(target, "graphify")
        except resolver.ResolutionError:
            pass
        else:
            raise AssertionError("ordinary resolver admitted the old adapter generation")
        checked_old = resolver.validate_managed_generation(target, "graphify")
        check(checked_old["resolution"] == "validated-generation", "generation validation admitted ordinary execution")
        skill_file = target / "wuyong-task-wizard/SKILL.md"
        original = skill_file.read_bytes()
        skill_file.write_bytes(original + b"\ntampered\n")
        try:
            manager._active_installation(target, new_skills)
        except manager.ProviderError as exc:
            check("Skill payload identity" in str(exc), "tampered old Skill failed for the wrong reason")
        else:
            raise AssertionError("tampered old Skill was admitted for snapshot")
        skill_file.write_bytes(original)
        executable = Path(checked_old["executable"])
        original = executable.read_bytes()
        executable.write_bytes(original + b"\n# tampered\n")
        try:
            manager._active_installation(target, new_skills)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError("tampered old Provider was admitted for snapshot")
        executable.write_bytes(original)
        # Retained copied Skills may legitimately contain ignored bytecode.
        # Prove -B alone reads it, then require rollback doctor to bypass it.
        import marshal
        import struct
        installed_resolver = target / "wuyong-task-wizard/internal-runtime/provider-hub/provider_resolver.py"
        cache_path = installed_resolver.parent / "__pycache__" / f"provider_resolver.{sys.implementation.cache_tag}.pyc"
        cache_path.parent.mkdir(exist_ok=True)
        metadata = installed_resolver.stat()
        cache_path.write_bytes(importlib.util.MAGIC_NUMBER + struct.pack("<III", 0, int(metadata.st_mtime), metadata.st_size) + marshal.dumps(compile("raise RuntimeError('poisoned generation cache')", str(installed_resolver), "exec")))
        poison_probe = subprocess.run([sys.executable, "-B", "-c", f"import sys; sys.path.insert(0, {str(installed_resolver.parent)!r}); import provider_resolver"], text=True, capture_output=True, check=False)
        check(poison_probe.returncode != 0 and "poisoned generation cache" in poison_probe.stderr, "bytecode probe did not exercise existing timestamp cache")
        new_lock = copy.deepcopy(old_lock)
        new_compatibility = copy.deepcopy(current_compatibility)
        for row in new_lock["providers"]:
            row["adapter_version"] = re.search(r'ADAPTER_VERSION = "([^"]+)"', current_adapters[row["id"]]).group(1)
        for row in new_compatibility["entries"]:
            row["adapter_version"] = next(item["adapter_version"] for item in new_lock["providers"] if item["id"] == row["provider_id"])
        new_lock["lock_revision"] = str(new_lock["lock_revision"]) + ".generation-upgrade"
        candidate_lock = root / "candidate-lock.json"
        candidate_compatibility = root / "candidate-compatibility.json"
        candidate_lock.write_text(json.dumps(new_lock, indent=2) + "\n", encoding="utf-8")
        candidate_compatibility.write_text(json.dumps(new_compatibility, indent=2) + "\n", encoding="utf-8")
        prepared = root / "new-prepared"
        prepared.mkdir()
        make_prepared(prepared, manager.validate_contracts(catalog, new_lock, new_compatibility))
        # A source-repository update precedes a normal copy install. Unlike
        # candidate activation, this path has no explicit old-repository
        # contract override: the installed generation owns its rollback data.
        for contract_path in (manager.LOCK_PATH, manager.COMPATIBILITY_PATH):
            installed_contract = direct_managed / "metadata" / contract_path.name
            original_contract = installed_contract.read_bytes()
            changed_contract = json.loads(original_contract)
            changed_contract["tampered"] = True
            installed_contract.write_text(json.dumps(changed_contract) + "\n", encoding="utf-8")
            rejected_snapshot = root / ("tampered-" + contract_path.stem)
            try:
                manager._capture_installation_snapshot(
                    direct_target, rejected_snapshot, new_skills,
                    active_installation_id="tampered-contract-fixture",
                )
            except manager.ProviderError as exc:
                check("metadata digest mismatch" in str(exc), "tampered installed contract failed for the wrong reason")
            else:
                raise AssertionError("tampered installed contract was admitted for rollback")
            finally:
                installed_contract.write_bytes(original_contract)
            check(not rejected_snapshot.exists(), "tampered installed metadata created a snapshot candidate")
        for path, content in (
            (manager.LOCK_PATH, candidate_lock.read_bytes()),
            (manager.COMPATIBILITY_PATH, candidate_compatibility.read_bytes()),
        ):
            path.write_bytes(content)
        try:
            manager._capture_installation_snapshot(
                direct_target, root / "wrong-explicit-contracts", new_skills,
                active_installation_id="wrong-explicit-contract-fixture",
                repository_contract_sources=(manager.LOCK_PATH, manager.COMPATIBILITY_PATH),
            )
        except manager.ProviderError as exc:
            check("do not bind" in str(exc), "mismatched explicit snapshot contracts failed for the wrong reason")
        else:
            raise AssertionError("explicit mismatched contracts silently fell back to installed metadata")
        check(direct_runtime.read_bytes() == direct_runtime_before, "rejected contract capture changed the installed runtime")
        direct_new = manager.install(install_args(direct_target, prepared))
        check(direct_new["status"] == "success", "ordinary complete-Provider source upgrade failed")
        check(direct_new.get("operation") != "same-lock-no-op", "changed repository contracts were treated as a no-op")
        retained = direct_managed / manager.PREVIOUS_INSTALL / "payload"
        for contract_name in (manager.LOCK_PATH.name, manager.COMPATIBILITY_PATH.name):
            check(
                (retained / "repository-contracts" / contract_name).read_bytes()
                == (retained / "metadata" / contract_name).read_bytes(),
                "normal upgrade retained the new repository contract instead of the installed generation: " + contract_name,
            )
        check((direct_target / "wuyong-task-wizard/VERSION").read_text().strip() == original_versions["wuyong-task-wizard"], "ordinary upgrade did not install the current Skill")
        manager.historical_rollback(rollback_args(direct_target))
        check(direct_runtime.read_bytes() == direct_runtime_before, "ordinary upgrade rollback lost the previous runtime")
        check((direct_managed / manager.INSTALL_RECEIPT).read_bytes() == direct_receipt_before, "ordinary upgrade rollback lost the previous receipt")
        check(manager._tree_identity(direct_managed / "metadata") == direct_metadata_before, "ordinary upgrade rollback lost the previous metadata")
        check((direct_target / "wuyong-task-wizard/VERSION").read_bytes() == old_skill_version, "ordinary upgrade rollback lost the previous copied Skill")
        check(manager._active_installation(direct_target, new_skills)["installation_id"] == direct_old["installation_id"], "ordinary rollback restored an invalid generation")
        check(json.loads(manager.LOCK_PATH.read_text(encoding="utf-8")) == old_lock, "ordinary rollback did not restore the installed generation Lock")
        check(json.loads(manager.COMPATIBILITY_PATH.read_text(encoding="utf-8")) == old_compatibility, "ordinary rollback did not restore the installed generation Compatibility Matrix")
        candidate = root / "candidate"
        candidate.mkdir()
        def lifecycle(action, *arguments):
            return manager.lifecycle_action(manager.build_parser().parse_args([action, "--candidate-root", str(candidate), *map(str, arguments), "--format", "json"]))
        lifecycle("prepare-candidate", "--candidate-lock", candidate_lock, "--candidate-compatibility", candidate_compatibility, "--prepared-provider-root", prepared, "--skip-legacy-providers")
        check(lifecycle("compatibility-test")["status"] == "compatibility-pass", "new generation compatibility failed")
        with mock.patch.object(manager, "_assert_replaceable_provider_target", side_effect=manager.ProviderError("injected generation collision rejection")):
            try:
                lifecycle("activate", "--target-root", target, "--prepared-provider-root", prepared, "--install-skills", "--install-mode", "copy", "--skip-legacy-providers")
            except manager.ProviderError as exc:
                check(json.loads(str(exc))["status"] == "rolled-back", "precommit generation rejection left an incomplete rollback")
            else:
                raise AssertionError("generation collision rejection was ignored")
        check(old_runtime_path.read_bytes() == old_runtime_bytes, "precommit rejection changed the old runtime")
        activated = lifecycle("activate", "--target-root", target, "--prepared-provider-root", prepared, "--install-skills", "--install-mode", "copy", "--skip-legacy-providers")
        check(activated["status"] == "activated", "cross-generation activation failed")
        check((target / "wuyong-task-wizard/VERSION").read_text().strip() == original_versions["wuyong-task-wizard"], "new Skill version was not installed")
        check(manager._load_provider_resolver().resolve_provider(target, "graphify")["adapter_version"] != "0.9.0", "new generation did not use its new adapter")
        manager.historical_rollback(rollback_args(target))
        check(old_runtime_path.read_bytes() == old_runtime_bytes, "rollback did not restore the old generation runtime")
        check((target / "wuyong-task-wizard/VERSION").read_bytes() == old_skill_version, "rollback did not restore old Skill bytes")
        check(manager._active_installation(target, new_skills)["installation_id"] == old_receipt["installation_id"], "restored generation failed identity validation")
    return 17


def expect_failure(target: Path, prepared: Path, fail_at: str) -> str:
    try:
        manager.install(install_args(target, prepared, fail_at))
    except manager.ProviderError as exc:
        return str(exc)
    raise AssertionError(f"expected failure was not raised: {fail_at}")


def rollback_args(target: Path, fail_at: str = "") -> object:
    return manager.build_parser().parse_args([
        "rollback", "--target-root", str(target), "--format", "json", "--fail-at", fail_at
    ])


def check_failure_recovery_edges(root: Path) -> int:
    """Exercise pre-claim staging recovery and truthful legacy attempt counts."""
    catalog, lock, compatibility, specs = manager.load_contracts()
    target = root / "unclaimed-stage-retry"
    tx = manager.InstallTransaction(target, catalog, lock, compatibility, specs, [])
    tx.begin()
    args = manager.build_parser().parse_args([
        "install", "--target-root", str(target), "--skip-legacy-providers",
    ])

    def failed_download(spec: object, work_root: Path, offline_cache: object) -> Path:
        (work_root / "partial-download.bin").write_bytes(b"retain-unclaimed-private-output")
        raise manager.ProviderError("original Graphify stage download failure")

    with mock.patch.object(manager, "_obtain_artifact", side_effect=failed_download):
        try:
            manager._execute_install_transaction(tx, args, prepared=None, offline_cache=None, node=Path(sys.executable), path_budget={})
        except manager.ProviderError as exc:
            failure = json.loads(str(exc))
        else:
            raise AssertionError("partial Provider staging unexpectedly succeeded")
    check(failure["status"] == "rollback-incomplete", "unowned partial stage was claimed as cleaned")
    marker = manager._load_json(tx.transaction_root / manager.TRANSACTION_MARKER, "partial stage test")
    check(marker["provider_claims"] == [] and not (tx.managed_root / manager.INSTALL_LOCK).exists(), "partial stage claimed a Provider or retained a released lock")
    check(manager._released_unclaimed_provider_stage_is_diagnostic(tx.transaction_root, tx.managed_root, marker, specs), "identity-bound partial stage was not recognized as diagnostic")
    before = manager._tree_cleanup_identity(tx.transaction_root)
    check(manager._cleanup_abandoned_prelock_artifacts(target, catalog=catalog, lock=lock, compatibility=compatibility, specs=specs, skills=[]) == [], "partial stage was deleted during retry")
    check(manager._tree_cleanup_identity(tx.transaction_root) == before, "partial stage retry learned or changed private output")
    manager._preflight_target(target)
    next_tx = manager.InstallTransaction(target, catalog, lock, compatibility, specs, [])
    next_tx.begin()
    check(next_tx.rollback(manager.ProviderError("expected retry abort"))["status"] == "rolled-back", "diagnostic blocked a later canonical transaction")
    check(manager._tree_cleanup_identity(tx.transaction_root) == before, "later transaction changed retained private output")
    durable = tx.managed_root / f"provider-install-failure-{tx.transaction_id}.json"
    original = durable.read_bytes()
    durable.write_bytes(b"changed receipt")
    check(not manager._released_unclaimed_provider_stage_is_diagnostic(tx.transaction_root, tx.managed_root, marker, specs), "changed failure pair was accepted as diagnostic")
    durable.write_bytes(original)
    claimed = dict(marker, provider_claims=[{"provider_id": "graphify"}])
    check(not manager._released_unclaimed_provider_stage_is_diagnostic(tx.transaction_root, tx.managed_root, claimed, specs), "claimed Provider transaction was treated as unclaimed staging")
    released = tx.transaction_root / "released-install-lock"
    original_released = root / "original-released-lock"
    released.rename(original_released)
    released.mkdir()
    shutil.copy2(original_released / manager.TRANSACTION_OWNER, released / manager.TRANSACTION_OWNER)
    try:
        try:
            manager._released_unclaimed_provider_stage_is_diagnostic(tx.transaction_root, tx.managed_root, marker, specs)
        except manager.ProviderError as exc:
            check("released lock directory changed" in str(exc), "same-payload lock replacement failed for the wrong reason")
        else:
            raise AssertionError("copied owner payload bypassed the released lock directory identity")
    finally:
        (released / manager.TRANSACTION_OWNER).unlink()
        released.rmdir()
        original_released.rename(released)
    check(manager._tree_cleanup_identity(tx.transaction_root) == before, "released-lock counterexample changed the original diagnostic")

    for late in (False, True):
        counted = manager.InstallTransaction(root / f"legacy-attempt-{late}", {}, {}, {}, [], [])
        counted.begin()
        real_load = manager._load_json
        real_diagnostic = manager._bounded_failure_diagnostic
        injected = False

        def fail_journal(path: Path, label: str) -> object:
            if label == "Provider transaction rollback journal":
                raise OSError("injected initial rollback journal failure")
            return real_load(path, label)

        def fail_after_legacy(error: BaseException) -> str:
            nonlocal injected
            if not injected:
                injected = True
                raise OSError("injected failure after legacy rollback")
            return real_diagnostic(error)

        injection = mock.patch.object(manager, "_bounded_failure_diagnostic", side_effect=fail_after_legacy) if late else mock.patch.object(manager, "_load_json", side_effect=fail_journal)
        with mock.patch.object(counted, "capture_previous_installation", side_effect=manager.ProviderError("original installation failure")), mock.patch.object(counted, "_restore_claimed_legacy_targets", wraps=counted._restore_claimed_legacy_targets) as attempts, injection:
            try:
                manager._execute_install_transaction(counted, args, prepared=None, offline_cache=None, node=Path(sys.executable), path_budget={})
            except manager.ProviderError as exc:
                report = json.loads(str(exc))
            else:
                raise AssertionError("rollback failure unexpectedly succeeded")
        expected_attempts = 1 if late else 0
        check(attempts.call_count == expected_attempts, "legacy rollback fixture did not reach its intended boundary")
        check(report["legacy_provider_rollback"]["attempt_count"] == expected_attempts, "fallback receipt invented a legacy rollback attempt")
        check(report["legacy_provider_rollback"]["status"] == ("completed" if late else "not-started"), "fallback receipt lost the real legacy rollback status")
        check(report["status"] == "rollback-incomplete" and "original installation failure" in report["error"] and report["rollback_problems"], "fallback receipt lost either failure")
    return 3


def check_staged_verification_diagnostic(root: Path) -> int:
    """Preserve over-bound output after a closed precommit verification."""
    catalog, lock, compatibility, specs = manager.load_contracts()
    target = root / "staged-verification-retry"
    prepared = root / "staged-verification-prepared"
    prepared.mkdir()
    make_prepared(prepared)
    args = manager.build_parser().parse_args([
        "install", "--target-root", str(target),
        "--prepared-provider-root", str(prepared), "--skip-legacy-providers",
    ])
    original_verify = manager._verify_provider

    def verify_with_optional_cache(staged: object, **kwargs: object) -> object:
        result = original_verify(staged, **kwargs)
        if staged.spec.provider_id == "codegraph":
            cache = staged.payload_root.parent / "verification-state" / "provider-temp" / "node-compile-cache"
            cache.mkdir()
            for index in range(manager.MAX_VERIFICATION_FILES + 1):
                (cache / f"cache-{index}").write_bytes(b"unclaimed optional cache")
        return result

    with mock.patch.object(manager, "_verify_provider", side_effect=verify_with_optional_cache):
        try:
            manager.install(args)
        except manager.ProviderError as exc:
            failure = json.loads(str(exc))
        else:
            raise AssertionError("over-bound verification output unexpectedly passed")
    check(failure["status"] == "rollback-incomplete" and "independent bounds" in failure["error"], "cache fault did not exercise the real output bound")
    managed = target / manager.MANAGED_DIRECTORY
    transaction = next(managed.glob(".transaction-*"))
    marker = manager._load_json(transaction / manager.TRANSACTION_MARKER, "staged verification failure")
    check(len(marker["provider_claims"]) == len(specs) and marker["provider_verification_intent"]["process_tree_closed"] is True, "staged retry fixture did not close a real verifier")
    check(not (managed / manager.INSTALL_LOCK).exists() and not (managed / manager.RUNTIME_MANIFEST).exists(), "failed first install retained an active installation")
    check(manager._released_unclaimed_provider_stage_is_diagnostic(transaction, managed, marker, specs), "ended staged verification was not recognized as diagnostic")
    before = manager._tree_cleanup_identity(transaction)
    for field in ("runtime_target_identity", "receipt_target_identity", "metadata_target_cleanup_identity", "backup_root_identity"):
        committed = dict(marker, **{field: {"unexpected": True}})
        check(not manager._released_unclaimed_provider_stage_is_diagnostic(transaction, managed, committed, specs), "commit identity was admitted as a precommit diagnostic")
    active = copy.deepcopy(marker)
    active["provider_verification_intent"]["active_process"].update({
        "pid": os.getpid(), "process_start_identity": manager._process_start_identity(os.getpid()),
    })
    check(not manager._released_unclaimed_provider_stage_is_diagnostic(transaction, managed, active, specs), "a still-running verifier was admitted as diagnostic")
    unclosed = copy.deepcopy(marker)
    unclosed["provider_verification_intent"]["process_tree_closed"] = False
    check(not manager._released_unclaimed_provider_stage_is_diagnostic(transaction, managed, unclosed, specs), "unclosed verifier tree was admitted as diagnostic")
    replaced = copy.deepcopy(marker)
    next(row for row in replaced["provider_claims"] if row["provider_id"] == "codegraph")["stage_cleanup_identity"]["root_identity"] = [0, 0]
    check(not manager._released_unclaimed_provider_stage_is_diagnostic(transaction, managed, replaced, specs), "replaced stage directory was admitted as diagnostic")
    durable = managed / f"provider-install-failure-{marker['transaction_id']}.json"
    raw = durable.read_bytes()
    durable.write_bytes(b"changed failure receipt")
    check(not manager._released_unclaimed_provider_stage_is_diagnostic(transaction, managed, marker, specs), "changed staged failure pair was admitted as diagnostic")
    durable.write_bytes(raw)
    retry = manager.install(args)
    check(retry["status"] == "success", "retained staged verification blocked a complete same-root retry")
    repeated = manager.install(args)
    check(repeated.get("operation") == "same-lock-no-op", "retained diagnostic blocked repeated installation after success")
    check(manager._tree_cleanup_identity(transaction) == before, "same-root retry changed the preserved diagnostic")
    return 1


def check_legacy_cleanup_failure(root: Path) -> int:
    """Returned/raised install errors survive a second private-stage failure."""
    for raised in (False, True):
        fixture = root / f"legacy-double-failure-{raised}"
        with mock.patch.dict(os.environ, {"HOME": str(fixture / "home"), "USERPROFILE": str(fixture / "home"), "CODEX_HOME": str(fixture / "codex")}):
            transaction = manager.InstallTransaction(fixture / "skills", {}, {}, {}, [], [])
        transaction.begin()
        calls: list[str] = []
        original_cleanup = manager._remove_tree_exact_manifest

        def failed_install(provider_id: str, plan: dict[str, object]) -> tuple[bool, str]:
            calls.append(provider_id)
            (Path(plan["staging_root"]) / "partial-clone.log").write_text("private clone evidence", encoding="utf-8")
            if raised:
                raise OSError("original clone checkout error")
            return False, "original clone checkout error"

        def failed_cleanup(path: Path, identity: dict[str, object], label: str) -> None:
            if label == "legacy Provider private staging cli-anything":
                raise OSError("secondary private stage cleanup error")
            original_cleanup(path, identity, label)

        with mock.patch.object(transaction, "detect", side_effect=lambda provider_id, offline=False: transaction._base_result(provider_id)), mock.patch.object(transaction, "plan_install", side_effect=lambda provider_id, staging_root=None: {"staging_root": str(staging_root)}), mock.patch.object(transaction, "_execute_plan", side_effect=failed_install), mock.patch.object(manager, "_remove_tree_exact_manifest", side_effect=failed_cleanup):
            report = transaction.ensure(["cli-anything"])
        attempted = report["providers"][0]
        check(calls == ["cli-anything"] and report["exit_code"] == 1 and report["status"] == "failed", "legacy double failure did not report a real failed attempt")
        check(attempted["provider_id"] == "cli-anything" and attempted["status"] == "install-failed" and attempted["install_attempted"] is True, "legacy cleanup failure erased the attempted Provider identity")
        check("original clone checkout error" in attempted["error"] and "secondary private stage cleanup error" in attempted["error"], "legacy cleanup failure replaced the original installation error")
        check(len(attempted["error"].encode("utf-8")) <= 4096, "legacy failure diagnostic is unbounded")
        failure = transaction.rollback(manager.ProviderError(json.dumps(report)))
        check(failure["status"] == "rolled-back", "legacy double-failure fixture could not restore its known state")
        receipt = json.loads((transaction.managed_root / f"provider-install-failure-{transaction.transaction_id}.json").read_text(encoding="utf-8"))
        check("original clone checkout error" in receipt["error"] and "secondary private stage cleanup error" in receipt["error"], "durable outer failure receipt lost either legacy failure")
    fixture = root / "legacy-lease-before-attempt"
    with mock.patch.dict(os.environ, {"HOME": str(fixture / "home"), "USERPROFILE": str(fixture / "home"), "CODEX_HOME": str(fixture / "codex")}):
        transaction = manager.InstallTransaction(fixture / "skills", {}, {}, {}, [], [])
    transaction.begin()
    with mock.patch.object(manager._ProviderInstallLease, "acquire", side_effect=OSError("lease unavailable before install")), mock.patch.object(transaction, "_execute_plan") as not_called:
        report = transaction.ensure(["cli-anything"])
    check(not_called.call_count == 0 and report["providers"][0]["install_attempted"] is False, "pre-install lease failure invented an installation attempt")
    check(transaction.rollback(manager.ProviderError("expected lease failure"))["status"] == "rolled-back", "lease failure fixture cleanup failed")
    return 3


def check_python_archive_copy_commands(root: Path) -> int:
    """Both frozen dependencies and the main wheel must own their copies."""
    _catalog, _lock, _compatibility, specs = manager.load_contracts()
    for spec in [row for row in specs if row.provider_id in {"graphify", "code-review-graph"}]:
        work = root / f"copy-command-{spec.provider_id}"
        work.mkdir()
        artifact = work / "fixture.zip"
        with zipfile.ZipFile(artifact, "w") as archive:
            archive.writestr("fixture/README.txt", "bounded archive fixture")
        payload = work / "payload"
        captured: list[list[str]] = []

        def create_venv(environment_root: Path, *, cwd: Path) -> None:
            python = environment_root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            python.parent.mkdir(parents=True)
            python.write_bytes(b"non-executed interpreter fixture")

        def run_archive_command(argv: object, **kwargs: object) -> manager.CommandResult:
            command = [str(value) for value in argv]
            if "export" in command:
                requirements = Path(command[command.index("--output-file") + 1])
                requirements.write_bytes((manager.ROOT / "external-projects" / "locks" / spec.provider_id / "requirements.locked.txt").read_bytes())
            elif "pip" in command and "install" in command:
                captured.append(command)
                check(command.count("--no-cache") == 1, "Python Provider install retained uv sdist cache links")
                check(command.count("--link-mode") == 1 and command[command.index("--link-mode") + 1] == "copy", "Python Provider installation did not fix copy mode for every uv install")
                check("--no-deps" in command, "copy mode changed the frozen no-dependency-resolution contract")
                if "-r" in command:
                    check("--require-hashes" in command, "dependency copy command dropped hash verification")
                else:
                    check(str(artifact) in command, "wheel copy command changed its fixed artifact")
                    name = "graphify" if spec.provider_id == "graphify" else "code-review-graph"
                    console = payload / "venv" / (f"Scripts/{name}.exe" if os.name == "nt" else f"bin/{name}")
                    console.write_bytes(b"non-executed console fixture")
            return manager.CommandResult(0, "", "", False, False, False)

        with mock.patch.object(manager.shutil, "which", return_value=sys.executable), mock.patch.object(manager, "_create_copy_venv", side_effect=create_venv), mock.patch.object(manager, "_run_bounded", side_effect=run_archive_command), mock.patch.dict(os.environ, {"UV_LINK_MODE": "hardlink"}):
            executable, interpreter, detail = manager._archive_provider(spec, artifact, work, payload, Path(sys.executable), None)
        check(len(captured) == 2 and "-r" in captured[0] and "-r" not in captured[1], "archive probe did not cover both dependency and main-wheel installation")
        check(executable.is_file() and interpreter is not None and interpreter.is_file() and detail["installer_cache_policy"] == "transaction-private", "copy command probe did not complete the real archive branch")
    return 2


def check_cache_manifest_preparation_time(root: Path, flat_cache: Path, cache_lock: dict[str, object]) -> int:
    """Private preparation time must never relax candidate/slot validation."""
    cache = manager._provider_cache

    def pending(label: str) -> tuple[Path, dict[str, object], dict[str, object], str]:
        directory = root / f"time-contract-{label}"
        cache.prepare_from_flat(directory, flat_cache, cache_lock)
        cache.load_and_verify(directory, cache_lock)
        manifest = cache._load_cache_state_json(directory, cache.MANIFEST_NAME, "time fixture manifest")
        owner = cache._cache_owner(directory, create=False)
        prepared_at = cache._utc_now()
        owner = cache._prepare_manifest_generation(directory, owner, manifest, prepared_at=prepared_at)
        return directory, manifest, owner, prepared_at

    def rejected(directory: Path, operation: object, expected: str) -> None:
        before = manager._tree_cleanup_identity(directory)
        try:
            operation()
        except cache.CacheError as exc:
            check(str(exc) == expected, "pending manifest time failed at an unrelated boundary")
        else:
            raise AssertionError("invalid pending manifest time/identity was accepted")
        check(manager._tree_cleanup_identity(directory) == before, "rejected pending manifest mutated its cache or intent")

    for label, value in (("null", None), ("invalid-date", "2026-02-30T00:00:00Z")):
        directory, manifest, owner, prepared_at = pending(label)
        owner["manifest_publish_intent"]["prepared_at"] = value
        cache._atomic_json(directory / cache.CACHE_OWNER_NAME, owner)
        rejected(directory, lambda: cache.prepare_from_flat(directory, flat_cache, cache_lock), "controlled cache manifest preparation time is malformed")
    directory, manifest, owner, prepared_at = pending("legacy-unpublished")
    owner["manifest_publish_intent"].pop("prepared_at")
    cache._atomic_json(directory / cache.CACHE_OWNER_NAME, owner)
    rejected(directory, lambda: cache.prepare_from_flat(directory, flat_cache, cache_lock), "controlled cache unpublished legacy manifest intent has no stable preparation time; preserved")
    directory, manifest, owner, prepared_at = pending("other-candidate")
    changed = copy.deepcopy(manifest)
    changed["objects"][0]["bytes"] += 1
    changed["manifest_digest"] = cache._canonical_digest({key: value for key, value in changed.items() if key != "manifest_digest"})
    rejected(directory, lambda: cache._prepare_manifest_generation(directory, owner, changed, prepared_at=prepared_at), "controlled cache has an unfinished manifest publication for another generation")
    wrong_slot = copy.deepcopy(owner)
    wrong_slot["manifest_publish_intent"]["slot_identity"][1] += 1
    rejected(directory, lambda: cache._reconcile_manifest_publish_intent(directory, wrong_slot), "controlled cache manifest publication intent is malformed")
    directory, manifest, owner, prepared_at = pending("changed-object")
    digest = manifest["objects"][0]["object_sha256"]
    object_path = cache._object_path(directory, digest)
    original_object = object_path.read_bytes()
    object_path.write_bytes(b"wrong cached object")
    rejected(directory, lambda: cache.prepare_from_flat(directory, flat_cache, cache_lock), "existing controlled cache object content cannot be proven")
    object_path.write_bytes(original_object)
    check(cache.prepare_from_flat(directory, flat_cache, cache_lock)["status"] == "prepared", "restored exact object did not recover its pending candidate")
    directory, manifest, owner, prepared_at = pending("legacy-published")
    cache._atomic_json(directory / cache.MANIFEST_NAME, manifest)
    owner["manifest_publish_intent"].pop("prepared_at")
    cache._atomic_json(directory / cache.CACHE_OWNER_NAME, owner)
    slot = directory / owner["manifest_publish_intent"]["slot_name"]
    original_slot = slot.read_bytes()
    corrupted = json.loads(original_slot)
    corrupted["objects"][0]["bytes"] += 1
    corrupted["manifest_digest"] = cache._canonical_digest({key: value for key, value in corrupted.items() if key not in {"manifest_digest", "cache_state_generation"}})
    slot.write_text(json.dumps(corrupted), encoding="utf-8")
    rejected(directory, lambda: cache.prepare_from_flat(directory, flat_cache, cache_lock), "controlled cache manifest slot differs from its durable publication intent")
    slot.write_bytes(original_slot)
    check(cache.prepare_from_flat(directory, flat_cache, cache_lock)["status"] == "prepared", "exact published legacy intent did not reconcile without the new private field")
    cache.load_and_verify(directory, cache_lock)
    check(cache._cache_owner(directory, create=False)["manifest_publish_intent"] is None, "published legacy intent was not finalized")
    return 1


def check_finished_cache_view_cleanup(root: Path, cache_root: Path, cache_lock: dict[str, object]) -> int:
    """Deleting owned cache views must not bypass full transaction ownership."""
    target = root / "finished-cache-view-cleanup"
    with mock.patch.dict(os.environ, {"HOME": str(target / "home"), "USERPROFILE": str(target / "home"), "CODEX_HOME": str(target / "codex")}):
        transaction = manager.InstallTransaction(target, {}, cache_lock, {}, [], [])
    transaction.begin()
    transaction.stage_providers(None, cache_root, Path(sys.executable))
    marker = manager._load_json(transaction.transaction_root / manager.TRANSACTION_MARKER, "final cache cleanup fixture")
    record = marker["cache_materialization"]
    expected_files = manager._provider_cache.materialization_expected_files(manager._provider_cache.load_and_verify(cache_root, cache_lock))
    removed = manager._provider_cache.remove_materialization_view_if_exact(
        transaction.transaction_root / "cache-view", expected_files,
        {name: tuple(value) for name, value in record["directory_identities"].items()},
        {name: tuple(value) for name, value in record["file_identities"].items()},
    )
    check(removed and not (transaction.transaction_root / "cache-view").exists() and not (transaction.transaction_root / "cache-view-stage").exists(), "cache cleanup fixture did not remove only its exact views")
    transaction._journal_state("cleanup-started")
    marker = manager._load_json(transaction.transaction_root / manager.TRANSACTION_MARKER, "views removed cleanup journal")
    result = manager._validate_transaction_cache_stage(transaction.transaction_root, marker, cache_lock, allow_cleanup_progress=True)
    check(result["expected_files"] == {}, "completed view deletion was not recognized as cleanup progress")
    try:
        manager._validate_transaction_cache_stage(transaction.transaction_root, dict(marker, state="cache-materialized"), cache_lock)
    except manager.ProviderError as exc:
        check("missing its final view" in str(exc), "normal completed state without cache views failed for the wrong reason")
    else:
        raise AssertionError("normal completed state accepted absent cache views")
    unknown = transaction.transaction_root / "unknown-after-cache-cleanup.bin"
    unknown.write_bytes(b"preserve unknown transaction content")
    deferred = transaction._cleanup_success()
    check(deferred["status"] == "deferred" and unknown.read_bytes() == b"preserve unknown transaction content", "missing cache views bypassed full transaction payload ownership")
    unknown.unlink()
    completed = transaction._cleanup_success()
    check(completed["status"] == "completed" and not transaction.transaction_root.exists(), "owned transaction cleanup did not finish after its cache views were removed")
    return 1


def check_bounded_drain_authority(root: Path) -> int:
    """Pipe scheduling cannot override a known containment observation."""
    for authority, remains_alive, expected_background in (
        (False, False, False), (True, False, True), (None, False, True),
        (False, True, None),
    ):
        threads = []
        closed_records = []

        class Process:
            pid = os.getpid()
            background_processes_started = authority

            def __init__(self) -> None:
                self.stdout = io.BytesIO(b"bounded fixture output\n")
                self.stderr = io.BytesIO(b"")
                self.waits = []
                self.terminations = 0

            def wait(self, *, timeout: float) -> int:
                self.waits.append(timeout)
                return 0

            def terminate_tree(self) -> None:
                self.terminations += 1

        process = Process()

        class Loader:
            def create_module(self, spec: object) -> object:
                return None

            def exec_module(self, module: object) -> None:
                module.spawn_contained = lambda *_args, **_kwargs: process

        class DelayedDrain:
            def __init__(self, *, target: object, args: object, daemon: bool) -> None:
                self.target = target
                self.args = args
                self.alive = True
                self.joins = []
                threads.append(self)

            def start(self) -> None:
                self.target(*self.args)

            def join(self, *, timeout: float) -> None:
                self.joins.append(timeout)
                if timeout == 2 and not remains_alive:
                    self.alive = False

            def is_alive(self) -> bool:
                return self.alive

        spec = importlib.util.spec_from_loader("_bounded_containment_fixture", Loader())
        with mock.patch.object(manager.importlib.util, "spec_from_file_location", return_value=spec), mock.patch.object(manager.threading, "Thread", DelayedDrain), mock.patch.object(manager.os, "killpg", side_effect=ProcessLookupError, create=True):
            if remains_alive:
                try:
                    manager._run_bounded([Path(sys.executable)], cwd=root, timeout=7, process_closed=closed_records.append)
                except manager.ProviderError as exc:
                    check(str(exc) == "contained Provider output pipes remained open after tree termination", "persistent drain failed for an unrelated reason")
                else:
                    raise AssertionError("authoritative empty tree hid a persistently hanging drain")
                check(not closed_records and process.stdout.closed and process.stderr.closed, "persistent drain emitted a successful closure or skipped pipe close")
            else:
                result = manager._run_bounded([Path(sys.executable)], cwd=root, timeout=7, process_closed=closed_records.append)
                check(result.returncode == 0 and result.stdout == "bounded fixture output\n" and not result.timed_out and not result.truncated, "drain classification changed output or timeout behavior")
                check(result.background_processes_started is expected_background, "drain scheduling overrode authoritative containment or lost the conservative fallback")
                check(len(closed_records) == 1 and closed_records[0]["background_processes_started"] is expected_background, "closed-process record lost its containment observation")
        check(process.waits == [7] and process.terminations == 1, "drain classification changed process wait/termination semantics")
        check(all(thread.joins == ([0.25, 2, 1] if remains_alive else [0.25, 2]) for thread in threads), "drain classification changed the existing bounded drain waits")
    return 4


def check_recovery_publication_candidates(root: Path) -> int:
    """Recovery admits only the two durably registered publication candidates."""
    cases = 0
    for kind, field in (
        ("runtime", "runtime_target_identity"),
        ("receipt", "receipt_target_identity"),
    ):
        for fault in ("none", "unregistered", "sha256", "bytes", "device", "inode", "nonce", "early-abandon"):
            target = root / f"recovery-{kind}-candidate-{fault}"
            transaction = manager.InstallTransaction(target, {}, {}, {}, [], [])
            transaction.begin()
            candidate = transaction.transaction_root / f"{kind}-candidate.json"
            manager._write_json_atomic_new(candidate, {"providers": []})
            identity = manager._provider_cache.regular_file_cleanup_identity(candidate)
            changes = {}
            if fault not in {"unregistered", "early-abandon"}:
                expected = dict(identity)
                if fault == "sha256":
                    expected["sha256"] = "0" * 64
                elif fault in {"bytes", "device", "inode"}:
                    expected[fault] += 1
                changes[field] = expected
            if fault == "early-abandon":
                changes["provider_verification_intent"] = {"phase": "ready"}
                transaction._journal_state("providers-staged", **changes)
            else:
                transaction._journal_state(f"{kind}-candidate-ready", **changes)
            if fault == "nonce":
                owner_path = transaction.managed_root / manager.INSTALL_LOCK / manager.TRANSACTION_OWNER
                owner = json.loads(owner_path.read_text(encoding="utf-8"))
                owner["lock_nonce"] = "0" * 32
                owner_path.write_text(json.dumps(owner) + "\n", encoding="utf-8")
            before = manager._tree_identity(target)
            with mock.patch.object(manager, "_inspect_process_start_identity", return_value=("absent", None)), mock.patch.object(
                manager, "_close_interrupted_provider_verification_process", side_effect=AssertionError("candidate validation must precede abandonment")
            ) as close_verification:
                try:
                    recovered = manager._restore_interrupted_installation(target, catalog={}, lock={}, compatibility={}, specs=[], skills=[])
                except manager.ProviderError as exc:
                    expected_error = "owner and transaction journals disagree" if fault == "nonce" else f"{kind}-candidate.json changed before recovery"
                    check(fault != "none" and expected_error in str(exc), f"{kind}/{fault} failed at an unrelated boundary: {exc}")
                    check(manager._tree_identity(target) == before, f"{kind}/{fault} rejection changed the original transaction")
                    check(candidate.is_file(), f"{kind}/{fault} rejection deleted the candidate")
                else:
                    check(fault == "none" and recovered is not None and recovered["status"] == "recovered", f"{kind}/{fault} was not recovered/rejected correctly")
                    check(not transaction.transaction_root.exists() and not (transaction.managed_root / manager.INSTALL_LOCK).exists(), f"{kind} candidate recovery left owned transaction resources")
                close_verification.assert_not_called()
            cases += 1
    # Exercise finish's actual durable receipt-candidate publication boundary.
    # There is no product pause hook before receipt claim; the child exits only
    # when the existing exact-claim API receives this fixed source and target.
    receipt_target = root / "recovery-receipt-candidate-child"
    receipt_driver = "\n".join((
        "import os,sys",
        "from pathlib import Path",
        f"sys.path.insert(0, {str(manager.ROOT / 'scripts')!r})",
        "import provider_manager as manager",
        f"target = Path({str(receipt_target)!r})",
        "transaction = manager.InstallTransaction(target, {}, {}, {}, [], [])",
        "transaction.begin()",
        "original_claim = manager._provider_cache.claim_path_no_replace",
        "def stop_before_receipt_claim(source, destination, *, expected_source_identity=None):",
        "    if Path(source) == transaction.transaction_root / 'receipt-candidate.json' and Path(destination) == transaction.managed_root / manager.INSTALL_RECEIPT:",
        "        os._exit(73)",
        "    return original_claim(source, destination, expected_source_identity=expected_source_identity)",
        "manager._provider_cache.claim_path_no_replace = stop_before_receipt_claim",
        "transaction.finish({'providers': []}, {'status': 'pass'}, {})",
    ))
    child = subprocess.run([sys.executable, "-X", "utf8", "-B", "-c", receipt_driver], capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
    check(child.returncode == 73, f"receipt candidate child missed the actual claim: {child.returncode}; {child.stdout}; {child.stderr}")
    managed = receipt_target / manager.MANAGED_DIRECTORY
    transaction_root = next(managed.glob(".transaction-*"))
    marker = manager._load_json(transaction_root / manager.TRANSACTION_MARKER, "interrupted receipt candidate journal")
    check(marker["state"] == "receipt-candidate-ready", "receipt candidate child did not persist the expected state")
    check(marker["receipt_target_identity"] == manager._provider_cache.regular_file_cleanup_identity(transaction_root / "receipt-candidate.json"), "receipt candidate child did not durably bind the actual file")
    recovered = manager._restore_interrupted_installation(receipt_target, catalog={}, lock={}, compatibility={}, specs=[], skills=[])
    check(recovered is not None and recovered["status"] == "recovered", "interrupted actual receipt candidate was not recovered")
    check(not transaction_root.exists() and not (managed / manager.INSTALL_LOCK).exists() and not (managed / manager.INSTALL_RECEIPT).exists(), "receipt candidate recovery left a false commit or owned transaction resources")
    return cases + 1


def check_previous_snapshot_recovery_identity(root: Path) -> int:
    """Keep exact snapshot ownership across each real restoration move."""
    import copy

    base = root / "previous-snapshot-recovery"
    base.mkdir()
    _catalog, _lock, _compatibility, specs = manager.load_contracts()
    skill_rows = [{"name": "wuyong-snapshot-one"}, {"name": "wuyong-snapshot-two"}]

    def fixture(name: str, malformed: str = "") -> tuple[Path, Path, dict[str, Any], list[tuple[Path, Path, dict[str, Any], str]]]:
        target = base / name
        managed = target / manager.MANAGED_DIRECTORY
        snapshot = managed / manager.PREVIOUS_INSTALL
        snapshot.mkdir(parents=True)
        manifest: dict[str, Any] = {"providers": [], "skills": []}
        moves: list[tuple[Path, Path, dict[str, Any], str]] = []
        for filename, label in ((manager.RUNTIME_MANIFEST, "runtime"), (manager.INSTALL_RECEIPT, "receipt")):
            source = snapshot / "payload" / filename
            source.parent.mkdir(exist_ok=True)
            source.write_text(json.dumps({"kind": label}) + "\n", encoding="utf-8")
            identity = manager._provider_cache.regular_file_cleanup_identity(source)
            manifest.update({label + "_" + key: value for key, value in identity.items()})
            moves.append((source, managed / filename, identity, "file"))
        metadata = snapshot / "payload/metadata"
        metadata.mkdir()
        (metadata / "contract.json").write_text("registered metadata\n", encoding="utf-8")
        manifest["metadata_cleanup_identity"] = manager._tree_cleanup_identity(metadata)
        moves.append((metadata, managed / "metadata", manifest["metadata_cleanup_identity"], "directory"))
        for spec in specs:
            relative = "payload/providers/" + spec.provider_id
            source = snapshot / relative
            source.mkdir(parents=True)
            (source / "payload.txt").write_text(spec.provider_id + "\n", encoding="utf-8")
            identity = manager._tree_cleanup_identity(source)
            destination = manager._provider_target(managed, spec)
            manifest["providers"].append({"id": spec.provider_id, "snapshot_relative": relative, "target_relative": destination.relative_to(target).as_posix(), "cleanup_identity": identity})
            moves.append((source, destination, identity, "directory"))
        for skill in skill_rows:
            name = skill["name"]
            relative = "payload/skills/" + name
            source = snapshot / relative
            source.mkdir(parents=True)
            (source / "SKILL.md").write_text("# Snapshot regression\n", encoding="utf-8")
            identity = manager._tree_cleanup_identity(source)
            manifest["skills"].append({"name": name, "kind": "directory", "snapshot_relative": relative, "target_relative": name, "cleanup_identity": identity})
            moves.append((source, target / name, identity, "directory"))
        if malformed == "duplicate-provider":
            manifest["providers"][-1] = copy.deepcopy(manifest["providers"][0])
        elif malformed == "wrong-target":
            manifest["providers"][0]["target_relative"] = "unregistered-target"
        elif malformed == "wrong-source":
            manifest["providers"][0]["snapshot_relative"] = "payload/metadata"
        elif malformed == "wrong-subtree":
            manifest["providers"][0]["cleanup_identity"]["total_bytes"] += 1
        (snapshot / manager.SNAPSHOT_MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
        return target, snapshot, manager._tree_cleanup_identity(snapshot), moves

    def rejected(target: Path, snapshot: Path, expected: dict[str, Any], label: str) -> None:
        before = manager._tree_cleanup_identity(target)
        try:
            manager._previous_snapshot_recovery_identity(snapshot, target, expected, skill_rows)
        except (manager.ProviderError, manager._provider_cache.CacheError, OSError):
            pass
        else:
            raise AssertionError("previous snapshot recovery accepted " + label)
        check(manager._tree_cleanup_identity(target) == before, "snapshot validation mutated " + label)

    target, snapshot, expected, moves = fixture("actual-moves")
    original = copy.deepcopy(expected)
    sources, residual = manager._previous_snapshot_recovery_identity(snapshot, target, expected, skill_rows)
    check(not sources and residual == expected, "intact snapshot changed its cleanup authority")
    cases = 1
    for index, (source, destination, identity, kind) in enumerate(moves):
        if kind == "file":
            manager._restore_path_no_replace(source, destination, "snapshot regression", expected_file=tuple(identity[key] for key in ("bytes", "sha256", "device", "inode")))
        else:
            manager._restore_path_no_replace(source, destination, "snapshot regression", expected_tree=identity)
        sources, residual = manager._previous_snapshot_recovery_identity(snapshot, target, expected, skill_rows)
        check(len(sources) == index + 1 and source.relative_to(snapshot).as_posix() in sources, "atomic restoration window lacks exact consumed-source proof")
        check(residual == manager._tree_cleanup_identity(snapshot) and expected == original, "restoration rewrote the original durable manifest")
        check(manager._previous_snapshot_recovery_identity(snapshot, target, expected, skill_rows) == (sources, residual), "reentrant restoration changed its authority")
        cases += 1

    restored = moves[0][1]
    held = target / "original-restored-runtime"
    restored.rename(held)
    shutil.copy2(held, restored)
    rejected(target, snapshot, expected, "same-byte restored file replacement")
    restored.unlink()
    rejected(target, snapshot, expected, "missing restored file")
    held.rename(restored)
    original_bytes = restored.read_bytes()
    restored.write_bytes(original_bytes + b"tampered")
    rejected(target, snapshot, expected, "changed restored bytes")
    restored.write_bytes(original_bytes)
    cases += 3
    receipt = moves[1][1]
    held_receipt = target / "original-restored-receipt"
    receipt.rename(held_receipt)
    shutil.copy2(held_receipt, receipt)
    rejected(target, snapshot, expected, "same-byte restored receipt replacement")
    receipt.unlink()
    rejected(target, snapshot, expected, "missing restored receipt")
    held_receipt.rename(receipt)
    receipt_bytes = receipt.read_bytes()
    receipt.write_bytes(receipt_bytes + b"tampered")
    rejected(target, snapshot, expected, "changed restored receipt bytes")
    receipt.write_bytes(receipt_bytes)
    manifest_file = snapshot / manager.SNAPSHOT_MANIFEST
    held_manifest = target / "original-snapshot-manifest"
    manifest_file.rename(held_manifest)
    shutil.copy2(held_manifest, manifest_file)
    rejected(target, snapshot, expected, "same-byte snapshot manifest replacement")
    manifest_file.unlink()
    rejected(target, snapshot, expected, "missing snapshot manifest")
    held_manifest.rename(manifest_file)
    cases += 5
    restored_tree = moves[3][1]
    unknown = restored_tree / "unexpected.txt"
    unknown.write_text("unknown", encoding="utf-8")
    rejected(target, snapshot, expected, "unknown restored subtree entry")
    unknown.unlink()
    cases += 1

    for field, value in (("entry_count", -1), ("total_bytes", -1), ("manifest_digest", "sha256:" + "0" * 64)):
        malformed = copy.deepcopy(expected)
        malformed[field] = value
        rejected(target, snapshot, malformed, "malformed durable " + field)
        cases += 1
    malformed = copy.deepcopy(expected)
    malformed["entries"].append("not-a-row")
    malformed["entry_count"] += 1
    malformed["manifest_digest"] = manager._canonical_digest(malformed["entries"])
    rejected(target, snapshot, malformed, "malformed durable manifest row")
    cases += 1

    target, snapshot, expected, moves = fixture("unconsumed")
    source_file = moves[3][0] / "payload.txt"
    held = target / "held-source-payload"
    source_file.rename(held)
    rejected(target, snapshot, expected, "partial source subtree loss")
    held.rename(source_file)
    source_tree = moves[3][0]
    held_tree = target / "held-source-tree"
    source_tree.rename(held_tree)
    rejected(target, snapshot, expected, "whole source missing without restored target")
    held_tree.rename(source_tree)
    unknown = snapshot / "unregistered.txt"
    unknown.write_text("unregistered", encoding="utf-8")
    rejected(target, snapshot, expected, "unregistered snapshot entry")
    unknown.unlink()
    cases += 3
    for malformed in ("duplicate-provider", "wrong-target", "wrong-source", "wrong-subtree"):
        target, snapshot, expected, _moves = fixture(malformed, malformed)
        rejected(target, snapshot, expected, malformed)
        cases += 1

    target, stable, expected, moves = fixture("candidate-moves")
    transaction = manager.InstallTransaction(target, {}, {}, {}, [], skill_rows)
    transaction._legacy_selected_provider_ids = []
    transaction._legacy_selection_is_default = False
    transaction.begin()
    candidate = transaction.transaction_root / "previous-install-candidate"
    manager._provider_cache.claim_path_no_replace(stable, candidate, expected_source_identity=tuple(expected["root_identity"]))
    transaction._journal_state("provider-committed", previous_snapshot_cleanup_identity=expected)
    marker = manager._load_transaction_journal(transaction.transaction_root / manager.TRANSACTION_MARKER, "candidate restoration regression")
    manager._prevalidate_transaction_tree_exact(transaction.transaction_root, marker, {})
    for index, (old_source, destination, identity, kind) in enumerate(moves):
        source = candidate / old_source.relative_to(stable)
        if kind == "file":
            manager._restore_path_no_replace(source, destination, "candidate regression", expected_file=tuple(identity[key] for key in ("bytes", "sha256", "device", "inode")))
        else:
            manager._restore_path_no_replace(source, destination, "candidate regression", expected_tree=identity)
        manager._prevalidate_transaction_tree_exact(transaction.transaction_root, marker, {}, recovery_snapshot_skills=skill_rows)
        check(manager._load_transaction_journal(transaction.transaction_root / manager.TRANSACTION_MARKER, "candidate restoration unchanged journal") == marker, "candidate proof changed durable state between moves")
        cases += 1
    try:
        manager._prevalidate_transaction_tree_exact(transaction.transaction_root, marker, {})
    except manager.ProviderError:
        pass
    else:
        raise AssertionError("ordinary transaction preflight admitted a consumed snapshot without recovery proof")
    cases += 1
    return cases


def check_skill_stage_residual_identity(root: Path) -> int:
    """Exercise actual Skill moves and preserve every unregistered residual."""
    import copy

    fixture = root / "skill-stage-residual"
    fixture.mkdir()
    rows = []
    for suffix in ("one", "two"):
        source = fixture / "sources" / ("wuyong-residual-" + suffix)
        source.mkdir(parents=True)
        for name, content in {
            "SKILL.md": "# Residual identity fixture\n",
            "VERSION": "1.0.0\n", "skill.capability.json": "{}\n",
            "payload.txt": "unchanged fixture payload\n",
        }.items():
            (source / name).write_text(content, encoding="utf-8")
        rows.append({"name": source.name, "path": str(source), "version": "1.0.0"})
    transaction = manager.InstallTransaction(fixture / "target", {}, {}, {}, [], rows)
    transaction._legacy_selected_provider_ids = []
    transaction._legacy_selection_is_default = False
    transaction.begin()
    transaction.stage_skills()
    stage = transaction.transaction_root / "skill-stage"
    marker_path = transaction.transaction_root / manager.TRANSACTION_MARKER

    def journal() -> dict[str, Any]:
        return manager._load_json(marker_path, "Skill residual regression journal")

    def validate(marker: dict[str, Any] | None = None) -> None:
        manager._prevalidate_transaction_tree_exact(transaction.transaction_root, marker or journal(), {})

    def rejected(label: str, marker: dict[str, Any] | None = None) -> None:
        before = manager._tree_cleanup_identity(stage)
        try:
            validate(marker)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError("Skill residual identity accepted " + label)
        check(manager._tree_cleanup_identity(stage) == before, "prevalidation mutated " + label)

    validate()
    cases = 1
    original_claim = manager._provider_cache.claim_path_no_replace
    first_name = rows[0]["name"]

    class InterruptedMove(RuntimeError):
        pass

    def interrupt_after_move(source: Path, target: Path, **kwargs: Any) -> Any:
        result = original_claim(source, target, **kwargs)
        if source == stage / first_name:
            raise InterruptedMove("real first Skill move completed before the next journal")
        return result

    with mock.patch.object(manager._provider_cache, "claim_path_no_replace", side_effect=interrupt_after_move):
        try:
            transaction.commit_skills()
        except InterruptedMove:
            pass
        else:
            raise AssertionError("first Skill publication interruption did not execute")
    check(not manager._lexists(stage / first_name), "interrupted Skill candidate did not move")
    check((transaction.target_root / first_name).is_dir(), "interrupted Skill target is missing")
    check(journal()["state"] == "skill-commit-started", "move did not retain its durable commit phase")
    validate()
    cases += 1

    precommit = copy.deepcopy(journal())
    precommit["state"] = "skill-staged"
    rejected("whole candidate missing before commit", precommit)
    cases += 1
    for field, value in (("entry_count", -1), ("total_bytes", -1), ("manifest_digest", "sha256:" + "0" * 64)):
        malformed = copy.deepcopy(journal())
        malformed["skill_stage_cleanup_identity"][field] = value
        rejected("malformed original manifest " + field, malformed)
        cases += 1
    malformed = copy.deepcopy(journal())
    manifest = malformed["skill_stage_cleanup_identity"]
    manifest["entries"].append("not-a-row")
    manifest["entry_count"] += 1
    manifest["manifest_digest"] = manager._canonical_digest(manifest["entries"])
    rejected("non-object original manifest row", malformed)
    cases += 1
    for modification in ("duplicate", "target", "subtree"):
        malformed = copy.deepcopy(journal())
        claim = malformed["skill_claims"][0]
        if modification == "duplicate":
            malformed["skill_claims"].append(copy.deepcopy(claim))
        elif modification == "target":
            claim["target"] = str(fixture / "unregistered-target")
        else:
            claim["cleanup_identity"]["root_identity"][1] += 1
        rejected("unbound claim " + modification, malformed)
        cases += 1

    extra = stage / "unknown.txt"
    extra.write_text("preserve unknown\n", encoding="utf-8")
    rejected("unknown residual file")
    check(extra.read_text(encoding="utf-8") == "preserve unknown\n", "unknown residual was deleted")
    extra.unlink()
    cases += 1
    payload = stage / rows[1]["name"] / "payload.txt"
    held = fixture / "held-payload.txt"
    payload.rename(held)
    try:
        rejected("missing file inside an existing candidate")
        cases += 1
        payload.write_bytes(held.read_bytes())
        try:
            rejected("same-byte replacement inside an existing candidate")
            cases += 1
        finally:
            payload.unlink()
    finally:
        held.rename(payload)
    unknown_root = stage / "wuyong-unregistered"
    unknown_root.mkdir()
    try:
        rejected("unknown residual root")
        cases += 1
    finally:
        unknown_root.rmdir()
    validate()

    second = rows[1]["name"]
    claim = next(row for row in journal()["skill_claims"] if row["name"] == second)
    original_claim(stage / second, transaction.target_root / second,
                   expected_source_identity=tuple(claim["cleanup_identity"]["root_identity"]))
    transaction._journal_state("skills-committed")
    validate()
    cases += 1
    # Recovery may have already removed a new target before its next journal.
    # Its absence must not make the independently bound residual stage unsafe.
    for claim in journal()["skill_claims"]:
        manager._remove_tree_exact_manifest(Path(claim["target"]), claim["cleanup_identity"], "owned regression target")
    validate()
    transaction._journal_state("recovery-cleanup-ready")
    validate()
    cases += 1
    transaction._cleanup_success()
    check(not transaction.transaction_root.exists(), "Skill residual fixture cleanup did not finish")
    check(not (transaction.managed_root / manager.INSTALL_LOCK).exists(), "Skill residual fixture lock was retained")
    # Interrupt the next old-Skill backup after the first new Skill moved.
    # The top-level phase must not regress to a generic Provider backup state.
    backup_transaction = manager.InstallTransaction(fixture / "backup-target", {}, {}, {}, [], rows)
    backup_transaction._legacy_selected_provider_ids = []
    backup_transaction._legacy_selection_is_default = False
    backup_transaction.begin()
    backup_transaction.stage_skills()
    for row in rows:
        manager._copy_skill(Path(row["path"]), backup_transaction.target_root / row["name"])
    backup_transaction.backup_root.mkdir()
    backup_root_identity = list(manager._path_identity(backup_transaction.backup_root))
    backup_transaction._journal_state("backup-root-ready", backup_root_identity=backup_root_identity,
                                      backup_directory_identities={".": backup_root_identity}, backup_claims=[])
    second_old = backup_transaction.target_root / rows[1]["name"]
    second_old_identity = manager._tree_cleanup_identity(second_old)

    def interrupt_next_backup(source: Path, target: Path, **kwargs: Any) -> Any:
        result = original_claim(source, target, **kwargs)
        if source == second_old:
            raise InterruptedMove("next old Skill backup moved before its completed journal")
        return result

    with mock.patch.object(manager._provider_cache, "claim_path_no_replace", side_effect=interrupt_next_backup):
        try:
            backup_transaction.commit_skills()
        except InterruptedMove:
            pass
        else:
            raise AssertionError("second Skill backup interruption did not execute")
    backup_marker = manager._load_json(backup_transaction.transaction_root / manager.TRANSACTION_MARKER,
                                      "interrupted next Skill backup")
    check(backup_marker["state"] == "skill-commit-started", "next Skill backup lost the commit phase")
    second_backup = backup_transaction.backup_root / "skills" / rows[1]["name"]
    check(manager._tree_cleanup_identity(second_backup) == second_old_identity, "next Skill backup changed old content or identity")
    check(not manager._lexists(backup_transaction.transaction_root / "skill-stage" / first_name),
          "first candidate had not moved before the next backup interruption")
    manager._prevalidate_transaction_tree_exact(backup_transaction.transaction_root, backup_marker, {})
    backup_transaction._cleanup_success()
    check(not backup_transaction.transaction_root.exists(), "backup window fixture cleanup did not finish")
    cases += 1

    return cases


def check_unused_post_commit_abandonment(root: Path) -> int:
    """Abandonment removes only the registered, unused private empty layout."""
    _catalog, _lock, _compatibility, specs = manager.load_contracts()
    provider_ids = [spec.provider_id for spec in specs]
    cases = 0

    def fixture(name: str) -> tuple[Path, dict[str, object]]:
        transaction = root / f"unused-post-{name}"
        post = transaction / "post-commit-verification"
        for provider_id in provider_ids:
            (post / provider_id / "provider-home").mkdir(parents=True)
            (post / provider_id / "provider-temp").mkdir()
        return transaction, {
            "state": "providers-staged",
            "provider_verification_intent": {"phase": "ready", "provider_id": provider_ids[0]},
            "provider_claims": [{"provider_id": value} for value in provider_ids],
            "post_commit_cleanup_identity": manager._tree_cleanup_identity(post),
        }

    for state, phase in (("providers-staged", "ready"), ("providers-staged", "running"),
                         ("providers-staged", "process-closed"),
                         ("abandoned-provider-verification", "abandoned-interrupted-output")):
        transaction, marker = fixture(phase)
        marker["state"] = state
        marker["provider_verification_intent"]["phase"] = phase
        original = copy.deepcopy(marker)
        manager._remove_unused_post_commit_verification(transaction, marker)
        manager._remove_unused_post_commit_verification(transaction, marker)
        check(not (transaction / "post-commit-verification").exists() and marker == original,
              "unused post cleanup changed its durable identity or failed to reenter")
        cases += 1

    transaction, marker = fixture("interrupted")
    original_delete = manager._provider_cache.delete_plain_directory_if_exact
    deleted = []

    def interrupt_empty_directory(path: Path, **kwargs: object) -> bool:
        if deleted:
            raise manager.ProviderError("injected unused post cleanup interruption")
        result = original_delete(path, **kwargs)
        check(result, "first exact unused directory removal failed")
        deleted.append(path)
        return result

    with mock.patch.object(manager._provider_cache, "delete_plain_directory_if_exact",
                           side_effect=interrupt_empty_directory):
        try:
            manager._remove_unused_post_commit_verification(transaction, marker)
        except manager.ProviderError as exc:
            check("injected unused post cleanup interruption" in str(exc), str(exc))
        else:
            raise AssertionError("unused post cleanup interruption was ignored")
    check(len(deleted) == 1 and not deleted[0].exists(), "cleanup did not consume exactly one registered directory")
    manager._remove_unused_post_commit_verification(transaction, marker)
    check(not (transaction / "post-commit-verification").exists(), "partial unused cleanup did not reenter")
    cases += 1

    scenarios = ("unknown-file", "unknown-directory", "replaced-child", "replaced-root",
                 "missing-manifest", "bad-digest", "bad-count", "nonempty-manifest",
                 "wrong-layout", "wrong-stage", "wrong-phase", "duplicate-claims", "wrong-provider")
    for scenario in scenarios:
        transaction, marker = fixture(scenario)
        post = transaction / "post-commit-verification"
        manifest = marker["post_commit_cleanup_identity"]
        child = post / provider_ids[0] / "provider-home"
        if scenario == "unknown-file":
            (child / "unknown.txt").write_text("preserve", encoding="utf-8")
        elif scenario == "unknown-directory":
            (child / "unknown").mkdir()
        elif scenario == "replaced-child":
            child.rename(transaction / "retained-original-child")
            child.mkdir()
        elif scenario == "replaced-root":
            post.rename(transaction / "retained-original-root")
            post.mkdir()
        elif scenario == "missing-manifest":
            marker.pop("post_commit_cleanup_identity")
        elif scenario == "bad-digest":
            manifest["manifest_digest"] = "sha256:" + "0" * 64
        elif scenario == "bad-count":
            manifest["entry_count"] += 1
        elif scenario == "nonempty-manifest":
            (child / "recorded-output.txt").write_text("previous post execution", encoding="utf-8")
            marker["post_commit_cleanup_identity"] = manager._tree_cleanup_identity(post)
        elif scenario == "wrong-layout":
            (child / "recorded-directory").mkdir()
            marker["post_commit_cleanup_identity"] = manager._tree_cleanup_identity(post)
        elif scenario == "wrong-stage":
            marker["state"] = "runtime-write-ready"
        elif scenario == "wrong-phase":
            marker["provider_verification_intent"]["phase"] = "verified"
        elif scenario == "duplicate-claims":
            marker["provider_claims"].append(dict(marker["provider_claims"][0]))
        else:
            marker["provider_verification_intent"]["provider_id"] = "unknown-provider"
        before = manager._tree_cleanup_identity(transaction)
        try:
            manager._remove_unused_post_commit_verification(transaction, marker)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError(f"unsafe unused post tree was accepted: {scenario}")
        check(manager._tree_cleanup_identity(transaction) == before,
              f"unsafe unused post tree was modified before rejection: {scenario}")
        cases += 1

    legacy = root / "unused-post-old-no-tree"
    legacy.mkdir()
    manager._remove_unused_post_commit_verification(legacy, {})
    check(not list(legacy.iterdir()), "old diagnostic without post tree was changed")
    cases += 1

    # Reproduce the already-released b0 layout using the real abandonment path.
    # A read must stay read-only; only formal recovery may remove its empty tree.
    prepared = root / "unused-post-prepared"
    make_prepared(prepared)
    target = root / "unused-post-released-target"

    def bounded_unclassified(staged: object, **_kwargs: object) -> object:
        (staged.payload_root.parent / "verification-state" / "bounded.txt").write_text("bounded", encoding="utf-8")
        raise manager.ProviderError("injected released old-layout diagnostic")

    with mock.patch.object(manager, "_remove_unused_post_commit_verification"), mock.patch.object(
        manager, "_verify_provider", side_effect=bounded_unclassified,
    ):
        payload = json.loads(expect_failure(target, prepared, ""))
    check(payload.get("status") == "abandoned-provider-verification", "old-layout fixture did not use real abandonment")
    managed = target / manager.MANAGED_DIRECTORY
    diagnostics = list(managed.glob(".transaction-*"))
    check(len(diagnostics) == 1, "old-layout fixture did not preserve exactly one transaction")
    diagnostic = diagnostics[0]
    resolver_spec = importlib.util.spec_from_file_location(
        "_unused_post_abandonment_resolver", manager.ROOT / "wuyong-task-wizard/internal-runtime/provider-hub/provider_resolver.py",
    )
    check(resolver_spec is not None and resolver_spec.loader is not None, "resolver is unavailable")
    resolver = importlib.util.module_from_spec(resolver_spec)
    resolver_spec.loader.exec_module(resolver)
    receipt_before = (diagnostic / "failure-receipt.json").read_bytes()
    tree_before = manager._tree_cleanup_identity(diagnostic)
    check(manager._abandoned_provider_verification_directories(managed) == []
          and resolver._canonical_abandoned_verification(diagnostic, managed) is None
          and manager._tree_cleanup_identity(diagnostic) == tree_before,
          "old post layout was accepted or modified by a read-only diagnostic lookup")
    retry = json.loads(expect_failure(target, prepared, "stage:graphify"))
    check(retry.get("status") == "rolled-back" and retry.get("rollback_problems") == []
          and manager._abandoned_provider_verification_directories(managed) == [diagnostic]
          and resolver._canonical_abandoned_verification(diagnostic, managed) is not None
          and (diagnostic / "failure-receipt.json").read_bytes() == receipt_before
          and not (diagnostic / "post-commit-verification").exists(),
          "formal recovery did not normalize the released empty post layout without changing receipts")
    cases += 1
    return cases


def check_post_commit_verification_cleanup(root: Path) -> int:
    catalog, lock, compatibility, specs = manager.load_contracts()
    cases = 0
    for mutation in (
        "bounded-output", "unknown-root", "unknown-provider", "changed-other-provider",
        "replaced-home", "missing-home", "replaced-provider", "replaced-root",
        "malformed-manifest", "over-budget", "wrong-provider",
    ):
        base = root / f"pv-manifest-{mutation}"
        base.mkdir()
        for provider_id in ("first", "second"):
            for name in ("provider-home", "provider-temp"):
                (base / provider_id / name).mkdir(parents=True)
        (base / "second/provider-home/old.txt").write_text("old", encoding="utf-8")
        expected = manager._tree_cleanup_identity(base)
        provider_id = "first"
        if mutation == "bounded-output":
            (base / "first/provider-home/out.txt").write_text("bounded", encoding="utf-8")
        elif mutation == "unknown-root":
            (base / "unknown.txt").write_text("unknown", encoding="utf-8")
        elif mutation == "unknown-provider":
            (base / "first/unknown.txt").write_text("unknown", encoding="utf-8")
        elif mutation == "changed-other-provider":
            (base / "second/provider-home/old.txt").write_text("changed", encoding="utf-8")
        elif mutation in {"replaced-home", "missing-home"}:
            home = base / "first/provider-home"
            home.rename(base.parent / (base.name + "-preserved-home"))
            if mutation == "replaced-home":
                home.mkdir()
        elif mutation == "replaced-provider":
            (base / "first").rename(base.parent / (base.name + "-preserved-provider"))
            for name in ("provider-home", "provider-temp"):
                (base / "first" / name).mkdir(parents=True)
        elif mutation == "replaced-root":
            prior = base.parent / (base.name + "-preserved-root")
            base.rename(prior)
            shutil.copytree(prior, base)
        elif mutation == "malformed-manifest":
            expected["entries"].append(None)
        elif mutation == "over-budget":
            (base / "first/provider-home/out.txt").write_text("bounded", encoding="utf-8")
        elif mutation == "wrong-provider":
            provider_id = "../first"
        before = manager._tree_cleanup_identity(base)
        with mock.patch.object(manager, "MAX_VERIFICATION_ENTRIES", 2 if mutation == "over-budget" else manager.MAX_VERIFICATION_ENTRIES):
            try:
                observed = manager._validated_post_commit_verification(base, expected, provider_id)
            except manager.ProviderError:
                check(mutation != "bounded-output", "bounded post-commit output was rejected")
            else:
                check(mutation == "bounded-output" and observed == before,
                      f"unsafe post-commit output was accepted: {mutation}")
        check(manager._tree_cleanup_identity(base) == before,
              f"post-commit validation changed its input: {mutation}")
        cases += 1

    for pause in ("begin-journal-ready", "begin-lock-candidate-ready"):
        for tampered in (False, True):
            target = root / f"pv-prelock-{pause}-{int(tampered)}"
            transaction = manager.InstallTransaction(target, catalog, lock, compatibility, specs, [])
            def stop_at_pause(point: str) -> None:
                if point == pause:
                    if tampered:
                        (transaction.transaction_root / "post-commit-verification/unknown.txt").write_text("unknown", encoding="utf-8")
                    raise manager.ProviderError("test pre-lock interruption")
            with mock.patch.object(transaction, "_test_pause", side_effect=stop_at_pause):
                try:
                    transaction.begin()
                except manager.ProviderError as exc:
                    check(str(exc) == "test pre-lock interruption", f"pre-lock setup failed: {exc}")
                else:
                    raise AssertionError("pre-lock interruption was not reached")
            post_root = transaction.transaction_root / "post-commit-verification"
            marker = manager._load_json(transaction.transaction_root / manager.TRANSACTION_MARKER, "post-commit pre-lock fixture")
            expected = marker["post_commit_cleanup_identity"]
            check(expected["entry_count"] == 3 * len(specs) and expected["total_bytes"] == 0,
                  "initial post-commit identity did not register every fixed empty directory")
            check((manager._tree_cleanup_identity(post_root) == expected) is not tampered,
                  "pre-lock journal adopted unknown post-commit output")
            check(not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists(),
                  "pre-lock interruption claimed the canonical lock")
            preserved = manager._tree_cleanup_identity(transaction.transaction_root)
            replacement = manager.InstallTransaction(target, catalog, lock, compatibility, specs, [])
            replacement.begin()
            check(manager._tree_cleanup_identity(transaction.transaction_root) == preserved,
                  "new transaction changed unclaimed pre-lock state")
            rollback = replacement.rollback(manager.ProviderError("test empty transaction rollback"))
            check(rollback["status"] == "rolled-back" and rollback["rollback_problems"] == [],
                  f"new empty transaction could not release its registered verification state: {rollback}")
            cases += 1

    for scenario in ("failed-empty", "prior-success-output", "failed-unknown-output"):
        case_root = root / f"pv-{scenario}"
        prepared = case_root / "p"
        prepared.mkdir(parents=True)
        make_prepared(prepared, specs)
        target = case_root / "t"
        if scenario == "prior-success-output":
            with (prepared / "graphify/bin/provider.py").open("a", encoding="utf-8") as stream:
                stream.write("\nimport os,pathlib\nif 'post-commit-verification' in os.environ.get('HOME',''):\n    pathlib.Path(os.environ['HOME'],'success.txt').write_text('registered success')\n")
        failing = prepared / "code-review-graph/bin/provider.py"
        original = failing.read_bytes()
        with failing.open("a", encoding="utf-8") as stream:
            stream.write("\nimport os,pathlib\nif 'post-commit-verification' in os.environ.get('HOME','') and action == 'version':\n")
            if scenario == "failed-unknown-output":
                stream.write("    pathlib.Path(os.environ['HOME'],'unknown.txt').write_text('failed output')\n")
            stream.write("    sys.exit(73)\n")
        args = manager.build_parser().parse_args([
            "install", "--target-root", str(target), "--prepared-provider-root", str(prepared),
            "--skip-legacy-providers", "--format", "json",
        ])
        try:
            manager.install(args)
        except manager.ProviderError as exc:
            failure = json.loads(str(exc))
        else:
            raise AssertionError(f"real post-commit exit 73 was accepted: {scenario}")
        check("exit_code=73" in failure["error"], f"wrong real post-commit failure: {failure}")
        transactions = list((target / manager.MANAGED_DIRECTORY).glob(".transaction-*"))
        if scenario == "failed-unknown-output":
            check(failure["status"] == "rollback-incomplete" and failure["rollback_problems"] and len(transactions) == 1,
                  "failed unknown output was silently adopted or deleted")
            post_root = transactions[0] / "post-commit-verification"
            marker = manager._load_json(transactions[0] / manager.TRANSACTION_MARKER, "failed post-commit fixture")
            check((post_root / "code-review-graph/provider-home/unknown.txt").read_text(encoding="utf-8") == "failed output",
                  "unregistered failed output was not preserved")
            check(manager._tree_cleanup_identity(post_root) != marker["post_commit_cleanup_identity"],
                  "failed command output was adopted into the durable identity")
        else:
            check(failure["status"] == "rolled-back" and failure["rollback_problems"] == [] and not transactions,
                  f"known post-commit state prevented complete rollback: {failure}")
            check(not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists(),
                  "post-commit failure left its canonical lock")
            if scenario == "failed-empty":
                failing.write_bytes(original)
                result = manager.install(args)
                check(result["status"] == "success", f"normal retry after post-commit failure failed: {result}")
        cases += 1
    return cases


def check_cache_materialization_rejected_claim(
    root: Path, controlled_cache: Path, cache_lock: dict[str, object]
) -> None:
    """Exercise a publication race without injecting a second cleanup race."""
    race_destination = root / "cache-view-race"
    race_outside = root / "cache-view-race-outside"
    race_outside.mkdir()
    race_sentinel = race_outside / "sentinel.bin"
    race_sentinel.write_bytes(b"outside-must-not-change\n")
    original_claim_directory = manager._provider_cache._claim_directory_no_replace
    injection_count = 0

    def claim_after_replacement(source: Path, destination: Path, *, expected_source_identity: tuple[int, int] | None = None, allow_source_indirect: bool = False) -> None:
        nonlocal injection_count
        # POSIX exact directory cleanup also uses this primitive for its
        # quarantine move. Only the publication destination belongs to this
        # fault scenario; cleanup must retain the real implementation.
        if destination == race_destination:
            injection_count += 1
            try:
                os.symlink(race_outside, destination, target_is_directory=True)
            except OSError:
                destination.mkdir()
                (destination / "attacker-owned.bin").write_bytes(b"preserve\n")
        original_claim_directory(source, destination, expected_source_identity=expected_source_identity, allow_source_indirect=allow_source_indirect)

    with mock.patch.object(
        manager._provider_cache,
        "_claim_directory_no_replace",
        side_effect=claim_after_replacement,
    ):
        try:
            manager._provider_cache.materialize(controlled_cache, cache_lock, race_destination)
        except (manager._provider_cache.CacheError, OSError):
            pass
        else:
            raise AssertionError("concurrent cache-view destination replacement was accepted")
    check(injection_count == 1, "cache publication replacement was not injected exactly once")
    check(race_sentinel.read_bytes() == b"outside-must-not-change\n", "cache materialization wrote through an indirect destination")
    check({child.name for child in race_outside.iterdir()} == {"sentinel.bin"}, "cache materialization wrote through its rejected destination")
    check(not (root / "cache-view-race-stage").exists(), "owned cache materialization staging survived a rejected claim")


def check_cache_materialization_file_loss(
    root: Path, controlled_cache: Path, cache_lock: dict[str, object]
) -> None:
    """Lose one staged file at publication, then use real cleanup unchanged."""
    incomplete_destination = root / "cache-view-incomplete"
    original_claim_directory = manager._provider_cache._claim_directory_no_replace
    injection_count = 0

    def claim_after_file_loss(source: Path, destination: Path, *, expected_source_identity: tuple[int, int] | None = None, allow_source_indirect: bool = False) -> None:
        nonlocal injection_count
        if destination == incomplete_destination:
            injection_count += 1
            removable = next(child for child in source.rglob("*") if child.is_file())
            removable.unlink()
        original_claim_directory(source, destination, expected_source_identity=expected_source_identity, allow_source_indirect=allow_source_indirect)

    with mock.patch.object(
        manager._provider_cache,
        "_claim_directory_no_replace",
        side_effect=claim_after_file_loss,
    ):
        try:
            manager._provider_cache.materialize(controlled_cache, cache_lock, incomplete_destination)
        except manager._provider_cache.CacheError:
            pass
        else:
            raise AssertionError("incomplete cache materialization view was published")
    check(injection_count == 1, "cache publication file loss was not injected exactly once")
    check(not incomplete_destination.exists(), "incomplete cache materialization destination survived rejection")
    check(not (root / "cache-view-incomplete-stage").exists(), "incomplete cache materialization staging survived rejection")


def main() -> int:
    cases = 0
    catalog, lock, compatibility, specs = manager.load_contracts()
    check([item.provider_id for item in specs] == list(manager.PROVIDER_IDS), "required Provider order drifted")
    cases += 1

    linux_stat_suffix = ["S", *(["0"] * 18), "987654"]
    check(
        manager._linux_proc_start_ticks(
            "1234 (provider name with spaces and ) characters) "
            + " ".join(linux_stat_suffix)
        )
        == "987654",
        "Linux process start identity parser split the parenthesized process name",
    )
    try:
        manager._linux_proc_start_ticks("1234 malformed")
    except ValueError:
        pass
    else:
        raise AssertionError("Linux process start identity parser accepted a malformed record")
    cases += 1

    if os.name == "nt":
        with tempfile.TemporaryDirectory() as rewrite_temp:
            rewrite_root = Path(rewrite_temp)
            rewrite_target = rewrite_root / "state.json"
            moved_target = rewrite_root / "known-old.json"
            rewrite_target.write_bytes(b"old-known\n")
            rewrite_identity = manager._path_identity(rewrite_target)
            handle_opened = threading.Event()
            replacement_attempted = threading.Event()
            replacement: dict[str, object] = {}
            real_handle_match = manager._provider_cache._windows_handle_matches_path

            def replace_same_name() -> None:
                handle_opened.wait(5)
                try:
                    os.rename(rewrite_target, moved_target)
                    rewrite_target.write_bytes(b"unknown-replacement\n")
                    replacement["succeeded"] = True
                except OSError as exc:
                    replacement["succeeded"] = False
                    replacement["error"] = type(exc).__name__
                finally:
                    replacement_attempted.set()

            replacement_thread = threading.Thread(target=replace_same_name)
            replacement_thread.start()

            def pause_after_handle_open(handle: object, path: Path) -> bool:
                matched = real_handle_match(handle, path)
                handle_opened.set()
                replacement_attempted.wait(5)
                return matched

            with mock.patch.object(
                manager._provider_cache,
                "_windows_handle_matches_path",
                side_effect=pause_after_handle_open,
            ):
                manager._provider_cache.rewrite_regular_file_exact(
                    rewrite_target,
                    b"new-known\n",
                    expected_identity=rewrite_identity,
                )
            replacement_thread.join(5)
            check(replacement.get("succeeded") is False, "same-name replacement was not excluded during exact rewrite")
            check(rewrite_target.read_bytes() == b"new-known\n", "exact rewrite did not publish known bytes")
            check(not moved_target.exists(), "same-name replacement moved the known target")
        cases += 1

    with tempfile.TemporaryDirectory() as cache_json_temp:
        cache_json_root = Path(cache_json_temp).resolve()
        cache_json_target = cache_json_root / "owner.json"
        moved_known_json = cache_json_root / "known-owner.json"
        cache_json_target.write_text('{"old":true}\n', encoding="utf-8")
        real_plain_file_identity = manager._provider_cache._plain_file_identity
        json_swapped = False

        def replace_after_identity(path: Path, label: str) -> tuple[int, int]:
            nonlocal json_swapped
            identity = real_plain_file_identity(path, label)
            if path == cache_json_target and not json_swapped:
                json_swapped = True
                os.rename(cache_json_target, moved_known_json)
                cache_json_target.write_text("unknown-replacement\n", encoding="utf-8")
            return identity

        with mock.patch.object(
            manager._provider_cache,
            "_plain_file_identity",
            side_effect=replace_after_identity,
        ):
            try:
                manager._provider_cache._atomic_json(cache_json_target, {"new": True})
            except manager._provider_cache.CacheError:
                pass
            else:
                raise AssertionError("controlled cache JSON replaced a same-name unknown object")
        check(
            cache_json_target.read_text(encoding="utf-8") == "unknown-replacement\n",
            "controlled cache JSON changed a same-name replacement",
        )
        check(
            moved_known_json.read_text(encoding="utf-8") == '{"old":true}\n',
            "controlled cache JSON changed its prior known object after replacement",
        )
    cases += 1

    with tempfile.TemporaryDirectory() as cache_state_temp:
        cache_state_root = Path(cache_state_temp)
        cache_state_owner = manager._provider_cache._cache_owner(cache_state_root, create=True)
        owner_update = dict(cache_state_owner)
        owner_update["interruption_probe"] = 1
        manager._provider_cache._atomic_json(
            cache_state_root / manager._provider_cache.CACHE_OWNER_NAME,
            owner_update,
        )
        complete_owner = manager._provider_cache._cache_owner(cache_state_root, create=False)

        def interrupt_cache_state_slot(
            path: Path,
            content: bytes,
            *,
            expected_identity: tuple[int, int],
        ) -> dict[str, object]:
            del content, expected_identity
            with path.open("r+b") as handle:
                handle.truncate(0)
                handle.write(b"{")
                handle.flush()
                os.fsync(handle.fileno())
            raise OSError("injected cache state slot interruption")

        with mock.patch.object(
            manager._provider_cache,
            "rewrite_regular_file_exact",
            side_effect=interrupt_cache_state_slot,
        ):
            try:
                manager._provider_cache._atomic_json(
                    cache_state_root / manager._provider_cache.CACHE_OWNER_NAME,
                    {**complete_owner, "interruption_probe": 2},
                )
            except OSError:
                pass
            else:
                raise AssertionError("interrupted cache state slot rewrite unexpectedly succeeded")
        check(
            manager._provider_cache._cache_owner(cache_state_root, create=False).get("interruption_probe") == 1,
            "interrupted cache state slot hid the previous complete generation",
        )
        manager._provider_cache._atomic_json(
            cache_state_root / manager._provider_cache.CACHE_OWNER_NAME,
            {**complete_owner, "interruption_probe": 2},
        )
        check(
            manager._provider_cache._cache_owner(cache_state_root, create=False).get("interruption_probe") == 2,
            "interrupted cache state slot could not be retried",
        )
    cases += 1

    # A first cache initialization can stop after its bootstrap owner, fixed
    # slots, or root marker is durable.  Each point must retain one complete
    # authority generation so the next process can finish initialization.
    with tempfile.TemporaryDirectory() as cache_bootstrap_temp:
        cache_bootstrap_root = Path(cache_bootstrap_temp)
        cache_bootstrap_driver = cache_bootstrap_root / "cache-bootstrap.py"
        cache_bootstrap_driver.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "sys.path.insert(0,sys.argv[1])\n"
            "import provider_cache as cache\n"
            "cache._cache_owner(Path(sys.argv[2]),create=True)\n",
            encoding="utf-8",
        )
        for bootstrap_pause in (
            "cache-state-bootstrap-owner-published",
            "cache-state-slots-created",
            "cache-state-marker-published",
        ):
            cache_root = cache_bootstrap_root / bootstrap_pause
            ready_path = cache_bootstrap_root / f"{bootstrap_pause}.ready.json"
            child_environment = dict(os.environ)
            child_environment.update(
                {
                    "WUYONG_PROVIDER_TEST_MODE": "1",
                    "WUYONG_PROVIDER_TEST_PAUSE_AT": bootstrap_pause,
                    "WUYONG_PROVIDER_TEST_PAUSE_FILE": str(ready_path),
                }
            )
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    str(cache_bootstrap_driver),
                    str(manager.ROOT / "scripts"),
                    str(cache_root),
                ],
                cwd=manager.ROOT,
                env=child_environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not ready_path.is_file() and child.poll() is None:
                time.sleep(0.05)
            check(
                ready_path.is_file() and child.poll() is None,
                f"cache bootstrap child did not reach {bootstrap_pause}",
            )
            child.kill()
            child.communicate(timeout=30)
            recovered_owner = manager._provider_cache._cache_owner(cache_root, create=True)
            check(
                recovered_owner["cache_id"]
                == manager._provider_cache._load_cache_state_marker(cache_root)["cache_id"],
                f"cache bootstrap did not recover {bootstrap_pause}",
            )
    cases += 1

    # A journal generation interrupted while rewriting its inactive,
    # fixed-identity slot must leave the previous generation readable and
    # permit the same transition to be retried without adopting a new path.
    with tempfile.TemporaryDirectory() as journal_temp:
        journal_root = Path(journal_temp)
        primary = journal_root / manager.TRANSACTION_MARKER
        secondary = journal_root / manager.TRANSACTION_JOURNAL_SECONDARY
        primary_identity = manager._write_json_atomic_new(primary, {})
        secondary_identity = manager._write_json_atomic_new(secondary, {})
        slot_identities = {
            manager.TRANSACTION_MARKER: [primary_identity["device"], primary_identity["inode"]],
            manager.TRANSACTION_JOURNAL_SECONDARY: [secondary_identity["device"], secondary_identity["inode"]],
        }
        initial = {
            "immutable_owner": {"journal_slot_identities": slot_identities},
            "journal_generation": 0,
            "state": "previous-complete",
        }
        initial_raw = (json.dumps(initial, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        manager._provider_cache.rewrite_regular_file_exact(
            primary,
            initial_raw,
            expected_identity=tuple(slot_identities[manager.TRANSACTION_MARKER]),
        )
        def interrupt_inactive_slot(path: Path, content: bytes, *, expected_identity: tuple[int, int]) -> dict[str, object]:
            del content, expected_identity
            with path.open("r+b") as handle:
                handle.truncate(0)
                handle.write(b"{")
                handle.flush()
                os.fsync(handle.fileno())
            raise OSError("injected inactive journal slot interruption")

        with mock.patch.object(manager._provider_cache, "rewrite_regular_file_exact", side_effect=interrupt_inactive_slot):
            try:
                manager._write_json_atomic_replace(primary, {**initial, "state": "next-complete"})
            except manager.ProviderError:
                pass
            else:
                raise AssertionError("interrupted journal slot rewrite unexpectedly succeeded")
        check(
            manager._load_json(primary, "interrupted journal")["state"] == "previous-complete",
            "interrupted inactive journal slot hid the previous complete generation",
        )
        manager._write_json_atomic_replace(primary, {**initial, "state": "next-complete"})
        retried = manager._load_json(primary, "retried journal")
        check(
            retried["state"] == "next-complete" and retried["journal_generation"] == 1,
            "interrupted journal transition was not retryable",
        )
    cases += 1

    for forbidden_key in ("install_command", "install-command", "installer_argv", "postInstallScript"):
        bad = copy.deepcopy(catalog)
        bad["providers"][0][forbidden_key] = "unsafe"
        try:
            manager.validate_contracts(bad, lock, compatibility)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError(f"Catalog command-family field was accepted: {forbidden_key}")
    cases += 1

    for payload_name in ("catalog", "lock", "compatibility"):
        bad_catalog = copy.deepcopy(catalog)
        bad_lock = copy.deepcopy(lock)
        bad_compatibility = copy.deepcopy(compatibility)
        {"catalog": bad_catalog, "lock": bad_lock, "compatibility": bad_compatibility}[payload_name][
            "schema_version"
        ] = "evil-schema/v9"
        try:
            manager.validate_contracts(bad_catalog, bad_lock, bad_compatibility)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError(f"invalid {payload_name} schema was accepted")
    cases += 1

    for field, value in (
        ("artifact_url_or_registry_identity", "https://evil.example/graphify.whl"),
        ("artifact_kind", "shell-installer"),
        ("source_repository", "https://evil.example/graphify"),
    ):
        bad_lock = copy.deepcopy(lock)
        bad_lock["providers"][0][field] = value
        try:
            manager.validate_contracts(catalog, bad_lock, compatibility)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError(f"invalid locked source binding was accepted: {field}")
    bad_lock = copy.deepcopy(lock)
    bad_lock["providers"][0]["supported_platforms"].append("plan9")
    bad_compatibility = copy.deepcopy(compatibility)
    bad_compatibility["entries"][0]["platform"].append("plan9")
    try:
        manager.validate_contracts(catalog, bad_lock, bad_compatibility)
    except manager.ProviderError:
        pass
    else:
        raise AssertionError("unknown locked platform was accepted")
    cases += 1

    ascii_environment = dict(os.environ)
    ascii_environment["PYTHONIOENCODING"] = "ascii"
    unicode_marker = chr(0x25B6)
    for output_format in ("json", "text"):
        unicode_failure = subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(manager.__file__).resolve(strict=True)),
                "compatibility-test",
                "--candidate-root",
                f"missing-{unicode_marker}-candidate",
                "--format",
                output_format,
            ],
            cwd=manager.ROOT,
            env=ascii_environment,
            capture_output=True,
            text=True,
            encoding="ascii",
            timeout=30,
            check=False,
        )
        check(unicode_failure.returncode == 1, f"Unicode {output_format} failure fixture returned the wrong exit code")
        unicode_payload = json.loads(unicode_failure.stdout)
        check(unicode_payload["status"] == "blocked" and unicode_marker in unicode_payload["error"], f"{output_format} output lost the non-ASCII failure")
        check("UnicodeEncodeError" not in unicode_failure.stderr, f"{output_format} output was not console-encoding safe")
    cases += 1

    with tempfile.TemporaryDirectory(prefix="provider-manager-selftest-") as directory, test_environment():
        root = Path(directory)
        cases += check_provider_cli_resource_isolation(root)
        cases += check_generation_upgrade(root / "generation-upgrade")
        cases += check_interruption_wait_budget(root)
        cases += check_cache_lease_contention(root)
        cases += check_skill_stage_residual_identity(root)
        cases += check_previous_snapshot_recovery_identity(root)
        cases += check_unused_post_commit_abandonment(root)
        cases += check_post_commit_verification_cleanup(root)
        cases += check_failure_recovery_edges(root)
        cases += check_staged_verification_diagnostic(root)
        cases += check_legacy_cleanup_failure(root)
        cases += check_python_archive_copy_commands(root)
        cases += check_bounded_drain_authority(root)
        cases += check_recovery_publication_candidates(root)
        if os.name == "nt":
            readonly_cleanup = root / "readonly-exact-cleanup.idx"
            readonly_bytes = b"owned readonly Git-pack cleanup fixture\n"
            readonly_cleanup.write_bytes(readonly_bytes)
            os.chmod(readonly_cleanup, 0o444)
            readonly_identity = manager._provider_cache.regular_file_cleanup_identity(readonly_cleanup)
            readonly_attributes = readonly_cleanup.lstat().st_file_attributes
            check(readonly_attributes & 1, "readonly cleanup fixture is not read-only")
            exact_delete_args = {
                "expected_bytes": readonly_identity["bytes"],
                "expected_sha256": readonly_identity["sha256"],
                "expected_identity": (readonly_identity["device"], readonly_identity["inode"]),
            }
            for bad_field, bad_value in (
                ("expected_bytes", readonly_identity["bytes"] + 1),
                ("expected_sha256", "0" * 64),
                ("expected_identity", (readonly_identity["device"], readonly_identity["inode"] + 1)),
            ):
                changed_args = {**exact_delete_args, bad_field: bad_value}
                check(
                    manager._provider_cache.delete_regular_file_if_exact(readonly_cleanup, **changed_args) is False,
                    f"readonly cleanup accepted changed {bad_field}",
                )
                check(
                    readonly_cleanup.read_bytes() == readonly_bytes
                    and manager._provider_cache.regular_file_cleanup_identity(readonly_cleanup) == readonly_identity
                    and readonly_cleanup.lstat().st_file_attributes == readonly_attributes,
                    f"rejected readonly cleanup changed file or attributes: {bad_field}",
                )
            check(
                manager._provider_cache.delete_regular_file_if_exact(readonly_cleanup, **exact_delete_args) is True
                and not readonly_cleanup.exists(),
                "exact readonly Git-pack cleanup did not remove the verified file",
            )
            cases += 1

        repository_lock_path = manager.LOCK_PATH
        repository_compatibility_path = manager.COMPATIBILITY_PATH
        repository_contract_transaction_root = manager.CONTRACT_TRANSACTION_ROOT
        sandbox_contracts = root / "active-contracts"
        sandbox_contracts.mkdir()
        sandbox_lock_path = sandbox_contracts / manager.LOCK_PATH.name
        sandbox_compatibility_path = sandbox_contracts / manager.COMPATIBILITY_PATH.name
        sandbox_lock_path.write_bytes(repository_lock_path.read_bytes())
        sandbox_compatibility_path.write_bytes(repository_compatibility_path.read_bytes())
        manager.LOCK_PATH = sandbox_lock_path
        manager.COMPATIBILITY_PATH = sandbox_compatibility_path
        manager.CONTRACT_TRANSACTION_ROOT = sandbox_contracts
        target = root / "skills"
        prepared = root / "prepared"
        prepared.mkdir()
        make_prepared(prepared)

        # Installer tools must not inherit user caches or configuration.  Both
        # environment variables and explicit argv bind cache writes to this
        # transaction's work root in online and offline modes.
        cache_work = root / "private-cache-probe"
        cache_work.mkdir()
        user_cache = root / "simulated-user-cache"
        with mock.patch.dict(
            os.environ,
            {
                "UV_CACHE_DIR": str(user_cache / "uv"),
                "PIP_CACHE_DIR": str(user_cache / "pip"),
                "npm_config_cache": str(user_cache / "npm"),
                "npm_config_userconfig": str(user_cache / "npmrc"),
            },
        ):
            private_environment, private_paths = manager._private_install_environment(cache_work)
        resolved_cache_work = cache_work.resolve(strict=True)
        for name in ("uv_cache", "pip_cache", "npm_cache", "xdg_cache", "home", "temp"):
            check(
                private_paths[name].resolve(strict=True).is_relative_to(resolved_cache_work),
                f"private installer path escaped its transaction root: {name}",
            )
        check(private_environment["UV_CACHE_DIR"] == str(private_paths["uv_cache"]), "uv cache environment is not private")
        check(private_environment["npm_config_cache"] == str(private_paths["npm_cache"]), "npm cache environment is not private")
        uv_probe = manager._uv_command(Path(sys.executable), private_paths["uv_cache"], "pip", "install", "fixture")
        npm_probe = manager._npm_command(Path(sys.executable), private_paths["npm_cache"], "ci", "--offline")
        check(uv_probe[1:3] == ["--cache-dir", private_paths["uv_cache"]], "uv argv does not fix its private cache")
        check(uv_probe.count("--no-cache") == 1, "uv argv retained a persistent sdist cache")
        check(npm_probe[-2:] == ["--cache", private_paths["npm_cache"]], "npm argv does not fix its private cache")
        check(str(user_cache) not in json.dumps(private_environment), "installer environment retained a user cache")
        cases += 1

        # Provider verification writes capability-specific fixture evidence
        # back to the provisional receipt before any Provider or Skill commit.
        verification_probe_root = root / "verification-probe"
        verification_probe_root.mkdir()
        staged_probe = manager._stage_provider(
            specs[0],
            verification_probe_root,
            prepared_root=prepared,
            offline_cache=None,
            node=Path(sys.executable).resolve(strict=True),
            fail_at="",
        )
        manager._verify_provider(staged_probe, fail_at="")
        provisional_probe = json.loads(
            (verification_probe_root / specs[0].stage_directory / "provisional-receipt.json").read_text(encoding="utf-8")
        )
        probe_actions = [row["action"] for row in provisional_probe["verification"]]
        check("fixture-code-only-extraction" in probe_actions, "Graphify capability fixture is absent from provisional receipt")
        check(
            provisional_probe["capability_fixture"]["capabilities"] == ["code-only-extraction"],
            "Graphify capability fixture receipt is malformed",
        )
        cases += 1

        # Real archive staging has Provider-specific direct children such as
        # extracted sources and installer state.  They are accepted only when
        # present in the pre-command manifest and remain byte-for-byte exact.
        dynamic_layout_root = root / "verification-dynamic-layout"
        dynamic_layout_root.mkdir()
        dynamic_staged = manager._stage_provider(
            specs[0],
            dynamic_layout_root,
            prepared_root=prepared,
            offline_cache=None,
            node=Path(sys.executable).resolve(strict=True),
            fail_at="",
        )
        dynamic_work = dynamic_staged.payload_root.parent
        (dynamic_work / "extracted").mkdir()
        (dynamic_work / "installer-state").mkdir()
        (dynamic_work / "requirements.locked.txt").write_text(
            "fixed\n",
            encoding="utf-8",
        )
        dynamic_baseline = manager._tree_cleanup_identity(dynamic_work)
        dynamic_direct = manager._provider_verification_direct_children(dynamic_baseline)
        dynamic_verification_row = manager._cleanup_manifest_entry(
            dynamic_baseline,
            "verification-state",
            "directory",
        )
        dynamic_policy = {
            "root": str(dynamic_work / "verification-state"),
            "root_identity": [
                int(dynamic_verification_row["device"]),
                int(dynamic_verification_row["inode"]),
            ],
            "max_entries": manager.MAX_VERIFICATION_ENTRIES,
            "max_files": manager.MAX_VERIFICATION_FILES,
            "max_directories": manager.MAX_VERIFICATION_DIRECTORIES,
            "max_total_bytes": manager.MAX_OUTPUT_BYTES,
            "max_depth": manager.MAX_VERIFICATION_DEPTH,
            "max_relative_path": manager.MAX_VERIFICATION_RELATIVE_PATH,
            "max_absolute_path": manager.WINDOWS_PROVIDER_PATH_BUDGET,
            "indirect_paths": "forbidden",
            "special_files": "forbidden",
        }
        (dynamic_work / "verification-state" / "bounded.txt").write_text(
            "bounded",
            encoding="utf-8",
        )
        manager._validated_provider_verification_stage(
            dynamic_work,
            dynamic_baseline,
            direct_children=dynamic_direct,
            output_policy=dynamic_policy,
            expected_provisional=None,
            allow_baseline_provisional=True,
        )
        (dynamic_work / "unexpected-top-level.txt").write_text(
            "unknown",
            encoding="utf-8",
        )
        try:
            manager._validated_provider_verification_stage(
                dynamic_work,
                dynamic_baseline,
                direct_children=dynamic_direct,
                output_policy=dynamic_policy,
                expected_provisional=None,
                allow_baseline_provisional=True,
            )
        except manager.ProviderError:
            pass
        else:
            raise AssertionError("Provider verification accepted an unregistered top-level output")
        cases += 1

        # Exercise the non-prepared path with deterministic process results so
        # the actual reviewed argv and artifact checks cannot regress to a
        # generic version/help smoke test.
        native_probe = root / "native-verification-probe"
        native_probe.mkdir()
        native_commands: dict[str, list[list[str]]] = {provider_id: [] for provider_id in manager.PROVIDER_IDS}
        active_provider = ""

        def native_run(
            argv: object,
            *,
            cwd: Path,
            timeout: int = manager.DEFAULT_TIMEOUT_SECONDS,
            env: dict[str, str] | None = None,
            process_started: object | None = None,
            process_closed: object | None = None,
        ) -> manager.CommandResult:
            del timeout
            check(process_started is None and process_closed is None, "native command fixture unexpectedly received process callbacks")
            command = [str(value) for value in argv]
            native_commands[active_provider].append(command)
            environment = env or {}
            if active_provider == "codegraph":
                check(environment.get("NODE_DISABLE_COMPILE_CACHE") == "1", "CodeGraph verification command did not disable the optional Node compile cache")
            stdout = "{}\n"
            if active_provider == "graphify":
                output_root = Path(command[command.index("--out") + 1]) / "graphify-out"
                output_root.mkdir(parents=True)
                (output_root / "graph.json").write_text(
                    json.dumps({"nodes": [{"id": "execute"}], "edges": []}) + "\n",
                    encoding="utf-8",
                )
            elif active_provider == "code-review-graph":
                state = Path(command[command.index("--data-dir") + 1])
                (state / "fixture-graph.db").write_bytes(b"readonly-graph\n")
            elif active_provider == "codegraph" and "--version" in command:
                stdout = spec.version + "\n"
            elif active_provider == "codegraph" and any(
                Path(value).name == "codegraph_index_bridge.cjs" for value in command
            ):
                check(command[-2:] == ["--fixture-query", "execute"], "CodeGraph install fixture must request its exact query explicitly")
                index_root = Path(command[-3]) / ".codegraph-wuyong"
                index_root.mkdir()
                (index_root / "fixture-index.db").write_bytes(b"index\n")
                stdout = json.dumps(
                    {
                        "status": "success",
                        "filesIndexed": 2,
                        "nodesCreated": 5,
                        "edgesCreated": 5,
                        "query": "execute",
                        "matchedNames": ["execute"],
                    }
                ) + "\n"
            elif active_provider == "codegraph" and "query" in command:
                stdout = json.dumps([{"node": {"name": "execute"}}]) + "\n"
            elif active_provider == "moli":
                stdout = "moli-js-ready\n"
            elif active_provider == "xerj":
                stdout = "--no-semantic --no-graph --state-dir --dry-run --json\n"
            elif active_provider == "archify" and "deliver" in command:
                output = Path(command[-2])
                output.write_text("<!doctype html><title>fixture</title>\n", encoding="utf-8")
            return manager.CommandResult(0, stdout, "", False, False, False)

        with mock.patch.object(manager, "_run_bounded", side_effect=native_run):
            for spec in specs:
                active_provider = spec.provider_id
                provider_payload = native_probe / spec.provider_id / "payload"
                provider_payload.mkdir(parents=True)
                executable = provider_payload / "provider-entry"
                executable.write_bytes(b"deterministic-native-entry\n")
                staged_detail: dict[str, str] = {}
                if spec.provider_id == "codegraph":
                    library_entry = provider_payload / "managed-library.js"
                    library_interpreter = provider_payload / "bundled-node.exe"
                    library_entry.write_bytes(b"module.exports = {};\n")
                    library_interpreter.write_bytes(b"deterministic-bundled-node\n")
                    staged_detail = {
                        "library_entry": library_entry.relative_to(provider_payload).as_posix(),
                        "library_entry_sha256": hashlib.sha256(library_entry.read_bytes()).hexdigest(),
                        "library_interpreter": library_interpreter.relative_to(provider_payload).as_posix(),
                        "library_interpreter_sha256": hashlib.sha256(library_interpreter.read_bytes()).hexdigest(),
                    }
                staged_native = manager.StagedProvider(
                    spec,
                    provider_payload,
                    executable,
                    Path(sys.executable).resolve(strict=True),
                    {"detail": staged_detail},
                )
                native_environment = dict(os.environ)
                if spec.provider_id == "codegraph":
                    # Exercise the real environment owner, including version
                    # and smoke, rather than only its capability helper.
                    with mock.patch.dict(os.environ, {"NODE_DISABLE_COMPILE_CACHE": "0"}):
                        verification = manager._verify_provider(
                            staged_native,
                            fail_at="",
                            state_root=native_probe / spec.provider_id / "fixture",
                            publish_provisional=False,
                        )
                        check(os.environ["NODE_DISABLE_COMPILE_CACHE"] == "0", "CodeGraph verification changed its caller environment")
                    check([row["action"] for row in verification["verification"]] == ["version", "smoke", "fixture-index-query"], "CodeGraph environment probe did not cover version, smoke and index/query")
                    checks = verification["capability_fixture"]
                else:
                    checks = manager._verify_capability_fixture(
                        staged_native,
                        fixture_root=native_probe / spec.provider_id / "fixture",
                        environment=native_environment,
                        results=[],
                        prepared_fixture=False,
                    )
                check(checks["capabilities"], f"native fixture checks are empty: {spec.provider_id}")
        check(
            any("extract" in command and "--code-only" in command for command in native_commands["graphify"]),
            "Graphify native verification does not perform code-only extraction",
        )
        check(
            any(
                "build" in command
                and "--repo" in command
                and "--data-dir" in command
                and "--skip-flows" in command
                and "--skip-postprocess" in command
                for command in native_commands["code-review-graph"]
            ),
            "code-review-graph native verification does not build a graph",
        )
        check(
            any(
                len(command) == 6
                and command[0].endswith("bundled-node.exe")
                and Path(command[1]) == manager.CODEGRAPH_INDEX_BRIDGE
                and command[2].endswith("managed-library.js")
                and Path(command[3]).name == "workspace"
                for command in native_commands["codegraph"]
            ),
            "CodeGraph native verification does not use the single managed SDK index/query bridge",
        )
        check(
            any("validate" in command for command in native_commands["archify"])
            and any("deliver" in command for command in native_commands["archify"]),
            "Archify native verification does not perform validate and deliver",
        )
        cases += 1

        diagnostic_staged = manager.StagedProvider(
            specs[0],
            prepared / specs[0].provider_id,
            prepared / specs[0].provider_id / "bin" / "provider.py",
            Path(sys.executable).resolve(strict=True),
            {},
        )
        unbounded_failure = manager.CommandResult(
            17,
            "stdout-marker-" + ("O" * 20_000) + "-stdout-tail",
            "stderr-marker-" + ("E" * 20_000) + "-stderr-tail",
            True,
            False,
            True,
        )
        with mock.patch.object(manager, "_run_bounded", return_value=unbounded_failure):
            try:
                manager._run_verification_command(
                    diagnostic_staged,
                    action="bounded-diagnostic",
                    argv=[str(Path(sys.executable).resolve(strict=True)), "--version"],
                    cwd=root,
                    environment=dict(os.environ),
                    results=[],
                    prepared_fixture=False,
                )
            except manager.ProviderError as exc:
                diagnostic = str(exc)
            else:
                raise AssertionError("failed verification command did not raise ProviderError")
        check("exit_code=17" in diagnostic, "verification diagnostic omitted the exit code")
        check("truncated=True" in diagnostic, "verification diagnostic omitted truncation")
        check("background_processes_started=True" in diagnostic, "verification diagnostic omitted background observation")
        check("stderr-marker" in diagnostic and "stderr-tail" in diagnostic, "verification diagnostic lost bounded stderr")
        check("stdout-marker" in diagnostic and "stdout-tail" in diagnostic, "verification diagnostic lost bounded stdout")
        check(len(diagnostic.encode("utf-8")) < 2400, "verification failure diagnostic is unbounded")
        cases += 1
        retired = target / "wuyong-check-version"
        retired.mkdir(parents=True)
        (retired / ".aiskill-managed.json").write_text(
            json.dumps({"repository": "dodomouse/aiskill"}), encoding="utf-8"
        )

        dry_args = manager.build_parser().parse_args([
            "dry-run", "--target-root", str(target), "--install-skills", "--skip-legacy-providers", "--format", "json"
        ])
        before = set(root.rglob("*"))
        planned = manager.plan(dry_args)
        check(planned["status"] == "dry-run" and planned["writes"] == [], "dry-run contract failed")
        check(set(root.rglob("*")) == before, "dry-run wrote to disk")
        cases += 1

        # A locked-version-shaped directory is not owned merely because its
        # name matches the active lock.  Provider commit must stop before any
        # public Skill staging or replacement.
        unknown_target = root / "unknown-provider-target"
        unknown_prepared = root / "unknown-provider-prepared"
        unknown_prepared.mkdir()
        make_prepared(unknown_prepared)
        unknown_provider = (
            unknown_target
            / manager.MANAGED_DIRECTORY
            / "providers"
            / specs[0].physical_directory
        )
        unknown_provider.mkdir(parents=True)
        unknown_bytes = b"user-owned-provider-bytes\n"
        (unknown_provider / "sentinel.bin").write_bytes(unknown_bytes)
        unknown_skill = unknown_target / "wuyong-code-map" / "sentinel.bin"
        unknown_skill.parent.mkdir(parents=True)
        unknown_skill.write_bytes(b"user-owned-skill-bytes\n")
        collision = expect_failure(unknown_target, unknown_prepared, "")
        check("not bound" in collision, f"unknown locked Provider target failed for the wrong reason: {collision}")
        check((unknown_provider / "sentinel.bin").read_bytes() == unknown_bytes, "unknown locked Provider target was changed")
        check(unknown_skill.read_bytes() == b"user-owned-skill-bytes\n", "Skills started after Provider ownership failure")
        cases += 1

        unknown_archify_target = root / "unknown-archify-target"
        unknown_archify_prepared = root / "unknown-archify-prepared"
        unknown_archify_prepared.mkdir()
        make_prepared(unknown_archify_prepared)
        unknown_archify = unknown_archify_target / manager.MANAGED_DIRECTORY / "archify"
        unknown_archify.mkdir(parents=True)
        (unknown_archify / "sentinel.bin").write_bytes(b"unknown-legacy-archify\n")
        archify_skill_guard = unknown_archify_target / "wuyong-code-review" / "sentinel.bin"
        archify_skill_guard.parent.mkdir(parents=True)
        archify_skill_guard.write_bytes(b"skill-guard\n")
        collision = expect_failure(unknown_archify_target, unknown_archify_prepared, "")
        check("legacy Archify" in collision, f"unknown legacy Archify target failed for the wrong reason: {collision}")
        check((unknown_archify / "sentinel.bin").read_bytes() == b"unknown-legacy-archify\n", "unknown Archify target was changed")
        check(archify_skill_guard.read_bytes() == b"skill-guard\n", "Skills started after Archify ownership failure")
        cases += 1

        # Keep the lexical root so an explicit symlink/reparse install root
        # cannot be resolved away before preflight observes it.
        real_root = root / "real-install-root"
        real_root.mkdir()
        indirect_root = root / "indirect-install-root"
        try:
            os.symlink(real_root, indirect_root, target_is_directory=True)
        except OSError:
            indirect_root = None
        if indirect_root is not None:
            check(manager._resolve_target_root("codex", str(indirect_root)) == Path(os.path.abspath(indirect_root)), "target-root lexical identity was lost")
            try:
                manager._preflight_target(indirect_root)
            except manager.ProviderError as exc:
                check("link, junction or reparse point" in str(exc), "indirect target root failed for the wrong reason")
            else:
                raise AssertionError("indirect target root was accepted")
        cases += 1

        receipt = manager.install(install_args(target, prepared))
        check(receipt["status"] == "success", "fixture install did not succeed")
        check(receipt["skill_install_started_after_provider_commit"] is True, "Skill order receipt is false")
        canonical_skills = manager._parse_public_skills()
        check(
            len(receipt["providers"]) == len(specs)
            and len(receipt["skills"]) == len(canonical_skills)
            and "wuyong-code-review" in {row["name"] for row in canonical_skills},
            "install counts do not match canonical contracts",
        )
        check((target / ".wuyong-third-party" / "archify").is_dir(), "old Archify path is not compatible")
        check(not retired.exists(), "transaction did not migrate a confirmed retired visible Skill")
        check(receipt["global_side_effects"] == [], "successful fixture install reported global side effects")
        check(
            not any(
                path.name == "__pycache__"
                for path in (target / "wuyong-task-wizard").rglob("*")
            ),
            "installed Provider cross-check wrote Python bytecode into the Wizard Skill",
        )
        committed_receipt_path = target / manager.MANAGED_DIRECTORY / manager.INSTALL_RECEIPT
        committed_receipt = json.loads(committed_receipt_path.read_text(encoding="utf-8"))
        _cleanup_root, cleanup_intent_path, cleanup_result_path = manager._transaction_cleanup_paths(
            target / manager.MANAGED_DIRECTORY,
            receipt["installation_id"],
        )
        cleanup_warning_path = manager._transaction_cleanup_warning_path(
            target / manager.MANAGED_DIRECTORY,
            receipt["installation_id"],
        )
        check(
            committed_receipt["transaction_cleanup"]
            == {
                "status": "pending-after-commit",
                "durable_intent": str(cleanup_intent_path),
                "durable_result": str(cleanup_result_path),
                "durable_warning": str(cleanup_warning_path),
            },
            "immutable commit receipt does not bind its append-only cleanup records",
        )
        check(
            receipt["transaction_cleanup"]["status"] == "completed"
            and Path(receipt["transaction_cleanup"]["durable_intent"]) == cleanup_intent_path
            and Path(receipt["transaction_cleanup"]["durable_result"]) == cleanup_result_path
            and receipt["transaction_cleanup"]["durable_warning"] is None
            and json.loads(cleanup_result_path.read_text(encoding="utf-8"))["status"] == "complete",
            "successful transaction cleanup did not publish its durable result",
        )
        expected_fixture_actions = {
            "graphify": {"fixture-code-only-extraction"},
            "code-review-graph": {"fixture-graph-build-readonly"},
            "codegraph": {"fixture-index-query"},
            "archify": {"fixture-validate", "fixture-deliver"},
            "xerj": {"fixture-autoindex-cli-contract"},
            "moli": {"fixture-js-fetch"},
        }
        for provider_row in receipt["providers"]:
            provider_receipt = json.loads(Path(provider_row["install_receipt"]).read_text(encoding="utf-8"))
            observed_actions = {row["action"] for row in provider_receipt["verification"]}
            check(
                expected_fixture_actions[provider_row["id"]].issubset(observed_actions),
                f"installed Provider receipt omits its capability fixture: {provider_row['id']}",
            )
        cases += 1

        # same-lock and snapshot admission share strict final receipt identity.
        # A self-consistent but malformed receipt must neither become a no-op
        # nor be retained as a rollback generation.
        exact_runtime_path = target / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST
        exact_receipt_path = target / manager.MANAGED_DIRECTORY / manager.INSTALL_RECEIPT
        exact_receipt_bytes = exact_receipt_path.read_bytes()
        exact_receipt = json.loads(exact_receipt_bytes)
        duplicate_provider_receipt = copy.deepcopy(exact_receipt)
        duplicate_provider_receipt["providers"].append(copy.deepcopy(duplicate_provider_receipt["providers"][0]))
        exact_receipt_path.write_text(json.dumps(duplicate_provider_receipt) + "\n", encoding="utf-8")
        check(
            manager._same_lock_noop(
                target,
                catalog=catalog,
                lock=lock,
                compatibility=compatibility,
                specs=specs,
                skills=canonical_skills,
                scope="user",
                skip_legacy_providers=True,
            ) is None,
            "same-lock accepted a duplicate Provider receipt row",
        )
        try:
            manager._active_installation(target, canonical_skills)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError("snapshot admission accepted a duplicate Provider receipt row")
        bad_cross_receipt = copy.deepcopy(exact_receipt)
        bad_cross_receipt["cross_verification"] = {"status": "failed"}
        exact_receipt_path.write_text(json.dumps(bad_cross_receipt) + "\n", encoding="utf-8")
        try:
            manager._active_installation(target, canonical_skills)
        except manager.ProviderError as exc:
            check("cross verification" in str(exc), "snapshot bad cross status failed for the wrong reason")
        else:
            raise AssertionError("snapshot admission accepted a failed cross verification")
        exact_receipt_path.write_bytes(exact_receipt_bytes)
        check(exact_runtime_path.is_file(), "strict receipt tests changed the runtime manifest")
        cases += 1

        fixture_failure_target = root / "fixture-failure-target"
        fixture_failure_skill = fixture_failure_target / "wuyong-code-map" / "sentinel.bin"
        fixture_failure_skill.parent.mkdir(parents=True)
        fixture_failure_skill.write_bytes(b"skill-not-started\n")
        fixture_failure = expect_failure(
            fixture_failure_target,
            prepared,
            "verify-fixture:graphify",
        )
        check("capability fixture failure" in fixture_failure, "capability fixture failure had the wrong reason")
        check(fixture_failure_skill.read_bytes() == b"skill-not-started\n", "Skills changed after capability fixture failure")
        cases += 1

        runtime_path = target / ".wuyong-third-party" / manager.RUNTIME_MANIFEST
        installed_runtime_bytes = runtime_path.read_bytes()
        installed_runtime = json.loads(installed_runtime_bytes.decode("utf-8"))
        active_receipt_path = target / ".wuyong-third-party" / manager.INSTALL_RECEIPT
        active_receipt_bytes = active_receipt_path.read_bytes()
        active_receipt = json.loads(active_receipt_bytes.decode("utf-8"))
        user_owned_provider = target / "user-owned-provider"
        user_owned_provider.mkdir()
        (user_owned_provider / "sentinel.bin").write_bytes(b"do-not-move\n")
        installed_runtime["providers"][0]["runtime_root"] = str(user_owned_provider)
        active_receipt["providers"][0]["runtime_root"] = str(user_owned_provider)
        runtime_path.write_text(json.dumps(installed_runtime, indent=2) + "\n", encoding="utf-8")
        active_receipt_path.write_text(json.dumps(active_receipt, indent=2) + "\n", encoding="utf-8")
        try:
            manager._active_installation(target, manager._parse_public_skills())
        except manager.ProviderError as exc:
            check("canonical layout" in str(exc), "forged runtime root failed for the wrong reason")
        else:
            raise AssertionError("active installation accepted a user-owned Provider root")
        check((user_owned_provider / "sentinel.bin").read_bytes() == b"do-not-move\n", "forged Provider root was moved")
        runtime_path.write_bytes(installed_runtime_bytes)
        active_receipt_path.write_bytes(active_receipt_bytes)

        marker = target / "wuyong-code-map" / ".aiskill-managed.json"
        marker_bytes = marker.read_bytes()
        marker.unlink()
        try:
            manager._active_installation(target, manager._parse_public_skills())
        except manager.ProviderError as exc:
            check("managed marker" in str(exc), "unmarked copied Skill failed for the wrong reason")
        else:
            raise AssertionError("active installation accepted a copied Skill without its marker")
        marker.write_bytes(marker_bytes)
        cases += 1

        try:
            manager.historical_rollback(rollback_args(target))
        except manager.ProviderError as exc:
            check("snapshot is missing" in str(exc), "first-install rollback failed for the wrong reason")
        else:
            raise AssertionError("first installation unexpectedly had rollback history")
        check(
            not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists()
            and not list((target / manager.MANAGED_DIRECTORY).glob(".transaction-*")),
            "read-only rollback rejection claimed a canonical installation transaction",
        )
        cases += 1

        first_runtime = runtime_path.read_bytes()
        first_receipt_path = target / ".wuyong-third-party" / manager.INSTALL_RECEIPT
        first_receipt = first_receipt_path.read_bytes()
        first_runtime_payload = json.loads(first_runtime.decode("utf-8"))
        first_graphify_root = Path(next(row["runtime_root"] for row in first_runtime_payload["providers"] if row["id"] == "graphify"))
        first_provider_identity = manager._tree_identity(first_graphify_root)
        first_metadata_identity = manager._tree_identity(target / ".wuyong-third-party" / "metadata")
        restored_skill_path = target / "wuyong-code-map" / "SKILL.md"
        restored_skill_path.write_bytes(restored_skill_path.read_bytes() + b"\nprevious-install-marker\n")
        try:
            manager._active_installation(target, canonical_skills)
        except manager.ProviderError as exc:
            check("Skill payload identity" in str(exc), "unbound copied Skill change failed for the wrong reason")
        else:
            raise AssertionError("unbound copied Skill change was admitted for upgrade")
        cases += 1
        # Model an intact prior generation, whose own managed marker binds its
        # historical bytes. An unbound local edit above must remain rejected.
        prior_skill_marker = json.loads(marker.read_text(encoding="utf-8"))
        prior_skill_marker["source_identity"] = manager._skill_payload_identity(restored_skill_path.parent)
        marker.write_text(json.dumps(prior_skill_marker, sort_keys=True) + "\n", encoding="utf-8")
        first_skill = restored_skill_path.read_bytes()
        second = manager.install(install_args(target, prepared))
        check(second["status"] == "success", "repeated install is not idempotent")
        check(second.get("operation") != "same-lock-no-op", "prior-generation Skill was incorrectly treated as a same-Lock no-op")
        check(
            not any(
                path.name == "__pycache__"
                for path in (target / "wuyong-task-wizard").rglob("*")
            ),
            "repeated Provider cross-check wrote Python bytecode into the Wizard Skill",
        )
        check(not list((target / ".wuyong-third-party").glob(".transaction-*")), "successful install left transaction debris")
        cases += 1

        snapshot = target / ".wuyong-third-party" / manager.PREVIOUS_INSTALL
        snapshot_manifest_path = snapshot / manager.SNAPSHOT_MANIFEST
        check(snapshot_manifest_path.is_file(), "successful upgrade did not retain one previous generation")
        second_runtime = runtime_path.read_bytes()
        second_receipt = first_receipt_path.read_bytes()
        second_skill = restored_skill_path.read_bytes()

        snapshot_manifest = json.loads(snapshot_manifest_path.read_text(encoding="utf-8"))
        snapshot_manifest["active_installation_id"] = "identity-mismatch"
        snapshot_manifest_path.write_text(json.dumps(snapshot_manifest, indent=2) + "\n", encoding="utf-8")
        try:
            manager.historical_rollback(rollback_args(target))
        except manager.ProviderError as exc:
            check("does not bind" in str(exc), "snapshot identity mismatch failed for the wrong reason")
        else:
            raise AssertionError("rollback accepted a snapshot bound to another installation")
        check(runtime_path.read_bytes() == second_runtime and restored_skill_path.read_bytes() == second_skill, "identity mismatch changed the active combination")
        snapshot_manifest["active_installation_id"] = second["installation_id"]
        snapshot_manifest_path.write_text(json.dumps(snapshot_manifest, indent=2) + "\n", encoding="utf-8")
        cases += 1

        # A repeated read-only proof can still fail after begin and before
        # the retained staging record exists.  That boundary uses the same
        # transaction rollback and cannot strand the canonical owner.
        with mock.patch.object(
            manager.InstallTransaction,
            "restore_retained_generation",
            side_effect=OSError("injected retained entry revalidation failure"),
        ):
            try:
                manager.historical_rollback(rollback_args(target))
            except manager.ProviderError as exc:
                entry_failure = json.loads(str(exc))
            else:
                raise AssertionError("retained entry revalidation failure unexpectedly succeeded")
        check(entry_failure["status"] == "rolled-back", "retained entry failure did not use transaction rollback")
        check(runtime_path.read_bytes() == second_runtime, "retained entry failure changed Provider runtime")
        check(first_receipt_path.read_bytes() == second_receipt, "retained entry failure changed install receipt")
        check(restored_skill_path.read_bytes() == second_skill, "retained entry failure changed installed Skill bytes")
        check(
            not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists()
            and not list((target / manager.MANAGED_DIRECTORY).glob(".transaction-*")),
            "retained entry failure left canonical transaction state",
        )
        cases += 1

        # Any ordinary staging exception after begin must release the
        # canonical lock without touching the active combination.  A partial
        # private tree without a complete durable identity is retained as an
        # explicit diagnostic rather than guessed at during cleanup.
        original_capture_snapshot = manager._capture_installation_snapshot

        def fail_retained_snapshot_capture(*args: object, **kwargs: object) -> object:
            candidate = Path(args[1])
            if candidate.name == "retained-current-snapshot":
                raise OSError("injected retained snapshot staging failure")
            return original_capture_snapshot(*args, **kwargs)

        repository_lock_before_stage_failure = manager.LOCK_PATH.read_bytes()
        repository_compatibility_before_stage_failure = manager.COMPATIBILITY_PATH.read_bytes()
        with mock.patch.object(manager, "_capture_installation_snapshot", fail_retained_snapshot_capture):
            try:
                manager.historical_rollback(rollback_args(target))
            except manager.ProviderError as exc:
                stage_failure = json.loads(str(exc))
            else:
                raise AssertionError("retained snapshot staging failure unexpectedly succeeded")
        check(
            stage_failure["status"] == "precommit-aborted-current-unchanged"
            and stage_failure["private_staging_preserved"] is True,
            "retained snapshot staging failure did not use the precommit abort contract",
        )
        check(runtime_path.read_bytes() == second_runtime, "snapshot staging failure changed Provider runtime")
        check(first_receipt_path.read_bytes() == second_receipt, "snapshot staging failure changed install receipt")
        check(restored_skill_path.read_bytes() == second_skill, "snapshot staging failure changed installed Skill bytes")
        check(manager.LOCK_PATH.read_bytes() == repository_lock_before_stage_failure, "snapshot staging failure changed repository Lock")
        check(
            manager.COMPATIBILITY_PATH.read_bytes() == repository_compatibility_before_stage_failure,
            "snapshot staging failure changed Compatibility Matrix",
        )
        check(
            not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists(),
            "snapshot staging failure retained the canonical installation lock",
        )
        abandoned_retained_root = Path(stage_failure["transaction_root"])
        check(
            stage_failure["manual_cleanup_required"] is True
            and stage_failure["retained_transaction_limit"]
            == manager.MAX_RETAINED_RESTORE_ABANDONED
            and stage_failure["preserved_retained_transactions"] == 1
            and abandoned_retained_root.is_dir(),
            "retained staging diagnostic was not preserved with a bounded manual-cleanup contract",
        )
        abandoned_retained_identity = manager._tree_cleanup_identity(abandoned_retained_root)
        cases += 1

        # A process exit after the current generation was copied but before
        # that private output acquired a complete cleanup identity is
        # reconciled as another preserved precommit diagnostic.  The same
        # invocation can then start the requested rollback transaction.
        retained_pause_ready = root / "retained-restore-private-output-ready.json"
        retained_driver = root / "retained-restore-private-output-driver.py"
        retained_driver.write_text(
            "import json, sys\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, str(Path(sys.argv[1]).resolve()))\n"
            "import provider_manager as manager\n"
            "manager.LOCK_PATH = Path(sys.argv[3]).resolve()\n"
            "manager.COMPATIBILITY_PATH = Path(sys.argv[4]).resolve()\n"
            "manager.CONTRACT_TRANSACTION_ROOT = Path(sys.argv[5]).resolve()\n"
            "args = manager.build_parser().parse_args([\n"
            "    'rollback', '--target-root', sys.argv[2], '--format', 'json'\n"
            "])\n"
            "print(json.dumps(manager.historical_rollback(args), ensure_ascii=False))\n",
            encoding="utf-8",
        )
        retained_environment = dict(os.environ)
        retained_environment.update(
            {
                "WUYONG_PROVIDER_TEST_MODE": "1",
                "WUYONG_PROVIDER_TEST_PAUSE_AT": "retained-restore-private-output",
                "WUYONG_PROVIDER_TEST_PAUSE_FILE": str(retained_pause_ready),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUTF8": "1",
            }
        )
        retained_child = subprocess.Popen(
            [
                sys.executable,
                "-B",
                str(retained_driver),
                str(manager.ROOT / "scripts"),
                str(target),
                str(manager.LOCK_PATH),
                str(manager.COMPATIBILITY_PATH),
                str(manager.CONTRACT_TRANSACTION_ROOT),
            ],
            cwd=manager.ROOT,
            env=retained_environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        retained_stdout = ""
        retained_stderr = ""
        try:
            retained_deadline = time.monotonic() + 60
            while (
                time.monotonic() < retained_deadline
                and not retained_pause_ready.is_file()
                and retained_child.poll() is None
            ):
                time.sleep(0.1)
            if not retained_pause_ready.is_file() or retained_child.poll() is not None:
                if retained_child.poll() is None:
                    retained_child.kill()
                retained_stdout, retained_stderr = retained_child.communicate(timeout=30)
                raise AssertionError(
                    "retained restore child did not reach the private-output interruption point: "
                    f"exit={retained_child.returncode}; "
                    f"stdout={manager._bounded_verification_diagnostic(retained_stdout)!r}; "
                    f"stderr={manager._bounded_verification_diagnostic(retained_stderr)!r}"
                )
            retained_child.kill()
            retained_stdout, retained_stderr = retained_child.communicate(timeout=30)
        finally:
            if retained_child.poll() is None:
                retained_child.kill()
                retained_child.communicate(timeout=30)
        check(retained_child.returncode != 0, "retained restore interrupted child returned success")
        interrupted_owner = manager._load_json(
            target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK / manager.TRANSACTION_OWNER,
            "interrupted retained restore owner",
        )
        interrupted_retained_root = Path(str(interrupted_owner["transaction_root"]))
        check(
            (interrupted_retained_root / "retained-current-snapshot").is_dir(),
            "retained restore interruption did not leave the intended private output",
        )
        check(runtime_path.read_bytes() == second_runtime, "retained restore process exit changed Provider runtime")
        check(first_receipt_path.read_bytes() == second_receipt, "retained restore process exit changed install receipt")
        check(restored_skill_path.read_bytes() == second_skill, "retained restore process exit changed installed Skill bytes")

        try:
            manager.historical_rollback(rollback_args(target, "rollback:mid-commit"))
        except manager.ProviderError as exc:
            check("current-restored" in str(exc), "mid-rollback failure did not restore the current combination")
        else:
            raise AssertionError("injected mid-rollback failure unexpectedly succeeded")
        check(runtime_path.read_bytes() == second_runtime, "mid-rollback failure changed Provider runtime")
        check(first_receipt_path.read_bytes() == second_receipt, "mid-rollback failure changed install receipt")
        check(restored_skill_path.read_bytes() == second_skill, "mid-rollback failure changed installed Skill bytes")
        retained_diagnostic_roots = set(
            manager._retained_restore_abandoned_directories(target / manager.MANAGED_DIRECTORY)
        )
        check(
            retained_diagnostic_roots == {abandoned_retained_root, interrupted_retained_root},
            "interrupted retained restore was not reconciled as a second bounded diagnostic",
        )
        interrupted_retained_identity = manager._tree_cleanup_identity(interrupted_retained_root)
        cases += 1

        rollback_receipt = manager.historical_rollback(rollback_args(target))
        check(rollback_receipt["status"] == "success", "historical rollback did not succeed")
        check(runtime_path.read_bytes() == first_runtime, "historical rollback did not restore Provider runtime bytes")
        check(first_receipt_path.read_bytes() == first_receipt, "historical rollback did not restore install receipt bytes")
        check(restored_skill_path.read_bytes() == first_skill, "historical rollback did not restore Skill bytes")
        check(manager._tree_identity(first_graphify_root) == first_provider_identity, "historical rollback did not restore Provider bytes")
        check(manager._tree_identity(target / ".wuyong-third-party" / "metadata") == first_metadata_identity, "historical rollback did not restore identity metadata bytes")
        check((target / ".wuyong-third-party" / manager.ROLLBACK_RECEIPT).is_file(), "rollback receipt was not written")
        check(
            abandoned_retained_root.is_dir()
            and manager._tree_cleanup_identity(abandoned_retained_root) == abandoned_retained_identity,
            "a later rollback modified or removed an abandoned private diagnostic",
        )
        check(
            interrupted_retained_root.is_dir()
            and manager._tree_cleanup_identity(interrupted_retained_root) == interrupted_retained_identity,
            "a later rollback modified or removed the interrupted private diagnostic",
        )
        cases += 1

        try:
            manager.historical_rollback(rollback_args(target, "rollback:corrupt-restore-stage"))
        except manager.ProviderError as exc:
            check(
                "precommit-aborted-current-unchanged" in str(exc),
                "precommit retained-stage failure did not report the current combination unchanged",
            )
        else:
            raise AssertionError("injected retained-stage precommit failure unexpectedly succeeded")
        check(runtime_path.read_bytes() == first_runtime, "corrupt restore-stage changed Provider runtime")
        check(first_receipt_path.read_bytes() == first_receipt, "corrupt restore-stage changed install receipt")
        check(restored_skill_path.read_bytes() == first_skill, "corrupt restore-stage changed installed Skill bytes")
        retained_roots_after_corrupt_stage = set(
            manager._retained_restore_abandoned_directories(target / manager.MANAGED_DIRECTORY)
        )
        check(
            not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists()
            and retained_roots_after_corrupt_stage == retained_diagnostic_roots
            and set((target / manager.MANAGED_DIRECTORY).glob(".transaction-*")) == retained_diagnostic_roots,
            "precommit retained-stage failure changed the exact retained diagnostic set",
        )
        check(
            manager._tree_cleanup_identity(abandoned_retained_root) == abandoned_retained_identity
            and manager._tree_cleanup_identity(interrupted_retained_root) == interrupted_retained_identity,
            "precommit retained-stage failure changed a prior retained diagnostic",
        )
        cases += 1

        stable_runtime = runtime_path.read_bytes()
        stable_skill = (target / "wuyong-task-wizard" / "SKILL.md").read_bytes()
        foreign_failure = target / ".wuyong-third-party" / "provider-install-failure-foreign.json"
        foreign_failure.write_bytes(b"foreign-receipt-bytes\n")
        foreign_failure_directory = target / ".wuyong-third-party" / "provider-install-failure-foreign-directory.json"
        foreign_failure_directory.mkdir()
        failure_diagnostics = {
            path: manager._tree_cleanup_identity(path)
            for path in manager._retained_restore_abandoned_directories(
                target / manager.MANAGED_DIRECTORY
            )
        }
        for fail_at in (
            "stage:graphify",
            *[f"verify:{provider_id}" for provider_id in manager.PROVIDER_IDS],
            "skill:wuyong-code-map",
            "cross",
        ):
            if fail_at == "cross":
                retired.mkdir()
                (retired / ".aiskill-managed.json").write_text(
                    json.dumps({"repository": "dodomouse/aiskill"}), encoding="utf-8"
                )
            message = expect_failure(target, prepared, fail_at)
            failure_payload = json.loads(message)
            check(
                failure_payload.get("status") == "rolled-back"
                and failure_payload.get("rollback_problems") == [],
                f"failure was not completely rolled back: {fail_at}: {message}",
            )
            check(
                not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists(),
                f"failure retained the canonical install lock: {fail_at}",
            )
            check(
                {
                    path: manager._tree_cleanup_identity(path)
                    for path in manager._retained_restore_abandoned_directories(
                        target / manager.MANAGED_DIRECTORY
                    )
                }
                == failure_diagnostics,
                f"failure changed an existing retained diagnostic: {fail_at}",
            )
            check(runtime_path.read_bytes() == stable_runtime, f"Provider state changed after {fail_at}")
            check((target / "wuyong-task-wizard" / "SKILL.md").read_bytes() == stable_skill, f"Skill state changed after {fail_at}")
            if fail_at == "cross":
                check(retired.is_dir(), "cross-verification rollback did not restore migrated visible Skill")
        check(foreign_failure.read_bytes() == b"foreign-receipt-bytes\n", "unknown failure receipt was deleted")
        check(foreign_failure_directory.is_dir(), "unknown failure receipt directory was deleted")
        cases += 1

        # The transaction path keeps the staged provisional receipt immutable;
        # verification output is limited to the pre-registered private sink.
        immutable_target = root / "verification-provisional-immutable-target"
        _cache_node, _cache_manifest = manager._preflight(
            specs,
            lock=lock,
            prepared_root=prepared,
            offline_cache=None,
        )
        immutable_transaction = manager.InstallTransaction(
            immutable_target,
            catalog,
            lock,
            compatibility,
            specs,
            [],
            install_mode="copy",
        )
        immutable_transaction._legacy_selected_provider_ids = []
        immutable_transaction._legacy_selection_is_default = False
        immutable_transaction.begin()
        immutable_transaction.capture_previous_installation()
        immutable_transaction.stage_providers(prepared, None, _cache_node)
        immutable_before = {
            staged.spec.provider_id: (
                staged.payload_root.parent / "provisional-receipt.json"
            ).read_bytes()
            for staged in immutable_transaction.staged
        }
        immutable_transaction.verify_providers()
        immutable_after = {
            staged.spec.provider_id: (
                staged.payload_root.parent / "provisional-receipt.json"
            ).read_bytes()
            for staged in immutable_transaction.staged
        }
        immutable_cleanup = immutable_transaction.rollback(
            manager.ProviderError("selftest verification cleanup")
        )
        check(
            immutable_before == immutable_after,
            "transaction verification changed a staged provisional receipt",
        )
        check(
            immutable_cleanup.get("status") == "rolled-back"
            and immutable_cleanup.get("rollback_problems") == []
            and not (
                immutable_target
                / manager.MANAGED_DIRECTORY
                / manager.INSTALL_LOCK
            ).exists()
            and not list(
                (immutable_target / manager.MANAGED_DIRECTORY).glob(".transaction-*")
            ),
            "immutable provisional verification did not cleanly roll back",
        )
        cases += 1

        # A Manager exit after bounded Provider output but before its claim is
        # recorded preserves one exact diagnostic, releases the canonical
        # lock, and lets the same invocation root start a new transaction.
        verification_interrupt_target = root / "verification-interrupt-target"
        verification_interrupt_ready = root / "verification-interrupt-ready.json"
        verification_interrupt_environment = dict(os.environ)
        verification_interrupt_environment.update(
            {
                "WUYONG_PROVIDER_TEST_MODE": "1",
                "WUYONG_PROVIDER_TEST_PAUSE_AT": "provider-verification-output:graphify",
                "WUYONG_PROVIDER_TEST_PAUSE_FILE": str(verification_interrupt_ready),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUTF8": "1",
            }
        )
        verification_interrupt_process = subprocess.Popen(
            [
                *provider_transaction_cli(),
                "install",
                "--target-root",
                str(verification_interrupt_target),
                "--prepared-provider-root",
                str(prepared),
                "--install-skills",
                "--install-mode",
                "copy",
                "--skip-legacy-providers",
                "--format",
                "json",
            ],
            cwd=manager.ROOT,
            env=verification_interrupt_environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        try:
            deadline = time.monotonic() + 30
            while (
                time.monotonic() < deadline
                and not verification_interrupt_ready.is_file()
                and verification_interrupt_process.poll() is None
            ):
                time.sleep(0.05)
            if (
                not verification_interrupt_ready.is_file()
                or verification_interrupt_process.poll() is not None
            ):
                stdout, stderr = verification_interrupt_process.communicate(timeout=2)
                raise AssertionError(
                    "verification interruption child did not reach its pause: "
                    f"rc={verification_interrupt_process.returncode}; "
                    f"stdout={stdout[-2048:]!r}; stderr={stderr[-2048:]!r}"
                )
            verification_interrupt_process.kill()
            verification_interrupt_process.communicate(timeout=10)
        finally:
            if verification_interrupt_process.poll() is None:
                verification_interrupt_process.kill()
                verification_interrupt_process.communicate(timeout=10)
        interrupted_failure = json.loads(
            expect_failure(
                verification_interrupt_target,
                prepared,
                "stage:graphify",
            )
        )
        verification_diagnostics = manager._abandoned_provider_verification_directories(
            verification_interrupt_target / manager.MANAGED_DIRECTORY
        )
        check(
            interrupted_failure.get("status") == "rolled-back"
            and interrupted_failure.get("rollback_problems") == []
            and len(verification_diagnostics) == 1
            and set(
                (
                    verification_interrupt_target
                    / manager.MANAGED_DIRECTORY
                ).glob(".transaction-*")
            )
            == set(verification_diagnostics)
            and not (
                verification_interrupt_target
                / manager.MANAGED_DIRECTORY
                / manager.INSTALL_LOCK
            ).exists(),
            "interrupted Provider verification did not preserve one reusable diagnostic",
        )
        diagnostic_root = verification_diagnostics[0]
        diagnostic_marker = manager._load_json(
            diagnostic_root / manager.TRANSACTION_MARKER,
            "interrupted Provider verification diagnostic",
        )
        local_failure_receipt = diagnostic_root / "failure-receipt.json"
        managed_failure_receipt = (
            verification_interrupt_target
            / manager.MANAGED_DIRECTORY
            / f"provider-install-failure-{diagnostic_marker['transaction_id']}.json"
        )
        resolver_spec = importlib.util.spec_from_file_location(
            "_provider_manager_selftest_resolver",
            manager.ROOT
            / "wuyong-task-wizard"
            / "internal-runtime"
            / "provider-hub"
            / "provider_resolver.py",
        )
        check(
            resolver_spec is not None and resolver_spec.loader is not None,
            "Provider resolver could not be loaded for abandoned diagnostic validation",
        )
        resolver = importlib.util.module_from_spec(resolver_spec)
        resolver_spec.loader.exec_module(resolver)
        failure_receipt_bytes = local_failure_receipt.read_bytes()
        check(
            failure_receipt_bytes == managed_failure_receipt.read_bytes()
            and isinstance(diagnostic_marker.get("failure_receipt_identity"), dict)
            and isinstance(diagnostic_marker.get("managed_failure_receipt_identity"), dict)
            and resolver._canonical_abandoned_verification(
                diagnostic_root,
                verification_interrupt_target / manager.MANAGED_DIRECTORY,
            )
            is not None,
            "interrupted Provider verification did not publish an identity-bound failure receipt pair",
        )
        managed_failure_receipt.write_bytes(b"changed failure receipt\n")
        check(
            resolver._canonical_abandoned_verification(
                diagnostic_root,
                verification_interrupt_target / manager.MANAGED_DIRECTORY,
            )
            is None
            and manager._abandoned_provider_verification_directories(
                verification_interrupt_target / manager.MANAGED_DIRECTORY
            )
            == [],
            "changed abandoned failure receipt remained eligible for compatibility resolution",
        )
        managed_failure_receipt.write_bytes(failure_receipt_bytes)
        check(
            resolver._canonical_abandoned_verification(
                diagnostic_root,
                verification_interrupt_target / manager.MANAGED_DIRECTORY,
            )
            is not None,
            "restored exact abandoned failure receipt did not recover its fixed identity",
        )

        bounded_abandon_target = root / "verification-bounded-abandon-target"

        def write_bounded_unclassified_output(
            staged: object,
            **_kwargs: object,
        ) -> object:
            (staged.payload_root.parent / "verification-state" / "bounded.txt").write_text(
                "bounded",
                encoding="utf-8",
            )
            raise manager.ProviderError("bounded unclassified verification failure")

        with mock.patch.object(
            manager,
            "_verify_provider",
            side_effect=write_bounded_unclassified_output,
        ):
            bounded_abandon_payload = json.loads(
                expect_failure(bounded_abandon_target, prepared, "")
            )
        bounded_abandon_managed = bounded_abandon_target / manager.MANAGED_DIRECTORY
        bounded_abandon_diagnostics = (
            manager._abandoned_provider_verification_directories(
                bounded_abandon_managed
            )
        )
        check(
            bounded_abandon_payload.get("status")
            == "abandoned-provider-verification"
            and len(bounded_abandon_diagnostics) == 1
            and resolver._canonical_abandoned_verification(
                bounded_abandon_diagnostics[0],
                bounded_abandon_managed,
            )
            is not None
            and not (bounded_abandon_managed / manager.INSTALL_LOCK).exists(),
            "bounded unclassified verification output lacked a resolvable failure receipt pair",
        )

        for diagnostic_number in (2, 3):
            next_ready = root / f"verification-interrupt-ready-{diagnostic_number}.json"
            next_environment = dict(verification_interrupt_environment)
            next_environment["WUYONG_PROVIDER_TEST_PAUSE_FILE"] = str(next_ready)
            next_process = subprocess.Popen(
                [
                    *provider_transaction_cli(),
                    "install",
                    "--target-root",
                    str(verification_interrupt_target),
                    "--prepared-provider-root",
                    str(prepared),
                    "--install-skills",
                    "--install-mode",
                    "copy",
                    "--skip-legacy-providers",
                    "--format",
                    "json",
                ],
                cwd=manager.ROOT,
                env=next_environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and not next_ready.is_file() and next_process.poll() is None:
                    time.sleep(0.05)
                check(
                    next_ready.is_file() and next_process.poll() is None,
                    f"verification diagnostic {diagnostic_number} did not reach its pause",
                )
                next_process.kill()
                next_process.communicate(timeout=10)
            finally:
                if next_process.poll() is None:
                    next_process.kill()
                    next_process.communicate(timeout=10)
            retry_message = expect_failure(
                verification_interrupt_target,
                prepared,
                "stage:graphify",
            )
            if diagnostic_number < manager.MAX_ABANDONED_PROVIDER_VERIFICATIONS:
                check(
                    json.loads(retry_message).get("status") == "rolled-back",
                    "verification diagnostic retry did not use a new rollback transaction",
                )
            else:
                check(
                    "diagnostic capacity is exhausted" in retry_message,
                    "third verification diagnostic did not stop before a new lock claim",
                )
            check(
                len(
                    manager._abandoned_provider_verification_directories(
                        verification_interrupt_target / manager.MANAGED_DIRECTORY
                    )
                )
                == diagnostic_number,
                "verification diagnostic count changed unexpectedly",
            )
        capacity_managed = verification_interrupt_target / manager.MANAGED_DIRECTORY
        capacity_transactions = {
            path: manager._tree_cleanup_identity(path)
            for path in capacity_managed.glob(".transaction-*")
        }
        capacity_message = expect_failure(
            verification_interrupt_target,
            prepared,
            "stage:graphify",
        )
        check(
            "diagnostic capacity is exhausted" in capacity_message
            and not (capacity_managed / manager.INSTALL_LOCK).exists()
            and {
                path: manager._tree_cleanup_identity(path)
                for path in capacity_managed.glob(".transaction-*")
            }
            == capacity_transactions,
            "diagnostic capacity check claimed a lock or changed a retained transaction",
        )
        cases += 1

        # Command failures are eligible for exact rollback only after the
        # contained process and its output pipes are durably known closed.
        verification_failure_programs = {
            "nonzero": (
                "import json,os,pathlib,sys\n"
                "pathlib.Path(os.environ['HOME'],'bounded.txt').write_text('bounded')\n"
                "print(json.dumps({'provider':'graphify','action':'version','status':'failed'}))\n"
                "raise SystemExit(7)\n"
            ),
            "malformed": "print('not-json')\n",
            "background": (
                "import json,subprocess,sys\n"
                "subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'],"
                "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
                "print(json.dumps({'provider':'graphify','action':'version','status':'ok'}))\n"
            ),
            "timeout": (
                "import os,pathlib,time\n"
                "pathlib.Path(os.environ['HOME'],'bounded.txt').write_text('bounded')\n"
                "time.sleep(30)\n"
            ),
        }
        for failure_kind, program in verification_failure_programs.items():
            failure_prepared = root / f"verification-{failure_kind}-prepared"
            shutil.copytree(prepared, failure_prepared)
            (failure_prepared / "graphify" / "bin" / "provider.py").write_text(
                program,
                encoding="utf-8",
            )
            failure_target = root / f"verification-{failure_kind}-target"
            timeout_context = (
                mock.patch.object(manager, "DEFAULT_TIMEOUT_SECONDS", 1)
                if failure_kind == "timeout"
                else contextlib.nullcontext()
            )
            with timeout_context:
                failure_payload = json.loads(
                    expect_failure(failure_target, failure_prepared, "")
                )
            check(
                failure_payload.get("status") == "rolled-back"
                and failure_payload.get("rollback_problems") == []
                and not (
                    failure_target
                    / manager.MANAGED_DIRECTORY
                    / manager.INSTALL_LOCK
                ).exists()
                and not list(
                    (failure_target / manager.MANAGED_DIRECTORY).glob(".transaction-*")
                ),
                f"bounded verification {failure_kind} failure was not exactly rolled back",
            )
        cases += 1

        # Output outside the registered bounds is never learned as cleanup
        # ownership.  The private transaction remains for diagnosis, while
        # the canonical lock is released and no visible target is published.
        unsafe_output_target = root / "verification-unsafe-output-target"

        def write_unsafe_verification_output(staged: object, **_kwargs: object) -> object:
            output_root = staged.payload_root.parent / "verification-state"
            for index in range(manager.MAX_VERIFICATION_ENTRIES + 1):
                (output_root / f"unexpected-{index:04}.txt").write_text("x", encoding="utf-8")
            raise manager.ProviderError("injected unsafe verification output")

        with mock.patch.object(
            manager,
            "_verify_provider",
            side_effect=write_unsafe_verification_output,
        ):
            unsafe_payload = json.loads(
                expect_failure(unsafe_output_target, prepared, "")
            )
        unsafe_managed = unsafe_output_target / manager.MANAGED_DIRECTORY
        check(
            unsafe_payload.get("status") == "rollback-incomplete"
            and not (unsafe_managed / manager.INSTALL_LOCK).exists()
            and len(list(unsafe_managed.glob(".transaction-*"))) == 1
            and not (unsafe_managed / manager.RUNTIME_MANIFEST).exists()
            and not (unsafe_managed / manager.INSTALL_RECEIPT).exists(),
            "unsafe verification output was deleted or reported as a completed rollback",
        )
        cases += 1

        receipt_failure_target = root / "failure-receipt-write-target"
        receipt_failure_prepared = root / "failure-receipt-write-prepared"
        receipt_failure_prepared.mkdir()
        make_prepared(receipt_failure_prepared)
        original_receipt_write = manager._write_json_atomic_new

        def reject_durable_failure_receipt(path: Path, *args: object, **kwargs: object) -> object:
            if path.name.startswith("provider-install-failure-") and path.parent.name == manager.MANAGED_DIRECTORY:
                raise OSError("injected durable receipt write failure")
            return original_receipt_write(path, *args, **kwargs)

        with mock.patch.object(manager, "_write_json_atomic_new", reject_durable_failure_receipt):
            message = expect_failure(receipt_failure_target, receipt_failure_prepared, "stage:graphify")
        check("rollback-incomplete" in message, "durable receipt write failure still claimed rolled-back")
        check("graphify" in message and "injected durable receipt write failure" in message, "receipt write failure lost the original or secondary error")
        cases += 1

        # Immutable rollback receipts retain the same restoration result; the
        # existing append-only cleanup warning records every later failure.
        for failure_kind in ("retention", "local-receipt", "lock-release", "diagnostic"):
            failure_transaction = manager.InstallTransaction(
                root / f"double-failure-{failure_kind}", {}, {}, {}, [], [],
            )
            failure_transaction.begin()
            immutable_payloads: dict[str, bytes] = {}
            original_atomic_failure_write = manager._write_json_atomic_new

            def failing_receipt_write(path: Path, payload: dict[str, object]) -> object:
                if failure_kind == "local-receipt" and path.name == "failure-receipt.json":
                    raise OSError("injected local failure receipt publication failure")
                if failure_kind == "diagnostic" and path.name.endswith(".warning.json"):
                    raise OSError("injected cleanup diagnostic publication failure")
                identity = original_atomic_failure_write(path, payload)
                if path.name == "failure-receipt.json" or path.name.startswith("provider-install-failure-"):
                    immutable_payloads[str(path)] = path.read_bytes()
                return identity

            problem_context = (
                mock.patch.object(manager, "_retain_owned_failure_receipts", side_effect=OSError("injected receipt retention failure"))
                if failure_kind in {"retention", "diagnostic"}
                else mock.patch.object(manager, "_release_install_lock_exact", side_effect=OSError("injected rollback lock release failure"))
                if failure_kind == "lock-release"
                else contextlib.nullcontext()
            )
            with mock.patch.object(manager, "_write_json_atomic_new", side_effect=failing_receipt_write), problem_context:
                failed_receipt = failure_transaction.rollback(manager.ProviderError("original graphify stage failure"))
            check(failed_receipt["status"] == "rollback-incomplete", f"double failure claimed complete rollback: {failure_kind}")
            check(failed_receipt["error"] == "original graphify stage failure" and failed_receipt["rollback_problems"], f"double failure lost an error: {failure_kind}")
            check((failure_transaction.managed_root / manager.INSTALL_LOCK).is_dir(), f"double failure released an unresolved lock: {failure_kind}")
            for raw_path, original_bytes in immutable_payloads.items():
                check(Path(raw_path).read_bytes() == original_bytes, "double failure rewrote an immutable receipt")
            check(len(set(immutable_payloads.values())) == 1, "the same rollback published conflicting immutable receipts")
            warning_path = manager._transaction_cleanup_warning_path(failure_transaction.managed_root, failure_transaction.transaction_id)
            if failure_kind == "diagnostic":
                check(not warning_path.exists() and "diagnostic publication failure" in json.dumps(failed_receipt), "failed diagnostic publication was hidden")
            else:
                diagnostic = json.loads(warning_path.read_text(encoding="utf-8"))
                check(diagnostic["transaction_id"] == failed_receipt["installation_id"] and diagnostic["status"] == "deferred", "rollback diagnostic identity or status drifted")
                check("original graphify stage failure" in json.dumps(diagnostic) and any("injected" in value for value in diagnostic["warnings"]), "durable rollback diagnostic lost an error")
        cases += 1

        try:
            try:
                raise manager.ProviderError("original graphify verification failure")
            except manager.ProviderError:
                raise OSError("secondary receipt publication failure")
        except OSError as secondary_failure:
            diagnostic = manager._bounded_failure_diagnostic(secondary_failure)
        check("original graphify verification failure" in diagnostic and "secondary receipt publication failure" in diagnostic, "nested failure diagnostic replaced the original Provider error")
        check(len(manager._bounded_failure_diagnostic(OSError("x" * 100000)).encode("utf-8")) <= 4096, "nested failure diagnostic is unbounded")
        cases += 1

        # Windows scanners can retain a bounded handle briefly after Skill
        # staging.  Atomic claim retries PermissionError without changing the
        # source/target or falling back to a non-atomic copy.
        retry_source = root / "atomic-retry-source"
        retry_target = root / "atomic-retry-target"
        retry_source.write_text("new", encoding="utf-8")
        replace_calls = 0
        original_replace_for_retry = manager.os.replace

        def transient_replace(source: object, destination: object) -> None:
            nonlocal replace_calls
            replace_calls += 1
            if replace_calls == 1:
                raise PermissionError("injected scanner handle lag")
            original_replace_for_retry(source, destination)

        with (
            mock.patch.object(manager.os, "name", "nt"),
            mock.patch.object(manager.os, "replace", side_effect=transient_replace),
            mock.patch.object(manager.time, "sleep") as retry_sleep,
        ):
            manager._atomic_replace(retry_source, retry_target)
        check(replace_calls == 2, "atomic Skill claim did not retry exactly once")
        check(retry_sleep.call_args_list == [mock.call(0.25)], "atomic Skill claim retry delay drifted")
        check(retry_target.read_text(encoding="utf-8") == "new", "atomic Skill claim retry lost the staged payload")
        cases += 1

        # A successful foreground leader can still leave a child alive.  The
        # canonical containment owner must observe and close that full tree
        # before _run_bounded returns.
        descendant_script = root / "spawn-background-descendant.py"
        descendant_script.write_text(
            "import subprocess,sys\n"
            "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],"
            "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
            "print(child.pid, flush=True)\n",
            encoding="utf-8",
        )
        descendant_result = manager._run_bounded(
            [Path(sys.executable).resolve(strict=True), descendant_script], cwd=root, timeout=10
        )
        check(descendant_result.returncode == 0 and not descendant_result.timed_out, "background fixture leader did not exit successfully")
        check(descendant_result.background_processes_started, "background descendant was not observed")
        check(descendant_result.stdout.strip().isdigit(), "background fixture did not report its child pid")
        cases += 1

        # A failure after several Skill targets have been replaced must roll
        # back only targets touched by this transaction.  Later existing
        # Skills are not new payload and must never be moved into failed-new.
        stable_skills = {
            row["name"]: (target / row["name"] / "SKILL.md").read_bytes()
            for row in manager._parse_public_skills()
        }
        fail_skill = list(stable_skills)[len(stable_skills) // 2]
        original_skill_claim = manager._provider_cache.claim_path_no_replace
        mid_skill_failures: list[str] = []

        def fail_mid_skill_commit(source: object, destination: object, *, expected_source_identity: tuple[int, int] | None = None) -> None:
            source_path = Path(source)
            destination_path = Path(destination)
            if (
                "skill-stage" in source_path.parts
                and source_path.name == fail_skill
                and destination_path == target / fail_skill
            ):
                mid_skill_failures.append(str(destination_path))
                raise OSError("injected mid-Skill commit failure")
            original_skill_claim(source, destination, expected_source_identity=expected_source_identity)

        with mock.patch.object(manager._provider_cache, "claim_path_no_replace", side_effect=fail_mid_skill_commit):
            message = expect_failure(target, prepared, "force-transaction")
        check(mid_skill_failures == [str(target / fail_skill)] and "injected mid-Skill commit failure" in message, f"mid-Skill fault did not reach its exact claim boundary: observed={mid_skill_failures}; {message}")
        check("rolled-back" in message, "mid-Skill commit failure was not rolled back")
        check(runtime_path.read_bytes() == stable_runtime, "Provider state changed after mid-Skill commit failure")
        for name, expected in stable_skills.items():
            skill_path = target / name / "SKILL.md"
            check(skill_path.is_file(), f"untouched Skill was removed during rollback: {name}")
            check(skill_path.read_bytes() == expected, f"Skill state changed after mid-Skill commit failure: {name}")
        cases += 1

        lock_directory = target / ".wuyong-third-party" / manager.INSTALL_LOCK
        lock_directory.mkdir()
        message = expect_failure(target, prepared, "")
        check("transaction" in message.lower(), "concurrent transaction was not rejected")
        lock_directory.rmdir()
        cases += 1

        report_args = manager.build_parser().parse_args([
            "check", "--target-root", str(target), "--install-skills", "--skip-legacy-providers"
        ])
        report = manager.check(report_args, doctor=False)
        check(report["status"] == "pass", f"installed runtime check failed: {report}")
        background_result = manager.CommandResult(0, "{}\n", "", False, False, True)
        with mock.patch.object(manager, "_run_bounded", return_value=background_result):
            background_report = manager.check(report_args, doctor=True)
        check(background_report["status"] == "partial", "doctor accepted a cleaned background descendant")
        check(background_report.get("doctor", {}).get("background_processes_started") is True, "doctor omitted its background-process observation")

        cross_transaction = manager.InstallTransaction(
            target,
            catalog,
            lock,
            compatibility,
            specs,
            manager._parse_public_skills(),
            install_mode="copy",
            fail_at="",
        )
        with mock.patch.object(manager, "_run_bounded", return_value=background_result):
            try:
                cross_transaction.cross_verify()
            except manager.ProviderError as exc:
                check("cross-check failed" in str(exc), "cross verification background failure had the wrong reason")
            else:
                raise AssertionError("cross verification accepted a cleaned background descendant")
        malformed_success = manager.CommandResult(0, "{}\n", "", False, False, False)
        with mock.patch.object(manager, "_run_bounded", return_value=malformed_success):
            try:
                cross_transaction.cross_verify()
            except manager.ProviderError as exc:
                check(
                    "result identity is inconsistent" in str(exc),
                    "exit-zero malformed Provider CLI result failed for the wrong reason",
                )
            else:
                raise AssertionError("cross verification accepted exit-zero malformed Provider CLI JSON")
        cross_runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        # This is a cross-check of the installed transaction, not a new
        # install attempt with the constructor's unrelated random identity.
        cross_transaction.transaction_id = cross_runtime["installation_id"]
        cross_runtime_by_id = {row["id"]: row for row in cross_runtime["providers"]}
        list_success = manager.CommandResult(
            0,
            json.dumps(
                {
                    "status": "pass",
                    "installation_id": cross_runtime["installation_id"],
                    "providers": [
                        {
                            "id": row["id"],
                            "version": row["active_version"],
                            "source_revision": row["provider_source_revision"],
                            "health_status": "healthy",
                        }
                        for row in [cross_runtime_by_id[provider_id] for provider_id in manager.PROVIDER_IDS]
                    ],
                }
            ),
            "",
            False,
            False,
            False,
        )
        doctor_success = manager.CommandResult(
            0,
            json.dumps({"status": "pass", "checks": [
                {"provider_id": provider_id, "status": "pass", "resolution": "managed", "health": {"status": "healthy"}}
                for provider_id in manager.PROVIDER_IDS
            ]}), "", False, False, False,
        )
        resolve_success = [
            manager.CommandResult(
                0,
                json.dumps({"status": "pass", "provider": {
                    "id": provider_id, "resolution": "managed",
                    **{name: cross_runtime_by_id[provider_id][name] for name in ("runtime_root", "executable", "install_receipt")},
                }}), "", False, False, False,
            )
            for provider_id in manager.PROVIDER_IDS
        ]
        with mock.patch.object(manager, "_run_bounded", side_effect=[list_success, doctor_success, *resolve_success]) as cross_commands:
            valid_cross = cross_transaction.cross_verify()
        check(valid_cross["status"] == "pass" and cross_commands.call_count == 2 + len(manager.PROVIDER_IDS), "valid installed list/doctor/resolve sequence did not complete")
        check([row["command"] for row in valid_cross["provider_cli_checks"]] == ["list", "doctor", *[f"resolve {provider_id}" for provider_id in manager.PROVIDER_IDS]], "cross-check protocol sequence lost a required Provider")
        doctor_failure = manager.CommandResult(
            1,
            json.dumps(
                {
                    "status": "failed",
                    "checks": [
                        {
                            "provider_id": "graphify",
                            "status": "failed",
                            "detail": "targeted doctor identity mismatch",
                            "receipt": {
                                "status": "invalid-output",
                                "exit_code": 0,
                                "timed_out": False,
                                "truncated": False,
                                "warnings": ["provider project index exceeds max_output_bytes"],
                                "stdout": "non-diagnostic-output-marker",
                            },
                        },
                        *[
                            {"provider_id": provider_id, "status": "pass"}
                            for provider_id in manager.PROVIDER_IDS[1:]
                        ],
                    ],
                }
            ),
            "",
            False,
            False,
            False,
        )
        with mock.patch.object(manager, "_run_bounded", side_effect=[list_success, doctor_failure]):
            try:
                cross_transaction.cross_verify()
            except manager.ProviderError as exc:
                check(
                    "graphify" in str(exc)
                    and "targeted doctor identity mismatch" in str(exc)
                    and "exit=1" in str(exc),
                    "failed doctor diagnostic did not retain its first failed Provider",
                )
                doctor_detail = str(exc).split("detail=", 1)[1]
                receipt_detail = json.loads(doctor_detail)["receipt"]
                check(receipt_detail["status"] == "invalid-output" and receipt_detail["exit_code"] == 0, "doctor diagnostic lost the Provider's actual status or zero command exit")
                check(receipt_detail["timed_out"] is False and receipt_detail["truncated"] is False and receipt_detail["warnings"] == ["provider project index exceeds max_output_bytes"], "doctor diagnostic lost the original receipt warning or process flags")
                check("non-diagnostic-output-marker" not in str(exc) and len(doctor_detail.encode("utf-8")) <= 1024, "doctor diagnostic copied raw receipt output or exceeded its existing bound")
            else:
                raise AssertionError("cross verification accepted a failed doctor result")
        cases += 1

        runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        missing_receipt = Path(runtime["providers"][0]["install_receipt"])
        saved_receipt = missing_receipt.read_bytes()
        missing_receipt.unlink()
        partial = manager.check(report_args, doctor=False)
        check(partial["status"] == "partial", "missing receipt was not reported")
        missing_receipt.write_bytes(saved_receipt)
        cases += 1

        empty_cache = root / "empty-cache"
        empty_cache.mkdir()
        try:
            manager._artifact_from_cache(specs[0], empty_cache)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError("missing offline artifact did not fail")
        cases += 1

        malicious = root / "malicious.zip"
        with zipfile.ZipFile(malicious, "w") as bundle:
            bundle.writestr("../escape.txt", "no")
        try:
            manager._extract_archive(malicious, root / "malicious-output")
        except manager.ProviderError:
            pass
        else:
            raise AssertionError("archive path traversal was accepted")
        check(not (root / "escape.txt").exists(), "archive escaped extraction root")
        cases += 1

        check(first_runtime != b"" and stable_runtime != b"", "runtime receipt is empty")
        final_runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        check(final_runtime["catalog_digest"] == manager._canonical_digest(catalog), "runtime Catalog digest mismatch")
        check(final_runtime["lock_digest"] == manager._canonical_digest(lock), "runtime Lock digest mismatch")
        cases += 1

        # A failure during the first atomic Provider replacement must restore
        # the complete pre-transaction Provider/Skill combination.
        original_provider_claim = manager._provider_cache.claim_path_no_replace
        provider_claim_failures: list[str] = []

        def fail_first_provider_replace(source: object, destination: object, *, expected_source_identity: tuple[int, int] | None = None) -> None:
            source_path = Path(source)
            destination_path = Path(destination)
            if (
                "s" in source_path.parts
                and specs[0].stage_directory in source_path.parts
                and destination_path == manager._provider_target(target / manager.MANAGED_DIRECTORY, specs[0])
            ):
                provider_claim_failures.append(str(destination_path))
                raise OSError("injected atomic Provider replacement failure")
            original_provider_claim(source, destination, expected_source_identity=expected_source_identity)

        with mock.patch.object(manager._provider_cache, "claim_path_no_replace", side_effect=fail_first_provider_replace):
            message = expect_failure(target, prepared, "force-transaction")
        check(len(provider_claim_failures) == 1 and "injected atomic Provider replacement failure" in message, "Provider claim fault did not reach its intended boundary")
        check("rolled-back" in message, "Provider replacement failure was not rolled back")
        check(runtime_path.read_bytes() == stable_runtime, "runtime changed after Provider replacement failure")
        check((target / "wuyong-task-wizard" / "SKILL.md").read_bytes() == stable_skill, "Skills changed after Provider replacement failure")
        cases += 1

        # Runtime identity is checked before a Provider process is considered
        # usable; a modified managed executable must not fall back to PATH.
        current_runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        managed_executable = Path(current_runtime["providers"][0]["executable"])
        executable_bytes = managed_executable.read_bytes()
        managed_executable.write_bytes(executable_bytes + b"\n# tampered\n")
        tampered = manager.check(report_args, doctor=False)
        check(tampered["status"] == "partial", "tampered managed executable was accepted")
        managed_executable.write_bytes(executable_bytes)
        check(manager.check(report_args, doctor=False)["status"] == "pass", "restored executable did not recover")
        cases += 1

        # Offline selection uses the exact locked filename when present.
        exact_cache = root / "exact-cache"
        exact_cache.mkdir()
        exact_name = str(specs[0].lock.get("artifact_filename"))
        (exact_cache / exact_name).write_bytes(b"exact")
        (exact_cache / f"{specs[0].provider_id}-{specs[0].version}.whl").write_bytes(b"guess")
        check(manager._artifact_from_cache(specs[0], exact_cache).name == exact_name, "locked artifact filename was not preferred")
        cases += 1

        unsafe_lock = copy.deepcopy(specs[0].lock)
        unsafe_lock["cache_filename"] = "../outside.whl"
        unsafe_spec = manager.ProviderSpec(
            specs[0].provider_id,
            specs[0].catalog,
            unsafe_lock,
            specs[0].compatibility,
        )
        (root / "outside.whl").write_bytes(b"outside-cache")
        try:
            manager._artifact_from_cache(unsafe_spec, exact_cache)
        except manager.ProviderError as exc:
            check("not portable" in str(exc), "offline cache traversal failed for the wrong reason")
        else:
            raise AssertionError("offline cache accepted a traversal filename")
        cases += 1

        # A real copy-mode stdlib venv is link-free on the current platform
        # after the bounded POSIX lib64 compatibility alias is removed.  This
        # guards the final managed-tree identity policy without weakening it.
        copy_venv = root / "copy-venv"
        manager._create_copy_venv(copy_venv, cwd=root)
        copy_venv_identity = manager._tree_identity(copy_venv)
        check(copy_venv_identity["file_count"] > 0, "copy-mode venv identity is empty")
        copy_python = copy_venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        check(copy_python.is_file() and not copy_python.is_symlink(), "copy-mode venv interpreter is indirect")
        cases += 1

        # CodeGraph is invoked through fixed JS/native entries, so npm must not
        # create node_modules/.bin links inside the managed identity tree.
        manager_source = Path(manager.__file__).read_text(encoding="utf-8")
        check('"--no-bin-links"' in manager_source, "CodeGraph npm install permits bin links")
        check('"--copies", "--without-pip"' in manager_source, "Python Provider venv is not copy-only")
        cases += 1

        # Compatibility validation binds version, adapter, platform,
        # architecture, runtime and declared capability dimensions.
        incompatible = copy.deepcopy(compatibility)
        incompatible["entries"][0]["adapter_version"] = "999"
        try:
            manager.validate_contracts(catalog, lock, incompatible)
        except manager.ProviderError:
            pass
        else:
            raise AssertionError("incompatible adapter version was accepted")
        cases += 1

        # The transaction must stage every Provider before the first Provider
        # verification starts.
        event_target = root / "ordering-target"
        event_prepared = root / "ordering-prepared"
        event_prepared.mkdir()
        make_prepared(event_prepared)
        events: list[str] = []
        original_stage = manager._stage_provider
        original_verify = manager._verify_provider

        def record_stage(*args: object, **kwargs: object) -> object:
            spec = args[0]
            events.append(f"stage:{spec.provider_id}")
            return original_stage(*args, **kwargs)

        def record_verify(staged: object, *args: object, **kwargs: object) -> object:
            events.append(f"verify:{staged.spec.provider_id}")
            return original_verify(staged, *args, **kwargs)

        with mock.patch.object(manager, "_stage_provider", side_effect=record_stage), mock.patch.object(
            manager, "_verify_provider", side_effect=record_verify
        ):
            manager.install(install_args(event_target, event_prepared))
        first_verify = next(index for index, value in enumerate(events) if value.startswith("verify:"))
        check(events[:first_verify] == [f"stage:{provider_id}" for provider_id in manager.PROVIDER_IDS], "Provider Stage/Verification phases interleaved")
        cases += 1

        # Standard platform entry points delegate the complete transaction to
        # provider_manager and do not perform a post-transaction Skill rewrite.
        platform_installers = (
            manager.ROOT / "platform" / "windows" / "install.ps1",
            manager.ROOT / "platform" / "linux" / "install.sh",
            manager.ROOT / "platform" / "macos" / "install.sh",
        )
        for installer in platform_installers:
            installer_text = installer.read_text(encoding="utf-8")
            check("provider_manager.py" in installer_text, f"platform installer does not call Provider Manager: {installer}")
            standard_section = installer_text.split("provider_manager.py", 1)[1].split("exit 0", 1)[0]
            check("migrate_visible_skills.py" not in standard_section, f"post-transaction Skill migration remains: {installer}")
        cases += 1

        # Candidate preparation, compatibility and activation bind one
        # explicit candidate Lock snapshot.  Activation transactionally adopts
        # it as both the repository active Lock and installed runtime, while
        # retaining the prior contracts plus Provider+Skill generation.
        candidate_lock = copy.deepcopy(lock)
        candidate_lock["lock_revision"] = str(lock.get("lock_revision")) + ".candidate-test"
        candidate_lock["providers"][0].update({
            "version": "0.9.54",
            "git_ref": "v0.9.54",
            "git_commit": "a" * 40,
            "artifact_url_or_registry_identity": "https://files.pythonhosted.org/packages/test/graphifyy-0.9.54-py3-none-any.whl",
            "artifact_filename": "graphifyy-0.9.54-py3-none-any.whl",
            "artifact_size_bytes": 1,
            "artifact_sha256_or_registry_integrity": "sha256:" + "b" * 64,
        })
        candidate_compatibility = copy.deepcopy(compatibility)
        candidate_compatibility["entries"][0]["provider_version_or_range"] = "0.9.54"
        candidate_specs = manager.validate_contracts(catalog, candidate_lock, candidate_compatibility)
        candidate_lock_path = root / "explicit-candidate-lock.json"
        candidate_lock_path.write_text(json.dumps(candidate_lock, indent=2) + "\n", encoding="utf-8")
        candidate_compatibility_path = root / "explicit-candidate-compatibility.json"
        candidate_compatibility_path.write_text(json.dumps(candidate_compatibility, indent=2) + "\n", encoding="utf-8")
        candidate_prepared = root / "candidate-prepared"
        candidate_prepared.mkdir()
        make_prepared(candidate_prepared, candidate_specs)
        candidate_root = root / "candidate-work"
        candidate_root.mkdir()
        prepare_candidate_args = manager.build_parser().parse_args([
            "prepare-candidate",
            "--candidate-root", str(candidate_root),
            "--candidate-lock", str(candidate_lock_path),
            "--candidate-compatibility", str(candidate_compatibility_path),
            "--prepared-provider-root", str(candidate_prepared),
            "--skip-legacy-providers",
            "--format", "json",
        ])
        candidate_state = manager.lifecycle_action(prepare_candidate_args)
        check(candidate_state["candidate_lock_digest"] == manager._canonical_digest(candidate_lock), "candidate preparation ignored the explicit Lock")

        stored_candidate_lock = candidate_root / manager.CANDIDATE_LOCK
        stored_candidate_lock_bytes = stored_candidate_lock.read_bytes()
        changed_candidate_lock = json.loads(stored_candidate_lock_bytes.decode("utf-8"))
        changed_candidate_lock["lock_revision"] = "changed-after-prepare"
        stored_candidate_lock.write_text(json.dumps(changed_candidate_lock, indent=2) + "\n", encoding="utf-8")
        compatibility_args = manager.build_parser().parse_args([
            "compatibility-test", "--candidate-root", str(candidate_root), "--format", "json"
        ])
        try:
            manager.lifecycle_action(compatibility_args)
        except manager.ProviderError as exc:
            check("digest mismatch" in str(exc), "changed candidate Lock failed for the wrong reason")
        else:
            raise AssertionError("candidate compatibility accepted a changed Lock snapshot")
        stored_candidate_lock.write_bytes(stored_candidate_lock_bytes)
        compatibility_state = manager.lifecycle_action(compatibility_args)
        check(compatibility_state["status"] == "compatibility-pass", "candidate compatibility test did not pass")

        pre_activation_runtime = runtime_path.read_bytes()
        pre_activation_lock = manager.LOCK_PATH.read_bytes()
        pre_activation_compatibility = manager.COMPATIBILITY_PATH.read_bytes()
        failed_activate_args = manager.build_parser().parse_args([
            "activate",
            "--candidate-root", str(candidate_root),
            "--target-root", str(target),
            "--prepared-provider-root", str(candidate_prepared),
            "--install-skills",
            "--install-mode", "copy",
            "--skip-legacy-providers",
            "--format", "json",
            "--fail-at", "stage:graphify",
        ])
        try:
            manager.lifecycle_action(failed_activate_args)
        except manager.ProviderError as exc:
            check("rolled-back" in str(exc), "candidate activation failure did not report canonical rollback")
        else:
            raise AssertionError("injected candidate activation failure unexpectedly succeeded")
        check(runtime_path.read_bytes() == pre_activation_runtime, "failed candidate activation changed runtime bytes")
        check(manager.LOCK_PATH.read_bytes() == pre_activation_lock, "failed candidate activation changed repository Lock bytes")
        check(manager.COMPATIBILITY_PATH.read_bytes() == pre_activation_compatibility, "failed candidate activation changed Compatibility Matrix bytes")
        check(
            not list(manager.CONTRACT_TRANSACTION_ROOT.glob(".provider-contract-activation-*")),
            "failed candidate activation left its journal-owned contract stage",
        )
        check(
            set((target / manager.MANAGED_DIRECTORY).glob(".transaction-*"))
            == retained_diagnostic_roots
            and not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists(),
            "failed candidate activation changed the preserved diagnostic set or left its canonical owner",
        )
        cases += 1

        activate_args = manager.build_parser().parse_args([
            "activate",
            "--candidate-root", str(candidate_root),
            "--target-root", str(target),
            "--prepared-provider-root", str(candidate_prepared),
            "--install-skills",
            "--install-mode", "copy",
            "--skip-legacy-providers",
            "--format", "json",
        ])
        activated_candidate = manager.lifecycle_action(activate_args)
        check(activated_candidate["status"] == "activated", "candidate activation did not succeed")
        check(activated_candidate["repository_lock_modified"] is True, "candidate activation did not adopt the repository Lock")
        candidate_runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        check(candidate_runtime["lock_digest"] == manager._canonical_digest(candidate_lock), "activation reinstalled the repository active Lock instead of the candidate")
        check(manager.check(report_args, doctor=True)["status"] == "pass", "ordinary doctor did not accept the activated candidate Lock")
        manager.historical_rollback(rollback_args(target))
        check(runtime_path.read_bytes() == pre_activation_runtime, "candidate activation rollback did not restore prior runtime bytes")
        check(manager.LOCK_PATH.read_bytes() == pre_activation_lock, "candidate rollback did not restore the prior repository Lock bytes")
        check(manager.COMPATIBILITY_PATH.read_bytes() == pre_activation_compatibility, "candidate rollback did not restore prior Compatibility Matrix bytes")
        check(manager.check(report_args, doctor=True)["status"] == "pass", "ordinary doctor did not accept the restored active Lock")
        check(
            set((target / manager.MANAGED_DIRECTORY).glob(".transaction-*"))
            == retained_diagnostic_roots
            and not list(manager.CONTRACT_TRANSACTION_ROOT.glob(".provider-contract-activation-*")),
            "candidate activation/rollback changed the preserved diagnostic set or left transaction state",
        )
        manager.LOCK_PATH = repository_lock_path
        manager.COMPATIBILITY_PATH = repository_compatibility_path
        manager.CONTRACT_TRANSACTION_ROOT = repository_contract_transaction_root
        cases += 1

        # Repeated ordinary staging failures preserve at most a bounded set
        # of private diagnostics.  Once the limit is reached, rollback stops
        # before begin(), leaves the canonical lock free, and never adopts or
        # deletes any earlier partial tree.
        retained_diagnostics = {
            abandoned_retained_root: abandoned_retained_identity,
            interrupted_retained_root: interrupted_retained_identity,
        }
        for expected_count in (3,):
            with mock.patch.object(manager, "_capture_installation_snapshot", fail_retained_snapshot_capture):
                try:
                    manager.historical_rollback(rollback_args(target))
                except manager.ProviderError as exc:
                    bounded_failure = json.loads(str(exc))
                else:
                    raise AssertionError("repeated retained staging failure unexpectedly succeeded")
            diagnostic_root = Path(bounded_failure["transaction_root"])
            check(
                bounded_failure["preserved_retained_transactions"] == expected_count
                and diagnostic_root.is_dir(),
                "retained staging diagnostics did not advance within the configured bound",
            )
            retained_diagnostics[diagnostic_root] = manager._tree_cleanup_identity(diagnostic_root)
        bounded_runtime = runtime_path.read_bytes()
        bounded_receipt = first_receipt_path.read_bytes()
        bounded_skill = restored_skill_path.read_bytes()
        try:
            manager.historical_rollback(rollback_args(target))
        except manager.ProviderError as exc:
            check(
                "retained restore diagnostic limit reached" in str(exc),
                "retained restore diagnostic limit failed for the wrong reason",
            )
        else:
            raise AssertionError("retained restore exceeded its preserved diagnostic limit")
        check(
            not (target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists()
            and set((target / manager.MANAGED_DIRECTORY).glob(".transaction-*"))
            == set(retained_diagnostics)
            and all(
                manager._tree_cleanup_identity(path) == identity
                for path, identity in retained_diagnostics.items()
            ),
            "bounded retained diagnostics were modified or a new transaction was claimed",
        )
        check(
            runtime_path.read_bytes() == bounded_runtime
            and first_receipt_path.read_bytes() == bounded_receipt
            and restored_skill_path.read_bytes() == bounded_skill,
            "diagnostic limit changed the active installation",
        )
        cases += 1

        # The historical entry is now a pure compatibility facade.  The
        # canonical manager may use only the renamed static adapter module and
        # must never import or spawn the facade in the opposite direction.
        manager_source = Path(manager.__file__).read_text(encoding="utf-8")
        facade_path = manager.ROOT / "scripts" / "external_dependency_bootstrap.py"
        facade_source = facade_path.read_text(encoding="utf-8")
        check("external_dependency_bootstrap" not in manager_source, "Provider Manager retains a reverse dependency on the legacy facade")
        check("import provider_manager" in facade_source, "legacy facade does not delegate to Provider Manager")
        for forbidden_implementation in (
            "class ExternalDependencyManager",
            "def _execute_plan",
            "git clone",
            "pip install",
        ):
            check(forbidden_implementation not in facade_source, f"legacy facade retained implementation logic: {forbidden_implementation}")
        adapter_source = (manager.ROOT / "scripts" / "provider_legacy_adapters.py.source").read_text(encoding="utf-8")
        adapter_tree = ast.parse(adapter_source)
        lifecycle_names = {"run", "ensure", "_ensure_locked", "rollback", "rollback_all", "finalize", "commit"}
        adapter_methods = {
            child.name
            for node in adapter_tree.body
            if isinstance(node, ast.ClassDef) and node.name == "LegacyProviderAdapter"
            for child in node.body
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        check(not (adapter_methods & lifecycle_names), f"legacy static Adapter owns lifecycle methods: {sorted(adapter_methods & lifecycle_names)}")
        check("LegacyProviderTransaction" not in manager_source, "Provider Manager retains a nested legacy transaction owner")
        check("ExternalDependencyManager = InstallTransaction" in manager_source, "legacy Python surface is not aliased to the canonical transaction")
        manager_tree = ast.parse(manager_source)
        install_transaction_classes = [
            node for node in manager_tree.body if isinstance(node, ast.ClassDef) and node.name == "InstallTransaction"
        ]
        check(len(install_transaction_classes) == 1, "Provider Manager does not have exactly one installation transaction class")
        historical_node = next(
            node for node in manager_tree.body if isinstance(node, ast.FunctionDef) and node.name == "historical_rollback"
        )
        historical_source = ast.get_source_segment(manager_source, historical_node) or ""
        check("restore_retained_generation" in historical_source, "historical rollback does not delegate to InstallTransaction")
        check(
            not any(token in historical_source for token in ("shutil.rmtree", "os.replace", "os.rename", "copy2(")),
            "historical rollback retains an independent filesystem mutation path",
        )
        check("CONTRACT_ACTIVATION_LOCK" not in manager_source, "candidate activation retains an independent repository contract lock")
        check(".rollback-" not in manager_source, "Provider Manager retains the historical rollback transaction layout")
        cases += 1

        # The facade preserves the historical argv, exit-code and report
        # contract while its implementation comes from Provider Manager.
        legacy_args = [
            "--mode", "ensure",
            "--scope", "repo",
            "--home", str(root / "legacy-home"),
            "--codex-home", str(root / "legacy-codex-home"),
            "--format", "json",
        ]
        canonical_output = io.StringIO()
        with contextlib.redirect_stdout(canonical_output):
            canonical_code = manager.legacy_cli_main(legacy_args)
        facade_run = subprocess.run(
            [sys.executable, "-B", str(facade_path), *legacy_args],
            cwd=manager.ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        check(facade_run.returncode == canonical_code == 0, "legacy facade exit code drifted from canonical API")
        check(json.loads(facade_run.stdout) == json.loads(canonical_output.getvalue()), "legacy facade report drifted from canonical API")
        check(not (root / "legacy-home").exists() and not (root / "legacy-codex-home").exists(), "repo-scope facade compatibility wrote external state")
        cases += 1

        lifecycle_counts = {"ensure": 0, "rollback": 0, "commit": 0}

        def legacy_report(transaction: object) -> dict[str, object]:
            return {
                    "status": "ready-with-optional-unavailable",
                    "mode": "ensure",
                    "providers": [
                        {"provider_id": "cli-anything", "required": True, "status": "present"},
                    ],
                    "exit_code": 0,
                    "installation_id": transaction.transaction_id,
                }

        def successful_legacy(self: object, *, scope: str, offline: bool) -> dict[str, object]:
            lifecycle_counts["ensure"] += 1
            self.legacy_report = legacy_report(self)
            return self.legacy_report

        def failed_legacy(self: object, *, scope: str, offline: bool) -> dict[str, object]:
            lifecycle_counts["ensure"] += 1
            raise manager.ProviderError("injected required legacy Provider failure")

        def counted_rollback(self: object) -> dict[str, object]:
            lifecycle_counts["rollback"] += 1
            return {"status": "completed", "attempt_count": 1, "providers": [], "problems": []}

        def counted_commit(self: object, *, validated: bool = False) -> dict[str, object]:
            lifecycle_counts["commit"] += 1
            self._committed = True
            return {"status": "committed", "providers": [], "warnings": []}

        def integrated_args(target_root: Path, prepared_root: Path, fail_at: str = "") -> object:
            return manager.build_parser().parse_args([
                "install",
                "--target-root", str(target_root),
                "--prepared-provider-root", str(prepared_root),
                "--install-skills",
                "--install-mode", "copy",
                "--format", "json",
                "--fail-at", fail_at,
            ])

        legacy_failure_target = root / "legacy-required-failure-target"
        legacy_failure_prepared = root / "legacy-required-failure-prepared"
        legacy_failure_prepared.mkdir()
        make_prepared(legacy_failure_prepared)
        with mock.patch.object(manager.InstallTransaction, "ensure_legacy_providers", failed_legacy), mock.patch.object(
            manager.InstallTransaction, "_restore_claimed_legacy_targets", counted_rollback
        ):
            try:
                manager.install(integrated_args(legacy_failure_target, legacy_failure_prepared))
            except manager.ProviderError as exc:
                check("rolled-back" in str(exc), "required legacy Provider failure did not use canonical rollback")
            else:
                raise AssertionError("required legacy Provider failure did not block installation")
        check(lifecycle_counts["ensure"] == 1 and lifecycle_counts["rollback"] == 1, "required legacy failure did not have one ensure and one rollback")
        check(not (legacy_failure_target / "wuyong-task-wizard").exists(), "public Skills started after required legacy Provider failure")

        legacy_rollback_target = root / "legacy-skill-failure-target"
        legacy_rollback_prepared = root / "legacy-skill-failure-prepared"
        legacy_rollback_prepared.mkdir()
        make_prepared(legacy_rollback_prepared)
        lifecycle_counts.update({"ensure": 0, "rollback": 0, "commit": 0})
        with mock.patch.object(manager.InstallTransaction, "ensure_legacy_providers", successful_legacy), mock.patch.object(
            manager.InstallTransaction, "_restore_claimed_legacy_targets", counted_rollback
        ):
            try:
                manager.install(integrated_args(legacy_rollback_target, legacy_rollback_prepared, "skill:wuyong-code-map"))
            except manager.ProviderError as exc:
                check("rolled-back" in str(exc), "Skill failure after legacy ensure did not restore the canonical combination")
            else:
                raise AssertionError("injected Skill failure after legacy ensure unexpectedly succeeded")
        check(lifecycle_counts["ensure"] == 1, "legacy Provider compatibility was executed more than once")
        check(lifecycle_counts["rollback"] == 1, "one outer failure triggered more than one legacy rollback")
        check(lifecycle_counts["commit"] == 0, "failed outer transaction committed a legacy Provider target")

        legacy_success_target = root / "legacy-success-target"
        legacy_success_prepared = root / "legacy-success-prepared"
        legacy_success_prepared.mkdir()
        make_prepared(legacy_success_prepared)
        lifecycle_counts.update({"ensure": 0, "rollback": 0, "commit": 0})
        with mock.patch.object(manager.InstallTransaction, "ensure_legacy_providers", successful_legacy), mock.patch.object(
            manager.InstallTransaction, "_restore_claimed_legacy_targets", counted_rollback
        ), mock.patch.object(manager.InstallTransaction, "_release_legacy_claims", counted_commit):
            integrated_receipt = manager.install(integrated_args(legacy_success_target, legacy_success_prepared))
        check(lifecycle_counts["ensure"] == 1 and lifecycle_counts["commit"] == 1, "successful transaction did not commit legacy Providers exactly once")
        check(lifecycle_counts["rollback"] == 0, "successful transaction invoked legacy rollback")
        check(integrated_receipt["legacy_providers"]["installation_id"] == integrated_receipt["installation_id"], "legacy result is not bound to the canonical install identity")
        check(integrated_receipt["installation_id"] == json.loads((legacy_success_target / manager.MANAGED_DIRECTORY / manager.INSTALL_RECEIPT).read_text(encoding="utf-8"))["installation_id"], "legacy integration produced a second installation identity")
        no_op_receipt = manager.install(install_args(legacy_success_target, legacy_success_prepared))
        check(no_op_receipt.get("operation") == "same-lock-no-op", "healthy same-Lock reinstall was not a no-op")
        check(no_op_receipt.get("writes") == [] and no_op_receipt["installation_id"] == integrated_receipt["installation_id"], "same-Lock no-op changed installation identity or reported writes")
        cases += 1

        # Controlled cache: exact Lock binding, verified content-addressed
        # objects, repeated preparation reuse and deterministic views.
        missing_cache = root / "missing-controlled-cache"
        missing_status = manager._provider_cache.status(missing_cache, {"providers": []})
        check(
            missing_status["status"] == "unavailable" and not missing_cache.exists(),
            "cache status created or changed a missing cache root",
        )
        try:
            manager._provider_cache.load_and_verify(missing_cache, {"providers": []})
        except manager._provider_cache.CacheError:
            pass
        else:
            raise AssertionError("cache verify accepted a missing cache root")
        check(not missing_cache.exists(), "cache verify created a missing cache root")
        old_cache_without_lease = root / "old-cache-without-lease"
        old_cache_without_lease.mkdir()
        old_cache_before = manager._tree_identity(old_cache_without_lease)
        old_status = manager._provider_cache.status(old_cache_without_lease, {"providers": []})
        check(
            old_status["status"] == "unavailable"
            and manager._tree_identity(old_cache_without_lease) == old_cache_before,
            "cache status wrote a lease or other state into an old cache",
        )
        try:
            manager._provider_cache.load_and_verify(old_cache_without_lease, {"providers": []})
        except manager._provider_cache.CacheError:
            pass
        else:
            raise AssertionError("cache verify accepted an old cache without a lease")
        check(
            manager._tree_identity(old_cache_without_lease) == old_cache_before,
            "cache verify wrote a lease or other state into an old cache",
        )
        flat_cache = root / "flat-cache"
        flat_cache.mkdir()
        original_cache_repository_root = manager._provider_cache.REPOSITORY_ROOT
        cache_contract_repository = root / "cache-contract-repository"
        manager._provider_cache.REPOSITORY_ROOT = cache_contract_repository
        cache_lock: dict[str, object] = {
            "schema_version": "wuyong-provider-lock/v1",
            "lock_revision": "cache-selftest",
            "providers": [],
        }
        for index, provider_id in enumerate(manager.PROVIDER_IDS):
            filename = f"{provider_id}-{index}.zip" if provider_id != "codegraph" else "codegraph-2.tgz"
            content = (provider_id + "-locked-artifact\n").encode("utf-8")
            (flat_cache / filename).write_bytes(content)
            locked_row = {
                "id": provider_id,
                "artifact_filename": filename,
                "artifact_size_bytes": len(content),
                "artifact_sha256_or_registry_integrity": "sha256:" + hashlib.sha256(content).hexdigest(),
            }
            cache_lock["providers"].append(locked_row)
        dependency = flat_cache / "dependency-1.0-py3-none-any.whl"
        dependency.write_bytes(b"locked-python-dependency\n")
        duplicate_dependency = flat_cache / "dependency-alias-1.0-py3-none-any.whl"
        duplicate_dependency.write_bytes(dependency.read_bytes())
        retired_dependency = flat_cache / "retire_me-1.0-py3-none-any.whl"
        retired_dependency.write_bytes(b"authentically-retired-cache-object\n")
        for provider_id in ("graphify", "code-review-graph"):
            contract_root = cache_contract_repository / "external-projects" / "locks" / provider_id
            contract_root.mkdir(parents=True)
            uv_lock_fixture = contract_root / "uv.lock"
            project_fixture = contract_root / "pyproject.toml"
            requirements_fixture = contract_root / "requirements.locked.txt"
            uv_lock_fixture.write_text(f"version = 1\n# {provider_id}\n", encoding="utf-8")
            project_fixture.write_text(
                f"[project]\nname = \"{provider_id}\"\nversion = \"1.0\"\n",
                encoding="utf-8",
            )
            requirements_fixture.write_text(
                "dependency==1.0 \\\n    --hash=sha256:" + hashlib.sha256(dependency.read_bytes()).hexdigest() + "\n",
                encoding="utf-8",
            )
            next(row for row in cache_lock["providers"] if row["id"] == provider_id)["dependency_lock"] = {
                "kind": "wuyong-frozen-uv-lock",
                "repository_path": f"external-projects/locks/{provider_id}/uv.lock",
                "sha256": hashlib.sha256(uv_lock_fixture.read_bytes()).hexdigest(),
                "project_manifest": f"external-projects/locks/{provider_id}/pyproject.toml",
                "project_manifest_sha256": hashlib.sha256(project_fixture.read_bytes()).hexdigest(),
                "frozen_mode_required": True,
                "selected_extras": ["pdf", "office", "chinese"] if provider_id == "graphify" else [],
            }
            (flat_cache / f"requirements.{provider_id}.txt").write_text(
                "# This file was autogenerated by uv via the following command:\n"
                f"#    uv export --frozen --project {provider_id}\n"
                + requirements_fixture.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        npm_payload = b"locked-npm-cache-entry\n"
        npm_digest = hashlib.sha512(npm_payload).digest()
        npm_hex = npm_digest.hex()
        npm_cache = flat_cache / "npm-cache" / "_cacache" / "content-v2" / "sha512" / npm_hex[:2] / npm_hex[2:4]
        npm_cache.mkdir(parents=True)
        (npm_cache / npm_hex[4:]).write_bytes(npm_payload)
        package_lock = cache_contract_repository / "external-projects" / "locks" / "codegraph" / "package-lock.json"
        package_lock.parent.mkdir(parents=True)
        package_lock.write_text(
            json.dumps({"packages": {"node_modules/fixed": {"integrity": "sha512-" + __import__("base64").b64encode(npm_digest).decode("ascii")}}}),
            encoding="utf-8",
        )
        next(row for row in cache_lock["providers"] if row["id"] == "codegraph")["dependency_lock"] = {
            "repository_path": "external-projects/locks/codegraph/package-lock.json",
            "sha256": hashlib.sha256(package_lock.read_bytes()).hexdigest(),
        }
        excluded_uv = flat_cache / "uv-install-cache-session" / "large-temp.bin"
        excluded_uv.parent.mkdir()
        excluded_uv.write_bytes(b"must-not-be-owned\n")
        controlled_cache = root / "controlled-cache"
        first_prepare = manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
        dependency_digest = hashlib.sha256(dependency.read_bytes()).hexdigest()
        dependency_sidecar = manager._provider_cache._object_owner_path(controlled_cache, dependency_digest)
        immutable_sidecar_before = dependency_sidecar.read_bytes()
        late_dependency_alias = flat_cache / "dependency-late-alias-1.0-py3-none-any.whl"
        late_dependency_alias.write_bytes(dependency.read_bytes())
        second_prepare = manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
        check(
            dependency_sidecar.read_bytes() == immutable_sidecar_before,
            "a repeated cache preparation rewrote immutable object deletion authority",
        )

        def active_cache_manifest_path(cache_root: Path) -> Path:
            if manager._provider_cache._lexists(cache_root / manager._provider_cache.CACHE_STATE_MARKER):
                state_marker = manager._provider_cache._load_cache_state_marker(cache_root)
                candidates = manager._provider_cache._cache_state_candidates(
                    cache_root,
                    manager._provider_cache.MANIFEST_NAME,
                    state_marker,
                )
                check(bool(candidates), "controlled cache has no active manifest generation")
                return candidates[0][1]
            return cache_root / manager._provider_cache.MANIFEST_NAME

        check(first_prepare["misses"] > 0 and second_prepare["misses"] == 0, "second cache preparation did not reuse content")
        check(second_prepare["hits"] == second_prepare["objects"], "cache reuse hit count is incomplete")
        cases += check_cache_manifest_preparation_time(root, flat_cache, cache_lock)
        prepare_interrupt_lock = root / "cache-prepare-interrupt-lock.json"
        prepare_interrupt_lock.write_text(json.dumps(cache_lock), encoding="utf-8")
        prepare_interrupt_driver = root / "cache-prepare-interrupt.py"
        prepare_interrupt_driver.write_text(
            "import json,sys\n"
            "from pathlib import Path\n"
            "scripts=Path(sys.argv[1]); sys.path.insert(0,str(scripts))\n"
            "import provider_cache as cache\n"
            "cache.REPOSITORY_ROOT=Path(sys.argv[2])\n"
            "lock=json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))\n"
            "cache.prepare_from_flat(Path(sys.argv[4]),Path(sys.argv[5]),lock)\n",
            encoding="utf-8",
        )
        for prepare_pause in (
            "cache-prepare-manifest-intent-prepared",
            "cache-prepare-manifest-slot-published",
            "cache-prune-intent-owner-prepared",
            "cache-prune-intent-file-published",
        ):
            interrupted_cache = root / f"controlled-{prepare_pause}"
            interrupted_flat = root / f"flat-{prepare_pause}"
            shutil.copytree(flat_cache, interrupted_flat)
            manager._provider_cache.prepare_from_flat(
                interrupted_cache,
                interrupted_flat,
                cache_lock,
            )
            (interrupted_flat / retired_dependency.name).unlink()
            if prepare_pause == "cache-prepare-manifest-intent-prepared":
                (interrupted_flat / "new_candidate-1.0-py3-none-any.whl").write_bytes(b"new verified cache candidate")
            baseline_manifest = manager._provider_cache.load_and_verify(interrupted_cache, cache_lock)
            ready_path = root / f"{prepare_pause}.ready.json"
            child_environment = dict(os.environ)
            child_environment.update(
                {
                    "WUYONG_PROVIDER_TEST_MODE": "1",
                    "WUYONG_PROVIDER_TEST_PAUSE_AT": prepare_pause,
                    "WUYONG_PROVIDER_TEST_PAUSE_FILE": str(ready_path),
                }
            )
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    str(prepare_interrupt_driver),
                    str(manager.ROOT / "scripts"),
                    str(cache_contract_repository),
                    str(prepare_interrupt_lock),
                    str(interrupted_cache),
                    str(interrupted_flat),
                ],
                cwd=manager.ROOT,
                env=child_environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not ready_path.is_file() and child.poll() is None:
                time.sleep(0.05)
            check(
                ready_path.is_file() and child.poll() is None,
                f"cache prepare child did not reach {prepare_pause}",
            )
            pending_before_retry = manager._provider_cache._cache_owner(interrupted_cache, create=False).get("manifest_publish_intent")
            child.kill()
            child.communicate(timeout=30)
            # Deterministically cross the clock boundary; the production bug
            # used to pass only when kill/retry happened in the same UTC second.
            with mock.patch.object(manager._provider_cache, "_utc_now", return_value="2099-12-31T23:59:59Z"):
                retried = manager._provider_cache.prepare_from_flat(
                    interrupted_cache,
                    interrupted_flat,
                    cache_lock,
                )
            if prepare_pause == "cache-prepare-manifest-intent-prepared":
                recovered_manifest = manager._provider_cache.load_and_verify(interrupted_cache, cache_lock)
                prepared_at = pending_before_retry["prepared_at"]
                new_row = next(row for row in recovered_manifest["objects"] if row["logical_path"].endswith("new_candidate-1.0-py3-none-any.whl"))
                check(new_row["verified_at"] == prepared_at and all(row["retired_at"] == prepared_at for row in recovered_manifest["retired_objects"]), "retry regenerated the bound verification/retirement time")
                previous_rows = {row["logical_path"]: row for row in baseline_manifest["objects"]}
                check(all(row["verified_at"] == previous_rows[row["logical_path"]]["verified_at"] for row in recovered_manifest["objects"] if row["logical_path"] in previous_rows), "pending preparation changed a published row's verification time")
            check(
                retried["status"] == "prepared"
                and manager._provider_cache._cache_owner(interrupted_cache, create=False)["prune_intents"][0]["state"]
                == "ready",
                f"cache prepare did not reconcile {prepare_pause}",
            )
            inactive_root = root / f"inactive-{prepare_pause}"
            inactive_root.mkdir()
            reconciled_prune = manager._provider_cache.prune(
                interrupted_cache,
                cache_lock,
                [inactive_root],
            )
            check(
                reconciled_prune["status"] == "pruned"
                and not manager._provider_cache._cache_owner(interrupted_cache, create=False)["prune_intents"],
                f"cache prune did not finish the recovered {prepare_pause} intent",
            )
        first_lease_entered = threading.Event()
        release_first_lease = threading.Event()
        second_lease_entered = threading.Event()

        def hold_cache_lease() -> None:
            with manager._provider_cache.cache_operation_lease(controlled_cache):
                first_lease_entered.set()
                release_first_lease.wait(timeout=10)

        def wait_for_cache_lease() -> None:
            with manager._provider_cache.cache_operation_lease(controlled_cache):
                second_lease_entered.set()

        first_lease_thread = threading.Thread(target=hold_cache_lease, daemon=True)
        second_lease_thread = threading.Thread(target=wait_for_cache_lease, daemon=True)
        first_lease_thread.start()
        check(first_lease_entered.wait(timeout=5), "first cache lease thread did not enter")
        second_lease_thread.start()
        time.sleep(0.2)
        check(not second_lease_entered.is_set(), "same-process second thread bypassed the cache lease")
        release_first_lease.set()
        first_lease_thread.join(timeout=5)
        second_lease_thread.join(timeout=5)
        check(second_lease_entered.is_set(), "same-process second cache lease did not resume")

        cache_unavailable_output = io.StringIO()
        with (
            mock.patch.object(
                manager._provider_cache,
                "status",
                side_effect=PermissionError("cache operation lease is already held"),
            ),
            contextlib.redirect_stdout(cache_unavailable_output),
        ):
            cache_unavailable_exit = manager.main(
                [
                    "cache-status",
                    "--cache-root",
                    str(controlled_cache),
                    "--format",
                    "json",
                ]
            )
        cache_unavailable = json.loads(cache_unavailable_output.getvalue())
        check(
            cache_unavailable_exit == 1
            and cache_unavailable
            == {
                "status": "unavailable",
                "operation": "cache-status",
                "phase": "cache-operation-lease",
                "reason": "cache operation lease is already held",
            },
            "cache lease contention did not return a structured unavailable result",
        )

        # The public operations, not just the lease helper, must hold the same
        # lease for their complete verify/copy/publish lifecycle.
        operation_inactive_root = root / "cache-operation-inactive-root"
        operation_inactive_root.mkdir()

        def assert_public_operation_blocks_prune(
            label: str,
            hook_name: str,
            operation: object,
        ) -> None:
            entered = threading.Event()
            release = threading.Event()
            operation_done = threading.Event()
            prune_done = threading.Event()
            errors: list[BaseException] = []
            original_hook = getattr(manager._provider_cache, hook_name)

            def blocking_hook(*args: object, **kwargs: object) -> object:
                entered.set()
                if not release.wait(timeout=10):
                    raise AssertionError(f"{label} lease test timed out")
                return original_hook(*args, **kwargs)

            def run_operation() -> None:
                try:
                    operation()
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    operation_done.set()

            def run_prune() -> None:
                try:
                    manager._provider_cache.prune(controlled_cache, cache_lock, [operation_inactive_root])
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    prune_done.set()

            with mock.patch.object(manager._provider_cache, hook_name, blocking_hook):
                operation_thread = threading.Thread(target=run_operation, daemon=True)
                prune_thread = threading.Thread(target=run_prune, daemon=True)
                operation_thread.start()
                check(entered.wait(timeout=5), f"{label} did not reach its in-lease hook")
                prune_thread.start()
                time.sleep(0.2)
                check(not prune_done.is_set(), f"prune entered concurrently with public {label}")
                release.set()
                operation_thread.join(timeout=20)
                prune_thread.join(timeout=20)
            check(operation_done.is_set() and prune_done.is_set(), f"{label}/prune lease test did not finish")
            check(not errors, f"{label}/prune lease test failed: {errors}")

        assert_public_operation_blocks_prune(
            "prepare",
            "_source_files",
            lambda: manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock),
        )
        materialized_lease_view = root / "cache-materialize-lease-view"
        assert_public_operation_blocks_prune(
            "materialize",
            "materialization_expected_files",
            lambda: manager._provider_cache.materialize(controlled_cache, cache_lock, materialized_lease_view),
        )
        check(materialized_lease_view.is_dir(), "materialize lease test did not publish its view")
        cases += 1

        prune_state_driver = root / "cache-prune-state-interrupt.py"
        prune_state_driver.write_text(
            "import json,sys\n"
            "from pathlib import Path\n"
            "sys.path.insert(0,sys.argv[1])\n"
            "import provider_cache as cache\n"
            "lock=json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))\n"
            "cache.prune(Path(sys.argv[3]),lock,[Path(sys.argv[4])])\n",
            encoding="utf-8",
        )
        for prune_pause in (
            "cache-prune-manifest-intent-prepared",
            "cache-prune-manifest-slot-published",
            "cache-prune-manifest-published",
            "cache-prune-object-removed",
        ):
            prune_state_root = root / prune_pause
            prune_state_flat = prune_state_root / "flat"
            prune_state_cache = prune_state_root / "cache"
            prune_state_inactive = prune_state_root / "inactive"
            prune_state_flat.mkdir(parents=True)
            prune_state_inactive.mkdir()
            prune_state_artifact = prune_state_flat / "demo.bin"
            prune_state_a = b"cache-prune-generation-a\n"
            prune_state_b = b"cache-prune-generation-b\n"

            def prune_state_lock(payload: bytes) -> dict[str, object]:
                digest = hashlib.sha256(payload).hexdigest()
                return {
                    "providers": [
                        {
                            "id": "demo",
                            "artifact_filename": "demo.bin",
                            "artifact_size_bytes": len(payload),
                            "artifact_sha256_or_registry_integrity": f"sha256:{digest}",
                        }
                    ]
                }

            prune_state_artifact.write_bytes(prune_state_a)
            manager._provider_cache.prepare_from_flat(
                prune_state_cache,
                prune_state_flat,
                prune_state_lock(prune_state_a),
            )
            prune_state_artifact.write_bytes(prune_state_b)
            prune_state_active_lock = prune_state_lock(prune_state_b)
            manager._provider_cache.prepare_from_flat(
                prune_state_cache,
                prune_state_flat,
                prune_state_active_lock,
            )
            prune_state_lock_path = prune_state_root / "lock.json"
            prune_state_lock_path.write_text(json.dumps(prune_state_active_lock), encoding="utf-8")
            prune_state_ready = prune_state_root / "ready.json"
            child_environment = dict(os.environ)
            child_environment.update(
                {
                    "WUYONG_PROVIDER_TEST_MODE": "1",
                    "WUYONG_PROVIDER_TEST_PAUSE_AT": prune_pause,
                    "WUYONG_PROVIDER_TEST_PAUSE_FILE": str(prune_state_ready),
                }
            )
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    str(prune_state_driver),
                    str(manager.ROOT / "scripts"),
                    str(prune_state_lock_path),
                    str(prune_state_cache),
                    str(prune_state_inactive),
                ],
                cwd=manager.ROOT,
                env=child_environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not prune_state_ready.is_file() and child.poll() is None:
                time.sleep(0.05)
            check(
                prune_state_ready.is_file() and child.poll() is None,
                f"cache prune child did not reach {prune_pause}",
            )
            child.kill()
            child.communicate(timeout=30)
            with mock.patch.object(manager._provider_cache, "_utc_now", return_value="2099-12-31T23:59:59Z"):
                recovered_prune = manager._provider_cache.prune(
                    prune_state_cache,
                    prune_state_active_lock,
                    [prune_state_inactive],
                )
            recovered_manifest = manager._provider_cache.load_and_verify(
                prune_state_cache,
                prune_state_active_lock,
            )
            recovered_owner = manager._provider_cache._cache_owner(prune_state_cache, create=False)
            check(
                recovered_prune["status"] == "pruned"
                and not recovered_manifest["retired_index"]
                and not recovered_owner["prune_intents"]
                and recovered_owner.get("manifest_publish_intent") is None,
                f"cache prune did not reconcile {prune_pause}",
            )
        cases += 1

        cache_manifest = manager._provider_cache.load_and_verify(controlled_cache, cache_lock)
        for provider_id in ("graphify", "code-review-graph"):
            requirements_row = cache_manifest["logical_index"][
                f"python-requirements/requirements.{provider_id}.txt"
            ]
            trusted_requirements = (
                cache_contract_repository
                / "external-projects"
                / "locks"
                / provider_id
                / "requirements.locked.txt"
            )
            check(
                requirements_row["object_sha256"]
                == hashlib.sha256(trusted_requirements.read_bytes()).hexdigest(),
                f"flat cache self-declared requirements replaced the trusted projection: {provider_id}",
            )
        check(cache_manifest["logical_bytes"] > cache_manifest["content_bytes"], "equal cache content was not deduplicated")
        check(
            all(row.get("verified_at") for row in cache_manifest["objects"])
            and cache_manifest["owners"]
            and cache_manifest["references"],
            "cache ownership/reference/verification metadata is incomplete",
        )
        check(not any("uv-install-cache" in row["logical_path"] for row in cache_manifest["objects"]), "temporary uv install cache was imported")
        manifest_path = active_cache_manifest_path(controlled_cache)
        original_manifest = manifest_path.read_bytes()
        flat_requirement = flat_cache / "requirements.graphify.txt"
        saved_flat_requirement = flat_requirement.read_bytes()
        flat_requirement.write_text(
            "forged-dependency==9.9 \\\n    --hash=sha256:"
            + hashlib.sha256(dependency.read_bytes()).hexdigest()
            + "\n",
            encoding="utf-8",
        )
        try:
            manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
        except manager._provider_cache.CacheError as exc:
            check("do not match the checked-in" in str(exc), "self-declared flat requirements failed for the wrong reason")
        else:
            raise AssertionError("self-declared flat requirements were accepted")
        check(manifest_path.read_bytes() == original_manifest, "rejected flat requirements changed the active manifest")
        flat_requirement.unlink()
        try:
            manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
        except manager._provider_cache.CacheError as exc:
            check("missing frozen requirements" in str(exc), "missing flat requirements failed for the wrong reason")
        else:
            raise AssertionError("missing flat requirements were accepted")
        check(manifest_path.read_bytes() == original_manifest, "missing flat requirements changed the active manifest")
        flat_requirement.write_bytes(saved_flat_requirement)
        # A legacy/self-signed manifest without the prior durable deletion
        # inventory may reuse no deletion authority, even when its own digest
        # is recomputed and every content object still exists.  Slot generation
        # is transport metadata, stripped by the real manifest loader before
        # semantic digest validation; it must not mask this ownership test.
        migratable = json.loads(original_manifest)
        migratable.pop("owned_objects")
        migratable["manifest_digest"] = manager._provider_cache._canonical_digest(
            {key: value for key, value in migratable.items() if key not in {"manifest_digest", "cache_state_generation"}}
        )
        manifest_path.write_text(json.dumps(migratable, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        rejected_cache_identity = manager._tree_cleanup_identity(controlled_cache)
        try:
            try:
                manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
            except manager._provider_cache.CacheError as exc:
                check(str(exc) == "existing controlled cache deletion authority is malformed", "legacy manifest without durable ownership failed for the wrong reason")
            else:
                raise AssertionError("legacy manifest without durable ownership granted cache deletion authority")
            check(manager._tree_cleanup_identity(controlled_cache) == rejected_cache_identity, "rejected legacy manifest changed cache objects, state or ownership")
        finally:
            manifest_path.write_bytes(original_manifest)
        check(manager._provider_cache.load_and_verify(controlled_cache, cache_lock)["manifest_digest"] == json.loads(original_manifest)["manifest_digest"], "restoring legacy-manifest fixture did not recover the original usable cache")
        forged = json.loads(original_manifest)
        forged["owners"] = [{"kind": "provider-lock", "lock_digest": "sha256:" + "0" * 64}]
        forged["manifest_digest"] = manager._provider_cache._canonical_digest(
            {key: value for key, value in forged.items() if key not in {"manifest_digest", "cache_state_generation"}}
        )
        manifest_path.write_text(json.dumps(forged, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        rejected_owner_identity = manager._tree_cleanup_identity(controlled_cache)
        try:
            try:
                manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
            except manager._provider_cache.CacheError as exc:
                check(str(exc) == "existing controlled cache manifest identity cannot be proven", "forged previous cache manifest failed for the wrong reason")
            else:
                raise AssertionError("forged previous cache manifest expanded deletion authority")
            check(manager._tree_cleanup_identity(controlled_cache) == rejected_owner_identity, "rejected owner forgery changed cache objects, state or ownership")
        finally:
            manifest_path.write_bytes(original_manifest)
        check(manager._provider_cache.load_and_verify(controlled_cache, cache_lock)["manifest_digest"] == json.loads(original_manifest)["manifest_digest"], "restoring owner-forgery fixture did not recover the original usable cache")
        dependency_hidden = dependency.with_suffix(".missing")
        os.replace(dependency, dependency_hidden)
        try:
            manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
        except manager._provider_cache.CacheError as exc:
            check("frozen Python artifact" in str(exc), "partial Python flat cache failed for the wrong reason")
        else:
            raise AssertionError("partial Python flat cache published a manifest")
        check(manifest_path.read_bytes() == original_manifest, "failed Python cache prepare changed the active manifest")
        os.replace(dependency_hidden, dependency)
        npm_object = npm_cache / npm_hex[4:]
        npm_hidden = npm_object.with_suffix(".missing")
        os.replace(npm_object, npm_hidden)
        try:
            manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
        except manager._provider_cache.CacheError as exc:
            check("CodeGraph npm object" in str(exc), "partial npm flat cache failed for the wrong reason")
        else:
            raise AssertionError("partial npm flat cache published a manifest")
        check(manifest_path.read_bytes() == original_manifest, "failed npm cache prepare changed the active manifest")
        os.replace(npm_hidden, npm_object)
        view_one = root / "cache-view-one"
        view_two = root / "cache-view-two"
        manager._provider_cache.materialize(controlled_cache, cache_lock, view_one)
        view_two_report = manager._provider_cache.materialize(controlled_cache, cache_lock, view_two)
        check(manager._tree_identity(view_one) == manager._tree_identity(view_two), "offline cache views are not reproducible")
        replacement_relative = next(iter(view_two_report["file_identities"]))
        replacement_path = view_two / Path(replacement_relative)
        moved_known_path = root / "known-materialized-file"
        replacement_bytes = replacement_path.read_bytes()
        replacement_path.rename(moved_known_path)
        replacement_path.write_bytes(replacement_bytes)
        replacement_cleanup = manager._provider_cache.remove_materialization_view_if_exact(
            view_two,
            manager._provider_cache.materialization_expected_files(
                manager._provider_cache.load_and_verify(controlled_cache, cache_lock)
            ),
            {key: tuple(value) for key, value in view_two_report["directory_identities"].items()},
            {key: tuple(value) for key, value in view_two_report["file_identities"].items()},
        )
        check(
            replacement_cleanup is False
            and replacement_path.read_bytes() == replacement_bytes
            and moved_known_path.is_file(),
            "same-content cache-view replacement was deleted as the original materialized object",
        )
        replacement_path.unlink()
        moved_known_path.rename(replacement_path)
        cache_final_state_root = root / "cache-final-state"
        cache_final_state_root.mkdir()
        cache_final_view = cache_final_state_root / "cache-view"
        os.rename(view_two, cache_final_view)
        final_state_manifest = manager._provider_cache.load_and_verify(controlled_cache, cache_lock)
        final_state_marker = {
            "transaction_id": "1" * 32,
            "state": "cache-materialized",
            "cache_materialization": {
                "nonce": "1" * 32,
                "destination": str(cache_final_view),
                "staging_parent": str(cache_final_state_root / "cache-view-stage"),
                "lock_digest": manager._canonical_digest(cache_lock),
                "cache_root": str(final_state_manifest["cache_root"]),
                "cache_id": str(final_state_manifest["cache_id"]),
                "manifest_digest": str(final_state_manifest["manifest_digest"]),
                "directory_identities": view_two_report["directory_identities"],
                "file_identities": view_two_report["file_identities"],
            },
        }
        manager._validate_transaction_cache_stage(cache_final_state_root, final_state_marker, cache_lock)
        final_state_row = next(path for path in cache_final_view.rglob("*") if path.is_file())
        final_state_bytes = final_state_row.read_bytes()
        final_state_row.write_bytes(b"changed-final-cache-view\n")
        try:
            manager._validate_transaction_cache_stage(cache_final_state_root, final_state_marker, cache_lock)
        except manager.ProviderError as exc:
            check("incomplete or changed" in str(exc), "changed final cache view failed for the wrong reason")
        else:
            raise AssertionError("changed final cache view was accepted as cache-materialized")
        final_state_row.write_bytes(final_state_bytes)
        identity_mismatch_destination = root / "cache-view-identity-mismatch"
        try:
            manager._provider_cache.materialize(
                controlled_cache,
                cache_lock,
                identity_mismatch_destination,
                expected_cache_id="0" * 32,
                expected_manifest_digest=str(cache_manifest["manifest_digest"]),
            )
        except manager._provider_cache.CacheError as exc:
            check("identity changed" in str(exc), "cache A/B identity mismatch failed for the wrong reason")
        else:
            raise AssertionError("cache materialization accepted a preflight/materialization identity mismatch")
        check(not identity_mismatch_destination.exists(), "cache identity mismatch wrote its destination")
        check_cache_materialization_rejected_claim(root, controlled_cache, cache_lock)
        if os.name == "nt":
            nested_race_destination = root / "cache-view-nested-race"
            nested_race_outside = root / "cache-view-nested-race-outside"
            nested_race_outside.mkdir()
            nested_race_sentinel = nested_race_outside / "sentinel.bin"
            nested_race_sentinel.write_bytes(b"nested-outside-must-not-change\n")
            original_path_open = Path.open
            nested_replacement_observation: list[str] = []

            def open_after_nested_replacement(path: Path, mode: str = "r", *args: object, **kwargs: object):
                if (
                    mode == "xb"
                    and "npm-cache" in path.parts
                    and not nested_replacement_observation
                ):
                    try:
                        path.parent.rmdir()
                        os.symlink(nested_race_outside, path.parent, target_is_directory=True)
                        nested_replacement_observation.append("replaced")
                    except OSError:
                        nested_replacement_observation.append("blocked-by-directory-pin")
                return original_path_open(path, mode, *args, **kwargs)

            with mock.patch.object(Path, "open", new=open_after_nested_replacement):
                try:
                    manager._provider_cache.materialize(
                        controlled_cache,
                        cache_lock,
                        nested_race_destination,
                    )
                except (manager._provider_cache.CacheError, OSError):
                    pass
            check(nested_replacement_observation, "nested cache parent replacement was not attempted")
            check(
                nested_replacement_observation == ["blocked-by-directory-pin"],
                "nested cache parent was replaceable while a file was being materialized",
            )
            check(
                nested_race_sentinel.read_bytes() == b"nested-outside-must-not-change\n"
                and {child.name for child in nested_race_outside.iterdir()} == {"sentinel.bin"},
                "cache materialization wrote through a replaced nested parent",
            )
            handle_delete_file = root / "handle-delete-known.bin"
            handle_delete_moved = root / "handle-delete-opened.bin"
            known_delete_bytes = b"known-opened-object\n"
            unknown_delete_bytes = b"unknown-same-name-object\n"
            handle_delete_file.write_bytes(known_delete_bytes)
            real_sha256 = hashlib.sha256

            class ReplacingDigest:
                def __init__(self, *args: object, **kwargs: object) -> None:
                    self._digest = real_sha256(*args, **kwargs)

                def update(self, data: bytes) -> None:
                    self._digest.update(data)

                def hexdigest(self) -> str:
                    value = self._digest.hexdigest()
                    handle_delete_file.rename(handle_delete_moved)
                    handle_delete_file.write_bytes(unknown_delete_bytes)
                    return value

            with mock.patch.object(manager._provider_cache.hashlib, "sha256", ReplacingDigest):
                removed_exact = manager._provider_cache.delete_regular_file_if_exact(
                    handle_delete_file,
                    expected_bytes=len(known_delete_bytes),
                    expected_sha256=real_sha256(known_delete_bytes).hexdigest(),
                )
            check(removed_exact, "opened known cache file was not deleted by exact handle")
            check(
                handle_delete_file.read_bytes() == unknown_delete_bytes and not handle_delete_moved.exists(),
                "same-name unknown replacement was deleted instead of the exact opened file",
            )
        check_cache_materialization_file_loss(root, controlled_cache, cache_lock)

        first_row = cache_manifest["objects"][0]
        first_digest = str(first_row["object_sha256"])
        first_object = controlled_cache / "objects" / "sha256" / first_digest[:2] / first_digest
        saved_object = first_object.read_bytes()
        first_object.write_bytes(b"corrupt")
        try:
            manager._provider_cache.load_and_verify(controlled_cache, cache_lock)
        except manager._provider_cache.CacheError as exc:
            check("content mismatch" in str(exc), "corrupt cache object failed for the wrong reason")
        else:
            raise AssertionError("corrupt controlled cache object was accepted")
        first_object.write_bytes(saved_object)
        missing_object = first_object.with_suffix(".missing")
        os.replace(first_object, missing_object)
        try:
            manager._provider_cache.load_and_verify(controlled_cache, cache_lock)
        except manager._provider_cache.CacheError:
            pass
        else:
            raise AssertionError("missing controlled cache object was accepted")
        os.replace(missing_object, first_object)

        dependency_row = next(row for row in cache_manifest["objects"] if row.get("role") == "python-dependency")
        dependency_digest = str(dependency_row["object_sha256"])
        dependency_object = controlled_cache / "objects" / "sha256" / dependency_digest[:2] / dependency_digest
        dependency_missing = dependency_object.with_suffix(".missing")
        os.replace(dependency_object, dependency_missing)
        try:
            manager._provider_cache.load_and_verify(controlled_cache, cache_lock)
        except manager._provider_cache.CacheError:
            pass
        else:
            raise AssertionError("partial frozen dependency cache was accepted")
        os.replace(dependency_missing, dependency_object)

        # Merely inserting a self-hashed digest in owned_objects must not
        # grant deletion authority over an otherwise unknown CAS object.
        owned_manifest_path = active_cache_manifest_path(controlled_cache)
        owned_manifest_original = owned_manifest_path.read_bytes()
        owned_manifest = json.loads(owned_manifest_path.read_text(encoding="utf-8"))
        unknown = controlled_cache / "objects" / "sha256" / "unknown-user-file.bin"
        unknown.write_bytes(b"unknown\n")
        unknown_content = b"unknown-but-correctly-content-addressed\n"
        unknown_digest = hashlib.sha256(unknown_content).hexdigest()
        unknown_digest_path = controlled_cache / "objects" / "sha256" / unknown_digest[:2] / unknown_digest
        unknown_digest_path.parent.mkdir(parents=True, exist_ok=True)
        unknown_digest_path.write_bytes(unknown_content)
        owned_manifest["owned_objects"] = sorted(set(owned_manifest["owned_objects"]) | {unknown_digest})
        owned_manifest["manifest_digest"] = manager._provider_cache._canonical_digest(
            {key: value for key, value in owned_manifest.items() if key not in {"manifest_digest", "cache_state_generation"}}
        )
        owned_manifest_path.write_text(json.dumps(owned_manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        malicious_cache_identity = manager._tree_cleanup_identity(controlled_cache)
        try:
            malicious_prune = manager._provider_cache.prune(controlled_cache, cache_lock, [])
            check(malicious_prune["removed_objects"] == 0, "bare owned digest granted cache deletion authority")
            check(unknown_digest_path.read_bytes() == unknown_content, "malicious manifest deleted an unknown CAS object")
            check(manager._tree_cleanup_identity(controlled_cache) == malicious_cache_identity, "untrusted ownership metadata changed cache state during protected prune")
        finally:
            owned_manifest_path.write_bytes(owned_manifest_original)
        check(manager._provider_cache.load_and_verify(controlled_cache, cache_lock)["manifest_digest"] == json.loads(owned_manifest_original)["manifest_digest"], "restoring bare-ownership fixture did not recover the original usable cache")

        # A later verified prepare is the only operation that can retire a
        # formerly referenced object and create the matching structured row
        # plus durable object-owner sidecar used by prune.
        retired_digest = hashlib.sha256(retired_dependency.read_bytes()).hexdigest()
        retired_dependency.unlink()
        retirement_prepare = manager._provider_cache.prepare_from_flat(controlled_cache, flat_cache, cache_lock)
        check(retirement_prepare["misses"] == 0, "cache retirement unexpectedly copied new content")
        retired_manifest = manager._provider_cache.load_and_verify(controlled_cache, cache_lock)
        check(retired_digest in retired_manifest["retired_index"], "verified prepare did not record retired cache ownership")
        retired_object = controlled_cache / "objects" / "sha256" / retired_digest[:2] / retired_digest
        active_root = root / "active-cache-install"
        active_runtime = active_root / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST
        active_runtime.parent.mkdir(parents=True)
        active_runtime.write_text(
            json.dumps(
                {
                    "schema_version": "wuyong-provider-runtime/v1",
                    "installation_id": "cache-active-fixture",
                    "lock_digest": manager._provider_cache.lock_digest(cache_lock),
                    "providers": [
                        {
                            "id": row["id"],
                            **({"active_version": row["version"]} if isinstance(row.get("version"), str) else {}),
                        }
                        for row in cache_lock["providers"]
                    ],
                }
            ),
            encoding="utf-8",
        )
        active_receipt = active_runtime.parent / manager.INSTALL_RECEIPT
        active_receipt.write_text(
            json.dumps(
                {
                    "schema_version": "wuyong-provider-install-receipt/v1",
                    "status": "success",
                    "installation_id": "cache-active-fixture",
                    "providers": [
                        {
                            "id": row["id"],
                            **({"active_version": row["version"]} if isinstance(row.get("version"), str) else {}),
                        }
                        for row in cache_lock["providers"]
                    ],
                }
            ),
            encoding="utf-8",
        )
        protected_prune = manager._provider_cache.prune(controlled_cache, cache_lock, [active_root])
        check(protected_prune["active_reference"] and retired_object.is_file(), "active cache object was pruned")
        active_receipt_bytes = active_receipt.read_bytes()
        canonical_active_receipt = json.loads(active_receipt_bytes)
        check("lock_digest" not in canonical_active_receipt and protected_prune["status"] == "protected-active", "canonical v1 receipt without top-level Lock digest was not protected")
        protected_cache_identity = manager._tree_cleanup_identity(controlled_cache)
        consistent_digest_receipt = dict(canonical_active_receipt, lock_digest=manager._provider_cache.lock_digest(cache_lock))
        active_receipt.write_text(json.dumps(consistent_digest_receipt), encoding="utf-8")
        consistent_prune = manager._provider_cache.prune(controlled_cache, cache_lock, [active_root])
        check(consistent_prune["status"] == "protected-active" and consistent_prune["active_reference"] is True, "consistent optional receipt digest was not protected")
        for field, value in (
            ("lock_digest", None), ("lock_digest", "sha256:" + "0" * 64),
            ("schema_version", "unexpected/v1"), ("status", "failed"),
            ("installation_id", "different-installation"),
        ):
            invalid_receipt = dict(canonical_active_receipt, **{field: value})
            active_receipt.write_text(json.dumps(invalid_receipt), encoding="utf-8")
            invalid_prune = manager._provider_cache.prune(controlled_cache, cache_lock, [active_root])
            check(invalid_prune["status"] == "protected-ambiguous-active" and invalid_prune["active_reference"] is False, f"inconsistent active receipt {field} was accepted")
            check(manager._tree_cleanup_identity(controlled_cache) == protected_cache_identity, "invalid active receipt changed cache objects or ownership")
        active_receipt.write_bytes(active_receipt_bytes)
        malformed_active_receipt = json.loads(active_receipt_bytes)
        malformed_active_receipt["providers"].append(dict(malformed_active_receipt["providers"][0]))
        active_receipt.write_text(json.dumps(malformed_active_receipt), encoding="utf-8")
        malformed_active_prune = manager._provider_cache.prune(controlled_cache, cache_lock, [active_root])
        check(
            malformed_active_prune["status"] == "protected-ambiguous-active" and retired_object.is_file(),
            "duplicate active receipt Provider row did not preserve retired cache objects",
        )
        active_receipt.write_bytes(active_receipt_bytes)
        active_runtime.unlink()
        active_receipt.unlink()
        cache_interrupt_lock = root / "cache-materialization-lock.json"
        cache_interrupt_lock.write_text(json.dumps(cache_lock), encoding="utf-8")
        prune_interrupt_driver = root / "cache-prune-interrupt.py"
        prune_interrupt_driver.write_text(
            "import json,sys\n"
            "from pathlib import Path\n"
            "scripts=Path(sys.argv[1]); sys.path.insert(0,str(scripts))\n"
            "import provider_cache as cache\n"
            "cache.REPOSITORY_ROOT=Path(sys.argv[2])\n"
            "lock=json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))\n"
            "cache.prune(Path(sys.argv[4]),lock,[Path(sys.argv[5])])\n",
            encoding="utf-8",
        )
        prune_interrupt_ready = root / "cache-prune-ready.json"
        prune_interrupt_environment = dict(os.environ)
        prune_interrupt_environment.update(
            {
                "WUYONG_PROVIDER_TEST_MODE": "1",
                "WUYONG_PROVIDER_TEST_PAUSE_AT": "cache-prune-object-removed",
                "WUYONG_PROVIDER_TEST_PAUSE_FILE": str(prune_interrupt_ready),
            }
        )
        prune_interrupt_process = subprocess.Popen(
            [
                sys.executable,
                "-B",
                str(prune_interrupt_driver),
                str(manager.ROOT / "scripts"),
                str(cache_contract_repository),
                str(cache_interrupt_lock),
                str(controlled_cache),
                str(active_root),
            ],
            cwd=manager.ROOT,
            env=prune_interrupt_environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 60
        while (
            time.monotonic() < deadline
            and not prune_interrupt_ready.is_file()
            and prune_interrupt_process.poll() is None
        ):
            time.sleep(0.1)
        check(
            prune_interrupt_ready.is_file() and prune_interrupt_process.poll() is None,
            "cache prune child did not reach its durable object-removed interruption point",
        )
        prune_interrupt_process.kill()
        prune_interrupt_process.communicate(timeout=30)
        check(not retired_object.exists(), "interrupted prune did not remove its proven retired object")
        pruned = manager._provider_cache.prune(controlled_cache, cache_lock, [active_root])
        check(
            pruned["status"] == "pruned" and pruned["removed_objects"] == 0 and not retired_object.exists(),
            "interrupted prepare-time proven retirement did not reconcile idempotently",
        )
        check(
            not manager._provider_cache._cache_owner(controlled_cache, create=False).get("prune_intents"),
            "reconciled cache prune left its durable intent active",
        )
        check(unknown.read_bytes() == b"unknown\n", "unknown cache file was pruned")
        check(unknown_digest_path.read_bytes() == unknown_content, "unknown content-addressed cache object was pruned")
        cache_interrupt_target = root / "cache-materialization-interrupt-target"
        cache_interrupt_driver = root / "cache-materialization-interrupt.py"
        cache_interrupt_driver.write_text(
            "import json,sys\n"
            "from pathlib import Path\n"
            "scripts=Path(sys.argv[1]); sys.path.insert(0,str(scripts))\n"
            "import provider_manager as pm\n"
            "pm._provider_cache.REPOSITORY_ROOT=Path(sys.argv[2])\n"
            "lock=json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))\n"
            "transaction=pm.InstallTransaction(Path(sys.argv[4]),{},lock,{},[],[])\n"
            "transaction.begin()\n"
            "transaction.stage_providers(None,Path(sys.argv[5]),Path(sys.executable))\n",
            encoding="utf-8",
        )
        cache_interrupt_ready = root / "cache-materialization-ready.json"
        cache_interrupt_environment = dict(os.environ)
        cache_interrupt_environment.update(
            {
                "WUYONG_PROVIDER_TEST_MODE": "1",
                "WUYONG_PROVIDER_TEST_PAUSE_AT": "cache-materialization-staged",
                "WUYONG_PROVIDER_TEST_PAUSE_FILE": str(cache_interrupt_ready),
            }
        )
        cache_interrupt_process = subprocess.Popen(
            [
                sys.executable,
                "-B",
                str(cache_interrupt_driver),
                str(manager.ROOT / "scripts"),
                str(cache_contract_repository),
                str(cache_interrupt_lock),
                str(cache_interrupt_target),
                str(controlled_cache),
            ],
            cwd=manager.ROOT,
            env=cache_interrupt_environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 60
        while (
            time.monotonic() < deadline
            and not cache_interrupt_ready.is_file()
            and cache_interrupt_process.poll() is None
        ):
            time.sleep(0.1)
        check(
            cache_interrupt_ready.is_file() and cache_interrupt_process.poll() is None,
            "cache materialization child did not reach its durable interruption point",
        )
        cache_interrupt_process.kill()
        cache_interrupt_process.communicate(timeout=30)
        check(cache_interrupt_process.returncode != 0, "cache materialization interruption child returned success")
        cache_stage = next(
            (cache_interrupt_target / manager.MANAGED_DIRECTORY).glob(".transaction-*/cache-view-stage")
        )
        cache_transaction_root = cache_stage.parent
        cache_marker_path = cache_transaction_root / manager.TRANSACTION_MARKER
        cache_marker = manager._load_json(cache_marker_path, "interrupted cache materialization journal")
        staged_cache_identity = manager._tree_cleanup_identity(cache_transaction_root)
        staged_cache_report = manager._validate_transaction_cache_stage(cache_transaction_root, cache_marker, cache_lock)
        check(staged_cache_report["record"]["nonce"] == cache_marker["transaction_id"] and staged_cache_report["expected_files"], "canonical staged cache fixture did not establish valid ownership")
        check(not (cache_transaction_root / "cache-view").exists(), "staged cache fixture unexpectedly published its final view")
        for cleanup_state in ("rollback-cleanup-ready", "recovery-cleanup-ready", "cleanup-started"):
            cleanup_marker = dict(cache_marker, state=cleanup_state)
            cleanup_stage = manager._validate_transaction_cache_stage(cache_transaction_root, cleanup_marker, cache_lock, allow_cleanup_progress=cleanup_state == "cleanup-started")
            check(cleanup_stage["expected_files"] == staged_cache_report["expected_files"], "cleanup state lost the exact unpublished cache stage")
        for final_field in ("directory_identities", "file_identities"):
            for final_value in (None, {}):
                claimed_final = dict(cache_marker, state="cleanup-started")
                claimed_final["cache_materialization"] = dict(cache_marker["cache_materialization"], **{final_field: final_value})
                try:
                    manager._validate_transaction_cache_stage(cache_transaction_root, claimed_final, cache_lock, allow_cleanup_progress=True)
                except manager.ProviderError as exc:
                    check(str(exc) == "Provider transaction cache materialization state does not match its final view", "explicit final-view identity failed at an unrelated boundary")
                else:
                    raise AssertionError("explicit null/empty final-view identity was treated as unpublished")
        unregistered_cache_marker = dict(cache_marker)
        unregistered_cache_marker.pop("cache_materialization", None)
        try:
            manager._validate_transaction_cache_stage(
                cache_transaction_root,
                unregistered_cache_marker,
                cache_lock,
            )
        except manager.ProviderError as exc:
            check("unregistered" in str(exc), "unregistered cache final/stage payload failed for the wrong reason")
        else:
            raise AssertionError("cache payload without a durable materialization record was accepted")
        materialized_without_final = dict(cache_marker)
        materialized_without_final["state"] = "cache-materialized"
        try:
            manager._validate_transaction_cache_stage(
                cache_transaction_root,
                materialized_without_final,
                cache_lock,
            )
        except manager.ProviderError as exc:
            check(str(exc) == "Provider transaction cache materialization state does not match its final view", "cache-materialized state without final view failed for the wrong reason")
        else:
            raise AssertionError("cache-materialized state without a final exact view was accepted")
        check(manager._tree_cleanup_identity(cache_transaction_root) == staged_cache_identity, "rejected cache state changed its stage, journal or unknown objects")
        check(
            manager._provider_cache.materialization_stage_is_owned(
                cache_stage,
                destination=cache_stage.parent / "cache-view",
                nonce=cache_marker["transaction_id"][:-1] + ("0" if cache_marker["transaction_id"][-1] != "0" else "1"),
                lock_digest_value=manager._canonical_digest(cache_lock),
                expected_files=manager._provider_cache.materialization_expected_files(retired_manifest),
                expected_staging_parent_identity=tuple(
                    cache_marker["cache_materialization"]["staging_parent_identity"]
                ),
                expected_directory_identities={
                    key: tuple(value)
                    for key, value in cache_marker["cache_materialization"][
                        "candidate_directory_identities"
                    ].items()
                },
                expected_file_identities={
                    key: tuple(value)
                    for key, value in cache_marker["cache_materialization"]["candidate_file_identities"].items()
                },
            )
            is False,
            "cache stage accepted an intentionally wrong transaction nonce",
        )
        cache_candidate = next(cache_stage.iterdir())
        cache_unknown_transaction_file = cache_transaction_root / "s" / "unknown-user-sentinel.bin"
        cache_unknown_transaction_file.write_bytes(b"preserve-unknown-transaction-content\n")
        unknown_transaction_identity = manager._tree_cleanup_identity(cache_transaction_root)
        try:
            manager._restore_interrupted_installation(
                cache_interrupt_target,
                catalog={},
                lock=cache_lock,
                compatibility={},
                specs=[],
                skills=[],
            )
        except manager.ProviderError as exc:
            check(str(exc) == "Provider staging contains unknown residual entries; preserved", "unknown nested transaction file failed for the wrong reason")
        else:
            raise AssertionError("unknown nested transaction file was deleted during recovery")
        check(
            cache_unknown_transaction_file.read_bytes() == b"preserve-unknown-transaction-content\n",
            "unknown nested transaction file was not preserved",
        )
        check(manager._tree_cleanup_identity(cache_transaction_root) == unknown_transaction_identity, "unknown Provider-stage rejection changed the transaction or cache stage")
        cache_unknown_transaction_file.unlink()
        cache_unknown_file = cache_candidate / "unknown-user-sentinel.bin"
        cache_unknown_file.write_bytes(b"preserve-unknown\n")
        try:
            manager._restore_interrupted_installation(
                cache_interrupt_target,
                catalog={},
                lock=cache_lock,
                compatibility={},
                specs=[],
                skills=[],
            )
        except manager.ProviderError as exc:
            check("ownership cannot be proven" in str(exc), "unknown cache stage file failed for the wrong reason")
        else:
            raise AssertionError("unknown cache stage file was deleted during recovery")
        check(cache_unknown_file.read_bytes() == b"preserve-unknown\n", "unknown cache stage file was not preserved")
        cache_unknown_file.unlink()
        cache_unknown_directory = cache_candidate / "unknown-user-directory"
        cache_unknown_directory.mkdir()
        try:
            manager._restore_interrupted_installation(
                cache_interrupt_target,
                catalog={},
                lock=cache_lock,
                compatibility={},
                specs=[],
                skills=[],
            )
        except manager.ProviderError as exc:
            check("ownership cannot be proven" in str(exc), "unknown cache stage directory failed for the wrong reason")
        else:
            raise AssertionError("unknown cache stage directory was deleted during recovery")
        check(cache_unknown_directory.is_dir(), "unknown cache stage directory was not preserved")
        cache_unknown_directory.rmdir()
        cache_known_file = next(path for path in cache_candidate.rglob("*") if path.is_file())
        cache_known_bytes = cache_known_file.read_bytes()
        cache_known_file.write_bytes(b"tampered-known-cache-file\n")
        try:
            manager._restore_interrupted_installation(
                cache_interrupt_target,
                catalog={},
                lock=cache_lock,
                compatibility={},
                specs=[],
                skills=[],
            )
        except manager.ProviderError as exc:
            check("ownership cannot be proven" in str(exc), "tampered cache stage file failed for the wrong reason")
        else:
            raise AssertionError("tampered cache stage file was deleted during recovery")
        check(cache_known_file.read_bytes() == b"tampered-known-cache-file\n", "tampered cache stage file was not preserved")
        cache_known_file.write_bytes(cache_known_bytes)
        held_cache_file = root / "held-known-cache-stage-file"
        cache_known_file.rename(held_cache_file)
        cache_known_file.write_bytes(cache_known_bytes)
        try:
            try:
                manager._restore_interrupted_installation(cache_interrupt_target, catalog={}, lock=cache_lock, compatibility={}, specs=[], skills=[])
            except manager.ProviderError as exc:
                check("ownership cannot be proven" in str(exc), "same-content cache file replacement failed for the wrong reason")
            else:
                raise AssertionError("same-content replacement acquired the original cache file identity")
            check(cache_known_file.read_bytes() == cache_known_bytes and held_cache_file.is_file(), "cache inode rejection changed either file")
        finally:
            cache_known_file.unlink()
            held_cache_file.rename(cache_known_file)
        recovered_cache_stage = manager._restore_interrupted_installation(
            cache_interrupt_target,
            catalog={},
            lock=cache_lock,
            compatibility={},
            specs=[],
            skills=[],
        )
        check(
            recovered_cache_stage is not None and recovered_cache_stage["status"] == "recovered",
            "interrupted cache materialization was not recovered by the canonical transaction",
        )
        cache_managed = cache_interrupt_target / manager.MANAGED_DIRECTORY
        check(
            not (cache_managed / manager.INSTALL_LOCK).exists()
            and not list(cache_managed.glob(".transaction-*")),
            "interrupted cache materialization left owned transaction debris",
        )
        cases += check_finished_cache_view_cleanup(root, controlled_cache, cache_lock)
        manager._provider_cache.REPOSITORY_ROOT = original_cache_repository_root
        cases += 1

        # The final receipt is the only commit point.  Before it, a write
        # failure rolls back a real legacy ownership claim; after it, cleanup
        # is explicitly best-effort and rollback never claims completion.
        def claimed_legacy(transaction: object, suffix: str) -> tuple[Path, Path]:
            codex_home = transaction.target_root / suffix
            context = manager._legacy_adapters.BootstrapContext(
                codex_home=codex_home,
                home=codex_home / "home",
                platform="windows" if os.name == "nt" else "linux",
                scope="codex-home",
                executables={},
                command_paths={},
            )
            transaction._initialize_legacy(
                manager._legacy_adapters.load_manifest(),
                context,
                installation_id=transaction.transaction_id,
                defer_finalize=True,
            )
            legacy_target = codex_home / "skills" / "cli-anything"
            prepared_source = transaction.target_root.parent / f"prepared-legacy-{transaction.transaction_id}"
            prepared_source.mkdir()
            (prepared_source / "sentinel.txt").write_text("owned\n", encoding="utf-8")
            ownership = transaction._claim_pending_path_install(
                "cli-anything",
                target=legacy_target,
                expected_parent=codex_home / "skills",
                prepared_source=prepared_source,
            )
            return legacy_target, ownership.marker

        receipt_failure_root = root / "finish-receipt-failure"
        receipt_failure = manager.InstallTransaction(receipt_failure_root, {}, {}, {}, [], [])
        receipt_failure.begin()
        failed_legacy_target, _failed_marker = claimed_legacy(receipt_failure, "legacy-codex")
        original_claim_for_receipt = manager._provider_cache.claim_path_no_replace
        final_receipt_failures: list[str] = []

        def fail_final_receipt(source: object, destination: object, *, expected_source_identity: tuple[int, int] | None = None) -> None:
            if Path(destination) == receipt_failure.managed_root / manager.INSTALL_RECEIPT:
                final_receipt_failures.append(str(destination))
                raise OSError("injected final receipt write failure")
            original_claim_for_receipt(source, destination, expected_source_identity=expected_source_identity)

        try:
            with mock.patch.object(manager._provider_cache, "claim_path_no_replace", fail_final_receipt):
                receipt_failure.finish({"providers": []}, {"status": "pass"}, {})
        except manager.ProviderError as exc:
            check(len(final_receipt_failures) == 1 and "injected final receipt write failure" in str(exc), "final receipt fault did not reach its intended boundary")
            failure_report = receipt_failure.rollback(exc)
        else:
            raise AssertionError("final receipt write failure unexpectedly committed")
        check(failure_report["status"] == "rolled-back", "final receipt failure did not report a complete rollback")
        check(not failed_legacy_target.exists(), "final receipt failure left the newly claimed legacy target")
        check(failure_report["legacy_provider_rollback"]["attempt_count"] == 1, "final receipt failure did not run exactly one legacy rollback")

        cleanup_root = root / "finish-cleanup-failure"
        cleanup_transaction = manager.InstallTransaction(cleanup_root, {}, {}, {}, [], [])
        cleanup_transaction.begin()
        cleanup_legacy_target, cleanup_marker = claimed_legacy(cleanup_transaction, "legacy-codex")
        with mock.patch.object(
            manager,
            "_remove_transaction_tree_exact",
            side_effect=OSError("injected post-commit cleanup failure"),
        ):
            cleanup_receipt = cleanup_transaction.finish({"providers": []}, {"status": "pass"}, {})
        check(cleanup_receipt["status"] == "success" and cleanup_receipt["transaction_cleanup"]["status"] == "deferred", "post-commit cleanup failure was not reported as a committed deferred cleanup")
        cleanup_warning = Path(cleanup_receipt["transaction_cleanup"]["durable_warning"])
        cleanup_warning_payload = json.loads(cleanup_warning.read_text(encoding="utf-8"))
        on_disk_cleanup_receipt = json.loads(
            (cleanup_root / manager.MANAGED_DIRECTORY / manager.INSTALL_RECEIPT).read_text(encoding="utf-8")
        )
        check(
            cleanup_warning_payload["status"] == "deferred"
            and cleanup_warning_payload["transaction_id"] == cleanup_transaction.transaction_id
            and on_disk_cleanup_receipt["transaction_cleanup"]["status"] == "pending-after-commit",
            "post-commit cleanup warning was not durably recorded without rewriting the commit receipt",
        )
        check(cleanup_legacy_target.is_dir() and not cleanup_marker.exists(), "post-commit cleanup failure changed the committed legacy target")
        check(cleanup_transaction.rollback(OSError("post-commit diagnostic"))["status"] == "not-applicable-after-commit", "post-commit rollback inaccurately reported completion")

        marker_root = root / "finish-marker-cleanup-failure"
        marker_transaction = manager.InstallTransaction(marker_root, {}, {}, {}, [], [])
        marker_transaction.begin()
        marker_legacy_target, marker_path = claimed_legacy(marker_transaction, "legacy-codex")
        original_exact_delete = manager._delete_file_from_durable_identity
        marker_cleanup_failures: list[str] = []

        def fail_marker_cleanup(path: Path, *args: object, **kwargs: object) -> object:
            if path == marker_path:
                marker_cleanup_failures.append(str(path))
                raise OSError("injected marker cleanup failure")
            return original_exact_delete(path, *args, **kwargs)

        with mock.patch.object(manager, "_delete_file_from_durable_identity", fail_marker_cleanup):
            marker_receipt = marker_transaction.finish({"providers": []}, {"status": "pass"}, {})
        check(marker_cleanup_failures == [str(marker_path)], "legacy marker cleanup fault missed its exact owned file")
        check(marker_receipt["status"] == "success" and marker_receipt["legacy_marker_cleanup"]["warnings"], "legacy marker cleanup failure was not reported")
        check(marker_legacy_target.is_dir() and marker_path.is_file(), "legacy marker cleanup failure removed the committed target or marker")
        check(marker_transaction.rollback(OSError("post-commit diagnostic"))["status"] == "not-applicable-after-commit", "marker cleanup failure enabled a false rollback")

        unknown_cleanup_root = root / "finish-unknown-cleanup"
        unknown_cleanup = manager.InstallTransaction(unknown_cleanup_root, {}, {}, {}, [], [])
        unknown_cleanup.begin()
        unknown_child = unknown_cleanup.transaction_root / "unknown-user-child"
        original_unknown_cleanup = unknown_cleanup._cleanup_success

        def cleanup_after_unknown_output() -> dict[str, object]:
            unknown_child.mkdir()
            (unknown_child / "sentinel.txt").write_text("preserve\n", encoding="utf-8")
            return original_unknown_cleanup()

        with mock.patch.object(unknown_cleanup, "_cleanup_success", side_effect=cleanup_after_unknown_output):
            unknown_receipt = unknown_cleanup.finish({"providers": []}, {"status": "pass"}, {})
        check(unknown_receipt["transaction_cleanup"]["status"] == "deferred", "unknown live cleanup child was not reported")
        check((unknown_child / "sentinel.txt").read_text(encoding="utf-8") == "preserve\n", "unknown live cleanup child was deleted")

        unknown_rollback_root = root / "rollback-unknown-cleanup"
        unknown_rollback = manager.InstallTransaction(unknown_rollback_root, {}, {}, {}, [], [])
        unknown_rollback.begin()
        rollback_unknown_child = unknown_rollback.transaction_root / "unknown-user-child"
        rollback_unknown_child.mkdir()
        (rollback_unknown_child / "sentinel.txt").write_text("preserve\n", encoding="utf-8")
        unknown_failure = unknown_rollback.rollback(manager.ProviderError("injected before commit"))
        check(unknown_failure["status"] == "rollback-incomplete", "unknown rollback child did not fail closed")
        check((rollback_unknown_child / "sentinel.txt").read_text(encoding="utf-8") == "preserve\n", "unknown rollback child was deleted")
        cases += 1

        # Interrupted legacy commands may leave arbitrary bytes only inside
        # their already registered private stage.  Recovery must still prove
        # every other transaction subtree before it changes a claimed target.
        prevalidation_root = root / "legacy-stage-prevalidation"
        prevalidation = manager.InstallTransaction(prevalidation_root, {}, {}, {}, [], [])
        prevalidation.begin()
        private_stage = prevalidation.transaction_root / "legacy-stage" / "cli-anything"
        private_stage_identity = manager._tree_cleanup_identity(private_stage)
        prevalidation._journal_state(
            "providers-verified",
            legacy_stage_active={
                "provider_id": "cli-anything",
                "path": str(private_stage),
                "cleanup_identity": private_stage_identity,
            },
        )
        (private_stage / "partial-child-output.bin").write_bytes(b"partial\n")
        prevalidation_marker = manager._load_json(
            prevalidation.transaction_root / manager.TRANSACTION_MARKER,
            "legacy stage prevalidation journal",
        )
        try:
            manager._prevalidate_transaction_tree_exact(
                prevalidation.transaction_root,
                prevalidation_marker,
                {},
            )
        except manager.ProviderError as exc:
            check("private staging changed" in str(exc), "strict private-stage validation failed for the wrong reason")
        else:
            raise AssertionError("strict prevalidation accepted interrupted legacy output")
        manager._prevalidate_transaction_tree_exact(
            prevalidation.transaction_root,
            prevalidation_marker,
            {},
            allow_interrupted_legacy_output=True,
        )
        unregistered_provider_stage = prevalidation.transaction_root / "s" / "unknown-user.bin"
        unregistered_provider_stage.write_bytes(b"preserve\n")
        try:
            manager._prevalidate_transaction_tree_exact(
                prevalidation.transaction_root,
                prevalidation_marker,
                {},
                allow_interrupted_legacy_output=True,
            )
        except manager.ProviderError as exc:
            check("Provider staging contains unknown" in str(exc), "global prevalidation failed for the wrong reason")
        else:
            raise AssertionError("legacy interruption exception admitted an unknown Provider-stage object")
        check(unregistered_provider_stage.read_bytes() == b"preserve\n", "global prevalidation changed unknown bytes")
        cases += 1

        # Legacy installers receive only transaction-private writable profile,
        # application-data, cache and temp roots.  Integrated installation
        # rechecks lexical CODEX_HOME ancestry before any legacy write.
        host_profile = root / "host-profile-sentinel"
        host_profile.mkdir()
        (host_profile / "sentinel.txt").write_text("unchanged\n", encoding="utf-8")
        private_environment_root = root / "legacy-private-environment"
        environment_context = manager._legacy_adapters.BootstrapContext(
            codex_home=root / "legacy-env-codex",
            home=host_profile,
            platform="windows" if os.name == "nt" else "linux",
            environment={
                **os.environ,
                "HOME": str(host_profile),
                "USERPROFILE": str(host_profile),
                "APPDATA": str(host_profile),
                "LOCALAPPDATA": str(host_profile),
                "TEMP": str(host_profile),
                "TMP": str(host_profile),
                "TMPDIR": str(host_profile),
            },
        )
        isolated_environment = manager._legacy_adapters._safe_install_environment(
            environment_context,
            private_environment_root,
        )
        for variable in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR"):
            candidate = Path(isolated_environment[variable])
            candidate.relative_to(private_environment_root)
            (candidate / f"attempt-{variable}.txt").write_text("private\n", encoding="utf-8")
        check((host_profile / "sentinel.txt").read_text(encoding="utf-8") == "unchanged\n", "legacy installer environment exposed the host profile")
        check(isolated_environment["GIT_CONFIG_NOSYSTEM"] == "1" and isolated_environment["GIT_CONFIG_GLOBAL"] == os.devnull, "legacy Git configuration was not isolated")

        lexical_context = manager._legacy_adapters.BootstrapContext(
            codex_home=root / "lexical-indirect-codex",
            home=root / "lexical-home",
            platform="windows" if os.name == "nt" else "linux",
        )
        lexical_context.codex_home.mkdir()
        lexical_transaction = manager.InstallTransaction(root / "lexical-install-root", {}, {}, {}, [], [])
        lexical_transaction.begin()
        real_is_indirect_for_legacy = manager._is_indirect
        with mock.patch.object(manager._legacy_adapters, "build_context", return_value=lexical_context), mock.patch.object(
            manager,
            "_is_indirect",
            side_effect=lambda path: Path(path) == lexical_context.codex_home or real_is_indirect_for_legacy(Path(path)),
        ):
            try:
                lexical_transaction.ensure_legacy_providers(scope="user", offline=True)
            except manager.ProviderError as exc:
                check("link, junction or reparse" in str(exc), "integrated lexical CODEX_HOME rejection used the wrong reason")
            else:
                raise AssertionError("integrated legacy flow followed an indirect CODEX_HOME")
        lexical_transaction.rollback(manager.ProviderError("expected lexical rejection"))
        check(not (lexical_context.codex_home / "skills" / "cli-anything").exists(), "integrated legacy path rejection wrote through CODEX_HOME")
        cases += 1

        # A real child process is terminated at two durable pause points.  A
        # retry may recover only the identity-bound stale journal; it preserves
        # unknown siblings and restores the exact previous combination before
        # any new transaction proceeds.
        interrupt_prepared = root / "interrupt-prepared"
        interrupt_prepared.mkdir()
        make_prepared(interrupt_prepared)
        interrupt_target = root / "interrupt-target"
        interrupt_ready = root / "interrupt-ready.json"

        def interrupt_command(*, pause: str, fail_at: str = "", target_root: Path | None = None) -> tuple[int, str, str]:
            target_root = target_root or interrupt_target
            argv = [
                *provider_transaction_cli(),
                "install",
                "--target-root", str(target_root),
                "--prepared-provider-root", str(interrupt_prepared),
                "--install-skills",
                "--install-mode", "copy",
                "--skip-legacy-providers",
                "--format", "json",
            ]
            if fail_at:
                argv.extend(["--fail-at", fail_at])
            environment = dict(os.environ)
            environment["WUYONG_PROVIDER_TEST_MODE"] = "1"
            if pause:
                interrupt_ready.unlink(missing_ok=True)
                environment["WUYONG_PROVIDER_TEST_PAUSE_AT"] = pause
                environment["WUYONG_PROVIDER_TEST_PAUSE_FILE"] = str(interrupt_ready)
                return interrupt_at_pause(
                    argv, environment=environment, ready=interrupt_ready, pause=pause
                )
            observed = subprocess.run(argv, cwd=manager.ROOT, env=environment, capture_output=True, text=True, check=False)
            return observed.returncode, observed.stdout, observed.stderr

        for prelock_pause in ("begin-journal-ready", "begin-lock-candidate-ready"):
            prelock_target = root / f"interrupt-{prelock_pause}"
            killed_code, _killed_out, _killed_error = interrupt_command(
                pause=prelock_pause,
                target_root=prelock_target,
            )
            check(killed_code != 0, f"pre-lock interruption child returned success: {prelock_pause}")
            retry_code, retry_out, retry_error = interrupt_command(pause="", target_root=prelock_target)
            check(retry_code == 0, f"pre-lock interruption retry failed ({prelock_pause}): {retry_error or retry_out}")
            managed_prelock = prelock_target / manager.MANAGED_DIRECTORY
            preserved_prelock = list(managed_prelock.glob(".transaction-*"))
            check(len(preserved_prelock) == 1, f"pre-lock transaction was not conservatively preserved: {prelock_pause}")
            check(not list(managed_prelock.glob(f".{manager.INSTALL_LOCK}.*")), f"pre-lock lock candidate remained: {prelock_pause}")

        journal_replace_target = root / "interrupt-journal-before-replace"
        killed_code, _killed_out, _killed_error = interrupt_command(
            pause="journal-before-replace",
            target_root=journal_replace_target,
        )
        check(killed_code != 0, "journal replacement interruption child returned success")
        managed_journal_replace = journal_replace_target / manager.MANAGED_DIRECTORY
        journal_transaction = next(managed_journal_replace.glob(".transaction-*"))
        check(
            {manager.TRANSACTION_MARKER, manager.TRANSACTION_JOURNAL_SECONDARY}.issubset(
                {child.name for child in journal_transaction.iterdir()}
            ),
            "journal replacement interruption did not retain both fixed-identity slots",
        )
        retry_code, retry_out, retry_error = interrupt_command(pause="", target_root=journal_replace_target)
        check(retry_code == 0, f"journal replacement interruption retry failed: {retry_error or retry_out}")
        check(not list(managed_journal_replace.glob(".provider-journal-*.tmp")), "journal rewrite created a random temporary")

        tampered_prelock = root / "interrupt-begin-candidate-tampered"
        killed_code, _killed_out, _killed_error = interrupt_command(
            pause="begin-lock-candidate-ready",
            target_root=tampered_prelock,
        )
        check(killed_code != 0, "tampered pre-lock interruption child returned success")
        tampered_transaction = next((tampered_prelock / manager.MANAGED_DIRECTORY).glob(".transaction-*"))
        tampered_owner = tampered_transaction / "lock-candidate" / manager.TRANSACTION_OWNER
        original_tampered_owner = tampered_owner.read_bytes()
        tampered_owner.write_text("{}\n", encoding="utf-8")
        blocked_code, blocked_out, blocked_error = interrupt_command(pause="", target_root=tampered_prelock)
        check(blocked_code == 0, f"tampered unclaimed pre-lock artifact blocked a new transaction: {blocked_error or blocked_out}")
        check(tampered_owner.is_file(), "tampered pre-lock owner was deleted")
        check(tampered_owner.read_bytes() != original_tampered_owner, "tampered pre-lock owner was silently replaced")

        killed_code, _killed_out, _killed_error = interrupt_command(pause="providers-verified")
        check(killed_code != 0, "stage interruption child returned success")
        with mock.patch.object(manager, "_inspect_process_start_identity", return_value=("unavailable", None)):
            try:
                manager._restore_interrupted_installation(
                    interrupt_target,
                    catalog=catalog,
                    lock=lock,
                    compatibility=compatibility,
                    specs=specs,
                    skills=manager._parse_public_skills(),
                )
            except manager.ProviderError as exc:
                check("cannot be inspected" in str(exc), "unavailable process inspection failed for the wrong reason")
            else:
                raise AssertionError("unavailable process inspection did not block stale recovery")
        unknown_sibling = interrupt_target / manager.MANAGED_DIRECTORY / "unknown-user-directory"
        unknown_sibling.mkdir()
        (unknown_sibling / "sentinel.txt").write_text("preserve\n", encoding="utf-8")
        retry_code, retry_out, retry_error = interrupt_command(pause="")
        check(retry_code == 0, f"stage interruption retry failed: {retry_error or retry_out}")
        check((unknown_sibling / "sentinel.txt").read_text(encoding="utf-8") == "preserve\n", "stale transaction recovery removed an unknown sibling")

        for rollback_pause in (
            "provider-moved-before-receipt",
            "runtime-write-ready",
            "provider-committed",
            "previous-snapshot-promoted",
        ):
            managed_interrupt = interrupt_target / manager.MANAGED_DIRECTORY
            baseline_runtime = (managed_interrupt / manager.RUNTIME_MANIFEST).read_bytes()
            baseline_receipt = (managed_interrupt / manager.INSTALL_RECEIPT).read_bytes()
            baseline_providers = {
                spec.provider_id: manager._tree_identity(manager._provider_target(managed_interrupt, spec))
                for spec in specs
            }
            baseline_skills = {
                row["name"]: manager._skill_payload_identity(interrupt_target / row["name"])
                for row in manager._parse_public_skills()
            }
            previous_root = managed_interrupt / manager.PREVIOUS_INSTALL
            baseline_previous = manager._tree_identity(previous_root) if previous_root.is_dir() else None
            killed_code, _killed_out, _killed_error = interrupt_command(
                pause=rollback_pause,
                fail_at="force-transaction",
            )
            check(killed_code != 0, f"interruption child returned success: {rollback_pause}")
            if rollback_pause == "provider-committed":
                tampered_provider = manager._provider_target(managed_interrupt, specs[0]) / "unknown-after-kill.txt"
                tampered_provider.write_text("preserve\n", encoding="utf-8")
                blocked_code, blocked_out, blocked_error = interrupt_command(pause="", fail_at="cross")
                check(blocked_code != 0 and "ownership is ambiguous" in (blocked_error + blocked_out), "tampered Provider payload was not preserved and blocked")
                check(tampered_provider.read_text(encoding="utf-8") == "preserve\n", "tampered Provider payload was deleted")
                tampered_provider.unlink()
            failed_code, failed_out, failed_error = interrupt_command(pause="", fail_at="cross")
            check(
                failed_code != 0 and "rolled-back" in (failed_error + failed_out),
                f"post-reconcile rollback failed: {rollback_pause}; exit={failed_code}; "
                f"stdout={manager._bounded_verification_diagnostic(failed_out, 2048)!r}; "
                f"stderr={manager._bounded_verification_diagnostic(failed_error, 2048)!r}",
            )
            check((managed_interrupt / manager.RUNTIME_MANIFEST).read_bytes() == baseline_runtime, f"runtime was not restored: {rollback_pause}")
            check((managed_interrupt / manager.INSTALL_RECEIPT).read_bytes() == baseline_receipt, f"receipt was not restored: {rollback_pause}")
            check(
                all(manager._tree_identity(manager._provider_target(managed_interrupt, spec)) == baseline_providers[spec.provider_id] for spec in specs),
                f"Provider payloads were not restored: {rollback_pause}",
            )
            check(
                all(manager._skill_payload_identity(interrupt_target / row["name"]) == baseline_skills[row["name"]] for row in manager._parse_public_skills()),
                f"Skills were not restored: {rollback_pause}",
            )
            observed_previous = manager._tree_identity(previous_root) if previous_root.is_dir() else None
            check(observed_previous == baseline_previous, f"retained previous generation was not restored: {rollback_pause}")
            final_retry_code, final_retry_out, final_retry_error = interrupt_command(pause="", fail_at="force-transaction")
            check(final_retry_code == 0, f"interruption final retry failed ({rollback_pause}): {final_retry_error or final_retry_out}")

        for committed_pause in ("receipt-published", "legacy-marker-released", "lock-released"):
            killed_code, _killed_out, _killed_error = interrupt_command(
                pause=committed_pause,
                fail_at="force-transaction",
            )
            check(killed_code != 0, f"committed interruption child returned success: {committed_pause}")
            committed_receipt_path = interrupt_target / manager.MANAGED_DIRECTORY / manager.INSTALL_RECEIPT
            committed_receipt_bytes = committed_receipt_path.read_bytes()
            committed_receipt = json.loads(committed_receipt_bytes)
            committed_id = committed_receipt["installation_id"]
            committed_runtime_path = interrupt_target / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST
            committed_runtime_bytes = committed_runtime_path.read_bytes()
            committed_runtime = json.loads(committed_runtime_bytes)
            lock_root = interrupt_target / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK
            transaction_root = next((interrupt_target / manager.MANAGED_DIRECTORY).glob(".transaction-*"))
            owner_path = (
                lock_root / manager.TRANSACTION_OWNER
                if lock_root.is_dir()
                else transaction_root / "released-install-lock" / manager.TRANSACTION_OWNER
            )
            committed_owner = json.loads(owner_path.read_text(encoding="utf-8"))
            check(
                manager._published_installation_is_complete(
                    interrupt_target,
                    transaction_id=committed_id,
                    catalog=catalog,
                    lock=lock,
                    compatibility=compatibility,
                    specs=specs,
                    skills=manager._parse_public_skills(),
                    legacy_owner=committed_owner,
                ),
                f"valid committed receipt proof failed: {committed_pause}",
            )
            bad_receipt = copy.deepcopy(committed_receipt)
            bad_receipt["skills"].append(copy.deepcopy(bad_receipt["skills"][0]))
            committed_receipt_path.write_text(json.dumps(bad_receipt) + "\n", encoding="utf-8")
            check(
                not manager._published_installation_is_complete(
                    interrupt_target,
                    transaction_id=committed_id,
                    catalog=catalog,
                    lock=lock,
                    compatibility=compatibility,
                    specs=specs,
                    skills=manager._parse_public_skills(),
                    legacy_owner=committed_owner,
                ),
                "duplicate Skill receipt row was accepted as a committed installation",
            )
            committed_receipt_path.write_bytes(committed_receipt_bytes)
            bad_runtime = copy.deepcopy(committed_runtime)
            bad_runtime["providers"][0]["active_version"] = "WRONG"
            bad_receipt = copy.deepcopy(committed_receipt)
            bad_receipt["providers"] = copy.deepcopy(bad_runtime["providers"])
            committed_runtime_path.write_text(json.dumps(bad_runtime) + "\n", encoding="utf-8")
            committed_receipt_path.write_text(json.dumps(bad_receipt) + "\n", encoding="utf-8")
            check(
                not manager._published_installation_is_complete(
                    interrupt_target,
                    transaction_id=committed_id,
                    catalog=catalog,
                    lock=lock,
                    compatibility=compatibility,
                    specs=specs,
                    skills=manager._parse_public_skills(),
                    legacy_owner=committed_owner,
                ),
                "runtime and receipt with a jointly forged Provider version were accepted",
            )
            committed_runtime_path.write_bytes(committed_runtime_bytes)
            committed_receipt_path.write_bytes(committed_receipt_bytes)
            retry_code, retry_out, retry_error = interrupt_command(pause="")
            check(retry_code == 0, f"committed interruption retry failed ({committed_pause}): {retry_error or retry_out}")
            observed_id = json.loads(committed_receipt_path.read_text(encoding="utf-8"))["installation_id"]
            check(observed_id == committed_id, f"committed installation was rolled back/replaced: {committed_pause}")
            managed_interrupt = interrupt_target / manager.MANAGED_DIRECTORY
            check(not (managed_interrupt / manager.INSTALL_LOCK).exists(), f"committed lock remained: {committed_pause}")
            check(not list(managed_interrupt.glob(".transaction-*")), f"committed transaction debris remained: {committed_pause}")

        for cleanup_pause in (
            "transaction-cleanup-root-claimed",
            "transaction-cleanup-inactive-journal-removed",
            "transaction-cleanup-active-journal-removed",
        ):
            killed_code, _killed_out, _killed_error = interrupt_command(
                pause=cleanup_pause,
                fail_at="force-transaction",
            )
            check(killed_code != 0, f"transaction cleanup interruption returned success: {cleanup_pause}")
            cleanup_receipt_path = interrupt_target / manager.MANAGED_DIRECTORY / manager.INSTALL_RECEIPT
            cleanup_installation_id = json.loads(cleanup_receipt_path.read_text(encoding="utf-8"))["installation_id"]
            retry_code, retry_out, retry_error = interrupt_command(pause="")
            check(
                retry_code == 0,
                f"transaction cleanup interruption retry failed ({cleanup_pause}): {retry_error or retry_out}",
            )
            check(
                json.loads(cleanup_receipt_path.read_text(encoding="utf-8"))["installation_id"]
                == cleanup_installation_id,
                f"transaction cleanup retry replaced the committed installation: {cleanup_pause}",
            )
            managed_cleanup = interrupt_target / manager.MANAGED_DIRECTORY
            check(
                not (managed_cleanup / manager.INSTALL_LOCK).exists()
                and not list(managed_cleanup.glob(".transaction-*")),
                f"transaction cleanup retry retained a canonical transaction or lock: {cleanup_pause}",
            )
            cleanup_roots = list(managed_cleanup.glob(f"{manager.TRANSACTION_CLEANUP_ROOT_PREFIX}*"))
            if cleanup_pause == "transaction-cleanup-active-journal-removed":
                check(
                    len(cleanup_roots) == 1 and cleanup_roots[0].is_dir() and not any(cleanup_roots[0].iterdir()),
                    "journal-free cleanup residue was not bounded and empty",
                )
            else:
                check(not cleanup_roots, f"recoverable cleanup root remained: {cleanup_pause}")
                completion = managed_cleanup / (
                    f"{manager.TRANSACTION_CLEANUP_INTENT_PREFIX}{cleanup_installation_id}.complete.json"
                )
                check(completion.is_file(), f"durable cleanup completion is missing: {cleanup_pause}")

        # Exercise the historical facade itself in a real child process.  A
        # fixed local installer primitive avoids network while the actual
        # canonical transaction, durable legacy-only receipt and recovery
        # code remain unmocked.
        legacy_driver = root / "legacy-interrupt-driver.py"
        legacy_driver.write_text(
            "import json,sys\n"
            "from pathlib import Path\n"
            "scripts=Path(sys.argv[1]); sys.path.insert(0,str(scripts))\n"
            "import provider_manager as pm\n"
            "import external_dependency_bootstrap as facade\n"
            "codex=Path(sys.argv[2]); home=Path(sys.argv[3]); selected=sys.argv[4]\n"
            "def detected(self, provider_id, offline=False):\n"
            "    result=self._base_result(provider_id)\n"
            "    target=(self.context.codex_home/'skills'/'cli-anything')\n"
            "    if (target/'fake-provider.json').is_file():\n"
            "        result.update(status='present',identity_status='verified',installed_version='test-fixed',version_status='audited-equal')\n"
            "    return result\n"
            "def planned(self, provider_id, staging_root=None):\n"
            "    return {'provider_id':provider_id,'staging_root':str(staging_root or '')}\n"
            "def installed(self, provider_id, plan, claim_target):\n"
            "    target=(self.context.codex_home/'skills'/'cli-anything'); parent=target.parent\n"
            "    prepared=Path(plan['staging_root'])/'prepared-source'; prepared.mkdir()\n"
            "    (prepared/'fake-provider.json').write_text(json.dumps({'schema_version':'test-fixed','provider_id':provider_id})+'\\n',encoding='utf-8')\n"
            "    claim_target(provider_id,target=target,expected_parent=parent,prepared_source=prepared)\n"
            "    return True,''\n"
            "pm._legacy_adapters.LegacyProviderAdapter.detect=detected\n"
            "pm._legacy_adapters.LegacyProviderAdapter.plan_install=planned\n"
            "pm._legacy_adapters.LegacyProviderAdapter.install_candidate=installed\n"
            "raise SystemExit(facade.main(['--scope','codex-home','--codex-home',str(codex),'--home',str(home),'--provider',selected,'--format','json']))\n",
            encoding="utf-8",
        )

        def legacy_interrupt_run(codex_root: Path, home_root: Path, pause: str, provider_id: str = "cli-anything") -> tuple[int, str, str]:
            environment = dict(os.environ)
            environment["WUYONG_PROVIDER_TEST_MODE"] = "1"
            argv = [sys.executable, "-B", str(legacy_driver), str(manager.ROOT / "scripts"), str(codex_root), str(home_root), provider_id]
            if pause:
                interrupt_ready.unlink(missing_ok=True)
                environment["WUYONG_PROVIDER_TEST_PAUSE_AT"] = pause
                environment["WUYONG_PROVIDER_TEST_PAUSE_FILE"] = str(interrupt_ready)
                process = subprocess.Popen(argv, cwd=manager.ROOT, env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline and not interrupt_ready.is_file() and process.poll() is None:
                    time.sleep(0.1)
                check(interrupt_ready.is_file() and process.poll() is None, f"legacy facade child did not reach: {pause}")
                process.kill()
                stdout, stderr = process.communicate(timeout=30)
                return int(process.returncode or -1), stdout, stderr
            observed = subprocess.run(argv, cwd=manager.ROOT, env=environment, capture_output=True, text=True, check=False)
            return observed.returncode, observed.stdout, observed.stderr

        for legacy_pause in ("legacy-receipt-published", "legacy-marker-released", "lock-released"):
            legacy_codex = root / f"standalone-{legacy_pause}-codex"
            legacy_home = root / f"standalone-{legacy_pause}-home"
            legacy_home.mkdir()
            killed_code, _killed_out, _killed_error = legacy_interrupt_run(legacy_codex, legacy_home, legacy_pause)
            check(killed_code != 0, f"legacy facade interruption returned success: {legacy_pause}")
            legacy_receipt_path = legacy_codex / manager.MANAGED_DIRECTORY / manager.LEGACY_INSTALL_RECEIPT
            committed_legacy_id = json.loads(legacy_receipt_path.read_text(encoding="utf-8"))["installation_id"]
            retry_code, retry_out, retry_error = legacy_interrupt_run(legacy_codex, legacy_home, "")
            check(retry_code == 0, f"legacy facade recovery failed ({legacy_pause}): {retry_error or retry_out}")
            recovered = json.loads(retry_out)
            check(recovered["installation_id"] == committed_legacy_id, f"legacy facade replaced committed installation: {legacy_pause}")
            legacy_managed = legacy_codex / manager.MANAGED_DIRECTORY
            check(not (legacy_managed / manager.INSTALL_LOCK).exists(), f"legacy facade lock remained: {legacy_pause}")
            check(not list(legacy_managed.glob(".transaction-*")), f"legacy facade transaction remained: {legacy_pause}")
            check((legacy_codex / "skills" / "cli-anything" / "fake-provider.json").is_file(), f"legacy target was lost: {legacy_pause}")
        for cli_pause in ("legacy-receipt-published", "legacy-marker-released", "lock-released"):
            explicit_cli_codex = root / f"standalone-explicit-cli-{cli_pause}-codex"
            explicit_cli_home = root / f"standalone-explicit-cli-{cli_pause}-home"
            explicit_cli_home.mkdir()
            killed_code, _killed_out, _killed_error = legacy_interrupt_run(
                explicit_cli_codex,
                explicit_cli_home,
                cli_pause,
                "cli-anything",
            )
            check(killed_code != 0, f"explicit CLI-Anything legacy interruption returned success: {cli_pause}")
            cli_receipt = json.loads(
                (explicit_cli_codex / manager.MANAGED_DIRECTORY / manager.LEGACY_INSTALL_RECEIPT).read_text(encoding="utf-8")
            )
            check([row["provider_id"] for row in cli_receipt["providers"]] == ["cli-anything"], "explicit CLI-Anything selection was expanded")
            retry_code, retry_out, retry_error = legacy_interrupt_run(
                explicit_cli_codex,
                explicit_cli_home,
                "",
                "cli-anything",
            )
            check(retry_code == 0, f"explicit CLI-Anything recovery failed ({cli_pause}): {retry_error or retry_out}")

        # A hard process exit while a legacy installer is still filling its
        # private transaction stage must not cause the reconciler to adopt or
        # delete those unverified bytes.  The old transaction is marked
        # abandoned before its canonical lock is released, and the same
        # invocation can complete a fresh canonical transaction.
        partial_driver = root / "legacy-partial-hardkill-driver.py"
        partial_driver.write_text(
            "import os,sys\n"
            "from pathlib import Path\n"
            "scripts=Path(sys.argv[1]); sys.path.insert(0,str(scripts))\n"
            "import provider_manager as pm\n"
            "import provider_legacy_adapters as legacy\n"
            "codex=Path(sys.argv[2]); home=Path(sys.argv[3]); home.mkdir(exist_ok=True)\n"
            "context=legacy.BootstrapContext(codex_home=codex,home=home,platform='windows',scope='codex-home')\n"
            "transaction=pm.InstallTransaction(legacy.load_manifest(),context)\n"
            "missing=transaction._base_result('cli-anything')\n"
            "transaction.detect=lambda provider_id,offline=False: dict(missing)\n"
            "transaction.plan_install=lambda provider_id,staging_root=None: {'provider_id':provider_id,'staging_root':str(staging_root)}\n"
            "def interrupted(provider_id,plan):\n"
            "    partial=Path(plan['staging_root'])/'partial-private-environment'\n"
            "    partial.mkdir(); (partial/'partial.txt').write_text('partial-owned-by-no-one',encoding='utf-8')\n"
            "    os._exit(91)\n"
            "transaction._execute_plan=interrupted\n"
            "transaction.ensure(['cli-anything'],install_optional=True)\n",
            encoding="utf-8",
        )
        partial_codex = root / "standalone-cli-partial-codex"
        partial_home = root / "standalone-cli-partial-home"
        partial_home.mkdir()
        partial_child = subprocess.run(
            [
                sys.executable,
                "-B",
                str(partial_driver),
                str(manager.ROOT / "scripts"),
                str(partial_codex),
                str(partial_home),
            ],
            cwd=manager.ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        check(partial_child.returncode == 91, "legacy private-stage hard-kill fixture did not terminate at the intended point")
        retry_code, retry_out, retry_error = legacy_interrupt_run(
            partial_codex,
            partial_home,
            "",
            "cli-anything",
        )
        check(retry_code == 0, f"legacy private-stage hard-kill retry failed: {retry_error or retry_out}")
        partial_managed = partial_codex / manager.MANAGED_DIRECTORY
        check(not (partial_managed / manager.INSTALL_LOCK).exists(), "legacy private-stage recovery left the canonical lock")
        abandoned = list(partial_managed.glob(".transaction-*"))
        check(len(abandoned) == 1, "legacy private-stage recovery did not preserve exactly the abandoned transaction")
        abandoned_marker = manager._load_json(
            abandoned[0] / manager.TRANSACTION_MARKER,
            "abandoned legacy transaction",
        )
        check(abandoned_marker.get("state") == "abandoned-private-staging", "legacy partial transaction lacks an abandoned state")
        check(
            (abandoned[0] / "legacy-stage" / "cli-anything" / "partial-private-environment" / "partial.txt").read_text(encoding="utf-8")
            == "partial-owned-by-no-one",
            "legacy partial bytes were deleted or adopted during recovery",
        )
        check(
            (
                (partial_codex / "skills" / "cli-anything")
                / "fake-provider.json"
            ).is_file(),
            "fresh legacy transaction did not complete after abandoning partial staging",
        )

        claimed_driver = root / "legacy-claimed-stage-hardkill-driver.py"
        claimed_driver.write_text(
            "import os,sys\n"
            "from pathlib import Path\n"
            "scripts=Path(sys.argv[1]); sys.path.insert(0,str(scripts))\n"
            "import provider_manager as pm\n"
            "import provider_legacy_adapters as legacy\n"
            "codex=Path(sys.argv[2]); home=Path(sys.argv[3]); home.mkdir(exist_ok=True)\n"
            "context=legacy.BootstrapContext(codex_home=codex,home=home,platform='windows',scope='codex-home')\n"
            "transaction=pm.InstallTransaction(legacy.load_manifest(),context)\n"
            "missing=transaction._base_result('cli-anything')\n"
            "transaction.detect=lambda provider_id,offline=False: dict(missing)\n"
            "transaction.plan_install=lambda provider_id,staging_root=None: {'provider_id':provider_id,'staging_root':str(staging_root)}\n"
            "def interrupted(provider_id,plan):\n"
            "    staging=Path(plan['staging_root']); prepared=staging/'prepared-source'; prepared.mkdir(); (prepared/'fake-provider.json').write_text('{}\\n',encoding='utf-8')\n"
            "    target=(transaction.context.codex_home/'skills'/'cli-anything')\n"
            "    transaction._claim_pending_path_install(provider_id,target=target,expected_parent=target.parent,prepared_source=prepared)\n"
            "    os._exit(92)\n"
            "transaction._execute_plan=interrupted\n"
            "transaction.ensure(['cli-anything'],install_optional=True)\n",
            encoding="utf-8",
        )
        claimed_codex = root / "standalone-cli-claimed-partial-codex"
        claimed_home = root / "standalone-cli-claimed-partial-home"
        claimed_home.mkdir()
        claimed_child = subprocess.run(
            [
                sys.executable,
                "-B",
                str(claimed_driver),
                str(manager.ROOT / "scripts"),
                str(claimed_codex),
                str(claimed_home),
            ],
            cwd=manager.ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        check(claimed_child.returncode == 92, "claimed legacy hard-kill fixture did not terminate at the intended point")
        retry_code, retry_out, retry_error = legacy_interrupt_run(
            claimed_codex,
            claimed_home,
            "",
            "cli-anything",
        )
        check(retry_code == 0, f"claimed legacy hard-kill retry failed: {retry_error or retry_out}")
        claimed_managed = claimed_codex / manager.MANAGED_DIRECTORY
        check(not (claimed_managed / manager.INSTALL_LOCK).exists(), "claimed legacy recovery left the canonical lock")
        claimed_abandoned = list(claimed_managed.glob(".transaction-*"))
        check(len(claimed_abandoned) == 1, "claimed legacy recovery did not preserve exactly one abandoned transaction")
        check(
            manager._load_json(
                claimed_abandoned[0] / manager.TRANSACTION_MARKER,
                "claimed abandoned legacy transaction",
            ).get("state")
            == "abandoned-private-staging",
            "claimed legacy partial transaction lacks an abandoned state",
        )
        check(
            not any(claimed_codex.glob("skills/.*.wuyong-claim-*")),
            "claimed legacy target was not rolled back before abandoning private staging",
        )
        check(
            (
                (claimed_codex / "skills" / "cli-anything")
                / "fake-provider.json"
            ).is_file(),
            "fresh legacy transaction did not replace the rolled-back interrupted claim",
        )
        cases += 1

        # A second legacy-only transaction over an already verified required
        # CLI creates no claim.  Its durable selected-observation record must
        # still reject disappearance or a rewritten required flag.
        existing_codex = root / "standalone-existing-required-codex"
        existing_home = root / "standalone-existing-required-home"
        existing_home.mkdir()
        first_code, first_out, first_error = legacy_interrupt_run(existing_codex, existing_home, "")
        check(first_code == 0, f"pre-existing required legacy setup failed: {first_error or first_out}")
        killed_code, _killed_out, _killed_error = legacy_interrupt_run(
            existing_codex,
            existing_home,
            "legacy-receipt-published",
        )
        check(killed_code != 0, "existing required legacy observation interruption returned success")
        existing_managed = existing_codex / manager.MANAGED_DIRECTORY
        existing_lock = existing_managed / manager.INSTALL_LOCK
        existing_owner = json.loads((existing_lock / manager.TRANSACTION_OWNER).read_text(encoding="utf-8"))
        existing_transaction = next(existing_managed.glob(".transaction-*"))
        existing_marker = manager._load_json(
            existing_transaction / manager.TRANSACTION_MARKER,
            "existing legacy transaction",
        )
        check(existing_marker["legacy_claims"] == [], "pre-existing required Provider unexpectedly created a claim")
        existing_receipt_path = existing_managed / manager.LEGACY_INSTALL_RECEIPT
        existing_receipt_bytes = existing_receipt_path.read_bytes()
        existing_receipt = json.loads(existing_receipt_bytes)
        # The child intentionally substitutes a fixed local Provider.  Use
        # its same detector here while keeping all receipt/owner checks real.
        fixture_detector_tree = ast.parse(legacy_driver.read_text(encoding="utf-8"))
        fixture_detector = next(node for node in fixture_detector_tree.body if isinstance(node, ast.FunctionDef) and node.name == "detected")
        fixture_namespace = {"pm": manager}
        exec(compile(ast.Module(body=[fixture_detector], type_ignores=[]), str(legacy_driver), "exec"), fixture_namespace)
        with mock.patch.object(manager._legacy_adapters.LegacyProviderAdapter, "detect", fixture_namespace["detected"]):
            check(
                manager._published_legacy_installation_is_complete(
                    existing_codex,
                    transaction_id=existing_receipt["installation_id"],
                    lock_nonce=existing_receipt["lock_nonce"],
                    owner=existing_owner,
                    claims=[],
                ),
                "valid claim-free required legacy receipt was rejected",
            )
            tampered_receipt = copy.deepcopy(existing_receipt)
            tampered_receipt["providers"][0]["required"] = False
            tampered_receipt["legacy_report"]["providers"][0]["required"] = False
            existing_receipt_path.write_text(json.dumps(tampered_receipt) + "\n", encoding="utf-8")
            check(
                not manager._published_legacy_installation_is_complete(
                    existing_codex,
                    transaction_id=existing_receipt["installation_id"],
                    lock_nonce=existing_receipt["lock_nonce"],
                    owner=existing_owner,
                    claims=[],
                ),
                "tampered required flag was accepted in a claim-free legacy receipt",
            )
            existing_receipt_path.write_bytes(existing_receipt_bytes)
            existing_target = existing_codex / "skills" / "cli-anything"
            hidden_target = existing_codex / "skills" / "cli-anything-hidden-for-test"
            os.rename(existing_target, hidden_target)
            check(
                not manager._published_legacy_installation_is_complete(
                    existing_codex,
                    transaction_id=existing_receipt["installation_id"],
                    lock_nonce=existing_receipt["lock_nonce"],
                    owner=existing_owner,
                    claims=[],
                ),
                "disappeared pre-existing required Provider was accepted without a claim",
            )
            os.rename(hidden_target, existing_target)
        retry_code, retry_out, retry_error = legacy_interrupt_run(existing_codex, existing_home, "")
        check(retry_code == 0, f"claim-free required legacy recovery failed: {retry_error or retry_out}")
        cases += 1

        # Ignored Skill cache names are excluded from the content digest, but
        # must never hide an indirect path from the structural safety walk.
        identity_root = root / "skill-identity-indirect"
        ignored_cache = identity_root / "__pycache__"
        ignored_cache.mkdir(parents=True)
        (identity_root / "SKILL.md").write_text("safe\n", encoding="utf-8")
        real_is_indirect = manager._is_indirect
        with mock.patch.object(
            manager,
            "_is_indirect",
            side_effect=lambda path: Path(path) == ignored_cache or real_is_indirect(Path(path)),
        ):
            try:
                manager._skill_payload_identity(identity_root)
            except manager.ProviderError as exc:
                check("indirect path" in str(exc), "ignored indirect Skill path failed for the wrong reason")
            else:
                raise AssertionError("ignored indirect Skill path bypassed identity validation")
        if os.name != "nt":
            actual_link_root = root / "skill-identity-symlink"
            actual_link_root.mkdir()
            (actual_link_root / "SKILL.md").write_text("safe\n", encoding="utf-8")
            (actual_link_root / "__pycache__").symlink_to(identity_root, target_is_directory=True)
            try:
                manager._skill_payload_identity(actual_link_root)
            except manager.ProviderError as exc:
                check("indirect path" in str(exc), "ignored POSIX symlink failed for the wrong reason")
            else:
                raise AssertionError("ignored POSIX symlink bypassed identity validation")
        cases += 1

        # Windows path support is calculated before begin(), using actual
        # prepared payload paths plus audited Provider metadata maxima.
        # This positive fixture has a fixed absolute length so a deeper host
        # TEMP directory cannot turn it into an over-budget negative fixture.
        realistic_prefix = Path(root.anchor) / "codex" / ("provider-budget-" + root.name[-8:])
        realistic_root = realistic_prefix / ("r" * (128 - len(str(realistic_prefix)) - 1))
        check(len(str(realistic_root)) == 128 and not realistic_root.exists(), "realistic path-budget fixture is not fresh or has the wrong length")
        budget = manager._preflight_windows_path_budget(
            realistic_root,
            specs,
            prepared_root=prepared,
            cache_manifest=None,
        )
        extreme_root = root / ("extreme-" + "x" * 80) / ("y" * 80) / ("z" * 80)
        if os.name == "nt":
            # Actual Graphify AST outputs are longer than its payload paths.
            # These lexical candidates never create directories or downloads.
            graphify_budget_prefix = Path(root.anchor) / "codex" / ("graphify-budget-" + root.name[-8:])
            def graphify_budget_root(length: int) -> Path:
                candidate = graphify_budget_prefix / ("r" * (length - len(str(graphify_budget_prefix)) - 1))
                check(len(str(candidate)) == length and not candidate.exists(), "Graphify budget fixture root is not fresh or has the wrong length")
                return candidate
            for length in (80, 82):
                real_budget = manager._preflight_windows_path_budget(graphify_budget_root(length), specs, prepared_root=None, cache_manifest=None)
                check(real_budget["longest"] == length + 206 and real_budget["provider_id"] == "graphify" and real_budget["phase"] == "stage", "Graphify budget omitted its atomic verification-cache path")
            for length in (83, 93):
                rejected_root = graphify_budget_root(length)
                rejected_args = manager.build_parser().parse_args(["install", "--target-root", str(rejected_root)])
                with mock.patch.object(manager, "_preflight", return_value=(Path(sys.executable), None)), mock.patch.object(manager.InstallTransaction, "begin", side_effect=AssertionError("begin must follow path preflight")) as begin_probe:
                    try:
                        manager.install(rejected_args)
                    except manager.ProviderError as exc:
                        check("windows-path-budget-exceeded" in str(exc) and str(length + 206) in str(exc), "Graphify verification path failed for the wrong budget")
                    else:
                        raise AssertionError("over-budget Graphify verification root was admitted")
                check(begin_probe.call_count == 0 and not rejected_root.exists(), "Graphify path rejection began an installation or wrote its root")
            prepared_budget = manager._preflight_windows_path_budget(graphify_budget_root(93), specs, prepared_root=prepared, cache_manifest=None)
            check(prepared_budget["status"] == "pass", "prepared fixture inherited the real Graphify AST cache layout")
            check(budget["status"] == "pass" and budget["longest"] <= manager.WINDOWS_PROVIDER_PATH_BUDGET, "realistic Windows path was rejected")
            extreme_args = install_args(extreme_root, prepared)
            try:
                manager.install(extreme_args)
            except manager.ProviderError as exc:
                check("windows-path-budget-exceeded" in str(exc), "extreme Windows path failed for the wrong reason")
            else:
                raise AssertionError("extreme Windows path unexpectedly installed")
            check(not extreme_root.exists(), "extreme Windows path preflight wrote the target root")
        else:
            check(budget["status"] == "not-applicable", "POSIX path budget did not report platform inapplicability")
            with mock.patch.object(manager.os, "name", "nt"):
                try:
                    manager._preflight_windows_path_budget(
                        extreme_root,
                        specs,
                        prepared_root=prepared,
                        cache_manifest=None,
                    )
                except manager.ProviderError as exc:
                    check("windows-path-budget-exceeded" in str(exc), "deterministic Windows extreme budget failed for the wrong reason")
                else:
                    raise AssertionError("deterministic Windows extreme budget was accepted")
            check(not extreme_root.exists(), "POSIX deterministic path-budget test wrote the target root")
        for argument_name, input_root in (
            ("prepared_provider_root", prepared),
            ("offline_cache", controlled_cache),
        ):
            lexical_target = root / f"lexical-{argument_name}-target"
            lexical_args = install_args(lexical_target, prepared)
            setattr(lexical_args, argument_name, str(input_root))
            if argument_name == "offline_cache":
                lexical_args.prepared_provider_root = None
            real_input_indirect = manager._is_indirect
            with mock.patch.object(
                manager,
                "_is_indirect",
                side_effect=lambda path, blocked=input_root: Path(path) == blocked or real_input_indirect(Path(path)),
            ):
                try:
                    manager.install(lexical_args)
                except manager.ProviderError as exc:
                    check(
                        "indirect" in str(exc) or "link, junction or reparse" in str(exc),
                        f"indirect {argument_name} failed for the wrong reason",
                    )
                else:
                    raise AssertionError(f"indirect {argument_name} was accepted")
            check(not lexical_target.exists(), f"indirect {argument_name} preflight wrote the target root")
        short_runtime = json.loads((legacy_success_target / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST).read_text(encoding="utf-8"))
        for spec in specs:
            if spec.provider_id == "archify":
                continue
            runtime_root = Path(next(row["runtime_root"] for row in short_runtime["providers"] if row["id"] == spec.provider_id))
            check(runtime_root.name == spec.physical_directory, f"managed physical directory is not short/stable: {spec.provider_id}")
        cases += 1

        # Graphify's required offline and separately-authorized optional
        # capability sets are machine-validated, not merely documented.
        invalid_catalog = copy.deepcopy(catalog)
        invalid_catalog["providers"][0]["capability_contract"]["required_offline"].remove("pdf-document-extraction")
        try:
            manager.validate_contracts(invalid_catalog, lock, compatibility)
        except manager.ProviderError as exc:
            check("capability contract" in str(exc), "Graphify required capability drift failed for the wrong reason")
        else:
            raise AssertionError("Graphify required offline capability drift was accepted")
        invalid_compatibility = copy.deepcopy(compatibility)
        invalid_compatibility["entries"][0]["capability_contract"]["optional_separately_authorized"][0]["network_policy"] = "offline"
        try:
            manager.validate_contracts(catalog, lock, invalid_compatibility)
        except manager.ProviderError as exc:
            check("capability contract" in str(exc), "Graphify optional authorization drift failed for the wrong reason")
        else:
            raise AssertionError("Graphify optional semantic authorization drift was accepted")
        cases += 1

    print(json.dumps({"status": "PASS", "cases": cases}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
