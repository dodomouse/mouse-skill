#!/usr/bin/env python3
"""Active Provider Lock 的只读检查。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from provider_catalog import CatalogError, _reject_commands


def load_lock(path: Path | str) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not payload.get("schema_version"):
        raise CatalogError("provider lock requires schema_version")
    if not payload.get("lock_revision"):
        raise CatalogError("provider lock requires lock_revision")
    _reject_commands(payload)
    providers = payload.get("providers")
    if not isinstance(providers, list):
        raise CatalogError("provider lock providers must be an array")
    seen: set[str] = set()
    required = {
        "id", "version", "source_repository", "git_ref", "artifact_kind",
        "artifact_url_or_registry_identity", "adapter_version", "runtime_constraints",
    }
    for index, raw in enumerate(providers):
        if not isinstance(raw, dict):
            raise CatalogError(f"providers[{index}] must be an object")
        missing = sorted(required - raw.keys())
        if missing:
            raise CatalogError(f"lock providers[{index}] missing: {', '.join(missing)}")
        provider_id = str(raw["id"])
        if provider_id in seen:
            raise CatalogError(f"duplicate lock provider id: {provider_id}")
        seen.add(provider_id)
    return payload


def index_lock(payload: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(item["id"]): dict(item) for item in payload.get("providers", [])}
