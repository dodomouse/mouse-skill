#!/usr/bin/env python3
"""Contract tests for the MouseSkill Diagram Capability facade."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from jsonschema.validators import Draft202012Validator


MODULE_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = MODULE_ROOT / "scripts"
if str(SCRIPTS_DIR) not in os.sys.path:
    os.sys.path.insert(0, str(SCRIPTS_DIR))

import diagram_capability as capability  # noqa: E402
from diagram_capability import (  # noqa: E402
    ArchifyAdapter,
    ArchifyConfig,
    LegacyDiagramBackend,
    execute_diagram_request,
    main as facade_main,
    route_diagram_type,
)


FAKE_CLI = Path(__file__).resolve().parent / "fixtures" / "fake_archify.py"
LEGACY_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "service-architecture.diagram.json"
REQUEST_SCHEMA = MODULE_ROOT / "templates" / "diagram-request.schema.json"
RESULT_SCHEMA = MODULE_ROOT / "templates" / "diagram-result.schema.json"


class RaisingProbeAdapter:
    def probe(self, **_: object) -> dict[str, object]:
        raise RuntimeError("probe exploded")


class EmptySuccessAdapter:
    def probe(self, **_: object) -> dict[str, object]:
        return {
            "status": "AVAILABLE",
            "available": True,
            "reason": None,
            "version": "2.15.0",
            "version_source": "configured",
            "capabilities": {"commands": ["validate"], "types": ["architecture"]},
            "observations": [],
        }

    def validate(self, *_: object, **__: object) -> dict[str, object]:
        return {"status": "SUCCESS"}


class MutatingValidateAdapter(ArchifyAdapter):
    def validate(self, diagram_type: str, input_path: str | Path, **kwargs: object) -> dict[str, object]:
        outcome = super().validate(diagram_type, input_path, **kwargs)
        if outcome.get("status") == "SUCCESS":
            Path(input_path).write_text('{"schema_version":1,"components":[]}\n', encoding="utf-8")
        return outcome


class ForgedValidateArtifactAdapter(ArchifyAdapter):
    def __init__(self, config: ArchifyConfig, forged_path: Path) -> None:
        super().__init__(config)
        self.forged_path = forged_path

    def validate(self, diagram_type: str, input_path: str | Path, **kwargs: object) -> dict[str, object]:
        outcome = super().validate(diagram_type, input_path, **kwargs)
        if outcome.get("status") == "SUCCESS":
            outcome["artifacts"] = [
                {
                    "role": "forged_validation_artifact",
                    "path": str(self.forged_path),
                    "media_type": "application/json",
                    "bytes": 1,
                    "sha256": "0" * 64,
                }
            ]
        return outcome


class ForgedTerminationAdapter(ArchifyAdapter):
    def validate(self, diagram_type: str, input_path: str | Path, **kwargs: object) -> dict[str, object]:
        outcome = super().validate(diagram_type, input_path, **kwargs)
        phase = outcome.get("phase")
        if outcome.get("status") == "SUCCESS" and isinstance(phase, dict):
            phase["termination_reason"] = "runner_error"
        return outcome


class ForgedProbeObservationAdapter(ArchifyAdapter):
    def __init__(self, config: ArchifyConfig, mutation: str) -> None:
        super().__init__(config)
        self.mutation = mutation
        self.validate_calls = 0

    def probe(self, **kwargs: object) -> dict[str, object]:
        outcome = super().probe(**kwargs)
        observations = outcome.get("observations")
        if outcome.get("status") != "AVAILABLE" or not isinstance(observations, list):
            return outcome
        if self.mutation == "missing-doctor":
            observations.pop()
            return outcome
        first = observations[0]
        if not isinstance(first, dict):
            return outcome
        if self.mutation == "timeout":
            first["timed_out"] = True
        elif self.mutation == "truncated":
            first["stdout_truncated"] = True
        elif self.mutation == "launch-error":
            first["launch_error"] = "forged launch failure"
        elif self.mutation == "returncode":
            first["returncode"] = 9
        elif self.mutation == "termination":
            first["termination_reason"] = "runner_error"
        elif self.mutation == "argv":
            first["argv"] = [*first["argv"][:-1], "--version"]
        elif self.mutation == "bytes":
            first["stdout_bytes"] = -1
        elif self.mutation == "digest":
            first["stdout_sha256"] = "not-a-sha256"
        elif self.mutation == "identity":
            first["stdout_bytes"] = 0
        return outcome

    def validate(self, *args: object, **kwargs: object) -> dict[str, object]:
        self.validate_calls += 1
        return super().validate(*args, **kwargs)


class DiagramCapabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.request_schema = json.loads(REQUEST_SCHEMA.read_text(encoding="utf-8"))
        cls.result_schema = json.loads(RESULT_SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.request_schema)
        Draft202012Validator.check_schema(cls.result_schema)
        cls.request_validator = Draft202012Validator(cls.request_schema)
        cls.result_validator = Draft202012Validator(cls.result_schema)

    def setUp(self) -> None:
        parent = os.environ.get("TEMP") or os.environ.get("TMP")
        self._temporary = tempfile.TemporaryDirectory(prefix="diagram capability tests ", dir=parent)
        self.root = Path(self._temporary.name)

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def source(self, payload: dict[str, object] | None = None, name: str = "source.json") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        default_payload: dict[str, object] = {
            "schema_version": 1,
            "diagram_type": "architecture",
            "components": [
                {"id": "api", "label": "API"},
                {"id": "store", "label": "Store"},
            ],
            "connections": [
                {"id": "write", "from": "api", "to": "store", "label": "write"}
            ],
        }
        path.write_text(json.dumps(payload or default_payload, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    def config(self, environment: dict[str, str] | None = None, executable: str | Path = FAKE_CLI) -> ArchifyConfig:
        return ArchifyConfig(
            executable=str(executable),
            version="2.15.0",
            temp_root=str(self.root / "engine-temp"),
            cwd=str(self.root),
            timeout_seconds=3.0,
            probe_timeout_seconds=3.0,
            environment=environment,
        )

    def request(
        self,
        *,
        operation: str = "validate",
        diagram_type: str = "architecture",
        source: Path | None = None,
        source_format: str = "archify_typed_ir",
        quality: str = "showcase",
        visual_check: str = "skip",
        artifact: Path | None = None,
        export_svg: Path | None = None,
        export_png: Path | None = None,
        export_theme: str = "dark",
        patched_source: Path | None = None,
        patch: Path | None = None,
        baseline: Path | None = None,
        mode: str = "archify_required",
        legacy_fallback: str = "deny",
        semantic_loss: str = "reject",
    ) -> dict[str, object]:
        source = source or self.source()
        output: dict[str, object] = {"quality": quality, "visual_check": visual_check}
        if artifact is not None:
            output["artifact_path"] = str(artifact)
        if export_svg is not None or export_png is not None:
            output["export"] = {
                "svg_path": str(export_svg) if export_svg is not None else "",
                "png_path": str(export_png) if export_png is not None else "",
                "theme": export_theme,
            }
        if patched_source is not None:
            output["patched_source_path"] = str(patched_source)
        return {
            "schema_version": "wuyong-diagram-request/v1",
            "request_id": f"request-{operation}-{diagram_type}",
            "operation": operation,
            "diagram_type": diagram_type,
            "source": {"format": source_format, "path": str(source)},
            "baseline": {"format": "archify_typed_ir", "path": str(baseline)} if baseline else None,
            "patch": {"format": "wuyong-stable-id-patch/v1", "path": str(patch)} if patch else None,
            "output": output,
            "repository": None,
            "backend_policy": {
                "mode": mode,
                "legacy_fallback": legacy_fallback,
                "semantic_loss": semantic_loss,
            },
        }

    def assert_result(self, result: dict[str, object]) -> None:
        errors = sorted(self.result_validator.iter_errors(result), key=lambda item: list(item.path))
        self.assertEqual([], [f"{list(item.path)}: {item.message}" for item in errors])
        self.assertEqual(result["task_verification"]["status"], "not_evaluated")

    def calls(self, path: Path) -> list[str]:
        return [json.loads(line)[0] for line in path.read_text(encoding="utf-8").splitlines()]

    def test_request_schema_and_five_native_routes(self) -> None:
        request = self.request()
        self.assertEqual([], list(self.request_validator.iter_errors(request)))
        expected = {
            "architecture": "architecture",
            "workflow": "workflow",
            "sequence": "sequence",
            "dataflow": "dataflow",
            "lifecycle": "lifecycle",
        }
        for diagram_type, engine_type in expected.items():
            with self.subTest(diagram_type=diagram_type):
                route = route_diagram_type(diagram_type, "validate", "skip", "showcase")
                self.assertEqual(route["mapping_class"], "A")
                self.assertEqual(route["engine_type"], engine_type)
                self.assertIn("quality:showcase", route["required_capabilities"])

    def test_b_and_c_routes_keep_explicit_reason_fidelity(self) -> None:
        er = route_diagram_type("entity-relationship", "validate", "skip", "showcase")
        self.assertEqual((er["mapping_class"], er["engine_type"]), ("B", "architecture"))
        self.assertEqual(er["semantic_loss"], ["ER cardinality", "entity keys", "entity attributes", "ER-specific notation"])
        b_result = execute_diagram_request(self.request(diagram_type="decision-tree"), adapter=RaisingProbeAdapter())
        self.assertEqual(b_result["fallback"]["reason_code"], "SEMANTIC_LOSS_REJECTED")
        self.assert_result(b_result)
        c_result = execute_diagram_request(self.request(diagram_type="organization"), adapter=RaisingProbeAdapter())
        self.assertEqual(c_result["fallback"]["reason_code"], "TYPE_UNSUPPORTED")
        self.assert_result(c_result)

    def test_validate_probe_is_operation_specific(self) -> None:
        config = self.config(environment={"FAKE_ARCHIFY_HELP_MODE": "missing-command"})
        result = execute_diagram_request(self.request(), config=config)
        self.assertEqual(result["adapter_status"], "SUCCESS")
        self.assertEqual([item["phase"] for item in result["engine_evidence"]["phases"]][-1], "validate")
        self.assert_result(result)

    def test_success_with_noncompleted_process_boundary_fails_closed(self) -> None:
        result = execute_diagram_request(
            self.request(),
            adapter=ForgedTerminationAdapter(self.config()),
        )
        self.assertEqual(result["adapter_status"], "INVOCATION_FAILED")
        self.assertEqual(result["engine_evidence"]["status"], "fail")
        self.assertTrue(
            any("process boundary" in item for item in result["errors"]),
            result["errors"],
        )
        self.assert_result(result)

    def test_available_probe_requires_complete_successful_process_observations(self) -> None:
        for mutation in (
            "missing-doctor",
            "timeout",
            "truncated",
            "launch-error",
            "returncode",
            "termination",
            "argv",
            "bytes",
            "digest",
            "identity",
        ):
            with self.subTest(mutation=mutation):
                adapter = ForgedProbeObservationAdapter(self.config(), mutation)
                result = execute_diagram_request(self.request(), adapter=adapter)
                self.assertEqual(result["adapter_status"], "INVOCATION_FAILED")
                self.assertEqual(result["engine_evidence"]["status"], "fail")
                self.assertEqual(adapter.validate_calls, 0)
                self.assertTrue(
                    any("probe" in item.lower() for item in result["errors"]),
                    result["errors"],
                )
                self.assert_result(result)

    def test_deliver_runs_validate_deliver_visual_in_order(self) -> None:
        log = self.root / "argv.jsonl"
        source = self.source(
            {
                "schema_version": 1,
                "diagram_type": "workflow",
                "nodes": [
                    {"id": "plan", "label": "Plan"},
                    {"id": "ship", "label": "Ship"},
                ],
                "edges": [
                    {"id": "advance", "from": "plan", "to": "ship", "label": "advance"}
                ],
            },
            name="inputs/workflow.json",
        )
        artifact = self.root / "artifacts" / "workflow.html"
        request = self.request(
            operation="deliver",
            diagram_type="workflow",
            source=source,
            artifact=artifact,
            visual_check="required",
        )
        result = execute_diagram_request(request, config=self.config({"FAKE_ARCHIFY_ARGV_LOG": str(log)}))
        self.assertEqual(result["adapter_status"], "SUCCESS")
        self.assertEqual(self.calls(log), ["--help", "doctor", "validate", "deliver", "visual-check"])
        self.assertEqual(result["engine_evidence"]["visual_review_status"], "pending")
        delivery_receipt = next(
            item for item in result["engine_evidence"]["artifacts"] if item["role"] == "delivery_receipt"
        )
        self.assertEqual(delivery_receipt["source_phase"], "deliver")
        self.assertTrue(delivery_receipt["receipt_digest_match"])
        visual_artifacts = [item for item in result["engine_evidence"]["artifacts"] if item["source_phase"] == "visual-check"]
        self.assertTrue(any(item["role"] == "visual_receipt" and item["receipt_digest_match"] is True for item in visual_artifacts))
        self.assert_result(result)

    def test_deliver_can_export_svg_and_png_before_visual_check(self) -> None:
        log = self.root / "export-argv.jsonl"
        source = self.source(name="inputs/architecture.json")
        artifact = self.root / "artifacts" / "architecture.html"
        svg = self.root / "artifacts" / "architecture.svg"
        png = self.root / "artifacts" / "architecture.png"
        request = self.request(
            operation="deliver",
            diagram_type="architecture",
            source=source,
            artifact=artifact,
            export_svg=svg,
            export_png=png,
            export_theme="light",
            visual_check="required",
        )
        self.assertEqual([], list(self.request_validator.iter_errors(request)))
        result = execute_diagram_request(request, config=self.config({"FAKE_ARCHIFY_ARGV_LOG": str(log)}))
        self.assertEqual(result["adapter_status"], "SUCCESS")
        self.assertEqual(
            self.calls(log),
            ["--help", "doctor", "validate", "deliver", "export", "visual-check"],
        )
        exported = {
            item["role"]: item
            for item in result["engine_evidence"]["artifacts"]
            if item["source_phase"] == "export"
        }
        self.assertEqual(set(exported), {"diagram_svg", "diagram_png"})
        self.assertTrue(all(item["receipt_digest_match"] is True for item in exported.values()))
        self.assertEqual(Path(exported["diagram_svg"]["path"]), svg.resolve())
        self.assertEqual(Path(exported["diagram_png"]["path"]), png.resolve())
        self.assert_result(result)

    def test_archify_failure_never_falls_back_after_invocation(self) -> None:
        request = self.request(mode="archify_preferred", legacy_fallback="allow")
        for mode, expected in (("valid-failure", "VALIDATION_FAILED"), ("invalid-json", "INVOCATION_FAILED")):
            with self.subTest(mode=mode):
                config = self.config({"FAKE_ARCHIFY_VALIDATE_MODE": mode})
                result = execute_diagram_request(request, config=config)
                self.assertEqual(result["adapter_status"], expected)
                self.assertEqual(result["backend"]["selected"], "archify")
                self.assertEqual(result["fallback"]["decision"], "ineligible")
                self.assert_result(result)

    def test_probe_exception_and_empty_success_are_invocation_failures(self) -> None:
        for adapter in (RaisingProbeAdapter(), EmptySuccessAdapter()):
            with self.subTest(adapter=type(adapter).__name__):
                result = execute_diagram_request(
                    self.request(mode="archify_preferred", legacy_fallback="allow"), adapter=adapter
                )
                self.assertEqual(result["adapter_status"], "INVOCATION_FAILED")
                self.assertEqual(result["fallback"]["decision"], "ineligible")
                self.assert_result(result)

    def test_validate_success_rejects_forged_artifact_evidence(self) -> None:
        forged = self.root / "missing-validation-artifact.json"
        result = execute_diagram_request(
            self.request(),
            adapter=ForgedValidateArtifactAdapter(self.config(), forged),
        )
        self.assertEqual(result["adapter_status"], "INVOCATION_FAILED")
        self.assertEqual(result["fallback"]["decision"], "ineligible")
        self.assertTrue(any("artifact identity" in item for item in result["errors"]))
        self.assert_result(result)

    def test_legacy_fallback_requires_explicit_format_and_legacy_basic(self) -> None:
        missing = self.root / "missing-archify.py"
        allowed = self.request(
            source=LEGACY_FIXTURE,
            source_format="legacy_diagram_spec_1_0",
            quality="legacy_basic",
            mode="archify_preferred",
            legacy_fallback="allow",
        )
        self.assertEqual([], list(self.request_validator.iter_errors(allowed)))
        result = execute_diagram_request(allowed, config=self.config(executable=missing))
        self.assertEqual(result["adapter_status"], "SUCCESS")
        self.assertEqual(result["backend"]["selected"], "legacy")
        self.assertEqual(result["compatibility"]["migration_status"], "legacy_fallback")
        self.assertTrue(any("not an Archify standard/showcase" in item for item in result["warnings"]))
        self.assert_result(result)

        denied = dict(allowed)
        denied["output"] = {"quality": "showcase", "visual_check": "skip"}
        denied_result = execute_diagram_request(denied, config=self.config(executable=missing))
        self.assertEqual(denied_result["adapter_status"], "CAPABILITY_UNSUPPORTED")
        self.assertEqual(denied_result["fallback"]["decision"], "ineligible")
        self.assert_result(denied_result)

    def test_legacy_staged_delivery_is_new_only_and_rolls_back(self) -> None:
        missing = self.root / "missing-archify.py"
        output_dir = self.root / "legacy-delivery"
        artifact = output_dir / "service-architecture.html"
        request = self.request(
            operation="deliver",
            source=LEGACY_FIXTURE,
            source_format="legacy_diagram_spec_1_0",
            quality="legacy_basic",
            artifact=artifact,
            mode="archify_preferred",
            legacy_fallback="allow",
        )
        result = execute_diagram_request(request, config=self.config(executable=missing))
        self.assertEqual(result["adapter_status"], "SUCCESS")
        legacy_artifacts = [item for item in result["engine_evidence"]["artifacts"] if item["source_phase"] == "legacy"]
        self.assertEqual(len(legacy_artifacts), 5)
        self.assertTrue(all(Path(item["path"]).is_file() for item in legacy_artifacts))
        self.assert_result(result)

        blocked_dir = self.root / "blocked-delivery"
        blocked_dir.mkdir()
        sentinel = blocked_dir / "service-architecture.svg"
        sentinel.write_bytes(b"user-owned\n")
        blocked = self.request(
            operation="deliver",
            source=LEGACY_FIXTURE,
            source_format="legacy_diagram_spec_1_0",
            quality="legacy_basic",
            artifact=blocked_dir / "service-architecture.html",
            mode="archify_preferred",
            legacy_fallback="allow",
        )
        blocked_result = execute_diagram_request(blocked, config=self.config(executable=missing))
        self.assertEqual(blocked_result["fallback"]["decision"], "ineligible")
        self.assertEqual(sentinel.read_bytes(), b"user-owned\n")
        self.assertEqual({path.name for path in blocked_dir.iterdir()}, {sentinel.name})
        self.assert_result(blocked_result)

        rollback_dir = self.root / "rollback-delivery"
        rollback = self.request(
            operation="deliver",
            source=LEGACY_FIXTURE,
            source_format="legacy_diagram_spec_1_0",
            quality="legacy_basic",
            artifact=rollback_dir / "service-architecture.html",
            mode="archify_preferred",
            legacy_fallback="allow",
        )
        original_link = os.link
        calls = 0

        def fail_second_link(source: object, target: object) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected publish failure")
            original_link(source, target)

        with mock.patch.object(capability.os, "link", side_effect=fail_second_link):
            rollback_result = execute_diagram_request(rollback, config=self.config(executable=missing))
        self.assertEqual(rollback_result["adapter_status"], "LEGACY_FALLBACK_FAILED")
        self.assertFalse(any(path.is_file() for path in rollback_dir.glob("service-architecture.*")))
        self.assert_result(rollback_result)

    def test_legacy_traversal_id_is_ineligible(self) -> None:
        payload = json.loads(LEGACY_FIXTURE.read_text(encoding="utf-8"))
        payload["diagram_id"] = "../escape"
        source = self.source(payload, "unsafe.diagram.json")
        request = self.request(
            operation="deliver",
            source=source,
            source_format="legacy_diagram_spec_1_0",
            quality="legacy_basic",
            artifact=self.root / "escape.html",
            mode="archify_preferred",
            legacy_fallback="allow",
        )
        result = execute_diagram_request(request, config=self.config(executable=self.root / "missing.py"))
        self.assertEqual(result["fallback"]["decision"], "ineligible")
        self.assertFalse((self.root / "escape.html").exists())
        self.assert_result(result)

    def test_patch_uses_canonical_fields_and_binds_identity(self) -> None:
        source = self.source({"schema_version": 1, "components": [{"id": "redis", "label": "Redis"}]})
        patch = self.root / "patch.json"
        patch.write_text(
            json.dumps(
                {
                    "schema_version": "wuyong-stable-id-patch/v1",
                    "operations": [
                        {
                            "op": "set_by_id",
                            "target_id": "redis",
                            "target_kind": "node",
                            "match_policy": "exactly_one",
                            "changes": {"label": "Redis primary"},
                        }
                    ],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        patched = self.root / "patched.json"
        artifact = self.root / "patched.html"
        request = self.request(
            operation="patch",
            source=source,
            patch=patch,
            patched_source=patched,
            artifact=artifact,
        )
        result = execute_diagram_request(request, config=self.config())
        self.assertEqual(result["adapter_status"], "SUCCESS")
        self.assertEqual(json.loads(patched.read_text(encoding="utf-8"))["components"][0]["label"], "Redis primary")
        self.assertEqual([item["phase"] for item in result["engine_evidence"]["phases"]][-3:], ["patch", "validate", "deliver"])
        patch_phase = next(item for item in result["engine_evidence"]["phases"] if item["phase"] == "patch")
        receipt = patch_phase["receipt"]
        self.assertEqual(receipt["parse_status"], "valid")
        self.assertEqual(receipt["schema_version"], "wuyong-stable-id-patch-result/v1")
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["command"], "patch")
        self.assertEqual(receipt["sha256"], patch_phase["stdout_sha256"])
        self.assertEqual(receipt["raw"]["result_schema_version"], "wuyong-stable-id-patch-result/v1")
        self.assertEqual(receipt["raw"]["patch_schema_version"], "wuyong-stable-id-patch/v1")
        self.assertEqual(receipt["raw"]["operations"][0]["target_id"], "redis")
        self.assertEqual(receipt["raw"]["operations"][0]["collection"], "components")
        self.assertTrue(receipt["raw"]["operations"][0]["changed"])
        self.assertEqual(receipt["raw"]["operations"][0]["fields"], ["label"])
        patched_artifact = next(
            item for item in result["engine_evidence"]["artifacts"] if item["role"] == "patched_source"
        )
        self.assertEqual(patched_artifact["source_phase"], "patch")
        self.assertTrue(patched_artifact["receipt_digest_match"])
        self.assertEqual(patched_artifact["bytes"], patched.stat().st_size)
        self.assertEqual(patched_artifact["sha256"], hashlib.sha256(patched.read_bytes()).hexdigest())
        deliver_phase = next(
            item for item in result["engine_evidence"]["phases"] if item["phase"] == "deliver"
        )
        deliver_specification = deliver_phase["receipt"]["raw"]["specification"]
        self.assertEqual(deliver_specification["bytes"], patched.stat().st_size)
        self.assertEqual(
            deliver_specification["sha256"],
            hashlib.sha256(patched.read_bytes()).hexdigest(),
        )
        delivery_receipt = next(
            item for item in result["engine_evidence"]["artifacts"] if item["role"] == "delivery_receipt"
        )
        self.assertEqual(delivery_receipt["source_phase"], "deliver")
        self.assertTrue(delivery_receipt["receipt_digest_match"])
        self.assert_result(result)

        changed = self.root / "changed.json"
        changed_artifact = self.root / "changed.html"
        changed_request = self.request(
            operation="patch",
            source=source,
            patch=patch,
            patched_source=changed,
            artifact=changed_artifact,
        )
        result = execute_diagram_request(changed_request, adapter=MutatingValidateAdapter(self.config()))
        self.assertEqual(result["adapter_status"], "INVOCATION_FAILED")
        self.assertTrue(any(item["code"] == "patch/identity-changed" for item in result["engine_evidence"]["diagnostics"]))
        self.assert_result(result)

    def test_invalid_request_and_cli_alias_fail_before_execution(self) -> None:
        invalid = self.request()
        invalid["output"]["artifact_path"] = str(self.root / "ignored.html")
        result = execute_diagram_request(invalid, adapter=RaisingProbeAdapter())
        self.assertEqual(result["adapter_status"], "INVALID_REQUEST")
        self.assert_result(result)

        request_path = self.root / "request.json"
        request_payload = self.request()
        request_path.write_text(json.dumps(request_payload), encoding="utf-8")
        before = request_path.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            returncode = facade_main(["--request", str(request_path), "--result", str(request_path)])
        self.assertEqual(returncode, 1)
        self.assertEqual(request_path.read_bytes(), before)

        request_artifact_alias = self.root / "request-as-artifact.html"
        alias_payload = self.request(
            operation="deliver",
            artifact=request_artifact_alias,
            visual_check="skip",
        )
        request_artifact_alias.write_text(json.dumps(alias_payload), encoding="utf-8")
        alias_before = request_artifact_alias.read_bytes()
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            alias_returncode = facade_main(
                ["--request", str(request_artifact_alias), "--archify-bin", str(FAKE_CLI), "--archify-version", "2.15.0"]
            )
        self.assertEqual(alias_returncode, 1)
        self.assertEqual(json.loads(stdout.getvalue())["adapter_status"], "INVALID_REQUEST")
        self.assertEqual(request_artifact_alias.read_bytes(), alias_before)

        visual_output = self.root / "visual-output"
        visual_output.mkdir()
        sidecar_request = visual_output / "sidecar.visual-check.json"
        sidecar_artifact = visual_output / "sidecar.html"
        sidecar_source = self.source(name="visual-input/source.json")
        sidecar_payload = self.request(
            operation="deliver",
            source=sidecar_source,
            artifact=sidecar_artifact,
            visual_check="required",
        )
        sidecar_request.write_text(json.dumps(sidecar_payload), encoding="utf-8")
        sidecar_before = sidecar_request.read_bytes()
        sidecar_source_before = sidecar_source.read_bytes()
        argv_log = self.root / "sidecar-argv.jsonl"
        stdout = io.StringIO()
        with mock.patch.dict(os.environ, {"FAKE_ARCHIFY_ARGV_LOG": str(argv_log)}), contextlib.redirect_stdout(stdout):
            sidecar_returncode = facade_main(
                [
                    "--request",
                    str(sidecar_request),
                    "--archify-bin",
                    str(FAKE_CLI),
                    "--archify-version",
                    "2.15.0",
                    "--temp-root",
                    str(self.root / "sidecar-temp"),
                    "--cwd",
                    str(self.root),
                ]
            )
        sidecar_result = json.loads(stdout.getvalue())
        self.assertEqual(sidecar_returncode, 1)
        self.assertEqual(sidecar_result["adapter_status"], "INVALID_REQUEST")
        self.assertEqual(sidecar_result["engine_evidence"]["status"], "not_run")
        self.assertEqual(sidecar_request.read_bytes(), sidecar_before)
        self.assertEqual(sidecar_source.read_bytes(), sidecar_source_before)
        self.assertFalse(argv_log.exists())
        self.assert_result(sidecar_result)

        result_request_path = self.root / "visual-input" / "result-request.json"
        result_request_path.write_text(json.dumps(sidecar_payload), encoding="utf-8")
        result_request_before = result_request_path.read_bytes()
        result_path = visual_output / "result.json"
        stdout = io.StringIO()
        with mock.patch.dict(os.environ, {"FAKE_ARCHIFY_ARGV_LOG": str(argv_log)}), contextlib.redirect_stdout(stdout):
            result_alias_returncode = facade_main(
                [
                    "--request",
                    str(result_request_path),
                    "--result",
                    str(result_path),
                    "--archify-bin",
                    str(FAKE_CLI),
                    "--archify-version",
                    "2.15.0",
                ]
            )
        self.assertEqual(result_alias_returncode, 1)
        self.assertEqual(json.loads(stdout.getvalue())["adapter_status"], "INVALID_REQUEST")
        self.assertEqual(result_request_path.read_bytes(), result_request_before)
        self.assertFalse(result_path.exists())
        self.assertFalse(argv_log.exists())

    def test_nonfinite_request_constants_fail_before_adapter_construction(self) -> None:
        for label, constant in (
            ("nan", "NaN"),
            ("infinity", "Infinity"),
            ("negative-infinity", "-Infinity"),
        ):
            with self.subTest(constant=constant):
                request_path = self.root / f"nonfinite-request-{label}.json"
                request_payload = self.request()
                encoded = json.dumps(request_payload, ensure_ascii=False)
                encoded = encoded.replace(
                    '"request_id": "request-validate-architecture"',
                    f'"request_id": {constant}',
                    1,
                )
                request_path.write_text(encoded + "\n", encoding="utf-8")
                stdout = io.StringIO()
                with mock.patch.object(
                    capability,
                    "ArchifyAdapter",
                    side_effect=AssertionError("adapter must not be constructed"),
                ), contextlib.redirect_stdout(stdout):
                    returncode = facade_main(["--request", str(request_path)])

                result = json.loads(stdout.getvalue())
                self.assertEqual(1, returncode)
                self.assertEqual("INVALID_REQUEST", result["adapter_status"])
                self.assertEqual("not_run", result["engine_evidence"]["status"])
                self.assertIn("non-finite numeric constant", " ".join(result["errors"]))
                self.assertFalse((self.root / "engine-temp").exists())
                self.assert_result(result)

    def test_required_visual_check_isolates_api_input_before_probe(self) -> None:
        output_dir = self.root / "shared-output"
        source = self.source(name="shared-output/diagram.visual-check.json")
        source_before = source.read_bytes()
        result = execute_diagram_request(
            self.request(
                operation="deliver",
                source=source,
                artifact=output_dir / "diagram.html",
                visual_check="required",
            ),
            adapter=RaisingProbeAdapter(),
        )
        self.assertEqual(result["adapter_status"], "INVALID_REQUEST")
        self.assertEqual(result["engine_evidence"]["status"], "not_run")
        self.assertEqual(source.read_bytes(), source_before)
        self.assertTrue(any("isolated from source" in item for item in result["errors"]))
        self.assert_result(result)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DiagramCapabilityTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.wasSuccessful():
        print("PASS test_diagram_capability")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
