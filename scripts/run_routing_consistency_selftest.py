#!/usr/bin/env python3
"""Check consolidated Wizard routing against executable registries."""

from __future__ import annotations

import argparse
import importlib.machinery
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wuyong_skill_sets import (  # noqa: E402
    DISCOVERABLE_SKILLS as LEGACY_PUBLIC_INSTALLABLE_SKILLS,
    INTERNAL_MODULES,
)
LEGACY_ALIASES = {
    "wuyong-habit-ultra",
    "wuyong-habit-full",
    "wuyong-habit-lite",
    "wuyong-loop-task",
}
RETIRED_CONTROL_COMPONENTS = {
    "wuyong-operation-guardrails",
    "wuyong-ci-adapter",
    "wuyong-codereview",
    "wuyong-closeout-sync",
    "wuyong-context-budgeter",
    "wuyong-evidence-guardian",
    "wuyong-runtime-trace",
    "wuyong-task-playdown",
    "wuyong-slice-contract",
}


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def canonical_public_installable_skills(root: Path) -> set[str]:
    text = (root / "wuyong-skill-versions.md").read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match is None:
        raise ValueError("wuyong-skill-versions.md missing fenced JSON registry")
    registry = json.loads(match.group(1))
    rows = registry.get("skills")
    if (
        registry.get("registry_scope") != "public_installable_skills"
        or not isinstance(rows, list)
    ):
        raise ValueError("public/installable skill registry contract is invalid")
    names = {
        str(item.get("name") or "")
        for item in rows
        if isinstance(item, dict)
    }
    if "" in names or len(names) != len(rows):
        raise ValueError("public/installable skill names must be non-empty and unique")
    if registry.get("installable_skill_count") != len(names):
        raise ValueError("installable_skill_count does not match canonical rows")
    return names


def load_module(path: Path, name: str) -> ModuleType:
    if path.suffix == ".source":
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
    else:
        spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_selftest(root: Path = ROOT) -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    wizard = root / "wuyong-task-wizard"
    registry_path = wizard / "internal-modules" / "registry.json"
    legacy_path = wizard / "internal-modules" / "legacy-invocation-map.json"
    root_parser = root / "scripts" / "parse_task_wizard_activation.py"
    packaged_parser = wizard / "scripts" / "parse_task_wizard_activation.py"
    root_route_source = root / "scripts" / "wuyong_route_engine.py.source"
    packaged_route_engine = wizard / "scripts" / "wuyong_route_engine.py"
    module_loader_path = wizard / "scripts" / "internal_module_loader.py"
    module_loader_source = wizard / "scripts" / "internal_module_loader.py.source"
    runtime_sync_source = root / "scripts" / "sync_wizard_routing_runtime.py.source"
    runtime_sync_selftest_source = (
        root / "scripts" / "run_wizard_routing_runtime_sync_selftest.py.source"
    )
    session_store_source = (
        wizard / "internal-runtime" / "session-store" / "wizard_session_store.py.source"
    )
    session_store_runtime = (
        wizard / "internal-runtime" / "session-store" / "wizard_session_store.py"
    )
    session_store_selftest = (
        wizard / "internal-runtime" / "session-store" / "selftest.py.source"
    )
    wizard_selftest_source = root / "scripts" / "run_task_wizard_selftest.py.source"
    wizard_selftest_runtime = root / "scripts" / "run_task_wizard_selftest.py"
    required = (
        wizard / "SKILL.md",
        registry_path,
        legacy_path,
        root_parser,
        packaged_parser,
        root / "scripts" / "wuyong_route_engine.py",
        root_route_source,
        packaged_route_engine,
        module_loader_path,
        module_loader_source,
        runtime_sync_source,
        runtime_sync_selftest_source,
        session_store_source,
        session_store_runtime,
        session_store_selftest,
        wizard_selftest_source,
        wizard_selftest_runtime,
    )
    for path in required:
        if not path.is_file():
            problems.append(f"missing routing source: {path.relative_to(root).as_posix()}")
    if problems:
        return {"status": "FAIL", "problems": problems, "warnings": warnings}

    try:
        public_installable_skills = canonical_public_installable_skills(root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        problems.append(str(exc))
        public_installable_skills = set()
    if set(LEGACY_PUBLIC_INSTALLABLE_SKILLS) != public_installable_skills:
        problems.append(
            "legacy public/installable projection mismatch: "
            f"expected={sorted(public_installable_skills)}, "
            f"actual={sorted(LEGACY_PUBLIC_INSTALLABLE_SKILLS)}"
        )
    registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    modules = {
        item.get("module_id"): item
        for item in registry.get("modules", [])
        if isinstance(item, dict)
    }
    registry_routes = {
        module_id: set(record.get("routes", []))
        for module_id, record in modules.items()
    }
    if set(INTERNAL_MODULES) != set(modules):
        problems.append(
            "internal module projection differs from registry: "
            f"projection={sorted(INTERNAL_MODULES)}, registry={sorted(modules)}"
        )
    if registry.get("internal_module_count") != len(modules):
        problems.append("internal_module_count does not match consolidated registry")
    for module_id, expected_routes in registry_routes.items():
        record = modules.get(module_id)
        if record is None:
            problems.append(f"missing internal module: {module_id}")
            continue
        if set(record.get("routes", [])) != expected_routes:
            problems.append(f"{module_id}: route set mismatch")
        if record.get("public_discoverable") is not False:
            problems.append(f"{module_id}: internal module became publicly discoverable")
        for key in ("path", "entry", "capability"):
            relative = record.get(key)
            if not isinstance(relative, str) or not (root / relative).exists():
                problems.append(f"{module_id}: invalid {key}")

    retired = (LEGACY_ALIASES | RETIRED_CONTROL_COMPONENTS) & (
        set(LEGACY_PUBLIC_INSTALLABLE_SKILLS) | set(INTERNAL_MODULES)
    )
    if retired:
        problems.append(f"retired components remain routable: {sorted(retired)}")

    legacy = json.loads(legacy_path.read_text(encoding="utf-8-sig"))
    aliases = legacy.get("legacy_aliases", {})
    if not LEGACY_ALIASES <= set(aliases):
        problems.append("legacy alias map does not cover the four normalization aliases")
    if legacy.get("telemetry") != "none":
        problems.append("legacy normalization must be telemetry-free")
    if not legacy.get("deprecation", {}).get("review_after"):
        problems.append("legacy normalization lacks a removal review date")
    for alias in LEGACY_ALIASES:
        record = aliases.get(alias, {})
        if record.get("load_components") != []:
            problems.append(f"{alias}: alias must not load a retired component")
        if record.get("create_runtime_artifact") is not False:
            problems.append(f"{alias}: alias must not create an artifact during normalization")

    root_parser_source = root_parser.read_text(encoding="utf-8")
    packaged_source = packaged_parser.read_text(encoding="utf-8")
    if "_CANONICAL_PARSER" not in root_parser_source or "spec_from_file_location" not in root_parser_source:
        problems.append("repository activation parser does not delegate to the installable canonical parser")
    if "legacy-invocation-map.json" not in packaged_source or "internal-modules" not in packaged_source:
        problems.append("installable canonical parser does not resolve its skill-local legacy map")
    if "_ROOT_PARSER" in packaged_source:
        problems.append("installable canonical parser depends on repository-root scripts")
    runtime_sync = load_module(runtime_sync_source, "routing_consistency_runtime_sync")
    expected_runtime_projections = (
        ("scripts/wuyong_route_engine.py.source", "scripts/wuyong_route_engine.py"),
        (
            "scripts/wuyong_route_engine.py.source",
            "wuyong-task-wizard/scripts/wuyong_route_engine.py",
        ),
        (
            "wuyong-task-wizard/internal-runtime/session-store/wizard_session_store.py.source",
            "wuyong-task-wizard/internal-runtime/session-store/wizard_session_store.py",
        ),
        (
            "scripts/run_task_wizard_selftest.py.source",
            "scripts/run_task_wizard_selftest.py",
        ),
        (
            "wuyong-task-wizard/scripts/internal_module_loader.py.source",
            "wuyong-task-wizard/scripts/internal_module_loader.py",
        ),
        (
            "scripts/parallelism_activation_selftest.py.source",
            "scripts/parallelism_activation_selftest.py",
        ),
        (
            "wuyong-task-wizard/scripts/install_archify_companion.py.source",
            "wuyong-task-wizard/scripts/install_archify_companion.py",
        ),
        (
            "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_bundled_archify_entrypoint.py.source",
            "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_bundled_archify_entrypoint.py",
        ),
        (
            "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_run_bundled_archify.py.source",
            "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/test_run_bundled_archify.py",
        ),
        (
            "scripts/run_install_scope_windows_selftest.py.source",
            "scripts/run_install_scope_windows_selftest.py",
        ),
        (
            "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/verification_runtime.py.source",
            "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/verification_runtime.py",
        ),
        (
            "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/verification_gate_core.py.source",
            "wuyong-task-wizard/internal-runtime/foundation/assets/runtime/verification_gate_core.py",
        ),
    )
    if runtime_sync.PROJECTIONS != expected_runtime_projections:
        problems.append("Wizard routing runtime fixed projection set drifted")
    sync_result = runtime_sync.synchronize(root, write=False)
    if sync_result.get("status") != "PASS":
        for problem in sync_result.get("problems", []):
            problems.append(f"Wizard routing runtime sync: {problem}")
    runtime_sync_selftest = load_module(
        runtime_sync_selftest_source, "routing_consistency_runtime_sync_selftest"
    )
    runtime_sync_selftest_result = runtime_sync_selftest.run_selftest()
    if runtime_sync_selftest_result.get("status") != "PASS":
        for problem in runtime_sync_selftest_result.get("problems", []):
            problems.append(f"Wizard routing runtime sync selftest: {problem}")
    route_engine = load_module(root_route_source, "routing_consistency_canonical_route")
    packaged_route = load_module(packaged_route_engine, "routing_consistency_packaged_route")
    module_loader = load_module(module_loader_source, "routing_consistency_module_loader")

    for fixture, kwargs in (
        ("installed-direct", {"user_text": "write a local documentation file", "task_intent": "direct-task"}),
        ("installed-high-risk", {"user_text": "deploy the updated service to production", "task_intent": "feature"}),
        ("installed-trivial", {"user_text": "rename one local variable", "task_intent": "direct-task"}),
    ):
        canonical_result = route_engine.decide_route(**kwargs)
        installed_result = packaged_route.decide_route(**kwargs)
        if stable_json(canonical_result) != stable_json(installed_result):
            problems.append(f"{fixture}: installed route result differs from canonical source")

    def assert_routes_resolve(result: dict[str, Any], fixture: str) -> None:
        emitted_routes = result.get("internal_module_routes", [])
        if not isinstance(emitted_routes, list):
            problems.append(f"{fixture}: internal_module_routes is not a list")
            return
        known_routes = {
            route_id
            for route_ids in registry_routes.values()
            for route_id in route_ids
        }
        for route_id in emitted_routes:
            if route_id not in known_routes:
                problems.append(f"{fixture}: router emitted unknown module route {route_id!r}")
                continue
            resolution = module_loader.command_route(wizard, route_id)
            resolved_ids = {
                item.get("module_id")
                for item in resolution.get("records", [])
                if isinstance(item, dict)
            }
            expected_ids = {
                module_id
                for module_id, route_ids in registry_routes.items()
                if route_id in route_ids
            }
            if resolution.get("status") != "PASS" or resolved_ids != expected_ids:
                problems.append(
                    f"{fixture}: route {route_id!r} resolved {sorted(resolved_ids)}; "
                    f"expected {sorted(expected_ids)}"
                )
        optional_modules = result.get("optional_modules", [])
        if not isinstance(optional_modules, list):
            problems.append(f"{fixture}: optional_modules is not a list")
        else:
            unknown_modules = set(optional_modules) - set(modules)
            if unknown_modules:
                problems.append(
                    f"{fixture}: router selected unknown modules {sorted(unknown_modules)}"
                )

    direct = route_engine.decide_route(task_intent="direct-task")
    assert_routes_resolve(direct, "direct")
    if direct.get("execution_mode") != "direct-execution":
        problems.append("ordinary task did not use Direct Execution")
    if direct.get("required_route_skills") != [] or direct.get("optional_modules") != []:
        problems.append("ordinary task loaded runtime or optional modules")
    if direct.get("task_persistence_required") is not False:
        problems.append("ordinary task unexpectedly requires persistence")
    if direct.get("runtime_artifacts") != "none":
        problems.append("ordinary task unexpectedly creates Managed runtime artifacts")
    session_persistence = direct.get("wizard_session_persistence", {})
    if (
        session_persistence.get("required") is not False
        or session_persistence.get("failure_action") != "disable_session_store_and_continue"
        or session_persistence.get("retention_count") != 3
        or session_persistence.get("context_root") != "codex_context/wizard-sessions"
        or session_persistence.get("artifact_root") != "codex_artifact/wizard-sessions"
    ):
        problems.append("ordinary task lost best-effort three-session archive contract")
    if direct.get("startup_references_loaded") != 0:
        problems.append("ordinary task loads startup references")

    direct_parallel = route_engine.decide_route(
        user_text="分析登录问题，检查 API、service、数据库访问和对应测试。",
        real_subagent_available=True,
        useful_parallel_opportunities=1,
    )
    assert_routes_resolve(direct_parallel, "direct-parallel")
    if direct_parallel.get("parallelization_preference") != "opportunistic-safe-fanout":
        problems.append("direct delegation did not select opportunistic fan-out")
    if direct_parallel.get("direct_temporary_delegation") is not True:
        problems.append("direct delegation was not exposed as temporary")
    if direct_parallel.get("workflow_control_required") is not False:
        problems.append("direct temporary delegation loaded workflow control")
    if direct_parallel.get("task_persistence_required") is not False:
        problems.append("direct temporary delegation loaded persistence")
    if direct_parallel.get("runtime_artifacts") != "none":
        problems.append("direct temporary delegation created Managed runtime artifacts")
    if direct_parallel.get("wizard_session_persistence") != session_persistence:
        problems.append("direct temporary delegation changed Wizard session persistence")

    managed = route_engine.decide_route(
        user_text="$wuyong-workflow-runtime",
        task_intent="workflow-runtime",
    )
    assert_routes_resolve(managed, "managed")
    if managed.get("execution_mode") != "managed-workflow":
        problems.append("explicit workflow request was not admitted")
    if managed.get("required_route_skills") != ["wuyong-workflow-runtime"]:
        problems.append("explicit workflow request did not select the canonical runtime")
    if managed.get("runtime_artifacts") != "project-local-on-admission":
        problems.append("managed state must be created only after admission")

    pending_policy = route_engine.decide_route(
        user_text="deploy the updated service to production",
        task_intent="feature",
    )
    assert_routes_resolve(pending_policy, "pending-policy")
    if pending_policy.get("internal_module_routes") != ["high-risk-policy"]:
        problems.append("pending high-risk action did not select the canonical Policy route")

    direct_publish = route_engine.decide_route(
        user_text="commit and push the current changes",
        task_intent="direct-task",
    )
    assert_routes_resolve(direct_publish, "direct-publish")
    if direct_publish.get("status") != "needs_policy_decision":
        problems.append("explicit publish action did not request canonical Policy handoff")
    if direct_publish.get("internal_module_routes") != ["high-risk-policy"]:
        problems.append("explicit publish action did not select Policy-only handoff")
    if direct_publish.get("can_write_by_default") is not False:
        problems.append("explicit publish action reopened the engineering-write lifecycle")
    requested = direct_publish.get("policy_requirement", {}).get("requested_permissions", {})
    if not requested.get("commit") or not requested.get("push"):
        problems.append("explicit publish action lost requested Git action scopes")
    if direct_publish.get("can_commit_by_default") or direct_publish.get("can_push_by_default"):
        problems.append("Router self-signed privileged Git authorization")

    unknown_resolution = module_loader.command_route(wizard, "definitely-unknown-route")
    if unknown_resolution.get("status") != "FAIL" or unknown_resolution.get("error") != "unknown-route":
        problems.append("canonical module loader did not fail closed for an unknown route")

    return {
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
        for problem in result["problems"]:
            print(f"- {problem}")
        for warning in result["warnings"]:
            print(f"warning: {warning}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
