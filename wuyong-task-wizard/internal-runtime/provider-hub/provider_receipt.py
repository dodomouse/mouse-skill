#!/usr/bin/env python3
"""Provider Receipt 的确定性构造与检查。"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping


STATUSES = {"success", "failed", "timeout", "unavailable", "invalid-output"}


def stable_run_id(request: Mapping[str, Any], provider_version: str, adapter_version: str) -> str:
    seed = {"request": request, "provider_version": provider_version, "adapter_version": adapter_version}
    raw = json.dumps(seed, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return "provider-run:" + hashlib.sha256(raw).hexdigest()[:24]


def validate_receipt(receipt: Mapping[str, Any]) -> None:
    required = {"schema_version", "run_id", "provider_id", "provider_version", "provider_source_revision", "adapter_version", "installation_id", "lock_digest", "capability", "observed_revision", "workspace_fingerprint", "exit_code", "truncated", "background_processes_started", "status", "network_policy", "network_observation", "network_enforcement_level"}
    missing = sorted(required - receipt.keys())
    if missing:
        raise ValueError(f"provider receipt missing: {', '.join(missing)}")
    if receipt["schema_version"] != "wuyong-provider-receipt/v1":
        raise ValueError("unsupported provider receipt schema")
    if receipt["status"] not in STATUSES:
        raise ValueError("invalid provider receipt status")
    if receipt["status"] == "success" and receipt["exit_code"] != 0:
        raise ValueError("successful receipt requires exit_code 0")
    if receipt["background_processes_started"] and receipt["status"] == "success":
        raise ValueError("successful receipt cannot report a background provider process")
    expected_network = {"offline": ("not-requested", "process-configuration-only"), "allowed": ("allowed-by-request", "not-enforced")}
    if receipt.get("network_policy") not in expected_network or (receipt.get("network_observation"), receipt.get("network_enforcement_level")) != expected_network[receipt["network_policy"]]:
        raise ValueError("provider receipt network fields are inconsistent")


def build_receipt(*, request: Mapping[str, Any], runtime: Mapping[str, Any], adapter_version: str, exit_code: int | None, status: str, truncated: bool, run_id: str = "", artifacts: list[dict[str, Any]] | None = None, warnings: list[str] | None = None, working_tree_state: str = "observed-not-frozen", observed_revision: str = "", workspace_fingerprint: str = "", freshness: str = "unknown", background_processes_started: bool = False) -> dict[str, Any]:
    offline = request.get("network_policy") == "offline"
    receipt = {
        "schema_version": "wuyong-provider-receipt/v1",
        "run_id": run_id or stable_run_id(request, str(runtime.get("active_version") or "unknown"), adapter_version),
        "provider_id": request["provider_id"],
        "provider_version": str(runtime.get("active_version") or "unknown"),
        "provider_source_revision": str(runtime.get("provider_source_revision") or runtime.get("source_revision") or runtime.get("artifact_identity") or "unknown"),
        "adapter_version": adapter_version,
        "installation_id": str(runtime.get("installation_id") or "explicit-development-override"),
        "lock_digest": str(runtime.get("lock_digest") or "explicit-development-override"),
        "capability": request["capability"],
        "input_revision": dict(request.get("revision") or {}),
        "working_tree_state": working_tree_state,
        "observed_revision": observed_revision,
        "workspace_fingerprint": workspace_fingerprint,
        "exit_code": exit_code,
        "freshness": freshness if status == "success" else "unknown",
        "truncated": bool(truncated),
        "network_policy": request.get("network_policy"),
        "network_observation": "not-requested" if offline else "allowed-by-request",
        "network_enforcement_level": "process-configuration-only" if offline else "not-enforced",
        "background_processes_started": bool(background_processes_started),
        "artifacts": list(artifacts or []),
        "warnings": list(warnings or []),
        "status": status,
    }
    validate_receipt(receipt)
    return receipt
