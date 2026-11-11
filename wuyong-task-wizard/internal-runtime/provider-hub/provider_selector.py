#!/usr/bin/env python3
"""根据能力选择一个主要 Provider 和至多一个结构交叉检查 Provider。"""

from __future__ import annotations

from typing import Any, Mapping


SELECTIONS = {
    "browser-fetch": ("moli", None),
    "browser-cdp": ("moli", None),
    "multi-source-graph": ("graphify", "codegraph"),
    "code-extraction": ("graphify", "codegraph"),
    "document-extraction": ("graphify", None),
    "precise-code-navigation": ("codegraph", None),
    "diff-impact": ("code-review-graph", "codegraph"),
    "targeted-bug": ("codegraph", None),
    "diagram": ("archify", None),
    "architecture-delta": ("archify", None),
}


def select(capability: str, available: Mapping[str, Any]) -> dict[str, Any]:
    if capability not in SELECTIONS:
        return {"status": "unavailable", "capability": capability, "reason": "unsupported capability"}
    primary, secondary = SELECTIONS[capability]
    if primary not in available:
        fallback = "builtin-code-map" if capability in {"precise-code-navigation", "code-extraction", "multi-source-graph"} else None
        return {"status": "degraded" if fallback else "unavailable", "capability": capability, "primary": fallback, "secondary": None, "missing": [primary]}
    return {"status": "selected", "capability": capability, "primary": primary, "secondary": secondary if secondary in available else None, "missing": [] if not secondary or secondary in available else [secondary]}
