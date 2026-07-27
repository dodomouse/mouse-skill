#!/usr/bin/env python3
"""Safe Codex review helper for wuyong-codereview checks."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


FINDING_RE = re.compile(r"(\[P[0-3]\]|\bP[0-3]\s*:|accepted/actionable findings)", re.I)


@dataclass(frozen=True)
class ReviewTarget:
    kind: str
    base_ref: str | None = None
    commit_ref: str | None = None
    pr_url: str | None = None


class ReviewError(RuntimeError):
    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


def run_command(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        return subprocess.CompletedProcess(args, getattr(exc, "errno", 1) or 1, "", f"{type(exc).__name__}: {exc}")


def git_output(args: list[str], cwd: Path) -> str:
    completed = run_command(["git", *args], cwd)
    if completed.returncode != 0:
        return ""
    return (completed.stdout or "").strip()


def current_branch(cwd: Path) -> str:
    return git_output(["branch", "--show-current"], cwd)


def dirty_tree(cwd: Path) -> bool:
    return bool(git_output(["status", "--porcelain"], cwd))


def gh_pr_base(cwd: Path) -> tuple[str | None, str | None]:
    completed = run_command(
        ["gh", "pr", "view", "--json", "baseRefName,url", "--jq", "[.baseRefName, .url] | @tsv"],
        cwd,
    )
    if completed.returncode != 0:
        return None, None
    parts = (completed.stdout or "").strip().split("\t")
    if not parts or not parts[0]:
        return None, None
    return f"origin/{parts[0]}", parts[1] if len(parts) > 1 else None


def select_target(
    *,
    mode: str,
    branch: str,
    dirty: bool,
    base_ref: str | None,
    commit_ref: str,
    pr_base_ref: str | None = None,
    pr_url: str | None = None,
) -> ReviewTarget:
    if mode == "local":
        return ReviewTarget(kind="local")
    if mode == "commit":
        return ReviewTarget(kind="commit", commit_ref=commit_ref)
    if mode == "auto" and dirty:
        return ReviewTarget(kind="local")
    effective_base = base_ref or pr_base_ref or "origin/main"
    effective_pr_url = pr_url if not base_ref else None
    if mode == "branch":
        return ReviewTarget(kind="branch", base_ref=effective_base, pr_url=effective_pr_url)
    if mode == "auto" and branch and branch not in {"main", "master"}:
        return ReviewTarget(kind="branch", base_ref=effective_base, pr_url=effective_pr_url)
    raise ReviewError("no review target: clean main/master checkout and no forced mode")


def env_yolo_default() -> bool:
    value = os.environ.get("AISKILL_CODEX_REVIEW_YOLO", "")
    return value.lower() in {"1", "true", "yes", "on"}


def build_review_command(codex_bin: str, target: ReviewTarget, yolo: bool) -> list[str]:
    command = [codex_bin]
    if yolo:
        command.append("--dangerously-bypass-approvals-and-sandbox")
    command.append("review")
    if target.kind == "local":
        command.append("--uncommitted")
    elif target.kind == "branch":
        command.extend(["--base", target.base_ref or "origin/main"])
    elif target.kind == "commit":
        command.extend(["--commit", target.commit_ref or "HEAD"])
    else:
        raise ReviewError(f"unsupported review target kind: {target.kind}", 2)
    return command


def output_has_findings(text: str) -> bool:
    return FINDING_RE.search(text or "") is not None


def run_shell(command: str, cwd: Path) -> tuple[int, str]:
    kwargs: dict[str, Any] = {
        "cwd": cwd,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "capture_output": True,
        "shell": True,
        "check": False,
    }
    if os.name != "nt":
        kwargs["executable"] = "/bin/bash"
    completed = subprocess.run(command, **kwargs)
    return completed.returncode, "\n".join(part for part in (completed.stdout, completed.stderr) if part)


def run_review_command(command: list[str], cwd: Path, output_path: Path | None) -> tuple[int, str]:
    completed = run_command(command, cwd)
    output = "\n".join(part for part in (completed.stdout, completed.stderr) if part)
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(output, encoding="utf-8")
    return completed.returncode, output


def load_review_bundle_module():
    path = Path(__file__).with_name("review_bundle.py")
    spec = importlib.util.spec_from_file_location("wuyong_review_bundle", path)
    if spec is None or spec.loader is None:
        raise ReviewError(f"cannot load review bundle: {path}", 2)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def run_parallel(
    review_command: list[str],
    tests_command: str,
    cwd: Path,
    output_path: Path | None,
) -> tuple[int, str, int, str, float]:
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="codex-review-") as tmp:
        review_file = Path(tmp) / "review.txt"
        tests_file = Path(tmp) / "tests.txt"
        review_proc = subprocess.Popen(
            review_command,
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        shell_kwargs: dict[str, Any] = {
            "cwd": cwd,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "shell": True,
        }
        if os.name != "nt":
            shell_kwargs["executable"] = "/bin/bash"
        tests_proc = subprocess.Popen(tests_command, **shell_kwargs)
        review_output, _ = review_proc.communicate()
        tests_output, _ = tests_proc.communicate()
        review_file.write_text(review_output or "", encoding="utf-8")
        tests_file.write_text(tests_output or "", encoding="utf-8")
        if review_output:
            print(review_output, end="" if review_output.endswith("\n") else "\n")
        if tests_output:
            print(tests_output, end="" if tests_output.endswith("\n") else "\n")
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(review_output or "", encoding="utf-8")
        return (
            review_proc.returncode or 0,
            review_output or "",
            tests_proc.returncode or 0,
            tests_output or "",
            time.monotonic() - started,
        )


def result_payload(
    *,
    target: ReviewTarget,
    branch: str,
    review_command: list[str],
    tests_command: str | None,
    output_path: Path | None,
    dry_run: bool,
    review_status: int | None = None,
    tests_status: int | None = None,
    finding_status: str | None = None,
    code_map_status: str = "not_requested",
    code_map_context_output: Path | None = None,
    code_map_context_command: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "target": target.kind,
        "base_ref": target.base_ref,
        "commit_ref": target.commit_ref,
        "branch": branch or "detached",
        "pr_url": target.pr_url,
        "review_command": review_command,
        "parallel_tests": tests_command,
        "output": str(output_path) if output_path else None,
        "dry_run": dry_run,
        "review_status": review_status,
        "tests_status": tests_status,
        "finding_status": finding_status,
        "code_map_status": code_map_status,
        "code_map_context_output": str(code_map_context_output) if code_map_context_output else None,
        "code_map_context_command": code_map_context_command,
    }


def print_plan(payload: dict[str, Any]) -> None:
    print(f"codex-review target: {payload['target']}")
    print(f"branch: {payload['branch']}")
    if payload.get("pr_url"):
        print(f"pr: {payload['pr_url']}")
    print("review: " + " ".join(payload["review_command"]))
    if payload.get("parallel_tests"):
        print(f"tests: {payload['parallel_tests']}")
    if payload.get("code_map_context_command"):
        print("code-map-context: " + " ".join(payload["code_map_context_command"]))
    if payload["target"] == "branch":
        print("fetch: git fetch origin --quiet")
    if payload.get("output"):
        print(f"output: {payload['output']}")


def code_map_context_requested(args: argparse.Namespace) -> bool:
    if args.skip_code_map_context:
        return False
    return bool(
        args.code_map_json
        or args.code_map_sqlite
        or args.changed_node
        or args.behavior
        or args.code_map_context_output
    )


def build_code_map_context_command(args: argparse.Namespace, cwd: Path) -> list[str] | None:
    if not code_map_context_requested(args):
        return None
    helper = cwd / "wuyong-codereview" / "scripts" / "code_map_review_context.py"
    command = [sys.executable, str(helper)]
    if args.code_map_json:
        command.extend(["--code-map-json", args.code_map_json])
    elif args.code_map_sqlite:
        command.extend(["--code-map-sqlite", args.code_map_sqlite])
    for changed_node in args.changed_node or []:
        command.extend(["--changed-node", changed_node])
    for behavior in args.behavior or []:
        command.extend(["--behavior", behavior])
    command.extend(["--depth", str(args.code_map_depth), "--format", "json"])
    return command


def run_code_map_context(
    command: list[str],
    cwd: Path,
    output_path: Path | None,
) -> tuple[str, dict[str, Any]]:
    completed = run_command(command, cwd)
    stdout = (completed.stdout or "").strip()
    stderr = (completed.stderr or "").strip()
    context: dict[str, Any]
    try:
        context = json.loads(stdout) if stdout else {}
    except json.JSONDecodeError as exc:
        context = {
            "code_map_status": "failed",
            "queries": [
                {
                    "kind": "context",
                    "input": {"command": command},
                    "status": "fail",
                    "result": {},
                    "problems": [f"invalid JSON from code_map_review_context.py: {exc}"],
                }
            ],
            "gaps": ["Code Map Review Context 输出不是合法 JSON。"],
        }
    if not isinstance(context, dict):
        context = {"code_map_status": "failed", "gaps": ["Code Map Review Context 输出结构不是对象。"]}
    if completed.returncode != 0:
        context["code_map_status"] = "failed"
        context.setdefault("queries", []).append(
            {
                "kind": "context",
                "input": {"command": command},
                "status": "fail",
                "result": {},
                "problems": [f"helper exited {completed.returncode}", stderr],
            }
        )
    if stderr:
        context.setdefault("gaps", []).append(f"code-map context helper stderr: {stderr}")
    if output_path:
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(context, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
        except OSError as exc:
            context["code_map_status"] = "failed"
            context.setdefault("gaps", []).append(f"无法写入 code-map context output: {exc}")
    return str(context.get("code_map_status") or "failed"), context


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Codex closeout review safely")
    parser.add_argument("--mode", choices=("auto", "local", "branch", "commit"), default="auto")
    parser.add_argument("--base", help="Base ref for branch review")
    parser.add_argument("--commit", default="HEAD", help="Commit ref for commit review")
    parser.add_argument("--codex-bin", default=os.environ.get("CODEX_BIN", "codex"), help="Codex binary path")
    parser.add_argument("--output", help="Write review output to a file")
    parser.add_argument("--parallel-tests", help="Run this test command concurrently with review")
    parser.add_argument("--dry-run", action="store_true", help="Print selected commands without running them")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON plan/result")
    code_map_group = parser.add_mutually_exclusive_group()
    code_map_group.add_argument("--code-map-json", help="Explicit code-map JSON for review context")
    code_map_group.add_argument("--code-map-sqlite", help="Explicit code-map SQLite for review context")
    parser.add_argument("--changed-node", action="append", default=[], help="Changed code-map node id; repeatable")
    parser.add_argument("--behavior", action="append", default=[], help="Business behavior name for code-map context; repeatable")
    parser.add_argument("--code-map-depth", type=int, default=2, help="Depth for code-map impact queries")
    parser.add_argument("--code-map-context-output", help="Write Code Map Review Context JSON to this explicit path")
    parser.add_argument("--skip-code-map-context", action="store_true", help="Do not build Code Map Review Context")
    parser.add_argument(
        "--review-bundle-input",
        help=(
            "Run formal Task/Scope Compliance against this JSON package and "
            "merge it with the global review result"
        ),
    )
    yolo_group = parser.add_mutually_exclusive_group()
    yolo_group.add_argument("--yolo", action="store_true", help="Pass Codex dangerous sandbox bypass")
    yolo_group.add_argument("--no-yolo", action="store_true", help="Do not pass dangerous sandbox bypass")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    cwd = Path.cwd()
    branch = current_branch(cwd)
    pr_base, pr_url = gh_pr_base(cwd) if not args.base and args.mode not in {"local", "commit"} else (None, None)
    try:
        target = select_target(
            mode=args.mode,
            branch=branch,
            dirty=dirty_tree(cwd),
            base_ref=args.base,
            commit_ref=args.commit,
            pr_base_ref=pr_base,
            pr_url=pr_url,
        )
        yolo = bool(args.yolo or (env_yolo_default() and not args.no_yolo))
        review_command = build_review_command(args.codex_bin, target, yolo)
    except ReviewError as exc:
        if args.json:
            print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return exc.code

    output_path = Path(args.output) if args.output else None
    code_map_context_output = Path(args.code_map_context_output) if args.code_map_context_output else None
    code_map_command = build_code_map_context_command(args, cwd)
    dry_run_code_map_status = "dry_run" if code_map_command else "not_requested"
    payload = result_payload(
        target=target,
        branch=branch,
        review_command=review_command,
        tests_command=args.parallel_tests,
        output_path=output_path,
        dry_run=args.dry_run,
        code_map_status=dry_run_code_map_status,
        code_map_context_output=code_map_context_output,
        code_map_context_command=code_map_command,
    )
    if args.dry_run:
        payload["review_bundle_input"] = args.review_bundle_input
        if args.json:
            print(json.dumps({"status": "DRY_RUN", **payload}, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print_plan(payload)
        return 0

    code_map_status = "not_requested"
    if code_map_command:
        code_map_status, _code_map_context = run_code_map_context(
            code_map_command,
            cwd,
            code_map_context_output,
        )

    if target.kind == "branch":
        fetch = run_command(["git", "fetch", "origin", "--quiet"], cwd)
        if fetch.returncode != 0:
            print("warning: git fetch origin failed; reviewing with existing refs", file=sys.stderr)

    if args.parallel_tests:
        review_status, review_output, tests_status, _tests_output, _elapsed = run_parallel(
            review_command,
            args.parallel_tests,
            cwd,
            output_path,
        )
    else:
        review_status, review_output = run_review_command(review_command, cwd, output_path)
        tests_status = None
    has_findings = output_has_findings(review_output)
    global_review_result = {
        "status": (
            "fail"
            if review_status != 0 or has_findings
            else "pass"
        ),
        "review_status": review_status,
        "finding_status": "actionable_findings" if has_findings else "clean",
    }
    bundle_result: dict[str, Any] | None = None
    if args.review_bundle_input:
        try:
            raw_package = json.loads(
                Path(args.review_bundle_input).read_text(encoding="utf-8")
            )
            if not isinstance(raw_package, dict):
                raise ValueError("review bundle input must be a JSON object")
            raw_package["review_target"] = {
                "kind": target.kind,
                "base_ref": target.base_ref,
                "commit_ref": target.commit_ref,
            }
            bundle_result = load_review_bundle_module().run_review_bundle(
                raw_package,
                repository_root=cwd,
                global_review_result=global_review_result,
            )
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            bundle_result = {
                "status": "inconclusive",
                "pass_eligible": False,
                "task_scope_helper_executed": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
    payload = result_payload(
        target=target,
        branch=branch,
        review_command=review_command,
        tests_command=args.parallel_tests,
        output_path=output_path,
        dry_run=False,
        review_status=review_status,
        tests_status=tests_status,
        finding_status="actionable_findings" if has_findings else "clean",
        code_map_status=code_map_status,
        code_map_context_output=code_map_context_output,
        code_map_context_command=code_map_command,
    )
    payload["review_bundle_input"] = args.review_bundle_input
    payload["review_bundle"] = bundle_result
    status = (
        "FAIL"
        if review_status != 0
        or (tests_status not in {None, 0})
        or has_findings
        or (
            args.review_bundle_input
            and not bool((bundle_result or {}).get("pass_eligible"))
        )
        else "PASS"
    )
    if args.json:
        print(json.dumps({"status": status, **payload}, ensure_ascii=False, indent=2, sort_keys=True))
    elif status == "PASS":
        print("codex-review clean: no accepted/actionable findings reported")
    else:
        print("codex-review failed or reported accepted/actionable findings", file=sys.stderr)
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
