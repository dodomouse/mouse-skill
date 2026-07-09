"""Large JSON and NDJSON structure parser."""

from __future__ import annotations

import json
from typing import Any

from observation_parsers import build_result, redact_value


ERROR_KEYS = {
    "error",
    "errors",
    "message",
    "messages",
    "code",
    "status",
    "detail",
    "details",
    "failure",
    "failures",
    "exception",
}


def _type_name(value: Any) -> str:
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if value is None:
        return "null"
    return type(value).__name__


def _shape(value: Any, depth: int = 0) -> Any:
    if depth >= 3:
        return _type_name(value)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key in sorted(value.keys(), key=str)[:40]:
            result[str(key)] = _shape(value[key], depth + 1)
        omitted = max(0, len(value) - 40)
        if omitted:
            result["__omitted_keys__"] = omitted
        return result
    if isinstance(value, list):
        sample = value[0] if value else None
        return {
            "type": "array",
            "count": len(value),
            "sample": _shape(sample, depth + 1) if value else "empty",
        }
    return _type_name(value)


def _collect_error_fields(value: Any, path: str = "$", limit: int = 30) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    if len(collected) >= limit:
        return collected
    if isinstance(value, dict):
        for key, item in value.items():
            next_path = f"{path}.{key}"
            if str(key).lower() in ERROR_KEYS:
                collected.append({"path": next_path, "value": redact_value(item)})
                if len(collected) >= limit:
                    break
            collected.extend(_collect_error_fields(item, next_path, limit - len(collected)))
            if len(collected) >= limit:
                break
    elif isinstance(value, list):
        for index, item in enumerate(value[:20]):
            collected.extend(_collect_error_fields(item, f"{path}[{index}]", limit - len(collected)))
            if len(collected) >= limit:
                break
    return collected[:limit]


def _parse_json_or_ndjson(text: str) -> tuple[str, Any]:
    stripped = text.strip()
    if not stripped:
        raise ValueError("empty JSON observation")
    try:
        return "json", json.loads(stripped)
    except json.JSONDecodeError:
        records = []
        for line in stripped.splitlines():
            if not line.strip():
                continue
            records.append(json.loads(line))
        if len(records) < 2:
            raise
        return "ndjson", records


def parse(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    mode, value = _parse_json_or_ndjson(text)
    if mode == "ndjson":
        records = value
        event_types: dict[str, int] = {}
        for record in records:
            if isinstance(record, dict):
                event = str(record.get("type") or record.get("event") or "unknown")
            else:
                event = _type_name(record)
            event_types[event] = event_types.get(event, 0) + 1
        findings = [
            {"mode": "ndjson_streaming", "record_count": len(records), "event_types": event_types},
            {"sample_structure": _shape(records[0]) if records else "empty"},
        ]
        errors = _collect_error_fields(records)
        strategy = "ndjson_streaming"
        summary = f"json structure: ndjson records={len(records)}, event_types={len(event_types)}"
    else:
        findings = [{"mode": "json", "structure": _shape(value)}]
        errors = _collect_error_fields(value)
        strategy = "structure_only"
        top_level = len(value) if isinstance(value, (dict, list)) else 1
        summary = f"json structure: mode=json, top_level_items={top_level}"

    status = "preserved_due_to_error" if errors else "compressed"
    return build_result(
        status=status,
        strategy=strategy,
        command=command,
        original_text=text,
        summary=summary,
        key_findings=findings,
        failures=errors,
        warnings=[],
        artifact_link=artifact_link,
        missing_full_output_warning=True,
    )
