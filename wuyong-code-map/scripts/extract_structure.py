#!/usr/bin/env python3
"""Deterministic single-file structure extraction for wuyong-code-map.

The extractor only reads files explicitly passed with --file. It does not walk
projects, run project commands, install dependencies, or write outputs. Every
candidate remains unverified and must be treated as a static source-line
candidate.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


TEXT_EXTENSIONS = {
    ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".xml",
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".go",
    ".rs", ".cs", ".php", ".rb", ".sql", ".sh", ".ps1",
}
SKIP_FUNCTION_NAMES = {"if", "for", "while", "switch", "catch", "function", "return", "test", "it", "describe"}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


class ExtractStructureError(Exception):
    pass


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def normalize_path(path: str | Path) -> str:
    return Path(str(path)).as_posix()


def is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def resolve_root(value: str | None) -> Path | None:
    if not value:
        return None
    return Path(value).resolve()


def resolve_policy_path(value: str, project_root: Path | None) -> Path:
    path = Path(value)
    if not path.is_absolute() and project_root is not None:
        path = project_root / path
    return path.resolve()


def resolve_input_file(value: str, project_root: Path | None) -> Path:
    path = Path(value)
    if not path.is_absolute() and project_root is not None:
        path = project_root / path
    return path.resolve()


def is_no_touch(path: Path, no_touch_paths: list[Path]) -> bool:
    return any(path == no_touch or is_relative_to(path, no_touch) for no_touch in no_touch_paths)


def read_text_limited(path: Path, max_bytes: int) -> tuple[str, bool]:
    data = path.read_bytes()
    truncated = len(data) > max_bytes
    if truncated:
        data = data[:max_bytes]
    return data.decode("utf-8-sig", errors="replace"), truncated


def short_snippet(value: str) -> str:
    return value.strip()[:240]


def candidate(kind: str, name: str, file_path: str, line_no: int, snippet: str) -> dict[str, Any]:
    return {
        "类型": kind,
        "名称": name,
        "文件": file_path,
        "行号": line_no,
        "片段": short_snippet(snippet),
        "置信度": "未验证",
        "证据类型": "source_line_candidate",
    }


def structure_item(kind: str, name: str, file_path: str, line_no: int, snippet: str, attrs: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "类型": kind,
        "名称": name,
        "文件": file_path,
        "行号": line_no,
        "片段": short_snippet(snippet),
        "属性": attrs or {},
        "置信度": "未验证",
        "证据类型": "source_line_candidate",
    }


def empty_candidates() -> dict[str, list[dict[str, Any]]]:
    return {
        "api_endpoints": [],
        "service_methods": [],
        "db_tables": [],
        "device_commands": [],
        "external_systems": [],
        "tests": [],
        "test_coverage": [],
        "business_terms": [],
    }


def empty_structure() -> dict[str, list[dict[str, Any]]]:
    return {
        "imports": [],
        "classes": [],
        "functions": [],
        "methods": [],
        "db_tables": [],
        "tests": [],
    }


def is_test_path(rel: str) -> bool:
    lower = rel.lower()
    return "/tests/" in f"/{lower}" or re.search(r"\.(test|spec|e2e)\.", lower) is not None


def detect_import(line: str, line_no: int, rel: str, structure: dict[str, list[dict[str, Any]]]) -> None:
    patterns = [
        r"^\s*import\s+.+?\s+from\s+[\"']([^\"']+)[\"']",
        r"^\s*import\s+[\"']([^\"']+)[\"']",
        r"\brequire\s*\(\s*[\"']([^\"']+)[\"']\s*\)",
        r"^\s*from\s+([A-Za-z0-9_.]+)\s+import\s+",
        r"^\s*import\s+([A-Za-z0-9_.]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, line)
        if match:
            structure["imports"].append(structure_item("导入候选", match.group(1), rel, line_no, line))
            return


def detect_api(line: str, line_no: int, rel: str, candidates: dict[str, list[dict[str, Any]]]) -> None:
    for match in re.finditer(r"\b(GET|POST|PUT|DELETE|PATCH)\s+(/[A-Za-z0-9_{}:./-]+)", line, re.I):
        candidates["api_endpoints"].append(candidate("API 候选", f"{match.group(1).upper()} {match.group(2)}", rel, line_no, line))
    for match in re.finditer(r"\b(get|post|put|delete|patch)\s*\(\s*[\"']([^\"']+)[\"']", line, re.I):
        candidates["api_endpoints"].append(candidate("API 候选", f"{match.group(1).upper()} {match.group(2)}", rel, line_no, line))
    for match in re.finditer(r"[\"']((?:GET|POST|PUT|DELETE|PATCH)\s+/[A-Za-z0-9_{}:./-]+)[\"']", line, re.I):
        verb, route = match.group(1).split(" ", 1)
        candidates["api_endpoints"].append(candidate("API 候选", f"{verb.upper()} {route}", rel, line_no, line))
    if "/api/" in line and not re.search(r"\b(GET|POST|PUT|DELETE|PATCH)\s+/", line, re.I):
        for match in re.finditer(r"(/api/[A-Za-z0-9_{}:./-]+)", line):
            candidates["api_endpoints"].append(candidate("API 候选", match.group(1), rel, line_no, line))


def detect_db(line: str, line_no: int, rel: str, candidates: dict[str, list[dict[str, Any]]], structure: dict[str, list[dict[str, Any]]]) -> None:
    table = re.search(r"\bCREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+([A-Za-z_][A-Za-z0-9_]*)", line, re.I)
    if table:
        item = candidate("DB schema 候选", table.group(1), rel, line_no, line)
        candidates["db_tables"].append(item)
        structure["db_tables"].append(structure_item("数据表候选", table.group(1), rel, line_no, line))


def detect_device_commands(line: str, line_no: int, rel: str, candidates: dict[str, list[dict[str, Any]]]) -> None:
    for command in re.finditer(r"\b(?:START|STOP|RESET)_[A-Z0-9_]+\b|\b[A-Z][A-Z0-9_]*COMMAND[A-Z0-9_]*\b", line):
        candidates["device_commands"].append(candidate("设备命令候选", command.group(0), rel, line_no, line))


def detect_tests(line: str, line_no: int, rel: str, candidates: dict[str, list[dict[str, Any]]], structure: dict[str, list[dict[str, Any]]]) -> None:
    match = re.search(r"\b(?:test|it|describe)\s*\(\s*[\"']([^\"']+)[\"']", line)
    if match:
        item = candidate("测试候选", match.group(1), rel, line_no, line)
        candidates["tests"].append(item)
        structure["tests"].append(structure_item("测试候选", match.group(1), rel, line_no, line))


def detect_symbol_structure(
    line: str,
    line_no: int,
    rel: str,
    current_class: str,
    candidates: dict[str, list[dict[str, Any]]],
    structure: dict[str, list[dict[str, Any]]],
) -> str:
    class_match = re.search(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)\b", line)
    if class_match:
        current_class = class_match.group(1)
        structure["classes"].append(structure_item("类候选", current_class, rel, line_no, line))
        if current_class.endswith("Service"):
            candidates["service_methods"].append(candidate("服务方法候选", current_class, rel, line_no, line))

    function_patterns = [
        r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(",
        r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:async\s*)?\(",
        r"^\s*def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(",
        r"^\s*func\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(",
    ]
    for pattern in function_patterns:
        match = re.search(pattern, line)
        if match:
            structure["functions"].append(structure_item("函数候选", match.group(1), rel, line_no, line))
            return current_class

    method_match = re.search(
        r"^\s*(?:(?:public|private|protected|static|async|readonly|override)\s+)*([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?::\s*[^={]+)?\{?",
        line,
    )
    if current_class and method_match and method_match.group(1) not in SKIP_FUNCTION_NAMES:
        method_name = f"{current_class}.{method_match.group(1)}"
        structure["methods"].append(structure_item("方法候选", method_name, rel, line_no, line, {"class": current_class}))
        if current_class.endswith("Service"):
            candidates["service_methods"].append(candidate("服务方法候选", method_name, rel, line_no, line))
    return current_class


def dedupe(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, int, str]] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        key = (str(item.get("类型", "")), str(item.get("名称", "")), int(item.get("行号", 0)), str(item.get("文件", "")))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def extract_structure_from_text(text: str, rel: str) -> dict[str, Any]:
    candidates = empty_candidates()
    structure = empty_structure()
    current_class = ""

    if is_test_path(rel):
        name = Path(rel).stem
        candidates["tests"].append(candidate("测试候选", name, rel, 1, rel))
        structure["tests"].append(structure_item("测试候选", name, rel, 1, rel))

    for line_no, line in enumerate(text.splitlines(), start=1):
        detect_import(line, line_no, rel, structure)
        detect_api(line, line_no, rel, candidates)
        detect_db(line, line_no, rel, candidates, structure)
        detect_device_commands(line, line_no, rel, candidates)
        detect_tests(line, line_no, rel, candidates, structure)
        current_class = detect_symbol_structure(line, line_no, rel, current_class, candidates, structure)

    return {
        "structure": {key: dedupe(value) for key, value in structure.items()},
        "candidates": {key: dedupe(value) for key, value in candidates.items()},
    }


def relative_label(path: Path, project_root: Path | None) -> str:
    if project_root and is_relative_to(path, project_root):
        return normalize_path(path.relative_to(project_root))
    return normalize_path(path)


def extract_file_structure(path: Path, project_root: Path | None, no_touch_paths: list[Path], max_bytes: int = 200_000) -> dict[str, Any]:
    resolved = path.resolve()
    rel = relative_label(resolved, project_root)
    if project_root and not is_relative_to(resolved, project_root):
        return {
            "file": rel,
            "status": "blocked",
            "blocked_reasons": ["文件不在 project_root 内，拒绝读取。"],
            "structure": empty_structure(),
            "candidates": empty_candidates(),
        }
    if is_no_touch(resolved, no_touch_paths):
        return {
            "file": rel,
            "status": "blocked",
            "blocked_reasons": ["文件位于 no_touch_paths 内，未读取内容。"],
            "structure": empty_structure(),
            "candidates": empty_candidates(),
        }
    if not resolved.is_file():
        return {
            "file": rel,
            "status": "failed",
            "blocked_reasons": [f"文件不存在或不是普通文件: {rel}"],
            "structure": empty_structure(),
            "candidates": empty_candidates(),
        }
    if resolved.suffix.lower() not in TEXT_EXTENSIONS:
        return {
            "file": rel,
            "status": "skipped_non_text",
            "blocked_reasons": ["非受支持文本扩展名，未读取内容。"],
            "structure": empty_structure(),
            "candidates": empty_candidates(),
        }
    text, truncated = read_text_limited(resolved, max_bytes=max_bytes)
    extracted = extract_structure_from_text(text, rel)
    return {
        "file": rel,
        "status": "read",
        "line_count": len(text.splitlines()),
        "truncated": truncated,
        "blocked_reasons": [],
        **extracted,
    }


def aggregate_status(results: list[dict[str, Any]]) -> str:
    if not results:
        return "blocked"
    if any(item.get("status") == "read" for item in results):
        return "pass"
    if any(item.get("status") == "blocked" for item in results):
        return "blocked"
    return "failed"


def print_markdown(result: dict[str, Any]) -> None:
    print("# 结构提取结果\n")
    print(f"- status: {result.get('status', '')}")
    print(f"- files_requested: {result.get('files_requested', 0)}")
    print(f"- files_read: {result.get('files_read', 0)}")
    print("\n## 文件")
    for item in result.get("files", []):
        print(f"- {item.get('file')}: {item.get('status')}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract unverified structure candidates from explicit files")
    parser.add_argument("--file", action="append", default=[], help="Explicit file to read; may be repeated")
    parser.add_argument("--project-root")
    parser.add_argument("--no-touch-path", action="append", default=[])
    parser.add_argument("--max-bytes", type=int, default=200_000)
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    return parser.parse_args(argv)


def build_result(args: argparse.Namespace) -> dict[str, Any]:
    project_root = resolve_root(args.project_root)
    no_touch_paths = [resolve_policy_path(value, project_root) for value in args.no_touch_path]
    if not args.file:
        return {
            "status": "blocked",
            "files_requested": 0,
            "files_read": 0,
            "files": [],
            "blocked_reasons": ["未提供 --file；结构提取器不会默认扫描项目。"],
        }
    files = [
        extract_file_structure(resolve_input_file(value, project_root), project_root, no_touch_paths, max_bytes=args.max_bytes)
        for value in args.file
    ]
    return {
        "status": aggregate_status(files),
        "files_requested": len(args.file),
        "files_read": sum(1 for item in files if item.get("status") == "read"),
        "files": files,
        "blocked_reasons": [reason for item in files for reason in item.get("blocked_reasons", [])],
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        result = build_result(args)
    except (OSError, ExtractStructureError) as exc:
        result = {"status": "failed", "blocked_reasons": [f"{type(exc).__name__}: {exc}"], "files": []}
    if args.format == "json":
        print(dump_json(result))
    else:
        print_markdown(result)
    return 0 if result.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
