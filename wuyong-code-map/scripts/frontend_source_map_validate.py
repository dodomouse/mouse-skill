#!/usr/bin/env python3
"""Validate deterministic frontend source-topology candidates for Code Map."""

from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
from typing import Any


CONFIDENCE = {"verified", "likely", "unverified"}


def text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def string_list(value: Any, *, non_empty: bool = False) -> bool:
    return (
        isinstance(value, list)
        and (not non_empty or bool(value))
        and all(text(item) for item in value)
    )


def relative_path(value: Any) -> bool:
    if not text(value):
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and ".." not in path.parts and "\\" not in value


def validate(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return ["payload must be an object"]
    problems: list[str] = []
    if payload.get("schema_version") != "wuyong-frontend-source-map/v1":
        problems.append("schema_version must be wuyong-frontend-source-map/v1")
    pages = payload.get("pages")
    if not isinstance(pages, list):
        return [*problems, "pages must be a list"]
    page_ids: set[str] = set()
    component_ids: set[str] = set()
    evidence_ids: set[str] = set()
    for index, page in enumerate(pages):
        prefix = f"pages[{index}]"
        if not isinstance(page, dict):
            problems.append(f"{prefix} must be an object")
            continue
        page_id = page.get("page_id")
        if not text(page_id) or page_id in page_ids:
            problems.append(f"{prefix}.page_id is missing or duplicate")
        elif isinstance(page_id, str):
            page_ids.add(page_id)
        if not text(page.get("route")):
            problems.append(f"{prefix}.route is required")
        if not relative_path(page.get("source_path")):
            problems.append(f"{prefix}.source_path must be a repository-relative POSIX path")
        page_evidence_refs = page.get("evidence_refs")
        if not string_list(page_evidence_refs, non_empty=True):
            problems.append(f"{prefix}.evidence_refs must be a non-empty list of strings")
        page_confidence = page.get("confidence")
        if not isinstance(page_confidence, str) or page_confidence not in CONFIDENCE:
            problems.append(f"{prefix}.confidence is invalid")
        components = page.get("components")
        if not isinstance(components, list):
            problems.append(f"{prefix}.components must be a list")
            continue
        for component_index, component in enumerate(components):
            cp = f"{prefix}.components[{component_index}]"
            if not isinstance(component, dict):
                problems.append(f"{cp} must be an object")
                continue
            component_id = component.get("component_id")
            if not text(component_id) or component_id in component_ids:
                problems.append(f"{cp}.component_id is missing or duplicate")
            elif isinstance(component_id, str):
                component_ids.add(component_id)
            if not relative_path(component.get("source_path")):
                problems.append(f"{cp}.source_path must be a repository-relative POSIX path")
            for list_field in ("dependencies", "test_candidates", "control_candidates"):
                if not isinstance(component.get(list_field), list):
                    problems.append(f"{cp}.{list_field} must be a list")
            if not string_list(component.get("evidence_refs"), non_empty=True):
                problems.append(f"{cp}.evidence_refs must be a non-empty list of strings")
            component_confidence = component.get("confidence")
            if not isinstance(component_confidence, str) or component_confidence not in CONFIDENCE:
                problems.append(f"{cp}.confidence is invalid")
    evidence = payload.get("evidence")
    if not isinstance(evidence, list):
        return [*problems, "evidence must be a list"]
    for index, item in enumerate(evidence):
        prefix = f"evidence[{index}]"
        if not isinstance(item, dict):
            problems.append(f"{prefix} must be an object")
            continue
        evidence_id = item.get("evidence_id")
        if not text(evidence_id) or evidence_id in evidence_ids:
            problems.append(f"{prefix}.evidence_id is missing or duplicate")
        elif isinstance(evidence_id, str):
            evidence_ids.add(evidence_id)
        if not relative_path(item.get("source_path")):
            problems.append(f"{prefix}.source_path must be a repository-relative POSIX path")
        if not text(item.get("capture_method")):
            problems.append(f"{prefix}.capture_method is required")
        line = item.get("line")
        if line is not None and (not isinstance(line, int) or isinstance(line, bool) or line < 1):
            problems.append(f"{prefix}.line must be a positive integer")
    for page in pages:
        if not isinstance(page, dict):
            continue
        page_refs = page.get("evidence_refs")
        if string_list(page_refs, non_empty=True):
            for evidence_ref in page_refs:
                if evidence_ref not in evidence_ids:
                    problems.append(f"page {page.get('page_id')} has dangling evidence_ref {evidence_ref}")
        components = page.get("components")
        if not isinstance(components, list):
            continue
        for component in components:
            if isinstance(component, dict):
                component_refs = component.get("evidence_refs")
                if string_list(component_refs, non_empty=True):
                    for evidence_ref in component_refs:
                        if evidence_ref not in evidence_ids:
                            problems.append(f"component {component.get('component_id')} has dangling evidence_ref {evidence_ref}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate frontend source topology")
    parser.add_argument("--input", required=True)
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    problems = validate(payload)
    print(json.dumps({"status": "failed" if problems else "passed", "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
