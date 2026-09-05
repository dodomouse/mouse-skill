#!/usr/bin/env python3
"""Direct security and retained-capability tests for the minimal orchestrator."""

from __future__ import annotations

import copy
import errno
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_orchestrator.py.source"


def load_orchestrator():
    loader = importlib.machinery.SourceFileLoader("minimal_workflow_orchestrator", str(SOURCE))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise RuntimeError("cannot create orchestrator source spec")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ORCH = load_orchestrator()


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def minimal_contract() -> dict:
    return {
        "workflow_id": "wf-test",
        "source_run_id": "run-test",
        "admission_id": "admission-test",
        "primary_goal": "exercise deterministic workflow state",
        "primary_output": "verified artifacts",
        "allowed_reads": ["src", "tests"],
        "allowed_writes": ["src"],
        "allowed_files": ["src", "tests"],
        "no_touch": [".git", "secrets"],
        "max_iterations": 10,
        "same_failure_limit": 3,
        "no_progress_limit": 2,
        "auto_commit_policy": "forbidden",
        "auto_push_policy": "forbidden",
        "snapshot_binding": {"snapshot_revision": 4, "snapshot_digest": "a" * 64},
        "work_units": [
            {
                "work_unit_id": "unit-one",
                "depends_on": [],
                "allowed_paths": ["src/one.py"],
                "acceptance": ["one accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            },
            {
                "work_unit_id": "unit-two",
                "depends_on": ["unit-one"],
                "allowed_paths": ["src"],
                "acceptance": ["two accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            },
        ],
    }


class OrchestratorContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="workflow-orchestrator-")
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir(parents=True)
        self.runtime = self.project / "codex_artifact" / "aiskill-runtime"
        self.contract_path = self.project / "managed-contract.json"
        write_json(self.contract_path, minimal_contract())

    def initialize(self) -> tuple[Path, dict]:
        result = ORCH.initialize_runtime(self.contract_path, self.project, self.runtime)
        self.assertEqual(result["status"], "runtime_initialized", result)
        state_path = Path(result["workflow_state"])
        return state_path, ORCH.load_state(state_path)

    def write_canonical_bounded_state(
        self,
        path: Path,
        *,
        same_failure_limit: int = 3,
    ):
        os.environ["WUYONG_AUTONOMOUS_AUTHORITY_KEY"] = (
            "test-only-autonomous-authority-key-32-bytes"
        )
        key = json.loads(
            (ROOT / "test" / "fixtures" / "autonomous-runner-rsa-key.json").read_text(
                encoding="utf-8"
            )
        )
        os.environ["WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY"] = (
            f"rsa-v1:{key['n']}:{key['e']}"
        )
        os.environ.pop("WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY", None)
        loop = ORCH.canonical_autonomous_loop()
        policy = loop.build_loop_policy(
            {
                "task_kind": "small-task",
                "task_type": "execution",
                "final_goal_provided": True,
                "autonomous_execution_requested": True,
                "independent_verifier_available": True,
                "loop_policy": "auto",
                "max_iterations": 10,
                "same_failure_limit": same_failure_limit,
                "no_progress_limit": 2,
            }
        )
        recovery_contract = {
            "admission_id": "loop-one",
            "primary_goal": "bounded recovery",
            "primary_output": "verified state",
            "allowed_reads": ["**"],
            "allowed_writes": [],
            "allowed_files": [],
            "no_touch": [".git/**"],
            "max_change_budget": 1,
            "implementation_root": str(self.project.resolve()),
            "execution_cwd": str(self.project.resolve()),
            "verification_command": [
                str(Path(sys.executable).resolve()),
                "-m",
                "unittest",
            ],
            "done_when": ["verification passes"],
            "stop_when": ["budget exhausted"],
            "evidence_required": ["test output"],
            "policy_decision": {
                "decision": "allow",
                "decision_id": "policy-orchestrator",
                "allowed_actions": ["bounded-recovery", "execute-work-unit"],
            },
            "verifier_contract": {
                "status": "pass",
                "verifier_id": "verifier-orchestrator",
            },
            "test_oracle_contract": {
                "status": "pass",
                "oracle_id": "oracle-orchestrator",
            },
            "budget_envelope": loop.materialize_budget_envelope(
                None, max_change_budget=1
            ),
        }
        authority = loop._mint_managed_admission_authority(
            recovery_contract,
            wizard_decision_sha256="a" * 64,
            policy_request_sha256="b" * 64,
            policy_authorization_instruction_sha256="c" * 64,
        )
        admission_binding = loop.build_managed_admission_binding(
            recovery_contract, authority
        )
        state = loop.new_loop_state(
            "loop-one",
            "bounded recovery",
            policy,
            admission_binding=admission_binding,
            managed_runtime=True,
        )
        loop.save_loop_state(path, state, self.runtime)
        return loop

    def create_directory_link(self, link: Path, target: Path) -> None:
        try:
            link.symlink_to(target, target_is_directory=True)
            return
        except OSError as exc:
            if sys.platform != "win32":
                self.skipTest(f"symlink privilege unavailable: {exc}")
            junction = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(target)],
                text=True,
                capture_output=True,
                check=False,
            )
            if junction.returncode != 0:
                self.skipTest(
                    f"symlink privilege unavailable and junction creation failed: {exc}; "
                    f"{junction.stderr.strip()}"
                )

    def test_retired_method_layer_is_absent(self) -> None:
        source = SOURCE.read_text(encoding="utf-8-sig")
        forbidden = (
            "VERIFIER_CHALLENGES",
            "readonly-ref-analyzer",
            "resolve_pattern_plan",
            "skeleton_only",
            "primitive_sequence",
            "continuous_refill",
            "host_refill_event_contract",
            'add_parser("plan")',
            'add_parser("build-verifier-wave")',
            'add_parser("build-ref-matrix")',
            'add_parser("build-ref-cache-manifest")',
            'add_parser("synthesize-ref-history")',
            'add_parser("synthesize")',
            'add_parser("closeout")',
            'add_parser("start-background-runtime")',
        )
        for marker in forbidden:
            self.assertNotIn(marker, source)
        help_result = subprocess.run(
            [sys.executable, str(SOURCE), "--help"],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        for command in (
            "plan", "build-verifier-wave", "build-ref-matrix",
            "build-ref-cache-manifest", "synthesize-ref-history", "synthesize",
            "closeout", "start-background-runtime", "stop-background-runtime",
        ):
            self.assertNotIn(f"{command},", help_result.stdout)
        retired = subprocess.run(
            [sys.executable, str(SOURCE), "plan"],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(retired.returncode, 2)

    def test_contract_scope_and_identifier_fail_closed(self) -> None:
        good = minimal_contract()
        self.assertEqual(ORCH.validate_contract_data(good), [])
        for raw, expected in ((".", "."), ("./x", "x"), ("x/", "x")):
            with self.subTest(compatible_path=raw):
                self.assertEqual(ORCH.normalize_repo_path(raw), expected)
        for raw in (
            "", "/etc/passwd", "//server/share/file", "C:/temp/file",
            "C:\\temp\\file", "https://example.invalid/file", "src\\file",
            "src/../outside", "src\x00file",
        ):
            with self.subTest(unsafe_path=raw):
                with self.assertRaisesRegex(ValueError, "unsafe repository path"):
                    ORCH.normalize_repo_path(raw)
        cases: list[tuple[str, dict]] = []
        empty = copy.deepcopy(good)
        empty["work_units"] = []
        cases.append(("empty", empty))
        traversal = copy.deepcopy(good)
        traversal["workflow_id"] = "../../escape"
        cases.append(("workflow traversal", traversal))
        work_unit_traversal = copy.deepcopy(good)
        work_unit_traversal["work_units"][0]["work_unit_id"] = "../escape"
        cases.append(("work-unit traversal", work_unit_traversal))
        outside = copy.deepcopy(good)
        outside["work_units"][0]["allowed_paths"] = ["docs/outside.md"]
        cases.append(("outside admission", outside))
        no_touch = copy.deepcopy(good)
        no_touch["allowed_files"].append("secrets")
        no_touch["work_units"][0]["allowed_paths"] = ["secrets/token"]
        cases.append(("no-touch", no_touch))
        for label, field, unsafe in (
            ("absolute admission", "allowed_reads", "/etc/passwd"),
            ("drive admission", "allowed_writes", "C:/temp/file"),
            ("UNC no-touch", "no_touch", "//server/share/file"),
        ):
            candidate = copy.deepcopy(good)
            candidate[field] = [unsafe]
            cases.append((label, candidate))
        unsafe_unit = copy.deepcopy(good)
        unsafe_unit["work_units"][0]["allowed_paths"] = ["https://example.invalid/file"]
        cases.append(("URI work-unit path", unsafe_unit))
        empty_acceptance = copy.deepcopy(good)
        empty_acceptance["work_units"][0]["acceptance"] = []
        cases.append(("empty acceptance", empty_acceptance))
        retired_field = copy.deepcopy(good)
        retired_field["pattern_plan"] = {"x": 1}
        cases.append(("retired field", retired_field))
        for label, candidate in cases:
            with self.subTest(label=label):
                self.assertTrue(ORCH.validate_contract_data(candidate))

        invalid_contract = copy.deepcopy(good)
        invalid_contract["allowed_reads"] = ["/etc/passwd"]
        invalid_path = self.project / "invalid-absolute-contract.json"
        write_json(invalid_path, invalid_contract)
        invalid_runtime = self.project / "codex_artifact" / "invalid-runtime"
        blocked = ORCH.initialize_runtime(invalid_path, self.project, invalid_runtime)
        self.assertEqual(blocked["error_code"], "invalid_contract")
        self.assertEqual(list(invalid_runtime.rglob("workflow-state.json")), [])

    def test_runtime_root_and_state_path_are_project_local(self) -> None:
        outside = Path(self.temp.name) / "outside-runtime"
        blocked = ORCH.initialize_runtime(self.contract_path, self.project, outside)
        self.assertEqual(blocked["error_code"], "runtime_root_outside_project_artifact_root")
        state_path, state = self.initialize()
        forged = self.runtime / "forged-state.json"
        write_json(forged, state)
        with self.assertRaisesRegex(ValueError, "not canonical"):
            ORCH.load_state(forged)
        link = self.project / "codex_artifact" / "indirect"
        target = Path(self.temp.name) / "external-target"
        target.mkdir()
        self.create_directory_link(link, target)
        indirect = ORCH.initialize_runtime(
            self.contract_path, self.project, link / "runtime"
        )
        self.assertIn(indirect["error_code"], {"runtime_root_outside_project_artifact_root", "indirect_runtime_root"})

    def test_contract_atomic_swap_is_not_mixed_with_old_contract(self) -> None:
        replacement = minimal_contract()
        replacement["primary_goal"] = "replacement contract must not mix"
        replacement["work_units"][0]["acceptance"] = ["replacement acceptance"]
        replacement_path = self.project / "replacement.json"
        write_json(replacement_path, replacement)
        original_reader = ORCH.read_json_bound
        contract_reads = 0

        def swap_between_reads(path: Path, trusted_root: Path):
            nonlocal contract_reads
            if Path(path).resolve() == self.contract_path.resolve():
                contract_reads += 1
                if contract_reads == 2:
                    os.replace(replacement_path, self.contract_path)
            return original_reader(path, trusted_root)

        with mock.patch.object(ORCH, "read_json_bound", side_effect=swap_between_reads):
            result = ORCH.initialize_runtime(self.contract_path, self.project, self.runtime)
        self.assertEqual(result["error_code"], "contract_changed_during_initialization")
        self.assertEqual(list(self.runtime.rglob("workflow-state.json")), [])

    def test_untrusted_state_path_creates_no_external_lock_or_directory(self) -> None:
        state_path, state = self.initialize()
        external = Path(self.temp.name) / "external-state" / "forged.json"
        write_json(external, state)
        lock_path = external.with_name(f"{external.name}.update.lock")
        with self.assertRaisesRegex(ValueError, "not canonical|escapes trusted root"):
            ORCH.prepare_worker_dispatch(external, 0)
        self.assertFalse(lock_path.exists())

        missing = Path(self.temp.name) / "must-not-exist" / "nested" / "state.json"
        with self.assertRaises(FileNotFoundError):
            ORCH.prepare_worker_dispatch(missing, 0)
        self.assertFalse(missing.parent.exists())

        # A stale caller token is rejected before lock acquisition and cannot
        # mutate either the state bytes or its revision.
        ORCH.prepare_worker_dispatch(state_path, 0)
        before = state_path.read_bytes()
        lock_path = state_path.with_name(f"{state_path.name}.update.lock")
        lock_before = lock_path.read_bytes() if lock_path.exists() else b""
        with self.assertRaisesRegex(ValueError, "CAS revision mismatch"):
            ORCH.prepare_worker_dispatch(state_path, 0)
        self.assertEqual(state_path.read_bytes(), before)
        self.assertEqual(lock_path.read_bytes(), lock_before)

    def test_state_lock_is_canonical_hardened_and_bounded(self) -> None:
        state_path, _ = self.initialize()
        lock_path = state_path.with_name(f"{state_path.name}.update.lock")
        obsolete_lock = state_path.with_name(f"{state_path.name}.lock")
        with ORCH.state_lock(state_path):
            self.assertTrue(lock_path.is_file())
        self.assertFalse(obsolete_lock.exists())

        lock_path.unlink()
        hardlink_target = state_path.parent / "attacker-lock-target"
        hardlink_target.write_bytes(b"0")
        os.link(hardlink_target, lock_path)
        with self.assertRaisesRegex(ValueError, "exactly one link"):
            with ORCH.state_lock(state_path):
                self.fail("multiply-linked lock must never be acquired")
        lock_path.unlink()
        hardlink_target.unlink()

        if os.name != "nt":
            lock_path.write_bytes(b"0")
            lock_path.chmod(0o666)
            with self.assertRaisesRegex(ValueError, "writable by others"):
                with ORCH.state_lock(state_path):
                    self.fail("broadly writable lock must never be acquired")
            lock_path.chmod(0o600)
            lock_path.unlink()

        indirect_target = state_path.parent / "indirect-lock-target"
        indirect_target.mkdir()
        self.create_directory_link(lock_path, indirect_target)
        with self.assertRaisesRegex(ValueError, "indirect|non-regular"):
            with ORCH.state_lock(state_path):
                self.fail("indirect lock must never be acquired")
        if lock_path.is_symlink():
            lock_path.unlink()
        else:
            lock_path.rmdir()

        busy_errno = errno.EACCES if os.name == "nt" else errno.EAGAIN
        primitive = "msvcrt.locking" if os.name == "nt" else "fcntl.flock"
        with mock.patch.object(ORCH, "WORKFLOW_STATE_LOCK_TIMEOUT_SECONDS", 0.0):
            with mock.patch(primitive, side_effect=OSError(busy_errno, "busy")) as locked:
                with self.assertRaisesRegex(TimeoutError, "lock timeout"):
                    with ORCH.state_lock(state_path):
                        self.fail("contended lock must time out")
        self.assertEqual(locked.call_count, 1)

    def test_cli_reports_stable_state_lock_timeout(self) -> None:
        with mock.patch.object(
            ORCH, "prepare_worker_dispatch", side_effect=TimeoutError("workflow state lock timeout")
        ):
            with mock.patch.object(ORCH, "emit", return_value=1) as emitted:
                exit_code = ORCH.main(
                    [
                        "prepare-worker-dispatch",
                        "--workflow-state",
                        "workflow-state.json",
                        "--expected-revision",
                        "0",
                    ]
                )
        self.assertEqual(exit_code, 1)
        payload = emitted.call_args.args[0]
        self.assertEqual(payload["error_code"], "workflow_state_lock_timeout")
        self.assertEqual(payload["recoverability"], "retry-same-operation")

    def test_atomic_replace_revalidates_parent_identity(self) -> None:
        target = self.runtime / "atomic" / "state.json"
        target.parent.mkdir(parents=True)
        original_stat = Path.stat
        parent_calls = 0

        def changed_parent(path: Path, *args, **kwargs):
            nonlocal parent_calls
            result = original_stat(path, *args, **kwargs)
            if path == target.parent and "follow_symlinks" not in kwargs:
                parent_calls += 1
                if parent_calls == 2:
                    return SimpleNamespace(st_dev=result.st_dev, st_ino=result.st_ino + 1)
            return result

        with mock.patch.object(Path, "stat", changed_parent):
            with self.assertRaisesRegex(ValueError, "state parent changed before replace"):
                ORCH.write_json_atomic(target, {"safe": True})
        self.assertFalse(target.exists())
        self.assertEqual(list(target.parent.glob("*.tmp-*")), [])
        self.assertEqual(parent_calls, 2)

    def test_dispatch_returns_all_nonconflicting_ready_work_units(self) -> None:
        contract = minimal_contract()
        contract["work_units"] = [
            {
                "work_unit_id": identifier,
                "depends_on": dependencies,
                "allowed_paths": [f"src/{identifier}.py"],
                "acceptance": [f"{identifier} accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            }
            for identifier, dependencies in (("unit-a", []), ("unit-b", []), ("unit-c", ["unit-a"]))
        ]
        write_json(self.contract_path, contract)

        state_path, _ = self.initialize()
        dispatch = ORCH.prepare_worker_dispatch(state_path, 0)

        self.assertEqual(dispatch["status"], "dispatch_ready")
        self.assertEqual(
            [record["work_unit_id"] for record in dispatch["dispatch_records"]],
            ["unit-a", "unit-b"],
        )

    def test_cas_identity_result_and_artifact_boundaries(self) -> None:
        state_path, state = self.initialize()
        self.assertEqual(state["revision"], 0)
        dispatch = ORCH.prepare_worker_dispatch(state_path, 0)
        self.assertEqual(dispatch["status"], "dispatch_ready")
        self.assertEqual(len(dispatch["dispatch_records"]), 1)
        assignment = dispatch["dispatch_records"][0]
        self.assertEqual(ORCH.load_state(state_path)["revision"], 1)
        with self.assertRaisesRegex(ValueError, "CAS revision mismatch"):
            ORCH.prepare_worker_dispatch(state_path, 0)
        self.assertEqual(ORCH.load_state(state_path)["revision"], 1)

        both = ORCH.record_assignment_event(
            state_path,
            expected_revision=1,
            event="dispatched",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="spawn-one",
        )
        self.assertEqual(both["error_code"], "worker_identity_must_be_strict_xor")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 1)

        incoming = self.runtime / "incoming" / "unit-one.json"
        unbound_result = {
            "work_unit_id": "unit-one",
            "assignment_id": assignment["assignment_id"],
            "runtime_agent_id": "agent-one",
            "status": "done",
            "evidence_links": ["evidence/unit-one.log"],
        }
        write_json(incoming, unbound_result)
        rejected = ORCH.ingest_worker_result(state_path, incoming, 1)
        self.assertEqual(rejected["error_code"], "assignment_identity_not_bound")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 1)

        accepted = ORCH.record_assignment_event(
            state_path,
            expected_revision=1,
            event="dispatched",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        self.assertEqual(accepted["status"], "assignment_event_recorded")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)
        changed = ORCH.record_assignment_event(
            state_path,
            expected_revision=2,
            event="reattached",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-two",
            spawn_call_id="",
        )
        self.assertEqual(changed["error_code"], "worker_identity_immutable")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)

        bad_result = {
            "work_unit_id": "unit-one",
            "assignment_id": assignment["assignment_id"],
            "runtime_agent_id": "agent-one",
            "status": "unknown_outcome",
            "process_identity": "pid-1",
            "evidence_links": ["../../outside.log"],
        }
        write_json(incoming, bad_result)
        rejected = ORCH.ingest_worker_result(state_path, incoming, 2)
        self.assertEqual(rejected["error_code"], "artifact_link_out_of_bounds")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)

        missing_process = copy.deepcopy(bad_result)
        missing_process["evidence_links"] = ["evidence/unit-one.log"]
        missing_process.pop("process_identity")
        write_json(incoming, missing_process)
        rejected = ORCH.ingest_worker_result(state_path, incoming, 2)
        self.assertEqual(rejected["error_code"], "unknown_outcome_process_identity_required")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)

        external_results = Path(self.temp.name) / "external-results"
        external_results.mkdir()
        result_store = state_path.parent / "worker-results"
        self.create_directory_link(result_store, external_results)
        safe_for_storage = copy.deepcopy(bad_result)
        safe_for_storage["evidence_links"] = ["evidence/unit-one.log"]
        write_json(incoming, safe_for_storage)
        rejected = ORCH.ingest_worker_result(state_path, incoming, 2)
        self.assertEqual(rejected["error_code"], "artifact_storage_unsafe")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)
        self.assertEqual(list(external_results.iterdir()), [])
        if result_store.is_symlink():
            result_store.unlink()
        else:
            result_store.rmdir()

        good_result = copy.deepcopy(bad_result)
        good_result["evidence_links"] = ["evidence/unit-one.log", "https://example.invalid/evidence/1"]
        write_json(incoming, good_result)
        ingested = ORCH.ingest_worker_result(state_path, incoming, 2)
        self.assertEqual(ingested["status"], "worker_result_ingested")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 3)
        reconciliation = self.runtime / "incoming" / "reconcile-unit-one.json"
        write_json(
            reconciliation,
            {
                "work_unit_id": "unit-one",
                "outcome": "done",
                "process_identity": "pid-1",
                "evidence_links": ["evidence/reconciled.log"],
            },
        )
        reconciliation_a = reconciliation.read_bytes()
        reconciliation_b = {
            "work_unit_id": "unit-one",
            "outcome": "failed",
            "process_identity": "pid-1",
            "evidence_links": ["evidence/swapped.log"],
        }
        original_reader = ORCH.read_json_bound

        def read_then_swap(path: Path, trusted_root: Path):
            captured = original_reader(path, trusted_root)
            if Path(path).resolve() == reconciliation.resolve():
                replacement = reconciliation.with_name("reconciliation-replacement.json")
                write_json(replacement, reconciliation_b)
                os.replace(replacement, reconciliation)
            return captured

        immutable_result_path = Path(ORCH.load_state(state_path)["results"]["unit-one"])
        immutable_result_bytes = immutable_result_path.read_bytes()
        with mock.patch.object(ORCH, "read_json_bound", side_effect=read_then_swap):
            with mock.patch.object(ORCH, "save_state", side_effect=RuntimeError("fault after receipt")):
                with self.assertRaisesRegex(RuntimeError, "fault after receipt"):
                    ORCH.reconcile_unknown_outcome(state_path, reconciliation, 3)
        after_fault = ORCH.load_state(state_path)
        self.assertEqual(after_fault["revision"], 3)
        self.assertIn("unit-one", after_fault["unknown_outcomes"])
        self.assertEqual(immutable_result_path.read_bytes(), immutable_result_bytes)
        self.assertLessEqual(len(list((state_path.parent / "reconciliations").glob("unit-one.json"))), 1)
        orphan_receipt = json.loads(
            (state_path.parent / "reconciliations" / "unit-one.json").read_text(encoding="utf-8")
        )
        self.assertEqual(orphan_receipt["outcome"], "done")
        self.assertEqual(
            orphan_receipt["source_reconciliation_sha256"],
            hashlib.sha256(reconciliation_a).hexdigest(),
        )
        reconciliation.write_bytes(reconciliation_a)

        reconciled = ORCH.reconcile_unknown_outcome(state_path, reconciliation, 3)
        self.assertEqual(reconciled["status"], "unknown_outcome_reconciled")
        reloaded = ORCH.load_state(state_path)
        self.assertEqual(reloaded["revision"], 4)
        self.assertEqual(reloaded["work_unit_states"]["unit-one"], "done")
        self.assertEqual(reloaded["assignments"]["unit-one"]["event"], "completed")
        self.assertEqual(reloaded["status"], "results_pending")
        binding = reloaded["reconciliations"]["unit-one"]
        self.assertEqual(binding["outcome"], "done")
        receipt_path = Path(binding["receipt_path"])
        self.assertEqual(hashlib.sha256(receipt_path.read_bytes()).hexdigest(), binding["receipt_sha256"])
        stored_result = json.loads(
            Path(reloaded["results"]["unit-one"]).read_text(encoding="utf-8")
        )
        self.assertEqual(stored_result["status"], "unknown_outcome")
        self.assertEqual(Path(reloaded["results"]["unit-one"]).read_bytes(), immutable_result_bytes)
        ledger = ORCH.build_evidence_ledger(state_path, 4)
        self.assertEqual(ledger["status"], "evidence_ledger_built")
        ledger_payload = json.loads(
            Path(ledger["evidence_ledger_path"]).read_text(encoding="utf-8")
        )
        reconciliation_entries = [
            entry for entry in ledger_payload["entries"]
            if entry.get("evidence_kind") == "unknown-outcome-reconciliation"
        ]
        self.assertEqual(len(reconciliation_entries), 1)
        self.assertEqual(reconciliation_entries[0]["result_status"], "done")
        projected_results = [entry for entry in ledger_payload["entries"] if entry.get("source_result")]
        self.assertTrue(projected_results)
        self.assertTrue(all(entry["result_status"] == "done" for entry in projected_results))
        self.assertTrue(all(entry["original_result_status"] == "unknown_outcome" for entry in projected_results))
        index = ORCH.build_artifact_index(state_path, 5)
        self.assertEqual(index["status"], "artifact_index_built", index)
        self.assertGreaterEqual(index["entry_count"], 2)

        trusted_state = json.loads(state_path.read_text(encoding="utf-8"))
        result_path = Path(trusted_state["results"]["unit-one"])
        trusted_result = result_path.read_bytes()
        tampered_result = json.loads(trusted_result.decode("utf-8"))
        tampered_result["status"] = "failed"
        write_json(result_path, tampered_result)
        with self.assertRaisesRegex(ValueError, "worker result integrity mismatch"):
            ORCH.load_state(state_path)
        result_path.write_bytes(trusted_result)
        self.assertEqual(ORCH.load_state(state_path)["revision"], 6)

    def test_result_intake_binds_input_and_rejects_indirect_paths(self) -> None:
        state_path, _ = self.initialize()
        assignment = ORCH.prepare_worker_dispatch(state_path, 0)["dispatch_records"][0]
        ORCH.record_assignment_event(
            state_path,
            expected_revision=1,
            event="dispatched",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        incoming = self.runtime / "incoming" / "bound-unit-one.json"
        original_result = {
            "work_unit_id": "unit-one",
            "assignment_id": assignment["assignment_id"],
            "runtime_agent_id": "agent-one",
            "status": "done",
            "evidence_links": ["evidence/original.log"],
        }
        replacement_result = {**original_result, "status": "failed"}
        write_json(incoming, original_result)
        original_ensure = ORCH.ensure_direct_path
        matching_calls = 0

        def swap_before_identity_revalidation(path: Path, trusted_root: Path):
            nonlocal matching_calls
            if Path(path).absolute() == incoming.absolute():
                matching_calls += 1
                if matching_calls == 3:
                    replacement = incoming.with_name("bound-unit-one-replacement.json")
                    write_json(replacement, replacement_result)
                    os.replace(replacement, incoming)
            return original_ensure(path, trusted_root)

        with mock.patch.object(
            ORCH, "ensure_direct_path", side_effect=swap_before_identity_revalidation
        ):
            rejected = ORCH.ingest_worker_result(state_path, incoming, 2)
        self.assertEqual(rejected["error_code"], "result_read_failed")
        self.assertEqual(matching_calls, 3)
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)
        self.assertFalse((state_path.parent / "worker-results" / "unit-one.json").exists())

        external = Path(self.temp.name) / "external-result-input"
        external.mkdir()
        external_result = external / "unit-one.json"
        write_json(external_result, original_result)
        external_bytes = external_result.read_bytes()
        indirect = self.runtime / "indirect-result-input"
        self.create_directory_link(indirect, external)
        blocked = ORCH.ingest_worker_result(state_path, indirect / "unit-one.json", 2)
        self.assertEqual(blocked["error_code"], "result_path_out_of_bounds")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)
        self.assertEqual(external_result.read_bytes(), external_bytes)

    def test_partial_result_may_advance_once_to_terminal_result(self) -> None:
        state_path, _ = self.initialize()
        assignment = ORCH.prepare_worker_dispatch(state_path, 0)["dispatch_records"][0]
        ORCH.record_assignment_event(
            state_path,
            expected_revision=1,
            event="dispatched",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        incoming = self.runtime / "incoming" / "partial-unit-one.json"
        result = {
            "work_unit_id": "unit-one",
            "assignment_id": assignment["assignment_id"],
            "runtime_agent_id": "agent-one",
            "status": "partial",
            "evidence_links": ["evidence/partial.log"],
        }
        write_json(incoming, result)
        partial = ORCH.ingest_worker_result(state_path, incoming, 2)
        self.assertEqual(partial["result_status"], "partial")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 3)

        repeated = ORCH.ingest_worker_result(state_path, incoming, 3)
        self.assertEqual(repeated["error_code"], "invalid_partial_result_transition")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 3)

        result["status"] = "done"
        result["evidence_links"] = ["evidence/final.log"]
        write_json(incoming, result)
        final = ORCH.ingest_worker_result(state_path, incoming, 3)
        self.assertEqual(final["result_status"], "done")
        terminal = ORCH.load_state(state_path)
        self.assertEqual(terminal["revision"], 4)
        self.assertEqual(terminal["work_unit_states"]["unit-one"], "done")
        self.assertEqual(terminal["assignments"]["unit-one"]["event"], "completed")
        stored_path = Path(terminal["results"]["unit-one"])
        stored_bytes = stored_path.read_bytes()

        result["status"] = "failed"
        write_json(incoming, result)
        overwrite = ORCH.ingest_worker_result(state_path, incoming, 4)
        self.assertEqual(overwrite["error_code"], "assignment_identity_not_bound")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 4)
        self.assertEqual(stored_path.read_bytes(), stored_bytes)

    def test_assignment_transitions_cannot_reopen_or_overwrite_results(self) -> None:
        state_path, _ = self.initialize()
        assignment = ORCH.prepare_worker_dispatch(state_path, 0)["dispatch_records"][0]

        forged_completion = ORCH.record_assignment_event(
            state_path,
            expected_revision=1,
            event="completed",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        self.assertEqual(forged_completion["error_code"], "invalid_assignment_transition")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 1)

        dispatched = ORCH.record_assignment_event(
            state_path,
            expected_revision=1,
            event="dispatched",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        self.assertFalse(dispatched["idempotent"])
        idempotent = ORCH.record_assignment_event(
            state_path,
            expected_revision=2,
            event="dispatched",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        self.assertTrue(idempotent["idempotent"])
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)
        premature_reattach = ORCH.record_assignment_event(
            state_path,
            expected_revision=2,
            event="reattached",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        self.assertEqual(premature_reattach["error_code"], "invalid_assignment_transition")

        stale = ORCH.record_assignment_event(
            state_path,
            expected_revision=2,
            event="stale",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        self.assertEqual(stale["status"], "assignment_event_recorded")
        reattached = ORCH.record_assignment_event(
            state_path,
            expected_revision=3,
            event="reattached",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        self.assertEqual(reattached["status"], "assignment_event_recorded")

        incoming = self.runtime / "incoming" / "terminal-unit-one.json"
        write_json(
            incoming,
            {
                "work_unit_id": "unit-one",
                "assignment_id": assignment["assignment_id"],
                "runtime_agent_id": "agent-one",
                "status": "done",
                "evidence_links": ["evidence/unit-one.log"],
            },
        )
        ingested = ORCH.ingest_worker_result(state_path, incoming, 4)
        self.assertEqual(ingested["status"], "worker_result_ingested")
        completed = ORCH.load_state(state_path)
        stored_path = Path(completed["results"]["unit-one"])
        stored_bytes = stored_path.read_bytes()
        stored_digest = completed["result_sha256"]["unit-one"]

        reopened = ORCH.record_assignment_event(
            state_path,
            expected_revision=5,
            event="dispatched",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="",
        )
        self.assertEqual(reopened["error_code"], "invalid_assignment_transition")
        unchanged = ORCH.load_state(state_path)
        self.assertEqual(unchanged["revision"], 5)
        self.assertEqual(unchanged["work_unit_states"]["unit-one"], "done")
        self.assertEqual(unchanged["result_sha256"]["unit-one"], stored_digest)
        self.assertEqual(stored_path.read_bytes(), stored_bytes)

    def test_path_conflict_and_canonical_bounded_recovery_binding(self) -> None:
        state_path, _ = self.initialize()
        matrix = ORCH.build_path_conflict_matrix(state_path)
        self.assertEqual(matrix["status"], "path_conflicts_checked")
        self.assertEqual(len(matrix["conflicts"]), 1)
        bounded_path = self.runtime / "bounded" / "loop-state.json"
        loop = self.write_canonical_bounded_state(bounded_path)
        original_bounded_bytes = bounded_path.read_bytes()
        current_for_race = loop.load_loop_state(bounded_path, self.runtime)
        next_for_race = loop.start_attempt(
            current_for_race,
            attempt_id="race-attempt",
            idempotency_key="race-idem",
            side_effect_class="readonly",
            action_kind="readonly-observation",
            action_digest="b" * 64,
        )
        next_path = self.runtime / "bounded" / "race-next.json"
        loop.save_loop_state(next_path, next_for_race, self.runtime)
        next_bytes = next_path.read_bytes()
        canonical_load = loop.load_loop_state

        def validate_then_swap(path: Path, artifact_root: Path):
            validated = canonical_load(path, artifact_root)
            bounded_path.write_bytes(next_bytes)
            return validated

        with mock.patch.object(loop, "load_loop_state", side_effect=validate_then_swap):
            raced = ORCH.bind_bounded_recovery_state(state_path, bounded_path, 0)
        self.assertEqual(raced["error_code"], "bounded_recovery_changed_during_validation")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 0)
        bounded_path.write_bytes(original_bounded_bytes)
        bound = ORCH.bind_bounded_recovery_state(state_path, bounded_path, 0)
        self.assertEqual(bound["status"], "bounded_recovery_bound")
        status = ORCH.bounded_recovery_status(state_path)
        self.assertEqual(status["status"], "bounded_recovery_status")
        self.assertEqual(status["policy"]["max_iterations"], 10)
        self.assertEqual(
            status["policy"]["threshold_semantics"],
            "advisory-recovery-signals",
        )

        tampered_path = self.runtime / "bounded" / "tampered-loop-state.json"
        self.write_canonical_bounded_state(tampered_path)
        tampered = json.loads(tampered_path.read_text(encoding="utf-8"))
        tampered["goal"] = "forged goal"
        write_json(tampered_path, tampered)
        rejected = ORCH.bind_bounded_recovery_state(state_path, tampered_path, 1)
        self.assertEqual(rejected["error_code"], "invalid_bounded_recovery_state")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 1)

        authority_path = self.runtime / "bounded" / "forged-authority-loop-state.json"
        self.write_canonical_bounded_state(authority_path)
        forged = json.loads(authority_path.read_text(encoding="utf-8"))
        forged["admission_receipt"]["authority_signature"] = "0" * 64
        forged["state_hash"] = loop._state_digest(forged)
        write_json(authority_path, forged)
        rejected = ORCH.bind_bounded_recovery_state(state_path, authority_path, 1)
        self.assertEqual(rejected["error_code"], "invalid_bounded_recovery_state")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 1)

        current = loop.load_loop_state(bounded_path, self.runtime)
        advanced = loop.start_attempt(
            current,
            attempt_id="attempt-one",
            idempotency_key="idem-one",
            side_effect_class="readonly",
            action_kind="readonly-observation",
            action_digest="a" * 64,
        )
        loop.save_loop_state(bounded_path, advanced, self.runtime)
        with self.assertRaisesRegex(ValueError, "bounded recovery state integrity mismatch"):
            ORCH.load_state(state_path)
        drift = ORCH.bounded_recovery_status(state_path)
        self.assertEqual(drift["error_code"], "bounded_recovery_binding_drift")
        rebound = ORCH.bind_bounded_recovery_state(state_path, bounded_path, 1)
        self.assertEqual(rebound["status"], "bounded_recovery_bound")
        self.assertEqual(ORCH.load_state(state_path)["revision"], 2)
        refreshed = ORCH.bounded_recovery_status(state_path)
        self.assertEqual(refreshed["status"], "bounded_recovery_status")
        self.assertEqual(refreshed["attempt_count"], 1)
        bounded_path.unlink()
        missing = ORCH.bounded_recovery_status(state_path)
        self.assertEqual(missing["error_code"], "bounded_recovery_binding_missing")

    def test_audit_and_repair_quarantine_untrusted_results(self) -> None:
        for mode in ("missing", "tampered"):
            with self.subTest(mode=mode):
                project = Path(self.temp.name) / f"repair-{mode}"
                project.mkdir()
                runtime = project / "codex_artifact" / "runtime"
                contract = minimal_contract()
                contract["workflow_id"] = f"wf-{mode}"
                contract["source_run_id"] = f"run-{mode}"
                contract_path = project / "contract.json"
                write_json(contract_path, contract)
                initialized = ORCH.initialize_runtime(contract_path, project, runtime)
                state_path = Path(initialized["workflow_state"])
                assignment = ORCH.prepare_worker_dispatch(state_path, 0)["dispatch_records"][0]
                ORCH.record_assignment_event(
                    state_path,
                    expected_revision=1,
                    event="dispatched",
                    work_unit_id="unit-one",
                    assignment_id=assignment["assignment_id"],
                    runtime_agent_id="repair-agent",
                    spawn_call_id="",
                )
                incoming = runtime / "incoming" / "unit-one.json"
                write_json(
                    incoming,
                    {
                        "work_unit_id": "unit-one",
                        "assignment_id": assignment["assignment_id"],
                        "runtime_agent_id": "repair-agent",
                        "status": "done",
                        "evidence_links": ["evidence/repair.log"],
                    },
                )
                ORCH.ingest_worker_result(state_path, incoming, 2)
                structural = ORCH.load_state(state_path)
                result_path = Path(structural["results"]["unit-one"])
                if mode == "missing":
                    result_path.unlink()
                    issue_code = "result_missing"
                else:
                    payload = json.loads(result_path.read_text(encoding="utf-8"))
                    payload["status"] = "failed"
                    write_json(result_path, payload)
                    issue_code = "result_digest_mismatch"
                audit = ORCH.audit_workflow(state_path)
                self.assertEqual(audit["audit_status"], "blocked")
                self.assertIn(issue_code, [issue["code"] for issue in audit["integrity_issues"]])
                dry_run = ORCH.repair_workflow_state(state_path, "dry-run")
                self.assertEqual(dry_run["status"], "workflow_repair_ready")
                applied = ORCH.repair_workflow_state(state_path, "apply", 3)
                self.assertEqual(applied["status"], "workflow_repaired")
                repaired = ORCH.load_state(state_path)
                self.assertEqual(repaired["revision"], 4)
                self.assertNotIn("unit-one", repaired["results"])
                self.assertEqual(repaired["work_unit_states"]["unit-one"], "unknown_outcome")
                self.assertEqual(repaired["assignments"]["unit-one"]["event"], "stale")
                self.assertEqual(repaired["status"], "blocked")
                self.assertEqual(repaired["repair_history"][-1]["integrity_issue"]["code"], issue_code)

    def test_mutating_cli_requires_caller_revision(self) -> None:
        state_path, _ = self.initialize()
        result = subprocess.run(
            [sys.executable, str(SOURCE), "prepare-worker-dispatch", "--workflow-state", str(state_path)],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--expected-revision", result.stderr)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(OrchestratorContractTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
