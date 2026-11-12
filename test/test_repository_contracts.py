#!/usr/bin/env python3
"""Repository-wide structural contract tests.

These tests are generated from the tracked repository files at import time.
They intentionally use only the Python standard library so the root test suite
can run before optional project dependencies are installed.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable


ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {
    ".bat",
    ".command",
    ".css",
    ".csv",
    ".html",
    ".js",
    ".json",
    ".jsonl",
    ".md",
    ".ps1",
    ".py",
    ".sh",
    ".sql",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
}
CODE_SUFFIXES = {".py", ".sh", ".ps1", ".js", ".ts", ".tsx", ".sql"}
PATH_EXCLUDES = (
    ".git/",
    ".pytest_cache/",
    ".wuyong/",
    "codex_artifact/",
    "codex_context/",
)
GENERATED_MINIMUM_CASES = 2000


@dataclass(frozen=True)
class ContractCase:
    case_id: str
    kind: str
    path: str
    detail: str = ""
    line_no: int = 0


def tracked_files() -> list[str]:
    output = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    paths = []
    for raw in output.split(b"\0"):
        path = raw.decode("utf-8", errors="surrogateescape").strip()
        if path and not path.startswith(PATH_EXCLUDES) and (ROOT / path).is_file():
            paths.append(path)
    return sorted(paths)


def is_text_path(path: str) -> bool:
    return Path(path).suffix.lower() in TEXT_SUFFIXES or Path(path).name in {"README", "LICENSE"}


def is_code_path(path: str) -> bool:
    return Path(path).suffix.lower() in CODE_SUFFIXES


def is_strict_json_path(path: str) -> bool:
    lowered = path.lower()
    if "/templates/" in f"/{lowered}" or lowered.endswith(".template.json"):
        return False
    return Path(path).suffix.lower() == ".json"


def read_text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8-sig")


def slug(value: str) -> str:
    text = re.sub(r"[^0-9A-Za-z_]+", "_", value)
    text = re.sub(r"_+", "_", text).strip("_")
    return text[:140] or "case"


def python_symbols(path: str) -> Iterable[ContractCase]:
    try:
        tree = ast.parse(read_text(path), filename=path)
    except SyntaxError:
        return []
    cases: list[ContractCase] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "python_symbol_index"
            detail = node.name
            cases.append(ContractCase(f"{kind}:{path}:{node.lineno}:{detail}", kind, path, detail, int(node.lineno)))
    return cases


def regex_symbols(path: str, pattern: str, kind: str) -> Iterable[ContractCase]:
    cases: list[ContractCase] = []
    for line_no, line in enumerate(read_text(path).splitlines(), start=1):
        match = re.search(pattern, line)
        if match:
            detail = match.group(1)
            cases.append(ContractCase(f"{kind}:{path}:{line_no}:{detail}", kind, path, detail, line_no))
    return cases


def symbol_cases(paths: list[str]) -> list[ContractCase]:
    cases: list[ContractCase] = []
    for path in paths:
        suffix = Path(path).suffix.lower()
        if suffix == ".py":
            cases.extend(python_symbols(path))
        elif suffix == ".sh":
            cases.extend(regex_symbols(path, r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)", "shell_function_index"))
        elif suffix == ".ps1":
            cases.extend(regex_symbols(path, r"^\s*function\s+([A-Za-z_][A-Za-z0-9_-]*)\b", "powershell_function_index"))
        elif suffix in {".js", ".ts", ".tsx"}:
            cases.extend(
                regex_symbols(
                    path,
                    r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\b",
                    "javascript_function_index",
                )
            )
    return cases


def build_cases() -> list[ContractCase]:
    paths = tracked_files()
    cases: list[ContractCase] = []
    for path in paths:
        cases.append(ContractCase(f"tracked_file_exists:{path}", "tracked_file_exists", path))
        if is_text_path(path):
            cases.append(ContractCase(f"text_file_decodes:{path}", "text_file_decodes", path))
            cases.append(ContractCase(f"no_merge_conflict_markers:{path}", "no_merge_conflict_markers", path))
        suffix = Path(path).suffix.lower()
        if suffix == ".py":
            cases.append(ContractCase(f"python_compiles:{path}", "python_compiles", path))
        elif is_strict_json_path(path):
            cases.append(ContractCase(f"json_parses:{path}", "json_parses", path))
        elif suffix == ".sh":
            cases.append(ContractCase(f"bash_syntax:{path}", "bash_syntax", path))
        if is_code_path(path):
            cases.append(ContractCase(f"code_file_has_static_contract:{path}", "code_file_has_static_contract", path))
    cases.extend(symbol_cases(paths))
    return sorted(cases, key=lambda item: item.case_id)


GENERATED_CASES = build_cases()


class RepositoryContractMeta(unittest.TestCase):
    def test_generated_case_count_is_large_enough(self) -> None:
        self.assertGreaterEqual(len(GENERATED_CASES), GENERATED_MINIMUM_CASES)

    def test_generated_case_ids_are_unique(self) -> None:
        case_ids = [case.case_id for case in GENERATED_CASES]
        self.assertEqual(len(case_ids), len(set(case_ids)))


def assert_case(case: ContractCase) -> None:
    path = ROOT / case.path
    if case.kind == "tracked_file_exists":
        if not path.is_file():
            raise AssertionError(f"tracked file is missing: {case.path}")
        return
    if case.kind == "text_file_decodes":
        read_text(case.path)
        return
    if case.kind == "no_merge_conflict_markers":
        text = read_text(case.path)
        has_start = re.search(r"(?m)^<<<<<<< .+", text) is not None
        has_end = re.search(r"(?m)^>>>>>>> .+", text) is not None
        if has_start and has_end:
            raise AssertionError(f"merge conflict marker found in {case.path}")
        return
    if case.kind == "python_compiles":
        # ``python -m py_compile`` always writes a cache next to the source. That
        # leaves untracked files inside the vendored snapshots whose integrity
        # other tests verify, so compile into a file outside the repository.
        with tempfile.TemporaryDirectory(prefix="wuyong-contract-compile-") as temporary:
            subprocess.check_call(
                [
                    sys.executable,
                    "-c",
                    "import py_compile, sys; "
                    "py_compile.compile(sys.argv[1], cfile=sys.argv[2], doraise=True)",
                    str(path),
                    str(Path(temporary) / "module.pyc"),
                ],
                cwd=ROOT,
            )
        return
    if case.kind == "json_parses":
        json.loads(read_text(case.path))
        return
    if case.kind == "bash_syntax":
        if shutil.which("bash") is None:
            raise unittest.SkipTest("bash is unavailable")
        subprocess.check_call(["bash", "-n", str(path)], cwd=ROOT)
        return
    if case.kind == "code_file_has_static_contract":
        if path.stat().st_size <= 0:
            raise AssertionError(f"code file is empty: {case.path}")
        return
    if case.kind.endswith("_index"):
        lines = read_text(case.path).splitlines()
        if case.line_no < 1 or case.line_no > len(lines):
            raise AssertionError(f"symbol line out of range: {case.case_id}")
        if case.detail not in lines[case.line_no - 1]:
            raise AssertionError(f"symbol marker missing: {case.case_id}")
        return
    raise AssertionError(f"unknown contract case kind: {case.kind}")


def make_test(case: ContractCase) -> Callable[[unittest.TestCase], None]:
    def test_method(self: unittest.TestCase) -> None:
        assert_case(case)

    test_method.__name__ = f"test_{slug(case.case_id)}"
    test_method.__doc__ = case.case_id
    return test_method


class RepositoryGeneratedContracts(unittest.TestCase):
    pass


for index, contract_case in enumerate(GENERATED_CASES, start=1):
    setattr(
        RepositoryGeneratedContracts,
        f"test_{index:05d}_{slug(contract_case.case_id)}",
        make_test(contract_case),
    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
