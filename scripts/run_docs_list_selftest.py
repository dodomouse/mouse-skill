#!/usr/bin/env python3
"""Selftest for scripts/docs_list.py."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import docs_list


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def run_selftest() -> list[str]:
    problems: list[str] = []
    root = Path(tempfile.mkdtemp(prefix="docs-list-selftest-"))
    try:
        write(
            root / "docs" / "wizard.md",
            "---\nsummary: \"Wizard initialization notes\"\nread_when:\n"
            "  - \"修改 wizard 初始化逻辑\"\n---\n\n# Wizard\n",
        )
        write(root / "docs" / "legacy.md", "# Legacy\n")
        write(
            root / "wuyong-example" / "references" / "skill.md",
            "---\nsummary: Skill reference\nread_when: [\"修改 skill 安装逻辑\"]\n---\n\n# Skill\n",
        )
        write(
            root / "wuyong-task-wizard" / "internal-modules" / "wuyong-policy-enforcer" / "MODULE.md",
            "---\nsummary: Policy enforcer module\nread_when:\n"
            "  - \"检查写入策略\"\n---\n\n# Policy\n",
        )
        write(
            root / "wuyong-task-wizard" / "internal-modules" / "wuyong-policy-enforcer" / "references" / "policy-routing.md",
            "---\nsummary: Policy routing reference\nread_when: [\"policy route\"]\n---\n\n# Policy routing\n",
        )
        write(
            root / "wuyong-task-wizard" / "internal-modules" / "wuyong-policy-enforcer" / "templates" / "report.md",
            "---\nsummary: Policy report template\nread_when: [\"policy report\"]\n---\n\n# Template\n",
        )
        write(
            root / "wuyong-task-wizard" / "internal-modules" / "registry.json",
            """{
  "internal_module_count": 1,
  "modules": [
    {
      "module_id": "wuyong-policy-enforcer",
      "entry": "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/MODULE.md",
      "references": [
        "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/references/policy-routing.md",
        "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/references/missing.md"
      ],
      "templates": [
        "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/templates/report.md"
      ],
      "routes": ["control-plane"],
      "when_to_load": ["当任务需要策略边界检查时使用。"]
    }
  ]
}
""",
        )
        result = docs_list.run(root)
        assert_true(result["docs_count"] == 6, f"expected six docs, got {result['docs_count']}", problems)
        assert_true(result["status"] == "WARN", "legacy doc without front matter should warn", problems)
        match = docs_list.run(root, query="wizard 初始化")
        assert_true(match["docs_count"] == 1, f"expected one match, got {match}", problems)
        assert_true(match["docs"][0]["path"] == "docs/wizard.md", "match should return wizard doc", problems)
        module_match = docs_list.run(root, query="policy")
        module_paths = {item["path"] for item in module_match["docs"]}
        assert_true(
            "wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/MODULE.md" in module_paths,
            f"policy match should include internal module entry, got {module_paths}",
            problems,
        )
        assert_true(
            any("missing internal module doc path" in warning["message"] for warning in result["warnings"]),
            f"missing internal module doc path should produce warning, got {result['warnings']}",
            problems,
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return problems


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL docs-list selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS docs-list selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
