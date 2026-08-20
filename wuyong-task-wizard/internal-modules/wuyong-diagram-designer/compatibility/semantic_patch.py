#!/usr/bin/env python3
"""Apply bounded stable-ID edits without implementing an engine schema.

This module knows only the public semantic collection names needed to locate an
explicit ID.  Archify remains responsible for schema, geometry, layout, routing,
and all diagram-specific validation after the edit.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


PATCH_SCHEMA_VERSION = "wuyong-stable-id-patch/v1"
PATCH_RESULT_SCHEMA_VERSION = "wuyong-stable-id-patch-result/v1"
NODE_COLLECTIONS = ("components", "nodes", "participants", "states")
RELATIONSHIP_COLLECTIONS = ("connections", "edges", "messages", "flows", "transitions")


def _stable_json(value: Any) -> str:
    # Python's JSON parser preserves authored object order.  Keep that order so
    # a semantic edit does not globally sort unrelated keys; whitespace is
    # normalized to deterministic two-space JSON and disclosed by the receipt.
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=str(path.parent), delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        temporary.replace(path)
    except BaseException:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise


def _paths_alias(left: Path, right: Path) -> bool:
    if os.path.normcase(str(left.resolve())) == os.path.normcase(str(right.resolve())):
        return True
    try:
        return left.exists() and right.exists() and os.path.samefile(left, right)
    except OSError:
        return False


def _targets(document: dict[str, Any], target_kind: str, target_id: str) -> list[tuple[str, dict[str, Any]]]:
    collections = NODE_COLLECTIONS if target_kind == "node" else RELATIONSHIP_COLLECTIONS
    matches: list[tuple[str, dict[str, Any]]] = []
    for collection in collections:
        values = document.get(collection)
        if not isinstance(values, list):
            continue
        for value in values:
            if isinstance(value, dict) and value.get("id") == target_id:
                matches.append((collection, value))
    return matches


def apply_stable_id_patch(
    source_path: str | Path,
    patch_path: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    """Patch exact IDs into a new source file and return a byte-identity summary."""

    source = Path(source_path).resolve()
    patch_file = Path(patch_path).resolve()
    output = Path(output_path).resolve()
    if _paths_alias(source, output):
        raise ValueError("stable-ID patch output must not overwrite the input source")
    if _paths_alias(patch_file, output):
        raise ValueError("stable-ID patch output must not overwrite the patch envelope")
    source_bytes = source.read_bytes()
    try:
        document = json.loads(source_bytes.decode("utf-8"))
        patch = json.loads(patch_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f"could not read semantic patch input: {exc}") from exc
    if not isinstance(document, dict):
        raise ValueError("diagram source must be a JSON object")
    if not isinstance(patch, dict) or patch.get("schema_version") != PATCH_SCHEMA_VERSION:
        raise ValueError(f"patch schema_version must be {PATCH_SCHEMA_VERSION}")
    unknown_patch_fields = sorted(set(patch) - {"schema_version", "operations"})
    if unknown_patch_fields:
        raise ValueError(f"patch contains unsupported fields: {', '.join(unknown_patch_fields)}")
    operations = patch.get("operations")
    if not isinstance(operations, list) or not operations:
        raise ValueError("patch operations must be a non-empty list")

    summaries: list[dict[str, Any]] = []
    seen_operations: set[str] = set()
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise ValueError(f"operation[{index}] must be an object")
        unknown_operation_fields = sorted(
            set(operation) - {"op", "target_kind", "target_id", "match_policy", "changes"}
        )
        if unknown_operation_fields:
            raise ValueError(
                f"operation[{index}] contains unsupported fields: {', '.join(unknown_operation_fields)}"
            )
        operation_identity = json.dumps(operation, ensure_ascii=False, sort_keys=True)
        if operation_identity in seen_operations:
            raise ValueError(f"operation[{index}] duplicates an earlier operation")
        seen_operations.add(operation_identity)
        op = operation.get("op")
        target_kind = operation.get("target_kind")
        target_id = operation.get("target_id")
        match_policy = operation.get("match_policy")
        changes = operation.get("changes")
        if op != "set_by_id":
            raise ValueError(f"operation[{index}] op must be set_by_id")
        if target_kind not in {"node", "relationship"}:
            raise ValueError(f"operation[{index}] target_kind must be node or relationship")
        if not isinstance(target_id, str) or not target_id:
            raise ValueError(f"operation[{index}] target_id must be non-empty")
        if match_policy != "exactly_one":
            raise ValueError(f"operation[{index}] match_policy must be exactly_one")
        if not isinstance(changes, dict) or not changes:
            raise ValueError(f"operation[{index}] changes must be a non-empty object")
        if "id" in changes:
            raise ValueError(f"operation[{index}] cannot change the stable id")
        matches = _targets(document, target_kind, target_id)
        if len(matches) != 1:
            raise ValueError(
                f"operation[{index}] expected exactly one {target_kind} id {target_id!r}; found {len(matches)}"
            )
        collection, target = matches[0]
        before = json.dumps(target, ensure_ascii=False, sort_keys=True)
        target.update(changes)
        after = json.dumps(target, ensure_ascii=False, sort_keys=True)
        summaries.append(
            {
                "target_kind": target_kind,
                "target_id": target_id,
                "collection": collection,
                "changed": before != after,
                "fields": sorted(changes),
            }
        )

    rendered = _stable_json(document).encode("utf-8")
    _atomic_write(output, rendered)
    return {
        "result_schema_version": PATCH_RESULT_SCHEMA_VERSION,
        "patch_schema_version": PATCH_SCHEMA_VERSION,
        "source": {"path": str(source), "bytes": len(source_bytes), "sha256": _sha256(source_bytes)},
        "output": {"path": str(output), "bytes": len(rendered), "sha256": _sha256(rendered)},
        "operations": summaries,
        "validation": "not_performed",
    }
