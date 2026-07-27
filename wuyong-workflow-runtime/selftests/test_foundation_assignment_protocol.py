#!/usr/bin/env python3
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import auto_agent_driver  # noqa: E402
import workflow_orchestrator as orchestrator  # noqa: E402
import workflowd  # noqa: E402


class FoundationAssignmentProtocolTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runtime_root = self.root / "runtime"
        self.runtime_root.mkdir()
        self.result_reference = str(
            self.runtime_root / "runs" / "run-one" / "worker-results" / "wu-one.json"
        )
        self.request = {
            "run_id": "run-one",
            "spawn_request_id": "spawn-one",
            "assignment_id": "assignment-one",
            "work_unit_id": "wu-one",
            "runtime_agent_id": "",
            "spawn_call_id": "",
            "status": "planned",
            "result_reference": "",
        }
        self.result = {
            "run_id": "run-one",
            "spawn_request_id": "spawn-one",
            "assignment_id": "assignment-one",
            "work_unit_id": "wu-one",
            "result_reference": self.result_reference,
            "runtime_agent_id": "agent-one",
            "spawn_call_id": "",
            "scope": "src",
            "role": "reader",
            "status": "done",
            "one_line_result": "done",
            "findings": [],
            "evidence_links": ["artifact://evidence/one.json"],
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def prepare_real_foundation_assignment(self) -> tuple[Path, dict]:
        workflow_root = self.runtime_root / "runs" / "run-one" / "workflows" / "wf-one"
        workflow_root.mkdir(parents=True)
        contract_path = workflow_root / "contract.json"
        contract_path.write_text(
            json.dumps(
                {
                    "allowed_reads": ["src"],
                    "allowed_files": [],
                    "no_touch": [],
                    "finding_dedupe_policy": {},
                }
            ),
            encoding="utf-8",
        )
        prompt_path = workflow_root / "worker_prompts" / "wu-one.md"
        prompt_path.parent.mkdir()
        prompt_path.write_text("# Worker\n", encoding="utf-8")
        unit = {
            "work_unit_id": "wu-one",
            "role": "reader",
            "scope": "src",
            "allowed_paths": ["src"],
            "depends_on": [],
            "expected_output": "Return evidence.",
            "resource_class": "readonly",
        }
        state = {
            "workflow_id": "wf-one",
            "run_id": "run-one",
            "workflow_root": str(workflow_root),
            "runtime_root": str(self.runtime_root),
            "foundation_ctl": str(
                SKILL_ROOT.parent
                / "wuyong-task-wizard"
                / "internal-modules"
                / "wuyong-runtime-foundation"
                / "assets"
                / "runtime"
                / "foundationctl.py"
            ),
            "contract_path": str(contract_path),
            "status": "worker_wave_ready",
            "work_units": [unit],
            "worker_prompts": {"wu-one": str(prompt_path)},
            "foundation_spawn_requests": {},
            "worker_assignments": {},
            "assignment_sequence": 0,
            "worker_results": {},
            "verifier_results": {},
            "finding_dedupe_policy": {},
        }
        problem = orchestrator.ensure_foundation_spawn_requests(state)
        self.assertIsNone(problem)
        request = state["foundation_spawn_requests"]["wu-one"]
        state_path = workflow_root / "workflow-state.json"
        orchestrator.write_json(state_path, state)
        return state_path, request

    def test_worker_result_contract_requires_complete_foundation_binding(self) -> None:
        for field in (
            "run_id",
            "spawn_request_id",
            "assignment_id",
            "result_reference",
        ):
            candidate = dict(self.result)
            candidate[field] = ""
            problem = orchestrator.validate_worker_result_required_fields(
                candidate,
                assignment_required=True,
            )
            self.assertIsNotNone(problem, field)
            self.assertIn(field, problem["missing_fields"])

        both_identities = dict(self.result)
        both_identities["spawn_call_id"] = "spawn-call-one"
        problem = orchestrator.validate_worker_result_required_fields(
            both_identities,
            assignment_required=True,
        )
        self.assertEqual(problem["error_code"], "invalid_worker_result_identity")

    def test_worker_result_binding_mismatch_is_field_specific(self) -> None:
        assignment = {
            **self.request,
            "runtime_agent_id": "agent-one",
            "result_reference": self.result_reference,
            "status": "inflight",
            "foundation_bound": True,
        }
        self.assertIsNone(
            orchestrator.validate_worker_result_binding(
                self.result,
                assignment,
            )
        )
        for field in (
            "run_id",
            "spawn_request_id",
            "assignment_id",
            "work_unit_id",
            "result_reference",
        ):
            candidate = dict(self.result)
            candidate[field] = f"wrong-{field}"
            problem = orchestrator.validate_worker_result_binding(
                candidate,
                assignment,
            )
            self.assertEqual(problem["error_code"], "worker_result_binding_mismatch")
            self.assertIn(field, problem["mismatches"])

    def test_legacy_inflight_assignment_without_foundation_binding_fails_closed(self) -> None:
        legacy = {
            "assignment_id": "assignment-one",
            "work_unit_id": "wu-one",
            "runtime_agent_id": "agent-one",
            "spawn_call_id": "",
            "status": "inflight",
        }
        problem = orchestrator.validate_worker_result_binding(self.result, legacy)
        self.assertEqual(problem["error_code"], "legacy_assignment_unbound")

    def test_workflowd_and_auto_driver_preserve_expected_binding(self) -> None:
        workflow_state = {
            "workflow_root": str(self.runtime_root),
            "work_units": [{"work_unit_id": "wu-one"}],
            "worker_results": {},
            "worker_assignments": {},
        }
        packet = {
            "pending_worker_prompts": [
                {
                    **self.request,
                    "result_reference": self.result_reference,
                    "prompt_path": str(self.root / "prompt.md"),
                    "result_destination_path": str(self.root / "incoming.json"),
                }
            ]
        }
        items = workflowd.pending_prompt_items(
            workflow_state,
            self.root / "workflow-state.json",
            packet,
        )
        self.assertEqual(len(items), 1)
        for field in (
            "run_id",
            "spawn_request_id",
            "assignment_id",
            "work_unit_id",
            "result_reference",
        ):
            self.assertEqual(items[0][field], packet["pending_worker_prompts"][0][field])

        result_path = self.root / "result.json"
        result_path.write_text(json.dumps(self.result), encoding="utf-8")
        ok, reason = auto_agent_driver.validate_result(
            result_path,
            "worker-result",
            self.runtime_root,
            expected_binding={
                field: self.result[field]
                for field in (
                    "run_id",
                    "spawn_request_id",
                    "assignment_id",
                    "work_unit_id",
                    "result_reference",
                )
            },
        )
        self.assertTrue(ok, reason)
        changed = dict(self.result)
        changed["spawn_request_id"] = "spawn-other"
        result_path.write_text(json.dumps(changed), encoding="utf-8")
        ok, reason = auto_agent_driver.validate_result(
            result_path,
            "worker-result",
            self.runtime_root,
            expected_binding={
                field: self.result[field]
                for field in (
                    "run_id",
                    "spawn_request_id",
                    "assignment_id",
                    "work_unit_id",
                    "result_reference",
                )
            },
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "spawn_request_id_mismatch")

    def test_real_dispatch_and_ingest_are_foundation_authoritative(self) -> None:
        state_path, request = self.prepare_real_foundation_assignment()
        dispatched = orchestrator.record_worker_assignment_event(
            state_path,
            event="dispatched",
            work_unit_id="wu-one",
            assignment_id=request["assignment_id"],
            runtime_agent_id="agent-one",
            dispatch_method="test",
        )
        self.assertEqual(dispatched["status"], "assignment_event_recorded")
        self.assertEqual(dispatched["foundation_bind"]["status"], "OK")
        self.assertTrue(dispatched["assignment"]["foundation_bound"])

        replayed_dispatch = orchestrator.record_worker_assignment_event(
            state_path,
            event="dispatched",
            work_unit_id="wu-one",
            assignment_id=request["assignment_id"],
            runtime_agent_id="agent-one",
            dispatch_method="test",
        )
        self.assertTrue(replayed_dispatch["idempotent"])
        self.assertTrue(replayed_dispatch["foundation_bind"]["idempotent"])

        result = {
            **self.result,
            "run_id": request["run_id"],
            "spawn_request_id": request["spawn_request_id"],
            "assignment_id": request["assignment_id"],
            "work_unit_id": request["work_unit_id"],
            "result_reference": request["result_reference"],
        }
        incoming = state_path.parent / "incoming" / "worker_results" / "wu-one.json"
        incoming.parent.mkdir(parents=True)
        invalid = {**result, "status": "unverified"}
        incoming.write_text(json.dumps(invalid), encoding="utf-8")
        rejected = orchestrator.ingest_worker_result(state_path, incoming)
        self.assertEqual(rejected["error_code"], "invalid_worker_status")
        rejected_state = orchestrator.load_state(state_path)
        self.assertEqual(rejected_state["worker_results"], {})
        self.assertEqual(
            rejected_state["worker_assignments"][request["assignment_id"]]["status"],
            "inflight",
        )
        self.assertFalse(Path(request["result_reference"]).exists())
        with sqlite3.connect(self.runtime_root / "runtime.sqlite") as connection:
            self.assertEqual(
                connection.execute("select count(*) from cache").fetchone()[0],
                0,
            )

        incoming.write_text(json.dumps(result), encoding="utf-8")
        ingested = orchestrator.ingest_worker_result(state_path, incoming)
        self.assertEqual(ingested["status"], "worker_results_collected")
        self.assertFalse(ingested["idempotent"])
        self.assertTrue(Path(request["result_reference"]).exists())
        with sqlite3.connect(self.runtime_root / "runtime.sqlite") as connection:
            self.assertEqual(
                connection.execute("select count(*) from cache").fetchone()[0],
                1,
            )

        replayed = orchestrator.ingest_worker_result(state_path, incoming)
        self.assertEqual(replayed["status"], "worker_results_collected")
        self.assertTrue(replayed["idempotent"])

        changed = {**result, "result_reference": str(self.root / "other.json")}
        incoming.write_text(json.dumps(changed), encoding="utf-8")
        mismatch = orchestrator.ingest_worker_result(state_path, incoming)
        self.assertEqual(mismatch["error_code"], "worker_result_binding_mismatch")
        self.assertIn("result_reference", mismatch["mismatches"])

    def test_failed_foundation_bind_does_not_mirror_workflow_assignment(self) -> None:
        state_path, request = self.prepare_real_foundation_assignment()
        state = orchestrator.load_state(state_path)
        state["foundation_spawn_requests"]["wu-one"]["spawn_request_id"] = "spawn-wrong"
        orchestrator.write_json(state_path, state)
        rejected = orchestrator.record_worker_assignment_event(
            state_path,
            event="dispatched",
            work_unit_id="wu-one",
            assignment_id=request["assignment_id"],
            runtime_agent_id="agent-one",
            dispatch_method="test",
        )
        self.assertEqual(rejected["error_code"], "assignment_binding_mismatch")
        self.assertEqual(
            orchestrator.load_state(state_path)["worker_assignments"],
            {},
        )

    def test_auto_driver_binds_before_command_and_bind_failure_runs_nothing(self) -> None:
        item = {
            "kind": "worker",
            "run_id": "run-one",
            "spawn_request_id": "spawn-one",
            "assignment_id": "assignment-one",
            "work_unit_id": "wu-one",
            "result_reference": self.result_reference,
            "prompt": str(self.root / "prompt.md"),
            "expected_result": str(self.root / "incoming.json"),
            "schema": "worker-result",
        }
        state_path = self.root / "workflow-state.json"
        prepared = {
            "status": "agent_execution_prepared",
            "runtime_agent_id": "",
            "spawn_call_id": "auto-command-one",
        }
        calls: list[str] = []

        def prepare(*_args: object, **_kwargs: object) -> dict:
            calls.append("prepare")
            return prepared

        def bind(*_args: object, **kwargs: object) -> dict:
            calls.append("bind")
            self.assertEqual(kwargs["spawn_call_id"], "auto-command-one")
            self.assertEqual(kwargs["runtime_agent_id"], "")
            return {"status": "assignment_event_recorded"}

        def execute(*_args: object, **kwargs: object) -> dict:
            calls.append("execute")
            self.assertEqual(kwargs["spawn_call_id"], "auto-command-one")
            self.assertEqual(kwargs["runtime_agent_id"], "")
            return {"status": "agent_result_ready"}

        with (
            mock.patch.object(workflowd, "prepare_auto_execution", side_effect=prepare),
            mock.patch.object(workflowd, "record_dispatched_assignment", side_effect=bind),
            mock.patch.object(workflowd, "auto_execute_prompt", side_effect=execute),
        ):
            result, assignment_event = workflowd.dispatch_auto_prompt(
                state_path,
                item,
                "command-template-gated",
                self.runtime_root,
            )
        self.assertEqual(result["status"], "agent_result_ready")
        self.assertEqual(assignment_event["status"], "assignment_event_recorded")
        self.assertEqual(calls, ["prepare", "bind", "execute"])

        calls.clear()

        def failed_bind(*_args: object, **_kwargs: object) -> dict:
            calls.append("bind")
            return {
                "status": "FAIL",
                "error_code": "assignment_binding_mismatch",
            }

        with (
            mock.patch.object(workflowd, "prepare_auto_execution", side_effect=prepare),
            mock.patch.object(workflowd, "record_dispatched_assignment", side_effect=failed_bind),
            mock.patch.object(workflowd, "auto_execute_prompt", side_effect=execute),
        ):
            result, assignment_event = workflowd.dispatch_auto_prompt(
                state_path,
                item,
                "command-template-gated",
                self.runtime_root,
            )
        self.assertEqual(result["status"], "agent_execution_blocked")
        self.assertEqual(result["error_code"], "assignment_binding_mismatch")
        self.assertEqual(assignment_event["status"], "FAIL")
        self.assertEqual(calls, ["prepare", "bind"])

    def test_auto_driver_prepared_identity_is_passed_to_and_verified_from_command(self) -> None:
        prompt = self.root / "prompt.md"
        prompt.write_text("# Worker\n", encoding="utf-8")
        expected_result = self.root / "incoming.json"
        writer = self.root / "write-result.py"
        writer.write_text(
            "\n".join(
                [
                    "import json",
                    "import os",
                    "import sys",
                    "from pathlib import Path",
                    "payload = {",
                    "    'run_id': os.environ['WUYONG_RUN_ID'],",
                    "    'spawn_request_id': os.environ['WUYONG_SPAWN_REQUEST_ID'],",
                    "    'assignment_id': os.environ['WUYONG_ASSIGNMENT_ID'],",
                    "    'work_unit_id': os.environ['WUYONG_WORK_UNIT_ID'],",
                    "    'result_reference': os.environ['WUYONG_RESULT_REFERENCE'],",
                    "    'runtime_agent_id': '',",
                    "    'spawn_call_id': os.environ['WUYONG_SPAWN_CALL_ID'],",
                    "    'scope': 'src',",
                    "    'role': 'reader',",
                    "    'status': 'done',",
                    "    'one_line_result': 'done',",
                    "    'findings': [],",
                    "    'evidence_links': ['artifact://evidence/auto.json'],",
                    "}",
                    "Path(sys.argv[1]).write_text(json.dumps(payload), encoding='utf-8')",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        auto_agent_driver.write_json(
            auto_agent_driver.policy_path(self.runtime_root),
            {
                "allow_command_template_driver": True,
                "agent_command_templates": [
                    {
                        "command": [
                            sys.executable,
                            str(writer),
                            "{expected_result}",
                        ]
                    }
                ],
            },
        )
        args = SimpleNamespace(
            prompt=str(prompt),
            expected_result=str(expected_result),
            result_schema="worker-result",
            driver="command-template-gated",
            runtime_root=str(self.runtime_root),
            expected_run_id="run-one",
            expected_spawn_request_id="spawn-one",
            expected_assignment_id="assignment-one",
            expected_work_unit_id="wu-one",
            expected_result_reference=self.result_reference,
            expected_runtime_agent_id="",
            expected_spawn_call_id="",
        )
        prepared = auto_agent_driver.prepare_prompt(args)
        self.assertEqual(prepared["status"], "agent_execution_prepared")
        self.assertEqual(prepared["runtime_agent_id"], "")
        self.assertTrue(prepared["spawn_call_id"].startswith("auto-command-"))

        args.expected_spawn_call_id = prepared["spawn_call_id"]
        executed = auto_agent_driver.run_prompt(args)
        self.assertEqual(executed["status"], "agent_result_ready")
        result = auto_agent_driver.load_json(expected_result)
        self.assertEqual(result["spawn_call_id"], prepared["spawn_call_id"])
        log = auto_agent_driver.load_json(
            self.runtime_root / "workflowd" / "agent-driver-last-run.json"
        )
        self.assertEqual(log["spawn_call_id"], prepared["spawn_call_id"])

    def test_reattach_and_terminal_events_require_exactly_one_identity(self) -> None:
        state_path, request = self.prepare_real_foundation_assignment()
        dispatched = orchestrator.record_worker_assignment_event(
            state_path,
            event="dispatched",
            work_unit_id="wu-one",
            assignment_id=request["assignment_id"],
            runtime_agent_id="agent-one",
            dispatch_method="test",
        )
        self.assertEqual(dispatched["status"], "assignment_event_recorded")

        invalid_terminal = orchestrator.record_worker_assignment_event(
            state_path,
            event="failed",
            work_unit_id="wu-one",
            assignment_id=request["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="second-identity",
        )
        self.assertEqual(
            invalid_terminal["error_code"],
            "invalid_worker_result_identity",
        )
        state = orchestrator.load_state(state_path)
        assignment = state["worker_assignments"][request["assignment_id"]]
        self.assertEqual(assignment["status"], "inflight")
        self.assertEqual(assignment["spawn_call_id"], "")

        stale = orchestrator.record_worker_assignment_event(
            state_path,
            event="stale",
            work_unit_id="wu-one",
            assignment_id=request["assignment_id"],
            runtime_agent_id="agent-one",
        )
        self.assertEqual(stale["status"], "assignment_event_recorded")
        invalid_reattach = orchestrator.record_worker_assignment_event(
            state_path,
            event="reattached",
            work_unit_id="wu-one",
            assignment_id=request["assignment_id"],
            runtime_agent_id="agent-one",
            spawn_call_id="second-identity",
        )
        self.assertEqual(
            invalid_reattach["error_code"],
            "invalid_worker_result_identity",
        )
        state = orchestrator.load_state(state_path)
        assignment = state["worker_assignments"][request["assignment_id"]]
        self.assertEqual(assignment["status"], "stale")
        self.assertEqual(assignment["spawn_call_id"], "")

        switched_identity_kind = orchestrator.record_worker_assignment_event(
            state_path,
            event="reattached",
            work_unit_id="wu-one",
            assignment_id=request["assignment_id"],
            spawn_call_id="agent-one",
        )
        self.assertEqual(switched_identity_kind.get("status"), "FAIL")
        self.assertEqual(
            switched_identity_kind.get("error_code"),
            "assignment_agent_identity_mismatch",
        )
        state = orchestrator.load_state(state_path)
        assignment = state["worker_assignments"][request["assignment_id"]]
        self.assertEqual(assignment["status"], "stale")
        self.assertEqual(assignment["runtime_agent_id"], "agent-one")
        self.assertEqual(assignment["spawn_call_id"], "")

    def test_dependent_work_unit_gets_a_new_foundation_request_when_ready(self) -> None:
        state_path, first_request = self.prepare_real_foundation_assignment()
        state = orchestrator.load_state(state_path)
        state["work_units"].append(
            {
                "work_unit_id": "wu-two",
                "role": "reader",
                "scope": "tests",
                "allowed_paths": ["tests"],
                "depends_on": ["wu-one"],
                "expected_output": "Return dependent evidence.",
                "resource_class": "readonly",
            }
        )
        self.assertNotIn("wu-two", state["foundation_spawn_requests"])
        completed_path = state_path.parent / "worker_results" / "wu-one.json"
        completed_path.parent.mkdir()
        completed_path.write_text(
            json.dumps(
                {
                    **self.result,
                    "run_id": first_request["run_id"],
                    "spawn_request_id": first_request["spawn_request_id"],
                    "assignment_id": first_request["assignment_id"],
                    "result_reference": first_request["result_reference"],
                }
            ),
            encoding="utf-8",
        )
        state["worker_results"]["wu-one"] = str(completed_path)
        problem = orchestrator.ensure_foundation_spawn_requests(state)
        self.assertIsNone(problem)
        second_request = state["foundation_spawn_requests"]["wu-two"]
        self.assertEqual(second_request["run_id"], first_request["run_id"])
        self.assertNotEqual(
            second_request["spawn_request_id"],
            first_request["spawn_request_id"],
        )
        self.assertNotEqual(
            second_request["assignment_id"],
            first_request["assignment_id"],
        )


if __name__ == "__main__":
    unittest.main()
