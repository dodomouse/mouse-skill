#!/usr/bin/env python3
"""Contracts for the strong-model Wizard core."""

from __future__ import annotations

import importlib.util
import json
import sys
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
            "eligible-opportunity-or-explicit-request",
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
        self.assertFalse(route["direct_temporary_delegation"])
        self.assertTrue(route["execution"]["parallel_opportunity_discovery_required"])

    def test_non_trivial_route_discovers_one_useful_opportunity(self):
        discovering = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=True,
        )
        self.assertEqual(discovering["execution"]["mode"], "single-agent")
        self.assertFalse(discovering["execution"]["host_action_required"])
        self.assertEqual(discovering["execution"]["requested_helper_count"], 0)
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
        self.assertEqual(none["execution"]["mode"], "single-agent")
        self.assertEqual(none["execution"]["requested_helper_count"], 0)
        self.assertFalse(none["execution"]["temporary_delegation_eligible"])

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
