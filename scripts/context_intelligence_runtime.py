#!/usr/bin/env python3
"""Runtime glue for aiskill context intelligence.

This helper is internal to wuyong-task-wizard flows. It initializes shared
memory, builds load plans, and summarizes closeout metadata without reading raw
artifact bodies.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
INTERNAL_MODULES = ROOT / "wuyong-task-wizard" / "internal-modules"
IMPORT_DIRS = (
    ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts",
    INTERNAL_MODULES / "wuyong-context-budgeter" / "scripts",
    INTERNAL_MODULES / "wuyong-evidence-guardian" / "scripts",
    INTERNAL_MODULES / "wuyong-correction-memory" / "scripts",
)
for import_dir in IMPORT_DIRS:
    if str(import_dir) not in sys.path:
        sys.path.insert(0, str(import_dir))

import context_correction_proposal  # noqa: E402
import context_load_plan  # noqa: E402
import evidence_compression_gate  # noqa: E402
import shared_memory_tool  # noqa: E402


OPEN_RECALL_STATUSES = {"", "open", "pending", "requested", "needs_recall"}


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


def compact(value: Any) -> str:
    if value in (None, "", [], {}):
        return "[]"
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def shared_paths(task_context_root: str | Path) -> dict[str, str]:
    root = shared_memory_tool.shared_dir(task_context_root)
    return {
        "shared_memory_root": str(root),
        "hot_md": str(root / "hot.md"),
        "warm_md": str(root / "warm.md"),
        "cold_manifest": str(root / "cold-manifest.json"),
        "agent_findings": str(root / "agent-findings.jsonl"),
        "recall_requests": str(root / "recall-requests.jsonl"),
        "dedupe_index": str(root / "dedupe-index.json"),
        "compression_events": str(root / "compression-events.jsonl"),
    }


def ensure_shared_memory(task_context_root: str | Path) -> dict[str, Any]:
    root = shared_memory_tool.init_pool(task_context_root)
    hot = shared_memory_tool.build_hot(task_context_root)
    cold = shared_memory_tool.build_cold_manifest(task_context_root)
    return {
        "status": "ready",
        "shared_memory_root": str(root),
        "hot_status": hot,
        "cold_manifest_status": cold,
    }


def pending_recall_requests(task_context_root: str | Path) -> list[dict[str, Any]]:
    root = shared_memory_tool.shared_dir(task_context_root)
    requests = read_jsonl(root / "recall-requests.jsonl")
    return [
        item
        for item in requests
        if str(item.get("status", "open")).strip().lower() in OPEN_RECALL_STATUSES
    ]


def build_preflight(task_context_root: str | Path, profile: str) -> dict[str, Any]:
    shared_status = ensure_shared_memory(task_context_root)
    plan = context_load_plan.build_context_load_plan(task_context_root, profile)
    paths = shared_paths(task_context_root)
    pending_recalls = pending_recall_requests(task_context_root)
    return {
        "type": "context_intelligence_preflight",
        "status": "ready",
        "profile": plan["profile"],
        "shared_memory": {
            "exists": Path(paths["shared_memory_root"]).exists(),
            "root": paths["shared_memory_root"],
            "hot_md": paths["hot_md"],
            "warm_md": paths["warm_md"],
            "cold_manifest": paths["cold_manifest"],
            "pending_recall_requests": len(pending_recalls),
        },
        "shared_memory_status": shared_status,
        "context_load_plan": plan,
        "forbidden_summary_items": plan.get("forbidden_summary_items", []),
        "recall_required_before_final": plan.get("recall_required_before_final", []),
        "pending_recall_requests": pending_recalls,
        "raw_evidence_loaded": False,
    }


def build_agent_start(task_context_root: str | Path, profile: str, agent_id: str) -> dict[str, Any]:
    preflight = build_preflight(task_context_root, profile)
    paths = shared_paths(task_context_root)
    dedupe = load_json(Path(paths["dedupe_index"]), {})
    hot_text = Path(paths["hot_md"]).read_text(encoding="utf-8") if Path(paths["hot_md"]).exists() else ""
    return {
        "type": "context_intelligence_agent_start",
        "status": "ready",
        "agent_id": agent_id,
        "profile": preflight["profile"],
        "shared_memory_paths": paths,
        "hot_context": hot_text,
        "loaded_context": ["shared-memory/hot.md"],
        "dedupe_keys": sorted(str(key) for key in dedupe.keys()),
        "forbidden_summary_items": preflight["forbidden_summary_items"],
        "recall_required_before_final": preflight["recall_required_before_final"],
        "worker_rules": [
            "Do not reload contexts whose dedupe_key is already listed unless raw recall is required.",
            "Write findings to shared-memory/agent-findings.jsonl.",
            "Write recall requests to shared-memory/recall-requests.jsonl when raw details are needed.",
            "High-risk evidence must use artifact_link/source_reference and must not be replaced by summary-only claims.",
        ],
        "raw_evidence_loaded": False,
    }


def count_compression_events(task_context_root: str | Path) -> dict[str, int]:
    root = shared_memory_tool.shared_dir(task_context_root)
    events = read_jsonl(root / "compression-events.jsonl")
    counts = {
        "total": len(events),
        "compressed": 0,
        "indexed_without_compression": 0,
        "preserved_due_to_risk": 0,
        "preserved_due_to_error": 0,
        "uncovered_big_output": 0,
    }
    for event in events:
        status = str(event.get("compression_status") or event.get("status") or event.get("event_type") or "")
        if status in counts:
            counts[status] += 1
        if event.get("uncovered_big_output") is True:
            counts["uncovered_big_output"] += 1
    return counts


def build_shared_memory_summary(task_context_root: str | Path) -> dict[str, Any]:
    root = shared_memory_tool.shared_dir(task_context_root)
    items = read_jsonl(root / "context-items.jsonl")
    findings = read_jsonl(root / "agent-findings.jsonl")
    requests = read_jsonl(root / "recall-requests.jsonl")
    index = read_jsonl(root / "index.jsonl")
    conflicts = [item for item in findings if item.get("conflict")]
    return {
        "context_item_count": len(items),
        "agent_finding_count": len(findings),
        "dedupe_hit_count": sum(1 for item in index if item.get("type") == "shared_memory_deduped"),
        "recall_request_count": len(requests),
        "open_recall_request_count": len(pending_recall_requests(task_context_root)),
        "conflict_count": len(conflicts),
    }


def correction_summary(task_context_root: str | Path) -> dict[str, Any]:
    args = argparse.Namespace(task_context_root=str(task_context_root))
    return context_correction_proposal.summarize(args)


def gate_claims(claims_file: str) -> dict[str, Any]:
    if not claims_file:
        return {
            "passed": True,
            "missing_raw_evidence": [],
            "summary_only_risk": [],
            "forbidden_compression_violation": [],
            "recall_required_before_final": [],
            "affected_claims": [],
            "status": "not_needed",
        }
    path = Path(claims_file)
    claims = evidence_compression_gate.load_claims(path)
    result = evidence_compression_gate.evaluate(claims)
    result["status"] = "passed" if result["passed"] else "failed"
    result["claims_file"] = str(path)
    return result


def completion_decision(gate: dict[str, Any], shared_summary: dict[str, Any]) -> dict[str, str]:
    if not gate.get("passed", True):
        return {
            "decision": "blocked",
            "reason": "Evidence Compression Gate failed; high-risk or missing raw evidence must be resolved.",
        }
    if int(shared_summary.get("open_recall_request_count", 0)) > 0:
        return {
            "decision": "partial",
            "reason": "open recall requests remain before final high-risk judgment",
        }
    return {"decision": "completed", "reason": "context intelligence checks passed"}


def build_closeout(
    task_context_root: str | Path,
    *,
    context_root: str = "",
    artifact_root: str = "",
    claims_file: str = "",
) -> dict[str, Any]:
    ensure_shared_memory(task_context_root)
    compression = count_compression_events(task_context_root)
    shared = build_shared_memory_summary(task_context_root)
    gate = gate_claims(claims_file)
    corrections = correction_summary(task_context_root)
    decision = completion_decision(gate, shared)
    return {
        "type": "context_intelligence_closeout",
        "task_context_root": str(task_context_root),
        "context_root": context_root,
        "artifact_root": artifact_root,
        "compression_summary": compression,
        "shared_memory_summary": shared,
        "evidence_compression_gate": gate,
        "recall_status": {
            "open_recall_request_count": shared["open_recall_request_count"],
            "recall_required_before_final": gate.get("recall_required_before_final", []),
        },
        "correction_proposals": corrections,
        "completion_decision": decision,
        "raw_evidence_loaded": False,
    }


def render_preflight_markdown(result: dict[str, Any]) -> str:
    shared = result["shared_memory"]
    plan = result["context_load_plan"]
    return "\n".join(
        [
            "# Context Intelligence Preflight",
            "",
            f"* status: {result['status']}",
            f"* profile: {result['profile']}",
            f"* shared_memory_exists: {str(bool(shared['exists'])).lower()}",
            f"* shared_memory_root: {shared['root']}",
            f"* hot_loaded: {compact(plan.get('hot_loaded', []))}",
            f"* warm_loaded: {compact(plan.get('warm_loaded', []))}",
            f"* cold_index_only: {compact(plan.get('cold_index_only', []))}",
            f"* forbidden_summary_items: {compact(result.get('forbidden_summary_items', []))}",
            f"* recall_required_before_final: {compact(result.get('recall_required_before_final', []))}",
            f"* pending_recall_requests: {shared['pending_recall_requests']}",
            f"* raw_evidence_loaded: {str(bool(result['raw_evidence_loaded'])).lower()}",
        ]
    ) + "\n"


def render_agent_start_markdown(result: dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Context Intelligence Agent Start",
            "",
            f"* status: {result['status']}",
            f"* agent_id: {result['agent_id']}",
            f"* profile: {result['profile']}",
            f"* hot_context_path: {result['shared_memory_paths']['hot_md']}",
            f"* dedupe_keys: {compact(result['dedupe_keys'])}",
            f"* forbidden_summary_items: {compact(result['forbidden_summary_items'])}",
            f"* recall_required_before_final: {compact(result['recall_required_before_final'])}",
            f"* raw_evidence_loaded: {str(bool(result['raw_evidence_loaded'])).lower()}",
        ]
    ) + "\n"


def render_closeout_markdown(result: dict[str, Any]) -> str:
    gate = result["evidence_compression_gate"]
    decision = result["completion_decision"]
    return "\n".join(
        [
            "# Context Intelligence Closeout",
            "",
            "## Compression Summary",
            compact(result["compression_summary"]),
            "",
            "## Shared Memory Summary",
            compact(result["shared_memory_summary"]),
            "",
            "## Evidence Compression Gate",
            f"* passed: {str(bool(gate.get('passed', True))).lower()}",
            f"* missing_raw_evidence: {compact(gate.get('missing_raw_evidence', []))}",
            f"* summary_only_risk: {compact(gate.get('summary_only_risk', []))}",
            f"* forbidden_compression_violation: {compact(gate.get('forbidden_compression_violation', []))}",
            f"* recall_required_before_final: {compact(gate.get('recall_required_before_final', []))}",
            f"* affected_claims: {compact(gate.get('affected_claims', []))}",
            "",
            "## Recall Status",
            compact(result["recall_status"]),
            "",
            "## Correction Proposals",
            compact(result["correction_proposals"]),
            "",
            "## Completion Decision",
            f"* decision: {decision['decision']}",
            f"* reason: {decision['reason']}",
        ]
    ) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Internal context intelligence runtime helper")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument("--task-context-root", required=True)
        subparser.add_argument("--format", choices=("markdown", "json"), default="markdown")

    preflight = sub.add_parser("preflight")
    add_common(preflight)
    preflight.add_argument("--profile", default="default")

    agent_start = sub.add_parser("agent-start")
    add_common(agent_start)
    agent_start.add_argument("--profile", default="default")
    agent_start.add_argument("--agent-id", default="")

    closeout = sub.add_parser("closeout")
    add_common(closeout)
    closeout.add_argument("--context-root", default="")
    closeout.add_argument("--artifact-root", default="")
    closeout.add_argument("--claims-file", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "preflight":
        result = build_preflight(args.task_context_root, args.profile)
        text = render_preflight_markdown(result)
    elif args.command == "agent-start":
        result = build_agent_start(args.task_context_root, args.profile, args.agent_id)
        text = render_agent_start_markdown(result)
    elif args.command == "closeout":
        result = build_closeout(
            args.task_context_root,
            context_root=args.context_root,
            artifact_root=args.artifact_root,
            claims_file=args.claims_file,
        )
        text = render_closeout_markdown(result)
    else:
        raise AssertionError(args.command)

    if args.format == "json":
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
