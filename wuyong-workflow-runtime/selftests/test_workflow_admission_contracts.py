#!/usr/bin/env python3
"""Regression tests for wizard workflow admission and intent schema."""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
BRIDGE_PATH = ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_wizard_bridge.py"
SCHEMA_PATH = ROOT / "wuyong-workflow-runtime" / "templates" / "wizard-workflow-intent.schema.json"
SCHEMA_SOURCE_PATH = SCHEMA_PATH.with_suffix(SCHEMA_PATH.suffix + ".source")
CHECKPOINT_SCHEMA_PATH = (
    ROOT / "wuyong-workflow-runtime" / "templates" / "checkpoint-admission.schema.json"
)
CHECKPOINT_SCHEMA_SOURCE_PATH = CHECKPOINT_SCHEMA_PATH.with_suffix(
    CHECKPOINT_SCHEMA_PATH.suffix + ".source"
)
WORKFLOW_BINDING_SCHEMA_PATH = (
    ROOT
    / "wuyong-workflow-runtime"
    / "templates"
    / "workflow-checkpoint-binding.schema.json"
)
WORKFLOW_BINDING_SCHEMA_SOURCE_PATH = WORKFLOW_BINDING_SCHEMA_PATH.with_suffix(
    WORKFLOW_BINDING_SCHEMA_PATH.suffix + ".source"
)


def load_bridge():
    spec = importlib.util.spec_from_file_location("workflow_wizard_bridge", BRIDGE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {BRIDGE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BRIDGE = load_bridge()


def policy_allow() -> dict[str, str]:
    return {"decision": "allow"}


def oracle_pass() -> dict[str, str]:
    return {"status": "pass"}


def readonly_slice() -> dict[str, object]:
    return {
        "slice_id": "slice-readonly",
        "primary_goal": "inspect one scope",
        "primary_output": "report",
        "allowed_reads": ["src/a.py"],
        "allowed_writes": [],
        "allowed_files": [],
        "no_touch": [".git"],
        "max_change_budget": "readonly",
        "verification_command": "py -3 -m compileall src",
        "done_when": "the bounded inspection report is complete",
        "stop_when": "the path boundary is exceeded",
        "evidence_required": ["inspection findings"],
    }


def write_slice() -> dict[str, object]:
    return {
        "slice_id": "slice-write",
        "primary_goal": "change one bounded behavior",
        "primary_output": "patch",
        "allowed_reads": ["src/a.py", "test/a_test.py"],
        "allowed_writes": ["src/a.py", "test/a_test.py"],
        "allowed_files": ["src/a.py", "test/a_test.py"],
        "no_touch": [".git", "codex_artifact"],
        "max_change_budget": "two files",
        "verification_command": "py -3 test/a_test.py",
        "done_when": "the regression test passes",
        "stop_when": "scope or verification fails",
        "evidence_required": ["RED output", "GREEN output"],
    }


def managed_intent() -> dict[str, object]:
    return {
        "task_kind": "code-analysis",
        "readonly": True,
        "independent_work_unit_count": 2,
        "policy_decision": policy_allow(),
        "canonical_habit_resolution": {
            "canonical_habit_skill": "wuyong-habit",
            "habit_profile": "lite",
        },
    }


def managed_route() -> dict[str, object]:
    return {
        "status": "ok",
        "primary_route_id": "large-playdown",
        "execution_mode": "managed-workflow",
        "workflow_control_required": True,
        "workflow_control_gate_status": "pending-admission",
        "task_persistence_required": True,
        "runtime_artifacts": "project-local-on-admission",
    }


def run_checkpoint_admit(
    root: Path,
    *,
    slice_path: Path,
    intent_path: Path,
    route_path: Path,
    timeout: float = 5,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(BRIDGE_PATH),
            "--format",
            "json",
            "admit-route",
            "--slice-contract",
            str(slice_path),
            "--intent",
            str(intent_path),
            "--route-packet",
            str(route_path),
            "--implementation-root",
            str(root),
            "--project-slug",
            "mouse-skill",
            "--task-id",
            "task-secure-input",
        ],
        cwd=ROOT,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )


class WorkflowAdmissionContractTests(unittest.TestCase):
    def test_readonly_code_analysis_requires_allowed_reads(self) -> None:
        slice_contract = readonly_slice()
        slice_contract.pop("allowed_reads")

        decision = BRIDGE.workflow_control_decision(
            slice_contract,
            {"task_kind": "code-analysis", "readonly": True, "policy_decision": policy_allow()},
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("allowed_reads", decision["missing_boundaries"])
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_small_task_requires_complete_write_boundary(self) -> None:
        slice_contract = write_slice()
        for field in ("allowed_writes", "max_change_budget", "done_when", "stop_when", "evidence_required"):
            slice_contract.pop(field)

        decision = BRIDGE.workflow_control_decision(
            slice_contract,
            {
                "task_kind": "small-task",
                "policy_decision": policy_allow(),
                "test_oracle_contract": oracle_pass(),
            },
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertTrue(
            {"allowed_writes", "max_change_budget", "done_when", "stop_when", "evidence_required"}
            <= set(decision["missing_boundaries"])
        )
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_policy_decision_is_required_for_executable_routes(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            readonly_slice(),
            {"task_kind": "code-analysis", "readonly": True},
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("policy_decision", decision["missing_boundaries"])
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_test_oracle_is_required_for_behavior_writes(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            write_slice(),
            {"task_kind": "small-task", "policy_decision": policy_allow()},
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("test_oracle_contract", decision["missing_boundaries"])
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_non_allow_policy_decisions_block_execution(self) -> None:
        for policy_status in ("block", "needs_user_decision", "needs-confirmation"):
            with self.subTest(policy_status=policy_status):
                decision = BRIDGE.workflow_control_decision(
                    readonly_slice(),
                    {
                        "task_kind": "code-analysis",
                        "readonly": True,
                        "policy_decision": {"decision": policy_status},
                    },
                )

                self.assertIsNotNone(decision)
                self.assertEqual(decision["status"], "blocked")
                self.assertIn("policy_decision", decision["missing_boundaries"])
                self.assertFalse(decision["workflow_control_execution_ready"])

    def test_incomplete_test_oracle_blocks_behavior_write(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            write_slice(),
            {
                "task_kind": "small-task",
                "policy_decision": policy_allow(),
                "test_oracle_contract": {"status": "incomplete"},
            },
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "blocked")
        self.assertIn("test_oracle_contract", decision["missing_boundaries"])
        self.assertFalse(decision["workflow_control_execution_ready"])

    def test_complete_behavior_write_contract_is_execution_ready(self) -> None:
        decision = BRIDGE.workflow_control_decision(
            write_slice(),
            {
                "task_kind": "small-task",
                "policy_decision": policy_allow(),
                "test_oracle_contract": oracle_pass(),
            },
        )

        self.assertIsNotNone(decision)
        self.assertEqual(decision["status"], "control-only")
        self.assertEqual(decision["boundary_status"], "satisfied")
        self.assertTrue(decision["workflow_control_execution_ready"])

    def test_blank_startup_and_menu_are_non_executable(self) -> None:
        for task_kind in ("blank-startup", "menu"):
            with self.subTest(task_kind=task_kind):
                self.assertIsNone(BRIDGE.workflow_control_decision({}, {"task_kind": task_kind}))

    def test_intent_schema_covers_current_routes_without_requiring_menu_branch(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        task_kinds = set(schema["properties"]["task_kind"]["enum"])

        self.assertTrue(
            {
                "publish",
                "task-context-resume",
                "workflow-state-resume",
                "bounded-loop",
                "artifact-repair",
                "multi-wave",
                "finding-verification",
            }
            <= task_kinds
        )
        self.assertNotIn("selected_menu_branch", schema["required"])
        self.assertIn("policy_decision", schema["properties"])
        self.assertIn("test_oracle_contract", schema["properties"])
        self.assertEqual(SCHEMA_PATH.read_bytes(), SCHEMA_SOURCE_PATH.read_bytes())

    def test_checkpoint_admission_is_canonical_and_key_order_independent(self) -> None:
        slice_contract = readonly_slice()
        intent = managed_intent()
        decision = BRIDGE.workflow_control_decision(slice_contract, intent)
        self.assertIsNotNone(decision)
        self.assertEqual(decision["workflow_admission_version"], "v2")

        with tempfile.TemporaryDirectory() as temp_root:
            first = BRIDGE.build_checkpoint_admission(
                route_packet=managed_route(),
                implementation_root=temp_root,
                project_slug="mouse-skill",
                task_id="task-31",
                slice_contract=slice_contract,
                intent=intent,
                workflow_control_decision=decision,
            )
            second = BRIDGE.build_checkpoint_admission(
                route_packet=dict(reversed(list(managed_route().items()))),
                implementation_root=temp_root,
                project_slug="mouse-skill",
                task_id="task-31",
                slice_contract=dict(reversed(list(slice_contract.items()))),
                intent=dict(reversed(list(intent.items()))),
                workflow_control_decision=dict(reversed(list(decision.items()))),
            )

        expected_fields = {
            "schema_version",
            "project_slug",
            "implementation_root_sha256",
            "task_id",
            "route_id",
            "route_sha256",
            "slice_id",
            "slice_contract_sha256",
            "intent_sha256",
            "decision_sha256",
            "binding_sha256",
        }
        self.assertEqual(set(first), expected_fields)
        self.assertEqual(first, second)
        self.assertEqual(first["schema_version"], "wuyong-checkpoint-admission/v1")
        self.assertEqual(first["route_id"], managed_route()["primary_route_id"])
        self.assertEqual(first["slice_id"], slice_contract["slice_id"])
        binding_material = dict(first)
        binding_material.pop("binding_sha256")
        self.assertEqual(
            first["binding_sha256"],
            BRIDGE.checkpoint_digest(
                "wuyong-checkpoint-admission/v1:binding",
                binding_material,
            ),
        )

    def test_checkpoint_admission_binds_each_canonical_input_against_tampering(self) -> None:
        slice_contract = readonly_slice()
        intent = managed_intent()
        decision = BRIDGE.workflow_control_decision(slice_contract, intent)
        self.assertIsNotNone(decision)

        with tempfile.TemporaryDirectory() as temp_root:
            inputs = {
                "route_packet": managed_route(),
                "implementation_root": temp_root,
                "project_slug": "mouse-skill",
                "task_id": "task-31",
                "slice_contract": slice_contract,
                "intent": intent,
                "workflow_control_decision": decision,
            }
            original = BRIDGE.build_checkpoint_admission(**inputs)

            route_tamper = dict(managed_route())
            route_tamper["route_slice_template"] = "tampered"
            route_changed = BRIDGE.build_checkpoint_admission(
                **{**inputs, "route_packet": route_tamper}
            )
            slice_tamper = dict(slice_contract)
            slice_tamper["primary_goal"] = "tampered"
            slice_changed = BRIDGE.build_checkpoint_admission(
                **{**inputs, "slice_contract": slice_tamper}
            )
            intent_tamper = dict(intent)
            intent_tamper["repository_wide"] = True
            intent_changed = BRIDGE.build_checkpoint_admission(
                **{**inputs, "intent": intent_tamper}
            )
            decision_tamper = dict(decision)
            decision_tamper["reason"] = "tampered"
            decision_changed = BRIDGE.build_checkpoint_admission(
                **{**inputs, "workflow_control_decision": decision_tamper}
            )

        self.assertNotEqual(original["route_sha256"], route_changed["route_sha256"])
        self.assertNotEqual(
            original["slice_contract_sha256"],
            slice_changed["slice_contract_sha256"],
        )
        self.assertNotEqual(original["intent_sha256"], intent_changed["intent_sha256"])
        self.assertNotEqual(
            original["decision_sha256"],
            decision_changed["decision_sha256"],
        )
        for changed in (route_changed, slice_changed, intent_changed, decision_changed):
            self.assertNotEqual(original["binding_sha256"], changed["binding_sha256"])

    def test_checkpoint_context_is_all_or_none_and_legacy_shape_is_unchanged(self) -> None:
        self.assertFalse(BRIDGE.checkpoint_context_requested(None, None, None, None))
        self.assertTrue(
            BRIDGE.checkpoint_context_requested(
                "route.json",
                "/implementation/root",
                "mouse-skill",
                "task-31",
            )
        )
        with self.assertRaisesRegex(ValueError, "all-or-none"):
            BRIDGE.checkpoint_context_requested(
                "route.json",
                None,
                "mouse-skill",
                "task-31",
        )

        with tempfile.TemporaryDirectory() as temp_root:
            root = Path(temp_root).resolve()
            slice_path = root / "slice.json"
            intent_path = root / "intent.json"
            route_path = root / "route.json"
            slice_path.write_text(json.dumps(readonly_slice()), encoding="utf-8")
            intent_path.write_text(
                json.dumps(
                    {
                        "task_kind": "code-analysis",
                        "readonly": True,
                        "policy_decision": policy_allow(),
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PATH),
                    "--format",
                    "json",
                    "admit-route",
                    "--slice-contract",
                    str(slice_path),
                    "--intent",
                    str(intent_path),
                ],
                cwd=ROOT,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(
                set(payload),
                {
                    "status",
                    "workflow_control_decision",
                    "executes_workflow",
                    "spawns_agents",
                    "writes_artifacts",
                },
            )
            self.assertNotIn("checkpoint_admission", payload)

            intent_path.write_text(json.dumps(managed_intent()), encoding="utf-8")
            route_path.write_text(json.dumps(managed_route()), encoding="utf-8")
            bound_proc = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PATH),
                    "--format",
                    "json",
                    "admit-route",
                    "--slice-contract",
                    str(slice_path),
                    "--intent",
                    str(intent_path),
                    "--route-packet",
                    str(route_path),
                    "--implementation-root",
                    str(root),
                    "--project-slug",
                    "mouse-skill",
                    "--task-id",
                    "task-31",
                ],
                cwd=ROOT,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            partial_proc = subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PATH),
                    "--format",
                    "json",
                    "admit-route",
                    "--slice-contract",
                    str(slice_path),
                    "--intent",
                    str(intent_path),
                    "--route-packet",
                    str(route_path),
                ],
                cwd=ROOT,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        self.assertEqual(bound_proc.returncode, 0, bound_proc.stderr)
        bound_payload = json.loads(bound_proc.stdout)
        self.assertEqual(
            bound_payload["workflow_control_decision"]["workflow_admission_version"],
            "v2",
        )
        self.assertEqual(
            bound_payload["checkpoint_admission"]["schema_version"],
            "wuyong-checkpoint-admission/v1",
        )
        self.assertEqual(partial_proc.returncode, 1, partial_proc.stderr)
        self.assertIn("all-or-none", json.loads(partial_proc.stdout)["message"])

    def test_checkpoint_admission_rejects_unsafe_or_mismatched_inputs(self) -> None:
        slice_contract = readonly_slice()
        intent = managed_intent()
        decision = BRIDGE.workflow_control_decision(slice_contract, intent)
        self.assertIsNotNone(decision)

        with tempfile.TemporaryDirectory() as temp_root:
            inputs = {
                "route_packet": managed_route(),
                "implementation_root": temp_root,
                "project_slug": "mouse-skill",
                "task_id": "task-31",
                "slice_contract": slice_contract,
                "intent": intent,
                "workflow_control_decision": decision,
            }
            for field in ("route_packet", "slice_contract", "intent", "workflow_control_decision"):
                with self.subTest(non_object=field), self.assertRaisesRegex(
                    ValueError, "JSON object"
                ):
                    BRIDGE.build_checkpoint_admission(**{**inputs, field: []})

            nan_route = dict(managed_route())
            nan_route["unsafe_number"] = float("nan")
            with self.assertRaisesRegex(ValueError, "finite JSON"):
                BRIDGE.build_checkpoint_admission(
                    **{**inputs, "route_packet": nan_route}
                )
            with self.assertRaisesRegex(ValueError, "project_slug"):
                BRIDGE.build_checkpoint_admission(
                    **{**inputs, "project_slug": "../escape"}
                )
            with self.assertRaisesRegex(ValueError, "task_id"):
                BRIDGE.build_checkpoint_admission(
                    **{**inputs, "task_id": "con"}
                )
            with self.assertRaisesRegex(ValueError, "absolute path"):
                BRIDGE.build_checkpoint_admission(
                    **{**inputs, "implementation_root": "relative/root"}
                )

            mismatched_route = dict(managed_route())
            mismatched_route["execution_mode"] = "direct-execution"
            with self.assertRaisesRegex(ValueError, "route packet"):
                BRIDGE.build_checkpoint_admission(
                    **{**inputs, "route_packet": mismatched_route}
                )
            mismatched_decision = dict(decision)
            mismatched_decision["status"] = "control-only"
            with self.assertRaisesRegex(ValueError, "workflow control decision"):
                BRIDGE.build_checkpoint_admission(
                    **{
                        **inputs,
                        "workflow_control_decision": mismatched_decision,
                    }
                )

    def test_checkpoint_admit_secure_regular_files_and_strict_json(self) -> None:
        try:
            BRIDGE._require_secure_checkpoint_read_platform()
        except ValueError as exc:
            self.skipTest(str(exc))

        with tempfile.TemporaryDirectory() as temp_root:
            root = Path(temp_root).resolve()
            slice_path = root / "slice.json"
            intent_path = root / "intent.json"
            route_path = root / "route.json"
            slice_path.write_text(json.dumps(readonly_slice()), encoding="utf-8")
            intent_path.write_text(json.dumps(managed_intent()), encoding="utf-8")
            route_path.write_text(json.dumps(managed_route()), encoding="utf-8")

            accepted = run_checkpoint_admit(
                root,
                slice_path=slice_path,
                intent_path=intent_path,
                route_path=route_path,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stdout)
            self.assertIn(
                "checkpoint_admission",
                json.loads(accepted.stdout),
            )

            with mock.patch.object(BRIDGE.os, "getcwd", return_value=str(root)):
                relative = BRIDGE.load_checkpoint_json_object(
                    "route.json",
                    "route packet",
                )
            self.assertEqual(relative, managed_route())
            with self.assertRaisesRegex(ValueError, "canonical absolute path"):
                BRIDGE.load_checkpoint_json_object(
                    str(root / "unused" / ".." / "route.json"),
                    "route packet",
                )
            with self.assertRaisesRegex(ValueError, "one leading separator"):
                BRIDGE.load_checkpoint_json_object(
                    "/" + str(route_path),
                    "route packet",
                )

            invalid_cases = {
                "invalid-utf8": b"\xff",
                "duplicate-key": b'{"status":"ok","status":"ok"}',
                "non-finite": json.dumps(
                    {**managed_route(), "unsafe_number": float("nan")}
                ).encode("utf-8"),
                "non-object": b"[]",
                "oversized": b" " * (
                    BRIDGE.MAX_CHECKPOINT_CONTROL_FILE_BYTES + 1
                ),
            }
            for label, content in invalid_cases.items():
                with self.subTest(label=label):
                    invalid_path = root / f"{label}.json"
                    invalid_path.write_bytes(content)
                    rejected = run_checkpoint_admit(
                        root,
                        slice_path=slice_path,
                        intent_path=intent_path,
                        route_path=invalid_path,
                    )
                    self.assertEqual(rejected.returncode, 1, rejected.stdout)
                    self.assertEqual(
                        json.loads(rejected.stdout)["status"],
                        "FAIL",
                    )

    def test_checkpoint_admit_rejects_symlink_and_special_files(self) -> None:
        try:
            BRIDGE._require_secure_checkpoint_read_platform()
        except ValueError as exc:
            self.skipTest(str(exc))

        with tempfile.TemporaryDirectory(dir="/tmp") as temp_root:
            root = Path(temp_root).resolve()
            slice_path = root / "slice.json"
            intent_path = root / "intent.json"
            route_path = root / "route.json"
            slice_path.write_text(json.dumps(readonly_slice()), encoding="utf-8")
            intent_path.write_text(json.dumps(managed_intent()), encoding="utf-8")
            route_path.write_text(json.dumps(managed_route()), encoding="utf-8")
            regular_paths = {
                "slice": slice_path,
                "intent": intent_path,
                "route": route_path,
            }

            def command_with(
                role: str,
                replacement: Path,
            ) -> subprocess.CompletedProcess[str]:
                paths = dict(regular_paths)
                paths[role] = replacement
                return run_checkpoint_admit(
                    root,
                    slice_path=paths["slice"],
                    intent_path=paths["intent"],
                    route_path=paths["route"],
                )

            for role, target in regular_paths.items():
                with self.subTest(role=role, kind="final-symlink"):
                    symlink = root / f"{role}-symlink.json"
                    try:
                        symlink.symlink_to(target)
                    except (NotImplementedError, OSError) as exc:
                        self.skipTest(f"symlink creation unsupported: {exc}")
                    rejected = command_with(role, symlink)
                    self.assertEqual(rejected.returncode, 1, rejected.stdout)

            real_parent = root / "real-parent"
            real_parent.mkdir()
            parent_route = real_parent / "route.json"
            parent_route.write_text(json.dumps(managed_route()), encoding="utf-8")
            symlink_parent = root / "symlink-parent"
            try:
                symlink_parent.symlink_to(real_parent, target_is_directory=True)
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink creation unsupported: {exc}")
            parent_rejected = command_with(
                "route",
                symlink_parent / "route.json",
            )
            self.assertEqual(parent_rejected.returncode, 1, parent_rejected.stdout)

            if hasattr(os, "mkfifo"):
                fifo = root / "route.fifo"
                os.mkfifo(fifo)
                fifo_rejected = command_with("route", fifo)
                self.assertEqual(fifo_rejected.returncode, 1, fifo_rejected.stdout)

            if hasattr(socket, "AF_UNIX"):
                socket_path = root / "route.sock"
                route_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    route_socket.bind(str(socket_path))
                    socket_rejected = command_with("route", socket_path)
                    self.assertEqual(
                        socket_rejected.returncode,
                        1,
                        socket_rejected.stdout,
                    )
                finally:
                    route_socket.close()

            null_device = Path("/dev/null")
            if null_device.exists():
                device_rejected = command_with("route", null_device)
                self.assertEqual(
                    device_rejected.returncode,
                    1,
                    device_rejected.stdout,
                )

    def test_checkpoint_secure_read_rejects_file_and_ancestor_toctou(self) -> None:
        try:
            BRIDGE._require_secure_checkpoint_read_platform()
        except ValueError as exc:
            self.skipTest(str(exc))

        with tempfile.TemporaryDirectory() as temp_root:
            root = Path(temp_root).resolve()
            control_path = root / "route.json"
            original = (
                json.dumps(managed_route()).encode("utf-8")
                + (b" " * (128 * 1024))
            )

            def expect_file_rejected(label: str, mutation: Any) -> None:
                control_path.write_bytes(original)
                real_read = os.read
                mutation_performed = False

                def read_then_mutate(descriptor: int, size: int) -> bytes:
                    nonlocal mutation_performed
                    chunk = real_read(descriptor, size)
                    if chunk and not mutation_performed:
                        mutation_performed = True
                        mutation()
                    return chunk

                with mock.patch.object(BRIDGE.os, "read", new=read_then_mutate):
                    with self.assertRaisesRegex(
                        ValueError,
                        "changed or was replaced during secure read",
                        msg=label,
                    ):
                        BRIDGE._read_secure_checkpoint_control_file(
                            control_path,
                            "route packet",
                        )
                self.assertTrue(mutation_performed, label)

            def append_during_read() -> None:
                with control_path.open("ab") as stream:
                    stream.write(b" ")

            replacement_path = root / "replacement.json"

            def replace_during_read() -> None:
                replacement_path.write_bytes(original + b" ")
                os.replace(replacement_path, control_path)

            expect_file_rejected("append during read", append_during_read)
            expect_file_rejected("replacement during read", replace_during_read)

            live_parent = root / "live-parent"
            moved_parent = root / "moved-parent"
            live_parent.mkdir()
            ancestor_path = live_parent / "route.json"
            ancestor_path.write_bytes(original)
            real_read = os.read
            ancestor_swapped = False

            def read_then_swap_ancestor(
                descriptor: int,
                size: int,
            ) -> bytes:
                nonlocal ancestor_swapped
                chunk = real_read(descriptor, size)
                if chunk and not ancestor_swapped:
                    ancestor_swapped = True
                    os.rename(live_parent, moved_parent)
                    live_parent.mkdir()
                    (live_parent / "route.json").write_bytes(original)
                return chunk

            with mock.patch.object(
                BRIDGE.os,
                "read",
                new=read_then_swap_ancestor,
            ):
                with self.assertRaisesRegex(
                    ValueError,
                    "parent changed or was replaced during secure read",
                ):
                    BRIDGE._read_secure_checkpoint_control_file(
                        ancestor_path,
                        "route packet",
                    )
            self.assertTrue(ancestor_swapped)

    def test_checkpoint_schemas_are_exact_and_sources_are_identical(self) -> None:
        checkpoint = json.loads(CHECKPOINT_SCHEMA_PATH.read_text(encoding="utf-8"))
        binding = json.loads(WORKFLOW_BINDING_SCHEMA_PATH.read_text(encoding="utf-8"))
        checkpoint_fields = {
            "schema_version",
            "project_slug",
            "implementation_root_sha256",
            "task_id",
            "route_id",
            "route_sha256",
            "slice_id",
            "slice_contract_sha256",
            "intent_sha256",
            "decision_sha256",
            "binding_sha256",
        }
        binding_fields = {
            "binding_schema_version",
            "workflow_id",
            "run_id",
            "slice_id",
            "workflow_control_status",
            "checkpoint_admission_sha256",
        }

        self.assertFalse(checkpoint["additionalProperties"])
        self.assertEqual(set(checkpoint["properties"]), checkpoint_fields)
        self.assertEqual(set(checkpoint["required"]), checkpoint_fields)
        self.assertEqual(
            checkpoint["properties"]["schema_version"]["const"],
            "wuyong-checkpoint-admission/v1",
        )
        self.assertFalse(binding["additionalProperties"])
        self.assertEqual(set(binding["properties"]), binding_fields)
        self.assertEqual(set(binding["required"]), binding_fields)
        self.assertEqual(
            binding["properties"]["binding_schema_version"]["const"],
            "wuyong-workflow-checkpoint-binding/v1",
        )
        self.assertEqual(
            CHECKPOINT_SCHEMA_PATH.read_bytes(),
            CHECKPOINT_SCHEMA_SOURCE_PATH.read_bytes(),
        )
        self.assertEqual(
            WORKFLOW_BINDING_SCHEMA_PATH.read_bytes(),
            WORKFLOW_BINDING_SCHEMA_SOURCE_PATH.read_bytes(),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
