#!/usr/bin/env python3
"""Validate runtime schemas against real minimal-orchestrator lifecycle outputs."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "wuyong-workflow-runtime"
SOURCE = SKILL / "scripts" / "workflow_orchestrator.py.source"
TEMPLATES = SKILL / "templates"


def load_orchestrator():
    loader = importlib.machinery.SourceFileLoader("schema_projection_orchestrator", str(SOURCE))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise RuntimeError("cannot create orchestrator source spec")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ORCH = load_orchestrator()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_schema(name: str) -> dict:
    schema = json.loads((TEMPLATES / name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def validate(name: str, instance: dict) -> None:
    errors = sorted(
        Draft202012Validator(load_schema(name)).iter_errors(instance),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        rendered = "; ".join(
            f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
            for error in errors
        )
        raise AssertionError(f"{name} rejected real runtime output: {rendered}")


def contract(workflow_id: str, run_id: str) -> dict:
    return {
        "workflow_id": workflow_id,
        "source_run_id": run_id,
        "admission_id": f"admission-{workflow_id}",
        "primary_goal": "exercise retained deterministic runtime capabilities",
        "primary_output": "schema-bound lifecycle evidence",
        "allowed_reads": ["src", "tests"],
        "allowed_writes": ["src"],
        "allowed_files": ["src", "tests"],
        "no_touch": [".git", "secrets"],
        "max_iterations": 10,
        "same_failure_limit": 3,
        "no_progress_limit": 2,
        "auto_commit_policy": "forbidden",
        "auto_push_policy": "forbidden",
        "snapshot_binding": {"snapshot_revision": 1, "snapshot_digest": "a" * 64},
        "work_units": [
            {
                "work_unit_id": "unit-one",
                "depends_on": [],
                "allowed_paths": ["src/one.py"],
                "acceptance": ["unit one accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            },
            {
                "work_unit_id": "unit-two",
                "depends_on": ["unit-one"],
                "allowed_paths": ["src/two.py"],
                "acceptance": ["unit two accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            },
        ],
    }


class RuntimeSchemaProjectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="runtime-schema-projection-")
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir(parents=True)
        self.runtime = self.project / "codex_artifact" / "aiskill-runtime"

    def initialize(
        self,
        workflow_id: str = "wf-schema",
        run_id: str = "run-schema",
        work_units: list[dict] | None = None,
    ) -> Path:
        contract_path = self.project / f"{workflow_id}.json"
        payload = contract(workflow_id, run_id)
        if work_units is not None:
            payload["work_units"] = work_units
        write_json(contract_path, payload)
        result = ORCH.initialize_runtime(contract_path, self.project, self.runtime)
        self.assertEqual(result["status"], "runtime_initialized", result)
        return Path(result["workflow_state"])

    def validate_state(self, state_path: Path) -> dict:
        state = ORCH.load_state(state_path)
        validate("workflow-state.schema.json", state)
        return state

    def rewrite_state(self, state_path: Path, state: dict) -> None:
        state["state_digest"] = ORCH._state_digest(state)
        write_json(state_path, state)

    def expire_lease(self, state: dict) -> None:
        now = datetime.now(timezone.utc)
        acquired = ORCH._lease_timestamp(now - timedelta(hours=2))
        updated = ORCH._lease_timestamp(now - timedelta(hours=1, minutes=30))
        expires = ORCH._lease_timestamp(now - timedelta(hours=1))
        lease = state["lease"]
        lease["acquired_at"] = acquired
        lease["updated_at"] = updated
        lease["expires_at"] = expires
        lease["lease_id"] = ORCH.sha256_payload(
            [state["workflow_id"], state["run_id"], state["implementation_root"], acquired]
        )

    def test_lease_is_schema_required_and_load_rejects_invalid_or_inactive(self) -> None:
        state_path = self.initialize("wf-lease-required", "run-lease-required")
        state = ORCH.load_state(state_path)
        without_lease = dict(state)
        without_lease.pop("lease")
        errors = list(Draft202012Validator(load_schema("workflow-state.schema.json")).iter_errors(without_lease))
        self.assertTrue(any(error.validator == "required" for error in errors))

        for mode in ("missing", "malformed", "expired", "released"):
            with self.subTest(mode=mode):
                state_path = self.initialize(f"wf-{mode}", f"run-{mode}")
                state = ORCH.load_state(state_path)
                if mode == "missing":
                    state.pop("lease")
                elif mode == "malformed":
                    state["lease"].pop("holder_identity")
                elif mode == "expired":
                    self.expire_lease(state)
                else:
                    state["lease"]["status"] = "released"
                self.rewrite_state(state_path, state)
                with self.assertRaisesRegex(ValueError, "workflow lease"):
                    ORCH.load_state(state_path)

    def test_expired_lease_requires_cas_bound_reacquire_operation(self) -> None:
        state_path = self.initialize("wf-reacquire", "run-reacquire")
        state = ORCH.load_state(state_path)
        self.expire_lease(state)
        self.rewrite_state(state_path, state)
        with self.assertRaisesRegex(ValueError, "CAS revision mismatch"):
            ORCH.reacquire_workflow_lease(state_path, 99)
        recovered = ORCH.reacquire_workflow_lease(state_path, 0)
        self.assertEqual(recovered["status"], "workflow_lease_reacquired")
        self.assertEqual(recovered["revision"], 1)
        active = ORCH.load_state(state_path)
        self.assertEqual(active["lease"]["status"], "active")
        with self.assertRaisesRegex(ValueError, "still active"):
            ORCH.reacquire_workflow_lease(state_path, 1)

    def test_real_lifecycle_outputs_match_canonical_schemas(self) -> None:
        state_path = self.initialize()
        self.validate_state(state_path)

        dispatch = ORCH.prepare_worker_dispatch(state_path, 0)
        self.assertEqual(dispatch["status"], "dispatch_ready")
        self.validate_state(state_path)
        assignment = dispatch["dispatch_records"][0]

        packet = ORCH.host_delegation_packet(state_path)
        validate("host-delegation-packet.schema.json", packet)
        self.assertEqual(packet["parallelism_objective"], "minimize_wall_clock_time")
        self.assertTrue(packet["parallelize_safe_overlap"])
        self.assertEqual(packet["max_concurrent_agents"], 5)
        self.assertEqual(packet["main_agent_slots"], 1)
        self.assertEqual(packet["max_concurrent_workers"], 4)
        self.assertEqual(packet["reservation_scope"], "current_workflow_only")
        self.assertEqual(
            packet["host_spawn_budget_policy"],
            "min(packet_ready_records,5-host_live_task_tree_agents)",
        )
        self.assertTrue(packet["includes_main_agent"])
        self.assertTrue(packet["nested_spawn_counts_toward_limit"])
        self.assertTrue(packet["host_must_enforce_task_tree_limit"])
        self.assertTrue(packet["serialize_only_when_required"])
        self.assertNotIn("parallelize_only_independent_work", packet)
        validate("conflict-matrix.schema.json", ORCH.build_path_conflict_matrix(state_path))
        validate("result-intake-manifest.schema.json", ORCH.result_intake_manifest(state_path))
        validate("resume-packet.schema.json", ORCH.export_resume_packet(state_path))

        recorded = ORCH.record_assignment_event(
            state_path,
            expected_revision=1,
            event="dispatched",
            work_unit_id="unit-one",
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-schema",
            spawn_call_id="",
        )
        self.assertEqual(recorded["status"], "assignment_event_recorded")
        self.validate_state(state_path)

        incoming = self.runtime / "incoming" / "unit-one.json"
        write_json(
            incoming,
            {
                "work_unit_id": "unit-one",
                "assignment_id": assignment["assignment_id"],
                "runtime_agent_id": "agent-schema",
                "status": "unknown_outcome",
                "process_identity": "pid-schema",
                "evidence_links": ["evidence/unit-one.log", "https://example.invalid/evidence/one"],
                "commit_performed": False,
                "push_performed": False,
            },
        )
        ingested = ORCH.ingest_worker_result(state_path, incoming, 2)
        self.assertEqual(ingested["status"], "worker_result_ingested")
        self.validate_state(state_path)

        reconciliation = self.runtime / "incoming" / "unit-one-reconciliation.json"
        write_json(
            reconciliation,
            {
                "work_unit_id": "unit-one",
                "outcome": "done",
                "process_identity": "pid-schema",
                "evidence_links": ["evidence/reconciled.log"],
            },
        )
        reconciled = ORCH.reconcile_unknown_outcome(state_path, reconciliation, 3)
        self.assertEqual(reconciled["status"], "unknown_outcome_reconciled")
        self.validate_state(state_path)

        ledger = ORCH.build_evidence_ledger(state_path, 4)
        self.assertEqual(ledger["status"], "evidence_ledger_built")
        validate("evidence-ledger.schema.json", json.loads(Path(ledger["evidence_ledger_path"]).read_text(encoding="utf-8")))
        self.validate_state(state_path)

        index = ORCH.build_artifact_index(state_path, 5)
        self.assertEqual(index["status"], "artifact_index_built")
        validate("artifact-index.schema.json", json.loads(Path(index["artifact_index_path"]).read_text(encoding="utf-8")))
        self.validate_state(state_path)

    def test_managed_dispatch_reserves_at_most_four_worker_slots(self) -> None:
        units = [
            {
                "work_unit_id": f"unit-{index}",
                "depends_on": [],
                "allowed_paths": [f"src/{index}.py"],
                "acceptance": [f"unit {index} accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            }
            for index in range(6)
        ]
        state_path = self.initialize("wf-cap-five", "run-cap-five", units)
        first = ORCH.prepare_worker_dispatch(state_path, 0)
        self.assertEqual(len(first["dispatch_records"]), 4)
        self.assertEqual(first["reserved_worker_slots"], 4)
        self.assertEqual(first["available_worker_slots"], 0)

        full = ORCH.prepare_worker_dispatch(state_path, 1)
        self.assertEqual(full["status"], "dispatch_capacity_reached")
        self.assertEqual(full["dispatch_records"], [])
        self.assertIn("dispatch_capacity_reached", ORCH.CLI_SUCCESS)

        assignment = first["dispatch_records"][0]
        recorded = ORCH.record_assignment_event(
            state_path,
            expected_revision=1,
            event="dispatched",
            work_unit_id=assignment["work_unit_id"],
            assignment_id=assignment["assignment_id"],
            runtime_agent_id="agent-cap-one",
            spawn_call_id="",
        )
        self.assertEqual(recorded["status"], "assignment_event_recorded")
        incoming = self.runtime / "incoming" / "cap-one.json"
        write_json(
            incoming,
            {
                "work_unit_id": assignment["work_unit_id"],
                "assignment_id": assignment["assignment_id"],
                "runtime_agent_id": "agent-cap-one",
                "status": "done",
                "evidence_links": ["https://example.invalid/evidence/cap-one"],
                "commit_performed": False,
                "push_performed": False,
            },
        )
        ingested = ORCH.ingest_worker_result(state_path, incoming, 2)
        self.assertEqual(ingested["status"], "worker_result_ingested")
        refill = ORCH.prepare_worker_dispatch(state_path, 3)
        self.assertEqual(len(refill["dispatch_records"]), 1)
        self.assertEqual(refill["reserved_worker_slots"], 4)

    def test_stale_assignments_keep_slots_and_route_to_reconciliation(self) -> None:
        units = [
            {
                "work_unit_id": f"stale-{index}",
                "depends_on": [],
                "allowed_paths": [f"src/stale-{index}.py"],
                "acceptance": [f"stale {index} accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            }
            for index in range(5)
        ]
        state_path = self.initialize("wf-stale-slots", "run-stale-slots", units)
        dispatch = ORCH.prepare_worker_dispatch(state_path, 0)
        revision = 1
        for index, assignment in enumerate(dispatch["dispatch_records"]):
            ORCH.record_assignment_event(
                state_path,
                expected_revision=revision,
                event="dispatched",
                work_unit_id=assignment["work_unit_id"],
                assignment_id=assignment["assignment_id"],
                runtime_agent_id=f"agent-stale-{index}",
                spawn_call_id="",
            )
            revision += 1
            ORCH.record_assignment_event(
                state_path,
                expected_revision=revision,
                event="stale",
                work_unit_id=assignment["work_unit_id"],
                assignment_id=assignment["assignment_id"],
                runtime_agent_id=f"agent-stale-{index}",
                spawn_call_id="",
            )
            revision += 1

        action = ORCH.next_action(state_path)
        self.assertEqual(action["next_action"], "reconcile_stale_assignment")
        full = ORCH.prepare_worker_dispatch(state_path, revision)
        self.assertEqual(full["status"], "dispatch_capacity_reached")
        self.assertEqual(full["reserved_worker_slots"], 4)
        self.assertEqual(full["available_worker_slots"], 0)

    def test_bound_bounded_recovery_state_matches_workflow_schema(self) -> None:
        state_path = self.initialize("wf-bounded", "run-bounded")
        old_authority = os.environ.get("WUYONG_AUTONOMOUS_AUTHORITY_KEY")
        old_public = os.environ.get("WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY")
        old_telemetry = os.environ.get("WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY")
        self.addCleanup(self._restore_env, "WUYONG_AUTONOMOUS_AUTHORITY_KEY", old_authority)
        self.addCleanup(self._restore_env, "WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY", old_public)
        self.addCleanup(self._restore_env, "WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY", old_telemetry)
        os.environ["WUYONG_AUTONOMOUS_AUTHORITY_KEY"] = "test-only-autonomous-authority-key-32-bytes"
        key = json.loads((ROOT / "test" / "fixtures" / "autonomous-runner-rsa-key.json").read_text(encoding="utf-8"))
        os.environ["WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY"] = f"rsa-v1:{key['n']}:{key['e']}"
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
                "same_failure_limit": 3,
                "no_progress_limit": 2,
            }
        )
        bounded_path = self.runtime / "bounded" / "loop-state.json"
        recovery_contract = {
            "admission_id": "admission-loop-schema",
            "primary_goal": "bounded recovery",
            "primary_output": "schema-bound recovery state",
            "allowed_reads": ["src/**", "tests/**"],
            "allowed_writes": ["src/**"],
            "allowed_files": ["src/example.py"],
            "no_touch": [".git/**"],
            "max_change_budget": 10,
            "implementation_root": str(self.project.resolve()),
            "execution_cwd": str(self.project.resolve()),
            "verification_command": [
                str(Path(sys.executable).resolve()),
                "-c",
                "raise SystemExit(0)",
            ],
            "done_when": ["schema projection is valid"],
            "stop_when": ["bounded recovery budget is exhausted"],
            "evidence_required": ["schema validation output"],
            "policy_decision": {
                "decision": "allow",
                "decision_id": "policy-loop-schema",
                "allowed_actions": ["execute-work-unit", "bounded-recovery"],
            },
            "verifier_contract": {
                "status": "pass",
                "verifier_id": "verifier-loop-schema",
            },
            "test_oracle_contract": {
                "status": "pass",
                "oracle_id": "oracle-loop-schema",
            },
            "budget_envelope": loop.materialize_budget_envelope(
                None, max_change_budget=10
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
        bounded_state = loop.new_loop_state(
            "loop-schema",
            "bounded recovery",
            policy,
            admission_binding=admission_binding,
            managed_runtime=True,
        )
        loop.save_loop_state(bounded_path, bounded_state, self.runtime)
        bound = ORCH.bind_bounded_recovery_state(state_path, bounded_path, 0)
        self.assertEqual(bound["status"], "bounded_recovery_bound", bound)
        state = self.validate_state(state_path)
        self.assertEqual(state["bounded_recovery"]["max_iterations"], 10)
        self.assertEqual(
            state["bounded_recovery"]["threshold_semantics"],
            "advisory-recovery-signals",
        )
        self.assertIsNone(state["bounded_recovery"]["user_iteration_budget"])
        self.assertIn(
            "unknown-non-idempotent-external-outcome",
            state["bounded_recovery"]["hard_stop_conditions"],
        )
        self.assertEqual(hashlib.sha256(bounded_path.read_bytes()).hexdigest(), state["bounded_recovery"]["state_sha256"])

    @staticmethod
    def _restore_env(name: str, value: str | None) -> None:
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


if __name__ == "__main__":
    unittest.main(verbosity=2)
