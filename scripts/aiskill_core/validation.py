from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def rel_path(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


@dataclass(frozen=True)
class ValidationFinding:
    severity: str
    path: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"severity": self.severity, "path": self.path, "message": self.message}


def add_finding(items: list[ValidationFinding], severity: str, path: Path | str, message: str, root: Path) -> None:
    location = rel_path(root, path) if isinstance(path, Path) else path
    items.append(ValidationFinding(severity=severity, path=location, message=message))


def extract_frontmatter(text: str) -> tuple[dict[str, Any] | None, str | None]:
    match = re.match(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.S)
    if not match:
        return None, "front matter must start on the first line and close with ---"
    data: dict[str, Any] = {}
    current_key: str | None = None
    for raw_line in match.group(1).splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        stripped = raw_line.strip()
        if current_key and stripped.startswith("- "):
            value = strip_quotes(stripped[2:].strip())
            current = data.setdefault(current_key, [])
            if isinstance(current, list):
                current.append(value)
            continue
        current_key = None
        if ":" not in raw_line:
            continue
        key, value = raw_line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if not value:
            data[key] = []
            current_key = key
        elif value.startswith("[") and value.endswith("]"):
            try:
                parsed = ast.literal_eval(value)
            except (SyntaxError, ValueError):
                data[key] = strip_quotes(value)
            else:
                data[key] = parsed if isinstance(parsed, list) else strip_quotes(value)
        else:
            data[key] = strip_quotes(value)
    return data, None


def required_file_findings(root: Path, files: list[Path], *, severity: str = "error") -> list[ValidationFinding]:
    findings: list[ValidationFinding] = []
    for path in files:
        if not path.exists():
            add_finding(findings, severity, path, "required file is missing", root)
    return findings
