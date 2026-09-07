#!/usr/bin/env python3
"""Validate the repository's two official healthcheck entry contracts."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping


POSIX_ENTRY = "scripts/run_all_checks.py.source"
PROTECTED_MIRROR = "scripts/run_all_checks.py"
WINDOWS_ENTRY = "scripts/run_all_checks_protected.py"

REQUIRED_DOCUMENTS = (
    "README.md",
    "AGENTS.md",
    "CLAUDE.md",
    "scripts/README.md",
    "tools.md",
    "wuyong-task-wizard/README.md",
    ".github/workflows/ci.yml",
    "test/test_behavior_suites.py.source",
    "test/test-manifest.json.source",
    "scripts/audit_skill_cluster.py.source",
    "docs/project-map/CODE_LOGIC_MAP.md",
    "docs/project-map/CODE_STRUCTURE_MAP.md",
)

_COMMAND_LINE = re.compile(
    r"(?m)^\s*(?:run:\s*)?(?:python3|python|py\s+-3)\s+"
    r"(?P<path>scripts/run_all_checks(?:\.py\.source|_protected\.py|\.py))(?=\s|$)"
)


def _markdown_section(text: str, heading: str) -> str:
    marker = f"## {heading}"
    start = text.find(marker)
    if start < 0:
        return ""
    end = text.find("\n## ", start + len(marker))
    return text[start:] if end < 0 else text[start:end]


def _yaml_step(text: str, name: str) -> str:
    marker = f"      - name: {name}"
    start = text.find(marker)
    if start < 0:
        return ""
    end = text.find("\n      - name: ", start + len(marker))
    return text[start:] if end < 0 else text[start:end]


def _command_paths(text: str) -> tuple[str, ...]:
    return tuple(match.group("path") for match in _COMMAND_LINE.finditer(text))


def _walk_json(value: Any) -> Iterable[Mapping[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_json(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_json(child)


def _require_path(
    problems: list[str],
    *,
    label: str,
    text: str,
    required: str,
) -> None:
    paths = _command_paths(text)
    if required not in paths:
        problems.append(f"{label} does not declare {required}")
    if PROTECTED_MIRROR in paths:
        problems.append(f"{label} still exposes the protected mirror as an official command")


def validate_contract_texts(documents: Mapping[str, str]) -> list[str]:
    """Validate selected canonical declarations without scanning unrelated history."""

    problems: list[str] = []
    missing = sorted(set(REQUIRED_DOCUMENTS) - set(documents))
    if missing:
        return [f"canonical entry documents are missing: {missing}"]

    readme_verification = _markdown_section(documents["README.md"], "验证")
    _require_path(
        problems,
        label="README verification section",
        text=readme_verification,
        required=POSIX_ENTRY,
    )
    if WINDOWS_ENTRY not in _command_paths(readme_verification):
        problems.append("README verification section does not declare the Windows SafeNet entry")

    agents_verification = _markdown_section(documents["AGENTS.md"], "Git、验证与输出")
    _require_path(
        problems,
        label="AGENTS verification section",
        text=agents_verification,
        required=POSIX_ENTRY,
    )
    if WINDOWS_ENTRY not in agents_verification:
        problems.append("AGENTS verification section does not declare the Windows SafeNet entry")

    claude_verification = _markdown_section(documents["CLAUDE.md"], "验证")
    _require_path(
        problems,
        label="CLAUDE verification section",
        text=claude_verification,
        required=POSIX_ENTRY,
    )
    if WINDOWS_ENTRY not in _command_paths(claude_verification):
        problems.append("CLAUDE verification section does not declare the Windows SafeNet entry")

    scripts_ownership = _markdown_section(documents["scripts/README.md"], "主验证入口")
    ownership_requirements = {
        "scripts README does not identify the authored POSIX entry": (
            "run_all_checks.py.source",
            "POSIX/Linux/macOS 正式入口",
        ),
        "scripts README does not identify the protected mirror as internal": (
            "run_all_checks.py",
            "内部 SafeNet 受保护执行镜像",
        ),
        "scripts README does not identify the Windows SafeNet entry": (
            "run_all_checks_protected.py",
            "Windows SafeNet 正式入口",
        ),
    }
    for message, fragments in ownership_requirements.items():
        if not all(fragment in scripts_ownership for fragment in fragments):
            problems.append(message)

    for label, relative in (
        ("tools documentation", "tools.md"),
        ("Wizard documentation", "wuyong-task-wizard/README.md"),
    ):
        text = documents[relative]
        if POSIX_ENTRY not in text:
            problems.append(f"{label} does not declare the POSIX entry")
        if WINDOWS_ENTRY not in text:
            problems.append(f"{label} does not declare the Windows SafeNet entry")
        if PROTECTED_MIRROR in _command_paths(text):
            problems.append(f"{label} exposes the protected mirror as an official command")

    ci = documents[".github/workflows/ci.yml"]
    posix_step = _yaml_step(ci, "Run authored full-install checks (POSIX)")
    windows_step = _yaml_step(ci, "Run effective protected full-install checks (Windows)")
    _require_path(problems, label="POSIX CI step", text=posix_step, required=POSIX_ENTRY)
    if "if: runner.os != 'Windows'" not in posix_step:
        problems.append("POSIX CI step is not restricted to non-Windows runners")
    _require_path(problems, label="Windows CI step", text=windows_step, required=WINDOWS_ENTRY)
    if "if: runner.os == 'Windows'" not in windows_step:
        problems.append("Windows CI step is not restricted to Windows runners")

    try:
        manifest = json.loads(documents["test/test-manifest.json.source"])
    except (TypeError, json.JSONDecodeError) as exc:
        problems.append(f"test manifest source is invalid JSON: {exc}")
    else:
        mappings = [
            item
            for item in _walk_json(manifest)
            if item.get("source_file") in {POSIX_ENTRY, PROTECTED_MIRROR}
        ]
        if not mappings:
            problems.append("test manifest source has no healthcheck ownership mappings")
        for item in mappings:
            command = item.get("verification_command")
            if not isinstance(command, str):
                problems.append("test manifest healthcheck mapping has no verification command")
                continue
            if "run_protected_healthcheck_plan_selftest.py" not in command:
                problems.append("test manifest healthcheck mapping omits protected plan parity")
            if "run_healthcheck_canonical_entry_selftest.py" not in command:
                problems.append("test manifest healthcheck mapping omits canonical entry validation")
            test_files = item.get("test_files")
            required_test_files = {
                "scripts/run_healthcheck_checkspec_selftest.py",
                "scripts/run_protected_healthcheck_plan_selftest.py",
                "scripts/run_healthcheck_canonical_entry_selftest.py",
            }
            if not isinstance(test_files, list) or not required_test_files.issubset(test_files):
                problems.append("test manifest healthcheck mapping has incomplete test_files")
            if "git diff --no-index --quiet scripts/run_all_checks.py scripts/run_all_checks.py.source" in command:
                problems.append("test manifest still requires stale mirror/source byte equality")

    behavior_suite = documents["test/test_behavior_suites.py.source"]
    if "ROOT_HEALTHCHECK_ENTRY" not in behavior_suite:
        problems.append("behavior suite does not select an official root healthcheck entry")
    if POSIX_ENTRY not in behavior_suite or WINDOWS_ENTRY not in behavior_suite:
        problems.append("behavior suite does not cover both official healthcheck entries")
    if 'argv=(sys.executable, "scripts/run_all_checks.py",' in behavior_suite:
        problems.append("behavior suite still executes the protected mirror as root healthcheck")

    cluster_audit = documents["scripts/audit_skill_cluster.py.source"]
    if "effective_runner_session" not in cluster_audit:
        problems.append("cluster audit include-all path does not use the effective healthcheck runner")
    if "from run_all_checks import run_checks" in cluster_audit:
        problems.append("cluster audit include-all path still bypasses the effective healthcheck plan")

    logic = _markdown_section(documents["docs/project-map/CODE_LOGIC_MAP.md"], "Verification Gate")
    structure = _markdown_section(
        documents["docs/project-map/CODE_STRUCTURE_MAP.md"],
        "Unregistered Deterministic Packages",
    )
    for label, text in (("logic map", logic), ("structure map", structure)):
        if POSIX_ENTRY not in text or WINDOWS_ENTRY not in text or PROTECTED_MIRROR not in text:
            problems.append(f"{label} does not declare all three healthcheck ownership layers")

    return problems


def load_contract_documents(root: Path) -> dict[str, str]:
    return {
        relative: (root / relative).read_text(encoding="utf-8")
        for relative in REQUIRED_DOCUMENTS
    }


def validate_repository_contract(root: Path) -> list[str]:
    return validate_contract_texts(load_contract_documents(root))
