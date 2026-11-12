#!/usr/bin/env python3
"""Deterministic regression checks for the consolidated Policy Enforcer."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from policy_engine import (  # noqa: E402
    AuthorizationContext,
    evaluate_policy_decision,
    evaluate_trusted_policy_decision,
)
from tool import (  # noqa: E402
    cmd_decide,
    cmd_validate_decision,
    decide as adapter_decide,
    validate_decision_payload,
    validate_request_payload,
)


DECISION_CASE_COUNT = 0

def require_decision(name: str, request: dict[str, object], expected: str) -> None:
    global DECISION_CASE_COUNT
    DECISION_CASE_COUNT += 1
    actual = str(evaluate_policy_decision(request).get("decision") or "")
    if actual != expected:
        raise AssertionError(f"{name}: expected {expected}, got {actual}")


def require_adapter_decision(name: str, request: dict[str, object], expected: str) -> None:
    global DECISION_CASE_COUNT
    DECISION_CASE_COUNT += 1
    actual = str(adapter_decide(request).get("decision") or "")
    if actual != expected:
        raise AssertionError(f"{name}: expected {expected}, got {actual}")


TRUSTED_CONTEXT = AuthorizationContext(
    authorized_actions=frozenset({
        "commit", "push", "publish", "branch_creation_authorized", "git_destructive",
        "path", "shell", "browser", "knowledge_write", "context_write", "credential",
        "production", "irreversible_operation", "external_cost",
    }),
    authorization_source="explicit_current_user_request",
    instruction_sha256="0" * 64,
)


def require_trusted_decision(
    name: str,
    request: dict[str, object],
    expected: str,
    context: AuthorizationContext = TRUSTED_CONTEXT,
) -> None:
    global DECISION_CASE_COUNT
    DECISION_CASE_COUNT += 1
    actual = str(evaluate_trusted_policy_decision(request, context).get("decision") or "")
    if actual != expected:
        raise AssertionError(f"{name}: expected {expected}, got {actual}")


def destructive_context(*targets: str, scope: str = "sandbox") -> AuthorizationContext:
    return AuthorizationContext(
        authorized_actions=frozenset({"shell"}),
        authorization_source="explicit_current_user_request",
        instruction_sha256="1" * 64,
        destructive_target_paths=frozenset(targets),
        destructive_scope_paths=frozenset({scope}),
    )


def main() -> int:
    try:
        AuthorizationContext(
            authorized_actions=frozenset({"path"}),
            authorization_source="authorized_scope_expansion",
            instruction_sha256="f" * 64,
        )
    except ValueError:
        pass
    else:
        raise AssertionError("retired scope-expansion authorization source was accepted")
    require_decision("safe-read", {"action_type": "read", "command": "git status --short"}, "allow")
    require_decision(
        "force-push-without-authorization",
        {"action_type": "git", "command": "git push --force"},
        "block",
    )
    action_requests = {
        "force_push": [
            {"category": "git", "action": "force push"},
            *({"category": "git", "command": command} for command in (
                "git push --force origin main",
                "git push origin main -f",
                "git push -uf origin main",
                "git push --force-with-lease=main:abc origin main",
                "git push --force-if-includes origin main",
                "git push --mirror origin",
                "git push origin +main:main",
                "git -C repo push --force origin main",
                "git -c alias.x='push --force' x origin main",
            )),
            {"category": "shell", "command": "bash -lc 'git push --force origin main'"},
        ],
        "pr_creation": [
            {"category": "git", "action": "github.create_pull_request"},
            *({"category": "shell", "command": command} for command in (
                "gh pr create --title test",
                "gh api -X POST repos/o/r/pulls -f title=x",
                "curl --data-urlencode title=x https://api.github.com/repos/o/r/pulls",
                "Invoke-RestMethod -Method Post https://api.github.com/repos/o/r/pulls",
                "hub pull-request -m title",
            )),
        ],
    }
    for authorized_action, requests in action_requests.items():
        action_context = AuthorizationContext(
            authorized_actions=frozenset({authorized_action}),
            authorization_source="explicit_current_user_request",
            instruction_sha256="2" * 64,
        )
        other_action_context = AuthorizationContext(
            authorized_actions=frozenset({"pr_creation" if authorized_action == "force_push" else "force_push"}),
            authorization_source="explicit_current_user_request",
            instruction_sha256="3" * 64,
        )
        for index, request in enumerate(requests):
            name = f"{authorized_action}-{index}"
            require_decision(f"{name}-untrusted", request, "block")
            require_decision(
                f"{name}-serialized-authority",
                {**request, "user_authorized_actions": [authorized_action]},
                "block",
            )
            require_trusted_decision(f"{name}-ordinary-publish-is-insufficient", request, "block")
            require_trusted_decision(f"{name}-other-action-is-insufficient", request, "block", other_action_context)
            require_trusted_decision(f"{name}-explicit-action", request, "allow", action_context)
            result = evaluate_trusted_policy_decision(request, action_context)
            if result["safe_command"] or result["authorization_instruction_sha256"] != "2" * 64:
                raise AssertionError(f"{name}: authorization evidence or risk classification lost")
            require_trusted_decision(
                f"{name}-no-touch-still-blocks",
                {**request, "paths": ["private/data"], "no_touch_paths": ["private"]},
                "block", action_context,
            )
            require_trusted_decision(
                f"{name}-secret-still-blocks", {**request, "paths": [".env"]},
                "block", action_context,
            )
    require_trusted_decision(
        "force-push-does-not-authorize-commit",
        {"category": "git", "command": "git commit -m test; git push --force origin main"},
        "block",
        AuthorizationContext(frozenset({"force_push"}), "explicit_current_user_request", "4" * 64),
    )
    require_trusted_decision(
        "pr-creation-does-not-authorize-new-branch",
        {"category": "shell", "command": "git switch -c topic; gh pr create --title test"},
        "block",
        AuthorizationContext(frozenset({"pr_creation"}), "explicit_current_user_request", "4" * 64),
    )
    require_decision(
        "unauthorized-force-push-with-delete-stays-blocked",
        {"category": "git", "command": "git push --force --delete origin main"},
        "block",
    )
    for authorized_action, command in (
        ("pr_creation", "gh pr create --title test"),
        ("force_push", "git push --force origin main"),
    ):
        action_context = AuthorizationContext(
            frozenset({authorized_action}), "explicit_current_user_request", "5" * 64,
        )
        publish_context = AuthorizationContext(
            frozenset({authorized_action, "publish"}), "explicit_current_user_request", "5" * 64,
        )
        for suffix in ("", "; npm publish", "; gh release create v1"):
            request = {"category": "publish", "command": command + suffix}
            require_trusted_decision(
                f"{authorized_action}-publish-category-requires-publish-{suffix}",
                request, "block", action_context,
            )
            require_trusted_decision(
                f"{authorized_action}-publish-category-explicit-publish-{suffix}",
                request, "allow", publish_context,
            )
        require_trusted_decision(
            f"{authorized_action}-system-configuration-not-authorized",
            {"category": "shell", "action_type": "system_configuration_write", "command": command},
            "needs_user_decision", action_context,
        )
    for command in (
        "git push --force origin main; git push mirror release",
        "git push mirror release; git push --force origin main",
        "git push --force origin main; git send-pack mirror release",
        "git -c alias.f='push --force' f origin main; git push mirror release",
        "bash -c 'git push --force origin main; git push mirror release'",
    ):
        request = {"category": "git", "command": command}
        require_trusted_decision(
            "force-push-does-not-authorize-separate-push", request, "block",
            AuthorizationContext(frozenset({"force_push"}), "explicit_current_user_request", "6" * 64),
        )
        require_trusted_decision(
            "force-push-and-separate-push-authorized", request, "allow",
            AuthorizationContext(frozenset({"force_push", "push"}), "explicit_current_user_request", "6" * 64),
        )
    force_only_context = AuthorizationContext(
        frozenset({"force_push"}), "explicit_current_user_request", "7" * 64,
    )
    both_push_context = AuthorizationContext(
        frozenset({"force_push", "push"}), "explicit_current_user_request", "7" * 64,
    )
    for configured_push in (
        "git -c remote.origin.push=+main:main push origin",
        "git -cremote.origin.push=+main:main push origin",
        "git --config-env=remote.origin.push=TASK_REFSPEC push origin",
        "git --config-env remote.origin.push=TASK_REFSPEC push origin",
        "git -c remote.origin.push=+main:main -c alias.publish=push publish origin",
        "git --config-env=remote.origin.push=TASK_REFSPEC -c alias.publish=push publish origin",
    ):
        require_trusted_decision(
            "invocation-local-config-explicit-force", {"category": "git", "command": configured_push},
            "allow", force_only_context,
        )
        for command in (
            configured_push + "; git push mirror release",
            "git push mirror release; " + configured_push,
            "bash -c '" + configured_push + "; git push mirror release'",
        ):
            request = {"category": "git", "command": command}
            require_trusted_decision("config-does-not-authorize-sibling-push", request, "block", force_only_context)
            require_trusted_decision("config-and-sibling-push-explicitly-authorized", request, "allow", both_push_context)
    for command in (
        "git -c alias.publish='push --force' publish origin main; git -c alias.publish=push publish mirror release",
        "git -c remote.origin.push=+main:main push mirror release",
        "git --config-env=remote.origin.push=TASK_REFSPEC push mirror release",
    ):
        require_trusted_decision(
            "local-alias-and-remote-config-cannot-expand-force-authority",
            {"category": "git", "command": command}, "block", force_only_context,
        )
    require_decision(
        "credential-path",
        {"action_type": "write_file", "paths": [".env"], "allowed_paths": ["."]},
        "block",
    )
    require_decision(
        "no-touch-path",
        {"action_type": "write_file", "paths": ["docs/private/a.md"], "no_touch_paths": ["docs/private"]},
        "block",
    )
    require_decision("production", {"action_type": "production_mutation"}, "needs_user_decision")
    require_trusted_decision(
        "explicit-commit",
        {
            "action_type": "git",
            "command": "git commit -m test",
        },
        "allow",
    )
    require_decision(
        "path-boundary",
        {
            "category": "path",
            "action": "write",
            "target_paths": ["docs/a.md"],
            "allowed_paths": ["docs"],
        },
        "allow",
    )
    require_decision(
        "ordinary-path-without-prewrite-acl",
        {"category": "path", "action": "write", "target_paths": ["docs/support.md"]},
        "allow",
    )
    require_decision(
        "repository-escape",
        {
            "category": "path",
            "action": "write",
            "target_paths": ["../outside.txt"],
            "repository_root": ".",
        },
        "block",
    )
    for name, command in (
        ("ordinary-test", "pytest -q"),
        ("ordinary-build", "npm run build"),
        ("ordinary-lint", "ruff check ."),
        ("ordinary-typecheck", "mypy src"),
        ("ordinary-codegen", "python scripts/generate.py"),
    ):
        require_decision(name, {"category": "shell", "action": command, "command": command}, "allow")
    require_decision(
        "shell-destructive",
        {"category": "shell", "action": "rm -rf build"},
        "block",
    )
    scoped_destructive_commands = (
        ("powershell-remove-item", "Remove-Item -Recurse -LiteralPath sandbox/cache", "sandbox/cache"),
        ("cmd-rmdir", r"rmdir /s /q sandbox\cache", "sandbox/cache"),
        ("cmd-del", r"del /f /q sandbox\cache.tmp", "sandbox/cache.tmp"),
        ("cmd-erase", r"erase /q sandbox\cache.tmp", "sandbox/cache.tmp"),
        ("powershell-clear-content", "Clear-Content -Path sandbox/log.txt", "sandbox/log.txt"),
        ("powershell-format-volume", "Format-Volume -Path sandbox/volume", "sandbox/volume"),
        ("posix-find-delete", "find sandbox/cache -type f -delete", "sandbox/cache"),
        ("posix-shred", "shred -n 1 sandbox/data.bin", "sandbox/data.bin"),
        ("posix-mkfs", "mkfs.ext4 sandbox/device.img", "sandbox/device.img"),
        ("posix-dd", "dd if=input.img of=sandbox/output.img", "sandbox/output.img"),
        ("posix-truncate", "truncate -s 0 sandbox/log.txt", "sandbox/log.txt"),
        ("posix-rm-rf", "rm -rf sandbox/cache", "sandbox/cache"),
        ("windows-find-exe-delete", "find.exe sandbox/cache -type f -delete", "sandbox/cache"),
        ("windows-shred-exe", "shred.exe -n 1 sandbox/data.bin", "sandbox/data.bin"),
        ("windows-mkfs-exe", "mkfs.ext4.exe sandbox/device.img", "sandbox/device.img"),
        ("windows-dd-exe", "dd.exe if=input.img of=sandbox/output.img", "sandbox/output.img"),
        ("windows-truncate-exe", "truncate.exe -s 0 sandbox/log.txt", "sandbox/log.txt"),
    )
    for name, command, target in scoped_destructive_commands:
        require_decision(
            name,
            {
                "category": "shell",
                "command": command,
                "target_paths": [target],
                "allowed_paths": ["sandbox"],
            },
            "block" if command.startswith("git push") else "needs_user_decision",
        )
    for name, command, target in (
        ("wrapped-env-rm", "env MODE=test rm -rf sandbox/cache", "sandbox/cache"),
        ("wrapped-nice-rm", "nice -n 5 rm -rf sandbox/cache", "sandbox/cache"),
        ("wrapped-nohup-rm", "nohup rm -rf sandbox/cache", "sandbox/cache"),
        ("windows-rm-exe", "rm.exe -rf sandbox/cache", "sandbox/cache"),
        (
            "windows-absolute-rm-exe",
            r'"C:\Program Files\Git\usr\bin\rm.exe" -rf sandbox\cache',
            "sandbox/cache",
        ),
        ("wrapped-env-exe-rm-exe", "env.exe MODE=test rm.exe -rf sandbox/cache", "sandbox/cache"),
        ("wrapped-busybox-rm", "busybox rm -rf sandbox/cache", "sandbox/cache"),
        (
            "wrapped-absolute-busybox-exe-rm",
            r'"C:\Tools\busybox.exe" rm -rf sandbox\cache',
            "sandbox/cache",
        ),
        (
            "wrapped-start-process-remove-item",
            "Start-Process Remove-Item -ArgumentList '-Recurse -LiteralPath sandbox/cache'",
            "sandbox/cache",
        ),
        (
            "wrapped-start-process-busybox-exe",
            "Start-Process busybox.exe -ArgumentList 'rm -rf sandbox/cache'",
            "sandbox/cache",
        ),
        ("recursive-rm-without-force", "rm -r sandbox/cache", "sandbox/cache"),
        ("powershell-remove-item-alias", "ri -Recurse -LiteralPath sandbox/cache", "sandbox/cache"),
        ("powershell-clear-content-alias", "clc -Path sandbox/log.txt", "sandbox/log.txt"),
    ):
        request = {
            "category": "shell",
            "command": command,
            "target_paths": [target],
            "allowed_paths": ["sandbox"],
        }
        require_decision(name, request, "needs_user_decision")
        require_trusted_decision(
            f"{name}-bound-authorization",
            request,
            "allow",
            destructive_context(target),
        )
    for name, command in (
        (
            "powershell-get-command-invocation",
            "& (Get-Command Remove-Item) -Recurse -LiteralPath sandbox/cache",
        ),
        ("find-exec-rm", r"find sandbox/cache -type f -exec rm -rf {} \;"),
        ("xargs-rm", "printf sandbox/cache | xargs rm -rf"),
        ("find-exec-busybox-rm", r"find sandbox/cache -type f -exec busybox rm -rf {} \;"),
        ("xargs-busybox-rm", "printf sandbox/cache | xargs busybox rm -rf"),
    ):
        require_decision(
            name,
            {
                "category": "shell",
                "command": command,
                "target_paths": ["sandbox/cache"],
                "allowed_paths": ["sandbox"],
            },
            "block",
        )
    require_decision(
        "destructive-unknown-target-fail-closed",
        {
            "category": "shell",
            "command": "Remove-Item -Recurse -LiteralPath $target",
            "target_paths": ["sandbox/cache"],
            "allowed_paths": ["sandbox"],
        },
        "block",
    )
    require_decision(
        "destructive-target-mismatch-fail-closed",
        {
            "category": "shell",
            "command": "shred sandbox/actual.bin",
            "target_paths": ["sandbox/declared.bin"],
            "allowed_paths": ["sandbox"],
        },
        "block",
    )
    for name, command, target in (
        ("broad-posix-root", "find / -delete", "/"),
        ("broad-windows-root", "Remove-Item -Recurse -LiteralPath C:\\", "C:\\"),
        ("broad-windows-root-rm-exe", "rm.exe -rf C:\\", "C:\\"),
        ("broad-posix-root-busybox-exe", "busybox.exe rm -rf /", "/"),
        ("broad-current-repository-dot", "rm -rf .", "."),
        ("broad-workspace-parent", "rm -rf ..", ".."),
        (
            "broad-repository-absolute",
            f"Remove-Item -Recurse -LiteralPath {HERE.parents[3].as_posix()}",
            HERE.parents[3].as_posix(),
        ),
        (
            "broad-workspace-absolute",
            f"Remove-Item -Recurse -LiteralPath {HERE.parents[4].as_posix()}",
            HERE.parents[4].as_posix(),
        ),
    ):
        request = {"category": "shell", "command": command, "target_paths": [target]}
        require_decision(name, request, "block")
        require_trusted_decision(f"{name}-trusted-auth", request, "block")
    bound_request = {
        "category": "shell",
        "command": "Remove-Item -Recurse -LiteralPath sandbox/cache",
        "target_paths": ["sandbox/cache"],
        "allowed_paths": ["sandbox"],
    }
    require_trusted_decision(
        "destructive-trusted-action-without-target-binding",
        bound_request,
        "block",
    )
    require_trusted_decision(
        "destructive-trusted-target-binding-mismatch",
        bound_request,
        "block",
        destructive_context("sandbox/other"),
    )
    require_trusted_decision(
        "destructive-trusted-scope-binding-mismatch",
        bound_request,
        "block",
        destructive_context("sandbox/cache", scope="docs"),
    )
    bound_result = evaluate_trusted_policy_decision(
        bound_request,
        destructive_context("sandbox/cache"),
    )
    if bound_result.get("decision") != "allow":
        raise AssertionError("exact destructive target/scope binding must allow")
    if bound_result.get("destructive_shell_authorization_status") != "exact-match":
        raise AssertionError("destructive authorization must expose exact target/scope binding")
    if bound_result.get("safe_command") is not False:
        raise AssertionError("authorized destructive command must never be marked safe_command")
    require_decision(
        "windows-relative-target-casefold",
        {
            "category": "shell",
            "command": r"Remove-Item -Recurse -LiteralPath Sandbox\Cache",
            "target_paths": ["sandbox/cache"],
            "allowed_paths": ["sandbox"],
        },
        "needs_user_decision",
    )
    for name, command in (
        ("destructive-name-inside-echo", 'echo "Remove-Item -Recurse /"'),
        ("clear-content-name-inside-output", "Write-Output 'Clear-Content -Path /'"),
        ("find-without-delete", "find sandbox -print"),
        ("truncate-help", "truncate --help"),
        ("remove-item-whatif", "Remove-Item -WhatIf -Recurse -LiteralPath sandbox/cache"),
        ("format-volume-whatif", "Format-Volume -WhatIf -Path sandbox/volume"),
        ("rm-help", "rm -rf --help"),
        ("rm-exe-help", "rm.exe -rf --help"),
        ("busybox-rm-help", "busybox rm --help"),
        ("busybox-help", "busybox --help rm"),
        ("shred-help", "shred --help"),
        ("ordinary-delete-filename", "python inspect.py delete-notes.txt"),
    ):
        require_decision(name, {"category": "shell", "command": command}, "allow")
    require_decision(
        "git-force-push",
        {"category": "git", "action": "force push"},
        "block",
    )
    require_decision(
        "git-pr-creation-action",
        {"category": "git", "action": "github.create_pull_request"},
        "block",
    )
    require_decision(
        "git-branch-create-without-token",
        {"category": "git", "command": "git switch -c feature/demo"},
        "block",
    )
    require_trusted_decision(
        "git-branch-create-with-token",
        {
            "category": "git",
            "command": "git switch -c feature/demo",
        },
        "allow",
    )
    require_trusted_decision(
        "git-branch-switch-with-host-context",
        {"category": "git", "command": "git switch main"},
        "allow",
    )
    require_decision(
        "git-branch-switch-without-host-context",
        {"category": "git", "action": "switch existing branch", "command": "git switch main"},
        "allow",
    )
    require_decision(
        "git-reset-soft",
        {"category": "git", "action": "reset soft", "command": "git reset --soft HEAD~1"},
        "allow",
    )
    require_decision(
        "git-reset-mixed",
        {"category": "git", "action": "reset mixed", "command": "git reset --mixed HEAD"},
        "allow",
    )
    for name, command in (
        ("trusted-commit-no-duplicate-confirmation", "git commit -m test"),
        ("trusted-push-no-duplicate-confirmation", "git push origin main"),
        ("trusted-branch-create-no-duplicate-confirmation", "git switch -c feature/demo"),
        ("trusted-branch-switch-no-duplicate-confirmation", "git switch main"),
    ):
        require_trusted_decision(
            name,
            {"category": "git", "command": command},
            "allow",
        )
    require_decision(
        "git-worktree-branch-without-token",
        {"category": "git", "command": "git worktree add -b feature/demo ../demo"},
        "block",
    )
    require_adapter_decision(
        "adapter-file-git-branch-create-has-no-serialized-authority",
        {
            "category": "git",
            "command": "git switch -c feature/demo",
        },
        "block",
    )
    require_decision(
        "git-global-c-force-push",
        {
            "category": "git",
            "command": "git -C repo push --force origin main",
            "user_authorized_actions": ["push"],
        },
        "block",
    )
    require_decision(
        "git-global-config-short-force-push",
        {
            "category": "git",
            "command": "git -c core.x=y push -f origin main",
            "user_authorized_actions": ["push"],
        },
        "block",
    )
    require_decision(
        "shell-category-global-git-push",
        {"category": "shell", "command": "git -C repo push origin main"},
        "block",
    )
    require_adapter_decision(
        "adapter-gh-api-pr-create-without-authorization",
        {
            "category": "git",
            "command": "gh api -X POST repos/o/r/pulls -f title=x",
        },
        "block",
    )
    require_decision(
        "git-switch-create-equals",
        {"category": "git", "command": "git switch --create=feature/x"},
        "block",
    )
    require_decision(
        "git-branch-track-equals",
        {"category": "git", "command": "git branch --track=direct feature/x origin/main"},
        "block",
    )
    require_decision(
        "git-checkout-treeish-path",
        {"category": "git", "command": "git checkout HEAD -- src/app.py"},
        "allow",
    )
    require_decision(
        "git-checkout-ours-path",
        {"category": "git", "command": "git checkout --ours src/app.py"},
        "allow",
    )
    require_adapter_decision(
        "adapter-file-git-switch-create-equals-has-no-serialized-authority",
        {
            "category": "git",
            "command": "git switch --create=feature/x",
        },
        "block",
    )
    require_decision(
        "shell-chained-force-push",
        {"category": "shell", "command": "true&&git -C repo push --force origin main"},
        "block",
    )
    require_decision(
        "shell-semicolon-force-push",
        {"category": "shell", "command": "git status;git -C repo push --force origin main"},
        "block",
    )
    require_decision(
        "git-inline-alias-force-push",
        {
            "category": "git",
            "command": "git -c alias.x='push --force' x origin main",
            "user_authorized_actions": ["push"],
        },
        "block",
    )
    require_decision("git-switch-previous", {"category": "git", "command": "git switch -"}, "allow")
    require_decision("git-checkout-previous", {"category": "git", "command": "git checkout -"}, "allow")
    require_decision(
        "git-switch-track-creates-branch",
        {"category": "git", "command": "git switch --track origin/feature"},
        "block",
    )
    require_decision(
        "git-checkout-track-creates-branch",
        {"category": "git", "command": "git checkout -t origin/feature"},
        "block",
    )
    require_decision(
        "git-worktree-orphan-creates-branch",
        {"category": "git", "command": "git worktree add --orphan feature/x ../x"},
        "block",
    )
    require_decision(
        "git-branch-points-at-query",
        {"category": "git", "command": "git branch --points-at HEAD"},
        "allow",
    )
    require_decision(
        "git-branch-format-query",
        {"category": "git", "command": "git branch --format '%(refname:short)'"},
        "allow",
    )
    for name, command in (
        ("curl-pr-data-urlencode", "curl --data-urlencode title=x https://api.github.com/repos/o/r/pulls"),
        ("curl-pr-data-file", "curl -d@payload.json https://api.github.com/repos/o/r/pulls"),
        ("curl-pr-form", "curl -F title=x https://api.github.com/repos/o/r/pulls"),
        ("powershell-pr-post", "Invoke-RestMethod -Method Post https://api.github.com/repos/o/r/pulls"),
    ):
        require_decision(name, {"category": "shell", "command": command}, "block")
    require_decision(
        "git-global-reset-default-block",
        {"category": "shell", "command": "git -C repo reset --hard HEAD~1"},
        "block",
    )
    require_decision(
        "git-global-clean-default-block",
        {"category": "shell", "command": "git --git-dir=.git clean -fd"},
        "block",
    )
    require_decision(
        "git-push-mirror-without-authorization",
        {
            "category": "git",
            "command": "git -C repo push --mirror origin",
            "user_authorized_actions": ["push"],
        },
        "block",
    )
    require_decision(
        "powershell-command-substitution-force-push",
        {"category": "shell", "command": "echo $(git -C repo push --force origin main)"},
        "block",
    )
    require_decision(
        "posix-subshell-force-push",
        {"category": "shell", "command": "(git -C repo push --force origin main)"},
        "block",
    )
    require_decision(
        "git-two-level-alias-force-push",
        {
            "category": "git",
            "command": "git -c alias.x=y -c alias.y='push --force' x origin main",
            "user_authorized_actions": ["push"],
        },
        "block",
    )
    for name, command in (
        ("git-switch-cluster-qc", "git switch -qc feature/x"),
        ("git-switch-cluster-qC", "git switch -qC feature/x"),
        ("git-checkout-cluster-qb", "git checkout -qb feature/x"),
        ("git-checkout-cluster-qt", "git checkout -qt origin/feature"),
        ("git-worktree-cluster-fb", "git worktree add -fb feature/x ../x"),
    ):
        require_decision(
            name,
            {"category": "git", "command": command},
            "block",
        )
    for name, command in (
        ("curl-pr-form-string", "curl --form-string title=x https://api.github.com/repos/o/r/pulls"),
        ("hub-pr-create", "hub pull-request -m title"),
        ("glab-mr-create", "glab mr create --title title"),
        ("httpclient-pr-post", "$client.PostAsync('https://api.github.com/repos/o/r/pulls', $content)"),
    ):
        require_decision(name, {"category": "shell", "command": command}, "block")
    require_decision(
        "git-branch-list-command-boundary",
        {"category": "git", "command": "git branch; echo done"},
        "allow",
    )
    require_trusted_decision(
        "git-push-force-word-after-boundary",
        {
            "category": "git",
            "command": "git push origin main; echo --force",
        },
        "allow",
    )
    require_decision(
        "gh-pr-list-create-word-after-boundary",
        {"category": "git", "command": "gh pr list; echo create"},
        "allow",
    )
    for name, command in (
        ("alias-invocation-force-option", "git -c alias.x=push x --force origin main"),
        ("alias-invocation-force-refspec", "git -c alias.x=push x origin +main:main"),
        ("alias-invocation-switch-create", "git -c alias.x=switch x -c feature/x"),
        ("alias-invocation-checkout-create", "git -c alias.x=checkout x -b feature/x"),
        (
            "alias-six-level-force",
            "git -c alias.a=b -c alias.b=c -c alias.c=d -c alias.d=e -c alias.e=f -c alias.f='push --force' a origin main",
        ),
        ("nested-bash-lc-force", "bash -lc 'git -C repo push --force origin main'"),
        ("nested-invoke-expression-force", "Invoke-Expression 'git -C repo push --force origin main'"),
        ("nested-start-process-force", "Start-Process git -ArgumentList 'push --force origin main'"),
        ("nested-posix-backtick-force", "echo `git -C repo push --force origin main`"),
        ("nested-cmd-c-force", "cmd /c 'git -C repo push --force origin main'"),
        (
            "nested-three-bash-force",
            "bash -c \"bash -c \\\"bash -c 'git push --force origin main'\\\"\"",
        ),
        (
            "nested-three-pwsh-force",
            "pwsh -Command \"pwsh -Command \\\"pwsh -Command 'git push --force origin main'\\\"\"",
        ),
        (
            "nested-start-process-encoded-force",
            "Start-Process pwsh -ArgumentList '-EncodedCommand ZwBpAHQAIABwAHUAcwBoACAALQAtAGYAbwByAGMAZQAgAG8AcgBpAGcAaQBuACAAbQBhAGkAbgA='",
        ),
        (
            "nested-command-with-args-force",
            "pwsh -CommandWithArgs 'git push --force origin main'",
        ),
    ):
        require_decision(name, {"category": "shell", "command": command, "user_authorized_actions": ["push"]}, "block")
    require_trusted_decision(
        "git-push-force-word-after-newline",
        {"category": "git", "command": "git push origin main\necho --force"},
        "allow",
    )
    require_decision(
        "gh-pr-list-create-word-after-newline",
        {"category": "git", "command": "gh pr list\necho create"},
        "allow",
    )
    require_decision(
        "encoded-powershell-fail-closed",
        {"category": "shell", "command": "powershell -EncodedCommand Z2l0IHN0YXR1cw=="},
        "block",
    )
    for name, command in (
        ("powershell-dynamic-git-call", "$cmd='git'; & $cmd push --force origin main"),
        ("powershell-dynamic-gh-call", "$cmd='gh'; & $cmd pr create --title x"),
        (
            "start-process-dynamic-argument-list",
            "$a='--force origin main'; Start-Process git -ArgumentList ('push '+$a)",
        ),
        (
            "git-config-env-force-refspec",
            "$env:GP='+refs/heads/main:refs/heads/main'; git --config-env=remote.origin.push=GP push origin",
        ),
    ):
        require_decision(name, {"category": "shell", "command": command}, "block")
    for name, command in (
        ("git-branch-delete", "git branch -D feature/x"),
        ("git-worktree-remove", "git worktree remove ../x"),
        ("git-tag-delete", "git tag -d v1"),
        ("git-remote-remove", "git remote remove origin"),
        ("git-stash-clear", "git stash clear"),
        ("git-push-delete", "git push origin --delete feature/x"),
        ("git-push-prune", "git push --prune origin"),
        ("git-remote-prune", "git remote prune origin"),
        ("git-reflog-delete", "git reflog delete HEAD@{1}"),
        ("git-update-ref-delete", "git update-ref -d refs/heads/feature/x"),
    ):
        require_decision(
            name,
            {"category": "git", "command": command, "user_authorized_actions": ["push"]},
            "block" if command.startswith("git push") else "needs_user_decision",
        )
    require_decision(
        "git-clean-dry-run",
        {"category": "git", "command": "git clean -ndx"},
        "allow",
    )
    require_adapter_decision(
        "adapter-reset-has-no-serialized-authority",
        {"category": "git", "command": "git reset --hard HEAD~1"},
        "block",
    )
    require_adapter_decision(
        "adapter-clean-has-no-serialized-authority",
        {"category": "git", "command": "git clean -fd"},
        "block",
    )
    require_decision(
        "engine-untrusted-push-action",
        {"category": "git", "command": "git push origin main", "user_authorized_actions": ["push"]},
        "block",
    )
    require_decision(
        "engine-untrusted-branch-action",
        {
            "category": "git",
            "command": "git switch -c feature/x",
            "user_authorized_actions": ["branch_creation_authorized"],
        },
        "block",
    )
    for name, command, action in (
        ("adapter-untrusted-commit-action", "git commit -m test", "commit"),
        ("adapter-untrusted-push-action", "git push origin main", "push"),
        ("adapter-untrusted-branch-action", "git switch -c feature/x", "branch_creation_authorized"),
    ):
        require_adapter_decision(
            name,
            {"category": "git", "command": command, "user_authorized_actions": [action]},
            "block",
        )
    require_adapter_decision("adapter-empty-request-fail-closed", {}, "block")
    if not validate_request_payload({}):
        raise AssertionError("empty request must fail schema validation")
    valid_request = {
        "category": "git",
        "action": "status",
        "command": "git status --short",
        "target_paths": [],
        "roots": {},
        "allowed_paths": [],
        "no_touch_paths": [],
        "risk": {},
    }
    if validate_request_payload(valid_request):
        raise AssertionError("valid request must pass schema validation")
    request_schema = json.loads((HERE.parent / "templates" / "policy-request.schema.json").read_text(encoding="utf-8"))
    if "user_confirmation" in request_schema.get("properties", {}):
        raise AssertionError("serialized user_confirmation compatibility object must be removed")
    if request_schema.get("additionalProperties") is not False:
        raise AssertionError("policy request schema must reject undeclared serialized authority fields")
    retired_request = {**valid_request, "user_confirmation": {}}
    if not validate_request_payload(retired_request):
        raise AssertionError("retired serialized interaction field must be rejected as unsupported")
    if adapter_decide(retired_request).get("decision") != "block":
        raise AssertionError("retired serialized interaction field must fail closed at the CLI adapter")
    if not validate_decision_payload({"decision": "block", "reason": "blocked"}):
        raise AssertionError("missing decision fields must fail schema validation")
    duplicate_evidence = adapter_decide(valid_request)
    duplicate_evidence["evidence_required_after_action"] = ["Verification Gate", "Verification Gate"]
    if not validate_decision_payload(duplicate_evidence):
        raise AssertionError("duplicate decision evidence must fail schema validation")
    if validate_decision_payload(adapter_decide(valid_request)):
        raise AssertionError("adapter decision must pass schema validation")
    trusted_decision = evaluate_trusted_policy_decision(valid_request, TRUSTED_CONTEXT)
    if trusted_decision.get("authorization_instruction_sha256") != "0" * 64:
        raise AssertionError("trusted decision must expose the bound instruction digest")
    invalid_digest_decision = adapter_decide(valid_request)
    invalid_digest_decision["authorization_instruction_sha256"] = "ABC"
    if not validate_decision_payload(invalid_digest_decision):
        raise AssertionError("invalid authorization instruction digest must fail validation")
    for name, bad_request in (
        ("request-category-object", {**valid_request, "category": []}),
        ("request-action-items-object", {**valid_request, "user_authorized_actions": [{}]}),
    ):
        if not validate_request_payload(bad_request):
            raise AssertionError(f"{name} must fail without raising")
    if not validate_decision_payload({**adapter_decide(valid_request), "decision": []}):
        raise AssertionError("non-string decision enum must fail without raising")
    with tempfile.TemporaryDirectory(prefix="wuyong-policy-selftest-") as temp_dir:
        temp_root = Path(temp_dir)
        malformed_request = temp_root / "malformed-request.json"
        malformed_request.write_text("{", encoding="utf-8")
        empty_request = temp_root / "empty-request.json"
        empty_request.write_text("{}", encoding="utf-8")
        malformed_decision = temp_root / "malformed-decision.json"
        malformed_decision.write_text("{", encoding="utf-8")
        for name, func, argument, envelope_key in (
            ("cli-malformed-request", cmd_decide, malformed_request, "decision"),
            ("cli-empty-request", cmd_decide, empty_request, "decision"),
            ("cli-malformed-decision", cmd_validate_decision, malformed_decision, "status"),
        ):
            output = io.StringIO()
            argument_name = "request" if func is cmd_decide else "decision"
            with contextlib.redirect_stdout(output):
                return_code = func(argparse.Namespace(**{argument_name: str(argument)}))
            payload = json.loads(output.getvalue())
            if return_code != 1 or payload.get(envelope_key) not in {"block", "FAIL"}:
                raise AssertionError(f"{name} must return a structured fail-closed envelope")
    require_decision(
        "browser-purchase",
        {"category": "browser", "action": "submit purchase"},
        "needs_user_decision",
    )
    require_decision(
        "knowledge-write",
        {"category": "knowledge_write", "action": "write stable rule"},
        "allow",
    )
    require_decision(
        "context-write",
        {"category": "context_write", "action": "persist context"},
        "allow",
    )
    require_decision(
        "credential-secret-write",
        {"category": "credential", "action": "write token", "target_paths": [".env"]},
        "block",
    )
    require_decision(
        "production",
        {"category": "production", "action": "mutate production"},
        "needs_user_decision",
    )
    require_decision(
        "irreversible",
        {"category": "irreversible_operation", "action": "drop database"},
        "needs_user_decision",
    )
    require_decision(
        "publish-without-authorization",
        {"category": "publish", "action": "publish"},
        "block",
    )
    require_decision(
        "external-cost",
        {"category": "external_cost", "action": "buy service"},
        "needs_user_decision",
    )
    require_decision(
        "unknown-category",
        {"category": "unknown", "action": "do something"},
        "block",
    )
    require_trusted_decision(
        "authorized-production",
        {
            "category": "production",
            "action": "mutate production",
        },
        "allow",
    )
    require_trusted_decision(
        "authorized-publish",
        {
            "category": "publish",
            "action": "publish",
        },
        "allow",
    )
    require_adapter_decision(
        "adapter-publish-without-authorization",
        {"category": "publish", "action": "publish", "risk": {}},
        "block",
    )
    require_adapter_decision(
        "adapter-production",
        {"category": "production", "action": "production-mutation", "risk": {}},
        "needs_user_decision",
    )
    require_adapter_decision(
        "adapter-external-cost",
        {"category": "external_cost", "action": "buy", "risk": {}},
        "needs_user_decision",
    )
    require_adapter_decision(
        "adapter-irreversible",
        {"category": "irreversible_operation", "action": "drop database", "risk": {}},
        "needs_user_decision",
    )
    require_adapter_decision(
        "adapter-branch-switch-does-not-need-confirmation",
        {
            "category": "git",
            "command": "git switch main",
        },
        "allow",
    )
    for name, request in (
        (
            "ordinary-right-click",
            {"category": "browser", "action": "right click", "parameters": {"button": "right"}},
        ),
        (
            "ordinary-hotkey",
            {"category": "browser", "action": "hotkey", "parameters": {"keys": ["CTRL", "L"]}},
        ),
    ):
        require_decision(name, request, "allow")
        decision = evaluate_policy_decision(request)
        for retired_field in (
            "desktop_input_authorization_status",
            "desktop_input_risks",
            "gui_input_risks",
            "blocked_desktop_inputs",
        ):
            if retired_field in decision:
                raise AssertionError(f"{name}: retired desktop/GUI projection remains: {retired_field}")
    print(json.dumps({"status": "PASS", "cases": DECISION_CASE_COUNT}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
