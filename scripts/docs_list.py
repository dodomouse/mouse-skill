#!/usr/bin/env python3
"""List Markdown docs with optional summary/read_when front matter."""

from __future__ import annotations

import argparse
import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONTEXT_DIRS = ("codex_context", "context", "knowledge", "codex_knowledge")
EXCLUDED_DIRS = {".git", "__pycache__", "node_modules", "dist", "build", "codex_artifact"}
INTERNAL_MODULE_REGISTRY = Path("wuyong-task-wizard") / "internal-modules" / "registry.json"


@dataclass(frozen=True)
class DocEntry:
    path: str
    summary: str | None
    read_when: list[str]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "summary": self.summary,
            "read_when": self.read_when,
            "warnings": self.warnings,
        }


def rel(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def compact(values: list[Any]) -> list[str]:
    result: list[str] = []
    for value in values:
        normalized = str(value).strip()
        if normalized:
            result.append(normalized)
    return result


def parse_front_matter(text: str) -> tuple[str | None, list[str], str | None]:
    match = re.match(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.S)
    if not match:
        return None, [], "missing front matter"
    summary: str | None = None
    read_when: list[str] = []
    collecting = False
    for raw_line in match.group(1).splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("summary:"):
            summary = strip_quotes(stripped.split(":", 1)[1])
            collecting = False
            continue
        if stripped.startswith("read_when:"):
            collecting = True
            value = stripped.split(":", 1)[1].strip()
            if value.startswith("[") and value.endswith("]"):
                try:
                    parsed = ast.literal_eval(value)
                except (SyntaxError, ValueError):
                    pass
                else:
                    if isinstance(parsed, list):
                        read_when.extend(compact(parsed))
            continue
        if collecting and stripped.startswith("- "):
            read_when.append(strip_quotes(stripped[2:].strip()))
            continue
        collecting = False
    if summary is None or not summary.strip():
        return summary, read_when, "summary key missing or empty"
    return summary.strip(), read_when, None


def default_scan_roots(root: Path) -> list[Path]:
    roots: list[Path] = []
    docs = root / "docs"
    if docs.exists():
        roots.append(docs)
    skills_dir = root / "skills"
    if skills_dir.exists():
        roots.extend(path / "references" for path in sorted(skills_dir.glob("*")) if (path / "references").exists())
    roots.extend(path / "references" for path in sorted(root.glob("wuyong-*")) if (path / "references").exists())
    for dirname in DEFAULT_CONTEXT_DIRS:
        path = root / dirname
        if path.exists():
            roots.append(path)
    unique: list[Path] = []
    seen: set[str] = set()
    for path in roots:
        key = str(path.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def iter_markdown_files(base: Path) -> list[Path]:
    if not base.exists():
        return []
    if base.is_file():
        return [base] if base.suffix.lower() == ".md" else []
    files: list[Path] = []
    for path in base.rglob("*.md"):
        if any(part in EXCLUDED_DIRS for part in path.parts):
            continue
        if path.is_file():
            files.append(path)
    return sorted(files)


def load_entry(root: Path, path: Path, extra_read_when: list[str] | None = None) -> DocEntry:
    warnings: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return DocEntry(rel(root, path), None, [], [f"not UTF-8 text: {exc}"])
    summary, read_when, warning = parse_front_matter(text)
    for item in extra_read_when or []:
        if item and item not in read_when:
            read_when.append(item)
    if warning:
        warnings.append(warning)
    return DocEntry(rel(root, path), summary, read_when, warnings)


def internal_module_doc_index(root: Path) -> tuple[list[Path], dict[str, list[str]], list[dict[str, str]]]:
    registry_path = root / INTERNAL_MODULE_REGISTRY
    if not registry_path.exists():
        return [], {}, []
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{rel(root, registry_path)} is not parseable JSON: {exc}") from exc
    modules = registry.get("modules", [])
    if not isinstance(modules, list):
        raise ValueError(f"{rel(root, registry_path)} modules must be a list")
    paths: list[Path] = []
    extra_by_path: dict[str, list[str]] = {}
    warnings: list[dict[str, str]] = []
    for module in modules:
        if not isinstance(module, dict):
            continue
        module_id = str(module.get("module_id") or "").strip()
        base_terms = compact(
            [
                module_id,
                module.get("role") or "",
                *(module.get("routes") or []),
                *(module.get("when_to_load") or []),
            ]
        )
        candidates: list[str] = []
        entry = str(module.get("entry") or "").strip()
        if entry:
            candidates.append(entry)
        for key in ("references", "templates"):
            values = module.get(key) or []
            if isinstance(values, list):
                candidates.extend(str(item).strip() for item in values if str(item).strip())
        for candidate in candidates:
            path = root / candidate
            if not path.exists():
                warnings.append({"path": candidate, "message": f"missing internal module doc path for {module_id or 'unknown-module'}"})
                continue
            if path.suffix.lower() != ".md":
                continue
            paths.append(path)
            current = extra_by_path.setdefault(rel(root, path), [])
            for term in [*base_terms, candidate]:
                if term and term not in current:
                    current.append(term)
    return paths, extra_by_path, warnings


def matches(entry: DocEntry, query: str) -> bool:
    haystack = " ".join([entry.path, entry.summary or "", *entry.read_when]).lower()
    terms = [term for term in query.lower().split() if term]
    return all(term in haystack for term in terms)


def run(root: Path = ROOT, includes: list[str] | None = None, query: str | None = None) -> dict[str, Any]:
    root = root.resolve()
    scan_roots = default_scan_roots(root)
    internal_paths, internal_extra, registry_warnings = internal_module_doc_index(root)
    for include in includes or []:
        path = Path(include)
        if not path.is_absolute():
            path = root / path
        scan_roots.append(path)
    entries_by_path: dict[str, DocEntry] = {}
    for scan_root in scan_roots:
        for path in iter_markdown_files(scan_root):
            entry = load_entry(root, path, internal_extra.get(rel(root, path), []))
            entries_by_path[entry.path] = entry
    for path in internal_paths:
        entry = load_entry(root, path, internal_extra.get(rel(root, path), []))
        entries_by_path[entry.path] = entry
    entries = sorted(entries_by_path.values(), key=lambda item: item.path)
    if query:
        entries = [entry for entry in entries if matches(entry, query)]
    warnings = [
        {"path": entry.path, "message": warning}
        for entry in entries
        for warning in entry.warnings
    ] + registry_warnings
    return {
        "status": "WARN" if warnings else "PASS",
        "root": str(root),
        "scanned_roots": [rel(root, path) for path in scan_roots if path.exists()],
        "match": query,
        "docs_count": len(entries),
        "warnings": warnings,
        "docs": [entry.to_dict() for entry in entries],
    }


def print_text(result: dict[str, Any]) -> None:
    print(f"docs_count: {result['docs_count']}")
    if result.get("match"):
        print(f"match: {result['match']}")
    for item in result["docs"]:
        marker = f" - {item['summary']}" if item.get("summary") else ""
        print(f"- {item['path']}{marker}")
        if item.get("read_when"):
            print(f"  read_when: {'; '.join(item['read_when'])}")
        for warning in item.get("warnings", []):
            print(f"  warning: {warning}")
    if result["warnings"]:
        print("")
        print("warnings:")
        for warning in result["warnings"]:
            print(f"- {warning['path']}: {warning['message']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="List docs and read_when metadata")
    parser.add_argument("--root", default=str(ROOT), help="Repository root to scan")
    parser.add_argument("--include", action="append", default=[], help="Additional file or directory to scan")
    parser.add_argument("--match", help="Filter by summary/read_when/path terms")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    args = parser.parse_args()
    result = run(Path(args.root), includes=args.include, query=args.match)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_text(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
