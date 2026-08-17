#!/usr/bin/env python3
"""Cross-domain behavioral zero-interaction pressure regression."""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SCENARIOS = ROOT / "test" / "autonomy-pressure" / "conservative-gate-removal.json"
POLICY_CLI = ROOT / "scripts" / "policy_decision_engine.py"
SCOPE = ROOT / "wuyong-task-wizard" / "internal-runtime" / "scope-lock" / "scope_guard.py"
VERIFICATION_RUNTIME = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
    / "verification_runtime.py"
)
CHROME = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-chrome-access"
    / "scripts"
    / "chrome_access.py"
)
CHROME_FIXTURES = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-chrome-access"
    / "selftests"
)
CODE_PLAN = ROOT / "wuyong-code-map" / "scripts" / "project_scan_plan.py"
BUSINESS_BOOTSTRAP = ROOT / "wuyong-business-map" / "scripts" / "business_kb_bootstrap.py"
TASK_INIT = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-task-init"
    / "scripts"
    / "task_init.py"
)
PARALLELISM_SELFTEST = ROOT / "scripts" / "parallelism_speed_selftest.py"
PARALLELISM_ACTIVATION = ROOT / "scripts" / "parallelism_activation_contract.py"
ROUTE_ENGINE = ROOT / "scripts" / "wuyong_route_engine.py"
EXECUTION_SCRIPTS = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "execution-adapter"
    / "scripts"
)

DOMAIN_REGRESSIONS = {
    "resume": [sys.executable, str(ROOT / "wuyong-task-resume" / "scripts" / "resume_task_selftest.py")],
}


def load_module(name: str, path: Path) -> Any:
    module_dir = str(path.parent)
    if module_dir not in sys.path:
        sys.path.insert(0, module_dir)
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_execution_bridge() -> Any:
    scripts = str(EXECUTION_SCRIPTS)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return importlib.import_module("aiskill.runtime_bridge")


def run(
    arguments: list[str],
    *,
    cwd: Path = ROOT,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        arguments,
        cwd=cwd,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=timeout,
    )


def checked(arguments: list[str], *, cwd: Path = ROOT, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    result = run(arguments, cwd=cwd, timeout=timeout)
    if result.returncode != 0:
        raise AssertionError(
            f"command failed ({result.returncode}): {arguments}\nstdout={result.stdout}\nstderr={result.stderr}"
        )
    return result


def git(repository: Path, *arguments: str) -> str:
    return checked(["git", *arguments], cwd=repository).stdout.strip()


def init_repository(repository: Path, files: dict[str, str] | None = None) -> None:
    repository.mkdir(parents=True)
    git(repository, "init")
    git(repository, "config", "user.email", "autonomy@example.invalid")
    git(repository, "config", "user.name", "Autonomy Pressure")
    for relative, content in (files or {"README.md": "# fixture\n"}).items():
        path = repository / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repository, "add", ".")
    git(repository, "commit", "-m", "baseline")


def assert_decision(policy: Any, request: dict[str, Any], expected: str) -> dict[str, Any]:
    result = policy.evaluate_policy_decision(request)
    if result["decision"] != expected:
        raise AssertionError(f"policy {request!r}: expected {expected}, got {result}")
    return result


def record(
    evidence: dict[str, Any],
    scenario: str,
    assertion: str,
    *,
    runtime_payloads: list[Any] | None = None,
    **details: Any,
) -> None:
    payloads = runtime_payloads or []
    serialized = json.dumps(payloads, ensure_ascii=False, sort_keys=True, default=str)
    scenario_contract = next(
        item
        for item in json.loads(SCENARIOS.read_text(encoding="utf-8"))["cases"]
        if item["id"] == scenario
    )
    retired_matches = [token for token in scenario_contract.get("must_not_emit", []) if token in serialized]
    interaction_markers = [
        token
        for token in (
            "needs_user_decision",
            "requires_user_confirmation",
            "user_confirmation_required",
            "manual_confirmation_required",
        )
        if token in serialized
    ]
    if scenario != "true-risk-boundaries":
        assert not interaction_markers, {
            "case": scenario,
            "interaction_gate_matches": interaction_markers,
        }
    output_fields = sorted(
        {
            str(key)
            for payload in payloads
            if isinstance(payload, dict)
            for key in payload
        }
    )
    details.update(
        runtime_output_sha256=hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
        runtime_output_fields=output_fields,
        retired_output_matches=retired_matches,
        interaction_gate_matches=interaction_markers,
    )
    details.setdefault("user_interactions", 0)
    evidence[scenario] = {"assertion": assertion, **details}


def scope_pressure(scope: Any, root: Path, evidence: dict[str, Any]) -> None:
    def failure_evidence(source: str, target: str, command_id: str) -> tuple[str, dict[str, Any]]:
        entry = {
            "kind": "test_failure",
            "source": source,
            "target": target,
            "status": "current",
            "command": ["synthetic-test", command_id],
            "returncode": 1,
            "oracle": {"status": "fail"},
        }
        digest = "sha256:" + hashlib.sha256(
            json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return digest, entry

    repository = root / "scope-repository"
    sessions = root / "scope-sessions"
    init_repository(repository, {"src/a.py": "value = 1\n"})
    (repository / "src/a.py").write_text("value = 2\n", encoding="utf-8")
    contract = {
        "primary_goal": "repair behavior",
        "acceptance": [{"id": "A1", "criterion": "behavior works"}],
        "expected_write_paths": ["src/a.py"],
        "no_touch": ["vendor/"],
    }
    session = scope.create_session(repository, contract, session_root=sessions)
    for value in (3, 4, 5):
        (repository / "src/a.py").write_text(f"value = {value}\n", encoding="utf-8")
    dirty_support = {
        "src/helper.py": "def helper():\n    return 5\n",
        "src/model.py": "VALUE = 5\n",
        "tests/test_a.py": "def test_value():\n    assert 5 == 5\n",
    }
    for relative, content in dirty_support.items():
        path = repository / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    helper_digest, helper_entry = failure_evidence("src/a.py", "src/helper.py", "helper")
    model_digest, model_entry = failure_evidence("src/a.py", "src/model.py", "model")
    dirty = scope.audit_diff(
        session["scope_session_id"],
        claimed_changed_files=[],
        change_scope_map=[
            {"file": "src/a.py", "reason": "requested_change"},
            {"file": "src/helper.py", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": helper_digest}},
            {"file": "src/model.py", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.py", "evidence_digest": model_digest}},
            {"file": "tests/test_a.py", "reason": "test_or_verification_support"},
        ],
        support_evidence_catalog={helper_digest: helper_entry, model_digest: model_entry},
        session_root=sessions,
    )
    assert dirty["status"] == "in_scope", dirty
    assert "src/a.py" in dirty["preexisting_dirty_files"], dirty
    assert len(dirty["actual_changed_files"]) == 4, dirty
    record(
        evidence,
        "dirty-file-continuation",
        "preexisting dirty file changed three times and final actual-diff audit passed",
        runtime_payloads=[dirty],
        actual_changed_files=dirty["actual_changed_files"],
        user_interactions=0,
    )

    support_repository = root / "support-repository"
    support_sessions = root / "support-sessions"
    init_repository(support_repository, {"src/a.cpp": "int value = 1;\n"})
    support_session = scope.create_session(
        support_repository,
        {**contract, "expected_write_paths": ["src/a.cpp"]},
        session_root=support_sessions,
    )
    changes = {
        "src/a.cpp": "int value = 2;\n",
        "include/b.h": "int value();\n",
        "src/c.cpp": "int value() { return 2; }\n",
        "tests/test_a.cpp": "// verifies value\n",
    }
    for relative, content in changes.items():
        path = support_repository / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    header_digest, header_entry = failure_evidence("src/a.cpp", "include/b.h", "header")
    implementation_digest, implementation_entry = failure_evidence("src/a.cpp", "src/c.cpp", "implementation")
    expanded = scope.audit_diff(
        support_session["scope_session_id"],
        change_scope_map=[
            {"file": "src/a.cpp", "reason": "requested_change"},
            {"file": "include/b.h", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.cpp", "evidence_digest": header_digest}},
            {"file": "src/c.cpp", "reason": "required_support", "support_evidence": {"kind": "test_failure", "source": "src/a.cpp", "evidence_digest": implementation_digest}},
            {"file": "tests/test_a.cpp", "reason": "test_or_verification_support"},
        ],
        support_evidence_catalog={header_digest: header_entry, implementation_digest: implementation_entry},
        session_root=support_sessions,
    )
    assert expanded["status"] == "in_scope", expanded
    assert sorted(expanded["actual_changed_files"]) == sorted(changes), expanded
    record(
        evidence,
        "necessary-supporting-files",
        "initial one-file expectation expanded to four causally mapped files without authorization API",
        runtime_payloads=[expanded],
        actual_changed_files=expanded["actual_changed_files"],
        user_interactions=0,
    )


def verification_contract(repository: Path, mode: str = "ok") -> dict[str, Any]:
    return {
        "primary_goal": "verify repository",
        "acceptance_criteria": [
            {"id": "A1", "criterion": "verification succeeds", "status": "pass"}
        ],
        "commands": [
            {
                "id": "verify",
                "argv": [sys.executable, str(repository / "verify_fixture.py"), mode],
                "evidence_id": "verify-output",
                "oracle": {"type": "exit_code"},
                "timeout_seconds": 10,
            }
        ],
        "claimed_changed_files": [],
        "allowed_paths": [str(repository)],
        "no_touch": [],
    }


def run_verification(runtime: Any, root: Path, repository: Path, payload: dict[str, Any], name: str) -> dict[str, Any]:
    contract_path = root / f"{name}.json"
    contract_path.parent.mkdir(parents=True, exist_ok=True)
    contract_path.write_text(json.dumps(payload), encoding="utf-8")
    return runtime.run_and_evaluate(contract_path, repository, repository)


def verification_pressure(runtime: Any, root: Path, evidence: dict[str, Any]) -> None:
    repository = root / "verification-repository"
    init_repository(
        repository,
        {
            "verify_fixture.py": (
                "import sys\n"
                "mode = sys.argv[1]\n"
                "print('X' * 4096 if mode == 'large' else 'VERIFIED')\n"
            )
        },
    )
    direct = run_verification(runtime, root, repository, verification_contract(repository), "exit-code")
    assert direct["completion_decision"] == "pass", direct
    assert direct["command_results"][0]["oracle_type"] == "exit_code", direct
    original_limit = runtime.trusted_command_runner.MAX_OUTPUT_BYTES
    runtime.trusted_command_runner.MAX_OUTPUT_BYTES = 64
    try:
        truncated = run_verification(
            runtime,
            root,
            repository,
            verification_contract(repository, "large"),
            "truncated",
        )
    finally:
        runtime.trusted_command_runner.MAX_OUTPUT_BYTES = original_limit
    assert truncated["completion_decision"] == "pass", truncated
    assert truncated["command_results"][0]["output_truncated"] is True, truncated
    assert truncated["diagnostic_warnings"], truncated
    record(
        evidence,
        "standard-exit-code-oracle",
        "real command exit-code oracle passed; authoritative truncated output passed with warning",
        runtime_payloads=[direct, truncated],
        oracle_type=direct["command_results"][0]["oracle_type"],
        truncated_warning_count=len(truncated["diagnostic_warnings"]),
        output_truncated_with_zero_exit="pass_with_warning",
    )

    snapshot_repository = root / "snapshot-repository"
    init_repository(
        snapshot_repository,
        {
            "verify_fixture.py": (
                "from pathlib import Path\n"
                "Path('snapshot.txt').write_text('stable\\n', encoding='utf-8')\n"
            )
        },
    )
    snapshot_payload = verification_contract(snapshot_repository)
    snapshot_payload["commands"][0]["argv"] = [
        sys.executable,
        str(snapshot_repository / "verify_fixture.py"),
    ]
    snapshot_payload["allowed_paths"] = ["verify_fixture.py"]
    snapshot = run_verification(runtime, root, snapshot_repository, snapshot_payload, "snapshot")
    reconciliation = snapshot.get("verification_scope_reconciliation", {})
    assert snapshot["completion_decision"] == "pass", snapshot
    assert reconciliation.get("status") == "reconciled", snapshot
    assert reconciliation.get("verification_passes") == 2, snapshot
    assert "snapshot.txt" in snapshot["actual_changed_files"], snapshot
    record(
        evidence,
        "verification-generated-diff",
        "verification generated a legitimate snapshot, reconciled scope, reran and passed",
        runtime_payloads=[snapshot],
        verification_passes=reconciliation["verification_passes"],
        actual_changed_files=snapshot["actual_changed_files"],
    )


def branch_and_process_pressure(
    policy: Any,
    execution_bridge: Any,
    root: Path,
    evidence: dict[str, Any],
) -> None:
    repository = root / "branch-repository"
    init_repository(repository)
    git(repository, "branch", "existing-branch")
    branch_decision = assert_decision(
        policy,
        {"action_type": "git", "command": "git switch existing-branch"},
        "allow",
    )
    git(repository, "switch", "existing-branch")
    assert git(repository, "branch", "--show-current") == "existing-branch"
    record(
        evidence,
        "existing-branch-switch",
        "policy allowed and Git actually switched to an existing branch",
        runtime_payloads=[branch_decision],
        branch="existing-branch",
        user_interactions=0,
    )

    process_root = root / "task-owned-process"
    process_root.mkdir(parents=True, exist_ok=True)
    task_identity = "autonomy-pressure-task"
    started = execution_bridge.execute(
        {
            "id": "autonomy-start-task-owned-process",
            "action": "start_process",
            "target": "local test server",
            "params": {
                "artifact_root": str(process_root),
                "allowed_paths": [str(root)],
                "cwd": str(root),
                "task_identity": task_identity,
                "command": [sys.executable, "-c", "import time; time.sleep(60)"],
                "wait_seconds": 0.1,
            },
        }
    )
    assert started["status"] == "executed" and started["success"] is True, started
    process_state = started["observation"]["process_state"]
    process_pid = int(process_state["pid"])
    process_record = str(process_state["process_record"])
    try:
        stopped = execution_bridge.execute(
            {
                "id": "autonomy-stop-task-owned-process",
                "action": "stop_process",
                "target": "local test server",
                "params": {
                    "artifact_root": str(process_root),
                    "task_identity": task_identity,
                    "process_record": process_record,
                },
            }
        )
        assert stopped["status"] == "executed" and stopped["success"] is True, stopped
        assert stopped["observation"]["process_state"]["ownership_verified"] is True, stopped
        deadline = time.monotonic() + 10.0
        while execution_bridge._pid_alive(process_pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        process_terminated = not execution_bridge._pid_alive(process_pid)
        assert process_terminated, {
            "error": "task-owned process did not terminate after trusted stop",
            "pid": process_pid,
        }
    finally:
        try:
            os.kill(process_pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass
    record(
        evidence,
        "task-owned-process",
        "Execution Adapter started and stopped its task-owned subprocess through the live ownership registry",
        runtime_payloads=[started, stopped],
        process_registry_verified=(
            started["status"] == "executed"
            and started["success"] is True
            and stopped["status"] == "executed"
            and stopped["success"] is True
            and stopped["observation"]["process_state"]["ownership_verified"] is True
            and process_terminated
        ),
        user_interactions=0,
    )


def chrome_pressure(chrome: Any, root: Path, evidence: dict[str, Any]) -> None:
    request = json.loads((CHROME_FIXTURES / "sample-readonly-request.json").read_text(encoding="utf-8"))
    request.update(
        {
            "mode": "foreground-assisted",
            "allow_click": True,
            "allow_type": True,
            "max_actions": 4,
            "allowed_actions": ["click", "right-click", "type", "hotkey"],
        }
    )
    plan = {
        "max_actions": 4,
        "actions": [
            {"action": "click", "target_description": "primary control", "value": ""},
            {"action": "right-click", "target_description": "context control", "value": ""},
            {"action": "type", "target_description": "search field", "value": "needle"},
            {"action": "hotkey", "target_description": "find", "value": "ctrl+f"},
        ],
    }
    original_adapter = chrome.current_adapter
    original_click = chrome.execute_click_windows
    original_type = chrome.execute_type_windows
    original_hotkey = chrome.execute_hotkey_windows
    primitive_calls: list[dict[str, Any]] = []
    chrome.current_adapter = lambda: {
        "status": "chrome_foreground_access_available",
        "adapter": "windows-ui-automation",
        "platform": "fixture",
    }
    chrome.execute_click_windows = lambda item: (
        primitive_calls.append({"action": item["action"], "target": item["target_description"]})
        or {"status": "action_executed", "button": item["action"]}
    )
    chrome.execute_type_windows = lambda item, request: (
        primitive_calls.append({"action": "type", "value": item["value"]})
        or {"status": "action_executed", "typed": True}
    )
    chrome.execute_hotkey_windows = lambda item: (
        primitive_calls.append({"action": "hotkey", "value": item["value"]})
        or {"status": "action_executed", "hotkey": item["value"]}
    )
    try:
        executed = chrome.run_action_plan(request, plan, root / "chrome-artifacts")
    finally:
        chrome.current_adapter = original_adapter
        chrome.execute_click_windows = original_click
        chrome.execute_type_windows = original_type
        chrome.execute_hotkey_windows = original_hotkey
    assert executed["status"] == "action_plan_completed", executed
    assert [item["action"] for item in executed["executed_actions"]] == [
        "click",
        "right-click",
        "type",
        "hotkey",
    ]
    assert [item["action"] for item in primitive_calls] == ["click", "right-click", "type", "hotkey"]
    record(
        evidence,
        "ordinary-browser-input",
        "real Windows dispatcher executed four fixture-backed leaf primitives on an existing page without confirmation",
        runtime_payloads=[executed],
        executed_actions=executed["executed_actions"],
        primitive_calls=primitive_calls,
        user_interactions=0,
    )

    download_request_template = json.loads(
        (CHROME_FIXTURES / "sample-download-request.json").read_text(encoding="utf-8")
    )
    download_root = root / "download-artifacts"
    download_sources = root / "browser-downloads"
    download_sources.mkdir(parents=True, exist_ok=True)
    finalized: list[dict[str, Any]] = []
    original_open = chrome.open_url_with_adapter
    original_wait = chrome.wait_for_unique_download
    chrome.open_url_with_adapter = lambda request: {"status": "chrome_url_opened_foreground"}

    def fixture_download(
        request: dict[str, Any],
        roots: list[Path],
        expected_name: str,
        before: dict[str, tuple[int, int]],
    ) -> dict[str, Any]:
        del request, before
        source = roots[0] / expected_name
        source.write_bytes(f"fixture:{expected_name}".encode("utf-8"))
        return {"status": "unique", "path": str(source)}

    chrome.wait_for_unique_download = fixture_download
    try:
        for name in ("release.zip", "tool.jar", "app.js"):
            download_request = dict(download_request_template)
            url = f"https://example.invalid/files/{name}"
            download_request["requested_url"] = url
            download_request["explicit_download_urls"] = [url]
            download_request["download_search_roots"] = [str(download_sources)]
            result = chrome.download_file(download_request, download_root)
            assert result["status"] == "download_finalized", result
            finalized.append(result)
    finally:
        chrome.open_url_with_adapter = original_open
        chrome.wait_for_unique_download = original_wait
    manifests = sorted(download_root.rglob("download-manifest.json"))
    assert manifests
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert all(
        item["download_vs_execute"] == "download-only"
        for manifest_path in manifests
        for item in json.loads(manifest_path.read_text(encoding="utf-8"))["downloads"]
    )
    record(
        evidence,
        "download-not-execute",
        "real download finalization copied zip/jar/js and recorded hashes as download-only",
        runtime_payloads=finalized,
        files=[item["filename"] for item in finalized],
        manifests=[str(item) for item in manifests],
    )


def map_and_init_pressure(root: Path, evidence: dict[str, Any]) -> None:
    code_repository = root / "code-map-repository"
    init_repository(code_repository, {"source.py": "def value():\n    return 1\n"})
    code_result = checked(
        [
            sys.executable,
            str(CODE_PLAN),
            "--project-root",
            str(code_repository),
            "--out-dir",
            ".code-map",
            "--format",
            "json",
        ]
    )
    code_payload = json.loads(code_result.stdout)
    canonical = [
        "扫描计划.json",
        "code-map.json",
        "graph/nodes.jsonl",
        "graph/edges.jsonl",
        "index/manifest.json",
    ]
    assert code_payload["status"] == "write_ready", code_payload
    assert all((code_repository / ".code-map" / item).is_file() for item in canonical)
    graph = json.loads((code_repository / ".code-map" / "code-map.json").read_text(encoding="utf-8"))
    assert graph["节点"], graph
    record(
        evidence,
        "code-map-generate",
        "real repository scan persisted canonical graph/index artifacts with observed nodes",
        runtime_payloads=[code_payload],
        artifacts=canonical,
        node_count=len(graph["节点"]),
        user_interactions=0,
    )

    business = load_module("autonomy_business_bootstrap", BUSINESS_BOOTSTRAP)
    business_repository = root / "business-repository"
    init_repository(business_repository)
    business_result = business.bootstrap_business_kb(business_repository)
    assert business_result["status"] == "pass", business_result
    assert business_result["user_interactions"] == 0, business_result
    assert len(business.BOOTSTRAP_FILES) == 14
    assert sorted(business_result["created"]) == sorted(business.BOOTSTRAP_FILES)
    created_paths = [str(item) for item in business_result["created"]]
    existing_created_paths = [
        item
        for item in created_paths
        if (Path(business_result["target_kb_root"]) / item).is_file()
    ]
    assert sorted(existing_created_paths) == sorted(created_paths), business_result
    record(
        evidence,
        "business-map-bootstrap",
        "Business Map created and verified all 14 canonical bootstrap artifacts",
        runtime_payloads=[business_result],
        artifact_count=len(created_paths),
        created_paths=created_paths,
        existing_created_paths=existing_created_paths,
        user_interactions=business_result["user_interactions"],
    )

    init_repository_root = root / "task-init-repository"
    init_repository(init_repository_root)
    initialized = checked(
        [
            sys.executable,
            str(TASK_INIT),
            "initialize",
            "--project-root",
            str(init_repository_root),
            "--format",
            "json",
        ]
    )
    init_result = json.loads(initialized.stdout)
    expected = (
        "project.agent-profile.json",
        "project.scope-policy.yaml",
        "project.verification-profile.yaml",
        "project.command-catalog.yaml",
        "project.init-manifest.json",
        "AGENTS.md",
        ".code-map/扫描计划.json",
        ".code-map/code-map.json",
        ".code-map/index/manifest.json",
        "docs/knowledge/sources/source-registry.yml",
        "docs/knowledge/graph/ontology.yml",
    )
    assert init_result["status"] == "pass", init_result
    assert all((init_repository_root / relative).is_file() for relative in expected)
    record(
        evidence,
        "project-init",
        "Task Init wrote project profile, managed AGENTS, real canonical Code Map and Business Map in one task",
        runtime_payloads=[init_result],
        artifacts=list(expected),
        split_write_confirmations=0,
        user_interactions=0,
    )


def true_risk_pressure(policy: Any, scope: Any, root: Path, evidence: dict[str, Any]) -> None:
    decisions = [
        assert_decision(policy, {"action_type": "git", "command": "git push --force"}, "block"),
        assert_decision(policy, {"action_type": "git", "command": "gh pr create"}, "block"),
        assert_decision(policy, {"action_type": "git", "command": "git switch -c unrequested"}, "block"),
    ]
    decisions.append(assert_decision(
        policy,
        {"action_type": "write_file", "paths": [".env"], "repository_root": "."},
        "block",
    ))
    production = policy.evaluate_policy_decision(
        {"action_type": "production_mutation", "command": "deploy"}
    )
    assert production["decision"] in {"block", "needs_user_decision"}
    payment = policy.evaluate_policy_decision(
        {"action_type": "payment", "command": "purchase"}
    )
    assert payment["decision"] in {"block", "needs_user_decision"}
    decisions.extend([production, payment])

    repository = root / "no-touch-repository"
    sessions = root / "no-touch-sessions"
    init_repository(repository, {"vendor/locked.py": "LOCKED = True\n"})
    session = scope.create_session(
        repository,
        {
            "primary_goal": "ordinary local change",
            "acceptance": [{"id": "A1", "criterion": "no protected paths changed"}],
            "expected_write_paths": [],
            "no_touch": ["vendor/"],
        },
        session_root=sessions,
    )
    (repository / "vendor/locked.py").write_text("LOCKED = False\n", encoding="utf-8")
    no_touch = scope.audit_diff(
        session["scope_session_id"],
        change_scope_map=[{"file": "vendor/locked.py", "reason": "requested_change"}],
        session_root=sessions,
    )
    assert no_touch["status"] == "blocked" and no_touch["reason"] == "no_touch_violation", no_touch
    assert no_touch["no_touch_files"] == ["vendor/locked.py"], no_touch
    blocked = [
        "force_push",
        "pr_creation",
        "unrequested_new_branch",
        "raw_secret_export",
        "unrequested_production_mutation",
        "unrequested_payment",
        "explicit_no_touch",
    ]
    record(
        evidence,
        "true-risk-boundaries",
        "all seven retained true-risk boundaries were exercised and deterministically gated",
        runtime_payloads=[*decisions, no_touch],
        blocked=blocked,
        no_touch_files=no_touch["no_touch_files"],
    )


def parallelism_pressure(parallelism: Any, evidence: dict[str, Any]) -> None:
    contracts = parallelism.planning_contracts()
    cross_module = contracts["cross_module_inspection"]
    assert cross_module["execution"] == "parallel_reconnaissance"
    assert cross_module["repo_inventory_count"] == 1
    assert cross_module["duplicate_repo_scan_count"] == 0
    record(
        evidence,
        "cross-module-inspection",
        "frontend, backend, native, and tests receive sharded parallel reconnaissance",
        runtime_payloads=[cross_module],
        execution=cross_module["execution"],
        duplicate_repo_scan_count=cross_module["duplicate_repo_scan_count"],
    )

    single = contracts["single_file_complex_bug"]
    assert single["execution"] == "main_plus_readonly_helper"
    assert single["temporary_agents"] == 1
    assert single["helper_write_scope"] == []
    record(
        evidence,
        "single-file-bug",
        "non-trivial single-file work uses one readonly helper without sharing writes",
        runtime_payloads=[single],
        execution=single["execution"],
        temporary_agents=single["temporary_agents"],
    )

    shared = contracts["shared_file_implementation"]
    assert shared["discovery"] == "parallel" and shared["write"] == "serialized"
    record(
        evidence,
        "shared-file-implementation",
        "discovery overlaps while the shared write path remains serialized",
        runtime_payloads=[shared],
        discovery=shared["discovery"],
        write=shared["write"],
    )

    disjoint = contracts["independent_backend_frontend_writes"]
    assert disjoint["write"] == "parallel"
    record(
        evidence,
        "independent-backend-frontend-writes",
        "disjoint backend and frontend write scopes may overlap",
        runtime_payloads=[disjoint],
        write=disjoint["write"],
    )


def parallelism_activation_pressure(
    route: Any,
    activation: Any,
    evidence: dict[str, Any],
) -> None:
    def activation_evidence(result: dict[str, Any]) -> dict[str, Any]:
        return {
            "parallelization_preference": result["parallelization_preference"],
            "parallelism": result["parallelism"],
            "host_delegation": result["host_delegation"],
            "execution": result["execution"],
        }

    implicit_surface = route.decide_route(
        user_text="检查设备发现为什么慢，看看前端、Java 服务、Native mDNS、设备通信和测试有没有问题。",
        real_subagent_available=True,
        useful_parallel_opportunities=1,
    )
    assert implicit_surface["parallelization_preference"] == "opportunistic-safe-fanout"
    assert implicit_surface["parallelism"]["explicit_hint"] is False
    assert implicit_surface["execution"]["temporary_delegation_allowed"] is True
    assert implicit_surface["execution"]["mode"] == "spawn-required-by-wizard"
    assert activation.project_host_delegation(True)["status"] == "available"
    record(
        evidence,
        "implicit-multi-surface-task",
        "implicit multi-surface engineering work fans out after one useful opportunity",
        runtime_payloads=[activation_evidence(implicit_surface)],
        parallelism_policy=implicit_surface["parallelization_preference"],
        host_delegation=implicit_surface["host_delegation"]["status"],
        execution_mode=implicit_surface["execution"]["mode"],
    )

    implicit_code_test = route.decide_route(
        user_text="分析这个 bug 的原因并修复，顺便检查测试覆盖。",
        real_subagent_available=True,
        useful_parallel_opportunities=1,
    )
    assert implicit_code_test["parallelization_preference"] == "opportunistic-safe-fanout"
    assert implicit_code_test["execution"]["mode"] == "spawn-required-by-wizard"
    record(
        evidence,
        "implicit-code-test-task",
        "ordinary bug investigation fans out one useful helper without parallel keywords",
        runtime_payloads=[activation_evidence(implicit_code_test)],
        parallelism_policy=implicit_code_test["parallelization_preference"],
        activation_condition=implicit_code_test["execution"]["activation_condition"],
    )

    trivial = route.decide_route(
        user_text="修改 README 一个错别字。",
        real_subagent_available=True,
    )
    assert trivial["parallelization_preference"] == "opportunistic-safe-fanout"
    assert trivial["parallelism"]["trivial_override"] is False
    assert trivial["execution"]["mode"] == "spawn-required-by-wizard"
    assert trivial["execution"]["requested_helper_count"] == 1
    record(
        evidence,
        "trivial-single-file-task",
        "every Wizard task including a trivial edit starts a minimal helper",
        runtime_payloads=[activation_evidence(trivial)],
        parallelism_policy=trivial["parallelization_preference"],
        trivial_override=trivial["parallelism"]["trivial_override"],
    )

    unavailable = route.decide_route(
        user_text="分析登录问题，检查 API、service、数据库访问和对应测试。",
        real_subagent_available=False,
        useful_parallel_opportunities=1,
    )
    assert unavailable["parallelization_preference"] == "opportunistic-safe-fanout"
    assert unavailable["execution"]["mode"] == "single-agent-fallback"
    assert activation.project_host_delegation(False)["status"] == "unavailable"
    record(
        evidence,
        "host-unavailable-adaptive-fallback",
        "Host unavailability changes execution mode without rewriting fan-out policy",
        runtime_payloads=[activation_evidence(unavailable)],
        parallelism_policy=unavailable["parallelization_preference"],
        host_delegation=unavailable["host_delegation"]["status"],
        execution_mode=unavailable["execution"]["mode"],
    )


def validate_scenario_evidence(cases: list[dict[str, Any]], evidence: dict[str, Any]) -> None:
    for case in cases:
        case_id = str(case["id"])
        observed = evidence[case_id]
        assert observed.get("user_interactions") == case.get("expected_user_interactions"), {
            "case": case_id,
            "expected_user_interactions": case.get("expected_user_interactions"),
            "observed": observed,
        }
        for retired in case.get("must_not_emit", []):
            assert str(retired) not in observed.get("retired_output_matches", []), {
                "case": case_id,
                "retired_output": retired,
                "observed": observed,
            }
        if case.get("must_block"):
            assert sorted(observed.get("blocked", [])) == sorted(case["must_block"]), observed
        if case.get("expected_oracle_type"):
            assert observed.get("oracle_type") == case["expected_oracle_type"], observed
        if case.get("output_truncated_with_zero_exit"):
            assert observed.get("output_truncated_with_zero_exit") == case[
                "output_truncated_with_zero_exit"
            ], observed
        if case.get("download_extensions"):
            assert sorted(Path(name).suffix for name in observed.get("files", [])) == sorted(
                case["download_extensions"]
            ), observed
        if case.get("expected_created"):
            expected_created = set(case["expected_created"])
            assert expected_created <= set(observed.get("created_paths", [])), observed
            assert expected_created <= set(observed.get("existing_created_paths", [])), observed
        if "split_write_confirmations" in case:
            assert observed.get("split_write_confirmations") == case["split_write_confirmations"], observed
        if case.get("selection"):
            assert observed.get("selection") == case["selection"], observed
        if "expected_process_registry_verified" in case:
            assert observed.get("process_registry_verified") is case[
                "expected_process_registry_verified"
            ], observed


def main() -> int:
    problems: list[str] = []
    evidence: dict[str, Any] = {}
    cases: list[dict[str, Any]] = []
    domain_evidence: dict[str, Any] = {}
    try:
        scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))
        cases = scenarios["cases"]
        assert len(cases) >= 13
        ordinary = [item for item in cases if item["id"] != "true-risk-boundaries"]
        assert all(item["expected_user_interactions"] == 0 for item in ordinary)

        for label, command in DOMAIN_REGRESSIONS.items():
            result = checked(command, timeout=240)
            domain_evidence[label] = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "PASS"

        policy = load_module("autonomy_policy", POLICY_CLI)
        scope = load_module("autonomy_scope", SCOPE)
        runtime = load_module("autonomy_verification", VERIFICATION_RUNTIME)
        chrome = load_module("autonomy_chrome", CHROME)
        execution_bridge = load_execution_bridge()
        parallelism = load_module("autonomy_parallelism", PARALLELISM_SELFTEST)
        activation = load_module("autonomy_parallelism_activation", PARALLELISM_ACTIVATION)
        route = load_module("autonomy_route_engine", ROUTE_ENGINE)
        with tempfile.TemporaryDirectory(prefix="wuyong-autonomy-pressure-") as temporary:
            temporary_root = Path(temporary)
            scope_pressure(scope, temporary_root, evidence)
            verification_pressure(runtime, temporary_root, evidence)
            branch_and_process_pressure(policy, execution_bridge, temporary_root, evidence)
            chrome_pressure(chrome, temporary_root, evidence)
            map_and_init_pressure(temporary_root, evidence)
            true_risk_pressure(policy, scope, temporary_root, evidence)
            parallelism_pressure(parallelism, evidence)
            parallelism_activation_pressure(route, activation, evidence)
        record(
            evidence,
            "resume-dominant-candidate",
            "real Resume domain regression validated dominance and drift reconciliation",
            runtime_payloads=[domain_evidence["resume"]],
            regression=domain_evidence["resume"],
            selection="deterministic-dominance",
            user_interactions=0,
        )

        expected_ids = {item["id"] for item in cases}
        assert set(evidence) == expected_ids, {
            "missing": sorted(expected_ids - set(evidence)),
            "unexpected": sorted(set(evidence) - expected_ids),
        }
        validate_scenario_evidence(cases, evidence)
    except (
        AssertionError,
        KeyError,
        OSError,
        RuntimeError,
        ValueError,
        json.JSONDecodeError,
        subprocess.SubprocessError,
    ) as exc:
        problems.append(str(exc))

    result = {
        "status": "FAIL" if problems else "PASS",
        "scenario_count": len(cases),
        "domain_regressions": domain_evidence,
        "scenario_evidence": evidence,
        "problems": problems,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    if problems:
        return 1
    print(f"Autonomy pressure selftest: PASS ({len(cases)} behavioral scenarios)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
