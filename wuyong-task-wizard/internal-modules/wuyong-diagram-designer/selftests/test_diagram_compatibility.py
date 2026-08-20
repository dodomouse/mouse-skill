#!/usr/bin/env python3
"""Compatibility tests for deprecated DiagramSpec and stable-ID patch paths."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


MODULE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = MODULE_ROOT.parents[2]
SCRIPT_DIR = MODULE_ROOT / "scripts"
FIXTURE_DIR = MODULE_ROOT / "selftests" / "fixtures"
COMPATIBILITY_DIR = MODULE_ROOT / "compatibility"
DECISION_GRAPH_DIR = REPO_ROOT / "wuyong-task-wizard" / "internal-runtime" / "decision-graph"
if str(COMPATIBILITY_DIR) not in sys.path:
    sys.path.insert(0, str(COMPATIBILITY_DIR))

from semantic_patch import PATCH_SCHEMA_VERSION, apply_stable_id_patch  # noqa: E402


class DiagramCompatibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_parent = os.environ.get("TEMP") or os.environ.get("TMP")
        self._temporary = tempfile.TemporaryDirectory(
            prefix="diagram compatibility tests ", dir=temp_parent
        )
        self.root = Path(self._temporary.name)

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def write_json(self, name: str, payload: object) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return path

    def run_legacy(self, script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT_DIR / script), *arguments],
            cwd=REPO_ROOT,
            env=os.environ.copy(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
            check=False,
        )

    def test_legacy_fixture_validation_cli_remains_explicit_and_runnable(self) -> None:
        fixtures = sorted(FIXTURE_DIR.glob("*.diagram.json"))
        self.assertGreaterEqual(len(fixtures), 5)
        for fixture in fixtures:
            with self.subTest(fixture=fixture.name):
                source = json.loads(fixture.read_text(encoding="utf-8"))
                self.assertEqual(source["schema_version"], "1.0")
                result = self.run_legacy("validate_diagram.py", "--spec", str(fixture))
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                receipt = json.loads(result.stdout)
                self.assertEqual(receipt["final_decision"], "pass")

    def test_legacy_patch_cli_still_rebuilds_a_declared_diagram_spec(self) -> None:
        source = FIXTURE_DIR / "branch-routing-regression.diagram.json"
        patch = self.write_json(
            "legacy patch.json",
            {"operations": [{"op": "update_footer", "text": "Compatibility rebuild"}]},
        )
        output = self.root / "legacy output.diagram.json"
        summary = self.root / "legacy patch summary.json"
        result = self.run_legacy(
            "patch_diagram.py",
            "--spec",
            str(source),
            "--patch",
            str(patch),
            "--output",
            str(output),
            "--summary-output",
            str(summary),
            "--validate",
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(json.loads(summary.read_text(encoding="utf-8"))["status"], "pass")
        rebuilt = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(rebuilt["schema_version"], "1.0")
        self.assertEqual(rebuilt["footer"]["text"], "Compatibility rebuild")

    def test_semantic_patch_changes_only_exact_stable_ids(self) -> None:
        document = {
            "components": [
                {"id": "api", "label": "API", "placement": "left"},
                {"id": "redis", "label": "Redis", "placement": "left"},
            ],
            "connections": [
                {"id": "api-to-redis", "from": "api", "to": "redis", "label": "cache"}
            ],
            "metadata": {"owner": "unchanged"},
        }
        source = self.write_json("typed source.json", document)
        source_before = source.read_bytes()
        patch = self.write_json(
            "semantic patch.json",
            {
                "schema_version": PATCH_SCHEMA_VERSION,
                "operations": [
                    {
                        "op": "set_by_id",
                        "target_kind": "node",
                        "target_id": "redis",
                        "match_policy": "exactly_one",
                        "changes": {"placement": "right"},
                    },
                    {
                        "op": "set_by_id",
                        "target_kind": "relationship",
                        "target_id": "api-to-redis",
                        "match_policy": "exactly_one",
                        "changes": {"label": "cached read"},
                    },
                ],
            },
        )
        output = self.root / "patched typed source.json"
        receipt = apply_stable_id_patch(source, patch, output)

        self.assertEqual(source.read_bytes(), source_before, "source must remain immutable")
        patched = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(patched["components"][0], document["components"][0])
        self.assertEqual(patched["components"][1]["id"], "redis")
        self.assertEqual(patched["components"][1]["placement"], "right")
        self.assertEqual(patched["connections"][0]["id"], "api-to-redis")
        self.assertEqual(patched["connections"][0]["label"], "cached read")
        self.assertEqual(patched["metadata"], document["metadata"])
        self.assertEqual(
            [(item["collection"], item["target_id"]) for item in receipt["operations"]],
            [("components", "redis"), ("connections", "api-to-redis")],
        )
        self.assertEqual(receipt["validation"], "not_performed")
        self.assertEqual(
            receipt["output"]["sha256"], hashlib.sha256(output.read_bytes()).hexdigest()
        )

    def test_semantic_patch_rejects_duplicate_and_missing_targets(self) -> None:
        cases = {
            "duplicate": {
                "document": {
                    "components": [{"id": "same", "label": "component"}],
                    "nodes": [{"id": "same", "label": "node"}],
                },
                "target": "same",
                "count": 2,
            },
            "missing": {
                "document": {"components": [{"id": "present", "label": "component"}]},
                "target": "absent",
                "count": 0,
            },
        }
        for name, case in cases.items():
            with self.subTest(case=name):
                source = self.write_json(f"{name} source.json", case["document"])
                patch = self.write_json(
                    f"{name} patch.json",
                    {
                        "schema_version": PATCH_SCHEMA_VERSION,
                        "operations": [
                            {
                                "op": "set_by_id",
                                "target_kind": "node",
                                "target_id": case["target"],
                                "match_policy": "exactly_one",
                                "changes": {"label": "changed"},
                            }
                        ],
                    },
                )
                output = self.root / f"{name} output.json"
                with self.assertRaisesRegex(ValueError, rf"found {case['count']}"):
                    apply_stable_id_patch(source, patch, output)
                self.assertFalse(output.exists(), "failed patch must not publish output")

    def test_semantic_patch_rejects_in_place_output(self) -> None:
        source = self.write_json("in-place source.json", {"nodes": [{"id": "api"}]})
        before = source.read_bytes()
        patch = self.write_json(
            "in-place patch.json",
            {
                "schema_version": PATCH_SCHEMA_VERSION,
                "operations": [
                    {
                        "op": "set_by_id",
                        "target_kind": "node",
                        "target_id": "api",
                        "match_policy": "exactly_one",
                        "changes": {"label": "API"},
                    }
                ],
            },
        )
        with self.assertRaisesRegex(ValueError, "must not overwrite"):
            apply_stable_id_patch(source, patch, source)
        self.assertEqual(source.read_bytes(), before)

        patch_before = patch.read_bytes()
        with self.assertRaisesRegex(ValueError, "must not overwrite the patch envelope"):
            apply_stable_id_patch(source, patch, patch)
        self.assertEqual(patch.read_bytes(), patch_before)

    def test_semantic_patch_rejects_noncanonical_op_and_match_policy(self) -> None:
        source = self.write_json("invalid contract source.json", {"nodes": [{"id": "api"}]})
        cases = (
            ("replace", "exactly_one", "op must be set_by_id"),
            ("set_by_id", "first", "match_policy must be exactly_one"),
        )
        for op, match_policy, message in cases:
            with self.subTest(op=op, match_policy=match_policy):
                patch = self.write_json(
                    f"{op}-{match_policy} patch.json",
                    {
                        "schema_version": PATCH_SCHEMA_VERSION,
                        "operations": [
                            {
                                "op": op,
                                "target_kind": "node",
                                "target_id": "api",
                                "match_policy": match_policy,
                                "changes": {"label": "API"},
                            }
                        ],
                    },
                )
                output = self.root / f"{op}-{match_policy} output.json"
                with self.assertRaisesRegex(ValueError, message):
                    apply_stable_id_patch(source, patch, output)
                self.assertFalse(output.exists())

    def test_decision_graph_legacy_source_has_a_deterministic_rebuild_path(self) -> None:
        source = DECISION_GRAPH_DIR / "architecture.diagram.json"
        committed_manifest_path = DECISION_GRAPH_DIR / "architecture.manifest.json"
        committed_manifest = json.loads(committed_manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(committed_manifest["outputs"]["diagram_spec"], source.name)
        canonical_source = (
            json.dumps(
                json.loads(source.read_text(encoding="utf-8")),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        self.assertEqual(
            committed_manifest["spec_sha256"], hashlib.sha256(canonical_source).hexdigest()
        )

        output_dir = self.root / "decision graph rebuild"
        result = self.run_legacy(
            "render_diagram.py",
            "--spec",
            str(source),
            "--output-dir",
            str(output_dir),
            "--formats",
            "svg,html",
            "--validate",
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        invocation_receipt = json.loads(result.stdout)
        self.assertEqual(invocation_receipt["validation_status"], "pass")
        self.assertEqual(invocation_receipt["outputs"]["manifest"], "architecture.manifest.json")
        self.assertEqual(invocation_receipt["spec_sha256"], committed_manifest["spec_sha256"])
        rebuilt_source = output_dir / "architecture.diagram.json"
        self.assertEqual(
            json.loads(rebuilt_source.read_text(encoding="utf-8")),
            json.loads(source.read_text(encoding="utf-8")),
        )
        for artifact_name in (
            "architecture.svg",
            "architecture.html",
            "architecture.validation.json",
            "architecture.manifest.json",
        ):
            with self.subTest(artifact=artifact_name):
                self.assertEqual(
                    (output_dir / artifact_name).read_bytes(),
                    (DECISION_GRAPH_DIR / artifact_name).read_bytes(),
                    f"{artifact_name} is no longer reproducible from the declared legacy source",
                )


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DiagramCompatibilityTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.wasSuccessful():
        print("PASS test_diagram_compatibility")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
