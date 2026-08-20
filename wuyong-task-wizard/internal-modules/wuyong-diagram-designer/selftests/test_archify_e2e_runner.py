#!/usr/bin/env python3
"""Hermetic contract tests for the opt-in Archify E2E matrix runner."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock


RUNNER_PATH = Path(__file__).resolve().with_name("run_archify_e2e.py")
SPEC = importlib.util.spec_from_file_location("wuyong_archify_e2e_runner", RUNNER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load Archify E2E runner")
runner = importlib.util.module_from_spec(SPEC)
os.sys.modules[SPEC.name] = runner
SPEC.loader.exec_module(runner)


def identity(path: Path) -> dict[str, object]:
    value = path.read_bytes()
    return {"path": str(path.resolve()), "bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}


def normalized_phase(name: str, argv: list[str], raw: dict[str, object], schema: object = 1) -> dict[str, object]:
    encoded = runner._stable_json(raw).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    return {
        "phase": name,
        "status": "pass",
        "argv": argv,
        "returncode": 0,
        "timed_out": False,
        "stdout_sha256": digest,
        "stderr_summary": "",
        "stderr_sha256": hashlib.sha256(b"").hexdigest(),
        "stdout_truncated": False,
        "stderr_truncated": False,
        "launch_error": None,
        "duration_ms": 1,
        "receipt_error": None,
        "receipt": {
            "parse_status": "valid",
            "schema_version": schema,
            "ok": True,
            "command": name,
            "sha256": digest,
            "raw": raw,
        },
    }


class ArchifyE2ERunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="wuyong-archify-e2e-runner-")
        self.root = Path(self.temporary.name).resolve()
        self.run_dir = self.root / "run"
        self.run_temp = self.root / "temp"
        self.run_dir.mkdir()
        self.run_temp.mkdir()
        self.validators, _ = runner._load_validators()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def layout(self, spec: object) -> object:
        return runner._create_layout(spec, self.run_dir, self.run_temp)

    def test_matrix_is_exact_public_fixture_recipe_and_all_requests_are_schema_valid(self) -> None:
        specs = runner._load_case_specs()
        self.assertEqual(len(specs), 7)
        self.assertEqual(
            {(item.operation, item.diagram_type) for item in specs},
            {
                ("deliver", "architecture"),
                ("deliver", "workflow"),
                ("deliver", "sequence"),
                ("deliver", "dataflow"),
                ("deliver", "lifecycle"),
                ("compare", "architecture"),
                ("patch", "architecture"),
            },
        )
        fixture_names = runner._fixture_names(specs)
        self.assertEqual(
            fixture_names,
            {
                "brand-aware-delivery.architecture.json",
                "release-delivery.workflow.json",
                "cache-miss-request.sequence.json",
                "event-stream.dataflow.json",
                "deployment-release.lifecycle.json",
                "checkout-platform.base.architecture.json",
                "checkout-platform.head.architecture.json",
            },
        )
        for spec in specs:
            layout = self.layout(spec)
            request = runner._build_request(spec, layout, "showcase")
            self.assertEqual(runner._schema_errors(self.validators["request"], request), [])
            self.assertEqual(
                "skip" if spec.operation == "compare" else "required",
                request["output"]["visual_check"],
            )
            if spec.patch is not None:
                self.assertEqual(runner._schema_errors(self.validators["patch"], spec.patch), [])
        compare = next(item for item in specs if item.operation == "compare")
        self.assertEqual(("compare",), compare.expected_phases)
        self.assertEqual(
            {"workflow", "sequence", "dataflow", "lifecycle"},
            {item.diagram_type for item in specs if item.candidate is not None},
        )

    def test_fixture_materialization_supports_test_only_candidate_without_mutating_origin(self) -> None:
        fixtures = self.root / "fixtures"
        fixtures.mkdir()
        origin = fixtures / "public.architecture.json"
        origin.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "diagram_type": "architecture",
                    "meta": {"title": "Public"},
                    "components": [],
                    "connections": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        before = origin.read_bytes()
        destination = self.root / "candidate" / "source.json"
        test_candidate = {
            "schema_version": 1,
            "diagram_type": "architecture",
            "meta": {"title": "Test-only candidate", "quality_profile": "showcase"},
            "components": [{"id": "api", "type": "backend", "label": "API", "pos": [40, 40]}],
            "connections": [],
        }
        origin_identity, candidate_identity, value = runner._materialize_fixture(
            fixtures,
            origin.name,
            destination,
            "architecture",
            "showcase",
            test_candidate,
        )
        self.assertEqual(origin.read_bytes(), before)
        self.assertEqual(value["components"], test_candidate["components"])
        self.assertEqual(value["meta"]["quality_profile"], "showcase")
        self.assertEqual(origin_identity, identity(origin))
        self.assertEqual(candidate_identity, identity(destination))
        with self.assertRaises(runner.RunnerError):
            runner._materialize_fixture(fixtures, "../escape.json", self.root / "ignored.json", "architecture", "showcase")

    def test_phase_sequence_argv_and_receipt_binding_fail_closed(self) -> None:
        spec = next(item for item in runner.CASE_SPECS if item.case_id == "architecture-deliver")
        layout = self.layout(spec)
        raw = {"schemaVersion": 1, "ok": True}
        phases = []
        for name in spec.expected_phases:
            suffix = runner._expected_phase_argv(spec, layout, "showcase", name)
            phases.append(normalized_phase(name, ["node", "archify.mjs", *suffix], {**raw, "command": name}))
        result = {"engine_evidence": {"phases": phases}}
        checks: list[dict[str, object]] = []
        errors: list[str] = []
        mapped = runner._verify_phases(spec, layout, "showcase", result, checks, errors)
        self.assertEqual(errors, [])
        self.assertEqual(set(mapped), set(spec.expected_phases))

        changed = copy.deepcopy(result)
        changed["engine_evidence"]["phases"][1]["argv"][-1] = "--not-json"
        errors = []
        runner._verify_phases(spec, layout, "showcase", changed, [], errors)
        self.assertTrue(any("phase.deliver.argv" in item for item in errors))

        changed = copy.deepcopy(result)
        changed["engine_evidence"]["phases"][0]["receipt"]["sha256"] = "0" * 64
        errors = []
        runner._verify_phases(spec, layout, "showcase", changed, [], errors)
        self.assertTrue(any("phase.validate.receipt" in item for item in errors))

    def test_git_state_capture_is_read_only_and_preserves_raw_porcelain(self) -> None:
        repository = self.root / "archify-repository"
        repository.mkdir()
        invocations: list[tuple[list[str], dict[str, object]]] = []

        def fake_run(argv: list[str], **kwargs: object) -> object:
            invocations.append((argv, kwargs))
            if argv[-2:] == ["rev-parse", "--show-toplevel"]:
                stdout = (str(repository) + "\n").encode("utf-8")
            elif argv[-3:] == ["rev-parse", "--verify", "HEAD"]:
                stdout = ("a" * 40 + "\n").encode("ascii")
            else:
                stdout = b" M public-example.json\n?? new-file.json\n"
            return mock.Mock(returncode=0, stdout=stdout, stderr=b"")

        with mock.patch.object(runner.subprocess, "run", side_effect=fake_run):
            state, porcelain = runner._capture_git_state(repository, self.root)
        self.assertEqual(state["head"], "a" * 40)
        self.assertEqual(state["porcelain"].encode("utf-8"), porcelain)
        self.assertEqual(state["porcelain_sha256"], hashlib.sha256(porcelain).hexdigest())
        self.assertEqual(len(invocations), 3)
        for argv, kwargs in invocations:
            self.assertEqual(argv[0], "git")
            self.assertIn("core.fsmonitor=false", argv)
            self.assertFalse(kwargs["shell"])
            self.assertEqual(kwargs["env"]["GIT_OPTIONAL_LOCKS"], "0")

    def test_compare_oracle_binds_sources_summary_changes_and_artifact(self) -> None:
        spec = next(item for item in runner.CASE_SPECS if item.operation == "compare")
        layout = self.layout(spec)
        assert layout.baseline is not None
        layout.baseline.write_text('{"base":true}\n', encoding="utf-8")
        layout.source.write_text('{"head":true}\n', encoding="utf-8")
        layout.artifact.write_text("<html>delta</html>\n", encoding="utf-8")
        primary = identity(layout.artifact)
        raw = {
            "schemaVersion": 1,
            "ok": True,
            "command": "compare",
            "type": "architecture",
            "completeness": "complete",
            "proofLevel": "authored",
            "base": {
                "rawSha256": identity(layout.baseline)["sha256"],
                "bytes": identity(layout.baseline)["bytes"],
            },
            "head": {"rawSha256": identity(layout.source)["sha256"], "bytes": identity(layout.source)["bytes"]},
            "artifact": {"sha256": primary["sha256"], "bytes": primary["bytes"]},
            "validation": {
                "checksPassed": 28,
                "checkCount": 28,
                "baseComposition": "pass",
                "headComposition": "pass",
            },
            "summary": {
                "components": {"added": 1, "changed": 1, "removed": 1, "moved": 1},
                "connections": {"added": 1, "changed": 2, "removed": 1, "rerouted": 1},
            },
            "changes": {
                "components": [
                    {"id": "cache", "status": "removed"},
                    {"id": "checkout", "status": "changed"},
                    {"id": "fraud", "status": "added"},
                    {"id": "queue", "status": "moved"},
                ],
                "connections": [
                    {"id": "authorize-payment", "status": "changed"},
                    {"id": "fraud-check", "status": "added"},
                    {"id": "persist-order", "status": "changed"},
                    {"id": "publish-order", "status": "rerouted"},
                    {"id": "session-read", "status": "removed"},
                ],
            },
        }
        errors: list[str] = []
        runner._compare_oracle(raw, layout, primary, [], errors)
        self.assertEqual(errors, [])

        changed = copy.deepcopy(raw)
        changed["summary"]["connections"]["rerouted"] = 0
        errors = []
        runner._compare_oracle(changed, layout, primary, [], errors)
        self.assertTrue(any("receipt.compare.summary" in item for item in errors))

        changed = copy.deepcopy(raw)
        changed["base"]["rawSha256"] = "0" * 64
        errors = []
        runner._compare_oracle(changed, layout, primary, [], errors)
        self.assertTrue(any("receipt.compare.contract" in item for item in errors))

    def test_patch_oracle_requires_exact_diff_and_synthetic_receipt_identity(self) -> None:
        spec = next(item for item in runner.CASE_SPECS if item.operation == "patch")
        layout = self.layout(spec)
        assert layout.patch is not None and layout.patched_source is not None
        source = {
            "schema_version": 1,
            "diagram_type": "architecture",
            "meta": {"quality_profile": "showcase"},
            "components": [
                {"id": "cache", "label": "Cache", "pos": [430, 100]},
                {"id": "api", "label": "API", "pos": [430, 250]},
            ],
            "connections": [],
        }
        patched = copy.deepcopy(source)
        patched["components"][0]["pos"] = [640, 100]
        runner._write_json(layout.source, source)
        runner._write_json(layout.patch, spec.patch)
        runner._write_json(layout.patched_source, patched)
        source_identity = identity(layout.source)
        output_identity = identity(layout.patched_source)
        raw = {
            "result_schema_version": runner.PATCH_RESULT_SCHEMA_VERSION,
            "patch_schema_version": runner.PATCH_SCHEMA_VERSION,
            "source": source_identity,
            "output": output_identity,
            "operations": [
                {
                    "target_kind": "node",
                    "target_id": "cache",
                    "collection": "components",
                    "changed": True,
                    "fields": ["pos"],
                }
            ],
            "validation": "not_performed",
        }
        phase = normalized_phase("patch", [], raw, runner.PATCH_RESULT_SCHEMA_VERSION)
        errors: list[str] = []
        runner._patch_oracle(layout, phase, [], errors)
        self.assertEqual(errors, [])

        changed = copy.deepcopy(patched)
        changed["components"][1]["label"] = "Unexpected"
        layout.patched_source.write_text(runner._stable_json(changed), encoding="utf-8")
        errors = []
        runner._patch_oracle(layout, phase, [], errors)
        self.assertTrue(any("patch.exact_diff" in item for item in errors))
        self.assertTrue(any("patch.receipt" in item for item in errors))

    def visual_fixture(self) -> tuple[object, object, dict[str, object], dict[str, object], dict[str, object]]:
        spec = next(item for item in runner.CASE_SPECS if item.case_id == "architecture-deliver")
        layout = self.layout(spec)
        source = {
            "schema_version": 1,
            "diagram_type": "architecture",
            "meta": {"quality_profile": "showcase"},
            "components": [],
            "connections": [],
        }
        runner._write_json(layout.source, source)
        layout.artifact.write_text("<!doctype html><html></html>\n", encoding="utf-8")
        primary_identity = identity(layout.artifact)
        screenshot_rows = []
        artifacts = [
            {
                "role": "diagram_html",
                "source_phase": "deliver",
                "receipt_digest_match": True,
                **primary_identity,
            }
        ]
        for index, (width, height, theme) in enumerate(sorted(runner.CAPTURE_MATRIX)):
            screenshot = layout.artifact_dir / f"capture-{width}x{height}-{theme}.png"
            screenshot.write_bytes(f"{width}x{height}:{theme}".encode("ascii"))
            screenshot_rows.append(
                {
                    "file": screenshot.name,
                    "width": width,
                    "height": height,
                    "theme": theme,
                    "ok": True,
                    "overflowX": False,
                    "overflowY": False,
                }
            )
            artifacts.append(
                {
                    "role": f"visual_screenshot_{index}",
                    "source_phase": "visual-check",
                    "receipt_digest_match": None,
                    **identity(screenshot),
                }
            )
        contact = layout.artifact_dir / "contact.html"
        contact.write_text("<html>contact</html>\n", encoding="utf-8")
        artifacts.append(
            {
                "role": "visual_contactSheet",
                "source_phase": "visual-check",
                "receipt_digest_match": None,
                **identity(contact),
            }
        )
        visual_raw = {
            "schemaVersion": 1,
            "ok": True,
            "command": "visual-check",
            "status": "pass",
            "visualReview": "pending",
            "artifact": primary_identity,
            "containment": {
                "status": "pass",
                "viewports": [
                    {
                        "width": width,
                        "height": height,
                        "ok": True,
                        "overflowX": False,
                        "overflowY": False,
                    }
                    for width, height in sorted(runner.VISUAL_VIEWPORTS)
                ],
            },
            "captures": {"status": "pass", "contactSheet": contact.name, "screenshots": screenshot_rows},
            "sidecars": {"receipt": "visual.json", "contactSheet": contact.name},
        }
        visual_receipt = layout.artifact_dir / "visual.json"
        runner._write_json(visual_receipt, visual_raw)
        artifacts.append(
            {
                "role": "visual_receipt",
                "source_phase": "visual-check",
                "receipt_digest_match": True,
                **identity(visual_receipt),
            }
        )
        validate_raw = {
            "schemaVersion": 1,
            "ok": True,
            "command": "validate",
            "type": "architecture",
            "input": str(layout.source.resolve()),
            "checks": [{"name": name, "ok": True} for name in sorted(runner.REQUIRED_CHECKS)],
            "composition": {
                "profile": "showcase",
                "status": "pass",
                "summary": {"errors": 0, "warnings": 0},
            },
        }
        deliver_raw = {
            "schemaVersion": 1,
            "ok": True,
            "command": "deliver",
            "type": "architecture",
            "input": str(layout.source.resolve()),
            "output": str(layout.artifact.resolve()),
            "specification": {"sha256": identity(layout.source)["sha256"], "bytes": identity(layout.source)["bytes"]},
            "artifact": {"sha256": primary_identity["sha256"], "bytes": primary_identity["bytes"]},
            "validation": {
                "checksPassed": len(runner.REQUIRED_CHECKS),
                "checkCount": len(runner.REQUIRED_CHECKS),
                "compositionProfile": "showcase",
                "compositionStatus": "pass",
                "errors": 0,
                "warnings": 0,
            },
        }
        phases = {
            "validate": normalized_phase(
                "validate",
                ["node", "archify.mjs", *runner._expected_phase_argv(spec, layout, "showcase", "validate")],
                validate_raw,
            ),
            "deliver": normalized_phase(
                "deliver",
                ["node", "archify.mjs", *runner._expected_phase_argv(spec, layout, "showcase", "deliver")],
                deliver_raw,
            ),
            "visual-check": normalized_phase(
                "visual-check",
                ["node", "archify.mjs", *runner._expected_phase_argv(spec, layout, "showcase", "visual-check")],
                visual_raw,
            ),
        }
        result = {"engine_evidence": {"artifacts": artifacts}}
        return spec, layout, result, phases, primary_identity

    def test_visual_inventory_and_sha_are_fail_closed(self) -> None:
        spec, layout, result, phases, _ = self.visual_fixture()
        errors: list[str] = []
        artifacts, roles = runner._verify_artifacts(
            spec, layout, result, phases, "showcase", [], errors
        )
        self.assertEqual(errors, [])
        visual = runner._verify_visual(
            layout, roles["diagram_html"], roles, phases["visual-check"], [], errors
        )
        self.assertEqual(errors, [])
        self.assertEqual(len(artifacts), 7)
        self.assertEqual(len(visual["screenshots"]), 4)

        changed = copy.deepcopy(result)
        next(item for item in changed["engine_evidence"]["artifacts"] if item["role"] == "visual_screenshot_0")[
            "sha256"
        ] = "0" * 64
        errors = []
        runner._verify_artifacts(spec, layout, changed, phases, "showcase", [], errors)
        self.assertTrue(any("identity" in item for item in errors))

        changed_phases = copy.deepcopy(phases)
        changed_phases["visual-check"]["receipt"]["raw"]["captures"]["screenshots"][0]["overflowX"] = True
        errors = []
        runner._verify_visual(
            layout, roles["diagram_html"], roles, changed_phases["visual-check"], [], errors
        )
        self.assertTrue(any("visual.contract" in item for item in errors))

    def test_visual_manifest_is_exact_42_plus_3_and_review_never_claims_human_pass(self) -> None:
        cases = []
        for spec in runner.CASE_SPECS:
            primary_role = spec.primary_role
            artifacts = [
                {"role": primary_role, "path": str(self.root / spec.case_id / "diagram.html"), "bytes": 1, "sha256": "a" * 64}
            ]
            screenshots = []
            if spec.operation == "compare":
                artifacts.append(
                    {
                        "role": "architecture_delta_receipt",
                        "path": str(self.root / spec.case_id / "delta.receipt.json"),
                        "bytes": 1,
                        "sha256": "d" * 64,
                    }
                )
            else:
                artifacts.extend(
                    [
                        {
                            "role": "visual_receipt",
                            "path": str(self.root / spec.case_id / "visual.json"),
                            "bytes": 1,
                            "sha256": "b" * 64,
                        },
                        {
                            "role": "visual_contactSheet",
                            "path": str(self.root / spec.case_id / "contact.html"),
                            "bytes": 1,
                            "sha256": "c" * 64,
                        },
                    ]
                )
                for index, (width, height, theme) in enumerate(sorted(runner.CAPTURE_MATRIX)):
                    artifacts.append(
                        {
                            "role": f"visual_screenshot_{index}",
                            "path": str(self.root / spec.case_id / f"{index}.png"),
                            "bytes": 1,
                            "sha256": f"{index + 1}" * 64,
                        }
                    )
                    screenshots.append({"width": width, "height": height, "theme": theme})
            if spec.operation == "patch":
                artifacts.append(
                    {
                        "role": "patched_source",
                        "path": str(self.root / spec.case_id / "patched.json"),
                        "bytes": 1,
                        "sha256": "e" * 64,
                    }
                )
            cases.append(
                {
                    "case_id": spec.case_id,
                    "operation": spec.operation,
                    "diagram_type": spec.diagram_type,
                    "status": "pass",
                    "normalized_artifacts": artifacts,
                    "visual_inventory": {"screenshots": screenshots},
                }
            )
        manifest = runner._build_visual_manifest(cases)
        self.assertEqual(manifest["status"], "pass")
        self.assertEqual(manifest["visual_case_count"], 6)
        self.assertEqual(manifest["visual_asset_count"], 42)
        self.assertEqual(manifest["auxiliary_artifact_count"], 3)
        self.assertEqual(manifest["normalized_artifact_count"], 45)
        self.assertEqual(sum(len(case["assets"]) for case in manifest["cases"]), 45)
        patch_manifest = next(case for case in manifest["cases"] if case["operation"] == "patch")
        self.assertIn("patched_source", {item["role"] for item in patch_manifest["assets"]})
        self.assertTrue(all(value == 6 for value in manifest["viewport_theme_counts"].values()))
        review_root = self.root / "review-run"
        review_root.mkdir()
        review = runner._write_review_bundle(review_root, manifest)
        review_manifest = json.loads(Path(review["manifest"]["path"]).read_text(encoding="utf-8"))
        review_html = Path(review["index"]["path"]).read_text(encoding="utf-8")
        self.assertEqual(review["human_review_status"], "not_performed")
        self.assertEqual(review_manifest["human_review"]["status"], "not_performed")
        self.assertFalse(review_manifest["human_review"]["claim"])
        review_patch = next(case for case in review_manifest["cases"] if case["operation"] == "patch")
        self.assertIn("patched_source", {item["role"] for item in review_patch["assets"]})
        self.assertIn("Human review not performed", review_html)
        self.assertIn('<img loading="lazy"', review_html)

        changed = copy.deepcopy(cases)
        changed[0]["normalized_artifacts"].pop()
        failed = runner._build_visual_manifest(changed)
        self.assertEqual(failed["status"], "fail")
        self.assertNotEqual(failed["normalized_artifact_count"], 45)


if __name__ == "__main__":
    unittest.main()
