#!/usr/bin/env python3
"""Exercise prose discovery through the canonical, metadata-only route engine."""
from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
loader = importlib.machinery.SourceFileLoader(
    "less_ai_tone_route_source", str(ROOT / "scripts/wuyong_route_engine.py.source")
)
spec = importlib.util.spec_from_loader(loader.name, loader)
assert spec is not None
engine = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = engine
loader.exec_module(engine)
SKILL = "wuyong-less-ai-tone"


class LessAiToneRoutingTests(unittest.TestCase):
    def route(self, text="", intent=None):
        result = engine.decide_route(user_text=text, task_intent=intent)
        self.assertEqual(result["execution_mode"], "direct-execution")
        self.assertFalse(result["workflow_control_required"])
        self.assertFalse(result["task_persistence_required"])
        self.assertEqual(result["runtime_artifacts"], "none")
        self.assertEqual(result["startup_references_loaded"], 0)
        return result

    def test_explicit_and_automatic_prose_discovery(self):
        for text in (
            "$wuyong-less-ai-tone 改写这段话。",
            "把这篇文章去 AI 味。",
            "请去除 AI 痕迹，保留事实。",
            "润色这段文字。",
            "写一篇缓存失效的文章。",
            "为产品写一段介绍文案。",
            "写一封工作邮件。",
            "Draft an announcement for the team.",
            "Write English technical documentation for this API.",
            "Rewrite this Chinese technical documentation for operators.",
            "Humanize this prose while preserving the facts.",
            "Reduce AI-sounding prose in this article.",
            "为接口文档生成器撰写中文技术说明。",
            "Write a guide for the text generator.",
            "请用中文撰写安装手册，法律原文保持原样。",
            "原样保留法律原文，请用中文撰写安装手册。",
            "写一篇技术文章，不要改写引语。",
            "这篇文章讨论为什么要改写程序，请润色正文。",
        ):
            with self.subTest(text=text):
                self.assertIn(SKILL, self.route(text)["optional_discoverable_skills"])
        self.assertIn(SKILL, self.route(intent="less-ai-tone")["optional_discoverable_skills"])

    def test_non_prose_and_literal_outputs_are_excluded(self):
        for text in (
            "你好。",
            "修复一个 Python 函数。",
            "解释缓存失效原理。",
            "中文技术文档应该怎么写？",
            "创建 wuyong-less-ai-tone 技能并移植去 AI 味逻辑。",
            "实现去 AI 味检查器。",
            "编写简明技术中文检查器的单元测试。",
            "修复 wuyong-less-ai-tone/scripts/natural_prose.py。",
            "Create a skill that removes AI-sounding prose.",
            "Write a Python text generator and tests.",
            "润色说明，但只输出严格 JSON。",
            "只输出代码，生成示例。",
            "原样输出文章，不要改写。",
            "逐字引用这篇文章。",
            "Polish the text but output strictly JSON.",
            "Read-only analysis of the article.",
            "修改 README 中的一个错别字。",
        ):
            with self.subTest(text=text):
                self.assertNotIn(SKILL, self.route(text)["optional_discoverable_skills"])

    def test_refusal_overrides_automatic_and_explicit_activation(self):
        for text in (
            "润色文章，不要去 AI 味。",
            "润色文章，不用去除AI味。",
            "不要去除AI味，润色这篇文章。",
            "不用去掉AI味，写一段说明。",
            "不必去AI味，写一篇文章。",
            "Write an article but do not remove AI tone.",
            "写一段说明，不要启用 $wuyong-less-ai-tone。",
            "Polish this text without wuyong-less-ai-tone.",
            "$wuyong-less-ai-tone 输出原文，全文保持原样。",
        ):
            with self.subTest(text=text):
                self.assertNotIn(SKILL, self.route(text, "less-ai-tone")["optional_discoverable_skills"])

    def test_technical_writing_combines_with_stc(self):
        selected = self.route("请用中文撰写缓存失效的技术说明。")["optional_discoverable_skills"]
        self.assertEqual(selected, ["wuyong-simplified-technical-chinese", SKILL])
        selected = self.route("写一份中文技术说明，不要用STC。")["optional_discoverable_skills"]
        self.assertEqual(selected, [SKILL])


if __name__ == "__main__":
    unittest.main()
