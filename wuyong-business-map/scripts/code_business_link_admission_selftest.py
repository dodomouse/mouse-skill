#!/usr/bin/env python3
"""Deterministic regressions for code-business relationship admission."""

from __future__ import annotations

import unittest

from code_business_link_admission import candidate_digest, decide


CURRENT_REVISION = "revision:current"
BUSINESS_ID = "business-operation:start-acquisition"
CODE_ID = "symbol:AcquisitionService.start"
LEGACY_CODE_ID = "symbol:LegacyAcquisitionService.start"


def candidate(**updates):
    value = {
        "relationship_id": "biz-code:start-acquisition",
        "type": "implemented_by",
        "from": {"map": "business-map", "id": BUSINESS_ID},
        "to": {"map": "code-map", "id": CODE_ID},
        "claim_id": "claim:start-acquisition-implementation",
        "evidence_ids": ["evidence:business-manual", "evidence:source-symbol"],
        "provider_receipt_ids": ["provider-receipt:graphify-current"],
        "matched_terms": ["start acquisition"],
        "status": "candidate",
        "confidence": "possible",
        "freshness": "current",
        "freshness_reasons": [],
        "business_observation_revision": "business-revision:current",
        "code_observation_revision": CURRENT_REVISION,
        "provider_confidence": 0.97,
        "verification_status": "candidate",
    }
    value.update(updates)
    return value


def checks(value, **updates):
    result = {
        "schema_version": "wuyong-code-business-admission-checks/v1",
        "relationship_id": value["relationship_id"],
        "code_revision": CURRENT_REVISION,
        "candidate_digest": candidate_digest(value),
        "manual_review_completed": True,
        "results": {
            "identity": "pass",
            "ontology": "pass",
            "source": "pass",
            "conflict": "pass",
            "evidence": "pass",
        },
        "evidence_sides": {
            "evidence:business-manual": "business",
            "evidence:source-symbol": "code",
        },
    }
    result.update(updates)
    return result


def decide_candidate(value, *, existing_links=(), admission_checks=None, code_ids=None):
    return decide(
        value,
        current_code_revision=CURRENT_REVISION,
        known_business_ids={BUSINESS_ID},
        known_code_ids=set(code_ids or {CODE_ID, LEGACY_CODE_ID}),
        existing_links=existing_links,
        admission_checks=admission_checks if admission_checks is not None else checks(value),
    )


class AdmissionDecisionTests(unittest.TestCase):
    def test_admit_requires_all_candidate_bound_checks(self):
        value = candidate()
        result = decide_candidate(value)
        self.assertEqual(result["decision"], "ADMIT")
        self.assertEqual(result["relationship"]["status"], "admitted")
        self.assertNotIn("provider_confidence", result["relationship"])
        self.assertNotIn("verification_status", result["relationship"])

    def test_supersede_marks_only_the_explicit_conflicting_relationship(self):
        old = {
            "relationship_id": "biz-code:start-acquisition:legacy",
            "type": "implemented_by",
            "from": {"map": "business-map", "id": BUSINESS_ID},
            "to": {"map": "code-map", "id": LEGACY_CODE_ID},
            "status": "admitted",
        }
        value = candidate(supersedes=old["relationship_id"])
        result = decide_candidate(value, existing_links=[old])
        self.assertEqual(result["decision"], "SUPERSEDE")
        self.assertEqual(result["superseded_relationship"]["status"], "superseded")
        self.assertEqual(
            result["superseded_relationship"]["superseded_by"],
            value["relationship_id"],
        )

    def test_conflicting_admitted_target_is_not_silently_replaced(self):
        old = {
            "relationship_id": "biz-code:start-acquisition:legacy",
            "type": "implemented_by",
            "from": {"map": "business-map", "id": BUSINESS_ID},
            "to": {"map": "code-map", "id": LEGACY_CODE_ID},
            "status": "admitted",
        }
        result = decide_candidate(candidate(), existing_links=[old])
        self.assertEqual(result["decision"], "CONFLICT")
        self.assertEqual(result["conflicts"], [old["relationship_id"]])

    def test_stale_revision_requires_review(self):
        value = candidate(code_observation_revision="revision:stale", freshness="stale")
        result = decide_candidate(value, admission_checks=checks(value))
        self.assertEqual(result["decision"], "REVIEW_REQUIRED")
        self.assertIn("code observation is stale", result["reasons"])
        self.assertIn("candidate inputs are not current", result["reasons"])

    def test_same_name_does_not_migrate_an_unresolved_code_identity(self):
        value = candidate(
            to={"map": "code-map", "id": "symbol:MovedAcquisitionService.start"},
            matched_terms=["AcquisitionService.start", "start"],
        )
        result = decide_candidate(
            value,
            admission_checks=checks(value),
            code_ids={LEGACY_CODE_ID},
        )
        self.assertEqual(result["decision"], "REVIEW_REQUIRED")
        self.assertIn("identity is unresolved", result["reasons"])

    def test_missing_identity_is_rejected_or_left_for_review(self):
        missing_relationship = candidate(relationship_id="")
        rejected = decide_candidate(missing_relationship, admission_checks={})
        self.assertEqual(rejected["decision"], "REJECT")

        unresolved_code = candidate(
            to={"map": "code-map", "id": "symbol:UnknownService.start"}
        )
        review = decide_candidate(
            unresolved_code,
            admission_checks=checks(unresolved_code),
            code_ids={LEGACY_CODE_ID},
        )
        self.assertEqual(review["decision"], "REVIEW_REQUIRED")
        self.assertIn("identity is unresolved", review["reasons"])

    def test_missing_two_sided_evidence_requires_review(self):
        value = candidate(evidence_ids=["evidence:source-symbol"])
        bound_checks = checks(
            value,
            evidence_sides={"evidence:source-symbol": "code"},
        )
        result = decide_candidate(value, admission_checks=bound_checks)
        self.assertEqual(result["decision"], "REVIEW_REQUIRED")
        self.assertIn("business and code evidence are not both present", result["reasons"])

    def test_invalid_candidate_contract_is_rejected(self):
        value = candidate(status="admitted")
        result = decide_candidate(value, admission_checks=checks(value))
        self.assertEqual(result["decision"], "REJECT")
        self.assertIn("input is not a code-business relationship candidate", result["reasons"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
