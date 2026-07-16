#!/usr/bin/env python3
"""RED contracts for the thin Loop facade over workflow-runtime primitives."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
ADAPTER_PATH = ROOT / "wuyong-loop-task" / "scripts" / "workflow_adapter.py"
LOOP_TASK_PATH = ROOT / "wuyong-loop-task" / "scripts" / "loop_task.py"
ACTIVATION_PATH = ROOT / "scripts" / "parse_task_wizard_activation.py"
BRIDGE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
RUNTIME_LOOP_SELFTEST_PATH = ROOT / "scripts" / "run_workflow_runtime_loop_contract_selftest.py"
INVALID_CHECKPOINT = ROOT / "wuyong-loop-task" / "selftests" / "invalid-no-human-checkpoint.json"
VALID_CONTRACT = ROOT / "wuyong-loop-task" / "selftests" / "valid-loop-task-contract.json"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def canonical_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def run_loop_task(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LOOP_TASK_PATH), *arguments, "--format", "json"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def create_directory_link(target: Path, link: Path) -> None:
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except OSError as error:
        if os.name != "nt":
            raise AssertionError(f"cannot create directory symlink: {error}") from error
    completed = subprocess.run(
        ["cmd", "/d", "/c", "mklink", "/J", str(link), str(target)],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0 or not link.exists():
        raise AssertionError(
            "cannot create Windows junction: "
            f"rc={completed.returncode} stdout={completed.stdout!r} stderr={completed.stderr!r}"
        )


def remove_directory_link(link: Path) -> None:
    if link.is_symlink():
        link.unlink()
    elif link.exists():
        os.rmdir(link)


class FakeRuntimeInvoker:
    def __init__(self, response_status: str = "ok", response_statuses: list[str] | None = None) -> None:
        self.calls: list[tuple[str, list[str]]] = []
        self.response_status = response_status
        self.response_statuses = list(response_statuses or [])

    def invoke(self, command: str, arguments: list[str]) -> dict[str, object]:
        copied_arguments = list(arguments)
        self.calls.append((command, copied_arguments))
        status = self.response_statuses.pop(0) if self.response_statuses else self.response_status
        return {"status": status, "command": command, "arguments": copied_arguments}


class FakeBindingStore:
    """Duck-typed test store; aliases keep the production protocol implementation-neutral."""

    def __init__(self) -> None:
        self.records: dict[str, dict[str, Any]] = {}

    def load(self, loop_id: str) -> dict[str, Any] | None:
        value = self.records.get(loop_id)
        return copy.deepcopy(value) if value is not None else None

    def get(self, loop_id: str) -> dict[str, Any] | None:
        return self.load(loop_id)

    def save(self, binding: dict[str, Any]) -> None:
        self.records[str(binding["loop_id"])] = copy.deepcopy(binding)

    def put(self, binding: dict[str, Any]) -> None:
        self.save(binding)


class LoopTaskWorkflowAdapterTests(unittest.TestCase):
    def adapter_module(self):
        if not ADAPTER_PATH.is_file():
            self.fail(f"RED[missing_workflow_adapter]: {ADAPTER_PATH.relative_to(ROOT).as_posix()} does not exist")
        module = load_module(ADAPTER_PATH, "wuyong_loop_workflow_adapter")
        self.assertTrue(hasattr(module, "LoopWorkflowAdapter"), "RED[missing_adapter_class]")
        return module

    def make_adapter(
        self,
        *,
        implementation_root: Path = ROOT,
        response_status: str = "ok",
        response_statuses: list[str] | None = None,
    ) -> tuple[Any, FakeRuntimeInvoker, FakeBindingStore]:
        module = self.adapter_module()
        invoker = FakeRuntimeInvoker(response_status=response_status, response_statuses=response_statuses)
        store = FakeBindingStore()
        return module.LoopWorkflowAdapter(
            invoker,
            store,
            implementation_root=implementation_root,
        ), invoker, store

    def payload(self) -> dict[str, Any]:
        return {
            "artifact_root": str(ROOT / "codex_artifact"),
            "canonical_state_path": "codex_artifact/aiskill-runtime/sample/workflow-state.json",
            "contract_hash": f"sha256:{'a' * 64}",
            "contract_path": "codex_artifact/aiskill-runtime/sample/workflow-contract.json",
            "iteration_id": "iter-001",
            "implementation_root": str(ROOT),
            "legacy_state_path": "codex_artifact/aiskill-runtime/sample/loop-state.json",
            "loop_id": "loop-example",
            "result_path": "codex_artifact/sample/worker-result.json",
            "runtime_artifact_root": str(ROOT / "codex_artifact" / "aiskill-runtime"),
            "worker_result": {
                "completion_decision": "partial",
                "evidence_links": ["codex_artifact/sample/test-output.txt"],
                "iteration_id": "iter-001",
                "runtime_agent_id": "agent-001",
                "status": "done",
                "verified_completion": False,
                "work_unit_id": "wu-001",
            },
            "workflow_id": "workflow-example",
        }

    def test_both_explicit_forms_normalize_to_one_wizard_lifecycle(self) -> None:
        activation = load_module(ACTIVATION_PATH, "task_wizard_activation_for_loop_test")
        adapter, invoker, store = self.make_adapter()
        cases = (
            ("$wuyong-task-wizard $wuyong-loop-task deliver the bounded loop", "canonical"),
            ("$wuyong-loop-task deliver the bounded loop", "compatibility-normalized"),
        )
        for text, expected_status in cases:
            with self.subTest(text=text):
                parsed = activation.parse_activation_text(text)
                normalized = adapter.normalize_activation(parsed["requested_skills"])
                self.assertEqual(normalized["canonical_entry"], "wuyong-task-wizard")
                self.assertEqual(normalized["requested_skill"], "wuyong-loop-task")
                self.assertEqual(normalized["activation_source"], "explicit-skill")
                self.assertIs(normalized["explicit_loop_intent"], True)
                self.assertEqual(normalized["route_modifier"], "bounded-loop")
                self.assertEqual(normalized["workflow_pattern"], "loop-until-done-skeleton")
                self.assertEqual(normalized["loop_facade_status"], "active")
                self.assertIs(normalized["workflow_runtime_required"], True)
                self.assertEqual(normalized["requested_modifiers"], ["wuyong-loop-task"])
                self.assertEqual(normalized["normalization_status"], expected_status)
                self.assertIs(normalized["wizard_lifecycle_latched"], True)
        self.assertEqual(invoker.calls, [])
        self.assertEqual(store.records, {})

    def test_legacy_cli_enters_wizard_admission_before_artifact_creation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="loop-wizard-admission.") as tmp_dir:
            legacy_state = Path(tmp_dir) / "loop-state.json"
            completed = run_loop_task(
                "init-state",
                "--contract",
                str(VALID_CONTRACT),
                "--output",
                str(legacy_state),
            )
            payload = json.loads(completed.stdout)

            self.assertEqual(completed.returncode, 1)
            self.assertEqual(payload["status"], "blocked")
            self.assertEqual(payload["error_code"], "missing_runtime_binding")
            self.assertEqual(payload["loop_facade_status"], "wizard_admission_required")
            self.assertEqual(payload["next_action"], "wuyong-task-wizard")
            self.assertIs(payload["runtime_invoked"], False)
            self.assertFalse(legacy_state.exists())

    def test_init_cli_validates_canonical_paths_before_reading_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="loop-init-path-preflight.") as tmp_dir:
            root = Path(tmp_dir) / "project"
            runtime_root = root / "codex_artifact" / "aiskill-runtime"
            runtime_root.mkdir(parents=True)
            outside_state = Path(tmp_dir) / "outside-workflow-state.json"
            outside_contract = Path(tmp_dir) / "outside-workflow-contract.json"
            outside_state.write_text("{not-valid-json\n", encoding="utf-8")
            outside_contract.write_text("{not-valid-json\n", encoding="utf-8")
            legacy_state = runtime_root / "loop-state.json"

            completed = run_loop_task(
                "init-state",
                "--contract",
                str(VALID_CONTRACT),
                "--output",
                str(legacy_state),
                "--implementation-root",
                str(root),
                "--workflow-state",
                str(outside_state),
                "--workflow-contract",
                str(outside_contract),
                "--operation-id",
                "path-preflight-init",
            )
            payload = json.loads(completed.stdout)
            self.assertEqual(completed.returncode, 1)
            self.assertEqual(payload["status"], "FAIL")
            self.assertEqual(payload["error_code"], "path_violation")
            self.assertIs(payload["runtime_invoked"], False)
            self.assertFalse(legacy_state.exists())

    def test_init_cli_rejects_untrusted_paths_embedded_in_canonical_state(self) -> None:
        runtime_helper = load_module(RUNTIME_LOOP_SELFTEST_PATH, "loop_embedded_path_helper")
        with tempfile.TemporaryDirectory(prefix="loop-embedded-state-paths.") as tmp_dir:
            tmp = Path(tmp_dir)
            canonical_state = runtime_helper.prepare_state(tmp)
            state = json.loads(canonical_state.read_text(encoding="utf-8"))
            canonical_contract = Path(state["contract_path"])
            outside = tmp / "outside"
            outside.mkdir()
            outside_contract = outside / "contract.json"
            outside_contract.write_bytes(canonical_contract.read_bytes())
            state.update(
                {
                    "contract_path": str(outside_contract),
                    "workflow_root": str(outside),
                    "loop_state_path": str(outside / "loop_state.json"),
                }
            )
            runtime_helper.write_json(canonical_state, state)
            implementation_root = tmp / "project"
            legacy_binding = canonical_state.parent / "loop-facade-binding.json"

            completed = run_loop_task(
                "init-state",
                "--contract",
                str(VALID_CONTRACT),
                "--output",
                str(legacy_binding),
                "--implementation-root",
                str(implementation_root),
                "--workflow-state",
                str(canonical_state),
                "--workflow-contract",
                str(canonical_contract),
                "--operation-id",
                "embedded-path-init",
            )
            payload = json.loads(completed.stdout)
            self.assertEqual(completed.returncode, 1, payload)
            self.assertEqual(payload["status"], "FAIL")
            self.assertEqual(payload["error_code"], "path_violation")
            self.assertIs(payload["runtime_invoked"], False)
            self.assertFalse(legacy_binding.exists())
            self.assertFalse((outside / "loop_state.json").exists())
            self.assertFalse((outside / "loop_state.md").exists())

    def test_explicit_loop_intent_selects_loop_workflow_skeleton(self) -> None:
        activation = load_module(ACTIVATION_PATH, "task_wizard_activation_for_bridge_test")
        bridge = load_module(BRIDGE_PATH, "workflow_wizard_bridge_for_loop_test")
        intent = activation.parse_activation_text("$wuyong-loop-task deliver the bounded loop")
        intent.update(
            {
                "explicit_loop_intent": True,
                "requested_skill": "wuyong-loop-task",
                "route_modifier": "bounded-loop",
                "task_kind": "small-task",
            }
        )
        self.assertIs(bridge.explicit_workflow_requested(intent), True)
        with tempfile.TemporaryDirectory(prefix="loop-workflow-intent.") as tmp_dir:
            intent_path = Path(tmp_dir) / "intent.json"
            intent_path.write_text(json.dumps(intent, ensure_ascii=False), encoding="utf-8")
            recommendation = bridge.recommend_payload(None, str(intent_path))
        self.assertEqual(recommendation["pattern"], "loop-until-done-skeleton")
        self.assertIs(recommendation["skeleton_only"], True)
        self.assertIs(recommendation["requires_loop_planner"], True)
        self.assertEqual(recommendation["execution_claim"], "not_executed")

    def test_cli_facade_runs_against_real_workflow_runtime_without_duplicate_state(self) -> None:
        runtime_helper = load_module(RUNTIME_LOOP_SELFTEST_PATH, "loop_runtime_integration_helper")
        with tempfile.TemporaryDirectory(prefix="loop-real-runtime.") as tmp_dir:
            tmp = Path(tmp_dir)
            loop_contract_payload = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
            loop_contract_payload["work_units"] = [
                {"role": "implementation-worker", "work_unit_id": "wu-loop-policy"}
            ]
            loop_contract = tmp / "loop-contract.json"
            runtime_helper.write_json(loop_contract, loop_contract_payload)
            canonical_state = runtime_helper.prepare_state(tmp)
            canonical_state_payload = json.loads(canonical_state.read_text(encoding="utf-8"))
            canonical_contract = Path(canonical_state_payload["contract_path"])
            implementation_root = tmp / "project"
            legacy_binding = canonical_state.parent / "loop-facade-binding.json"

            initialized = run_loop_task(
                "init-state",
                "--contract",
                str(loop_contract),
                "--output",
                str(legacy_binding),
                "--implementation-root",
                str(implementation_root),
                "--workflow-state",
                str(canonical_state),
                "--workflow-contract",
                str(canonical_contract),
                "--operation-id",
                "real-runtime-init",
            )
            initialized_payload = json.loads(initialized.stdout)
            self.assertEqual(initialized.returncode, 0, initialized_payload)
            self.assertEqual(initialized_payload["status"], "PASS")
            self.assertEqual(initialized_payload["adapter_status"], "ok")
            self.assertEqual(initialized_payload["legacy_artifact_path"], str(legacy_binding))
            self.assertEqual(initialized_payload["canonical_artifact_path"], str(canonical_state))
            self.assertTrue(Path(initialized_payload["loop_state_path"]).is_file())
            self.assertTrue(Path(initialized_payload["loop_state_md_path"]).is_file())

            binding = json.loads(legacy_binding.read_text(encoding="utf-8"))
            self.assertEqual(binding["loop_adapter_version"], "v1")
            self.assertEqual(binding["canonical_state_path"], str(canonical_state))
            self.assertFalse(legacy_binding.with_suffix(".md").exists())

            trusted_state = json.loads(canonical_state.read_text(encoding="utf-8"))
            tampered_state = copy.deepcopy(trusted_state)
            tampered_root = tmp / "tampered-workflow-root"
            tampered_root.mkdir()
            tampered_state["workflow_root"] = str(tampered_root)
            runtime_helper.write_json(canonical_state, tampered_state)
            rejected_plan = run_loop_task(
                "plan-next",
                "--contract",
                str(loop_contract),
                "--state",
                str(legacy_binding),
                "--output-dir",
                str(canonical_state.parent / "rejected-plan-output"),
                "--operation-id",
                "tampered-runtime-plan",
            )
            rejected_plan_payload = json.loads(rejected_plan.stdout)
            self.assertEqual(rejected_plan.returncode, 1, rejected_plan_payload)
            self.assertEqual(rejected_plan_payload["error_code"], "path_violation")
            self.assertIs(rejected_plan_payload["runtime_invoked"], False)
            self.assertEqual(list(tampered_root.iterdir()), [])
            runtime_helper.write_json(canonical_state, trusted_state)

            legacy_plan_output = canonical_state.parent / "legacy-plan-output"
            planned = run_loop_task(
                "plan-next",
                "--contract",
                str(loop_contract),
                "--state",
                str(legacy_binding),
                "--output-dir",
                str(legacy_plan_output),
                "--operation-id",
                "real-runtime-plan",
            )
            planned_payload = json.loads(planned.stdout)
            self.assertEqual(planned.returncode, 0, planned_payload)
            self.assertEqual(planned_payload["status"], "PASS")
            legacy_plan_path = legacy_plan_output / "iter-001-iteration-plan.json"
            legacy_plan_md_path = legacy_plan_output / "iter-001-iteration-plan.md"
            self.assertTrue(legacy_plan_path.is_file())
            self.assertTrue(legacy_plan_md_path.is_file())
            self.assertEqual(planned_payload["iteration_plan_path"], str(legacy_plan_path))
            self.assertEqual(planned_payload["iteration_plan_md_path"], str(legacy_plan_md_path))
            self.assertEqual(planned_payload["legacy_artifact_path"], str(legacy_plan_path))
            canonical_plan_path = Path(planned_payload["canonical_artifact_path"])
            self.assertTrue(canonical_plan_path.is_file())
            self.assertNotEqual(canonical_plan_path, legacy_plan_path)
            self.assertEqual(
                json.loads(legacy_plan_path.read_text(encoding="utf-8")),
                json.loads(canonical_plan_path.read_text(encoding="utf-8")),
            )

            outside_result = tmp / "outside-worker-result.json"
            outside_result.write_text("{not-valid-json\n", encoding="utf-8")
            rejected_result = run_loop_task(
                "validate-worker-result",
                "--contract",
                str(loop_contract),
                "--state",
                str(legacy_binding),
                "--result",
                str(outside_result),
            )
            rejected_payload = json.loads(rejected_result.stdout)
            self.assertEqual(rejected_result.returncode, 1)
            self.assertEqual(rejected_payload["status"], "FAIL")
            self.assertEqual(rejected_payload["error_code"], "path_violation")
            self.assertIs(rejected_payload["runtime_invoked"], False)

            worker_result = canonical_state.parent / "loop" / "iter-001" / "incoming" / "wu-loop-policy.json"
            runtime_helper.write_json(
                worker_result,
                runtime_helper.result_payload("iter-001", "wu-loop-policy"),
            )
            legacy_evaluation = canonical_state.parent / "legacy-evaluation.json"
            evaluated = run_loop_task(
                "evaluate-iteration",
                "--contract",
                str(loop_contract),
                "--state",
                str(legacy_binding),
                "--result",
                str(worker_result),
                "--output",
                str(legacy_evaluation),
                "--operation-id",
                "real-runtime-evaluate",
            )
            evaluated_payload = json.loads(evaluated.stdout)
            self.assertEqual(evaluated.returncode, 0, evaluated_payload)
            self.assertEqual(evaluated_payload["status"], "PASS")
            self.assertEqual(evaluated_payload["completion_decision_candidate"], "continue")
            self.assertEqual(evaluated_payload["loop_id"], "sample-loop")
            self.assertEqual(evaluated_payload["blocking_reasons"], [])
            self.assertEqual(evaluated_payload["evidence_gaps"], [])
            self.assertIs(evaluated_payload["verified_completion"], False)
            self.assertTrue(legacy_evaluation.is_file())
            self.assertEqual(evaluated_payload["evaluation_path"], str(legacy_evaluation))
            self.assertEqual(evaluated_payload["legacy_artifact_path"], str(legacy_evaluation))
            canonical_evaluation = Path(evaluated_payload["canonical_artifact_path"])
            self.assertTrue(canonical_evaluation.is_file())
            self.assertNotEqual(canonical_evaluation, legacy_evaluation)
            self.assertEqual(
                json.loads(legacy_evaluation.read_text(encoding="utf-8")),
                json.loads(canonical_evaluation.read_text(encoding="utf-8")),
            )

            replay_evaluation = canonical_state.parent / "legacy-evaluation-replay.json"
            replayed = run_loop_task(
                "evaluate-iteration",
                "--contract",
                str(loop_contract),
                "--state",
                str(legacy_binding),
                "--result",
                str(worker_result),
                "--output",
                str(replay_evaluation),
                "--operation-id",
                "different-caller-evaluate-id",
            )
            replayed_payload = json.loads(replayed.stdout)
            self.assertEqual(replayed.returncode, 0, replayed_payload)
            self.assertEqual(replayed_payload["adapter_status"], "already_applied")
            self.assertEqual(
                replayed_payload["canonical_artifact_path"],
                evaluated_payload["canonical_artifact_path"],
            )
            self.assertTrue(replay_evaluation.is_file())
            replayed_state = json.loads(canonical_state.read_text(encoding="utf-8"))
            self.assertEqual(replayed_state["loop_current_iteration"], 1)

            status = run_loop_task("status", "--state", str(legacy_binding))
            status_payload = json.loads(status.stdout)
            self.assertEqual(status.returncode, 0, status_payload)
            self.assertEqual(status_payload["status"], "PASS")
            self.assertEqual(status_payload["current_iteration"], 1)
            self.assertEqual(status_payload["loop_id"], "sample-loop")
            self.assertEqual(status_payload["project_slug"], "sample-project")
            self.assertIs(status_payload["verified_completion"], False)

    def test_plan_next_uses_loop_iteration_identity_instead_of_caller_operation_id(self) -> None:
        runtime_helper = load_module(RUNTIME_LOOP_SELFTEST_PATH, "loop_plan_identity_runtime_helper")
        with tempfile.TemporaryDirectory(prefix="loop-plan-identity.") as tmp_dir:
            tmp = Path(tmp_dir)
            loop_contract_payload = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
            loop_contract_payload["work_units"] = [
                {"role": "implementation-worker", "work_unit_id": "wu-loop-policy"}
            ]
            loop_contract = tmp / "loop-contract.json"
            runtime_helper.write_json(loop_contract, loop_contract_payload)
            canonical_state = runtime_helper.prepare_state(tmp)
            canonical_state_payload = json.loads(canonical_state.read_text(encoding="utf-8"))
            canonical_contract = Path(canonical_state_payload["contract_path"])
            implementation_root = tmp / "project"
            legacy_binding = canonical_state.parent / "loop-facade-binding.json"

            initialized = run_loop_task(
                "init-state",
                "--contract",
                str(loop_contract),
                "--output",
                str(legacy_binding),
                "--implementation-root",
                str(implementation_root),
                "--workflow-state",
                str(canonical_state),
                "--workflow-contract",
                str(canonical_contract),
                "--operation-id",
                "caller-init",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stdout)

            reinitialized = run_loop_task(
                "init-state",
                "--contract",
                str(loop_contract),
                "--output",
                str(legacy_binding),
                "--implementation-root",
                str(implementation_root),
                "--workflow-state",
                str(canonical_state),
                "--workflow-contract",
                str(canonical_contract),
                "--operation-id",
                "different-caller-init",
            )
            reinitialized_payload = json.loads(reinitialized.stdout)
            self.assertEqual(reinitialized.returncode, 0, reinitialized_payload)
            self.assertEqual(reinitialized_payload["adapter_status"], "already_applied")

            first = run_loop_task(
                "plan-next",
                "--contract",
                str(loop_contract),
                "--state",
                str(legacy_binding),
                "--output-dir",
                str(canonical_state.parent / "legacy-plan-one"),
                "--operation-id",
                "caller-plan-one",
            )
            replay = run_loop_task(
                "plan-next",
                "--contract",
                str(loop_contract),
                "--state",
                str(legacy_binding),
                "--output-dir",
                str(canonical_state.parent / "legacy-plan-two"),
                "--operation-id",
                "caller-plan-two",
            )
            first_payload = json.loads(first.stdout)
            replay_payload = json.loads(replay.stdout)

            self.assertEqual(first.returncode, 0, first_payload)
            self.assertEqual(replay.returncode, 0, replay_payload)
            self.assertEqual(first_payload["iteration_id"], "iter-001")
            self.assertEqual(replay_payload["iteration_id"], "iter-001")
            self.assertEqual(replay_payload["adapter_status"], "already_applied")
            workflow_state = json.loads(canonical_state.read_text(encoding="utf-8"))
            self.assertEqual(workflow_state["loop_current_iteration"], 1)
            binding = json.loads(legacy_binding.read_text(encoding="utf-8"))
            operation_ids = list(binding["operation_ledger"])
            self.assertEqual(len(operation_ids), 2)  # init-state plus one planned iteration
            self.assertTrue(any("sample-loop" in item and "iter-001" in item for item in operation_ids))
            self.assertNotIn("caller-plan-one", operation_ids)
            self.assertNotIn("caller-plan-two", operation_ids)

    def test_init_with_a_second_legacy_binding_cannot_reset_canonical_loop_state(self) -> None:
        runtime_helper = load_module(RUNTIME_LOOP_SELFTEST_PATH, "loop_init_binding_identity_helper")
        with tempfile.TemporaryDirectory(prefix="loop-init-binding-identity.") as tmp_dir:
            tmp = Path(tmp_dir)
            loop_contract_payload = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
            loop_contract_payload["work_units"] = [
                {"role": "implementation-worker", "work_unit_id": "wu-loop-policy"}
            ]
            loop_contract = tmp / "loop-contract.json"
            runtime_helper.write_json(loop_contract, loop_contract_payload)
            canonical_state = runtime_helper.prepare_state(tmp)
            canonical_state_payload = json.loads(canonical_state.read_text(encoding="utf-8"))
            canonical_contract = Path(canonical_state_payload["contract_path"])
            implementation_root = tmp / "project"
            first_binding = canonical_state.parent / "loop-binding-one.json"
            second_binding = canonical_state.parent / "loop-binding-two.json"

            initialized = run_loop_task(
                "init-state",
                "--contract",
                str(loop_contract),
                "--output",
                str(first_binding),
                "--implementation-root",
                str(implementation_root),
                "--workflow-state",
                str(canonical_state),
                "--workflow-contract",
                str(canonical_contract),
            )
            self.assertEqual(initialized.returncode, 0, initialized.stdout)
            planned = run_loop_task(
                "plan-next",
                "--contract",
                str(loop_contract),
                "--state",
                str(first_binding),
                "--output-dir",
                str(canonical_state.parent / "legacy-plan"),
            )
            self.assertEqual(planned.returncode, 0, planned.stdout)
            before = json.loads(canonical_state.read_text(encoding="utf-8"))
            self.assertEqual(before["loop_current_iteration"], 1)

            reinitialized = run_loop_task(
                "init-state",
                "--contract",
                str(loop_contract),
                "--output",
                str(second_binding),
                "--implementation-root",
                str(implementation_root),
                "--workflow-state",
                str(canonical_state),
                "--workflow-contract",
                str(canonical_contract),
            )
            payload = json.loads(reinitialized.stdout)
            self.assertEqual(reinitialized.returncode, 1, payload)
            self.assertEqual(payload["status"], "FAIL")
            self.assertEqual(payload["error_code"], "id_conflict")
            self.assertIs(payload["runtime_invoked"], False)
            self.assertFalse(second_binding.exists())
            after = json.loads(canonical_state.read_text(encoding="utf-8"))
            self.assertEqual(after["loop_current_iteration"], 1)
            self.assertEqual(after["loop_next_action"], before["loop_next_action"])

    def test_evaluate_binds_one_result_content_per_iteration_and_replays_by_bytes(self) -> None:
        runtime_helper = load_module(RUNTIME_LOOP_SELFTEST_PATH, "loop_evaluation_identity_helper")
        with tempfile.TemporaryDirectory(prefix="loop-evaluation-identity.") as tmp_dir:
            tmp = Path(tmp_dir)
            loop_contract_payload = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
            loop_contract_payload["work_units"] = [
                {"role": "implementation-worker", "work_unit_id": "wu-loop-policy"}
            ]
            loop_contract = tmp / "loop-contract.json"
            runtime_helper.write_json(loop_contract, loop_contract_payload)
            canonical_state = runtime_helper.prepare_state(tmp)
            canonical_state_payload = json.loads(canonical_state.read_text(encoding="utf-8"))
            canonical_contract = Path(canonical_state_payload["contract_path"])
            implementation_root = tmp / "project"
            binding = canonical_state.parent / "loop-binding.json"

            initialized = run_loop_task(
                "init-state",
                "--contract",
                str(loop_contract),
                "--output",
                str(binding),
                "--implementation-root",
                str(implementation_root),
                "--workflow-state",
                str(canonical_state),
                "--workflow-contract",
                str(canonical_contract),
            )
            self.assertEqual(initialized.returncode, 0, initialized.stdout)
            planned = run_loop_task(
                "plan-next",
                "--contract",
                str(loop_contract),
                "--state",
                str(binding),
                "--output-dir",
                str(canonical_state.parent / "legacy-plan"),
            )
            self.assertEqual(planned.returncode, 0, planned.stdout)

            result_one = canonical_state.parent / "loop" / "iter-001" / "incoming" / "wu-loop-policy.json"
            result_payload = runtime_helper.result_payload("iter-001", "wu-loop-policy")
            runtime_helper.write_json(result_one, result_payload)
            output_one = canonical_state.parent / "evaluation-one.json"
            evaluated = run_loop_task(
                "evaluate-iteration",
                "--contract",
                str(loop_contract),
                "--state",
                str(binding),
                "--result",
                str(result_one),
                "--output",
                str(output_one),
            )
            evaluated_payload = json.loads(evaluated.stdout)
            self.assertEqual(evaluated.returncode, 0, evaluated_payload)
            canonical_evaluation = Path(evaluated_payload["canonical_artifact_path"])
            canonical_before = canonical_evaluation.read_bytes()

            result_copy = canonical_state.parent / "loop" / "iter-001" / "incoming" / "same-bytes.json"
            result_copy.write_bytes(result_one.read_bytes())
            output_replay = canonical_state.parent / "evaluation-replay.json"
            replayed = run_loop_task(
                "evaluate-iteration",
                "--contract",
                str(loop_contract),
                "--state",
                str(binding),
                "--result",
                str(result_copy),
                "--output",
                str(output_replay),
            )
            replayed_payload = json.loads(replayed.stdout)
            self.assertEqual(replayed.returncode, 0, replayed_payload)
            self.assertEqual(replayed_payload["adapter_status"], "already_applied")
            self.assertTrue(output_replay.is_file())
            self.assertEqual(canonical_evaluation.read_bytes(), canonical_before)

            changed_payload = copy.deepcopy(result_payload)
            changed_payload["evidence_links"].append("artifact://evidence/different")
            runtime_helper.write_json(result_copy, changed_payload)
            output_conflict = canonical_state.parent / "evaluation-conflict.json"
            conflicted = run_loop_task(
                "evaluate-iteration",
                "--contract",
                str(loop_contract),
                "--state",
                str(binding),
                "--result",
                str(result_copy),
                "--output",
                str(output_conflict),
            )
            conflict_payload = json.loads(conflicted.stdout)
            self.assertEqual(conflicted.returncode, 1, conflict_payload)
            self.assertEqual(conflict_payload["status"], "FAIL")
            self.assertEqual(conflict_payload["error_code"], "id_conflict")
            self.assertIs(conflict_payload["runtime_invoked"], False)
            self.assertFalse(output_conflict.exists())
            self.assertEqual(canonical_evaluation.read_bytes(), canonical_before)

            binding_payload = json.loads(binding.read_text(encoding="utf-8"))
            evaluate_ids = [
                operation_id
                for operation_id in binding_payload["operation_ledger"]
                if ":evaluate:iter-001" in operation_id
            ]
            self.assertEqual(len(evaluate_ids), 1)

    def test_evaluation_snapshot_partial_copy_is_removed_before_retry(self) -> None:
        loop_task = load_module(LOOP_TASK_PATH, "loop_snapshot_atomicity_helper")
        with tempfile.TemporaryDirectory(prefix="loop-snapshot-atomicity.") as tmp_dir:
            implementation_root = Path(tmp_dir) / "project"
            runtime_root = implementation_root / "codex_artifact" / "aiskill-runtime"
            canonical_state = runtime_root / "runs" / "run-001" / "workflow-state.json"
            canonical_state.parent.mkdir(parents=True)
            source = implementation_root / "codex_artifact" / "worker-result.json"
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(b'{"status":"done"}\n')
            binding = {
                "canonical_state_path": str(canonical_state),
                "implementation_root": str(implementation_root),
                "runtime_artifact_root": str(runtime_root),
            }
            snapshot = canonical_state.parent / "loop" / "iter-001" / "incoming" / "evaluation-input.json"

            def partial_copy(_source: Path, target: Path) -> None:
                Path(target).write_bytes(b"partial")
                raise OSError("injected partial copy failure")

            with mock.patch.object(loop_task.shutil, "copyfile", side_effect=partial_copy):
                with self.assertRaisesRegex(OSError, "injected partial copy failure"):
                    loop_task.bind_evaluation_input(binding, "iter-001", source)

            self.assertFalse(snapshot.exists())
            canonical_input, result_hash, existing_hash = loop_task.bind_evaluation_input(
                binding, "iter-001", source
            )
            self.assertEqual(canonical_input, snapshot.resolve())
            self.assertEqual(existing_hash, "")
            self.assertEqual(result_hash, hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertEqual(snapshot.read_bytes(), source.read_bytes())

    def test_evaluation_snapshot_rejects_content_changed_after_validation(self) -> None:
        loop_task = load_module(LOOP_TASK_PATH, "loop_snapshot_content_binding_helper")
        with tempfile.TemporaryDirectory(prefix="loop-snapshot-content-binding.") as tmp_dir:
            implementation_root = Path(tmp_dir) / "project"
            runtime_root = implementation_root / "codex_artifact" / "aiskill-runtime"
            canonical_state = runtime_root / "runs" / "run-001" / "workflow-state.json"
            canonical_state.parent.mkdir(parents=True)
            source = implementation_root / "codex_artifact" / "worker-result.json"
            source.parent.mkdir(parents=True, exist_ok=True)
            validated_bytes = b'{"status":"done","version":"A"}\n'
            changed_bytes = b'{"status":"done","version":"B"}\n'
            source.write_bytes(validated_bytes)
            binding = {
                "canonical_state_path": str(canonical_state),
                "implementation_root": str(implementation_root),
                "runtime_artifact_root": str(runtime_root),
            }
            snapshot = canonical_state.parent / "loop" / "iter-001" / "incoming" / "evaluation-input.json"
            validated_hash = hashlib.sha256(validated_bytes).hexdigest()

            def changed_copy(_source: Path, target: Path) -> None:
                Path(target).write_bytes(changed_bytes)

            with mock.patch.object(loop_task.shutil, "copyfile", side_effect=changed_copy):
                with self.assertRaisesRegex(loop_task.EvaluationInputChangedError, "changed after validation"):
                    loop_task.bind_evaluation_input(
                        binding,
                        "iter-001",
                        source,
                        expected_result_hash=validated_hash,
                    )

            self.assertFalse(snapshot.exists())

    def test_facade_commands_map_to_exact_runtime_sequences(self) -> None:
        payload = self.payload()
        expected = {
            "validate-contract": [("validate-contract", ["--contract", payload["contract_path"]])],
            "init-state": [("initialize-loop", ["--workflow-state", payload["canonical_state_path"]])],
            "plan-next": [("plan-next-iteration", ["--workflow-state", payload["canonical_state_path"]])],
            "evaluate-iteration": [
                (
                    "ingest-loop-result",
                    [
                        "--workflow-state",
                        payload["canonical_state_path"],
                        "--iteration-id",
                        payload["iteration_id"],
                        "--result",
                        payload["result_path"],
                    ],
                ),
                (
                    "evaluate-loop-iteration",
                    ["--workflow-state", payload["canonical_state_path"], "--iteration-id", payload["iteration_id"]],
                ),
            ],
            "status": [
                ("loop-status", ["--workflow-state", payload["canonical_state_path"]]),
                ("next-action", ["--workflow-state", payload["canonical_state_path"]]),
            ],
        }
        for facade_command, expected_calls in expected.items():
            with self.subTest(facade_command=facade_command):
                adapter, invoker, _ = self.make_adapter()
                result = adapter.execute(
                    facade_command=facade_command,
                    operation_id=f"operation-{facade_command}",
                    payload=copy.deepcopy(payload),
                )
                self.assertEqual(result["status"], "ok")
                self.assertEqual(invoker.calls, expected_calls)

    def test_validate_worker_result_is_local_and_never_ingests(self) -> None:
        adapter, invoker, _ = self.make_adapter()
        result = adapter.execute(
            facade_command="validate-worker-result",
            operation_id="validate-result-001",
            payload=self.payload(),
        )
        self.assertEqual(result["status"], "validated")
        self.assertIs(result["ingested"], False)
        self.assertEqual(invoker.calls, [])

    def test_validate_worker_result_enforces_minimum_schema_and_evidence(self) -> None:
        cases: list[tuple[str, Any]] = [
            ("agent", lambda worker: worker.pop("runtime_agent_id")),
            ("work-unit", lambda worker: worker.pop("work_unit_id")),
            ("status", lambda worker: worker.pop("status")),
            ("iteration", lambda worker: worker.update({"iteration_id": "iter-999"})),
            ("evidence", lambda worker: worker.update({"evidence_links": []})),
        ]
        for name, mutate in cases:
            with self.subTest(name=name):
                adapter, invoker, store = self.make_adapter()
                payload = self.payload()
                mutate(payload["worker_result"])
                result = adapter.execute(
                    facade_command="validate-worker-result",
                    operation_id=f"invalid-worker-schema-{name}",
                    payload=payload,
                )
                self.assertEqual(result["status"], "invalid")
                self.assertEqual(result["error_code"], "invalid_result")
                self.assertIs(result["ingested"], False)
                self.assertEqual(invoker.calls, [])
                self.assertEqual(store.records, {})

    def test_worker_stop_is_valid_but_never_completion_eligible(self) -> None:
        for stop_reason in ("budget_exhausted", "risk_escalation", "user_requested"):
            with self.subTest(stop_reason=stop_reason):
                adapter, invoker, store = self.make_adapter()
                payload = self.payload()
                payload["worker_result"].update(
                    {
                        "completion_decision": "stop",
                        "stop_reason": stop_reason,
                        "stop_signal": True,
                        "verified_completion": False,
                    }
                )
                result = adapter.execute(
                    facade_command="validate-worker-result",
                    operation_id=f"validate-valid-stop-{stop_reason}",
                    payload=payload,
                )
                self.assertEqual(result["status"], "validated")
                self.assertIs(result["ingested"], False)
                self.assertIs(result["verified_completion"], False)
                self.assertIs(result["completion_eligible"], False)
                self.assertEqual(invoker.calls, [])
                self.assertEqual(store.records, {})

    def test_validate_worker_result_rejects_path_escape_and_self_graded_done(self) -> None:
        adapter, invoker, store = self.make_adapter()
        invalid_result_paths = (
            "../outside/worker-result.json",
            "/outside/worker-result.json",
            "C:/outside/worker-result.json",
            "codex_context/sample/worker-result.json",
            "codex_artifact-evil/sample/worker-result.json",
        )
        for index, result_path in enumerate(invalid_result_paths, start=1):
            with self.subTest(result_path=result_path):
                escaped = self.payload()
                escaped["result_path"] = result_path
                path_result = adapter.execute(
                    facade_command="validate-worker-result",
                    operation_id=f"validate-path-escape-{index}",
                    payload=escaped,
                )
                self.assertNotIn(path_result["status"], {"ok", "validated"})
                self.assertEqual(path_result["error_code"], "path_violation")

        self_graded = self.payload()
        self_graded["worker_result"].update(
            {
                "completion_decision": "done",
                "self_graded_done": True,
                "verified_completion": True,
            }
        )
        grade_result = adapter.execute(
            facade_command="validate-worker-result",
            operation_id="validate-self-grade",
            payload=self_graded,
        )
        self.assertNotIn(grade_result["status"], {"ok", "validated"})
        self.assertEqual(grade_result["error_code"], "verification_required")

        forged_checkpoint = self.payload()
        forged_checkpoint["worker_result"].update(
            {
                "completion_decision": "done",
                "human_checkpoint": True,
                "result_producer_role": "generator",
                "verified_completion": True,
            }
        )
        forged_result = adapter.execute(
            facade_command="validate-worker-result",
            operation_id="validate-forged-checkpoint",
            payload=forged_checkpoint,
        )
        self.assertNotIn(forged_result["status"], {"ok", "validated"})
        self.assertEqual(forged_result["error_code"], "verification_required")

        for stop_reason in ("budget_exhausted", "risk_escalation", "user_requested"):
            with self.subTest(stop_reason=stop_reason):
                stopped = self.payload()
                stopped["worker_result"].update(
                    {
                        "completion_decision": "done",
                        "stop_reason": stop_reason,
                        "stop_signal": True,
                        "verified_completion": True,
                    }
                )
                stopped_result = adapter.execute(
                    facade_command="validate-worker-result",
                    operation_id=f"validate-stop-{stop_reason}",
                    payload=stopped,
                )
                self.assertNotIn(stopped_result["status"], {"ok", "validated"})
                self.assertEqual(stopped_result["error_code"], "verification_required")
        self.assertEqual(invoker.calls, [])
        self.assertEqual(store.records, {})

    def test_adapter_rejects_untrusted_boundary_root_overrides(self) -> None:
        outside_root = ROOT.parent / "outside-project"
        cases = (
            {
                "implementation_root": str(ROOT),
                "artifact_root": str(ROOT / "codex_context"),
                "runtime_artifact_root": str(ROOT / "codex_context" / "aiskill-runtime"),
                "canonical_state_path": "codex_context/aiskill-runtime/workflow-state.json",
            },
            {
                "implementation_root": str(ROOT),
                "artifact_root": str(ROOT / "codex_artifact"),
                "runtime_artifact_root": str(ROOT / "codex_artifact" / "other"),
                "canonical_state_path": "codex_artifact/other/workflow-state.json",
            },
            {
                "implementation_root": str(outside_root),
                "artifact_root": str(outside_root / "codex_artifact"),
                "runtime_artifact_root": str(outside_root / "codex_artifact" / "aiskill-runtime"),
                "canonical_state_path": str(
                    outside_root / "codex_artifact" / "aiskill-runtime" / "workflow-state.json"
                ),
            },
            {
                "implementation_root": str(ROOT),
                "artifact_root": str(outside_root / "codex_artifact"),
                "runtime_artifact_root": str(outside_root / "codex_artifact" / "aiskill-runtime"),
                "canonical_state_path": str(
                    outside_root / "codex_artifact" / "aiskill-runtime" / "workflow-state.json"
                ),
            },
        )
        for index, overrides in enumerate(cases, start=1):
            with self.subTest(overrides=overrides):
                adapter, invoker, store = self.make_adapter()
                payload = self.payload()
                payload.update(overrides)
                result = adapter.execute(
                    facade_command="init-state",
                    operation_id=f"validate-untrusted-root-{index}",
                    payload=payload,
                )
                self.assertNotEqual(result["status"], "ok")
                self.assertEqual(result["error_code"], "path_violation")
                self.assertEqual(invoker.calls, [])
                self.assertEqual(store.records, {})

    def test_all_runtime_artifact_paths_reject_escape_and_wrong_root(self) -> None:
        invalid_paths = (
            "../outside/runtime-artifact.json",
            "/outside/runtime-artifact.json",
            "C:/outside/runtime-artifact.json",
            "codex_context/sample/runtime-artifact.json",
            "codex_artifact/other/runtime-artifact.json",
            "codex_artifact-evil/aiskill-runtime/runtime-artifact.json",
        )
        for field in ("canonical_state_path", "contract_path", "legacy_state_path"):
            for index, invalid_path in enumerate(invalid_paths, start=1):
                with self.subTest(field=field, invalid_path=invalid_path):
                    adapter, invoker, store = self.make_adapter()
                    payload = self.payload()
                    payload[field] = invalid_path
                    result = adapter.execute(
                        facade_command="init-state",
                        operation_id=f"validate-{field}-{index}",
                        payload=payload,
                    )
                    self.assertNotEqual(result["status"], "ok")
                    self.assertEqual(result["error_code"], "path_violation")
                    self.assertEqual(invoker.calls, [])
                    self.assertEqual(store.records, {})

    def test_adapter_rejects_missing_boundary_and_identity_fields(self) -> None:
        for field in (
            "implementation_root",
            "artifact_root",
            "runtime_artifact_root",
            "canonical_state_path",
            "contract_path",
            "legacy_state_path",
        ):
            with self.subTest(field=field):
                adapter, invoker, store = self.make_adapter()
                payload = self.payload()
                payload.pop(field)
                result = adapter.execute(
                    facade_command="init-state",
                    operation_id=f"missing-{field}",
                    payload=payload,
                )
                self.assertEqual(result["status"], "blocked")
                self.assertEqual(result["error_code"], "path_violation")
                self.assertEqual(invoker.calls, [])
                self.assertEqual(store.records, {})

        for field in ("loop_id", "workflow_id", "contract_hash"):
            with self.subTest(field=field):
                adapter, invoker, store = self.make_adapter()
                payload = self.payload()
                payload.pop(field)
                result = adapter.execute(
                    facade_command="init-state",
                    operation_id=f"missing-{field}",
                    payload=payload,
                )
                self.assertEqual(result["status"], "conflict")
                self.assertEqual(result["error_code"], "id_conflict")
                self.assertEqual(invoker.calls, [])
                self.assertEqual(store.records, {})

        adapter, invoker, store = self.make_adapter()
        result = adapter.execute(facade_command="init-state", operation_id="", payload=self.payload())
        self.assertEqual(result["status"], "conflict")
        self.assertEqual(result["error_code"], "id_conflict")
        self.assertEqual(invoker.calls, [])
        self.assertEqual(store.records, {})

        adapter, invoker, store = self.make_adapter()
        missing_result_path = self.payload()
        missing_result_path.pop("result_path")
        result = adapter.execute(
            facade_command="validate-worker-result",
            operation_id="missing-result-path",
            payload=missing_result_path,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["error_code"], "path_violation")
        self.assertEqual(invoker.calls, [])
        self.assertEqual(store.records, {})

    def test_validate_worker_result_resolves_link_before_boundary_check(self) -> None:
        with tempfile.TemporaryDirectory(prefix="loop-result-link-boundary.") as tmp_dir:
            root = Path(tmp_dir) / "project"
            artifact_root = root / "codex_artifact"
            runtime_artifact_root = artifact_root / "aiskill-runtime"
            outside = Path(tmp_dir) / "outside"
            runtime_artifact_root.mkdir(parents=True)
            outside.mkdir()
            link = runtime_artifact_root / "escape-link"
            create_directory_link(outside, link)
            try:
                for field, facade_command in (
                    ("result_path", "validate-worker-result"),
                    ("canonical_state_path", "init-state"),
                    ("contract_path", "validate-contract"),
                    ("legacy_state_path", "init-state"),
                ):
                    with self.subTest(field=field):
                        adapter, invoker, store = self.make_adapter(implementation_root=root)
                        payload = self.payload()
                        payload["implementation_root"] = str(root)
                        payload["artifact_root"] = str(artifact_root)
                        payload["runtime_artifact_root"] = str(runtime_artifact_root)
                        payload[field] = str(link / f"{field}.json")
                        result = adapter.execute(
                            facade_command=facade_command,
                            operation_id=f"validate-link-escape-{field}",
                            payload=payload,
                        )
                        self.assertNotIn(result["status"], {"ok", "validated"})
                        self.assertEqual(result["error_code"], "path_violation")
                        self.assertEqual(invoker.calls, [])
                        self.assertEqual(store.records, {})
            finally:
                remove_directory_link(link)

    def test_binding_is_canonical_and_replay_is_idempotent(self) -> None:
        adapter, invoker, store = self.make_adapter()
        payload = self.payload()
        first = adapter.execute(facade_command="init-state", operation_id="iteration-1-init", payload=payload)
        self.assertEqual(first["status"], "ok")
        self.assertEqual(len(invoker.calls), 1)
        binding = store.records["loop-example"]
        self.assertEqual(
            {key: binding[key] for key in (
                "binding_schema_version",
                "loop_adapter_version",
                "loop_id",
                "workflow_id",
                "contract_hash",
                "canonical_state_path",
                "legacy_state_path",
                "last_operation_id",
                "last_payload_hash",
                "last_facade_command",
            )},
            {
                "binding_schema_version": "1",
                "loop_adapter_version": "v1",
                "loop_id": "loop-example",
                "workflow_id": "workflow-example",
                "contract_hash": payload["contract_hash"],
                "canonical_state_path": payload["canonical_state_path"],
                "legacy_state_path": payload["legacy_state_path"],
                "last_operation_id": "iteration-1-init",
                "last_payload_hash": canonical_hash(payload),
                "last_facade_command": "init-state",
            },
        )

        replay = adapter.execute(facade_command="init-state", operation_id="iteration-1-init", payload=payload)
        self.assertEqual(replay["status"], "already_applied")
        self.assertEqual(replay["runtime_results"], first["runtime_results"])
        self.assertIs(replay["runtime_invoked"], False)
        self.assertEqual(len(invoker.calls), 1)

        conflicting_payload = copy.deepcopy(payload)
        conflicting_payload["workflow_id"] = "workflow-conflict"
        conflict = adapter.execute(
            facade_command="init-state",
            operation_id="iteration-1-init",
            payload=conflicting_payload,
        )
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["error_code"], "id_conflict")
        self.assertEqual(len(invoker.calls), 1)

    def test_operation_id_cannot_be_reused_across_facade_commands(self) -> None:
        adapter, invoker, _ = self.make_adapter()
        payload = self.payload()
        initialized = adapter.execute(
            facade_command="init-state",
            operation_id="shared-operation-id",
            payload=payload,
        )
        self.assertEqual(initialized["status"], "ok")

        conflict = adapter.execute(
            facade_command="plan-next",
            operation_id="shared-operation-id",
            payload=payload,
        )
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["error_code"], "id_conflict")
        self.assertEqual(len(invoker.calls), 1)

    def test_historical_operation_replay_remains_idempotent_after_later_operations(self) -> None:
        adapter, invoker, store = self.make_adapter()
        payload = self.payload()
        initialized = adapter.execute(
            facade_command="init-state",
            operation_id="historical-init",
            payload=payload,
        )
        planned = adapter.execute(
            facade_command="plan-next",
            operation_id="later-plan",
            payload=payload,
        )
        self.assertEqual(initialized["status"], "ok")
        self.assertEqual(planned["status"], "ok")
        self.assertEqual(len(invoker.calls), 2)

        replay = adapter.execute(
            facade_command="init-state",
            operation_id="historical-init",
            payload=payload,
        )
        self.assertEqual(replay["status"], "already_applied")
        self.assertIs(replay["runtime_invoked"], False)
        self.assertEqual(len(invoker.calls), 2)
        ledger = store.records["loop-example"]["operation_ledger"]
        self.assertEqual(set(ledger), {"historical-init", "later-plan"})

        changed = copy.deepcopy(payload)
        changed["iteration_id"] = "iter-002"
        conflict = adapter.execute(
            facade_command="init-state",
            operation_id="historical-init",
            payload=changed,
        )
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["error_code"], "id_conflict")
        self.assertEqual(len(invoker.calls), 2)

    def test_file_binding_store_path_must_match_declared_legacy_path(self) -> None:
        module = self.adapter_module()
        with tempfile.TemporaryDirectory(prefix="loop-binding-path.") as tmp_dir:
            root = Path(tmp_dir) / "project"
            runtime_root = root / "codex_artifact" / "aiskill-runtime"
            runtime_root.mkdir(parents=True)
            outside_binding = Path(tmp_dir) / "outside-binding.json"
            invoker = FakeRuntimeInvoker()
            adapter = module.LoopWorkflowAdapter(
                invoker,
                module.FileBindingStore(outside_binding),
                implementation_root=root,
            )
            payload = self.payload()
            payload.update(
                {
                    "implementation_root": str(root),
                    "artifact_root": str(root / "codex_artifact"),
                    "runtime_artifact_root": str(runtime_root),
                    "canonical_state_path": str(runtime_root / "workflow-state.json"),
                    "contract_path": str(runtime_root / "workflow-contract.json"),
                    "legacy_state_path": str(runtime_root / "loop-state.json"),
                }
            )

            result = adapter.execute(
                facade_command="init-state",
                operation_id="binding-path-mismatch",
                payload=payload,
            )
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["error_code"], "path_violation")
            self.assertEqual(invoker.calls, [])
            self.assertFalse(outside_binding.exists())

    def test_project_artifact_root_link_cannot_escape_implementation_root(self) -> None:
        with tempfile.TemporaryDirectory(prefix="loop-artifact-root-link.") as tmp_dir:
            root = Path(tmp_dir) / "project"
            outside = Path(tmp_dir) / "outside"
            root.mkdir()
            outside.mkdir()
            artifact_link = root / "codex_artifact"
            create_directory_link(outside, artifact_link)
            try:
                runtime_root = artifact_link / "aiskill-runtime"
                runtime_root.mkdir()
                adapter, invoker, store = self.make_adapter(implementation_root=root)
                payload = self.payload()
                payload.update(
                    {
                        "implementation_root": str(root),
                        "artifact_root": str(artifact_link),
                        "runtime_artifact_root": str(runtime_root),
                        "canonical_state_path": str(runtime_root / "workflow-state.json"),
                        "contract_path": str(runtime_root / "workflow-contract.json"),
                        "legacy_state_path": str(runtime_root / "loop-state.json"),
                    }
                )
                result = adapter.execute(
                    facade_command="init-state",
                    operation_id="artifact-root-link-escape",
                    payload=payload,
                )
                self.assertEqual(result["status"], "blocked")
                self.assertEqual(result["error_code"], "path_violation")
                self.assertEqual(invoker.calls, [])
                self.assertEqual(store.records, {})
            finally:
                remove_directory_link(artifact_link)

    def test_corrupt_existing_binding_is_not_silently_overwritten(self) -> None:
        module = self.adapter_module()
        with tempfile.TemporaryDirectory(prefix="loop-corrupt-binding.") as tmp_dir:
            root = Path(tmp_dir) / "project"
            runtime_root = root / "codex_artifact" / "aiskill-runtime"
            runtime_root.mkdir(parents=True)
            binding_path = runtime_root / "loop-state.json"
            original = "{not-valid-json\n"
            binding_path.write_text(original, encoding="utf-8")
            invoker = FakeRuntimeInvoker()
            adapter = module.LoopWorkflowAdapter(
                invoker,
                module.FileBindingStore(binding_path),
                implementation_root=root,
            )
            payload = self.payload()
            payload.update(
                {
                    "implementation_root": str(root),
                    "artifact_root": str(root / "codex_artifact"),
                    "runtime_artifact_root": str(runtime_root),
                    "canonical_state_path": str(runtime_root / "workflow-state.json"),
                    "contract_path": str(runtime_root / "workflow-contract.json"),
                    "legacy_state_path": str(binding_path),
                }
            )

            result = adapter.execute(
                facade_command="init-state",
                operation_id="corrupt-binding",
                payload=payload,
            )
            self.assertEqual(result["status"], "conflict")
            self.assertEqual(result["error_code"], "id_conflict")
            self.assertEqual(invoker.calls, [])
            self.assertEqual(binding_path.read_text(encoding="utf-8"), original)

    def test_evaluate_replay_does_not_reingest(self) -> None:
        adapter, invoker, _ = self.make_adapter()
        payload = self.payload()
        first = adapter.execute(
            facade_command="evaluate-iteration",
            operation_id="iteration-1-evaluate",
            payload=payload,
        )
        self.assertEqual(first["status"], "ok")
        self.assertEqual([command for command, _ in invoker.calls], [
            "ingest-loop-result",
            "evaluate-loop-iteration",
        ])
        replay = adapter.execute(
            facade_command="evaluate-iteration",
            operation_id="iteration-1-evaluate",
            payload=payload,
        )
        self.assertEqual(replay["status"], "already_applied")
        self.assertEqual(len(invoker.calls), 2)

    def test_evaluate_retry_after_partial_runtime_failure_does_not_reingest(self) -> None:
        module = self.adapter_module()
        store = FakeBindingStore()
        first_invoker = FakeRuntimeInvoker(response_statuses=["ok", "FAIL"])
        adapter = module.LoopWorkflowAdapter(first_invoker, store, implementation_root=ROOT)
        payload = self.payload()
        partial = adapter.execute(
            facade_command="evaluate-iteration",
            operation_id="iteration-1-evaluate-partial",
            payload=payload,
        )
        self.assertNotEqual(partial["status"], "ok")
        self.assertEqual([command for command, _ in first_invoker.calls], [
            "ingest-loop-result",
            "evaluate-loop-iteration",
        ])
        partial_binding = store.records["loop-example"]
        self.assertEqual(partial_binding["pending_operation_id"], "iteration-1-evaluate-partial")
        self.assertEqual(partial_binding["pending_payload_hash"], canonical_hash(payload))
        self.assertEqual(partial_binding["pending_phase"], "ingest_applied")

        conflict_invoker = FakeRuntimeInvoker()
        conflict_adapter = module.LoopWorkflowAdapter(conflict_invoker, store, implementation_root=ROOT)
        conflicting_payload = copy.deepcopy(payload)
        conflicting_payload["workflow_id"] = "workflow-conflict"
        conflict = conflict_adapter.execute(
            facade_command="evaluate-iteration",
            operation_id="iteration-1-evaluate-partial",
            payload=conflicting_payload,
        )
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["error_code"], "id_conflict")
        self.assertEqual(conflict_invoker.calls, [])
        self.assertEqual(store.records["loop-example"], partial_binding)

        retry_invoker = FakeRuntimeInvoker(response_statuses=["ok"])
        rebuilt_adapter = module.LoopWorkflowAdapter(retry_invoker, store, implementation_root=ROOT)
        recovered = rebuilt_adapter.execute(
            facade_command="evaluate-iteration",
            operation_id="iteration-1-evaluate-partial",
            payload=payload,
        )
        self.assertEqual(recovered["status"], "ok")
        self.assertEqual([command for command, _ in retry_invoker.calls], ["evaluate-loop-iteration"])
        completed_binding = store.records["loop-example"]
        self.assertEqual(completed_binding["last_operation_id"], "iteration-1-evaluate-partial")
        self.assertNotIn("pending_operation_id", completed_binding)
        self.assertNotIn("pending_payload_hash", completed_binding)
        self.assertNotIn("pending_facade_command", completed_binding)
        self.assertNotIn("pending_phase", completed_binding)

        replay = rebuilt_adapter.execute(
            facade_command="evaluate-iteration",
            operation_id="iteration-1-evaluate-partial",
            payload=payload,
        )
        self.assertEqual(replay["status"], "already_applied")
        self.assertEqual(len(retry_invoker.calls), 1)

    def test_failed_runtime_response_does_not_persist_binding(self) -> None:
        adapter, invoker, store = self.make_adapter(response_status="FAIL")
        result = adapter.execute(
            facade_command="init-state",
            operation_id="failed-init",
            payload=self.payload(),
        )
        self.assertNotEqual(result["status"], "ok")
        self.assertEqual(len(invoker.calls), 1)
        self.assertEqual(store.records, {})

    def test_semantic_failure_and_unknown_runtime_statuses_do_not_persist_binding(self) -> None:
        for runtime_status in ("conflict", "invalid", "unverified", "unexpected-status"):
            with self.subTest(runtime_status=runtime_status):
                adapter, invoker, store = self.make_adapter(response_status=runtime_status)
                result = adapter.execute(
                    facade_command="init-state",
                    operation_id=f"semantic-failure-{runtime_status}",
                    payload=self.payload(),
                )
                self.assertEqual(result["status"], "runtime_failed")
                self.assertEqual(len(invoker.calls), 1)
                self.assertEqual(store.records, {})

    def test_subprocess_invoker_uses_argv_without_shell(self) -> None:
        module = self.adapter_module()
        completed = subprocess.CompletedProcess([], 0, '{"status":"ok"}\n', "")
        with mock.patch.object(module.subprocess, "run", return_value=completed) as run:
            result = module.SubprocessRuntimeInvoker().invoke(
                "loop-status",
                ["--workflow-state", "codex_artifact/aiskill-runtime/sample/workflow-state.json"],
            )
        self.assertEqual(result["status"], "ok")
        argv = run.call_args.args[0]
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[2:], [
            "loop-status",
            "--workflow-state",
            "codex_artifact/aiskill-runtime/sample/workflow-state.json",
            "--format",
            "json",
        ])
        self.assertFalse(run.call_args.kwargs.get("shell", False))

    def test_missing_human_checkpoint_has_stable_error_code(self) -> None:
        completed = run_loop_task("validate-contract", "--contract", str(INVALID_CHECKPOINT))
        payload = json.loads(completed.stdout)
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(payload["status"], "FAIL")
        self.assertEqual(payload["error_code"], "missing_checkpoint_policy")
        self.assertTrue(any("human_checkpoint" in error for error in payload["errors"]))

    def test_existing_negative_contracts_keep_specific_error_codes(self) -> None:
        cases = (
            ("invalid-no-evaluator.json", "missing_evaluator"),
            ("invalid-no-budget.json", "missing_budget"),
            ("invalid-auto-execution.json", "invalid_contract"),
        )
        for fixture_name, expected_error_code in cases:
            with self.subTest(fixture_name=fixture_name):
                fixture = ROOT / "wuyong-loop-task" / "selftests" / fixture_name
                completed = run_loop_task("validate-contract", "--contract", str(fixture))
                payload = json.loads(completed.stdout)
                self.assertEqual(completed.returncode, 1)
                self.assertEqual(payload["status"], "FAIL")
                self.assertEqual(payload["error_code"], expected_error_code)

    def test_final_only_is_rejected_for_mutating_iteration(self) -> None:
        mutation_signals = (
            ("iteration_policy.mutating_iteration", lambda contract: contract["iteration_policy"].update({"mutating_iteration": True})),
            ("work_units[].mutates_state", lambda contract: contract["work_units"][0].update({"mutates_state": True})),
        )
        for signal, apply_signal in mutation_signals:
            with self.subTest(signal=signal):
                contract = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
                contract["human_checkpoint"] = {
                    "mode": "final-only",
                    "owner": "user",
                    "required_before_completion": True,
                }
                apply_signal(contract)
                with tempfile.TemporaryDirectory(prefix="loop-final-only.") as tmp_dir:
                    path = Path(tmp_dir) / "contract.json"
                    path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
                    completed = run_loop_task("validate-contract", "--contract", str(path))
                payload = json.loads(completed.stdout)
                self.assertEqual(completed.returncode, 1)
                self.assertEqual(payload["error_code"], "invalid_contract")
                self.assertTrue(any("final-only" in error for error in payload["errors"]))

    def test_final_only_requires_explicit_read_only_declarations(self) -> None:
        contract = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
        contract["human_checkpoint"] = {
            "mode": "final-only",
            "owner": "user",
            "required_before_completion": True,
        }
        with tempfile.TemporaryDirectory(prefix="loop-final-only-readonly.") as tmp_dir:
            path = Path(tmp_dir) / "contract.json"
            path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
            undeclared = run_loop_task("validate-contract", "--contract", str(path))

            contract["iteration_policy"]["mutating_iteration"] = False
            for work_unit in contract["work_units"]:
                work_unit["mutates_state"] = False
            path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
            declared_read_only = run_loop_task("validate-contract", "--contract", str(path))

        undeclared_payload = json.loads(undeclared.stdout)
        declared_payload = json.loads(declared_read_only.stdout)
        self.assertEqual(undeclared.returncode, 1)
        self.assertEqual(undeclared_payload["error_code"], "invalid_contract")
        self.assertTrue(any("explicit read-only" in error for error in undeclared_payload["errors"]))
        self.assertEqual(declared_read_only.returncode, 0)
        self.assertEqual(declared_payload["status"], "PASS")

    def test_risk_gated_checkpoint_declares_all_pause_reasons(self) -> None:
        contract = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
        contract["human_checkpoint"] = {
            "mode": "risk-gated",
            "owner": "user",
            "required_before_completion": True,
        }
        with tempfile.TemporaryDirectory(prefix="loop-risk-gated.") as tmp_dir:
            path = Path(tmp_dir) / "contract.json"
            path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
            missing_pause = run_loop_task("validate-contract", "--contract", str(path))
            contract["human_checkpoint"]["pause_on"] = [
                "writes",
                "budget-extension",
                "risk-escalation",
                "stop-decision",
            ]
            path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
            complete_pause = run_loop_task("validate-contract", "--contract", str(path))
        missing_payload = json.loads(missing_pause.stdout)
        complete_payload = json.loads(complete_pause.stdout)
        self.assertEqual(missing_pause.returncode, 1)
        self.assertEqual(missing_payload["error_code"], "invalid_contract")
        self.assertEqual(complete_pause.returncode, 0)
        self.assertEqual(complete_payload["status"], "PASS")

    def test_checkpoint_authority_fields_are_strict(self) -> None:
        base = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
        invalid_fields = (
            ("mode", "automatic"),
            ("owner", "worker"),
            ("required_before_completion", False),
        )
        for field, value in invalid_fields:
            with self.subTest(field=field, value=value):
                contract = copy.deepcopy(base)
                contract["human_checkpoint"][field] = value
                with tempfile.TemporaryDirectory(prefix="loop-checkpoint-authority.") as tmp_dir:
                    path = Path(tmp_dir) / "contract.json"
                    path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
                    completed = run_loop_task("validate-contract", "--contract", str(path))
                payload = json.loads(completed.stdout)
                self.assertEqual(completed.returncode, 1)
                self.assertEqual(payload["error_code"], "invalid_contract")
                self.assertTrue(any(field in error for error in payload["errors"]))

        for missing_field in ("mode", "owner", "required_before_completion"):
            with self.subTest(missing_field=missing_field):
                contract = copy.deepcopy(base)
                contract["human_checkpoint"].pop(missing_field)
                with tempfile.TemporaryDirectory(prefix="loop-checkpoint-missing-field.") as tmp_dir:
                    path = Path(tmp_dir) / "contract.json"
                    path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
                    completed = run_loop_task("validate-contract", "--contract", str(path))
                payload = json.loads(completed.stdout)
                self.assertEqual(completed.returncode, 1)
                self.assertEqual(payload["error_code"], "missing_checkpoint_policy")
                self.assertTrue(any(missing_field in error for error in payload["errors"]))

    def test_existing_worker_self_grade_guard_remains_active(self) -> None:
        module = load_module(LOOP_TASK_PATH, "loop_task_self_grade_guard")
        contract = json.loads(VALID_CONTRACT.read_text(encoding="utf-8"))
        result = {
            "completion_decision": "done",
            "evidence_links": ["codex_artifact/sample/result.json"],
            "result_producer_role": "generator",
            "role": "independent-evaluator",
            "runtime_agent_id": "agent-001",
            "self_graded_done": True,
            "status": "done",
            "verified_completion": True,
            "work_unit_id": "wu-implementation-001",
        }
        errors = module.validate_worker_result_obj(contract, {}, result)
        self.assertTrue(any("self-grade" in error for error in errors))
        self.assertTrue(any("Verification Gate" in error for error in errors))
        self.assertEqual(module.worker_result_error_code(errors), "verification_required")


if __name__ == "__main__":
    unittest.main()
