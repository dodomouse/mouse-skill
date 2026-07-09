#!/usr/bin/env python3
"""Lazy loader for wuyong-task-wizard internal modules."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any


ROUTE_MODULES: dict[str, tuple[str, ...]] = {
    "healthcheck": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-skill-auditor",
        "wuyong-verification-orchestrator",
        "wuyong-closeout-sync",
    ),
    "bugfix": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-bugfix-discipline",
        "wuyong-diagnose-loop",
        "wuyong-tdd-slice",
        "wuyong-operation-guardrails",
        "wuyong-policy-enforcer",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "code-analysis": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-runtime-foundation",
        "wuyong-policy-enforcer",
        "wuyong-interface-designer",
        "wuyong-testcase-normalizer",
        "wuyong-evidence-guardian",
        "wuyong-knowledge-router",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-codereview",
        "wuyong-closeout-sync",
    ),
    "code-analysis.diagram": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-policy-enforcer",
        "wuyong-interface-designer",
        "wuyong-diagram-designer",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "small-task": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-hmex-intake",
        "wuyong-vertical-slice-planner",
        "wuyong-policy-enforcer",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "small-task.diagram": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-hmex-intake",
        "wuyong-vertical-slice-planner",
        "wuyong-policy-enforcer",
        "wuyong-diagram-designer",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "large-playdown": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-runtime-foundation",
        "wuyong-hmex-intake",
        "wuyong-vertical-slice-planner",
        "wuyong-task-playdown",
        "wuyong-policy-enforcer",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "large-playdown.diagram": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-hmex-intake",
        "wuyong-vertical-slice-planner",
        "wuyong-task-playdown",
        "wuyong-policy-enforcer",
        "wuyong-diagram-designer",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "takeover": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-policy-enforcer",
        "wuyong-operation-guardrails",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "takeover.diagram": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-policy-enforcer",
        "wuyong-operation-guardrails",
        "wuyong-diagram-designer",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "closeout": (
        "wuyong-runtime-trace",
        "wuyong-policy-enforcer",
        "wuyong-runtime-foundation",
        "wuyong-evidence-guardian",
        "wuyong-knowledge-router",
        "wuyong-knowledge-distiller",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-codereview",
        "wuyong-closeout-sync",
    ),
    "closeout.diagram": (
        "wuyong-evidence-guardian",
        "wuyong-diagram-designer",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "execution.test-cochange": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-policy-enforcer",
        "wuyong-tdd-slice",
        "wuyong-testcase-normalizer",
        "wuyong-ci-adapter",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
    "execution.runtime": (
        "wuyong-slice-contract",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "wuyong-policy-enforcer",
        "wuyong-runtime-foundation",
        "wuyong-runtime-execution",
        "wuyong-evidence-guardian",
        "wuyong-verification-orchestrator",
        "wuyong-change-impact-reviewer",
        "wuyong-closeout-sync",
    ),
}

ROUTE_ALIASES = {
    "1": "healthcheck",
    "2": "bugfix",
    "3": "code-analysis",
    "4": "small-task",
    "5": "large-playdown",
    "6": "takeover",
    "large-task": "large-playdown",
    "playdown": "large-playdown",
    "analysis": "code-analysis",
    "diagram": "code-analysis.diagram",
    "test-cochange": "execution.test-cochange",
    "runtime": "execution.runtime",
}

REGISTRY_ROUTE_ALIASES = {
    "large-task": "large-playdown",
    "publish": "closeout",
}
DERIVED_OR_COMPATIBLE_REGISTRY_ROUTES = {"control-plane", *REGISTRY_ROUTE_ALIASES}
REGISTRY_ROUTE_LOAD_ALLOWLIST: dict[tuple[str, str], str] = {
    ("wuyong-ci-adapter", "closeout"): "conditional CI/test command support, loaded only when CI evidence is needed",
    ("wuyong-codereview", "large-task"): "advisory review route, loaded by explicit review or closeout/publish gate",
    ("wuyong-codereview", "small-task"): "advisory review route, loaded by explicit review or closeout/publish gate",
    ("wuyong-context-budgeter", "closeout"): "already loaded at task/resume start; closeout route can request it explicitly if needed",
    ("wuyong-environment-doctor", "closeout"): "conditional environment blocker support",
    ("wuyong-external-reference-intake", "closeout"): "conditional external reference intake support",
    ("wuyong-external-reference-intake", "code-analysis"): "conditional external reference intake support",
    ("wuyong-external-reference-intake", "small-task"): "conditional external reference intake support",
    ("wuyong-external-reference-intake", "takeover"): "conditional external reference intake support",
    ("wuyong-frontend-business-map", "code-analysis"): "conditional frontend adapter for frontend-specific analysis",
    ("wuyong-slice-contract", "execution.runtime"): "shared slice contract support reused by runtime execution secondary route",
    ("wuyong-correction-memory", "execution.runtime"): "shared preflight/correction support reused by runtime execution secondary route",
    ("wuyong-chrome-access", "execution.runtime"): "conditional Chrome adapter loaded only with explicit URL/domain authorization",
    ("wuyong-evidence-guardian", "execution.runtime"): "shared evidence support reused by runtime execution secondary route",
    ("wuyong-closeout-sync", "execution.runtime"): "shared closeout support reused by runtime execution secondary route",
    ("wuyong-habit", "bugfix"): "conditional execution profile support loaded only when a runnable slice needs habit orchestration",
    ("wuyong-habit", "small-task"): "conditional execution profile support loaded only when a runnable slice needs habit orchestration",
    ("wuyong-habit", "large-playdown"): "conditional execution profile support loaded only when a runnable slice needs habit orchestration",
    ("wuyong-habit", "takeover"): "conditional execution profile support loaded only when a resumed runnable slice needs habit orchestration",
    ("wuyong-habit-lite", "small-task"): "compatibility profile module loaded only for explicit lite profile resolution",
    ("wuyong-habit-lite", "large-playdown"): "compatibility profile module loaded only for explicit lite profile resolution",
    ("wuyong-habit-full", "large-playdown"): "compatibility profile module loaded only for explicit full profile resolution",
    ("wuyong-task-context", "healthcheck"): "project task context support loaded by task/resume lifecycle, not every route scan",
    ("wuyong-task-context", "bugfix"): "project task context support loaded by task/resume lifecycle, not every route scan",
    ("wuyong-task-context", "code-analysis"): "project task context support loaded by task/resume lifecycle, not every route scan",
    ("wuyong-task-context", "small-task"): "project task context support loaded by task/resume lifecycle, not every route scan",
    ("wuyong-task-context", "large-playdown"): "project task context support loaded by task/resume lifecycle, not every route scan",
    ("wuyong-task-context", "takeover"): "project task context support loaded by task/resume lifecycle, not every route scan",
    ("wuyong-knowledge-distiller", "bugfix"): "conditional knowledge proposal support, loaded at closeout by default",
    ("wuyong-knowledge-distiller", "code-analysis"): "conditional knowledge proposal support, loaded at closeout by default",
    ("wuyong-knowledge-distiller", "large-playdown"): "conditional knowledge proposal support, loaded at closeout by default",
    ("wuyong-knowledge-distiller", "small-task"): "conditional knowledge proposal support, loaded at closeout by default",
    ("wuyong-knowledge-distiller", "takeover"): "conditional knowledge proposal support, loaded at closeout by default",
    ("wuyong-knowledge-router", "bugfix"): "conditional knowledge routing support, loaded at closeout by default",
    ("wuyong-knowledge-router", "large-playdown"): "conditional knowledge routing support, loaded at closeout by default",
    ("wuyong-knowledge-router", "small-task"): "conditional knowledge routing support, loaded at closeout by default",
    ("wuyong-knowledge-router", "takeover"): "conditional knowledge routing support, loaded at closeout by default",
}
INVALID_REGISTRY_PATH_SEGMENTS = {"__pycache__", "node_modules"}
INVALID_REGISTRY_PATH_SUFFIXES = (".pyc", ".pyo")
INVALID_REGISTRY_PATH_BASENAMES = {".DS_Store"}


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def read_json_with_head_fallback(path: Path, repo_root: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        raise
    except (FileNotFoundError, UnicodeDecodeError, OSError):
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        raw = subprocess.check_output(["git", "show", f"HEAD:{rel}"], cwd=str(repo_root), text=True, stderr=subprocess.DEVNULL)
        return json.loads(raw)


def candidate_wizard_roots() -> list[Path]:
    candidates: list[Path] = []
    env_root = os.environ.get("WUYONG_TASK_WIZARD_ROOT")
    if env_root:
        candidates.append(Path(env_root))
    script_root = Path(__file__).resolve().parents[1]
    candidates.append(script_root)
    cwd = Path.cwd().resolve()
    candidates.extend([cwd, *cwd.parents])
    skills_roots = []
    aiskill_root = os.environ.get("AISKILL_SKILLS_ROOT")
    if aiskill_root:
        skills_roots.append(Path(aiskill_root))
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        skills_roots.append(Path(codex_home) / "skills")
    home = Path.home()
    skills_roots.extend([home / ".agents" / "skills", home / ".codex" / "skills"])
    candidates.extend(root / "wuyong-task-wizard" for root in skills_roots)
    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        resolved = path.resolve(strict=False)
        key = str(resolved).lower()
        if key not in seen:
            unique.append(resolved)
            seen.add(key)
    return unique


def find_wizard_root() -> Path | None:
    for candidate in candidate_wizard_roots():
        if (candidate / "internal-modules" / "registry.json").exists():
            return candidate
        nested = candidate / "wuyong-task-wizard"
        if (nested / "internal-modules" / "registry.json").exists():
            return nested
    return None


def load_registry(wizard_root: Path) -> dict[str, Any]:
    return read_json_with_head_fallback(wizard_root / "internal-modules" / "registry.json", wizard_root.parent)


def module_map(registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = registry.get("modules", [])
    if not isinstance(rows, list):
        return {}
    return {str(row.get("module_id") or ""): row for row in rows if isinstance(row, dict)}


def expected_module_count(registry: dict[str, Any]) -> int | None:
    value = registry.get("internal_module_count")
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def normalize_route(route_id: str) -> str:
    return ROUTE_ALIASES.get(route_id, route_id)


def normalize_registry_route(route_id: str) -> str:
    return REGISTRY_ROUTE_ALIASES.get(route_id, route_id)


def registry_path_problem(raw_path: str) -> str:
    normalized = raw_path.replace("\\", "/")
    parts = [part for part in normalized.split("/") if part]
    basename = parts[-1] if parts else normalized
    if any(part in INVALID_REGISTRY_PATH_SEGMENTS for part in parts):
        return f"registry path must not include cache/vendor segment: {raw_path}"
    if basename in INVALID_REGISTRY_PATH_BASENAMES:
        return f"registry path must not include generated system file: {raw_path}"
    if basename.endswith(INVALID_REGISTRY_PATH_SUFFIXES):
        return f"registry path must not include binary/cache file: {raw_path}"
    return ""


def iter_registry_strings(value: Any) -> list[str]:
    strings: list[str] = []
    if isinstance(value, str):
        strings.append(value)
    elif isinstance(value, list):
        for item in value:
            strings.extend(iter_registry_strings(item))
    elif isinstance(value, dict):
        for item in value.values():
            strings.extend(iter_registry_strings(item))
    return strings


def route_declared_for(route_id: str, declared_routes: set[str]) -> bool:
    if route_id in declared_routes or "control-plane" in declared_routes:
        return True
    compatible = {route_id}
    if route_id.endswith(".diagram"):
        compatible.add(route_id.rsplit(".", 1)[0])
    if route_id.startswith("large-playdown"):
        compatible.add("large-task")
    if route_id.startswith("closeout"):
        compatible.add("publish")
    if route_id == "execution.test-cochange":
        compatible.update({"bugfix", "small-task", "closeout", "publish", "code-analysis", "control-plane"})
    return bool(compatible & declared_routes)


def validation_command_script_path(command: str) -> str:
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    for part in parts[1:]:
        normalized = part.strip("\"'").replace("\\", "/")
        if normalized.endswith((".sh", ".ps1", ".py")) and "/" in normalized:
            return normalized
    return ""


def route_load_allowlist_reason(module_id: str, route_id: str) -> str:
    return REGISTRY_ROUTE_LOAD_ALLOWLIST.get((module_id, route_id), "") or REGISTRY_ROUTE_LOAD_ALLOWLIST.get(
        (module_id, normalize_registry_route(route_id)),
        "",
    )


def topo_order(module_id: str, modules: dict[str, dict[str, Any]]) -> list[str]:
    ordered: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(name: str) -> None:
        if name in visited:
            return
        if name in visiting:
            raise ValueError(f"cycle detected at {name}")
        if name not in modules:
            raise KeyError(name)
        visiting.add(name)
        for dep in modules[name].get("dependencies") or []:
            visit(str(dep))
        visiting.remove(name)
        visited.add(name)
        ordered.append(name)

    visit(module_id)
    return ordered


def resolve_modules(module_ids: list[str], modules: dict[str, dict[str, Any]]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for module_id in module_ids:
        for name in topo_order(module_id, modules):
            if name not in seen:
                ordered.append(name)
                seen.add(name)
    return ordered


def load_records(
    wizard_root: Path,
    requested: list[str],
    load_reason: str,
    *,
    read_bodies: bool,
) -> list[dict[str, Any]]:
    registry = load_registry(wizard_root)
    modules = module_map(registry)
    ordered = resolve_modules(requested, modules)
    records: list[dict[str, Any]] = []
    for module_id in ordered:
        entry = modules[module_id]
        entry_path = wizard_root.parent / str(entry.get("entry") or "")
        if not entry_path.exists():
            entry_path = wizard_root / "internal-modules" / module_id / "MODULE.md"
        status = "resolved"
        if read_bodies:
            try:
                entry_path.read_text(encoding="utf-8")
                status = "loaded"
            except FileNotFoundError:
                status = "module_not_found"
        deps = [dep for dep in entry.get("dependencies") or [] if dep in ordered]
        records.append(
            {
                "module_id": module_id,
                "load_reason": load_reason,
                "entry_path": str(entry_path),
                "dependencies_loaded": deps,
                "status": status,
            }
        )
    return records


def validate_registry(wizard_root: Path) -> dict[str, Any]:
    registry = load_registry(wizard_root)
    modules = module_map(registry)
    problems: list[str] = []
    warnings: list[str] = []
    module_root = wizard_root / "internal-modules"
    declared_count = expected_module_count(registry)
    if declared_count is None:
        problems.append("registry internal_module_count must be declared as an integer")
    elif len(modules) != declared_count:
        problems.append(f"internal module count mismatch: declared {declared_count}; found {len(modules)}")
    skill_files = sorted(path.relative_to(wizard_root).as_posix() for path in module_root.rglob("SKILL.md"))
    for rel_path in skill_files:
        problems.append(f"internal module contains forbidden SKILL.md: {rel_path}")
    for module_id, entry in sorted(modules.items()):
        for registry_value in iter_registry_strings(entry):
            path_problem = registry_path_problem(registry_value)
            if path_problem:
                problems.append(f"{module_id}: {path_problem}")
        declared_routes = {str(route) for route in (entry.get("routes") or []) if str(route)}
        unknown_declared_routes = sorted(
            route
            for route in declared_routes
            if normalize_registry_route(route) not in ROUTE_MODULES and route not in DERIVED_OR_COMPATIBLE_REGISTRY_ROUTES
        )
        if unknown_declared_routes:
            problems.append(f"{module_id}: registry declares routes not covered by loader: {unknown_declared_routes}")
        for route in sorted(declared_routes):
            normalized_route = normalize_registry_route(route)
            if normalized_route in ROUTE_MODULES and module_id not in ROUTE_MODULES[normalized_route]:
                reason = route_load_allowlist_reason(module_id, route)
                if reason:
                    warnings.append(f"{module_id}: registry route {route} is conditional, not default-loaded: {reason}")
                else:
                    problems.append(f"{module_id}: registry route {route} is not loaded by loader route {normalized_route}")
        validation_commands = entry.get("validation_commands")
        if not isinstance(validation_commands, list) or not validation_commands:
            problems.append(f"{module_id}: validation_commands must be a non-empty list")
        else:
            expected_prefix = f"wuyong-task-wizard/internal-modules/{module_id}/"
            for command in validation_commands:
                if not isinstance(command, str) or not command.strip():
                    problems.append(f"{module_id}: validation_commands entries must be non-empty strings")
                    continue
                script_path = validation_command_script_path(command)
                if not script_path:
                    problems.append(f"{module_id}: validation command must include a script path: {command}")
                    continue
                if not script_path.startswith(expected_prefix):
                    problems.append(f"{module_id}: validation command script must be under {expected_prefix}: {command}")
                    continue
                if not (wizard_root.parent / script_path).exists():
                    problems.append(f"{module_id}: validation command script path does not exist: {script_path}")
        if entry.get("owner") != "wuyong-task-wizard":
            problems.append(f"{module_id}: owner must be wuyong-task-wizard")
        if entry.get("public_discoverable") is not False:
            problems.append(f"{module_id}: public_discoverable must be false")
        module_dir = module_root / module_id
        for filename in ("MODULE.md", "VERSION", "module.capability.json"):
            if not (module_dir / filename).exists():
                problems.append(f"{module_id}: missing {filename}")
        if (module_dir / "skill.capability.json").exists():
            problems.append(f"{module_id}: must not contain skill.capability.json")
        cap_path = module_dir / "module.capability.json"
        if cap_path.exists():
            try:
                cap = read_json_with_head_fallback(cap_path, wizard_root.parent)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{module_id}: module.capability.json is invalid JSON: {exc}")
            else:
                module = cap.get("module") if isinstance(cap.get("module"), dict) else {}
                if module.get("module_id") != module_id:
                    problems.append(f"{module_id}: capability module.module_id mismatch")
                if "skill" in cap:
                    problems.append(f"{module_id}: capability must not contain top-level skill")
        for dep in entry.get("dependencies") or []:
            if dep not in modules:
                problems.append(f"{module_id}: unknown dependency {dep}")
        try:
            topo_order(module_id, modules)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{module_id}: dependency resolution failed: {exc}")
    for route_id, module_ids in ROUTE_MODULES.items():
        missing = [name for name in module_ids if name not in modules]
        if missing:
            problems.append(f"route {route_id}: unknown modules {missing}")
        for name in module_ids:
            entry = modules.get(name)
            if not entry:
                continue
            declared_routes = {str(route) for route in (entry.get("routes") or []) if str(route)}
            if not route_declared_for(route_id, declared_routes):
                problems.append(f"route {route_id}: module {name} does not declare compatible route in registry")
        if len(module_ids) >= len(modules):
            warnings.append(f"route {route_id}: route loads all modules")
    return {
        "status": "FAIL" if problems else "PASS",
        "wizard_root": str(wizard_root),
        "declared_internal_module_count": declared_count,
        "internal_module_count": len(modules),
        "skill_files_under_internal_modules": skill_files,
        "route_count": len(ROUTE_MODULES),
        "problems": problems,
        "warnings": warnings,
    }


def command_list(wizard_root: Path) -> dict[str, Any]:
    registry = load_registry(wizard_root)
    modules = module_map(registry)
    return {
        "status": "PASS",
        "wizard_root": str(wizard_root),
        "module_bodies_loaded": 0,
        "modules": [
            {
                "module_id": module_id,
                "version": entry.get("version"),
                "role": entry.get("role"),
                "routes": entry.get("routes") or [],
                "public_discoverable": entry.get("public_discoverable"),
            }
            for module_id, entry in sorted(modules.items())
        ],
    }


def command_show(wizard_root: Path, module_id: str) -> dict[str, Any]:
    modules = module_map(load_registry(wizard_root))
    entry = modules.get(module_id)
    if entry is None:
        return {"status": "module_not_found", "module_id": module_id}
    return {"status": "PASS", "module_bodies_loaded": 0, "module": entry}


def command_dependencies(wizard_root: Path, module_id: str) -> dict[str, Any]:
    modules = module_map(load_registry(wizard_root))
    try:
        ordered = topo_order(module_id, modules)
    except KeyError:
        return {"status": "module_not_found", "module_id": module_id}
    except ValueError as exc:
        return {"status": "blocked", "module_id": module_id, "reason": str(exc)}
    return {"status": "PASS", "module_id": module_id, "dependencies": ordered[:-1], "topological_order": ordered}


def command_resolve(wizard_root: Path, module_id: str) -> dict[str, Any]:
    modules = module_map(load_registry(wizard_root))
    if module_id not in modules:
        return {"status": "module_not_found", "module_id": module_id}
    try:
        records = load_records(wizard_root, [module_id], f"resolve:{module_id}", read_bodies=True)
    except ValueError as exc:
        return {"status": "blocked", "module_id": module_id, "reason": str(exc)}
    return {"status": "PASS", "records": records, "module_bodies_loaded": len(records)}


def command_route(wizard_root: Path, route_id: str) -> dict[str, Any]:
    normalized = normalize_route(route_id)
    module_ids = list(ROUTE_MODULES.get(normalized, ()))
    if not module_ids:
        return {"status": "route_not_found", "route_id": route_id, "normalized_route_id": normalized}
    try:
        records = load_records(wizard_root, module_ids, f"route:{normalized}", read_bodies=True)
    except ValueError as exc:
        return {"status": "blocked", "route_id": route_id, "reason": str(exc)}
    return {
        "status": "PASS",
        "route_id": route_id,
        "normalized_route_id": normalized,
        "records": records,
        "module_bodies_loaded": len(records),
        "loaded_module_count": len(records),
    }


def print_text(result: dict[str, Any]) -> None:
    print(result.get("status", "UNKNOWN"))
    for key, value in result.items():
        if key == "status":
            continue
        if isinstance(value, (dict, list)):
            print(f"{key}: {json.dumps(value, ensure_ascii=False)}")
        else:
            print(f"{key}: {value}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Load wuyong-task-wizard internal modules lazily")
    parser.add_argument("command", choices=("list", "show", "resolve", "dependencies", "route", "validate"))
    parser.add_argument("value", nargs="?")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    wizard_root = find_wizard_root()
    if wizard_root is None:
        result = {"status": "blocked", "reason": "wuyong-task-wizard internal module registry was not found"}
    elif args.command == "list":
        result = command_list(wizard_root)
    elif args.command == "show":
        if not args.value:
            parser.error("show requires <module_id>")
        result = command_show(wizard_root, args.value)
    elif args.command == "resolve":
        if not args.value:
            parser.error("resolve requires <module_id>")
        result = command_resolve(wizard_root, args.value)
    elif args.command == "dependencies":
        if not args.value:
            parser.error("dependencies requires <module_id>")
        result = command_dependencies(wizard_root, args.value)
    elif args.command == "route":
        if not args.value:
            parser.error("route requires <route_id>")
        result = command_route(wizard_root, args.value)
    else:
        result = validate_registry(wizard_root)
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print_text(result)
    return 0 if result.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
