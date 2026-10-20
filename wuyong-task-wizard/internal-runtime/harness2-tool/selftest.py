#!/usr/bin/env python3
"""Offline CLI integration, isolation, installation and Wizard activation regressions."""
from __future__ import annotations

from contextlib import redirect_stdout, redirect_stderr
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import harness2_tool as tool

ROOT = Path(__file__).resolve().parents[3]


def load_routes():
    loader = importlib.machinery.SourceFileLoader("harness2_test_routes", str(ROOT / "scripts/wuyong_route_engine.py.source"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    loader.exec_module(module)
    return module


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source, self.manifest = tool.source_paths()

    def test_workspace_uses_upstream_wheel_layout_and_preserves_user_env(self):
        workspace = self.root / "experiment"
        workspace.mkdir()
        (workspace / ".env").write_text("UNRELATED_USER_SETTING=preserve\n")
        tool.prepare_workspace(self.source, self.manifest, workspace)
        self.assertFalse((workspace / ".harness2-code/pyproject.toml").exists())
        probe = subprocess.run(
            [sys.executable, "-B", "-c",
             "import sys;sys.path.insert(0,sys.argv[1]);from harness2 import config;"
             "print(config.ROOT);print(config.DEPENDENCIES);print(config.THIRD_PARTY)",
             str(workspace / ".harness2-code")], cwd=workspace, capture_output=True, text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(probe.stdout.splitlines(), [str(workspace), str(workspace / "dependencies"), str(workspace / "third_party")])
        self.assertEqual((workspace / ".env").read_text(), "UNRELATED_USER_SETTING=preserve\n")
        tool.prepare_workspace(self.source, self.manifest, workspace)
        (workspace / ".harness2-code/harness2/config.py").write_text("changed")
        with self.assertRaisesRegex(tool.ToolError, "modified"):
            tool.prepare_workspace(self.source, self.manifest, workspace)

    def test_existing_workspace_source_is_never_overwritten(self):
        workspace = self.root / "experiment"
        (workspace / "third_party").mkdir(parents=True)
        (workspace / "third_party/owned.txt").write_text("user")
        with self.assertRaisesRegex(tool.ToolError, "unowned"):
            tool.prepare_workspace(self.source, self.manifest, workspace)
        self.assertEqual((workspace / "third_party/owned.txt").read_text(), "user")
        with self.assertRaisesRegex(tool.ToolError, "separate"):
            tool.prepare_workspace(self.source, self.manifest, self.source / "runs")

    def test_portable_install_from_unrelated_cwd_and_no_overwrite(self):
        installed = self.root / "tool"
        tool.install(self.source, self.manifest, installed)
        result = subprocess.run([sys.executable, "-B", str(installed / "harness2_tool.py"), "status"],
                                cwd=self.root, capture_output=True, text=True,
                                env={k: v for k, v in os.environ.items() if k != "HARNESS2_TOOL_ROOT"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "verified")
        with self.assertRaisesRegex(tool.ToolError, "already exists"):
            tool.install(self.source, self.manifest, installed)
        self.assertTrue((installed / "harness2/LICENSE").is_file())

    def test_explicit_missing_source_never_falls_back(self):
        with self.assertRaisesRegex(tool.ToolError, "tool-not-installed"):
            tool.source_paths(str(self.root / "missing"))

    def test_copied_skill_without_snapshot_reports_missing(self):
        copied = self.root / "skills/wuyong-task-wizard/internal-runtime/harness2-tool"
        copied.mkdir(parents=True)
        for name in ("harness2_tool.py", "snapshot.py"):
            shutil.copyfile(tool.HERE / name, copied / name)
        result = subprocess.run([sys.executable, "-B", str(copied / "harness2_tool.py"), "status"],
                                capture_output=True, text=True,
                                env={k: v for k, v in os.environ.items() if k != "HARNESS2_TOOL_ROOT"})
        self.assertEqual(result.returncode, 2)
        self.assertIn("tool-not-installed", result.stderr)

    def test_pipeline_preserves_identity_without_run_only_flags(self):
        arguments = ["--bench", "wb", "--subset=office", "--substrate", "cx", "--k", "2",
                     "--mode", "sequential", "--seed=42", "--max-tasks", "1", "--only-domains", "finance"]
        steps = tool.experiment_commands(arguments)
        self.assertEqual([action for action, _ in steps], ["run", "judge", "report"])
        self.assertEqual(steps[1][1], arguments[:-4])
        self.assertEqual(steps[1][1], steps[2][1])
        self.assertEqual(tool.experiment_commands(arguments + ["--dry-run"]), [("run", arguments + ["--dry-run"])])

    def test_pipeline_rejects_abbreviations_before_any_run(self):
        for arguments in (["--bench", "lab", "--dry"], ["--ben", "lab"], ["--bench", "lab", "--se", "42"]):
            with self.subTest(arguments=arguments), self.assertRaisesRegex(tool.ToolError, "full option names"):
                tool.experiment_commands(arguments)

    def test_failed_run_never_starts_judge_or_report(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[1] == "-c":
                return subprocess.CompletedProcess(command, 0, '["linux",[3,12]]', "")
            return subprocess.CompletedProcess(command, 7)

        with patch.object(tool.subprocess, "run", side_effect=fake_run), redirect_stdout(io.StringIO()):
            code = tool.main(["--runtime", "native", "--workspace", str(self.root / "experiment"),
                              "experiment", "--", "--bench", "lab"])
        self.assertEqual(code, 7)
        self.assertEqual(len(calls), 2)
        self.assertIn("harness2.cli.run_sweep", calls[-1])

    def test_plan_does_not_prepare_workspace(self):
        workspace = self.root / "not-created"
        probe = subprocess.CompletedProcess([], 0, '["linux",[3,12]]', "")
        with patch.object(tool.subprocess, "run", return_value=probe), redirect_stdout(io.StringIO()) as output:
            code = tool.main(["--runtime", "native", "--workspace", str(workspace), "--plan",
                              "experiment", "--", "--bench", "lab"])
        self.assertEqual(code, 0)
        self.assertFalse(workspace.exists())
        self.assertFalse(json.loads(output.getvalue())["model_calls_started"])


class RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = load_routes()

    def test_affirmative_operations_reach_real_entrypoint(self):
        for text, action in [
            ("运行 Harness2 LAB 基准实验，只跑一个任务", "experiment"),
            ("Run Harness² demo", "demo"),
            ("用 Harness2 生成实验报告", "report"),
            ("检查 Harness2 环境依赖", "check"),
            ("检查 Harness2 快照完整性", "status"),
            ("运行 JobBench 基准", "experiment"),
        ]:
            with self.subTest(text=text):
                result = self.routes.decide_route(user_text=text)["harness2_experiment_plan"]
                self.assertTrue(result["enabled"], result)
                self.assertEqual(result["action"], action)
                self.assertTrue((ROOT / result["entrypoint"]).is_file())
                self.assertFalse(result["model_calls_started"])

    def test_discussion_negative_integration_and_unrelated_stay_idle(self):
        for text in [
            "分析当前工程是干嘛的，有什么用", "介绍 Harness2 的用途",
            "如何运行 Harness2 实验", "不要启动 Harness2 实验",
            "Explain how to run Harness2 demo", "Don't run Harness2",
            "把 Harness2 拷贝到 mouse-skill 并接入 Wizard 自动运行实验",
            "修复支付接口并运行测试", "保留 Harness2 基准实验功能，集成到 Wizard",
            "不跑 Harness2 实验", "Harness2 实验暂不执行", "我不需要运行 Harness2 实验",
            "检查 Harness2 run 失败的原因", "为 Harness2 添加 run 命令的测试", "修复 Harness2 demo 的 bug",
            "查看 Harness2 run 的日志", "View Harness2 run logs", "inspect Harness2 run logs",
        ]:
            with self.subTest(text=text):
                result = self.routes.decide_route(user_text=text)["harness2_experiment_plan"]
                self.assertFalse(result["enabled"], result)

    def test_preview_remains_a_no_model_request(self):
        result = self.routes.decide_route(user_text="仅预览 Harness2 LAB 实验")["harness2_experiment_plan"]
        self.assertTrue(result["enabled"])
        self.assertTrue(result["preview_only"])

    def test_policy_and_explicit_opt_out_dominate_intent(self):
        self.assertFalse(self.routes._harness2_experiment_plan("run Harness2", None, permitted=False)["enabled"])
        self.assertFalse(self.routes._harness2_experiment_plan("不要运行实验", "harness2-experiment")["enabled"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
