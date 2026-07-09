"""Git observation parsers for status and diff output."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from observation_parsers import build_result, compact_lines


CONFLICT_CODES = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}
STATUS_CODE_CHARS = set(" MADRCU?!")
HUMAN_SECTION_HEADERS = {
    "Changes to be committed:": "staged",
    "Changes not staged for commit:": "unstaged",
    "Unmerged paths:": "conflicts",
    "Untracked files:": "untracked",
}
HUMAN_FILE_RE = re.compile(
    r"^\s*(modified|new file|deleted|renamed|copied|typechange|both modified|both added|"
    r"both deleted|added by us|added by them|deleted by us|deleted by them):\s+(.+)$",
    re.IGNORECASE,
)


def _path_from_porcelain(line: str) -> str:
    value = line[3:].strip() if len(line) > 3 else line.strip()
    if " -> " in value:
        value = value.split(" -> ", 1)[1]
    return value.strip('"')


def _is_porcelain_status_line(line: str) -> bool:
    if line.startswith("## "):
        return True
    if line.startswith(("?? ", "!! ")):
        return True
    if len(line) < 3 or line[2] not in {" ", "\t"}:
        return False
    return line[0] in STATUS_CODE_CHARS and line[1] in STATUS_CODE_CHARS and line[:2].strip() != ""


def _path_from_human(value: str) -> str:
    value = value.strip()
    if " -> " in value:
        value = value.split(" -> ", 1)[1]
    return value.strip('"')


def parse_git_status(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    branch = "unknown"
    counts = Counter({"staged": 0, "unstaged": 0, "untracked": 0, "conflicts": 0})
    changed_files: list[str] = []
    conflict_files: list[str] = []
    human_section = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("## "):
            branch = stripped[3:].split("...", 1)[0].split(" ", 1)[0]
            continue
        if stripped.startswith("On branch "):
            branch = stripped.removeprefix("On branch ").strip()
            continue
        if stripped in HUMAN_SECTION_HEADERS:
            human_section = HUMAN_SECTION_HEADERS[stripped]
            continue
        if stripped.startswith("(") or stripped.startswith("use "):
            continue
        if _is_porcelain_status_line(line):
            code = line[:2]
            path = _path_from_porcelain(line)
            if code == "??":
                counts["untracked"] += 1
            elif code in CONFLICT_CODES:
                counts["conflicts"] += 1
                if path:
                    conflict_files.append(path)
            else:
                if code[0] != " ":
                    counts["staged"] += 1
                if len(code) > 1 and code[1] != " ":
                    counts["unstaged"] += 1
            if path:
                changed_files.append(path)
            continue
        if human_section == "untracked" and line[:1].isspace():
            path = stripped
            if path and not path.startswith("("):
                counts["untracked"] += 1
                changed_files.append(path)
            continue
        match = HUMAN_FILE_RE.match(line)
        if match and human_section:
            path = _path_from_human(match.group(2))
            counts[human_section] += 1
            if human_section == "conflicts":
                conflict_files.append(path)
            if path:
                changed_files.append(path)

    changed_files = list(dict.fromkeys(changed_files))
    status = "compressed" if changed_files or branch != "unknown" else "not_needed"
    summary = (
        "git status: "
        f"branch={branch}, staged={counts['staged']}, unstaged={counts['unstaged']}, "
        f"untracked={counts['untracked']}, conflicts={counts['conflicts']}"
    )
    findings: list[Any] = [
        {
            "branch": branch,
            "staged": counts["staged"],
            "unstaged": counts["unstaged"],
            "untracked": counts["untracked"],
            "conflicts": counts["conflicts"],
        },
        {"top_changed_files": changed_files[:12]},
    ]
    failures = [f"conflict: {path}" for path in conflict_files[:12]] if counts["conflicts"] else []
    return build_result(
        status=status,
        strategy="stats_extraction",
        command=command,
        original_text=text,
        summary=summary,
        key_findings=findings,
        failures=failures,
        warnings=[],
        artifact_link=artifact_link,
        missing_full_output_warning=bool(changed_files),
    )


def parse_git_diff(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    files: list[str] = []
    hunks: list[str] = []
    insertions = 0
    deletions = 0
    for line in text.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                path = parts[3]
                if path.startswith("b/"):
                    path = path[2:]
                files.append(path)
            continue
        if line.startswith("@@ "):
            hunks.append(line.strip())
            continue
        if line.startswith("+") and not line.startswith("+++"):
            insertions += 1
        elif line.startswith("-") and not line.startswith("---"):
            deletions += 1

    changed_files = list(dict.fromkeys(files))
    status = "compressed" if changed_files or hunks else "not_needed"
    summary = (
        f"git diff: changed_files={len(changed_files)}, "
        f"insertions={insertions}, deletions={deletions}"
    )
    key_findings: list[Any] = [
        {"changed_file_count": len(changed_files), "insertions": insertions, "deletions": deletions},
        {"changed_files": changed_files[:20]},
        {"key_hunks": compact_lines(hunks, 12)},
    ]
    return build_result(
        status=status,
        strategy="stats_extraction",
        command=command,
        original_text=text,
        summary=summary,
        key_findings=key_findings,
        failures=[],
        warnings=[],
        artifact_link=artifact_link,
        missing_full_output_warning=bool(changed_files),
    )


def parse(text: str, command: str, artifact_link: str) -> dict[str, Any]:
    normalized = command.lower()
    if re.search(r"\bgit\s+(diff|show)\b|\bdiff\b", normalized):
        return parse_git_diff(text, command, artifact_link)
    return parse_git_status(text, command, artifact_link)
