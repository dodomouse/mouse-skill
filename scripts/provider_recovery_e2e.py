#!/usr/bin/env python3
"""Opt-in recovery acceptance of an already installed, real Provider group.

R0 is supplied by the standard root installer. This driver uses only Manager's
existing failure/pause points and the root installer's normal recovery entry;
it does not implement, replace or simulate installation/recovery operations.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import provider_e2e as e2e
import provider_manager as manager

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = ("graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli")
OUTPUT_LIMIT = 8 * 1024 * 1024


def require(condition: Any, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _direct_directory(raw: str | Path) -> Path:
    path = Path(os.path.abspath(raw))
    require(path.is_dir() and not e2e._is_indirect(path) and path.resolve(strict=True) == path,
            f"acceptance directory is missing or indirect: {path}")
    return path


def _reference(path: Path, root: Path) -> dict[str, Any]:
    path = e2e._direct_file(path, root, maximum=OUTPUT_LIMIT)
    raw = path.read_bytes()
    return {"path": path.relative_to(root).as_posix(), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def _mkdir(root: Path, relative: str) -> Path:
    parts = Path(relative).parts
    require(parts and not Path(relative).is_absolute() and not any(part in {".", ".."} for part in parts),
            "recovery output path must be a direct relative path")
    current = root
    for part in parts:
        current = current / part
        if current.exists() or current.is_symlink():
            _direct_directory(current)
        else:
            current.mkdir()
    return current


def _write(root: Path, relative: str, value: Any) -> dict[str, Any]:
    path = root / relative
    if path.parent != root:
        _mkdir(root, str(Path(relative).parent))
    require(path.parent.resolve(strict=True) == path.parent and e2e._inside(path.parent, root), "recovery output escaped its root")
    raw = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    require(0 < len(raw) <= OUTPUT_LIMIT, f"bounded recovery report exceeded its size: {relative}")
    require(not path.exists() and not path.is_symlink(), f"recovery artifact already exists: {path}")
    with path.open("xb") as output:
        output.write(raw)
    return _reference(path, root)


def _clean_environment() -> dict[str, str]:
    environment = dict(os.environ)
    for key in list(environment):
        if key.startswith("WUYONG_PROVIDER_TEST_") or key == "WUYONG_PROVIDER_TEST_MODE":
            environment.pop(key)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONUTF8"] = "1"
    return environment


def _containment() -> Any:
    spec = importlib.util.spec_from_file_location("_real_recovery_containment", manager.PROCESS_CONTAINMENT)
    require(spec and spec.loader, "canonical process containment is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _command(root: Path, name: str, argv: list[str], *, environment: dict[str, str],
             timeout: int = 1800, pause: str = "", install_root: Path | None = None,
             baseline_installation_id: str = "") -> dict[str, Any]:
    """Bound only this command tree; retain actual stdout, exit and pause evidence."""
    directory = root / "recovery" / name
    require(not directory.exists() and not directory.is_symlink(), "recovery command artifact already exists")
    _mkdir(root, f"recovery/{name}")
    ready = directory / "pause.json"
    if pause:
        environment = {**environment, "WUYONG_PROVIDER_TEST_PAUSE_AT": pause,
                       "WUYONG_PROVIDER_TEST_PAUSE_FILE": str(ready)}
    started = time.monotonic()
    observed_pause: dict[str, Any] | None = None
    journal: dict[str, Any] | None = None
    phase_observations: list[dict[str, Any]] = []
    next_observation = started
    error = ""
    with (directory / "stdout.log").open("xb") as stdout, (directory / "stderr.log").open("xb") as stderr:
        process = _containment().spawn_contained(argv, cwd=ROOT, env=environment, stdout=stdout, stderr=stderr)
        try:
            while process.poll() is None:
                if any(path.stat().st_size > OUTPUT_LIMIT for path in (directory / "stdout.log", directory / "stderr.log")):
                    raise RuntimeError("command output exceeded its bound")
                if baseline_installation_id and install_root and time.monotonic() >= next_observation and not any(
                    item["state"] == "skills-committed" for item in phase_observations
                ):
                    next_observation = time.monotonic() + 0.5
                    # Read-only extra evidence. Atomic publication/removal can race a
                    # sample; the unique failure point remains the deterministic oracle.
                    managed = install_root / manager.MANAGED_DIRECTORY
                    try:
                        runtime = json.loads((managed / manager.RUNTIME_MANIFEST).read_text(encoding="utf-8"))
                        if runtime.get("installation_id") != baseline_installation_id:
                            owner = json.loads((managed / manager.INSTALL_LOCK / manager.TRANSACTION_OWNER).read_text(encoding="utf-8"))
                            transaction = Path(str(owner.get("transaction_root") or ""))
                            require(transaction.parent == managed, "phase observation transaction escaped the installation")
                            _direct_directory(transaction)
                            durable = manager._load_transaction_journal(transaction / manager.TRANSACTION_MARKER,
                                                                        "real recovery phase observation")
                            observed = {"state": durable.get("state"), "transaction_id": durable.get("transaction_id"),
                                        "runtime_installation_id": runtime.get("installation_id")}
                            require(observed["transaction_id"] == observed["runtime_installation_id"],
                                    "phase observation runtime and transaction identities disagree")
                            if observed not in phase_observations and len(phase_observations) < 32:
                                phase_observations.append(observed)
                    except (OSError, json.JSONDecodeError, manager.ProviderError):
                        pass
                if pause and ready.is_file():
                    observed_pause = e2e._json_file(ready, root)
                    require(observed_pause.get("state") == pause and isinstance(observed_pause.get("pid"), int),
                            "installer pause marker is malformed")
                    require(install_root is not None, "pause observation lacks an installation root")
                    owner = e2e._json_file(install_root / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK / manager.TRANSACTION_OWNER,
                                           install_root)
                    transaction_root = Path(str(owner.get("transaction_root") or ""))
                    require(transaction_root.parent == install_root / manager.MANAGED_DIRECTORY,
                            "pause owner transaction escaped the managed installation")
                    _direct_directory(transaction_root)
                    durable = manager._load_transaction_journal(transaction_root / manager.TRANSACTION_MARKER,
                                                                 "real recovery pause observation")
                    require(owner.get("owner_pid") == observed_pause["pid"] and durable.get("owner_pid") == observed_pause["pid"]
                            and durable.get("transaction_id") == owner.get("transaction_id"),
                            "pause marker is not bound to the real installation owner")
                    require(durable.get("state") == "snapshot-promoted", "interruption missed snapshot promotion")
                    journal = {key: durable.get(key) for key in (
                        "state", "transaction_id", "initial_installation_present", "previous_snapshot_cleanup_identity",
                        "committed_skills", "committed_providers")}
                    # Keep the source journal digest and bounded identities, not a multi-GB snapshot.
                    journal["journal_sha256"] = hashlib.sha256(json.dumps(durable, sort_keys=True).encode()).hexdigest()
                    journal.pop("previous_snapshot_cleanup_identity", None)
                    journal["previous_snapshot_present"] = (install_root / manager.MANAGED_DIRECTORY / manager.PREVIOUS_INSTALL / manager.SNAPSHOT_MANIFEST).is_file()
                    break
                require(time.monotonic() - started < timeout, f"command timed out after {timeout} seconds")
                time.sleep(0.1)
        except Exception as exc:
            error = str(exc)
        finally:
            background = process.background_processes_started
            process.terminate_tree()
            exit_code = process.wait(timeout=30)
        if pause and not observed_pause:
            error = error or f"installer exited without reaching pause {pause}"
    references = {}
    for channel in ("stdout", "stderr"):
        path = directory / f"{channel}.log"
        # Empty stderr is legitimate diagnostic output; required JSON is validated separately.
        if path.stat().st_size:
            references[channel] = _reference(path, root)
    result = {"argv": argv, "cwd": str(ROOT), "exit_code": exit_code,
              "elapsed_seconds": round(time.monotonic() - started, 3), "process_tree_closed": True,
              "background_processes_started": background, "interrupted": bool(observed_pause),
              "pause": observed_pause, "journal": journal, "phase_observations": phase_observations,
              "outputs": references, "error": error}
    result["record"] = _write(root, f"recovery/{name}/command.json", result)
    require(not error, f"{name}: {error}; see {result['record']['path']}")
    require(not background, f"{name}: an unexpected background process was observed")
    return result


def _json_output(command: dict[str, Any], root: Path) -> dict[str, Any]:
    output = command.get("outputs", {}).get("stdout")
    require(output, "command did not produce JSON stdout")
    return e2e._json_file(root / output["path"], root, maximum=OUTPUT_LIMIT)


def _identity(install_root: Path) -> dict[str, Any]:
    receipt = e2e._installation_receipt(install_root)
    runtime = e2e._json_file(install_root / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST, install_root)
    require(runtime.get("installation_id") == receipt["installation_id"], "runtime and receipt installations disagree")
    skills = {}
    for row in e2e._public_skill_rows():
        path = install_root / row["name"]
        marker = path / ".aiskill-managed.json"
        skills[row["name"]] = {"payload": e2e._skill_payload_identity(path), "root_identity": [path.stat().st_dev, path.stat().st_ino],
                                "root_mode": stat.S_IMODE(path.stat().st_mode),
                                "marker_sha256": hashlib.sha256(marker.read_bytes()).hexdigest()}
    metadata = {}
    for filename in (manager.RUNTIME_MANIFEST, manager.INSTALL_RECEIPT):
        path = install_root / manager.MANAGED_DIRECTORY / filename
        metadata[filename] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                              "mode": stat.S_IMODE(path.stat().st_mode),
                              "identity": [path.stat().st_dev, path.stat().st_ino]}
    return {"installation_id": receipt["installation_id"], "lock_digest": runtime["lock_digest"],
            "providers": runtime["providers"], "skills": skills, "metadata": metadata}


def _restoration_inode_changes(before: dict[str, Any], after: dict[str, Any], *, snapshot: bool) -> list[dict[str, Any]]:
    """Permit only recorded inode changes from the formal historical copy.

    Manager snapshots copy the two metadata files and public Skill directories.
    Restoring those copies preserves their complete content, modes and device,
    but their inode cannot be required to equal the pre-snapshot live inode.
    Provider identities, payload digests and every other field remain exact.
    """
    if not snapshot:
        require(before == after, "old Provider/Skill combination, file identities or metadata were not restored")
        return []
    normalized = copy.deepcopy(after)
    changes = []
    locations = [("metadata", name, "identity") for name in (manager.RUNTIME_MANIFEST, manager.INSTALL_RECEIPT)]
    locations += [("skills", name, "root_identity") for name in before["skills"]]
    for group, name, field in locations:
        old = before[group][name][field]
        current = normalized[group][name][field]
        require(isinstance(old, list) and isinstance(current, list) and len(old) == len(current) == 2
                and all(type(value) is int and value >= 0 for value in [*old, *current]) and old[1] > 0 and current[1] > 0,
                "snapshot restoration has invalid recorded file identity")
        if old[1] != current[1]:
            changes.append({"path": f"{group}/{name}/{field}", "before": old[1], "after": current[1]})
            current[1] = old[1]
    require(before == normalized, "snapshot restoration changed content, modes, device or Provider identities")
    return sorted(changes, key=lambda row: row["path"])


def _smoke(install_root: Path, root: Path, relative: str) -> dict[str, Any]:
    """Real installed CodeGraph, Archify, XERJ and Moli browser execution."""
    require(os.environ.get("WUYONG_PROVIDER_TEST_MODE") != "1", "recovery smoke refuses fixture test mode")
    hub = e2e._installed_hub(install_root)
    resolver = e2e._load(hub, "provider_resolver.py", "_real_recovery_resolver")
    runner = e2e._load(hub, "provider_runner.py", "_real_recovery_runner")
    require(Path(resolver.__file__).parent == hub and Path(runner.__file__).parent == hub, "recovery smoke loaded a development Hub")
    installation_id = e2e._installation_receipt(install_root)["installation_id"]
    workspace = root / relative / "fixture"
    artifacts = root / relative / "runtime"
    require(not workspace.exists() and not artifacts.exists(), "recovery smoke output already exists")
    _mkdir(root, f"{relative}/fixture")
    _mkdir(root, f"{relative}/runtime")
    (workspace / "service.js").write_text("export function execute(value) { return value.trim().toLowerCase(); }\n", encoding="utf-8")
    checks = []
    index = e2e._run(runner, resolver, install_root, e2e._request("codegraph", "index", workspace, artifacts), installation_id)
    raw = e2e._artifact_by_kind(index["receipt"], "provider-raw-output")
    output = e2e._json_file(raw["path"], artifacts)
    require(output.get("status") == "success" and output.get("filesIndexed", 0) > 0 and output.get("nodesCreated", 0) > 0,
            "recovered CodeGraph did not build a real index")
    checks.append({"provider": "codegraph", "capability": "index", "status": "PASS", "receipt": e2e._receipt_summary(index["receipt"])})
    query = e2e._run(runner, resolver, install_root, e2e._request("codegraph", "symbol-search", workspace, artifacts, query="execute"), installation_id)
    matches = [node for node in e2e._candidate_bundle(query, "codegraph").get("candidate_nodes", [])
               if str(node.get("name") or node.get("label") or "").casefold() == "execute"
               and node.get("file_path") == "service.js" and isinstance(node.get("start_line"), int) and node["start_line"] > 0
               and node.get("wuyong_status") == "candidate"]
    require(matches, "recovered CodeGraph query lacks execute with source location and candidate boundary")
    checks.append({"provider": "codegraph", "capability": "symbol-search", "status": "PASS", "matched_symbol": "execute",
                   "relative_file": "service.js", "start_line": matches[0]["start_line"], "receipt": e2e._receipt_summary(query["receipt"])})
    shutil.copy2(ROOT / "3rd-project/archify/archify/examples/web-app.architecture.json", workspace / "input.json")
    validation = e2e._run(runner, resolver, install_root, e2e._request("archify", "validate", workspace, artifacts,
                           diagram_type="architecture", input_path="input.json"), installation_id)
    receipt = e2e._candidate_bundle(validation, "archify").get("validation_receipt") or {}
    require(receipt.get("ok") is True and receipt.get("checks") and all(row.get("ok") is True for row in receipt["checks"])
            and receipt.get("composition", {}).get("status") == "pass"
            and receipt.get("composition", {}).get("summary", {}).get("errors") == 0, "recovered Archify validation failed")
    checks.append({"provider": "archify", "capability": "validate", "status": "PASS", "checks_passed": len(receipt["checks"]),
                   "composition_status": "pass", "receipt": e2e._receipt_summary(validation["receipt"])})
    search = e2e._load(hub.parent / "local-search", "xerj_search.py", "_real_recovery_xerj")
    require(Path(search.__file__).parent == hub.parent / "local-search", "recovery loaded development XERJ adapter")
    xerj = search.retrieve(install_root, workspace, "execute trim", ["service.js"], timeout_seconds=60)
    source_hash = hashlib.sha256((workspace / "service.js").read_bytes()).hexdigest()
    require(xerj.get("status") == "ok" and xerj.get("cleanup") == "complete"
            and xerj.get("installation_id") == installation_id
            and any(row.get("path") == "service.js" and row.get("source_sha256") == source_hash
                    and row.get("authority") == "retrieval-candidate" for row in xerj.get("passages", [])),
            "recovered XERJ search or owned process cleanup failed")
    persisted = _write(root, f"{relative}/xerj-search-summary.json", xerj)
    moli = e2e._moli_fetch_smoke(install_root, resolver, workspace, artifacts)
    moli_persisted = _write(root, f"{relative}/moli-browser-summary.json", moli)
    return {"status": "PASS", "installation_id": installation_id, "installed_hub": str(hub), "checks": checks,
            "xerj_search": xerj, "xerj_source_root": str(workspace), "moli_fetch": moli,
            "persisted_artifacts": [persisted, moli_persisted]}


def _usable(install_root: Path, root: Path, name: str, environment: dict[str, str]) -> dict[str, Any]:
    installation_id = e2e._installation_receipt(install_root)["installation_id"]
    cli = install_root / "wuyong-task-wizard/scripts/provider_cli.py"
    base = [sys.executable, "-B", str(cli), "--install-root", str(install_root)]
    doctor_artifacts = root / "recovery" / f"{name}-doctor-artifacts"
    require(not doctor_artifacts.exists() and not doctor_artifacts.is_symlink(), "recovery doctor artifact directory already exists")
    _mkdir(root, f"recovery/{name}-doctor-artifacts")
    doctor = _command(root, f"{name}-doctor", [*base, "doctor", "--artifact-root", str(doctor_artifacts)], environment=environment)
    report = _json_output(doctor, root)
    require(doctor["exit_code"] == 0 and report.get("status") == "pass" and len(report.get("checks", [])) == len(PROVIDERS),
            "recovered installed CLI doctor did not pass all required Providers")
    require({row.get("provider_id") for row in report["checks"]} == set(PROVIDERS)
            and all(row.get("status") == "pass" and row.get("resolution") == "managed"
                    and row.get("receipt", {}).get("installation_id") == installation_id for row in report["checks"]),
            "recovered doctor did not execute the required managed identities")
    resolutions = {}
    for provider in PROVIDERS:
        result = _command(root, f"{name}-resolve-{provider}", [*base, "resolve", provider], environment=environment)
        resolved = _json_output(result, root)
        row = resolved.get("provider", {})
        require(result["exit_code"] == 0 and resolved.get("status") == "pass" and row.get("id") == provider
                and row.get("installation_id") == installation_id and row.get("resolution") == "managed"
                and row.get("execution_protocol") != "fixture-json-v1", "recovery resolved a non-real Provider identity")
        resolutions[provider] = result["outputs"]["stdout"]
    # A clean child prevents test fault environment or stale Python imports crossing into runtime checks.
    smoke = _command(root, f"{name}-capabilities", [sys.executable, "-B", str(Path(__file__).resolve()),
                     str(install_root), "--artifact-root", str(root), "--smoke-only", name], environment=environment)
    smoke_report = _json_output(smoke, root)
    require(smoke["exit_code"] == 0 and smoke_report.get("status") == "PASS"
            and smoke_report.get("installation_id") == installation_id, "post-recovery real capabilities failed")
    return {"status": "PASS", "installation_id": installation_id, "doctor": doctor["outputs"]["stdout"],
            "resolutions": resolutions, "capability_e2e": smoke["outputs"]["stdout"]}


def _failure(command: dict[str, Any], root: Path, expected: str) -> dict[str, Any]:
    payload = _json_output(command, root)
    require(command["exit_code"] != 0 and payload.get("status") == "blocked", "expected install failure was a successful/no-op command")
    failure = json.loads(payload.get("error") or "{}")
    require(failure.get("schema_version") == "wuyong-provider-install-failure/v1" and failure.get("status") == "rolled-back"
            and expected in str(failure.get("error")) and failure.get("rollback_problems") == [],
            "installer failed at the wrong boundary or did not complete rollback")
    return failure


def run(args: argparse.Namespace) -> dict[str, Any]:
    root = _direct_directory(args.artifact_root)
    install_root = _direct_directory(args.install_root)
    test_home = _direct_directory(args.test_home)
    require(Path(os.path.abspath(os.environ.get("HOME", ""))) == test_home, "--test-home must equal the explicitly isolated HOME")
    require(Path(os.path.abspath(os.environ.get("AISKILL_SKILLS_ROOT", ""))) == install_root,
            "AISKILL_SKILLS_ROOT must explicitly select this test installation")
    codex_home = Path(os.path.abspath(os.environ.get("CODEX_HOME") or str(test_home / ".codex")))
    require(e2e._inside(codex_home, test_home), "legacy Provider CODEX_HOME must remain inside the isolated test HOME")
    if os.name == "nt":
        for key in ("USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            value = Path(os.path.abspath(os.environ.get(key, "")))
            require(e2e._inside(value, test_home), f"{key} must remain inside the isolated test HOME")
    if os.name != "nt":
        import pwd
        require(test_home != Path(pwd.getpwuid(os.getuid()).pw_dir).resolve(), "refusing recovery injection in the native account HOME")
        require(os.geteuid() != 0, "real Provider recovery cannot run as root")
    require(os.environ.get("WUYONG_PROVIDER_TEST_MODE") != "1", "outer recovery acceptance must not run in fixture mode")
    require(not (root / "provider-real-recovery.json").exists(), "recovery evidence root already has a result")
    source = _reference(root / "source-provenance.json", root)
    environment = _clean_environment()
    base = [sys.executable, "-B", str(ROOT / "scripts/provider_manager.py"), "install", "--scope", "user",
            "--target-root", str(install_root), "--install-skills", "--install-mode", "copy", "--format", "json"]
    cache = args.offline_cache or os.environ.get("WUYONG_PROVIDER_OFFLINE_CACHE")
    if cache:
        base += ["--offline", "--offline-cache", str(_direct_directory(cache))]
    fault_environment = {**environment, "WUYONG_PROVIDER_TEST_MODE": "1"}
    scenarios: list[dict[str, Any]] = []
    report = {"schema_version": "wuyong-provider-real-recovery/v1", "status": "FAIL", "source_provenance_sha256": source["sha256"],
              "source_provenance": source, "install_root": str(install_root), "test_home": str(test_home), "scenarios": scenarios}
    try:
        baseline = _identity(install_root)
        report["installation_id"] = baseline["installation_id"]
        baseline_reference = _write(root, "recovery/baseline-identity.json", baseline)
        restored_snapshot_identity = None
        def scenario(name: str, stage: str, command: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
            nonlocal restored_snapshot_identity
            after = _identity(install_root)
            after_reference = _write(root, f"recovery/{name}-identity.json", after)
            if name == "R4":
                require(restored_snapshot_identity is not None and after == restored_snapshot_identity,
                        "R4: installation changed after the completed snapshot restoration")
            inode_changes = _restoration_inode_changes(baseline, after, snapshot=name in {"R3", "R4"})
            if name == "R3":
                restored_snapshot_identity = after
            usability = _usable(install_root, root, name, environment)
            row = {"id": name, "executed": True, "status": "PASS", "stage": stage,
                   "expected_failure": name in {"R1", "R2", "R3"}, "exit_code": command["exit_code"] if command else 0,
                   "recovery_status": "pass", "installation_id_before": baseline["installation_id"],
                   "installation_id_after": after["installation_id"], "identity_before": baseline_reference,
                   "identity_after": after_reference, "post_recovery": usability,
                   "identity_restoration": "historical-snapshot-reconstruction" if name in {"R3", "R4"} else "exact",
                   "inode_changes": inode_changes,
                   **extra}
            if command:
                row["failure_command"] = command["record"]
            scenarios.append(row)
            return row
        scenario("R0", "standard-root-installation-baseline")
        failed = _command(root, "R1-existing-failure", [*base, "--fail-at", "stage:graphify"], environment=fault_environment)
        failure = _failure(failed, root, "injected provider stage failure: graphify")
        require(failure["installation_id"] != baseline["installation_id"], "R1 did not begin a new transaction")
        fresh = root / "recovery" / "fresh-install-root"
        fresh_base = list(base)
        fresh_base[fresh_base.index("--target-root") + 1] = str(fresh)
        empty = _command(root, "R1-empty-failure", [*fresh_base, "--fail-at", "stage:graphify"], environment=fault_environment)
        _failure(empty, root, "injected provider stage failure: graphify")
        require(not (fresh / manager.MANAGED_DIRECTORY / manager.RUNTIME_MANIFEST).exists()
                and not (fresh / manager.MANAGED_DIRECTORY / manager.INSTALL_RECEIPT).exists()
                and not any((fresh / row["name"]).exists() for row in e2e._public_skill_rows()),
                "first-root failure published a false active installation or public Skill")
        scenario("R1", "provider-stage-before-publication", failed, expected_error="injected provider stage failure: graphify",
                 stage_evidence=failed["outputs"]["stdout"], empty_root_failure=empty["record"], public_skills_update_started=False)
        failed = _command(root, "R2-cross-failure", [*base, "--fail-at", "cross"], environment=fault_environment,
                          install_root=install_root, baseline_installation_id=baseline["installation_id"])
        failure = _failure(failed, root, "injected cross verification failure")
        require(failure["installation_id"] != baseline["installation_id"], "R2 did not enter a real replacement transaction")
        scenario("R2", "cross-verification-after-provider-and-skill-commit", failed,
                 expected_error="injected cross verification failure", stage_evidence=failed["outputs"]["stdout"],
                 stage_oracle="Manager cross failure point is reachable only after real Provider verification and Provider/Skill commit")
        interrupted = _command(root, "R3-interrupted", [*base, "--fail-at", "force-transaction"], environment=fault_environment,
                               pause="previous-snapshot-promoted", install_root=install_root)
        require(interrupted["exit_code"] != 0 and interrupted["interrupted"]
                and interrupted["journal"]["previous_snapshot_present"], "R3 did not interrupt the real promoted historical snapshot")
        # The new runtime exists but its final success receipt has not been published.
        current = install_root / manager.MANAGED_DIRECTORY / manager.INSTALL_RECEIPT
        require(not current.exists(), "interrupted transaction already published a success receipt")
        if os.name == "nt":
            executable = shutil.which("pwsh")
            require(executable, "PowerShell is required to reenter the standard Windows root installer")
            root_argv = [executable, "-NoProfile", "-File", str(ROOT / "install.ps1"), "--scope", "user", "--copy"]
        else:
            root_argv = ["bash", str(ROOT / "install.sh"), "--scope", "user", "--copy"]
        if cache:
            root_argv += ["--offline-cache", str(_direct_directory(cache))]
        recovered = _command(root, "R3-root-reentry", root_argv, environment=environment)
        require(recovered["exit_code"] == 0, "standard root installer failed interrupted recovery reentry")
        require(not (install_root / manager.MANAGED_DIRECTORY / manager.INSTALL_LOCK).exists(), "recovery retained an active install lock")
        scenario("R3", "previous-snapshot-promoted", interrupted, stage_evidence=interrupted["record"],
                 recovery_command=recovered["record"], expected_error="owned process tree interrupted before final receipt publication",
                 process_tree_closed=interrupted["process_tree_closed"])
        scenario("R4", "post-recovery-real-installed-capabilities")
        report["status"] = "PASS"
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        _write(root, "provider-real-recovery.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("install_root")
    parser.add_argument("--artifact-root", required=True)
    parser.add_argument("--test-home")
    parser.add_argument("--offline-cache")
    parser.add_argument("--smoke-only", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.environ.get("WUYONG_EXTERNAL_PROVIDER_E2E") != "1":
        print(json.dumps({"status": "SKIP", "reason": "set WUYONG_EXTERNAL_PROVIDER_E2E=1"}))
        return 0
    try:
        if args.smoke_only:
            require(args.smoke_only in {"R0", "R1", "R2", "R3", "R4"}, "invalid internal recovery smoke name")
            result = _smoke(_direct_directory(args.install_root), _direct_directory(args.artifact_root), f"recovery/{args.smoke_only}-smoke")
        else:
            require(args.test_home, "--test-home is required for real recovery injection")
            result = run(args)
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
