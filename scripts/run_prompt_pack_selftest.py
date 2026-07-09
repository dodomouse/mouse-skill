#!/usr/bin/env python3
"""Validate prompt pack index, required sections, variables, and rendering."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PROMPT_PACK_ROOT = ROOT / "prompt-packs"
INDEX_PATH = PROMPT_PACK_ROOT / "index.md"
SELFTEST_ROOT = ROOT / "selftests" / "prompt-packs"
REQUIRED_PACKS_PATH = SELFTEST_ROOT / "required-packs.txt"
FORBIDDEN_PATTERNS_PATH = SELFTEST_ROOT / "forbidden-patterns.txt"
RENDER_SCRIPT = ROOT / "scripts" / "render_prompt_pack.py"
REQUIRED_SECTIONS = ("# ", "## Purpose", "## Use When", "## Variables", "## Prompt")
PLACEHOLDER_RE = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
PACK_REQUIRED_MARKERS = {
    "healthcheck": (
        "请选择健康检查范围",
        "快速检查",
        "当前 Codex 安装一致性检查",
        "完整检查 + 临时安装",
        "wuyong-task-context",
        "wuyong-context-budgeter",
        "wuyong-correction-memory",
        "conditional-pending",
        "Healthcheck Result Matrix",
        "selected_healthcheck_mode",
        "final_healthcheck_decision",
        "--check-installed",
        "--include-current-install",
        "py -3 scripts\\run_all_checks.py",
    ),
    "task-wizard": (
        "3. 分析代码",
        "6. 承接已有 Codex / 无上下文任务",
        "请选择代码分析类型",
        "wuyong-frontend-business-map",
        "wuyong-correction-memory",
        "Correction Memory Status",
        "Self-Improving Preflight",
        "TASK_CONTEXT_ROOT/self-improving",
        "Habit Re-Entry Gate",
        "habit_reentry_required",
        "wuyong-task-context",
        "wuyong-context-budgeter",
        "Task Context Status",
        "Context Budget Status",
        "Policy Decision",
        "Verification Gate",
        "# Task Resume",
        "wuyong-context-task",
        "not_allocated",
        "$env:USERPROFILE",
        "不要硬编码某个 macOS 用户目录",
        "全局轻量索引",
        "CONTEXT_ROOT/<project_slug>/tasks/<task_id>/",
        "--check-installed",
        "--include-current-install",
        "每约 30 秒",
        "long_wait_after_tool_return",
        "agent_evidence",
        "没有真实 spawn evidence",
        "used 必须有对应产物证据",
        "conditional-pending",
        "not-applicable",
        "Code Map",
        "Interface Contract",
        "Normalized Testcases",
        "RED / GREEN / REFACTOR",
        "Diagnosis Report",
        "Evidence Manifest / Artifact Links",
        "Forward Sync Gate",
        "wuyong_forward_sync.py plan",
        "wuyong_forward_sync.py apply",
        "--confirmed",
        "高版本 release 分支前必须先获得用户明确同意",
    ),
    "runtime-trace": (
        "runtime trace",
        "claim_evidence_map",
        "tools_used",
        "raw payload",
        "unverified",
        "scripts/tool.py",
        "claim-check",
    ),
    "policy-enforcer": (
        "Policy Decision",
        "allow / block / needs_user_decision",
        "allowed paths",
        "no-touch paths",
        "raw evidence",
        "scripts/tool.py",
        "force push block",
    ),
    "context-budgeter": (
        "minimal bootstrap",
        "resume_load_plan",
        "raw_evidence_loaded=false",
        "task_kb_full_loaded=false",
        "history_runs_loaded=false",
        "all_skill_docs_loaded=false",
        "forbidden_loads",
        "deferred_files",
    ),
    "verification-orchestrator": (
        "Verification Gate",
        "acceptance_matrix",
        "completion_decision",
        "cannot_claim_done_reasons",
        "smoke",
        "scripts/tool.py",
        "changed_files 缺 Change Impact Review",
    ),
    "change-impact-reviewer": (
        "Change Impact Report",
        "Diff Purpose Map",
        "Rollback Plan",
        "Review Recommendation",
    ),
    "ci-adapter": (
        "detected_ci",
        "minimal_commands",
        "full_commands",
        "ci_failure_mapping",
    ),
    "environment-doctor": (
        "environment_status",
        "runtime_versions",
        "missing_dependencies",
        "sandbox_differences",
    ),
    "task-context": (
        "TASK_CONTEXT_ROOT",
        "GLOBAL_TASK_NO",
        "wuyong-context-budgeter",
        "resume_load_plan",
        "Habit Re-Entry Gate",
        "previous_habit_status_reusable: false",
        "closeout footer",
        "wuyong-context-task",
        "not_allocated",
        "$env:USERPROFILE",
        "不要硬编码某个 macOS 用户目录",
        "全局轻量索引",
        "CONTEXT_ROOT/<project_slug>/tasks/<task_id>/",
        "Self-Improving Preflight",
        "TASK_CONTEXT_ROOT/self-improving",
        "forbidden_loads",
        "self-improving COLD archive",
    ),
    "frontend-business-map": (
        "Control Semantics Table",
        "Manual / Testcase Mapping",
        "Click Path Model",
        "ONLINE_RESEARCH_ALLOWED",
        "verified / likely / unverified",
    ),
}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def configure_output_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")


def extract_json_document(text: str) -> str:
    if text.lstrip().startswith("{"):
        return text
    fence = "```json"
    start = text.find(fence)
    if start == -1:
        raise ValueError("missing ```json fenced block")
    json_start = text.find("\n", start)
    if json_start == -1:
        raise ValueError("unterminated ```json fence")
    end = text.find("```", json_start + 1)
    if end == -1:
        raise ValueError("unterminated ```json fenced block")
    return text[json_start + 1 : end].strip()


def read_lines(path: Path) -> list[str]:
    return [
        line.strip()
        for line in read_text(path).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def load_index(problems: list[str]) -> dict[str, Any]:
    try:
        data = json.loads(extract_json_document(read_text(INDEX_PATH)))
    except Exception as exc:  # noqa: BLE001 - selftest boundary.
        problems.append(f"prompt-packs/index.md is not parseable JSON: {exc}")
        return {"prompt_packs": []}
    if data.get("schema_version") != 1:
        problems.append("prompt-packs/index.md schema_version must be 1")
    if not isinstance(data.get("prompt_packs"), list):
        problems.append("prompt-packs/index.md must contain prompt_packs array")
        data["prompt_packs"] = []
    return data


def dummy_value(key: str) -> str:
    if key.endswith("_ROOT") or key in {"TASK_FILE", "PLAN_ROOT", "PROPOSAL_FILE"}:
        return f"/tmp/wuyong-prompt-pack/{key.lower()}"
    if key == "USER_GOAL":
        return "整理一个 synthetic dry-run 目标，不访问真实项目。"
    if key == "BIG_TASK":
        return "把 synthetic 检查系统拆成 plan-only task graph。"
    if key == "CLAIM_OR_TASK":
        return "SYN-CHECK-001 evidence is sufficient."
    if key == "FRONTEND_STACK":
        return "React / Vite"
    if key == "BUSINESS_DOMAIN":
        return "synthetic order management"
    if key == "BUSINESS_KEYWORDS":
        return "orders, approvals, status flow"
    if key == "ONLINE_RESEARCH_ALLOWED":
        return "no"
    if key == "TESTCASE_PATHS":
        return "/tmp/wuyong-prompt-pack/testcases"
    if key == "MANUAL_PATHS":
        return "/tmp/wuyong-prompt-pack/manuals"
    if key == "OUTPUT_GOAL":
        return "Control Semantics Table and Click Path Model"
    if key == "ALLOWED_PATHS":
        return "/tmp/wuyong-prompt-pack"
    if key == "NO_TOUCH_PATHS":
        return "/tmp/wuyong-prompt-pack/no-touch"
    if key == "ACCEPTANCE":
        return "offline mode lists gaps and does not fabricate background"
    return f"demo-{key.lower()}"


def run_command(args: list[str]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8:replace"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def check_pack_file(
    name: str,
    path: Path,
    index_variables: list[str],
    forbidden_patterns: list[str],
    problems: list[str],
) -> None:
    if not path.exists():
        problems.append(f"{name}: pack file missing: {path.relative_to(ROOT).as_posix()}")
        return

    text = read_text(path)
    if not text.startswith("# "):
        problems.append(f"{name}: missing # title")
    for section in REQUIRED_SECTIONS[1:]:
        if section not in text:
            problems.append(f"{name}: missing {section}")

    placeholders = sorted(set(PLACEHOLDER_RE.findall(text)))
    if sorted(index_variables) != placeholders:
        problems.append(
            f"{name}: index variables {sorted(index_variables)} do not match placeholders {placeholders}"
        )

    for pattern in forbidden_patterns:
        if pattern in text:
            problems.append(f"{name}: forbidden pattern found: {pattern}")

    for marker in PACK_REQUIRED_MARKERS.get(name, ()):
        if marker not in text:
            problems.append(f"{name}: missing required marker {marker}")


def check_render(name: str, variables: list[str], forbidden_patterns: list[str], problems: list[str]) -> None:
    if not variables:
        result = run_command([sys.executable, str(RENDER_SCRIPT), "--name", name])
        if result.returncode != 0:
            problems.append(f"{name}: render without variables failed: {result.stderr.strip()}")
        for pattern in forbidden_patterns:
            if pattern in result.stdout:
                problems.append(f"{name}: rendered prompt contains forbidden pattern {pattern}")
        return

    args = [sys.executable, str(RENDER_SCRIPT), "--name", name]
    for key in variables:
        args.extend(["--var", f"{key}={dummy_value(key)}"])
    result = run_command(args)
    if result.returncode != 0:
        problems.append(f"{name}: render with dummy variables failed: {result.stderr.strip()}")
        return
    if "{{" in result.stdout or "}}" in result.stdout:
        problems.append(f"{name}: rendered prompt still contains unresolved placeholders")
    for pattern in forbidden_patterns:
        if pattern in result.stdout:
            problems.append(f"{name}: rendered prompt contains forbidden pattern {pattern}")


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    checked_packs = 0

    for path in (INDEX_PATH, REQUIRED_PACKS_PATH, FORBIDDEN_PATTERNS_PATH, RENDER_SCRIPT):
        if not path.exists():
            problems.append(f"missing required file: {path.relative_to(ROOT).as_posix()}")

    index = load_index(problems) if INDEX_PATH.exists() else {"prompt_packs": []}
    required_packs = read_lines(REQUIRED_PACKS_PATH) if REQUIRED_PACKS_PATH.exists() else []
    forbidden_patterns = read_lines(FORBIDDEN_PATTERNS_PATH) if FORBIDDEN_PATTERNS_PATH.exists() else []

    packs = index.get("prompt_packs", [])
    pack_map: dict[str, dict[str, Any]] = {}
    for pack in packs:
        name = str(pack.get("name") or "")
        path_value = str(pack.get("path") or "")
        if not name:
            problems.append("index contains prompt pack without name")
            continue
        if name in pack_map:
            problems.append(f"duplicate prompt pack in index: {name}")
        pack_map[name] = pack
        if Path(path_value).stem != name:
            problems.append(f"{name}: index path filename must match pack name")
        path = Path(path_value)
        if path.is_absolute() or ".." in path.parts or path.parent != Path("prompt-packs") or path.suffix != ".md":
            problems.append(f"{name}: index path must be a prompt-packs/*.md relative path")

    for name in required_packs:
        if name not in pack_map:
            problems.append(f"required pack missing from index: {name}")
    physical_packs = {
        path.stem
        for path in PROMPT_PACK_ROOT.glob("*.md")
        if path.name not in {"README.md", "index.md"}
    }
    orphan_packs = sorted(physical_packs - set(pack_map))
    if orphan_packs:
        problems.append(f"prompt-packs missing from index: {', '.join(orphan_packs)}")

    for name, pack in sorted(pack_map.items()):
        checked_packs += 1
        path = ROOT / str(pack.get("path") or "")
        variables = list(pack.get("variables") or [])
        if not isinstance(pack.get("variables"), list):
            problems.append(f"{name}: variables must be an array")
            variables = []
        check_pack_file(name, path, [str(item) for item in variables], forbidden_patterns, problems)
        check_render(name, [str(item) for item in variables], forbidden_patterns, problems)

    status = "FAIL" if problems else "PASS"
    return {
        "status": status,
        "checked_packs": checked_packs,
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"checked_packs: {result['checked_packs']}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Wuyong prompt pack selftests")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    result = run_selftest()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=True, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    configure_output_streams()
    raise SystemExit(main())
