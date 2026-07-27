#!/usr/bin/env python3
"""Selftest for wuyong-codereview target selection and command building."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-codereview" / "scripts" / "codex_review.py"


def load_module():
    spec = importlib.util.spec_from_file_location("codex_review", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def assert_true(condition: bool, message: str, problems: list[str]) -> None:
    if not condition:
        problems.append(message)


def run_selftest() -> list[str]:
    problems: list[str] = []
    mod = load_module()
    target = mod.select_target(mode="auto", branch="feature/x", dirty=True, base_ref=None, commit_ref="HEAD")
    assert_true(target.kind == "local", "dirty auto target should be local", problems)
    target = mod.select_target(
        mode="auto",
        branch="feature/x",
        dirty=False,
        base_ref=None,
        commit_ref="HEAD",
        pr_base_ref="origin/release",
        pr_url="https://example.invalid/pr/1",
    )
    assert_true(target.kind == "branch" and target.base_ref == "origin/release", "PR base should win in auto branch mode", problems)
    target = mod.select_target(mode="commit", branch="main", dirty=False, base_ref=None, commit_ref="abc123")
    assert_true(target.kind == "commit" and target.commit_ref == "abc123", "commit mode should use commit ref", problems)
    try:
        mod.select_target(mode="auto", branch="main", dirty=False, base_ref=None, commit_ref="HEAD")
    except mod.ReviewError:
        pass
    else:
        problems.append("clean main auto target should fail")
    command = mod.build_review_command("codex", mod.ReviewTarget(kind="branch", base_ref="origin/main"), yolo=False)
    assert_true(command == ["codex", "review", "--base", "origin/main"], f"safe branch command mismatch: {command}", problems)
    command = mod.build_review_command("codex", mod.ReviewTarget(kind="local"), yolo=True)
    assert_true(
        "--dangerously-bypass-approvals-and-sandbox" in command and "--uncommitted" in command,
        f"yolo local command mismatch: {command}",
        problems,
    )
    assert_true(mod.output_has_findings("Found [P1] issue"), "P1 finding should be classified", problems)
    assert_true(not mod.output_has_findings("no findings here"), "clean output should not be classified", problems)
    try:
        validate_review_bundle(mod, problems)
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        problems.append(f"review bundle selftest raised {type(exc).__name__}: {exc}")
    return problems


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def validate_review_bundle(mod, problems: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-review-bundle-") as raw:
        repo = Path(raw) / "repo"
        repo.mkdir()
        for args in (
            ["git", "init", "-q"],
            ["git", "config", "user.email", "selftest@example.invalid"],
            ["git", "config", "user.name", "Selftest"],
        ):
            completed = run(args, repo)
            if completed.returncode != 0:
                raise RuntimeError(completed.stderr)
        source = repo / "app.py"
        source.write_text("def value():\n    return 1\n", encoding="utf-8")
        for args in (
            ["git", "add", "app.py"],
            ["git", "commit", "-q", "-m", "baseline"],
        ):
            completed = run(args, repo)
            if completed.returncode != 0:
                raise RuntimeError(completed.stderr)
        source.write_text("def value():\n    return 2\n", encoding="utf-8")

        bundle = mod.load_review_bundle_module()
        task_diff = "a" * 64
        target = {"kind": "local"}
        evidence = bundle.build_diff_evidence(
            repo,
            target,
            authoritative_task_diff_sha256=task_diff,
        )
        assert_true(
            len(evidence["hunks"]) == 1,
            f"expected one real diff hunk, got {evidence['hunks']}",
            problems,
        )
        actual = evidence["hunks"][0]
        scope_session = "scope-review-bundle"
        package = {
            "review_target": target,
            "task_contract": {
                "scope_semantics_version": 2,
                "primary_goal": "Change returned value",
                "primary_output": "Verified value change",
                "in_scope": ["Return the requested value"],
                "out_of_scope": ["Do not add logging"],
                "acceptance": [
                    {
                        "id": "A1",
                        "criterion": "value returns 2",
                        "status": "pass",
                    }
                ],
            },
            "scope_audit": {
                "status": "in_scope",
                "scope_session_id": scope_session,
                "task_diff_sha256": task_diff,
                "actual_changed_files": ["app.py"],
                "claimed_changed_files": ["app.py"],
                "changed_file_claim_matches": True,
                "file_results": [
                    {
                        "file": "app.py",
                        "acceptance_id": "A1",
                        "status": "in_scope",
                        "reason": "initial_scope",
                    }
                ],
            },
            "verification_audit": {
                "completion_decision": "pass",
                "verification_context_sha256": "b" * 64,
                "scope_session_id": scope_session,
                "task_diff_sha256": task_diff,
                "acceptance_matrix": [
                    {
                        "id": "A1",
                        "status": "pass",
                        "command_ids": ["command-1"],
                        "evidence_ids": ["evidence-1"],
                    }
                ],
                "command_results": [
                    {"command_id": "command-1", "result": "pass"}
                ],
                "accepted_evidence": [
                    {
                        "evidence_id": "evidence-1",
                        "command_id": "command-1",
                    }
                ],
            },
            "semantic_diff_evidence": {
                "annotations": [
                    {
                        "file": actual["file"],
                        "hunk_id": actual["hunk_id"],
                        "marker": "mapped",
                        "acceptance_id": "A1",
                        "summary": "Changes only the requested return value",
                        "tags": [],
                        "review_source": "fresh_minimal_reviewer",
                    }
                ]
            },
            "global_review_options": {"full_required": True},
        }

        passing = bundle.run_review_bundle(
            package,
            repository_root=repo,
            global_review_result={"status": "pass"},
        )
        assert_true(
            passing["pass_eligible"]
            and passing["task_scope_helper_executed"]
            and passing["status"] == "pass",
            f"global pass + task pass should pass: {passing}",
            problems,
        )

        global_failure = bundle.run_review_bundle(
            package,
            repository_root=repo,
            global_review_result={"status": "fail"},
        )
        assert_true(
            not global_failure["pass_eligible"] and global_failure["status"] == "fail",
            "global fail + task pass must fail",
            problems,
        )

        task_failure_package = json.loads(json.dumps(package))
        task_failure_package["semantic_diff_evidence"]["annotations"][0]["tags"] = [
            "unrequested_behavior"
        ]
        task_failure = bundle.run_review_bundle(
            task_failure_package,
            repository_root=repo,
            global_review_result={"status": "pass"},
        )
        assert_true(
            not task_failure["pass_eligible"] and task_failure["status"] == "fail",
            "global pass + task fail must fail",
            problems,
        )

        inconclusive_package = json.loads(json.dumps(package))
        inconclusive_package.pop("verification_audit")
        inconclusive = bundle.run_review_bundle(
            inconclusive_package,
            repository_root=repo,
            global_review_result={"status": "pass"},
        )
        assert_true(
            not inconclusive["pass_eligible"]
            and inconclusive["status"] == "inconclusive",
            "global pass + task INCONCLUSIVE must not pass",
            problems,
        )

        missing_task = {
            "review_target": target,
            "scope_audit": package["scope_audit"],
            "global_review_options": {"high_risk": True},
        }
        missing_result = bundle.run_review_bundle(
            missing_task,
            repository_root=repo,
            global_review_result={"status": "pass"},
        )
        assert_true(
            not missing_result["pass_eligible"]
            and missing_result["status"] == "inconclusive",
            "high-risk review without Task/Scope inputs must not pass",
            problems,
        )

        package_path = repo / "review-package.json"
        package_path.write_text(json.dumps(package), encoding="utf-8")
        # Keep the bundle input outside the fixed target diff.
        run(["git", "add", "review-package.json"], repo)
        run(["git", "commit", "-q", "-m", "review input"], repo)
        source.write_text("def value():\n    return 2\n", encoding="utf-8")
        evidence = bundle.build_diff_evidence(
            repo,
            target,
            authoritative_task_diff_sha256=task_diff,
        )
        package["semantic_diff_evidence"]["annotations"][0].update(
            {
                "file": evidence["hunks"][0]["file"],
                "hunk_id": evidence["hunks"][0]["hunk_id"],
            }
        )
        package_path.write_text(json.dumps(package), encoding="utf-8")
        # Re-commit the input, then recreate only the product diff under review.
        run(["git", "add", "review-package.json"], repo)
        run(["git", "commit", "-q", "-m", "bind review input"], repo)
        source.write_text("def value():\n    return 2\n", encoding="utf-8")
        current = bundle.build_diff_evidence(
            repo,
            target,
            authoritative_task_diff_sha256=task_diff,
        )
        package["semantic_diff_evidence"]["annotations"][0].update(
            {
                "file": current["hunks"][0]["file"],
                "hunk_id": current["hunks"][0]["hunk_id"],
            }
        )
        external_package = Path(raw) / "review-package.json"
        external_package.write_text(json.dumps(package), encoding="utf-8")
        fake_codex = Path(raw) / "fake-codex"
        fake_codex.write_text(
            "#!/usr/bin/env python3\nprint('clean global review')\n",
            encoding="utf-8",
        )
        os.chmod(fake_codex, 0o755)
        completed = run(
            [
                sys.executable,
                str(MODULE_PATH),
                "--mode",
                "local",
                "--codex-bin",
                str(fake_codex),
                "--review-bundle-input",
                str(external_package),
                "--json",
            ],
            repo,
        )
        assert_true(
            completed.returncode == 0
            and '"task_scope_helper_executed": true' in completed.stdout
            and '"status": "PASS"' in completed.stdout,
            (
                "formal codex_review entry must execute Task/Scope and expose "
                f"combined exit status: rc={completed.returncode} "
                f"stdout={completed.stdout} stderr={completed.stderr}"
            ),
            problems,
        )


def main() -> int:
    problems = run_selftest()
    if problems:
        print("FAIL codereview selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS codereview selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
