#!/usr/bin/env python3
"""Plan and guard upward release-branch synchronization for Wuyong skills."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
RELEASE_RE = re.compile(r"^(?:remotes/[^/]+/)?release/[Vv]?(\d+(?:\.\d+)*)$")


class ForwardSyncError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def normalize_release(value: str) -> str:
    raw = value.strip()
    if not raw:
        raise ForwardSyncError("invalid-release", "release value is empty")
    if raw.startswith("release/"):
        raw = raw.split("/", 1)[1]
    raw = raw.lstrip("vV")
    if not re.fullmatch(r"\d+(?:\.\d+)*", raw):
        raise ForwardSyncError("invalid-release", f"invalid release version: {value}")
    return "V" + raw


def release_tuple(value: str) -> tuple[int, ...]:
    normalized = normalize_release(value).lstrip("V")
    return tuple(int(part) for part in normalized.split("."))


def compare_versions(left: str, right: str) -> int:
    a = release_tuple(left)
    b = release_tuple(right)
    width = max(len(a), len(b))
    padded_a = a + (0,) * (width - len(a))
    padded_b = b + (0,) * (width - len(b))
    return (padded_a > padded_b) - (padded_a < padded_b)


def branch_release(branch: str) -> str | None:
    name = branch.strip().lstrip("* ").strip()
    if name.startswith("origin/"):
        name = "remotes/" + name
    match = RELEASE_RE.match(name)
    if not match:
        return None
    return normalize_release(match.group(1))


def canonical_local_branch(release: str) -> str:
    return f"release/{normalize_release(release)}"


def run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
    if shutil.which("git") is None:
        raise ForwardSyncError("git-unavailable", "git executable was not found")
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def discover_branches(include_remote: bool) -> list[str]:
    args = ["branch", "--all" if include_remote else "--list", "release/*"]
    result = run_git(args)
    if result.returncode != 0:
        raise ForwardSyncError("git-branch-failed", result.stderr.strip() or result.stdout.strip())
    branches = []
    for line in result.stdout.splitlines():
        branch = line.strip().lstrip("* ").strip()
        if branch:
            branches.append(branch)
    return branches


def dedupe_release_branches(branches: list[str]) -> dict[str, str]:
    releases: dict[str, str] = {}
    for branch in branches:
        release = branch_release(branch)
        if not release:
            continue
        local = canonical_local_branch(release)
        current = releases.get(release)
        if current is None or current.startswith("remotes/"):
            releases[release] = local if branch == local else branch
    return releases


def plan(base: str, branches: list[str], include_current: bool = False) -> dict[str, Any]:
    base_release = normalize_release(base)
    release_branches = dedupe_release_branches(branches)
    targets = []
    skipped = []
    for release, branch in sorted(release_branches.items(), key=lambda item: release_tuple(item[0])):
        comparison = compare_versions(release, base_release)
        if comparison > 0 or (include_current and comparison == 0):
            targets.append(
                {
                    "release": release,
                    "branch": canonical_local_branch(release),
                    "discovered_as": branch,
                    "status": "pending-user-confirmation",
                }
            )
        else:
            skipped.append({"release": release, "branch": branch, "reason": "not greater than base"})
    return {
        "status": "planned",
        "base_release": base_release,
        "target_count": len(targets),
        "targets": targets,
        "skipped": skipped,
        "confirmation_required": True,
        "confirmation_prompt": (
            "更新高版本 release 分支前必须获得用户明确同意；未确认时只能输出计划，不得 cherry-pick、"
            "worktree 写入或修改高版本分支。"
        ),
    }


def assert_clean_source(allow_dirty_source: bool) -> None:
    if allow_dirty_source:
        return
    result = run_git(["status", "--porcelain"])
    if result.returncode != 0:
        raise ForwardSyncError("git-status-failed", result.stderr.strip() or result.stdout.strip())
    if result.stdout.strip():
        raise ForwardSyncError(
            "dirty-source-worktree",
            "source worktree has uncommitted changes; pass --allow-dirty-source only after reviewing risk",
        )


def apply_plan(args: argparse.Namespace) -> dict[str, Any]:
    branches = args.branches or discover_branches(args.include_remote)
    sync_plan = plan(args.base, branches)
    if not args.confirmed:
        return {
            "status": "BLOCKED",
            "reason": "user confirmation required before updating higher release branches",
            "base_release": sync_plan["base_release"],
            "targets": sync_plan["targets"],
            "required_confirmation_flag": "--confirmed",
        }
    if not args.commit:
        raise ForwardSyncError("missing-commit", "apply requires --commit when --confirmed is used")
    assert_clean_source(args.allow_dirty_source)
    worktree_root = Path(args.worktree_root).expanduser() if args.worktree_root else ROOT.parent / "aiskill-forward-sync"
    worktree_root.mkdir(parents=True, exist_ok=True)
    results = []
    for target in sync_plan["targets"]:
        branch = target["branch"]
        release = target["release"]
        target_dir = worktree_root / release
        if target_dir.exists():
            results.append(
                {
                    "release": release,
                    "branch": branch,
                    "status": "blocked",
                    "reason": f"worktree path already exists: {target_dir}",
                }
            )
            continue
        add = run_git(["worktree", "add", str(target_dir), branch])
        if add.returncode != 0:
            results.append(
                {
                    "release": release,
                    "branch": branch,
                    "status": "blocked",
                    "reason": add.stderr.strip() or add.stdout.strip(),
                }
            )
            continue
        pick = subprocess.run(
            ["git", "cherry-pick", "-x", args.commit],
            cwd=target_dir,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        results.append(
            {
                "release": release,
                "branch": branch,
                "worktree": str(target_dir),
                "status": "applied" if pick.returncode == 0 else "conflict",
                "returncode": pick.returncode,
                "output_tail": (pick.stdout + pick.stderr)[-2000:],
            }
        )
    return {
        "status": "applied" if all(item["status"] == "applied" for item in results) else "partial",
        "base_release": sync_plan["base_release"],
        "results": results,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Plan and guard forward sync across release/V* branches.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_plan = sub.add_parser("plan")
    p_plan.add_argument("--base", required=True, help="Base release, e.g. V2.2 or release/V2.2")
    p_plan.add_argument("--include-remote", action="store_true", help="Include remote release branches")
    p_plan.add_argument("--include-current", action="store_true", help="Include the base release itself")
    p_plan.add_argument("--branches", nargs="*", default=[], help="Synthetic branch list for tests")
    p_plan.add_argument("--format", choices=("text", "json"), default="text")

    p_apply = sub.add_parser("apply")
    p_apply.add_argument("--base", required=True)
    p_apply.add_argument("--commit", default="")
    p_apply.add_argument("--worktree-root", default="")
    p_apply.add_argument("--include-remote", action="store_true")
    p_apply.add_argument("--branches", nargs="*", default=[])
    p_apply.add_argument("--confirmed", action="store_true", help="Required after explicit user confirmation")
    p_apply.add_argument("--allow-dirty-source", action="store_true")
    p_apply.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def render_text(data: dict[str, Any]) -> str:
    if data.get("status") == "planned":
        lines = [
            "[FORWARD-SYNC][PLAN]",
            f"base_release: {data['base_release']}",
            f"target_count: {data['target_count']}",
            "targets:",
        ]
        for target in data["targets"]:
            lines.append(f"- {target['branch']} ({target['status']})")
        lines.extend(["", "confirmation_required: true", data["confirmation_prompt"]])
        return "\n".join(lines)
    if data.get("status") == "BLOCKED":
        lines = [
            "[FORWARD-SYNC][BLOCKED]",
            f"reason: {data['reason']}",
            f"base_release: {data['base_release']}",
            "targets:",
        ]
        for target in data["targets"]:
            lines.append(f"- {target['branch']}")
        lines.append(f"required_confirmation_flag: {data['required_confirmation_flag']}")
        return "\n".join(lines)
    return json.dumps(data, ensure_ascii=False, indent=2)


def emit(data: dict[str, Any], fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(render_text(data))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.cmd == "plan":
            branches = args.branches or discover_branches(args.include_remote)
            data = plan(args.base, branches, include_current=args.include_current)
            emit(data, args.format)
            return 0
        if args.cmd == "apply":
            data = apply_plan(args)
            emit(data, args.format)
            return 0 if data.get("status") != "BLOCKED" else 2
    except ForwardSyncError as exc:
        emit({"status": "ERROR", "error": {"code": exc.code, "message": exc.message}}, getattr(args, "format", "text"))
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
