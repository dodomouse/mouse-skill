#!/usr/bin/env python3
"""Observation Intake Layer for command output.

This wrapper does not execute shell commands and does not rewrite commands. It
accepts already-produced stdout/stderr files, writes the redacted raw observation
to ARTIFACT_ROOT, writes only compressed Markdown/metadata to CONTEXT_ROOT, and
appends a metadata-only runtime output ledger entry.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import context_observation_compressor as compressor


def sanitize_observation_id(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip()).strip("-._")
    if not slug:
        return f"observation-{int(time.time())}"
    return slug[:80]


def read_optional_text(path: str | None) -> str:
    if not path:
        return ""
    return Path(path).read_text(encoding="utf-8", errors="replace")


def combine_streams(raw_output_file: str | None, stdout_file: str | None, stderr_file: str | None) -> str:
    if raw_output_file:
        return read_optional_text(raw_output_file)

    parts: list[str] = []
    stdout = read_optional_text(stdout_file)
    stderr = read_optional_text(stderr_file)
    if stdout:
        parts.append(stdout.rstrip("\n"))
    if stderr:
        parts.extend(["[stderr]", stderr.rstrip("\n")])
    return "\n".join(parts).strip("\n")


def metadata_record(result: compressor.CompressionResult, compressed_observation_path: str) -> dict[str, Any]:
    return {
        "type": "observation_intake",
        "timestamp": time.time(),
        "command": result.command,
        "original_length": result.original_length,
        "compressed_length": result.compressed_length,
        "compression_status": result.status,
        "content_type": result.content_type,
        "risk_level": result.risk_level,
        "recall_required": result.recall_required,
        "recall_reason": result.recall_reason,
        "applied_rules": result.applied_rules,
        "artifact_link": result.artifact_link,
        "missing_full_output_warning": result.missing_full_output_warning,
        "compressed_observation": compressed_observation_path,
        "command_family": result.command_family,
        "compression_strategy": result.compression_strategy,
        "uncovered_big_output": bool(result.uncovered_big_output),
        "blocked_reason": result.blocked_reason,
        "context_write_allowed": result.context_write_allowed,
        "completion_evidence_allowed": result.context_write_allowed and not compressor.artifact_link_missing(result.artifact_link),
        "token_savings_ledger": result.token_savings_ledger,
        "full_output_recovery": result.full_output_recovery,
    }


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def intake_observation(
    *,
    command: str,
    artifact_root: str | Path | None,
    context_root: str | Path | None,
    raw_output_file: str | None = None,
    stdout_file: str | None = None,
    stderr_file: str | None = None,
    observation_id: str = "",
    rules_file: str | None = None,
    threshold: int = compressor.DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    if not artifact_root:
        return {
            "status": "blocked",
            "blocked_reason": "--artifact-root is required for observation intake",
        }
    if not context_root:
        return {
            "status": "blocked",
            "blocked_reason": "--context-root is required for compressed observation output",
        }

    raw_text = combine_streams(raw_output_file, stdout_file, stderr_file)
    if raw_text == "":
        return {
            "status": "blocked",
            "blocked_reason": "raw output input is required",
        }

    safe_id = sanitize_observation_id(observation_id or command)
    artifact_dir = Path(artifact_root) / "raw-output"
    context_dir = Path(context_root) / "observations"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    context_dir.mkdir(parents=True, exist_ok=True)

    redacted_raw = compressor.redact_sensitive(raw_text)
    artifact_path = artifact_dir / f"{safe_id}.txt"
    artifact_path.write_text(redacted_raw, encoding="utf-8")

    rules = compressor.load_rules(rules_file)
    result = compressor.compress_observation(
        text=redacted_raw,
        command=command,
        rules=rules,
        preserve_errors=True,
        threshold=threshold,
        source_reference=artifact_path.as_posix(),
        artifact_link=artifact_path.as_posix(),
    )
    markdown = compressor.result_to_markdown(result)
    compressed_path = context_dir / f"{safe_id}.md"
    metadata_path = context_dir / f"{safe_id}.metadata.json"
    ledger_path = Path(context_root) / "runtime-output-ledger.jsonl"

    if result.context_write_allowed:
        compressed_path.write_text(markdown, encoding="utf-8")
        metadata_path.write_text(
            json.dumps(compressor.result_to_safe_dict(result), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        ledger_record = metadata_record(result, compressed_path.as_posix())
        append_jsonl(ledger_path, ledger_record)
    else:
        ledger_record = metadata_record(result, "")

    artifact_manifest_path = Path(artifact_root) / "artifact-manifest.jsonl"
    append_jsonl(
        artifact_manifest_path,
        {
            "type": "observation_raw_output",
            "timestamp": time.time(),
            "command": result.command,
            "path": artifact_path.as_posix(),
            "sha256": hashlib.sha256(redacted_raw.encode("utf-8")).hexdigest(),
            "original_length": len(raw_text),
            "stored_length": len(redacted_raw),
            "secret_redaction_applied": raw_text != redacted_raw,
            "context_link": compressed_path.as_posix() if result.context_write_allowed else "",
            "raw_evidence_policy": "artifact-root-only",
        },
    )

    return {
        "status": result.status,
        "command": result.command,
        "artifact_link": artifact_path.as_posix(),
        "compressed_observation": compressed_path.as_posix() if result.context_write_allowed else "",
        "metadata_path": metadata_path.as_posix() if result.context_write_allowed else "",
        "runtime_output_ledger": ledger_path.as_posix() if result.context_write_allowed else "",
        "artifact_manifest": artifact_manifest_path.as_posix(),
        "original_length": result.original_length,
        "compressed_length": result.compressed_length,
        "compression_status": result.status,
        "applied_rules": result.applied_rules,
        "missing_full_output_warning": result.missing_full_output_warning,
        "uncovered_big_output": bool(result.uncovered_big_output),
        "blocked_reason": result.blocked_reason,
        "context_write_allowed": result.context_write_allowed,
        "completion_evidence_allowed": result.context_write_allowed and not compressor.artifact_link_missing(result.artifact_link),
        "full_output_recovery": result.full_output_recovery,
        "secret_redaction_applied": raw_text != redacted_raw,
        "ledger_record": ledger_record,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Route command observations into artifact and context roots.")
    parser.add_argument("--command", required=True, help="Command that produced the observation")
    parser.add_argument("--raw-output-file", help="Combined stdout/stderr file")
    parser.add_argument("--stdout-file", help="Stdout file")
    parser.add_argument("--stderr-file", help="Stderr file")
    parser.add_argument("--artifact-root", default="")
    parser.add_argument("--context-root", default="")
    parser.add_argument("--observation-id", default="")
    parser.add_argument("--rules-file", help="Optional JSON compression rules")
    parser.add_argument("--threshold", type=int, default=compressor.DEFAULT_THRESHOLD)
    parser.add_argument("--format", choices=("json",), default="json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = intake_observation(
        command=args.command,
        artifact_root=args.artifact_root,
        context_root=args.context_root,
        raw_output_file=args.raw_output_file,
        stdout_file=args.stdout_file,
        stderr_file=args.stderr_file,
        observation_id=args.observation_id,
        rules_file=args.rules_file,
        threshold=args.threshold,
    )
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0 if result.get("status") != "blocked" else 2


if __name__ == "__main__":
    raise SystemExit(main())
