#!/usr/bin/env python3
"""Build a context load plan from TASK_CONTEXT_ROOT/shared-memory."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


MODULE_ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = MODULE_ROOT / "profiles" / "context-policy"
PROFILE_ALIASES = {
    "code-review": "codereview",
    "review": "codereview",
    "knowledge": "knowledge-build",
    "project_ref": "project-ref-analysis",
    "sonodaq": "sonodaq-analysis",
}
FORBIDDEN_RISK_LEVELS = {"high", "critical"}


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        value = json.loads(line)
        if isinstance(value, dict):
            records.append(value)
    return records


def normalize_profile_name(profile: str) -> str:
    key = profile.strip() or "default"
    return PROFILE_ALIASES.get(key, key)


def load_profile(profile: str) -> dict[str, Any]:
    name = normalize_profile_name(profile)
    path = PROFILE_DIR / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"context policy profile not found: {path}")
    data = load_json(path, {})
    if not isinstance(data, dict):
        raise ValueError(f"profile must be a JSON object: {path}")
    data.setdefault("profile_name", name)
    data["_profile_path"] = path.as_posix()
    return data


def shared_dir(task_context_root: str | Path) -> Path:
    return Path(task_context_root) / "shared-memory"


def load_items(root: Path) -> list[dict[str, Any]]:
    manifest = load_json(root / "cold-manifest.json", {})
    manifest_items = manifest.get("items") if isinstance(manifest, dict) else None
    if isinstance(manifest_items, list) and manifest_items:
        return [item for item in manifest_items if isinstance(item, dict)]
    return read_jsonl(root / "context-items.jsonl")


def as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def rule_content_types(rule: Any) -> set[str]:
    if isinstance(rule, dict):
        return set(as_list(rule.get("content_types")))
    return set(as_list(rule))


def item_ref(item: dict[str, Any]) -> str:
    return str(item.get("item_id") or item.get("dedupe_key") or item.get("source_reference") or "unknown")


def item_has_raw_link(item: dict[str, Any]) -> bool:
    return bool(item.get("artifact_link") or item.get("source_reference"))


def item_has_evidence(item: dict[str, Any]) -> bool:
    refs = item.get("evidence_refs")
    return bool(refs) or item_has_raw_link(item)


def profile_forces_recall(profile_name: str, content_type: str) -> bool:
    if profile_name == "codereview":
        return content_type in {"diff_patch", "review_evidence", "test_assertion"}
    if profile_name == "code-map":
        return content_type in {"review_evidence", "evidence_manifest"}
    if profile_name == "knowledge-build":
        return content_type in {"evidence_manifest", "review_evidence"}
    if profile_name == "project-ref-analysis":
        return content_type in {"project_specific_business_chain", "business_rule", "review_evidence"}
    if profile_name == "sonodaq-analysis":
        return content_type in {"sonodaq_business_chain", "protocol_fields", "database_schema", "business_rule"}
    return False


def build_context_load_plan(task_context_root: str | Path, profile_name: str) -> dict[str, Any]:
    profile = load_profile(profile_name)
    name = str(profile.get("profile_name", normalize_profile_name(profile_name)))
    root = shared_dir(task_context_root)
    items = load_items(root)
    warm_types = rule_content_types(profile.get("warm_context_rules"))
    forbidden_types = set(as_list(profile.get("forbidden_types")))
    evidence_required = bool(profile.get("evidence_required", True))

    hot_loaded = []
    if (root / "hot.md").exists():
        hot_loaded.append("shared-memory/hot.md")

    warm_matches = [
        item for item in items
        if str(item.get("content_type", "unknown")) in warm_types
        or str(item.get("recall_policy", "")).upper() == "WARM" and str(item.get("content_type", "unknown")) in warm_types
    ]
    warm_loaded = ["shared-memory/warm.md"] if warm_matches and (root / "warm.md").exists() else []

    cold_index_only = ["shared-memory/cold-manifest.json"] if (root / "cold-manifest.json").exists() else []
    delayed_artifacts: list[dict[str, str]] = []
    forbidden_summary_items: list[dict[str, str]] = []
    recall_available: list[dict[str, str]] = []
    recall_required_before_final: list[dict[str, str]] = []
    risk_notes: list[str] = []

    for item in items:
        ref = item_ref(item)
        content_type = str(item.get("content_type", "unknown"))
        risk_level = str(item.get("risk_level", "medium"))
        artifact = str(item.get("artifact_link", ""))
        source = str(item.get("source_reference", ""))
        if artifact or source:
            recall_available.append(
                {
                    "item_id": ref,
                    "artifact_link": artifact,
                    "source_reference": source,
                }
            )
        if risk_level in FORBIDDEN_RISK_LEVELS or content_type in forbidden_types:
            forbidden_summary_items.append(
                {
                    "item_id": ref,
                    "content_type": content_type,
                    "risk_level": risk_level,
                    "reason": "high-risk or profile-forbidden content cannot be replaced by summary",
                }
            )
            delayed_artifacts.append(
                {
                    "item_id": ref,
                    "artifact_link": artifact,
                    "source_reference": source,
                }
            )
            if not item_has_raw_link(item):
                risk_notes.append(f"{ref}: high-risk item has no artifact_link/source_reference")
        if profile_forces_recall(name, content_type) or risk_level in FORBIDDEN_RISK_LEVELS:
            recall_required_before_final.append(
                {
                    "item_id": ref,
                    "content_type": content_type,
                    "risk_level": risk_level,
                    "reason": f"{name} requires raw recall before final judgment",
                }
            )
        if evidence_required and content_type in {"evidence_manifest", "review_evidence"} and not item_has_evidence(item):
            risk_notes.append(f"{ref}: evidence-required profile item has no evidence_refs")
        if name == "code-map" and content_type == "agent_report" and not item_has_evidence(item):
            risk_notes.append(f"{ref}: code-map report needs calling-chain evidence_refs")
        if name == "knowledge-build" and content_type == "agent_report" and not item_has_evidence(item):
            risk_notes.append(f"{ref}: knowledge-build report needs claim-source-map evidence_refs")

    return {
        "profile": name,
        "profile_path": profile.get("_profile_path", ""),
        "hot_loaded": hot_loaded,
        "warm_loaded": warm_loaded,
        "cold_index_only": cold_index_only,
        "delayed_artifacts": delayed_artifacts,
        "forbidden_summary_items": forbidden_summary_items,
        "recall_available": recall_available,
        "recall_required_before_final": recall_required_before_final,
        "risk_notes": risk_notes,
        "raw_evidence_loaded": False,
        "shared_memory_root": root.as_posix(),
    }


def compact(value: Any) -> str:
    if isinstance(value, list):
        if not value:
            return "[]"
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def render_markdown(plan: dict[str, Any]) -> str:
    lines = [
        "# Context Load Plan",
        "",
        f"* profile: {plan['profile']}",
        f"* hot_loaded: {compact(plan['hot_loaded'])}",
        f"* warm_loaded: {compact(plan['warm_loaded'])}",
        f"* cold_index_only: {compact(plan['cold_index_only'])}",
        f"* delayed_artifacts: {compact(plan['delayed_artifacts'])}",
        f"* forbidden_summary_items: {compact(plan['forbidden_summary_items'])}",
        f"* recall_available: {compact(plan['recall_available'])}",
        f"* recall_required_before_final: {compact(plan['recall_required_before_final'])}",
        f"* risk_notes: {compact(plan['risk_notes'])}",
        f"* raw_evidence_loaded: {str(bool(plan['raw_evidence_loaded'])).lower()}",
    ]
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build context load plan from shared-memory")
    parser.add_argument("--task-context-root", required=True)
    parser.add_argument("--profile", default="default")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        plan = build_context_load_plan(args.task_context_root, args.profile)
    except Exception as exc:
        sys.stderr.write(f"context-load-plan error: {exc}\n")
        return 2
    if args.format == "json":
        sys.stdout.write(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write(render_markdown(plan))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
