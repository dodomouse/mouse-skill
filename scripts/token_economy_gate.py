#!/usr/bin/env python3
"""Deterministic token economy planning gate.

This gate is TACO/RTK-inspired but aiskill-native. It does not execute the
command, install hooks, call the network, emit telemetry, or read raw artifact
bodies. It only classifies command metadata before runtime output is produced.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
from typing import Any


NOISY_COMMAND_RE = re.compile(
    r"(?ix)"
    r"\b("
    r"pytest|vitest|jest|playwright|cypress|"
    r"npm\s+(install|ci|test|run|build)|pnpm\s+(install|test|run|build)|yarn\s+(install|test|run|build)|"
    r"pip\s+install|uv\s+(pip\s+)?install|cargo\s+(test|build|check)|go\s+test|gradle|mvn|"
    r"tsc|typecheck|eslint|biome|ruff|mypy|"
    r"git\s+(diff|status|log|show)|gh\s+run|"
    r"find|rg|grep|ls\s+-R|tree|du|"
    r"docker\s+logs|kubectl\s+logs|journalctl|tail|cat|jq|yq|"
    r"artifact|manifest|transcript"
    r")\b"
)
LARGE_HINT_RE = re.compile(
    r"(?ix)(--verbose|-v\b|--debug|--trace|--json|--format\s+json|--all\b|--recursive|"
    r"--stat|--patch|-p\b|--logs?|logs?|dump|list|listing|transcript)"
)
SMALL_COMMAND_RE = re.compile(r"(?ix)^\s*(pwd|date|true|false|whoami|hostname|echo\s+[^;&|<>]{1,80})\s*$")
MUTATING_COMMAND_RE = re.compile(
    r"(?ix)"
    r"(^|\s)("
    r"rm|mv|cp|mkdir|touch|chmod|chown|"
    r"git\s+(commit|push|merge|rebase|checkout|switch|reset|clean|tag)|"
    r"npm\s+(install|ci|publish)|pnpm\s+install|yarn\s+install|"
    r"pip\s+install|uv\s+(pip\s+)?install|brew\s+install|"
    r"docker\s+(rm|run|compose\s+up)|kubectl\s+(apply|delete|rollout|scale)|"
    r"python(?:3)?\s+.*setup\.py"
    r")\b|[>|&]{1,2}"
)
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api_key|apikey|private_key|"
    r"access_key|refresh_token|cookie)\b\s*([:=])\s*([^\s]+)"
)
BEARER_RE = re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)([^\s]+)")
CLI_SECRET_FLAG_RE = re.compile(
    r"(?i)(--(?:password|passwd|pwd|token|secret|api-key|api_key|apikey|"
    r"access-key|access_key|refresh-token|refresh_token|cookie)(?:=|\s+))([^\s]+)"
)
URI_PASSWORD_RE = re.compile(r"\b(mysql|postgresql|postgres|redis)://([^:\s/@]+):([^@\s]+)@", re.IGNORECASE)


def redact_sensitive(text: str) -> str:
    redacted = BEARER_RE.sub(r"\1[REDACTED]", text)
    redacted = SECRET_ASSIGNMENT_RE.sub(r"\1\2[REDACTED]", redacted)
    redacted = CLI_SECRET_FLAG_RE.sub(r"\1[REDACTED]", redacted)
    redacted = URI_PASSWORD_RE.sub(r"\1://\2:[REDACTED]@", redacted)
    return redacted


def normalize_command(command: str) -> str:
    command = redact_sensitive(command.strip())
    if not command:
        return ""
    try:
        parts = shlex.split(command)
    except ValueError:
        return re.sub(r"\s+", " ", command)
    return " ".join(shlex.quote(part) for part in parts)


def classify_expected_size(command: str, explicit_size: str = "auto") -> str:
    if explicit_size != "auto":
        return explicit_size
    if not command or SMALL_COMMAND_RE.search(command):
        return "small"
    if NOISY_COMMAND_RE.search(command):
        return "large"
    if LARGE_HINT_RE.search(command):
        return "large"
    return "unknown"


def is_mutating_command(command: str) -> bool:
    return bool(MUTATING_COMMAND_RE.search(command))


def evaluate_token_economy_gate(
    *,
    command: str = "",
    expected_output_size: str = "auto",
    context_root: str = "",
    artifact_root: str = "",
    phase: str = "",
    output_kind: str = "",
) -> dict[str, Any]:
    sanitized_command = normalize_command(command)
    size = classify_expected_size(sanitized_command, expected_output_size)
    noisy = bool(NOISY_COMMAND_RE.search(sanitized_command) or size == "large")
    mutating = is_mutating_command(sanitized_command)
    compression_required = noisy or size in {"large", "unknown"} and bool(output_kind in {"terminal", "worker", "browser"})
    raw_artifact_required = compression_required
    context_summary_allowed = True

    if compression_required and mutating:
        recommended_wrapper = "manual-policy-required"
    elif compression_required:
        recommended_wrapper = "explicit"
    else:
        recommended_wrapper = "not_needed"

    if compression_required:
        rewrite_plan_status = "suggest-only"
    else:
        rewrite_plan_status = "not_needed"

    blocked_reason = ""
    if compression_required and not artifact_root:
        blocked_reason = "artifact_root_missing_for_required_raw_output"

    return {
        "artifact_root": artifact_root,
        "blocked_reason": blocked_reason,
        "command": sanitized_command,
        "compression_required": bool(compression_required),
        "context_root": context_root,
        "context_summary_allowed": context_summary_allowed,
        "expected_output_size": size,
        "network": "not-used",
        "no_hook_install": True,
        "phase": phase,
        "preserve_error_output": True,
        "privacy_policy": {
            "network": "not-used",
            "raw_artifact_body": "not-read",
            "telemetry": "disabled",
        },
        "raw_artifact_required": raw_artifact_required,
        "raw_artifact_body_read": False,
        "recommended_wrapper": recommended_wrapper,
        "rewrite_plan_status": rewrite_plan_status,
        "telemetry": "disabled",
        "token_economy_policy": "enabled",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Plan token economy / observation compression for a command.")
    parser.add_argument("--command", default="")
    parser.add_argument("--context-root", default="")
    parser.add_argument("--artifact-root", default="")
    parser.add_argument("--phase", default="")
    parser.add_argument("--output-kind", default="")
    parser.add_argument(
        "--expected-output-size",
        choices=("auto", "small", "medium", "large", "unknown"),
        default="auto",
    )
    parser.add_argument("--format", choices=("json",), default="json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = evaluate_token_economy_gate(
        command=args.command,
        context_root=args.context_root,
        artifact_root=args.artifact_root,
        phase=args.phase,
        output_kind=args.output_kind,
        expected_output_size=args.expected_output_size,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
