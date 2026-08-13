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


ROOT = Path(__file__).resolve().parents[1]
RETIRED_PROVIDER_WORD = "super" + "powers"
RETIRED_PROVIDER_DISPLAY = "Super" + "powers"
ROUTE_ENGINE = ROOT / "scripts" / "wuyong_route_engine.py"
ACTIVATION_PARSER = ROOT / "scripts" / "parse_task_wizard_activation.py"
WIZARD_CAPABILITY = ROOT / "wuyong-task-wizard" / "skill.capability.json"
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
        self.assertEqual(route["optimized_for"], ["gpt-5.6-sol", "stronger-successor-models"])
        self.assertEqual(route["weak_model_compatibility"], "best-effort")

    def test_ordinary_task_is_direct_and_has_zero_process_overhead(self):
        route = engine.decide_route(user_text="实现一个小功能")
        self.assertEqual(route["execution_mode"], "direct-execution")
        self.assertFalse(route["workflow_control_required"])
        self.assertFalse(route["task_persistence_required"])
        self.assertEqual(route["runtime_artifacts"], "none")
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
        self.assertEqual(route["execution"]["mode"], "spawn-assistive-by-default")
        self.assertEqual(
            route["execution"]["activation_condition"],
            "at-least-one-useful-parallel-opportunity",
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

    def test_non_trivial_route_discovers_one_useful_opportunity(self):
        discovering = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=True,
        )
        self.assertEqual(discovering["execution"]["mode"], "opportunity-discovery")
        self.assertTrue(
            discovering["execution"]["parallel_opportunity_discovery_required"]
        )
        self.assertEqual(
            discovering["execution"]["fanout_checkpoint"],
            "post-initial-scope-pre-deep-discovery",
        )
        self.assertEqual(
            discovering["execution"]["opportunity_discovery_action"],
            "discover-first-useful-helper-then-spawn",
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
        self.assertEqual(spawn["execution"]["mode"], "spawn-assistive-by-default")
        self.assertTrue(spawn["execution"]["temporary_delegation_allowed"])

        none = engine.decide_route(
            user_text="修复 API pagination bug",
            real_subagent_available=True,
            useful_parallel_opportunities=0,
        )
        self.assertEqual(none["execution"]["mode"], "single-agent-no-useful-opportunity")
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

    def test_explicit_medium_defaults_parallel_but_trivial_stays_single(self):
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
        self.assertEqual(trivial["parallelization_preference"], "single-agent")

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
        self.assertEqual(route["execution"]["mode"], "spawn-assistive-by-default")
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
        self.assertTrue(commit_only["can_commit_by_default"])
        self.assertFalse(commit_only["can_push_by_default"])

        push_only = engine.decide_route(
            user_text="只 git push，不要 git commit"
        )
        self.assertFalse(push_only["can_commit_by_default"])
        self.assertTrue(push_only["can_push_by_default"])

        no_gate = engine.decide_route(task_intent="publish.push")
        self.assertEqual(no_gate["status"], "needs-instruction-analysis")

        gated = engine.decide_route(
            task_intent="publish.push",
            publish_authorized=True,
        )
        self.assertTrue(gated["can_commit_by_default"])
        self.assertTrue(gated["can_push_by_default"])

        for text in (
            "git push --force origin main",
            "git push origin main --force",
            "git push origin main -f",
            "git push origin --force-with-lease main",
            "git push -uf origin main",
            "git push origin +main:main",
        ):
            with self.subTest(force_push=text):
                force = engine.decide_route(
                    user_text=text,
                    publish_authorized=True,
                )
                self.assertEqual(force["status"], "block")
                self.assertFalse(force["can_push_by_default"])
                self.assertFalse(force["git_write_authorization"]["force_push"])

        ordinary = engine.decide_route(user_text="git push origin main")
        self.assertEqual(ordinary["status"], "ok")
        self.assertTrue(ordinary["can_push_by_default"])

        no_force = engine.decide_route(user_text="git push origin main --no-force")
        self.assertEqual(no_force["status"], "ok")
        self.assertTrue(no_force["can_push_by_default"])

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
