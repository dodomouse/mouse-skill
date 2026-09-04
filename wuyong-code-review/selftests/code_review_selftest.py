#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

from finding_normalizer import normalize_finding, validate_finding  # noqa: E402
from review_run import ContractError, new_review_run, validate_review_run  # noqa: E402


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class SchemaTests(unittest.TestCase):
    def test_schema_documents_are_draft_2020_12(self) -> None:
        for name in ("review-run-v1.schema.json", "review-finding-v1.schema.json"):
            data = json.loads((SKILL_ROOT / "schemas" / name).read_text(encoding="utf-8"))
            self.assertEqual(data["$schema"], "https://json-schema.org/draft/2020-12/schema")
            self.assertFalse(data["additionalProperties"])
            self.assertTrue(data["required"])


class ReviewRunTests(unittest.TestCase):
    def test_delta_full_and_targeted_fixtures(self) -> None:
        for name, mode in (
            ("delta-run.json", "DELTA"),
            ("full-run.json", "FULL"),
            ("targeted-run.json", "TARGETED"),
        ):
            with self.subTest(name=name):
                self.assertEqual(validate_review_run(fixture(name))["review_mode"], mode)

    def test_create_is_unverified_and_uses_wizard_modifier(self) -> None:
        run = new_review_run("DELTA", "C:/workspace/example", "review:new")
        self.assertEqual(run["route_modifier"], "code-review")
        self.assertEqual(run["verification_status"], "unverified")
        self.assertEqual(validate_review_run(run), run)

    def test_targeted_requires_a_real_target(self) -> None:
        run = fixture("targeted-run.json")
        run["target"] = None
        with self.assertRaisesRegex(ContractError, "requires target"):
            validate_review_run(run)

    def test_delta_requires_base_and_head(self) -> None:
        run = fixture("delta-run.json")
        run["revision"]["base"] = None
        with self.assertRaisesRegex(ContractError, "requires revision.base"):
            validate_review_run(run)

    def test_complete_coverage_rejects_unreviewed_partition(self) -> None:
        run = fixture("delta-run.json")
        run["review_coverage"]["unreviewed_partitions"] = ["error-path"]
        with self.assertRaisesRegex(ContractError, "cannot be complete"):
            validate_review_run(run)

    def test_diff_requires_explicit_truncation_total(self) -> None:
        run = fixture("delta-run.json")
        run["actual_diff"]["truncated"] = True
        run["actual_diff"]["total"] = None
        with self.assertRaisesRegex(ContractError, "must report total"):
            validate_review_run(run)

    def test_coverage_paths_must_match_scope(self) -> None:
        run = fixture("full-run.json")
        run["review_coverage"]["excluded_paths"] = []
        with self.assertRaisesRegex(ContractError, "must match scope.exclude"):
            validate_review_run(run)

    def test_scope_rejects_path_traversal(self) -> None:
        run = fixture("delta-run.json")
        run["scope"]["include"] = ["../outside"]
        with self.assertRaisesRegex(ContractError, "must not traverse"):
            validate_review_run(run)

    def test_pass_requires_verification_evidence(self) -> None:
        run = fixture("delta-run.json")
        run["verification_evidence_ids"] = []
        with self.assertRaisesRegex(ContractError, "requires verification_evidence_ids"):
            validate_review_run(run)


class FindingTests(unittest.TestCase):
    def test_provider_cannot_self_promote_to_verified(self) -> None:
        finding = normalize_finding(fixture("provider-finding.json"))
        self.assertEqual(finding["status"], "likely")
        self.assertTrue(finding["normalization_warnings"])
        self.assertEqual(validate_finding(finding), finding)

    def test_provider_cannot_forge_runtime_verification_fields(self) -> None:
        raw = fixture("provider-finding.json")
        raw.update(
            {
                "status": "verified",
                "runtime_evidence_ids": ["runtime:provider-self-assertion"],
                "reproduction_observed": True,
                "verification_contract_satisfied": True,
                "test_status": "fail",
            }
        )
        finding = normalize_finding(raw)
        self.assertEqual(finding["finding_origin"], "provider")
        self.assertEqual(finding["status"], "likely")
        self.assertTrue(finding["normalization_warnings"])

    def test_stale_provider_is_candidate(self) -> None:
        raw = fixture("provider-finding.json")
        raw["status"] = "likely"
        raw["freshness"] = "stale"
        self.assertEqual(normalize_finding(raw)["status"], "candidate")

    def test_wuyong_runtime_evidence_can_reproduce_and_verify(self) -> None:
        raw = fixture("provider-finding.json")
        raw.update(
            {
                "finding_origin": "runtime",
                "status": "verified",
                "runtime_evidence_ids": ["runtime:test-output"],
                "reproduction_observed": True,
                "verification_contract_satisfied": True,
                "test_status": "fail",
            }
        )
        raw["provider_receipt_ids"] = []
        finding = normalize_finding(raw)
        self.assertEqual(finding["status"], "verified")
        self.assertEqual(validate_finding(finding), finding)

    def test_runtime_claim_without_runtime_evidence_is_rejected(self) -> None:
        raw = fixture("provider-finding.json")
        raw["reproduction_observed"] = True
        with self.assertRaisesRegex(ContractError, "requires runtime_evidence_ids"):
            normalize_finding(raw)

    def test_deterministic_rule_requires_rule_and_evidence(self) -> None:
        raw = fixture("provider-finding.json")
        raw["finding_origin"] = "deterministic_rule"
        raw["provider_receipt_ids"] = []
        raw["deterministic_rule_ids"] = []
        with self.assertRaisesRegex(ContractError, "requires deterministic_rule_ids"):
            normalize_finding(raw)

    def test_stable_generated_id(self) -> None:
        raw = fixture("provider-finding.json")
        raw.pop("finding_id", None)
        first = normalize_finding(copy.deepcopy(raw))["finding_id"]
        second = normalize_finding(copy.deepcopy(raw))["finding_id"]
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("finding:"))

    def test_location_rejects_path_traversal(self) -> None:
        raw = fixture("provider-finding.json")
        raw["locations"][0]["path"] = "../outside.py"
        with self.assertRaisesRegex(ContractError, "must not traverse"):
            normalize_finding(raw)

    def test_cli_normalize_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "finding.json"
            normalize = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "finding_normalizer.py"),
                    "normalize",
                    "--input",
                    str(FIXTURES / "provider-finding.json"),
                    "--output",
                    str(output),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(normalize.returncode, 0, normalize.stderr)
            validate = subprocess.run(
                [sys.executable, str(SCRIPTS / "finding_normalizer.py"), "validate", "--input", str(output)],
                check=False,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(validate.returncode, 0, validate.stderr)
            self.assertEqual(json.loads(validate.stdout)["status"], "pass")


if __name__ == "__main__":
    unittest.main(verbosity=2)
