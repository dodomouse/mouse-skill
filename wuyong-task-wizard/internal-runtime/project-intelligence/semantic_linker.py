#!/usr/bin/env python3
"""从候选术语和精确代码符号生成跨图候选，不执行正式采纳。"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable, Mapping

RELATIONSHIPS = {"implemented_by", "exposed_by", "orchestrated_by", "persists_to", "validated_by", "tested_by", "documented_by", "configured_by", "depends_on"}


def _tokens(value: str) -> set[str]:
    return {item for item in re.split(r"[^\w]+", value.casefold()) if len(item) > 1}


def _stable_id(business_id: str, code_id: str, relation: str) -> str:
    raw = json.dumps([business_id, code_id, relation], ensure_ascii=False, separators=(",", ":"))
    return "biz-code:" + hashlib.sha256(raw.encode()).hexdigest()[:24]


def link_candidates(business_entities: Iterable[Mapping[str, Any]], code_nodes: Iterable[Mapping[str, Any]], *, code_revision: str, provider_receipt_ids: Iterable[str] = ()) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    receipts = sorted(set(str(item) for item in provider_receipt_ids if item))
    code_records = [dict(item) for item in code_nodes]
    for business in business_entities:
        business_id = str(business.get("id") or "")
        business_tokens = _tokens(" ".join([str(business.get("label") or ""), *map(str, business.get("terms") or [])]))
        if not business_id or not business_tokens:
            continue
        for code in code_records:
            code_id = str(code.get("id") or "")
            code_tokens = _tokens(" ".join([str(code.get("label") or ""), str(code.get("locator") or "")]))
            overlap = sorted(business_tokens & code_tokens)
            if not code_id or not overlap:
                continue
            relation = str(code.get("suggested_business_relation") or "implemented_by")
            if relation not in RELATIONSHIPS:
                relation = "implemented_by"
            evidence_ids = sorted(set(map(str, [*(business.get("evidence_ids") or []), *(code.get("evidence_refs") or [])])))
            stale_reasons = []
            if business.get("freshness") != "current" or business.get("status") in {"stale", "superseded"}:
                stale_reasons.append("business entity is not current")
            if code.get("freshness") != "current" or code.get("status") in {"stale", "superseded"}:
                stale_reasons.append("code identity is not current")
            results.append({
                "relationship_id": _stable_id(business_id, code_id, relation), "type": relation,
                "from": {"map": "business-map", "id": business_id}, "to": {"map": "code-map", "id": code_id},
                "claim_id": business.get("claim_id"), "evidence_ids": evidence_ids,
                "provider_receipt_ids": receipts, "matched_terms": overlap,
                "status": "review_required", "confidence": "possible",
                "freshness": "stale" if stale_reasons else "current",
                "freshness_reasons": stale_reasons,
                "business_observation_revision": business.get("revision"),
                "code_observation_revision": code_revision,
            })
    return results
