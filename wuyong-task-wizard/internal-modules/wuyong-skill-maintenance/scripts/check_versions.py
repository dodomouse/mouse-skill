#!/usr/bin/env python3
"""Check external skill installations for upstream Git updates."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Mapping
from urllib.parse import urlsplit


STATUS_ORDER = {
    "diverged": 0,
    "update_available": 0,
    "local_ahead": 1,
    "check_error": 1,
    "upstream_unreachable": 2,
    "unknown_local_version": 3,
    "not_installed": 4,
    "up_to_date": 5,
    "partial": 6,
}


GitRunner = Callable[..., tuple[int, str, str]]
SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._/-]*[A-Za-z0-9])?$")
REMOTE_HELPER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*::")
URL_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://")
WINDOWS_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:[\\\\/]")
OBJECT_ID_RE = re.compile(r"^[0-9A-Fa-f]{40}(?:[0-9A-Fa-f]{24})?$")
INVALID_UPSTREAM_DISPLAY = "[redacted-invalid-upstream]"
RELATION_STATUS = {
    "equal": "up_to_date",
    "ahead": "local_ahead",
    "behind": "update_available",
    "diverged": "diverged",
    "upstream_unreachable": "upstream_unreachable",
    "not_git": "unknown_local_version",
    "not_installed": "not_installed",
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


def redact_upstream(value: str) -> str:
    rendered = str(value or "").strip()
    if not is_safe_upstream(rendered):
        return INVALID_UPSTREAM_DISPLAY
    return rendered


def is_safe_upstream(upstream: str) -> bool:
    value = str(upstream or "").strip()
    if (
        not value
        or value.startswith("-")
        or any(character in value for character in ("\0", "\r", "\n"))
    ):
        return False
    if REMOTE_HELPER_RE.match(value):
        return False
    scheme_match = URL_SCHEME_RE.match(value)
    if scheme_match:
        scheme = scheme_match.group(1).lower()
        if scheme not in {"https", "file"}:
            return False
        try:
            parsed = urlsplit(value)
            if parsed.query or parsed.fragment:
                return False
            if scheme == "https":
                has_hostname = bool(parsed.hostname)
                has_no_embedded_credentials = parsed.username is None and parsed.password is None
                return has_hostname and has_no_embedded_credentials
            return parsed.netloc.lower() in {"", "localhost"}
        except ValueError:
            return False
    if WINDOWS_DRIVE_PATH_RE.match(value):
        return True
    if value.startswith(("\\\\", "//")) or ":" in value:
        return False
    return True


def is_safe_branch(branch: str) -> bool:
    value = str(branch or "").strip()
    return bool(SAFE_BRANCH_RE.fullmatch(value) and ".." not in value and not value.endswith(".lock"))


def sanitized_git_environment(source: Mapping[str, str] | None = None) -> dict[str, str]:
    """Drop caller-controlled Git/SSH state before invoking a read-only comparison."""

    source_environment = os.environ if source is None else source
    environment = {
        str(name): str(value)
        for name, value in source_environment.items()
        if not str(name).upper().startswith("GIT_")
        and str(name).upper() not in {"GCM_INTERACTIVE", "SSH_ASKPASS", "SSH_AUTH_SOCK"}
    }
    environment.update(
        {
            "GCM_INTERACTIVE": "Never",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    return environment


def run_git(args: Iterable[str], cwd: Path | None = None, timeout: int = 20) -> tuple[int, str, str]:
    environment = sanitized_git_environment()
    completed = subprocess.run(
        [
            "git",
            "-c",
            "protocol.allow=never",
            "-c",
            "protocol.https.allow=always",
            "-c",
            "protocol.file.allow=always",
            "-c",
            "credential.helper=",
            "-c",
            "credential.interactive=never",
            "-c",
            "core.askPass=",
            *args,
        ],
        cwd=str(cwd) if cwd else None,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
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


def local_head(path: Path, git_runner: GitRunner | None = None) -> str | None:
    runner = git_runner or run_git
    rc, stdout, _stderr = runner(["rev-parse", "HEAD"], cwd=path)
    if rc != 0:
        return None
    return stdout or None


def local_version(path: Path, git_runner: GitRunner | None = None) -> str | None:
    runner = git_runner or run_git
    rc, stdout, _stderr = runner(["describe", "--tags", "--always"], cwd=path)
    if rc == 0 and stdout:
        return stdout
    head = local_head(path, git_runner=runner)
    return short_sha(head) if head else None


def remote_heads(upstream: str, git_runner: GitRunner | None = None) -> dict[str, str] | None:
    if not is_safe_upstream(upstream):
        return None
    runner = git_runner or run_git
    rc, stdout, _stderr = runner(["ls-remote", "--heads", "--", upstream])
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


def remote_head(upstream: str, git_runner: GitRunner | None = None) -> tuple[str | None, str | None]:
    """Return the exact advertised HEAD and its symbolic branch when one exists."""

    if not is_safe_upstream(upstream):
        return None, None
    runner = git_runner or run_git
    rc, stdout, _stderr = runner(["ls-remote", "--symref", "--", upstream, "HEAD"])
    if rc != 0:
        return None, None
    branch: str | None = None
    head: str | None = None
    for line in stdout.splitlines():
        if line.startswith("ref: refs/heads/") and line.endswith("\tHEAD"):
            branch = line.split("\t", 1)[0].removeprefix("ref: refs/heads/")
        else:
            parts = line.split()
            if len(parts) == 2 and parts[1] == "HEAD" and OBJECT_ID_RE.fullmatch(parts[0]):
                head = parts[0]
    if not head or (branch is not None and not is_safe_branch(branch)):
        return None, None
    return head, branch


def uncomputed_relation(relation: str, reason: str) -> dict:
    return {
        "relation": relation,
        "ahead_count": None,
        "behind_count": None,
        "comparison_basis": "not-compared",
        "local_head": None,
        "upstream_head": None,
        "reason": reason,
    }


def compare_git_relation(
    *,
    local_repo: Path,
    upstream: str,
    upstream_branch: str | None,
    expected_upstream_head: str | None = None,
    git_runner: GitRunner | None = None,
) -> dict:
    """Compare ancestry in a temporary bare object store without mutating local_repo."""

    runner = git_runner or run_git
    if (
        not is_safe_upstream(upstream)
        or (upstream_branch is not None and not is_safe_branch(upstream_branch))
        or (expected_upstream_head is not None and not OBJECT_ID_RE.fullmatch(expected_upstream_head))
    ):
        return uncomputed_relation("upstream_unreachable", "invalid_upstream_or_branch")
    rc, shallow, _stderr = runner(["rev-parse", "--is-shallow-repository"], cwd=local_repo)
    if rc != 0:
        return uncomputed_relation("not_git", "local_git_metadata_unreadable")
    if shallow.strip().lower() == "true":
        return uncomputed_relation("upstream_unreachable", "shallow_history_unverified")
    rc, root_text, _stderr = runner(["rev-parse", "--show-toplevel"], cwd=local_repo)
    if rc != 0 or not root_text:
        return uncomputed_relation("not_git", "local_git_root_unreadable")
    local_root = Path(root_text).resolve()

    try:
        with tempfile.TemporaryDirectory(prefix="wuyong-check-version-") as temporary:
            object_store = Path(temporary) / "relation.git"
            rc, _stdout, _stderr = runner(
                ["init", "--bare", str(object_store)], cwd=Path(temporary)
            )
            if rc != 0:
                return uncomputed_relation("upstream_unreachable", "temporary_object_store_init_failed")
            git_dir = ["--git-dir", str(object_store)]
            rc, _stdout, _stderr = runner(
                [
                    *git_dir,
                    "fetch",
                    "--quiet",
                    "--no-tags",
                    "--no-write-fetch-head",
                    str(local_root),
                    "HEAD:refs/wuyong/local",
                ],
                cwd=object_store,
            )
            if rc != 0:
                return uncomputed_relation("not_git", "local_snapshot_fetch_failed")
            upstream_ref = f"refs/heads/{upstream_branch}" if upstream_branch else "HEAD"
            rc, _stdout, _stderr = runner(
                [
                    *git_dir,
                    "fetch",
                    "--quiet",
                    "--no-tags",
                    "--no-write-fetch-head",
                    upstream,
                    f"{upstream_ref}:refs/wuyong/upstream",
                ],
                cwd=object_store,
            )
            if rc != 0:
                reason = (
                    "upstream_branch_fetch_failed" if upstream_branch else "upstream_head_fetch_failed"
                )
                return uncomputed_relation("upstream_unreachable", reason)
            rc, local_snapshot, _stderr = runner(
                [*git_dir, "rev-parse", "refs/wuyong/local"], cwd=object_store
            )
            if rc != 0 or not local_snapshot:
                return uncomputed_relation("not_git", "local_snapshot_unreadable")
            rc, upstream_snapshot, _stderr = runner(
                [*git_dir, "rev-parse", "refs/wuyong/upstream"], cwd=object_store
            )
            if rc != 0 or not upstream_snapshot:
                return uncomputed_relation("upstream_unreachable", "upstream_snapshot_unreadable")
            if (
                expected_upstream_head is not None
                and upstream_snapshot.lower() != expected_upstream_head.lower()
            ):
                return uncomputed_relation(
                    "upstream_unreachable", "upstream_changed_during_comparison"
                )
            rc, counts, _stderr = runner(
                [
                    *git_dir,
                    "rev-list",
                    "--left-right",
                    "--count",
                    "refs/wuyong/local...refs/wuyong/upstream",
                ],
                cwd=object_store,
            )
            parts = counts.replace("\t", " ").split()
            if rc != 0 or len(parts) != 2 or not all(part.isdigit() for part in parts):
                return uncomputed_relation("upstream_unreachable", "ancestry_count_unreadable")
            ahead_count, behind_count = (int(parts[0]), int(parts[1]))
            if ahead_count == 0 and behind_count == 0:
                relation = "equal"
            elif ahead_count > 0 and behind_count == 0:
                relation = "ahead"
            elif ahead_count == 0 and behind_count > 0:
                relation = "behind"
            else:
                relation = "diverged"
            return {
                "relation": relation,
                "ahead_count": ahead_count,
                "behind_count": behind_count,
                "comparison_basis": "git-ancestry",
                "local_head": local_snapshot,
                "upstream_head": upstream_snapshot,
                "reason": "",
            }
    except (OSError, subprocess.SubprocessError):
        return uncomputed_relation("upstream_unreachable", "comparison_unavailable")


def check_target(
    target: CheckTarget,
    network_enabled: bool = True,
    git_runner: GitRunner | None = None,
) -> dict:
    runner = git_runner or run_git
    candidate_paths = [str(expanded_path(path)) for path in target.local_paths]
    local_path = find_local_path(target.local_paths)
    upstream_display = redact_upstream(target.upstream)
    result = {
        "name": target.name,
        "status": "check_error",
        "relation": "upstream_unreachable",
        "ahead_count": None,
        "behind_count": None,
        "comparison_basis": "not-compared",
        "candidate_paths": candidate_paths,
        "local_names": list(target.local_names or (target.name,)),
        "local_path": str(local_path) if local_path else None,
        "local_version": None,
        "local_head": None,
        "upstream": upstream_display,
        "upstream_branch": None,
        "upstream_head": None,
        "remote_branch": None,
        "remote_head": None,
        "upgrade_available": False,
        "upgrade_hint": target.upgrade_hint,
        "reason": "",
    }

    try:
        if local_path is None:
            result["status"] = "not_installed"
            result["relation"] = "not_installed"
            result["reason"] = "local_path_not_found"
            return result

        head = local_head(local_path, git_runner=runner)
        result["local_head"] = head
        result["local_version"] = local_version(local_path, git_runner=runner)
        if not head:
            result["status"] = "unknown_local_version"
            result["relation"] = "not_git"
            result["reason"] = "local_git_head_unreadable"
            return result

        if not network_enabled:
            result["status"] = "upstream_unreachable"
            result["relation"] = "upstream_unreachable"
            result["reason"] = "network_disabled"
            return result

        if not is_safe_upstream(target.upstream):
            result["status"] = "upstream_unreachable"
            result["relation"] = "upstream_unreachable"
            result["reason"] = "invalid_upstream"
            return result

        discovered_head, branch = remote_head(target.upstream, git_runner=runner)
        result["upstream_branch"] = branch
        result["remote_branch"] = branch
        if not discovered_head:
            result["status"] = "upstream_unreachable"
            result["relation"] = "upstream_unreachable"
            result["reason"] = "remote_head_unreadable"
            return result

        comparison = compare_git_relation(
            local_repo=local_path,
            upstream=target.upstream,
            upstream_branch=branch,
            expected_upstream_head=discovered_head,
            git_runner=runner,
        )
        for field in (
            "relation",
            "ahead_count",
            "behind_count",
            "comparison_basis",
            "upstream_head",
            "reason",
        ):
            result[field] = comparison.get(field)
        if comparison.get("local_head"):
            result["local_head"] = comparison["local_head"]
        result["remote_head"] = result["upstream_head"]
        relation = str(result["relation"] or "upstream_unreachable")
        result["status"] = RELATION_STATUS.get(relation, "check_error")
        result["upgrade_available"] = relation in {"behind", "diverged"}
        advice = {
            "equal": "Local and upstream history are equal.",
            "ahead": "Local-only commits exist; no upstream upgrade is available.",
            "behind": "Review the upstream update before any user-authorized upgrade.",
            "diverged": "Manual comparison is required; do not automatically upgrade.",
            "upstream_unreachable": "Upstream state is unverified.",
            "not_git": "Local Git history is unavailable.",
        }
        result["relation_advice"] = advice.get(relation, "Comparison was not completed.")
        if relation == "diverged":
            result["upgrade_hint"] = "Manual comparison required; no automatic upgrade is authorized."
        return result

    except subprocess.TimeoutExpired:
        result["status"] = "upstream_unreachable"
        result["relation"] = "upstream_unreachable"
        result["reason"] = "git_timeout"
        return result
    except (subprocess.SubprocessError, OSError):
        result["status"] = "check_error"
        result["relation"] = "upstream_unreachable"
        result["reason"] = "git_check_error"
        return result


def aggregate_status(target_results: list[dict]) -> str:
    if not target_results:
        return "check_error"
    statuses = [target["status"] for target in target_results]
    if any(status == "diverged" for status in statuses):
        return "diverged"
    if any(status == "update_available" for status in statuses):
        return "update_available"
    if all(status == "up_to_date" for status in statuses):
        return "up_to_date"
    if all(status == "local_ahead" for status in statuses):
        return "local_ahead"
    if len(set(statuses)) == 1:
        return statuses[0]
    return "partial"


def build_result(targets: list[CheckTarget], network_enabled: bool) -> dict:
    checked_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    target_results = [check_target(target, network_enabled=network_enabled) for target in targets]
    return {
        "schema_version": "1.1",
        "checked_at": checked_at,
        "network_enabled": network_enabled,
        "status": aggregate_status(target_results),
        "updates_available": [target["name"] for target in target_results if target.get("upgrade_available")],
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
            f"relation={target.get('relation', '-')} "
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
        relation = target.get("relation")
        if relation == "behind" and target.get("upgrade_available"):
            lines.append(f"  upgrade_hint: {target['upgrade_hint']}")
        elif relation == "diverged":
            lines.append("  advice: manual comparison required; do not automatically upgrade.")
        elif relation == "ahead":
            lines.append("  advice: local-only commits exist; no upstream upgrade is available.")
        elif target.get("relation_advice"):
            lines.append(f"  advice: {target['relation_advice']}")
    relations = {target.get("relation") for target in result["targets"]}
    if relations and relations.issubset({"equal", "ahead"}):
        lines.append("No external skill updates found.")
    elif not result["updates_available"]:
        lines.append("One or more upstream states are unverified; review target details.")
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
        upstream_display = redact_upstream(args.upstream)
        return [
            CheckTarget(
                name=args.custom,
                local_paths=tuple(args.local_path),
                upstream=args.upstream,
                upgrade_hint=f"Review upstream {upstream_display} and upgrade {args.custom} after user confirmation.",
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
