#!/usr/bin/env python3
"""Deterministic selftest that the task-wizard no longer exposes browser UI surface."""

from __future__ import annotations

import json
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parent.parent
SELF = Path(__file__).resolve()
sys.path.insert(0, str(ROOT / "scripts"))

from run_supervisor_result_ingest_selftest import make_waiting_session, valid_worker_result  # noqa: E402


MISSING_PATHS = (
    ROOT / "wuyong-task-wizard" / "supervisor" / "web",
    ROOT / "scripts" / "run_supervisor_web_shell_selftest.py",
    ROOT / "scripts" / "run_task_wizard_web_flag_selftest.py",
    ROOT / "wuyong-task-wizard" / "references" / "web-shell-api.md",
)

CLI_FORBIDDEN = (
    "-web",
    "--web",
    "--host",
    "--port",
    "--allow-lan",
    "--open-browser",
    "--no-browser",
    "--browser-dry-run",
    "web start",
    "web status",
    "web doctor",
)

PY_FORBIDDEN = (
    "supervisor.web",
    "SupervisorWebService",
    "serve_web_shell",
    "create_web_server",
    "serve_in_thread",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "open_browser_tab",
    "plan_browser_open",
    "check_existing_web_shell",
    "render_index",
    "render_session_detail",
    "BaseHTTPRequestHandler",
    "ThreadingHTTPServer",
    "WEB_SHELL_CSS",
    "WEB_SHELL_JS",
    "X-Wuyong-Web-Token",
)

ACTIVE_DOC_FORBIDDEN = (
    "Quick Web Launch",
    "Web Shell",
    "Wuyong Supervisor Web Shell",
    "-web",
    "--web",
    "X-Wuyong-Web-Token",
    "http://127.0.0.1:8765",
    "web_shell_available",
    "web-result-ingest",
    "web-shell",
)

RUN_ALL_FORBIDDEN = (
    "run_supervisor_web_shell_selftest.py",
    "run_task_wizard_web_flag_selftest.py",
    "SUPERVISOR_WEB_SHELL_SELFTEST",
    "TASK_WIZARD_WEB_FLAG_SELFTEST",
)

EXCLUDED_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    "_artifacts",
    "node_modules",
    # Runtime evidence roots can contain quoted check output; source-surface checks ignore them.
    "codex_artifact",
    "codex_context",
}
LEGACY_RESULT_EVIDENCE_KIND = "web-result-ingest"
LEGACY_COMPAT_ALLOWLIST = {
    "kind": LEGACY_RESULT_EVIDENCE_KIND,
    "allowed_path": "wuyong-task-wizard/supervisor/ingest.py",
    "required_comment": "Legacy old-session / old-evidence dedupe compatibility only",
    "runtime_surface": False,
}
QUEUE_EDITOR_ALLOWLIST = {
    "paths": [
        "scripts/wizard_task_queue.py",
        "wuyong-task-wizard/scripts/wizard_task_queue.py",
    ],
    "needles": [
        "BaseHTTPRequestHandler",
        "ThreadingHTTPServer",
    ],
    "purpose": "Task Queue Gate direct-recording localhost API only",
}
CODEXMGR_LOCAL_MANAGER_ALLOWLIST = {
    "paths": [
        "codexmgr/backend/codexmgr/app.py",
        "codexmgr/scripts/run_codexmgr.py",
        "codexmgr/scripts/start_codexmgr.py",
        "codexmgr/scripts/start_codexmgr.command",
        "codexmgr/scripts/start_codexmgr.sh",
        "codexmgr/scripts/start_codexmgr_macos.sh",
        "codexmgr/scripts/start_codexmgr.ps1",
        "codexmgr/scripts/stop_codexmgr.py",
        "codexmgr/scripts/stop_codexmgr.command",
        "codexmgr/scripts/stop_codexmgr.sh",
        "codexmgr/scripts/stop_codexmgr.ps1",
        "codexmgr/scripts/stop_codexmgr.bat",
    ],
    "purpose": "Codex Manager local-only metadata and queue API",
}
CODEXMGR_FORBIDDEN = (
    "SupervisorWebService",
    "serve_web_shell",
    "X-Wuyong-Web-Token",
    "web-shell",
    "web-result-ingest",
    "0.0.0.0",
    "--allow-lan",
)


# Full healthchecks execute this selftest through run_tracked_python.py, which also wraps nested
# repo Python commands and may need Git-blob fallbacks for protected sources on Windows.
def run_cli(*args: str, timeout: int = 60, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        [sys.executable, "scripts/wuyong_task_wizard.py", *args],
        cwd=ROOT,
        env=merged_env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
        timeout=timeout,
    )


def assert_absent_paths() -> None:
    existing = [str(path.relative_to(ROOT)) for path in MISSING_PATHS if path.exists()]
    if existing:
        raise AssertionError(f"removed paths still exist: {existing}")


def assert_cli_rejects_browser_ui(tmpdir: Path) -> None:
    help_result = run_cli("--help")
    help_text = (help_result.stdout or "") + (help_result.stderr or "")
    if help_result.returncode != 0:
        raise AssertionError(f"--help failed: {help_text}")
    found = [item for item in CLI_FORBIDDEN if item in help_text]
    if found:
        raise AssertionError(f"CLI help exposes removed browser UI terms: {found}")
    if "-w" not in help_text or "Wizard management page" not in help_text:
        raise AssertionError("-w must be documented as the bounded Wizard management page shortcut")
    if "Web Shell" in help_text or "Supervisor Web" in help_text:
        raise AssertionError("-w help must not describe the removed Supervisor Web UI")

    session_root = tmpdir / "flag-sessions"
    flag_result = run_cli("-web", "--json", "--session-root", str(session_root))
    flag_text = (flag_result.stdout or "") + (flag_result.stderr or "")
    if flag_result.returncode == 0:
        raise AssertionError("removed shortcut unexpectedly succeeded")
    if "unrecognized arguments" not in flag_text and "error:" not in flag_text:
        raise AssertionError(f"removed shortcut did not fail with argparse-style error: {flag_text}")
    if session_root.exists():
        raise AssertionError("removed shortcut created a session root")

    command_session_root = tmpdir / "command-sessions"
    command_result = run_cli("--json", "--session-root", str(command_session_root), "supervisor", "web", "start")
    command_text = (command_result.stdout or "") + (command_result.stderr or "")
    if command_result.returncode == 0:
        raise AssertionError("removed supervisor subcommand unexpectedly succeeded")
    if "unknown supervisor command: web" not in command_text and "error:" not in command_text:
        raise AssertionError(f"removed supervisor subcommand did not fail clearly: {command_text}")
    if command_session_root.exists():
        raise AssertionError("removed supervisor subcommand created a session root")

    exact_session_root = tmpdir / "exact-command-sessions"
    exact_result = run_cli("supervisor", "web", "start", "--json", env={"WUYONG_SUPERVISOR_SESSION_ROOT": str(exact_session_root)})
    exact_text = (exact_result.stdout or "") + (exact_result.stderr or "")
    if exact_result.returncode == 0:
        raise AssertionError("removed supervisor subcommand exact order unexpectedly succeeded")
    if "unknown supervisor command: web" not in exact_text and "error:" not in exact_text:
        raise AssertionError(f"removed supervisor subcommand exact order did not fail clearly: {exact_text}")
    if exact_session_root.exists():
        raise AssertionError("removed supervisor subcommand exact order created a session root")


def iter_python_files() -> Iterable[Path]:
    for path in ROOT.rglob("*.py"):
        if any(part in EXCLUDED_DIRS for part in path.relative_to(ROOT).parts):
            continue
        yield path


def assert_python_import_surface_absent() -> None:
    problems: list[str] = []
    for path in iter_python_files():
        if path.resolve() == SELF:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rel_path = path.relative_to(ROOT).as_posix()
        for needle in PY_FORBIDDEN:
            if rel_path in QUEUE_EDITOR_ALLOWLIST["paths"] and needle in QUEUE_EDITOR_ALLOWLIST["needles"]:
                continue
            if needle in text:
                problems.append(f"{path.relative_to(ROOT)}: {needle}")
    if problems:
        raise AssertionError("removed browser UI Python surface remains:\n" + "\n".join(problems))


def iter_repo_text_files() -> Iterable[Path]:
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in EXCLUDED_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.resolve() == SELF:
            continue
        yield path


def assert_legacy_compat_allowlist() -> None:
    problems: list[str] = []
    allowed = ROOT / LEGACY_COMPAT_ALLOWLIST["allowed_path"]
    for path in iter_repo_text_files():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if LEGACY_RESULT_EVIDENCE_KIND not in text:
            continue
        if path.resolve() != allowed.resolve():
            problems.append(f"{path.relative_to(ROOT)}: {LEGACY_RESULT_EVIDENCE_KIND}")
    allowed_text = allowed.read_text(encoding="utf-8", errors="replace")
    if LEGACY_RESULT_EVIDENCE_KIND not in allowed_text:
        problems.append("allowed legacy evidence kind is missing from ingest compatibility code")
    if str(LEGACY_COMPAT_ALLOWLIST["required_comment"]) not in allowed_text:
        problems.append("legacy evidence kind lacks required compatibility-only comment")
    if problems:
        raise AssertionError("legacy browser-named compatibility string allowlist failed:\n" + "\n".join(problems))


def assert_codexmgr_local_manager_boundary() -> None:
    codexmgr_root = ROOT / "codexmgr"
    if not codexmgr_root.exists():
        return
    problems: list[str] = []
    for path in codexmgr_root.rglob("*"):
        if any(part in EXCLUDED_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for needle in CODEXMGR_FORBIDDEN:
            if needle in text:
                problems.append(f"{path.relative_to(ROOT)}: {needle}")
    for rel in CODEXMGR_LOCAL_MANAGER_ALLOWLIST["paths"]:
        path = ROOT / rel
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
            if rel.startswith("codexmgr/scripts/start_codexmgr"):
                for needle in CODEXMGR_FORBIDDEN:
                    if needle in text:
                        problems.append(f"{rel}: {needle}")
    if problems:
        raise AssertionError("codexmgr local manager includes removed or unsafe browser surface:\n" + "\n".join(problems))


def active_doc_paths() -> list[Path]:
    paths = [
        ROOT / "README.md",
        ROOT / "AGENTS.md",
        ROOT / "CLAUDE.md",
        ROOT / "WUYONG_SKILL_CLUSTER.md",
        ROOT / "wuyong-task-wizard" / "SKILL.md",
    ]
    paths.extend(sorted((ROOT / "wuyong-task-wizard" / "references").glob("*.md")))
    paths.extend(sorted((ROOT / "prompt-packs").glob("*.md")))
    paths.extend(sorted((ROOT / "wuyong-task-wizard" / "templates").glob("*.md")))
    return [path for path in paths if path.exists()]


def assert_active_docs_no_browser_ui() -> None:
    problems: list[str] = []
    for path in active_doc_paths():
        text = path.read_text(encoding="utf-8", errors="replace")
        for needle in ACTIVE_DOC_FORBIDDEN:
            if needle in text:
                problems.append(f"{path.relative_to(ROOT)}: {needle}")
    if problems:
        raise AssertionError("active docs still promote removed browser UI:\n" + "\n".join(problems))


def assert_run_all_no_removed_selftests() -> None:
    text = (ROOT / "scripts" / "run_all_checks.py").read_text(encoding="utf-8")
    found = [needle for needle in RUN_ALL_FORBIDDEN if needle in text]
    if found:
        raise AssertionError(f"run_all_checks still references removed tests: {found}")


def assert_manual_result_ingest_naming(tmpdir: Path) -> None:
    _config, _started, paths, assignment, ingestor = make_waiting_session(tmpdir / "manual")
    staged = ingestor.stage_result(assignment.assignment_id, {"result": valid_worker_result(assignment)})
    staging_text = Path(staged["staging_manifest"]).read_text(encoding="utf-8")
    staging_manifest = json.loads(staging_text)
    if staging_manifest.get("staged_by") != "manual-cli":
        raise AssertionError(f"unexpected staged_by: {staging_manifest.get('staged_by')}")
    if "web-shell" in staging_text:
        raise AssertionError("new staging manifest contains removed staged_by value")

    ingestor.confirm_ingest(assignment.assignment_id, staged_result_sha256=staged["result_sha256"], refresh_report=True)
    evidence = [item for item in paths.sqlite_path.exists() and ingestor.store.get_session_snapshot().get("evidence", []) or []]
    kinds = [str(item.get("kind") or "") for item in evidence if item.get("task_id") == assignment.task_id]
    if "manual-result-ingest" not in kinds:
        raise AssertionError(f"manual result evidence kind missing: {kinds}")
    if "web-result-ingest" in kinds:
        raise AssertionError(f"new result evidence used legacy kind: {kinds}")
    for path in (Path(staged["staging_manifest"]), Path(staged["staged_result_path"]).with_name("ingest_manifest.json")):
        text = path.read_text(encoding="utf-8")
        if "web-shell" in text or "web-result-ingest" in text:
            raise AssertionError(f"new generated ingest file contains legacy value: {path}")

    _config2, _started2, _paths2, assignment2, ingestor2 = make_waiting_session(tmpdir / "legacy")
    staged2 = ingestor2.stage_result(assignment2.assignment_id, {"result": valid_worker_result(assignment2)})
    manifest_path = Path(staged2["staged_result_path"]).with_name("ingest_manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["staged_by"] = "web" + "-shell"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    repaired = ingestor2.repair_ingest(assignment2.assignment_id)
    if repaired.get("status") != "repaired":
        raise AssertionError(f"legacy repair failed: {repaired}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Assert removed browser UI surface stays absent")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    checks = [
        ("absent paths", lambda tmpdir: assert_absent_paths()),
        ("CLI rejects browser UI", assert_cli_rejects_browser_ui),
        ("Python import surface absent", lambda tmpdir: assert_python_import_surface_absent()),
        ("legacy compatibility allowlist", lambda tmpdir: assert_legacy_compat_allowlist()),
        ("codexmgr local manager boundary", lambda tmpdir: assert_codexmgr_local_manager_boundary()),
        ("active docs clean", lambda tmpdir: assert_active_docs_no_browser_ui()),
        ("run_all removed tests absent", lambda tmpdir: assert_run_all_no_removed_selftests()),
        ("manual result ingest naming", assert_manual_result_ingest_naming),
    ]
    problems: list[str] = []
    checked: list[dict[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="no-web-surface-selftest-") as raw:
        tmpdir = Path(raw)
        for name, check in checks:
            try:
                check(tmpdir / name.replace(" ", "-"))
                checked.append({"name": name, "status": "pass"})
            except Exception as exc:  # noqa: BLE001 - deterministic selftest report.
                problem = f"{name}: {type(exc).__name__}: {exc}"
                problems.append(problem)
                checked.append({"name": name, "status": "fail"})
    status = "PASS" if not problems else "FAIL"
    if args.format == "json":
        print(
            json.dumps(
                {
                    "status": status.lower(),
                    "checked": checked,
                    "problems": problems,
                    "legacy_compat_allowlist": LEGACY_COMPAT_ALLOWLIST,
                    "queue_editor_allowlist": QUEUE_EDITOR_ALLOWLIST,
                    "codexmgr_local_manager_allowlist": CODEXMGR_LOCAL_MANAGER_ALLOWLIST,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0 if not problems else 1
    print(f"{status} no-web surface selftest: {len(checks) - len(problems)}/{len(checks)} checks")
    print("legacy_compat_allowlist:")
    print(json.dumps(LEGACY_COMPAT_ALLOWLIST, ensure_ascii=False, sort_keys=True))
    print("queue_editor_allowlist:")
    print(json.dumps(QUEUE_EDITOR_ALLOWLIST, ensure_ascii=False, sort_keys=True))
    print("codexmgr_local_manager_allowlist:")
    print(json.dumps(CODEXMGR_LOCAL_MANAGER_ALLOWLIST, ensure_ascii=False, sort_keys=True))
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
