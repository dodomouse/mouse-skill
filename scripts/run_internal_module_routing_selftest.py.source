#!/usr/bin/env python3
# Generated working copy: scripts/run_internal_module_routing_selftest.py
"""Source of truth for the generated consolidated routing selftest."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
WIZARD_ROOT = ROOT / "wuyong-task-wizard"
LOADER_PATH = WIZARD_ROOT / "scripts" / "internal_module_loader.py"
EXPECTED_MODULES = {
    "wuyong-artifact-provenance",
    "wuyong-chrome-access",
    "wuyong-diagram-designer",
    "wuyong-policy-enforcer",
    "wuyong-skill-maintenance",
    "wuyong-task-context",
    "wuyong-task-init",
    "wuyong-verification-gate",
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
DIRECT_ROUTES = (
    "healthcheck",
    "bugfix",
    "code-analysis",
    "direct-task",
    "takeover",
    "direct-execution",
)
EXPLICIT_ROUTE_REQUIREMENTS = {
    "project-init": {"wuyong-task-init"},
    "project-resume": {"wuyong-task-context"},
    "resume": {"wuyong-task-context"},
    "managed-workflow": {"wuyong-task-context"},
    "managed-artifact": {"wuyong-artifact-provenance"},
    "explicit-correction": {"wuyong-artifact-provenance"},
    "explicit-chrome-access": {"wuyong-chrome-access"},
    "skill-maintenance": {"wuyong-skill-maintenance"},
    "version-audit": {"wuyong-skill-maintenance"},
    "verification": {"wuyong-verification-gate"},
    "high-risk-review": {"wuyong-verification-gate"},
    "high-risk-policy": {"wuyong-policy-enforcer"},
    "publish": {"wuyong-policy-enforcer", "wuyong-verification-gate"},
    "diagram": {"wuyong-diagram-designer"},
}


def load_loader() -> Any:
    spec = importlib.util.spec_from_file_location("internal_module_loader", LOADER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {LOADER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def loaded_ids(result: dict[str, Any]) -> set[str]:
    return {
        str(record.get("module_id") or "")
        for record in result.get("records", [])
        if isinstance(record, dict)
    }


def _consistency_fixture(wizard_root: Path, mutation: str) -> None:
    repo_root = wizard_root.parent
    module_rel = "wuyong-task-wizard/internal-modules/wuyong-fixture"
    module_root = repo_root / module_rel
    (module_root / "templates").mkdir(parents=True)
    (module_root / "scripts").mkdir(parents=True)
    (module_root / "MODULE.md").write_text("# fixture\n", encoding="utf-8")
    (module_root / "VERSION").write_text("1.0\n", encoding="utf-8")
    schema_rel = f"{module_rel}/templates/knowledge-proposal.schema.json"
    selftest_rel = f"{module_rel}/scripts/selftest.py"
    other_rel = f"{module_rel}/scripts/other.py"
    (repo_root / schema_rel).write_text("{}\n", encoding="utf-8")
    (repo_root / selftest_rel).write_text("print('PASS')\n", encoding="utf-8")
    (repo_root / other_rel).write_text("print('PASS')\n", encoding="utf-8")
    activation = {
        "kind": "python-cli",
        "entrypoint": selftest_rel,
        "input_schema": schema_rel,
        "output_schema": schema_rel,
    }
    capability_rel = f"{module_rel}/module.capability.json"
    capability = {
        "facade": {
            field: activation[field]
            for field in ("entrypoint", "input_schema", "output_schema")
        },
        "routing": {
            "references": [],
            "templates": [schema_rel],
            "selftests": [selftest_rel],
        },
        "validation": {
            "commands": [f"python3 {selftest_rel}"],
            "required_files": [
                f"{module_rel}/MODULE.md",
                f"{module_rel}/VERSION",
                capability_rel,
                schema_rel,
                selftest_rel,
            ],
        },
    }
    record = {
        "module_id": "wuyong-fixture",
        "path": module_rel,
        "entry": f"{module_rel}/MODULE.md",
        "capability": capability_rel,
        "version": "1.0",
        "routes": ["fixture"],
        "dependencies": [],
        "references": [],
        "templates": [schema_rel],
        "scripts": [selftest_rel],
        "validation_commands": [f"python3 {selftest_rel}"],
        "public_discoverable": False,
        "activation": dict(activation),
    }
    if mutation == "missing-capability-template":
        record["templates"] = []
    elif mutation == "outside-module-path":
        outside_rel = "docs/unowned-reference.md"
        (repo_root / "docs").mkdir(parents=True)
        (repo_root / outside_rel).write_text("outside\n", encoding="utf-8")
        record["references"] = [outside_rel]
    elif mutation == "missing-registry-path":
        record["references"] = [f"{module_rel}/references/missing.md"]
    elif mutation == "validation-command-drift":
        record["validation_commands"] = [f"python3 {other_rel}"]
    elif mutation == "absolute-interpreter-and-repo-script":
        absolute_selftest = (repo_root / selftest_rel).resolve().as_posix()
        windows_selftest_rel = selftest_rel.replace("/", "\\")
        capability["validation"]["commands"] = [
            f'"/usr/bin/python3" "{absolute_selftest}"'
        ]
        record["validation_commands"] = [
            f"py -3 .\\{windows_selftest_rel}"
        ]
    elif mutation == "activation-invalid-kind":
        record["activation"]["kind"] = "shell"
    elif mutation == "activation-capability-drift":
        capability["facade"]["output_schema"] = other_rel
    elif mutation == "activation-missing-capability-facade":
        capability.pop("facade")
    elif mutation == "activation-outside-module":
        outside_rel = "docs/unowned-facade.py"
        (repo_root / "docs").mkdir(parents=True)
        (repo_root / outside_rel).write_text("print('outside')\n", encoding="utf-8")
        record["activation"]["entrypoint"] = outside_rel
        record["scripts"].append(outside_rel)
    (repo_root / capability_rel).write_text(stable_json(capability), encoding="utf-8")
    (wizard_root / "internal-modules").mkdir(parents=True, exist_ok=True)
    registry = {
        "internal_module_count": 1,
        "modules": [record],
        "owner": "wuyong-task-wizard",
        "schema_version": "1.0",
    }
    (wizard_root / "internal-modules" / "registry.json").write_text(
        stable_json(registry),
        encoding="utf-8",
    )


def _registry_consistency_selftest(loader: Any) -> list[str]:
    problems: list[str] = []
    cases = {
        "missing-capability-template": "omitted from registry templates",
        "outside-module-path": "outside module root and not capability-declared",
        "missing-registry-path": "missing references path",
        "validation-command-drift": "validation_commands drift",
        "activation-invalid-kind": "activation kind must be python-cli",
        "activation-capability-drift": "does not match capability facade.output_schema",
        "activation-missing-capability-facade": "capability facade must be an object",
        "activation-outside-module": "activation.entrypoint path is outside module root",
    }
    for mutation, expected in cases.items():
        with tempfile.TemporaryDirectory() as temporary:
            wizard_root = Path(temporary) / "wuyong-task-wizard"
            _consistency_fixture(wizard_root, mutation)
            result = loader.validate_registry(wizard_root)
            joined = "\n".join(str(item) for item in result.get("problems", []))
            if result.get("status") != "FAIL" or expected not in joined:
                problems.append(
                    f"registry consistency fixture {mutation} did not fail with {expected!r}: {joined!r}"
                )
    with tempfile.TemporaryDirectory() as temporary:
        wizard_root = Path(temporary) / "wuyong-task-wizard"
        _consistency_fixture(wizard_root, "absolute-interpreter-and-repo-script")
        result = loader.validate_registry(wizard_root)
        if result.get("status") != "PASS":
            problems.append(
                "registry consistency fixture absolute-interpreter-and-repo-script "
                f"did not pass: {result.get('problems', [])!r}"
            )
    return problems


def _command_path_compatibility_selftest(loader: Any) -> list[str]:
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as temporary:
        repo_root = Path(temporary) / "repo"
        scripts_root = repo_root / "scripts"
        scripts_root.mkdir(parents=True)
        for name in ("check.py", "check.sh", "check.ps1"):
            (scripts_root / name).write_text("# fixture\n", encoding="utf-8")
        absolute_python = (scripts_root / "check.py").resolve().as_posix()
        positive_cases = {
            "posix-absolute-interpreter": (
                '"/usr/bin/python3" scripts/check.py',
                {"scripts/check.py"},
            ),
            "posix-shell-position": (
                "bash ./scripts/check.sh",
                {"scripts/check.sh"},
            ),
            "windows-relative-python": (
                r"py -3 .\scripts\check.py",
                {"scripts/check.py"},
            ),
            "windows-absolute-interpreter": (
                r'"C:\Python311\python.exe" .\scripts\check.py',
                {"scripts/check.py"},
            ),
            "powershell-file": (
                r"powershell.exe -File .\scripts\check.ps1",
                {"scripts/check.ps1"},
            ),
            "powershell-call-operator": (
                r'''pwsh -Command "& '.\scripts\check.ps1'"''',
                {"scripts/check.ps1"},
            ),
            "absolute-repository-script": (
                f'python3 "{absolute_python}"',
                {"scripts/check.py"},
            ),
        }
        for case, (command, expected) in positive_cases.items():
            artifacts = loader._command_file_tokens(command)
            canonical: set[str] = set()
            errors: list[str] = []
            for artifact in artifacts:
                normalized, error = loader._command_repo_file(repo_root, artifact)
                if error or normalized is None:
                    errors.append(f"{artifact}: {error}")
                else:
                    canonical.add(normalized)
            expected_canonical = {
                value.casefold() if os.name == "nt" else value for value in expected
            }
            if errors or canonical != expected_canonical:
                problems.append(
                    f"command compatibility fixture {case} mismatch: "
                    f"artifacts={artifacts!r}, canonical={sorted(canonical)!r}, "
                    f"errors={errors!r}"
                )

        outside = Path(temporary) / "outside.ps1"
        outside.write_text("# outside\n", encoding="utf-8")
        negative_cases = {
            "parent-escape": ("../outside.ps1", "escapes the repository root"),
            "absolute-outside-repository": (
                outside.resolve().as_posix(),
                "absolute script is outside the repository",
            ),
            "windows-absolute-outside-repository": (
                r"C:\outside\bad.ps1",
                "absolute script is outside the repository",
            ),
        }
        for case, (artifact, expected_error) in negative_cases.items():
            normalized, error = loader._command_repo_file(repo_root, artifact)
            if normalized is not None or error != expected_error:
                problems.append(
                    f"command compatibility fixture {case} did not fail closed: "
                    f"normalized={normalized!r}, error={error!r}"
                )
        outside_command = f'python3 "{outside.resolve().as_posix()}"'
        outside_artifacts = loader._command_file_tokens(outside_command)
        if len(outside_artifacts) != 1:
            problems.append(
                "command compatibility fixture absolute-outside command did not isolate "
                f"the script artifact: {outside_artifacts!r}"
            )
        elif loader._command_repo_file(repo_root, outside_artifacts[0])[1] != (
            "absolute script is outside the repository"
        ):
            problems.append(
                "command compatibility fixture absolute-outside command did not fail closed"
            )
    return problems


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    loader = load_loader()
    listed_result = loader.command_list(WIZARD_ROOT)
    listed_records = {
        str(item.get("module_id") or ""): item
        for item in listed_result.get("modules", [])
        if isinstance(item, dict)
    }

    if listed_result.get("module_bodies_loaded") != 0:
        problems.append("startup/list must load zero MODULE.md bodies")
    if listed_result.get("loaded_module_count") != 0:
        problems.append("startup/list must report zero loaded modules")
    if set(listed_records) != EXPECTED_MODULES:
        problems.append(
            "registered module set mismatch: "
            f"expected={sorted(EXPECTED_MODULES)!r}, "
            f"actual={sorted(listed_records)!r}"
        )
    for module_id, record in listed_records.items():
        entry = ROOT / str(record.get("entry") or "")
        capability = ROOT / str(record.get("capability") or "")
        if not entry.is_file():
            problems.append(f"{module_id}: entry does not exist: {entry}")
        if not capability.is_file():
            problems.append(f"{module_id}: capability does not exist: {capability}")
    diagram_summary = listed_records.get("wuyong-diagram-designer", {})
    diagram_activation = diagram_summary.get("activation")
    if not isinstance(diagram_activation, dict) or diagram_activation.get("kind") != "python-cli":
        problems.append("diagram module list summary lacks its python-cli activation contract")

    direct_route_modules: dict[str, list[str]] = {}
    for route in DIRECT_ROUTES:
        result = loader.command_route(WIZARD_ROOT, route)
        loaded = loaded_ids(result)
        direct_route_modules[route] = sorted(loaded)
        if result.get("status") != "PASS":
            problems.append(f"{route}: direct route resolution failed")
        if loaded:
            problems.append(f"{route}: Direct Execution loaded modules {sorted(loaded)}")
        if result.get("module_bodies_loaded") != 0:
            problems.append(f"{route}: Direct Execution loaded a Module body")

    explicit_route_modules: dict[str, list[str]] = {}
    for route, expected in EXPLICIT_ROUTE_REQUIREMENTS.items():
        result = loader.command_route(WIZARD_ROOT, route)
        loaded = loaded_ids(result)
        explicit_route_modules[route] = sorted(loaded)
        missing = expected - loaded
        if missing:
            problems.append(f"{route}: missing routed capability {sorted(missing)}")
        unexpected = loaded - EXPECTED_MODULES
        if unexpected:
            problems.append(f"{route}: loaded unregistered capability {sorted(unexpected)}")
        if route == "diagram":
            target = [
                record
                for record in result.get("records", [])
                if isinstance(record, dict) and record.get("module_id") == "wuyong-diagram-designer"
            ]
            if len(target) != 1 or not isinstance(target[0].get("activation"), dict):
                problems.append("diagram route did not return the registered activation contract")

    resolved_diagram = loader.command_resolve(WIZARD_ROOT, "wuyong-diagram-designer")
    resolved_targets = [
        record
        for record in resolved_diagram.get("records", [])
        if isinstance(record, dict) and record.get("module_id") == "wuyong-diagram-designer"
    ]
    if (
        resolved_diagram.get("status") != "PASS"
        or len(resolved_targets) != 1
        or not isinstance(resolved_targets[0].get("activation"), dict)
    ):
        problems.append("explicit diagram resolution did not expose activation metadata")

    registry_validation = loader.validate_registry(WIZARD_ROOT)
    if registry_validation.get("status") != "PASS":
        problems.append(
            "loader registry validation failed: "
            f"{registry_validation.get('problems', [])!r}"
        )
    problems.extend(_registry_consistency_selftest(loader))
    problems.extend(_command_path_compatibility_selftest(loader))

    loader_source = LOADER_PATH.read_text(encoding="utf-8-sig")
    leaked = sorted(module for module in REMOVED_MODULES if module in loader_source)
    if leaked:
        problems.append(f"internal loader retains retired Module names: {leaked}")
    foundation = WIZARD_ROOT / "internal-runtime" / "foundation"
    if not foundation.is_dir():
        problems.append("deterministic internal-runtime/foundation package is missing")
    if "wuyong-runtime-foundation" in listed_records:
        problems.append("foundation code package must not remain a routed Module")

    return {
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
        "registered_modules": sorted(listed_records),
        "direct_route_modules": direct_route_modules,
        "explicit_route_modules": explicit_route_modules,
        "startup_module_bodies_loaded": listed_result.get("module_bodies_loaded"),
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
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
