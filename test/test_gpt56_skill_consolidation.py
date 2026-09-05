#!/usr/bin/env python3
"""Integration contract for the GPT-5.6 skill consolidation.

This suite deliberately tests the active topology and deterministic boundaries.
Deep Scope, Verification, Workflow and snapshot behavior remains exercised by
their canonical suites; this file also verifies that those suites stay wired
into the repository check plan after methodology-only tests are retired.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import json
import re
import unittest
from pathlib import Path
from types import ModuleType


ROOT = Path(__file__).resolve().parents[1]
WIZARD_ROOT = ROOT / "wuyong-task-wizard"

PROVIDER_BRANDS = {"graphify", "code-review-graph", "codegraph", "archify"}


def canonical_public_skill_names() -> set[str]:
    """Discover the public contract from root-level canonical manifests."""

    names: set[str] = set()
    for skill_root in sorted(ROOT.glob("wuyong-*")):
        if not skill_root.is_dir() or not (skill_root / "SKILL.md").is_file():
            continue
        required = (skill_root / "VERSION", skill_root / "skill.capability.json")
        if not all(path.is_file() for path in required):
            raise AssertionError(f"{skill_root.name}: incomplete public Skill manifest")
        capability = json.loads(required[1].read_text(encoding="utf-8"))
        invocation = capability.get("invocation")
        if not isinstance(invocation, dict):
            raise AssertionError(f"{skill_root.name}: missing invocation metadata")
        if invocation.get("user_entry") is not True or invocation.get("internal_only") is not False:
            raise AssertionError(f"{skill_root.name}: invalid public invocation metadata")
        names.add(skill_root.name)
    return names


PUBLIC_SKILLS = canonical_public_skill_names()
REGISTERED_MODULES = {
    "wuyong-artifact-provenance",
    "wuyong-chrome-access",
    "wuyong-diagram-designer",
    "wuyong-policy-enforcer",
    "wuyong-skill-maintenance",
    "wuyong-task-context",
    "wuyong-task-init",
    "wuyong-verification-gate",
}
LEGACY_ALIASES = {
    "wuyong-habit-ultra": {
        "execution_preference": "parallel-independent",
        "parallelize_only_independent_work": True,
    },
    "wuyong-habit-full": {
        "execution_preference": "managed-when-needed",
        "parallelize_only_independent_work": False,
    },
    "wuyong-habit-lite": {
        "execution_preference": "direct",
        "parallelize_only_independent_work": False,
    },
    "wuyong-loop-task": {
        "requested_modifiers": ["bounded-recovery"],
        "runtime": "wuyong-workflow-runtime",
        "runtime_admission_required": True,
    },
}
REMOVED_PUBLIC_SKILLS = {
    "wuyong-check-version",
    "wuyong-habit-ultra",
    "wuyong-loop-task",
}
REMOVED_MODULES = {
    "wuyong-ci-adapter",
    "wuyong-closeout-sync",
    "wuyong-codereview",
    "wuyong-context-budgeter",
    "wuyong-correction-memory",
    "wuyong-environment-doctor",
    "wuyong-evidence-guardian",
    "wuyong-external-reference-intake",
    "wuyong-frontend-business-map",
    "wuyong-habit",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-hmex-intake",
    "wuyong-interface-designer",
    "wuyong-knowledge-distiller",
    "wuyong-knowledge-router",
    "wuyong-operation-guardrails",
    "wuyong-runtime-execution",
    "wuyong-runtime-foundation",
    "wuyong-runtime-trace",
    "wuyong-skill-auditor",
    "wuyong-slice-contract",
    "wuyong-task-playdown",
    "wuyong-testcase-normalizer",
    "wuyong-vertical-slice-planner",
}


def load_module(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def public_skill_registry() -> dict[str, object]:
    text = (ROOT / "wuyong-skill-versions.md").read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match is None:
        raise AssertionError("wuyong-skill-versions.md has no fenced JSON registry")
    registry = json.loads(match.group(1))
    if not isinstance(registry, dict):
        raise AssertionError("public Skill registry must be an object")
    return registry


def skill_registry_rows() -> list[dict[str, object]]:
    rows = public_skill_registry().get("skills")
    if not isinstance(rows, list) or not all(isinstance(item, dict) for item in rows):
        raise AssertionError("public Skill registry rows must be objects")
    return rows


def skill_registry_names() -> set[str]:
    return {str(item.get("name") or "") for item in skill_registry_rows()}


def generated_public_skill_names(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    match = re.search(
        r"<!-- BEGIN GENERATED: public-capabilities -->(.*?)"
        r"<!-- END GENERATED: public-capabilities -->",
        text,
        re.DOTALL,
    )
    if match is None:
        raise AssertionError(f"{path.name}: missing generated public-capabilities region")
    return set(re.findall(r"\|\s*`(wuyong-[a-z0-9-]+)`\s*\|", match.group(1)))


def test_method_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    }


class Gpt56SkillConsolidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.route_engine = load_module(
            ROOT / "scripts" / "wuyong_route_engine.py", "gpt56_route_engine"
        )
        cls.loader = load_module(
            WIZARD_ROOT / "scripts" / "internal_module_loader.py",
            "gpt56_internal_module_loader",
        )
        cls.activation = load_module(
            ROOT / "scripts" / "parse_task_wizard_activation.py",
            "gpt56_activation_parser",
        )

    def test_ordinary_direct_execution_has_zero_module_and_persistence_cost(self) -> None:
        self.assertNotIn(
            "repository_root", inspect.signature(self.route_engine.decide_route).parameters
        )
        result = self.route_engine.decide_route(
            user_text="修改一个文件中的错字并运行真实验证",
            task_intent="direct-task",
        )
        self.assertEqual(result["execution_mode"], "direct-execution")
        self.assertFalse(result["workflow_control_required"])
        self.assertFalse(result["task_persistence_required"])
        self.assertEqual(result["runtime_artifacts"], "none")
        self.assertEqual(result["startup_references_loaded"], 0)
        self.assertEqual(result["required_route_skills"], [])
        self.assertEqual(result["optional_modules"], [])
        self.assertIsNone(result.get("task_id"))

        loaded = self.loader.command_route(WIZARD_ROOT, "direct-task")
        self.assertEqual(loaded["status"], "PASS")
        self.assertEqual(loaded["loaded_module_count"], 0)
        self.assertEqual(loaded["module_bodies_loaded"], 0)
        self.assertEqual(loaded["records"], [])

    def test_legacy_aliases_only_normalize_and_load_nothing(self) -> None:
        for alias, expected in LEGACY_ALIASES.items():
            with self.subTest(alias=alias):
                result = self.activation.parse_activation_text(f"${alias}")
                self.assertEqual(result["canonical_entry"], "wuyong-task-wizard")
                self.assertEqual(result["legacy_aliases"], [alias])
                self.assertEqual(result["normalization_status"], "legacy-normalized")
                self.assertFalse(result["runtime_artifact_created"])
                records = result["normalization_records"]
                self.assertEqual(len(records), 1)
                self.assertEqual(records[0]["loaded_components"], [])
                self.assertEqual(
                    records[0]["normalization_target"], "wuyong-task-wizard"
                )
                for key, value in expected.items():
                    self.assertEqual(result[key], value)

        for name in REMOVED_PUBLIC_SKILLS:
            self.assertFalse((ROOT / name).exists(), name)
        for name in {"wuyong-habit", "wuyong-habit-full", "wuyong-habit-lite"}:
            self.assertFalse((WIZARD_ROOT / "internal-modules" / name).exists(), name)

    def test_public_and_internal_registries_match_the_minimal_topology(self) -> None:
        registry = public_skill_registry()
        registry_rows = skill_registry_rows()
        registry_names = [str(item.get("name") or "") for item in registry_rows]
        self.assertEqual(len(registry_names), len(set(registry_names)))
        self.assertEqual(set(registry_names), PUBLIC_SKILLS)
        self.assertEqual(registry.get("installable_skill_count"), len(PUBLIC_SKILLS))
        self.assertEqual(registry.get("public_entry"), "wuyong-task-wizard")
        self.assertIn("wuyong-code-review", PUBLIC_SKILLS)
        self.assertIn("wuyong-task-wizard", PUBLIC_SKILLS)
        self.assertFalse(PROVIDER_BRANDS & PUBLIC_SKILLS)

        public_dirs = {
            path.name
            for path in ROOT.glob("wuyong-*")
            if path.is_dir() and (path / "SKILL.md").is_file()
        }
        self.assertEqual(public_dirs, PUBLIC_SKILLS)
        for name in PUBLIC_SKILLS:
            with self.subTest(skill=name):
                skill_root = ROOT / name
                for required in ("SKILL.md", "VERSION", "skill.capability.json"):
                    self.assertTrue((skill_root / required).is_file(), f"{name}/{required}")
                capability = load_json(skill_root / "skill.capability.json")
                invocation = capability["invocation"]
                self.assertTrue(invocation["user_entry"])
                self.assertFalse(invocation["internal_only"])
                self.assertEqual(
                    capability["skill"]["discoverable"],
                    invocation["model_discoverable"],
                )
                self.assertFalse(capability["routing"]["public_menu_visible"])

        context_pointers = load_json(ROOT / "registry" / "context-pointers.json")
        self.assertEqual(set(context_pointers.get("skills", {})), PUBLIC_SKILLS)
        for projection in (ROOT / "README.md", ROOT / "WUYONG_SKILL_CLUSTER.md"):
            self.assertEqual(generated_public_skill_names(projection), PUBLIC_SKILLS)
        project_map = (ROOT / "docs" / "project-map" / "README.md").read_text(
            encoding="utf-8"
        )
        count_match = re.search(r"^installable_skill_count:\s*(\d+)\s*$", project_map, re.MULTILINE)
        self.assertIsNotNone(count_match)
        self.assertEqual(int(count_match.group(1)), len(PUBLIC_SKILLS))

        registry = load_json(WIZARD_ROOT / "internal-modules" / "registry.json")
        registered = {
            str(item["module_id"])
            for item in registry["modules"]
            if isinstance(item, dict)
        }
        self.assertEqual(registered, REGISTERED_MODULES)
        self.assertEqual(registry["internal_module_count"], len(REGISTERED_MODULES))
        module_dirs = {
            path.name
            for path in (WIZARD_ROOT / "internal-modules").iterdir()
            if path.is_dir() and (path / "MODULE.md").is_file()
        }
        self.assertEqual(module_dirs, REGISTERED_MODULES)
        self.assertFalse(registered & REMOVED_MODULES)
        for removed_module in REMOVED_MODULES:
            self.assertFalse(
                (WIZARD_ROOT / "internal-modules" / removed_module).exists(),
                removed_module,
            )

    def test_consolidation_reports_trace_deleted_root_logic_components(self) -> None:
        report_root = ROOT / "reports" / "gpt-5.6-skill-consolidation"
        audit = load_json(report_root / "component-audit.json")
        metrics = load_json(report_root / "before-after-metrics.json")

        components = audit["components"]
        self.assertEqual(len(components), 78)
        decision_counts = {
            decision: sum(1 for item in components if item.get("decision") == decision)
            for decision in ("delete", "merge", "retain", "retain_as_script_only")
        }
        self.assertEqual(
            decision_counts,
            {"delete": 24, "merge": 27, "retain": 18, "retain_as_script_only": 9},
        )
        self.assertEqual(metrics["component_audit_count"], 78)
        self.assertEqual(metrics["component_audit_decision_counts"], decision_counts)
        self.assertEqual(metrics["selftests_removed_or_merged"], 30)

        deleted_root_logic = {
            "scripts/communication_artifact_gate.py": "merge",
            "scripts/context_intelligence_runtime.py": "merge",
            "scripts/habit_closeout_contract.py": "delete",
            "scripts/habit_concurrency.py": "merge",
            "scripts/habit_full_load_gate.py": "delete",
            "scripts/habit_gate.py": "merge",
            "scripts/habit_runtime_registry.py": "delete",
            "scripts/habit_subagent_reattach_gate.py": "merge",
            "scripts/render_prompt_pack.py": "delete",
            "scripts/session_renewal_gate.py": "merge",
            "scripts/sync_codex_prompts.py": "delete",
            "scripts/token_savings_closeout_gate.py": "delete",
            "scripts/validate_profile.py": "delete",
            "scripts/wizard_task_queue.py": "delete",
            "scripts/wuyong_task_wizard.py": "delete",
        }
        rows_by_component = {
            str(item.get("component")): item
            for item in components
            if isinstance(item, dict)
        }
        for path, decision in deleted_root_logic.items():
            with self.subTest(component=path):
                self.assertIn(path, rows_by_component)
                self.assertEqual(rows_by_component[path]["decision"], decision)
                self.assertTrue(rows_by_component[path]["has_deterministic_script"])
                self.assertFalse((ROOT / path).exists())

        dispatcher_path = "wuyong-workflow-runtime/scripts/autonomous_dispatcher.py"
        dispatcher_row = rows_by_component[dispatcher_path]
        self.assertEqual(dispatcher_row["decision"], "merge")
        self.assertEqual(dispatcher_row["target_component"], "wuyong-workflow-runtime")
        self.assertTrue(dispatcher_row["has_deterministic_script"])
        for retired_path in (
            dispatcher_path,
            "test/test_autonomous_dispatcher.py",
            "test/autonomous_runner_fixture.py",
        ):
            self.assertFalse((ROOT / retired_path).exists(), retired_path)

        shared_memory_path = (
            "wuyong-task-wizard/internal-modules/wuyong-task-context/"
            "scripts/shared_memory_tool.py"
        )
        shared_memory_row = rows_by_component[shared_memory_path]
        self.assertEqual(shared_memory_row["decision"], "merge")
        self.assertEqual(
            shared_memory_row["target_component"],
            "wuyong-task-context + wuyong-artifact-provenance",
        )
        self.assertTrue(shared_memory_row["has_deterministic_script"])
        self.assertTrue(shared_memory_row["has_persistence_value"])
        for retired_path in (
            shared_memory_path,
            "scripts/run_shared_memory_selftest.py",
            "templates/shared-memory",
        ):
            self.assertFalse((ROOT / retired_path).exists(), retired_path)

        habit_row = rows_by_component["wuyong-habit"]
        self.assertTrue(habit_row["has_deterministic_script"])
        self.assertTrue(habit_row["has_persistence_value"])
        self.assertTrue(habit_row["has_external_adapter_value"])
        closeout_row = rows_by_component["wuyong-closeout-sync"]
        self.assertFalse(closeout_row["model_native_reasoning_only"])
        self.assertTrue(closeout_row["has_deterministic_script"])
        self.assertTrue(closeout_row["has_persistence_value"])
        self.assertTrue(rows_by_component["prompt-packs"]["has_deterministic_script"])
        self.assertTrue(rows_by_component["profiles"]["has_deterministic_script"])
        retired_prompt_rows = [
            item
            for item in components
            if item.get("component") == "someprompt/disabletui.md"
        ]
        self.assertEqual(len(retired_prompt_rows), 1)
        self.assertEqual(retired_prompt_rows[0]["decision"], "delete")
        self.assertFalse((ROOT / "someprompt" / "disabletui.md").exists())
        shim_rows = [
            item
            for item in components
            if item.get("component") == "scripts/habit_agent_cleanup_gate.py"
        ]
        self.assertEqual(len(shim_rows), 1)
        self.assertEqual(shim_rows[0]["decision"], "retain_as_script_only")
        self.assertTrue(shim_rows[0]["has_deterministic_script"])
        self.assertTrue(shim_rows[0]["has_persistence_value"])
        self.assertTrue(shim_rows[0]["has_security_value"])
        self.assertFalse(shim_rows[0]["has_external_adapter_value"])
        self.assertIn("codexmgr/", shim_rows[0]["referenced_by"][0])
        self.assertEqual(
            audit["proposed_target"]["unregistered_compatibility_scripts"],
            ["scripts/habit_agent_cleanup_gate.py"],
        )

        prompt_sync_row = rows_by_component["scripts/sync_codex_prompts.py"]
        self.assertEqual(prompt_sync_row["decision"], "delete")
        self.assertIn(
            "docs/slash-commands", prompt_sync_row["install_or_registry_impact"]
        )
        self.assertFalse((ROOT / "docs" / "slash-commands").exists())
        self.assertFalse((ROOT / "scripts" / "sync_codex_prompts.py").exists())
        self.assertFalse(
            (ROOT / "scripts" / "run_sync_codex_prompts_selftest.py").exists()
        )

        shim = ROOT / "scripts" / "habit_agent_cleanup_gate.py"
        shim_source = shim.with_suffix(".py.source")
        retired_shim_runner = ROOT / "scripts" / "run_habit_agent_cleanup_gate_selftest.py"
        self.assertTrue(shim.exists())
        self.assertFalse(shim_source.exists())
        self.assertFalse(retired_shim_runner.exists())

        active_route_surfaces = (
            WIZARD_ROOT / "SKILL.md",
            WIZARD_ROOT / "scripts" / "internal_module_loader.py",
            WIZARD_ROOT / "scripts" / "parse_task_wizard_activation.py",
            WIZARD_ROOT / "internal-modules" / "registry.json",
            WIZARD_ROOT / "internal-modules" / "legacy-invocation-map.json",
            ROOT / "scripts" / "wuyong_route_engine.py",
            ROOT / "scripts" / "parse_task_wizard_activation.py",
            ROOT / "wuyong-skill-versions.md",
            ROOT / "registry" / "wuyong-skill-capabilities.json",
            ROOT / "install.ps1",
            ROOT / "install.sh",
        )
        for active_route_surface in active_route_surfaces:
            self.assertNotIn(
                "habit_agent_cleanup_gate",
                active_route_surface.read_text(encoding="utf-8-sig"),
                str(active_route_surface),
            )

        internal_registry = load_json(
            WIZARD_ROOT / "internal-modules" / "registry.json"
        )
        script_roots = [ROOT / name for name in PUBLIC_SKILLS]
        script_roots.extend(
            ROOT / str(item["path"])
            for item in internal_registry["modules"]
            if isinstance(item, dict)
        )
        script_roots.append(WIZARD_ROOT / "internal-runtime")
        retained_scripts = {
            path.resolve()
            for root in script_roots
            for path in root.rglob("*")
            if path.is_file()
            and path.suffix.lower() in {".py", ".ps1", ".sh"}
            and "__pycache__" not in path.parts
        }
        retained_scripts.update(
            (ROOT / path).resolve()
            for path in audit["proposed_target"]["unregistered_compatibility_scripts"]
            if (ROOT / path).is_file()
        )
        self.assertTrue(retained_scripts)
        self.assertFalse(
            any("decision-gate" in path.parts for path in retained_scripts)
        )
        self.assertFalse(
            any(
                retired in path.parts
                for path in retained_scripts
                for retired in REMOVED_PUBLIC_SKILLS | REMOVED_MODULES
            )
        )

        generated_at = str(metrics["generated_at"])
        self.assertRegex(generated_at, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        metrics_markdown = (report_root / "before-after-metrics.md").read_text(
            encoding="utf-8"
        )
        audit_markdown = (report_root / "component-audit.md").read_text(
            encoding="utf-8"
        )
        self.assertEqual(metrics_markdown.count(generated_at), 2)
        self.assertIn("78 audited components", audit_markdown)
        self.assertIn("scripts/habit_agent_cleanup_gate.py", audit_markdown)
        self.assertIn("| script | retain as script only |", audit_markdown)

    def test_registry_capability_and_installer_have_no_retired_public_entries(self) -> None:
        active_files = (
            ROOT / "wuyong-skill-versions.md",
            ROOT / "registry" / "wuyong-skill-capabilities.json",
            ROOT / "install.ps1",
            ROOT / "install.sh",
        )
        for path in active_files:
            text = path.read_text(encoding="utf-8-sig")
            for retired in REMOVED_PUBLIC_SKILLS:
                with self.subTest(path=path.name, retired=retired):
                    self.assertNotIn(retired, text)

        capabilities = load_json(ROOT / "registry" / "wuyong-skill-capabilities.json")
        capability_names = [
            str(item.get("name") or "")
            for item in capabilities["skills"]
            if isinstance(item, dict)
        ]
        self.assertEqual(len(capability_names), len(set(capability_names)))
        self.assertEqual(set(capability_names), PUBLIC_SKILLS)
        self.assertFalse(PROVIDER_BRANDS & set(capability_names))

    def test_legacy_compatibility_is_centralized_and_telemetry_free(self) -> None:
        legacy_path = WIZARD_ROOT / "internal-modules" / "legacy-invocation-map.json"
        legacy = load_json(legacy_path)
        aliases = legacy.get("legacy_aliases", legacy)
        self.assertTrue(isinstance(aliases, dict))
        self.assertTrue(set(LEGACY_ALIASES) <= set(aliases))
        rendered = json.dumps(legacy, ensure_ascii=False).casefold()
        self.assertIn("telemetry", rendered)
        self.assertIn("none", rendered)
        self.assertRegex(rendered, r"2026-12-31|removal|deprecat")

    def test_retired_task_wizard_fixture_tree_is_absent_and_unwired(self) -> None:
        self.assertFalse((ROOT / "selftests" / "task-wizard").exists())
        runner_source = (ROOT / "scripts" / "run_task_wizard_selftest.py").read_text(
            encoding="utf-8-sig"
        ).replace("\\", "/")
        for marker in (
            "selftests/task-wizard",
            "task-wizard/fixtures",
            "task-wizard/expected",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, runner_source)

    def test_code_map_review_context_has_one_verification_owner(self) -> None:
        code_map_root = ROOT / "wuyong-code-map"
        reference_paths = (
            code_map_root / "references" / "代码地图总体架构.md",
            code_map_root / "references" / "代码评审集成.md",
            code_map_root / "references" / "扫描阶段.md",
        )
        rendered = "\n".join(
            path.read_text(encoding="utf-8-sig") for path in reference_paths
        )
        self.assertNotIn("代码评审 skill", rendered)
        self.assertNotIn("codereview", rendered.casefold())
        for marker in (
            "wuyong-verification-gate",
            "source/test mapping",
            "impact",
            "evidence",
            "not_provided",
            "unavailable",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, rendered)

        integration = reference_paths[1].read_text(encoding="utf-8-sig")
        for retired_heading in (
            "## 标准流程",
            "## 高风险对象",
            "## 评审报告应包含",
            "## Advisory Verdict",
            "## CONFIRMED 条件",
        ):
            with self.subTest(retired_heading=retired_heading):
                self.assertNotIn(retired_heading, integration)

        verification_contract = (
            WIZARD_ROOT
            / "internal-modules"
            / "wuyong-verification-gate"
            / "MODULE.md"
        )
        self.assertTrue(verification_contract.is_file())
        skill_text = (code_map_root / "SKILL.md").read_text(encoding="utf-8-sig")
        self.assertIn(
            "../wuyong-task-wizard/internal-modules/wuyong-verification-gate/MODULE.md",
            skill_text,
        )

    def test_active_entrypoints_do_not_restore_retired_lifecycles(self) -> None:
        route_source = (ROOT / "scripts" / "wuyong_route_engine.py").read_text(
            encoding="utf-8-sig"
        )
        for marker in (
            "playdown-plan-slice",
            "vertical-slice",
            "route_slice_template",
            "required_contract_fields",
            "forbidden_by_default",
            "execution_decision",
            "worktree_authorized",
        ):
            self.assertNotIn(marker, route_source)

        parser_source = (
            ROOT / "scripts" / "parse_task_wizard_activation.py"
        ).read_text(encoding="utf-8-sig")
        for marker in (
            "yongcodex_task_no",
            "aiskill_task_no",
            "open_task_queue",
            "requested_habit_profile",
        ):
            self.assertNotIn(marker, parser_source)

        task_context_tool = (
            WIZARD_ROOT
            / "internal-modules"
            / "wuyong-task-context"
            / "scripts"
            / "tool.py"
        ).read_text(encoding="utf-8-sig")
        for marker in (
            "global_task_no",
            "allocate_task_no",
            "open_task_queue",
            "release-lease",
            "delete-task",
            "restore-task",
        ):
            self.assertNotIn(marker, task_context_tool)
        self.assertIn("init-project-runtime-roots", task_context_tool)

    def test_managed_runtime_limits_and_deterministic_suites_are_preserved(self) -> None:
        loop_methods = test_method_names(ROOT / "test" / "test_autonomous_loop_runtime.py")
        expected_loop_methods = {
            "test_default_policy_uses_soft_recovery_signals",
            "test_final_goal_auto_admits_only_when_all_gates_are_satisfied",
            "test_same_failure_three_times_requests_new_hypothesis_without_stopping",
            "test_two_rounds_without_progress_requests_replan_without_stopping",
            "test_iteration_threshold_is_advisory_but_user_budget_is_hard",
            "test_progressing_local_recovery_can_continue_past_ten_iterations",
            "test_non_idempotent_timeout_becomes_unknown_and_is_not_replayed",
            "test_failure_fingerprint_ignores_timestamps_and_artifact_paths",
            "test_state_persistence_is_artifact_bounded_atomic_and_hash_checked",
        }
        self.assertTrue(expected_loop_methods <= loop_methods)

        bridge_methods = test_method_names(
            ROOT / "test" / "test_autonomous_workflow_bridge.py"
        )
        self.assertIn(
            "test_unknown_outcome_requires_reconciliation_before_replay",
            bridge_methods,
        )

        foundation_test = (
            WIZARD_ROOT
            / "internal-runtime"
            / "foundation"
            / "selftests"
            / "test_runtime_contract.py"
        )
        foundation_source = foundation_test.read_text(encoding="utf-8-sig")
        self.assertIn("path_conflict", foundation_source)
        self.assertIn("test_work_unit_contract_dependency_and_path_conflict", foundation_source)

        workflow_sources = "\n".join(
            path.read_text(encoding="utf-8-sig", errors="replace")
            for path in (ROOT / "wuyong-workflow-runtime").rglob("*.py")
        )
        for marker in ("max_iterations", "same_failure_limit", "no_progress_limit"):
            self.assertIn(marker, workflow_sources)

    def test_scope_and_verification_suites_remain_registered(self) -> None:
        scope_readme = (
            WIZARD_ROOT / "internal-runtime" / "scope-lock" / "README.md"
        ).read_text(encoding="utf-8")
        for marker in (
            "authoritative baseline",
            "expected_write_paths",
            "expected_write_roots",
            "no_touch",
            "actual_changed_files",
            "Caller claim",
            "required_support",
            "unrelated_change",
        ):
            self.assertIn(marker, scope_readme)
        for retired_marker in (
            "authorize-dirty-waiver",
            "authorize-path",
            "authorize-expansion",
            "same-process live audit",
        ):
            self.assertNotIn(retired_marker, scope_readme)

        verification = (
            WIZARD_ROOT
            / "internal-modules"
            / "wuyong-verification-gate"
            / "module.capability.json"
        ).read_text(encoding="utf-8")
        for marker in (
            "missing oracle",
            "output truncation",
            "waived_by_user",
            "Acceptance",
            "Changed Files",
            "high-risk review",
        ):
            self.assertIn(marker, verification)

        check_plan = (ROOT / "scripts" / "run_all_checks.py").read_text(
            encoding="utf-8-sig"
        )
        for command in (
            "run_wizard_scope_lock_selftest.py",
            "run_verification_gate_selftest.py",
            "VERIFICATION_GATE_SELFTEST",
            "wuyong-artifact-provenance",
            "wuyong-policy-enforcer",
            "run_workflow_runtime_selftest.py",
            "run_task_context_selftest.py",
            "run_code_map_selftest.py",
            "run_business_map_function_contract_selftest.py",
            "DIAGRAM_DESIGNER_SELFTEST",
            "test_check_version_skill.py",
            "run_gpt56_skill_consolidation_selftest.py",
        ):
            self.assertIn(command, check_plan)
        for retired_command in (
            "run_habit_subagent_reattach_gate_selftest.py",
            "run_habit_agent_cleanup_gate_selftest.py",
            "run_habit_closeout_contract_selftest.py",
            "run_supervisor_gate_protocol_selftest.py",
            "run_supervisor_control_plane_selftest.py",
            "run_supervisor_daemon_lite_selftest.py",
            "run_supervisor_result_ingest_selftest.py",
            "run_supervisor_profile_selftest.py",
            "run_supervisor_safety_selftest.py",
            "run_frontend_business_map_selftest.py",
            "run_codereview_selftest.py",
            "run_closeout_sync_selftest.py",
            "run_context_budgeter_selftest.py",
            "run_runtime_trace_context_events_selftest.py",
            "run_context_correction_proposal_selftest.py",
            "run_self_improving_selftest.py",
            "render_prompt_pack.py",
            "run_prompt_pack_selftest.py",
            "run_profile_selftest.py",
            "run_session_summary_selftest.py",
            "run_task_context_unique_id_selftest.py",
            "run_delegation_retirement_contract_selftest.py",
            "run_agent_friendly_project_starter_selftest.py",
            "codexmgr/scripts/codexmgr_delegation_contract_selftest.py",
            "sync_codex_prompts.py",
            "run_sync_codex_prompts_selftest.py",
            "run_shared_memory_selftest.py",
        ):
            self.assertNotIn(retired_command, check_plan)
        check_plan_source = (ROOT / "scripts" / "run_all_checks.py.source").read_text(
            encoding="utf-8-sig"
        )
        self.assertNotIn("run_shared_memory_selftest.py", check_plan_source)

    def test_posix_and_windows_secure_snapshot_contracts_are_consistent(self) -> None:
        task_context_capability = load_json(
            WIZARD_ROOT
            / "internal-modules"
            / "wuyong-task-context"
            / "module.capability.json"
        )
        required_files = set(task_context_capability["validation"]["required_files"])
        self.assertIn(
            "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/windows_snapshot_storage.py",
            required_files,
        )
        snapshot_methods = test_method_names(
            ROOT / "test" / "test_project_context_snapshot.py"
        )
        for method in (
            "test_save_uses_atomic_replace_and_retains_one_snapshot",
            "test_windows_concurrent_cas_update_commits_exactly_one_snapshot",
            "test_windows_verified_parent_ignores_cached_path_for_list_and_replace",
            "test_windows_named_mutex_serializes_another_process",
            "test_symlink_escape_is_rejected",
        ):
            self.assertIn(method, snapshot_methods)

        active_resume_text = "\n".join(
            (ROOT / relative).read_text(encoding="utf-8")
            for relative in (
                "wuyong-task-resume/README.md",
                "wuyong-task-resume/SKILL.md",
                "wuyong-task-resume/skill.capability.json",
            )
        )
        for marker in (
            "POSIX",
            "Windows",
            "verified-parent",
            "reparse",
            "named mutex",
            "atomic replace",
        ):
            self.assertIn(marker, active_resume_text)
        self.assertNotRegex(
            active_resume_text,
            r"Windows[^\n]{0,80}(?:必须|must)[^\n]{0,80}unsupported secure snapshot platform",
        )


if __name__ == "__main__":
    unittest.main()
