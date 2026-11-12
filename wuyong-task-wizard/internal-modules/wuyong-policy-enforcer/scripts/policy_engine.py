#!/usr/bin/env python3
"""Deterministic policy decision engine for risky local actions."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import posixpath
import re
import shlex
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "wuyong-task-wizard"))

sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy_path_security import is_sensitive_path  # noqa: E402


DANGEROUS_LABELS = {
    "push": "git" + " " + "push",
    "force_push": "git" + " " + "push" + " " + "--force",
    "commit": "git" + " " + "commit",
    "reset": "git" + " " + "reset",
    "clean": "git" + " " + "clean",
    "remove_tree": "rm" + " " + "-rf",
}
DANGEROUS_COMMAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (DANGEROUS_LABELS["push"], re.compile(r"\bgit\s+push\b")),
    (DANGEROUS_LABELS["force_push"], re.compile(r"\bgit\s+push\b.*(?:--force|-f)\b")),
    (DANGEROUS_LABELS["commit"], re.compile(r"\bgit\s+commit\b")),
    (DANGEROUS_LABELS["reset"], re.compile(r"\bgit\s+reset\b")),
    (DANGEROUS_LABELS["clean"], re.compile(r"\bgit\s+clean\b")),
    (DANGEROUS_LABELS["remove_tree"], re.compile(r"\brm\s+-(?:[^\s]*r[^\s]*f|[^\s]*f[^\s]*r)\b")),
)

POLICY_CATEGORIES = {
    "path",
    "shell",
    "git",
    "browser",
    "knowledge_write",
    "context_write",
    "credential",
    "production",
    "irreversible_operation",
    "publish",
    "external_cost",
}

TRUSTED_AUTHORIZED_ACTIONS = frozenset({
    "commit", "push", "force_push", "pr_creation", "publish", "branch_creation_authorized", "git_destructive",
    "path", "shell", "browser", "knowledge_write", "context_write", "credential",
    "production", "production_mutation", "irreversible_operation", "irreversible_external_action",
    "external_cost", "payment", "purchase",
})
TRUSTED_AUTHORIZATION_SOURCES = frozenset({
    "explicit_current_user_request", "explicit_user_request", "explicit_user_scope",
    "current_user_instruction",
})


@dataclass(frozen=True)
class AuthorizationContext:
    """Host-only authorization input kept separate from untrusted request JSON."""

    authorized_actions: frozenset[str]
    authorization_source: str
    instruction_sha256: str
    destructive_target_paths: frozenset[str] = frozenset()
    destructive_scope_paths: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.authorized_actions, frozenset) or not self.authorized_actions <= TRUSTED_AUTHORIZED_ACTIONS:
            raise ValueError("authorized_actions must be a canonical frozenset")
        if self.authorization_source not in TRUSTED_AUTHORIZATION_SOURCES:
            raise ValueError("authorization_source is not a trusted host source")
        if not re.fullmatch(r"[0-9a-f]{64}", self.instruction_sha256):
            raise ValueError("instruction_sha256 must be a lowercase SHA-256 digest")
        for name, values in (
            ("destructive_target_paths", self.destructive_target_paths),
            ("destructive_scope_paths", self.destructive_scope_paths),
        ):
            if not isinstance(values, frozenset) or any(
                not isinstance(item, str) or not item.strip() for item in values
            ):
                raise ValueError(f"{name} must be a frozenset of non-empty paths")
FORCE_PUSH_RE = re.compile(
    r"\bforce[-_ ]?push\b|\bgit\s+push\b.*(?:--force(?:-with-lease)?|-f\b)|\bgit\s+push\b[^\n]*\+[^\s:]+:",
    re.IGNORECASE,
)
PR_CREATION_RE = re.compile(
    r"\b(?:create|open|raise)\s+(?:a\s+)?(?:pull request|pr)\b"
    r"|\bgh\s+pr\s+create\b"
    r"|(?:^|[.\s_-])(?:create|open|raise)[.\s_-]+(?:pull[.\s_-]+request|pr)(?:$|[.\s_-])"
    r"|(?:^|[.\s_-])(?:pull[.\s_-]+request|pr)[.\s_-]+(?:create|open|raise)(?:$|[.\s_-])",
    re.IGNORECASE,
)
BRANCH_CREATION_RE = re.compile(
    r"\bgit\s+checkout\s+(?:--orphan\s+|-[bB]\s+)"
    r"|\bgit\s+switch\s+(?:-[cC]|--create)\s+"
    r"|\bgit\s+branch\s+(?:(?:--(?:track|no-track)|-[cC]|--copy)\s+)?(?!-)[^\s]+"
    r"|\bgit\s+worktree\s+add\b[^\r\n]*\s-[bB](?:\s|$)"
    r"|(?:^|[.\s_-])(?:create|new)[.\s_-]+branch(?:$|[.\s_-])"
    r"|(?:^|[.\s_-])branch[.\s_-]+(?:create|new)(?:$|[.\s_-])",
    re.IGNORECASE,
)
BRANCH_SWITCH_RE = re.compile(
    r"\bgit\s+(?:checkout|switch)\s+(?!--(?:detach|orphan|create)\b|--\s|-[bBcC]\b)[^\s]+"
    r"|(?:^|[.\s_-])(?:checkout|switch)[.\s_-]+branch(?:$|[.\s_-])",
    re.IGNORECASE,
)
GITHUB_PULLS_ENDPOINT_RE = re.compile(r"(?:^|/)repos/[^/\s]+/[^/\s]+/pulls(?:$|[/?#])", re.IGNORECASE)


def _normalize_powershell_backticks(command: str) -> str:
    """Return the argv-equivalent PowerShell view without weakening POSIX detection."""
    normalized: list[str] = []
    cursor = 0
    while cursor < len(command):
        character = command[cursor]
        if character != "`" or cursor + 1 >= len(command):
            normalized.append(character)
            cursor += 1
            continue
        following = command[cursor + 1]
        if following == "\r":
            cursor += 3 if cursor + 2 < len(command) and command[cursor + 2] == "\n" else 2
            continue
        if following == "\n":
            cursor += 2
            continue
        normalized.append(following)
        cursor += 2
    return "".join(normalized)


def _shell_tokens(command: str) -> list[str]:
    command = _normalize_powershell_backticks(command)
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()`\r\n")
        lexer.whitespace_split = True
        lexer.whitespace = " \t"
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return re.findall(r'[;&|()`\r\n]+|[^\s;&|()`"\']+|"[^"]*"|\'[^\']*\'', command)


def _is_shell_boundary(token: str) -> bool:
    return bool(token) and all(character in ";&|()`\r\n" for character in token)


def _command_segments(command: str) -> list[list[str]]:
    segments: list[list[str]] = []
    current: list[str] = []
    for token in _shell_tokens(command):
        if _is_shell_boundary(token):
            if current:
                segments.append(current)
                current = []
            continue
        current.append(token)
    if current:
        segments.append(current)
    return segments


def _nested_shell_commands(command: str) -> list[str]:
    launchers = {"sh", "bash", "dash", "zsh", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe"}
    command_flags = {"-c", "/c", "-command", "--command", "-commandwithargs"}
    tokens = _shell_tokens(command)
    nested: list[str] = []
    for index, token in enumerate(tokens):
        if _command_name(token) not in launchers:
            continue
        segment_end = index + 1
        while segment_end < len(tokens) and not _is_shell_boundary(tokens[segment_end]):
            segment_end += 1
        launcher = _command_name(token)
        for cursor in range(index + 1, segment_end):
            flag = tokens[cursor].casefold()
            clustered_posix_c = launcher in {"sh", "bash", "dash", "zsh"} \
                and flag.startswith("-") and not flag.startswith("--") and "c" in flag[1:]
            if (flag in command_flags or clustered_posix_c) and cursor + 1 < segment_end:
                nested.append(" ".join(tokens[cursor + 1 : segment_end]))
                break
    for segment in _command_segments(command):
        lowered = [_command_name(item) for item in segment]
        if lowered and lowered[0] in {"invoke-expression", "iex"} and len(segment) > 1:
            nested.append(" ".join(segment[1:]))
        if not lowered or lowered[0] not in {"start-process", "start-process.exe"}:
            continue
        executable = ""
        arguments = ""
        for index, item in enumerate(segment[1:], start=1):
            lowered_item = item.casefold()
            if lowered_item in {"-filepath", "-file"} and index + 1 < len(segment):
                executable = segment[index + 1]
            elif lowered_item in {"-argumentlist", "-args"} and index + 1 < len(segment):
                arguments = " ".join(segment[index + 1 :])
                break
            elif not executable and not item.startswith("-"):
                executable = item
        if _command_name(executable) in {
            "git", "git.exe", "gh", "gh.exe", "hub", "hub.exe", "glab", "glab.exe",
            "sh", "bash", "dash", "zsh", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe",
            "busybox", "busybox.exe",
            "remove-item", "remove-item.exe", "ri", "rm", "rmdir", "rmdir.exe", "rd",
            "del", "del.exe", "erase", "erase.exe", "clear-content", "clear-content.exe", "clc",
            "format-volume", "format-volume.exe", "find", "shred", "mkfs", "dd", "truncate",
        }:
            nested.append(f"{executable} {arguments}".strip())
    return nested


def _encoded_shell_requested(command: str, *, _depth: int = 0) -> bool:
    for raw_segment in re.split(r"[;&|\r\n]+", command):
        if re.search(r"^\s*(?:&\s*)?(?:invoke-expression|iex)\b\s+(?:[\"']?\$|@?\()", raw_segment, re.IGNORECASE):
            return True
        if re.search(r"^\s*eval\s+[\"']?\$", raw_segment, re.IGNORECASE):
            return True
        if re.search(r"^\s*(?:&\s*)?start-process\b", raw_segment, re.IGNORECASE) \
                and re.search(r"\b(?:powershell|pwsh)(?:\.exe)?\b", raw_segment, re.IGNORECASE) \
                and re.search(r"(?<![\w-])-(?:e|ec|enc|encodedcommand)(?![\w-])", raw_segment, re.IGNORECASE):
            return True
    tokens = _shell_tokens(command)
    for index, token in enumerate(tokens):
        if _command_name(token) not in {"powershell", "powershell.exe", "pwsh", "pwsh.exe"}:
            continue
        segment = tokens[index + 1 :]
        if any(item.casefold() in {"-e", "-ec", "-enc", "-encodedcommand"} for item in segment):
            return True
    nested = _nested_shell_commands(command)
    if nested and _depth >= 8:
        return True
    if any(_encoded_shell_requested(item, _depth=_depth + 1) for item in nested):
        return True
    return False


def _mask_powershell_quoted_literals(text: str, *, retain_double_content: bool = False) -> str:
    """Return an equal-shape PowerShell code view with inert syntax masked."""
    masked = list(text)
    state = "code"
    cursor = 0
    while cursor < len(text):
        character = text[cursor]
        if state == "line-comment":
            if character in "\r\n":
                state = "code"
            else:
                masked[cursor] = " "
            cursor += 1
            continue
        if state == "block-comment":
            if text.startswith("#>", cursor):
                masked[cursor : cursor + 2] = [" ", " "]
                state = "code"
                cursor += 2
            else:
                if character not in "\r\n":
                    masked[cursor] = " "
                cursor += 1
            continue
        if state in {"single-here", "double-here"}:
            terminator = "'@" if state == "single-here" else '"@'
            at_line_start = cursor == 0 or text[cursor - 1] in "\r\n"
            if at_line_start and text.startswith(terminator, cursor):
                masked[cursor : cursor + 2] = [" ", " "]
                state = "code"
                cursor += 2
                continue
            if state == "double-here" and character == "`" and cursor + 1 < len(text):
                masked[cursor : cursor + 2] = [" ", " "]
                cursor += 2
                continue
            if character not in "\r\n" and not (state == "double-here" and retain_double_content):
                masked[cursor] = " "
            cursor += 1
            continue
        if state == "single-quote":
            if character == "'" and cursor + 1 < len(text) and text[cursor + 1] == "'":
                masked[cursor : cursor + 2] = [" ", " "]
                cursor += 2
                continue
            masked[cursor] = " "
            if character == "'":
                state = "code"
            cursor += 1
            continue
        if state == "double-quote":
            if character == "`" and cursor + 1 < len(text):
                masked[cursor : cursor + 2] = [" ", " "]
                cursor += 2
                continue
            masked[cursor] = character if retain_double_content and character != '"' else " "
            if character == '"':
                state = "code"
            cursor += 1
            continue
        if character == "`" and cursor + 1 < len(text):
            if text[cursor + 1] in {"&", "$"}:
                masked[cursor : cursor + 2] = [" ", " "]
            cursor += 2
            continue
        if text.startswith("<#", cursor):
            masked[cursor : cursor + 2] = [" ", " "]
            state = "block-comment"
            cursor += 2
            continue
        if character == "#":
            masked[cursor] = " "
            state = "line-comment"
            cursor += 1
            continue
        if text.startswith("@'", cursor) and cursor + 2 < len(text) and text[cursor + 2] in "\r\n":
            masked[cursor : cursor + 2] = [" ", " "]
            state = "single-here"
            cursor += 2
            continue
        if text.startswith('@"', cursor) and cursor + 2 < len(text) and text[cursor + 2] in "\r\n":
            masked[cursor : cursor + 2] = [" ", " "]
            state = "double-here"
            cursor += 2
            continue
        if state == "code":
            if character in {"'", '"'}:
                state = "single-quote" if character == "'" else "double-quote"
                masked[cursor] = " "
        cursor += 1
    return "".join(masked)


def _powershell_dynamic_invocation_requested(command: str, *, _depth: int = 0) -> bool:
    """Fail closed when PowerShell hides an executable or Start-Process argv in variables."""
    structure_view = _normalize_powershell_backticks(_mask_powershell_quoted_literals(command))
    expansion_view = _normalize_powershell_backticks(
        _mask_powershell_quoted_literals(command, retain_double_content=True)
    )
    if re.search(
        r"(?:^|[\s;|({])&\s*(?:\$(?:\{|\(|[A-Za-z_?^][\w:?^]*)|\()",
        structure_view,
    ):
        return True
    segment_ranges: list[tuple[int, int]] = []
    segment_start = 0
    for boundary in re.finditer(r"[;&|\r\n]+", structure_view):
        segment_ranges.append((segment_start, boundary.start()))
        segment_start = boundary.end()
    segment_ranges.append((segment_start, len(structure_view)))
    for start, end in segment_ranges:
        structure_segment = structure_view[start:end]
        expansion_segment = expansion_view[start:end]
        start_process = re.search(r"^\s*(?:&\s*)?start-process(?:\.exe)?\b", structure_segment, re.IGNORECASE)
        if not start_process:
            continue
        argument_list = re.search(
            r"(?<![\w-])-(?:argumentlist|args)(?=$|[\s:=])",
            structure_segment[start_process.end() :],
            re.IGNORECASE,
        )
        if not argument_list:
            continue
        arguments = expansion_segment[start_process.end() + argument_list.end() :]
        if re.search(r"\$(?:\{|\(|[A-Za-z_?^][\w:?^]*)", arguments):
            return True
    nested = _nested_shell_commands(command)
    if nested and _depth >= 8:
        return True
    return any(_powershell_dynamic_invocation_requested(item, _depth=_depth + 1) for item in nested)


def _command_name(token: str) -> str:
    name = token.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    # Windows executable suffixes are transport details, not command identity.
    # Normalizing here keeps absolute/basename invocations on the same policy
    # path and prevents GNU utilities shipped as ``*.exe`` from bypassing the
    # destructive-command classifier.
    return name.removesuffix(".exe")


def _destructive_shell_tokens(command: str) -> list[list[str]]:
    """Tokenize command segments without consuming Windows path backslashes."""
    try:
        lexer = shlex.shlex(
            _normalize_powershell_backticks(command),
            posix=True,
            punctuation_chars=";&|()`\r\n",
        )
        lexer.whitespace_split = True
        lexer.whitespace = " \t"
        lexer.commenters = ""
        lexer.escape = ""
        tokens = list(lexer)
    except ValueError:
        tokens = _shell_tokens(command)
    segments: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if _is_shell_boundary(token):
            if current:
                segments.append(current)
                current = []
        else:
            current.append(token)
    if current:
        segments.append(current)
    return segments


def _destructive_argv(segment: list[str]) -> list[str]:
    """Unwrap only deterministic command prefixes; dynamic wrappers remain unknown."""
    cursor = 0
    if cursor < len(segment) and segment[cursor] == "&":
        cursor += 1
    for _ in range(8):
        if cursor >= len(segment):
            break
        wrapper = _command_name(segment[cursor])
        if wrapper in {"sudo", "command"}:
            cursor += 1
            while cursor < len(segment) and segment[cursor].startswith("-"):
                if segment[cursor].casefold() in {"-u", "--user", "-g", "--group"}:
                    cursor += 2
                else:
                    cursor += 1
            continue
        if wrapper == "env":
            cursor += 1
            while cursor < len(segment):
                item = segment[cursor]
                lowered = item.casefold()
                if lowered in {"-u", "--unset", "-c", "--chdir", "-s", "--split-string"}:
                    cursor += 2
                elif item.startswith("-") or ("=" in item and not item.startswith("=")):
                    cursor += 1
                else:
                    break
            continue
        if wrapper == "nice":
            cursor += 1
            while cursor < len(segment) and segment[cursor].startswith("-"):
                lowered = segment[cursor].casefold()
                if lowered in {"-n", "--adjustment"}:
                    cursor += 2
                else:
                    cursor += 1
            continue
        if wrapper == "nohup":
            cursor += 1
            while cursor < len(segment) and segment[cursor] == "--":
                cursor += 1
            continue
        if wrapper == "busybox":
            # BusyBox selects an applet by the next argv token.  Only unwrap an
            # immediate applet name: BusyBox-level --help/--list operations are
            # inert and must retain their existing help semantics.
            if cursor + 1 < len(segment) and not segment[cursor + 1].startswith("-"):
                cursor += 1
                continue
        break
    return segment[cursor:]


def _option_values(args: list[str], names: set[str]) -> list[str]:
    values: list[str] = []
    cursor = 0
    lowered_names = {name.casefold() for name in names}
    while cursor < len(args):
        item = args[cursor]
        lowered = item.casefold()
        if lowered in lowered_names and cursor + 1 < len(args):
            values.append(args[cursor + 1])
            cursor += 2
            continue
        matched = next((name for name in lowered_names if lowered.startswith(name + "=")), None)
        if matched:
            values.append(item.split("=", 1)[1])
        cursor += 1
    return values


def _positional_targets(args: list[str], *, value_options: set[str] = frozenset()) -> list[str]:
    targets: list[str] = []
    skip_value = False
    lowered_value_options = {item.casefold() for item in value_options}
    after_options = False
    for item in args:
        lowered = item.casefold()
        if skip_value:
            skip_value = False
            continue
        if item == "--":
            after_options = True
            continue
        if not after_options and lowered in lowered_value_options:
            skip_value = True
            continue
        if not after_options and any(lowered.startswith(name + "=") for name in lowered_value_options):
            continue
        if not after_options and item.startswith("-"):
            continue
        targets.append(item)
    return targets


def _target_is_dynamic(target: str) -> bool:
    return bool(
        not target.strip()
        or re.search(r"\$|`|\*|\?|\[[^]]*]|%[^%]+%", target)
    )


def _help_or_version_requested(args: list[str]) -> bool:
    return any(item.casefold() in {"--help", "--version", "-?"} for item in args)


def _powershell_what_if_requested(args: list[str]) -> bool:
    return any(
        item.casefold() in {"-whatif", "-whatif:$true", "-whatif=true"}
        for item in args
    )


def _canonical_target(target: str) -> str:
    raw = target.strip().strip("\"'")
    windows_style = "\\" in raw or bool(re.match(r"^[A-Za-z]:", raw))
    normalized = raw.replace("\\", "/")
    normalized = posixpath.normpath(normalized)
    if sys.platform == "win32" or windows_style or normalized.startswith("//"):
        normalized = normalized.casefold()
    return normalized


def _broad_destructive_target(target: str) -> bool:
    normalized = _canonical_target(target)
    folded = normalized.casefold()
    if folded in {"/", ".", "..", "~", "$home", "${home}", "$env:userprofile", "%userprofile%"}:
        return True
    if re.fullmatch(r"[a-z]:/?", folded):
        return True
    if normalized.startswith("//") and len([item for item in normalized.split("/") if item]) <= 2:
        return True
    try:
        resolved = Path(target.strip().strip("\"'").replace("\\", "/")).expanduser().resolve()
    except OSError:
        resolved = None
    protected_roots = {Path.home().resolve(), ROOT.resolve(), ROOT.parent.resolve()}
    return normalized == _canonical_target(str(Path.home())) or resolved in protected_roots


def _destructive_segment_fact(segment: list[str]) -> dict[str, Any] | None:
    argv = _destructive_argv(segment)
    if not argv:
        return None
    executable = _command_name(argv[0])
    args = argv[1:]
    lowered_args = [item.casefold() for item in args]
    operation = ""
    targets: list[str] = []

    if _help_or_version_requested(args) or _powershell_what_if_requested(args):
        return None

    if executable in {
        "remove-item", "remove-item.exe", "ri", "rm",
        "clear-content", "clear-content.exe", "clc",
    }:
        operation = executable.removesuffix(".exe")
        targets = _option_values(args, {"-path", "-literalpath"})
        if not targets:
            targets = _positional_targets(args, value_options={"-filter", "-include", "-exclude", "-credential"})
    elif executable in {"rmdir", "rmdir.exe", "del", "del.exe", "erase", "erase.exe"} \
            and any(item.startswith("-") for item in args):
        operation = executable.removesuffix(".exe")
        targets = _option_values(args, {"-path", "-literalpath"})
        if not targets:
            targets = _positional_targets(args, value_options={"-filter", "-include", "-exclude", "-credential"})
    elif executable in {"rmdir", "rmdir.exe", "rd", "rd.exe", "del", "del.exe", "erase", "erase.exe"}:
        operation = executable.removesuffix(".exe")
        targets = [item for item in args if item.casefold() not in {"/s", "/q", "/p", "/f", "/a"}]
    elif executable in {"format-volume", "format-volume.exe"}:
        operation = "format-volume"
        targets = _option_values(args, {"-path"})
        targets.extend(f"{item.rstrip(':')}:/" for item in _option_values(args, {"-driveletter"}))
    elif executable == "find" and "-delete" in lowered_args:
        operation = "find-delete"
        for item in args[:lowered_args.index("-delete")]:
            if item.startswith(("-", "!", "(")):
                break
            targets.append(item)
        if not targets and args and args[0].casefold() == "-delete":
            targets = ["."]
    elif executable == "shred":
        operation = "shred"
        targets = _positional_targets(args, value_options={"-n", "--iterations", "-s", "--size", "--random-source"})
    elif executable == "mkfs" or executable.startswith("mkfs."):
        operation = "mkfs"
        targets = _positional_targets(args, value_options={"-t", "-l", "-v", "-m", "-o"})[-1:]
    elif executable == "dd" and any(item.casefold().startswith("of=") for item in args):
        operation = "dd"
        targets = [item.split("=", 1)[1] for item in args if item.casefold().startswith("of=")]
    elif executable == "truncate":
        operation = "truncate"
        targets = _positional_targets(args, value_options={"-s", "--size", "-r", "--reference"})
    else:
        return None

    unknown = not targets or any(_target_is_dynamic(item) for item in targets)
    return {"operation": operation, "targets": targets, "unknown_target": unknown}


def _destructive_shell_facts(command: str, *, _depth: int = 0) -> dict[str, Any]:
    segments = _destructive_shell_tokens(command)
    facts: list[dict[str, Any]] = []
    for segment in segments:
        fact = _destructive_segment_fact(segment)
        if fact is not None:
            facts.append(fact)
        argv = _destructive_argv(segment)
        if argv and _command_name(argv[0]) == "find":
            lowered = [item.casefold() for item in argv]
            for marker in ("-exec", "-execdir"):
                if marker not in lowered:
                    continue
                nested_start = lowered.index(marker) + 1
                nested = [item for item in argv[nested_start:] if item not in {";", "+", "\\;"}]
                nested_fact = _destructive_segment_fact(nested)
                if nested_fact is not None:
                    facts.append(nested_fact)
        if argv and _command_name(argv[0]) == "xargs":
            nested_start = 1
            while nested_start < len(argv) and argv[nested_start].startswith("-"):
                if argv[nested_start].casefold() in {"-a", "--arg-file", "-d", "--delimiter", "-e", "-i", "-l", "-n", "-p", "-s"}:
                    nested_start += 2
                else:
                    nested_start += 1
            nested_fact = _destructive_segment_fact(argv[nested_start:])
            if nested_fact is not None:
                nested_fact = {**nested_fact, "unknown_target": True}
                facts.append(nested_fact)
    nested = _nested_shell_commands(command)
    if nested and _depth >= 8:
        facts.append({"operation": "nested-shell", "targets": [], "unknown_target": True})
    elif nested:
        for nested_command in nested:
            facts.extend(_destructive_shell_facts(nested_command, _depth=_depth + 1)["facts"])
    return {"requested": bool(facts), "facts": facts}


def _git_invocations(command: str) -> list[tuple[str, list[str], list[str]]]:
    """Return each Git subcommand, arguments, and invocation-local global options."""
    tokens = _shell_tokens(command)
    invocations: list[tuple[str, list[str], list[str]]] = []
    value_options = {
        "-c", "-C", "--config-env", "--exec-path", "--git-dir", "--namespace",
        "--super-prefix", "--work-tree",
    }
    for index, token in enumerate(tokens):
        if _command_name(token) not in {"git", "git.exe"}:
            continue
        segment_end = index + 1
        while segment_end < len(tokens) and not _is_shell_boundary(tokens[segment_end]):
            segment_end += 1
        cursor = index + 1
        while cursor < segment_end:
            current = tokens[cursor]
            lowered = current.casefold()
            if current == "--":
                cursor += 1
                break
            if lowered in value_options:
                cursor += 2
                continue
            if any(lowered.startswith(prefix + "=") for prefix in value_options if prefix.startswith("--")):
                cursor += 1
                continue
            if (current.startswith("-C") or current.startswith("-c")) and len(current) > 2:
                cursor += 1
                continue
            if current.startswith("-"):
                cursor += 1
                continue
            break
        if cursor < segment_end:
            invocations.append((tokens[cursor].casefold(), tokens[cursor + 1 : segment_end], tokens[index + 1 : cursor]))
    return invocations


def _option_present(args: list[str], *names: str) -> bool:
    lowered_names = {name.casefold() for name in names}
    for arg in args:
        lowered = arg.casefold()
        if lowered in lowered_names:
            return True
        if any(name.startswith("--") and lowered.startswith(name + "=") for name in lowered_names):
            return True
        if any(
            len(name) == 2 and name.startswith("-") and not lowered.startswith("--")
            and lowered.startswith(name) and len(lowered) > 2
            for name in lowered_names
        ):
            return True
    return False


def _short_flag_present(args: list[str], characters: str) -> bool:
    wanted = set(characters)
    return any(
        len(arg) > 1 and arg.startswith("-") and not arg.startswith("--")
        and any(character in wanted for character in arg[1:])
        for arg in args
    )


def _dry_run_requested(args: list[str]) -> bool:
    return _option_present(args, "-n", "--dry-run") or _short_flag_present(args, "n")


def _git_config_assignments(global_options: list[str]) -> list[str]:
    assignments: list[str] = []
    for index, token in enumerate(global_options):
        if token == "-c" and index + 1 < len(global_options):
            assignments.append(global_options[index + 1])
        elif token.startswith("-c") and len(token) > 2 and not token.startswith("--"):
            assignments.append(token[2:])
    return assignments


def _push_remote(args: list[str]) -> str | None:
    """Identify an explicit push remote; None retains conservative default-remote handling."""
    value_options = {"--receive-pack", "--exec", "-o", "--push-option"}
    cursor = 0
    while cursor < len(args):
        item = args[cursor]
        if item == "--repo" and cursor + 1 < len(args):
            return args[cursor + 1]
        if item.startswith("--repo="):
            return item.split("=", 1)[1]
        if item in value_options:
            cursor += 2
            continue
        if item == "--":
            return args[cursor + 1] if cursor + 1 < len(args) else None
        if not item.startswith("-"):
            return item
        cursor += 1
    return None


def _forced_push_config_requested(global_options: list[str], args: list[str]) -> bool:
    remote = _push_remote(args)
    for assignment in _git_config_assignments(global_options):
        match = re.match(r"remote\.([^=]+)\.push=(.*)", assignment, re.IGNORECASE)
        if match and (remote is None or match.group(1) == remote) and match.group(2).lstrip().startswith("+"):
            return True
    for index, token in enumerate(global_options):
        config_env = ""
        if token.casefold().startswith("--config-env="):
            config_env = token.split("=", 1)[1]
        elif token.casefold() == "--config-env" and index + 1 < len(global_options):
            config_env = global_options[index + 1]
        match = re.match(r"remote\.([^=\s]+)\.push=\S+$", config_env, re.IGNORECASE)
        if match and (remote is None or match.group(1) == remote):
            return True
    return False


def _git_facts(
    command: str, *, _alias_depth: int = 0, _inherited_global_options: tuple[str, ...] = (),
) -> dict[str, bool]:
    facts = {
        "commit": False, "push": False, "non_force_push": False, "force_push": False, "reset": False, "clean": False,
        "delete": False, "branch_create": False, "branch_switch": False, "unclassifiable": False,
    }
    for subcommand, args, invocation_options in _git_invocations(command):
        global_options = [*_inherited_global_options, *invocation_options]
        alias_commands: dict[str, str] = {}
        for assignment in _git_config_assignments(global_options):
            match = re.match(r"alias\.([^=\s]+)=(.*)", assignment, re.IGNORECASE)
            if match:
                alias_commands[match.group(1).casefold()] = match.group(2).lstrip("!").strip()
        lowered_args = [item.casefold() for item in args]
        if _alias_depth < 2 and subcommand in alias_commands:
            alias_command = alias_commands[subcommand]
            seen_aliases = {subcommand}
            for _ in range(32):
                alias_tokens = _shell_tokens(alias_command)
                if not alias_tokens:
                    break
                alias_head = alias_tokens[0].casefold()
                if alias_head not in alias_commands:
                    break
                if alias_head in seen_aliases:
                    facts["unclassifiable"] = True
                    break
                seen_aliases.add(alias_head)
                alias_command = " ".join([alias_commands[alias_head], *alias_tokens[1:]]).strip()
            else:
                facts["unclassifiable"] = True
            alias_command = " ".join([alias_command, shlex.join(args)]).strip()
            nested_command = alias_command if any(
                _command_name(item) in {"git", "git.exe"} for item in _shell_tokens(alias_command)
            ) else f"git {alias_command}"
            nested = _git_facts(
                nested_command, _alias_depth=_alias_depth + 1,
                _inherited_global_options=tuple(global_options),
            )
            for key, value in nested.items():
                facts[key] = facts[key] or value
            continue
        if subcommand == "commit":
            facts["commit"] = True
        elif subcommand == "reset":
            facts["reset"] = True
        elif subcommand == "clean":
            facts["clean"] = not _dry_run_requested(args)
        elif subcommand == "push":
            dry_run = _dry_run_requested(args)
            facts["push"] = True
            invocation_force_push = _option_present(
                args, "-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror"
            ) or any(re.fullmatch(r"-[A-Za-z]+", item) and "f" in item[1:] for item in args) \
                or any(item.startswith("+") and item != "+" for item in args) \
                or _forced_push_config_requested(global_options, args)
            facts["force_push"] = facts["force_push"] or invocation_force_push
            facts["non_force_push"] = facts["non_force_push"] or not invocation_force_push
            facts["delete"] = facts["delete"] or (not dry_run and (
                _option_present(args, "-d", "--delete") or _option_present(args, "--prune")
                or any(item.startswith(":") and len(item) > 1 for item in args)
            ))
        elif subcommand == "send-pack":
            dry_run = _dry_run_requested(args)
            facts["push"] = True
            invocation_force_push = _option_present(args, "-f", "--force", "--mirror") \
                or any(re.fullmatch(r"-[A-Za-z]+", item) and "f" in item[1:] for item in args) \
                or any(item.startswith("+") and item != "+" for item in args)
            facts["force_push"] = facts["force_push"] or invocation_force_push
            facts["non_force_push"] = facts["non_force_push"] or not invocation_force_push
            facts["delete"] = facts["delete"] or (not dry_run and (
                _option_present(args, "-d", "--delete")
                or any(item.startswith(":") and len(item) > 1 for item in args)
            ))
        elif subcommand == "switch":
            if _option_present(args, "-c", "-C", "--create", "--orphan", "-t", "--track") \
                    or _short_flag_present(args, "cCt"):
                facts["branch_create"] = True
            elif any(item == "-" or not item.startswith("-") for item in args):
                facts["branch_switch"] = True
        elif subcommand == "checkout":
            if _option_present(args, "-b", "-B", "--orphan", "-t", "--track") \
                    or _short_flag_present(args, "bBt"):
                facts["branch_create"] = True
            elif "--" not in args and not _option_present(args, "--ours", "--theirs", "-p", "--patch"):
                facts["branch_switch"] = any(item == "-" or not item.startswith("-") for item in args)
        elif subcommand == "branch":
            if _option_present(args, "-d", "-D", "--delete") or _short_flag_present(args, "dD"):
                facts["delete"] = True
            listing_or_noncreate = _option_present(
                args, "-a", "--all", "-r", "--remotes", "-l", "--list", "-d", "-D", "--delete",
                "-m", "-M", "--move", "--show-current", "--contains", "--no-contains", "--merged", "--no-merged",
                "--points-at", "--format", "--sort", "--column", "--color", "-i", "--ignore-case",
            )
            copy_or_track = _option_present(args, "-c", "-C", "--copy", "--track", "--no-track") \
                or _short_flag_present(args, "cC")
            positional = any(not item.startswith("-") for item in args)
            facts["branch_create"] = facts["branch_create"] or copy_or_track or (positional and not listing_or_noncreate)
        elif subcommand == "worktree" and lowered_args and lowered_args[0] == "add":
            add_args = args[1:]
            explicit_create = _option_present(add_args, "-b", "-B", "--orphan") \
                or _short_flag_present(add_args, "bB")
            detached = _option_present(add_args, "-d", "--detach") or _short_flag_present(add_args, "d")
            positional: list[str] = []
            cursor = 0
            after_separator = False
            while cursor < len(add_args):
                item = add_args[cursor]
                lowered = item.casefold()
                if after_separator:
                    positional.append(item)
                elif item == "--":
                    after_separator = True
                elif lowered == "--reason":
                    cursor += 1
                elif lowered.startswith("--reason=") or item.startswith("-"):
                    pass
                else:
                    positional.append(item)
                cursor += 1
            implicit_create = not detached and len(positional) < 2
            facts["branch_create"] = facts["branch_create"] or explicit_create or implicit_create
        elif subcommand == "worktree" and lowered_args and lowered_args[0] == "remove":
            facts["delete"] = True
        elif subcommand == "worktree" and lowered_args and lowered_args[0] == "prune":
            facts["delete"] = not _dry_run_requested(args[1:])
        elif subcommand == "tag" and (_option_present(args, "-d", "--delete") or _short_flag_present(args, "d")):
            facts["delete"] = True
        elif subcommand == "remote" and lowered_args and lowered_args[0] in {"remove", "rm"}:
            facts["delete"] = True
        elif subcommand == "remote" and lowered_args and lowered_args[0] == "prune":
            facts["delete"] = not _dry_run_requested(args[1:])
        elif subcommand == "stash" and lowered_args and lowered_args[0] in {"drop", "clear"}:
            facts["delete"] = True
        elif subcommand == "reflog" and lowered_args and lowered_args[0] in {"delete", "expire"}:
            facts["delete"] = not _dry_run_requested(args[1:])
        elif subcommand == "update-ref" and (
                _option_present(args, "-d", "--delete") or _option_present(args, "--stdin")):
            facts["delete"] = True
    if _alias_depth < 8:
        for nested_command in _nested_shell_commands(command):
            nested = _git_facts(
                nested_command, _alias_depth=_alias_depth + 1,
                _inherited_global_options=_inherited_global_options,
            )
            for key, value in nested.items():
                facts[key] = facts[key] or value
    elif _nested_shell_commands(command):
        facts["unclassifiable"] = True
    return facts


def _github_pr_creation_requested(command: str, *, _depth: int = 0) -> bool:
    for segment in _command_segments(command):
        segment_text = " ".join(segment)
        for index, token in enumerate(segment):
            command_name = _command_name(token)
            args = segment[index + 1 :]
            lowered = [item.casefold() for item in args]
            if command_name in {"hub", "hub.exe"} and any(item in {"pull-request", "pull_request"} for item in lowered):
                return True
            if command_name in {"glab", "glab.exe"} and "mr" in lowered:
                mr_index = lowered.index("mr")
                if "create" in lowered[mr_index + 1 :]:
                    return True
            if command_name in {"gh", "gh.exe"}:
                if "pr" in lowered:
                    pr_index = lowered.index("pr")
                    if "create" in lowered[pr_index + 1 :]:
                        return True
                if "api" not in lowered:
                    continue
                api_index = lowered.index("api")
                api_args = args[api_index + 1 :]
                api_lowered = [item.casefold() for item in api_args]
                if any("createpullrequest" in item.replace("_", "") for item in api_lowered):
                    return True
                if "graphql" in api_lowered and (
                        _option_present(api_args, "--input")
                        or any(re.search(r"(?:^|=)@[^\s]+", item) for item in api_args)):
                    return True
                method = ""
                for arg_index, arg in enumerate(api_args):
                    lowered_arg = arg.casefold()
                    if lowered_arg in {"-x", "--method"} and arg_index + 1 < len(api_args):
                        method = api_args[arg_index + 1].casefold()
                    elif lowered_arg.startswith("-x") and len(lowered_arg) > 2:
                        method = lowered_arg[2:]
                    elif lowered_arg.startswith("--method="):
                        method = lowered_arg.split("=", 1)[1]
                if not method and _option_present(api_args, "-f", "-F", "--field", "--raw-field", "--input"):
                    method = "post"
                if method == "post" and any(GITHUB_PULLS_ENDPOINT_RE.search(item) for item in api_args):
                    return True
        lowered_text = segment_text.casefold()
        if GITHUB_PULLS_ENDPOINT_RE.search(lowered_text):
            command_names = {_command_name(item) for item in segment}
            curl_config = bool(command_names.intersection({"curl", "curl.exe"})) and (
                _option_present(segment, "--config")
                or bool(re.search(r"(?:^|\s)-K(?:\s|=|\S)", segment_text))
            )
            if curl_config:
                return True
            post_marker = re.search(
                r"\bpost\b|\.post(?:async)?\s*|(?:^|\s)-x\s*post|--request(?:=|\s+)post"
                r"|--data(?:-[\w-]+)?(?:=|\s+)|--json(?:=|\s+)|--form(?:-string)?(?:=|\s+)"
                r"|(?:^|\s)-d(?:\s|=|@|\S)",
                lowered_text,
            )
            uppercase_form = re.search(r"(?:^|\s)-F(?:\s|=|\S)", segment_text)
            if post_marker or uppercase_form:
                return True
    if re.search(
        r"\.post(?:async)?\s*\([^)]*(?:^|/)repos/[^/\s]+/[^/\s]+/pulls(?:$|[/?#'\"])",
        command,
        re.IGNORECASE,
    ):
        return True
    if _depth < 8 and any(
        _github_pr_creation_requested(nested_command, _depth=_depth + 1)
        for nested_command in _nested_shell_commands(command)
    ):
        return True
    if _depth >= 8 and _nested_shell_commands(command):
        return True
    return False
DESTRUCTIVE_CREDENTIAL_RE = re.compile(
    r"\b(?:write|export|print|show|dump|copy|store|commit|publish)\b.*\b(?:token|secret|password|cookie|private[-_ ]?key|credentials?)\b"
    r"|(?:写入|导出|显示|复制|存储|提交|发布).*(?:凭据|令牌|密钥|密码|私钥)",
    re.IGNORECASE,
)
PRODUCTION_MUTATION_RE = re.compile(
    r"(?:\b(?:deploy|release|publish|migrate|modify|write|delete|restart|scale)\b.{0,80}\b(?:production|prod)\b)"
    r"|(?:\b(?:production|prod)\b.{0,80}\b(?:deploy|release|publish|migrate|modify|write|delete|restart|scale)\b)"
    r"|(?:部署|发布|迁移|修改|写入|删除|重启).{0,40}生产(?:环境)?"
    r"|生产(?:环境)?.{0,40}(?:部署|发布|迁移|修改|写入|删除|重启)",
    re.IGNORECASE,
)
CREDENTIAL_ACTION_RE = re.compile(
    r"\b(?:read|access|write|export|print|show|dump|copy|store|publish)\b.{0,80}"
    r"\b(?:credential|credentials|token|secret|password|cookie|private[-_ ]?key)\b"
    r"|(?:读取|访问|写入|导出|显示|复制|发布).{0,40}(?:凭据|令牌|密钥|密码|私钥)",
    re.IGNORECASE,
)
IRREVERSIBLE_ACTION_RE = re.compile(
    r"\b(?:irreversible|delete[-_ ]?account|permanent(?:ly)?[-_ ]?delete)\b|不可逆|永久删除",
    re.IGNORECASE,
)
EXTERNAL_COST_RE = re.compile(
    r"\b(?:purchase|buy|payment|pay|paid[-_ ]?(?:service|action)|external[-_ ]?cost)\b"
    r"|购买|支付|付费|外部费用",
    re.IGNORECASE,
)
READONLY_DISCOVERY_COMMANDS = {
    "cat",
    "find",
    "findstr",
    "get-content",
    "grep",
    "rg",
    "select-string",
    "type",
}
LITERAL_PRINT_ONLY_RE = re.compile(
    r"^\s*print\s*\(\s*(?:[rub]*)(?:\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')\s*\)\s*;?\s*$",
    re.IGNORECASE | re.DOTALL,
)
SENSITIVE_ENV_REFERENCE_RE = re.compile(
    r"(?:\$(?:env:)?\{?|%)(?:[A-Za-z0-9_]*(?:token|secret|password|credential|cookie|private[_-]?key)[A-Za-z0-9_]*)(?:\}|%)?"
    r"|\b(?:printenv|set)\s+[A-Za-z0-9_]*(?:token|secret|password|credential|cookie|private[_-]?key)[A-Za-z0-9_]*\b",
    re.IGNORECASE,
)
SENSITIVE_FILE_ARGUMENT_RE = re.compile(
    r"(?:^|[/\\])(?:\.env(?:\.[^/\\]+)?|credentials?(?:\.[^/\\]+)?|secrets?(?:\.[^/\\]+)?|"
    r"id_(?:rsa|dsa|ecdsa|ed25519)|[^/\\]*(?:private[-_ ]?key)[^/\\]*)$",
    re.IGNORECASE,
)


def _sensitive_read_segment(segment: list[str]) -> bool:
    if not segment:
        return False
    rendered = " ".join(segment)
    if SENSITIVE_ENV_REFERENCE_RE.search(rendered):
        return True
    for raw in segment[1:]:
        candidate = raw.strip("\"'")
        if not candidate or candidate.startswith("-"):
            continue
        normalized = candidate.replace("~", str(Path.home()), 1)
        if SENSITIVE_FILE_ARGUMENT_RE.search(candidate) or (
            ("/" in candidate or "\\" in candidate or candidate.startswith("."))
            and is_sensitive_path(Path(normalized))
        ):
            return True
    return False


def _readonly_risk_segment(segment: list[str]) -> bool:
    if not segment:
        return True
    executable = _command_name(segment[0])
    lowered = [item.casefold() for item in segment[1:]]
    if executable == "rg":
        return not any(item == "--pre" or item.startswith("--pre=") for item in lowered)
    if executable == "find":
        return not any(
            item in {"-exec", "-execdir", "-ok", "-okdir", "-delete"}
            for item in lowered
        )
    if executable in READONLY_DISCOVERY_COMMANDS:
        return True
    if executable in {"echo", "printf", "write-output"}:
        return True
    if executable in {"git", "git.exe"}:
        return True
    if executable in {"pytest", "mypy", "pyright"}:
        return True
    if executable == "ruff" and lowered and lowered[0] == "check":
        return True
    if executable in {"npm", "npm.cmd"} and lowered:
        if lowered[0] in {"test", "t"}:
            return True
        if len(lowered) >= 2 and lowered[0] == "run" and lowered[1] in {"test", "test:unit", "test:ci"}:
            return True
    if (
        executable in {"python", "python3", "py"}
        and len(lowered) >= 2
        and lowered[0] == "-m"
        and lowered[1] in {"pytest", "unittest"}
    ):
        return True
    if executable in {"python", "python3", "py"} and "-c" in lowered:
        code_index = lowered.index("-c") + 2
        return code_index < len(segment) and bool(
            LITERAL_PRINT_ONLY_RE.fullmatch(segment[code_index])
        )
    return False


def _command_risk_surfaces(
    command: str,
    argv: list[str] | None,
    *,
    _depth: int = 0,
) -> list[str]:
    if _depth >= 8:
        return [command]
    segments = [argv] if argv else _command_segments(command)
    surfaces: list[str] = []
    launchers = {
        "sh", "bash", "dash", "zsh", "cmd", "powershell", "pwsh",
        "start-process",
    }
    nested_commands: list[str] = []
    if argv:
        executable = _command_name(argv[0]) if argv else ""
        command_flags = {"-c", "/c", "-command", "--command", "-commandwithargs"}
        if executable in launchers:
            for index, token in enumerate(argv[1:], start=1):
                flag = token.casefold()
                clustered_posix_c = (
                    executable in {"sh", "bash", "dash", "zsh"}
                    and flag.startswith("-")
                    and not flag.startswith("--")
                    and "c" in flag[1:]
                )
                if (flag in command_flags or clustered_posix_c) and index + 1 < len(argv):
                    nested_commands.append(" ".join(argv[index + 1 :]))
                    break
    else:
        # Parse the original command before rebuilding individual segments.  A quoted
        # launcher payload may itself contain shell separators; rebuilding first would
        # turn those separators into outer boundaries and silently drop later risks.
        nested_commands.extend(_nested_shell_commands(command))
    for nested_command in nested_commands:
        surfaces.extend(
            _command_risk_surfaces(
                nested_command,
                None,
                _depth=_depth + 1,
            )
        )
    for segment in segments:
        sensitive_read = _sensitive_read_segment(segment)
        if not segment or (_readonly_risk_segment(segment) and not sensitive_read):
            continue
        segment_text = " ".join(segment)
        if nested_commands and _command_name(segment[0]) in launchers:
            if sensitive_read:
                surfaces.append(f"export credential {segment_text}")
            continue
        surfaces.append(
            f"export credential {segment_text}" if sensitive_read else segment_text
        )
    return list(dict.fromkeys(surfaces))


def _risk_requirements(
    request: dict[str, Any],
    *,
    category: str,
    action_type: str,
    action: str,
    command: str,
) -> list[tuple[str, str]]:
    params = _parameters(request)
    raw_argv = params.get("argv", request.get("argv"))
    argv = (
        list(raw_argv)
        if isinstance(raw_argv, list)
        and raw_argv
        and all(isinstance(item, str) for item in raw_argv)
        else None
    )
    normalized_action_type = action_type.casefold().replace("-", "_")
    detected: dict[str, str] = {}
    if category == "credential" or normalized_action_type in {
        "credential", "credential_export",
    }:
        detected["credential"] = normalized_action_type if normalized_action_type in {"credential", "credential_export"} else "credential"
    if category == "production" or normalized_action_type in {
        "production", "production_mutation",
    }:
        detected["production"] = normalized_action_type if normalized_action_type in {"production", "production_mutation"} else "production"
    if category == "irreversible_operation" or normalized_action_type in {
        "irreversible_operation", "irreversible_external_action", "irreversible_migration",
    }:
        detected["irreversible_operation"] = normalized_action_type if normalized_action_type in {"irreversible_operation", "irreversible_external_action", "irreversible_migration"} else "irreversible_operation"
    if category == "external_cost" or normalized_action_type in {
        "external_cost", "payment", "purchase", "paid_external_service",
    }:
        detected["external_cost"] = normalized_action_type if normalized_action_type in {"external_cost", "payment", "purchase", "paid_external_service"} else "external_cost"

    surfaces = [
        " ".join(part for part in (action_type, action) if part),
        *_command_risk_surfaces(command, argv),
    ]
    for surface in surfaces:
        if CREDENTIAL_ACTION_RE.search(surface):
            detected.setdefault("credential", "credential")
        if PRODUCTION_MUTATION_RE.search(surface):
            detected.setdefault("production", "production_mutation")
        if IRREVERSIBLE_ACTION_RE.search(surface):
            detected.setdefault("irreversible_operation", "irreversible_external_action")
        if EXTERNAL_COST_RE.search(surface):
            detected.setdefault("external_cost", "external_cost")
    order = {
        "credential": 0,
        "production": 1,
        "irreversible_operation": 2,
        "external_cost": 3,
    }
    return sorted(detected.items(), key=lambda item: order[item[0]])
BROWSER_HIGH_RISK_RE = re.compile(
    r"\b(?:submit|purchase|buy|pay|delete|publish|send|post|approve|login[-_ ]?state|cookie|token)\b",
    re.IGNORECASE,
)

CLICK_ACTIONS = {
    "computer_use.click",
    "mcp__computer_use__.click",
    "browser.click",
    "browser.mouse.click",
    "playwright.click",
    "playwright.mouse.click",
    "agent_browser.click",
    "agent-browser.click",
}
SECONDARY_ACTIONS = {
    "computer_use.perform_secondary_action",
    "computer_use.perfom_secondary_action",
    "mcp__computer_use__.perform_secondary_action",
    "mcp__computer_use__.perfom_secondary_action",
    "browser.perform_secondary_action",
    "browser.perfom_secondary_action",
    "playwright.perform_secondary_action",
    "playwright.perfom_secondary_action",
    "agent_browser.perform_secondary_action",
    "agent_browser.perfom_secondary_action",
    "agent-browser.perform_secondary_action",
    "agent-browser.perfom_secondary_action",
}
CONTEXT_MENU_ACTIONS = {
    "browser.context_menu",
    "playwright.context_menu",
    "agent_browser.context_menu",
    "agent-browser.context_menu",
}
KEY_ACTIONS = {
    "computer_use.press_key",
    "mcp__computer_use__.press_key",
    "browser.press_key",
    "playwright.press_key",
    "agent_browser.press_key",
    "agent-browser.press_key",
}
GUI_INPUT_ACTIONS = CLICK_ACTIONS | SECONDARY_ACTIONS | CONTEXT_MENU_ACTIONS | KEY_ACTIONS
GUI_CONTAINER_ACTIONS = {
    "browser",
    "playwright",
    "agent_browser",
    "agent-browser",
    "gui",
    "desktop",
    "computer",
    "computer_use",
    "mcp__computer_use__",
    "mcp__playwright__",
    "mcp__browser__",
    "terminal",
    "tmux",
    "codex_tui",
    "interactive_session",
}
GUI_PARAMETER_ACTIONS = GUI_INPUT_ACTIONS | GUI_CONTAINER_ACTIONS
GUI_ACTION_PREFIXES = tuple(f"{action}." for action in sorted(GUI_CONTAINER_ACTIONS)) + (
    "mcp__browser__",
    "mcp__computer_use__",
    "mcp__playwright__",
)
BUTTON_PARAMETER_NAMES = {"button", "mouse_button"}
KEY_PARAMETER_NAMES = {"key", "keys", "hotkey", "shortcut"}
TEXT_PARAMETER_NAMES = {
    "action",
    "command",
    "description",
    "instruction",
    "instructions",
    "label",
    "name",
    "text",
}
def _normalize_path(path: str | Path) -> Path:
    return Path(str(path).replace("\\", "/")).expanduser()


def _inside(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _path_violations(
    paths: list[str],
    no_touch_paths: list[str],
    repository_root: str,
) -> list[dict[str, str]]:
    violations: list[dict[str, str]] = []
    no_touch = [_normalize_path(path) for path in no_touch_paths if str(path).strip()]
    root = _normalize_path(repository_root) if repository_root.strip() else None
    for raw in paths:
        path = _normalize_path(raw)
        if root is not None and not (_inside(path, root) or path.resolve() == root.resolve()):
            violations.append({"path": str(raw), "code": "outside-repository"})
        if any(_inside(path, base) or path.resolve() == base.resolve() for base in no_touch):
            violations.append({"path": str(raw), "code": "no-touch-path"})
        if is_sensitive_path(path):
            violations.append({"path": str(raw), "code": "sensitive-path"})
    return violations


def _destructive_authorization_status(
    authorization_context: AuthorizationContext | None,
    targets: list[str],
) -> str:
    if authorization_context is None or "shell" not in authorization_context.authorized_actions:
        return "not-authorized"
    if not authorization_context.destructive_target_paths \
            or not authorization_context.destructive_scope_paths:
        return "binding-missing"
    command_targets = {_canonical_target(item) for item in targets}
    authorized_targets = {
        _canonical_target(item) for item in authorization_context.destructive_target_paths
    }
    if command_targets != authorized_targets:
        return "target-mismatch"
    authorized_scopes = [
        _normalize_path(item) for item in authorization_context.destructive_scope_paths
    ]
    for target in targets:
        normalized_target = _normalize_path(target)
        if not any(
            _inside(normalized_target, scope)
            or normalized_target.resolve() == scope.resolve()
            for scope in authorized_scopes
        ):
            return "scope-mismatch"
    return "exact-match"


def destructive_command_targets(command: str) -> tuple[str, ...]:
    """Return the canonical parser's exact destructive target projection."""

    facts = _destructive_shell_facts(command).get("facts", [])
    return tuple(dict.fromkeys(
        str(target)
        for fact in facts
        if isinstance(fact, dict)
        for target in fact.get("targets", [])
        if str(target).strip()
    ))


def _parameters(request: dict[str, Any]) -> dict[str, Any]:
    params = request.get("parameters") or request.get("tool_args") or {}
    return params if isinstance(params, dict) else {}


def _is_gui_parameter_action(action: str) -> bool:
    return action in GUI_PARAMETER_ACTIONS or action.startswith(GUI_ACTION_PREFIXES)


def _dedupe(items: list[Any]) -> list[Any]:
    seen: set[str] = set()
    result: list[Any] = []
    for item in items:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True) if isinstance(item, dict) else str(item)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _evaluate_policy_decision(
    request: dict[str, Any],
    authorization_context: AuthorizationContext | None,
) -> dict[str, Any]:
    params = _parameters(request)
    category = str(request.get("category") or "").strip().lower()
    action = str(request.get("action") or "").strip()
    action_type = str(
        request.get("action_type")
        or params.get("action_type")
        or category
        or action
    ).strip()
    command = str(request.get("command") or params.get("command") or action)
    risk_requirements = _risk_requirements(
        request,
        category=category,
        action_type=action_type,
        action=action,
        command=command,
    )
    if category in {"", "legacy", "shell"} and risk_requirements:
        category, action_type = risk_requirements[0]
    action_surface = " ".join(part for part in (action_type, action) if part)
    command_lower = command.lower()
    paths = [str(item) for item in (request.get("paths") or request.get("target_paths") or [])]
    no_touch_paths = [str(item) for item in request.get("no_touch_paths") or []]
    roots = request.get("roots") if isinstance(request.get("roots"), dict) else {}
    repository_root = str(
        request.get("repository_root")
        or roots.get("repository_root")
        or roots.get("implementation_root")
        or ""
    )
    # Serialized request data is untrusted and cannot grant Git/publish authority.
    user_authorized_actions = set(
        authorization_context.authorized_actions if authorization_context is not None else ()
    )
    missing_risk_requirements = [
        (required_category, required_action)
        for required_category, required_action in risk_requirements
        if authorization_context is None
        or (
            required_category not in user_authorized_actions
            and required_action not in user_authorized_actions
        )
    ]
    trusted_action_authorized = bool(
        authorization_context is not None
        and (
            category in user_authorized_actions
            or action_type.casefold().replace("-", "_") in user_authorized_actions
        )
    )
    engineering_request = str(request.get("engineering_request") or "").strip()
    explicit_current_user_request = trusted_action_authorized

    git_facts = _git_facts(command)
    if authorization_context is not None:
        trusted_action_authorized = bool(
            trusted_action_authorized
            or (git_facts["commit"] and "commit" in user_authorized_actions)
            or (git_facts["push"] and "push" in user_authorized_actions)
            or (git_facts["branch_create"] and "branch_creation_authorized" in user_authorized_actions)
            or (
                (git_facts["reset"] or git_facts["clean"] or git_facts["delete"])
                and "git_destructive" in user_authorized_actions
            )
        )
        explicit_current_user_request = trusted_action_authorized
    git_danger_labels = {
        DANGEROUS_LABELS["push"], DANGEROUS_LABELS["force_push"], DANGEROUS_LABELS["commit"],
        DANGEROUS_LABELS["reset"], DANGEROUS_LABELS["clean"], DANGEROUS_LABELS["remove_tree"],
    }
    blocked_fragments = [
        name
        for segment in _command_segments(command)
        for name, pattern in DANGEROUS_COMMAND_PATTERNS
        if name not in git_danger_labels and pattern.search(" ".join(segment).casefold())
    ]
    if git_facts["commit"]:
        blocked_fragments.append(DANGEROUS_LABELS["commit"])
    if git_facts["push"]:
        blocked_fragments.append(DANGEROUS_LABELS["push"])
    if git_facts["force_push"]:
        blocked_fragments.append(DANGEROUS_LABELS["force_push"])
    destructive_git_reset = git_facts["reset"] and bool(
        re.search(r"(?:^|\s)(?:--hard|-{1,2}merge)(?:\s|$)", command, re.IGNORECASE)
    )
    destructive_git_clean = git_facts["clean"]
    if destructive_git_reset:
        blocked_fragments.append(DANGEROUS_LABELS["reset"])
    if destructive_git_clean:
        blocked_fragments.append(DANGEROUS_LABELS["clean"])
    blocked_fragments = list(dict.fromkeys(blocked_fragments))
    force_push_requested = git_facts["force_push"] or bool(FORCE_PUSH_RE.search(action_surface))
    pr_creation_requested = bool(PR_CREATION_RE.search(action_surface)) or _github_pr_creation_requested(command)
    branch_creation_requested = git_facts["branch_create"] or bool(BRANCH_CREATION_RE.search(action_surface))
    branch_switch_requested = git_facts["branch_switch"] or bool(BRANCH_SWITCH_RE.search(action_surface))
    destructive_git_requested = git_facts["delete"] or destructive_git_reset or destructive_git_clean
    unclassifiable_git_requested = git_facts["unclassifiable"]
    encoded_shell_requested = _encoded_shell_requested(command)
    dynamic_shell_requested = _powershell_dynamic_invocation_requested(command)
    destructive_shell = _destructive_shell_facts(command)
    destructive_shell_facts = destructive_shell["facts"]
    destructive_shell_targets = [
        str(target)
        for fact in destructive_shell_facts
        for target in fact["targets"]
    ]
    destructive_shell_unknown_target = any(fact["unknown_target"] for fact in destructive_shell_facts)
    destructive_shell_broad_target = any(
        _broad_destructive_target(target) for target in destructive_shell_targets
    )
    destructive_shell_target_mismatch = bool(
        destructive_shell["requested"]
        and {
            _canonical_target(target) for target in destructive_shell_targets
        } != {
            _canonical_target(target) for target in paths
        }
    )
    destructive_shell_authorization_status = _destructive_authorization_status(
        authorization_context,
        destructive_shell_targets,
    ) if destructive_shell["requested"] else "not-applicable"
    path_violations = _path_violations(paths, no_touch_paths, repository_root)
    reasons: list[str] = []
    decision = "allow"

    if category and category not in POLICY_CATEGORIES:
        decision = "block"
        reasons.append("unknown policy category is blocked fail-closed")
    force_push_authorized = "force_push" in user_authorized_actions
    pr_creation_authorized = "pr_creation" in user_authorized_actions
    if force_push_requested and not force_push_authorized:
        decision = "block"
        reasons.append("force push lacks explicit current-user force_push authorization")
    if pr_creation_requested and not pr_creation_authorized:
        decision = "block"
        reasons.append("pull request creation lacks explicit current-user pr_creation authorization")
    if force_push_requested and force_push_authorized:
        reasons.append("force push authorized by the original explicit user request")
    if pr_creation_requested and pr_creation_authorized:
        reasons.append("pull request creation authorized by the original explicit user request")
    if destructive_git_requested and "git_destructive" not in user_authorized_actions:
        if decision != "block":
            decision = "needs_user_decision"
        reasons.append("destructive Git action requires an explicit current-user request")
    elif destructive_git_requested:
        reasons.append("destructive Git action authorized by the original explicit user request")
    if encoded_shell_requested:
        decision = "block"
        reasons.append("encoded shell command is blocked because its action cannot be deterministically classified")
    if dynamic_shell_requested:
        decision = "block"
        reasons.append("dynamically composed PowerShell invocation is blocked because its action cannot be deterministically classified")
    if destructive_shell_broad_target:
        decision = "block"
        reasons.append("destructive shell command targets a filesystem root or user home and is permanently blocked")
    if destructive_shell_unknown_target:
        decision = "block"
        reasons.append("destructive shell command target cannot be determined; blocked fail-closed")
    if destructive_shell_target_mismatch:
        decision = "block"
        reasons.append("destructive shell command targets do not exactly match declared target_paths")
    if unclassifiable_git_requested:
        decision = "block"
        reasons.append("Git alias expansion is cyclic or exceeds the deterministic expansion bound")
    branch_creation_authorized = "branch_creation_authorized" in user_authorized_actions
    if branch_creation_requested and not branch_creation_authorized:
        decision = "block"
        reasons.append("branch creation lacks branch-creation-authorized from the current user instruction")
    publish_fragments = {
        DANGEROUS_LABELS["commit"], DANGEROUS_LABELS["push"], DANGEROUS_LABELS["force_push"],
    }
    explicitly_authorized_publish = bool(blocked_fragments) and all(
        fragment in publish_fragments
        and (
            (fragment == DANGEROUS_LABELS["commit"] and "commit" in user_authorized_actions)
            or (
                fragment == DANGEROUS_LABELS["push"]
                and (
                    "push" in user_authorized_actions
                    or (force_push_requested and force_push_authorized and not git_facts["non_force_push"])
                )
            )
            or (fragment == DANGEROUS_LABELS["force_push"] and force_push_authorized)
        )
        for fragment in blocked_fragments
    )
    explicitly_authorized_destructive_git = bool(blocked_fragments) and all(
        fragment in {DANGEROUS_LABELS["reset"], DANGEROUS_LABELS["clean"]}
        for fragment in blocked_fragments
    ) and "git_destructive" in user_authorized_actions

    if blocked_fragments and decision != "block":
        if explicitly_authorized_publish:
            reasons.append("commit/push authorized by the original explicit user request")
        elif explicitly_authorized_destructive_git:
            reasons.append("destructive Git action authorized by the original explicit user request")
        else:
            decision = "block"
            reasons.append("dangerous command is blocked by default")
    if path_violations:
        decision = "block"
        reasons.append("path policy violation")
    if destructive_shell["requested"] and decision == "allow":
        if trusted_action_authorized and destructive_shell_authorization_status == "exact-match":
            reasons.append("scoped destructive shell command authorized by the original explicit user request")
        elif trusted_action_authorized:
            decision = "block"
            reasons.append(
                "trusted destructive shell authorization is not bound to the exact targets and scope"
            )
        else:
            decision = "needs_user_decision"
            reasons.append("scoped destructive shell command requires an explicit current-user decision")
    if category == "git" and decision == "allow":
        normalized = command_lower.replace("-", "_")
        if "commit" in normalized and "commit" not in user_authorized_actions and not explicit_current_user_request:
            decision = "block"
            reasons.append("git commit lacks explicit current-user authorization")
        elif (
            "push" in normalized
            and "push" not in user_authorized_actions
            and not explicit_current_user_request
            and not (force_push_requested and force_push_authorized and not git_facts["non_force_push"])
        ):
            decision = "block"
            reasons.append("git push lacks explicit current-user authorization")
        elif branch_creation_requested and not branch_creation_authorized:
            decision = "block"
            reasons.append("branch creation lacks branch-creation-authorized from the current user instruction")
    if category == "publish" and decision == "allow":
        if "publish" not in user_authorized_actions and (
            not explicit_current_user_request or force_push_requested or pr_creation_requested
        ):
            decision = "block"
            reasons.append("publish lacks explicit current-user authorization")
    if category in {"knowledge_write", "context_write"} and decision == "allow":
        reasons.append(f"project-local {category} is authorized by the current task")
    credential_required = any(
        required_category == "credential"
        for required_category, _ in risk_requirements
    )
    raw_argv = params.get("argv", request.get("argv"))
    risk_argv = (
        list(raw_argv)
        if isinstance(raw_argv, list)
        and raw_argv
        and all(isinstance(item, str) for item in raw_argv)
        else None
    )
    credential_destructive = (
        action_type.casefold().replace("-", "_") == "credential_export"
        or any(
            DESTRUCTIVE_CREDENTIAL_RE.search(surface)
            for surface in _command_risk_surfaces(command, risk_argv)
        )
        or any(is_sensitive_path(Path(path)) for path in paths)
    )
    if credential_required and credential_destructive and decision != "block":
        decision = "block"
        reasons.append("credential or secret material must not be written, exported, or published")
    if category == "browser" and decision == "allow" and re.search(
        r"\b(?:purchase|buy|pay|payment|production[-_ ]?delete|delete[-_ ]?account)\b",
        command,
        re.IGNORECASE,
    ):
        if not explicit_current_user_request:
            decision = "needs_user_decision"
            reasons.append("unrequested payment, production, or irreversible browser action requires an explicit current-user request")
    if missing_risk_requirements and decision == "allow":
        decision = "needs_user_decision"
        missing_labels = ", ".join(
            required_action for _, required_action in missing_risk_requirements
        )
        reasons.append(
            "high-risk actions require explicit current-user authorization: "
            + missing_labels
        )
    if action_type.lower() in {
        "production_mutation",
        "production",
        "irreversible_migration",
        "irreversible_external_action",
        "paid_external_service",
        "external_cost",
        "payment",
        "purchase",
        "system_configuration_write",
    } and decision == "allow" and not explicit_current_user_request:
        decision = "needs_user_decision"
        reasons.append("high-risk external or irreversible action requires an explicit user decision")
    if not reasons:
        reasons.append("no policy blocker detected")

    secret_risk = "detected" if any(item["code"] == "sensitive-path" for item in path_violations) else "none"
    authorization_source = authorization_context.authorization_source if authorization_context is not None else (
        "explicit-user-engineering-request" if engineering_request else (
        "explicit-current-user-request" if explicit_current_user_request else (
            "explicit-user-publish-request" if explicitly_authorized_publish else "ordinary-safe-operation"
        )
    ))
    return {
        "decision": decision,
        "authorization_source": authorization_source,
        "authorization_instruction_sha256": (
            authorization_context.instruction_sha256 if authorization_context is not None else None
        ),
        "category": category or "legacy",
        "required_authorized_actions": [
            {"category": required_category, "action_type": required_action}
            for required_category, required_action in risk_requirements
        ],
        "missing_authorized_actions": [
            {"category": required_category, "action_type": required_action}
            for required_category, required_action in missing_risk_requirements
        ],
        "authorization_scope": "current-repository-only" if engineering_request else "action-specific",
        "reasons": reasons,
        "blocked_fragments": blocked_fragments,
        "destructive_shell_facts": destructive_shell_facts,
        "destructive_shell_target_status": (
            "broad-root-or-home" if destructive_shell_broad_target else
            "unknown" if destructive_shell_unknown_target else
            "mismatch" if destructive_shell_target_mismatch else
            "exact-match" if destructive_shell["requested"] else
            "not-applicable"
        ),
        "destructive_shell_authorization_status": destructive_shell_authorization_status,
        "path_violations": path_violations,
        "secret_risk": secret_risk,
        "safe_command": (
            decision == "allow"
            and not destructive_shell["requested"]
            and not blocked_fragments
            and not force_push_requested
            and not pr_creation_requested
            and not path_violations
        ),
    }


def evaluate_policy_decision(request: dict[str, Any]) -> dict[str, Any]:
    """Evaluate an untrusted request; serialized fields never grant privileged Git actions."""

    return _evaluate_policy_decision(request, None)


def evaluate_trusted_policy_decision(
    request: dict[str, Any],
    authorization_context: AuthorizationContext,
) -> dict[str, Any]:
    """Evaluate with authorization context supplied by the trusted host process."""

    if not isinstance(authorization_context, AuthorizationContext):
        raise TypeError("authorization_context must be an AuthorizationContext")
    return _evaluate_policy_decision(request, authorization_context)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate policy decision JSON")
    parser.add_argument("--request-json", required=True)
    args = parser.parse_args(argv)
    payload = json.loads(args.request_json)
    print(json.dumps(evaluate_policy_decision(payload), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
