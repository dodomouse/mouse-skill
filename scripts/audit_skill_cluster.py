#!/usr/bin/env python3

"""Audit Wuyong Skill Cluster structure and optional deterministic selftests."""



from __future__ import annotations



import argparse

import importlib.util

import json

import re

import subprocess

import sys

from pathlib import Path

from typing import Any





ROOT = Path(__file__).resolve().parent.parent

REGISTRY = ROOT / "wuyong-skill-versions.md"

SUPPORT_SKILLS = {

    "wuyong-skill-auditor",

    "wuyong-task-wizard",

    "wuyong-frontend-business-map",

    "wuyong-hmex-intake",

    "wuyong-knowledge-router",

    "wuyong-code-map",

    "wuyong-testcase-normalizer",

    "wuyong-interface-designer",

    "wuyong-vertical-slice-planner",

    "wuyong-evidence-guardian",

    "wuyong-closeout-sync",

    "wuyong-correction-memory",

    "wuyong-task-context",

    "wuyong-runtime-trace",

    "wuyong-policy-enforcer",

    "wuyong-context-budgeter",

    "wuyong-verification-orchestrator",

    "wuyong-change-impact-reviewer",

    "wuyong-ci-adapter",

    "wuyong-environment-doctor",

}

CONTROL_PLANE_SKILLS = {

    "wuyong-runtime-trace",

    "wuyong-policy-enforcer",

    "wuyong-context-budgeter",

    "wuyong-verification-orchestrator",

    "wuyong-change-impact-reviewer",

    "wuyong-ci-adapter",

    "wuyong-environment-doctor",

}

P0_CONTROL_PLANE_SKILLS = {

    "wuyong-runtime-trace",

    "wuyong-policy-enforcer",

    "wuyong-context-budgeter",

    "wuyong-verification-orchestrator",

}

EXECUTION_SKILLS = {

    "wuyong-tdd-slice",

    "wuyong-diagnose-loop",

    "wuyong-operation-guardrails",

    "wuyong-knowledge-distiller",

    "wuyong-bugfix-discipline",

}

DANGEROUS_PATTERNS = (

    "git push --force",

    "rm -rf /",

    "reset --hard",

    "git clean -fdx",

)

TEXT_SUFFIXES = {

    ".md",

    ".py",

    ".sh",

    ".ps1",

    ".txt",

    ".json",

    ".yaml",

    ".yml",

    ".toml",

    ".csv",

}

SKIP_DIRS = {

    ".git",

    "__pycache__",

    ".pytest_cache",

    "_artifacts",

}

COMMON_ROUTE_SKILLS = {

    "wuyong-task-context",

    "wuyong-context-budgeter",

    "wuyong-habit-lite",

    "wuyong-correction-memory",

}

LEGACY_CLASSIFICATION_PATTERNS = (

    "DATA" + "_CLASSIFICATION",

    "数据" + "分级",

    "数据" + "分类",

    "company-confidential",

    "personal" + " project",

    "company" + " project",

    "个人" + "项目",

    "公司" + "项目",

)





def rel(path: Path) -> str:

    return path.relative_to(ROOT).as_posix()





def add_problem(items: list[dict[str, str]], severity: str, location: str, message: str) -> None:

    items.append({"severity": severity, "location": location, "message": message})





def read_text(path: Path) -> str:

    try:

        return path.read_text(encoding="utf-8")

    except FileNotFoundError:

        with open(path, "r", encoding="utf-8") as handle:

            return handle.read()





def extract_json_document(text: str, path: Path) -> str:

    if text.lstrip().startswith("{"):

        return text

    fence = "```json"

    start = text.find(fence)

    if start == -1:

        raise ValueError(f"{rel(path)} must contain a ```json fenced block")

    json_start = text.find("\n", start)

    if json_start == -1:

        raise ValueError(f"{rel(path)} has an unterminated ```json fence")

    end = text.find("```", json_start + 1)

    if end == -1:

        raise ValueError(f"{rel(path)} has an unterminated ```json fenced block")

    return text[json_start + 1 : end].strip()





def load_python_module(name: str, path: Path) -> Any:

    spec = importlib.util.spec_from_file_location(name, path)

    if spec is None or spec.loader is None:

        raise ValueError(f"cannot load module from {rel(path)}")

    module = importlib.util.module_from_spec(spec)

    previous = sys.dont_write_bytecode

    added_path = str(path.parent)

    sys.dont_write_bytecode = True

    sys.path.insert(0, added_path)

    try:

        spec.loader.exec_module(module)

    finally:

        sys.dont_write_bytecode = previous

        try:

            sys.path.remove(added_path)

        except ValueError:

            pass

    return module





def load_registry(problems: list[dict[str, str]]) -> dict[str, Any]:

    try:

        data = json.loads(extract_json_document(read_text(REGISTRY), REGISTRY))

    except Exception as exc:  # noqa: BLE001 - this is a CLI audit boundary.

        add_problem(problems, "error", rel(REGISTRY), f"registry is not parseable JSON: {exc}")

        return {"skills": []}

    if not isinstance(data.get("skills"), list):

        add_problem(problems, "error", rel(REGISTRY), "registry must contain a skills array")

        data["skills"] = []

    return data





def parse_frontmatter(text: str) -> dict[str, str]:

    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)

    if not match:

        return {}

    values: dict[str, str] = {}

    for raw_line in match.group(1).splitlines():

        if ":" not in raw_line:

            continue

        key, value = raw_line.split(":", 1)

        values[key.strip()] = value.strip().strip('"').strip("'")

    return values





def iter_text_files() -> list[Path]:

    files: list[Path] = []

    for path in ROOT.rglob("*"):

        if any(part in SKIP_DIRS for part in path.parts):

            continue

        if path == Path(__file__).resolve():

            continue

        if path.is_file() and (path.suffix in TEXT_SUFFIXES or path.name in {"SKILL.md", "README"}):

            files.append(path)

    return sorted(files)





def is_guardrail_line(line: str) -> bool:

    lowered = line.lower()

    guardrail_tokens = (

        "不允许",

        "禁止",

        "不要",

        "不能",

        "do not",

        "don't",

        "disallow",

        "forbid",

        "forbidden",

        "blocked",

        "guardrail",

        "allow_force_push: false",

        "dangerous_patterns",

        "dangerous command",

        "dangerous-commands",

        "forbidden_command_fragments",

        "must reject",

        "must block",

        "negative test",

    )

    return any(token in lowered for token in guardrail_tokens)





def check_registered_skill(

    item: dict[str, Any],

    problems: list[dict[str, str]],

    warnings: list[dict[str, str]],

) -> None:

    name = str(item.get("name") or "")

    path_value = str(item.get("path") or "")

    registry_version = str(item.get("version") or "")



    if not name:

        add_problem(problems, "error", rel(REGISTRY), "registry item is missing name")

        return

    if not path_value:

        add_problem(problems, "error", f"{name}", "registry item is missing path")

        return



    skill_dir = ROOT / path_value

    if not skill_dir.exists():

        add_problem(problems, "error", path_value, "registered skill path does not exist")

        return

    if not skill_dir.is_dir():

        add_problem(problems, "error", path_value, "registered skill path is not a directory")

        return



    required_files = {

        "SKILL.md": skill_dir / "SKILL.md",

        "VERSION": skill_dir / "VERSION",

        "README.md": skill_dir / "README.md",

        "scripts/install.sh": skill_dir / "scripts" / "install.sh",

        "scripts/install.ps1": skill_dir / "scripts" / "install.ps1",

        "scripts/self-test.sh": skill_dir / "scripts" / "self-test.sh",

        "scripts/self-test.ps1": skill_dir / "scripts" / "self-test.ps1",

        "scripts/macos/install.sh": skill_dir / "scripts" / "macos" / "install.sh",

        "scripts/macos/self-test.sh": skill_dir / "scripts" / "macos" / "self-test.sh",

        "scripts/linux/install.sh": skill_dir / "scripts" / "linux" / "install.sh",

        "scripts/linux/self-test.sh": skill_dir / "scripts" / "linux" / "self-test.sh",

        "scripts/windows/install.ps1": skill_dir / "scripts" / "windows" / "install.ps1",

        "scripts/windows/self-test.ps1": skill_dir / "scripts" / "windows" / "self-test.ps1",

    }

    for label, path in required_files.items():

        if not path.exists():

            add_problem(problems, "error", f"{path_value}/{label}", f"{name} is missing {label}")

        elif label in {

            "scripts/macos/install.sh",

            "scripts/linux/install.sh",

            "scripts/windows/install.ps1",

        }:

            check_skill_install_uninstall_contract(path, f"{path_value}/{label}", problems)



    skill_path = required_files["SKILL.md"]

    version_path = required_files["VERSION"]

    if skill_path.exists():

        frontmatter = parse_frontmatter(read_text(skill_path))

        frontmatter_name = frontmatter.get("name", "")

        description = frontmatter.get("description", "")

        if frontmatter_name != name:

            add_problem(

                problems,

                "error",

                rel(skill_path),

                f"frontmatter name {frontmatter_name!r} does not match registry name {name!r}",

            )

        if not description:

            add_problem(problems, "error", rel(skill_path), "frontmatter description is missing or empty")



    if version_path.exists():

        actual_version = read_text(version_path).strip()

        if actual_version != registry_version:

            add_problem(

                problems,

                "error",

                rel(version_path),

                f"VERSION={actual_version!r} does not match registry version {registry_version!r}",

            )

        if not actual_version:

            add_problem(problems, "error", rel(version_path), "VERSION is empty")



    if name in SUPPORT_SKILLS or name in EXECUTION_SKILLS:

        for label in ("references/README.md", "templates/README.md"):

            path = skill_dir / label

            if not path.exists():

                add_problem(problems, "error", f"{path_value}/{label}", f"{name} skill is missing {label}")

        template_files = sorted((skill_dir / "templates").glob("*.md")) if (skill_dir / "templates").exists() else []

        if len([path for path in template_files if path.name != "README.md"]) == 0:

            add_problem(problems, "error", f"{path_value}/templates", f"{name} skill has no output template")

    else:

        if not (skill_dir / "references").exists():

            add_problem(warnings, "warning", f"{path_value}/references", f"{name} has no references directory")





def check_no_extra_local_skill_dirs(problems: list[dict[str, str]]) -> None:

    for path in ROOT.iterdir():

        if not path.is_dir() or path.name.startswith("."):

            continue

        if (path / "SKILL.md").exists() and not path.name.startswith("wuyong-"):

            add_problem(problems, "error", rel(path), "local skill directory must start with wuyong-")





def check_platform_installers(problems: list[dict[str, str]]) -> None:

    required_files = {

        "install.sh": ROOT / "install.sh",

        "install.ps1": ROOT / "install.ps1",

        "platform/macos/install.sh": ROOT / "platform" / "macos" / "install.sh",

        "platform/linux/install.sh": ROOT / "platform" / "linux" / "install.sh",

        "platform/windows/install.ps1": ROOT / "platform" / "windows" / "install.ps1",

    }

    for label, path in required_files.items():

        if not path.exists():

            add_problem(problems, "error", label, "missing platform installer entry")





def check_skill_install_uninstall_contract(path: Path, label: str, problems: list[dict[str, str]]) -> None:

    text = read_text(path)

    forbidden_markers = (

        "Backed up previous",

        ".backup.",

        "backup_dir",

        "$backupDir",

    )

    for marker in forbidden_markers:

        if marker in text:

            add_problem(problems, "error", label, f"installer must uninstall same-name skill, not create backup marker: {marker}")

    if path.suffix == ".ps1":

        if "Remove-Item" not in text or ("$destDir" not in text and "$targetDir" not in text):

            add_problem(problems, "error", label, "Windows installer must remove existing same-name skill before Copy-Item")

        if "Copy-Item" in text and "Remove-Item" in text and text.find("Remove-Item") > text.find("Copy-Item"):

            add_problem(problems, "error", label, "Windows installer must remove existing same-name skill before Copy-Item")

        return

    if "rm -rf \"$dest_dir\"" not in text and "rm -rf \"$target_dir\"" not in text:

        add_problem(problems, "error", label, "POSIX installer must remove existing same-name skill before copy")

    copy_index = text.find("cp -R")

    remove_candidates = [index for index in (text.find("rm -rf \"$dest_dir\""), text.find("rm -rf \"$target_dir\"")) if index >= 0]

    if copy_index >= 0 and remove_candidates and min(remove_candidates) > copy_index:

        add_problem(problems, "error", label, "POSIX installer must remove existing same-name skill before cp -R")





def check_upstream_audits(problems: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:

    root = ROOT / "upstream-audits"

    if not root.exists():

        add_problem(warnings, "warning", "upstream-audits", "upstream-audits directory is missing")

        return

    forbidden_names = {"SKILL.md", "package.json", "pyproject.toml", "setup.py", "Cargo.toml", "go.mod"}

    for path in root.rglob("*"):

        if path.is_file() and path.name in forbidden_names:

            add_problem(problems, "error", rel(path), "upstream-audits appears to contain third-party source metadata")

        if path.is_dir() and path != root:

            add_problem(warnings, "warning", rel(path), "upstream-audits should usually contain audit documents, not source directories")





def check_external_projects(problems: list[dict[str, str]]) -> None:

    root = ROOT / "external-projects"

    registry_path = root / "registry.json"

    if not root.exists():

        add_problem(problems, "error", "external-projects", "external-projects directory is missing")

        return

    if not registry_path.exists():

        add_problem(problems, "error", "external-projects/registry.json", "external project registry is missing")

        return



    try:

        registry = json.loads(read_text(registry_path))

    except json.JSONDecodeError as exc:

        add_problem(problems, "error", "external-projects/registry.json", f"registry JSON is invalid: {exc}")

        registry = {}



    forbidden_names = {"SKILL.md", "pyproject.toml", "setup.py", "package.json", "Cargo.toml", "go.mod"}

    for path in root.rglob("*"):

        if path.is_file() and path.name in forbidden_names:

            add_problem(problems, "error", rel(path), "external-projects must not contain third-party source metadata")



    projects = registry.get("projects", []) if isinstance(registry, dict) else []

    if not isinstance(projects, list):

        add_problem(problems, "error", "external-projects/registry.json", "projects must be a list")

        projects = []

    taco = next((item for item in projects if isinstance(item, dict) and item.get("id") == "taco-observational-context-compression"), None)

    if taco is None:

        add_problem(problems, "error", "external-projects/registry.json", "TACO registry entry is missing")

        return

    if taco.get("vendor_policy") != "no-vendor":

        add_problem(problems, "error", "external-projects/registry.json", "TACO vendor_policy must be no-vendor")

    if taco.get("upstream_repo") != "multimodal-art-projection/TACO":

        add_problem(problems, "error", "external-projects/registry.json", "TACO upstream_repo mismatch")

    related = set(taco.get("related_local_skills", []))

    for skill in ("wuyong-task-wizard", "wuyong-closeout-sync", "wuyong-evidence-guardian", "wuyong-knowledge-router", "wuyong-task-playdown"):

        if skill not in related:

            add_problem(problems, "error", "external-projects/registry.json", f"TACO related skill missing: {skill}")





def check_migration_scripts(problems: list[dict[str, str]]) -> None:

    allowed = {"scripts"}

    for path in ROOT.glob("*.py"):

        add_problem(problems, "error", rel(path), "one-time or utility scripts must not live in repository root")

    migrations = ROOT / "scripts" / "migrations"

    if migrations.exists():

        for path in migrations.glob("*.py"):

            if path.name.startswith("202") or path.name.startswith("README"):

                continue

            add_problem(problems, "error", rel(path), "migration scripts should be dated one-time files")

    for name in allowed:

        if not (ROOT / name).exists():

            add_problem(problems, "error", name, "required script directory is missing")





def check_dangerous_commands(problems: list[dict[str, str]]) -> None:

    for path in iter_text_files():

        if path.name == "forbidden-patterns.txt":

            continue

        try:

            text = read_text(path)

        except UnicodeDecodeError:

            continue

        lines = text.splitlines()

        for lineno, line in enumerate(lines, start=1):

            for pattern in DANGEROUS_PATTERNS:

                context = "\n".join(lines[max(0, lineno - 14) : min(len(lines), lineno + 6)])

                if pattern in line and not is_guardrail_line(context):

                    add_problem(problems, "error", f"{rel(path)}:{lineno}", f"dangerous command found: {pattern}")





def check_task_wizard_takeover_coverage(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "wuyong-business-map/SKILL.md": (

            "name: wuyong-business-map",

            "source registry",

            "source_id",

            "No-vendor",

        ),

        "wuyong-task-wizard/SKILL.md": (

            "6. 承接已有 Codex / 无上下文任务",

            "## 无上下文承接选项",

        ),

        "wuyong-task-wizard/references/takeover-protocol.md": (

            "Orphan Codex Takeover Protocol",

            "Do not continue execution before reconstructing state.",

            "running-risk",

        ),

        "wuyong-task-wizard/templates/takeover-report-template.md": (

            "# Takeover Report",

            "## 9. 风险分类",

            "## 12. 推荐下一步",

        ),

        "prompt-packs/task-wizard.md": (

            "6. 承接已有 Codex / 无上下文任务",

            "Takeover Report",

        ),

        "scripts/run_task_wizard_selftest.py": (

            "orphan-activation",

            "takeover-no-context",

            "running-risk",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "task wizard takeover coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"task wizard takeover marker missing: {marker}")





def check_default_closeout_sync_coverage(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "wuyong-task-wizard/internal-modules/wuyong-closeout-sync/MODULE.md": (

            "内部默认收尾能力",

            "不是公开入口",

            "updated / unchanged / needs-review / blocked",

            "Closeout Sync Report",

        ),

        "wuyong-task-wizard/SKILL.md": (

            "默认收尾同步协议",

            "不新增 closeout 菜单项",

            "任何分支最终输出前",

        ),

        "wuyong-task-wizard/references/routing-matrix.md": (

            "wuyong-closeout-sync",

            "internal closeout checkpoint",

        ),

        "prompt-packs/closeout-sync.md": (

            "Closeout Sync",

            "SYNC_SCOPE",

            "不把 closeout 做成 task wizard 主菜单项",

        ),

        "prompt-packs/task-wizard.md": (

            "closeout checkpoint",

            "Closeout Sync Report",

        ),

        "scripts/run_closeout_sync_selftest.py": (

            "feature-complete",

            "bugfix-complete",

            "stale-docs-detected",

        ),

        "scripts/run_task_wizard_selftest.py": (

            "post-task-closeout",

            "check_source_drift",

            "wuyong-closeout-sync",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "default closeout sync coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"default closeout sync marker missing: {marker}")



    for relative in (

        "wuyong-task-wizard/SKILL.md",

        "wuyong-task-wizard/README.md",

        "prompt-packs/task-wizard.md",

    ):

        path = ROOT / relative

        if path.exists():

            text = read_text(path)

            if "6. 任务收尾" in text or "7. 任务收尾" in text:

                add_problem(problems, "error", relative, "closeout must not be added as a public menu item")





def check_root_storage_layout_coverage(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "wuyong-task-wizard/SKILL.md": (

            "Root Layout 检测与迁移协议",

            "遵守已有规范",

            "生成迁移改造计划",

            "初始化新结构",

        ),

        "wuyong-task-wizard/references/root-storage-layout.md": (

            "CONTEXT_ROOT",

            "ARTIFACT_ROOT",

            "KNOWLEDGE_ROOT",

            "root-defaults.json",

            "project_slug",

            "task_id",

            "run_id",

            "migration proposal",

        ),

        "wuyong-task-wizard/templates/root-migration-proposal-template.md": (

            "# Root Migration Proposal",

            "Existing Governance",

            "Files Not To Touch",

        ),

        "wuyong-task-wizard/templates/root-initialization-readme-template.md": (

            "root-initialization-readme-template.md",

            "CONTEXT_ROOT README Requirements",

            "ARTIFACT_ROOT README Requirements",

            "KNOWLEDGE_ROOT README Requirements",

            "non-destructive",

            "already initialized",

        ),

        "wuyong-task-wizard/templates/path-contract-template.md": (

            "Root Layout Status",

            "CONTEXT_ROOT",

            "ARTIFACT_ROOT",

            "KNOWLEDGE_ROOT",

        ),

        "prompt-packs/task-wizard.md": (

            "Root Layout 检测",

            "README.md / AGENTS.md",

            "KNOWLEDGE_ROOT 特别规则",

        ),

        "scripts/run_task_wizard_selftest.py": (

            "context-existing-nonconforming",

            "context-empty-init",

            "artifacts-empty-init",

            "knowledge-existing-readme",

            "knowledge-empty-init",

            "root-missing-readonly",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "root storage layout coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"root storage layout marker missing: {marker}")





def check_task_wizard_habit_route_coverage(problems: list[dict[str, str]]) -> None:

    relative = "wuyong-task-wizard/references/routing-matrix.md"

    path = ROOT / relative

    if not path.exists():

        add_problem(problems, "error", relative, "task wizard routing matrix is missing")

        return

    text = read_text(path)

    for marker in ("wuyong-habit-lite", "wuyong-habit-full"):

        if marker not in text:

            add_problem(problems, "error", relative, f"task wizard routing matrix missing {marker}")



    expected_route_markers = {

        "健康检查": COMMON_ROUTE_SKILLS,

        "修 bug": COMMON_ROUTE_SKILLS,

        "分析代码": COMMON_ROUTE_SKILLS,

        "开发小项目 / 小任务": COMMON_ROUTE_SKILLS,

        "开发大项目 / 长任务": COMMON_ROUTE_SKILLS,

        "承接已有 Codex / 无上下文任务": COMMON_ROUTE_SKILLS,

    }

    lines = text.splitlines()

    for branch, markers in expected_route_markers.items():

        row = next((line for line in lines if line.startswith(f"| {branch} |")), "")

        if not row:

            add_problem(problems, "error", relative, f"routing matrix missing route row for {branch}")

            continue

        for marker in markers:

            if marker not in row:

                add_problem(problems, "error", relative, f"routing matrix route {branch} missing {marker}")

        route_skills = set(re.findall(r"wuyong-[a-z0-9-]+", row))

        extra_skills = sorted(route_skills - COMMON_ROUTE_SKILLS)

        if extra_skills:

            add_problem(

                problems,

                "error",

                relative,

                f"routing matrix primary route {branch} must list only common skills, found {', '.join(extra_skills)}",

            )



    reentry_markers = {

        "wuyong-task-wizard/SKILL.md": (

            "Habit Re-Entry Gate",

            "habit_reentry_required",

            "previous_habit_status_reusable",

            "不得把上一阶段的 Habit Mode Status 当成后续阶段 active 证据",

            "Progress Status",

            "long_wait_after_tool_return",

            "cleanup gate 是 habit activation 的前置条件",

            "agent_inventory_status",

        ),

        "prompt-packs/task-wizard.md": (

            "Habit Re-Entry Gate",

            "不得复用上一阶段、上一轮回答或旧 Closeout Sync Report 的 Habit Mode Status",

            "progress_status",

            "long_wait_after_tool_return",

            "inventory_source",

            "spawn_allowed_after_cleanup",

        ),

        "wuyong-task-wizard/templates/task-wizard-output-template.md": (

            "Habit Re-Entry Gate",

            "habit_reentry_required",

            "continuation_allowed",

            "agent_evidence",

            "Progress Status",

            "long_wait_after_tool_return",

            "Agent Cleanup Gate",

            "agent_inventory_status",

            "inventory_source",

        ),

        "scripts/run_task_wizard_selftest.py": (

            "post-closeout-continuation-reentry",

            "progress-cadence-long-wait",

            "previous_habit_status_reusable: false",

            "不得单会话继续执行",

            "progress_status",

            "long_wait_after_tool_return",

            "Agent Cleanup Gate",

            "agent_inventory_status",

        ),

    }

    for marker_file, markers in reentry_markers.items():

        marker_path = ROOT / marker_file

        if not marker_path.exists():

            add_problem(problems, "error", marker_file, "habit re-entry coverage file is missing")

            continue

        marker_text = read_text(marker_path)

        for marker in markers:

            if marker not in marker_text:

                add_problem(problems, "error", marker_file, f"habit re-entry marker missing: {marker}")





def output_has_valid_agent_evidence(output: str) -> bool:

    if "agent_evidence: []" in output:

        return False

    return (

        "agent_evidence:" in output

        and "role:" in output

        and ("spawn_call_id:" in output or "runtime_agent_id:" in output)

        and "status:" in output

        and "one_line_result:" in output

    )





def check_runtime_agent_evidence_contract(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "wuyong-task-wizard/SKILL.md": (

            "agent_evidence",

            "agent_spawn_status: satisfied",

            "没有真实 spawn evidence",

        ),

        "wuyong-task-wizard/templates/task-wizard-output-template.md": (

            "agent_evidence",

            "spawn_call_id 或 runtime_agent_id",

        ),

        "prompt-packs/task-wizard.md": (

            "agent_evidence",

            "没有真实 spawn evidence",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-lite/MODULE.md": (

            "agent_evidence",

            "没有真实 spawn evidence",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md": (

            "agent_evidence",

            "没有真实 spawn evidence",

        ),

        "wuyong-habit-ultra/SKILL.md": (

            "agent_evidence",

            "缺失 floor agents 的运行不得写成 satisfied",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-lite/config.yaml": (

            "evidence_required_for_satisfied: true",

            "synthetic_outputs_may_satisfy: false",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-full/config.yaml": (

            "evidence_required_for_satisfied: true",

            "synthetic_outputs_may_satisfy: false",

        ),

        "wuyong-habit-ultra/config.yaml": (

            "evidence_required_for_satisfied: true",

            "synthetic_outputs_may_satisfy: false",

        ),

        "scripts/run_task_wizard_selftest.py": (

            "check_runtime_agent_evidence_contract",

            "agent_spawn_status satisfied requires non-empty agent_evidence",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "runtime agent evidence contract file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"runtime agent evidence marker missing: {marker}")



    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        import run_task_wizard_selftest as wizard_selftest



        for case in wizard_selftest.CASES:

            fixture = wizard_selftest.FIXTURE_ROOT / f"{case}.md"

            if not fixture.exists():

                continue

            output = wizard_selftest.build_output(case, wizard_selftest.read_text(fixture))

            if "agent_spawn_status: satisfied" in output and not output_has_valid_agent_evidence(output):

                add_problem(

                    problems,

                    "error",

                    "scripts/run_task_wizard_selftest.py",

                    f"{case} claims satisfied without non-empty agent_evidence",

                )

    except Exception as exc:  # noqa: BLE001 - audit must surface contract-check failure.

        add_problem(

            problems,

            "error",

            "scripts/run_task_wizard_selftest.py",

            f"could not verify synthetic agent evidence outputs: {exc}",

        )

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def check_legacy_classification_contract(problems: list[dict[str, str]]) -> None:

    files = (

        "wuyong-task-wizard/SKILL.md",

        "wuyong-task-wizard/references/routing-matrix.md",

        "wuyong-task-wizard/templates/task-wizard-output-template.md",

        "prompt-packs/task-wizard.md",

        "wuyong-task-wizard/internal-modules/wuyong-habit-lite/MODULE.md",

        "wuyong-task-wizard/internal-modules/wuyong-habit-lite/config.yaml",

        "wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md",

        "wuyong-task-wizard/internal-modules/wuyong-habit-full/config.yaml",

        "wuyong-habit-ultra/SKILL.md",

        "wuyong-habit-ultra/config.yaml",

    )

    for relative in files:

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "legacy classification check file is missing")

            continue

        text = read_text(path)

        for pattern in LEGACY_CLASSIFICATION_PATTERNS:

            if pattern in text:

                add_problem(problems, "error", relative, f"legacy classification pattern found: {pattern}")





def check_full_publish_authorization_contract(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md": (

            "proposal-only",

            "write-authorized",

            "publish-authorized",

            "commit / push 默认关闭",

            "明确授权",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-full/config.yaml": (

            "auto_commit: false",

            "auto_push: false",

            "default_authorization_status: proposal-only",

            "write-authorized",

            "publish-authorized",

            "wizard_internal_route:",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "full publish authorization file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"full publish authorization marker missing: {marker}")





def check_task_context_coverage(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "wuyong-task-wizard/internal-modules/wuyong-task-context/MODULE.md": (

            "TASK_CONTEXT_ROOT",

            "wuyong-context-task",

            "$env:USERPROFILE",

            "不要硬编码某个 macOS 用户目录",

            "全局轻量索引",

            "CONTEXT_ROOT/<project_slug>/tasks/<task_id>/",

            "全局任务",

            "6 位",

            "resume protocol",

            "wuyong-context-budgeter",

            "resume_load_plan",

            "lease",

            "Habit Re-Entry Gate",

            "standalone",

            "preflight",

            "delete",

            "restore",

            "root-defaults.json",

            "long_wait_after_tool_return",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py": (

            "init-root",

            "CUSTOM_TASK_CONTEXT_DIRNAME",

            "USERPROFILE",

            "create",

            "resume",

            "DEFAULT_RESUME_POLICY",

            "resume_load_plan",

            "sync_resume_artifacts",

            "checkpoint",

            "closeout",

            "release-lease",

            "validate",

            "list",

            "command_preflight",

            "delete_task",

            "restore_task",

            "root-defaults",

            "long_wait_after_tool_return",

            "atomic_write_json",

        ),

        "wuyong-task-context/templates/task-record.schema.json": (

            "global_task_no",

            "safety_boundary",

            "active_route_skills",

            "correction_memory",

            "resume_policy",

            "resume_safety",

        ),

        "wuyong-task-context/templates/run-record.schema.json": (

            "habit_reentry_gate",

            "resume_load_plan",

            "previous_habit_status_reusable",

            "continuation_allowed",

        ),

        "wuyong-task-wizard/SKILL.md": (

            "wuyong-task-context",

            "Task Context Status",

            "$wuyong-task-wizard 123456",

            "default public menu exactly 6",

            "Resume Execution Gate",

            "no_touch_exclusions",

            "same_task_command_guard_status",

            "Task Context Checkpoint Sync",

        ),

        "wuyong-task-wizard/templates/task-wizard-output-template.md": (

            "Task Context Status",

            "Context Budget Status",

            "Resume Execution Gate",

            "task_context_status",

            "same_task_command_guard_status",

            "global_task_no",

            "resume_command",

            "Wuyong Task Context Footer",

            "Task Context Checkpoint Sync",

        ),

        "wuyong-task-wizard/references/routing-matrix.md": (

            "wuyong-task-context",

            "wuyong-context-budgeter",

            "Task Context Route",

            "pending-allocation",

            "resume protocol",

            "Same-task command guard",

        ),

        "wuyong-task-wizard/references/root-storage-layout.md": (

            "TASK_CONTEXT_ROOT",

            "$env:USERPROFILE",

            "不要硬编码某个 macOS 用户目录",

            "全局轻量索引",

            "CONTEXT_ROOT/<project_slug>/tasks/<task_id>/",

            "next-task-no.json",

            "active-leases.json",

            "task-kb",

        ),

        "prompt-packs/task-wizard.md": (

            "wuyong-task-context",

            "wuyong-context-budgeter",

            "# Task Resume",

            "Task Context Status",

            "Context Budget Status",

            "previous_habit_status_reusable: false",

            "Resume Execution Gate",

            "no_touch_exclusions",

            "same_task_command_guard_status",

            "Task Context Checkpoint Sync",

        ),

        "prompt-packs/task-context.md": (

            "TASK_CONTEXT_ROOT",

            "Task Context",

            "wuyong-context-budgeter",

            "resume_load_plan",

            "Habit Re-Entry Gate",

            "preflight <task_no>",

            "closeout footer",

            "long_wait_after_tool_return",

        ),

        "scripts/run_task_context_selftest.py": (

            "task-context-create-basic",

            "task-context-resume-by-number",

            "task-context-active-lease",

            "task-context-habit-reentry",

            "task-context-context-budgeter-integration",

            "task-context-no-raw-evidence-on-resume",

            "task-context-checkpoint-syncs-resume-index",

            "task-context-resume-card-roots-and-boundary",

            "task-context-list-managed-tasks",

            "task-context-delete-and-restore-task",

            "task-context-command-preflight-requires-reentry",

            "task-context-global-root-defaults",

            "long_wait_after_tool_return",

        ),

        "scripts/run_task_wizard_selftest.py": (

            "task-number-resume",

            "same-task-command-continuation-guard",

            "root-defaults-reuse",

            "wizard-session-latch-continuation",

            "# Task Resume",

            "Task Context Status",

            "Context Budget Status",

            "Resume Execution Gate",

            "no_touch_exclusions",

            "Task Context Checkpoint Sync",

        ),

        "wuyong-skill-versions.md": ("wuyong-task-context", "wuyong-context-budgeter"),

        "skill-map.md": ("wuyong-task-context", "Task Context Status", "wuyong-context-budgeter"),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "task context coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"task context marker missing: {marker}")





def check_control_plane_coverage(problems: list[dict[str, str]]) -> None:

    prompt_packs = {

        "wuyong-runtime-trace": "runtime-trace",

        "wuyong-policy-enforcer": "policy-enforcer",

        "wuyong-context-budgeter": "context-budgeter",

        "wuyong-verification-orchestrator": "verification-orchestrator",

        "wuyong-change-impact-reviewer": "change-impact-reviewer",

        "wuyong-ci-adapter": "ci-adapter",

        "wuyong-environment-doctor": "environment-doctor",

    }

    for skill in sorted(CONTROL_PLANE_SKILLS):

        skill_dir = ROOT / skill

        if not skill_dir.exists():

            add_problem(problems, "error", skill, "control plane skill directory is missing")

            continue

        required = (

            "SKILL.md",

            "VERSION",

            "README.md",

            "references/README.md",

            "templates/README.md",

            "scripts/install.sh",

            "scripts/install.ps1",

            "scripts/self-test.sh",

            "scripts/self-test.ps1",

            "scripts/macos/install.sh",

            "scripts/macos/self-test.sh",

            "scripts/linux/install.sh",

            "scripts/linux/self-test.sh",

            "scripts/windows/install.ps1",

            "scripts/windows/self-test.ps1",

        )

        for relative in required:

            if not (skill_dir / relative).exists():

                add_problem(problems, "error", f"{skill}/{relative}", "control plane file is missing")

        if skill in P0_CONTROL_PLANE_SKILLS:

            if not (skill_dir / "scripts" / "tool.py").exists():

                add_problem(problems, "error", f"{skill}/scripts/tool.py", "P0 control plane tool is missing")

            schema_files = list((skill_dir / "templates").glob("*.schema.json"))

            if not schema_files:

                add_problem(problems, "error", f"{skill}/templates", "P0 control plane JSON schema is missing")

        skill_text = read_text(skill_dir / "SKILL.md") if (skill_dir / "SKILL.md").exists() else ""

        for marker in (

            "internal support skill",

            "不是公开入口",

            "Lazy Load",

            "conditional-pending",

            "not-applicable",

            "used",

        ):

            if marker not in skill_text:

                add_problem(problems, "error", f"{skill}/SKILL.md", f"control plane marker missing: {marker}")

        pack = prompt_packs[skill]

        pack_path = ROOT / "prompt-packs" / f"{pack}.md"

        if not pack_path.exists():

            add_problem(problems, "error", f"prompt-packs/{pack}.md", "control plane prompt pack is missing")

        else:

            pack_text = read_text(pack_path)

            for marker in ("## Purpose", "## Use When", "## Variables", "## Prompt"):

                if marker not in pack_text:

                    add_problem(

                        problems,

                        "error",

                        f"prompt-packs/{pack}.md",

                        f"control plane prompt pack marker missing: {marker}",

                    )



    required_markers = {

        "wuyong-task-wizard/SKILL.md": (

            "references/routing-matrix.md",

            "references/internal-skill-coverage.md",

            "wuyong-runtime-trace",

            "wuyong-policy-enforcer",

            "wuyong-context-budgeter",

            "wuyong-verification-orchestrator",

            "wuyong-change-impact-reviewer",

            "wuyong-ci-adapter",

            "wuyong-environment-doctor",

        ),

        "wuyong-task-wizard/references/routing-matrix.md": (

            "Control Plane Route",

            "Default Closeout Route",

            "wuyong-runtime-trace",

            "wuyong-policy-enforcer",

            "wuyong-context-budgeter",

            "wuyong-verification-orchestrator",

            "wuyong-change-impact-reviewer",

            "wuyong-ci-adapter",

            "wuyong-environment-doctor",

        ),

        "wuyong-task-wizard/templates/task-wizard-output-template.md": (

            "Context Budget Status",

            "Runtime Trace Status",

            "Policy Decision Status",

            "Resume Execution Gate",

            "Verification Gate",

            "Change Impact Review",

            "Correction Improvement Proposal",

            "Task Context Checkpoint Sync",

        ),

        "wuyong-task-wizard/references/internal-skill-coverage.md": tuple(sorted(CONTROL_PLANE_SKILLS)),

        "prompt-packs/task-wizard.md": (

            "wuyong-context-budgeter",

            "wuyong-policy-enforcer",

            "wuyong-runtime-trace",

            "wuyong-verification-orchestrator",

            "on-demand",

            "minimal",

        ),

        "scripts/run_control_plane_selftest.py": (

            "control-plane-skill-registry",

            "runtime-trace-claim-without-evidence-fails",

            "runtime-trace-template-schema-aligned",

            "policy-enforcer-block-no-touch-write",

            "policy-enforcer-windows-no-touch-path",

            "policy-enforcer-posix-prefix-not-confused",

            "context-budgeter-minimal-plan",

            "context-budgeter-template-schema-aligned",

            "verification-no-matrix-not-completed",

            "minimal-resume-budget",

            "resume-before-action-gate",

            "correction-improvement-proposal",

        ),

        "scripts/run_long_task_simulation_selftest.py": (

            "long-task-control-plane-simulation",

            "long-task-tool-chain-integration",

            "TASK_CONTEXT_TOOL",

            "CONTEXT_BUDGETER_TOOL",

            "POLICY_TOOL",

            "RUNTIME_TRACE_TOOL",

            "VERIFICATION_TOOL",

        ),

        "scripts/run_all_checks.py": (

            "control-plane-selftest",

            "long-task-simulation-selftest",

            "scripts/run_control_plane_selftest.py",

            "scripts/run_long_task_simulation_selftest.py",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "control plane coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"control plane marker missing: {marker}")



    check_runtime_trace_template_tool_schema_alignment(problems)

    check_context_budgeter_template_tool_schema_alignment(problems)





def check_runtime_trace_template_tool_schema_alignment(problems: list[dict[str, str]]) -> None:

    template_path = ROOT / "wuyong-runtime-trace" / "templates" / "runtime-trace-template.json"

    tool_path = ROOT / "wuyong-runtime-trace" / "scripts" / "tool.py"

    try:

        template = json.loads(extract_json_document(read_text(template_path), template_path))

        tool = load_python_module("audit_runtime_trace_tool", tool_path)

        trace = tool.default_trace()

        if set(trace) != set(template):

            add_problem(

                problems,

                "error",

                rel(tool_path),

                f"runtime trace default fields differ from template: missing={sorted(set(template) - set(trace))} extra={sorted(set(trace) - set(template))}",

            )

        validation = tool.validate_trace(trace)

        if validation:

            add_problem(problems, "error", rel(tool_path), f"runtime trace default does not validate: {validation}")

        broken = dict(trace)

        broken.pop("global_task_no", None)

        if not any("global_task_no" in item for item in tool.validate_trace(broken)):

            add_problem(problems, "error", rel(tool_path), "runtime trace validate_trace does not catch missing global_task_no")

    except Exception as exc:  # noqa: BLE001 - audit must surface schema alignment failures.

        add_problem(problems, "error", rel(tool_path), f"runtime trace schema alignment check failed: {exc}")





def check_context_budgeter_template_tool_schema_alignment(problems: list[dict[str, str]]) -> None:

    template_path = ROOT / "wuyong-context-budgeter" / "templates" / "resume-load-plan-template.json"

    tool_path = ROOT / "wuyong-context-budgeter" / "scripts" / "tool.py"

    try:

        template = json.loads(extract_json_document(read_text(template_path), template_path))

        tool = load_python_module("audit_context_budgeter_tool", tool_path)

        plan = tool.build_plan(

            {

                "global_task_no": "000123",

                "resume": {"latest_run_id": "run-1"},

                "resume_policy": {"max_bootstrap_files": 12, "max_bootstrap_bytes": 30000},

            },

            {},

        )

        if set(plan) != set(template):

            add_problem(

                problems,

                "error",

                rel(tool_path),

                f"context budgeter plan fields differ from template: missing={sorted(set(template) - set(plan))} extra={sorted(set(plan) - set(template))}",

            )

        validation = tool.validate_plan(plan)

        if validation:

            add_problem(problems, "error", rel(tool_path), f"context budgeter default plan does not validate: {validation}")

        broken = dict(plan)

        broken.pop("run_id", None)

        if not any("run_id" in item for item in tool.validate_plan(broken)):

            add_problem(problems, "error", rel(tool_path), "context budgeter validate_plan does not catch missing run_id")

    except Exception as exc:  # noqa: BLE001 - audit must surface schema alignment failures.

        add_problem(problems, "error", rel(tool_path), f"context budgeter schema alignment check failed: {exc}")





def run_task_context_selftest() -> dict[str, Any]:

    return run_cli_selftest("run_task_context_selftest.py")





def check_frontend_business_map_coverage(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/MODULE.md": (

            "优先入口",

            "核心约束",

            "必填输入",

            "标准流程",

            "Intake",

            "Business Background Research",

            "Frontend Code Map",

            "Control Semantics Mapping",

            "Manual / Testcase Action Mapping",

            "Click Path Model",

            "Evidence / Knowledge Routing",

            "Closeout Sync",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/references/business-background-research.md": (

            "Business Background Brief",

            "不伪造业务背景",

            "引用来源",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/references/frontend-source-analysis.md": (

            "路由和页面入口",

            "API 调用",

            "权限判断",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/references/control-semantics.md": (

            "Control Semantics Table",

            "verified / likely / unverified",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-frontend-business-map/references/click-path-model.md": (

            "Click Path Model",

            "Wait Condition",

            "不要直接把 API smoke 冒充 UI 验收",

        ),

        "prompt-packs/frontend-business-map.md": (

            "PROJECT",

            "ONLINE_RESEARCH_ALLOWED",

            "Control Semantics Table",

            "Manual / Testcase Mapping",

            "Click Path Model",

        ),

        "prompt-packs/index.md": (

            "frontend-business-map",

            "ONLINE_RESEARCH_ALLOWED",

        ),

        "wuyong-task-wizard/references/routing-matrix.md": (

            "分析前端代码",

            "wuyong-frontend-business-map",

        ),

        "scripts/run_frontend_business_map_selftest.py": (

            "frontend-control-semantics-trigger",

            "online-business-background",

            "raw evidence",

            "verified / likely / unverified",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "frontend business map coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"frontend business map marker missing: {marker}")





def check_healthcheck_coverage(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "wuyong-task-wizard/SKILL.md": (

            "请选择健康检查范围",

            "wuyong-task-context",

            "wuyong-context-budgeter",

            "wuyong-correction-memory",

            "conditional-pending",

            "Healthcheck Result Matrix",

            "final_healthcheck_decision",

        ),

        "wuyong-task-wizard/references/routing-matrix.md": (

            "healthcheck.quick",

            "healthcheck.current-install",

            "healthcheck.full",

            "healthcheck.full-install",

            "--include-current-install",

            "--check-installed",

            "Healthcheck Result Matrix",

        ),

        "wuyong-task-wizard/templates/task-wizard-output-template.md": (

            "Healthcheck Result Matrix",

            "selected_healthcheck_mode",

            "final_healthcheck_decision",

            "installed_skill_count",

            "partial_or_unverified_items",

        ),

        "prompt-packs/healthcheck.md": (

            "wuyong-task-context",

            "wuyong-context-budgeter",

            "wuyong-correction-memory",

            "conditional-pending",

            "Healthcheck Result Matrix",

            "--include-current-install",

            "--check-installed",

            "selected_healthcheck_mode",

            "final_healthcheck_decision",

            "py -3 scripts\\run_all_checks.py",

        ),

        "prompt-packs/task-wizard.md": (

            "healthcheck.current-install",

            "Healthcheck Result Matrix",

            "selected_healthcheck_mode",

            "final_healthcheck_decision",

        ),

        "scripts/run_all_checks.py": (

            "--mode",

            "current-install",

            "metadata",

            "git_status_short",

            "installed_skill_count",

            "DISALLOWED_COMMAND_FRAGMENTS",

        ),

        "scripts/run_task_wizard_selftest.py": (

            "Healthcheck Result Matrix",

            "healthcheck.current-install",

            "selected_healthcheck_mode",

            "final_healthcheck_decision",

            "--include-current-install",

            "--check-installed",

            "py -3 scripts",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "healthcheck coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"healthcheck coverage marker missing: {marker}")





def check_slice_first_cluster_coverage(problems: list[dict[str, str]]) -> None:

    """Audit the default task-wizard/playdown contract after the slice-first migration.



    This replaces the former cluster-level marker wall for habit-first routing,

    mandatory multi-agent evidence, and always-on control-plane sections. Those

    components still exist as internal support, but the default public protocol is

    now Slice Contract first.

    """

    required_markers = {

        "wuyong-task-wizard/internal-modules/wuyong-slice-contract/MODULE.md": (

            "slice_id",

            "slice_type",

            "primary_goal",

            "primary_output",

            "allowed_reads",

            "allowed_writes",

            "allowed_files",

            "no_touch",

            "max_change_budget",

            "verification_command",

            "done_when",

            "stop_when",

            "evidence_required",

            "continuation_policy",

            "status",

            "pending",

            "running",

            "done",

            "partial",

            "blocked",

            "unverified",

            "out_of_scope",

            "只有 done 可以进入下一个 slice",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-slice-contract/references/complexity-budget.md": (

            "primary_goal 最多 1 个",

            "primary_output 最多 1 个",

            "max_modified_files",

            "默认不允许改依赖",

            "默认不允许跨多个业务模块",

        ),

        "wuyong-task-wizard/SKILL.md": (

            "Slice Contract",

            "Playdown Pipeline",

            "Execution Gate",

            "Verification Gate",

            "Result Status",

            "Next Action",

            "只有当前 slice 状态为 done",

            "6. 承接已有 Codex / 无上下文任务",

        ),

        "wuyong-task-wizard/templates/task-wizard-output-template.md": (

            "Current Understanding",

            "Slice Contract",

            "Playdown Pipeline",

            "Execution Gate",

            "Verification Gate",

            "Result Status",

            "Next Action",

        ),

        "wuyong-task-wizard/references/routing-matrix.md": (

            "route slice template",

            "Slice Contract",

            "Repro / Failure Signal",

            "Minimal Fix",

            "Verification Command",

            "analysis target",

            "one primary output",

            "plan-only first",

            "playdown pipeline",

            "default pipeline",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-task-playdown/MODULE.md": (

            "sequential only by default",

            "one active slice at a time",

            "auto-readonly",

            "auto-within-contract",

            "full-auto-playdown",

            "no automatic commit",

            "no automatic push",

            "no automatic knowledge write",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/schema.md": (

            "code-map",

            "interface-design",

            "vertical-slice",

            "test-complement",

            "closeout-proposal",

            "failed / blocked / unverified / out_of_scope stops the pipeline",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-lite/MODULE.md": (

            "canonical_skill: wuyong-habit",

            "forced_profile: lite",

            "compatibility_entry: true",

            "baseline target preference",

            "spawn_decision: no_spawn",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md": (

            "long/playdown execution",

            "用户明确确认",

            "slice pipeline",

            "baseline target preference",

            "不是无条件硬 floor",

            "每个 worker 必须有自己的 Slice Contract",

            "不能绕过 slice pipeline",

        ),

        "wuyong-habit-ultra/SKILL.md": (

            "canonical_skill: wuyong-habit",

            "forced_profile: ultra",

            "compatibility_entry: true",

            "baseline target preference",

            "semantic sharding",

        ),

        "scripts/run_task_wizard_selftest.py": (

            "ambiguous-task-must-create-slice-contract",

            "multi-goal-task-must-split",

            "no-verification-no-done",

            "over-change-budget-must-stop",

            "business-decision-must-ask-user",

            "readonly-slices-can-auto-continue",

            "write-slice-requires-contract",

            "failed-verification-stops-pipeline",

            "habit-lite-requires-two-adaptive-agents",

            "full-requires-plan-only-and-user-confirmation",

            "full-requires-four-adaptive-agents",

            "ultra-requires-eight-adaptive-agents",

            "all-habit-modes-adaptive-no-static-cap",

        ),

        "wuyong-task-wizard/internal-modules/module-versions.md": ("wuyong-slice-contract",),

        "README.md": ("wuyong-slice-contract", "slice-first"),

        "WUYONG_SKILL_CLUSTER.md": ("wuyong-slice-contract", "slice-first"),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "slice-first coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"slice-first marker missing: {marker}")



    menu_files = (

        "wuyong-task-wizard/SKILL.md",

        "wuyong-task-wizard/references/routing-matrix.md",

        "prompt-packs/task-wizard.md",

        "scripts/wuyong_route_engine.py",

    )

    for relative in menu_files:

        path = ROOT / relative

        if not path.exists():

            continue

        text = read_text(path)

        required_groups = (
            ("public menu removed", "Public task-wizard menus are removed"),
            ("explicit optional gate",),
        )

        for required_group in required_groups:

            if not any(required in text for required in required_group):

                add_problem(problems, "error", relative, f"task-wizard no-menu marker missing: {required_group[0]}")

        for forbidden in ("7. " + "创建 agent 友好的新项目", "8. " + "提交并 push 当前工程与知识库", "主菜单固定为 " + "8 项"):

            if forbidden in text:

                add_problem(problems, "error", relative, f"default task-wizard menu must not expose lifecycle action: {forbidden}")



    legacy_min_spawn = "minimum_spawned_sub_agents: "

    legacy_min_agents = "minimum_agents: "

    legacy_required_agents = "required_agents: "

    lite_config = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-lite" / "config.yaml"

    if lite_config.exists():

        text = read_text(lite_config)

        for required in (

            "canonical_skill: wuyong-habit",

            "forced_profile: lite",

            "compatibility_entry: true",

            "baseline_target_agents: 2",

            "canonical_planner: scripts/habit_concurrency.py",

            "canonical_gate: scripts/habit_gate.py",

            "canonical_cleanup_gate: scripts/habit_agent_cleanup_gate.py",

            "independent_planner_allowed: false",

            "real_subagent_evidence_required_for_spawn_claims: true",

            "roleplay_evidence_allowed: false",

        ):

            if required not in text:

                add_problem(problems, "error", rel(lite_config), f"habit-lite canonical compatibility marker missing: {required}")

        for forbidden in (legacy_min_agents + "3", legacy_required_agents + "3", legacy_min_spawn + "3", "spawn_agent_required: true"):

            if forbidden in text:

                add_problem(problems, "error", rel(lite_config), f"habit-lite must not use stale three-agent floor: {forbidden}")



    full_config = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-habit-full" / "config.yaml"

    if full_config.exists():

        text = read_text(full_config)

        for required in (

            "canonical_skill: wuyong-habit",

            "forced_profile: full",

            "compatibility_entry: true",

            "baseline_target_agents: 4",

            "canonical_planner: scripts/habit_concurrency.py",

            "canonical_gate: scripts/habit_gate.py",

            "canonical_cleanup_gate: scripts/habit_agent_cleanup_gate.py",

            "independent_planner_allowed: false",

            "real_subagent_evidence_required_for_spawn_claims: true",

            "roleplay_evidence_allowed: false",

        ):

            if required not in text:

                add_problem(problems, "error", rel(full_config), f"habit-full canonical compatibility marker missing: {required}")

        for forbidden in (legacy_min_agents + "5", legacy_required_agents + "5", legacy_min_spawn + "5", legacy_min_agents + "6", legacy_required_agents + "6", legacy_min_spawn + "6", "spawn_agent_required: true"):

            if forbidden in text:

                add_problem(problems, "error", rel(full_config), f"habit-full must not use stale static floor: {forbidden}")



    ultra_config = ROOT / "wuyong-habit-ultra" / "config.yaml"

    if ultra_config.exists():

        text = read_text(ultra_config)

        for required in (

            "canonical_skill: wuyong-habit",

            "forced_profile: ultra",

            "compatibility_entry: true",

            "baseline_target_agents: 8",

            "canonical_planner: scripts/habit_concurrency.py",

            "canonical_gate: scripts/habit_gate.py",

            "canonical_cleanup_gate: scripts/habit_agent_cleanup_gate.py",

            "independent_planner_allowed: false",

            "restores_supervisor_broker_bridge_worktree_scheduler: false",

            "real_subagent_evidence_required_for_spawn_claims: true",

            "roleplay_evidence_allowed: false",

        ):

            if required not in text:

                add_problem(problems, "error", rel(ultra_config), f"habit-ultra canonical compatibility marker missing: {required}")

        for forbidden in (

            legacy_min_spawn + "3",

            "minimum_spawned_sub_agents: 4",

            legacy_min_spawn + "5",

            "minimum_spawned_sub_agents: 6",

            "spawn_agent_required: true",

        ):

            if forbidden in text:

                add_problem(problems, "error", rel(ultra_config), f"habit-ultra must not use stale static floor: {forbidden}")





def check_internal_safety_coverage(problems: list[dict[str, str]]) -> None:

    """Keep non-default safety surfaces covered after slimming the default wizard path."""

    required_existing_checks = (

        "check_task_wizard_takeover_coverage",

        "check_default_closeout_sync_coverage",

        "check_root_storage_layout_coverage",

        "check_task_context_coverage",

        "check_control_plane_coverage",

        "check_runtime_agent_evidence_contract",

    )

    audit_text = read_text(ROOT / "scripts" / "audit_skill_cluster.py")

    for marker in required_existing_checks:

        if f"def {marker}" not in audit_text:

            add_problem(problems, "error", "scripts/audit_skill_cluster.py", f"internal safety coverage helper missing: {marker}")



    required_markers = {

        "scripts/run_task_context_selftest.py": (

            "init-project-runtime-roots",

            "resolve-runtime-roots",

            "allocate",

            "resume",

        ),

        "scripts/run_supervisor_codex_protocol_selftest.py": (

            "Supervisor Mode Status",

            "must not be in default wizard template",

            "Slice Contract",

        ),

        "scripts/run_supervisor_control_plane_selftest.py": (

            "wuyong-task-wizard/supervisor/protocol.py",

            "wuyong-task-wizard/supervisor/session_summary.py",

            "wuyong-task-wizard/supervisor/safety.py",

        ),

        "wuyong-task-wizard/supervisor/protocol.py": (

            "worker_mode_required",

            "worker_cohort_required",

            "solo_execution_allowed",

            "blocked_actions",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py": (

            "command_preflight",

            "resume_load_plan",

            "sync_resume_artifacts",

            "init_project_runtime_roots",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-full/config.yaml": (

            "canonical_skill: wuyong-habit",

            "forced_profile: full",

            "baseline_target_agents: 4",

            "independent_planner_allowed: false",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-habit-lite/config.yaml": (

            "canonical_skill: wuyong-habit",

            "forced_profile: lite",

            "baseline_target_agents: 2",

            "real_subagent_evidence_required_for_spawn_claims: true",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "internal safety coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"internal safety marker missing: {marker}")





def check_context_observation_compression_coverage(problems: list[dict[str, str]]) -> None:

    required_markers = {

        "scripts/context_observation_compressor.py": (

            "CompressionRule",

            "compress_observation",

            "detect_uncovered_big_output",

            "record_compression_event",

            "preserved_due_to_error",

        ),

        "scripts/run_context_observation_compressor_selftest.py": (

            "error-preserved",

            "git-compressed",

            "uncovered-big-output",

            "markdown-no-raw-giant-body",

            "sensitive-output-redacted",

        ),

        "templates/context-compression-rule/template.json": (

            "rule_id",

            "trigger_regex",

            "confidence",

            "times_complained",

            "upstream_inspired_by",

        ),

        "wuyong-task-wizard/references/context-compression-feedback.md": (

            "need_full_output",

            "raw evidence remains in `ARTIFACT_ROOT`",

            "CONTEXT_ROOT receives compressed Markdown only",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/references/observational-context-compression.md": (

            "raw evidence remains in `ARTIFACT_ROOT`",

            "compression is not deletion",

            "confidence below threshold disables rule",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-closeout-sync/references/context-compression-policy.md": (

            "compression_status",

            "preserved_due_to_error",

            "needs_full_output",

        ),

        "wuyong-task-wizard/internal-modules/wuyong-task-playdown/references/context-compression-in-worker-results.md": (

            "Worker result",

            "raw logs",

            "Supervisor gate",

        ),

    }

    for relative, markers in required_markers.items():

        path = ROOT / relative

        if not path.exists():

            add_problem(problems, "error", relative, "context observation compression coverage file is missing")

            continue

        text = read_text(path)

        for marker in markers:

            if marker not in text:

                add_problem(problems, "error", relative, f"context observation compression marker missing: {marker}")





def check_powershell_utf8_bom(problems: list[dict[str, str]]) -> None:

    for path in sorted(ROOT.rglob("*.ps1")):

        if any(part in SKIP_DIRS for part in path.parts):

            continue

        data = path.read_bytes()

        has_bom = data.startswith(b"\xef\xbb\xbf")

        payload = data[3:] if has_bom else data

        if any(byte >= 128 for byte in payload) and not has_bom:

            add_problem(

                problems,

                "error",

                rel(path),

                "PowerShell 5.1 requires UTF-8 BOM for scripts containing non-ASCII text",

            )





def run_flow_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_cluster_flow_selftest import run_selftest



        return run_selftest(keep_output=False)

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_prompt_pack_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_prompt_pack_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_profile_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_profile_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_execution_flow_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_execution_flow_selftest import run_selftest



        return run_selftest(keep_output=False)

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_cli_selftest(script_name: str, checked_cases: int = 1) -> dict[str, Any]:

    result = subprocess.run(

        [sys.executable, str(ROOT / "scripts" / script_name)],

        cwd=ROOT,

        text=True,

        encoding="utf-8",

        errors="replace",

        capture_output=True,

        check=False,

    )

    problems = [

        line[2:] if line.startswith("- ") else line

        for line in (result.stdout + "\n" + result.stderr).splitlines()

        if line.startswith("- ") or "Traceback" in line or "Error" in line

    ]

    if result.returncode != 0 and not problems:

        problems.append((result.stderr or result.stdout or f"{script_name} failed").strip())

    return {

        "status": "PASS" if result.returncode == 0 else "FAIL",

        "checked_cases": checked_cases if result.returncode == 0 else 0,

        "problems": problems,

        "warnings": [],

    }





def run_task_wizard_selftest() -> dict[str, Any]:

    return run_cli_selftest("run_task_wizard_selftest.py", checked_cases=10)





def run_task_wizard_supervisor_flag_selftest() -> dict[str, Any]:

    return run_cli_selftest("run_task_wizard_supervisor_flag_selftest.py")





def run_task_wizard_supervisor_worker_mode_selftest() -> dict[str, Any]:

    return run_cli_selftest("run_task_wizard_supervisor_worker_mode_selftest.py")





def run_control_plane_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_control_plane_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_long_task_simulation_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_long_task_simulation_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_bugfix_discipline_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_bugfix_discipline_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_closeout_sync_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_closeout_sync_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_frontend_business_map_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_frontend_business_map_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_codex_bridge_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_codex_bridge_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_agent_broker_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_agent_broker_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_broker_sqlite_robustness_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_broker_sqlite_robustness_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_parallel_broker_flow_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_parallel_broker_flow_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_worktree_orchestrator_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_worktree_orchestrator_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_worktree_broker_pr_summary_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_worktree_broker_pr_summary_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_worktree_authorization_gate_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_worktree_authorization_gate_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_worktree_readonly_repo_scan_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_worktree_readonly_repo_scan_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_worktree_authorized_create_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_worktree_authorized_create_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_task_wizard_parallel_route_selftest() -> dict[str, Any]:

    return run_cli_selftest("run_task_wizard_parallel_route_selftest.py")





def run_agent_friendly_project_starter_selftest() -> dict[str, Any]:

    return run_cli_selftest("run_agent_friendly_project_starter_selftest.py")





def run_supervisor_codex_protocol_selftest() -> dict[str, Any]:

    return run_cli_selftest("run_supervisor_codex_protocol_selftest.py")





def run_supervisor_console_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_supervisor_console_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_supervisor_console_state_machine_selftest() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_supervisor_console_state_machine_selftest import run_selftest



        return run_selftest()

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def run_capability_validate() -> dict[str, Any]:

    module = load_python_module("validate_skill_capabilities", ROOT / "scripts" / "validate_skill_capabilities.py")

    return module.run(ROOT)





def run_capability_registry_check() -> dict[str, Any]:

    module = load_python_module("build_skill_capability_registry", ROOT / "scripts" / "build_skill_capability_registry.py")

    return module.run(ROOT, check=True)





def run_trigger_eval_selftest() -> dict[str, Any]:

    module = load_python_module("run_trigger_eval_selftest", ROOT / "scripts" / "run_trigger_eval_selftest.py")

    return module.run_selftest(ROOT)





def run_routing_consistency_selftest() -> dict[str, Any]:

    module = load_python_module("run_routing_consistency_selftest", ROOT / "scripts" / "run_routing_consistency_selftest.py")

    return module.run_selftest(ROOT)





def run_all_checks() -> dict[str, Any]:

    scripts_dir = ROOT / "scripts"

    sys.path.insert(0, str(scripts_dir))

    try:

        from run_all_checks import run_checks



        return run_checks(include_install=False, include_composite_audit=False)

    finally:

        try:

            sys.path.remove(str(scripts_dir))

        except ValueError:

            pass





def build_audit(

    include_flow_selftest: bool = False,

    include_prompt_pack_selftest: bool = False,

    include_profile_selftest: bool = False,

    include_execution_flow_selftest: bool = False,

    include_task_wizard_selftest: bool = False,

    include_task_wizard_supervisor_flag_selftest: bool = False,

    include_task_wizard_supervisor_worker_mode_selftest: bool = False,

    include_task_context_selftest: bool = False,

    include_control_plane_selftest: bool = False,

    include_long_task_simulation_selftest: bool = False,

    include_frontend_business_map_selftest: bool = False,

    include_bugfix_discipline_selftest: bool = False,

    include_closeout_sync_selftest: bool = False,

    include_agent_friendly_project_starter_selftest: bool = False,

    include_supervisor_codex_protocol_selftest: bool = False,

    include_capability_metadata: bool = False,

    include_trigger_eval: bool = False,

    include_routing_consistency: bool = False,

    include_all_checks: bool = False,

) -> dict[str, Any]:

    problems: list[dict[str, str]] = []

    warnings: list[dict[str, str]] = []

    registry = load_registry(problems)

    skills = registry.get("skills", [])



    seen: set[str] = set()

    for item in skills:

        name = str(item.get("name") or "")

        if name in seen:

            add_problem(problems, "error", rel(REGISTRY), f"duplicate skill registry entry: {name}")

        seen.add(name)

        check_registered_skill(item, problems, warnings)



    check_no_extra_local_skill_dirs(problems)

    check_platform_installers(problems)

    check_upstream_audits(problems, warnings)

    check_external_projects(problems)

    check_migration_scripts(problems)

    check_dangerous_commands(problems)

    check_slice_first_cluster_coverage(problems)

    check_internal_safety_coverage(problems)

    check_legacy_classification_contract(problems)

    check_frontend_business_map_coverage(problems)

    check_healthcheck_coverage(problems)

    check_context_observation_compression_coverage(problems)

    check_powershell_utf8_bom(problems)



    audit: dict[str, Any] = {

        "status": "FAIL" if problems else "PASS",

        "checked_skills_count": len(skills),

        "problems": problems,

        "warnings": warnings,

    }

    if include_flow_selftest:

        try:

            flow_selftest = run_flow_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            flow_selftest = {

                "status": "FAIL",

                "output_dir": "",

                "problems": [f"flow selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["flow_selftest"] = flow_selftest

        if flow_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_cluster_flow_selftest.py",

                "cluster flow dry-run selftest failed",

            )

            audit["status"] = "FAIL"

    if include_prompt_pack_selftest:

        try:

            prompt_pack_selftest = run_prompt_pack_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            prompt_pack_selftest = {

                "status": "FAIL",

                "checked_packs": 0,

                "problems": [f"prompt pack selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["prompt_pack_selftest"] = prompt_pack_selftest

        if prompt_pack_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_prompt_pack_selftest.py",

                "prompt pack selftest failed",

            )

            audit["status"] = "FAIL"

    if include_profile_selftest:

        try:

            profile_selftest = run_profile_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            profile_selftest = {

                "status": "FAIL",

                "checked_profiles": 0,

                "checked_renders": 0,

                "problems": [f"profile selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["profile_selftest"] = profile_selftest

        if profile_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_profile_selftest.py",

                "profile selftest failed",

            )

            audit["status"] = "FAIL"

    if include_execution_flow_selftest:

        try:

            execution_flow_selftest = run_execution_flow_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            execution_flow_selftest = {

                "status": "FAIL",

                "checked_files": [],

                "problems": [f"execution flow selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["execution_flow_selftest"] = {

            "status": execution_flow_selftest.get("status", "FAIL"),

            "output_dir": execution_flow_selftest.get("output_dir", ""),

            "checked_files": len(execution_flow_selftest.get("checked_files", [])),

            "problems": execution_flow_selftest.get("problems", []),

            "warnings": execution_flow_selftest.get("warnings", []),

        }

        if execution_flow_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_execution_flow_selftest.py",

                "synthetic execution flow selftest failed",

            )

            audit["status"] = "FAIL"

    if include_task_wizard_selftest:

        try:

            task_wizard_selftest = run_task_wizard_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            task_wizard_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"task wizard selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["task_wizard_selftest"] = task_wizard_selftest

        if task_wizard_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_task_wizard_selftest.py",

                "task wizard selftest failed",

            )

            audit["status"] = "FAIL"

    if include_task_wizard_supervisor_flag_selftest:

        try:

            task_wizard_supervisor_flag_selftest = run_task_wizard_supervisor_flag_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            task_wizard_supervisor_flag_selftest = {

                "status": "FAIL",

                "checked_cases": [],

                "problems": [f"task wizard supervisor flag selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["task_wizard_supervisor_flag_selftest"] = task_wizard_supervisor_flag_selftest

        if task_wizard_supervisor_flag_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_task_wizard_supervisor_flag_selftest.py",

                "task wizard supervisor flag selftest failed",

            )

            audit["status"] = "FAIL"

    if include_task_wizard_supervisor_worker_mode_selftest:

        try:

            task_wizard_supervisor_worker_mode_selftest = run_task_wizard_supervisor_worker_mode_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            task_wizard_supervisor_worker_mode_selftest = {

                "status": "FAIL",

                "checked_cases": [],

                "problems": [f"task wizard supervisor worker mode selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["task_wizard_supervisor_worker_mode_selftest"] = task_wizard_supervisor_worker_mode_selftest

        if task_wizard_supervisor_worker_mode_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_task_wizard_supervisor_worker_mode_selftest.py",

                "task wizard supervisor worker mode selftest failed",

            )

            audit["status"] = "FAIL"

    if include_task_context_selftest:

        try:

            task_context_selftest = run_task_context_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            task_context_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"task context selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["task_context_selftest"] = task_context_selftest

        if task_context_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_task_context_selftest.py",

                "task context selftest failed",

            )

            audit["status"] = "FAIL"

    if include_control_plane_selftest:

        try:

            control_plane_selftest = run_control_plane_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            control_plane_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"control plane selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["control_plane_selftest"] = control_plane_selftest

        if control_plane_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_control_plane_selftest.py",

                "control plane selftest failed",

            )

            audit["status"] = "FAIL"

    if include_long_task_simulation_selftest:

        try:

            long_task_simulation_selftest = run_long_task_simulation_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            long_task_simulation_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"long task simulation selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["long_task_simulation_selftest"] = long_task_simulation_selftest

        if long_task_simulation_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_long_task_simulation_selftest.py",

                "long task simulation selftest failed",

            )

            audit["status"] = "FAIL"

    if include_frontend_business_map_selftest:

        try:

            frontend_business_map_selftest = run_frontend_business_map_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            frontend_business_map_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"frontend business map selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["frontend_business_map_selftest"] = frontend_business_map_selftest

        if frontend_business_map_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_frontend_business_map_selftest.py",

                "frontend business map selftest failed",

            )

            audit["status"] = "FAIL"

    if include_bugfix_discipline_selftest:

        try:

            bugfix_discipline_selftest = run_bugfix_discipline_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            bugfix_discipline_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"bugfix discipline selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["bugfix_discipline_selftest"] = bugfix_discipline_selftest

        if bugfix_discipline_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_bugfix_discipline_selftest.py",

                "bugfix discipline selftest failed",

            )

            audit["status"] = "FAIL"

    if include_closeout_sync_selftest:

        try:

            closeout_sync_selftest = run_closeout_sync_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            closeout_sync_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"closeout sync selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["closeout_sync_selftest"] = closeout_sync_selftest

        if closeout_sync_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_closeout_sync_selftest.py",

                "closeout sync selftest failed",

            )

            audit["status"] = "FAIL"

    if include_agent_friendly_project_starter_selftest:

        try:

            agent_friendly_project_starter_selftest = run_agent_friendly_project_starter_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            agent_friendly_project_starter_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"agent-friendly project starter selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["agent_friendly_project_starter_selftest"] = agent_friendly_project_starter_selftest

        if agent_friendly_project_starter_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_agent_friendly_project_starter_selftest.py",

                "agent-friendly project starter selftest failed",

            )

            audit["status"] = "FAIL"

    if include_supervisor_codex_protocol_selftest:

        try:

            supervisor_codex_protocol_selftest = run_supervisor_codex_protocol_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            supervisor_codex_protocol_selftest = {

                "status": "FAIL",

                "checked_cases": 0,

                "problems": [f"supervisor codex protocol selftest raised exception: {exc}"],

                "warnings": [],

            }

        audit["supervisor_codex_protocol_selftest"] = supervisor_codex_protocol_selftest

        if supervisor_codex_protocol_selftest.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_supervisor_codex_protocol_selftest.py",

                "supervisor codex protocol selftest failed",

            )

            audit["status"] = "FAIL"

    if include_capability_metadata:

        try:

            capability_validate = run_capability_validate()

            capability_registry = run_capability_registry_check()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            capability_validate = {"status": "FAIL", "checked_skills_count": 0, "problems": [str(exc)], "warnings": []}

            capability_registry = {"status": "FAIL", "skills_count": 0, "problems": [str(exc)], "drift": {"status": "FAIL", "items": []}}

        audit["capability_metadata"] = {

            "validate": capability_validate,

            "registry_check": capability_registry,

        }

        if capability_validate.get("status") != "PASS" or capability_registry.get("status") != "PASS":

            add_problem(audit["problems"], "error", "skill capability metadata", "capability metadata validation or registry freshness failed")

            audit["status"] = "FAIL"

    if include_trigger_eval:

        try:

            trigger_eval = run_trigger_eval_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            trigger_eval = {"status": "FAIL", "checked_skills_count": 0, "problems": [str(exc)], "warnings": []}

        audit["trigger_eval_selftest"] = trigger_eval

        if trigger_eval.get("status") != "PASS":

            add_problem(audit["problems"], "error", "scripts/run_trigger_eval_selftest.py", "trigger eval selftest failed")

            audit["status"] = "FAIL"

    if include_routing_consistency:

        try:

            routing_consistency = run_routing_consistency_selftest()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            routing_consistency = {"status": "FAIL", "checked_registry_skills": 0, "problems": [str(exc)], "warnings": []}

        audit["routing_consistency_selftest"] = routing_consistency

        if routing_consistency.get("status") != "PASS":

            add_problem(audit["problems"], "error", "scripts/run_routing_consistency_selftest.py", "routing consistency selftest failed")

            audit["status"] = "FAIL"

    if include_all_checks:

        try:

            all_checks = run_all_checks()

        except Exception as exc:  # noqa: BLE001 - optional selftest must surface as audit failure.

            all_checks = {

                "status": "FAIL",

                "summary": {"passed": 0, "failed": 1},

                "problems": [f"all checks raised exception: {exc}"],

            }

        audit["all_checks"] = {

            "status": all_checks.get("status", "FAIL"),

            "summary": all_checks.get("summary", {"passed": 0, "failed": 1}),

        }

        if all_checks.get("status") != "PASS":

            add_problem(

                audit["problems"],

                "error",

                "scripts/run_all_checks.py",

                "one-command healthcheck failed",

            )

            audit["status"] = "FAIL"

    return audit





def print_table(title: str, rows: list[dict[str, str]]) -> None:

    print(f"{title}:")

    if not rows:

        print("(none)")

        return

    headers = ["severity", "location", "message"]

    widths = {header: len(header) for header in headers}

    for row in rows:

        for header in headers:

            widths[header] = max(widths[header], len(row.get(header, "")))

    print(" | ".join(header.ljust(widths[header]) for header in headers))

    print(" | ".join("-" * widths[header] for header in headers))

    for row in rows:

        print(" | ".join(row.get(header, "").ljust(widths[header]) for header in headers))





def checked_case_count(value: Any) -> int:

    if isinstance(value, list):

        return len(value)

    if isinstance(value, int):

        return value

    return 0





def main() -> int:

    parser = argparse.ArgumentParser(description="Audit the local Wuyong skill cluster")

    parser.add_argument("--format", choices=("text", "json"), default="text")

    parser.add_argument("--include-flow-selftest", action="store_true")

    parser.add_argument("--include-prompt-pack-selftest", action="store_true")

    parser.add_argument("--include-profile-selftest", action="store_true")

    parser.add_argument("--include-execution-flow-selftest", action="store_true")

    parser.add_argument("--include-task-wizard-selftest", action="store_true")

    parser.add_argument("--include-task-wizard-supervisor-flag-selftest", action="store_true")

    parser.add_argument("--include-task-wizard-supervisor-worker-mode-selftest", action="store_true")

    parser.add_argument("--include-task-context-selftest", action="store_true")

    parser.add_argument("--include-control-plane-selftest", action="store_true")

    parser.add_argument("--include-long-task-simulation-selftest", action="store_true")

    parser.add_argument("--include-frontend-business-map-selftest", action="store_true")

    parser.add_argument("--include-bugfix-discipline-selftest", action="store_true")

    parser.add_argument("--include-closeout-sync-selftest", action="store_true")

    parser.add_argument("--include-agent-friendly-project-starter-selftest", action="store_true")

    parser.add_argument("--include-supervisor-codex-protocol-selftest", action="store_true")

    parser.add_argument("--include-capability-metadata", action="store_true")

    parser.add_argument("--include-trigger-eval", action="store_true")

    parser.add_argument("--include-routing-consistency", action="store_true")

    parser.add_argument("--include-v1-8", action="store_true")

    parser.add_argument("--include-all-checks", action="store_true")

    args = parser.parse_args()

    if args.include_v1_8:

        args.include_capability_metadata = True

        args.include_trigger_eval = True

        args.include_routing_consistency = True



    audit = build_audit(

        include_flow_selftest=args.include_flow_selftest,

        include_prompt_pack_selftest=args.include_prompt_pack_selftest,

        include_profile_selftest=args.include_profile_selftest,

        include_execution_flow_selftest=args.include_execution_flow_selftest,

        include_task_wizard_selftest=args.include_task_wizard_selftest,

        include_task_wizard_supervisor_flag_selftest=args.include_task_wizard_supervisor_flag_selftest,

        include_task_wizard_supervisor_worker_mode_selftest=args.include_task_wizard_supervisor_worker_mode_selftest,

        include_task_context_selftest=args.include_task_context_selftest,

        include_control_plane_selftest=args.include_control_plane_selftest,

        include_long_task_simulation_selftest=args.include_long_task_simulation_selftest,

        include_frontend_business_map_selftest=args.include_frontend_business_map_selftest,

        include_bugfix_discipline_selftest=args.include_bugfix_discipline_selftest,

        include_closeout_sync_selftest=args.include_closeout_sync_selftest,

        include_agent_friendly_project_starter_selftest=args.include_agent_friendly_project_starter_selftest,

        include_supervisor_codex_protocol_selftest=args.include_supervisor_codex_protocol_selftest,

        include_capability_metadata=args.include_capability_metadata,

        include_trigger_eval=args.include_trigger_eval,

        include_routing_consistency=args.include_routing_consistency,

        include_all_checks=args.include_all_checks,

    )

    if args.format == "json":

        print(json.dumps(audit, ensure_ascii=False, indent=2))

    else:

        print(audit["status"])

        print(f"checked skills count: {audit['checked_skills_count']}")

        if "flow_selftest" in audit:

            flow = audit["flow_selftest"]

            print("flow selftest:")

            print(f"status: {flow.get('status', 'UNKNOWN')}")

            print(f"output_dir: {flow.get('output_dir', '')}")

            print(f"problems: {len(flow.get('problems', []))}")

            print(f"warnings: {len(flow.get('warnings', []))}")

        if "prompt_pack_selftest" in audit:

            prompt = audit["prompt_pack_selftest"]

            print("prompt pack selftest:")

            print(f"status: {prompt.get('status', 'UNKNOWN')}")

            print(f"checked_packs: {prompt.get('checked_packs', 0)}")

            print(f"problems: {len(prompt.get('problems', []))}")

            print(f"warnings: {len(prompt.get('warnings', []))}")

        if "profile_selftest" in audit:

            profile = audit["profile_selftest"]

            print("profile selftest:")

            print(f"status: {profile.get('status', 'UNKNOWN')}")

            print(f"checked_profiles: {profile.get('checked_profiles', 0)}")

            print(f"checked_renders: {profile.get('checked_renders', 0)}")

            print(f"problems: {len(profile.get('problems', []))}")

            print(f"warnings: {len(profile.get('warnings', []))}")

        if "execution_flow_selftest" in audit:

            execution = audit["execution_flow_selftest"]

            print("execution flow selftest:")

            print(f"status: {execution.get('status', 'UNKNOWN')}")

            print(f"output_dir: {execution.get('output_dir', '')}")

            print(f"checked_files: {execution.get('checked_files', 0)}")

            print(f"problems: {len(execution.get('problems', []))}")

            print(f"warnings: {len(execution.get('warnings', []))}")

        if "task_wizard_selftest" in audit:

            wizard = audit["task_wizard_selftest"]

            print("task wizard selftest:")

            print(f"status: {wizard.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {wizard.get('checked_cases', 0)}")

            print(f"problems: {len(wizard.get('problems', []))}")

            print(f"warnings: {len(wizard.get('warnings', []))}")

        if "task_wizard_supervisor_flag_selftest" in audit:

            supervisor_flag = audit["task_wizard_supervisor_flag_selftest"]

            print("task wizard supervisor flag selftest:")

            print(f"status: {supervisor_flag.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {checked_case_count(supervisor_flag.get('checked_cases', 0))}")

            print(f"problems: {len(supervisor_flag.get('problems', []))}")

            print(f"warnings: {len(supervisor_flag.get('warnings', []))}")

        if "task_context_selftest" in audit:

            task_context = audit["task_context_selftest"]

            print("task context selftest:")

            print(f"status: {task_context.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {task_context.get('checked_cases', 0)}")

            print(f"problems: {len(task_context.get('problems', []))}")

            print(f"warnings: {len(task_context.get('warnings', []))}")

        if "control_plane_selftest" in audit:

            control_plane = audit["control_plane_selftest"]

            print("control plane selftest:")

            print(f"status: {control_plane.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {control_plane.get('checked_cases', 0)}")

            print(f"problems: {len(control_plane.get('problems', []))}")

            print(f"warnings: {len(control_plane.get('warnings', []))}")

        if "frontend_business_map_selftest" in audit:

            frontend = audit["frontend_business_map_selftest"]

            print("frontend business map selftest:")

            print(f"status: {frontend.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {frontend.get('checked_cases', 0)}")

            print(f"problems: {len(frontend.get('problems', []))}")

            print(f"warnings: {len(frontend.get('warnings', []))}")

        if "bugfix_discipline_selftest" in audit:

            bugfix = audit["bugfix_discipline_selftest"]

            print("bugfix discipline selftest:")

            print(f"status: {bugfix.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {bugfix.get('checked_cases', 0)}")

            print(f"problems: {len(bugfix.get('problems', []))}")

            print(f"warnings: {len(bugfix.get('warnings', []))}")

        if "closeout_sync_selftest" in audit:

            closeout = audit["closeout_sync_selftest"]

            print("closeout sync selftest:")

            print(f"status: {closeout.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {closeout.get('checked_cases', 0)}")

            print(f"problems: {len(closeout.get('problems', []))}")

            print(f"warnings: {len(closeout.get('warnings', []))}")

        if "codex_bridge_selftest" in audit:

            bridge = audit["codex_bridge_selftest"]

            print("codex bridge selftest:")

            print(f"status: {bridge.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {bridge.get('checked_cases', 0)}")

            print(f"problems: {len(bridge.get('problems', []))}")

            print(f"warnings: {len(bridge.get('warnings', []))}")

        if "agent_broker_selftest" in audit:

            broker = audit["agent_broker_selftest"]

            print("agent broker selftest:")

            print(f"status: {broker.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {broker.get('checked_cases', 0)}")

            print(f"problems: {len(broker.get('problems', []))}")

            print(f"warnings: {len(broker.get('warnings', []))}")

        if "broker_sqlite_robustness_selftest" in audit:

            broker_sqlite = audit["broker_sqlite_robustness_selftest"]

            print("broker sqlite robustness selftest:")

            print(f"status: {broker_sqlite.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {checked_case_count(broker_sqlite.get('checked_cases', 0))}")

            print(f"problems: {len(broker_sqlite.get('problems', []))}")

            print(f"warnings: {len(broker_sqlite.get('warnings', []))}")

        if "parallel_broker_flow_selftest" in audit:

            parallel_broker = audit["parallel_broker_flow_selftest"]

            print("parallel broker flow selftest:")

            print(f"status: {parallel_broker.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {parallel_broker.get('checked_cases', 0)}")

            print(f"problems: {len(parallel_broker.get('problems', []))}")

            print(f"warnings: {len(parallel_broker.get('warnings', []))}")

        if "worktree_orchestrator_selftest" in audit:

            worktree_orchestrator = audit["worktree_orchestrator_selftest"]

            print("worktree orchestrator selftest:")

            print(f"status: {worktree_orchestrator.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {worktree_orchestrator.get('checked_cases', 0)}")

            print(f"problems: {len(worktree_orchestrator.get('problems', []))}")

            print(f"warnings: {len(worktree_orchestrator.get('warnings', []))}")

        if "worktree_broker_pr_summary_selftest" in audit:

            worktree_broker_pr_summary = audit["worktree_broker_pr_summary_selftest"]

            print("worktree broker PR summary selftest:")

            print(f"status: {worktree_broker_pr_summary.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {worktree_broker_pr_summary.get('checked_cases', 0)}")

            print(f"problems: {len(worktree_broker_pr_summary.get('problems', []))}")

            print(f"warnings: {len(worktree_broker_pr_summary.get('warnings', []))}")

        if "worktree_authorization_gate_selftest" in audit:

            worktree_authorization_gate = audit["worktree_authorization_gate_selftest"]

            print("worktree authorization gate selftest:")

            print(f"status: {worktree_authorization_gate.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {worktree_authorization_gate.get('checked_cases', 0)}")

            print(f"problems: {len(worktree_authorization_gate.get('problems', []))}")

            print(f"warnings: {len(worktree_authorization_gate.get('warnings', []))}")

        if "worktree_readonly_repo_scan_selftest" in audit:

            worktree_readonly_repo_scan = audit["worktree_readonly_repo_scan_selftest"]

            print("worktree read-only repo scan selftest:")

            print(f"status: {worktree_readonly_repo_scan.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {worktree_readonly_repo_scan.get('checked_cases', 0)}")

            print(f"problems: {len(worktree_readonly_repo_scan.get('problems', []))}")

            print(f"warnings: {len(worktree_readonly_repo_scan.get('warnings', []))}")

        if "worktree_authorized_create_selftest" in audit:

            worktree_authorized_create = audit["worktree_authorized_create_selftest"]

            print("worktree authorized create selftest:")

            print(f"status: {worktree_authorized_create.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {worktree_authorized_create.get('checked_cases', 0)}")

            print(f"problems: {len(worktree_authorized_create.get('problems', []))}")

            print(f"warnings: {len(worktree_authorized_create.get('warnings', []))}")

        if "task_wizard_parallel_route_selftest" in audit:

            task_wizard_parallel_route = audit["task_wizard_parallel_route_selftest"]

            print("task wizard parallel route selftest:")

            print(f"status: {task_wizard_parallel_route.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {task_wizard_parallel_route.get('checked_cases', 0)}")

            print(f"problems: {len(task_wizard_parallel_route.get('problems', []))}")

            print(f"warnings: {len(task_wizard_parallel_route.get('warnings', []))}")

        if "agent_friendly_project_starter_selftest" in audit:

            agent_friendly_project_starter = audit["agent_friendly_project_starter_selftest"]

            print("agent-friendly project starter selftest:")

            print(f"status: {agent_friendly_project_starter.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {agent_friendly_project_starter.get('checked_cases', 0)}")

            print(f"problems: {len(agent_friendly_project_starter.get('problems', []))}")

            print(f"warnings: {len(agent_friendly_project_starter.get('warnings', []))}")

        if "supervisor_codex_protocol_selftest" in audit:

            supervisor_codex_protocol = audit["supervisor_codex_protocol_selftest"]

            print("supervisor codex protocol selftest:")

            print(f"status: {supervisor_codex_protocol.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {checked_case_count(supervisor_codex_protocol.get('checked_cases', 0))}")

            print(f"problems: {len(supervisor_codex_protocol.get('problems', []))}")

            print(f"warnings: {len(supervisor_codex_protocol.get('warnings', []))}")

        if "supervisor_console_selftest" in audit:

            supervisor_console = audit["supervisor_console_selftest"]

            print("supervisor console selftest:")

            print(f"status: {supervisor_console.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {checked_case_count(supervisor_console.get('checked_cases', 0))}")

            print(f"problems: {len(supervisor_console.get('problems', []))}")

            print(f"warnings: {len(supervisor_console.get('warnings', []))}")

        if "supervisor_console_state_machine_selftest" in audit:

            supervisor_console_state_machine = audit["supervisor_console_state_machine_selftest"]

            print("supervisor console state machine selftest:")

            print(f"status: {supervisor_console_state_machine.get('status', 'UNKNOWN')}")

            print(f"checked_cases: {checked_case_count(supervisor_console_state_machine.get('checked_cases', 0))}")

            print(f"problems: {len(supervisor_console_state_machine.get('problems', []))}")

            print(f"warnings: {len(supervisor_console_state_machine.get('warnings', []))}")

        if "all_checks" in audit:

            all_checks = audit["all_checks"]

            summary = all_checks.get("summary", {})

            print("all checks:")

            print(f"status: {all_checks.get('status', 'UNKNOWN')}")

            print(f"passed: {summary.get('passed', 0)}")

            print(f"failed: {summary.get('failed', 0)}")

        if "capability_metadata" in audit:

            capability = audit["capability_metadata"]

            validate = capability.get("validate", {})

            registry = capability.get("registry_check", {})

            print("capability metadata:")

            print(f"validate_status: {validate.get('status', 'UNKNOWN')}")

            print(f"registry_check_status: {registry.get('status', 'UNKNOWN')}")

            print(f"checked_skills_count: {validate.get('checked_skills_count', 0)}")

        if "trigger_eval_selftest" in audit:

            trigger = audit["trigger_eval_selftest"]

            print("trigger eval selftest:")

            print(f"status: {trigger.get('status', 'UNKNOWN')}")

            print(f"checked_skills_count: {trigger.get('checked_skills_count', 0)}")

            print(f"problems: {len(trigger.get('problems', []))}")

        if "routing_consistency_selftest" in audit:

            routing = audit["routing_consistency_selftest"]

            print("routing consistency selftest:")

            print(f"status: {routing.get('status', 'UNKNOWN')}")

            print(f"checked_registry_skills: {routing.get('checked_registry_skills', 0)}")

            print(f"problems: {len(routing.get('problems', []))}")

        print_table("problems table", audit["problems"])

        print_table("warnings table", audit["warnings"])

    return 0 if audit["status"] == "PASS" else 1





if __name__ == "__main__":

    raise SystemExit(main())
