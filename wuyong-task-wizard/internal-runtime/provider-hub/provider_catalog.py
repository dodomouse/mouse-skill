#!/usr/bin/env python3
"""Provider Catalog 的只读加载与结构检查。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


PROVIDER_IDS = {"graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli"}
FORBIDDEN_KEYS = {
    "install_command", "shell", "pre_install_script", "post_install_script",
    "arbitrary_argv", "command", "commands",
}


class CatalogError(ValueError):
    pass


def canonical_digest(value: Any) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _reject_commands(value: Any, location: str = "$") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if str(key).lower() in FORBIDDEN_KEYS:
                raise CatalogError(f"{location}.{key}: catalog/lock cannot define executable commands")
            _reject_commands(item, f"{location}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_commands(item, f"{location}[{index}]")


def load_catalog(path: Path | str) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not payload.get("schema_version"):
        raise CatalogError("provider catalog requires schema_version")
    _reject_commands(payload)
    providers = payload.get("providers")
    if not isinstance(providers, list):
        raise CatalogError("provider catalog providers must be an array")
    seen: set[str] = set()
    required = {
        "id", "display_name", "category", "official_urls", "source_kind",
        "package_identity", "capabilities", "runtime_kind", "language_runtime",
        "minimum_runtime_version", "adapter_id",
    }
    for index, raw in enumerate(providers):
        if not isinstance(raw, dict):
            raise CatalogError(f"providers[{index}] must be an object")
        missing = sorted(required - raw.keys())
        if missing:
            raise CatalogError(f"providers[{index}] missing: {', '.join(missing)}")
        provider_id = str(raw["id"])
        if provider_id in seen:
            raise CatalogError(f"duplicate provider id: {provider_id}")
        seen.add(provider_id)
        if provider_id in PROVIDER_IDS and not raw.get("capabilities"):
            raise CatalogError(f"{provider_id}: capabilities cannot be empty")
    return payload


def index_catalog(payload: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(item["id"]): dict(item) for item in payload.get("providers", [])}
