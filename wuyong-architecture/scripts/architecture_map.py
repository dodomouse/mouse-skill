#!/usr/bin/env python3
"""Validate the embedded JSON contract of an Architecture Map markdown file."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

BEGIN = "<!-- BEGIN ARCHITECTURE_MAP_DATA -->"
END = "<!-- END ARCHITECTURE_MAP_DATA -->"
SCHEMA_VERSION = "wuyong-architecture-map/v1"
COLLECTIONS = ("sources", "domains", "bounded_contexts", "modules", "contracts", "dependencies", "quality_scenarios", "decisions", "review_findings", "refactoring", "gaps")
COLLECTION_ID_PREFIXES = {
    "sources": "SRC",
    "domains": "DOM",
    "bounded_contexts": "CTX",
    "modules": "MOD",
    "contracts": "CON",
    "dependencies": "DEP",
    "quality_scenarios": "QAS",
    "decisions": "ADR",
    "review_findings": "FND",
    "refactoring": "REF",
    "gaps": "GAP",
}
ID_RE = re.compile(r"^(SRC|DOM|CTX|MOD|CON|DEP|QAS|ADR|FND|REF|GAP)-[A-Za-z0-9][A-Za-z0-9._-]*$")
LIFECYCLES = {"proposed", "accepted", "current", "transitional", "deprecated", "retired"}
EVIDENCE = {"verified_static", "verified_runtime", "candidate", "unverified", "stale"}


def load_map(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise ValueError("exactly one Architecture Map data block is required")
    raw = text.split(BEGIN, 1)[1].split(END, 1)[0].strip()
    match = re.fullmatch(r"```json\s*(.*?)\s*```", raw, flags=re.DOTALL)
    if not match:
        raise ValueError("data block must contain one fenced json object")
    value = json.loads(match.group(1))
    if not isinstance(value, dict):
        raise ValueError("Architecture Map data must be an object")
    return value


def validate(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required = {"schema_version", "map_id", "project", "snapshot", "scope", *COLLECTIONS}
    for key in sorted(data.keys() - required):
        errors.append(f"unexpected top-level field: {key}")
    for key in sorted(required - data.keys()):
        errors.append(f"missing top-level field: {key}")
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    map_id = data.get("map_id")
    if not isinstance(map_id, str) or not re.fullmatch(r"ARCH-[A-Za-z0-9][A-Za-z0-9._-]*", map_id):
        errors.append("map_id must use ARCH-* stable ID")
    project = data.get("project")
    project_fields = {"name", "repository", "revision", "working_tree"}
    if not isinstance(project, dict):
        errors.append("project requires name, repository, revision and working_tree")
    else:
        if set(project) - project_fields:
            errors.append("project contains unexpected fields")
        for key in ("name", "repository", "revision"):
            if not isinstance(project.get(key), str) or not project[key]:
                errors.append(f"project.{key} must be a non-empty string")
        working_tree = project.get("working_tree")
        if not isinstance(working_tree, str) or working_tree not in {"clean", "dirty", "unknown"}:
            errors.append("project.working_tree is invalid")
    snapshot = data.get("snapshot")
    snapshot_fields = {"generated_at", "evidence_scope", "runtime_verified"}
    if not isinstance(snapshot, dict):
        errors.append("snapshot must be an object")
    else:
        if set(snapshot) != snapshot_fields:
            errors.append("snapshot fields are invalid")
        if not isinstance(snapshot.get("generated_at"), str):
            errors.append("snapshot.generated_at must be a string")
        evidence_scope = snapshot.get("evidence_scope")
        if not isinstance(evidence_scope, str) or evidence_scope not in {"static", "runtime", "mixed"}:
            errors.append("snapshot.evidence_scope is invalid")
        if not isinstance(snapshot.get("runtime_verified"), bool):
            errors.append("snapshot.runtime_verified must be boolean")
    scope = data.get("scope")
    scope_fields = {"included", "excluded", "assumptions", "constraints"}
    if not isinstance(scope, dict) or set(scope) != scope_fields or not all(isinstance(scope.get(k), list) for k in scope_fields):
        errors.append("scope requires included, excluded, assumptions and constraints arrays")
    ids: set[str] = set()
    entities: list[tuple[str, dict[str, Any]]] = []
    for collection in COLLECTIONS:
        rows = data.get(collection, [])
        if not isinstance(rows, list):
            errors.append(f"{collection} must be an array")
            continue
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                errors.append(f"{collection}[{index}] must be an object")
                continue
            entity_id = row.get("id")
            if not isinstance(entity_id, str) or not ID_RE.fullmatch(entity_id):
                errors.append(f"{collection}[{index}].id is invalid")
            elif not entity_id.startswith(f"{COLLECTION_ID_PREFIXES[collection]}-"):
                errors.append(
                    f"{collection}[{index}].id must use "
                    f"{COLLECTION_ID_PREFIXES[collection]}-* stable ID"
                )
            elif entity_id in ids:
                errors.append(f"duplicate id: {entity_id}")
            else:
                ids.add(entity_id)
            lifecycle_state = row.get("lifecycle_state")
            if "lifecycle_state" in row and (not isinstance(lifecycle_state, str) or lifecycle_state not in LIFECYCLES):
                errors.append(f"{entity_id}: invalid lifecycle_state")
            evidence_status = row.get("evidence_status")
            if "evidence_status" in row and (not isinstance(evidence_status, str) or evidence_status not in EVIDENCE):
                errors.append(f"{entity_id}: invalid evidence_status")
            entities.append((collection, row))

    def validate_references(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = f"{path}.{key}"
                if key.endswith("_ref"):
                    if not isinstance(child, str):
                        errors.append(f"{child_path} must be a string reference")
                    elif child not in ids:
                        errors.append(f"{child_path} references unknown id {child}")
                elif key.endswith("_refs"):
                    if not isinstance(child, list) or not all(isinstance(ref, str) for ref in child):
                        errors.append(f"{child_path} must be an array of string references")
                    else:
                        for ref in child:
                            if ref not in ids:
                                errors.append(f"{child_path} references unknown id {ref}")
                else:
                    validate_references(child, child_path)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                validate_references(child, f"{path}[{index}]")

    for collection, row in entities:
        validate_references(row, f"{collection}[{row.get('id', '?')}]")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("validate")
    check.add_argument("path", type=Path)
    check.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    try:
        errors = validate(load_map(args.path))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors = [str(exc)]
    result = {"status": "pass" if not errors else "invalid", "path": str(args.path), "errors": errors}
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.format == "json" else ("PASS: architecture map valid" if not errors else "INVALID:\n- " + "\n- ".join(errors)))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
