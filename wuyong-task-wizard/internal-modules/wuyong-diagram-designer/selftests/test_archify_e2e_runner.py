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


def stat_view(*, device: int, inode: int, size: int, modified_ns: int) -> object:
    return mock.Mock(
        st_mode=runner.stat.S_IFREG | 0o600,
        st_dev=device,
        st_ino=inode,
        st_size=size,
        st_mtime_ns=modified_ns,
    )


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
        "stdout_bytes": len(encoded),
        "stderr_bytes": 0,
        "stdout_truncated": False,
        "stderr_truncated": False,
        "termination_reason": "not_applicable" if name == "patch" else "completed",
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

    def test_semantic_fingerprint_matches_archify_utf16_and_unicode_vectors(self) -> None:
        self.assertEqual(
            runner._semantic_fingerprint([["B_sq-LSVV", ""], ["B_sQ", ""]]),
            "7e7102d55f0ea38f038e5676406ff27f3851f7d90fd2688f625440d5aa338b8f",
        )
        normalized_whitespace = runner._semantic_text(
            "\u0085alpha\u00a0\u2028\ufeffbeta\u3000"
        )
        bounded = runner._semantic_text(f"{'A' * 238}\U0001f680BC")
        bounded_emoji = runner._semantic_text("\U0001f680" * 241)
        self.assertEqual(normalized_whitespace, "alpha beta")
        self.assertEqual(bounded, f"{'A' * 238}\U0001f680B")
        self.assertEqual(len(bounded_emoji), 240)
        self.assertEqual(
            runner._semantic_fingerprint(
                [
                    ["B_sq-LSVV", normalized_whitespace],
                    ["B_sQ", bounded],
                    ["emoji_241", bounded_emoji],
                ]
            ),
            "7dba94b76821ef6b685bdfa55d36c00519f9a8e1cb698b8a198798a7ce3af69e",
        )

    def layout(self, spec: object) -> object:
        return runner._create_layout(spec, self.run_dir, self.run_temp)

    def simulated_stable_read(
        self,
        payload: bytes,
        *,
        authored: object,
        opened_before: object,
        opened_after: object | None = None,
        final: object | None = None,
        trusted: bool = True,
        maximum_bytes: int | None = None,
        system: str = "Windows",
    ) -> tuple[dict[str, object], bytes, tuple[int, int, int, int, int]]:
        target = self.root / "simulated-protected-runner.py"
        stream = mock.MagicMock()
        stream.__enter__.return_value = stream
        stream.__exit__.return_value = False
        stream.fileno.return_value = 37
        stream.read.return_value = payload
        with (
            mock.patch.object(Path, "lstat", side_effect=[authored, final or authored]),
            mock.patch.object(Path, "open", return_value=stream),
            mock.patch.object(runner.os, "fstat", side_effect=[opened_before, opened_after or opened_before]),
            mock.patch.object(runner.platform, "system", return_value=system),
        ):
            return runner._read_stable_regular_file(
                target,
                maximum_bytes=maximum_bytes,
                trusted_windows_protected_source=trusted,
            )

    def test_matrix_is_exact_sha_pinned_production_recipe_and_all_requests_are_schema_valid(self) -> None:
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
                "production-deployment.architecture.json",
                "agent-tool-call.workflow.json",
                "async-job-roundtrip.sequence.json",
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
            if spec.operation == "compare":
                self.assertNotIn("export", request["output"])
            else:
                self.assertEqual(request["output"]["export"]["theme"], "dark")
            if spec.patch is not None:
                self.assertEqual(runner._schema_errors(self.validators["patch"], spec.patch), [])
        compare = next(item for item in specs if item.operation == "compare")
        self.assertEqual(("compare",), compare.expected_phases)
        expected_origins = {
            "architecture": "969b3c3a322a27e36eb5e7dd10a87536ede9fab5f1a080ce6ab009f9ee44cf0d",
            "workflow": "6b26a4f5fc61c5bbf8d016a3f6dba6a03555d11c3809338c43f962b79ad80e8c",
            "sequence": "4a57f189edff7ba720212fd30541036c5f76b56a2676e5f8cb94dc4efdbbc886",
            "dataflow": "811ef842f3ea2e6741b4363c646a3a2fef961bdf211e40504c8f42792982540e",
            "lifecycle": "79c0ca31144eb15d76dfeb99ee6ae7e660cb8d7c45f30e70becf3eaca762e8df",
        }
        self.assertEqual(
            expected_origins,
            {item.diagram_type: item.origin_sha256 for item in specs if item.operation == "deliver"},
        )
        additions = {
            item.diagram_type: item.array_additions for item in specs if item.operation == "deliver"
        }
        self.assertEqual(len(additions["architecture"]["connections"]), 3)
        self.assertEqual(len(additions["workflow"]["edges"]), 1)
        self.assertIsNone(additions["sequence"])
        self.assertEqual(len(additions["dataflow"]["flows"]), 2)
        self.assertEqual(len(additions["lifecycle"]["transitions"]), 4)

    def test_fixture_materialization_appends_only_test_arrays_and_rejects_origin_hash_drift(self) -> None:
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
        expected_origin_sha256 = hashlib.sha256(before).hexdigest()
        additions = {"connections": [{"from": "api", "to": "store", "label": "write"}]}
        origin_identity, candidate_identity, value = runner._materialize_fixture(
            fixtures,
            origin.name,
            destination,
            "architecture",
            "showcase",
            expected_origin_sha256,
            additions,
        )
        self.assertEqual(origin.read_bytes(), before)
        self.assertEqual(value["connections"], additions["connections"])
        self.assertEqual(value["meta"]["quality_profile"], "showcase")
        self.assertEqual(origin_identity, identity(origin))
        self.assertEqual(candidate_identity, identity(destination))
        drift_destination = self.root / "candidate" / "drifted-source.json"
        with self.assertRaisesRegex(runner.RunnerError, "SHA-256 drifted"):
            runner._materialize_fixture(
                fixtures,
                origin.name,
                drift_destination,
                "architecture",
                "showcase",
                "0" * 64,
                additions,
            )
        self.assertFalse(drift_destination.exists())
        with self.assertRaises(runner.RunnerError):
            runner._materialize_fixture(fixtures, "../escape.json", self.root / "ignored.json", "architecture", "showcase")

    def test_production_complexity_floors_reject_any_collection_shrink(self) -> None:
        with self.assertRaises(TypeError):
            runner.PRODUCTION_COMPLEXITY_FLOORS["architecture"]["components"] = 1
        for diagram_type, floors in runner.PRODUCTION_COMPLEXITY_FLOORS.items():
            with self.subTest(diagram_type=diagram_type):
                value: dict[str, object] = {
                    "schema_version": 1,
                    "diagram_type": diagram_type,
                }
                for collection, minimum in floors.items():
                    value[collection] = [{"fixture_index": index} for index in range(minimum)]
                evidence = runner._enforce_production_complexity(diagram_type, value)
                self.assertEqual(evidence["status"], "pass")
                self.assertEqual(evidence["counts"], dict(floors))
                for collection in floors:
                    shrunk = copy.deepcopy(value)
                    shrunk[collection].pop()
                    with self.assertRaisesRegex(runner.RunnerError, collection):
                        runner._enforce_production_complexity(diagram_type, shrunk)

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

    def test_json_evidence_rejects_nonfinite_constants_on_read_and_write(self) -> None:
        for label, constant in (("nan", "NaN"), ("infinity", "Infinity"), ("negative", "-Infinity")):
            with self.subTest(constant=constant):
                path = self.root / f"nonfinite-{label}.json"
                path.write_text('{"value":' + constant + '}\n', encoding="utf-8")
                with self.assertRaisesRegex(runner.RunnerError, "non-finite numeric constant"):
                    runner._read_json(path, "nonfinite evidence")
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    runner._stable_json({"value": value})

        target = self.root / "stable-json.json"
        replacement = self.root / "stable-json-replacement.json"
        backup = self.root / "stable-json-backup.json"
        original_bytes = b'{"a":1}\n'
        target.write_bytes(original_bytes)
        replacement.write_bytes(b'{"b":2}\n')
        original_open = Path.open
        replaced = False

        def replacing_open(path: Path, *args: object, **kwargs: object) -> object:
            nonlocal replaced
            if path == target and not replaced:
                replaced = True
                os.replace(target, backup)
                os.replace(replacement, target)
            return original_open(path, *args, **kwargs)

        try:
            with mock.patch.object(Path, "open", replacing_open):
                with self.assertRaisesRegex(runner.RunnerError, "replaced before it was opened"):
                    runner._read_json(target, "same-size replaced JSON")
        finally:
            if backup.exists():
                target.unlink(missing_ok=True)
                os.replace(backup, target)
        self.assertEqual(target.read_bytes(), original_bytes)

    def test_contract_identities_accept_real_stable_windows_protected_views(self) -> None:
        for source in (runner.RUNNER, runner.FACADE, runner.ADAPTER, runner.SEMANTIC_PATCH):
            with self.subTest(source=source.name):
                observed = runner._file_identity(
                    source,
                    trusted_windows_protected_source=True,
                )
                payload = source.read_bytes()
                self.assertEqual(observed["bytes"], len(payload))
                self.assertEqual(observed["sha256"], hashlib.sha256(payload).hexdigest())

    def test_trusted_windows_protected_reader_accepts_only_stable_same_inode_dual_view(self) -> None:
        payload = b"protected runner payload\n"
        authored = stat_view(device=11, inode=73, size=len(payload) + 4096, modified_ns=100)
        opened = stat_view(device=22, inode=73, size=len(payload), modified_ns=100)

        observed, consumed, final_identity = self.simulated_stable_read(
            payload,
            authored=authored,
            opened_before=opened,
        )
        self.assertEqual(consumed, payload)
        self.assertEqual(observed["bytes"], len(payload))
        self.assertEqual(final_identity, runner._stat_identity(authored))

        with self.assertRaisesRegex(OSError, "replaced before it was opened"):
            self.simulated_stable_read(
                payload,
                authored=authored,
                opened_before=opened,
                trusted=False,
            )
        with self.assertRaisesRegex(OSError, "replaced before it was opened"):
            self.simulated_stable_read(
                payload,
                authored=authored,
                opened_before=opened,
                system="Linux",
            )
        with self.assertRaisesRegex(OSError, "replaced before it was opened"):
            self.simulated_stable_read(
                payload,
                authored=authored,
                opened_before=stat_view(device=22, inode=74, size=len(payload), modified_ns=100),
            )

    def test_trusted_windows_protected_reader_rejects_each_view_changing_during_read(self) -> None:
        payload = b"protected runner payload\n"
        authored = stat_view(device=11, inode=73, size=len(payload) + 4096, modified_ns=100)
        opened = stat_view(device=22, inode=73, size=len(payload), modified_ns=100)
        changed_open = stat_view(device=22, inode=73, size=len(payload), modified_ns=101)
        changed_path = stat_view(device=11, inode=73, size=len(payload) + 4096, modified_ns=101)

        for label, opened_after, final in (
            ("opened handle", changed_open, authored),
            ("authored path", opened, changed_path),
        ):
            with self.subTest(view=label):
                with self.assertRaisesRegex(OSError, "changed or was replaced"):
                    self.simulated_stable_read(
                        payload,
                        authored=authored,
                        opened_before=opened,
                        opened_after=opened_after,
                        final=final,
                    )

    def test_trusted_windows_protected_reader_binds_payload_to_opened_size_and_limit(self) -> None:
        payload = b"protected runner payload\n"
        authored = stat_view(device=11, inode=73, size=len(payload) + 4096, modified_ns=100)
        oversized_open = stat_view(device=22, inode=73, size=len(payload) + 1, modified_ns=100)
        opened = stat_view(device=22, inode=73, size=len(payload), modified_ns=100)

        with self.assertRaisesRegex(OSError, "changed or was replaced"):
            self.simulated_stable_read(
                payload,
                authored=authored,
                opened_before=oversized_open,
            )
        with self.assertRaisesRegex(ValueError, "byte limit"):
            self.simulated_stable_read(
                payload,
                authored=authored,
                opened_before=opened,
                maximum_bytes=len(payload) - 1,
            )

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
        layout.svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>diagram</text></svg>\n', encoding="utf-8")
        layout.png.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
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
        artifacts.extend(
            [
                {
                    "role": "diagram_svg",
                    "source_phase": "export",
                    "receipt_digest_match": True,
                    **identity(layout.svg),
                },
                {
                    "role": "diagram_png",
                    "source_phase": "export",
                    "receipt_digest_match": True,
                    **identity(layout.png),
                },
            ]
        )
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
                    "bytes": identity(screenshot)["bytes"],
                    "sha256": identity(screenshot)["sha256"],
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
        contact_identity = identity(contact)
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
            "captures": {
                "status": "pass",
                "contactSheet": contact.name,
                "contactSheetEvidence": {
                    "file": contact.name,
                    "bytes": contact_identity["bytes"],
                    "sha256": contact_identity["sha256"],
                },
                "screenshots": screenshot_rows,
            },
            "sidecars": {"receipt": "visual.json", "contactSheet": contact.name},
            "artifactChecks": {
                "status": "bound-pass",
                "source": layout.artifact.with_suffix(".receipt.json").name,
                "validation": {
                    "checksPassed": len(runner.REQUIRED_CHECKS),
                    "checkCount": len(runner.REQUIRED_CHECKS),
                    "compositionStatus": "pass",
                },
                "inventory": {
                    "diagramType": "architecture",
                    "nodeCount": 0,
                    "edgeCount": 0,
                    "criticalLabelCount": 0,
                    "nodeFingerprint": runner._semantic_fingerprint([]),
                    "edgeFingerprint": runner._semantic_fingerprint([]),
                    "specification": {
                        "file": layout.source.name,
                        "bytes": identity(layout.source)["bytes"],
                        "sha256": identity(layout.source)["sha256"],
                    },
                },
            },
            "objectiveChecks": {
                "status": "pass",
                "thresholds": {"minimumFontSizePx": 8, "minimumCanvasUtilization": 0.08},
                "checks": [
                    {
                        "id": check_id,
                        "status": "pass",
                        "observed": (
                            {
                                "mismatchedViewports": 0,
                                "expectedNodes": 0,
                                "expectedEdges": 0,
                                "expectedCriticalLabels": 0,
                            }
                            if check_id == "semantic-inventory"
                            else {}
                        ),
                    }
                    for check_id in (
                        "semantic-inventory",
                        "valid-svg",
                        "node-bounds",
                        "node-overlaps",
                        "text-clip-overflow",
                        "edge-crosses-unrelated-node",
                        "arrowheads-present",
                        "canvas-utilization",
                        "minimum-font-size",
                        "critical-labels-visible",
                    )
                ],
            },
            "diagnostics": [],
            "diagnosticCount": 0,
            "diagnosticsTruncated": False,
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
        delivery_receipt = layout.artifact.with_suffix(".receipt.json")
        runner._write_json(delivery_receipt, deliver_raw)
        artifacts.append(
            {
                "role": "delivery_receipt",
                "source_phase": "deliver",
                "receipt_digest_match": True,
                **identity(delivery_receipt),
            }
        )
        export_raw = {
            "schemaVersion": 1,
            "ok": True,
            "command": "export",
            "status": "pass",
            "theme": "dark",
            "artifact": primary_identity,
            "inputUnchanged": True,
            "outputs": {
                "svg": identity(layout.svg),
                "png": identity(layout.png),
            },
            "chrome": {"status": "available", "executable": "fake-chrome"},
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
            "export": normalized_phase(
                "export",
                ["node", "archify.mjs", *runner._expected_phase_argv(spec, layout, "showcase", "export")],
                export_raw,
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
        artifacts, roles, artifact_payloads, artifact_snapshots = runner._verify_artifacts(
            spec, layout, result, phases, "showcase", [], errors
        )
        self.assertEqual(errors, [])
        visual = runner._verify_visual(
            layout,
            roles["diagram_html"],
            roles,
            phases["visual-check"],
            [],
            errors,
            artifact_payloads,
            artifact_snapshots,
        )
        self.assertEqual(errors, [])
        self.assertEqual(len(artifacts), 10)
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
            layout,
            roles["diagram_html"],
            roles,
            changed_phases["visual-check"],
            [],
            errors,
            artifact_payloads,
            artifact_snapshots,
        )
        self.assertTrue(any("visual.contract" in item for item in errors))

        changed_phases = copy.deepcopy(phases)
        changed_phases["visual-check"]["receipt"]["raw"]["artifactChecks"]["inventory"][
            "nodeFingerprint"
        ] = "0" * 64
        errors = []
        runner._verify_visual(
            layout,
            roles["diagram_html"],
            roles,
            changed_phases["visual-check"],
            [],
            errors,
            artifact_payloads,
            artifact_snapshots,
        )
        self.assertTrue(any("visual.contract" in item for item in errors))

        target = layout.svg
        replacement = self.run_temp / "same-size-replacement.svg"
        backup = self.run_temp / "same-size-original.svg"
        replacement.write_bytes(target.read_bytes())
        original_reader = runner._read_stable_regular_file
        swapped = False

        def replacing_reader(path: Path, **kwargs: object) -> object:
            nonlocal swapped
            snapshot = original_reader(path, **kwargs)
            if Path(path) == target and not swapped:
                swapped = True
                os.replace(target, backup)
                os.replace(replacement, target)
            return snapshot

        try:
            errors = []
            with mock.patch.object(runner, "_read_stable_regular_file", side_effect=replacing_reader):
                runner._verify_artifacts(spec, layout, result, phases, "showcase", [], errors)
            self.assertTrue(any("artifact.directory_inventory_identity" in item for item in errors))
        finally:
            if backup.exists():
                target.unlink(missing_ok=True)
                os.replace(backup, target)

        original_svg = layout.svg.read_bytes()
        original_png = layout.png.read_bytes()
        layout.svg.write_bytes(b"<html>forged svg-shaped payload</html>\n")
        layout.png.write_bytes(b"not-a-png-payload\n")
        changed_result = copy.deepcopy(result)
        changed_phases = copy.deepcopy(phases)
        svg_identity = runner._file_identity(layout.svg)
        png_identity = runner._file_identity(layout.png)
        for artifact in changed_result["engine_evidence"]["artifacts"]:
            if artifact["role"] == "diagram_svg":
                artifact.update(svg_identity)
            elif artifact["role"] == "diagram_png":
                artifact.update(png_identity)
        changed_phases["export"]["receipt"]["raw"]["outputs"]["svg"] = svg_identity
        changed_phases["export"]["receipt"]["raw"]["outputs"]["png"] = png_identity
        try:
            errors = []
            with mock.patch.object(
                Path,
                "read_bytes",
                side_effect=AssertionError("format oracle must consume the first stable artifact payload"),
            ):
                runner._verify_artifacts(
                    spec,
                    layout,
                    changed_result,
                    changed_phases,
                    "showcase",
                    [],
                    errors,
                )
            self.assertTrue(any("export.svg_valid" in item for item in errors))
            self.assertTrue(any("export.png_valid" in item for item in errors))
        finally:
            layout.svg.write_bytes(original_svg)
            layout.png.write_bytes(original_png)

        unsafe_directory = layout.artifact_dir / "unexpected-directory"
        unsafe_directory.mkdir()
        errors = []
        runner._verify_artifacts(spec, layout, result, phases, "showcase", [], errors)
        self.assertTrue(any("artifact.directory_entries_regular" in item for item in errors))

    def test_sidecar_oracles_consume_the_initial_snapshot_not_a_transient_reread(self) -> None:
        spec, layout, baseline_result, baseline_phases, _ = self.visual_fixture()
        for role, phase_name, expected_check in (
            ("delivery_receipt", "deliver", "artifact.delivery_sidecar"),
            ("visual_receipt", "visual-check", "visual.sidecars"),
        ):
            with self.subTest(role=role):
                result = copy.deepcopy(baseline_result)
                phases = copy.deepcopy(baseline_phases)
                target_claim = next(
                    item
                    for item in result["engine_evidence"]["artifacts"]
                    if item["role"] == role
                )
                target = Path(str(target_claim["path"]))
                valid_payload = target.read_bytes()
                invalid_payload = b"{" + (b" " * (len(valid_payload) - 2)) + b"\n"
                self.assertEqual(len(invalid_payload), len(valid_payload))
                target.write_bytes(invalid_payload)
                invalid_identity = identity(target)
                target_claim.update(invalid_identity)
                phases[phase_name]["stdout_sha256"] = invalid_identity["sha256"]
                phases[phase_name]["receipt"]["sha256"] = invalid_identity["sha256"]

                valid_swap = self.run_temp / f"{role}-valid-swap.json"
                invalid_backup = self.run_temp / f"{role}-invalid-backup.json"
                valid_swap.write_bytes(valid_payload)
                original_read_json = runner._read_json
                transient_reads = 0

                def transient_read(path: Path, label: str) -> object:
                    nonlocal transient_reads
                    if Path(path).resolve() != target.resolve():
                        return original_read_json(path, label)
                    transient_reads += 1
                    os.replace(target, invalid_backup)
                    os.replace(valid_swap, target)
                    try:
                        return original_read_json(target, label)
                    finally:
                        os.replace(target, valid_swap)
                        os.replace(invalid_backup, target)

                errors: list[str] = []
                with mock.patch.object(runner, "_read_json", side_effect=transient_read):
                    _, roles, payloads, snapshots = runner._verify_artifacts(
                        spec,
                        layout,
                        result,
                        phases,
                        "showcase",
                        [],
                        errors,
                    )
                    if role == "visual_receipt":
                        runner._verify_visual(
                            layout,
                            roles["diagram_html"],
                            roles,
                            phases["visual-check"],
                            [],
                            errors,
                            payloads,
                            snapshots,
                        )
                self.assertTrue(any(expected_check in item for item in errors))
                self.assertEqual(transient_reads, 0)
                self.assertEqual(target.read_bytes(), invalid_payload)
                target.write_bytes(valid_payload)
                valid_swap.unlink(missing_ok=True)
                invalid_backup.unlink(missing_ok=True)

    def test_visual_manifest_is_exact_60_plus_3_and_review_never_claims_human_pass(self) -> None:
        cases = []
        for spec in runner.CASE_SPECS:
            primary_role = spec.primary_role
            artifacts = [
                {"role": primary_role, "path": str(self.root / spec.case_id / "diagram.html"), "bytes": 1, "sha256": "a" * 64}
            ]
            if spec.operation != "compare":
                artifacts.extend(
                    [
                        {
                            "role": "delivery_receipt",
                            "path": str(self.root / spec.case_id / "diagram.receipt.json"),
                            "bytes": 1,
                            "sha256": "8" * 64,
                        },
                        {
                            "role": "diagram_svg",
                            "path": str(self.root / spec.case_id / "diagram.svg"),
                            "bytes": 1,
                            "sha256": "f" * 64,
                        },
                        {
                            "role": "diagram_png",
                            "path": str(self.root / spec.case_id / "diagram.png"),
                            "bytes": 1,
                            "sha256": "9" * 64,
                        },
                    ]
                )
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
        self.assertEqual(manifest["visual_asset_count"], 60)
        self.assertEqual(manifest["auxiliary_artifact_count"], 3)
        self.assertEqual(manifest["normalized_artifact_count"], 63)
        self.assertEqual(sum(len(case["assets"]) for case in manifest["cases"]), 63)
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
        self.assertNotEqual(failed["normalized_artifact_count"], 63)


if __name__ == "__main__":
    unittest.main()
