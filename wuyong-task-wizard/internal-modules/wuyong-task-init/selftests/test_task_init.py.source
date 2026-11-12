#!/usr/bin/env python3
"""End-to-end acceptance suite for wuyong-task-init.

All target-project writes happen under TemporaryDirectory. Windows symlink cases are
reported as SKIP only when the host returns the documented privilege error 1314.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable


MODULE_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = MODULE_ROOT.parents[2]
SCRIPTS_ROOT = MODULE_ROOT / "scripts"
FIXTURES_ROOT = Path(__file__).resolve().parent / "fixtures"
CLI = SCRIPTS_ROOT / "task_init.py"
sys.path.insert(0, str(SCRIPTS_ROOT))

import task_init_lib as task_init_module  # noqa: E402

from task_init_lib import (  # noqa: E402
    AGENTS_BEGIN,
    AGENTS_END,
    MINIMAL_ARTIFACT_PATHS,
    TaskInitError,
    apply_transaction,
    protected_tree_snapshot,
    sha256_bytes,
    validate_schema_value,
)


class AcceptanceFailure(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AcceptanceFailure(message)


def run_cli(
    project_root: Path,
    command: str,
    *arguments: str,
    expected_codes: tuple[int, ...] = (0,),
) -> dict:
    process = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(CLI),
            command,
            "--project-root",
            str(project_root),
            *arguments,
            "--format",
            "json",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        text=True,
        encoding="utf-8",
        errors="strict",
    )
    try:
        output = json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise AcceptanceFailure(
            f"{command} returned non-JSON output\nstdout={process.stdout}\nstderr={process.stderr}"
        ) from exc
    check(
        process.returncode in expected_codes,
        f"{command} exit={process.returncode}, expected={expected_codes}, output={output}, stderr={process.stderr}",
    )
    return output


def copy_fixture(name: str, destination: Path) -> None:
    shutil.copytree(FIXTURES_ROOT / name, destination)


def initialize_arguments(*, with_integrations: bool = False) -> list[str]:
    arguments = [
        "--mode",
        "existing-project",
        "--write-authorized",
        "--agents-md-write-authorized",
    ]
    if with_integrations:
        arguments.extend(["--code-map-write-authorized", "--business-map-write-authorized"])
    return arguments


def assert_five_artifacts(root: Path) -> None:
    for relative in MINIMAL_ARTIFACT_PATHS:
        check((root / relative).is_file(), f"missing minimum artifact {relative}")


def update_manifest_artifact(root: Path, relative: str, content: bytes) -> None:
    manifest_path = root / "project.init-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for item in manifest["artifacts"]:
        if item["path"] == relative:
            item["sha256"] = hashlib.sha256(content).hexdigest()
            item["size"] = len(content)
            break
    else:
        raise AcceptanceFailure(f"manifest artifact is missing: {relative}")
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def domain_artifact_paths(root: Path) -> list[str]:
    manifest = json.loads((root / "project.init-manifest.json").read_text(encoding="utf-8"))
    return sorted(
        str(item["path"])
        for item in manifest["artifacts"]
        if str(item["path"]).startswith((".code-map/", "docs/knowledge/", "knowledge/"))
    )


def load_profile(root: Path) -> dict:
    return json.loads((root / "project.agent-profile.json").read_text(encoding="utf-8"))


def projection_reference_paths(projection: dict) -> list[str]:
    return sorted(
        str(item["path"])
        for item in projection.get("references", [])
        if isinstance(item, dict) and item.get("path")
    )


def complete_decision_record(title: str = "Use JSON for project metadata") -> str:
    return (
        f"# {title}\n\n"
        "## Context\n\n"
        "Project metadata needs one deterministic representation.\n\n"
        "## Decision\n\n"
        "Use JSON-compatible project metadata.\n\n"
        "## Consequences\n\n"
        "Consumers can validate the same representation without optional dependencies.\n"
    )


def case_module_structure_and_public_boundary() -> None:
    required = (
        "MODULE.md",
        "VERSION",
        "module.capability.json",
        "references/project-init-contract.md",
        "references/project-profile-rules.md",
        "references/existing-project-policy.md",
        "references/greenfield-project-policy.md",
        "references/code-map-integration.md",
        "references/business-map-integration.md",
        "references/constraint-derivation-rules.md",
        "references/agents-md-update-policy.md",
        "references/refresh-and-freshness-policy.md",
        "templates/project-agent-profile.schema.json",
        "templates/project-agent-profile.example.json",
        "templates/project-scope-policy.schema.json",
        "templates/project-scope-policy.example.yaml",
        "templates/project-verification-profile.schema.json",
        "templates/project-verification-profile.example.yaml",
        "templates/project-command-catalog.schema.json",
        "templates/project-command-catalog.example.yaml",
        "templates/project-init-manifest.schema.json",
        "templates/project-init-report-template.md",
        "templates/agents-md-managed-section-template.md",
        "scripts/task_init.py",
        "scripts/detect_project.py",
        "scripts/build_project_profile.py",
        "scripts/derive_project_constraints.py",
        "scripts/merge_agents_md.py",
        "scripts/validate_project_init.py",
        "scripts/check_project_freshness.py",
        "scripts/self-test.sh",
        "selftests/test_task_init.py",
    )
    missing = [relative for relative in required if not (MODULE_ROOT / relative).is_file()]
    check(not missing, f"module structure missing files: {missing}")
    check(not (REPOSITORY_ROOT / "wuyong-task-init").exists(), "root-level public task-init exists")
    module_capability = json.loads((MODULE_ROOT / "module.capability.json").read_text(encoding="utf-8"))
    check(module_capability["module"]["public_discoverable"] is False, "module is discoverable")
    check(module_capability["routing"]["wizard_branches"] == ["project-init"], "module route")
    module_registry = json.loads(
        (
            REPOSITORY_ROOT
            / "wuyong-task-wizard"
            / "internal-modules"
            / "registry.json"
        ).read_text(encoding="utf-8")
    )
    check(module_registry["internal_module_count"] == 7, "internal module count")
    task_init_rows = [
        item for item in module_registry["modules"] if item.get("module_id") == "wuyong-task-init"
    ]
    check(len(task_init_rows) == 1, "task-init registry row count")
    version_text = (REPOSITORY_ROOT / "wuyong-skill-versions.md").read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", version_text, re.DOTALL)
    check(match is not None, "installable skill registry JSON block")
    installable = json.loads(match.group(1))
    installable_rows = installable.get("skills")
    check(isinstance(installable_rows, list), "installable skill rows")
    installable_names = [
        str(item.get("name") or "")
        for item in installable_rows
        if isinstance(item, dict)
    ]
    check(
        len(installable_names) == len(installable_rows)
        and "" not in installable_names
        and len(installable_names) == len(set(installable_names)),
        "installable skill names are non-empty and unique",
    )
    check(
        installable["installable_skill_count"] == len(installable_names),
        "installable skill count matches canonical rows",
    )
    check(installable["public_entry"] == "wuyong-task-wizard", "public entry")
    check(
        all(item["name"] != "wuyong-task-init" for item in installable["skills"]),
        "task-init leaked into installable registry",
    )


def case_bundled_examples_match_schemas() -> None:
    example_schemas = {
        "project-agent-profile.example.json": "project-agent-profile.schema.json",
        "project-command-catalog.example.yaml": "project-command-catalog.schema.json",
        "project-scope-policy.example.yaml": "project-scope-policy.schema.json",
        "project-verification-profile.example.yaml": "project-verification-profile.schema.json",
    }
    problems: list[str] = []
    for example_name, schema_name in example_schemas.items():
        example_path = MODULE_ROOT / "templates" / example_name
        schema_path = MODULE_ROOT / "templates" / schema_name
        try:
            example = json.loads(example_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append(f"{example_name}: not JSON-compatible YAML: {exc}")
            continue
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        schema_errors: list[str] = []
        validate_schema_value(example, schema, example_name, schema_errors)
        problems.extend(schema_errors)
    check(not problems, f"bundled example contract drift: {problems}")

    profile_schema = json.loads(
        (MODULE_ROOT / "templates" / "project-agent-profile.schema.json").read_text(
            encoding="utf-8"
        )
    )
    profile_example = json.loads(
        (MODULE_ROOT / "templates" / "project-agent-profile.example.json").read_text(
            encoding="utf-8"
        )
    )
    schema_knowledge = profile_schema.get("properties", {}).get("knowledge", {})
    example_knowledge = profile_example.get("knowledge", {})
    check(
        {"domainLanguage", "decisionRecords"}
        <= set(schema_knowledge.get("properties", {})),
        "knowledge projection fields are missing from the schema",
    )
    check(
        {"domainLanguage", "decisionRecords"} <= set(example_knowledge),
        "knowledge projection fields are missing from the bundled example",
    )
    check(
        "domainLanguage" not in profile_example and "decisionRecords" not in profile_example,
        "knowledge projections leaked into the profile top level",
    )
    legacy_profile = json.loads(json.dumps(profile_example))
    legacy_profile["knowledge"].pop("domainLanguage", None)
    legacy_profile["knowledge"].pop("decisionRecords", None)
    legacy_errors: list[str] = []
    validate_schema_value(
        legacy_profile,
        profile_schema,
        "legacy-project-agent-profile",
        legacy_errors,
    )
    check(
        not legacy_errors,
        f"legacy profile without optional projections is incompatible: {legacy_errors}",
    )


def case_read_only_plan() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-plan-") as temporary:
        root = Path(temporary) / "project"
        copy_fixture("existing-project", root)
        before = {path.relative_to(root).as_posix() for path in root.rglob("*")}
        result = run_cli(root, "plan", "--mode", "existing-project")
        after = {path.relative_to(root).as_posix() for path in root.rglob("*")}
        check(result["status"] == "planned", "plan status")
        check(result["writes"] == [], "plan must report no writes")
        check(before == after, "plan changed target tree")


def case_existing_project_and_idempotency() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-existing-") as temporary:
        root = Path(temporary) / "project"
        copy_fixture("existing-project", root)
        agents_fixture = (FIXTURES_ROOT / "existing-agents-md" / "AGENTS.md").read_text(encoding="utf-8")
        (root / "AGENTS.md").write_text(agents_fixture, encoding="utf-8")
        protected_before = protected_tree_snapshot(root)
        result = run_cli(
            root,
            "initialize",
            *initialize_arguments(with_integrations=True),
            expected_codes=(0, 3),
        )
        check(result["status"] == "pass", "complete project initialization did not pass")
        assert_five_artifacts(root)
        check(protected_tree_snapshot(root) == protected_before, "source, tests, or build file changed")
        catalog = json.loads((root / "project.command-catalog.yaml").read_text(encoding="utf-8"))
        build_rows = catalog["build"]
        check(build_rows and build_rows[0]["source"]["file"] == "package.json", "build command source")
        check(build_rows[0]["executionStatus"] == "unverified", "command execution must remain unverified")
        profile = json.loads((root / "project.agent-profile.json").read_text(encoding="utf-8"))
        check(profile["architecture"]["modules"][0]["confidence"] == "possible", "module confidence")
        check(profile["knowledge"]["freshness"]["codeMap"] == "ready", "code-map bundle was not ready")
        code_plan = json.loads((root / ".code-map" / "扫描计划.json").read_text(encoding="utf-8"))
        serialized_plan = json.dumps(code_plan, ensure_ascii=False)
        check("未验证" in serialized_plan, "static code-map candidates must remain unverified")
        knowledge_files = sorted(
            path.relative_to(root / "docs" / "knowledge").as_posix()
            for path in (root / "docs" / "knowledge").rglob("*")
            if path.is_file()
        )
        for required in (
            "sources/source-registry.yml",
            "graph/ontology.yml",
            "graph/graph-manifest.json",
        ):
            check(required in knowledge_files, f"business-map bootstrap missing {required}")
        merged_agents = (root / "AGENTS.md").read_text(encoding="utf-8")
        check(agents_fixture.strip() in merged_agents, "existing AGENTS.md content was not preserved")
        check(merged_agents.count(AGENTS_BEGIN) == 1, "managed section begin marker count")
        check(merged_agents.count(AGENTS_END) == 1, "managed section end marker count")
        first_hashes = {
            path.relative_to(root).as_posix(): sha256_bytes(path.read_bytes())
            for path in root.rglob("*")
            if path.is_file()
        }
        second = run_cli(
            root,
            "initialize",
            *initialize_arguments(with_integrations=True),
            expected_codes=(0, 3),
        )
        second_hashes = {
            path.relative_to(root).as_posix(): sha256_bytes(path.read_bytes())
            for path in root.rglob("*")
            if path.is_file()
        }
        check(second["status"] == "unchanged", f"second initialize not unchanged: {second}")
        check(first_hashes == second_hashes, "idempotent initialize changed file digests")
        validated = run_cli(root, "validate", "--strict")
        check(validated["status"] == "pass", "strict validate must pass for fresh structural baseline")


def case_agents_merge_conflict() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-agents-") as temporary:
        root = Path(temporary)
        complete = task_init_module.managed_agents_section([], "docs/knowledge")
        missing_end = complete.rsplit(AGENTS_END, 1)[0].rstrip("\r\n")
        (root / "AGENTS.md").write_text(
            f"user prefix\n\n{missing_end}\n",
            encoding="utf-8",
        )
        result = run_cli(
            root,
            "initialize",
            *initialize_arguments(),
            expected_codes=(0, 3),
        )
        repaired = (root / "AGENTS.md").read_text(encoding="utf-8")
        check(repaired.count(AGENTS_BEGIN) == 1 and repaired.count(AGENTS_END) == 1, "marker repair")
        check("user prefix" in repaired, "AGENTS repair changed user prefix")
        backups = list(root.glob("AGENTS.md.wuyong-task-init-backup-*.md"))
        check(len(backups) == 1, "marker repair did not preserve a backup")

    with tempfile.TemporaryDirectory(prefix="task-init-agents-trailing-user-") as temporary:
        root = Path(temporary)
        complete = task_init_module.managed_agents_section([], "docs/knowledge")
        missing_end = complete.rsplit(AGENTS_END, 1)[0].rstrip("\r\n")
        original = (
            f"user prefix\n\n{missing_end}\n\n"
            "## User Trailing Rules\n\nDO NOT DELETE\n"
        )
        agents = root / "AGENTS.md"
        agents.write_text(original, encoding="utf-8")
        result = run_cli(root, "initialize", expected_codes=(2,))
        check(
            result["reasonCode"] == "agents_managed_section_boundary_ambiguous",
            "single missing marker with trailing user content was not ambiguous",
        )
        check(agents.read_text(encoding="utf-8") == original, "ambiguous repair changed active user content")
        check(
            not list(root.glob("AGENTS.md.wuyong-task-init-backup-*.md")),
            "ambiguous repair wrote a backup before transaction admission",
        )

    with tempfile.TemporaryDirectory(prefix="task-init-agents-ambiguous-") as temporary:
        root = Path(temporary)
        (root / "AGENTS.md").write_text(
            f"{AGENTS_BEGIN}\n{AGENTS_BEGIN}\nambiguous\n{AGENTS_END}\n",
            encoding="utf-8",
        )
        result = run_cli(root, "initialize", expected_codes=(2,))
        check(result["reasonCode"] == "agents_managed_section_boundary_ambiguous", "ambiguous marker boundary")


def case_greenfield() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-greenfield-") as temporary:
        root = Path(temporary) / "empty-project"
        root.mkdir()
        before = set(root.iterdir())
        result = run_cli(
            root,
            "initialize",
            "--mode",
            "greenfield-project",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(0, 3),
        )
        check(result["status"] == "pass", "greenfield bootstrap did not complete")
        assert_five_artifacts(root)
        check(not (root / ".git").exists(), "greenfield initialization performed git init")
        check(not (root / "node_modules").exists(), "greenfield initialization installed dependencies")
        manifest = json.loads((root / "project.init-manifest.json").read_text(encoding="utf-8"))
        check(manifest["project"]["mode"] == "greenfield-project", "greenfield mode")
        check(before == set(), "greenfield fixture was not empty")


def case_projection_initializes_all_project_local_artifacts() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-five-artifacts-") as temporary:
        root = Path(temporary)
        result = run_cli(
            root,
            "initialize",
            "--mode",
            "greenfield-project",
            "--write-authorized",
            expected_codes=(0,),
        )
        check(result["status"] == "pass", f"unexpected initialization result: {result}")
        generated = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
        }
        check(set(MINIMAL_ARTIFACT_PATHS).issubset(generated), "minimum project artifacts missing")
        check("AGENTS.md" in generated, "managed AGENTS artifact missing")
        check(".code-map/扫描计划.json" in generated, "code-map artifact missing")
        check(".code-map/code-map.json" in generated, "canonical code-map graph missing")
        check(".code-map/index/manifest.json" in generated, "canonical code-map manifest missing")
        check("docs/knowledge/sources/source-registry.yml" in generated, "business source registry missing")
        check("docs/knowledge/graph/ontology.yml" in generated, "business ontology missing")
        planned = run_cli(root, "plan", "--mode", "greenfield-project")
        check(
            planned["recommendedFiles"] == list(MINIMAL_ARTIFACT_PATHS),
            f"plan changed the five-file baseline: {planned['recommendedFiles']}",
        )


def case_existing_unified_glossary_is_referenced() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-domain-glossary-") as temporary:
        root = Path(temporary)
        glossary = root / "docs" / "GLOSSARY.md"
        domain_glossary = root / "docs" / "domain-glossary.md"
        glossary.parent.mkdir(parents=True)
        glossary.write_text(
            "# Unified Glossary\n\n"
            "- Project baseline: the five project-init configuration files.\n",
            encoding="utf-8",
        )
        domain_glossary.write_text(
            "# Domain Glossary\n\n"
            "- Decision record: a durable rationale with explicit tradeoffs.\n",
            encoding="utf-8",
        )
        before = {
            "docs/GLOSSARY.md": glossary.read_bytes(),
            "docs/domain-glossary.md": domain_glossary.read_bytes(),
        }
        run_cli(
            root,
            "initialize",
            "--write-authorized",
            expected_codes=(0,),
        )
        projection = load_profile(root)["knowledge"]["domainLanguage"]
        check(
            projection["role"] == "authoritative_input",
            f"user-maintained glossary role is incorrect: {projection}",
        )
        check(
            projection["authoritySource"] == "user_maintained_domain_doc",
            f"user-maintained glossary authority is incorrect: {projection}",
        )
        check(
            "projectionOnly" not in projection and "sourceOfTruth" not in projection,
            f"conflicting legacy authority fields remain: {projection}",
        )
        check(
            projection["status"] == "referenced",
            f"domain language status was not explicit/review-safe: {projection}",
        )
        check(
            "docs/GLOSSARY.md" in projection_reference_paths(projection),
            f"unified glossary was not referenced: {projection}",
        )
        check(
            "docs/domain-glossary.md" in projection_reference_paths(projection),
            f"domain-glossary.md was not referenced: {projection}",
        )
        check(
            glossary.read_bytes() == before["docs/GLOSSARY.md"],
            "existing unified glossary was modified",
        )
        check(
            domain_glossary.read_bytes() == before["docs/domain-glossary.md"],
            "existing domain glossary was modified",
        )


def case_existing_context_and_domain_description_are_referenced() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-domain-context-") as temporary:
        root = Path(temporary)
        context = root / "CONTEXT.md"
        domain_description = root / "docs" / "领域说明.md"
        domain_description.parent.mkdir(parents=True)
        context.write_text(
            "# Project Context\n\nCanonical names are maintained by the existing project.\n",
            encoding="utf-8",
        )
        domain_description.write_text(
            "# 领域说明\n\n本文件是已有项目领域语言来源。\n",
            encoding="utf-8",
        )
        before = {
            "CONTEXT.md": context.read_bytes(),
            "docs/领域说明.md": domain_description.read_bytes(),
        }
        run_cli(root, "initialize", "--write-authorized", expected_codes=(0,))
        projection = load_profile(root)["knowledge"]["domainLanguage"]
        references = projection_reference_paths(projection)
        check(
            projection["role"] == "authoritative_input"
            and projection["authoritySource"] == "user_maintained_domain_doc",
            f"domain context authority role is incorrect: {projection}",
        )
        check("CONTEXT.md" in references, f"CONTEXT.md was not referenced: {projection}")
        check(
            "docs/领域说明.md" in references,
            f"domain description was not referenced: {projection}",
        )
        check("terms" not in projection, "domain context was copied into the profile")
        check("claims" not in projection, "domain claims were copied into the profile")
        check(context.read_bytes() == before["CONTEXT.md"], "CONTEXT.md was modified")
        check(
            domain_description.read_bytes() == before["docs/领域说明.md"],
            "domain description was modified",
        )


def case_business_knowledge_projection_is_reference_only() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-domain-business-map-") as temporary:
        root = Path(temporary)
        write_valid_domain_providers(root)
        run_cli(
            root,
            "initialize",
            "--write-authorized",
            expected_codes=(3,),
        )
        projection = load_profile(root)["knowledge"]["domainLanguage"]
        references = projection_reference_paths(projection)
        check(
            projection["role"] == "projection",
            f"business domain reference is not a projection: {projection}",
        )
        check(
            projection["authoritySource"] == "business_map",
            f"business-map was not retained as the fact source: {projection}",
        )
        check(
            "projectionOnly" not in projection and "sourceOfTruth" not in projection,
            f"business projection still has conflicting authority fields: {projection}",
        )
        check(
            any(path.startswith("docs/knowledge/") for path in references),
            f"business-map references were not projected: {projection}",
        )
        check("terms" not in projection, "profile copied domain terms into a parallel fact source")
        check("claims" not in projection, "profile copied claims into a parallel fact source")
        serialized = json.dumps(projection, ensure_ascii=False)
        check(
            "GenericObject has a documented public concept page" not in serialized,
            "profile copied Business Map claim text",
        )


def case_missing_glossary_creates_no_empty_files() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-no-empty-knowledge-") as temporary:
        root = Path(temporary)
        run_cli(
            root,
            "initialize",
            "--mode",
            "greenfield-project",
            "--write-authorized",
            expected_codes=(0,),
        )
        profile = load_profile(root)
        check(
            profile["knowledge"]["domainLanguage"]["references"] == [],
            "missing glossary produced invented references: "
            f"{profile['knowledge']['domainLanguage']}",
        )
        forbidden_names = {
            "context.md",
            "adr.md",
            "decisions.md",
            "glossary.md",
            "terminology.md",
        }
        created = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file() and path.name.lower() in forbidden_names
        }
        check(not created, f"empty context/glossary/ADR placeholders were created: {sorted(created)}")


def case_existing_decision_directory_is_referenced() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-decision-records-") as temporary:
        root = Path(temporary)
        decision_root = root / "docs" / "adr"
        decision_root.mkdir(parents=True)
        complete = decision_root / "0001-use-json.md"
        incomplete = decision_root / "0002-empty-consequences.md"
        complete.write_text(complete_decision_record(), encoding="utf-8")
        incomplete.write_text(
            "# Incomplete decision\n\n"
            "## Context\n\nA context exists.\n\n"
            "## Decision\n\nA decision exists.\n\n"
            "## Consequences\n\n",
            encoding="utf-8",
        )
        before = {
            complete.name: complete.read_bytes(),
            incomplete.name: incomplete.read_bytes(),
        }
        run_cli(root, "initialize", "--write-authorized", expected_codes=(0,))
        projection = load_profile(root)["knowledge"]["decisionRecords"]
        check(
            projection["status"] == "review_required",
            f"incomplete decision evidence was not explicit/review-safe: {projection}",
        )
        check(
            projection["roots"] == ["docs/adr"],
            f"important decision root was not projected: {projection}",
        )
        check(
            projection_reference_paths(projection) == ["docs/adr/0001-use-json.md"],
            f"complete/incomplete decision filtering is wrong: {projection}",
        )
        candidates = projection.get("reviewRequiredCandidates", [])
        check(
            any(
                isinstance(item, dict)
                and item.get("path") == "docs/adr/0002-empty-consequences.md"
                and item.get("missingSections") == ["consequences"]
                for item in candidates
            ),
            f"incomplete decision was not retained as review-required evidence: {projection}",
        )
        check(complete.read_bytes() == before[complete.name], "complete decision record was modified")
        check(
            incomplete.read_bytes() == before[incomplete.name],
            "incomplete decision candidate was modified",
        )


def case_decision_rule_requires_all_three_and_creates_nothing() -> None:
    rule = getattr(task_init_module, "decision_record_required", None)
    check(callable(rule), "decision_record_required helper is missing")
    with tempfile.TemporaryDirectory(prefix="task-init-decision-rule-") as temporary:
        root = Path(temporary)
        for durable_impact in (False, True):
            for real_alternatives_and_tradeoffs in (False, True):
                for future_rationale_value in (False, True):
                    actual = rule(
                        durable_impact=durable_impact,
                        real_alternatives_and_tradeoffs=real_alternatives_and_tradeoffs,
                        future_rationale_value=future_rationale_value,
                    )
                    expected = (
                        durable_impact
                        and real_alternatives_and_tradeoffs
                        and future_rationale_value
                    )
                    check(
                        actual is expected,
                        "decision record rule is not an ALL condition "
                        "for "
                        f"{(durable_impact, real_alternatives_and_tradeoffs, future_rationale_value)}",
                    )
        check(list(root.iterdir()) == [], "decision rule evaluation created a placeholder file")


def case_agents_projection_rules_preserve_outside_content() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-agents-projection-") as temporary:
        root = Path(temporary)
        user_content = "# User Rules\n\nKeep this exact text outside managed markers.  "
        (root / "AGENTS.md").write_text(user_content, encoding="utf-8")
        run_cli(
            root,
            "initialize",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(0,),
        )
        merged = (root / "AGENTS.md").read_text(encoding="utf-8")
        check(
            merged[: len(user_content)] == user_content,
            "AGENTS.md marker-external bytes changed before the managed section",
        )
        check(
            merged[len(user_content) :].startswith("\n\n" + AGENTS_BEGIN),
            "AGENTS.md managed section did not use a non-destructive separator",
        )
        for required in (
            "project.agent-profile.json#/knowledge/domainLanguage",
            "project.agent-profile.json#/knowledge/decisionRecords",
            "project.init-manifest.json#/freshness/inputs/profileProjection",
            "durable_impact",
            "real_alternatives_and_tradeoffs",
            "future_rationale_value",
            "Context",
            "Decision",
            "Consequences",
            "不创建空 `CONTEXT.md`、`ADR.md` 或 `docs/DECISIONS.md`",
        ):
            check(required in merged, f"managed AGENTS projection rule is missing: {required}")
        check(merged.count(AGENTS_BEGIN) == 1, "managed begin marker duplicated")
        check(merged.count(AGENTS_END) == 1, "managed end marker duplicated")
        repeated = run_cli(
            root,
            "initialize",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(0, 3),
        )
        check(repeated["status"] == "unchanged", f"AGENTS merge rerun changed state: {repeated}")
        check(
            (root / "AGENTS.md").read_text(encoding="utf-8") == merged,
            "AGENTS merge rerun changed marker-external bytes",
        )


def case_agents_merge_preserves_bom_crlf_and_marker_external_bytes() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-agents-byte-preserving-") as temporary:
        root = Path(temporary)
        agents = root / "AGENTS.md"
        bom = b"\xef\xbb\xbf"
        original_without_markers = bom + (
            "# User Rules\r\n"
            "\r\n"
            "CRLF content and trailing spaces stay exact.  "
        ).encode("utf-8")
        agents.write_bytes(original_without_markers)
        run_cli(
            root,
            "initialize",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(0,),
        )
        first = agents.read_bytes()
        check(
            first.startswith(original_without_markers),
            "first managed insertion changed BOM/CRLF/no-EOF/trailing-space bytes",
        )
        check(
            b"\r\n<!-- BEGIN WUYONG TASK INIT MANAGED SECTION -->\r\n" in first,
            "first managed insertion did not follow the existing CRLF convention",
        )

        begin_marker = AGENTS_BEGIN.encode("utf-8")
        end_marker = AGENTS_END.encode("utf-8")
        first_begin = first.index(begin_marker)
        first_end = first.index(end_marker) + len(end_marker)
        prefix = first[:first_begin]
        suffix = b"\r\n\r\n# Tail\r\nKeep tail without EOF newline.  "
        agents.write_bytes(first[:first_end] + suffix)
        security = root / "security" / "policy.md"
        security.parent.mkdir()
        security.write_text("# Security Policy\n", encoding="utf-8")
        run_cli(
            root,
            "refresh",
            "--target",
            "project-profile",
            "--target",
            "freshness-record",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(0,),
        )
        updated = agents.read_bytes()
        begin = updated.index(begin_marker)
        end = updated.index(end_marker) + len(end_marker)
        check(updated[:begin] == prefix, "managed update changed marker-external prefix bytes")
        check(updated[end:] == suffix, "managed update changed marker-external suffix bytes")
        check(
            b"\r\n- " in updated[begin:end],
            "managed update did not preserve the existing CRLF convention",
        )
        repeated = run_cli(
            root,
            "refresh",
            "--target",
            "project-profile",
            "--target",
            "freshness-record",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(0, 3),
        )
        check(repeated["status"] == "unchanged", f"byte-preserving rerun changed state: {repeated}")
        check(agents.read_bytes() == updated, "byte-preserving rerun changed AGENTS.md")


def case_projection_initialize_is_idempotent() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-projection-idempotent-") as temporary:
        root = Path(temporary)
        (root / "docs" / "adr").mkdir(parents=True)
        (root / "docs" / "GLOSSARY.md").write_text(
            "# Glossary\n\n- Baseline: project metadata.\n",
            encoding="utf-8",
        )
        (root / "docs" / "adr" / "0001.md").write_text(
            complete_decision_record(),
            encoding="utf-8",
        )
        arguments = [
            "--mode",
            "existing-project",
            "--write-authorized",
            "--agents-md-write-authorized",
        ]
        run_cli(root, "initialize", *arguments, expected_codes=(0,))
        first_profile = load_profile(root)
        check(
            first_profile["knowledge"]["domainLanguage"]["references"],
            "domain projection is empty",
        )
        check(
            first_profile["knowledge"]["decisionRecords"]["references"],
            "decision projection is empty",
        )
        check(
            first_profile["knowledge"]["decisionRecords"]["status"] == "referenced",
            "complete decision projection status was not explicit",
        )
        first_hashes = {
            path.relative_to(root).as_posix(): sha256_bytes(path.read_bytes())
            for path in root.rglob("*")
            if path.is_file()
        }
        second = run_cli(root, "initialize", *arguments, expected_codes=(0, 3))
        second_hashes = {
            path.relative_to(root).as_posix(): sha256_bytes(path.read_bytes())
            for path in root.rglob("*")
            if path.is_file()
        }
        check(second["status"] == "unchanged", f"repeat initialize was not idempotent: {second}")
        check(first_hashes == second_hashes, "repeat initialize changed projection files")


def case_projection_freshness_cannot_be_rebased_without_profile_refresh() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-projection-freshness-") as temporary:
        root = Path(temporary)
        glossary = root / "docs" / "GLOSSARY.md"
        glossary.parent.mkdir(parents=True)
        glossary.write_text("# Glossary\n\n- Baseline: project metadata.\n", encoding="utf-8")
        run_cli(root, "initialize", "--write-authorized", expected_codes=(0,))
        manifest = json.loads((root / "project.init-manifest.json").read_text(encoding="utf-8"))
        inputs = manifest["freshness"]["inputs"]
        check("profileProjection" in inputs, "profile projections are absent from freshness inputs")
        initial_projection = inputs["profileProjection"]

        glossary.write_text(
            "# Glossary\n\n- Baseline: project metadata.\n- Slice: a bounded change.\n",
            encoding="utf-8",
        )
        stale = run_cli(root, "freshness", expected_codes=(3,))
        check(stale["status"] == "stale", f"glossary change was not stale: {stale}")
        check(
            "profileProjection" in stale["changedFreshnessInputs"],
            f"projection freshness cause is missing: {stale}",
        )

        run_cli(
            root,
            "refresh",
            "--target",
            "freshness-record",
            "--write-authorized",
            expected_codes=(0,),
        )
        freshness_only_manifest = json.loads(
            (root / "project.init-manifest.json").read_text(encoding="utf-8")
        )
        check(
            freshness_only_manifest["freshness"]["inputs"]["profileProjection"]
            == initial_projection,
            "freshness-only refresh rebased the project-profile projection",
        )
        still_stale = run_cli(root, "freshness", expected_codes=(3,))
        check(
            still_stale["status"] == "stale",
            f"freshness-only refresh washed stale profile evidence: {still_stale}",
        )

        run_cli(
            root,
            "refresh",
            "--target",
            "project-profile",
            "--target",
            "freshness-record",
            "--write-authorized",
            expected_codes=(0,),
        )
        check(
            run_cli(root, "freshness")["status"] == "fresh",
            "profile plus freshness refresh did not recover freshness",
        )


def case_legacy_domain_language_refreshes_to_authority_roles() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-legacy-domain-role-") as temporary:
        root = Path(temporary)
        glossary = root / "docs" / "GLOSSARY.md"
        glossary.parent.mkdir(parents=True)
        glossary.write_text("# Glossary\n\n- Scope: task boundary.\n", encoding="utf-8")
        run_cli(root, "initialize", "--write-authorized", expected_codes=(0,))
        profile_path = root / "project.agent-profile.json"
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        profile["knowledge"]["domainLanguage"] = {
            "projectionOnly": True,
            "status": "referenced",
            "sourceOfTruth": "project-domain-language",
            "references": [
                {
                    "path": "docs/GLOSSARY.md",
                    "kind": "unified-glossary",
                    "confidence": "unverified",
                }
            ],
        }
        legacy_content = (
            json.dumps(profile, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode("utf-8")
        profile_path.write_bytes(legacy_content)
        update_manifest_artifact(
            root,
            "project.agent-profile.json",
            legacy_content,
        )
        run_cli(
            root,
            "refresh",
            "--target",
            "project-profile",
            "--target",
            "freshness-record",
            "--write-authorized",
            expected_codes=(0,),
        )
        refreshed = load_profile(root)["knowledge"]["domainLanguage"]
        check(
            refreshed["role"] == "authoritative_input"
            and refreshed["authoritySource"] == "user_maintained_domain_doc",
            f"legacy profile was not migrated on refresh: {refreshed}",
        )
        check(
            "projectionOnly" not in refreshed and "sourceOfTruth" not in refreshed,
            f"legacy conflicting fields survived refresh: {refreshed}",
        )
        assert_five_artifacts(root)


def case_project_init_instruction_authorizes_repository_local_artifacts() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-projection-unauthorized-") as temporary:
        root = Path(temporary)
        source = root / "README.md"
        source.write_text("# Existing project\n", encoding="utf-8")
        initialized = run_cli(
            root,
            "initialize",
            expected_codes=(0, 3),
        )
        check(initialized["status"] == "pass", "implicit task authorization did not initialize")
        created = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
        }
        check(set(MINIMAL_ARTIFACT_PATHS).issubset(created), "base artifacts missing")
        check("AGENTS.md" in created and ".code-map/扫描计划.json" in created, "split flags still gated output")
        check(".code-map/code-map.json" in created, "Task Init did not persist the real Code Map bundle")
        check("docs/knowledge/sources/source-registry.yml" in created, "business bootstrap missing")
        profile = load_profile(root)
        check(
            profile["knowledge"]["domainLanguage"]["references"] == [],
            "empty business bootstrap invented domain references",
        )
        check(
            profile["knowledge"]["decisionRecords"]["references"] == [],
            "unauthorized decision references invented",
        )
        check(
            profile["knowledge"]["decisionRecords"]["status"] == "not_found",
            "missing decision projection status was not explicit",
        )


def git(root: Path, *arguments: str) -> None:
    process = subprocess.run(
        ["git", "-C", str(root), *arguments],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    check(process.returncode == 0, f"git {' '.join(arguments)} failed: {process.stderr}")


def make_repository(root: Path, filename: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", "fixture@example.invalid")
    git(root, "config", "user.name", "Task Init Fixture")
    (root / filename).write_text("fixture\n", encoding="utf-8")
    git(root, "add", filename)
    git(root, "commit", "-q", "-m", "fixture")


def case_multi_repository_boundary() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-multi-") as temporary:
        root = Path(temporary) / "workspace"
        root.mkdir()
        make_repository(root / "repo-a", "README.md")
        make_repository(root / "repo-b", "README.md")
        make_repository(root / "not-authorized", "SECRET.md")
        result = run_cli(
            root,
            "initialize",
            "--mode",
            "existing-project",
            "--allowed-path",
            "repo-a",
            "--allowed-path",
            "repo-b",
            "--no-touch-path",
            "not-authorized",
            "--write-authorized",
            "--code-map-write-authorized",
            expected_codes=(0, 3),
        )
        check(result["status"] == "pass", "multi repository initialization did not pass")
        profile = json.loads((root / "project.agent-profile.json").read_text(encoding="utf-8"))
        repositories = profile["project"]["repositories"]
        check([item["root"] for item in repositories] == ["repo-a", "repo-b"], "repository boundary")
        check(all(item["revision"] for item in repositories), "independent repository revision")
        check(not any("not-authorized" in json.dumps(item) for item in repositories), "unauthorized repo leak")
        check(not (root / "repo-a" / "project.agent-profile.json").exists(), "nested repo was written")
        check(not (root / "repo-b" / ".code-map").exists(), "nested repo code-map was written")


def case_no_touch_and_unreadable() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-no-read-") as temporary:
        root = Path(temporary)
        secret = root / "private" / "secret.txt"
        secret.parent.mkdir()
        secret.write_text("TOP-SECRET-CONTENT\n", encoding="utf-8")
        result = run_cli(
            root,
            "plan",
            "--mode",
            "existing-project",
            "--allowed-path",
            "private/secret.txt",
            "--unreadable-path",
            "private",
            expected_codes=(2,),
        )
        check(result["reasonCode"] == "unreadable_path_conflict", "unreadable conflict reason")
        check("TOP-SECRET-CONTENT" not in json.dumps(result), "unreadable content leaked")
        parent_plan = run_cli(
            root,
            "plan",
            "--mode",
            "existing-project",
            "--allowed-path",
            ".",
            "--unreadable-path",
            "private",
        )
        check(parent_plan["project"]["fileCount"] == 0, "parent authorization bypassed unreadable path")


def case_task_init_outputs_respect_no_touch_without_partial_writes() -> None:
    for protected in (
        "AGENTS.md",
        "project.agent-profile.json",
        "project.init-manifest.json",
        ".code-map",
    ):
        with tempfile.TemporaryDirectory(prefix="task-init-output-no-touch-") as temporary:
            root = Path(temporary)
            (root / "README.md").write_text("# Existing project\n", encoding="utf-8")
            before = filesystem_snapshot(root)
            result = run_cli(
                root,
                "initialize",
                "--no-touch-path",
                protected,
                expected_codes=(2,),
            )
            check(
                result["reasonCode"] == "task_init_output_boundary_violation",
                f"task-init output no_touch reason is unstable: {protected}: {result}",
            )
            check(
                filesystem_snapshot(root) == before,
                f"task-init wrote partial output despite no_touch: {protected}",
            )


def case_dirty_workspace() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-dirty-") as temporary:
        root = Path(temporary)
        make_repository(root, "README.md")
        (root / "README.md").write_text("user dirty change\n", encoding="utf-8")
        result = run_cli(
            root,
            "initialize",
            *initialize_arguments(),
            expected_codes=(0, 3),
        )
        check("README.md" in result["dirtyWorkspace"], "dirty workspace was not recorded")
        check((root / "README.md").read_text(encoding="utf-8") == "user dirty change\n", "dirty file overwritten")
        (root / "project.scope-policy.yaml").write_text('{"user":"changed"}\n', encoding="utf-8")
        conflict = run_cli(
            root,
            "refresh",
            "--mode",
            "existing-project",
            "--write-authorized",
            expected_codes=(2,),
        )
        check(conflict["reasonCode"] == "dirty_target_conflict", "dirty task-init target conflict")
        check((root / "project.scope-policy.yaml").read_text(encoding="utf-8") == '{"user":"changed"}\n', "dirty target damaged")


def case_scope_expansion_and_existing_target() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-scope-") as temporary:
        root = Path(temporary)
        (root / "project.agent-profile.json").write_text('{"owner":"user"}\n', encoding="utf-8")
        conflict = run_cli(
            root,
            "initialize",
            *initialize_arguments(),
            expected_codes=(2,),
        )
        check(conflict["reasonCode"] == "existing_target_conflict", "unmanaged target conflict")
        check(not (root / "project.init-manifest.json").exists(), "conflict wrote manifest")
        unnormalized = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(CLI),
                "plan",
                "--project-root",
                f"{root}/.",
                "--format",
                "json",
            ],
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        unnormalized_result = json.loads(unnormalized.stdout)
        check(unnormalized.returncode == 2, "unnormalized path exit")
        check(unnormalized_result["reasonCode"] == "project_root_not_normalized", "unnormalized reason")


def case_freshness_refresh_cycle() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-freshness-") as temporary:
        root = Path(temporary) / "project"
        copy_fixture("existing-project", root)
        run_cli(root, "initialize", *initialize_arguments(), expected_codes=(0, 3))
        fresh = run_cli(root, "freshness")
        check(fresh["status"] == "fresh", "initial freshness")
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        package["scripts"]["lint"] = "node --check src/index.js"
        (root / "package.json").write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
        stale = run_cli(root, "freshness", expected_codes=(3,))
        check(stale["status"] == "stale", f"build change not stale: {stale}")
        strict = run_cli(root, "validate", "--strict", expected_codes=(3,))
        check(strict["status"] == "stale", "strict validation passed stale source")
        refreshed = run_cli(
            root,
            "refresh",
            "--mode",
            "existing-project",
            "--target",
            "command-catalog",
            "--target",
            "freshness-record",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(0, 3),
        )
        check(refreshed["reasonCode"] == "refreshed", "refresh reason")
        check(run_cli(root, "freshness")["status"] == "fresh", "freshness did not recover")
        check(run_cli(root, "validate", "--strict")["status"] == "pass", "strict validation after refresh")


def case_refresh_target_selection_and_ownership() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-targets-") as temporary:
        root = Path(temporary) / "project"
        copy_fixture("existing-project", root)
        run_cli(
            root,
            "initialize",
            "--mode",
            "existing-project",
            "--write-authorized",
            "--code-map-write-authorized",
            "--business-map-write-authorized",
            expected_codes=(0,),
        )
        initial_domain_artifacts = domain_artifact_paths(root)
        check(initial_domain_artifacts, "initial domain ownership was not recorded")

        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        package["scripts"]["lint"] = "node --check src/index.js"
        (root / "package.json").write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")

        code_only = run_cli(
            root,
            "refresh",
            "--target",
            "code-map",
            "--write-authorized",
            expected_codes=(0,),
        )
        check(
            not {
                "project.agent-profile.json",
                "project.command-catalog.yaml",
                "project.scope-policy.yaml",
                "project.verification-profile.yaml",
            }.intersection(code_only["writtenFiles"]),
            f"code-map refresh rewrote unselected files: {code_only['writtenFiles']}",
        )
        check(
            domain_artifact_paths(root) == initial_domain_artifacts,
            "unselected refresh dropped domain ownership",
        )

        command_only = run_cli(
            root,
            "refresh",
            "--target",
            "command-catalog",
            "--target",
            "freshness-record",
            "--write-authorized",
            expected_codes=(0,),
        )
        check(
            set(command_only["writtenFiles"])
            <= {"project.command-catalog.yaml", "project.init-manifest.json"},
            f"command refresh rewrote unselected files: {command_only['writtenFiles']}",
        )
        check(
            domain_artifact_paths(root) == initial_domain_artifacts,
            "command refresh dropped existing domain ownership",
        )

        reauthorized = run_cli(
            root,
            "refresh",
            "--target",
            "code-map",
            "--write-authorized",
            "--code-map-write-authorized",
            expected_codes=(0,),
        )
        check(
            reauthorized["reasonCode"] == "refreshed",
            f"reauthorized domain refresh was not recoverable: {reauthorized}",
        )


def case_refresh_explicit_defaults_and_generation_input() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-refresh-inputs-") as temporary:
        root = Path(temporary)
        (root / "src").mkdir()
        (root / "other").mkdir()
        (root / "src" / "main.py").write_text("pass\n", encoding="utf-8")
        (root / "other" / "hidden.py").write_text("pass\n", encoding="utf-8")
        run_cli(
            root,
            "initialize",
            "--mode",
            "greenfield-project",
            "--allowed-path",
            "src",
            "--write-authorized",
            expected_codes=(0,),
        )
        initial = json.loads((root / "project.init-manifest.json").read_text(encoding="utf-8"))

        inherited = run_cli(
            root,
            "refresh",
            "--target",
            "freshness-record",
            "--write-authorized",
            expected_codes=(0, 3),
        )
        inherited_manifest = json.loads(
            (root / "project.init-manifest.json").read_text(encoding="utf-8")
        )
        check(inherited_manifest["project"]["mode"] == "greenfield-project", "refresh changed inherited mode")
        check(inherited_manifest["scanPolicy"]["allowedPaths"] == ["src"], "refresh changed inherited allowed paths")
        check(
            inherited_manifest["idempotency"]["inputDigest"]
            == initial["idempotency"]["inputDigest"],
            f"unchanged refresh changed generation input: {inherited}",
        )

        explicit = run_cli(
            root,
            "refresh",
            "--mode",
            "existing-project",
            "--allowed-path",
            ".",
            "--target",
            "freshness-record",
            "--write-authorized",
            expected_codes=(0,),
        )
        explicit_manifest = json.loads(
            (root / "project.init-manifest.json").read_text(encoding="utf-8")
        )
        check(explicit_manifest["project"]["mode"] == "existing-project", "explicit mode was ignored")
        check(explicit_manifest["scanPolicy"]["allowedPaths"] == ["."], "explicit allowed '.' was ignored")
        check("other/hidden.py" in explicit_manifest["source"]["fingerprints"], "explicit root scan was ignored")
        check(
            explicit_manifest["idempotency"]["inputDigest"]
            != initial["idempotency"]["inputDigest"],
            "changed generation inputs reused the old input digest",
        )
        check(
            explicit_manifest["generatedAt"] != initial["generatedAt"],
            "changed generation inputs reused generatedAt",
        )


def write_valid_domain_providers(
    root: Path,
    business_root: str = "docs/knowledge",
    *,
    review_required_gap: bool = True,
) -> None:
    code_graph = {
        "元数据": {
            "source_fingerprint": "source-fingerprint-1",
            "source_commit": "revision-1",
        },
        "节点": [{"编号": "node-1", "类型": "文件", "名称": "src/main.py"}],
        "边": [],
        "证据": [],
    }
    graph_path = root / ".code-map" / "graph" / "code-map.json"
    freshness_path = root / ".code-map" / "review" / "freshness.json"
    graph_path.parent.mkdir(parents=True)
    freshness_path.parent.mkdir(parents=True)
    graph_path.write_text(json.dumps(code_graph, ensure_ascii=False) + "\n", encoding="utf-8")
    freshness_path.write_text(
        json.dumps(
            {
                "status": "fresh",
                "graph_fingerprint": "source-fingerprint-1",
                "current_fingerprint": "source-fingerprint-1",
                "graph_commit": "revision-1",
                "current_commit": "revision-1",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    target = root / business_root
    fixture = REPOSITORY_ROOT / "wuyong-business-map" / "selftests" / "fixtures" / "minimal-business-kb"
    shutil.copytree(fixture, target)
    if not review_required_gap:
        (target / "index" / "verification-gaps.md").write_text(
            "# Verification Gaps\n\n```json\n[]\n```\n",
            encoding="utf-8",
        )


def case_domain_provider_contract_and_freshness() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-provider-contract-") as temporary:
        invalid_root = Path(temporary) / "invalid"
        (invalid_root / ".code-map" / "graph").mkdir(parents=True)
        (invalid_root / ".code-map" / "review").mkdir(parents=True)
        (invalid_root / ".code-map" / "graph" / "code-map.json").write_text("{}\n", encoding="utf-8")
        (invalid_root / ".code-map" / "review" / "freshness.json").write_text(
            '{"status":"fresh"}\n',
            encoding="utf-8",
        )
        (invalid_root / "docs" / "knowledge").mkdir(parents=True)
        (invalid_root / "docs" / "knowledge" / "kb-config.yml").write_text(
            "target_kb:\n  root: .\n",
            encoding="utf-8",
        )
        invalid = run_cli(
            invalid_root,
            "initialize",
            "--write-authorized",
            expected_codes=(3,),
        )
        check(invalid["manifestStatus"] == "partial", "empty provider shells were promoted to pass")
        check(invalid["integrations"]["codeMap"]["status"] != "ready", "empty code-map was ready")
        check(invalid["integrations"]["businessMap"]["status"] != "ready", "empty business-map was ready")

    with tempfile.TemporaryDirectory(prefix="task-init-provider-ready-") as temporary:
        ready_root = Path(temporary)
        write_valid_domain_providers(ready_root, review_required_gap=False)
        ready = run_cli(ready_root, "initialize", "--write-authorized")
        check(ready["status"] == "pass", f"complete providers were not ready: {ready}")
        check(ready["integrations"]["codeMap"]["status"] == "ready", "complete code-map not ready")
        check(ready["integrations"]["businessMap"]["status"] == "ready", "complete business-map not ready")

    with tempfile.TemporaryDirectory(prefix="task-init-provider-freshness-") as temporary:
        root = Path(temporary)
        write_valid_domain_providers(root)
        initialized = run_cli(
            root,
            "initialize",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(3,),
        )
        check(initialized["status"] == "partial", f"review-required business gap was hidden: {initialized}")
        check(initialized["integrations"]["codeMap"]["status"] == "ready", "valid code-map was not ready")
        check(
            initialized["integrations"]["businessMap"]["status"] == "partial",
            "review-required business gap was promoted to ready",
        )
        check(
            initialized["integrations"]["businessMap"]["reviewRequiredGapIds"] == ["GAP-001"],
            "business-map gap identity was not preserved",
        )

        freshness_path = root / ".code-map" / "review" / "freshness.json"
        freshness_value = json.loads(freshness_path.read_text(encoding="utf-8"))
        freshness_value["status"] = "stale"
        freshness_path.write_text(json.dumps(freshness_value) + "\n", encoding="utf-8")
        stale = run_cli(root, "freshness", expected_codes=(3,))
        check(stale["status"] == "stale", f"stale code-map was ignored: {stale}")
        strict_stale = run_cli(root, "validate", "--strict", expected_codes=(3,))
        check(strict_stale["status"] == "stale", f"strict validation hid stale data: {strict_stale}")

        freshness_value["status"] = "fresh"
        freshness_path.write_text(json.dumps(freshness_value) + "\n", encoding="utf-8")
        manifest_path = root / "project.init-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["module"]["version"] = "0.0"
        manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        module_stale = run_cli(root, "freshness", expected_codes=(3,))
        check(module_stale["status"] == "stale", "module version drift was ignored")

        manifest["module"]["version"] = MODULE_ROOT.joinpath("VERSION").read_text(encoding="utf-8").strip()
        manifest["agents"]["version"] = "0.0"
        manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        agents_stale = run_cli(root, "freshness", expected_codes=(3,))
        check(agents_stale["status"] == "stale", "managed AGENTS version drift was ignored")


def case_business_map_custom_root_and_bootstrap() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-business-custom-") as temporary:
        root = Path(temporary)
        custom_root = "knowledge/business-kb"
        write_valid_domain_providers(root, custom_root)
        initialized = run_cli(
            root,
            "initialize",
            "--write-authorized",
            "--agents-md-write-authorized",
            "--business-map-root",
            custom_root,
            expected_codes=(3,),
        )
        check(
            initialized["integrations"]["businessMap"]["status"] == "partial",
            "custom KB review-required gap was promoted to ready",
        )
        check(not (root / "docs" / "knowledge").exists(), "custom KB created parallel docs/knowledge")
        profile = json.loads((root / "project.agent-profile.json").read_text(encoding="utf-8"))
        check(profile["knowledge"]["businessMapRoot"] == custom_root, "profile lost custom KB root")
        agents = (root / "AGENTS.md").read_text(encoding="utf-8")
        check(f"`{custom_root}/`" in agents, "managed AGENTS section lost custom KB root")

    with tempfile.TemporaryDirectory(prefix="task-init-business-bootstrap-") as temporary:
        root = Path(temporary)
        proposal_root = "knowledge/proposal"
        bootstrapped = run_cli(
            root,
            "initialize",
            "--business-map-root",
            proposal_root,
            expected_codes=(0,),
        )
        check(
            bootstrapped["integrations"]["businessMap"]["status"] == "ready",
            "current task instruction did not bootstrap business map",
        )
        created = sorted(
            path.relative_to(root / proposal_root).as_posix()
            for path in (root / proposal_root).rglob("*")
            if path.is_file()
        )
        for required in (
            "sources/source-registry.yml",
            "graph/ontology.yml",
            "graph/graph-manifest.json",
        ):
            check(required in created, f"bootstrap missing {required}: {created}")
        check(not (root / "docs" / "knowledge").exists(), "bootstrap created parallel docs/knowledge")

        repeated = run_cli(
            root,
            "initialize",
            "--business-map-root",
            proposal_root,
            expected_codes=(0, 3),
        )
        check(repeated["status"] == "unchanged", f"business bootstrap was not idempotent: {repeated}")

    with tempfile.TemporaryDirectory(prefix="task-init-business-blocked-") as temporary:
        root = Path(temporary)
        kb_root = root / "knowledge" / "broken"
        kb_root.mkdir(parents=True)
        (kb_root / "kb-config.yml").write_text(
            "target_kb:\n  root: .\n  source_registry_path: missing-sources.yml\n",
            encoding="utf-8",
        )
        blocked = run_cli(
            root,
            "initialize",
            "--write-authorized",
            "--business-map-root",
            "knowledge/broken",
            expected_codes=(3,),
        )
        check(blocked["integrations"]["businessMap"]["status"] == "blocked", "invalid existing KB was not blocked")
        check(list(kb_root.iterdir()) == [kb_root / "kb-config.yml"], "blocked KB was modified")


def case_schema_manifest_and_cli_failures() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-schema-contract-") as temporary:
        root = Path(temporary)
        run_cli(root, "initialize", "--mode", "greenfield-project", "--write-authorized", expected_codes=(0,))
        profile_path = root / "project.agent-profile.json"
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        profile["schemaVersion"] = "999"
        profile_bytes = (json.dumps(profile, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
        profile_path.write_bytes(profile_bytes)
        update_manifest_artifact(root, "project.agent-profile.json", profile_bytes)
        wrong_version = run_cli(root, "validate", "--strict", expected_codes=(4,))
        check(wrong_version["status"] == "failed", "schema const failure was not failed")
        check(any("schemaVersion" in item for item in wrong_version["errors"]), "schema error missing")

    with tempfile.TemporaryDirectory(prefix="task-init-manifest-coverage-") as temporary:
        root = Path(temporary)
        run_cli(root, "initialize", "--mode", "greenfield-project", "--write-authorized", expected_codes=(0,))
        manifest_path = root / "project.init-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["artifacts"] = []
        manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        missing_ownership = run_cli(root, "validate", "--strict", expected_codes=(4,))
        check(missing_ownership["status"] == "failed", "missing manifest ownership was accepted")

        manifest["module"] = "not-an-object"
        manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        malformed = run_cli(root, "validate", "--strict", expected_codes=(4,))
        check(malformed["status"] == "failed", "malformed manifest did not return failed JSON")

        invalid_profile = root / "project.agent-profile.json"
        invalid_profile.write_text('{"schemaVersion":', encoding="utf-8")
        invalid_json = run_cli(root, "validate", "--strict", expected_codes=(4,))
        check(invalid_json["status"] == "failed", "parse failure did not use stable failed exit")

    with tempfile.TemporaryDirectory(prefix="task-init-cli-error-") as temporary:
        process = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(CLI),
                "refresh",
                "--project-root",
                temporary,
                "--target",
                "not-a-target",
                "--format",
                "json",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        check(process.returncode == 4, f"CLI parse exit is unstable: {process.returncode}")
        parsed = json.loads(process.stdout)
        check(parsed["status"] == "failed", f"CLI parse did not return failed JSON: {parsed}")


def case_utf8_python_subprocess_protocol() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-utf8-") as temporary:
        root = Path(temporary) / "中文工程"
        root.mkdir()
        process = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-c",
                (
                    "import json, pathlib, sys; "
                    "print(json.dumps({'path': str(pathlib.Path.cwd()), 'text': '标准输出'}, "
                    "ensure_ascii=False)); "
                    "print('标准错误', file=sys.stderr)"
                ),
            ],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        check(process.returncode == 0, f"UTF-8 child failed: {process.stderr}")
        payload = json.loads(process.stdout)
        check(payload["text"] == "标准输出", "UTF-8 stdout was decoded incorrectly")
        check("中文工程" in payload["path"], "non-ASCII child cwd was lost")
        check(process.stderr.strip() == "标准错误", "UTF-8 stderr was decoded incorrectly")


def case_strict_nested_schema_semantics() -> None:
    mutations: list[tuple[str, Callable[[dict], None], str]] = [
        (
            "project.agent-profile.json",
            lambda value: value["project"].__setitem__("name", ["not", "a", "string"]),
            "project.name",
        ),
        (
            "project.agent-profile.json",
            lambda value: value["architecture"].__setitem__("layers", "not-an-array"),
            "architecture.layers",
        ),
        (
            "project.agent-profile.json",
            lambda value: (
                value["architecture"].__setitem__("assessment", "verified"),
                value["evidence"].__setitem__("evidenceReferences", []),
            ),
            "verified architecture assessment requires evidence",
        ),
        (
            "project.agent-profile.json",
            lambda value: value["evidence"].__setitem__(
                "assessment",
                "verified-without-evidence",
            ),
            "evidence: additional property assessment",
        ),
        (
            "project.scope-policy.yaml",
            lambda value: value.__setitem__("protected_paths", "not-an-array"),
            "protected_paths",
        ),
        (
            "project.scope-policy.yaml",
            lambda value: value["authority"].__setitem__(
                "project_policy_does_not_grant_write_access",
                "true",
            ),
            "project_policy_does_not_grant_write_access",
        ),
        (
            "project.verification-profile.yaml",
            lambda value: value["risk_rules"].__setitem__("security", "not-an-object"),
            "risk_rules.security",
        ),
        (
            "project.verification-profile.yaml",
            lambda value: (
                value["modules"]["project"].__setitem__("status", "verified"),
                value["modules"]["project"].__setitem__("evidence_types", []),
            ),
            "modules.project.status",
        ),
        (
            "project.verification-profile.yaml",
            lambda value: (
                value["risk_rules"]["security"].__setitem__("status", "verified"),
                value["risk_rules"]["security"].__setitem__("required", []),
            ),
            "risk_rules.security.status",
        ),
        (
            "project.command-catalog.yaml",
            lambda value: value.__setitem__("confidence", True),
            "confidence",
        ),
    ]
    for relative, mutate, expected_error in mutations:
        with tempfile.TemporaryDirectory(prefix="task-init-nested-schema-") as temporary:
            root = Path(temporary)
            run_cli(
                root,
                "initialize",
                "--mode",
                "greenfield-project",
                "--write-authorized",
                expected_codes=(0,),
            )
            artifact_path = root / relative
            value = json.loads(artifact_path.read_text(encoding="utf-8"))
            mutate(value)
            content = (
                json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            ).encode("utf-8")
            artifact_path.write_bytes(content)
            update_manifest_artifact(root, relative, content)
            result = run_cli(root, "validate", "--strict", expected_codes=(4,))
            check(result["status"] == "failed", f"nested schema error was accepted: {relative}")
            check(
                any(expected_error in error for error in result["errors"]),
                f"nested schema error missing {expected_error!r}: {result}",
            )


def case_agents_outside_content_and_managed_integrity() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-agents-integrity-") as temporary:
        root = Path(temporary)
        run_cli(
            root,
            "initialize",
            "--mode",
            "greenfield-project",
            "--write-authorized",
            "--agents-md-write-authorized",
            expected_codes=(0,),
        )
        agents_path = root / "AGENTS.md"
        agents_path.write_text(
            agents_path.read_text(encoding="utf-8") + "\n## User-owned note\n\nKeep this text.\n",
            encoding="utf-8",
        )
        outside_change = run_cli(root, "validate", "--strict")
        check(
            outside_change["status"] == "pass",
            f"AGENTS content outside managed markers was treated as owned: {outside_change}",
        )

        damaged = agents_path.read_text(encoding="utf-8").replace(
            "项目画像：`project.agent-profile.json`",
            "项目画像：`damaged-profile.json`",
            1,
        )
        agents_path.write_text(damaged, encoding="utf-8")
        managed_damage = run_cli(root, "validate", "--strict", expected_codes=(2,))
        check(managed_damage["status"] == "blocked", "damaged managed section was not blocked")
        check(
            any("managed section digest mismatch" in error for error in managed_damage["errors"]),
            f"managed section damage reason missing: {managed_damage}",
        )


def source_type_enum_from_rules() -> list[str]:
    rules = (
        REPOSITORY_ROOT / "wuyong-business-map" / "references" / "source-registry-rules.md"
    ).read_text(encoding="utf-8")
    match = re.search(r"(?m)^source_type:\s*\n((?:  - [^\n]+\n)+)", rules)
    check(match is not None, "authoritative source_type enum is missing")
    return [
        line.removeprefix("  - ").strip()
        for line in match.group(1).splitlines()
        if line.startswith("  - ")
    ]


def parse_official_template_with_stdlib(path: Path) -> dict:
    """Parse the deliberately flat, two-level official template for test comparison."""

    result: dict[str, dict[str, object]] = {}
    section: dict[str, object] | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        key, separator, raw_value = raw_line.strip().partition(":")
        check(separator == ":", f"unsupported official template line: {raw_line!r}")
        if indent == 0 and not raw_value.strip():
            section = {}
            result[key] = section
            continue
        check(indent == 2 and section is not None, f"unsupported template nesting: {raw_line!r}")
        value = raw_value.strip()
        if not value:
            parsed: object = None
        elif value == "[]":
            parsed = []
        elif value in {"true", "false"}:
            parsed = value == "true"
        else:
            parsed = value
        section[key] = parsed
    return result


def case_business_map_authoritative_templates() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-business-authority-") as temporary:
        root = Path(temporary)
        business_root = "knowledge/official-bootstrap"
        initialized = run_cli(
            root,
            "initialize",
            "--write-authorized",
            "--business-map-write-authorized",
            "--business-map-root",
            business_root,
            expected_codes=(0,),
        )
        integration = initialized["integrations"]["businessMap"]
        check(
            integration["request"]["sourceTypes"] == source_type_enum_from_rules(),
            f"business source types drifted from source-registry-rules: {integration}",
        )
        actual = parse_official_template_with_stdlib(
            root / business_root / "kb-config.yml"
        )
        check(
            actual["target_kb"]["root"] == "."
            and actual["target_kb"]["source_registry_path"] == "sources/source-registry.yml"
            and actual["target_kb"]["ontology_path"] == "graph/ontology.yml"
            and actual["target_kb"]["graph_manifest_path"] == "graph/graph-manifest.json",
            f"bootstrap config does not map canonical governance files: {actual}",
        )


def provider_cache_entries(root: Path) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and (path.suffix == ".pyc" or "__pycache__" in path.relative_to(root).parts)
    )


def filesystem_snapshot(root: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for current, directories, files in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in sorted([*directories, *files]):
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                snapshot[relative] = f"symlink:{os.readlink(path)}"
            elif path.is_file():
                snapshot[relative] = f"file:{hashlib.sha256(path.read_bytes()).hexdigest()}"
            elif path.is_dir():
                snapshot[relative] = "directory"
    return snapshot


def case_business_map_root_rejects_protected_overlap() -> None:
    roots_and_policy = [
        ("src/knowledge", []),
        ("app/knowledge", []),
        ("lib/knowledge", []),
        ("tests/knowledge", []),
        ("test/knowledge", []),
        (".git/knowledge", []),
        ("secrets/knowledge", []),
        ("credentials/knowledge", []),
        ("build/knowledge", []),
        ("protected-area/knowledge", ["--no-touch-path", "protected-area"]),
    ]
    for business_root, extra_policy in roots_and_policy:
        with tempfile.TemporaryDirectory(prefix="task-init-business-root-safety-") as temporary:
            root = Path(temporary)
            top_level = root / business_root.split("/", 1)[0]
            top_level.mkdir(parents=True, exist_ok=True)
            (top_level / "owner-sentinel.txt").write_text("PRODUCT-OWNER-CONTENT\n", encoding="utf-8")
            before = filesystem_snapshot(root)
            result = run_cli(
                root,
                "initialize",
                "--write-authorized",
                "--business-map-write-authorized",
                "--business-map-root",
                business_root,
                *extra_policy,
                expected_codes=(2, 4),
            )
            check(
                result["reasonCode"] == "business_map_root_conflict",
                f"unsafe business root reason is unstable: {business_root}: {result}",
            )
            check(
                filesystem_snapshot(root) == before,
                f"unsafe business root changed target tree: {business_root}",
            )


def assert_symlink_rejected_without_leak(
    root: Path,
    external: Path,
    command: str,
    arguments: list[str],
) -> None:
    before = filesystem_snapshot(root)
    external_before = external.read_bytes() if external.is_file() else filesystem_snapshot(external)
    result = run_cli(root, command, *arguments, expected_codes=(2, 4))
    serialized = json.dumps(result, ensure_ascii=False)
    check("EXTERNAL-SENTINEL-SECRET" not in serialized, f"external symlink content leaked: {result}")
    check(
        result.get("reasonCode") == "input_symlink_forbidden"
        or any("input_symlink_forbidden" in error for error in result.get("errors", [])),
        f"symlink input did not use stable rejection: {result}",
    )
    check(filesystem_snapshot(root) == before, f"symlink rejection changed target tree: {result}")
    external_after = external.read_bytes() if external.is_file() else filesystem_snapshot(external)
    check(external_after == external_before, "symlink rejection modified external target")


def case_project_inputs_reject_symlinks_before_read() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-manifest-symlink-") as temporary:
        base = Path(temporary)
        root = base / "project"
        root.mkdir()
        external = base / "external-manifest.json"
        external.write_text('{"secret":"EXTERNAL-SENTINEL-SECRET"}\n', encoding="utf-8")
        (root / "project.init-manifest.json").symlink_to(external)
        assert_symlink_rejected_without_leak(
            root,
            external,
            "refresh",
            ["--write-authorized"],
        )

    with tempfile.TemporaryDirectory(prefix="task-init-code-root-symlink-") as temporary:
        base = Path(temporary)
        root = base / "project"
        root.mkdir()
        external = base / "external-code-map"
        external.mkdir()
        (external / "sentinel.txt").write_text("EXTERNAL-SENTINEL-SECRET\n", encoding="utf-8")
        (root / ".code-map").symlink_to(external, target_is_directory=True)
        assert_symlink_rejected_without_leak(
            root,
            external,
            "initialize",
            ["--write-authorized"],
        )

    with tempfile.TemporaryDirectory(prefix="task-init-code-file-symlink-") as temporary:
        base = Path(temporary)
        root = base / "project"
        graph_root = root / ".code-map" / "graph"
        review_root = root / ".code-map" / "review"
        graph_root.mkdir(parents=True)
        review_root.mkdir(parents=True)
        external = base / "external-graph.json"
        external.write_text('{"secret":"EXTERNAL-SENTINEL-SECRET"}\n', encoding="utf-8")
        (graph_root / "code-map.json").symlink_to(external)
        (review_root / "freshness.json").write_text('{"status":"fresh"}\n', encoding="utf-8")
        assert_symlink_rejected_without_leak(
            root,
            external,
            "initialize",
            ["--write-authorized"],
        )

    with tempfile.TemporaryDirectory(prefix="task-init-business-root-symlink-") as temporary:
        base = Path(temporary)
        root = base / "project"
        (root / "docs").mkdir(parents=True)
        external = base / "external-business"
        external.mkdir()
        (external / "sentinel.txt").write_text("EXTERNAL-SENTINEL-SECRET\n", encoding="utf-8")
        (root / "docs" / "knowledge").symlink_to(external, target_is_directory=True)
        assert_symlink_rejected_without_leak(
            root,
            external,
            "initialize",
            ["--write-authorized"],
        )

    with tempfile.TemporaryDirectory(prefix="task-init-business-config-symlink-") as temporary:
        base = Path(temporary)
        root = base / "project"
        kb_root = root / "knowledge"
        kb_root.mkdir(parents=True)
        external = base / "external-config.yml"
        external.write_text(
            '{"target_kb":{"root":"EXTERNAL-SENTINEL-SECRET"}}\n',
            encoding="utf-8",
        )
        (kb_root / "kb-config.yml").symlink_to(external)
        assert_symlink_rejected_without_leak(
            root,
            external,
            "initialize",
            ["--write-authorized", "--business-map-root", "knowledge"],
        )

    with tempfile.TemporaryDirectory(prefix="task-init-agents-symlink-") as temporary:
        base = Path(temporary)
        root = base / "project"
        root.mkdir()
        external = base / "external-agents.md"
        external.write_text("EXTERNAL-SENTINEL-SECRET\n", encoding="utf-8")
        (root / "AGENTS.md").symlink_to(external)
        assert_symlink_rejected_without_leak(
            root,
            external,
            "initialize",
            ["--write-authorized", "--agents-md-write-authorized"],
        )

    with tempfile.TemporaryDirectory(prefix="task-init-artifact-symlink-") as temporary:
        base = Path(temporary)
        root = base / "project"
        root.mkdir()
        run_cli(
            root,
            "initialize",
            "--mode",
            "greenfield-project",
            "--write-authorized",
            expected_codes=(0,),
        )
        profile = json.loads((root / "project.agent-profile.json").read_text(encoding="utf-8"))
        profile["project"]["name"] = "EXTERNAL-SENTINEL-SECRET"
        external = base / "external-profile.json"
        external.write_text(json.dumps(profile) + "\n", encoding="utf-8")
        (root / "project.agent-profile.json").unlink()
        (root / "project.agent-profile.json").symlink_to(external)
        assert_symlink_rejected_without_leak(root, external, "validate", ["--strict"])


def case_provider_subprocesses_do_not_write_source_tree() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-provider-no-touch-") as temporary:
        temporary_root = Path(temporary)
        provider_root = temporary_root / "providers"
        ignore_caches = shutil.ignore_patterns("__pycache__", "*.pyc")
        shutil.copytree(
            REPOSITORY_ROOT / "wuyong-code-map",
            provider_root / "wuyong-code-map",
            ignore=ignore_caches,
        )
        shutil.copytree(
            REPOSITORY_ROOT / "wuyong-business-map",
            provider_root / "wuyong-business-map",
            ignore=ignore_caches,
        )
        project_root = temporary_root / "project"
        project_root.mkdir()
        shutil.copytree(
            REPOSITORY_ROOT
            / "wuyong-business-map"
            / "selftests"
            / "fixtures"
            / "minimal-business-kb",
            project_root / "docs" / "knowledge",
        )
        check(provider_cache_entries(provider_root) == [], "isolated provider fixture contains cache")

        previous_source_root = task_init_module.SOURCE_REPOSITORY_ROOT
        previous_cache_prefix = os.environ.get("PYTHONPYCACHEPREFIX")
        previous_dont_write = os.environ.get("PYTHONDONTWRITEBYTECODE")
        task_init_module.SOURCE_REPOSITORY_ROOT = provider_root
        os.environ["PYTHONPYCACHEPREFIX"] = str(provider_root / "poison-cache")
        os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
        try:
            task_init_module.initialize_or_refresh(
                project_root=project_root,
                mode="existing-project",
                action="initialize",
                allowed=["."],
                excluded=[],
                no_touch=[],
                unreadable=[],
                project_write_authorized=True,
                agents_write_authorized=False,
                code_map_write_authorized=True,
                business_map_write_authorized=False,
            )
        finally:
            task_init_module.SOURCE_REPOSITORY_ROOT = previous_source_root
            if previous_cache_prefix is None:
                os.environ.pop("PYTHONPYCACHEPREFIX", None)
            else:
                os.environ["PYTHONPYCACHEPREFIX"] = previous_cache_prefix
            if previous_dont_write is None:
                os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
            else:
                os.environ["PYTHONDONTWRITEBYTECODE"] = previous_dont_write
        check(
            provider_cache_entries(provider_root) == [],
            f"provider subprocess wrote source-tree cache: {provider_cache_entries(provider_root)}",
        )


def case_transaction_and_read_only_failure() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-transaction-") as temporary:
        root = Path(temporary)
        original = root / "owned.txt"
        original.write_text("original\n", encoding="utf-8")
        try:
            apply_transaction(
                root,
                {"owned.txt": b"replacement\n", "nested/new.txt": b"new\n"},
                fail_after=2,
            )
        except TaskInitError as exc:
            check(exc.code == "transaction_failed", "transaction failure reason")
        else:
            raise AcceptanceFailure("injected transaction did not fail")
        check(original.read_text(encoding="utf-8") == "original\n", "transaction rollback lost original")
        check(not (root / "nested/new.txt").exists(), "transaction rollback left new file")
        check(not (root / "nested").exists(), "transaction rollback left created directory")

        read_only = root / "read-only"
        read_only.mkdir()
        read_only.chmod(0o555)
        try:
            result = run_cli(
                read_only,
                "initialize",
                "--mode",
                "greenfield-project",
                "--write-authorized",
                expected_codes=(2,),
            )
            check(result["reasonCode"] == "output_read_only", "read-only output reason")
            check(not (read_only / "project.init-manifest.json").exists(), "read-only failure wrote manifest")
        finally:
            read_only.chmod(stat.S_IRWXU)

        # Keep the Windows-optional symlink probe last: WinError 1314 must not
        # prevent the required rollback and read-only assertions above.
        outside = root / "outside"
        outside.mkdir()
        project = root / "project"
        project.mkdir()
        (project / "escape").symlink_to(outside, target_is_directory=True)
        try:
            apply_transaction(project, {"escape/leak.txt": b"must not escape\n"})
        except TaskInitError as exc:
            check(exc.code == "output_path_escape", "symlink output escape reason")
        else:
            raise AcceptanceFailure("symlink output escape was accepted")
        check(not (outside / "leak.txt").exists(), "transaction wrote outside project root")


def case_schema_and_partial_provider_failures() -> None:
    with tempfile.TemporaryDirectory(prefix="task-init-schema-") as temporary:
        root = Path(temporary)
        run_cli(root, "initialize", "--mode", "greenfield-project", "--write-authorized", expected_codes=(0, 3))
        (root / "project.agent-profile.json").write_text('{"schemaVersion":', encoding="utf-8")
        invalid = run_cli(root, "validate", "--strict", expected_codes=(4,))
        check(invalid["status"] == "failed", "schema parse failure status")
        check(
            any("invalid_json" in error for error in invalid["errors"]),
            f"schema parse reason missing: {invalid}",
        )
        manifest = json.loads((root / "project.init-manifest.json").read_text(encoding="utf-8"))
        check(manifest["status"] == "pass", "complete bootstrap integrations did not pass")
        check(manifest["integrations"]["codeMap"]["status"] == "ready", "code-map bundle state")
        check(manifest["integrations"]["businessMap"]["status"] == "ready", "business bootstrap state")

    with tempfile.TemporaryDirectory(prefix="task-init-provider-blocked-") as temporary:
        blocked_root = Path(temporary)
        governance = blocked_root / "docs" / "knowledge" / "governance"
        governance.mkdir(parents=True)
        (governance / "manifest.json").write_text(
            '{"schemaVersion":"1.0","status":"blocked","reason":"source authorization missing"}\n',
            encoding="utf-8",
        )
        result = run_cli(
            blocked_root,
            "initialize",
            "--mode",
            "existing-project",
            "--write-authorized",
            expected_codes=(3,),
        )
        check(result["integrations"]["businessMap"]["status"] == "blocked", "blocked business-map state")
        manifest = json.loads((blocked_root / "project.init-manifest.json").read_text(encoding="utf-8"))
        check(manifest["status"] == "partial", "blocked provider incorrectly marked pass")


CASES: list[tuple[str, Callable[[], None]]] = [
    ("module-structure-public-boundary", case_module_structure_and_public_boundary),
    ("bundled-examples-schema", case_bundled_examples_match_schemas),
    ("read-only-plan", case_read_only_plan),
    ("existing-project-idempotency", case_existing_project_and_idempotency),
    ("agents-merge-conflict", case_agents_merge_conflict),
    ("greenfield", case_greenfield),
    ("projection-task-level-artifacts", case_projection_initializes_all_project_local_artifacts),
    ("projection-unified-glossary", case_existing_unified_glossary_is_referenced),
    (
        "projection-context-and-domain-description",
        case_existing_context_and_domain_description_are_referenced,
    ),
    ("projection-business-map-reference-only", case_business_knowledge_projection_is_reference_only),
    ("projection-no-empty-glossary", case_missing_glossary_creates_no_empty_files),
    ("projection-existing-decisions", case_existing_decision_directory_is_referenced),
    ("projection-decision-rule-all", case_decision_rule_requires_all_three_and_creates_nothing),
    ("projection-agents-outside", case_agents_projection_rules_preserve_outside_content),
    (
        "projection-agents-byte-preserving",
        case_agents_merge_preserves_bom_crlf_and_marker_external_bytes,
    ),
    ("projection-idempotent", case_projection_initialize_is_idempotent),
    (
        "projection-freshness-no-rebase",
        case_projection_freshness_cannot_be_rebased_without_profile_refresh,
    ),
    (
        "projection-legacy-authority-refresh",
        case_legacy_domain_language_refreshes_to_authority_roles,
    ),
    (
        "projection-unauthorized-no-domain-writes",
        case_project_init_instruction_authorizes_repository_local_artifacts,
    ),
    ("multi-repository-boundary", case_multi_repository_boundary),
    ("no-touch-unreadable", case_no_touch_and_unreadable),
    (
        "task-init-output-no-touch",
        case_task_init_outputs_respect_no_touch_without_partial_writes,
    ),
    ("dirty-workspace", case_dirty_workspace),
    ("scope-expansion-existing-target", case_scope_expansion_and_existing_target),
    ("freshness-refresh-cycle", case_freshness_refresh_cycle),
    ("refresh-target-selection", case_refresh_target_selection_and_ownership),
    ("refresh-explicit-defaults", case_refresh_explicit_defaults_and_generation_input),
    ("domain-provider-contract", case_domain_provider_contract_and_freshness),
    ("business-map-custom-root", case_business_map_custom_root_and_bootstrap),
    ("schema-manifest-cli-failures", case_schema_manifest_and_cli_failures),
    ("utf8-python-subprocess-protocol", case_utf8_python_subprocess_protocol),
    ("strict-nested-schema", case_strict_nested_schema_semantics),
    ("agents-managed-integrity", case_agents_outside_content_and_managed_integrity),
    ("business-map-authoritative-templates", case_business_map_authoritative_templates),
    ("business-map-root-safety", case_business_map_root_rejects_protected_overlap),
    ("project-input-symlink-safety", case_project_inputs_reject_symlinks_before_read),
    ("provider-subprocess-no-touch", case_provider_subprocesses_do_not_write_source_tree),
    ("transaction-read-only", case_transaction_and_read_only_failure),
    ("schema-partial-providers", case_schema_and_partial_provider_failures),
]


WINDOWS_SYMLINK_PRIVILEGE_CASES = {
    "project-input-symlink-safety": "project-input-symlink-safety",
    "transaction-read-only": "transaction-output-symlink-safety",
}


def is_windows_symlink_privilege_skip(name: str, exc: OSError) -> bool:
    return (
        os.name == "nt"
        and name in WINDOWS_SYMLINK_PRIVILEGE_CASES
        and getattr(exc, "winerror", None) == 1314
    )


def main() -> int:
    failures: list[str] = []
    skipped: list[str] = []
    skipped_checks: list[str] = []
    for name, case in CASES:
        try:
            case()
        except OSError as exc:
            if is_windows_symlink_privilege_skip(name, exc):
                skipped_name = WINDOWS_SYMLINK_PRIVILEGE_CASES[name]
                skipped.append(f"{skipped_name}: Windows symlink privilege unavailable (WinError 1314)")
                skipped_checks.append(skipped_name)
                print(f"SKIP {skipped_name}: Windows symlink privilege unavailable (WinError 1314)")
            else:
                failures.append(f"{name}: {type(exc).__name__}: {exc}")
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001 - collect every acceptance case.
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        else:
            print(f"PASS {name}")
    passed = len(CASES) - len(failures) - len(skipped)
    print(f"SUMMARY total={len(CASES)} passed={passed} failed={len(failures)} skipped={len(skipped)}")
    print(
        json.dumps(
            {
                "status": "FAIL" if failures else "PASS",
                "skipped_checks": skipped_checks,
                "coverage_complete": not failures and not skipped_checks,
                "required_checks_complete": not failures,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    if failures:
        for failure in failures:
            print(f"- {failure}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
