#!/usr/bin/env python3
"""Provider runtime 与短握手结果的健康汇总。"""

from __future__ import annotations

from typing import Any, Mapping


def health_record(runtime: Mapping[str, Any], receipt: Mapping[str, Any] | None = None) -> dict[str, Any]:
    identity_matches = bool(receipt and receipt.get("provider_id") == runtime.get("id") and receipt.get("provider_version") == runtime.get("active_version") and receipt.get("adapter_version") == runtime.get("adapter_version") and receipt.get("installation_id") == runtime.get("installation_id") and receipt.get("provider_source_revision") in {runtime.get("provider_source_revision"), runtime.get("source_revision")})
    checks = {
        "runtime_resolved": bool(runtime.get("executable")),
        "identity_checked": bool(runtime.get("install_receipt")),
        "handshake_identity_matches": identity_matches,
        "handshake_success": bool(receipt and receipt.get("status") == "success" and receipt.get("exit_code") == 0),
        "bounded_complete_output": bool(receipt and receipt.get("truncated") is False),
        "network_observation_honest": bool(receipt and ((receipt.get("network_policy"), receipt.get("network_observation"), receipt.get("network_enforcement_level")) in {("offline", "not-requested", "process-configuration-only"), ("allowed", "allowed-by-request", "not-enforced")})),
        "no_background_process": bool(receipt is None or not receipt.get("background_processes_started")),
    }
    return {
        "schema_version": "wuyong-provider-health/v1",
        "provider_id": runtime.get("id"),
        "provider_version": runtime.get("active_version"),
        "checks": checks,
        "status": "healthy" if all(checks.values()) else "unhealthy",
    }
