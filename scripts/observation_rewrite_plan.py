#!/usr/bin/env python3
"""Suggest-only observation wrapper plan for shell commands.

This module is RTK-inspired but aiskill-native. It classifies shell command
segments and suggests an explicit `wuyong_observe.py` wrapper where safe. It
does not execute commands, install hooks, patch shell profiles, or patch agent
settings.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
from dataclasses import dataclass
from typing import Any


OBSERVE_PREFIX = "python3 scripts/wuyong_observe.py --"
TOKEN_PLACEHOLDER = "[REDACTED]"

SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api_key|apikey|private_key|"
    r"access_key|refresh_token|cookie)\b\s*([:=])\s*([^\s]+)"
)
CLI_SECRET_FLAG_RE = re.compile(
    r"(?i)(--(?:password|passwd|pwd|token|secret|api-key|api_key|apikey|"
    r"access-key|access_key|refresh-token|refresh_token|cookie)(?:=|\s+))([^\s]+)"
)
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")


@dataclass(frozen=True)
class Segment:
    text: str
    operator_after: str = ""
    operator_before: str = ""


@dataclass(frozen=True)
class Token:
    kind: str
    value: str


def redact_sensitive(text: str) -> str:
    text = SENSITIVE_ASSIGNMENT_RE.sub(r"\1\2" + TOKEN_PLACEHOLDER, text)
    text = CLI_SECRET_FLAG_RE.sub(r"\1" + TOKEN_PLACEHOLDER, text)
    return text


def lex_shell(command: str) -> list[Token]:
    tokens: list[Token] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    i = 0

    def flush() -> None:
        if current:
            tokens.append(Token("arg", "".join(current)))
            current.clear()

    while i < len(command):
        char = command[i]
        if escaped:
            current.append("\\" + char)
            escaped = False
            i += 1
            continue
        if char == "\\" and quote != "'":
            escaped = True
            i += 1
            continue
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            i += 1
            continue
        if char in {"'", '"'}:
            current.append(char)
            quote = char
            i += 1
            continue
        if char.isspace():
            flush()
            i += 1
            continue
        if command.startswith("&&", i) or command.startswith("||", i):
            flush()
            tokens.append(Token("operator", command[i : i + 2]))
            i += 2
            continue
        if char == ";":
            flush()
            tokens.append(Token("operator", ";"))
            i += 1
            continue
        if char == "|":
            flush()
            tokens.append(Token("pipe", "|"))
            i += 1
            continue
        if char == "&" and i + 1 < len(command) and command[i + 1] == ">":
            flush()
            value = "&>"
            i += 2
            if i < len(command) and command[i] == ">":
                value = "&>>"
                i += 1
            tokens.append(Token("redirect", value))
            continue
        if char in {">", "<"}:
            fd_prefix = ""
            if char == ">" and current and "".join(current).isdigit():
                fd_prefix = "".join(current)
                current.clear()
            else:
                flush()
            value = fd_prefix + char
            i += 1
            if i < len(command) and command[i] == char:
                value += char
                i += 1
            if i < len(command) and command[i] == "&":
                value += "&"
                i += 1
                while i < len(command) and (command[i].isdigit() or command[i] == "-"):
                    value += command[i]
                    i += 1
            tokens.append(Token("redirect", value))
            continue
        current.append(char)
        i += 1

    if escaped:
        current.append("\\")
    flush()
    return tokens


def split_segments(command: str) -> list[Segment]:
    segments: list[Segment] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    previous_operator = ""
    i = 0

    def flush(operator_after: str = "") -> None:
        nonlocal previous_operator
        text = "".join(current).strip()
        if text:
            segments.append(Segment(text=text, operator_after=operator_after, operator_before=previous_operator))
        current.clear()
        previous_operator = operator_after

    while i < len(command):
        char = command[i]
        if escaped:
            current.append("\\" + char)
            escaped = False
            i += 1
            continue
        if char == "\\" and quote != "'":
            escaped = True
            i += 1
            continue
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            i += 1
            continue
        if char in {"'", '"'}:
            current.append(char)
            quote = char
            i += 1
            continue
        if command.startswith("&&", i) or command.startswith("||", i):
            flush(command[i : i + 2])
            i += 2
            continue
        if char in {";", "|"}:
            flush(char)
            i += 1
            continue
        current.append(char)
        i += 1
    flush("")
    return segments


def has_heredoc(command: str) -> bool:
    return any(token.kind == "redirect" and token.value.startswith("<<") for token in lex_shell(command))


def has_output_redirect(segment: str) -> bool:
    return any(token.kind == "redirect" and ">" in token.value for token in lex_shell(segment))


def strip_trailing_redirects(segment: str) -> str:
    tokens = lex_shell(segment)
    kept: list[Token] = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token.kind == "redirect":
            if "&" not in token.value and i + 1 < len(tokens) and tokens[i + 1].kind == "arg":
                i += 2
            else:
                i += 1
            continue
        kept.append(token)
        i += 1
    return " ".join(token.value for token in kept if token.kind == "arg").strip()


def shell_words(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return []


def strip_env_prefix(words: list[str]) -> list[str]:
    remaining = list(words)
    changed = True
    while changed and remaining:
        changed = False
        if remaining and remaining[0] in {"sudo", "command"}:
            remaining.pop(0)
            changed = True
        if remaining and remaining[0] == "env":
            remaining.pop(0)
            changed = True
        while remaining and ENV_ASSIGN_RE.match(remaining[0]):
            remaining.pop(0)
            changed = True
    return remaining


def is_already_wrapped(words: list[str]) -> bool:
    if not words:
        return False
    if words[0] in {"wuyong_observe.py", "wuyong_observe"} or words[0].endswith("/wuyong_observe.py"):
        return True
    if len(words) >= 2 and words[0] in {"python", "python3"} and words[1].endswith("scripts/wuyong_observe.py"):
        return True
    return False


def classify_segment(segment: str) -> tuple[str, str]:
    core = strip_trailing_redirects(segment)
    words = strip_env_prefix(shell_words(core))
    if not words:
        return "unsupported", "empty or unsupported shell segment"
    command_text = " ".join(words)
    first = words[0]

    if is_already_wrapped(words):
        return "already-wrapped", "already wrapped by wuyong_observe"
    if first == "rtk":
        return "already-rtk", "already using rtk"
    if first == "gh" and any(
        flag == word or word.startswith(f"{flag}=")
        for word in words
        for flag in {"--json", "--jq", "--template"}
    ):
        return "structured-gh", "gh structured output is skipped to avoid corrupting JSON/template output"
    if first in {"cat", "head", "tail"} and has_output_redirect(segment):
        return "read-command-with-output-redirect", "cat/head/tail with output redirect is a write path"

    if first == "git":
        git_words = list(words[1:])
        while git_words and git_words[0] in {"-C", "-c", "--git-dir", "--work-tree"} and len(git_words) >= 2:
            git_words = git_words[2:]
        if git_words and git_words[0] in {"status", "diff", "log"}:
            return f"git-{git_words[0]}", "known git observation command"
    if first == "pytest" or command_text.startswith("python -m pytest") or command_text.startswith("python3 -m pytest"):
        return "pytest", "known pytest observation command"
    if first in {"npm", "pnpm", "yarn"} and any(word in {"test", "run", "typecheck", "lint"} for word in words[1:]):
        if any(word == "test" for word in words[1:]):
            return "javascript-test", "known package-manager test command"
        if any(word == "typecheck" for word in words[1:]):
            return "typescript", "known package-manager typecheck command"
        if any(word == "lint" for word in words[1:]):
            return "eslint", "known package-manager lint command"
    if first in {"tsc", "typecheck"} or "tsc" in words:
        return "typescript", "known TypeScript typecheck command"
    if first in {"eslint", "lint"} or "eslint" in words:
        return "eslint", "known lint command"
    if first == "playwright" or "playwright" in words:
        return "playwright", "known Playwright observation command"
    if first == "docker" and len(words) >= 2 and words[1] == "logs":
        return "docker-logs", "known docker logs command"
    if first == "kubectl" and "logs" in words[1:]:
        return "kubectl-logs", "known kubectl logs command"
    if first in {"find", "fd"}:
        return "find", "find/fd output can be observed only when not feeding a pipe consumer"
    if first in {"grep", "rg"}:
        return "grep", "known grep-like observation command"
    return "unsupported", "no observation wrapper rule matched"


def _git_status_command_words(words: list[str]) -> tuple[list[str], list[str]] | None:
    if not words or words[0] != "git":
        return None
    idx = 1
    while idx < len(words):
        option = words[idx]
        if option in {"-C", "-c", "--git-dir", "--work-tree"} and idx + 1 < len(words):
            idx += 2
            continue
        break
    if idx >= len(words) or words[idx] != "status":
        return None
    return words[: idx + 1], words[idx + 1 :]


def _has_machine_git_status_flag(rest: list[str]) -> bool:
    for word in rest:
        if word in {"--short", "-s", "-sb", "-bs"}:
            return True
        if word == "--porcelain" or word.startswith("--porcelain="):
            return True
    return False


def canonical_observation_segment(segment: str) -> str:
    core = strip_trailing_redirects(segment) or segment
    words = strip_env_prefix(shell_words(core))
    split = _git_status_command_words(words)
    if split is None:
        return core
    prefix, rest = split
    if _has_machine_git_status_flag(rest):
        return core
    if "--" in rest:
        pathspec_index = rest.index("--")
        canonical_words = prefix + ["--porcelain=v1", "-b"] + rest[:pathspec_index] + rest[pathspec_index:]
    else:
        canonical_words = prefix + ["--porcelain=v1", "-b"] + rest
    return " ".join(shlex.quote(word) for word in canonical_words)


def suggested_wrapper(segment: str) -> str:
    return f"{OBSERVE_PREFIX} {redact_sensitive(canonical_observation_segment(segment))}"


def plan_segment(segment: Segment, global_skip_reason: str = "") -> dict[str, str]:
    redacted_segment = redact_sensitive(segment.text)
    classification, reason = classify_segment(segment.text)

    if global_skip_reason:
        return {
            "segment": redacted_segment,
            "classification": classification,
            "suggested_wrapper": "",
            "rewrite": "skip",
            "reason": global_skip_reason,
        }
    if "RTK_DISABLED=1" in segment.text:
        reason = "RTK_DISABLED=1 disables rewrite suggestions"
        rewrite = "skip"
    elif "WUYONG_OBSERVE_DISABLED=1" in segment.text:
        reason = "WUYONG_OBSERVE_DISABLED=1 disables observation wrapper suggestions"
        rewrite = "skip"
    elif segment.operator_before == "|":
        reason = "pipe consumer is kept raw"
        rewrite = "skip"
    elif segment.operator_after == "|" and classification == "find":
        reason = "find/fd before pipe is skipped because downstream consumers may require native output shape"
        rewrite = "skip"
    elif classification in {
        "unsupported",
        "already-wrapped",
        "already-rtk",
        "structured-gh",
        "read-command-with-output-redirect",
    }:
        rewrite = "skip"
    else:
        rewrite = "suggest"

    return {
        "segment": redacted_segment,
        "classification": classification,
        "suggested_wrapper": suggested_wrapper(segment.text) if rewrite == "suggest" else "",
        "rewrite": rewrite,
        "reason": reason,
    }


def build_rewrite_plan(command: str) -> dict[str, Any]:
    command = command.strip()
    blocked_reasons: list[str] = []
    global_skip_reason = ""
    if not command:
        return {
            "rewrite_plan_status": "blocked",
            "requires_policy_decision": True,
            "auto_execute": False,
            "segments": [],
            "blocked_reasons": ["command is empty"],
            "hook_install_allowed": False,
            "auto_rewrite_enabled": False,
            "patch_shell_profile_allowed": False,
            "patch_agent_settings_allowed": False,
        }
    if has_heredoc(command):
        global_skip_reason = "heredoc << is skipped; use explicit manual observation if needed"
        blocked_reasons.append(global_skip_reason)
    elif "$((" in command:
        global_skip_reason = "arithmetic expansion $((...)) is skipped"
        blocked_reasons.append(global_skip_reason)

    segments = [plan_segment(segment, global_skip_reason=global_skip_reason) for segment in split_segments(command)]
    suggested_count = sum(1 for segment in segments if segment["rewrite"] == "suggest")
    if suggested_count:
        status = "suggested"
    elif blocked_reasons:
        status = "blocked"
    else:
        status = "not_applicable"

    return {
        "rewrite_plan_status": status,
        "requires_policy_decision": True,
        "auto_execute": False,
        "segments": segments,
        "blocked_reasons": blocked_reasons,
        "hook_install_allowed": False,
        "auto_rewrite_enabled": False,
        "patch_shell_profile_allowed": False,
        "patch_agent_settings_allowed": False,
        "settings_patch_allowed": False,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Suggest explicit wuyong_observe wrappers for command observations.")
    parser.add_argument("--command", required=True, help="Shell command to analyze")
    parser.add_argument("--format", choices=("json",), default="json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    plan = build_rewrite_plan(args.command)
    print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
