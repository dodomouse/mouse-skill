#!/usr/bin/env python3
"""Build and validate the canonical minimal resume bootstrap policy."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "wuyong-resume-load-plan/v2"
BOOTSTRAP_EVIDENCE = [
    "canonical_snapshot",
    "workflow_state_binding",
    "workspace_drift",
    "lease_state",
    "artifact_links_manifest",
]
FORBIDDEN_INLINE_LOADS = [
    "raw logs",
    "screenshots",
    "trace payloads",
    "terminal transcript",
    "secret material",
    "large binary artifacts",
    "full history",
    "all skill documents",
]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_plan(snapshot: dict[str, Any], links: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "task_id": str(snapshot.get("task_id") or ""),
        "workflow_id": str(snapshot.get("workflow_id") or ""),
        "resume_bootstrap": "minimal",
        "bootstrap_evidence": list(BOOTSTRAP_EVIDENCE),
        "artifact_links": list(links.get("artifact_links") or []),
        "raw_evidence_loaded_by_link_only": True,
        "load_additional_context_on_demand": True,
        "full_history_default": False,
        "all_skill_documents_default": False,
        "forbidden_inline_loads": list(FORBIDDEN_INLINE_LOADS),
    }


def validate_plan(plan: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    exact = {
        "schema_version": SCHEMA_VERSION,
        "resume_bootstrap": "minimal",
        "raw_evidence_loaded_by_link_only": True,
        "load_additional_context_on_demand": True,
        "full_history_default": False,
        "all_skill_documents_default": False,
    }
    for key, expected in exact.items():
        if plan.get(key) != expected:
            problems.append(f"{key} must be {expected!r}")
    if plan.get("bootstrap_evidence") != BOOTSTRAP_EVIDENCE:
        problems.append("bootstrap_evidence must match the canonical minimal order")
    if not isinstance(plan.get("artifact_links"), list):
        problems.append("artifact_links must be a list")
    forbidden = " ".join(str(item) for item in plan.get("forbidden_inline_loads") or [])
    for marker in FORBIDDEN_INLINE_LOADS:
        if marker not in forbidden:
            problems.append(f"forbidden_inline_loads missing {marker}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--snapshot-metadata", required=True)
    build.add_argument("--artifact-links", required=True)
    validate = sub.add_parser("validate")
    validate.add_argument("--plan", required=True)
    args = parser.parse_args(argv)
    if args.command == "build":
        plan = build_plan(read_json(Path(args.snapshot_metadata)), read_json(Path(args.artifact_links)))
        print(json.dumps({"status": "PASS", "resume_load_plan": plan}, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    payload = read_json(Path(args.plan))
    plan = payload.get("resume_load_plan", payload) if isinstance(payload, dict) else {}
    problems = validate_plan(plan)
    print(json.dumps({"status": "FAIL" if problems else "PASS", "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
