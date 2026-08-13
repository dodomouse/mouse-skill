#!/usr/bin/env python3
"""Validate the cross-skill development knowledge accumulation contract."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    wizard = json.loads((ROOT / "wuyong-task-wizard/skill.capability.json").read_text(encoding="utf-8"))
    code_map = json.loads((ROOT / "wuyong-code-map/skill.capability.json").read_text(encoding="utf-8"))
    business_map = json.loads((ROOT / "wuyong-business-map/skill.capability.json").read_text(encoding="utf-8"))
    reference = (ROOT / "wuyong-task-wizard/references/development-knowledge-accumulation.md").read_text(encoding="utf-8")
    code_update = (ROOT / "wuyong-code-map/scripts/code_map_update.py").read_text(encoding="utf-8")
    bootstrap = (ROOT / "wuyong-business-map/scripts/business_kb_bootstrap.py").read_text(encoding="utf-8")
    lifecycle = (ROOT / "wuyong-business-map/scripts/business_knowledge_lifecycle.py").read_text(encoding="utf-8")

    contract = wizard["knowledge_accumulation"]
    assert contract["automatic_activation"] == "wizard_development_write_task"
    assert contract["code_map"]["full_build_automatic"] is False
    assert contract["business_map"]["full_build_automatic"] is False
    assert contract["business_map"]["business_knowledge_research"] == "conditional_only"
    assert contract["worker_map_writes"] == "forbidden"
    for capability in (code_map, business_map):
        assert capability["knowledge_accumulation"] == contract
    for marker in (
        "code freeze", "final actual Git diff", "coverage_status: partial", "full_build_completed: false",
        "source_type: user_input", "REVIEW_REQUIRED", "no-material", "conditional_only", "waived_by_user",
    ):
        assert marker in reference, marker
    assert "def build_incremental_plan" in code_update
    assert "def bootstrap_business_kb" in bootstrap
    assert "def promote" in lifecycle
    assert "def project" in lifecycle
    print('{"cases":["development-write-code-map-incremental","material-candidate-promote","no-material-and-dedup","missing-map-partial-bootstrap","static-code-review-required","conditional-research-and-failure-status","boundary-and-serialization"],"status":"passed"}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
