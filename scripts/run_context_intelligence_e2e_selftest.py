#!/usr/bin/env python3
"""End-to-end selftest for context intelligence runtime integration."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
COMPRESSOR = ROOT / "scripts" / "context_observation_compressor.py"
RUNTIME = ROOT / "scripts" / "context_intelligence_runtime.py"
SHARED = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "shared_memory_tool.py"
MODULES = ROOT / "wuyong-task-wizard" / "internal-modules"
PLAN = MODULES / "wuyong-context-budgeter" / "scripts" / "context_load_plan.py"
GATE = MODULES / "wuyong-evidence-guardian" / "scripts" / "evidence_compression_gate.py"
CORRECTION = MODULES / "wuyong-correction-memory" / "scripts" / "context_correction_proposal.py"
PLAYDOWN = MODULES / "wuyong-task-playdown" / "scripts" / "tool.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_command(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and result.returncode != 0:
        raise AssertionError(f"command failed: {args}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def load_playdown_tool():
    spec = importlib.util.spec_from_file_location("playdown_tool", PLAYDOWN)
    if spec is None or spec.loader is None:
        raise AssertionError("failed to load playdown tool module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compress(raw_path: Path, command: str, artifact_link: str, content_type: str = "", risk_level: str = "", event_log: Path | None = None) -> dict:
    args = [
        str(COMPRESSOR),
        "--command",
        command,
        "--input-file",
        str(raw_path),
        "--artifact-link",
        artifact_link,
        "--format",
        "json",
    ]
    if content_type:
        args.extend(["--content-type", content_type])
    if risk_level:
        args.extend(["--risk-level", risk_level])
    if event_log:
        args.extend(["--event-log", str(event_log)])
    result = run_command(args)
    return json.loads(result.stdout)


def add_item(task_root: Path, item: dict) -> dict:
    result = run_command([
        str(SHARED),
        "add-item",
        "--task-context-root",
        str(task_root),
        "--item-json",
        json.dumps(item, ensure_ascii=False),
    ])
    return json.loads(result.stdout)


def add_finding(task_root: Path, finding: dict) -> dict:
    result = run_command([
        str(SHARED),
        "add-finding",
        "--task-context-root",
        str(task_root),
        "--finding-json",
        json.dumps(finding, ensure_ascii=False),
    ])
    return json.loads(result.stdout)


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="context-intelligence-e2e-") as tmp:
        base = Path(tmp)
        task_root = base / "TASK_CONTEXT_ROOT"
        context_root = base / "CONTEXT_ROOT"
        artifact_root = base / "ARTIFACT_ROOT"
        implementation_root = base / "repo"
        knowledge_root = base / "KNOWLEDGE_ROOT"
        for path in (context_root, artifact_root, implementation_root, knowledge_root):
            path.mkdir(parents=True, exist_ok=True)

        init = run_command([str(SHARED), "init", "--task-context-root", str(task_root)])
        assert_true(json.loads(init.stdout)["status"] == "initialized", "shared-memory init failed")
        shared_root = task_root / "shared-memory"
        event_log = shared_root / "compression-events.jsonl"
        cases.append("shared-memory-init")

        npm_raw = artifact_root / "raw-output" / "npm-install.txt"
        npm_raw.parent.mkdir(parents=True, exist_ok=True)
        npm_raw.write_text(
            "added 42 packages, and audited 42 packages in 1s\nfound 0 vulnerabilities\n",
            encoding="utf-8",
        )
        npm_json = compress(
            npm_raw,
            "npm install",
            str(npm_raw),
            content_type="terminal_output",
            risk_level="low",
            event_log=event_log,
        )
        assert_true(npm_json["risk_level"] == "low", "npm output should be low risk")
        assert_true(npm_json["artifact_link"] == str(npm_raw), "compressed output missing artifact_link")
        add_item(
            task_root,
            {
                "item_id": "ctx-npm",
                "task_id": "123456",
                "run_id": "run-e2e",
                "agent_id": "main",
                "source_type": "command",
                "content_type": npm_json["content_type"],
                "risk_level": npm_json["risk_level"],
                "summary": npm_json["summary"],
                "evidence_refs": npm_json["evidence_refs"],
                "artifact_link": npm_json["artifact_link"],
                "source_reference": npm_json["source_reference"],
                "hash": "hash-npm",
                "dedupe_key": "npm-install",
                "recall_policy": "HOT",
                "raw_payload": "RAW_NPM_PAYLOAD_MUST_NOT_APPEAR",
            },
        )
        cases.append("low-risk-compressed-and-shared")

        diff_marker = "DO_NOT_COPY_FULL_HIGH_RISK_BODY"
        diff_raw = artifact_root / "raw-output" / "review.diff"
        diff_raw.write_text(
            "\n".join(
                [
                    "diff --git a/app.py b/app.py",
                    "--- a/app.py",
                    "+++ b/app.py",
                    "@@ -1,3 +1,4 @@",
                    "+ password = 'not-real-fixture'",
                    f"+ {diff_marker}",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        diff_json = compress(
            diff_raw,
            "git diff -- app.py",
            str(diff_raw),
            content_type="diff_patch",
            risk_level="high",
            event_log=event_log,
        )
        diff_payload = json.dumps(diff_json, ensure_ascii=False)
        assert_true(diff_json["status"] in {"indexed_without_compression", "preserved_due_to_risk"}, "diff should be indexed")
        assert_true(diff_json["recall_required"] is True, "diff should require recall")
        assert_true(diff_marker not in diff_payload, "high-risk raw diff body leaked into JSON output")
        add_item(
            task_root,
            {
                "item_id": "ctx-diff",
                "task_id": "123456",
                "run_id": "run-e2e",
                "agent_id": "agent-review",
                "source_type": "diff",
                "content_type": diff_json["content_type"],
                "risk_level": diff_json["risk_level"],
                "summary": diff_json["summary"],
                "evidence_refs": diff_json["evidence_refs"],
                "artifact_link": diff_json["artifact_link"],
                "source_reference": diff_json["source_reference"],
                "hash": "hash-diff",
                "dedupe_key": "review-diff",
                "recall_policy": "COLD",
            },
        )
        duplicate = add_item(
            task_root,
            {
                "item_id": "ctx-diff-duplicate",
                "task_id": "123456",
                "run_id": "run-e2e",
                "agent_id": "agent-review-2",
                "source_type": "diff",
                "content_type": "diff_patch",
                "risk_level": "high",
                "summary": "duplicate diff index",
                "evidence_refs": [{"artifact_link": str(diff_raw), "source_reference": "agent-review-2"}],
                "artifact_link": str(diff_raw),
                "source_reference": "agent-review-2",
                "hash": "hash-diff-duplicate",
                "dedupe_key": "review-diff",
                "recall_policy": "COLD",
            },
        )
        assert_true(duplicate["status"] == "deduped", "same dedupe_key should be deduped")
        items = read_jsonl(shared_root / "context-items.jsonl")
        assert_true(len(items) == 2, "duplicate context item was written")
        diff_item = next(item for item in items if item["item_id"] == "ctx-diff")
        assert_true(len(diff_item["evidence_refs"]) >= 2, "dedupe did not merge evidence refs")
        cases.append("high-risk-indexed-and-deduped")

        add_finding(
            task_root,
            {
                "finding_id": "finding-low",
                "task_id": "123456",
                "run_id": "run-e2e",
                "agent_id": "agent-a",
                "dedupe_key": "npm-install",
                "risk_level": "low",
                "content_type": "terminal_output",
                "summary": "npm install context reused",
                "evidence_refs": [{"artifact_link": str(npm_raw)}],
                "raw_output": "RAW_FINDING_MUST_NOT_APPEAR",
            },
        )
        add_finding(
            task_root,
            {
                "finding_id": "finding-high",
                "task_id": "123456",
                "run_id": "run-e2e",
                "agent_id": "agent-b",
                "dedupe_key": "review-diff",
                "risk_level": "high",
                "content_type": "review_evidence",
                "summary": "Review finding must recall raw diff before final",
                "evidence_refs": [{"artifact_link": str(diff_raw), "source_reference": "git diff -- app.py"}],
                "conflict": "agent-b needs exact diff context before final judgment",
            },
        )
        cases.append("agent-findings-written")

        recall_result = run_command([
            str(SHARED),
            "add-recall-request",
            "--task-context-root",
            str(task_root),
            "--request-json",
            json.dumps(
                {
                    "request_id": "recall-diff",
                    "task_id": "123456",
                    "run_id": "run-e2e",
                    "agent_id": "agent-b",
                    "item_id": "ctx-diff",
                    "reason": "Need exact high-risk diff before final claim",
                    "artifact_link": str(diff_raw),
                    "status": "open",
                },
                ensure_ascii=False,
            ),
        ])
        assert_true(json.loads(recall_result.stdout)["status"] == "added", "recall request not written")
        cases.append("recall-request-written")

        run_command([str(SHARED), "build-hot", "--task-context-root", str(task_root)])
        run_command([str(SHARED), "build-cold-manifest", "--task-context-root", str(task_root)])
        hot_text = (shared_root / "hot.md").read_text(encoding="utf-8")
        assert_true("RAW_NPM_PAYLOAD_MUST_NOT_APPEAR" not in hot_text, "raw npm payload leaked into hot.md")
        assert_true(diff_marker not in hot_text, "raw diff leaked into hot.md")
        cold_manifest = json.loads((shared_root / "cold-manifest.json").read_text(encoding="utf-8"))
        assert_true("summary" not in cold_manifest["items"][0], "cold manifest should be index-only")
        cases.append("hot-cold-raw-boundary")

        plan = run_command([
            str(PLAN),
            "--task-context-root",
            str(task_root),
            "--profile",
            "codereview",
            "--format",
            "json",
        ])
        plan_json = json.loads(plan.stdout)
        forbidden_ids = {item["item_id"] for item in plan_json["forbidden_summary_items"]}
        assert_true("ctx-diff" in forbidden_ids, "context load plan did not mark diff forbidden")
        assert_true(plan_json["raw_evidence_loaded"] is False, "load plan must not load raw evidence")
        runtime_preflight = run_command([
            str(RUNTIME),
            "preflight",
            "--task-context-root",
            str(task_root),
            "--profile",
            "codereview",
            "--format",
            "json",
        ])
        preflight_json = json.loads(runtime_preflight.stdout)
        assert_true(preflight_json["shared_memory"]["pending_recall_requests"] == 1, "preflight recall count mismatch")
        cases.append("load-plan-and-preflight")

        task_plan = base / "TASK_PLAN.md"
        task_plan.write_text(
            """# TASK_PLAN

```json
{
  "plan_name": "context-intelligence-e2e",
  "execution_allowed": true,
  "tasks": [
    {
      "task_id": "T001",
      "title": "Review diff with shared context",
      "goal": "Review diff without re-reading known npm context",
      "pass_criteria": "Worker task receives context intelligence payload",
      "task_kind": "review"
    }
  ]
}
```
""",
            encoding="utf-8",
        )
        state = implementation_root / "playdown" / "serial_state.json"
        init_playdown = run_command([
            str(PLAYDOWN),
            "init",
            "--state",
            str(state),
            "--plan-name",
            "context-intelligence-e2e",
            "--implementation-root",
            str(implementation_root),
            "--context-root",
            str(context_root),
            "--knowledge-root",
            str(knowledge_root),
            "--artifact-root",
            str(artifact_root),
            "--task-context-root",
            str(task_root),
        ])
        init_payload = json.loads(init_playdown.stdout)
        assert_true(
            Path(init_payload["shared_memory_root"]).resolve() == shared_root.resolve(),
            "playdown did not persist shared-memory root",
        )
        run_command([str(PLAYDOWN), "ingest-task-plan", "--state", str(state), "--task-plan", str(task_plan)])
        dispatched = run_command([str(PLAYDOWN), "dispatch-worker-task", "--state", str(state), "--task-id", "T001"])
        dispatch_json = json.loads(dispatched.stdout)
        task_json = json.loads(Path(dispatch_json["task_json"]).read_text(encoding="utf-8"))
        assert_true(task_json["context_intelligence"]["status"] == "ready", "worker context intelligence not ready")
        assert_true(task_json["context_intelligence"]["profile"] == "codereview", "review task should select codereview profile")
        assert_true("npm-install" in task_json["context_intelligence"]["dedupe_keys"], "worker did not receive dedupe keys")
        prompt_text = Path(dispatch_json["worker_prompt"]).read_text(encoding="utf-8")
        assert_true("Context Intelligence" in prompt_text, "worker prompt missing context intelligence section")
        assert_true(diff_marker not in json.dumps(task_json, ensure_ascii=False), "raw diff leaked into worker task payload")
        cases.append("playdown-worker-dispatch-context-intelligence")

        playdown_tool = load_playdown_tool()
        fiction_profile = playdown_tool.context_profile_from_task({"title": "设计小说大纲", "goal": "写一章小说"})
        assert_true(fiction_profile != "novel-writing", "fiction task must not select retired novel-writing profile")
        assert_true(fiction_profile == "default", "fiction task should fall back to default context profile until external route is chosen")
        cases.append("fiction-task-does-not-select-retired-profile")

        failing_claims = base / "claims-fail.json"
        failing_claims.write_text(
            json.dumps(
                {
                    "claims": [
                        {
                            "claim_id": "claim-low",
                            "content_type": "terminal_output",
                            "risk_level": "low",
                            "evidence_refs": [{"artifact_link": str(npm_raw)}],
                        },
                        {
                            "claim_id": "claim-high-summary-only",
                            "content_type": "diff_patch",
                            "risk_level": "high",
                            "summary_only": True,
                            "evidence_refs": ["compressed summary only"],
                            "compression_status": "compressed",
                        },
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        failed_gate = run_command([str(GATE), "--claims-file", str(failing_claims), "--format", "json"], check=False)
        assert_true(failed_gate.returncode != 0, "summary-only high-risk claim should fail")
        failed_gate_json = json.loads(failed_gate.stdout)
        assert_true(failed_gate_json["summary_only_risk"], "gate did not report summary-only risk")

        passing_claims = base / "claims-pass.json"
        passing_claims.write_text(
            json.dumps(
                {
                    "claims": [
                        {
                            "claim_id": "claim-low",
                            "content_type": "terminal_output",
                            "risk_level": "low",
                            "evidence_refs": [{"artifact_link": str(npm_raw)}],
                        },
                        {
                            "claim_id": "claim-high-linked",
                            "claim_type": "code_review",
                            "content_type": "diff_patch",
                            "risk_level": "high",
                            "evidence_refs": [{"artifact_link": str(diff_raw), "source_reference": "git diff -- app.py"}],
                            "artifact_link": str(diff_raw),
                            "source_reference": "git diff -- app.py",
                            "diff_ref": "app.py",
                            "line_range": "1-4",
                            "trigger_condition": "password line was added",
                            "compression_status": "indexed_without_compression",
                        },
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        passed_gate = run_command([str(GATE), "--claims-file", str(passing_claims), "--format", "json"])
        assert_true(json.loads(passed_gate.stdout)["passed"] is True, "linked high-risk claim should pass")
        cases.append("evidence-compression-gate")

        agents_before = digest(ROOT / "AGENTS.md")
        skill_before = digest(ROOT / "wuyong-task-wizard" / "SKILL.md")
        correction = run_command([
            str(CORRECTION),
            "record",
            "--task-context-root",
            str(task_root),
            "--case",
            "这个不能压缩",
            "--message",
            "用户指出这个不能压缩，需要新增禁压规则 proposal。",
            "--task-id",
            "123456",
            "--run-id",
            "run-e2e",
            "--agent-id",
            "agent-b",
            "--source-reference",
            "git diff -- app.py",
            "--artifact-link",
            str(diff_raw),
            "--related-skill",
            "wuyong-evidence-guardian",
        ])
        correction_json = json.loads(correction.stdout)
        assert_true(correction_json["direct_agents_md_write"] is False, "correction helper must not edit AGENTS.md")
        assert_true(digest(ROOT / "AGENTS.md") == agents_before, "AGENTS.md changed unexpectedly")
        assert_true(digest(ROOT / "wuyong-task-wizard" / "SKILL.md") == skill_before, "SKILL.md changed unexpectedly")
        cases.append("correction-proposal-only")

        closeout = run_command([
            str(RUNTIME),
            "closeout",
            "--task-context-root",
            str(task_root),
            "--context-root",
            str(context_root),
            "--artifact-root",
            str(artifact_root),
            "--claims-file",
            str(passing_claims),
            "--format",
            "json",
        ])
        closeout_json = json.loads(closeout.stdout)
        assert_true(closeout_json["compression_summary"]["total"] >= 2, "closeout did not count compression events")
        assert_true(closeout_json["shared_memory_summary"]["dedupe_hit_count"] >= 1, "closeout did not count dedupe hits")
        assert_true(closeout_json["evidence_compression_gate"]["passed"] is True, "closeout gate should pass for linked claims")
        assert_true(closeout_json["completion_decision"]["decision"] == "partial", "open recall should make closeout partial")
        assert_true(closeout_json["raw_evidence_loaded"] is False, "closeout must not load raw evidence")
        assert_true(diff_marker not in json.dumps(closeout_json, ensure_ascii=False), "raw diff leaked into closeout")
        cases.append("runtime-closeout-summary")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
