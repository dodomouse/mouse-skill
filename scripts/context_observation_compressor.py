#!/usr/bin/env python3
"""Deterministic observation intake compressor for Wuyong Skill Cluster.

This module is TACO/RTK-inspired but aiskill-native: no online planner, no API
key, no hook install, no shell rewrite, and no raw evidence persistence into
CONTEXT_ROOT.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import context_observation_taxonomy as observation_taxonomy


MIN_CONFIDENCE = 0.3
DEFAULT_THRESHOLD = 3000
RAW_ARTIFACT_PLACEHOLDER = "ARTIFACT_ROOT raw artifact link required"

CONTENT_TYPES = {
    "terminal_output",
    "grep_result",
    "file_listing",
    "json_payload",
    "ndjson_payload",
    "test_output",
    "build_output",
    "code_snippet",
    "diff_patch",
    "log_trace",
    "conversation_summary",
    "agent_report",
    "evidence_manifest",
    "interface_definition",
    "protocol_fields",
    "database_schema",
    "config_file",
    "business_rule",
    "test_assertion",
    "security_policy",
    "review_evidence",
    "project_specific_business_chain",
    "sonodaq_business_chain",
    "unknown",
}
RISK_LEVELS = {"low", "medium", "high", "critical"}
FORBIDDEN_COMPRESSION_TYPES = {
    "diff_patch",
    "interface_definition",
    "protocol_fields",
    "database_schema",
    "config_file",
    "business_rule",
    "test_assertion",
    "security_policy",
    "review_evidence",
    "project_specific_business_chain",
    "sonodaq_business_chain",
}
CRITICAL_CONTENT_TYPES = {"project_specific_business_chain", "sonodaq_business_chain"}
HIGH_RISK_CONTENT_TYPES = FORBIDDEN_COMPRESSION_TYPES - CRITICAL_CONTENT_TYPES

ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\].*?\x07")
ERROR_RE = re.compile(
    r"\b(error|errors|failed|failure|failures|traceback|exception|fatal|permission denied|"
    r"no such file|command not found|segmentation fault|panic|assertionerror|"
    r"syntaxerror|module not found|modulenotfounderror|importerror|timeouterror)\b"
    r"|npm ERR!?\b|\bTS\d{4}\b|\bESLint error\b|\bPlaywright timeout\b|"
    r"\bpytest\b.*\bfailed\b|\bgo test\b.*\bFAIL\b|\bFAIL\b",
    re.IGNORECASE,
)
ERROR_CONTEXT_RE = re.compile(
    r"\b(error|errors|failed|failure|failures|traceback|exception|fatal|panic|"
    r"assertionerror|syntaxerror|modulenotfounderror|importerror|timeouterror|"
    r"permission denied|no such file|command not found|segmentation fault)\b"
    r"|npm ERR!?\b|\bTS\d{4}\b|\bFAIL\b|"
    r"^\s*File \".+\", line \d+, in .+|"
    r"[\w./-]+\.(?:py|ts|tsx|js|jsx|go|rs|java|cs):\d+(?::\d+)?|"
    r"\blocator\(|\bgetBy\w+\(",
    re.IGNORECASE,
)
BANNER_PATTERNS = (
    re.compile(r"^Welcome to .*$", re.IGNORECASE),
    re.compile(r"^\* (Documentation|Management|Support):.*$", re.IGNORECASE),
    re.compile(r"^System information as of .*$", re.IGNORECASE),
    re.compile(r"^Last login:.*$", re.IGNORECASE),
)
SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api_key|apikey|private_key|"
    r"access_key|refresh_token)\b\s*([:=])\s*([^\s]+)"
)
BEARER_RE = re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)([^\s]+)")
SECRET_HEADER_RE = re.compile(r"(?im)^(Authorization|Cookie|Set-Cookie)\s*:\s*.*$")
URI_PASSWORD_RE = re.compile(r"\b(mysql|postgresql|postgres|redis)://([^:\s/@]+):([^@\s]+)@", re.IGNORECASE)
CLI_SECRET_FLAG_RE = re.compile(
    r"(?i)(--(?:password|passwd|pwd|token|secret|api-key|api_key|apikey|"
    r"access-key|access_key|refresh-token|refresh_token)\s+)([^\s]+)"
)
JSONISH_COMMAND_RE = re.compile(r"(?i)(\bjson\b|--json\b|--format\s+json\b|\b(jq|yq)\b)")
MUTATING_COMMAND_RE = re.compile(
    r"(?i)\b(git\s+push|git\s+commit|rm\s+-|mv\s+|cp\s+|docker\s+rm|kubectl\s+(apply|delete)|"
    r"npm\s+publish|pnpm\s+publish|pip\s+install|brew\s+install)\b"
)
REDIRECTION_OR_COMPOUND_RE = re.compile(r"(?<![A-Za-z0-9_])(\|\||&&|;|\||>>?|<<?|&>)")
GREP_RESULT_RE = re.compile(r"^[^:\n]+:\d+(?::\d+)?:", re.MULTILINE)
DIFF_RE = re.compile(r"(?m)^(diff --git |@@ |--- |\+\+\+ )")
INTERFACE_RE = re.compile(r"(?i)\b(openapi|swagger|graphql|protobuf|proto3|interface\s+\w+|type\s+\w+\s*=|api contract)\b")
DATABASE_SCHEMA_RE = re.compile(r"(?i)\b(create\s+table|alter\s+table|primary\s+key|foreign\s+key|database schema|migration)\b")
CONFIG_RE = re.compile(r"(?i)(^|\n)\s*[\w.-]+\s*[:=]\s*.+|(\.ya?ml|\.toml|\.ini|\.env|config\.)")
BUSINESS_RULE_RE = re.compile(r"(?i)\b(business rule|业务规则|must|required|shall|禁止|必须|规则)\b")
TEST_ASSERTION_RE = re.compile(r"(?i)\b(assert|expect\(|should equal|测试断言|断言)\b")
SECURITY_POLICY_RE = re.compile(r"(?i)\b(rbac|oauth|jwt|permission|authorization policy|security policy|安全策略|权限)\b")
BUSINESS_CHAIN_RE = re.compile(r"(?i)\b(project_ref|sonodaq)\b")
PRESERVE_ORIGINAL_RE = re.compile(r"(?i)\b(do not compress|preserve original|keep full text|must preserve raw|保留原文|不要压缩|不能压缩)\b")


COMMAND_TAXONOMY: tuple[dict[str, Any], ...] = (
    {
        "family": "git",
        "patterns": (r"\bgit\b", r"\bgh\b", r"\bglab\b"),
        "strategy": "state-machine",
        "expected_savings_pct": 70,
    },
    {
        "family": "pytest",
        "patterns": (r"\bpytest\b", r"\bpython(?:3)?\s+-m\s+pytest\b"),
        "strategy": "state-machine",
        "expected_savings_pct": 80,
    },
    {
        "family": "typescript",
        "patterns": (r"\btsc\b", r"\btsserver\b"),
        "strategy": "state-machine",
        "expected_savings_pct": 80,
    },
    {
        "family": "eslint",
        "patterns": (r"\beslint\b", r"\bbiome\b", r"\boxlint\b"),
        "strategy": "text-filter",
        "expected_savings_pct": 75,
    },
    {
        "family": "playwright",
        "patterns": (r"\bplaywright\b",),
        "strategy": "state-machine",
        "expected_savings_pct": 75,
    },
    {
        "family": "docker",
        "patterns": (r"\bdocker\b", r"\bdocker\s+compose\b"),
        "strategy": "text-filter",
        "expected_savings_pct": 65,
    },
    {
        "family": "json",
        "patterns": (r"\bjq\b", r"\byq\b", r"--json\b", r"--format\s+json\b"),
        "strategy": "json-summary",
        "expected_savings_pct": 80,
    },
    {
        "family": "package-manager",
        "patterns": (r"\b(pip|npm|pnpm|yarn|uv|cargo|go|gradle|mvn)\b",),
        "strategy": "text-filter",
        "expected_savings_pct": 70,
    },
    {
        "family": "file-listing",
        "patterns": (r"\b(ls|find|rg|grep|cat|head|tail)\b",),
        "strategy": "text-filter",
        "expected_savings_pct": 60,
    },
)


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def _dict_list(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, dict):
        return [dict(value)]
    if isinstance(value, list):
        return [dict(item) for item in value if isinstance(item, dict)]
    return []


@dataclass
class CompressionRule:
    rule_id: str
    trigger_regex: str = ""
    description: str = ""
    match_command: list[str] = field(default_factory=list)
    strip_ansi: bool = True
    replace: list[dict[str, str]] = field(default_factory=list)
    match_output: list[str] = field(default_factory=list)
    match_output_unless_error: list[str] = field(default_factory=list)
    strip_lines_matching: list[str] = field(default_factory=list)
    keep_lines_matching: list[str] = field(default_factory=list)
    truncate_lines_at: int | None = None
    head_lines: int | None = None
    tail_lines: int | None = None
    on_empty: str = "preserve"
    expected_savings_floor_pct: float | None = None
    artifact_link_required: bool = True
    inline_tests: list[dict[str, Any]] = field(default_factory=list)
    preserve_errors: bool = True
    keep_patterns: list[str] = field(default_factory=list)
    strip_patterns: list[str] = field(default_factory=list)
    keep_first_n: int = 5
    keep_last_n: int = 10
    max_lines: int | None = None
    summary_header: str | None = None
    priority: int = 42
    confidence: float = 1.0
    times_applied: int = 0
    times_complained: int = 0
    source: str = "builtin"
    upstream_inspired_by: str = "multimodal-art-projection/TACO"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CompressionRule":
        missing = [field_name for field_name in ("rule_id",) if not data.get(field_name)]
        if missing:
            raise ValueError(f"compression rule missing required fields: {', '.join(missing)}")
        if not data.get("trigger_regex") and not data.get("match_command"):
            raise ValueError("compression rule missing required fields: trigger_regex or match_command")
        return cls(
            rule_id=str(data["rule_id"]),
            trigger_regex=str(data.get("trigger_regex") or ""),
            description=str(data.get("description") or ""),
            match_command=_string_list(data.get("match_command", [])),
            strip_ansi=bool(data.get("strip_ansi", True)),
            replace=_dict_list(data.get("replace", [])),
            match_output=_string_list(data.get("match_output", [])),
            match_output_unless_error=_string_list(data.get("match_output_unless_error", [])),
            strip_lines_matching=_string_list(data.get("strip_lines_matching", [])),
            keep_lines_matching=_string_list(data.get("keep_lines_matching", [])),
            truncate_lines_at=None if data.get("truncate_lines_at") is None else int(data["truncate_lines_at"]),
            head_lines=None if data.get("head_lines") is None else int(data["head_lines"]),
            tail_lines=None if data.get("tail_lines") is None else int(data["tail_lines"]),
            on_empty=str(data.get("on_empty") or "preserve"),
            expected_savings_floor_pct=(
                None
                if data.get("expected_savings_floor_pct") is None
                else float(data["expected_savings_floor_pct"])
            ),
            artifact_link_required=bool(data.get("artifact_link_required", True)),
            inline_tests=_dict_list(data.get("inline_tests", [])),
            preserve_errors=bool(data.get("preserve_errors", True)),
            keep_patterns=[str(item) for item in data.get("keep_patterns", [])],
            strip_patterns=[str(item) for item in data.get("strip_patterns", [])],
            keep_first_n=int(data.get("keep_first_n", 5)),
            keep_last_n=int(data.get("keep_last_n", 10)),
            max_lines=None if data.get("max_lines") is None else int(data["max_lines"]),
            summary_header=None if data.get("summary_header") is None else str(data["summary_header"]),
            priority=int(data.get("priority", 42)),
            confidence=float(data.get("confidence", 1.0)),
            times_applied=int(data.get("times_applied", 0)),
            times_complained=int(data.get("times_complained", 0)),
            source=str(data.get("source") or "custom"),
            upstream_inspired_by=str(
                data.get("upstream_inspired_by") or "multimodal-art-projection/TACO"
            ),
        )


@dataclass
class CompressionResult:
    status: str
    command: str
    original_length: int
    compressed_length: int
    applied_rules: list[str]
    output: str
    missing_full_output_warning: bool
    uncovered_big_output: dict[str, Any] | None = None
    source_reference: str = ""
    artifact_link: str = RAW_ARTIFACT_PLACEHOLDER
    command_family: str = "unknown"
    compression_strategy: str = "text-filter"
    token_savings_ledger: dict[str, Any] = field(default_factory=dict)
    full_output_recovery: dict[str, Any] = field(default_factory=dict)
    rewrite_suggestion: dict[str, Any] | None = None
    context_artifact_boundary: dict[str, Any] = field(default_factory=dict)
    blocked_reason: str = ""
    context_write_allowed: bool = True
    content_type: str = "terminal_output"
    risk_level: str = "low"
    recall_required: bool = False
    recall_reason: str = ""
    forbidden_compression_reason: str = ""
    summary: str = ""
    key_facts: list[str] = field(default_factory=list)
    key_signals: list[str] = field(default_factory=list)
    evidence_refs: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    line_count: int = 0
    line_range: str = ""

    def to_event(self) -> dict[str, Any]:
        recovery = self.full_output_recovery or {}
        return {
            "type": "context_observation_compression",
            "timestamp": time.time(),
            "status": self.status,
            "command": self.command,
            "content_type": self.content_type,
            "risk_level": self.risk_level,
            "command_family": self.command_family,
            "compression_strategy": self.compression_strategy,
            "original_length": self.original_length,
            "compressed_length": self.compressed_length,
            "applied_rules": self.applied_rules,
            "missing_full_output_warning": self.missing_full_output_warning,
            "uncovered_big_output": bool(self.uncovered_big_output),
            "source_reference": self.source_reference,
            "artifact_link": self.artifact_link,
            "raw_artifact_complete": recovery.get("raw_artifact_complete"),
            "raw_artifact_integrity": recovery.get("raw_artifact_integrity"),
            "full_output_recovery_status": recovery.get("full_output_recovery_status") or recovery.get("status"),
            "full_output_hint_label": recovery.get("full_output_hint_label"),
            "token_savings_ledger": self.token_savings_ledger,
            "full_output_recovery": self.full_output_recovery,
            "rewrite_suggestion": self.rewrite_suggestion,
            "context_artifact_boundary": self.context_artifact_boundary,
            "blocked_reason": self.blocked_reason,
            "context_write_allowed": self.context_write_allowed,
            "recall_required": self.recall_required,
            "recall_reason": self.recall_reason,
            "forbidden_compression_reason": self.forbidden_compression_reason,
        }


def builtin_seed_rules() -> list[CompressionRule]:
    return [
        CompressionRule(
            rule_id="seed_git_transfer_noise",
            trigger_regex=r"\bgit\b\s+(clone|fetch|pull|push|checkout|submodule)",
            description="Remove git transfer progress while keeping final state and diagnostics.",
            keep_patterns=[
                r"\bfatal:",
                r"\berror:",
                r"\bwarning:",
                r"Already up to date",
                r"Cloning into",
                r"branch\s+\S+\s+->",
                r"HEAD is now at",
            ],
            strip_patterns=[
                r"Enumerating objects: \d+, done\.",
                r"Counting objects: +\d+% \(\d+/\d+\)",
                r"Counting objects: \d+, done\.",
                r"Compressing objects: +\d+% \(\d+/\d+\)",
                r"Compressing objects: \d+, done\.",
                r"Receiving objects: +\d+% \(\d+/\d+\)",
                r"Receiving objects: \d+, done\.",
                r"Resolving deltas: +\d+% \(\d+/\d+\)",
                r"Resolving deltas: \d+, done\.",
                r"remote: (Enumerating|Counting|Compressing|Total) objects:",
                r"^hint: ",
            ],
            keep_first_n=3,
            keep_last_n=5,
            summary_header="[git output compressed: transfer progress removed]",
            priority=30,
            confidence=0.8,
        ),
        CompressionRule(
            rule_id="seed_pip_install_noise",
            trigger_regex=r"\bpip3?\s+install\b",
            description="Compress pip install chatter while preserving warnings, errors, and success summary.",
            keep_patterns=[
                r"\bERROR:",
                r"\berror:",
                r"Successfully installed",
                r"Could not",
                r"Traceback",
                r"WARNING:",
            ],
            strip_patterns=[
                r"^\s*Collecting \S+",
                r"^\s*Downloading \S+",
                r"^\s*Requirement already satisfied",
                r"^\s*Using cached",
                r"^\s*Installing collected packages",
            ],
            keep_first_n=3,
            keep_last_n=5,
            summary_header="[pip install output compressed]",
            priority=45,
            confidence=0.8,
        ),
        CompressionRule(
            rule_id="seed_apt_install_noise",
            trigger_regex=r"\bapt(?:-get)?\s+(install|update|upgrade)\b",
            description="Compress apt package download/unpack noise while keeping package state and errors.",
            keep_patterns=[
                r"\bE:",
                r"\bErr:",
                r"\berror:",
                r"dpkg: error",
                r"Unable to locate package",
                r"Reading package lists",
                r"Building dependency tree",
            ],
            strip_patterns=[
                r"^Setting up \S+",
                r"^Unpacking \S+",
                r"^Get:\d+",
                r"^Preparing to unpack",
                r"^Selecting previously unselected package",
            ],
            keep_first_n=2,
            keep_last_n=4,
            summary_header="[apt output compressed]",
            priority=50,
            confidence=0.8,
        ),
        CompressionRule(
            rule_id="seed_node_install_noise",
            trigger_regex=r"\b(npm|yarn|pnpm)\s+(install|add|ci)\b",
            description="Compress npm/yarn/pnpm progress and package listing noise while keeping audit and errors.",
            keep_patterns=[
                r"\berr(or)?\b",
                r"\bWARN(ING)?\b",
                r"added \d+ packages",
                r"audited \d+ packages",
                r"found \d+ vulnerabilities",
                r"Done in ",
            ],
            strip_patterns=[
                r"^\s*(npm )?http fetch ",
                r"^\s*(npm )?timing ",
                r"^\s*(npm )?silly ",
                r"^\s*(npm )?verbose ",
                r"^\s*(resolved|reused|downloaded|added) ",
                r"^\s*[|/\\-]\s*$",
            ],
            keep_first_n=4,
            keep_last_n=8,
            summary_header="[node install output compressed]",
            priority=52,
            confidence=0.75,
        ),
        CompressionRule(
            rule_id="seed_pytest_pass_noise",
            trigger_regex=r"\b(pytest|python3?\s+-m\s+pytest)\b",
            description="Compress normal pytest pass progress but preserve failures by global error guard.",
            keep_patterns=[
                r"=+ .* passed",
                r"\bpassed\b",
                r"\bskipped\b",
                r"\bwarnings? in\b",
            ],
            strip_patterns=[
                r"^\s*\S+::\S+\s+PASSED\s*$",
                r"^\s*\.+\s*\[\s*\d+%\]",
                r"^collecting \.\.\.",
                r"^collected \d+ items",
            ],
            keep_first_n=4,
            keep_last_n=6,
            max_lines=30,
            summary_header="[pytest pass output compressed]",
            priority=54,
            confidence=0.75,
        ),
        CompressionRule(
            rule_id="seed_compiler_command_noise",
            trigger_regex=r"\b(make|cmake|ninja|gcc|g\+\+|clang|cc)\b",
            description="Remove repetitive long compiler command lines while keeping warnings and errors.",
            keep_patterns=[
                r"\berror:",
                r"\bwarning:",
                r"\bundefined reference",
                r": fatal error:",
                r"make\[\d+\]: \*\*\*",
                r"^ld:",
            ],
            strip_patterns=[
                r"^\s*(gcc|g\+\+|clang|cc|c\+\+)\s+.{180,}",
                r"^\s*\[\s*\d+%\]\s+Building ",
            ],
            keep_first_n=5,
            keep_last_n=10,
            max_lines=40,
            summary_header="[compiler output compressed]",
            priority=60,
            confidence=0.75,
        ),
        CompressionRule(
            rule_id="seed_playdown_worker_progress_noise",
            trigger_regex=r"\b(playdown|worker|supervisor)\b",
            description="Compress repetitive playdown worker heartbeat/progress lines.",
            keep_patterns=[
                r"\b(blocked|failed|partial|done|result|gate_status)\b",
                r"\bdecision_request\b",
                r"\bblocker\b",
            ],
            strip_patterns=[
                r"heartbeat",
                r"progress_pct",
                r"current_action",
                r"polling worker",
            ],
            keep_first_n=5,
            keep_last_n=10,
            max_lines=35,
            summary_header="[playdown worker progress compressed]",
            priority=62,
            confidence=0.7,
        ),
        CompressionRule(
            rule_id="seed_browser_artifact_listing_noise",
            trigger_regex=r"\b(playwright|pytest|browser|find|ls)\b.*\b(screenshot|trace|video|artifact|artifacts)\b",
            description="Compress long browser/test artifact listings while keeping manifest-relevant paths.",
            keep_patterns=[
                r"artifact-manifest",
                r"trace\.zip",
                r"\.png",
                r"\.webm",
                r"\.har",
                r"\bERROR\b",
            ],
            strip_patterns=[
                r"^\s*\d+\s+",
                r"^total \d+",
                r"^\s*drwx",
                r"^\s*-rw",
            ],
            keep_first_n=5,
            keep_last_n=8,
            max_lines=40,
            summary_header="[browser/test artifact listing compressed]",
            priority=64,
            confidence=0.7,
        ),
    ]


def load_rules(path: str | Path | None = None) -> list[CompressionRule]:
    rules = {rule.rule_id: rule for rule in builtin_seed_rules()}
    if path is None:
        return sorted(rules.values(), key=lambda rule: rule.priority)

    rule_path = Path(path)
    data = json.loads(rule_path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "rules" in data:
        raw_rules = data["rules"]
    elif isinstance(data, list):
        raw_rules = data
    elif isinstance(data, dict) and "rule_id" in data:
        raw_rules = [data]
    else:
        raise ValueError("rules file must be a rule object, a rule list, or an object with a rules list")

    for raw_rule in raw_rules:
        rule = CompressionRule.from_dict(raw_rule)
        rules[rule.rule_id] = rule
    return sorted(rules.values(), key=lambda rule: rule.priority)


def clean_terminal_text(text: str) -> str:
    text = ANSI_RE.sub("", text)
    text = re.sub(r"\r(?!\n)", "\n", text)
    lines = []
    for line in text.splitlines():
        if any(pattern.search(line) for pattern in BANNER_PATTERNS):
            continue
        lines.append(line.rstrip())
    return "\n".join(lines).strip("\n")


def redact_sensitive(text: str) -> str:
    text = BEARER_RE.sub(r"\1[REDACTED]", text)
    text = SECRET_HEADER_RE.sub(lambda match: f"{match.group(1)}: [REDACTED]", text)
    text = URI_PASSWORD_RE.sub(lambda match: f"{match.group(1)}://{match.group(2)}:[REDACTED]@", text)
    text = CLI_SECRET_FLAG_RE.sub(r"\1[REDACTED]", text)
    return SENSITIVE_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", text)


def has_error_signal(text: str) -> bool:
    return bool(ERROR_RE.search(text))


def build_failure_focus_output(text: str, threshold: int = DEFAULT_THRESHOLD) -> tuple[str, bool]:
    """Preserve error locator context while avoiding raw-body context floods."""
    lines = text.splitlines()
    if len(text) <= threshold and len(lines) <= 120:
        return text, False

    selected: dict[int, str] = {}
    head_n = min(12, len(lines))
    tail_n = min(16, len(lines))
    for idx in range(head_n):
        selected[idx] = lines[idx]
    for idx in range(max(0, len(lines) - tail_n), len(lines)):
        selected[idx] = lines[idx]

    for idx, line in enumerate(lines):
        if ERROR_CONTEXT_RE.search(line):
            for context_idx in range(max(0, idx - 2), min(len(lines), idx + 4)):
                selected[context_idx] = lines[context_idx]

    ordered = sorted(selected)
    compacted: list[str] = [
        "[failure-focused observation: error signals preserved; full output is available via artifact_link]"
    ]
    previous = -1
    omitted_total = 0
    for idx in ordered:
        if previous >= 0 and idx > previous + 1:
            omitted = idx - previous - 1
            omitted_total += omitted
            compacted.append(f"[... {omitted} non-error lines omitted ...]")
        compacted.append(lines[idx])
        previous = idx
        if len(compacted) >= 160:
            remaining = len(lines) - idx - 1
            if remaining > 0:
                omitted_total += remaining
                compacted.append(f"[... {remaining} additional lines omitted ...]")
            break

    output = "\n".join(compacted)
    return output, bool(omitted_total or len(output) < len(text))


def estimate_tokens(text: str) -> int:
    """Return a deterministic rough token estimate for metadata-only ledgers."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def classify_command(command: str) -> dict[str, Any]:
    redacted_command = redact_sensitive(command)
    for entry in COMMAND_TAXONOMY:
        for pattern in entry["patterns"]:
            if re.search(pattern, redacted_command, re.IGNORECASE):
                return {
                    "family": entry["family"],
                    "strategy": entry["strategy"],
                    "matched_pattern": pattern,
                    "confidence": 0.8,
                    "expected_savings_pct": entry["expected_savings_pct"],
                }
    return {
        "family": "unknown",
        "strategy": "text-filter",
        "matched_pattern": "",
        "confidence": 0.2,
        "expected_savings_pct": 0,
    }


def _try_parse_json(text: str) -> Any | None:
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return None


def _try_parse_ndjson(text: str) -> list[Any] | None:
    values: list[Any] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped[0] not in "{[":
            return None
        try:
            values.append(json.loads(stripped))
        except json.JSONDecodeError:
            return None
    return values if len(values) >= 2 else None


def normalize_content_type(value: str | None) -> str:
    normalized = (value or "").strip().replace("-", "_")
    return normalized if normalized in CONTENT_TYPES else ""


def normalize_risk_level(value: str | None) -> str:
    normalized = (value or "").strip().lower()
    return normalized if normalized in RISK_LEVELS else ""


def detect_content_type(command: str, text: str, explicit: str = "") -> str:
    explicit_type = normalize_content_type(explicit)
    if explicit_type:
        return explicit_type
    command_text = command.lower()
    stripped = text.strip()
    if _try_parse_ndjson(stripped) is not None:
        return "ndjson_payload"
    if _try_parse_json(stripped) is not None:
        return "json_payload"
    if DIFF_RE.search(stripped):
        return "diff_patch"
    if BUSINESS_CHAIN_RE.search(stripped):
        lower = stripped.lower()
        if "project_ref" in lower:
            return "project_specific_business_chain"
        if "sonodaq" in lower:
            return "sonodaq_business_chain"
    if "# evidence manifest" in stripped.lower() or "evidence_refs" in stripped:
        return "evidence_manifest"
    if re.search(r"(?i)\b(agent report|agent_id|runtime_agent_id|spawn_call_id)\b", stripped):
        return "agent_report"
    if re.search(r"(?i)\b(conversation summary|对话摘要|handoff summary)\b", stripped):
        return "conversation_summary"
    if GREP_RESULT_RE.search(stripped) or re.search(r"\b(rg|grep)\b", command_text):
        return "grep_result"
    if re.search(r"\b(ls|find|tree)\b", command_text) and len(stripped.splitlines()) >= 3:
        return "file_listing"
    if re.search(r"\b(pytest|jest|vitest|go test|cargo test|mvn test|gradle test)\b", command_text):
        return "test_output"
    if re.search(r"\b(build|tsc|make|cmake|ninja|webpack|vite)\b", command_text):
        return "build_output"
    if has_error_signal(stripped) or re.search(r"(?m)^\d{4}-\d{2}-\d{2}[ T].*\b(ERROR|WARN|INFO)\b", stripped):
        return "log_trace"
    if SECURITY_POLICY_RE.search(stripped):
        return "security_policy"
    if DATABASE_SCHEMA_RE.search(stripped):
        return "database_schema"
    if INTERFACE_RE.search(stripped):
        return "interface_definition"
    if re.search(r"(?i)\b(protocol field|wire format|message field|字段协议|协议字段)\b", stripped):
        return "protocol_fields"
    if TEST_ASSERTION_RE.search(stripped):
        return "test_assertion"
    if BUSINESS_RULE_RE.search(stripped):
        return "business_rule"
    if CONFIG_RE.search(command_text) and re.search(r"(?i)\b(cat|show|print|type)\b", command_text):
        return "config_file"
    if re.search(r"(?m)^\s*(def |class |function |import |export |package |fn |pub fn |interface )", stripped):
        return "code_snippet"
    if command.strip():
        return "terminal_output"
    return "unknown"


def infer_risk_level(content_type: str, text: str, explicit: str = "", threshold: int = DEFAULT_THRESHOLD) -> str:
    explicit_risk = normalize_risk_level(explicit)
    if explicit_risk:
        return explicit_risk
    if content_type in CRITICAL_CONTENT_TYPES:
        return "critical"
    if content_type in HIGH_RISK_CONTENT_TYPES:
        return "high"
    if has_error_signal(text):
        return "high"
    if PRESERVE_ORIGINAL_RE.search(text):
        return "critical"
    if content_type in {"code_snippet", "evidence_manifest", "agent_report", "conversation_summary"}:
        return "medium"
    if content_type in {"json_payload", "ndjson_payload", "grep_result"} and len(text) > threshold:
        return "medium"
    if content_type == "unknown" and len(text) > threshold:
        return "medium"
    return "low"


def should_index_without_compression(content_type: str, risk_level: str, text: str) -> bool:
    if content_type in FORBIDDEN_COMPRESSION_TYPES:
        return True
    if PRESERVE_ORIGINAL_RE.search(text):
        return True
    if risk_level == "critical":
        return True
    if risk_level == "high" and not has_error_signal(text):
        return True
    return False


def build_evidence_refs(source_reference: str, artifact_link: str) -> list[dict[str, str]]:
    refs: list[dict[str, str]] = []
    if source_reference:
        refs.append({"type": "source_reference", "ref": source_reference})
    if artifact_link and artifact_link != RAW_ARTIFACT_PLACEHOLDER:
        refs.append({"type": "artifact_link", "ref": artifact_link})
    return refs


def extract_key_signals(text: str, content_type: str, limit: int = 8) -> list[str]:
    signals: list[str] = []
    patterns: list[re.Pattern[str]] = []
    if content_type == "diff_patch":
        patterns = [re.compile(r"^(diff --git|@@|\+\+\+ |--- )")]
    elif content_type == "grep_result":
        patterns = [GREP_RESULT_RE]
    elif content_type == "database_schema":
        patterns = [re.compile(r"(?i)\b(create table|alter table|primary key|foreign key)\b")]
    elif content_type == "interface_definition":
        patterns = [INTERFACE_RE]
    elif content_type == "log_trace":
        patterns = [ERROR_CONTEXT_RE]
    else:
        patterns = [ERROR_CONTEXT_RE, BUSINESS_CHAIN_RE]
    for line in text.splitlines():
        compact = line.strip()
        if not compact:
            continue
        if any(pattern.search(compact) for pattern in patterns):
            signals.append(compact[:240])
        if len(signals) >= limit:
            break
    if not signals:
        for line in text.splitlines()[:limit]:
            compact = line.strip()
            if compact:
                signals.append(compact[:160])
    return signals[:limit]


def indexed_observation_text(
    *,
    content_type: str,
    risk_level: str,
    text: str,
    source_reference: str,
    artifact_link: str,
    reason: str,
) -> str:
    line_count = len(text.splitlines())
    key_signals = extract_key_signals(text, content_type)
    payload = {
        "content_type": content_type,
        "risk_level": risk_level,
        "line_count": line_count,
        "line_range": f"1-{line_count}" if line_count else "",
        "source_reference": source_reference or "input stream",
        "artifact_link": artifact_link,
        "forbidden_compression_reason": reason,
        "recall_required": True,
        "recall_reason": "High-risk content is indexed only; inspect source_reference or artifact_link before relying on details.",
        "key_signals": key_signals,
        "warning": "This index is not a substitute for the original high-risk content.",
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


def build_summary(status: str, output: str, content_type: str, risk_level: str) -> str:
    if status in {"indexed_without_compression", "preserved_due_to_risk"}:
        return f"{content_type} was indexed without ordinary summarization because risk_level={risk_level}."
    first_line = next((line.strip() for line in output.splitlines() if line.strip()), "")
    return first_line[:240] if first_line else f"{content_type} observation status: {status}"


def _describe_json_shape(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        keys = sorted(str(key) for key in value.keys())
        return {
            "type": "object",
            "key_count": len(keys),
            "keys": keys[:20],
            "truncated_keys": max(0, len(keys) - 20),
        }
    if isinstance(value, list):
        item_types = sorted({type(item).__name__ for item in value[:50]})
        sample_keys: list[str] = []
        if value and isinstance(value[0], dict):
            sample_keys = sorted(str(key) for key in value[0].keys())[:20]
        return {
            "type": "array",
            "item_count": len(value),
            "sample_item_types": item_types,
            "sample_item_keys": sample_keys,
        }
    return {"type": type(value).__name__}


def summarize_json_value(value: Any, label: str) -> str:
    shape = _describe_json_shape(value)
    lines = [
        f"[{label} compressed: values omitted, shape retained]",
        json.dumps(shape, ensure_ascii=False, sort_keys=True),
    ]
    return "\n".join(lines)


def summarize_grep_result(text: str) -> tuple[str, bool]:
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    seen: set[str] = set()
    unique: list[str] = []
    duplicate_count = 0
    for line in lines:
        if line in seen:
            duplicate_count += 1
            continue
        seen.add(line)
        unique.append(line)
    if len(unique) > 40:
        duplicate_count += len(unique) - 40
        unique = unique[:20] + [f"[... {len(seen) - 40} additional unique grep lines omitted ...]"] + unique[-20:]
    output = "\n".join(
        [
            "[grep result compressed: duplicate hits removed; recall artifact_link for full result]",
            f"total_lines={len(lines)} unique_lines={len(seen)} duplicates_or_omitted={duplicate_count}",
            *unique,
        ]
    )
    return output, duplicate_count > 0 or len(output) < len(text)


def select_compression_strategy(
    command: str,
    cleaned_text: str,
    matched_rules: list[str] | None = None,
) -> str:
    if _try_parse_ndjson(cleaned_text) is not None:
        return "ndjson-summary"
    if _try_parse_json(cleaned_text) is not None or JSONISH_COMMAND_RE.search(command):
        return "json-summary"
    classification = classify_command(command)
    if classification["strategy"] == "state-machine":
        return "state-machine"
    if matched_rules:
        return "text-filter"
    return str(classification["strategy"])


def build_token_savings_ledger(
    original_text: str,
    compressed_text: str,
    status: str,
    strategy: str,
    command_family: str,
) -> dict[str, Any]:
    original_tokens = estimate_tokens(original_text)
    compressed_tokens = estimate_tokens(compressed_text)
    saved_tokens = max(0, original_tokens - compressed_tokens)
    savings_pct = round((saved_tokens / original_tokens) * 100, 2) if original_tokens else 0.0
    return {
        "ledger_scope": "metadata-only",
        "command_family": command_family,
        "compression_strategy": strategy,
        "compression_status": status,
        "input_chars": len(original_text),
        "output_chars": len(compressed_text),
        "saved_chars": max(0, len(original_text) - len(compressed_text)),
        "input_tokens_estimate": original_tokens,
        "output_tokens_estimate": compressed_tokens,
        "saved_tokens_estimate": saved_tokens,
        "savings_pct_estimate": savings_pct,
        "economics_dashboard": "not-adopted",
    }


def normalize_artifact_integrity(
    artifact_integrity: str = "complete",
    recovery_status: str = "",
) -> str:
    integrity = (artifact_integrity or "").strip().lower()
    status = (recovery_status or "").strip().lower()
    if status:
        if "truncated" in status and "redacted" in status:
            return "truncated_and_redacted"
        if "truncated" in status:
            return "truncated"
        if "redacted" in status:
            return "redacted"
        if "complete" in status or status == "linked":
            return "complete"
    if integrity in {"complete", "truncated", "redacted", "truncated_and_redacted"}:
        return integrity
    return "complete"


def recovery_status_for_integrity(integrity: str) -> str:
    if integrity == "truncated_and_redacted":
        return "linked_truncated_redacted"
    if integrity == "truncated":
        return "linked_truncated"
    if integrity == "redacted":
        return "linked_redacted"
    return "linked_complete"


def hint_label_for_integrity(integrity: str) -> str:
    if integrity in {"redacted", "truncated_and_redacted"}:
        return "redacted captured output"
    if integrity == "truncated":
        return "captured output"
    return "full output"


def build_full_output_recovery(
    status: str,
    artifact_link: str,
    strategy: str,
    artifact_integrity: str = "complete",
    recovery_status: str = "",
) -> dict[str, Any]:
    required = status in {"compressed", "preserved_due_to_error", "not_needed", "blocked"}
    linked = bool(artifact_link and artifact_link != RAW_ARTIFACT_PLACEHOLDER)
    integrity = normalize_artifact_integrity(artifact_integrity, recovery_status)
    linked_status = recovery_status_for_integrity(integrity)
    hint_label = hint_label_for_integrity(integrity)
    return {
        "required": required,
        "status": (
            linked_status
            if required and linked
            else "artifact_link_required"
            if required
            else "not_needed"
        ),
        "artifact_link": artifact_link,
        "raw_artifact_complete": linked and integrity == "complete",
        "raw_artifact_integrity": integrity,
        "full_output_recovery_status": linked_status if required and linked else "",
        "full_output_hint_label": hint_label if linked else "",
        "full_output_hint": f"[{hint_label}: {artifact_link}]" if linked else "",
        "strategy": strategy,
        "raw_output_policy": "ARTIFACT_ROOT-only",
    }


def artifact_link_missing(artifact_link: str) -> bool:
    return not artifact_link or artifact_link == RAW_ARTIFACT_PLACEHOLDER


def build_context_artifact_boundary() -> dict[str, Any]:
    return {
        "context_root_allowed": "compressed Markdown, metadata, ledger, manifest, summary",
        "artifact_root_required_for": "raw logs, terminal transcripts, screenshots, traces, JSON payloads, videos, binary artifacts",
        "raw_evidence_policy": "artifact-root-only",
        "secret_policy": "redact-before-context; never persist secrets",
    }


def suggest_rewrite_guard(command: str, classification: dict[str, Any]) -> dict[str, Any]:
    redacted_command = redact_sensitive(command)
    base = {
        "mode": "suggest-only",
        "auto_rewrite_enabled": False,
        "hook_install_allowed": False,
        "patch_shell_profile_allowed": False,
        "patch_agent_settings_allowed": False,
        "requires_policy_decision": True,
        "command_family": classification["family"],
    }
    if REDIRECTION_OR_COMPOUND_RE.search(redacted_command):
        return {
            **base,
            "suggestion_status": "blocked",
            "blocked_reason": "compound command or redirection requires explicit review before observation wrapping",
            "suggested_wrapper": "",
        }
    if classification["family"] == "unknown":
        return {
            **base,
            "suggestion_status": "not_available",
            "blocked_reason": "no conservative command taxonomy match",
            "suggested_wrapper": "",
        }
    wrapper = (
        "python3 scripts/context_observation_compressor.py "
        f"--command {shlex.quote(redacted_command)} "
        "--input-file <ARTIFACT_ROOT>/<run-id>/raw-output/<command>.txt "
        "--artifact-link <ARTIFACT_ROOT>/<run-id>/raw-output/<command>.txt "
        "--format markdown"
    )
    if MUTATING_COMMAND_RE.search(redacted_command):
        return {
            **base,
            "suggestion_status": "manual-policy-required",
            "blocked_reason": "mutating command output can be observed only after the command itself is policy-approved",
            "suggested_wrapper": wrapper,
        }
    return {
        **base,
        "suggestion_status": "available",
        "blocked_reason": "",
        "suggested_wrapper": wrapper,
    }


def _compile_patterns(patterns: list[str]) -> list[re.Pattern[str]]:
    compiled: list[re.Pattern[str]] = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern, re.IGNORECASE))
        except re.error:
            continue
    return compiled


def _patterns_match_any(patterns: list[str], text: str) -> bool:
    for pattern in patterns:
        try:
            if re.search(pattern, text, re.IGNORECASE | re.MULTILINE):
                return True
        except re.error:
            continue
    return False


def _rule_matches(rule: CompressionRule, command: str, text: str) -> bool:
    if rule.confidence < MIN_CONFIDENCE:
        return False
    if rule.preserve_errors and has_error_signal(text):
        return False
    try:
        command_matched = (
            _patterns_match_any(rule.match_command, command)
            if rule.match_command
            else bool(rule.trigger_regex and re.search(rule.trigger_regex, command, re.IGNORECASE))
        )
    except re.error:
        return False
    if not command_matched:
        return False
    if rule.match_output and not _patterns_match_any(rule.match_output, text):
        return False
    if rule.match_output_unless_error:
        if has_error_signal(text):
            return False
        if not _patterns_match_any(rule.match_output_unless_error, text):
            return False
    return True


def _fit_line_to_chars(line: str, limit: int | None) -> tuple[str, bool]:
    if limit is None or limit <= 0 or len(line) <= limit:
        return line, False
    suffix = " ... [truncated]"
    return line[: max(1, limit - len(suffix))] + suffix, True


def _apply_rule(text: str, rule: CompressionRule) -> tuple[str, bool]:
    working = ANSI_RE.sub("", text) if rule.strip_ansi else text
    for replacement in rule.replace:
        pattern = str(replacement.get("pattern") or replacement.get("match") or "")
        if not pattern:
            continue
        replacement_text = str(replacement.get("with", replacement.get("replacement", "")))
        try:
            working = re.sub(pattern, replacement_text, working, flags=re.MULTILINE)
        except re.error:
            continue

    lines = working.splitlines()
    changed = working != text
    truncated_line_count = 0
    if rule.truncate_lines_at is not None:
        truncated_lines: list[str] = []
        for line in lines:
            truncated_line, truncated = _fit_line_to_chars(line, rule.truncate_lines_at)
            truncated_lines.append(truncated_line)
            if truncated:
                truncated_line_count += 1
        lines = truncated_lines
        changed = changed or truncated_line_count > 0

    keep_first_n = rule.head_lines if rule.head_lines is not None else rule.keep_first_n
    keep_last_n = rule.tail_lines if rule.tail_lines is not None else rule.keep_last_n
    minimum_lines = keep_first_n + keep_last_n + 5
    has_line_pipeline = bool(rule.strip_patterns or rule.strip_lines_matching or rule.keep_lines_matching or rule.max_lines)
    if len(lines) <= minimum_lines and not has_line_pipeline:
        return "\n".join(lines), changed

    keep_patterns = _compile_patterns(rule.keep_patterns)
    strip_patterns = _compile_patterns(rule.strip_patterns + rule.strip_lines_matching)
    keep_only_patterns = _compile_patterns(rule.keep_lines_matching)
    head = lines[:keep_first_n]
    tail_start = len(lines) - keep_last_n if keep_last_n > 0 else len(lines)
    tail = lines[tail_start:] if keep_last_n > 0 else []
    body = lines[keep_first_n:tail_start]

    filtered_body: list[str] = []
    stripped_count = truncated_line_count
    for line in body:
        if keep_only_patterns and not any(pattern.search(line) for pattern in keep_only_patterns):
            stripped_count += 1
            continue
        if any(pattern.search(line) for pattern in keep_patterns):
            filtered_body.append(line)
            continue
        if any(pattern.search(line) for pattern in strip_patterns):
            stripped_count += 1
            continue
        filtered_body.append(line)

    if rule.max_lines is not None and len(filtered_body) > rule.max_lines:
        stripped_count += len(filtered_body) - rule.max_lines
        half = max(1, rule.max_lines // 2)
        filtered_body = filtered_body[:half] + [f"[... {stripped_count} lines omitted by {rule.rule_id} ...]"] + filtered_body[-half:]

    if stripped_count == 0:
        return "\n".join(lines), changed

    result_lines = list(head)
    if rule.summary_header:
        result_lines.append(f"{rule.summary_header} [{stripped_count} lines removed]")
    else:
        result_lines.append(f"[context observation compressed by {rule.rule_id}: {stripped_count} lines removed]")
    result_lines.extend(filtered_body)
    result_lines.extend(tail)
    if not any(line.strip() for line in result_lines):
        if rule.on_empty == "summary":
            result_lines = [f"[context observation compressed by {rule.rule_id}: empty output after filtering]"]
        elif rule.on_empty == "drop":
            result_lines = []
        else:
            result_lines = lines
    return "\n".join(result_lines), True


def detect_uncovered_big_output(
    text: str,
    command: str,
    applied_rules: list[str],
    threshold: int = DEFAULT_THRESHOLD,
) -> dict[str, Any] | None:
    if len(text) <= threshold or applied_rules:
        return None
    return {
        "signal_type": "uncovered_big_output",
        "command": command,
        "raw_output_length": len(text),
        "rules_applied": [],
        "suggested_action": "propose a conservative CompressionRule; keep raw artifact linked",
    }


def _taxonomy_result_to_text(parsed: dict[str, Any]) -> str:
    return observation_taxonomy.result_to_markdown(parsed).strip()


def _build_result(
    *,
    status: str,
    command: str,
    original_text: str,
    output: str,
    applied_rules: list[str],
    missing_full_output_warning: bool,
    uncovered_big_output: dict[str, Any] | None,
    source_reference: str,
    artifact_link: str,
    strategy: str,
    classification: dict[str, Any],
    artifact_integrity: str = "complete",
    recovery_status: str = "",
    blocked_reason: str = "",
    content_type: str = "terminal_output",
    risk_level: str = "low",
    recall_required: bool | None = None,
    recall_reason: str = "",
    forbidden_compression_reason: str = "",
) -> CompressionResult:
    family = str(classification["family"])
    final_status = status
    final_output = output
    final_blocked_reason = blocked_reason
    context_write_allowed = status not in {"blocked", "invalid"}
    missing_warning = missing_full_output_warning
    if artifact_link_missing(artifact_link):
        final_status = "blocked"
        final_output = (
            "[context observation intake blocked: artifact_link is required "
            "before CONTEXT_ROOT sync]"
        )
        final_blocked_reason = "artifact_link required before writing compressed observation to CONTEXT_ROOT"
        context_write_allowed = False
        missing_warning = True
    evidence_refs = build_evidence_refs(source_reference, artifact_link)
    line_count = len(original_text.splitlines())
    final_recall_required = (
        bool(recall_required)
        if recall_required is not None
        else final_status in {"compressed", "indexed_without_compression", "preserved_due_to_risk", "preserved_due_to_error"}
        or bool(missing_warning)
    )
    final_recall_reason = recall_reason
    if not final_recall_reason and final_recall_required:
        final_recall_reason = "Use artifact_link or source_reference when details are needed."
    warnings: list[str] = []
    if risk_level in {"high", "critical"}:
        warnings.append("high-risk content cannot be replaced by a summary")
    if artifact_link_missing(artifact_link):
        warnings.append("artifact_link is missing; context write is blocked")
    if final_status in {"indexed_without_compression", "preserved_due_to_risk"}:
        warnings.append("indexed observation only; recall original before final claims")
    redacted_original = redact_sensitive(clean_terminal_text(original_text))
    return CompressionResult(
        status=final_status,
        command=redact_sensitive(command),
        original_length=len(original_text),
        compressed_length=len(final_output),
        applied_rules=applied_rules,
        output=final_output,
        missing_full_output_warning=missing_warning,
        uncovered_big_output=uncovered_big_output,
        source_reference=source_reference,
        artifact_link=artifact_link,
        command_family=family,
        compression_strategy=strategy,
        token_savings_ledger=build_token_savings_ledger(
            original_text=original_text,
            compressed_text=final_output,
            status=final_status,
            strategy=strategy,
            command_family=family,
        ),
        full_output_recovery=build_full_output_recovery(
            status=final_status,
            artifact_link=artifact_link,
            strategy=strategy,
            artifact_integrity=artifact_integrity,
            recovery_status=recovery_status,
        ),
        rewrite_suggestion=suggest_rewrite_guard(command, classification),
        context_artifact_boundary=build_context_artifact_boundary(),
        blocked_reason=final_blocked_reason,
        context_write_allowed=context_write_allowed,
        content_type=content_type,
        risk_level=risk_level,
        recall_required=final_recall_required,
        recall_reason=final_recall_reason,
        forbidden_compression_reason=forbidden_compression_reason,
        summary=build_summary(final_status, final_output, content_type, risk_level),
        key_facts=[] if risk_level in {"high", "critical"} else extract_key_signals(final_output, content_type, limit=5),
        key_signals=[] if risk_level in {"high", "critical"} else extract_key_signals(redacted_original, content_type),
        evidence_refs=evidence_refs,
        warnings=warnings,
        line_count=line_count,
        line_range=f"1-{line_count}" if line_count else "",
    )


def compress_observation(
    text: str,
    command: str,
    rules: list[CompressionRule] | None = None,
    preserve_errors: bool = True,
    threshold: int = DEFAULT_THRESHOLD,
    source_reference: str = "",
    artifact_link: str = RAW_ARTIFACT_PLACEHOLDER,
    artifact_integrity: str = "complete",
    recovery_status: str = "",
    event_metadata: dict[str, Any] | None = None,
    content_type: str = "",
    risk_level: str = "",
) -> CompressionResult:
    original_length = len(text)
    classification = classify_command(command)
    cleaned = redact_sensitive(clean_terminal_text(text))
    metadata = event_metadata or {}
    metadata_integrity = str(
        metadata.get("raw_artifact_integrity")
        or metadata.get("artifact_integrity")
        or artifact_integrity
    )
    metadata_recovery_status = str(
        metadata.get("full_output_recovery_status")
        or metadata.get("recovery_status")
        or recovery_status
    )
    detected_content_type = detect_content_type(command, cleaned, content_type)
    detected_risk_level = infer_risk_level(detected_content_type, cleaned, risk_level, threshold)

    if should_index_without_compression(detected_content_type, detected_risk_level, cleaned):
        forbidden_reason = (
            "content type is forbidden for ordinary compression"
            if detected_content_type in FORBIDDEN_COMPRESSION_TYPES
            else "risk level requires original recall"
        )
        index_status = "preserved_due_to_risk" if detected_risk_level == "critical" else "indexed_without_compression"
        indexed_output = indexed_observation_text(
            content_type=detected_content_type,
            risk_level=detected_risk_level,
            text=cleaned,
            source_reference=source_reference,
            artifact_link=artifact_link,
            reason=forbidden_reason,
        )
        return _build_result(
            status=index_status,
            command=command,
            original_text=text,
            output=indexed_output,
            applied_rules=["risk_index"],
            missing_full_output_warning=True,
            uncovered_big_output=None,
            source_reference=source_reference,
            artifact_link=artifact_link,
            strategy="risk-index",
            classification=classification,
            artifact_integrity=metadata_integrity,
            recovery_status=metadata_recovery_status,
            content_type=detected_content_type,
            risk_level=detected_risk_level,
            recall_required=True,
            recall_reason="High-risk content was not compressed; inspect source_reference or artifact_link before using details.",
            forbidden_compression_reason=forbidden_reason,
        )

    taxonomy_spec = observation_taxonomy.select_parser(command, cleaned)
    if taxonomy_spec is not None:
        parsed = observation_taxonomy.parse_observation(command, cleaned, artifact_link)
        parser_status = str(parsed["status"])
        if preserve_errors and has_error_signal(cleaned) and parsed.get("failures") and parser_status == "compressed":
            parsed = {**parsed, "status": "preserved_due_to_error"}
            parser_status = "preserved_due_to_error"
        output = _taxonomy_result_to_text(parsed)
        blocked_reason = ""
        compressor_status = parser_status
        uncovered: dict[str, Any] | None = None
        if parser_status == "uncovered_big_output":
            compressor_status = "blocked"
            uncovered = detect_uncovered_big_output(cleaned, command, [], threshold) or {
                "signal_type": "uncovered_big_output",
                "command": redact_sensitive(command),
                "raw_output_length": len(cleaned),
                "rules_applied": [],
                "suggested_action": "keep raw artifact linked and add a conservative parser/rule",
            }
            blocked_reason = "taxonomy parser returned uncovered_big_output"
        taxonomy_classification = {
            **classification,
            "family": observation_taxonomy.classify_command(command, cleaned)["family"],
            "strategy": parsed["strategy"],
        }
        return _build_result(
            status=compressor_status,
            command=command,
            original_text=text,
            output=output,
            applied_rules=[f"taxonomy:{taxonomy_spec.parser_id}"],
            missing_full_output_warning=(
                bool(parsed["missing_full_output_warning"])
                or (preserve_errors and has_error_signal(cleaned) and len(output) < len(cleaned))
            ),
            uncovered_big_output=uncovered,
            source_reference=source_reference,
            artifact_link=artifact_link,
            strategy=str(parsed["strategy"]),
            classification=taxonomy_classification,
            artifact_integrity=metadata_integrity,
            recovery_status=metadata_recovery_status,
            blocked_reason=blocked_reason,
            content_type=detected_content_type,
            risk_level=detected_risk_level,
            recall_required=parser_status in {"compressed", "preserved_due_to_error"} or bool(uncovered),
            recall_reason="Use artifact_link for full observation details." if parser_status in {"compressed", "preserved_due_to_error"} else "",
        )

    if preserve_errors and has_error_signal(cleaned):
        failure_output, truncated = build_failure_focus_output(cleaned, threshold)
        if truncated and detected_risk_level in {"high", "critical"}:
            failure_output = indexed_observation_text(
                content_type=detected_content_type,
                risk_level=detected_risk_level,
                text=cleaned,
                source_reference=source_reference,
                artifact_link=artifact_link,
                reason="large error/log output is indexed to preserve fidelity",
            )
        return _build_result(
            status="preserved_due_to_error",
            command=command,
            original_text=text,
            output=failure_output,
            applied_rules=["failure_focus"] + (["ansi_banner_cleanup"] if cleaned != text else []),
            missing_full_output_warning=truncated,
            uncovered_big_output=None,
            source_reference=source_reference,
            artifact_link=artifact_link,
            strategy="failure_focus",
            classification=classification,
            artifact_integrity=metadata_integrity,
            recovery_status=metadata_recovery_status,
            content_type=detected_content_type,
            risk_level=detected_risk_level,
            recall_required=truncated or detected_risk_level in {"high", "critical"},
            recall_reason="Error output requires raw artifact recall before final claims.",
            forbidden_compression_reason="error fidelity has priority over token saving",
        )

    json_value = _try_parse_json(cleaned)
    if json_value is not None:
        json_output = summarize_json_value(json_value, "json output")
        json_status = "compressed" if len(json_output) < original_length else "not_needed"
        json_rendered = json_output if json_status == "compressed" else cleaned
        return _build_result(
            status=json_status,
            command=command,
            original_text=text,
            output=json_rendered,
            applied_rules=["json_shape_summary"] if json_status == "compressed" else [],
            missing_full_output_warning=json_status == "compressed",
            uncovered_big_output=None,
            source_reference=source_reference,
            artifact_link=artifact_link,
            strategy="json-summary",
            classification=(
                classification
                if classification["family"] != "unknown"
                else {**classification, "family": "json"}
            ),
            artifact_integrity=metadata_integrity,
            recovery_status=metadata_recovery_status,
            content_type=detected_content_type,
            risk_level=detected_risk_level,
            recall_required=json_status == "compressed",
            recall_reason="JSON values are omitted from the context summary; recall artifact_link for values.",
        )

    ndjson_values = _try_parse_ndjson(cleaned)
    if ndjson_values is not None:
        sample_shapes = [_describe_json_shape(value) for value in ndjson_values[:5]]
        ndjson_output = "\n".join(
            [
                "[ndjson output compressed: values omitted, record shapes retained]",
                json.dumps(
                    {
                        "record_count": len(ndjson_values),
                        "sample_shapes": sample_shapes,
                        "truncated_records": max(0, len(ndjson_values) - len(sample_shapes)),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            ]
        )
        ndjson_status = "compressed" if len(ndjson_output) < original_length else "not_needed"
        ndjson_rendered = ndjson_output if ndjson_status == "compressed" else cleaned
        return _build_result(
            status=ndjson_status,
            command=command,
            original_text=text,
            output=ndjson_rendered,
            applied_rules=["ndjson_shape_summary"] if ndjson_status == "compressed" else [],
            missing_full_output_warning=ndjson_status == "compressed",
            uncovered_big_output=None,
            source_reference=source_reference,
            artifact_link=artifact_link,
            strategy="ndjson-summary",
            classification=(
                classification
                if classification["family"] != "unknown"
                else {**classification, "family": "json"}
            ),
            artifact_integrity=metadata_integrity,
            recovery_status=metadata_recovery_status,
            content_type=detected_content_type,
            risk_level=detected_risk_level,
            recall_required=ndjson_status == "compressed",
            recall_reason="NDJSON values are omitted from the context summary; recall artifact_link for values.",
        )

    if detected_content_type == "grep_result":
        grep_output, changed = summarize_grep_result(cleaned)
        grep_status = "compressed" if changed else "not_needed"
        return _build_result(
            status=grep_status,
            command=command,
            original_text=text,
            output=grep_output if changed else cleaned,
            applied_rules=["grep_result_dedupe"] if changed else [],
            missing_full_output_warning=changed,
            uncovered_big_output=None,
            source_reference=source_reference,
            artifact_link=artifact_link,
            strategy="grep-dedupe",
            classification=classification,
            artifact_integrity=metadata_integrity,
            recovery_status=metadata_recovery_status,
            content_type=detected_content_type,
            risk_level=detected_risk_level,
            recall_required=changed,
            recall_reason="Duplicate grep hits were removed; recall artifact_link for the full search output.",
        )

    active_rules = rules if rules is not None else load_rules()
    current = cleaned
    applied: list[str] = []
    for rule in active_rules:
        if not _rule_matches(rule, command, current):
            continue
        before = current
        current, changed = _apply_rule(current, rule)
        if changed:
            applied.append(rule.rule_id)
            rule.times_applied += 1
        if len(current) > len(before):
            current = before

    status = "compressed" if applied or current != cleaned else "not_needed"
    uncovered = detect_uncovered_big_output(cleaned, command, applied, threshold)
    blocked_reason = ""
    missing_warning = status == "compressed"
    if uncovered and status == "not_needed":
        status = "blocked"
        current = (
            "[context observation intake blocked: uncovered_big_output has no "
            "conservative compression rule]"
        )
        blocked_reason = "uncovered_big_output has no conservative compression rule"
        missing_warning = True
    strategy = select_compression_strategy(command, cleaned, applied)
    output_risk_level = "medium" if uncovered and detected_risk_level == "low" else detected_risk_level
    return _build_result(
        status=status,
        command=command,
        original_text=text,
        output=current,
        applied_rules=applied,
        missing_full_output_warning=missing_warning,
        uncovered_big_output=uncovered,
        source_reference=source_reference,
        artifact_link=artifact_link,
        strategy=strategy,
        classification=classification,
        artifact_integrity=metadata_integrity,
        recovery_status=metadata_recovery_status,
        blocked_reason=blocked_reason,
        content_type=detected_content_type,
        risk_level=output_risk_level,
        recall_required=status in {"compressed", "blocked"} or bool(uncovered),
        recall_reason="Use artifact_link or source_reference when details are needed." if status in {"compressed", "blocked"} else "",
    )


def record_compression_event(event_path: str | Path, event: dict[str, Any]) -> None:
    path = Path(event_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def markdown_scalar(value: Any) -> str:
    return str(value).replace("\n", " ").replace("\r", " ").replace("`", "\\`")


def result_to_markdown(result: CompressionResult) -> str:
    applied = ", ".join(result.applied_rules) if result.applied_rules else "none"
    source_reference = result.source_reference or "input stream"
    warning = "true" if result.missing_full_output_warning else "false"
    rendered_output = result.output
    if result.status == "not_needed":
        rendered_output = (
            "[not_needed: raw output omitted from context; inspect artifact_link "
            "if command detail is needed]"
        )
    section_title = (
        "## Indexed Observation"
        if result.status in {"indexed_without_compression", "preserved_due_to_risk"}
        else "## Compressed Observation"
    )
    recovery = result.full_output_recovery or {}
    lines = [
        "# Context Observation",
        "",
        "## Header",
        f"- content_type: {result.content_type}",
        f"- risk_level: {result.risk_level}",
        f"- compression_status: {result.status}",
        f"- command: `{markdown_scalar(result.command)}`",
        f"- original_length: {result.original_length}",
        f"- compressed_length: {result.compressed_length}",
        f"- applied_rules: {applied}",
        f"- artifact_link: {result.artifact_link}",
        f"- source_reference: {source_reference}",
        f"- recall_required: {str(result.recall_required).lower()}",
        f"- recall_reason: {result.recall_reason}",
        f"- forbidden_compression_reason: {result.forbidden_compression_reason}",
        f"- missing_full_output_warning: {warning}",
        f"- uncovered_big_output: {str(bool(result.uncovered_big_output)).lower()}",
    ]
    if result.blocked_reason:
        lines.append(f"- blocked_reason: {result.blocked_reason}")
    if result.uncovered_big_output:
        lines.append("- proposal_signal: conservative rule proposal needed")
    lines.extend(
        [
            "",
            section_title,
            "",
            "```text",
            rendered_output,
            "```",
            "",
            "## Recall Instruction",
            "",
            "- raw artifact / source_reference 是原文位置；压缩不是删除。",
            "- 如果后续判断信息不足，必须读取 artifact_link 或 source_reference 中的原文。",
            "- 不得把本摘要当作高风险结论的唯一证据。",
        ]
    )
    if recovery:
        lines.extend(
            [
                "",
                "## Recovery Metadata",
                f"- command_family: {result.command_family}",
                f"- compression_strategy: {result.compression_strategy}",
                f"- raw_artifact_complete: {str(bool(recovery.get('raw_artifact_complete'))).lower()}",
                f"- raw_artifact_integrity: {recovery.get('raw_artifact_integrity', 'unknown')}",
                f"- full_output_recovery_status: {recovery.get('full_output_recovery_status') or recovery.get('status', 'unknown')}",
                f"- full_output_hint_label: {recovery.get('full_output_hint_label', '')}",
                f"- full_output_hint: {recovery.get('full_output_hint', '')}",
                f"- token_savings_estimate: {result.token_savings_ledger.get('saved_tokens_estimate', 0)}",
                f"- savings_pct_estimate: {result.token_savings_ledger.get('savings_pct_estimate', 0.0)}",
                f"- context_write_allowed: {str(result.context_write_allowed).lower()}",
                f"- completion_evidence_allowed: {str(result.context_write_allowed and not artifact_link_missing(result.artifact_link)).lower()}",
            ]
        )
    return "\n".join(lines) + "\n"


def result_to_safe_dict(result: CompressionResult, include_safe_output: bool = True) -> dict[str, Any]:
    data = {
        "type": "context_observation",
        "content_type": result.content_type,
        "risk_level": result.risk_level,
        "status": result.status,
        "command": result.command,
        "original_length": result.original_length,
        "compressed_length": result.compressed_length,
        "source_reference": result.source_reference,
        "artifact_link": result.artifact_link,
        "recall_required": result.recall_required,
        "recall_reason": result.recall_reason,
        "applied_rules": result.applied_rules,
        "forbidden_compression_reason": result.forbidden_compression_reason,
        "summary": result.summary,
        "key_facts": result.key_facts,
        "key_signals": result.key_signals,
        "evidence_refs": result.evidence_refs,
        "warnings": result.warnings,
        "missing_full_output_warning": result.missing_full_output_warning,
        "uncovered_big_output": result.uncovered_big_output,
    }
    if include_safe_output and result.risk_level not in {"high", "critical"} and result.original_length <= DEFAULT_THRESHOLD:
        data["output"] = result.output
    if result.risk_level in {"high", "critical"}:
        data["output_policy"] = "omitted_for_high_risk; recall source_reference or artifact_link"
    elif result.status == "not_needed" and result.original_length > DEFAULT_THRESHOLD:
        data["output_policy"] = "omitted_for_large_not_needed; recall source_reference or artifact_link"
    return data


def result_to_json(result: CompressionResult) -> str:
    data = result_to_safe_dict(result)
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Compress command observation output for Markdown context.")
    parser.add_argument("--command", required=True, help="Command that produced the observation")
    parser.add_argument("--input-file", required=True, help="Raw observation file to read")
    parser.add_argument("--rules-file", help="Optional JSON rule file")
    parser.add_argument("--output-file", help="Write compressed markdown/json to this file")
    parser.add_argument("--event-log", help="Append metadata-only JSONL compression event")
    parser.add_argument(
        "--artifact-link",
        default=RAW_ARTIFACT_PLACEHOLDER,
        help="Full raw output artifact link",
    )
    parser.add_argument(
        "--artifact-integrity",
        choices=("complete", "truncated", "redacted", "truncated_and_redacted"),
        default="complete",
        help="Integrity status of the linked artifact.",
    )
    parser.add_argument(
        "--recovery-status",
        default="",
        help="Optional explicit recovery status such as linked_truncated.",
    )
    parser.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD)
    parser.add_argument(
        "--content-type",
        choices=sorted(CONTENT_TYPES),
        default="",
        help="Optional explicit observation content type.",
    )
    parser.add_argument(
        "--risk-level",
        choices=sorted(RISK_LEVELS),
        default="",
        help="Optional explicit observation risk level.",
    )
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    input_path = Path(args.input_file)
    text = input_path.read_text(encoding="utf-8", errors="replace")
    rules = load_rules(args.rules_file)
    result = compress_observation(
        text=text,
        command=args.command,
        rules=rules,
        threshold=args.threshold,
        source_reference=input_path.as_posix(),
        artifact_link=args.artifact_link,
        artifact_integrity=args.artifact_integrity,
        recovery_status=args.recovery_status,
        content_type=args.content_type,
        risk_level=args.risk_level,
    )
    rendered = result_to_markdown(result) if args.format == "markdown" else result_to_json(result)
    if args.output_file:
        Path(args.output_file).write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    if args.event_log:
        record_compression_event(args.event_log, result.to_event())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
