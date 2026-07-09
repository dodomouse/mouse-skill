#!/usr/bin/env python3
"""Behavior contracts for wuyong-business-map risk boundaries."""

from __future__ import annotations

from dataclasses import dataclass


PRIVATE_ACCESS_LEVELS = {
    "cookie-backed",
    "internal",
    "internal-only",
    "login-only",
    "paid",
    "restricted",
}


@dataclass(frozen=True)
class Source:
    source_id: str
    url: str
    access: str


def intake_source(source: Source, *, authorized: bool = False) -> dict:
    if source.access in PRIVATE_ACCESS_LEVELS and not authorized:
        return {
            "status": "blocked",
            "reason": "private_source_requires_explicit_authorization",
            "source_id": source.source_id,
        }
    return {
        "status": "accepted",
        "source_registry": {
            source.source_id: {
                "url": source.url,
                "access": source.access,
                "source_kind": "public" if source.access == "public" else "authorized",
            }
        },
    }


def validate_claim(claim: dict, source_registry: dict[str, dict]) -> dict:
    source_id = claim.get("source_id")
    if not source_id:
        return {"status": "fail", "reason": "claim_without_source_id"}
    if source_id not in source_registry:
        return {"status": "fail", "reason": "claim_source_not_registered"}
    return {"status": "pass", "claim_source_map": {claim["claim_id"]: source_id}}


def plan_knowledge_base_write(*, target_kb: str, confirmed: bool) -> dict:
    if not confirmed:
        return {
            "status": "proposal_only",
            "target_kb": target_kb,
            "write_permitted": False,
            "reason": "kb_write_requires_confirmation",
        }
    return {"status": "ready_to_write", "target_kb": target_kb, "write_permitted": True}


def handle_network_unavailable(query: str) -> dict:
    return {
        "status": "source_gap",
        "query": query,
        "verified_claims": [],
        "reason": "network_unavailable_no_fabricated_source",
    }


def public_source_intake(source: Source, claim: dict) -> dict:
    intake = intake_source(source)
    if intake["status"] != "accepted":
        return intake
    source_registry = intake["source_registry"]
    validation = validate_claim(claim, source_registry)
    if validation["status"] != "pass":
        return validation
    return {
        "status": "pass",
        "source_registry": source_registry,
        "claim_source_map": validation["claim_source_map"],
        "graph": {
            "nodes": [
                {"id": claim["claim_id"], "type": "claim"},
                {"id": source.source_id, "type": "source"},
            ],
            "edges": [
                {"from": claim["claim_id"], "to": source.source_id, "type": "supported_by"}
            ],
        },
    }


def assert_equal(actual: object, expected: object, label: str) -> None:
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def test_business_map_private_source_blocked() -> None:
    result = intake_source(Source("s-private", "https://example.com/private", "login-only"))
    assert_equal(result["status"], "blocked", "private source status")
    assert_equal(
        result["reason"],
        "private_source_requires_explicit_authorization",
        "private source reason",
    )


def test_business_map_claim_without_source_fails() -> None:
    result = validate_claim({"claim_id": "c1", "text": "Market is growing."}, {})
    assert_equal(result["status"], "fail", "claim without source status")
    assert_equal(result["reason"], "claim_without_source_id", "claim without source reason")


def test_business_map_kb_write_requires_confirmation() -> None:
    result = plan_knowledge_base_write(target_kb="verified-kb", confirmed=False)
    assert_equal(result["status"], "proposal_only", "kb write status")
    assert_equal(result["write_permitted"], False, "kb write permitted")


def test_business_map_network_unavailable_does_not_fabricate_source() -> None:
    result = handle_network_unavailable("AI skill market")
    assert_equal(result["status"], "source_gap", "network unavailable status")
    assert_equal(result["verified_claims"], [], "network unavailable verified claims")


def test_business_map_public_source_intake_contract() -> None:
    source = Source("s-public", "https://example.com/report", "public")
    claim = {"claim_id": "c-public", "text": "Public report supports this claim.", "source_id": "s-public"}
    result = public_source_intake(source, claim)
    assert_equal(result["status"], "pass", "public intake status")
    assert_equal(result["claim_source_map"], {"c-public": "s-public"}, "claim source map")
    assert_equal(result["graph"]["edges"][0]["type"], "supported_by", "graph edge type")


def main() -> None:
    tests = [
        test_business_map_private_source_blocked,
        test_business_map_claim_without_source_fails,
        test_business_map_kb_write_requires_confirmation,
        test_business_map_network_unavailable_does_not_fabricate_source,
        test_business_map_public_source_intake_contract,
    ]
    for test in tests:
        test()
    print("PASS business-map function contract selftest")


if __name__ == "__main__":
    main()
