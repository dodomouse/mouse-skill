#!/usr/bin/env python3
"""Contract tests for conservative gate metric scan boundaries."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "scripts" / "conservative_gate_metrics.py"
SPEC = importlib.util.spec_from_file_location("conservative_gate_metrics", SOURCE)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load metric source: {SOURCE}")
metrics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(metrics)


class ActivePathContractTest(unittest.TestCase):
    def test_generated_project_roots_are_excluded(self) -> None:
        fixtures = (
            ".business-map/graph/claim-source-map.jsonl",
            ".code-map/graph/evidence.jsonl",
            "business-knowledge/site/index.html",
            "codex_context/task/manifest.json",
            "codex_artifact/task/raw.log",
        )
        for path in fixtures:
            with self.subTest(path=path):
                self.assertFalse(metrics._active_path(path))
                self.assertFalse(metrics._active_path(path.replace("/", "\\")))

    def test_ordinary_runtime_source_remains_active(self) -> None:
        runtime_source = (
            "wuyong-task-wizard/internal-runtime/execution-adapter/"
            "scripts/aiskill/runtime_bridge.py.source"
        )
        self.assertTrue(metrics._active_path(runtime_source))
        self.assertEqual(
            metrics._logical_sources(
                {
                    runtime_source,
                    runtime_source.removesuffix(".source"),
                    ".code-map/graph/evidence.jsonl",
                }
            ),
            {runtime_source.removesuffix(".source"): runtime_source},
        )


if __name__ == "__main__":
    unittest.main()
