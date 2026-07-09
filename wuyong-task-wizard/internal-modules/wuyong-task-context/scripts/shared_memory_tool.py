#!/usr/bin/env python3
"""Shared context pool helper for wuyong-task-context.

The pool stores metadata, summaries, manifests, and links only. Raw evidence
belongs in ARTIFACT_ROOT and is referenced through artifact_link/source_reference.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SHARED_DIR_NAME = "shared-memory"
JSONL_FILES = (
    "index.jsonl",
    "context-items.jsonl",
    "evidence-links.jsonl",
    "agent-findings.jsonl",
    "recall-requests.jsonl",
    "compression-events.jsonl",
)
RAW_FIELD_NAMES = {
    "raw",
    "raw_payload",
    "raw_output",
    "full_output",
    "full_text",
    "payload",
    "body",
    "stdout",
    "stderr",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def shared_dir(task_context_root: str | Path) -> Path:
    return Path(task_context_root) / SHARED_DIR_NAME


def read_json_arg(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        candidate = Path(value)
        value = candidate.read_text(encoding="utf-8")
        parsed = json.loads(value)
    if not isinstance(parsed, dict):
        raise ValueError("JSON payload must be an object")
    return parsed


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


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sanitize_record(record: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for key, value in record.items():
        if key in RAW_FIELD_NAMES:
            continue
        if isinstance(value, dict):
            sanitized[key] = sanitize_record(value)
        elif isinstance(value, list):
            sanitized[key] = [
                sanitize_record(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            sanitized[key] = value
    return sanitized


def stable_hash(record: dict[str, Any]) -> str:
    payload = {
        "source_type": record.get("source_type", ""),
        "content_type": record.get("content_type", ""),
        "summary": record.get("summary", ""),
        "artifact_link": record.get("artifact_link", ""),
        "source_reference": record.get("source_reference", ""),
        "evidence_refs": record.get("evidence_refs", []),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def normalize_evidence_refs(value: Any) -> list[Any]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    return [value]


def merge_evidence_refs(existing: list[Any], incoming: list[Any]) -> list[Any]:
    seen: set[str] = set()
    merged: list[Any] = []
    for item in [*existing, *incoming]:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True) if isinstance(item, (dict, list)) else str(item)
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    return merged


def append_new_evidence_links(root: Path, item_id: str, incoming_refs: list[Any]) -> int:
    if not incoming_refs:
        return 0
    links_path = root / "evidence-links.jsonl"
    links = read_jsonl(links_path)
    seen = {
        json.dumps(
            {
                "item_id": link.get("item_id", ""),
                "evidence_ref": link.get("evidence_ref"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        for link in links
    }
    appended = 0
    for ref in incoming_refs:
        key = json.dumps({"item_id": item_id, "evidence_ref": ref}, ensure_ascii=False, sort_keys=True)
        if key in seen:
            continue
        append_jsonl(
            links_path,
            {
                "type": "evidence_link",
                "item_id": item_id,
                "evidence_ref": ref,
                "created_at": now_iso(),
            },
        )
        seen.add(key)
        appended += 1
    return appended


def init_pool(task_context_root: str | Path) -> Path:
    root = shared_dir(task_context_root)
    root.mkdir(parents=True, exist_ok=True)
    for filename in JSONL_FILES:
        path = root / filename
        if not path.exists():
            path.write_text("", encoding="utf-8")
    dedupe_path = root / "dedupe-index.json"
    if not dedupe_path.exists():
        write_json(dedupe_path, {})
    for filename, content in {
        "README.md": (
            "# Shared Memory\n\n"
            "This directory is an internal shared context pool for agents in one task. "
            "It stores summaries, indexes, manifests, and links only. Raw evidence must "
            "remain in ARTIFACT_ROOT and be referenced through artifact_link or source_reference.\n"
        ),
        "hot.md": "# Shared Memory Hot Context\n\n_No hot context has been built yet._\n",
        "warm.md": "# Shared Memory Warm Context\n\n_No warm context has been built yet._\n",
    }.items():
        path = root / filename
        if not path.exists():
            path.write_text(content, encoding="utf-8")
    manifest_path = root / "cold-manifest.json"
    if not manifest_path.exists():
        write_json(manifest_path, {"type": "shared_memory_cold_manifest", "items": []})
    return root


def normalize_item(record: dict[str, Any]) -> dict[str, Any]:
    item = sanitize_record(record)
    item["evidence_refs"] = normalize_evidence_refs(item.get("evidence_refs"))
    item.setdefault("created_at", now_iso())
    item.setdefault("task_id", "")
    item.setdefault("run_id", "")
    item.setdefault("agent_id", "")
    item.setdefault("source_type", "unknown")
    item.setdefault("content_type", "unknown")
    item.setdefault("risk_level", "medium")
    item.setdefault("summary", "")
    item.setdefault("artifact_link", "")
    item.setdefault("source_reference", "")
    item.setdefault("recall_policy", "WARM")
    item.setdefault("hash", stable_hash(item))
    item.setdefault("dedupe_key", f"{item['content_type']}:{item['hash']}")
    item.setdefault("item_id", f"ctx-{item['hash'][:12]}")
    return item


def add_item(task_context_root: str | Path, item_json: str) -> dict[str, Any]:
    root = init_pool(task_context_root)
    item = normalize_item(read_json_arg(item_json))
    dedupe_path = root / "dedupe-index.json"
    dedupe = read_json(dedupe_path, {})
    items_path = root / "context-items.jsonl"
    items = read_jsonl(items_path)
    dedupe_key = str(item["dedupe_key"])

    if dedupe_key in dedupe:
        item_id = dedupe[dedupe_key]
        incoming_refs = normalize_evidence_refs(item.get("evidence_refs"))
        for existing in items:
            if existing.get("item_id") == item_id:
                existing["evidence_refs"] = merge_evidence_refs(
                    normalize_evidence_refs(existing.get("evidence_refs")),
                    incoming_refs,
                )
                existing["updated_at"] = now_iso()
                break
        write_jsonl(items_path, items)
        appended_links = append_new_evidence_links(root, str(item_id), incoming_refs)
        append_jsonl(
            root / "index.jsonl",
            {
                "type": "shared_memory_deduped",
                "item_id": item_id,
                "dedupe_key": dedupe_key,
                "merged_evidence_link_count": appended_links,
                "created_at": now_iso(),
            },
        )
        return {
            "status": "deduped",
            "item_id": item_id,
            "dedupe_key": dedupe_key,
            "merged_evidence_link_count": appended_links,
        }

    dedupe[dedupe_key] = item["item_id"]
    write_json(dedupe_path, dedupe)
    append_jsonl(items_path, item)
    append_jsonl(
        root / "index.jsonl",
        {
            "type": "shared_memory_item",
            "item_id": item["item_id"],
            "task_id": item.get("task_id", ""),
            "run_id": item.get("run_id", ""),
            "agent_id": item.get("agent_id", ""),
            "content_type": item.get("content_type", "unknown"),
            "risk_level": item.get("risk_level", "medium"),
            "artifact_link": item.get("artifact_link", ""),
            "source_reference": item.get("source_reference", ""),
            "dedupe_key": dedupe_key,
            "created_at": item["created_at"],
        },
    )
    append_new_evidence_links(root, str(item["item_id"]), normalize_evidence_refs(item.get("evidence_refs")))
    return {"status": "added", "item_id": item["item_id"], "dedupe_key": dedupe_key}


def add_finding(task_context_root: str | Path, finding_json: str) -> dict[str, Any]:
    root = init_pool(task_context_root)
    finding = sanitize_record(read_json_arg(finding_json))
    finding.setdefault("created_at", now_iso())
    finding.setdefault("finding_id", f"finding-{stable_hash(finding)[:12]}")
    dedupe_key = finding.get("dedupe_key", "")
    dedupe = read_json(root / "dedupe-index.json", {})
    if dedupe_key and dedupe_key in dedupe:
        finding["context_item_id"] = dedupe[dedupe_key]
    append_jsonl(root / "agent-findings.jsonl", finding)
    return {
        "status": "added",
        "finding_id": finding["finding_id"],
        "context_item_id": finding.get("context_item_id", ""),
    }


def add_recall_request(task_context_root: str | Path, request_json: str) -> dict[str, Any]:
    root = init_pool(task_context_root)
    request = sanitize_record(read_json_arg(request_json))
    request.setdefault("created_at", now_iso())
    request.setdefault("request_id", f"recall-{stable_hash(request)[:12]}")
    request.setdefault("status", "open")
    append_jsonl(root / "recall-requests.jsonl", request)
    return {"status": "added", "request_id": request["request_id"]}


def render_item_line(item: dict[str, Any]) -> str:
    refs = []
    if item.get("artifact_link"):
        refs.append(f"artifact={item['artifact_link']}")
    if item.get("source_reference"):
        refs.append(f"source={item['source_reference']}")
    ref_text = "; ".join(refs) if refs else "recall link missing"
    summary = str(item.get("summary") or "").strip() or "(no summary)"
    summary = " ".join(summary.split())
    if len(summary) > 240:
        summary = summary[:237].rstrip() + "..."
    return f"- `{item.get('item_id', '')}` [{item.get('content_type', 'unknown')}/{item.get('risk_level', 'medium')}] {summary} ({ref_text})"


def build_hot(task_context_root: str | Path) -> dict[str, Any]:
    root = init_pool(task_context_root)
    items = read_jsonl(root / "context-items.jsonl")
    hot_items = [
        item for item in items
        if str(item.get("recall_policy", "")).upper() == "HOT"
        or str(item.get("temperature", "")).upper() == "HOT"
    ]
    warm_items = [
        item for item in items
        if str(item.get("recall_policy", "")).upper() == "WARM"
        or str(item.get("temperature", "")).upper() == "WARM"
    ]
    root.joinpath("hot.md").write_text(
        "# Shared Memory Hot Context\n\n"
        + ("\n".join(render_item_line(item) for item in hot_items) if hot_items else "_No HOT context._")
        + "\n",
        encoding="utf-8",
    )
    root.joinpath("warm.md").write_text(
        "# Shared Memory Warm Context\n\n"
        + ("\n".join(render_item_line(item) for item in warm_items) if warm_items else "_No WARM context._")
        + "\n",
        encoding="utf-8",
    )
    return {"status": "built", "hot_count": len(hot_items), "warm_count": len(warm_items)}


def build_cold_manifest(task_context_root: str | Path) -> dict[str, Any]:
    root = init_pool(task_context_root)
    items = read_jsonl(root / "context-items.jsonl")
    manifest_items = []
    for item in items:
        manifest_items.append(
            {
                "item_id": item.get("item_id", ""),
                "task_id": item.get("task_id", ""),
                "run_id": item.get("run_id", ""),
                "agent_id": item.get("agent_id", ""),
                "source_type": item.get("source_type", ""),
                "content_type": item.get("content_type", "unknown"),
                "risk_level": item.get("risk_level", "medium"),
                "artifact_link": item.get("artifact_link", ""),
                "source_reference": item.get("source_reference", ""),
                "hash": item.get("hash", ""),
                "dedupe_key": item.get("dedupe_key", ""),
                "recall_policy": item.get("recall_policy", "WARM"),
                "evidence_refs": normalize_evidence_refs(item.get("evidence_refs")),
            }
        )
    manifest = {
        "type": "shared_memory_cold_manifest",
        "generated_at": now_iso(),
        "item_count": len(manifest_items),
        "items": manifest_items,
    }
    write_json(root / "cold-manifest.json", manifest)
    return {"status": "built", "item_count": len(manifest_items)}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Maintain TASK_CONTEXT_ROOT/shared-memory")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_root(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument("--task-context-root", required=True)

    add_root(subparsers.add_parser("init"))

    add_item_parser = subparsers.add_parser("add-item")
    add_root(add_item_parser)
    add_item_parser.add_argument("--item-json", required=True)

    finding_parser = subparsers.add_parser("add-finding")
    add_root(finding_parser)
    finding_parser.add_argument("--finding-json", required=True)

    recall_parser = subparsers.add_parser("add-recall-request")
    add_root(recall_parser)
    recall_parser.add_argument("--request-json", required=True)

    add_root(subparsers.add_parser("list-hot"))
    add_root(subparsers.add_parser("build-hot"))
    add_root(subparsers.add_parser("build-cold-manifest"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            root = init_pool(args.task_context_root)
            result = {"status": "initialized", "shared_memory": root.as_posix()}
        elif args.command == "add-item":
            result = add_item(args.task_context_root, args.item_json)
        elif args.command == "add-finding":
            result = add_finding(args.task_context_root, args.finding_json)
        elif args.command == "add-recall-request":
            result = add_recall_request(args.task_context_root, args.request_json)
        elif args.command == "build-hot":
            result = build_hot(args.task_context_root)
        elif args.command == "build-cold-manifest":
            result = build_cold_manifest(args.task_context_root)
        elif args.command == "list-hot":
            root = init_pool(args.task_context_root)
            sys.stdout.write(root.joinpath("hot.md").read_text(encoding="utf-8"))
            return 0
        else:
            raise ValueError(f"unsupported command: {args.command}")
    except Exception as exc:
        sys.stderr.write(f"shared-memory error: {exc}\n")
        return 2
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
