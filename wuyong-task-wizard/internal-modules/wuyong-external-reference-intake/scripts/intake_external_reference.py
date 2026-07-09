#!/usr/bin/env python3
"""Generate a no-vendor external reference intake skeleton from text fixtures."""

from __future__ import annotations

import argparse
import datetime as _dt
import re
import sys
from pathlib import Path


VENDOR_PATTERNS = (
    re.compile(r"\bcopy full\b", re.I),
    re.compile(r"\bvendor\b", re.I),
    re.compile(r"\binstaller\b", re.I),
    re.compile(r"```(?:python|javascript|typescript|go|rust|java|shell|bash)", re.I),
)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SystemExit(f"input not found: {path}") from None
    except UnicodeDecodeError as exc:
        raise SystemExit(f"input is not utf-8 text: {path}: {exc}") from None


def parse_key_values(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        if key and re.match(r"^[a-z0-9_]+$", key):
            values[key] = value.strip()
    return values


def detect_status(text: str, values: dict[str, str]) -> str:
    access_status = values.get("access_status", "")
    if access_status in {"inaccessible", "manual_paste_required", "partial"} and not values.get("summary"):
        return "unverified"
    if any(pattern.search(text) for pattern in VENDOR_PATTERNS):
        return "blocked-no-vendor"
    if access_status == "inaccessible":
        return "unverified"
    return "draft"


def render(values: dict[str, str], status: str) -> str:
    today = _dt.date.today().isoformat()
    source_id = values.get("source_id") or "external-reference"
    title = values.get("title") or "Unknown"
    source_type = values.get("source_type") or "unknown"
    access_status = values.get("access_status") or "partial"
    summary = values.get("summary") or "未提供可验证摘要。"
    claim = values.get("claim") or "未提取 claim。"
    adoption = values.get("adoption_candidate") or "defer"
    no_vendor = values.get("no_vendor_decision") or "summary only, no full copy."
    return f"""# External Reference Intake

## Source Card
- source_id: {source_id}
- title: {title}
- source_type: {source_type}
- author_or_org: unknown
- published_at: unknown
- retrieved_at: {today}
- source_location: fixture
- access_status: {access_status}
- copyright_policy: summary_only_no_full_copy
- trust_level: unknown
- freshness: unknown
- primary_source_status: unknown
- bias_or_interest: unknown
- no_vendor_decision: {no_vendor}

## Claim Map

| claim_id | claim_summary | source_evidence_summary | claim_type | confidence | requires_external_verification | related_aiskill_capability | adoption_candidate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 | {claim} | {summary} | workflow_pattern | unknown | true | unknown | {adoption} |

## Adoption Matrix

| source_idea | existing_aiskill_coverage | decision | target_files | required_tests | risk | no_vendor_notes |
| --- | --- | --- | --- | --- | --- | --- |
| {adoption} | unknown | defer | proposal-only | self-test required | {status} | {no_vendor} |

## Intake Status
- status: {status}
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate external reference intake skeleton without network access")
    parser.add_argument("input", type=Path, help="Markdown or text fixture")
    parser.add_argument("--format", choices=("markdown",), default="markdown")
    args = parser.parse_args(argv)

    text = read_text(args.input)
    values = parse_key_values(text)
    status = detect_status(text, values)
    output = render(values, status)
    sys.stdout.write(output)
    return 2 if status == "blocked-no-vendor" else 0


if __name__ == "__main__":
    raise SystemExit(main())
