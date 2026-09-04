#!/usr/bin/env python3
"""No-network transaction and safety tests for provider_manager.py."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

import provider_manager as manager


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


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
        executable.write_text(node_program if uses_node else program, encoding="utf-8")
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


def main() -> int:
    cases = 0
    catalog, lock, compatibility, specs = manager.load_contracts()
    check([item.provider_id for item in specs] == list(manager.PROVIDER_IDS), "required Provider order drifted")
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
            (verification_probe_root / specs[0].provider_id / "provisional-receipt.json").read_text(encoding="utf-8")
        )
        probe_actions = [row["action"] for row in provisional_probe["verification"]]
        check("fixture-code-only-extraction" in probe_actions, "Graphify capability fixture is absent from provisional receipt")
        check(
            provisional_probe["capability_fixture"]["capabilities"] == ["code-only-extraction"],
            "Graphify capability fixture receipt is malformed",
        )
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
        ) -> manager.CommandResult:
            del timeout
            command = [str(value) for value in argv]
            native_commands[active_provider].append(command)
            environment = env or {}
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
            elif active_provider == "codegraph" and any(
                Path(value).name == "codegraph_index_bridge.cjs" for value in command
            ):
                index_root = Path(command[-1]) / ".codegraph-wuyong"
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
                len(command) == 4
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
            "dry-run", "--target-root", str(target), "--install-skills", "--format", "json"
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
            / "graphify"
            / specs[0].lock_id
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
        check("legacy Archify" in collision, "unknown legacy Archify target failed for the wrong reason")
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
        check(len(receipt["providers"]) == 4 and len(receipt["skills"]) == 8, "install counts are wrong")
        check((target / ".wuyong-third-party" / "archify").is_dir(), "old Archify path is not compatible")
        check(not retired.exists(), "transaction did not migrate a confirmed retired visible Skill")
        check(receipt["global_side_effects"] == [], "successful fixture install reported global side effects")
        expected_fixture_actions = {
            "graphify": {"fixture-code-only-extraction"},
            "code-review-graph": {"fixture-graph-build-readonly"},
            "codegraph": {"fixture-index-query"},
            "archify": {"fixture-validate", "fixture-deliver"},
        }
        for provider_row in receipt["providers"]:
            provider_receipt = json.loads(Path(provider_row["install_receipt"]).read_text(encoding="utf-8"))
            observed_actions = {row["action"] for row in provider_receipt["verification"]}
            check(
                expected_fixture_actions[provider_row["id"]].issubset(observed_actions),
                f"installed Provider receipt omits its capability fixture: {provider_row['id']}",
            )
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
        user_owned_provider = target / "user-owned-provider"
        user_owned_provider.mkdir()
        (user_owned_provider / "sentinel.bin").write_bytes(b"do-not-move\n")
        installed_runtime["providers"][0]["runtime_root"] = str(user_owned_provider)
        runtime_path.write_text(json.dumps(installed_runtime, indent=2) + "\n", encoding="utf-8")
        try:
            manager._active_installation(target, manager._parse_public_skills())
        except manager.ProviderError as exc:
            check("canonical layout" in str(exc), "forged runtime root failed for the wrong reason")
        else:
            raise AssertionError("active installation accepted a user-owned Provider root")
        check((user_owned_provider / "sentinel.bin").read_bytes() == b"do-not-move\n", "forged Provider root was moved")
        runtime_path.write_bytes(installed_runtime_bytes)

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
        cases += 1

        first_runtime = runtime_path.read_bytes()
        first_receipt_path = target / ".wuyong-third-party" / manager.INSTALL_RECEIPT
        first_receipt = first_receipt_path.read_bytes()
        first_runtime_payload = json.loads(first_runtime.decode("utf-8"))
        first_graphify_root = Path(next(row["runtime_root"] for row in first_runtime_payload["providers"] if row["id"] == "graphify"))
        first_provider_marker = first_graphify_root / "previous-provider-marker.txt"
        first_provider_marker.write_bytes(b"previous-provider-bytes\n")
        first_metadata_identity = manager._tree_identity(target / ".wuyong-third-party" / "metadata")
        restored_skill_path = target / "wuyong-code-map" / "SKILL.md"
        restored_skill_path.write_bytes(restored_skill_path.read_bytes() + b"\nprevious-install-marker\n")
        first_skill = restored_skill_path.read_bytes()
        second = manager.install(install_args(target, prepared))
        check(second["status"] == "success", "repeated install is not idempotent")
        check(not first_provider_marker.exists(), "upgrade did not replace the prior Provider payload")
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

        try:
            manager.historical_rollback(rollback_args(target, "rollback:mid-commit"))
        except manager.ProviderError as exc:
            check("current-restored" in str(exc), "mid-rollback failure did not restore the current combination")
        else:
            raise AssertionError("injected mid-rollback failure unexpectedly succeeded")
        check(runtime_path.read_bytes() == second_runtime, "mid-rollback failure changed Provider runtime")
        check(first_receipt_path.read_bytes() == second_receipt, "mid-rollback failure changed install receipt")
        check(restored_skill_path.read_bytes() == second_skill, "mid-rollback failure changed installed Skill bytes")
        cases += 1

        rollback_receipt = manager.historical_rollback(rollback_args(target))
        check(rollback_receipt["status"] == "success", "historical rollback did not succeed")
        check(runtime_path.read_bytes() == first_runtime, "historical rollback did not restore Provider runtime bytes")
        check(first_receipt_path.read_bytes() == first_receipt, "historical rollback did not restore install receipt bytes")
        check(restored_skill_path.read_bytes() == first_skill, "historical rollback did not restore Skill bytes")
        check(first_provider_marker.read_bytes() == b"previous-provider-bytes\n", "historical rollback did not restore Provider bytes")
        check(manager._tree_identity(target / ".wuyong-third-party" / "metadata") == first_metadata_identity, "historical rollback did not restore identity metadata bytes")
        check((target / ".wuyong-third-party" / manager.ROLLBACK_RECEIPT).is_file(), "rollback receipt was not written")
        cases += 1

        try:
            manager.historical_rollback(rollback_args(target, "rollback:corrupt-restore-stage"))
        except manager.ProviderError as exc:
            check("current-restored" in str(exc), "corrupt restore-stage did not preserve the current combination")
        else:
            raise AssertionError("rollback accepted a restore-stage changed after snapshot validation")
        check(runtime_path.read_bytes() == first_runtime, "corrupt restore-stage changed Provider runtime")
        check(first_receipt_path.read_bytes() == first_receipt, "corrupt restore-stage changed install receipt")
        check(restored_skill_path.read_bytes() == first_skill, "corrupt restore-stage changed installed Skill bytes")
        cases += 1

        stable_runtime = runtime_path.read_bytes()
        stable_skill = (target / "wuyong-task-wizard" / "SKILL.md").read_bytes()
        foreign_failure = target / ".wuyong-third-party" / "provider-install-failure-foreign.json"
        foreign_failure.write_bytes(b"foreign-receipt-bytes\n")
        foreign_failure_directory = target / ".wuyong-third-party" / "provider-install-failure-foreign-directory.json"
        foreign_failure_directory.mkdir()
        for fail_at in ("stage:graphify", "verify:archify", "skill:wuyong-code-map", "cross"):
            if fail_at == "cross":
                retired.mkdir()
                (retired / ".aiskill-managed.json").write_text(
                    json.dumps({"repository": "dodomouse/aiskill"}), encoding="utf-8"
                )
            message = expect_failure(target, prepared, fail_at)
            check("rolled-back" in message, f"failure was not rolled back: {fail_at}")
            check(runtime_path.read_bytes() == stable_runtime, f"Provider state changed after {fail_at}")
            check((target / "wuyong-task-wizard" / "SKILL.md").read_bytes() == stable_skill, f"Skill state changed after {fail_at}")
            if fail_at == "cross":
                check(retired.is_dir(), "cross-verification rollback did not restore migrated visible Skill")
        check(foreign_failure.read_bytes() == b"foreign-receipt-bytes\n", "unknown failure receipt was deleted")
        check(foreign_failure_directory.is_dir(), "unknown failure receipt directory was deleted")
        cases += 1

        receipt_failure_target = root / "failure-receipt-write-target"
        receipt_failure_prepared = root / "failure-receipt-write-prepared"
        receipt_failure_prepared.mkdir()
        make_prepared(receipt_failure_prepared)
        original_path_write_text = Path.write_text

        def reject_durable_failure_receipt(path: Path, *args: object, **kwargs: object) -> int:
            if path.name.startswith("provider-install-failure-") and path.parent.name == manager.MANAGED_DIRECTORY:
                raise OSError("injected durable receipt write failure")
            return original_path_write_text(path, *args, **kwargs)

        with mock.patch.object(Path, "write_text", reject_durable_failure_receipt):
            message = expect_failure(receipt_failure_target, receipt_failure_prepared, "stage:graphify")
        check("rollback-incomplete" in message, "durable receipt write failure still claimed rolled-back")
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
        original_replace = manager.os.replace

        def fail_mid_skill_commit(source: object, destination: object) -> None:
            source_path = Path(source)
            destination_path = Path(destination)
            if (
                "skill-stage" in source_path.parts
                and source_path.name == fail_skill
                and destination_path == target / fail_skill
            ):
                raise OSError("injected mid-Skill commit failure")
            original_replace(source, destination)

        with mock.patch.object(manager.os, "replace", side_effect=fail_mid_skill_commit):
            message = expect_failure(target, prepared, "")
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
        check("another Provider installation transaction" in message, "concurrent transaction was not rejected")
        lock_directory.rmdir()
        cases += 1

        report_args = manager.build_parser().parse_args(["check", "--target-root", str(target), "--install-skills"])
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
        original_replace = manager.os.replace

        def fail_first_provider_replace(source: object, destination: object) -> None:
            source_path = Path(source)
            destination_path = Path(destination)
            if (
                "provider-stage" in source_path.parts
                and "graphify" in source_path.parts
                and destination_path.name == specs[0].lock_id
            ):
                raise OSError("injected atomic Provider replacement failure")
            original_replace(source, destination)

        with mock.patch.object(manager.os, "replace", side_effect=fail_first_provider_replace):
            message = expect_failure(target, prepared, "")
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
            check("previous combination restored" in str(exc), "candidate activation failure did not report recovery")
        else:
            raise AssertionError("injected candidate activation failure unexpectedly succeeded")
        check(runtime_path.read_bytes() == pre_activation_runtime, "failed candidate activation changed runtime bytes")
        check(manager.LOCK_PATH.read_bytes() == pre_activation_lock, "failed candidate activation changed repository Lock bytes")
        check(manager.COMPATIBILITY_PATH.read_bytes() == pre_activation_compatibility, "failed candidate activation changed Compatibility Matrix bytes")
        check(not (manager.CONTRACT_TRANSACTION_ROOT / manager.CONTRACT_ACTIVATION_LOCK).exists(), "failed candidate activation left its contract lock")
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
        manager.LOCK_PATH = repository_lock_path
        manager.COMPATIBILITY_PATH = repository_compatibility_path
        manager.CONTRACT_TRANSACTION_ROOT = repository_contract_transaction_root
        cases += 1

    print(json.dumps({"status": "PASS", "cases": cases}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
