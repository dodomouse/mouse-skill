#!/usr/bin/env python3
"""Phase 2 tests for the lazy Managed Workflow integration boundary.

The closure tests exercise only the public managed capture/sync APIs.  They do
not construct graph nodes or relationships directly, so a passing test proves
that canonical owner records drive the projection.
"""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "wuyong-task-wizard" / "internal-runtime" / "decision-graph"
RECEIPT_SCHEMA = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "verification"
    / "verification-result-receipt.schema.json"
)
BUSINESS_FIXTURE = (
    ROOT
    / "wuyong-business-map"
    / "selftests"
    / "fixtures"
    / "minimal-business-kb"
)
T0 = "2026-08-19T00:00:00Z"
T1 = "2026-08-19T00:01:00Z"
T2 = "2026-08-19T00:02:00Z"
SHA_A = "a" * 64


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


DG = load_module("decision_graph_managed_integration_selftest", PACKAGE / "decision_graph.py")
WORKFLOW = DG.workflow_runtime()


def workflow_contract(
    workflow_id: str, run_id: str, work_unit_ids: tuple[str, ...] = ("W1",)
) -> dict:
    return {
        "workflow_id": workflow_id,
        "source_run_id": run_id,
        "admission_id": f"admission-{workflow_id}",
        "primary_goal": "exercise the formal managed Decision Graph integration",
        "primary_output": "canonical closure",
        "allowed_reads": ["src", "tests"],
        "allowed_writes": ["src"],
        "allowed_files": ["src", "tests"],
        "no_touch": [".git", "secrets"],
        "max_iterations": 10,
        "same_failure_limit": 3,
        "no_progress_limit": 2,
        "auto_commit_policy": "forbidden",
        "auto_push_policy": "forbidden",
        "snapshot_binding": {"snapshot_revision": 1, "snapshot_digest": SHA_A},
        "work_units": [
            {
                "work_unit_id": work_unit_id,
                "depends_on": [],
                "allowed_paths": [f"src/{work_unit_id.casefold()}.py"],
                "acceptance": ["unit accepted"],
                "verification": {"command": "python -m unittest"},
                "ownership": {"owner": "host-worker"},
                "budget": {"changed_files": 1},
            }
            for work_unit_id in work_unit_ids
        ],
    }


class ManagedIntegrationFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="decision-graph-phase2-")
        self.addCleanup(self.temporary.cleanup)
        self.project = Path(self.temporary.name).resolve() / "project"
        self.project.mkdir()
        (self.project / "src").mkdir()
        (self.project / "tests").mkdir()
        self.runtime_root = self.project / "codex_artifact" / "aiskill-runtime"
        self.state_path = self.initialize_workflow("wf-phase2", "run-phase2")

    def initialize_workflow(
        self,
        workflow_id: str,
        run_id: str,
        work_unit_ids: tuple[str, ...] = ("W1",),
    ) -> Path:
        contract_path = self.project / f"contract-{workflow_id}.json"
        contract_path.write_text(
            json.dumps(
                workflow_contract(workflow_id, run_id, work_unit_ids), sort_keys=True
            )
            + "\n",
            encoding="utf-8",
        )
        initialized = WORKFLOW.initialize_runtime(
            contract_path, self.project, self.runtime_root
        )
        self.assertEqual("runtime_initialized", initialized["status"])
        return Path(initialized["workflow_state"])

    def state(self, path: Path | None = None) -> dict:
        return WORKFLOW.load_state(
            path or self.state_path, validate_artifacts=False
        )

    def candidate(
        self,
        key: str = "compatibility-check",
        *,
        basis: list[dict] | None = None,
        caused_work_units: list[str] | None = None,
        created_at: str = T0,
    ) -> dict:
        return {
            "decision_key": key,
            "category": "compatibility_verification",
            "authority": "accepted",
            "created_at": created_at,
            "rationale_summary": "Compatibility verification is required.",
            "basis": basis if basis is not None else [{"node_type": "Task"}],
            "outcome": {
                "kind": "run_compatibility_tests",
                "summary": "Run the public API compatibility suite.",
            },
            "caused_work_units": caused_work_units or ["W1"],
            "metadata": {
                "task_type": "api_change",
                "affected_paths": ["src/one.py"],
                "tags": ["compatibility"],
                "context_summary": "A public API changed.",
            },
        }

    def capture(
        self,
        *,
        path: Path | None = None,
        candidate: dict | None = None,
        **canonical_inputs,
    ) -> dict:
        target = path or self.state_path
        return DG.activate_managed_decision_trace(
            target,
            material_decision=True,
            expected_revision=self.state(target)["revision"],
            candidate=candidate or self.candidate(),
            **canonical_inputs,
        )

    def graph(self, path: Path | None = None) -> tuple[object, dict]:
        repository, _state = DG.managed_repository(
            path or self.state_path, require_active=True
        )
        return repository, repository.load_store()

    def copy_business_map(self, name: str = "business-map") -> Path:
        target = self.project / name
        shutil.copytree(BUSINESS_FIXTURE, target)
        return target

    def create_persistent_business_map(self) -> Path:
        integration = DG.managed_integration()
        lifecycle_selftest = integration._owner_module(
            DG,
            "phase2_business_lifecycle_fixture",
            ROOT
            / "wuyong-business-map"
            / "scripts"
            / "business_map_lifecycle_selftest.py",
        )
        target = lifecycle_selftest.bootstrap(self.project)
        promoted = lifecycle_selftest.promote(
            target, lifecycle_selftest.base_pack("PACK-DECISION-GRAPH-PHASE2")
        )
        self.assertGreater(promoted["decision_counts"]["ADMIT"], 0)
        validation = lifecycle_selftest.validate_lifecycle(target)
        self.assertIn(validation["status"], {"pass", "passed"})
        resolved = integration.resolve_business_references(
            DG, self.project, target
        )
        self.persistent_claim_id = next(
            fields["local_id"]
            for fields in resolved["Claim"].values()
            if fields.get("local_id")
        )
        return target

    def create_artifact_manifest(
        self,
        *,
        path: Path | None = None,
        artifact_id: str = "A1",
        work_unit_id: str = "W1",
    ) -> tuple[dict, Path]:
        state = self.state(path)
        workflow_id = state["workflow_id"]
        artifact_root = self.project / "codex_artifact"
        payload_path = (
            artifact_root
            / "results"
            / f"{workflow_id}-{work_unit_id}-compatibility.txt"
        )
        payload_path.parent.mkdir(parents=True, exist_ok=True)
        payload_path.write_text("compatible\n", encoding="utf-8")
        payload = payload_path.read_bytes()
        manifest = {
            "schema_version": "wuyong-artifact-manifest/v1",
            "artifacts": [
                {
                    "artifact_id": artifact_id,
                    "relative_path": (
                        f"results/{workflow_id}-{work_unit_id}-compatibility.txt"
                    ),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "size_bytes": len(payload),
                    "media_type": "text/plain",
                    "redaction_status": "not_required",
                    "source_links": [],
                }
            ],
        }
        manifest_path = (
            self.runtime_root
            / "inputs"
            / f"{workflow_id}-{work_unit_id}-artifact-manifest.json"
        )
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8"
        )
        return manifest, manifest_path

    def ingest_worker_manifest(
        self,
        manifest_path: Path,
        *,
        path: Path | None = None,
        work_unit_id: str = "W1",
    ) -> dict:
        target = path or self.state_path
        state = self.state(target)
        workflow_id = state["workflow_id"]
        assignment = state.get("assignments", {}).get(work_unit_id)
        if not isinstance(assignment, dict):
            dispatch = WORKFLOW.prepare_worker_dispatch(
                target, state["revision"]
            )
            self.assertEqual("dispatch_ready", dispatch["status"])
            assignment = next(
                item
                for item in dispatch["dispatch_records"]
                if item["work_unit_id"] == work_unit_id
            )
        state = self.state(target)
        event = WORKFLOW.record_assignment_event(
            target,
            expected_revision=state["revision"],
            event="dispatched",
            work_unit_id=work_unit_id,
            assignment_id=assignment["assignment_id"],
            runtime_agent_id=f"agent-{workflow_id}",
            spawn_call_id="",
        )
        self.assertEqual("assignment_event_recorded", event["status"])
        result_path = (
            self.runtime_root
            / "inputs"
            / f"{workflow_id}-{work_unit_id}-worker-result.json"
        )
        result_path.write_text(
            json.dumps(
                {
                    "work_unit_id": work_unit_id,
                    "assignment_id": assignment["assignment_id"],
                    "runtime_agent_id": f"agent-{workflow_id}",
                    "status": "done",
                    "artifact_links": [
                        manifest_path.relative_to(self.runtime_root).as_posix()
                    ],
                    "evidence_links": [],
                    "commit_performed": False,
                    "push_performed": False,
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        state = self.state(target)
        ingested = WORKFLOW.ingest_worker_result(
            target, result_path, state["revision"]
        )
        self.assertEqual("worker_result_ingested", ingested["status"], ingested)
        return self.state(target)

    def run_verification(
        self,
        *,
        path: Path | None = None,
        criterion_id: str = "V1",
        work_unit_ids: tuple[str, ...] = ("W1",),
        criterion_subjects: dict[str, str] | None = None,
    ) -> dict:
        state = self.state(path)
        workflow_id = state["workflow_id"]
        verifier = self.project / "tests" / f"verify-{workflow_id}.py"
        verifier.write_text("print('compatible')\n", encoding="utf-8")
        contract_path = self.project / f"verification-{workflow_id}.json"
        subjects = DG.build_managed_verification_subjects(
            path or self.state_path, work_unit_ids=list(work_unit_ids)
        )
        subject_by_work_unit = {
            item["work_unit_id"]: item["subject_id"] for item in subjects
        }
        if criterion_subjects is None:
            criteria = [
                {
                    "id": criterion_id,
                    "criterion": "the compatibility check succeeds",
                    "status": "pass",
                }
            ]
        else:
            criteria = [
                {
                    "id": identifier,
                    "criterion": f"the {work_unit_id} compatibility check succeeds",
                    "status": "pass",
                    "subject_ids": [subject_by_work_unit[work_unit_id]],
                }
                for identifier, work_unit_id in sorted(criterion_subjects.items())
            ]
        contract_path.write_text(
            json.dumps(
                {
                    "primary_goal": "verify the compatibility artifact",
                    "acceptance_criteria": criteria,
                    "commands": [
                        {
                            "id": "verify",
                            "argv": [sys.executable, str(verifier)],
                            "evidence_id": "verify-output",
                            "oracle": {"type": "exit_code"},
                            "timeout_seconds": 10,
                        }
                    ],
                    "claimed_changed_files": [],
                    "allowed_paths": [str(self.project)],
                    "no_touch": [],
                    "verification_subjects": subjects,
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        evidence_root = (
            self.project / "codex_artifact" / "verification" / workflow_id
        )
        runtime = DG.managed_integration()._verification_runtime(DG)
        return runtime.run_and_evaluate(
            contract_path,
            self.project,
            self.project,
            evidence_root=evidence_root,
            artifact_root=self.project / "codex_artifact",
        )

    def synchronize(
        self,
        *,
        path: Path | None = None,
        verification_bindings: list[dict] | None = None,
        created_at: str = T1,
        **canonical_inputs,
    ) -> dict:
        return DG.sync_managed_decision_graph(
            path or self.state_path,
            expected_revision=self.state(path)["revision"],
            created_at=created_at,
            verification_bindings=verification_bindings or [],
            **canonical_inputs,
        )

    def verification_receipts(self, path: Path | None = None) -> list[Path]:
        state = self.state(path)
        relative = DG.managed_integration()._verification_receipt_directory(state)
        root = Path(state["runtime_root"]).joinpath(*relative.parts)
        return sorted(root.rglob("*.json")) if root.exists() else []


class ActivationAndIdentityTests(ManagedIntegrationFixture):
    def test_a_direct_import_has_no_state_or_artifact_side_effect(self) -> None:
        isolated = self.project / "direct-execution"
        isolated.mkdir()
        probe = (
            "import importlib.util,json,os,sys;"
            "p=sys.argv[1];before=sorted(os.listdir('.'));"
            "s=importlib.util.spec_from_file_location('direct_probe',p);"
            "m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;"
            "s.loader.exec_module(m);"
            "print(json.dumps({'before':before,'after':sorted(os.listdir('.'))}))"
        )
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [sys.executable, "-c", probe, str(PACKAGE / "decision_graph.py")],
            cwd=isolated,
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result["before"], result["after"])
        self.assertFalse((isolated / "codex_context").exists())
        self.assertFalse((isolated / "codex_artifact").exists())
        self.assertFalse(any("decision-graph" in path.name for path in isolated.rglob("*")))

    def test_b_managed_without_material_decision_does_not_activate_graph(self) -> None:
        baseline = self.state()
        repository, _ = DG.managed_repository(self.state_path, require_active=True)
        result = DG.activate_managed_decision_trace(
            self.state_path,
            material_decision=False,
            expected_revision=baseline["revision"],
        )
        self.assertEqual("not_activated", result["status"])
        self.assertEqual(0, result["runtime_artifacts_created"])
        self.assertFalse(repository.store_path.exists())
        self.assertFalse(repository.projection_path.exists())
        self.assertEqual(baseline, self.state())

    def test_c_material_capture_derives_one_task_and_real_work_unit(self) -> None:
        result = self.capture()
        self.assertEqual("decision_captured", result["status"])
        _repository, store = self.graph()
        nodes = [item for item in store["records"] if item["record_type"] == "node"]
        by_type = {
            node_type: [item for item in nodes if item["node_type"] == node_type]
            for node_type in {"Task", "Decision", "WorkUnit"}
        }
        self.assertEqual(1, len(by_type["Task"]))
        self.assertEqual(1, len(by_type["Decision"]))
        self.assertEqual(1, len(by_type["WorkUnit"]))
        state = self.state()
        expected_task = f"workflow:{state['workflow_id']}:{state['run_id']}"
        self.assertEqual(
            expected_task, by_type["Task"][0]["canonical_ref"]["canonical_id"]
        )
        self.assertIn(":work-unit:W1", by_type["WorkUnit"][0]["canonical_ref"]["canonical_id"])

    def test_cli_formal_capture_and_automatic_artifact_sync(self) -> None:
        input_counter = 0

        def run_cli(command: str, payload: dict, expected_code: int) -> dict:
            nonlocal input_counter
            input_counter += 1
            input_path = self.project / f"cli-input-{input_counter}.json"
            input_path.write_text(
                json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8"
            )
            state = self.state()
            completed = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(PACKAGE / "decision_graph.py"),
                    command,
                    "--workflow-state",
                    str(self.state_path),
                    "--expected-revision",
                    str(state["revision"]),
                    "--input",
                    str(input_path),
                ],
                cwd=self.project,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(
                expected_code,
                completed.returncode,
                f"stdout={completed.stdout!r} stderr={completed.stderr!r}",
            )
            rendered = completed.stdout if expected_code == 0 else completed.stderr
            return json.loads(rendered)

        low_level = run_cli(
            "register-node",
            {
                "node_type": "Task",
                "canonical_ref": {
                    "owner": "wuyong-workflow-runtime",
                    "canonical_id": "workflow:forged:task",
                },
                "created_at": T0,
            },
            2,
        )
        self.assertEqual("error", low_level["status"])
        link = subprocess.run(
            [
                sys.executable,
                "-B",
                str(PACKAGE / "decision_graph.py"),
                "link",
                "--workflow-state",
                str(self.state_path),
                "--expected-revision",
                "0",
                "--edge-type",
                "CAUSES",
                "--source-id",
                "forged-source",
                "--target-id",
                "forged-target",
                "--created-at",
                T0,
            ],
            cwd=self.project,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(2, link.returncode, link.stderr)

        spoofed = self.candidate("cli-spoof")
        spoofed["task_ref"] = {
            "owner": "wuyong-workflow-runtime",
            "canonical_id": "workflow:spoofed:task",
        }
        invalid = run_cli("record-decision", spoofed, 2)
        self.assertEqual("error", invalid["status"])
        repository, _ = DG.managed_repository(self.state_path, require_active=True)
        self.assertFalse(repository.store_path.exists())
        self.assertEqual(0, self.state()["revision"])

        captured = run_cli("record-decision", self.candidate("cli-valid"), 0)
        self.assertEqual("decision_captured", captured["status"])
        _manifest, manifest_path = self.create_artifact_manifest()
        self.ingest_worker_manifest(manifest_path)
        synchronized = run_cli("sync", {"created_at": T1}, 0)
        self.assertEqual("decision_graph_synchronized", synchronized["status"])
        store = repository.load_store()
        produced = [
            item
            for item in store["records"]
            if item.get("record_type") == "relationship"
            and item.get("edge_type") == "PRODUCED"
        ]
        self.assertEqual(1, len(produced))

    def test_fake_work_unit_claim_and_task_spoof_fail_without_persistence(self) -> None:
        repository, _ = DG.managed_repository(self.state_path, require_active=True)
        business_map = self.create_persistent_business_map()
        candidates = []
        fake_work = self.candidate("fake-work")
        fake_work["caused_work_units"] = ["W404"]
        candidates.append((fake_work, {}, "WorkUnit W404"))
        fake_claim = self.candidate(
            "fake-claim", basis=[{"node_type": "Claim", "local_id": "C-404"}]
        )
        candidates.append((fake_claim, {"business_map_root": business_map}, "Claim C-404"))
        spoofed = self.candidate("spoofed-task")
        spoofed["task_ref"] = {
            "owner": "wuyong-workflow-runtime",
            "canonical_id": "workflow:spoofed:task",
        }
        candidates.append((spoofed, {}, "unknown fields: task_ref"))
        for candidate, inputs, message in candidates:
            with self.subTest(decision_key=candidate["decision_key"]):
                with self.assertRaisesRegex(DG.DecisionGraphError, message):
                    self.capture(candidate=candidate, **inputs)
                self.assertFalse(repository.store_path.exists())
                self.assertFalse(repository.projection_path.exists())
                self.assertEqual(0, self.state()["revision"])

    def test_policy_owner_mismatch_fails_closed(self) -> None:
        integration = DG.managed_integration()
        tool = integration._owner_module(
            DG,
            "phase2_policy_tool",
            DG._TASK_WIZARD_ROOT
            / "internal-modules"
            / "wuyong-policy-enforcer"
            / "scripts"
            / "tool.py",
        )
        request = {"category": "shell", "command": "git status --short"}
        envelope = tool.decide(request)
        envelope["decision"] = "allow" if envelope["decision"] != "allow" else "block"
        repository, _ = DG.managed_repository(self.state_path, require_active=True)
        with self.assertRaisesRegex(DG.DecisionGraphError, "Policy decision envelope"):
            self.capture(policy_decisions=[{"request": request, "decision": envelope}])
        self.assertFalse(repository.store_path.exists())

    def test_policy_replay_mismatch_rejects_an_individually_valid_envelope(self) -> None:
        integration = DG.managed_integration()
        tool = integration._owner_module(
            DG,
            "phase2_policy_replay_tool",
            DG._TASK_WIZARD_ROOT
            / "internal-modules"
            / "wuyong-policy-enforcer"
            / "scripts"
            / "tool.py",
        )
        evaluated_request = {"category": "shell", "command": "git status --short"}
        different_request = {"category": "git", "command": "git push --force"}
        valid_envelope = tool.decide(evaluated_request)
        self.assertEqual([], tool.validate_decision_payload(valid_envelope))
        with self.assertRaisesRegex(DG.DecisionGraphError, "does not match.*evaluation"):
            self.capture(
                policy_decisions=[
                    {"request": different_request, "decision": valid_envelope}
                ]
            )
        repository, _ = DG.managed_repository(self.state_path, require_active=True)
        self.assertFalse(repository.store_path.exists())

    def test_real_policy_receipt_is_an_accepted_basis_and_valid_closure(self) -> None:
        integration = DG.managed_integration()
        tool = integration._owner_module(
            DG,
            "phase2_policy_positive_tool",
            DG._TASK_WIZARD_ROOT
            / "internal-modules"
            / "wuyong-policy-enforcer"
            / "scripts"
            / "tool.py",
        )
        request = {"category": "shell", "command": "git status --short"}
        envelope = tool.decide(request)
        receipt = {"request": request, "decision": envelope}
        self.assertEqual("allow", envelope["decision"])
        canonical_id = f"policy-decision:{DG.sha256_payload(receipt)}"
        candidate = self.candidate(
            "policy-basis",
            basis=[{"node_type": "Policy", "canonical_id": canonical_id}],
        )
        result = self.capture(candidate=candidate, policy_decisions=[receipt])
        self.assertEqual("decision_captured", result["status"])
        validation = DG.validate_managed_graph(
            self.state_path, policy_decisions=[receipt]
        )
        self.assertEqual("valid", validation["status"])

    def test_every_business_map_config_path_rejects_escape_and_absolute_values(self) -> None:
        integration = DG.managed_integration()
        path_fields = (
            "source_registry_path",
            "claim_map_path",
            "ontology_path",
            "nodes_path",
            "edges_path",
            "graph_manifest_path",
            "verification_gap_index_path",
            "claim_index_path",
            "source_index_path",
            "knowledge_index_path",
        )
        replacements = (("parent", "../escape.json"), ("absolute", "C:/escape.json"))
        for field in path_fields:
            for kind, replacement in replacements:
                with self.subTest(field=field, kind=kind):
                    root = self.copy_business_map(f"business-{field}-{kind}")
                    config_path = root / "kb-config.yml"
                    lines = config_path.read_text(encoding="utf-8").splitlines()
                    changed = False
                    for position, line in enumerate(lines):
                        if line.startswith(f"  {field}:"):
                            lines[position] = f"  {field}: {replacement}"
                            changed = True
                            break
                    self.assertTrue(changed, field)
                    config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                    with self.assertRaisesRegex(
                        DG.DecisionGraphError, "escapes|absolute|unsafe"
                    ):
                        integration.resolve_business_references(
                            DG, self.project, root
                        )

    def test_legacy_business_map_identity_shortcuts_fail_without_graph_writes(self) -> None:
        candidate = self.candidate(
            "legacy-business-map",
            basis=[{"node_type": "Claim", "local_id": "CLM-001"}],
        )
        repository, _ = DG.managed_repository(self.state_path, require_active=True)
        missing_identity = self.copy_business_map("business-missing-identity")
        with self.assertRaisesRegex(
            DG.DecisionGraphError, "persistent identity|identity"
        ):
            self.capture(
                candidate=candidate, business_map_root=missing_identity
            )
        self.assertFalse(repository.store_path.exists())
        self.assertEqual(0, self.state()["revision"])

        identity_only = self.copy_business_map("business-identity-only")
        config_path = identity_only / "kb-config.yml"
        config_lines = config_path.read_text(encoding="utf-8").splitlines()
        config_lines.insert(1, "  identity: sha256:" + "a" * 64)
        config_path.write_text("\n".join(config_lines) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(
            DG.DecisionGraphError, "lifecycle|validation failed"
        ):
            self.capture(candidate=candidate, business_map_root=identity_only)
        self.assertFalse(repository.store_path.exists())
        self.assertEqual(0, self.state()["revision"])


class CanonicalSyncAndClosureTests(ManagedIntegrationFixture):
    def prepare_artifact_graph(self) -> tuple[dict, dict]:
        captured = self.capture()
        manifest, manifest_path = self.create_artifact_manifest()
        self.ingest_worker_manifest(manifest_path)
        synchronized = self.synchronize()
        self.assertIn(
            synchronized["status"],
            {"decision_graph_synchronized", "decision_graph_already_synchronized"},
        )
        return manifest, captured

    def test_d_real_manifest_syncs_work_unit_to_artifact_and_rejects_bad_digest(self) -> None:
        bad_path = self.initialize_workflow("wf-bad-artifact", "run-bad-artifact")
        self.capture(
            path=bad_path,
            candidate=self.candidate("bad-artifact-digest"),
        )
        forged, forged_path = self.create_artifact_manifest(path=bad_path)
        forged["artifacts"][0]["sha256"] = "0" * 64
        forged_path.write_text(
            json.dumps(forged, sort_keys=True) + "\n", encoding="utf-8"
        )
        self.ingest_worker_manifest(forged_path, path=bad_path)
        bad_repository, _bad_store = self.graph(bad_path)
        before_bytes = bad_repository.store_path.read_bytes()
        with self.assertRaisesRegex(
            DG.DecisionGraphError, "manifest verification failed"
        ):
            self.synchronize(path=bad_path)
        self.assertEqual(before_bytes, bad_repository.store_path.read_bytes())

        captured = self.capture()
        manifest, manifest_path = self.create_artifact_manifest()
        self.ingest_worker_manifest(manifest_path)
        repository, before = self.graph()
        synchronized = self.synchronize()
        self.assertEqual("decision_graph_synchronized", synchronized["status"])
        store = repository.load_store()
        nodes = {item["node_id"]: item for item in store["records"] if item["record_type"] == "node"}
        produced = [
            item
            for item in store["records"]
            if item["record_type"] == "relationship" and item["edge_type"] == "PRODUCED"
        ]
        self.assertEqual(1, len(produced))
        self.assertEqual("WorkUnit", nodes[produced[0]["source_id"]]["node_type"])
        self.assertEqual("A1", nodes[produced[0]["target_id"]]["canonical_ref"]["canonical_id"])
        self.assertEqual(captured["result"]["decision_id"], next(
            item["source_id"] for item in store["records"]
            if item.get("edge_type") == "CAUSES"
        ))

    def test_sync_replay_with_a_different_timestamp_is_fully_idempotent(self) -> None:
        self.capture()
        _manifest, manifest_path = self.create_artifact_manifest()
        self.ingest_worker_manifest(manifest_path)
        first = self.synchronize(created_at=T1)
        self.assertEqual("decision_graph_synchronized", first["status"])
        repository, first_store = self.graph()
        first_state = self.state()
        first_bytes = repository.store_path.read_bytes()
        first_edges = [
            item["relationship_id"]
            for item in first_store["records"]
            if item.get("record_type") == "relationship"
        ]
        replay = self.synchronize(created_at=T2)
        self.assertEqual("decision_graph_already_synchronized", replay["status"])
        self.assertEqual(first_state["revision"], self.state()["revision"])
        self.assertEqual(first_bytes, repository.store_path.read_bytes())
        replayed_store = repository.load_store()
        self.assertEqual(first_store, replayed_store)
        self.assertEqual(len(first_edges), len(set(first_edges)))
        self.assertEqual(
            first_edges,
            [
                item["relationship_id"]
                for item in replayed_store["records"]
                if item.get("record_type") == "relationship"
            ],
        )

    def test_mature_graph_accepts_a_second_capture_without_historical_replay(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        self.synchronize(
            verification_bindings=[
                {
                    "result": gate_result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
            ]
        )

        second = self.capture(
            candidate=self.candidate("second-compatible-decision", created_at=T2)
        )
        self.assertEqual("decision_captured", second["status"])
        repository, store = self.graph()
        node_counts = {
            node_type: len(
                [
                    item
                    for item in store["records"]
                    if item.get("record_type") == "node"
                    and item.get("node_type") == node_type
                ]
            )
            for node_type in ("Task", "Decision", "WorkUnit", "Artifact", "Verification")
        }
        self.assertEqual(
            {
                "Task": 1,
                "Decision": 2,
                "WorkUnit": 1,
                "Artifact": 1,
                "Verification": 1,
            },
            node_counts,
        )
        self.assertEqual(
            "valid", DG.validate_managed_graph(self.state_path)["status"]
        )
        self.assertTrue(repository.projection_path.exists())

    def test_resync_without_a_new_binding_reuses_the_persisted_receipt(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        first = self.synchronize(
            verification_bindings=[
                {
                    "result": gate_result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
            ],
            created_at=T1,
        )
        self.assertEqual("decision_graph_synchronized", first["status"])
        repository, first_store = self.graph()
        first_bytes = repository.store_path.read_bytes()
        first_state = self.state()

        replay = self.synchronize(created_at=T2)
        self.assertEqual("decision_graph_already_synchronized", replay["status"])
        self.assertEqual(first_state["revision"], self.state()["revision"])
        self.assertEqual(first_bytes, repository.store_path.read_bytes())
        self.assertEqual(first_store, repository.load_store())
        self.assertEqual(
            1,
            len(self.verification_receipts()),
        )
        self.assertEqual(
            "valid", DG.validate_managed_graph(self.state_path)["status"]
        )

    def test_v1_then_v2_sequential_sync_preserves_both_owner_results(self) -> None:
        self.prepare_artifact_graph()
        first_result = self.run_verification(criterion_id="V1")
        self.synchronize(
            verification_bindings=[
                {
                    "result": first_result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
            ],
            created_at=T1,
        )
        second_result = self.run_verification(criterion_id="V2")
        second = self.synchronize(
            verification_bindings=[
                {
                    "result": second_result,
                    "criterion_id": "V2",
                    "expected_status": "pass",
                }
            ],
            created_at=T2,
        )
        self.assertEqual("decision_graph_synchronized", second["status"])

        _repository, store = self.graph()
        integration = DG.managed_integration()
        artifact_root = self.project / "codex_artifact"
        expected_canonical_ids = {
            integration.resolve_verification_criterion(
                DG,
                result,
                criterion_id,
                artifact_root=artifact_root,
            )[0]["canonical_id"]
            for result, criterion_id in (
                (first_result, "V1"),
                (second_result, "V2"),
            )
        }
        verification_nodes = [
            item
            for item in store["records"]
            if item.get("record_type") == "node"
            and item.get("node_type") == "Verification"
        ]
        self.assertEqual(
            expected_canonical_ids,
            {
                item["canonical_ref"]["canonical_id"]
                for item in verification_nodes
            },
        )
        verification_node_ids = {item["node_id"] for item in verification_nodes}
        verified_targets = {
            item["target_id"]
            for item in store["records"]
            if item.get("record_type") == "relationship"
            and item.get("edge_type") == "VERIFIED_BY"
        }
        self.assertEqual(verification_node_ids, verified_targets)
        self.assertEqual(2, len(verified_targets))
        self.assertEqual(
            2,
            len(self.verification_receipts()),
        )
        self.assertEqual(
            "valid", DG.validate_managed_graph(self.state_path)["status"]
        )

    def test_same_verification_context_reexecution_has_distinct_result_identities(self) -> None:
        self.prepare_artifact_graph()
        first_result = self.run_verification()
        second_result = self.run_verification()
        gate = DG.managed_integration()._verification_runtime(DG)._load_gate()
        first_receipt = gate.verification_result_receipt(first_result)
        second_receipt = gate.verification_result_receipt(second_result)
        self.assertEqual(
            first_result["verification_context_receipt"]["material"][
                "verification_subjects"
            ],
            second_result["verification_context_receipt"]["material"][
                "verification_subjects"
            ],
        )
        self.assertNotEqual(
            first_receipt["receipt_sha256"], second_receipt["receipt_sha256"]
        )

        first = self.synchronize(
            verification_bindings=[
                {
                    "result": first_result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
            ],
            created_at=T1,
        )
        self.assertEqual("decision_graph_synchronized", first["status"])
        rerun = self.synchronize(
            verification_bindings=[
                {
                    "result": second_result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
            ],
            created_at=T2,
        )
        self.assertEqual("decision_graph_synchronized", rerun["status"])
        receipts = self.verification_receipts()
        self.assertEqual(2, len(receipts))
        self.assertEqual(
            {
                first_receipt["receipt_sha256"],
                second_receipt["receipt_sha256"],
            },
            {item.stem for item in receipts},
        )
        _repository, store = self.graph()
        verification_nodes = [
            item
            for item in store["records"]
            if item.get("record_type") == "node"
            and item.get("node_type") == "Verification"
        ]
        self.assertEqual(2, len(verification_nodes))
        self.assertEqual(
            2,
            len(
                [
                    item
                    for item in store["records"]
                    if item.get("record_type") == "relationship"
                    and item.get("edge_type") == "VERIFIED_BY"
                ]
            ),
        )

    def test_persisted_gate_receipt_resumes_without_an_explicit_binding(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        baseline_repository, baseline_store = self.graph()
        baseline_bytes = baseline_repository.store_path.read_bytes()
        baseline_state = self.state()
        binding = {
            "result": gate_result,
            "criterion_id": "V1",
            "expected_status": "pass",
        }

        with mock.patch.object(
            WORKFLOW, "save_state", side_effect=RuntimeError("after receipt write")
        ):
            with self.assertRaisesRegex(RuntimeError, "after receipt write"):
                self.synchronize(
                    verification_bindings=[binding],
                    created_at=T1,
                )
        self.assertEqual(baseline_state["revision"], self.state()["revision"])
        self.assertNotEqual(baseline_bytes, baseline_repository.store_path.read_bytes())
        interrupted_store = baseline_repository.load_store()
        self.assertNotEqual(baseline_store, interrupted_store)
        self.assertEqual(
            1,
            len(
                [
                    item
                    for item in interrupted_store["records"]
                    if item.get("record_type") == "relationship"
                    and item.get("edge_type") == "VERIFIED_BY"
                ]
            ),
        )
        receipts = self.verification_receipts()
        self.assertEqual(1, len(receipts))
        receipt_link = receipts[0].relative_to(
            Path(self.state()["runtime_root"])
        ).as_posix()
        self.assertNotIn(receipt_link, self.state().get("artifact_links", []))

        resumed_repository, _state = DG.managed_repository(
            self.state_path, require_active=True
        )
        self.assertIsNot(baseline_repository, resumed_repository)
        resumed = self.synchronize(created_at=T2)
        self.assertEqual("decision_graph_synchronized", resumed["status"])
        store = resumed_repository.load_store()
        self.assertEqual(interrupted_store, store)
        verified = [
            item
            for item in store["records"]
            if item.get("record_type") == "relationship"
            and item.get("edge_type") == "VERIFIED_BY"
        ]
        self.assertEqual(1, len(verified))
        self.assertIn(receipt_link, self.state().get("artifact_links", []))
        self.assertEqual(
            "valid", DG.validate_managed_graph(self.state_path)["status"]
        )

    def test_work_unit_result_revision_change_cannot_publish_a_stale_receipt(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        repository, baseline_store = self.graph()
        baseline_graph_bytes = repository.store_path.read_bytes()
        baseline_state = self.state()
        original_state_lock = WORKFLOW.state_lock

        @contextmanager
        def advance_revision_before_lock(state_path: Path):
            concurrent = WORKFLOW.load_state(
                state_path, validate_artifacts=False
            )
            concurrent["result_sha256"]["W1"] = "f" * 64
            WORKFLOW.save_state(
                state_path,
                concurrent,
                expected_revision=concurrent["revision"],
            )
            with original_state_lock(state_path):
                yield

        with mock.patch.object(
            WORKFLOW, "state_lock", new=advance_revision_before_lock
        ):
            with self.assertRaisesRegex(
                DG.DecisionGraphError, "workflow CAS revision mismatch"
            ):
                self.synchronize(
                    verification_bindings=[
                        {
                            "result": gate_result,
                            "criterion_id": "V1",
                            "expected_status": "pass",
                        }
                    ],
                    created_at=T2,
                )
        self.assertEqual(
            baseline_state["revision"] + 1, self.state()["revision"]
        )
        self.assertEqual("f" * 64, self.state()["result_sha256"]["W1"])
        self.assertEqual(baseline_graph_bytes, repository.store_path.read_bytes())
        self.assertEqual(baseline_store, repository.load_store())
        self.assertEqual([], self.verification_receipts())

    def test_owner_result_receipt_persists_only_the_public_gate_projection(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        gate_result["chain_of_thought"] = "private reasoning must never persist"
        gate_result["unexpected_extra"] = {
            "model_scratchpad": "private scratch material"
        }
        synchronized = self.synchronize(
            verification_bindings=[
                {
                    "result": gate_result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
            ],
            created_at=T2,
        )
        self.assertEqual("decision_graph_synchronized", synchronized["status"])

        receipts = self.verification_receipts()
        self.assertEqual(1, len(receipts))
        payload = receipts[0].read_text(encoding="utf-8")
        for forbidden in (
            "chain_of_thought",
            "unexpected_extra",
            "model_scratchpad",
            "private reasoning",
            "private scratch",
        ):
            self.assertNotIn(forbidden, payload)
        persisted = json.loads(payload)
        gate = DG.managed_integration()._verification_runtime(DG)._load_gate()
        self.assertEqual(
            gate.verification_result_receipt(gate_result), persisted
        )
        self.assertEqual([], gate.validate_verification_result_receipt(persisted))

    def test_receipt_replay_uses_prevalidated_digest_without_secondary_file_open(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        gate = DG.managed_integration()._verification_runtime(DG)._load_gate()
        with mock.patch.object(
            gate.trusted_runner,
            "file_sha256",
            side_effect=AssertionError("unsafe secondary evidence open"),
        ) as unsafe_fallback:
            synchronized = self.synchronize(
                verification_bindings=[
                    {
                        "result": gate_result,
                        "criterion_id": "V1",
                        "expected_status": "pass",
                    }
                ],
                created_at=T1,
            )
            self.assertEqual("decision_graph_synchronized", synchronized["status"])
            replay = self.synchronize(created_at=T2)
            self.assertEqual(
                "decision_graph_already_synchronized", replay["status"]
            )
            self.assertEqual(
                "valid", DG.validate_managed_graph(self.state_path)["status"]
            )
        unsafe_fallback.assert_not_called()

    def test_owner_receipt_schema_and_retained_evidence_contract(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        repository, _store = self.graph()
        baseline_graph_bytes = repository.store_path.read_bytes()
        non_retained = deepcopy(gate_result)
        non_retained["evidence_lifecycle"] = "discarded"
        with self.assertRaisesRegex(DG.DecisionGraphError, "retained"):
            self.synchronize(
                verification_bindings=[
                    {
                        "result": non_retained,
                        "criterion_id": "V1",
                        "expected_status": "pass",
                    }
                ],
                created_at=T1,
            )
        self.assertEqual(baseline_graph_bytes, repository.store_path.read_bytes())
        self.assertEqual([], self.verification_receipts())

        self.synchronize(
            verification_bindings=[
                {
                    "result": gate_result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
            ],
            created_at=T2,
        )
        receipts = self.verification_receipts()
        self.assertEqual(1, len(receipts))
        persisted = json.loads(receipts[0].read_text(encoding="utf-8"))
        schema = json.loads(RECEIPT_SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        self.assertEqual([], list(validator.iter_errors(persisted)))

        with_extra = deepcopy(persisted)
        with_extra["unexpected_extra"] = True
        missing_field = deepcopy(persisted)
        missing_field.pop("receipt_sha256")
        schema_non_retained = deepcopy(persisted)
        schema_non_retained["gate_result"]["evidence_lifecycle"] = "discarded"
        for label, invalid in (
            ("extra field", with_extra),
            ("missing field", missing_field),
            ("non-retained evidence", schema_non_retained),
        ):
            with self.subTest(label=label):
                self.assertTrue(list(validator.iter_errors(invalid)))

    def test_owner_result_runtime_and_schema_reject_the_same_status_drift(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        gate = DG.managed_integration()._verification_runtime(DG)._load_gate()
        evidence_digests = {
            item["reference"]: item["sha256"]
            for item in gate_result["verification_context_receipt"]["gate_input"][
                "evidence"
            ]
        }

        def resolve_evidence(reference: str) -> str:
            return evidence_digests.get(reference, "")

        receipt = gate.verification_result_receipt(
            gate_result, evidence_sha256_resolver=resolve_evidence
        )
        self.assertEqual(
            [],
            gate.validate_verification_result_receipt(
                receipt, evidence_sha256_resolver=resolve_evidence
            ),
        )
        schema = json.loads(RECEIPT_SCHEMA.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        self.assertEqual([], list(validator.iter_errors(receipt)))

        cases = []
        invalid_source = deepcopy(gate_result)
        invalid_source["acceptance_mapping_source"] = "model_generated"
        cases.append(("mapping source", invalid_source))
        invalid_completion = deepcopy(gate_result)
        invalid_completion["completion_decision"] = "passed"
        cases.append(("completion outside five states", invalid_completion))
        invalid_status = deepcopy(gate_result)
        invalid_status["verification_status"] = "passed"
        cases.append(("verification outside five states", invalid_status))
        inconsistent = deepcopy(gate_result)
        inconsistent["verification_status"] = "partial"
        cases.append(("completion fields disagree", inconsistent))

        for label, invalid_result in cases:
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    gate.verification_result_receipt(
                        invalid_result,
                        evidence_sha256_resolver=resolve_evidence,
                    )

                invalid_receipt = deepcopy(receipt)
                invalid_receipt["gate_result"] = {
                    key: deepcopy(invalid_result[key])
                    for key in invalid_receipt["gate_result"]
                }
                invalid_receipt["gate_result_sha256"] = (
                    gate.trusted_runner.canonical_json_sha256(
                        invalid_receipt["gate_result"]
                    )
                )
                unsigned = {
                    key: value
                    for key, value in invalid_receipt.items()
                    if key != "receipt_sha256"
                }
                invalid_receipt["receipt_sha256"] = (
                    gate.trusted_runner.canonical_json_sha256(unsigned)
                )
                self.assertTrue(
                    gate.validate_verification_result_receipt(
                        invalid_receipt,
                        evidence_sha256_resolver=resolve_evidence,
                    )
                )
                self.assertTrue(list(validator.iter_errors(invalid_receipt)))
        self.assertEqual([], self.verification_receipts())

    def test_nested_context_reasoning_fields_fail_closed_without_persistence(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        repository, _store = self.graph()
        baseline_graph_bytes = repository.store_path.read_bytes()
        baseline_revision = self.state()["revision"]
        gate = DG.managed_integration()._verification_runtime(DG)._load_gate()
        context_receipt = gate_result["verification_context_receipt"]

        for field in ("chain_of_thought", "Model-Scratchpad"):
            with self.subTest(field=field):
                polluted_input = deepcopy(context_receipt["gate_input"])
                polluted_input[field] = "private reasoning material"
                with self.assertRaisesRegex(ValueError, "forbidden reasoning"):
                    gate.verification_context_receipt(polluted_input)

                polluted_receipt = deepcopy(context_receipt)
                polluted_receipt["gate_input"][field] = "private reasoning material"
                receipt_problems = gate.validate_verification_context_receipt(
                    polluted_receipt
                )
                self.assertTrue(receipt_problems)
                self.assertRegex(receipt_problems[0], "forbidden reasoning")

                polluted_result = deepcopy(gate_result)
                polluted_result["verification_context_receipt"] = polluted_receipt
                with self.assertRaisesRegex(
                    DG.DecisionGraphError, "forbidden reasoning"
                ):
                    self.synchronize(
                        verification_bindings=[
                            {
                                "result": polluted_result,
                                "criterion_id": "V1",
                                "expected_status": "pass",
                            }
                        ],
                        created_at=T2,
                    )
                self.assertEqual(
                    baseline_graph_bytes, repository.store_path.read_bytes()
                )
                self.assertEqual(baseline_revision, self.state()["revision"])
                self.assertEqual([], self.verification_receipts())

    def test_tampered_persisted_receipt_fails_closed_without_graph_mutation(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        self.synchronize(
            verification_bindings=[
                {
                    "result": gate_result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
            ],
            created_at=T1,
        )
        receipts = self.verification_receipts()
        self.assertEqual(1, len(receipts))
        receipt_path = receipts[0]
        original_receipt_bytes = receipt_path.read_bytes()
        repository, _store = self.graph()
        graph_bytes = repository.store_path.read_bytes()
        state_revision = self.state()["revision"]

        persisted = json.loads(original_receipt_bytes.decode("utf-8"))
        tampered_digest = deepcopy(persisted)
        tampered_digest["receipt_sha256"] = "0" * 64
        tampered_result = deepcopy(persisted)
        tampered_result["gate_result"]["completion_decision"] = "partial"
        for label, tampered in (
            ("receipt digest", tampered_digest),
            ("Gate result", tampered_result),
        ):
            with self.subTest(label=label):
                receipt_path.write_text(
                    json.dumps(tampered, sort_keys=True) + "\n", encoding="utf-8"
                )
                try:
                    with self.assertRaisesRegex(DG.DecisionGraphError, "digest"):
                        self.synchronize(created_at=T2)
                    self.assertEqual(graph_bytes, repository.store_path.read_bytes())
                    self.assertEqual(state_revision, self.state()["revision"])
                finally:
                    receipt_path.write_bytes(original_receipt_bytes)

    def test_corrupt_or_security_failed_store_is_never_reported_not_activated(self) -> None:
        self.capture()
        repository, state = DG.managed_repository(
            self.state_path, require_active=True
        )
        secure_error = DG.secure_io().SecureControlFileError(
            "injected secure canonical-store read failure"
        )
        with mock.patch.object(
            DG, "managed_repository", return_value=(repository, state)
        ), mock.patch.object(repository, "load_store", side_effect=secure_error):
            with self.assertRaisesRegex(
                DG.secure_io().SecureControlFileError, "secure canonical-store"
            ):
                DG.sync_managed_decision_graph(
                    self.state_path,
                    expected_revision=state["revision"],
                    created_at=T1,
                )
        repository.store_path.write_text("{corrupt", encoding="utf-8")
        with self.assertRaisesRegex(DG.DecisionGraphError, "invalid JSON"):
            DG.sync_managed_decision_graph(
                self.state_path,
                expected_revision=state["revision"],
                created_at=T1,
            )

    def test_e_real_gate_syncs_verification_without_status_upgrade(self) -> None:
        manifest, _captured = self.prepare_artifact_graph()
        gate_result = self.run_verification()
        self.assertEqual("pass", gate_result["completion_decision"])
        repository, baseline = self.graph()
        baseline_bytes = repository.store_path.read_bytes()
        bad_binding = {
            "result": gate_result,
            "criterion_id": "V1",
            "expected_status": "partial",
        }
        with self.assertRaisesRegex(DG.DecisionGraphError, "status differs"):
            self.synchronize(verification_bindings=[bad_binding])
        self.assertEqual(baseline_bytes, repository.store_path.read_bytes())
        binding = {**bad_binding, "expected_status": "pass"}
        result = self.synchronize(verification_bindings=[binding])
        self.assertEqual("decision_graph_synchronized", result["status"])
        store = repository.load_store()
        nodes = {item["node_id"]: item for item in store["records"] if item["record_type"] == "node"}
        verified = [
            item
            for item in store["records"]
            if item["record_type"] == "relationship" and item["edge_type"] == "VERIFIED_BY"
        ]
        self.assertEqual(1, len(verified))
        self.assertEqual("Artifact", nodes[verified[0]["source_id"]]["node_type"])
        verification = nodes[verified[0]["target_id"]]["canonical_ref"]
        self.assertEqual("pass", verification["status"])
        self.assertNotIn("fail", DG.VERIFICATION_RESULTS)

    def test_verification_rejects_external_evidence_random_context_and_overall_mismatch(self) -> None:
        self.prepare_artifact_graph()
        gate_result = self.run_verification()
        repository, baseline = self.graph()
        baseline_bytes = repository.store_path.read_bytes()

        outside_evidence = self.project / "outside-verification-evidence.txt"
        outside_evidence.write_text("outside\n", encoding="utf-8")
        escaped = deepcopy(gate_result)
        self.assertTrue(escaped["accepted_evidence"])
        gate = DG.managed_integration()._verification_runtime(DG)._load_gate()
        escaped_gate_input = escaped["verification_context_receipt"]["gate_input"]
        escaped_gate_input["evidence"][0]["reference"] = str(outside_evidence)
        escaped_gate_input["evidence"][0]["sha256"] = hashlib.sha256(
            outside_evidence.read_bytes()
        ).hexdigest()
        escaped_receipt = gate.verification_context_receipt(escaped_gate_input)
        escaped["verification_context_receipt"] = escaped_receipt
        escaped["verification_context_sha256"] = escaped_receipt[
            "verification_context_sha256"
        ]

        random_context = deepcopy(gate_result)
        random_context["verification_context_sha256"] = "f" * 64

        overall_mismatch = deepcopy(gate_result)
        overall_mismatch["completion_decision"] = "partial"

        subject_tamper = deepcopy(gate_result)
        subject_tamper["verification_context_receipt"]["gate_input"][
            "verification_subjects"
        ][0]["work_unit_id"] = "W404"

        result_digest_tamper = deepcopy(gate_result)
        result_digest_tamper["verification_context_receipt"]["gate_input"][
            "verification_subjects"
        ][0]["result_sha256"] = "0" * 64

        artifact_digest_tamper = deepcopy(gate_result)
        artifact_digest_tamper["verification_context_receipt"]["gate_input"][
            "verification_subjects"
        ][0]["artifacts"][0]["sha256"] = "0" * 64

        cases = (
            ("external evidence", escaped, "contained|artifact_root"),
            ("random context", random_context, "context.*receipt|digest_mismatch"),
            ("overall mismatch", overall_mismatch, "status_mismatch|completion"),
            ("subject identity tamper", subject_tamper, "context receipt|digest"),
            ("result digest tamper", result_digest_tamper, "context receipt|digest"),
            ("artifact digest tamper", artifact_digest_tamper, "context receipt|digest"),
        )
        for label, result, pattern in cases:
            with self.subTest(label=label):
                binding = {
                    "result": result,
                    "criterion_id": "V1",
                    "expected_status": "pass",
                }
                with self.assertRaisesRegex(DG.DecisionGraphError, pattern):
                    self.synchronize(verification_bindings=[binding])
                self.assertEqual(baseline_bytes, repository.store_path.read_bytes())

    def test_two_subjects_and_two_criteria_do_not_cross_bind(self) -> None:
        mixed_path = self.initialize_workflow(
            "wf-mixed", "run-mixed", ("W1", "W2")
        )
        self.capture(
            path=mixed_path,
            candidate=self.candidate(
                "mixed-verification", caused_work_units=["W1", "W2"]
            ),
        )
        _manifest_one, manifest_one_path = self.create_artifact_manifest(
            path=mixed_path, artifact_id="A-one", work_unit_id="W1"
        )
        _manifest_two, manifest_two_path = self.create_artifact_manifest(
            path=mixed_path, artifact_id="A-two", work_unit_id="W2"
        )
        self.ingest_worker_manifest(
            manifest_one_path, path=mixed_path, work_unit_id="W1"
        )
        self.ingest_worker_manifest(
            manifest_two_path, path=mixed_path, work_unit_id="W2"
        )
        gate_result = self.run_verification(
            path=mixed_path,
            work_unit_ids=("W1", "W2"),
            criterion_subjects={"V-one": "W1", "V-two": "W2"},
        )
        self.synchronize(
            path=mixed_path,
            verification_bindings=[
                {
                    "result": gate_result,
                    "criterion_id": "V-one",
                    "expected_status": "pass",
                },
                {
                    "result": gate_result,
                    "criterion_id": "V-two",
                    "expected_status": "pass",
                },
            ],
            created_at=T2,
        )
        _repository, store = self.graph(mixed_path)
        nodes = {
            item["node_id"]: item
            for item in store["records"]
            if item["record_type"] == "node"
        }
        integration = DG.managed_integration()
        artifact_root = self.project / "codex_artifact"
        references = {
            criterion_id: integration.resolve_verification_criterion(
                DG,
                gate_result,
                criterion_id,
                artifact_root=artifact_root,
            )[0]
            for criterion_id in ("V-one", "V-two")
        }
        verification_by_canonical = {
            item["canonical_ref"]["canonical_id"]: node_id
            for node_id, item in nodes.items()
            if item["node_type"] == "Verification"
        }
        artifact_by_canonical = {
            item["canonical_ref"]["canonical_id"]: node_id
            for node_id, item in nodes.items()
            if item["node_type"] == "Artifact"
        }
        expected_pairs = {
            (
                artifact_by_canonical["A-one"],
                verification_by_canonical[references["V-one"]["canonical_id"]],
            ),
            (
                artifact_by_canonical["A-two"],
                verification_by_canonical[references["V-two"]["canonical_id"]],
            ),
        }
        actual_pairs = {
            (item["source_id"], item["target_id"])
            for item in store["records"]
            if item.get("record_type") == "relationship"
            and item.get("edge_type") == "VERIFIED_BY"
        }
        self.assertEqual(expected_pairs, actual_pairs)

    def test_f_owner_driven_closure_traces_both_directions(self) -> None:
        business_map = self.create_persistent_business_map()
        candidate = self.candidate(
            basis=[
                {
                    "node_type": "Claim",
                    "local_id": self.persistent_claim_id,
                }
            ]
        )
        captured = self.capture(candidate=candidate, business_map_root=business_map)
        manifest, manifest_path = self.create_artifact_manifest()
        self.ingest_worker_manifest(manifest_path)
        gate_result = self.run_verification()
        binding = {
            "result": gate_result,
            "criterion_id": "V1",
            "expected_status": "pass",
        }
        self.synchronize(
            business_map_root=business_map,
            verification_bindings=[binding],
            created_at=T2,
        )
        repository, store = self.graph()
        self.assertEqual(
            "valid",
            DG.validate_managed_graph(
                self.state_path,
                business_map_root=business_map,
                verification_results=[gate_result],
            )["status"],
        )
        nodes = {item["node_id"]: item for item in store["records"] if item["record_type"] == "node"}
        decision_id = captured["result"]["decision_id"]
        verification_id = next(
            node_id for node_id, item in nodes.items() if item["node_type"] == "Verification"
        )
        forward_types = [item["node_type"] for item in DG.trace_descendants(store, decision_id)["nodes"]]
        reverse_types = [item["node_type"] for item in DG.trace_ancestors(store, verification_id)["nodes"]]
        self.assertEqual(["Decision", "WorkUnit", "Artifact", "Verification"], forward_types)
        self.assertEqual("Verification", reverse_types[0])
        self.assertIn("Artifact", reverse_types)
        self.assertIn("WorkUnit", reverse_types)
        self.assertIn("Decision", reverse_types)
        self.assertIn("Claim", reverse_types)
        self.assertTrue(repository.projection_path.exists())

    def test_sync_interruption_resumes_to_the_same_immutable_closure(self) -> None:
        self.capture()
        manifest, manifest_path = self.create_artifact_manifest()
        self.ingest_worker_manifest(manifest_path)
        baseline = self.state()
        with mock.patch.object(
            WORKFLOW, "save_state", side_effect=RuntimeError("injected sync interruption")
        ):
            with self.assertRaisesRegex(RuntimeError, "sync interruption"):
                DG.sync_managed_decision_graph(
                    self.state_path,
                    expected_revision=baseline["revision"],
                    created_at=T1,
                )
        self.assertEqual(baseline["revision"], self.state()["revision"])
        repository, interrupted = self.graph()
        resumed = DG.sync_managed_decision_graph(
            self.state_path,
            expected_revision=baseline["revision"],
            created_at=T1,
        )
        self.assertIn(resumed["status"], {"decision_graph_synchronized", "decision_graph_already_synchronized"})
        self.assertEqual(interrupted, repository.load_store())
        self.assertEqual(1, len([
            item for item in interrupted["records"]
            if item.get("record_type") == "relationship" and item.get("edge_type") == "PRODUCED"
        ]))


class RetryAndHistoryTests(ManagedIntegrationFixture):
    def test_capture_save_failure_is_idempotent_on_retry(self) -> None:
        baseline = self.state()
        with mock.patch.object(
            WORKFLOW, "save_state", side_effect=RuntimeError("injected capture save failure")
        ):
            with self.assertRaisesRegex(RuntimeError, "capture save failure"):
                self.capture()
        self.assertEqual(baseline["revision"], self.state()["revision"])
        repository, committed = self.graph()
        retry = self.capture()
        self.assertEqual("decision_captured", retry["status"])
        self.assertEqual(committed, repository.load_store())
        decisions = [
            item for item in committed["records"]
            if item.get("record_type") == "node" and item.get("node_type") == "Decision"
        ]
        self.assertEqual(1, len(decisions))

    def test_precedent_uses_only_explicit_historical_workflows(self) -> None:
        historical_path = self.initialize_workflow("wf-history", "run-history")
        historical = self.capture(
            path=historical_path,
            candidate=self.candidate("history-decision", created_at=T0),
        )
        _history_manifest, history_manifest_path = self.create_artifact_manifest(
            path=historical_path, artifact_id="A-history"
        )
        self.ingest_worker_manifest(history_manifest_path, path=historical_path)
        history_gate = self.run_verification(
            path=historical_path, criterion_id="V-history"
        )
        self.synchronize(
            path=historical_path,
            created_at=T1,
            verification_bindings=[
                {
                    "result": history_gate,
                    "criterion_id": "V-history",
                    "expected_status": "pass",
                }
            ],
        )

        current = self.capture(
            candidate=self.candidate("current-decision", created_at=T2)
        )

        omitted_path = self.initialize_workflow("wf-omitted", "run-omitted")
        omitted = self.capture(
            path=omitted_path,
            candidate=self.candidate("omitted-decision", created_at=T1),
        )
        _omitted_manifest, omitted_manifest_path = self.create_artifact_manifest(
            path=omitted_path, artifact_id="A-omitted"
        )
        self.ingest_worker_manifest(omitted_manifest_path, path=omitted_path)
        omitted_gate = self.run_verification(
            path=omitted_path, criterion_id="V-omitted"
        )
        self.synchronize(
            path=omitted_path,
            created_at=T2,
            verification_bindings=[
                {
                    "result": omitted_gate,
                    "criterion_id": "V-omitted",
                    "expected_status": "pass",
                }
            ],
        )
        _current_repository, current_store = self.graph()
        _history_repository, history_store = self.graph(historical_path)
        _omitted_repository, omitted_store = self.graph(omitted_path)
        current_id = current["result"]["decision_id"]
        without_history = DG.find_precedents_across_stores(
            [current_store],
            category="compatibility_verification",
            current_decision_id=current_id,
        )
        self.assertEqual([], without_history)
        explicit = DG.find_precedents_across_stores(
            [current_store, history_store],
            category="compatibility_verification",
            current_decision_id=current_id,
        )
        self.assertEqual([historical["result"]["decision_id"]], [item["decision_id"] for item in explicit])
        self.assertNotEqual(
            omitted["result"]["decision_id"], explicit[0]["decision_id"]
        )
        self.assertTrue(DG.find_precedents(
            omitted_store, category="compatibility_verification"
        ))
        precedent = explicit[0]
        self.assertTrue(precedent["basis_refs"])
        self.assertEqual("run_compatibility_tests", precedent["planned_outcome"]["kind"])
        self.assertTrue(precedent["work_unit_refs"])
        self.assertEqual("A-history", precedent["artifact_refs"][0]["canonical_id"])
        self.assertEqual(["pass"], precedent["verification_results"])
        self.assertEqual("pass", precedent["verification_refs"][0]["status"])
        self.assertEqual(
            {"planned", "actual_verification_results"}, set(precedent["outcome"])
        )
        self.assertEqual("active", precedent["current_validity"])


class CanonicalClosureValidatorTests(unittest.TestCase):
    def test_claim_and_source_require_owner_digest_and_reference_kind(self) -> None:
        store = DG.empty_store(
            "phase2-canonical-closure",
            {"workflow_id": "wf-closure", "run_id": "run-closure"},
            created_at=T0,
        )
        records = []
        indexes: dict[str, dict[str, dict[str, str]]] = {}
        for node_type, canonical_id, owner in (
            ("Claim", "business-map:fixture:claim:CLM-001", "wuyong-business-map"),
            ("Source", "business-map:fixture:source:SRC-001", "wuyong-business-map"),
        ):
            records.append(
                DG._node_record(
                    store,
                    node_type,
                    {"owner": owner, "canonical_id": canonical_id},
                    T0,
                )
            )
            indexes[node_type] = {
                canonical_id: {
                    "sha256": "a" * 64,
                    "ref_kind": f"business_{node_type.casefold()}",
                }
            }
        store = DG._append_records(store, records, updated_at=T0)
        issues = DG.validate_canonical_closure(store, indexes)
        self.assertEqual(
            {
                ("Claim", "canonical_ref_sha256_missing"),
                ("Claim", "canonical_ref_ref_kind_missing"),
                ("Source", "canonical_ref_sha256_missing"),
                ("Source", "canonical_ref_ref_kind_missing"),
            },
            {(item["node_type"], item["code"]) for item in issues},
        )


if __name__ == "__main__":
    unittest.main()
