#!/usr/bin/env python3
"""Check external skill installations for upstream Git updates."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping


STATUS_ORDER = {
    "update_available": 0,
    "check_error": 1,
    "upstream_unreachable": 2,
    "unknown_local_version": 3,
    "not_installed": 4,
    "up_to_date": 5,
    "partial": 6,
}


@dataclass(frozen=True)
class CheckTarget:
    name: str
    local_paths: tuple[str, ...]
    upstream: str
    upgrade_hint: str
    remote_ref: str = "HEAD"
    local_names: tuple[str, ...] = ()


def expanded_path(raw_path: str | Path) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(raw_path))))


def unique_path_strings(paths: Iterable[Path]) -> tuple[str, ...]:
    seen: set[str] = set()
    unique: list[str] = []
    for path in paths:
        normalized = os.path.normcase(str(path))
        if normalized in seen:
            continue
        seen.add(normalized)
        unique.append(str(path))
    return tuple(unique)


def split_env_paths(raw_value: str | None) -> tuple[Path, ...]:
    if not raw_value:
        return ()
    return tuple(expanded_path(part) for part in raw_value.split(os.pathsep) if part.strip())


def codex_home_for(home: Path, env: Mapping[str, str]) -> Path:
    raw_codex_home = env.get("CODEX_HOME")
    if raw_codex_home:
        return expanded_path(raw_codex_home)
    return home / ".codex"


def profile_skill_roots(home: Path) -> tuple[Path, ...]:
    profiles_root = home / "AppData" / "Local" / "codextool" / "profiles"
    if not profiles_root.exists():
        return ()
    roots: list[Path] = []
    for profile in profiles_root.iterdir():
        if profile.is_dir():
            roots.append(profile / "skills")
    return tuple(roots)


def skill_install_roots(home: Path, env: Mapping[str, str]) -> tuple[Path, ...]:
    codex_home = codex_home_for(home, env)
    extra_roots = split_env_paths(env.get("WUYONG_CHECK_VERSION_ROOTS"))
    roots = [
        home / ".codex" / "skills",
        home / ".agents" / "skills",
        codex_home / "skills",
        *profile_skill_roots(home),
    ]
    for root in extra_roots:
        roots.extend([root, root / "skills"])
    return tuple(roots)


def package_search_roots(home: Path, env: Mapping[str, str]) -> tuple[Path, ...]:
    codex_home = codex_home_for(home, env)
    extra_roots = split_env_paths(env.get("WUYONG_CHECK_VERSION_ROOTS"))
    return (
        home / ".codex" / "vendor",
        codex_home / "vendor",
        home / "workspace",
        home / "workspaces",
        *extra_roots,
    )


def named_descendant_paths(root: Path, names: set[str], max_depth: int = 3) -> Iterable[Path]:
    if not root.exists() or not root.is_dir():
        return

    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        if current.name.casefold() in names:
            yield current
        if depth >= max_depth:
            continue
        try:
            children = sorted(current.iterdir(), key=lambda child: child.name.casefold())
        except OSError:
            continue
        for child in children:
            try:
                if child.is_dir():
                    stack.append((child, depth + 1))
            except OSError:
                continue


def candidate_paths_for(
    home: Path,
    local_names: tuple[str, ...],
    explicit_paths: tuple[str, ...],
    env: Mapping[str, str],
) -> tuple[str, ...]:
    aliases = local_names
    paths: list[Path] = [expanded_path(path) for path in explicit_paths]
    for root in skill_install_roots(home, env):
        for alias in aliases:
            paths.append(root / alias)
    alias_names = {alias.casefold() for alias in aliases}
    for root in package_search_roots(home, env):
        for alias in aliases:
            paths.append(root / alias)
        paths.extend(named_descendant_paths(root, alias_names))
    return unique_path_strings(paths)


def default_targets(home: Path, env: Mapping[str, str] | None = None) -> tuple[CheckTarget, ...]:
    env = os.environ if env is None else env

    superpowers_names = ("superpowers",)
    cli_anything_names = ("cli-anything", "CLI-Anything")
    ralph_names = (
        "ralph-codex",
        "ralph-loop",
        "ralph-interview",
        "ralph-orchestrator",
        "cancel-ralph",
        "ralph-claude-loop",
        "ralph-claude-interview",
        "ralph-claude-orchestrator",
        "ralph-claude-cancel",
    )

    return (
        CheckTarget(
            name="superpowers",
            local_paths=candidate_paths_for(
                home,
                superpowers_names,
                (str(home / ".codex" / "superpowers"),),
                env,
            ),
            upstream="https://github.com/obra/superpowers",
            upgrade_hint="按 https://github.com/obra/superpowers README 的安装/升级说明执行，或在确认后对 ~/.codex/superpowers 执行受控更新。",
            local_names=superpowers_names,
        ),
        CheckTarget(
            name="cli-anything",
            local_paths=candidate_paths_for(
                home,
                cli_anything_names,
                (),
                env,
            ),
            upstream="https://github.com/HKUDS/CLI-Anything",
            upgrade_hint="npx skills add HKUDS/CLI-Anything --skill cli-anything -g -y",
            local_names=cli_anything_names,
        ),
        CheckTarget(
            name="ralph-codex",
            local_paths=candidate_paths_for(
                home,
                ralph_names,
                (),
                env,
            ),
            upstream="https://github.com/JH427/ralph-codex",
            upgrade_hint="按 https://github.com/JH427/ralph-codex README 的安装/升级说明执行。",
            local_names=ralph_names,
        ),
    )


def run_git(args: Iterable[str], cwd: Path | None = None, timeout: int = 20) -> tuple[int, str, str]:
    completed = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        check=False,
    )
    return completed.returncode, completed.stdout.strip(), completed.stderr.strip()


def short_sha(value: str | None) -> str:
    if not value:
        return "-"
    return value[:12]


def find_local_path(paths: tuple[str, ...]) -> Path | None:
    for raw_path in paths:
        path = expanded_path(raw_path)
        if path.exists():
            return path
    return None


def local_head(path: Path) -> str | None:
    rc, stdout, _stderr = run_git(["rev-parse", "HEAD"], cwd=path)
    if rc != 0:
        return None
    return stdout or None


def local_version(path: Path) -> str | None:
    rc, stdout, _stderr = run_git(["describe", "--tags", "--always", "--dirty"], cwd=path)
    if rc == 0 and stdout:
        return stdout
    head = local_head(path)
    return short_sha(head) if head else None


def remote_heads(upstream: str) -> dict[str, str] | None:
    rc, stdout, _stderr = run_git(["ls-remote", "--heads", upstream])
    if rc != 0:
        return None
    heads: dict[str, str] = {}
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        sha, ref = parts
        if ref.startswith("refs/heads/"):
            heads[ref.removeprefix("refs/heads/")] = sha
    return heads


def remote_head(upstream: str) -> tuple[str | None, str | None]:
    heads = remote_heads(upstream)
    if heads is None:
        return None, None
    if not heads:
        return None, None
    for preferred in ("main", "master", "trunk"):
        if preferred in heads:
            return heads[preferred], preferred
    branch = sorted(heads)[0]
    return heads[branch], branch


def check_target(target: CheckTarget, network_enabled: bool = True) -> dict:
    candidate_paths = [str(expanded_path(path)) for path in target.local_paths]
    local_path = find_local_path(target.local_paths)
    result = {
        "name": target.name,
        "status": "check_error",
        "candidate_paths": candidate_paths,
        "local_names": list(target.local_names or (target.name,)),
        "local_path": str(local_path) if local_path else None,
        "local_version": None,
        "local_head": None,
        "upstream": target.upstream,
        "remote_branch": None,
        "remote_head": None,
        "upgrade_available": False,
        "upgrade_hint": target.upgrade_hint,
        "reason": "",
    }

    try:
        if local_path is None:
            result["status"] = "not_installed"
            result["reason"] = "local_path_not_found"
            return result

        head = local_head(local_path)
        result["local_head"] = head
        result["local_version"] = local_version(local_path)
        if not head:
            result["status"] = "unknown_local_version"
            result["reason"] = "local_git_head_unreadable"
            return result

        if not network_enabled:
            result["status"] = "upstream_unreachable"
            result["reason"] = "network_disabled"
            return result

        upstream_head, branch = remote_head(target.upstream)
        result["remote_head"] = upstream_head
        result["remote_branch"] = branch
        if not upstream_head:
            result["status"] = "upstream_unreachable"
            result["reason"] = "remote_head_unreadable"
            return result

        if upstream_head == head:
            result["status"] = "up_to_date"
            return result

        result["status"] = "update_available"
        result["upgrade_available"] = True
        return result
    except (subprocess.SubprocessError, OSError) as exc:
        result["status"] = "check_error"
        result["reason"] = f"{type(exc).__name__}: {exc}"
        return result


def aggregate_status(target_results: list[dict]) -> str:
    if not target_results:
        return "check_error"
    statuses = [target["status"] for target in target_results]
    if any(status == "update_available" for status in statuses):
        return "update_available"
    if all(status == "up_to_date" for status in statuses):
        return "up_to_date"
    if len(set(statuses)) == 1:
        return statuses[0]
    return "partial"


def build_result(targets: list[CheckTarget], network_enabled: bool) -> dict:
    checked_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    target_results = [check_target(target, network_enabled=network_enabled) for target in targets]
    return {
        "schema_version": "1.0",
        "checked_at": checked_at,
        "network_enabled": network_enabled,
        "status": aggregate_status(target_results),
        "updates_available": [target["name"] for target in target_results if target["status"] == "update_available"],
        "targets": target_results,
    }


def render_text(result: dict) -> str:
    lines = [
        f"status: {result['status']}",
        f"checked_at: {result['checked_at']}",
    ]
    for target in result["targets"]:
        line = (
            f"[{target['status']}] {target['name']} "
            f"local={short_sha(target.get('local_head'))} "
            f"remote={short_sha(target.get('remote_head'))}"
        )
        if target.get("remote_branch"):
            line += f" branch={target['remote_branch']}"
        if target.get("local_path"):
            line += f" path={target['local_path']}"
        if target.get("reason"):
            line += f" reason={target['reason']}"
        lines.append(line)
        if target.get("upgrade_available"):
            lines.append(f"  upgrade_hint: {target['upgrade_hint']}")
    if not result["updates_available"]:
        lines.append("No external skill updates found.")
    return "\n".join(lines)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check external Codex skill versions without upgrading them")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--home", default=str(Path.home()), help="Home directory used for default local path detection")
    parser.add_argument("--only", action="append", help="Limit default checks to a skill name; may be repeated")
    parser.add_argument("--no-network", action="store_true", help="Skip upstream checks and report upstream_unreachable")
    parser.add_argument("--custom", help="Check one custom target name instead of defaults")
    parser.add_argument("--local-path", action="append", default=[], help="Local path for --custom; may be repeated")
    parser.add_argument("--upstream", help="Upstream Git URL or local bare repo for --custom")
    return parser.parse_args(argv)


def targets_from_args(args: argparse.Namespace) -> list[CheckTarget]:
    if args.custom:
        if not args.local_path:
            raise SystemExit("--custom requires at least one --local-path")
        if not args.upstream:
            raise SystemExit("--custom requires --upstream")
        return [
            CheckTarget(
                name=args.custom,
                local_paths=tuple(args.local_path),
                upstream=args.upstream,
                upgrade_hint=f"Review upstream {args.upstream} and upgrade {args.custom} after user confirmation.",
            )
        ]

    targets = list(default_targets(Path(args.home).expanduser()))
    if args.only:
        selected = set(args.only)
        known_selectors: set[str] = set()
        for target in targets:
            known_selectors.add(target.name)
            known_selectors.update(target.local_names)
        unknown = selected - known_selectors
        if unknown:
            raise SystemExit(f"unknown --only target(s): {', '.join(sorted(unknown))}")
        targets = [
            target
            for target in targets
            if target.name in selected or selected.intersection(target.local_names)
        ]
    return targets


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    targets = targets_from_args(args)
    result = build_result(targets, network_enabled=not args.no_network)
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(render_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
