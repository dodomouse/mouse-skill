#!/usr/bin/env python3
"""Validate runtime schemas against real minimal-orchestrator lifecycle outputs."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import unittest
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

    def initialize(self, workflow_id: str = "wf-schema", run_id: str = "run-schema") -> Path:
        contract_path = self.project / f"{workflow_id}.json"
        write_json(contract_path, contract(workflow_id, run_id))
        result = ORCH.initialize_runtime(contract_path, self.project, self.runtime)
        self.assertEqual(result["status"], "runtime_initialized", result)
        return Path(result["workflow_state"])

    def validate_state(self, state_path: Path) -> dict:
        state = ORCH.load_state(state_path)
        validate("workflow-state.schema.json", state)
        return state

    def test_real_lifecycle_outputs_match_canonical_schemas(self) -> None:
        state_path = self.initialize()
        self.validate_state(state_path)

        dispatch = ORCH.prepare_worker_dispatch(state_path, 0)
        self.assertEqual(dispatch["status"], "dispatch_ready")
        self.validate_state(state_path)
        assignment = dispatch["dispatch_records"][0]

        validate("host-delegation-packet.schema.json", ORCH.host_delegation_packet(state_path))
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
        loop.save_loop_state(bounded_path, loop.new_loop_state("loop-schema", "bounded recovery", policy), self.runtime)
        bound = ORCH.bind_bounded_recovery_state(state_path, bounded_path, 0)
        self.assertEqual(bound["status"], "bounded_recovery_bound", bound)
        state = self.validate_state(state_path)
        self.assertEqual(state["bounded_recovery"]["max_iterations"], 10)
        self.assertEqual(hashlib.sha256(bounded_path.read_bytes()).hexdigest(), state["bounded_recovery"]["state_sha256"])

    @staticmethod
    def _restore_env(name: str, value: str | None) -> None:
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


if __name__ == "__main__":
    unittest.main(verbosity=2)
