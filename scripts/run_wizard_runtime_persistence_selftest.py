#!/usr/bin/env python3
"""Validate wizard activation persists project runtime status locally."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def run_tool(args: list[str]) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "tool.py"), *args],
        cwd=ROOT,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return json.loads(completed.stdout)


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def assert_contains(text: str, needle: str, message: str) -> None:
    if needle not in text:
        raise AssertionError(f"{message}: missing {needle!r}")


def test_wizard_activation_writes_project_runtime_status() -> None:
    with tempfile.TemporaryDirectory(prefix="wizard-runtime-persist-") as tmp:
        base = Path(tmp)
        implementation_root = base / "workspace" / "product"
        task_context_parent = base / "task-context-parent"
        implementation_root.mkdir(parents=True)

        result = run_tool(
            [
                "--root",
                str(task_context_parent),
                "init-project-runtime-roots",
                "--implementation-root",
                str(implementation_root),
                "--project-slug",
                "product",
                "--task-id",
                "task-123456",
                "--run-id",
                "run-selftest",
                "--format",
                "json",
            ]
        )

        assert_true(result["status"] == "ready", "wizard runtime init should be ready")

        context_root = implementation_root / "codex_context"
        artifact_root = implementation_root / "codex_artifact"
        assert_true(context_root.is_dir(), "wizard must create codex_context")
        assert_true(artifact_root.is_dir(), "wizard must create codex_artifact")

        task_ledger = context_root / "product" / "tasks" / "task-123456" / "runtime-output-ledger.md"
        run_sync = context_root / "product" / "tasks" / "task-123456" / "runs" / "run-selftest" / "runtime-output-sync.md"
        manifest_path = artifact_root / "product" / "task-123456" / "run-selftest" / "artifact-manifest.json"

        assert_contains(task_ledger.read_text(encoding="utf-8"), "wizard_activation_status: initialized", "task ledger")
        assert_contains(run_sync.read_text(encoding="utf-8"), "wizard_activation_status: initialized", "run sync")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert_true(
            manifest.get("runtime_status", {}).get("wizard_activation_status") == "initialized",
            "artifact manifest must record wizard activation status",
        )


def test_publish_contract_excludes_runtime_roots_by_default() -> None:
    text = "\n".join(
        [
            (ROOT / "wuyong-task-wizard" / "SKILL.md").read_text(encoding="utf-8"),
            (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "MODULE.md").read_text(encoding="utf-8"),
            (ROOT / "prompt-packs" / "task-wizard.md").read_text(encoding="utf-8"),
        ]
    )
    assert_contains(text, "project-local-only-no-context-artifact-fallback", "project-local runtime root policy")
    assert_contains(text, "提交代码默认排除 `codex_context/` 和 `codex_artifact/`", "publish default exclusion")
    assert_contains(text, "只有明确授权提交 context/artifact", "publish explicit runtime root inclusion")


def main() -> int:
    try:
        test_wizard_activation_writes_project_runtime_status()
        test_publish_contract_excludes_runtime_roots_by_default()
    except AssertionError as exc:
        print("FAIL wizard-runtime-persistence-selftest")
        print(f"- {exc}")
        return 1
    print("PASS wizard-runtime-persistence-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
