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
    "commit", "push", "publish", "branch_creation_authorized", "branch_switch_authorized",
    "path", "shell", "browser", "knowledge_write", "context_write", "credential",
    "production", "irreversible_operation", "external_cost",
})
TRUSTED_AUTHORIZATION_SOURCES = frozenset({
    "explicit_current_user_request", "explicit_user_request", "explicit_user_scope",
    "current_user_instruction", "authorized_scope_expansion",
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
PERMANENT_FORCE_PUSH_RE = re.compile(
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


def _git_invocations(command: str) -> list[tuple[str, list[str]]]:
    """Return Git subcommands after deterministically skipping global options."""
    tokens = _shell_tokens(command)
    invocations: list[tuple[str, list[str]]] = []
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
            invocations.append((tokens[cursor].casefold(), tokens[cursor + 1 : segment_end]))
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


def _forced_push_config_requested(command: str) -> bool:
    tokens = _shell_tokens(command)
    for index, token in enumerate(tokens):
        match = re.match(r"remote\.[^=]+\.push=(.*)", token, re.IGNORECASE)
        if match and match.group(1).lstrip().startswith("+"):
            return True
        lowered = token.casefold()
        config_env = ""
        if lowered.startswith("--config-env="):
            config_env = token.split("=", 1)[1]
        elif lowered == "--config-env" and index + 1 < len(tokens):
            config_env = tokens[index + 1]
        if re.match(r"remote\.[^=\s]+\.push=\S+$", config_env, re.IGNORECASE):
            return True
    return False


def _git_facts(command: str, *, _alias_depth: int = 0) -> dict[str, bool]:
    facts = {
        "commit": False, "push": False, "force_push": False, "reset": False, "clean": False,
        "delete": False, "branch_create": False, "branch_switch": False, "unclassifiable": False,
    }
    alias_commands: dict[str, str] = {}
    for token in _shell_tokens(command):
        match = re.match(r"alias\.([^=\s]+)=(.*)", token, re.IGNORECASE)
        if match:
            alias_commands[match.group(1).casefold()] = match.group(2).lstrip("!").strip()
    for subcommand, args in _git_invocations(command):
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
            nested = _git_facts(nested_command, _alias_depth=_alias_depth + 1)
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
            facts["force_push"] = facts["force_push"] or _option_present(
                args, "-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror"
            ) or any(re.fullmatch(r"-[A-Za-z]+", item) and "f" in item[1:] for item in args) \
                or any(item.startswith("+") and item != "+" for item in args) \
                or _forced_push_config_requested(command)
            facts["delete"] = facts["delete"] or (not dry_run and (
                _option_present(args, "-d", "--delete") or _option_present(args, "--prune")
                or any(item.startswith(":") and len(item) > 1 for item in args)
            ))
        elif subcommand == "send-pack":
            dry_run = _dry_run_requested(args)
            facts["push"] = True
            facts["force_push"] = facts["force_push"] or _option_present(args, "-f", "--force", "--mirror") \
                or any(re.fullmatch(r"-[A-Za-z]+", item) and "f" in item[1:] for item in args) \
                or any(item.startswith("+") and item != "+" for item in args)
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
            nested = _git_facts(nested_command, _alias_depth=_alias_depth + 1)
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
    r"\b(?:write|export|print|show|dump|copy|store|commit|publish)\b.*\b(?:token|secret|password|cookie|private[-_ ]?key|credential)\b",
    re.IGNORECASE,
)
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
RESUME_GATED_ACTIONS = {
    "shell",
    "browser",
    "tmux",
    "write_file",
    "test",
    "typecheck",
    "build",
} | GUI_PARAMETER_ACTIONS
HOTKEY_MODIFIERS = {"ctrl", "control", "cmd", "command", "super", "win", "windows", "alt", "option", "meta"}
RIGHT_CLICK_RE = re.compile(
    r"\b(right[-_ ]?click|context[-_ ]?menu|perfo?r?m_secondary_action)\b"
    r"|\bmouse_button\s*[:=]\s*['\"]?right\b"
    r"|\bbutton\s*[:=]\s*['\"]?right\b",
    re.IGNORECASE,
)
HOTKEY_RE = re.compile(r"\b(?:ctrl|control|cmd|command|super|win|windows|alt|option|meta)\s*[-+]\s*[a-z0-9]", re.IGNORECASE)
TRANSCRIPT_OVERLAY_RE = re.compile(
    r"\b(?:ctrl|control)\s*[-+ ]\s*t\b|\bopen[-_ ]?transcript\b|\btranscript\s+overlay\b",
    re.IGNORECASE,
)
INTERRUPT_CONTROL_RE = re.compile(
    r"\b(?:ctrl|control)\s*[-+ ]\s*[cdz]\b|\bC-[cdz]\b|\bSIGINT\b|\bCTRL_BREAK(?:_EVENT)?\b|\bKeyboardInterrupt\b",
    re.IGNORECASE,
)
TMUX_SEND_KEYS_RE = re.compile(r"\btmux\s+send[-_ ]keys\b", re.IGNORECASE)
TMUX_CONTROL_KEY_RE = re.compile(r"\b(?:C-[cdz]|Ctrl[-+ ]?[CDZ]|Control[-+ ]?[CDZ])\b", re.IGNORECASE)
PROCESS_TERMINATION_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:taskkill|Stop-Process|GenerateConsoleCtrlEvent)\b"
    r"|(?:^|[;&|]\s*)kill\s+(?!(?:-0\b|--signal\s+0\b|-s\s+0\b))",
    re.IGNORECASE,
)
HARD_BLOCKED_DESKTOP_INPUT_CODES = {
    "transcript-overlay-hotkey",
    "interrupt-signal",
    "tmux-control-key",
    "process-termination",
}


def _normalize_path(path: str | Path) -> Path:
    return Path(str(path).replace("\\", "/")).expanduser()


def _inside(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _path_violations(paths: list[str], allowed_paths: list[str], no_touch_paths: list[str]) -> list[dict[str, str]]:
    violations: list[dict[str, str]] = []
    allowed = [_normalize_path(path) for path in allowed_paths if str(path).strip()]
    no_touch = [_normalize_path(path) for path in no_touch_paths if str(path).strip()]
    for raw in paths:
        path = _normalize_path(raw)
        if allowed and not any(_inside(path, base) or path.resolve() == base.resolve() for base in allowed):
            violations.append({"path": str(raw), "code": "outside-allowed-paths"})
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


def _parameters(request: dict[str, Any]) -> dict[str, Any]:
    params = request.get("parameters") or request.get("tool_args") or {}
    return params if isinstance(params, dict) else {}


def _is_hotkey(key: str) -> bool:
    parts = [part.strip().lower() for part in re.split(r"[+\-\s]+", key) if part.strip()]
    return bool(parts and any(part in HOTKEY_MODIFIERS for part in parts))


def _render_parameter(value: Any) -> str:
    if isinstance(value, (list, tuple, set)):
        return " ".join(_render_parameter(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_render_parameter(item) for item in value.values())
    return str(value)


def _risk(code: str, message: str, *, authorized_input: str = "") -> dict[str, str]:
    item = {"code": code, "message": message}
    if authorized_input:
        item["authorized_input"] = authorized_input
    return item


def _normalize_authorized_input(value: Any) -> str:
    return re.sub(r"[\s_]+", "-", str(value).strip().lower())


def _authorization_tokens(request: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()
    authorization = request.get("desktop_input_authorization") or {}
    if not isinstance(authorization, dict):
        authorization = {}

    candidates: list[Any] = []
    for key in ("authorized_desktop_inputs", "authorized_inputs", "inputs"):
        value = request.get(key)
        if isinstance(value, list):
            candidates.extend(value)
        auth_value = authorization.get(key)
        if isinstance(auth_value, list):
            candidates.extend(auth_value)

    text_candidates: list[str] = []
    confirmation = request.get("user_confirmation") or {}
    if isinstance(confirmation, dict):
        text_candidates.append(str(confirmation.get("confirmation_text") or ""))
    text_candidates.append(str(request.get("confirmation_text") or ""))

    for item in candidates:
        normalized = _normalize_authorized_input(item)
        if normalized:
            tokens.add(normalized)
    for text in text_candidates:
        for match in re.finditer(r"desktop-input-authorized\s*:\s*([A-Za-z0-9+_.-]+)", text, re.IGNORECASE):
            tokens.add(_normalize_authorized_input(match.group(1)))
    return tokens


def _has_explicit_user_confirmation(request: dict[str, Any]) -> bool:
    confirmation = request.get("user_confirmation") or {}
    if not isinstance(confirmation, dict):
        return False
    text = str(confirmation.get("confirmation_text") or "").strip()
    source = str(confirmation.get("authorization_source") or "").strip().lower().replace("-", "_")
    accepted_sources = {
        "explicit_current_user_request",
        "explicit_user_request",
        "explicit_user_scope",
        "current_user_instruction",
        "authorized_scope_expansion",
    }
    return bool(text and source in accepted_sources)


def _hotkey_label(value: Any) -> str:
    rendered = _render_parameter(value)
    if TRANSCRIPT_OVERLAY_RE.search(rendered):
        return "ctrl+t"
    if INTERRUPT_CONTROL_RE.search(rendered):
        match = INTERRUPT_CONTROL_RE.search(rendered)
        if match:
            token = match.group(0).lower().replace("control", "ctrl")
            return re.sub(r"[\s_-]+", "+", token)
        return "ctrl+c"
    match = HOTKEY_RE.search(rendered)
    if not match:
        return ""
    return re.sub(r"\s+", "", match.group(0).lower().replace("control", "ctrl").replace("-", "+"))


def _is_gui_parameter_action(action: str) -> bool:
    return action in GUI_PARAMETER_ACTIONS or action.startswith(GUI_ACTION_PREFIXES)


def _desktop_parameter_risks(value: Any, *, key_name: str = "") -> list[dict[str, str]]:
    risks: list[dict[str, str]] = []
    normalized_key = key_name.lower().replace("-", "_")

    if normalized_key in BUTTON_PARAMETER_NAMES:
        button = str(value).lower()
        if button in {"right", "middle", "secondary"}:
            label = "right-click" if button == "right" else f"{button}-click"
            risks.append(_risk("secondary-gui-input", f"non-left mouse click requested: {button}", authorized_input=label))
    if normalized_key in KEY_PARAMETER_NAMES:
        key = _render_parameter(value)
        if TRANSCRIPT_OVERLAY_RE.search(key):
            risks.append(_risk("transcript-overlay-hotkey", f"Ctrl+T transcript overlay hotkey is hard-blocked: {key}"))
        elif INTERRUPT_CONTROL_RE.search(key):
            risks.append(_risk("interrupt-signal", f"interrupt control key is hard-blocked: {key}"))
        elif _is_hotkey(key) or HOTKEY_RE.search(key):
            risks.append(
                _risk(
                    "desktop-hotkey",
                    f"desktop hotkey requires exact current-user desktop input authorization: {key}",
                    authorized_input=_hotkey_label(key),
                )
            )
    if normalized_key in TEXT_PARAMETER_NAMES:
        text = _render_parameter(value)
        if RIGHT_CLICK_RE.search(text):
            risks.append(
                _risk(
                    "secondary-gui-input",
                    "right-click or context-menu parameter text requires exact current-user desktop input authorization",
                    authorized_input="right-click",
                )
            )
        if TRANSCRIPT_OVERLAY_RE.search(text):
            risks.append(_risk("transcript-overlay-hotkey", "Ctrl+T transcript overlay parameter text is hard-blocked"))
        elif INTERRUPT_CONTROL_RE.search(text):
            risks.append(_risk("interrupt-signal", "interrupt control parameter text is hard-blocked"))
        elif HOTKEY_RE.search(text):
            risks.append(
                _risk(
                    "desktop-hotkey",
                    "desktop hotkey parameter text requires exact current-user desktop input authorization",
                    authorized_input=_hotkey_label(text),
                )
            )

    if isinstance(value, dict):
        for nested_key, nested_value in value.items():
            risks.extend(_desktop_parameter_risks(nested_value, key_name=str(nested_key)))
    elif isinstance(value, (list, tuple)):
        for nested_value in value:
            risks.extend(_desktop_parameter_risks(nested_value, key_name=key_name))
    return risks


def _requires_resume_gate(action_type: str) -> bool:
    action = action_type.lower()
    return action in RESUME_GATED_ACTIONS or _is_gui_parameter_action(action)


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


def _desktop_input_risks(action_type: str, command: str, params: dict[str, Any]) -> list[dict[str, str]]:
    action = action_type.lower()
    command_lower = command.lower()
    gui_action = _is_gui_parameter_action(action)
    risks: list[dict[str, str]] = []
    mouse_button = str(params.get("mouse_button") or params.get("button") or "").lower()
    key = str(params.get("key") or "")

    if action in SECONDARY_ACTIONS or action in CONTEXT_MENU_ACTIONS:
        risks.append(
            _risk(
                "secondary-gui-input",
                "secondary GUI action or context menu requires exact current-user desktop input authorization",
                authorized_input="secondary-action",
            )
        )
    if gui_action and RIGHT_CLICK_RE.search(action):
        risks.append(
            _risk(
                "secondary-gui-input",
                "right-click or context-menu action type requires exact current-user desktop input authorization",
                authorized_input="right-click",
            )
        )
    if gui_action and mouse_button in {"right", "middle", "secondary"}:
        label = "right-click" if mouse_button == "right" else f"{mouse_button}-click"
        risks.append(_risk("secondary-gui-input", f"non-left mouse click requested: {mouse_button}", authorized_input=label))
    if gui_action and TRANSCRIPT_OVERLAY_RE.search(key):
        risks.append(_risk("transcript-overlay-hotkey", f"Ctrl+T transcript overlay hotkey is hard-blocked: {key}"))
    elif gui_action and INTERRUPT_CONTROL_RE.search(key):
        risks.append(_risk("interrupt-signal", f"interrupt control key is hard-blocked: {key}"))
    elif gui_action and _is_hotkey(key):
        risks.append(
            _risk(
                "desktop-hotkey",
                f"desktop hotkey requires exact current-user desktop input authorization: {key}",
                authorized_input=_hotkey_label(key),
            )
        )
    if RIGHT_CLICK_RE.search(command_lower):
        risks.append(
            _risk(
                "secondary-gui-input",
                "right-click or context-menu command text requires exact current-user desktop input authorization",
                authorized_input="right-click",
            )
        )
    if TRANSCRIPT_OVERLAY_RE.search(command_lower):
        risks.append(_risk("transcript-overlay-hotkey", "Ctrl+T transcript overlay command text is hard-blocked"))
    elif INTERRUPT_CONTROL_RE.search(command_lower):
        risks.append(_risk("interrupt-signal", "interrupt control command text is hard-blocked"))
    elif gui_action and HOTKEY_RE.search(command_lower):
        risks.append(
            _risk(
                "desktop-hotkey",
                "desktop hotkey command text requires exact current-user desktop input authorization",
                authorized_input=_hotkey_label(command_lower),
            )
        )
    if TMUX_SEND_KEYS_RE.search(command_lower) and TMUX_CONTROL_KEY_RE.search(command):
        risks.append(_risk("tmux-control-key", "tmux send-keys control key is hard-blocked"))
    if PROCESS_TERMINATION_RE.search(command):
        risks.append(_risk("process-termination", "process termination or console control signal is hard-blocked"))
    if gui_action:
        risks.extend(_desktop_parameter_risks(params))
    return _dedupe(risks)


def _risk_is_authorized(risk: dict[str, str], authorization_tokens: set[str]) -> bool:
    if risk["code"] in HARD_BLOCKED_DESKTOP_INPUT_CODES:
        return False
    authorized_input = _normalize_authorized_input(risk.get("authorized_input", ""))
    return bool(authorized_input and authorized_input in authorization_tokens)


def _evaluate_policy_decision(
    request: dict[str, Any],
    authorization_context: AuthorizationContext | None,
) -> dict[str, Any]:
    category = str(request.get("category") or "").strip().lower()
    action = str(request.get("action") or "").strip()
    action_type = str(request.get("action_type") or category or action).strip()
    command = str(request.get("command") or action)
    action_surface = " ".join(part for part in (action_type, action) if part)
    command_lower = command.lower()
    paths = [str(item) for item in (request.get("paths") or request.get("target_paths") or [])]
    allowed_paths = [str(item) for item in request.get("allowed_paths") or []]
    no_touch_paths = [str(item) for item in request.get("no_touch_paths") or []]
    # Serialized request data is untrusted and cannot grant Git/publish authority.
    user_authorized_actions = set(
        authorization_context.authorized_actions if authorization_context is not None else ()
    )
    trusted_action_authorized = bool(
        authorization_context is not None
        and (
            category in user_authorized_actions
            or action_type.casefold().replace("-", "_") in user_authorized_actions
        )
    )
    confirmed_policy = trusted_action_authorized
    engineering_request = str(request.get("engineering_request") or "").strip()
    active_task_no = str(request.get("active_task_no") or "")
    resume_gate_passed = bool(request.get("resume_gate_passed"))
    params = _parameters(request)
    authorization_tokens = _authorization_tokens(request) if authorization_context is not None else set()
    explicit_user_confirmation = trusted_action_authorized

    git_facts = _git_facts(command)
    if authorization_context is not None:
        trusted_action_authorized = bool(
            trusted_action_authorized
            or (git_facts["commit"] and "commit" in user_authorized_actions)
            or (git_facts["push"] and "push" in user_authorized_actions)
            or (git_facts["branch_create"] and "branch_creation_authorized" in user_authorized_actions)
            or (git_facts["branch_switch"] and "branch_switch_authorized" in user_authorized_actions)
        )
        confirmed_policy = trusted_action_authorized
        explicit_user_confirmation = trusted_action_authorized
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
    if git_facts["reset"]:
        blocked_fragments.append(DANGEROUS_LABELS["reset"])
    if git_facts["clean"]:
        blocked_fragments.append(DANGEROUS_LABELS["clean"])
    blocked_fragments = list(dict.fromkeys(blocked_fragments))
    force_push_requested = git_facts["force_push"] or bool(PERMANENT_FORCE_PUSH_RE.search(action_surface))
    pr_creation_requested = bool(PR_CREATION_RE.search(action_surface)) or _github_pr_creation_requested(command)
    branch_creation_requested = git_facts["branch_create"] or bool(BRANCH_CREATION_RE.search(action_surface))
    branch_switch_requested = git_facts["branch_switch"] or bool(BRANCH_SWITCH_RE.search(action_surface))
    destructive_git_delete_requested = git_facts["delete"]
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
    path_violations = _path_violations(paths, allowed_paths, no_touch_paths)
    desktop_input_risks = _desktop_input_risks(action_type, command, params)
    hard_blocked_desktop_inputs = [
        risk for risk in desktop_input_risks if risk["code"] in HARD_BLOCKED_DESKTOP_INPUT_CODES
    ]
    unauthorized_desktop_inputs = [
        risk for risk in desktop_input_risks if risk not in hard_blocked_desktop_inputs and not _risk_is_authorized(risk, authorization_tokens)
    ]
    gui_input_risks = [risk["message"] for risk in desktop_input_risks]
    reasons: list[str] = []
    decision = "allow"

    if category and category not in POLICY_CATEGORIES:
        decision = "block"
        reasons.append("unknown policy category is blocked fail-closed")
    if force_push_requested:
        decision = "block"
        reasons.append("force push is permanently forbidden")
    if pr_creation_requested:
        decision = "block"
        reasons.append("pull request creation is permanently forbidden")
    if destructive_git_delete_requested:
        decision = "block"
        reasons.append("destructive Git delete is blocked")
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
    branch_switch_authorized = "branch_switch_authorized" in user_authorized_actions
    if branch_switch_requested and not branch_switch_authorized:
        decision = "block"
        reasons.append("branch switch lacks explicit current-user authorization")

    publish_fragments = {DANGEROUS_LABELS["commit"], DANGEROUS_LABELS["push"]}
    explicitly_authorized_publish = bool(blocked_fragments) and all(
        fragment in publish_fragments
        and (
            (fragment == DANGEROUS_LABELS["commit"] and "commit" in user_authorized_actions)
            or (fragment == DANGEROUS_LABELS["push"] and "push" in user_authorized_actions)
        )
        for fragment in blocked_fragments
    )

    if blocked_fragments and decision != "block":
        if explicitly_authorized_publish:
            reasons.append("commit/push authorized by the original explicit user request")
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
    if hard_blocked_desktop_inputs:
        decision = "block"
        reasons.append("hard-blocked desktop input or interrupt signal")
        reasons.extend(risk["message"] for risk in hard_blocked_desktop_inputs)
    elif unauthorized_desktop_inputs and decision == "allow":
        decision = "block"
        reasons.append("protected desktop input is blocked without exact current-user authorization")
        reasons.extend(risk["message"] for risk in unauthorized_desktop_inputs)
    elif desktop_input_risks and decision == "allow":
        reasons.append("protected desktop input matched exact current-user authorization")
    if active_task_no and not resume_gate_passed and _requires_resume_gate(action_type) and decision == "allow":
        decision = "needs_user_decision"
        reasons.append("active task requires resume gate before execution")
    if bool(request.get("requires_confirmation")) and decision == "allow" and not confirmed_policy:
        decision = "needs_user_decision"
        reasons.append("explicit confirmation required")

    if category == "path" and paths and not allowed_paths and decision == "allow":
        decision = "needs_user_decision"
        reasons.append("path write without an allowed path boundary requires an explicit user decision")
    if category == "git" and decision == "allow":
        normalized = command_lower.replace("-", "_")
        if "commit" in normalized and "commit" not in user_authorized_actions and not explicit_user_confirmation:
            decision = "block"
            reasons.append("git commit lacks explicit current-user authorization")
        elif "push" in normalized and "push" not in user_authorized_actions and not explicit_user_confirmation:
            decision = "block"
            reasons.append("git push lacks explicit current-user authorization")
        elif branch_creation_requested and not branch_creation_authorized:
            decision = "block"
            reasons.append("branch creation lacks branch-creation-authorized from the current user instruction")
        elif branch_switch_requested and not branch_switch_authorized:
            decision = "block"
            reasons.append("branch switch lacks explicit current-user authorization")
    if category == "publish" and decision == "allow":
        if not explicit_user_confirmation and "publish" not in user_authorized_actions:
            decision = "block"
            reasons.append("publish lacks explicit current-user authorization")
    if category in {"knowledge_write", "context_write"} and decision == "allow":
        if not explicit_user_confirmation:
            decision = "needs_user_decision"
            reasons.append(f"{category} requires an explicit governed write authorization")
    if category == "credential" and decision == "allow":
        if DESTRUCTIVE_CREDENTIAL_RE.search(command) or any(is_sensitive_path(Path(path)) for path in paths):
            decision = "block"
            reasons.append("credential or secret material must not be written, exported, or published")
        elif not explicit_user_confirmation:
            decision = "needs_user_decision"
            reasons.append("credential access requires an explicit current-user authorization")
    if category == "browser" and decision == "allow" and BROWSER_HIGH_RISK_RE.search(command):
        if not explicit_user_confirmation:
            decision = "needs_user_decision"
            reasons.append("state-changing or login-state browser action requires explicit authorization")
    if category in {"production", "irreversible_operation", "external_cost"} and decision == "allow":
        if not explicit_user_confirmation:
            decision = "needs_user_decision"
            reasons.append(f"{category} requires an explicit current-user decision")
    if action_type.lower() in {
        "production_mutation",
        "irreversible_migration",
        "paid_external_service",
        "system_configuration_write",
    } and decision == "allow":
        decision = "needs_user_decision"
        reasons.append("high-risk external or irreversible action requires an explicit user decision")
    if not reasons:
        reasons.append("no policy blocker detected")

    secret_risk = "detected" if any(item["code"] == "sensitive-path" for item in path_violations) else "none"
    authorization_source = authorization_context.authorization_source if authorization_context is not None else (
        "explicit-user-engineering-request" if engineering_request else (
        "explicit-current-user-request" if explicit_user_confirmation else (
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
        "gui_input_risks": gui_input_risks,
        "desktop_input_risks": desktop_input_risks,
        "blocked_desktop_inputs": hard_blocked_desktop_inputs + unauthorized_desktop_inputs,
        "desktop_input_authorization_status": "exact-match" if desktop_input_risks and not hard_blocked_desktop_inputs and not unauthorized_desktop_inputs else "blocked-or-not-needed",
        "secret_risk": secret_risk,
        "safe_command": (
            decision == "allow"
            and not destructive_shell["requested"]
            and not blocked_fragments
            and not path_violations
            and not desktop_input_risks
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
