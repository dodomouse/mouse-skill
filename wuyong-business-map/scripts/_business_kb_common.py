#!/usr/bin/env python3
"""Common helpers for business knowledge base scripts.

The parser intentionally supports only the small YAML subset used by this
skill's templates and fixtures. It is not a general YAML implementation.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


STATUS_PASSED = "passed"
STATUS_FAILED = "failed"
STATUS_PARTIAL = "partial"
STATUS_BLOCKED = "blocked"


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def print_result(result: dict[str, Any]) -> int:
    print(stable_json(result), end="")
    return 0 if result.get("status") == STATUS_PASSED else 1


def failure(status: str, message: str, warnings: list[str] | None = None) -> dict[str, Any]:
    return {"status": status, "errors": [message], "warnings": warnings or []}


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # noqa: D401 - argparse boundary.
        print(stable_json(failure(STATUS_FAILED, message)), end="", file=sys.stderr)
        raise SystemExit(2)


def scalar(value: str) -> Any:
    raw = value.strip()
    if raw == "":
        return ""
    if raw in {"true", "True"}:
        return True
    if raw in {"false", "False"}:
        return False
    if raw in {"null", "None", "~"}:
        return None
    if raw == "[]":
        return []
    if raw == "{}":
        return {}
    if raw.startswith("[") and raw.endswith("]"):
        try:
            return json.loads(raw)
        except Exception:
            return [item.strip().strip("'\"") for item in raw[1:-1].split(",") if item.strip()]
    return raw.strip("'\"")


def preprocess_yaml_lines(text: str) -> list[tuple[int, str]]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))
    return lines


def parse_yaml_block(lines: list[tuple[int, str]], index: int, indent: int) -> tuple[Any, int]:
    if index >= len(lines):
        return {}, index
    is_list = lines[index][1].startswith("- ")
    if is_list:
        result: list[Any] = []
        while index < len(lines):
            line_indent, content = lines[index]
            if line_indent < indent or not content.startswith("- "):
                break
            if line_indent > indent:
                break
            item = content[2:].strip()
            if not item:
                value, index = parse_yaml_block(lines, index + 1, indent + 2)
                result.append(value)
                continue
            if ":" in item:
                key, raw_value = item.split(":", 1)
                entry: dict[str, Any] = {key.strip(): scalar(raw_value)}
                index += 1
                while index < len(lines) and lines[index][0] > indent:
                    child_indent, child_content = lines[index]
                    if child_content.startswith("- "):
                        break
                    if ":" not in child_content:
                        index += 1
                        continue
                    child_key, child_raw = child_content.split(":", 1)
                    if child_raw.strip() == "":
                        child_value, index = parse_yaml_block(lines, index + 1, child_indent + 2)
                    else:
                        child_value = scalar(child_raw)
                        index += 1
                    entry[child_key.strip()] = child_value
                result.append(entry)
                continue
            result.append(scalar(item))
            index += 1
        return result, index

    result_dict: dict[str, Any] = {}
    while index < len(lines):
        line_indent, content = lines[index]
        if line_indent < indent or content.startswith("- "):
            break
        if line_indent > indent:
            index += 1
            continue
        if ":" not in content:
            index += 1
            continue
        key, raw_value = content.split(":", 1)
        if raw_value.strip() == "":
            value, index = parse_yaml_block(lines, index + 1, indent + 2)
        else:
            value = scalar(raw_value)
            index += 1
        result_dict[key.strip()] = value
    return result_dict, index


def load_yaml_subset(path: Path) -> Any:
    lines = preprocess_yaml_lines(path.read_text(encoding="utf-8"))
    if not lines:
        return {}
    data, _ = parse_yaml_block(lines, 0, lines[0][0])
    return data


def load_structured(path: Path) -> Any:
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    return load_yaml_subset(path)


def load_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except Exception as exc:  # noqa: BLE001 - CLI boundary.
            errors.append(f"{path}:{line_number}: invalid JSONL: {exc}")
            continue
        if not isinstance(item, dict):
            errors.append(f"{path}:{line_number}: JSONL item must be an object")
            continue
        rows.append(item)
    return rows, errors


def extract_json_from_markdown(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    text = path.read_text(encoding="utf-8")
    matches = re.findall(r"```json\n(.*?)\n```", text, flags=re.S)
    if not matches:
        return [], []
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for block in matches:
        try:
            parsed = json.loads(block)
        except Exception as exc:  # noqa: BLE001 - CLI boundary.
            errors.append(f"{path}: invalid fenced JSON: {exc}")
            continue
        if isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict):
                    rows.append(item)
        elif isinstance(parsed, dict):
            rows.append(parsed)
    return rows, errors


def sources_from_registry(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        data = load_structured(path)
    except Exception as exc:  # noqa: BLE001 - CLI boundary.
        return [], [f"{path}: source registry parse failed: {exc}"]
    if isinstance(data, dict) and isinstance(data.get("sources"), list):
        return [item for item in data["sources"] if isinstance(item, dict)], []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)], []
    if isinstance(data, dict) and data.get("source_id"):
        return [data], []
    return [], [f"{path}: source registry must contain a sources list or source object"]


def load_config(kb_root: Path, config: Path | None = None) -> dict[str, Any]:
    config_path = config or kb_root / "kb-config.yml"
    if config_path.exists():
        data = load_structured(config_path)
        if isinstance(data, dict):
            return data
    return {
        "target_kb": {
            "source_registry_path": "sources/source-registry.yml",
            "claim_map_path": "graph/claim-source-map.jsonl",
            "ontology_path": "graph/ontology.yml",
            "nodes_path": "graph/nodes.jsonl",
            "edges_path": "graph/edges.jsonl",
            "graph_manifest_path": "graph/graph-manifest.json",
            "verification_gap_index_path": "index/verification-gaps.md",
            "claim_index_path": "index/claims.md",
            "source_index_path": "index/sources.md",
        }
    }


def config_path(kb_root: Path, config: dict[str, Any], key: str, default: str) -> Path:
    target = config.get("target_kb", {}) if isinstance(config, dict) else {}
    value = target.get(key) if isinstance(target, dict) else None
    return kb_root / str(value or default)


def status_from_errors(errors: list[str], warnings: list[str]) -> str:
    if errors:
        return STATUS_FAILED
    if warnings:
        return STATUS_PARTIAL
    return STATUS_PASSED
