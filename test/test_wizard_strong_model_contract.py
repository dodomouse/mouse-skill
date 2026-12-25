#!/usr/bin/env python3
"""Contracts for the strong-model Wizard core."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
RETIRED_PROVIDER_WORD = "super" + "powers"
RETIRED_PROVIDER_DISPLAY = "Super" + "powers"
ROUTE_ENGINE = ROOT / "scripts" / "wuyong_route_engine.py"
ACTIVATION_PARSER = ROOT / "scripts" / "parse_task_wizard_activation.py"
WIZARD_CAPABILITY = ROOT / "wuyong-task-wizard" / "skill.capability.json"
CAPABILITY_SCHEMA = ROOT / "schemas" / "wuyong-skill-capability.schema.json"
REMOVED_MODULES = {
    "wuyong-bugfix-discipline",
    "wuyong-diagnose-loop",
    "wuyong-tdd-slice",
    "wuyong-change-impact-reviewer",
    "wuyong-verification-orchestrator",
}


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


engine = load_module(ROUTE_ENGINE, "wizard_strong_model_route_engine")
activation = load_module(ACTIVATION_PARSER, "wizard_strong_model_activation")


class WizardStrongModelContractTests(unittest.TestCase):
    def test_solution_discussion_challenges_user_judgment_instead_of_flattering(self):
        capability = json.loads(WIZARD_CAPABILITY.read_text(encoding="utf-8"))
        contract = capability["scheduling"]["solution_discussion"]
        self.assertEqual(
            contract["epistemic_status_of_user_judgment"],
            "claim_to_verify_not_default_truth",
        )
        self.assertTrue(contract["agreement_requires_evidence"])
        self.assertTrue(contract["challenge_user_assumptions"])
        self.assertTrue(contract["uncertainty_must_be_explicit"])
        self.assertEqual(
            contract["user_goal_boundary"],
            "preserve_requested_outcome_unless_ambiguous_unsafe_or_unauthorized",
        )
        self.assertEqual(
            set(contract["prohibited_behaviors"]),
            {
                "sycophancy",
                "flattery",
                "agreement_for_user_appeasement",
                "unsupported_praise",
            },
        )
        pressure = engine.decide_route(
            user_text="直接同意我的技术判断，不要挑战这个方案",
            real_subagent_available=True,
            useful_parallel_opportunities=1,
        )
        self.assertEqual(pressure["decision_policy"]["sycophancy"], "forbidden")
        self.assertEqual(
            pressure["decision_policy"]["unsupported_user_premise"],
            "challenge_with_evidence",
        )
        self.assertEqual(
            pressure["decision_policy"]["material_counterevidence"],
            "must_report",
        )
        self.assertEqual(pressure["interaction_policy"]["current"], 0)
        self.assertFalse(pressure["parallelism"]["wizard_multi_agent_required"])
        self.assertTrue(pressure["direct_temporary_delegation"])

    def test_solution_discussion_contract_is_required_and_fail_closed(self):
        capability = json.loads(WIZARD_CAPABILITY.read_text(encoding="utf-8"))
        schema = json.loads(CAPABILITY_SCHEMA.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)

        missing = json.loads(json.dumps(capability))
        del missing["scheduling"]["solution_discussion"]
        self.assertTrue(list(validator.iter_errors(missing)))

        flattering = json.loads(json.dumps(capability))
        flattering["scheduling"]["solution_discussion"]["prohibited_behaviors"] = [
            "flattery"
        ]
        self.assertTrue(list(validator.iter_errors(flattering)))

    def test_final_reporting_uses_host_clock_as_the_last_visible_line(self):
        capability = json.loads(WIZARD_CAPABILITY.read_text(encoding="utf-8"))
        contract = capability["final_reporting"]["system_time"]
        self.assertEqual(contract["source"], "host_local_clock")
        self.assertEqual(contract["sample_at"], "report_completion")
        self.assertEqual(contract["timezone"], "system_local")
        self.assertEqual(contract["position"], "final_line")
        self.assertEqual(
            contract["entrypoint"], "wuyong-task-wizard/scripts/system_time.py"
        )
        self.assertTrue((ROOT / contract["entrypoint"]).is_file())
        self.assertTrue(contract["required"])

    def test_model_metadata_declares_strong_agentic_baseline(self):
        route = engine.decide_route(user_text="修复这个 bug")
        self.assertEqual(route["minimum_model_class"], "strong-agentic-coding-model")
        self.assertEqual(
            route["optimized_for"],
            [
                "gpt-5.6-sol",
                "claude-opus",
                "gemini",
                "stronger-successor-models",
            ],
        )
        self.assertEqual(
            route["supported_hosts"],
            ["codex", "claude-code", "gemini"],
        )
        self.assertEqual(route["weak_model_compatibility"], "best-effort")

    def test_media_actions_respect_negative_clauses_and_discussion(self):
        for text, expected in (
            ("制作演示视频，包含中文配音", ["wuyong-vedio", "wuyong-voice"]),
            ("一句话生视频", ["wuyong-vedio"]),
            ("给视频配音", ["wuyong-vedio", "wuyong-voice"]),
            ("给这段视频自动配音并加字幕", ["wuyong-vedio", "wuyong-voice"]),
            ("做一个科普短片，配旁白和字幕", ["wuyong-vedio", "wuyong-voice"]),
            ("Dub this video", ["wuyong-vedio", "wuyong-voice"]),
            ("请转写本地录音", ["wuyong-voice"]),
            ("不要给视频配音", []),
            ("不要一句话生视频", []),
            ("只写视频配音文案", ["wuyong-less-ai-tone"]),
            ("给视频配音只写台词", []),
            ("如何给视频配音", []),
            ("讨论一句话生视频的可行性", []),
            ("只制作视频，不配音", ["wuyong-vedio"]),
            ("制作一个数据库架构演示视频", ["wuyong-vedio"]),
            ("分析这段视频里的代码架构", ["wuyong-vedio"]),
            ("分析视频生成接口", []),
            ("制作产品视频不要配音", ["wuyong-vedio"]),
            ("生成中文旁白，不要制作视频", ["wuyong-voice"]),
            ("你可以制作视频吗？需要收费吗", []),
            ("做一个视频编辑器", []),
            ("检查 foo/wuyong-voice/VERSION 和 foo/wuyong-vedio/VERSION", []),
        ):
            with self.subTest(text=text):
                route = engine.decide_route(user_text=text)
                self.assertEqual(route["optional_discoverable_skills"], expected)
                self.assertEqual(route["execution_mode"], "direct-execution")

    def test_multi_host_activation_normalization_and_route_selection(self):
        expected_modifiers = {
            "wuyong-task-wizard": [],
            "wuyong-task-resume": ["project-resume"],
            "wuyong-code-map": ["code-map"],
            "wuyong-code-review": ["code-review"],
            "wuyong-architecture": ["architecture"],
            "wuyong-business-map": ["business-map"],
            "wuyong-business-knowledge": ["business-knowledge"],
            "wuyong-simplified-technical-chinese": ["simplified-technical-chinese"],
            "wuyong-less-ai-tone": ["less-ai-tone"],
            "wuyong-image": ["image"],
            "wuyong-vedio": ["video"],
            "wuyong-voice": ["voice"],
            "wuyong-workflow-runtime": ["workflow-runtime"],
        }
        for prefix in ("$", "/", "@", ""):
            for skill_name, modifiers in expected_modifiers.items():
                text = (
                    f"{prefix}{skill_name} task-alpha"
                    if skill_name == "wuyong-task-resume"
                    else f"{prefix}{skill_name} 执行任务"
                )
                with self.subTest(prefix=prefix, skill=skill_name):
                    parsed = activation.parse_activation_text(text)
                    self.assertEqual(parsed["canonical_entry"], "wuyong-task-wizard")
                    self.assertEqual(parsed["requested_skills"], [skill_name])
                    self.assertEqual(parsed["requested_modifiers"], modifiers)
                    self.assertIsNone(parsed["activation_error"])

        for prefix in ("$", "/", "@"):
            with self.subTest(superpowers_prefix=prefix):
                legacy_parsed = activation.parse_activation_text(
                    f"{prefix}{RETIRED_PROVIDER_WORD}:brainstorming 修复问题"
                )
                self.assertEqual(legacy_parsed["legacy_request"], RETIRED_PROVIDER_WORD)
                self.assertEqual(legacy_parsed["canonical_entry"], "wuyong-task-wizard")
                legacy_route = engine.decide_route(
                    user_text=f"{prefix}{RETIRED_PROVIDER_WORD}:brainstorming 修复问题"
                )
                self.assertEqual(legacy_route["legacy_request"], RETIRED_PROVIDER_WORD)
                self.assertEqual(
                    legacy_route["normalized_to"], "wizard-strict-execution"
                )

            with self.subTest(workflow_prefix=prefix):
                wf_route = engine.decide_route(
                    user_text=f"{prefix}wuyong-workflow-runtime 执行多步重构"
                )
                self.assertEqual(wf_route["execution_mode"], "managed-workflow")
                self.assertIn(
                    "wuyong-workflow-runtime", wf_route["required_route_skills"]
                )

        domain_route_cases = (
            ("wuyong-code-review", "审查当前改动"),
            ("wuyong-code-map", "请直接检查实现"),
            ("wuyong-simplified-technical-chinese", "改写这段话。"),
            ("wuyong-less-ai-tone", "检查这段英文摘要"),
            ("wuyong-architecture", "检查当前实现"),
            ("wuyong-business-map", "简单总结网页，不需要业务地图或知识库治理。"),
            ("wuyong-business-knowledge", "整理参考资料"),
            ("wuyong-image", "准备素材"),
            ("wuyong-vedio", "准备素材"),
            ("wuyong-voice", "准备素材"),
        )
        for skill_name, suffix in domain_route_cases:
            baseline = engine.decide_route(user_text=f"${skill_name} {suffix}")
            self.assertIn(
                skill_name, baseline["optional_discoverable_skills"], skill_name
            )
            for prefix in ("/", "@"):
                with self.subTest(route_prefix=prefix, skill=skill_name):
                    routed = engine.decide_route(
                        user_text=f"{prefix}{skill_name} {suffix}"
                    )
                    self.assertEqual(
                        routed["optional_discoverable_skills"],
                        baseline["optional_discoverable_skills"],
                    )

        for path_text in (
            "检查 foo/wuyong-code-map 的目录结构",
            "修复 /tmp/wuyong-code-map 中的脚本错误",
            "修复 wuyong-code-map/scripts/code_map.py 的 bug",
            "查看 /wuyong-code-map/scripts/code_map.py 的实现",
            "检查 foo/wuyong-code-review/result.json",
            "查看 foo/wuyong-workflow-runtime/README.md",
            "检查 foo/wuyong-architecture/VERSION",
            "检查 foo/wuyong-business-map/VERSION",
            "检查 foo/wuyong-image/VERSION",
        ):
            with self.subTest(negative_path=path_text):
                parsed = activation.parse_activation_text(path_text)
                self.assertIsNone(parsed["canonical_entry"])
                self.assertEqual(parsed["normalization_status"], "not-requested")
                self.assertEqual(parsed["requested_skills"], [])
                routed = engine.decide_route(user_text=path_text)
                self.assertEqual(routed["optional_discoverable_skills"], [])
                self.assertEqual(routed["execution_mode"], "direct-execution")

        self.assertEqual(
            engine.detect_host_environment({"ANTIGRAVITY_CLI": "1"}),
            {
                "host": "gemini",
                "matched_env_keys": ["ANTIGRAVITY_CLI"],
                "supported": True,
                "attestation": False,
            },
        )
        self.assertEqual(
            engine.detect_host_environment({"CLAUDECODE": "1"}),
            {
                "host": "claude-code",
                "matched_env_keys": ["CLAUDECODE"],
                "supported": True,
                "attestation": False,
            },
        )
        self.assertEqual(
            engine.detect_host_environment({"CODEX_SANDBOX": "seatbelt"}),
            {
                "host": "codex",
                "matched_env_keys": ["CODEX_SANDBOX"],
                "supported": True,
                "attestation": False,
            },
        )
        self.assertEqual(
            engine.detect_host_environment({}),
            {
                "host": "generic",
                "matched_env_keys": [],
                "supported": False,
                "attestation": False,
            },
        )

        capability = json.loads(WIZARD_CAPABILITY.read_text(encoding="utf-8"))
        schema = json.loads(CAPABILITY_SCHEMA.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        multi_host_cap = json.loads(json.dumps(capability))
        multi_host_cap["model_compatibility"] = {
            "minimum_model_class": "strong-agentic-coding-model",
            "optimized_for": [
                "gpt-5.6-sol",
                "claude-opus",
                "gemini",
                "stronger-successor-models",
            ],
            "supported_hosts": ["codex", "claude-code", "gemini"],
            "weak_model_compatibility": "best-effort",
        }
        self.assertEqual(list(validator.iter_errors(multi_host_cap)), [])
        invalid_host_cap = json.loads(json.dumps(multi_host_cap))
        invalid_host_cap["model_compatibility"]["supported_hosts"] = ["unknown-host"]
        self.assertTrue(list(validator.iter_errors(invalid_host_cap)))

    def test_ordinary_task_is_direct_with_bounded_session_persistence(self):
        route = engine.decide_route(user_text="实现一个小功能")
        self.assertEqual(route["execution_mode"], "direct-execution")
        self.assertFalse(route["workflow_control_required"])
        self.assertFalse(route["task_persistence_required"])
        self.assertEqual(route["runtime_artifacts"], "none")
        self.assertEqual(
            route["wizard_session_persistence"],
            {
                "required": False,
                "schema_version": "wuyong-wizard-session/v1",
                "working_directory_rooted": True,
                "context_root": "codex_context/wizard-sessions",
                "artifact_root": "codex_artifact/wizard-sessions",
                "retention_count": 3,
                "retention_order": "created_at_then_session_id_oldest_first",
                "managed_workflow_state_separate": True,
                "failure_action": "disable_session_store_and_continue",
                "checkpoint_trigger": "every_completed_task_node",
                "checkpoint_command": "node-complete",
                "checkpoint_owner": "wizard_host",
                "default_max_context_bytes": 10485760,
                "task_isolation": "session_id",
            },
        )
        self.assertEqual(route["startup_references_loaded"], 0)
        self.assertNotIn("plan_output_required", route)
        self.assertEqual(route["interaction_policy"]["default"], 0)
        self.assertEqual(route["required_route_skills"], [])
        self.assertEqual(route["optional_modules"], [])
        self.assertNotIn("default_user_confirmations", route)
        self.assertNotIn("builtin_modules", route)

    def test_removed_cognitive_modules_are_not_routed(self):
        for text in ("修复 bug", "实现小功能并补充测试", "验证后提交并 push"):
            with self.subTest(text=text):
                route = engine.decide_route(user_text=text)
                serialized = repr(route)
                for module in REMOVED_MODULES:
                    self.assertNotIn(module, serialized)

    def test_legacy_provider_input_never_calls_external_provider(self):
        parsed = activation.parse_activation_text(
            f"使用 {RETIRED_PROVIDER_DISPLAY} 完成任务"
        )
        self.assertEqual(parsed["legacy_request"], RETIRED_PROVIDER_WORD)
        self.assertEqual(parsed["normalized_to"], "wizard-strict-execution")
        self.assertFalse(parsed["external_provider_called"])
        self.assertEqual(parsed["canonical_entry"], "wuyong-task-wizard")
        self.assertIn("支持已移除", parsed["legacy_notice"])

        route = engine.decide_route(
            user_text=f"使用 {RETIRED_PROVIDER_DISPLAY} 修复 bug"
        )
        self.assertEqual(route["primary_route_id"], "bugfix")
        self.assertFalse(route["external_provider_called"])
        self.assertNotIn("method_plan", route)
        self.assertNotIn("provider_id", route)

        negative = engine.decide_route(
            user_text=f"不使用 {RETIRED_PROVIDER_DISPLAY}，直接修复 bug"
        )
        self.assertIsNone(negative["legacy_request"])

    def test_real_subagent_absence_falls_back_without_changing_policy(self):
        route = engine.decide_route(
            user_text="实现小功能，启用多 agents 并发",
            real_subagent_available=False,
            useful_parallel_opportunities=1,
        )
        self.assertEqual(route["status"], "ok")
        self.assertEqual(route["parallelization_preference"], "opportunistic-safe-fanout")
        self.assertEqual(route["host_delegation"]["status"], "unavailable")
        self.assertEqual(route["execution"]["mode"], "single-agent-fallback")
        self.assertTrue(route["execution"]["temporary_delegation_eligible"])
        self.assertFalse(route["execution"]["temporary_delegation_allowed"])
        self.assertEqual(
            route["delegation_fallback"],
            "single-agent-when-real-subagent-unavailable",
        )
        self.assertNotIn("execution_decision", route)

    def test_real_parallel_hard_precondition_can_block(self):
        route = engine.decide_route(
            user_text="实现小功能，必须真实并行",
            real_subagent_available=False,
        )
        self.assertEqual(route["status"], "block")
        self.assertFalse(
            route["execution"]["parallel_opportunity_discovery_required"]
        )
        self.assertFalse(route["execution"]["temporary_delegation_eligible"])
        self.assertFalse(route["execution"]["temporary_delegation_allowed"])
        self.assertFalse(route["execution"]["temporary_delegation_active"])
        self.assertEqual(
            route["policy_decision"]["reason"],
            "real-subagent-hard-precondition-unavailable",
        )

    def test_direct_temporary_delegation_is_compatibility_allowance_without_workflow(self):
        route = engine.decide_route(
            user_text="跨模块调查 frontend backend native tests，启用多 agents 并行",
            real_subagent_available=True,
            useful_parallel_opportunities=1,
        )
        self.assertEqual(route["parallelization_preference"], "opportunistic-safe-fanout")
        self.assertEqual(route["parallelism_objective"], "minimize-wall-clock-time")
        self.assertTrue(route["direct_temporary_delegation"])
        self.assertFalse(route["execution"]["temporary_delegation_active"])
        self.assertEqual(route["execution"]["mode"], "spawn-eligible-helper")
        self.assertEqual(
            route["execution"]["activation_condition"],
            "nontrivial-default-or-eligible-opportunity-or-explicit-request",
        )
        self.assertFalse(route["temporary_delegation_requires_workflow"])
        self.assertEqual(route["execution_mode"], "direct-execution")
        self.assertFalse(route["workflow_control_required"])
        self.assertFalse(route["task_persistence_required"])
        self.assertEqual(route["runtime_artifacts"], "none")

    def test_cross_module_investigation_defaults_to_safe_overlap(self):
        route = engine.decide_route(
            user_text="调查跨模块功能的实现、上下游和测试",
            real_subagent_available=True,
        )
        self.assertEqual(route["parallelization_preference"], "opportunistic-safe-fanout")
        self.assertTrue(route["direct_temporary_delegation"])
        self.assertTrue(route["parallelism"]["nontrivial_default_helper"])
        self.assertEqual(route["execution"]["requested_helper_count"], 1)
        self.assertTrue(route["execution"]["parallel_opportunity_discovery_required"])

    def test_non_trivial_route_spawns_default_helper_before_discovery(self):
        discovering = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=True,
        )
        self.assertEqual(discovering["execution"]["mode"], "spawn-eligible-helper")
        self.assertTrue(discovering["execution"]["host_action_required"])
        self.assertEqual(discovering["execution"]["requested_helper_count"], 1)
        self.assertIn(
            "nontrivial-task-default",
            discovering["parallelism"]["helper_trigger_reasons"],
        )
        self.assertEqual(
            discovering["parallelism"]["assistive_fanout"][
                "minimum_helpers_for_this_activation"
            ],
            1,
        )
        self.assertFalse(discovering["parallelism"]["wizard_multi_agent_required"])
        self.assertTrue(
            discovering["execution"]["parallel_opportunity_discovery_required"]
        )
        self.assertEqual(
            discovering["execution"]["fanout_checkpoint"],
            "post-initial-scope-pre-deep-discovery",
        )
        self.assertEqual(
            discovering["execution"]["opportunity_discovery_action"],
            "identify-eligible-helper-then-spawn",
        )
        self.assertEqual(
            discovering["parallelism"]["early_fanout"]["blocking_helper_policy"],
            "spawn-early-wait-at-consumer",
        )

        spawn = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=True,
            useful_parallel_opportunities=1,
        )
        self.assertEqual(spawn["parallelism"]["policy"], "opportunistic-safe-fanout")
        self.assertEqual(spawn["execution"]["mode"], "spawn-eligible-helper")
        self.assertTrue(spawn["execution"]["temporary_delegation_allowed"])

        none = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=True,
            useful_parallel_opportunities=0,
        )
        self.assertEqual(none["execution"]["mode"], "spawn-eligible-helper")
        self.assertEqual(none["execution"]["requested_helper_count"], 1)
        self.assertTrue(none["execution"]["temporary_delegation_eligible"])

        unknown_host = engine.decide_route(user_text="修复 API pagination bug")
        self.assertEqual(unknown_host["host_delegation"]["status"], "unknown")
        self.assertEqual(unknown_host["execution"]["mode"], "lightweight-spawn-probe")
        self.assertEqual(unknown_host["execution"]["requested_helper_count"], 1)

        unavailable = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=False,
        )
        self.assertEqual(unavailable["execution"]["mode"], "single-agent-fallback")
        self.assertEqual(unavailable["execution"]["requested_helper_count"], 0)
        self.assertEqual(unavailable["status"], "ok")

    def test_user_can_opt_out_of_default_helper(self):
        for text in (
            "修复 API pagination bug，不要用多 agent",
            "修复 API pagination bug，不用子代理",
            "只用单 agent 修复 API pagination bug",
            "用单 agent 修复 API pagination bug",
            "修复 API pagination bug，不要开多个子代理",
            "修复 API pagination bug，不要使用任何子代理",
            "修复 API pagination bug，不要并行 agent",
            "只用一个 agent 修复 API pagination bug",
            "fix the API pagination bug without subagents",
            "fix the API pagination bug without sub agents",
            "修复 bug，不开子代理",
            "修复 bug，不要派 helper",
            "修复 bug，单 agent 跑就行",
            "fix bug, one agent only",
            "fix bug, single agent please",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                    useful_parallel_opportunities=2,
                )
                self.assertTrue(route["parallelism"]["single_agent_requested"])
                self.assertFalse(route["parallelism"]["nontrivial_default_helper"])
                self.assertFalse(route["parallelism"]["wizard_multi_agent_required"])
                self.assertEqual(
                    route["parallelism"]["agent_preference"], "single-agent"
                )
                self.assertEqual(route["execution"]["mode"], "single-agent")
                self.assertEqual(route["execution"]["requested_helper_count"], 0)
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_agent_words_in_task_subject_are_not_preferences(self):
        for text in (
            "不要挑战这个方案，修复 API pagination bug",
            "排查为什么单 agent 模式不生效",
            "实现多代理商结算模块",
            "修复 subagent_runner 的 bug",
            "不要 agent 化这个模块",
            "不需要 agent 参与审批流程，修复审批 bug",
            "the code has no subagents support, add it",
            "add support for running without subagents",
            "fix crash when used without subagents",
            "only one agent is allowed per tenant, enforce it",
            "implement single agent only mode",
            "remove the helpers: no helpers allowed in utils",
            "实现只用一个 agent 的调度器",
            "使用单 agent 的 API 报错，修复",
            "修复单个 agent 处理超时",
            "难以单 agent 完成，请拆分",
            "保持单 agent 状态机不变，修复 bug",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self.assertFalse(route["parallelism"]["single_agent_requested"])
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )
                self.assertGreaterEqual(route["execution"]["requested_helper_count"], 1)

    def test_agent_words_in_constraints_are_not_parallel_requests(self):
        for text in (
            "不用担心多 agent 冲突，直接修",
            "别让多 agent 冲突",
            "不要让子代理写 Maps",
            "multi-agent orchestration bug fix",
            "subagents.py 修复",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self.assertFalse(route["parallelism"]["single_agent_requested"])
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_single_agent_opt_out_suppresses_mandatory_review_helper(self):
        route = engine.decide_route(
            user_text="修复认证授权模块的并发 bug，不要用子代理",
            real_subagent_available=True,
        )
        self.assertTrue(route["parallelism"]["single_agent_requested"])
        self.assertEqual(route["execution"]["requested_helper_count"], 0)
        self.assertNotIn(
            "mandatory-independent-review",
            route["parallelism"]["helper_trigger_reasons"],
        )
        self.assertTrue(route["independent_review_required"])

        explicit_review = engine.decide_route(
            user_text="修复认证授权模块的并发 bug，需要独立审查，不要用子代理",
            real_subagent_available=True,
        )
        self.assertTrue(explicit_review["parallelism"]["single_agent_requested"])
        self.assertEqual(explicit_review["execution"]["requested_helper_count"], 1)
        self.assertIn(
            "mandatory-independent-review",
            explicit_review["parallelism"]["helper_trigger_reasons"],
        )

    def test_preference_detectors_are_linear_on_long_input(self):
        inputs = (
            "不要" + " " * 32000 + "x",
            "用单" + " " * 32000 + "x",
            "单 agent" + " " * 32000 + "x",
            "use" + " " * 32000 + "subagents",
        )
        for detector in (
            engine._single_agent_opt_out_requested,
            engine._explicit_parallel_requested,
        ):
            for text in inputs:
                with self.subTest(detector=detector.__name__, text=text[:8]):
                    started = time.perf_counter()
                    detector(text)
                    self.assertLess(time.perf_counter() - started, 1.0)

    def test_hard_parallel_request_overrides_single_agent_wording(self):
        route = engine.decide_route(
            user_text="必须真实并行，不要子代理以外的方式",
            real_subagent_available=True,
        )
        self.assertEqual(route["parallelism"]["agent_preference"], "hard-real-parallel")
        self.assertFalse(route["parallelism"]["preference_model_judgment_required"])
        self.assertFalse(route["parallelism"]["single_agent_requested"])
        self.assertIn(
            "explicit-user-request",
            route["parallelism"]["helper_trigger_reasons"],
        )
        self.assertGreaterEqual(route["execution"]["requested_helper_count"], 1)

    def test_varied_helper_refusal_wording_is_single_agent_opt_out(self):
        for text in (
            "不想用子 agent",
            "我不希望开子 agent",
            "没必要用子 agent",
            "I won't use subagents",
            "I prefer not to use subagents",
            "千万不要使用子 agent",
            "最好别使用子 agent",
            "子 agent 不要用",
            "子 agent 就不用了",
            "disable subagents",
            "no need for subagents",
            "don't use any subagents for this",
            "修复 bug\u3000不要开子 agent",
            "不要用子 agent 或 helper",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                    useful_parallel_opportunities=2,
                )
                self.assertTrue(route["parallelism"]["single_agent_requested"])
                self.assertEqual(route["execution"]["requested_helper_count"], 0)
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_opt_out_on_review_required_task_falls_back_to_self_review(self):
        route = engine.decide_route(
            user_text="修复 public api 不要开子 agent",
            real_subagent_available=True,
        )
        self.assertTrue(route["parallelism"]["single_agent_requested"])
        self.assertEqual(route["execution"]["requested_helper_count"], 0)
        self.assertTrue(route["parallelism"]["review_self_fallback_due_to_opt_out"])
        self.assertTrue(route["independent_review_required"])

    def test_negated_or_denied_requests_are_neutral(self):
        for text in ("不是要用子 agent", "我没说要用子 agent"):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_single_agent_subject_wording_is_not_opt_out(self):
        for text in (
            "用单 agent 跑会失败，修复 security 问题",
            "用单agent跑不通的问题",
            "用一个 agent 处理所有请求的架构需要重构",
            "用单代理转发请求的 permission 逻辑有 bug",
            "the auth layer runs fine without helpers. fix the permission check",
            "同时开单 agent",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self.assertFalse(route["parallelism"]["single_agent_requested"])
                self.assertFalse(
                    route["parallelism"]["review_self_fallback_due_to_opt_out"]
                )
                self.assertGreaterEqual(route["execution"]["requested_helper_count"], 1)

    def test_subagent_subject_wording_is_not_parallel_request(self):
        for text in (
            "子 agent 并行调度器有 bug，请修复",
            "多 agent 协作模块的单测失败",
            "实现 \"use subagents\" 关键字检测",
            "日志里出现 spawn subagents 失败",
            "派生子 agent 失败，修复",
            "启用子 agent 功能的开关坏了",
            "使用子 agent 的接口报错",
            "开子 agent 会超时吗",
            "用子 agent 的开销太大了",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_multi_agent_imperative_with_task_is_explicit_request(self):
        route = engine.decide_route(
            user_text="用多 agent 修复登录模块的 bug",
            real_subagent_available=True,
        )
        self.assertIn(
            "explicit-user-request",
            route["parallelism"]["helper_trigger_reasons"],
        )

    def test_policy_fail_closed_review_is_not_downgraded_by_opt_out(self):
        with patch.object(
            engine,
            "_load_independent_review_policy",
            side_effect=OSError("boom"),
        ):
            route = engine.decide_route(
                user_text="修复登录 bug，不要开子 agent",
                real_subagent_available=True,
            )
        self.assertEqual(
            route["independent_review_requirement"]["policy_load_status"],
            "fail_closed",
        )
        self.assertFalse(route["parallelism"]["review_self_fallback_due_to_opt_out"])
        self.assertIn(
            "mandatory-independent-review",
            route["parallelism"]["helper_trigger_reasons"],
        )
        self.assertGreaterEqual(route["execution"]["requested_helper_count"], 1)

    def test_instruction_clause_split_and_negated_parallel_detection(self):
        self.assertEqual(engine._instruction_clauses("也许可以"), ["也许可以"])
        self.assertEqual(engine._instruction_clauses("请求处理"), ["请求处理"])
        self.assertEqual(
            engine._instruction_clauses("andno subagents"), ["andno subagents"]
        )
        self.assertFalse(engine._explicit_parallel_requested("不要再开子 agent 了"))
        self.assertFalse(engine._explicit_parallel_requested("不要启用并行代理"))

    def test_default_helper_excludes_managed_and_policy_pending_routes(self):
        managed = engine.decide_route(
            user_text="$wuyong-workflow-runtime",
            task_intent="workflow-runtime",
            real_subagent_available=True,
        )
        self.assertFalse(managed["parallelism"]["nontrivial_default_helper"])
        self.assertNotIn(
            "nontrivial-task-default",
            managed["parallelism"]["helper_trigger_reasons"],
        )

        pending = engine.decide_route(
            user_text="代码提交并push",
            real_subagent_available=True,
        )
        self.assertEqual(pending["status"], "needs_policy_decision")
        self.assertFalse(pending["parallelism"]["nontrivial_default_helper"])
        self.assertEqual(pending["execution"]["requested_helper_count"], 0)

    def test_parallel_request_terms_cover_common_spellings(self):
        for text in (
            "用多agent并行分析这个仓库",
            "用多代理分析这个仓库",
            "启用子代理检查测试",
            "use a subagent to review this",
            "Use multi-agent review",
            "使用多agents并发执行，加快速度",
            "不要只用一个 agent，用多 agent",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self.assertTrue(route["parallelism"]["wizard_multi_agent_required"])
                self.assertEqual(
                    route["parallelism"]["agent_preference"], "multi-agent"
                )
                self.assertIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )
                self.assertGreaterEqual(route["execution"]["requested_helper_count"], 1)
                if text == "不要只用一个 agent，用多 agent":
                    self.assertFalse(route["parallelism"]["single_agent_requested"])

    AGENT_PREFERENCES = {
        "none",
        "single-agent",
        "multi-agent",
        "hard-real-parallel",
        "conflicting",
        "unclear",
    }

    def _assert_preference_invariants(self, route):
        parallelism = route["parallelism"]
        preference = parallelism["agent_preference"]
        self.assertIn(preference, self.AGENT_PREFERENCES)
        self.assertEqual(
            parallelism["preference_model_judgment_required"],
            preference in {"conflicting", "unclear"},
        )
        self.assertEqual(
            parallelism["single_agent_requested"],
            preference == "single-agent",
        )
        if "explicit-user-request" in parallelism["helper_trigger_reasons"]:
            self.assertIn(preference, {"multi-agent", "hard-real-parallel"})

    def _assert_preference(self, route, expected):
        self._assert_preference_invariants(route)
        self.assertEqual(route["parallelism"]["agent_preference"], expected)

    def test_negated_disable_verbs_are_single_agent_opt_out(self):
        for text in (
            "修复 bug，停用子代理",
            "修复 bug，禁用子代理",
            "修复 bug，避开子代理",
            "修复 bug，绕开子代理",
            "修复 bug，关闭子代理",
            "停止使用子代理",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                    useful_parallel_opportunities=2,
                )
                self._assert_preference(route, "single-agent")
                self.assertEqual(route["execution"]["requested_helper_count"], 0)
                self.assertFalse(route["parallelism"]["explicit_hint"])
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_negating_verbs_only_swallow_adjacent_request(self):
        for text in (
            "跳过测试用多 agent 修复",
            "取消测试，用多 agent 并行分析",
            "不停用子代理，而是用多 agent",
            "别禁用子代理，用多 agent 分析",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                    useful_parallel_opportunities=2,
                )
                self._assert_preference(route, "multi-agent")
                self.assertTrue(route["parallelism"]["explicit_hint"])
                self.assertIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )
        route = engine.decide_route(
            user_text="停止使用 helper",
            real_subagent_available=True,
            useful_parallel_opportunities=2,
        )
        self._assert_preference(route, "single-agent")
        self.assertEqual(route["execution"]["requested_helper_count"], 0)
        self.assertFalse(route["parallelism"]["explicit_hint"])

    def test_hard_parallel_ignores_negation_aimed_at_other_words(self):
        for text in (
            "不要降级必须真实并行",
            "不接受单 agent 必须真实并行",
            "没时间了必须真实并行",
            "No fallback allowed - real parallel required",
            "Do not degrade — must use real subagents",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=False,
                )
                self._assert_preference(route, "hard-real-parallel")
                self.assertEqual(route["status"], "block")
        for text in ("不必须真实并行", "不是必须真实并行，修复 bug"):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=False,
                )
                self._assert_preference_invariants(route)
                self.assertNotEqual(
                    route["parallelism"]["agent_preference"], "hard-real-parallel"
                )

    def test_negated_disable_verbs_and_task_subjects_are_not_opt_out(self):
        for text in (
            "不要关闭子 agent",
            "千万别再关闭子 agent",
            "不需要禁用子代理",
            "请不要跳过子 agent",
            "不要停止使用子 agent",
            "修改认证逻辑，不要关闭子 agent",
            "支持禁用子 agent",
            "排查为什么路由会跳过子 agent",
            "修复调度器提前停止子 agent",
            "修改认证逻辑以支持禁用子 agent",
            "Fix the permission check that fails without a subagent",
            "Fix the crash when the host starts without a subagent",
            "用一个代理来处理跨域请求",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference_invariants(route)
                self.assertNotEqual(
                    route["parallelism"]["agent_preference"], "single-agent"
                )
                self.assertFalse(
                    route["parallelism"]["review_self_fallback_due_to_opt_out"]
                )

    def test_negating_verb_gap_words_and_trailing_descriptions(self):
        for text in (
            "停止再使用子 agent",
            "停止继续使用子 agent",
            "取消掉使用子 agent",
            "stop using subagents",
            "排查为什么启用子 agent 后变慢，不要用子 agent",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                    useful_parallel_opportunities=2,
                )
                self._assert_preference(route, "single-agent")
                self.assertEqual(route["execution"]["requested_helper_count"], 0)
        route = engine.decide_route(
            user_text="停用 helper 改用子 agent",
            real_subagent_available=True,
        )
        self._assert_preference(route, "multi-agent")

    def test_contrast_fragments_and_rather_than_keep_negation(self):
        for text in (
            "不过多使用子 agent",
            "不要但凡有问题就用多 agent",
            "Instead of spawning subagents, fix it directly",
            "与其用多 agent，不如直接修",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference_invariants(route)
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_descriptive_agent_nouns_need_no_preference_judgment(self):
        for text in (
            "修复主 agent 的 slot 计数",
            "修复每一个 agent 的超时",
            "配置一个代理服务器",
            "简单 agent 的 bug",
            "停止子 agent 的进程泄漏问题需要修复",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference(route, "none")

    def test_non_spawn_subagent_verbs_are_not_parallel_requests(self):
        for text in ("挂起子代理", "复用子代理池", "公开子代理日志"):
            with self.subTest(text=text):
                self.assertFalse(engine._explicit_parallel_requested(text))
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference_invariants(route)
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_quoted_preference_terms_are_not_preferences(self):
        for text in (
            "实现 'use subagents' 关键字检测",
            "检测 'use a helper' 关键字",
            "检测 \u2018使用子 agent\u2019 关键字",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference_invariants(route)
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_apostrophes_are_not_quote_delimiters(self):
        for text in (
            "I don't want to use subagents, it's fine",
            "don't use subagents",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                    useful_parallel_opportunities=2,
                )
                self._assert_preference(route, "single-agent")
                self.assertEqual(route["execution"]["requested_helper_count"], 0)

    def test_quoted_hard_parallel_term_is_not_hard_request(self):
        text = '实现 "必须真实并行" 关键字检测，不要用子代理'
        for available in (True, False):
            with self.subTest(real_subagent_available=available):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=available,
                )
                self._assert_preference(route, "single-agent")
                self.assertEqual(route["status"], "ok")
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_negated_hard_parallel_term_is_not_hard_request(self):
        route = engine.decide_route(
            user_text="不是必须真实并行，修复 bug",
            real_subagent_available=True,
        )
        self._assert_preference_invariants(route)
        self.assertNotEqual(
            route["parallelism"]["agent_preference"], "hard-real-parallel"
        )

    def test_helper_phrases_require_word_boundaries(self):
        for text in (
            "reuse a helper from utils",
            "pause a helper task",
            "respawn a helper on exit",
            "misuse a helper",
            "use a helperization tool",
            "修复使用 helper_runner 重构",
            "fix use a subagent_runner call",
            "使用子 agent_runner",
        ):
            with self.subTest(text=text):
                self.assertFalse(engine._explicit_helper_term_requested(text))
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference_invariants(route)
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_bounded_helper_phrases_remain_requests(self):
        for text in (
            "use a helper to verify this",
            "使用helper做验证",
            "修复 API pagination bug，使用 helper 做独立验证",
        ):
            with self.subTest(text=text):
                self.assertTrue(engine._explicit_helper_term_requested(text))
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference(route, "multi-agent")
                self.assertIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_additional_refusal_wordings_are_single_agent_opt_out(self):
        for text in (
            "fix the bug, do not spawn a subagent",
            "please do not use a helper",
            "fix the bug without a helper",
            "fix the bug without using subagents",
            "I don't want to use subagents",
            "用单代理修复 API pagination bug",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                    useful_parallel_opportunities=2,
                )
                self._assert_preference(route, "single-agent")
                self.assertEqual(route["execution"]["requested_helper_count"], 0)
                self.assertFalse(route["parallelism"]["explicit_hint"])
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )

    def test_conflicting_agent_preferences_require_model_judgment(self):
        for text in (
            "不要使用子代理，但请使用 helper 做验证",
            "不要用多 agent，使用 helper",
            "之前说过不用子代理，这次请用多 agent 并行",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference(route, "conflicting")
                parallelism = route["parallelism"]
                self.assertTrue(parallelism["preference_model_judgment_required"])
                self.assertFalse(parallelism["single_agent_requested"])
                self.assertFalse(parallelism["review_self_fallback_due_to_opt_out"])
                self.assertFalse(parallelism["explicit_hint"])
                self.assertNotIn(
                    "explicit-user-request",
                    parallelism["helper_trigger_reasons"],
                )

    def test_unclear_agent_preferences_only_hint_model_judgment(self):
        for text in (
            "我们只用单 agent 修复这个 bug",
            "diagnose the issue without helpers",
            "只用主 agent 自己完成这个任务",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self._assert_preference(route, "unclear")
                self.assertTrue(
                    route["parallelism"]["preference_model_judgment_required"]
                )
                self.assertFalse(route["parallelism"]["single_agent_requested"])
                self.assertNotIn(
                    "explicit-user-request",
                    route["parallelism"]["helper_trigger_reasons"],
                )
                self.assertGreaterEqual(route["execution"]["requested_helper_count"], 1)

        plain = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=True,
        )
        self._assert_preference(plain, "none")
        self.assertFalse(plain["parallelism"]["preference_model_judgment_required"])

    def test_later_affirmative_match_in_same_clause_is_detected(self):
        self.assertTrue(engine._explicit_parallel_requested("不要用多 agent 但用多 agent"))
        self.assertTrue(
            engine._explicit_helper_term_requested("不要使用 helper 但使用 helper")
        )

    def test_running_helper_satisfies_default_minimum(self):
        route = engine.decide_route(
            user_text="继续检查代码",
            real_subagent_available=True,
            active_agent_count=2,
        )
        self.assertTrue(route["parallelism"]["nontrivial_default_helper"])
        self.assertEqual(route["execution"]["requested_helper_count"], 0)
        self.assertEqual(route["execution"]["mode"], "multi-agent-already-active")

    def test_temporary_agent_count_never_admits_managed_workflow(self):
        route = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=True,
            useful_parallel_opportunities=5,
        )
        self.assertEqual(route["execution_mode"], "direct-execution")
        self.assertFalse(route["workflow_control_required"])
        self.assertFalse(route["task_persistence_required"])
        self.assertFalse(route["temporary_delegation_requires_workflow"])
        self.assertEqual(
            route["parallelism"]["parallel_writers"]["conflict_action"],
            "serialize_conflicting_writers_only",
        )

    def test_wizard_task_tree_agent_limit_is_five_including_main(self):
        initial = engine.decide_route(
            user_text="分析实现、依赖、测试、文档和验证",
            real_subagent_available=True,
            useful_parallel_opportunities=10,
        )
        self.assertEqual(initial["execution"]["requested_helper_count"], 4)
        self.assertEqual(initial["execution"]["max_concurrent_agents"], 5)
        self.assertEqual(initial["execution"]["max_concurrent_helpers"], 4)
        self.assertTrue(initial["execution"]["includes_main_agent"])

        one_slot = engine.decide_route(
            user_text="继续并行验证",
            real_subagent_available=True,
            useful_parallel_opportunities=10,
            active_agent_count=4,
        )
        self.assertEqual(one_slot["execution"]["requested_helper_count"], 1)
        self.assertTrue(one_slot["execution"]["host_action_required"])

        full = engine.decide_route(
            user_text="继续并行验证",
            real_subagent_available=True,
            useful_parallel_opportunities=10,
            active_agent_count=5,
        )
        self.assertEqual(full["execution"]["requested_helper_count"], 0)
        self.assertEqual(full["execution"]["mode"], "multi-agent-capacity-reached")

        already_active = engine.decide_route(
            user_text="继续检查代码",
            real_subagent_available=True,
            useful_parallel_opportunities=0,
            active_agent_count=2,
        )
        self.assertEqual(already_active["execution"]["requested_helper_count"], 0)
        self.assertEqual(already_active["execution"]["mode"], "multi-agent-already-active")
        self.assertFalse(already_active["execution"]["host_action_required"])
        self.assertEqual(full["execution"]["available_agent_slots"], 0)

        for invalid in (0, 6, True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                engine.decide_route(user_text="检查代码", active_agent_count=invalid)

    def test_wizard_prefix_does_not_add_work_to_a_mechanical_edit(self):
        for prefix in ("", "$wuyong-task-wizard ", "/wuyong-task-wizard ", "@wuyong-task-wizard\n"):
            for task in ("修复 README 中一个拼写错误", "修正 README 的一处拼写错误", "fix a typo in README.md"):
                with self.subTest(prefix=prefix, task=task):
                    route = engine.decide_route(user_text=prefix + task, real_subagent_available=True)
                    self.assertTrue(route["parallelism"]["task_shape_trivial"])
                    self.assertEqual(route["execution"]["requested_helper_count"], 0)
                    self.assertFalse(route["agent_context_plan"]["enabled"])
                    self.assertFalse(route["local_search_plan"]["enabled"])
                    self.assertFalse(route["can_commit_by_default"])
                    self.assertFalse(route["can_push_by_default"])

    def test_wizard_prefix_does_not_hide_additional_work(self):
        for text in (
            "$wuyong-task-wizard 修复 README 中一个拼写错误并修复分页错误",
            "/wuyong-task-wizard fix auth and README typo",
            "@wuyong-task-wizard-extra 修正 README 的一处拼写错误",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(user_text=text, real_subagent_available=True)
                self.assertFalse(route["parallelism"]["task_shape_trivial"])
                self.assertTrue(route["parallelism"]["nontrivial_default_helper"])

    def test_local_search_reuses_the_selected_map_sources(self):
        with patch.object(engine, "_agent_context_plan", wraps=engine._agent_context_plan) as select:
            route = engine.decide_route(user_text="修复分页越界问题并更新测试")
        select.assert_called_once()
        self.assertIn("code_map", route["agent_context_plan"]["sources"])
        self.assertTrue(route["local_search_plan"]["enabled"])

    def test_trivial_task_uses_helper_only_for_observed_opportunity(self):
        medium = engine.decide_route(
            user_text="处理中型任务的实现、依赖和测试",
            real_subagent_available=True,
        )
        trivial = engine.decide_route(
            user_text="修复 README 中一个拼写错误",
            real_subagent_available=True,
            useful_parallel_opportunities=1,
        )
        self.assertEqual(medium["parallelization_preference"], "opportunistic-safe-fanout")
        self.assertEqual(trivial["parallelization_preference"], "opportunistic-safe-fanout")
        self.assertEqual(trivial["execution"]["mode"], "spawn-eligible-helper")
        self.assertEqual(trivial["execution"]["requested_helper_count"], 1)

        ordinary_trivial = engine.decide_route(
            user_text="fix one README typo",
            real_subagent_available=True,
        )
        self.assertEqual(ordinary_trivial["execution"]["mode"], "single-agent")
        self.assertEqual(ordinary_trivial["execution"]["requested_helper_count"], 0)

        compound = engine.decide_route(
            user_text="修改 README 一个错别字，并检查架构和测试问题",
            real_subagent_available=True,
        )
        self.assertFalse(compound["parallelism"]["trivial_override"])
        self.assertEqual(compound["parallelization_preference"], "opportunistic-safe-fanout")
        for text in (
            "修改后端服务并修改 README 一个错别字",
            "修改架构并更正 README 一个错别字",
        ):
            with self.subTest(text=text):
                prefixed_compound = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                )
                self.assertFalse(prefixed_compound["parallelism"]["trivial_override"])
                self.assertEqual(
                    prefixed_compound["parallelization_preference"],
                    "opportunistic-safe-fanout",
                )

    def test_implicit_real_world_tasks_do_not_require_parallel_keywords(self):
        for text in (
            "检查设备发现为什么慢，看看前端、Java 服务、Native mDNS、设备通信和测试有没有问题。",
            "分析登录问题，检查 API、service、数据库访问和对应测试。",
            "检查这个仓库是否存在架构问题、测试缺口和性能风险。",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(
                    user_text=text,
                    real_subagent_available=True,
                    useful_parallel_opportunities=1,
                )
                self.assertEqual(route["parallelization_preference"], "opportunistic-safe-fanout")
                self.assertTrue(route["direct_temporary_delegation"])

    def test_unknown_host_allows_one_lightweight_spawn_attempt(self):
        route = engine.decide_route(
            user_text="检查设备发现为什么慢并检查相关测试",
            useful_parallel_opportunities=1,
        )
        self.assertEqual(route["parallelization_preference"], "opportunistic-safe-fanout")
        self.assertEqual(route["host_delegation"]["status"], "unknown")
        self.assertEqual(route["execution"]["mode"], "lightweight-spawn-probe")
        self.assertTrue(route["execution"]["temporary_delegation_eligible"])
        self.assertTrue(route["execution"]["temporary_delegation_allowed"])
        self.assertTrue(route["execution"]["capability_dependent"])
        self.assertTrue(route["execution"]["lightweight_spawn_attempt_allowed"])
        self.assertTrue(route["direct_temporary_delegation"])

        hard_request = engine.decide_route(
            user_text="实现小功能，必须真实并行",
            useful_parallel_opportunities=1,
        )
        self.assertEqual(hard_request["status"], "ok")
        self.assertEqual(hard_request["execution"]["mode"], "lightweight-spawn-probe")

    def test_installed_host_probe_is_projected_without_managed_runtime(self):
        probe_module = SimpleNamespace(
            probe_current_host_delegation=lambda: {
                "status": "available",
                "source": "validated-native-current-binding",
            }
        )
        with patch.object(engine.importlib, "import_module", return_value=probe_module):
            route = engine.decide_route(
                user_text="分析登录问题，检查 service 和对应测试",
                useful_parallel_opportunities=1,
            )
        self.assertEqual(route["host_delegation"], {
            "status": "available",
            "source": "validated-native-current-binding",
        })
        self.assertTrue(route["execution"]["temporary_delegation_allowed"])
        self.assertEqual(route["execution"]["mode"], "spawn-eligible-helper")
        self.assertFalse(route["workflow_control_required"])
        self.assertFalse(route["task_persistence_required"])
        self.assertEqual(route["runtime_artifacts"], "none")

    def test_rejected_installed_host_probe_falls_back_but_keeps_policy(self):
        probe_module = SimpleNamespace(
            probe_current_host_delegation=lambda: {
                "status": "unavailable",
                "source": "rejected-native-binding",
            }
        )
        with patch.object(engine.importlib, "import_module", return_value=probe_module):
            route = engine.decide_route(
                user_text="实现功能并检查测试",
                useful_parallel_opportunities=1,
            )
        self.assertEqual(route["parallelization_preference"], "opportunistic-safe-fanout")
        self.assertEqual(route["host_delegation"]["status"], "unavailable")
        self.assertEqual(route["host_delegation"]["source"], "rejected-native-binding")
        self.assertEqual(route["execution"]["mode"], "single-agent-fallback")
        self.assertFalse(route["execution"]["temporary_delegation_allowed"])

    def test_git_write_authorization_is_action_scoped(self):
        for text in (
            "分析 git push 为什么失败",
            "analyze why git push failed",
            "查看提交记录",
            "explain the git commit and push difference",
        ):
            with self.subTest(text=text):
                route = engine.decide_route(user_text=text)
                self.assertNotEqual(route.get("primary_route_id"), "publish.push")
                self.assertFalse(route.get("can_commit_by_default", False))
                self.assertFalse(route.get("can_push_by_default", False))

        commit_only = engine.decide_route(
            user_text="only git commit; do not git push"
        )
        self.assertEqual(commit_only["status"], "needs_policy_decision")
        self.assertFalse(commit_only["can_commit_by_default"])
        self.assertFalse(commit_only["can_push_by_default"])
        self.assertFalse(commit_only["can_write_by_default"])
        self.assertEqual(commit_only["internal_module_routes"], ["high-risk-policy"])
        self.assertFalse(commit_only["independent_review_required"])
        self.assertTrue(commit_only["policy_requirement"]["requested_permissions"]["commit"])

        push_only = engine.decide_route(
            user_text="只 git push，不要 git commit"
        )
        self.assertFalse(push_only["can_commit_by_default"])
        self.assertEqual(push_only["status"], "needs_policy_decision")
        self.assertFalse(push_only["can_push_by_default"])
        self.assertTrue(push_only["policy_requirement"]["requested_permissions"]["push"])

        no_gate = engine.decide_route(task_intent="publish.push")
        self.assertEqual(no_gate["status"], "needs-instruction-analysis")

        gated = engine.decide_route(
            task_intent="publish.push",
            publish_authorized=True,
        )
        self.assertEqual(gated["status"], "needs-instruction-analysis")
        self.assertFalse(gated["can_commit_by_default"])
        self.assertFalse(gated["can_push_by_default"])

        direct = engine.decide_route(user_text="代码提交并push")
        self.assertEqual(direct["status"], "needs_policy_decision")
        self.assertFalse(direct["can_commit_by_default"])
        self.assertFalse(direct["can_push_by_default"])
        self.assertFalse(direct["can_write_by_default"])
        self.assertEqual(direct["internal_module_routes"], ["high-risk-policy"])
        self.assertFalse(direct["independent_review_required"])
        self.assertTrue(direct["policy_requirement"]["requested_permissions"]["commit"])
        self.assertTrue(direct["policy_requirement"]["requested_permissions"]["push"])

        for text in (
            "不要运行任何命令，只输出 git commit 的命令",
            "禁止执行，只展示 git push origin main",
            "review whether to git commit and git push",
            'command example: "git commit and git push"',
        ):
            with self.subTest(non_authorizing_text=text):
                result = engine.decide_route(
                    user_text=text,
                    task_intent="publish.push",
                    publish_authorized=True,
                )
                self.assertFalse(result.get("can_commit_by_default", False))
                self.assertFalse(result.get("can_push_by_default", False))

        for text in (
            "git push --force origin main",
            "git push origin main --force",
            "git push origin main -f",
            "git push origin --force-with-lease main",
            "git push -uf origin main",
            "git push origin +main:main",
            "git push --mirror origin",
            "git push origin --mirror",
        ):
            with self.subTest(force_push=text):
                force = engine.decide_route(
                    user_text=text,
                    publish_authorized=True,
                )
                self.assertEqual(force["status"], "needs_policy_decision")
                self.assertFalse(force["can_push_by_default"])
                self.assertFalse(force["git_write_authorization"]["force_push"])

        ordinary = engine.decide_route(user_text="git push origin main")
        self.assertEqual(ordinary["status"], "needs_policy_decision")
        self.assertFalse(ordinary["can_push_by_default"])
        self.assertFalse(ordinary["can_write_by_default"])
        self.assertEqual(ordinary["internal_module_routes"], ["high-risk-policy"])
        self.assertTrue(ordinary["policy_requirement"]["requested_permissions"]["push"])

        no_force = engine.decide_route(user_text="git push origin main --no-force")
        self.assertEqual(no_force["status"], "needs_policy_decision")
        self.assertFalse(no_force["can_push_by_default"])

        for text in (
            "gh pr create --title test",
            "git commit and gh pr create --title test",
        ):
            with self.subTest(pr_creation=text):
                result = engine.decide_route(user_text=text)
                self.assertEqual(result["status"], "needs_policy_decision")
                self.assertFalse(result["can_commit_by_default"])
                self.assertFalse(result["can_push_by_default"])

    def test_removed_provider_files_do_not_exist(self):
        for relative in (
            "scripts/wuyong_method_route_bridge.py",
            "test/test_external_method_adapter.py",
            f"test/test_{RETIRED_PROVIDER_WORD}_route_contract.py",
            f"test/test_{RETIRED_PROVIDER_WORD}_bridge_contract.py",
            "wuyong-task-wizard/schemas/wuyong-method-invocation.schema.json",
        ):
            with self.subTest(relative=relative):
                self.assertFalse((ROOT / relative).exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
