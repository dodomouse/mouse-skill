#!/usr/bin/env python3
"""Business Map 对代码—业务关系候选执行唯一的正式采纳判断。"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

DECISIONS = {"ADMIT", "SUPERSEDE", "CONFLICT", "REVIEW_REQUIRED", "REJECT"}
RELATIONSHIPS = {"implemented_by", "exposed_by", "orchestrated_by", "persists_to", "validated_by", "tested_by", "documented_by", "configured_by", "depends_on"}
CANDIDATE_FIELDS = {"relationship_id", "type", "from", "to", "claim_id", "evidence_ids", "provider_receipt_ids", "matched_terms", "status", "confidence", "freshness", "freshness_reasons", "business_observation_revision", "code_observation_revision", "provider_confidence", "verification_status", "wuyong_status", "provider_raw_status", "provider_raw_verification_status", "provider_raw_freshness", "provider_raw_confidence", "provider_raw_risk_score", "supersedes"}


def candidate_digest(candidate: Mapping[str, Any]) -> str:
    bound = dict(candidate)
    for key in ("evidence_ids", "provider_receipt_ids", "matched_terms", "freshness_reasons"):
        if isinstance(bound.get(key), list):
            bound[key] = sorted({str(item) for item in bound[key] if item})
    encoded = json.dumps(bound, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def decide(candidate: Mapping[str, Any], *, current_code_revision: str, known_business_ids: set[str], known_code_ids: set[str], existing_links: Iterable[Mapping[str, Any]] = (), admission_checks: Mapping[str, Any] | None = None) -> dict[str, Any]:
    reasons: list[str] = []
    checks = dict(admission_checks or {})
    relationship_id = str(candidate.get("relationship_id") or "")
    relation = str(candidate.get("type") or "")
    business_id = str((candidate.get("from") or {}).get("id") or "")
    code_id = str((candidate.get("to") or {}).get("id") or "")
    unknown_fields = set(candidate) - CANDIDATE_FIELDS
    if unknown_fields:
        return {"decision": "REJECT", "reasons": [f"unknown candidate fields: {', '.join(sorted(unknown_fields))}"]}
    if not relationship_id:
        return {"decision": "REJECT", "reasons": ["relationship identity is missing"]}
    if candidate.get("status") not in {"candidate", "review_required"}:
        return {"decision": "REJECT", "reasons": ["input is not a code-business relationship candidate"]}
    if relation not in RELATIONSHIPS:
        return {"decision": "REJECT", "reasons": ["unsupported relationship type"]}
    if (candidate.get("from") or {}).get("map") != "business-map" or (candidate.get("to") or {}).get("map") != "code-map":
        return {"decision": "REJECT", "reasons": ["invalid relationship direction"]}
    if business_id not in known_business_ids or code_id not in known_code_ids:
        reasons.append("identity is unresolved")
    if candidate.get("code_observation_revision") != current_code_revision:
        reasons.append("code observation is stale")
    if candidate.get("freshness") != "current" or candidate.get("status") == "stale":
        reasons.append("candidate inputs are not current")
    if candidate.get("verification_status") in {"verified", "reproduced"}:
        reasons.append("candidate cannot assert an authority-owned verification status")
    if not candidate.get("claim_id"):
        reasons.append("claim is missing")
    evidence = {str(item) for item in candidate.get("evidence_ids", []) if item}
    if len(evidence) < 2:
        reasons.append("business and code evidence are not both present")
    results = checks.get("results") if isinstance(checks.get("results"), Mapping) else {}
    manual_review = bool(checks.get("manual_review_completed"))
    if candidate.get("provider_confidence") and not manual_review:
        reasons.append("provider confidence cannot authorize adoption")
    existing = [dict(item) for item in existing_links]
    identity_collisions = [item for item in existing if str(item.get("relationship_id") or "") == relationship_id and any(item.get(key) != candidate.get(key) for key in ("type", "from", "to"))]
    if identity_collisions:
        return {"decision": "CONFLICT", "reasons": ["relationship identity is already bound to different endpoints or semantics"], "conflicts": [relationship_id]}
    conflicts = [item for item in existing if item.get("status") == "admitted" and item.get("from") == candidate.get("from") and item.get("type") == relation and item.get("to") != candidate.get("to")]
    supersedes = str(candidate.get("supersedes") or "")
    conflict_ids = {str(item.get("relationship_id") or "") for item in conflicts}
    if conflicts and (not supersedes or supersedes not in conflict_ids):
        return {"decision": "CONFLICT", "reasons": ["an admitted relationship targets a different code identity"], "conflicts": [item.get("relationship_id") for item in conflicts]}
    if reasons:
        return {"decision": "REVIEW_REQUIRED", "reasons": reasons, "status": "review_required"}
    if checks.get("schema_version") != "wuyong-code-business-admission-checks/v1":
        return {"decision": "REVIEW_REQUIRED", "reasons": ["admission check schema is missing or unsupported"], "status": "review_required"}
    if checks.get("relationship_id") != candidate.get("relationship_id") or checks.get("code_revision") != current_code_revision or checks.get("candidate_digest") != candidate_digest(candidate):
        return {"decision": "REVIEW_REQUIRED", "reasons": ["admission checks are not bound to this exact candidate and code revision"], "status": "review_required"}
    required_checks = {"identity", "ontology", "source", "conflict", "evidence"}
    if not all(results.get(name) == "pass" for name in required_checks) or not manual_review:
        return {"decision": "REVIEW_REQUIRED", "reasons": ["required admission checks are incomplete"], "status": "review_required"}
    evidence_sides = checks.get("evidence_sides") if isinstance(checks.get("evidence_sides"), Mapping) else {}
    if set(evidence_sides) != evidence or {str(value) for value in evidence_sides.values()} != {"business", "code"}:
        return {"decision": "REVIEW_REQUIRED", "reasons": ["business and code evidence bindings are incomplete"], "status": "review_required"}
    if supersedes and supersedes not in conflict_ids:
        return {"decision": "REVIEW_REQUIRED", "reasons": ["superseded relationship is not the conflicting relationship for this business entity and relation"], "status": "review_required"}
    forbidden_candidate_fields = {"status", "freshness", "verification_status", "confidence", "provider_confidence", "wuyong_status", "provider_raw_status", "provider_raw_verification_status", "provider_raw_freshness"}
    relationship = {key: value for key, value in candidate.items() if key not in forbidden_candidate_fields}
    relationship.update({"status": "admitted", "freshness": "current", "admission_decision": "SUPERSEDE" if supersedes else "ADMIT"})
    result = {"decision": "SUPERSEDE" if supersedes else "ADMIT", "reasons": [], "status": "admitted", "relationship": relationship}
    if supersedes:
        old = next(item for item in conflicts if item.get("relationship_id") == supersedes)
        result["superseded_relationship"] = {**old, "status": "superseded", "superseded_by": candidate.get("relationship_id")}
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--current-code-revision", required=True)
    parser.add_argument("--business-id", action="append", default=[])
    parser.add_argument("--code-id", action="append", default=[])
    parser.add_argument("--existing-links")
    parser.add_argument("--checks")
    args = parser.parse_args()
    try:
        candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
        existing = json.loads(Path(args.existing_links).read_text(encoding="utf-8")) if args.existing_links else []
        checks = json.loads(Path(args.checks).read_text(encoding="utf-8")) if args.checks else {}
        print(json.dumps(decide(candidate, current_code_revision=args.current_code_revision, known_business_ids=set(args.business_id), known_code_ids=set(args.code_id), existing_links=existing, admission_checks=checks), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"decision": "REJECT", "reasons": [str(exc)]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
