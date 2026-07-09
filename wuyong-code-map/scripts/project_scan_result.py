#!/usr/bin/env python3
"""Build an authorization-gated project scan result for wuyong-code-map.

This CLI is intentionally conservative:
- no authorization means no source read;
- no_touch paths are excluded before content extraction;
- only static, unverified candidates are emitted;
- no project commands, dependency installs, network calls, or .code-map writes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from extract_structure import dump_json, empty_candidates, extract_file_structure, is_relative_to, normalize_path
from project_scan_plan import (
    DEFAULT_EXCLUDES,
    PLANNED_INDEXES,
    build_authorization,
    classify_inventory,
    collect_files,
    detect_test_coverage_candidates,
    public_auth,
)


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def empty_inventory() -> dict[str, list[str]]:
    return {"files": [], "governance_files": [], "manifest_files": [], "source_files": [], "test_files": []}


def empty_structure_index() -> dict[str, list[dict[str, Any]]]:
    return {
        "imports": [],
        "classes": [],
        "functions": [],
        "methods": [],
        "db_tables": [],
        "tests": [],
    }


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_metadata(files: list[Path], project_root: Path) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    for path in sorted(files):
        rel = normalize_path(path.relative_to(project_root))
        try:
            stat = path.stat()
            fingerprint = file_sha256(path)
        except OSError:
            continue
        rows.append(
            {
                "path": rel,
                "size_bytes": stat.st_size,
                "fingerprint_sha256": fingerprint,
                "evidence_id": f"证据:file-fingerprint:{fingerprint[:16]}",
            }
        )
    aggregate = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest() if rows else ""
    return rows, aggregate


def append_unique(target: list[dict[str, Any]], item: dict[str, Any]) -> None:
    key = json.dumps(item, ensure_ascii=False, sort_keys=True)
    for existing in target:
        if json.dumps(existing, ensure_ascii=False, sort_keys=True) == key:
            return
    target.append(item)


def aggregate_file_results(file_results: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    candidates = empty_candidates()
    structure = empty_structure_index()
    for file_result in file_results:
        for key, values in file_result.get("candidates", {}).items():
            if key not in candidates:
                candidates[key] = []
            for item in values:
                if isinstance(item, dict):
                    append_unique(candidates[key], item)
        for key, values in file_result.get("structure", {}).items():
            if key not in structure:
                structure[key] = []
            for item in values:
                if isinstance(item, dict):
                    append_unique(structure[key], item)
    return candidates, structure


def add_test_coverage_candidates(candidates: dict[str, list[dict[str, Any]]], files: list[Path], project_root: Path) -> None:
    for item in detect_test_coverage_candidates(files, project_root):
        append_unique(candidates.setdefault("test_coverage", []), item)


def auth_allows_read(auth: dict[str, Any], project_root: Path) -> tuple[bool, list[str], list[str]]:
    blocked: list[str] = []
    next_actions: list[str] = []
    level = str(auth.get("level") or "none")
    if level == "none":
        blocked.append("未提供读取授权，未读取项目文件内容。")
        next_actions.append("提供 read_only_authorized 授权文件或明确 allowed_paths 后再生成 scan result。")
    elif level == "dry_run_only" and "synthetic-project" not in normalize_path(project_root):
        blocked.append("dry_run_only 只能用于 synthetic fixture，未读取真实项目。")
        next_actions.append("真实项目需要 read_only_authorized 授权。")
    return not blocked, blocked, next_actions


def build_scan_result(args: argparse.Namespace) -> dict[str, Any]:
    project_root = Path(args.project_root).resolve()
    auth, auth_warnings = build_authorization(args, project_root)
    risks = list(auth_warnings)
    blocked_reasons: list[str] = []
    next_actions: list[str] = []
    inventory = empty_inventory()
    file_results: list[dict[str, Any]] = []
    candidates = empty_candidates()
    structure = empty_structure_index()

    if not project_root.is_dir():
        return {
            "status": "failed",
            "project_root": str(project_root),
            "authorization": public_auth(auth),
            "fingerprint": "",
            "files": [],
            "inventory": inventory,
            "files_read": [],
            "files_skipped": [],
            "structure": structure,
            "candidates": candidates,
            "planned_indexes": PLANNED_INDEXES,
            "risks": risks,
            "blocked_reasons": [f"项目根目录不存在: {project_root}"],
            "next_actions": ["请提供有效项目根目录。"],
        }

    allowed_to_read, read_blocks, read_actions = auth_allows_read(auth, project_root)
    blocked_reasons.extend(read_blocks)
    next_actions.extend(read_actions)
    if not allowed_to_read:
        return {
            "status": "blocked",
            "project_root": str(project_root),
            "authorization": public_auth(auth),
            "fingerprint": "",
            "files": [],
            "inventory": inventory,
            "files_read": [],
            "files_skipped": [],
            "structure": structure,
            "candidates": candidates,
            "planned_indexes": PLANNED_INDEXES,
            "risks": risks,
            "blocked_reasons": blocked_reasons,
            "next_actions": next_actions,
        }

    files = collect_files(project_root, auth["_allowed_path_objects"], set(auth["exclude_paths"]), auth["_no_touch_path_objects"], risks)
    inventory = classify_inventory(files, project_root)
    files_metadata, aggregate_fingerprint = file_metadata(files, project_root)
    for path in files:
        file_result = extract_file_structure(path, project_root, auth["_no_touch_path_objects"], max_bytes=args.max_bytes)
        file_results.append(file_result)

    candidates, structure = aggregate_file_results(file_results)
    add_test_coverage_candidates(candidates, [path for path in files if is_relative_to(path, project_root)], project_root)
    files_read = [item["file"] for item in file_results if item.get("status") == "read"]
    files_skipped = [
        {"file": item.get("file"), "status": item.get("status"), "blocked_reasons": item.get("blocked_reasons", [])}
        for item in file_results
        if item.get("status") != "read"
    ]
    next_actions.append("scan result 只包含静态候选；所有结构、节点和测试覆盖关系仍需人工或运行证据确认。")

    return {
        "status": "read_only_ready",
        "project_root": str(project_root),
        "authorization": public_auth(auth),
        "fingerprint": aggregate_fingerprint,
        "files": files_metadata,
        "inventory": inventory,
        "files_read": files_read,
        "files_skipped": files_skipped,
        "structure": structure,
        "candidates": candidates,
        "planned_indexes": PLANNED_INDEXES,
        "risks": risks,
        "blocked_reasons": blocked_reasons,
        "next_actions": next_actions,
    }


def print_markdown(result: dict[str, Any]) -> None:
    print("# 项目扫描结果\n")
    print(f"- status: {result.get('status', '')}")
    print(f"- project_root: {result.get('project_root', '')}")
    print(f"- files_read: {len(result.get('files_read', []))}")
    print(f"- files_skipped: {len(result.get('files_skipped', []))}")
    print("\n## 阻塞项")
    blocked = result.get("blocked_reasons", [])
    if blocked:
        for item in blocked:
            print(f"- {item}")
    else:
        print("无")
    print("\n## 候选计数")
    for key, values in result.get("candidates", {}).items():
        print(f"- {key}: {len(values)}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build an authorization-gated static project scan result")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--authorization")
    parser.add_argument("--allowed-path", action="append", default=[])
    parser.add_argument("--exclude-path", action="append", default=[])
    parser.add_argument("--no-touch-path", action="append", default=[])
    parser.add_argument("--write-authorized", action="store_true")
    parser.add_argument("--max-bytes", type=int, default=200_000)
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        result = build_scan_result(args)
    except Exception as exc:
        result = {
            "status": "failed",
            "project_root": args.project_root,
            "authorization": {"level": "none", "allowed_paths": [], "exclude_paths": DEFAULT_EXCLUDES, "no_touch_paths": [], "write_authorized": False},
            "fingerprint": "",
            "files": [],
            "inventory": empty_inventory(),
            "files_read": [],
            "files_skipped": [],
            "structure": empty_structure_index(),
            "candidates": empty_candidates(),
            "planned_indexes": PLANNED_INDEXES,
            "risks": [],
            "blocked_reasons": [f"{type(exc).__name__}: {exc}"],
            "next_actions": ["修正输入后重新生成项目扫描结果。"],
        }
    if args.format == "json":
        print(dump_json(result))
    else:
        print_markdown(result)
    return 0 if result.get("status") == "read_only_ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
