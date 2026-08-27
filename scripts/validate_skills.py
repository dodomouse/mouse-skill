#!/usr/bin/env python3
"""Validate skill directories as small engineering units.

The validator is intentionally dependency-free. It understands the small YAML
front matter shape used by Codex skills without requiring PyYAML.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from aiskill_core.validation import ValidationFinding, add_finding, extract_frontmatter, rel_path, strip_quotes


ROOT = Path(__file__).resolve().parent.parent
DESCRIPTION_WARNING_CHARS = 100
CJK_RE = re.compile(r"[\u3400-\u9fff]")
MOJIBAKE_QUESTION_RE = re.compile(r"\?{2,}")
SCRIPT_EXTENSIONS = {".py", ".sh", ".bash", ".zsh", ".ps1", ".pwsh"}
OPENAI_AGENT_REQUIRED_FIELDS = (
    "interface.display_name",
    "interface.short_description",
    "default_prompt",
)
_GIT_DIRTY_PATHS_CACHE: dict[Path, set[str] | None] = {}


Finding = ValidationFinding
CoverageSkip = dict[str, Any]


def rel(root: Path, path: Path) -> str:
    return rel_path(root, path)


def add(items: list[Finding], severity: str, path: Path | str, message: str, root: Path) -> None:
    add_finding(items, severity, path, message, root)


def git_dirty_paths(root: Path) -> set[str] | None:
    resolved_root = root.resolve()
    cached = _GIT_DIRTY_PATHS_CACHE.get(resolved_root)
    if cached is not None or resolved_root in _GIT_DIRTY_PATHS_CACHE:
        return cached
    git = shutil.which("git")
    if git is None:
        _GIT_DIRTY_PATHS_CACHE[resolved_root] = None
        return None
    status = subprocess.run(
        [git, "status", "--porcelain", "-z", "--untracked-files=no"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if status.returncode != 0:
        _GIT_DIRTY_PATHS_CACHE[resolved_root] = None
        return None
    dirty: set[str] = set()
    chunks = status.stdout.split(b"\0")
    index = 0
    while index < len(chunks):
        entry = chunks[index]
        if not entry:
            index += 1
            continue
        status_code = entry[:2].decode("ascii", errors="replace")
        raw_path = entry[3:]
        if raw_path:
            dirty.add(raw_path.decode("utf-8", errors="replace"))
        index += 1
        if "R" in status_code or "C" in status_code:
            index += 1
    _GIT_DIRTY_PATHS_CACHE[resolved_root] = dirty
    return dirty


def read_tracked_text(path: Path, root: Path) -> str | None:
    try:
        rel_path = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None
    dirty_paths = git_dirty_paths(root)
    if dirty_paths is None or rel_path in dirty_paths:
        return None
    git = shutil.which("git")
    if git is None:
        return None
    content = subprocess.run(
        [git, "cat-file", "-p", f"HEAD:{rel_path}"],
        cwd=root,
        text=True,
        encoding="utf-8",
        errors="strict",
        capture_output=True,
        check=False,
    )
    if content.returncode != 0:
        return None
    return content.stdout


def read_text(path: Path, root: Path = ROOT) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        fallback = read_tracked_text(path, root)
        if fallback is not None:
            return fallback
        raise
    if "\x00" in text:
        fallback = read_tracked_text(path, root)
        if fallback is not None:
            return fallback
    return text


def contains_cjk(value: str) -> bool:
    return bool(CJK_RE.search(value))


def looks_like_question_mark_mojibake(value: str) -> bool:
    stripped = value.strip()
    if not stripped:
        return False
    question_count = stripped.count("?")
    return bool(MOJIBAKE_QUESTION_RE.search(stripped)) or (
        question_count >= 3 and question_count / max(len(stripped), 1) >= 0.1
    )


def extract_front_matter(text: str) -> tuple[dict[str, Any] | None, str | None]:
    return extract_frontmatter(text)


def discover_skill_files(root: Path) -> tuple[list[Path], str]:
    explicit_skills = sorted((root / "skills").glob("*/SKILL.md")) if (root / "skills").is_dir() else []
    root_skills = sorted(path / "SKILL.md" for path in root.glob("wuyong-*") if (path / "SKILL.md").is_file())
    if explicit_skills and root_skills:
        return sorted(explicit_skills + root_skills), "skills-and-root-wuyong"
    if explicit_skills:
        return explicit_skills, "skills"
    return root_skills, "root-wuyong"


def simple_yaml_tree(text: str) -> dict[str, Any]:
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        if ":" not in raw_line:
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        key, value = raw_line.strip().split(":", 1)
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1] if stack else root
        value = value.strip()
        if value:
            parent[key.strip()] = strip_quotes(value)
        else:
            child: dict[str, Any] = {}
            parent[key.strip()] = child
            stack.append((indent, child))
    return root


def get_dotted(data: dict[str, Any], dotted: str) -> Any:
    value: Any = data
    for part in dotted.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def script_kind(path: Path, root: Path = ROOT) -> str | None:
    suffix = path.suffix.lower()
    if suffix == ".py":
        return "python"
    if suffix in {".sh", ".bash", ".zsh"}:
        return "shell"
    if suffix in {".ps1", ".pwsh"}:
        return "powershell"
    try:
        first = read_text(path, root).splitlines()[0]
    except IndexError:
        return None
    except (OSError, UnicodeDecodeError):
        return None
    if "python" in first:
        return "python"
    if "bash" in first or "sh" in first or "zsh" in first:
        return "shell"
    if "pwsh" in first or "powershell" in first:
        return "powershell"
    return None


def run_command(command: list[str], cwd: Path) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, f"{type(exc).__name__}: {exc}"
    output = "\n".join(part for part in (completed.stdout, completed.stderr) if part)
    return completed.returncode, output.strip()


def shell_syntax_check_path(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def command_start_unavailable(returncode: int, output: str) -> bool:
    if returncode != 127:
        return False
    unavailable_markers = (
        "OSError:",
        "WinError 1312",
        "No such file or directory",
        "The system cannot find the file specified",
    )
    return any(marker in output for marker in unavailable_markers)


def platform_family(platform_name: str) -> str:
    if platform_name == "win32":
        return "windows"
    if platform_name == "darwin":
        return "macos"
    if platform_name.startswith("linux"):
        return "linux"
    return platform_name


def syntax_check_required(kind: str, platform_name: str) -> bool:
    if kind == "powershell":
        return platform_name == "win32"
    if kind == "shell":
        return platform_name != "win32"
    raise ValueError(f"unsupported external syntax check kind: {kind}")


def record_syntax_skip(
    skipped_coverage: dict[str, CoverageSkip],
    *,
    kind: str,
    path: Path,
    root: Path,
    platform_name: str,
    reason: str,
) -> None:
    required = syntax_check_required(kind, platform_name)
    check = f"{kind}-syntax:{'current-platform-required' if required else 'non-native-optional'}"
    entry = skipped_coverage.setdefault(
        check,
        {
            "check": check,
            "kind": kind,
            "current_platform": platform_family(platform_name),
            "target_platform": "windows" if kind == "powershell" else "posix",
            "requirement": "required" if required else "optional",
            "reasons": [],
            "affected_files": [],
        },
    )
    if reason not in entry["reasons"]:
        entry["reasons"].append(reason)
    relative_path = rel(root, path)
    if relative_path not in entry["affected_files"]:
        entry["affected_files"].append(relative_path)


def validate_script(
    path: Path,
    root: Path,
    errors: list[Finding],
    skipped_coverage: dict[str, CoverageSkip],
    platform_name: str,
) -> None:
    if not os.access(path, os.R_OK):
        add(errors, "error", path, "script is not readable", root)
        return
    kind = script_kind(path, root)
    if kind is None:
        return
    if kind == "python":
        try:
            compile(read_text(path, root), str(path), "exec")
        except (SyntaxError, ValueError, UnicodeDecodeError) as exc:
            add(errors, "error", path, f"python syntax check failed: {type(exc).__name__}: {exc}", root)
        return
    if kind == "shell":
        shell = shutil.which("bash") or shutil.which("sh")
        if shell is None:
            record_syntax_skip(
                skipped_coverage,
                kind=kind,
                path=path,
                root=root,
                platform_name=platform_name,
                reason="bash/sh is unavailable",
            )
            return
        rc, output = run_command([shell, "-n", shell_syntax_check_path(path, root)], root)
        if rc != 0:
            if command_start_unavailable(rc, output):
                record_syntax_skip(
                    skipped_coverage,
                    kind=kind,
                    path=path,
                    root=root,
                    platform_name=platform_name,
                    reason=f"bash/sh could not be started: {output}",
                )
            else:
                add(errors, "error", path, f"shell syntax check failed: {output}", root)
        return
    pwsh = shutil.which("pwsh") or shutil.which("powershell")
    if pwsh is None:
        record_syntax_skip(
            skipped_coverage,
            kind=kind,
            path=path,
            root=root,
            platform_name=platform_name,
            reason="pwsh/powershell is unavailable",
        )
        return
    if Path(pwsh).name.lower().startswith("powershell"):
        command = [
            pwsh,
            "-NoProfile",
            "-Command",
            f"$null = [scriptblock]::Create((Get-Content -Raw -Encoding UTF8 -LiteralPath {json.dumps(str(path))}))",
        ]
    else:
        command = [
            pwsh,
            "-NoProfile",
            "-Command",
            f"$null = [scriptblock]::Create((Get-Content -Raw -Encoding UTF8 -LiteralPath {json.dumps(str(path))}))",
        ]
    rc, output = run_command(command, root)
    if rc != 0:
        if command_start_unavailable(rc, output):
            record_syntax_skip(
                skipped_coverage,
                kind=kind,
                path=path,
                root=root,
                platform_name=platform_name,
                reason=f"pwsh/powershell could not be started: {output}",
            )
        else:
            add(errors, "error", path, f"PowerShell syntax check failed: {output}", root)


def validate_openai_agent(path: Path, root: Path, errors: list[Finding]) -> None:
    try:
        data = simple_yaml_tree(read_text(path, root))
    except UnicodeDecodeError as exc:
        add(errors, "error", path, f"agents/openai.yaml is not UTF-8 text: {exc}", root)
        return
    for field in OPENAI_AGENT_REQUIRED_FIELDS:
        value = get_dotted(data, field)
        if not isinstance(value, str) or not value.strip():
            add(errors, "error", path, f"agents/openai.yaml missing non-empty {field}", root)


def validate_skill_file(
    skill_md: Path,
    root: Path,
    names: dict[str, Path],
    errors: list[Finding],
    warnings: list[Finding],
    skipped_coverage: dict[str, CoverageSkip],
    platform_name: str,
) -> None:
    try:
        text = read_text(skill_md, root)
    except UnicodeDecodeError as exc:
        add(errors, "error", skill_md, f"SKILL.md is not UTF-8 text: {exc}", root)
        return
    front_matter, fm_error = extract_front_matter(text)
    if fm_error:
        add(errors, "error", skill_md, fm_error, root)
        return
    assert front_matter is not None
    name = front_matter.get("name")
    description = front_matter.get("description")
    if not isinstance(name, str) or not name.strip():
        add(errors, "error", skill_md, "front matter missing non-empty string field: name", root)
    else:
        normalized = name.strip()
        previous = names.get(normalized)
        if previous:
            add(errors, "error", skill_md, f"duplicate skill name {normalized!r}; also used by {rel(root, previous)}", root)
        else:
            names[normalized] = skill_md
        if skill_md.parent.name.startswith("wuyong-") and normalized != skill_md.parent.name:
            add(errors, "error", skill_md, f"front matter name {normalized!r} must match directory {skill_md.parent.name!r}", root)
    if not isinstance(description, str) or not description.strip():
        add(errors, "error", skill_md, "front matter missing non-empty string field: description", root)
    elif isinstance(name, str) and skill_md.parent.name.startswith("wuyong-") and not contains_cjk(description):
        add(errors, "error", skill_md, "front matter description for wuyong skill must contain readable Chinese text", root)
    else:
        if isinstance(name, str) and skill_md.parent.name.startswith("wuyong-") and looks_like_question_mark_mojibake(description):
            add(errors, "error", skill_md, "front matter description appears to contain question-mark mojibake", root)
        if len(description.strip()) > DESCRIPTION_WARNING_CHARS:
            add(
                warnings,
                "warning",
                skill_md,
                f"description is long ({len(description.strip())} chars); keep routing descriptions short and generic",
                root,
            )
    agents_path = skill_md.parent / "agents" / "openai.yaml"
    if agents_path.exists():
        validate_openai_agent(agents_path, root, errors)
    scripts_dir = skill_md.parent / "scripts"
    if scripts_dir.exists():
        for path in sorted(p for p in scripts_dir.rglob("*") if p.is_file()):
            validate_script(
                path,
                root,
                errors,
                skipped_coverage,
                platform_name,
            )


def run(root: Path = ROOT, *, platform_name: str | None = None) -> dict[str, Any]:
    root = root.resolve()
    platform_name = platform_name or sys.platform
    skill_files, layout = discover_skill_files(root)
    errors: list[Finding] = []
    warnings: list[Finding] = []
    skipped_coverage: dict[str, CoverageSkip] = {}
    names: dict[str, Path] = {}
    if not skill_files:
        add(warnings, "warning", root, "no skill SKILL.md files found", root)
    for skill_md in skill_files:
        validate_skill_file(
            skill_md,
            root,
            names,
            errors,
            warnings,
            skipped_coverage,
            platform_name,
        )
    internal_modules = root / "wuyong-task-wizard" / "internal-modules"
    if internal_modules.exists():
        for skill_md in sorted(internal_modules.rglob("SKILL.md")):
            add(errors, "error", skill_md, "internal modules must use MODULE.md, not SKILL.md", root)
    skipped = list(skipped_coverage.values())
    coverage_complete = not skipped
    required_checks_complete = not any(
        item["requirement"] == "required" for item in skipped
    )
    status = (
        "FAIL"
        if errors
        else "UNVERIFIED"
        if not required_checks_complete
        else "PASS"
    )
    return {
        "status": status,
        "root": str(root),
        "current_platform": platform_family(platform_name),
        "layout": layout,
        "checked_skills_count": len(skill_files),
        "errors": [item.to_dict() for item in errors],
        "warnings": [item.to_dict() for item in warnings],
        "coverage_complete": coverage_complete,
        "required_checks_complete": required_checks_complete,
        "skipped_checks": list(skipped_coverage),
        "skipped_coverage": skipped,
        "coverage": {
            "complete": coverage_complete,
            "required": {"complete": required_checks_complete},
            "skipped": skipped,
        },
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"root: {result['root']}")
    print(f"layout: {result['layout']}")
    print(f"checked_skills_count: {result['checked_skills_count']}")
    print(f"coverage_complete: {str(result['coverage_complete']).lower()}")
    print(f"required_checks_complete: {str(result['required_checks_complete']).lower()}")
    print("errors:")
    if result["errors"]:
        for item in result["errors"]:
            print(f"- {item['path']}: {item['message']}")
    else:
        print("(none)")
    print("skipped_coverage:")
    if result["skipped_coverage"]:
        for item in result["skipped_coverage"]:
            print(
                f"- {item['check']} ({item['requirement']}): "
                f"{len(item['affected_files'])} file(s)"
            )
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for item in result["warnings"]:
            print(f"- {item['path']}: {item['message']}")
    else:
        print("(none)")


def result_exit_code(result: dict[str, Any]) -> int:
    return 0 if result["status"] in {"PASS", "WARN"} else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Codex skill directories")
    parser.add_argument("--root", default=str(ROOT), help="Repository root to scan")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    args = parser.parse_args()
    result = run(Path(args.root))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_text(result)
    return result_exit_code(result)


if __name__ == "__main__":
    raise SystemExit(main())
