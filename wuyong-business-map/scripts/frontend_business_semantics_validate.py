#!/usr/bin/env python3
"""Validate frontend controls, business semantics and bounded click paths."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


CONFIDENCE = {"verified", "likely", "unverified"}
STATUSES = {"verified", "partial", "blocked", "unverified"}
INPUT_MODES = {"left_click", "type", "select", "upload", "right_click", "context_menu", "secondary_click", "hotkey"}
DEPRECATED_POLICY_FIELDS = {
    "execution_mode",
    "authorization_status",
    "executable_action",
    "manual_only",
    "blocked_until_explicit_desktop_input_authorization",
    "desktop-input-authorized",
    "requires_user_confirmation",
}


def required_text(item: dict[str, Any], fields: tuple[str, ...], prefix: str, problems: list[str]) -> None:
    for field in fields:
        if not isinstance(item.get(field), str) or not item[field].strip():
            problems.append(f"{prefix}.{field} is required")


def reject_policy_fields(item: dict[str, Any], prefix: str, problems: list[str]) -> None:
    for field in sorted(DEPRECATED_POLICY_FIELDS.intersection(item)):
        problems.append(f"{prefix}.{field} is execution policy and must not be stored in Business Map")


def validate(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return ["payload must be an object"]
    problems: list[str] = []
    if payload.get("schema_version") != "wuyong-frontend-business-semantics/v1":
        problems.append("schema_version must be wuyong-frontend-business-semantics/v1")
    reject_policy_fields(payload, "payload", problems)
    controls = payload.get("controls")
    if not isinstance(controls, list):
        return [*problems, "controls must be a list"]
    control_ids: set[str] = set()
    control_pages: dict[str, str] = {}
    for index, control in enumerate(controls):
        prefix = f"controls[{index}]"
        if not isinstance(control, dict):
            problems.append(f"{prefix} must be an object")
            continue
        reject_policy_fields(control, prefix, problems)
        required_text(control, (
            "control_id", "page_route", "component", "control_label", "control_type", "locator_hint",
            "business_meaning", "business_object", "user_action", "preconditions", "expected_result",
            "related_api_or_state", "source_evidence",
        ), prefix, problems)
        control_id = control.get("control_id")
        if isinstance(control_id, str) and control_id in control_ids:
            problems.append(f"{prefix}.control_id is duplicate")
        elif isinstance(control_id, str) and control_id.strip():
            control_ids.add(control_id)
            page_route = control.get("page_route")
            if isinstance(page_route, str):
                control_pages[control_id] = page_route
        confidence = control.get("confidence")
        if not isinstance(confidence, str) or confidence not in CONFIDENCE:
            problems.append(f"{prefix}.confidence is invalid")
    mappings = payload.get("manual_testcase_mappings")
    if not isinstance(mappings, list):
        return [*problems, "manual_testcase_mappings must be a list"]
    mapping_ids: set[str] = set()
    for index, mapping in enumerate(mappings):
        prefix = f"manual_testcase_mappings[{index}]"
        if not isinstance(mapping, dict):
            problems.append(f"{prefix} must be an object")
            continue
        reject_policy_fields(mapping, prefix, problems)
        required_text(mapping, (
            "mapping_id", "source", "original_step", "interpreted_business_intent", "target_page",
            "target_control", "action", "assertion", "source_evidence",
        ), prefix, problems)
        for field in ("input", "gap"):
            if field not in mapping or not isinstance(mapping[field], str):
                problems.append(f"{prefix}.{field} must be a string")
        mapping_id = mapping.get("mapping_id")
        if isinstance(mapping_id, str) and mapping_id in mapping_ids:
            problems.append(f"{prefix}.mapping_id is duplicate")
        elif isinstance(mapping_id, str) and mapping_id.strip():
            mapping_ids.add(mapping_id)
        confidence = mapping.get("confidence")
        if not isinstance(confidence, str) or confidence not in CONFIDENCE:
            problems.append(f"{prefix}.confidence is invalid")
        target_control = mapping.get("target_control")
        if isinstance(target_control, str) and target_control and target_control not in control_ids:
            problems.append(f"{prefix}.target_control does not reference a control")
        elif (
            isinstance(target_control, str)
            and target_control in control_pages
            and mapping.get("target_page") != control_pages[target_control]
        ):
            problems.append(f"{prefix}.target_page does not match the target control page")
    paths = payload.get("click_paths")
    if not isinstance(paths, list):
        return [*problems, "click_paths must be a list"]
    path_ids: set[str] = set()
    for path_index, click_path in enumerate(paths):
        prefix = f"click_paths[{path_index}]"
        if not isinstance(click_path, dict):
            problems.append(f"{prefix} must be an object")
            continue
        reject_policy_fields(click_path, prefix, problems)
        required_text(click_path, ("path_id", "scenario", "actor", "business_goal", "preconditions"), prefix, problems)
        navigation_path = click_path.get("navigation_path")
        if (
            not isinstance(navigation_path, list)
            or not navigation_path
            or any(not isinstance(item, str) or not item.strip() for item in navigation_path)
        ):
            problems.append(f"{prefix}.navigation_path must be a non-empty list of text steps")
        path_id = click_path.get("path_id")
        if isinstance(path_id, str) and path_id in path_ids:
            problems.append(f"{prefix}.path_id is duplicate")
        elif isinstance(path_id, str) and path_id.strip():
            path_ids.add(path_id)
        status = click_path.get("status")
        if not isinstance(status, str) or status not in STATUSES:
            problems.append(f"{prefix}.status is invalid")
        steps = click_path.get("steps")
        if not isinstance(steps, list) or not steps:
            problems.append(f"{prefix}.steps must be a non-empty list")
            continue
        expected_step = 1
        for step_index, step in enumerate(steps):
            sp = f"{prefix}.steps[{step_index}]"
            if not isinstance(step, dict):
                problems.append(f"{sp} must be an object")
                continue
            reject_policy_fields(step, sp, problems)
            required_text(step, (
                "instruction", "locator_hint", "wait_condition", "expected_result", "evidence",
            ), sp, problems)
            for field in ("input_data",):
                if field not in step or not isinstance(step[field], str):
                    problems.append(f"{sp}.{field} must be a string")
            step_no = step.get("step_no")
            if not isinstance(step_no, int) or isinstance(step_no, bool) or step_no != expected_step:
                problems.append(f"{sp}.step_no must be contiguous from 1")
            expected_step += 1
            mode = step.get("input_mode")
            if not isinstance(mode, str) or mode not in INPUT_MODES:
                problems.append(f"{sp}.input_mode is invalid")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate frontend business semantics")
    parser.add_argument("--input", required=True)
    parser.add_argument("--format", choices=("json",), default="json")
    args = parser.parse_args()
    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    problems = validate(payload)
    print(json.dumps({"status": "failed" if problems else "passed", "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
