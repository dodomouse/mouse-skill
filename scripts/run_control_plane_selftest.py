#!/usr/bin/env python3
"""Deterministic selftests for the Wuyong control plane contract."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from skill_capability_lib import read_text


ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "wuyong-skill-versions.md"
INTERNAL_MODULE_REGISTRY = ROOT / "registry" / "wuyong-internal-module-capabilities.json"
INTERNAL_MODULE_ROOT = ROOT / "wuyong-task-wizard" / "internal-modules"
TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "tool.py"
CUSTOM_TASK_CONTEXT_DIRNAME = "wuyong-context-task"
TEXT_SUFFIXES = {".md", ".py", ".sh", ".ps1", ".txt", ".json", ".yaml", ".yml"}
MINIMAL_BOOTSTRAP_FILES = (
    "task-record.json",
    "resume-card.md",
    "latest-run.json",
    "lease.json",
    "context-links.json",
)

CONTROL_PLANE_SKILLS = (
    "wuyong-runtime-trace",
    "wuyong-policy-enforcer",
    "wuyong-context-budgeter",
    "wuyong-verification-orchestrator",
    "wuyong-change-impact-reviewer",
    "wuyong-ci-adapter",
    "wuyong-environment-doctor",
)
P0_CONTROL_PLANE_SKILLS = (
    "wuyong-runtime-trace",
    "wuyong-policy-enforcer",
    "wuyong-context-budgeter",
    "wuyong-verification-orchestrator",
)
P1_P2_SKILLS = (
    "wuyong-change-impact-reviewer",
    "wuyong-ci-adapter",
    "wuyong-environment-doctor",
)
CONTROL_PACKS = (
    "runtime-trace",
    "policy-enforcer",
    "context-budgeter",
    "verification-orchestrator",
    "change-impact-reviewer",
    "ci-adapter",
    "environment-doctor",
)
CASES = (
    "control-plane-skill-registry",
    "no-extra-public-menu",
    "lazy-load-route-contract",
    "policy-before-write",
    "verification-before-completed",
    "runtime-trace-claim-map",
    "minimal-resume-budget",
    "resume-before-action-gate",
    "correction-improvement-proposal",
    "no-legacy-classification",
    "runtime-trace-claim-without-evidence-fails",
    "runtime-trace-template-schema-aligned",
    "runtime-trace-no-raw-payload",
    "runtime-trace-agent-evidence-required",
    "runtime-trace-route-skill-used-needs-evidence",
    "policy-enforcer-block-no-touch-write",
    "policy-enforcer-windows-no-touch-path",
    "policy-enforcer-posix-prefix-not-confused",
    "policy-enforcer-block-raw-evidence-to-context",
    "policy-enforcer-force-push-block",
    "policy-enforcer-commit-needs-confirmation",
    "policy-enforcer-readonly-allow",
    "policy-enforcer-active-lease-needs-user-decision",
    "policy-enforcer-gui-input-needs-user-decision",
    "context-budgeter-minimal-plan",
    "context-budgeter-template-schema-aligned",
    "context-budgeter-forbid-raw-evidence",
    "context-budgeter-defer-large-task-kb",
    "context-budgeter-no-all-skill-docs",
    "context-budgeter-max-bootstrap-files",
    "verification-no-matrix-not-completed",
    "verification-unverified-not-completed",
    "verification-smoke-only-partial",
    "verification-completed-needs-evidence",
    "verification-diff-needs-impact-review",
)
LEGACY_PATTERNS = (
    "DATA" + "_CLASSIFICATION",
    "数据" + "分级",
    "数据" + "分类",
    "company" + "-confidential",
    "personal" + " project",
    "company" + " project",
    "个人" + "项目",
    "公司" + "项目",
)

def read_json(path: Path) -> Any:
    return json.loads(read_text(path))


def extract_json_document(path: Path) -> dict[str, Any]:
    text = read_text(path)
    if not text.lstrip().startswith("{"):
        fence = "```json"
        start = text.find(fence)
        if start == -1:
            raise AssertionError(f"{path.relative_to(ROOT)} missing json fence")
        json_start = text.find("\n", start)
        end = text.find("```", json_start + 1)
        if json_start == -1 or end == -1:
            raise AssertionError(f"{path.relative_to(ROOT)} has invalid json fence")
        text = text[json_start + 1 : end].strip()
    return json.loads(text)


def control_plane_dir(name: str) -> Path:
    root_skill = ROOT / name
    if (root_skill / "SKILL.md").exists() or (root_skill / "MODULE.md").exists():
        return root_skill
    internal_module = INTERNAL_MODULE_ROOT / name
    if internal_module.exists():
        return internal_module
    return root_skill


def control_plane_doc(name: str) -> Path:
    directory = control_plane_dir(name)
    skill_doc = directory / "SKILL.md"
    if skill_doc.exists():
        return skill_doc
    return directory / "MODULE.md"


def control_plane_path(name: str, *parts: str) -> Path:
    return control_plane_dir(name).joinpath(*parts)


def configured_task_context_parent(tmpdir: Path) -> Path:
    return tmpdir / "task-context-root"


def resolved_task_context_root(tmpdir: Path) -> Path:
    return configured_task_context_parent(tmpdir) / CUSTOM_TASK_CONTEXT_DIRNAME


def run_tool(tmpdir: Path, *args: str) -> dict[str, Any]:
    env = os.environ.copy()
    env["WUYONG_TASK_CONTEXT_ROOT"] = str(configured_task_context_parent(tmpdir))
    env["CODEX_HOME"] = str(tmpdir / "codex-home")
    env["WUYONG_TASK_CONTEXT_LEGACY_COMPAT"] = "1"
    result = subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"tool failed: {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return json.loads(result.stdout)


def write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_json_tool(tool: Path, *args: str, expect_pass: bool = True) -> dict[str, Any]:
    result = subprocess.run(
        [sys.executable, str(tool), *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"{tool.relative_to(ROOT)} returned invalid JSON\nstdout={result.stdout}\nstderr={result.stderr}") from exc
    if expect_pass and result.returncode != 0:
        raise AssertionError(f"{tool.relative_to(ROOT)} failed unexpectedly: {payload}")
    if not expect_pass and result.returncode == 0:
        raise AssertionError(f"{tool.relative_to(ROOT)} unexpectedly passed: {payload}")
    return payload


def write_contract(tmpdir: Path) -> Path:
    contract = {
        "task_context_root_authorized": True,
        "identity": {
            "project_slug": "synthetic",
            "task_title": "Control Plane Resume",
            "task_goal": "Validate minimal resume budget.",
        },
        "roots": {
            "implementation_root": str(tmpdir / "impl"),
            "context_root": str(tmpdir / "context"),
            "artifact_root": str(tmpdir / "artifacts"),
            "knowledge_root": str(tmpdir / "knowledge"),
        },
        "path_contract": {
            "allowed_paths": [str(tmpdir / "impl")],
            "no_touch_paths": [str(tmpdir / "impl" / "no-touch")],
        },
        "wizard_state": {
            "required_route_skills": [
                "wuyong-task-context",
                "wuyong-context-budgeter",
                "wuyong-habit-lite",
                "wuyong-correction-memory",
            ],
            "active_route_skills": [
                "wuyong-task-context",
                "wuyong-context-budgeter",
                "wuyong-habit-lite",
                "wuyong-correction-memory",
            ],
        },
    }
    path = tmpdir / "contract.json"
    path.write_text(json.dumps(contract), encoding="utf-8")
    return path


def case_control_plane_skill_registry() -> None:
    data = extract_json_document(REGISTRY)
    registered = {item["name"] for item in data.get("skills", [])}
    internal_data = read_json(INTERNAL_MODULE_REGISTRY)
    registered_modules = {item["module_id"] for item in internal_data.get("modules", [])}
    for skill in CONTROL_PLANE_SKILLS:
        skill_dir = control_plane_dir(skill)
        if skill_dir.parent == ROOT:
            assert skill in registered, f"{skill} missing from registry"
        else:
            assert skill in registered_modules, f"{skill} missing from internal module registry"
            assert (skill_dir / "module.capability.json").exists(), f"{skill} missing module.capability.json"
        assert control_plane_doc(skill).exists(), f"{skill} missing SKILL.md or MODULE.md"
        assert (skill_dir / "VERSION").exists(), f"{skill} missing VERSION"
        assert (skill_dir / "README.md").exists(), f"{skill} missing README.md"
        if skill in P0_CONTROL_PLANE_SKILLS:
            assert (skill_dir / "scripts" / "tool.py").exists(), f"{skill} missing scripts/tool.py"
            assert any(
                path.suffix == ".json" and path.name.endswith(".schema.json")
                for path in (skill_dir / "templates").glob("*.json")
            ), f"{skill} missing machine-readable schema"
        assert (skill_dir / "references" / "README.md").exists(), f"{skill} missing references/README.md"
        assert (skill_dir / "templates" / "README.md").exists(), f"{skill} missing templates/README.md"
        assert any(
            path.name != "README.md" for path in (skill_dir / "templates").glob("*")
        ), f"{skill} missing output template"
    for pack in CONTROL_PACKS:
        assert (ROOT / "prompt-packs" / f"{pack}.md").exists(), f"{pack} prompt pack missing"


def case_no_extra_public_menu() -> None:
    menu = read_text(ROOT / "prompt-packs" / "task-wizard.md")
    for legacy_item in (
        "1. 健康检查",
        "2. 修 bug",
        "3. 分析代码",
        "4. 开发小项目 / 小任务",
        "5. 开发大项目 / 长任务",
        "6. 承接已有 Codex / 无上下文任务",
    ):
        assert legacy_item not in menu, "public menu must remain removed"
    assert "public_menu_count: 0" in menu, "task-wizard prompt must record public_menu_count: 0"
    assert "7. " + "创建 agent 友好的新项目" not in menu, "agent-friendly scaffold must not be a public menu item"
    assert "8. " + "提交并 push 当前工程与知识库" not in menu, "publish must not be a public menu item"
    text = "\n".join(
        read_text(path)
        for path in (
            ROOT / "wuyong-task-wizard" / "SKILL.md",
            ROOT / "prompt-packs" / "task-wizard.md",
        )
    )
    assert "explicit optional gate" in text

def case_lazy_load_route_contract() -> None:
    routing = read_text(ROOT / "wuyong-task-wizard" / "references" / "routing-matrix.md")
    prompt = read_text(ROOT / "prompt-packs" / "task-wizard.md")
    coverage = read_text(ROOT / "wuyong-task-wizard" / "references" / "internal-skill-coverage.md")
    for skill in P1_P2_SKILLS:
        assert skill in coverage, f"{skill} must remain documented as lazy-loaded"
    assert "按需启用" in coverage
    assert "Direct Execution" in routing
    assert "不得强制 workflow artifact" in prompt
    assert "Lazy Load" in read_text(control_plane_doc("wuyong-context-budgeter"))


def case_policy_before_write() -> None:
    combined = "\n".join(
        read_text(path)
        for path in (
            control_plane_doc("wuyong-policy-enforcer"),
            control_plane_path("wuyong-policy-enforcer", "templates", "policy-decision-template.md"),
            ROOT / "wuyong-task-wizard" / "references" / "routing-matrix.md",
            ROOT / "prompt-packs" / "task-wizard.md",
        )
    )
    for marker in ("写文件", "shell", "git", "knowledge write", "context write", "Policy Decision"):
        assert marker in combined, f"policy gate marker missing: {marker}"
    assert "force push" in combined
    assert "needs_user_decision" in combined


def case_verification_before_completed() -> None:
    combined = "\n".join(
        read_text(path)
        for path in (
            control_plane_doc("wuyong-verification-orchestrator"),
            control_plane_path("wuyong-verification-orchestrator", "templates", "acceptance-matrix-template.json"),
            ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md",
            ROOT / "prompt-packs" / "task-wizard.md",
        )
    )
    for marker in ("Verification Gate", "acceptance_matrix", "completion_decision", "cannot_claim_done_reasons"):
        assert marker in combined, f"verification marker missing: {marker}"
    assert (
        "不得声称 completed" in combined
        or "不得声称已完成" in combined
        or "不得声称完成" in combined
    )


def case_runtime_trace_claim_map() -> None:
    trace = extract_json_document(control_plane_path("wuyong-runtime-trace", "templates", "runtime-trace-template.json"))
    for key in (
        "tools_used",
        "commands_run",
        "files_read",
        "files_written",
        "agent_evidence",
        "route_skill_evidence",
        "policy_decisions",
        "verification_evidence",
        "claim_evidence_map",
    ):
        assert key in trace, f"runtime trace missing {key}"
    text = read_text(control_plane_path("wuyong-runtime-trace", "references", "claim-evidence-map.md"))
    for marker in ("completed", "verified", "used", "satisfied", "unverified"):
        assert marker in text, f"claim evidence marker missing: {marker}"


def case_minimal_resume_budget() -> None:
    with tempfile.TemporaryDirectory(prefix="control-plane-resume-") as tmp:
        tmpdir = Path(tmp)
        contract = write_contract(tmpdir)
        created = run_tool(tmpdir, "create", "--contract", str(contract))
        run_tool(tmpdir, "release-lease", created["global_task_no"], "--run-id", created["run_id"])
        resumed = run_tool(tmpdir, "resume", created["global_task_no"])
        plan = resumed["resume_load_plan"]
        assert plan["mode"] == "minimal"
        assert plan["raw_evidence_loaded"] is False
        assert plan["task_kb_full_loaded"] is False
        assert plan["history_runs_loaded"] is False
        assert plan["loaded_files"] == [
            "task-record.json",
            "resume-card.md",
            "latest-run.json",
            "lease.json",
            "context-links.json",
        ]
        assert "task-kb/facts.md" in plan["deferred_files"]
        assert resumed["roots"]["task_context_root"] == str(resolved_task_context_root(tmpdir))
        for key in ("implementation_root", "context_root", "artifact_root", "knowledge_root"):
            assert resumed["effective_config"][key], f"effective_config missing {key}"


def case_resume_before_action_gate() -> None:
    wizard_text = "\n".join(
        read_text(path)
        for path in (
            ROOT / "wuyong-task-wizard" / "SKILL.md",
            ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md",
            ROOT / "prompt-packs" / "task-wizard.md",
        )
    )
    for marker in (
        "Resume / Recovery",
        "resume/preflight",
        "Path Boundary",
        "Policy Decision",
        "lease",
        "只有这些路径要求持久化",
    ):
        assert marker in wizard_text, f"resume execution gate marker missing: {marker}"


def case_correction_improvement_proposal() -> None:
    combined = "\n".join(
        read_text(path)
        for path in (
            control_plane_path("wuyong-correction-memory", "templates", "correction-promotion-proposal-template.md"),
            control_plane_doc("wuyong-correction-memory"),
            ROOT / "wuyong-task-wizard" / "templates" / "task-wizard-output-template.md",
        )
    )
    for marker in (
        "Correction Improvement Proposal",
        "correction_candidate",
        "related_skill",
        "recurrence_risk",
        "should_update_skill",
        "proposed_target",
        "user_confirmation_needed",
    ):
        assert marker in combined, f"correction improvement marker missing: {marker}"


def case_no_legacy_classification() -> None:
    scan_files: list[Path] = []
    for skill in CONTROL_PLANE_SKILLS:
        scan_files.extend(
            path
            for path in control_plane_dir(skill).rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and path.suffix in TEXT_SUFFIXES
        )
    for pack in CONTROL_PACKS:
        scan_files.append(ROOT / "prompt-packs" / f"{pack}.md")
    scan_files.append(ROOT / "scripts" / "run_control_plane_selftest.py")
    for path in scan_files:
        text = read_text(path)
        for pattern in LEGACY_PATTERNS:
            assert pattern not in text, f"{path.relative_to(ROOT)} contains legacy pattern {pattern}"


def runtime_trace_tool() -> Path:
    return control_plane_path("wuyong-runtime-trace", "scripts", "tool.py")


def policy_tool() -> Path:
    return control_plane_path("wuyong-policy-enforcer", "scripts", "tool.py")


def budgeter_tool() -> Path:
    return control_plane_path("wuyong-context-budgeter", "scripts", "tool.py")


def verification_tool() -> Path:
    return control_plane_path("wuyong-verification-orchestrator", "scripts", "tool.py")


def case_runtime_trace_claim_without_evidence_fails() -> None:
    with tempfile.TemporaryDirectory(prefix="runtime-trace-tool-") as tmp:
        tmpdir = Path(tmp)
        trace = write_json(tmpdir / "trace.json", {"claim_evidence_map": []})
        claim = write_json(tmpdir / "claim.json", {"claim": "feature complete", "status": "completed"})
        payload = run_json_tool(runtime_trace_tool(), "claim-check", "--trace", str(trace), "--claim", str(claim), expect_pass=False)
        assert payload["status"] == "FAIL"


def case_runtime_trace_template_schema_aligned() -> None:
    template = extract_json_document(control_plane_path("wuyong-runtime-trace", "templates", "runtime-trace-template.json"))
    with tempfile.TemporaryDirectory(prefix="runtime-trace-schema-") as tmp:
        tmpdir = Path(tmp)
        trace_path = tmpdir / "trace.json"
        run_json_tool(
            runtime_trace_tool(),
            "init",
            "--trace",
            str(trace_path),
            "--global-task-no",
            "000123",
            "--run-id",
            "run-1",
            "--turn-id",
            "turn-1",
        )
        trace = read_json(trace_path)
        assert set(trace) == set(template), "runtime trace init fields must match template fields"
        assert trace["global_task_no"] == "000123"
        assert trace["run_id"] == "run-1"
        assert trace["turn_id"] == "turn-1"
        assert run_json_tool(runtime_trace_tool(), "validate", "--trace", str(trace_path))["status"] == "PASS"
        for missing in ("global_task_no", "run_id", "claim_evidence_map"):
            broken = dict(trace)
            broken.pop(missing)
            broken_path = write_json(tmpdir / f"missing-{missing}.json", broken)
            payload = run_json_tool(runtime_trace_tool(), "validate", "--trace", str(broken_path), expect_pass=False)
            assert payload["status"] == "FAIL"
            assert any(missing in problem for problem in payload["problems"])


def case_runtime_trace_no_raw_payload() -> None:
    with tempfile.TemporaryDirectory(prefix="runtime-trace-raw-") as tmp:
        tmpdir = Path(tmp)
        trace = tmpdir / "trace.json"
        run_json_tool(runtime_trace_tool(), "init", "--trace", str(trace))
        event = write_json(tmpdir / "event.json", {"kind": "tool", "raw_payload": "BEGIN RAW LOG"})
        payload = run_json_tool(runtime_trace_tool(), "append-event", "--trace", str(trace), "--event", str(event), expect_pass=False)
        assert "raw payload" in payload["reason"]


def case_runtime_trace_agent_evidence_required() -> None:
    with tempfile.TemporaryDirectory(prefix="runtime-trace-agent-") as tmp:
        trace = write_json(
            Path(tmp) / "trace.json",
            {
                **{key: [] for key in ("tools_used", "commands_run", "files_read", "files_written", "route_skill_evidence", "policy_decisions", "verification_evidence", "claim_evidence_map")},
                "agent_evidence": [{"role": "Verifier", "status": "satisfied", "one_line_result": ""}],
            },
        )
        payload = run_json_tool(runtime_trace_tool(), "validate", "--trace", str(trace), expect_pass=False)
        assert payload["status"] == "FAIL"


def case_runtime_trace_route_skill_used_needs_evidence() -> None:
    with tempfile.TemporaryDirectory(prefix="runtime-trace-route-") as tmp:
        trace = write_json(
            Path(tmp) / "trace.json",
            {
                **{key: [] for key in ("tools_used", "commands_run", "files_read", "files_written", "agent_evidence", "policy_decisions", "verification_evidence", "claim_evidence_map")},
                "route_skill_evidence": [{"skill": "wuyong-code-map", "status": "used", "evidence": []}],
            },
        )
        payload = run_json_tool(runtime_trace_tool(), "validate", "--trace", str(trace), expect_pass=False)
        assert payload["status"] == "FAIL"


def policy_request(tmpdir: Path, **updates: Any) -> Path:
    base: dict[str, Any] = {
        "action": "write_file",
        "command": "",
        "target_paths": [str(tmpdir / "impl" / "file.txt")],
        "roots": {
            "task_context_root": str(tmpdir / "task-context"),
            "implementation_root": str(tmpdir / "impl"),
            "context_root": str(tmpdir / "context"),
            "artifact_root": str(tmpdir / "artifacts"),
            "knowledge_root": str(tmpdir / "knowledge"),
        },
        "allowed_paths": [str(tmpdir / "impl")],
        "no_touch_paths": [str(tmpdir / "impl" / "no-touch")],
        "risk": {
            "destructive": False,
            "sensitive_material_risk": "none",
            "secret_risk": "none",
            "raw_evidence_risk": "none",
            "unauthorized_write_risk": "none",
        },
        "user_confirmation": {"numbered_confirmation": False, "confirmation_text": ""},
    }
    for key, value in updates.items():
        if key == "risk":
            base["risk"].update(value)
        elif key == "roots":
            base["roots"].update(value)
        else:
            base[key] = value
    return write_json(tmpdir / "request.json", base)


def case_policy_enforcer_block_no_touch_write() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-no-touch-") as tmp:
        tmpdir = Path(tmp)
        request = policy_request(tmpdir, target_paths=[str(tmpdir / "impl" / "no-touch" / "blocked.txt")])
        payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
        assert payload["decision"] == "block"


def case_policy_enforcer_windows_no_touch_path() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-windows-path-") as tmp:
        tmpdir = Path(tmp)
        request = policy_request(
            tmpdir,
            target_paths=["C:\\repo\\impl\\no-touch\\blocked.txt"],
            allowed_paths=["C:\\repo\\impl"],
            no_touch_paths=["C:\\repo\\impl\\no-touch"],
        )
        payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
        assert payload["decision"] == "block"


def case_policy_enforcer_posix_prefix_not_confused() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-posix-prefix-") as tmp:
        tmpdir = Path(tmp)
        request = policy_request(
            tmpdir,
            target_paths=["/tmp/proj/app2/file.txt"],
            allowed_paths=["/tmp/proj/app"],
            no_touch_paths=[],
        )
        payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
        assert payload["decision"] == "block"


def case_policy_enforcer_block_raw_evidence_to_context() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-raw-context-") as tmp:
        tmpdir = Path(tmp)
        request = policy_request(
            tmpdir,
            target_paths=[str(tmpdir / "context" / "evidence.md")],
            allowed_paths=[str(tmpdir / "context")],
            risk={"raw_evidence_risk": "present"},
        )
        payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
        assert payload["decision"] == "block"


def case_policy_enforcer_force_push_block() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-force-push-") as tmp:
        tmpdir = Path(tmp)
        request = policy_request(tmpdir, action="git", command="git push " + "--force", target_paths=[])
        payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
        assert payload["decision"] == "block"


def case_policy_enforcer_commit_needs_confirmation() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-commit-") as tmp:
        tmpdir = Path(tmp)
        request = policy_request(tmpdir, action="git", command="git commit -m test", target_paths=[])
        payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
        assert payload["decision"] == "needs_user_decision"


def case_policy_enforcer_readonly_allow() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-readonly-") as tmp:
        tmpdir = Path(tmp)
        request = policy_request(tmpdir, action="shell", command="rg pattern", target_paths=[])
        payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
        assert payload["decision"] == "allow"


def case_policy_enforcer_active_lease_needs_user_decision() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-lease-") as tmp:
        tmpdir = Path(tmp)
        request = policy_request(tmpdir, action="lease_takeover", target_paths=[], risk={"active_lease": "active"})
        payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
        assert payload["decision"] == "needs_user_decision"


def case_policy_enforcer_gui_input_needs_user_decision() -> None:
    with tempfile.TemporaryDirectory(prefix="policy-gui-input-") as tmp:
        tmpdir = Path(tmp)
        for name, update in {
            "right-click": {"action": "computer_use.click", "parameters": {"mouse_button": "right"}},
            "generic-browser-right-click": {"action": "browser", "parameters": {"button": "right"}},
            "generic-playwright-right-click": {"action": "playwright", "parameters": {"button": "right"}},
            "generic-gui-right-click": {"action": "gui", "parameters": {"button": "right"}},
            "nested-browser-right-click": {"action": "browser", "parameters": {"options": {"button": "right"}}},
            "tool-args-browser-right-click": {"action": "browser", "tool_args": {"button": "right"}},
            "secondary-action": {"action": "computer_use.perform_secondary_action"},
            "agent-browser-context-menu": {"action": "agent_browser.context_menu"},
            "browser-right-click-action": {"action": "browser.right_click"},
            "mcp-playwright-right-click": {"action": "mcp__playwright__browser_click", "parameters": {"button": "right"}},
            "browser-parameter-text-right-click": {"action": "browser", "parameters": {"action": "right click"}},
        }.items():
            request = policy_request(tmpdir, target_paths=[], **update)
            payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
            assert payload["decision"] == "needs_user_decision", name
            assert payload["required_user_confirmation"].startswith("desktop-input-authorized:"), name

        for name, update in {
            "generic-browser-transcript-hotkey-text": {"action": "browser", "command": "press Ctrl+T"},
            "generic-playwright-transcript-hotkey-text": {"action": "playwright", "command": "press Ctrl+T"},
            "generic-gui-transcript-hotkey": {"action": "gui", "parameters": {"key": "ctrl+t"}},
            "desktop-transcript-hotkey": {"action": "computer_use.press_key", "parameters": {"key": "ctrl+t"}},
            "browser-transcript-hotkey": {"action": "browser.press_key", "parameters": {"key": "ctrl+t"}},
            "browser-keyboard-transcript-hotkey": {"action": "browser.keyboard.press", "parameters": {"key": "ctrl+t"}},
            "playwright-keyboard-transcript-hotkey": {"action": "playwright.keyboard.press", "parameters": {"key": "ctrl+t"}},
            "browser-parameter-text-transcript-hotkey": {"action": "browser", "parameters": {"text": "press Ctrl+T"}},
            "browser-ctrl-c": {"action": "browser.press_key", "parameters": {"key": "ctrl+c"}},
            "browser-ctrl-c-text": {"action": "browser", "command": "press Ctrl+C"},
            "tmux-send-keys-c-c": {"action": "tmux", "command": "tmux send-keys -t pane C-c"},
            "shell-sigint": {"action": "shell", "command": "kill -SIGINT 1234"},
            "shell-kill-default": {"action": "shell", "command": "kill 1234"},
            "shell-taskkill": {"action": "shell", "command": "taskkill /PID 1234 /T"},
        }.items():
            request = policy_request(tmpdir, target_paths=[], **update)
            payload = run_json_tool(policy_tool(), "decide", "--request", str(request))
            assert payload["decision"] == "block", name

        exact_hotkey = policy_request(
            tmpdir,
            action="browser.press_key",
            parameters={"key": "ctrl+l"},
            target_paths=[],
            user_confirmation={"numbered_confirmation": True, "confirmation_text": "desktop-input-authorized:ctrl+l"},
        )
        payload = run_json_tool(policy_tool(), "decide", "--request", str(exact_hotkey))
        assert payload["decision"] == "allow", "exact-authorized desktop hotkey should be allowed"

        generic_hotkey_confirmation = policy_request(
            tmpdir,
            action="browser.press_key",
            parameters={"key": "ctrl+l"},
            target_paths=[],
            user_confirmation={"numbered_confirmation": True, "confirmation_text": "desktop-input-authorized"},
        )
        payload = run_json_tool(policy_tool(), "decide", "--request", str(generic_hotkey_confirmation))
        assert payload["decision"] == "needs_user_decision", "generic desktop-input-authorized must not be enough"

        readonly_kill_search = policy_request(tmpdir, action="shell", command="rg kill scripts", target_paths=[])
        payload = run_json_tool(policy_tool(), "decide", "--request", str(readonly_kill_search))
        assert payload["decision"] == "allow", "read-only search for kill text should remain allowed"

        left_click = policy_request(
            tmpdir,
            action="browser",
            command="click",
            parameters={"button": "left"},
            target_paths=[],
        )
        payload = run_json_tool(policy_tool(), "decide", "--request", str(left_click))
        assert payload["decision"] == "allow", "generic browser left click should remain allowed"


def context_budget_plan(tmpdir: Path, max_files: int = 12) -> Path:
    task_record = write_json(
        tmpdir / "task-record.json",
        {
            "global_task_no": "000123",
            "resume": {"latest_run_id": "run-1"},
            "resume_policy": {"max_bootstrap_files": max_files, "max_bootstrap_bytes": 30000},
            "roots": {"implementation_root": str(tmpdir / "impl")},
        },
    )
    links = write_json(tmpdir / "context-links.json", {"task_context_dir": str(tmpdir / "task")})
    payload = run_json_tool(budgeter_tool(), "plan", "--task-record", str(task_record), "--links", str(links))
    return write_json(tmpdir / "plan.json", payload)


def case_context_budgeter_minimal_plan() -> None:
    with tempfile.TemporaryDirectory(prefix="budget-plan-") as tmp:
        plan = read_json(context_budget_plan(Path(tmp)))["resume_load_plan"]
        assert plan["mode"] == "minimal"
        assert plan["loaded_files"] == list(MINIMAL_BOOTSTRAP_FILES)


def case_context_budgeter_template_schema_aligned() -> None:
    template = extract_json_document(control_plane_path("wuyong-context-budgeter", "templates", "resume-load-plan-template.json"))
    with tempfile.TemporaryDirectory(prefix="budget-schema-") as tmp:
        tmpdir = Path(tmp)
        payload_path = context_budget_plan(tmpdir)
        plan = read_json(payload_path)["resume_load_plan"]
        assert set(plan) == set(template), "context budgeter plan fields must match template fields"
        assert plan["global_task_no"] == "000123"
        assert plan["run_id"] == "run-1"
        assert run_json_tool(budgeter_tool(), "validate-plan", "--plan", str(payload_path))["status"] == "PASS"
        for missing in ("global_task_no", "run_id", "estimated_bootstrap_bytes", "next_on_demand_reads"):
            broken = dict(plan)
            broken.pop(missing)
            broken_path = write_json(tmpdir / f"missing-{missing}.json", {"resume_load_plan": broken})
            payload = run_json_tool(budgeter_tool(), "validate-plan", "--plan", str(broken_path), expect_pass=False)
            assert payload["status"] == "FAIL"
            assert any(missing in problem for problem in payload["problems"])


def case_context_budgeter_forbid_raw_evidence() -> None:
    with tempfile.TemporaryDirectory(prefix="budget-raw-") as tmp:
        payload = read_json(context_budget_plan(Path(tmp)))
        plan = payload["resume_load_plan"]
        assert plan["raw_evidence_loaded"] is False
        assert "raw logs" in plan["forbidden_loads"]


def case_context_budgeter_defer_large_task_kb() -> None:
    with tempfile.TemporaryDirectory(prefix="budget-kb-") as tmp:
        plan = read_json(context_budget_plan(Path(tmp)))["resume_load_plan"]
        assert "task-kb/facts.md" in plan["deferred_files"]


def case_context_budgeter_no_all_skill_docs() -> None:
    with tempfile.TemporaryDirectory(prefix="budget-docs-") as tmp:
        plan = read_json(context_budget_plan(Path(tmp)))["resume_load_plan"]
        assert plan["all_skill_docs_loaded"] is False


def case_context_budgeter_max_bootstrap_files() -> None:
    with tempfile.TemporaryDirectory(prefix="budget-max-") as tmp:
        plan = read_json(context_budget_plan(Path(tmp), max_files=3))["resume_load_plan"]
        assert len(plan["loaded_files"]) == 3
        assert "lease.json" in plan["deferred_files"]


def verification_matrix(tmpdir: Path, payload: dict[str, Any]) -> Path:
    return write_json(tmpdir / "matrix.json", payload)


def case_verification_no_matrix_not_completed() -> None:
    with tempfile.TemporaryDirectory(prefix="verify-no-matrix-") as tmp:
        matrix = verification_matrix(Path(tmp), {"completion_decision": "completed"})
        payload = run_json_tool(verification_tool(), "validate", "--matrix", str(matrix), expect_pass=False)
        assert payload["status"] == "FAIL"


def case_verification_unverified_not_completed() -> None:
    with tempfile.TemporaryDirectory(prefix="verify-unverified-") as tmp:
        matrix = verification_matrix(Path(tmp), {"acceptance_matrix": [{"id": "a", "result": "unverified"}], "completion_decision": "completed"})
        payload = run_json_tool(verification_tool(), "validate", "--matrix", str(matrix), expect_pass=False)
        assert payload["status"] == "FAIL"


def case_verification_smoke_only_partial() -> None:
    with tempfile.TemporaryDirectory(prefix="verify-smoke-") as tmp:
        matrix = verification_matrix(
            Path(tmp),
            {
                "acceptance_matrix": [{"id": "a", "result": "pass", "verification_method": "smoke", "evidence": ["smoke-output"]}],
                "runtime_trace": {"verification_evidence": ["smoke-output"]},
            },
        )
        payload = run_json_tool(verification_tool(), "decide", "--matrix", str(matrix))
        assert payload["completion_decision"] == "partial"


def case_verification_completed_needs_evidence() -> None:
    with tempfile.TemporaryDirectory(prefix="verify-evidence-") as tmp:
        matrix = verification_matrix(
            Path(tmp),
            {
                "acceptance_matrix": [{"id": "a", "result": "pass", "verification_method": "test", "evidence": []}],
                "completion_decision": "completed",
                "runtime_trace": {"verification_evidence": ["command"]},
            },
        )
        payload = run_json_tool(verification_tool(), "validate", "--matrix", str(matrix), expect_pass=False)
        assert payload["status"] == "FAIL"


def case_verification_diff_needs_impact_review() -> None:
    with tempfile.TemporaryDirectory(prefix="verify-diff-") as tmp:
        matrix = verification_matrix(
            Path(tmp),
            {
                "acceptance_matrix": [{"id": "a", "result": "pass", "verification_method": "test", "evidence": ["command"]}],
                "completion_decision": "completed",
                "changed_files": ["src/file.py"],
                "runtime_trace": {"verification_evidence": ["command"]},
            },
        )
        payload = run_json_tool(verification_tool(), "validate", "--matrix", str(matrix), expect_pass=False)
        assert payload["status"] == "FAIL"


CASE_FUNCS = {
    "control-plane-skill-registry": case_control_plane_skill_registry,
    "no-extra-public-menu": case_no_extra_public_menu,
    "lazy-load-route-contract": case_lazy_load_route_contract,
    "policy-before-write": case_policy_before_write,
    "verification-before-completed": case_verification_before_completed,
    "runtime-trace-claim-map": case_runtime_trace_claim_map,
    "minimal-resume-budget": case_minimal_resume_budget,
    "resume-before-action-gate": case_resume_before_action_gate,
    "correction-improvement-proposal": case_correction_improvement_proposal,
    "no-legacy-classification": case_no_legacy_classification,
    "runtime-trace-claim-without-evidence-fails": case_runtime_trace_claim_without_evidence_fails,
    "runtime-trace-template-schema-aligned": case_runtime_trace_template_schema_aligned,
    "runtime-trace-no-raw-payload": case_runtime_trace_no_raw_payload,
    "runtime-trace-agent-evidence-required": case_runtime_trace_agent_evidence_required,
    "runtime-trace-route-skill-used-needs-evidence": case_runtime_trace_route_skill_used_needs_evidence,
    "policy-enforcer-block-no-touch-write": case_policy_enforcer_block_no_touch_write,
    "policy-enforcer-windows-no-touch-path": case_policy_enforcer_windows_no_touch_path,
    "policy-enforcer-posix-prefix-not-confused": case_policy_enforcer_posix_prefix_not_confused,
    "policy-enforcer-block-raw-evidence-to-context": case_policy_enforcer_block_raw_evidence_to_context,
    "policy-enforcer-force-push-block": case_policy_enforcer_force_push_block,
    "policy-enforcer-commit-needs-confirmation": case_policy_enforcer_commit_needs_confirmation,
    "policy-enforcer-readonly-allow": case_policy_enforcer_readonly_allow,
    "policy-enforcer-active-lease-needs-user-decision": case_policy_enforcer_active_lease_needs_user_decision,
    "policy-enforcer-gui-input-needs-user-decision": case_policy_enforcer_gui_input_needs_user_decision,
    "context-budgeter-minimal-plan": case_context_budgeter_minimal_plan,
    "context-budgeter-template-schema-aligned": case_context_budgeter_template_schema_aligned,
    "context-budgeter-forbid-raw-evidence": case_context_budgeter_forbid_raw_evidence,
    "context-budgeter-defer-large-task-kb": case_context_budgeter_defer_large_task_kb,
    "context-budgeter-no-all-skill-docs": case_context_budgeter_no_all_skill_docs,
    "context-budgeter-max-bootstrap-files": case_context_budgeter_max_bootstrap_files,
    "verification-no-matrix-not-completed": case_verification_no_matrix_not_completed,
    "verification-unverified-not-completed": case_verification_unverified_not_completed,
    "verification-smoke-only-partial": case_verification_smoke_only_partial,
    "verification-completed-needs-evidence": case_verification_completed_needs_evidence,
    "verification-diff-needs-impact-review": case_verification_diff_needs_impact_review,
}


def run_selftest() -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    checked = 0
    for case in CASES:
        checked += 1
        try:
            CASE_FUNCS[case]()
        except Exception as exc:  # noqa: BLE001 - deterministic selftest boundary.
            problems.append(f"{case}: {type(exc).__name__}: {exc}")
    return {
        "status": "FAIL" if problems else "PASS",
        "checked_cases": checked,
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    print(f"checked_cases: {result['checked_cases']}")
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
    parser = argparse.ArgumentParser(description="Run Wuyong control plane selftests")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run_selftest()
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
