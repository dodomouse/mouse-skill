#!/usr/bin/env python3
"""跨图候选的新鲜度传播规则。"""

from __future__ import annotations

from typing import Any, Mapping


def evaluate(observation: Mapping[str, Any], *, current_code_revision: str, current_business_revision: str = "", current_provider_version: str = "", current_adapter_version: str = "") -> dict[str, Any]:
    reasons: list[str] = []
    if str(observation.get("code_observation_revision") or "") != str(current_code_revision):
        reasons.append("code revision changed")
    if current_business_revision and str(observation.get("business_observation_revision") or "") != str(current_business_revision):
        reasons.append("business revision changed")
    if current_provider_version and observation.get("provider_version") != current_provider_version:
        reasons.append("provider version changed")
    if current_adapter_version and observation.get("adapter_version") != current_adapter_version:
        reasons.append("adapter version changed")
    unresolved = bool(observation.get("unresolved_identity"))
    if unresolved:
        reasons.append("identity unresolved")
    requested_status = str(observation.get("status") or "candidate")
    if requested_status not in {"candidate", "review_required"}:
        reasons.append("non-candidate status cannot cross the projection boundary")
    return {"freshness": "stale" if reasons else "current", "status": "review_required" if reasons else requested_status, "reasons": reasons}
