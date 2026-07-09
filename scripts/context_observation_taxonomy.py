#!/usr/bin/env python3
"""RTK-inspired, aiskill-native command observation taxonomy.

This module intentionally contains no RTK Rust source, hook installer, telemetry,
or shell rewrite logic. It only encodes command-family classification and parser
dispatch for compressed observations that already have raw output in ARTIFACT_ROOT.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from observation_parsers import build_result, redact_sensitive
from observation_parsers import docker_log_parser, eslint_parser, git_parser, json_structure_parser
from observation_parsers import playwright_parser, pytest_parser, tsc_parser


STRATEGIES: tuple[str, ...] = (
    "stats_extraction",
    "error_only",
    "group_by_pattern",
    "deduplication",
    "structure_only",
    "code_filtering",
    "failure_focus",
    "tree_compression",
    "progress_filtering",
    "json_text_dual_mode",
    "state_machine",
    "ndjson_streaming",
)

ParserFn = Callable[[str, str, str], dict[str, Any]]


@dataclass(frozen=True)
class ParserSpec:
    parser_id: str
    family: str
    strategy: str
    command_patterns: tuple[str, ...]
    parser: ParserFn


PARSER_SPECS: tuple[ParserSpec, ...] = (
    ParserSpec(
        parser_id="git-status",
        family="git",
        strategy="stats_extraction",
        command_patterns=(r"\bgit\s+status\b",),
        parser=git_parser.parse_git_status,
    ),
    ParserSpec(
        parser_id="git-diff",
        family="git",
        strategy="stats_extraction",
        command_patterns=(r"\bgit\s+(diff|show)\b", r"^diff\b"),
        parser=git_parser.parse_git_diff,
    ),
    ParserSpec(
        parser_id="pytest",
        family="python-test",
        strategy="failure_focus",
        command_patterns=(r"\bpytest\b", r"\bpython(?:3)?\s+-m\s+pytest\b"),
        parser=pytest_parser.parse,
    ),
    ParserSpec(
        parser_id="tsc",
        family="typescript",
        strategy="group_by_pattern",
        command_patterns=(r"\btsc\b", r"\btypecheck\b"),
        parser=tsc_parser.parse,
    ),
    ParserSpec(
        parser_id="eslint",
        family="javascript-lint",
        strategy="json_text_dual_mode",
        command_patterns=(r"\beslint\b", r"\bbiome\b", r"\boxlint\b"),
        parser=eslint_parser.parse,
    ),
    ParserSpec(
        parser_id="playwright",
        family="browser-test",
        strategy="failure_focus",
        command_patterns=(r"\bplaywright\b",),
        parser=playwright_parser.parse,
    ),
    ParserSpec(
        parser_id="docker-logs",
        family="container-log",
        strategy="deduplication",
        command_patterns=(r"\bdocker\s+(?:container\s+)?logs\b", r"\bdocker\s+compose\s+logs\b"),
        parser=docker_log_parser.parse,
    ),
    ParserSpec(
        parser_id="json-structure",
        family="json",
        strategy="structure_only",
        command_patterns=(r"\b(jq|yq)\b", r"--json\b", r"--format\s+json\b", r"\bjson\b"),
        parser=json_structure_parser.parse,
    ),
)


def looks_like_json_or_ndjson(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if stripped[0] in "{[":
        return True
    lines = [line.strip() for line in stripped.splitlines() if line.strip()]
    return len(lines) >= 2 and all(line[0] in "{[" for line in lines[:5])


def classify_command(command: str, text: str = "") -> dict[str, Any]:
    redacted = redact_sensitive(command)
    for spec in PARSER_SPECS:
        if spec.parser_id == "json-structure":
            continue
        for pattern in spec.command_patterns:
            if re.search(pattern, redacted, re.IGNORECASE):
                return {
                    "parser_id": spec.parser_id,
                    "family": spec.family,
                    "strategy": spec.strategy,
                    "decision": f"command-pattern:{pattern}",
                }
    if looks_like_json_or_ndjson(text):
        return {
            "parser_id": "json-structure",
            "family": "json",
            "strategy": "ndjson_streaming" if "\n" in text.strip() and not text.strip().startswith("[") else "structure_only",
            "decision": "structured-json-or-ndjson-output",
        }
    json_spec = next(spec for spec in PARSER_SPECS if spec.parser_id == "json-structure")
    for pattern in json_spec.command_patterns:
        if re.search(pattern, redacted, re.IGNORECASE):
            return {
                "parser_id": json_spec.parser_id,
                "family": json_spec.family,
                "strategy": json_spec.strategy,
                "decision": f"command-pattern:{pattern}",
            }
    if len(text) > 3000:
        return {
            "parser_id": "",
            "family": "unknown",
            "strategy": "progress_filtering",
            "decision": "uncovered-big-output",
        }
    return {
        "parser_id": "",
        "family": "unknown",
        "strategy": "progress_filtering",
        "decision": "no-parser-match",
    }


def select_parser(command: str, text: str = "") -> ParserSpec | None:
    redacted = redact_sensitive(command)
    for spec in PARSER_SPECS:
        if spec.parser_id == "json-structure":
            continue
        for pattern in spec.command_patterns:
            if re.search(pattern, redacted, re.IGNORECASE):
                return spec
    if looks_like_json_or_ndjson(text):
        return next(spec for spec in PARSER_SPECS if spec.parser_id == "json-structure")
    json_spec = next(spec for spec in PARSER_SPECS if spec.parser_id == "json-structure")
    for pattern in json_spec.command_patterns:
        if re.search(pattern, redacted, re.IGNORECASE):
            return json_spec
    return None


def parse_observation(command: str, text: str, artifact_link: str = "") -> dict[str, Any]:
    spec = select_parser(command, text)
    if not artifact_link:
        classification = classify_command(command, text)
        result = build_result(
            status="blocked",
            strategy=str(classification["strategy"]),
            command=command,
            original_text=text,
            summary="artifact_link required before compressed observation can be trusted",
            key_findings=[],
            failures=[],
            warnings=["missing_full_output_warning: raw artifact link is required"],
            artifact_link="",
            missing_full_output_warning=True,
        )
        result["blocked_reason"] = "artifact_link required before compressed observation can be trusted"
        return result
    if spec is None:
        status = "uncovered_big_output" if len(text) > 3000 else "not_needed"
        return build_result(
            status=status,
            strategy="progress_filtering",
            command=command,
            original_text=text,
            summary="no taxonomy parser matched; keep raw artifact and avoid context ingestion",
            key_findings=[{"decision": "uncovered_big_output" if status == "uncovered_big_output" else "not_needed"}],
            failures=[],
            warnings=[],
            artifact_link=artifact_link,
            missing_full_output_warning=True,
        )
    try:
        return spec.parser(text, command, artifact_link)
    except (ValueError, json.JSONDecodeError) as exc:
        return build_result(
            status="uncovered_big_output",
            strategy=spec.strategy,
            command=command,
            original_text=text,
            summary=f"taxonomy parser failed safely: {type(exc).__name__}",
            key_findings=[{"parser_id": spec.parser_id}],
            failures=[],
            warnings=[str(exc)],
            artifact_link=artifact_link,
            missing_full_output_warning=True,
        )


def result_to_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Command Observation Taxonomy Result",
        "",
        f"- compression_status: {result['status']}",
        f"- strategy: {result['strategy']}",
        f"- command: `{result['command']}`",
        f"- original_length: {result['original_length']}",
        f"- compressed_length: {result['compressed_length']}",
        f"- savings_pct: {result['savings_pct']}",
        f"- artifact_link: {result['artifact_link']}",
        f"- missing_full_output_warning: {str(result['missing_full_output_warning']).lower()}",
    ]
    if result.get("blocked_reason"):
        lines.append(f"- blocked_reason: {result['blocked_reason']}")
    lines.extend([
        "",
        "## Summary",
        "",
        result["summary"],
        "",
        "## Findings",
        "",
        "```json",
        json.dumps(
            {
                "key_findings": result["key_findings"],
                "failures": result["failures"],
                "warnings": result["warnings"],
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ),
        "```",
    ])
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Parse command observation output through taxonomy parsers.")
    parser.add_argument("--command", required=True)
    parser.add_argument("--input-file", required=True)
    parser.add_argument("--artifact-link", required=True)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    text = Path(args.input_file).read_text(encoding="utf-8", errors="replace")
    result = parse_observation(args.command, text, args.artifact_link)
    if args.format == "markdown":
        sys.stdout.write(result_to_markdown(result))
    else:
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
