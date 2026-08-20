#!/usr/bin/env python3
"""Boundary tests for the external Archify CLI integration."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import unittest


MODULE_ROOT = Path(__file__).resolve().parents[1]
CODE_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".sh", ".cmd", ".bat"}
FORBIDDEN_ENGINE_DIRS = {
    "archify",
    "layout",
    "renderers",
    "routing",
    "schemas",
    "validator",
    "validators",
    "vendor",
    "viewer",
}
HARDCODED_DEVELOPMENT_ROOT = re.compile(
    r"(?i)d:[\\/]+workspace[\\/]+archify(?:[\\/]|$)"
)
ARCHIFY_INTERNAL_PATH = re.compile(
    r"(?i)(?:^|[\\/])archify[\\/]+(?:archify[\\/]+)?"
    r"(?:layout|renderers?|routing|schemas?|validators?|viewer)(?:[\\/]|$)"
)
WSL_TOKEN = re.compile(
    r"(?i)(?:^|[\\/\s'\"])(?:wsl(?:\.exe)?|wslhost\.exe|wslservice\.exe|vmmemwsl)"
    r"(?:$|[\\/\s'\"]|\.)|(?:^|[\s'\"])/mnt/"
)


def production_sources() -> list[Path]:
    """Return executable module sources, deliberately excluding tests and audit prose."""

    paths: list[Path] = []
    for path in MODULE_ROOT.rglob("*"):
        if not path.is_file() or path.suffix.casefold() not in CODE_SUFFIXES:
            continue
        relative = path.relative_to(MODULE_ROOT)
        lowered = {part.casefold() for part in relative.parts}
        if "selftests" in lowered or "__pycache__" in lowered:
            continue
        paths.append(path)
    return sorted(paths)


def literal_path_parts(node: ast.AST) -> list[str]:
    """Recover literal fragments from ``root / 'archify' / 'schemas'`` expressions."""

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return literal_path_parts(node.left) + literal_path_parts(node.right)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.Tuple, ast.List)):
        parts: list[str] = []
        for item in node.elts:
            parts.extend(literal_path_parts(item))
        return parts
    return []


class ArchifyBoundaryTests(unittest.TestCase):
    def test_no_vendored_engine_directories(self) -> None:
        offenders: list[str] = []
        for path in MODULE_ROOT.rglob("*"):
            if not path.is_dir():
                continue
            relative = path.relative_to(MODULE_ROOT)
            if "selftests" in {part.casefold() for part in relative.parts}:
                continue
            if path.name.casefold() in FORBIDDEN_ENGINE_DIRS:
                offenders.append(relative.as_posix())
        self.assertEqual(
            offenders,
            [],
            "Archify must remain external; do not vendor/copy its engine directories",
        )

    def test_python_sources_do_not_import_or_read_archify_internals(self) -> None:
        imports: list[str] = []
        internal_paths: list[str] = []
        for path in production_sources():
            if path.suffix.casefold() != ".py":
                continue
            relative = path.relative_to(MODULE_ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "archify" or alias.name.startswith("archify."):
                            imports.append(f"{relative}:{node.lineno}:{alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if module == "archify" or module.startswith("archify."):
                        imports.append(f"{relative}:{node.lineno}:{module}")
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if ARCHIFY_INTERNAL_PATH.search(node.value):
                        internal_paths.append(f"{relative}:{getattr(node, 'lineno', 0)}:{node.value}")
                fragments = literal_path_parts(node)
                if len(fragments) >= 2:
                    candidate = "/".join(fragments)
                    if ARCHIFY_INTERNAL_PATH.search("/" + candidate):
                        internal_paths.append(f"{relative}:{getattr(node, 'lineno', 0)}:{candidate}")
        self.assertEqual(imports, [], "mouse-skill must not import the Archify package or internals")
        self.assertEqual(
            sorted(set(internal_paths)),
            [],
            "the adapter may invoke the public CLI but must not read engine implementation paths",
        )

    def test_production_sources_have_no_development_root_or_wsl_invocation(self) -> None:
        hardcoded: list[str] = []
        wsl: list[str] = []
        for path in production_sources():
            relative = path.relative_to(MODULE_ROOT).as_posix()
            text = path.read_text(encoding="utf-8")
            if HARDCODED_DEVELOPMENT_ROOT.search(text):
                hardcoded.append(relative)
            if WSL_TOKEN.search(text):
                wsl.append(relative)
        self.assertEqual(
            hardcoded,
            [],
            "D:\\workspace\\archify is development evidence, never a production contract",
        )
        self.assertEqual(wsl, [], "Archify integration must remain native and must not invoke WSL")

    def test_subprocesses_never_enable_a_shell(self) -> None:
        offenders: list[str] = []
        for path in production_sources():
            relative = path.relative_to(MODULE_ROOT).as_posix()
            text = path.read_text(encoding="utf-8")
            if path.suffix.casefold() != ".py":
                if re.search(r"(?i)\bshell\s*=\s*true\b", text):
                    offenders.append(relative)
                continue
            tree = ast.parse(text, filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                for keyword in node.keywords:
                    if keyword.arg == "shell" and isinstance(keyword.value, ast.Constant) and keyword.value.value is True:
                        offenders.append(f"{relative}:{node.lineno}")
        self.assertEqual(offenders, [], "CLI argv must be executed without a command shell")


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ArchifyBoundaryTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.wasSuccessful():
        print("PASS test_archify_boundary")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
