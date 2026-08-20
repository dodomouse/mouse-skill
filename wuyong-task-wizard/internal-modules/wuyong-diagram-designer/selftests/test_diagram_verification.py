#!/usr/bin/env python3
"""Verify that Diagram Engine evidence never becomes task completion evidence."""

from __future__ import annotations

from copy import deepcopy
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from typing import Any

from jsonschema.validators import Draft202012Validator


MODULE_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = MODULE_ROOT.parents[2]
SCRIPTS_DIR = MODULE_ROOT / "scripts"
if str(SCRIPTS_DIR) not in os.sys.path:
    os.sys.path.insert(0, str(SCRIPTS_DIR))

from diagram_capability import ArchifyConfig, execute_diagram_request, main as facade_main  # noqa: E402


FAKE_CLI = Path(__file__).resolve().parent / "fixtures" / "fake_archify.py"
RESULT_SCHEMA = MODULE_ROOT / "templates" / "diagram-result.schema.json"
GATE_RUNTIME_ROOT = (
    REPOSITORY_ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
)


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load test dependency: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if str(GATE_RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(GATE_RUNTIME_ROOT))

VERIFICATION_GATE = _load_module(
    "wuyong_verification_gate_diagram_test",
    GATE_RUNTIME_ROOT / "verification_gate_core.py",
)


def _file_identity(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


class DiagramVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(RESULT_SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        cls.validator = Draft202012Validator(schema)

    def setUp(self) -> None:
        parent = os.environ.get("TEMP") or os.environ.get("TMP")
        self._temporary = tempfile.TemporaryDirectory(prefix="diagram verification tests ", dir=parent)
        self.root = Path(self._temporary.name)
        self.input_dir = self.root / "inputs"
        self.result_dir = self.root / "results"
        self.artifact_dir = self.root / "artifacts"
        self.input_dir.mkdir()
        self.result_dir.mkdir()
        self.artifact_dir.mkdir()
        self.source = self.input_dir / "source.json"
        self.source.write_text(
            '{"schema_version":1,"diagram_type":"architecture","components":[],"connections":[]}\n',
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def config(self, environment: dict[str, str] | None = None) -> ArchifyConfig:
        return ArchifyConfig(
            executable=str(FAKE_CLI),
            version="2.15.0",
            temp_root=str(self.root / "engine-temp"),
            cwd=str(self.root),
            timeout_seconds=3.0,
            probe_timeout_seconds=3.0,
            environment=environment,
        )

    def request(self, *, visual: str = "skip", artifact: Path | None = None) -> dict[str, object]:
        artifact = artifact or self.artifact_dir / "diagram.html"
        return {
            "schema_version": "wuyong-diagram-request/v1",
            "request_id": "verification-layering",
            "operation": "deliver",
            "diagram_type": "architecture",
            "source": {"format": "archify_typed_ir", "path": str(self.source)},
            "baseline": None,
            "patch": None,
            "output": {"artifact_path": str(artifact), "quality": "showcase", "visual_check": visual},
            "repository": None,
            "backend_policy": {
                "mode": "archify_required",
                "legacy_fallback": "deny",
                "semantic_loss": "reject",
            },
        }

    def assert_result(self, result: dict[str, object]) -> None:
        errors = sorted(self.validator.iter_errors(result), key=lambda item: list(item.path))
        self.assertEqual([], [f"{list(item.path)}: {item.message}" for item in errors])
        verification = result["task_verification"]
        self.assertEqual(verification["authority"], "wuyong-verification-gate")
        self.assertEqual(verification["status"], "not_evaluated")
        self.assertEqual(verification["acceptance_ids"], [])
        self.assertEqual(verification["evidence_ids"], [])
        self.assertEqual(verification["reason"], "diagram engine evidence does not establish task truth")

    def gate_payload(self, task_truth_status: str) -> tuple[dict[str, Any], Any]:
        evidence_path = self.root / f"diagram-command-{task_truth_status}.log"
        evidence_path.write_bytes(b"Archify diagram validation: PASS\n")
        _, evidence_sha256 = _file_identity(evidence_path)
        command_id = "archify-diagram-check"
        evidence_id = "diagram-engine-command-output"
        argv = ["archify", "validate", "architecture", "source.json", "--json"]
        criteria = [
            {
                "id": "diagram-artifact-valid",
                "criterion": "Archify validation proves the diagram artifact is valid",
                "status": "pass",
                "command_ids": [command_id],
                "evidence_ids": [evidence_id],
                "subject_ids": [],
            },
            {
                "id": "task-truth",
                "criterion": "The diagram matches task scope and the real system",
                "status": task_truth_status,
                "command_ids": [],
                "evidence_ids": [],
                "subject_ids": [],
            },
        ]
        command_spec = VERIFICATION_GATE.trusted_runner.command_spec_material(
            command_id=command_id,
            command=argv,
            cwd=self.root,
            evidence_id=evidence_id,
            oracle={"type": "exit_code"},
            timeout_seconds=30.0,
        )
        payload: dict[str, Any] = {
            "primary_goal": "verify a diagram without conflating artifact validity and task truth",
            "acceptance_criteria": criteria,
            "verification_subjects": [],
            "verification_command_specs": [command_spec],
            "repository_root": str(self.root),
            "command_results": [],
            "evidence": [],
            "actual_changed_files": [],
            "claimed_changed_files": [],
            "expected_write_paths": [],
            "expected_write_roots": [],
            "no_touch": [],
            "change_scope_map": [],
            "acceptance_mapping_source": "post_execution_generated",
        }
        context_sha256 = VERIFICATION_GATE.verification_context_receipt(payload)[
            "verification_context_sha256"
        ]
        command_spec_sha256 = VERIFICATION_GATE.trusted_runner.canonical_json_sha256(
            command_spec
        )
        payload["command_results"] = [
            {
                "id": command_id,
                "command": argv,
                "returncode": 0,
                "output_captured": True,
                "output_truncated": False,
                "output_encoding": "utf-8",
                "oracle_status": "pass",
                "oracle_type": "exit_code",
                "verification_context_sha256": context_sha256,
                "command_spec_sha256": command_spec_sha256,
            }
        ]
        payload["evidence"] = [
            {
                "id": evidence_id,
                "source_type": "command_output",
                "command_id": command_id,
                "reference": str(evidence_path),
                "sha256": evidence_sha256,
                "verification_context_sha256": context_sha256,
                "command_spec_sha256": command_spec_sha256,
            }
        ]

        def resolver(reference: str) -> str:
            return _file_identity(Path(reference))[1]

        return payload, resolver

    def evaluate_gate(self, task_truth_status: str) -> tuple[dict[str, Any], Any]:
        payload, resolver = self.gate_payload(task_truth_status)
        return (
            VERIFICATION_GATE.evaluate_verification_gate(
                payload,
                evidence_sha256_resolver=resolver,
            ),
            resolver,
        )

    def test_engine_pass_does_not_upgrade_task_pass(self) -> None:
        result = execute_diagram_request(self.request(), config=self.config())
        self.assertEqual(result["adapter_status"], "SUCCESS")
        self.assertEqual(result["engine_evidence"]["status"], "pass")
        self.assert_result(result)
        self.assertNotIn("completion_decision", result)
        self.assertNotIn("completion_decision", result["task_verification"])

    def test_direct_execution_creates_no_managed_provenance_or_ledger(self) -> None:
        managed_paths = [
            self.root / "codex_context",
            self.root / "codex_artifact",
            self.root / "runtime-ledger.json",
        ]
        self.assertTrue(all(not path.exists() for path in managed_paths))

        result = execute_diagram_request(self.request(), config=self.config())

        self.assertEqual(result["adapter_status"], "SUCCESS")
        self.assertTrue(all(not path.exists() for path in managed_paths))

    def test_gate_does_not_promote_diagram_pass_when_task_truth_is_unverified(self) -> None:
        gate_result, _ = self.evaluate_gate("unverified")
        rows = {row["id"]: row for row in gate_result["acceptance_matrix"]}

        self.assertEqual(rows["diagram-artifact-valid"]["status"], "pass")
        self.assertEqual(rows["task-truth"]["status"], "unverified")
        self.assertEqual(gate_result["completion_decision"], "unverified")
        self.assertNotEqual(gate_result["completion_decision"], "pass")

    def test_gate_does_not_promote_diagram_pass_when_task_truth_fails(self) -> None:
        gate_result, _ = self.evaluate_gate("partial")
        rows = {row["id"]: row for row in gate_result["acceptance_matrix"]}

        self.assertEqual(rows["diagram-artifact-valid"]["status"], "pass")
        self.assertEqual(rows["task-truth"]["status"], "partial")
        self.assertEqual(gate_result["completion_decision"], "partial")
        self.assertNotEqual(gate_result["completion_decision"], "pass")

    def test_gate_never_maps_all_commands_to_an_unbound_task_criterion(self) -> None:
        gate_result, _ = self.evaluate_gate("pass")
        rows = {row["id"]: row for row in gate_result["acceptance_matrix"]}

        self.assertEqual(rows["diagram-artifact-valid"]["status"], "pass")
        self.assertEqual(rows["task-truth"]["status"], "unverified")
        self.assertEqual(rows["task-truth"]["command_ids"], [])
        self.assertEqual(rows["task-truth"]["evidence_ids"], [])
        self.assertEqual(gate_result["completion_decision"], "unverified")
        self.assertTrue(
            any(
                "task-truth: pass criterion has no command_ids" in reason
                for reason in gate_result["cannot_claim_done_reasons"]
            )
        )

    def test_delivery_artifact_evidence_is_bound_to_recomputed_bytes(self) -> None:
        result = execute_diagram_request(self.request(), config=self.config())

        self.assertEqual(result["adapter_status"], "SUCCESS")
        artifacts = [
            item
            for item in result["engine_evidence"]["artifacts"]
            if item["role"] == "diagram_html"
        ]
        self.assertEqual(len(artifacts), 1)
        artifact = artifacts[0]
        artifact_path = Path(artifact["path"])
        actual_bytes, actual_sha256 = _file_identity(artifact_path)
        self.assertEqual(
            (artifact["bytes"], artifact["sha256"]),
            (actual_bytes, actual_sha256),
        )
        self.assertIs(artifact["receipt_digest_match"], True)

        artifact_path.write_text("mutated after evidence collection\n", encoding="utf-8")
        mutated_bytes, mutated_sha256 = _file_identity(artifact_path)
        self.assertNotEqual(
            (artifact["bytes"], artifact["sha256"]),
            (mutated_bytes, mutated_sha256),
        )

    def test_managed_receipt_preserves_gate_status_and_cannot_upgrade_completion(self) -> None:
        gate_result, resolver = self.evaluate_gate("unverified")
        gate_result["evidence_lifecycle"] = "retained"

        receipt = VERIFICATION_GATE.verification_result_receipt(
            gate_result,
            evidence_sha256_resolver=resolver,
        )

        self.assertEqual(
            VERIFICATION_GATE.validate_verification_result_receipt(
                receipt,
                evidence_sha256_resolver=resolver,
            ),
            [],
        )
        stored = receipt["gate_result"]
        self.assertEqual(stored["completion_decision"], "unverified")
        self.assertEqual(stored["verification_status"], "unverified")
        self.assertEqual(stored["accepted_evidence"], gate_result["accepted_evidence"])
        rows = {row["id"]: row for row in stored["acceptance_matrix"]}
        self.assertEqual(rows["diagram-artifact-valid"]["status"], "pass")
        self.assertEqual(rows["task-truth"]["status"], "unverified")

        forged = deepcopy(gate_result)
        forged["completion_decision"] = "pass"
        forged["verification_status"] = "pass"
        with self.assertRaisesRegex(
            ValueError,
            "cannot be reproduced from its owner context",
        ):
            VERIFICATION_GATE.verification_result_receipt(
                forged,
                evidence_sha256_resolver=resolver,
            )

    def test_visual_pass_keeps_manual_review_pending_and_task_unevaluated(self) -> None:
        result = execute_diagram_request(self.request(visual="required"), config=self.config())
        self.assertEqual(
            result["adapter_status"],
            "SUCCESS",
            json.dumps(result, ensure_ascii=False, sort_keys=True),
        )
        self.assertEqual(result["engine_evidence"]["visual_review_status"], "pending")
        self.assertTrue(any(item["source_phase"] == "visual-check" for item in result["engine_evidence"]["artifacts"]))
        self.assert_result(result)

    def test_engine_failure_still_does_not_decide_task(self) -> None:
        result = execute_diagram_request(
            self.request(), config=self.config({"FAKE_ARCHIFY_VALIDATE_MODE": "valid-failure"})
        )
        self.assertEqual(result["adapter_status"], "VALIDATION_FAILED")
        self.assertEqual(result["engine_evidence"]["status"], "fail")
        self.assert_result(result)

    def test_visual_result_directory_collision_fails_before_engine_and_preserves_result(self) -> None:
        artifact = self.artifact_dir / "diagram.html"
        request = self.request(visual="required", artifact=artifact)
        request_path = self.input_dir / "request.json"
        request_path.write_text(json.dumps(request), encoding="utf-8")
        result_path = self.artifact_dir / "diagram.visual-check.1440x900.light.png"
        sentinel = b"caller-owned result\n"
        result_path.write_bytes(sentinel)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            returncode = facade_main(
                [
                    "--request",
                    str(request_path),
                    "--result",
                    str(result_path),
                    "--archify-bin",
                    str(FAKE_CLI),
                    "--archify-version",
                    "2.15.0",
                    "--temp-root",
                    str(self.root / "engine-temp"),
                    "--cwd",
                    str(self.root),
                ]
            )
        normalized = json.loads(stdout.getvalue())
        self.assertEqual(returncode, 1)
        self.assertEqual(normalized["adapter_status"], "INVALID_REQUEST")
        self.assertEqual(normalized["engine_evidence"]["status"], "not_run")
        self.assertEqual(result_path.read_bytes(), sentinel)
        self.assertTrue(any("--result directory" in item for item in normalized["errors"]))
        self.assert_result(normalized)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DiagramVerificationTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.wasSuccessful():
        print("PASS test_diagram_verification")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
