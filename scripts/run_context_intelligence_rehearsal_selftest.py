#!/usr/bin/env python3
"""Rehearsal selftest for context intelligence release readiness.

This is a small offline rehearsal of the runtime flow. It uses real repository
diff/source paths as high-risk evidence, but stores raw bodies only inside a
temporary ARTIFACT_ROOT.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
COMPRESSOR = ROOT / "scripts" / "context_observation_compressor.py"
RUNTIME = ROOT / "scripts" / "context_intelligence_runtime.py"
SHARED = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-context" / "scripts" / "shared_memory_tool.py"
MODULES = ROOT / "wuyong-task-wizard" / "internal-modules"
PLAN = MODULES / "wuyong-context-budgeter" / "scripts" / "context_load_plan.py"
GATE = MODULES / "wuyong-evidence-guardian" / "scripts" / "evidence_compression_gate.py"
CORRECTION = MODULES / "wuyong-correction-memory" / "scripts" / "context_correction_proposal.py"

SCOPE_FILES = [
    "scripts/context_intelligence_runtime.py",
    "scripts/context_observation_compressor.py",
    "wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py",
    "wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/context_load_plan.py",
    "wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/scripts/evidence_compression_gate.py",
    "wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/context_correction_proposal.py",
    "wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/tool.py",
    "docs/context-intelligence-runtime.md",
]


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_python(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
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


def run_raw(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        args,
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


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def compress(
    raw_path: Path,
    *,
    command: str,
    artifact_link: str,
    content_type: str,
    risk_level: str,
    event_log: Path,
) -> dict[str, Any]:
    result = run_python(
        [
            str(COMPRESSOR),
            "--command",
            command,
            "--input-file",
            str(raw_path),
            "--artifact-link",
            artifact_link,
            "--content-type",
            content_type,
            "--risk-level",
            risk_level,
            "--event-log",
            str(event_log),
            "--format",
            "json",
        ]
    )
    return json.loads(result.stdout)


def add_item(task_root: Path, item: dict[str, Any]) -> dict[str, Any]:
    result = run_python(
        [
            str(SHARED),
            "add-item",
            "--task-context-root",
            str(task_root),
            "--item-json",
            json.dumps(item, ensure_ascii=False),
        ]
    )
    return json.loads(result.stdout)


def add_finding(task_root: Path, finding: dict[str, Any]) -> dict[str, Any]:
    result = run_python(
        [
            str(SHARED),
            "add-finding",
            "--task-context-root",
            str(task_root),
            "--finding-json",
            json.dumps(finding, ensure_ascii=False),
        ]
    )
    return json.loads(result.stdout)


def add_recall_request(task_root: Path, request: dict[str, Any]) -> dict[str, Any]:
    result = run_python(
        [
            str(SHARED),
            "add-recall-request",
            "--task-context-root",
            str(task_root),
            "--request-json",
            json.dumps(request, ensure_ascii=False),
        ]
    )
    return json.loads(result.stdout)


def write_report(path: Path, data: dict[str, Any]) -> None:
    path.write_text(
        "\n".join(
            [
                "# Context Intelligence Rehearsal Report",
                "",
                f"- status: {data['status']}",
                f"- scope_files: {json.dumps(SCOPE_FILES, ensure_ascii=False)}",
                f"- preflight_profile: {data['preflight_profile']}",
                f"- context_items: {data['context_items']}",
                f"- agent_findings: {data['agent_findings']}",
                f"- evidence_gate_failed: {str(data['evidence_gate_failed']).lower()}",
                f"- evidence_gate_passed: {str(data['evidence_gate_passed']).lower()}",
                f"- closeout_decision: {data['closeout_decision']}",
                f"- raw_evidence_loaded: {str(data['raw_evidence_loaded']).lower()}",
                "",
                "Raw bodies stayed in ARTIFACT_ROOT. Shared memory contains summaries, indexes, links, hashes, and metadata only.",
                "",
            ]
        ),
        encoding="utf-8",
    )


def run_selftest() -> dict[str, Any]:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="context-intelligence-rehearsal-") as tmp:
        base = Path(tmp)
        task_root = base / "TASK_CONTEXT_ROOT"
        context_root = base / "CONTEXT_ROOT"
        artifact_root = base / "ARTIFACT_ROOT"
        context_root.mkdir(parents=True)
        artifact_root.mkdir(parents=True)

        init = run_python([str(SHARED), "init", "--task-context-root", str(task_root)])
        assert_true(json.loads(init.stdout)["status"] == "initialized", "shared-memory init failed")
        shared_root = task_root / "shared-memory"
        event_log = shared_root / "compression-events.jsonl"
        cases.append("shared-memory-initialized")

        preflight = run_python(
            [
                str(RUNTIME),
                "preflight",
                "--task-context-root",
                str(task_root),
                "--profile",
                "codereview",
                "--format",
                "json",
            ]
        )
        preflight_json = json.loads(preflight.stdout)
        assert_true(preflight_json["status"] == "ready", "preflight did not become ready")
        assert_true(preflight_json["raw_evidence_loaded"] is False, "preflight must not load raw evidence")
        cases.append("preflight-generated")

        low_raw = artifact_root / "raw-output" / "npm-install.txt"
        low_raw.parent.mkdir(parents=True, exist_ok=True)
        low_raw.write_text(
            "\n".join(
                ["added 42 packages, and audited 42 packages in 1s"]
                + [f"npm timing idealTree:{idx} Completed in {idx}ms" for idx in range(40)]
                + ["found 0 vulnerabilities"]
            )
            + "\n",
            encoding="utf-8",
        )
        low_obs = compress(
            low_raw,
            command="npm install",
            artifact_link=str(low_raw),
            content_type="terminal_output",
            risk_level="low",
            event_log=event_log,
        )
        assert_true(low_obs["status"] == "compressed", "low risk command output should be compressed")
        assert_true(low_obs["artifact_link"] == str(low_raw), "low risk compressed output lost artifact_link")
        add_item(
            task_root,
            {
                "item_id": "ctx-rehearsal-compile",
                "task_id": "777101",
                "run_id": "run-rehearsal",
                "agent_id": "main",
                "source_type": "command",
                "content_type": low_obs["content_type"],
                "risk_level": low_obs["risk_level"],
                "summary": low_obs["summary"],
                "evidence_refs": low_obs["evidence_refs"],
                "artifact_link": low_obs["artifact_link"],
                "source_reference": "npm install rehearsal fixture",
                "hash": "hash-rehearsal-compile",
                "dedupe_key": "rehearsal:py-compile-scope",
                "recall_policy": "HOT",
                "raw_output": "RAW_LOW_OUTPUT_MUST_NOT_APPEAR_IN_SHARED_MEMORY",
            },
        )
        cases.append("low-risk-observation-compressed")

        diff_result = run_raw(["git", "diff", "--", *SCOPE_FILES])
        diff_raw = artifact_root / "raw-output" / "context-intelligence.diff"
        diff_body = diff_result.stdout or "diff --git a/example b/example\n@@ -1 +1 @@\n-old\n+new\n"
        diff_raw.write_text(diff_body, encoding="utf-8")
        diff_obs = compress(
            diff_raw,
            command="git diff -- context intelligence scope",
            artifact_link=str(diff_raw),
            content_type="diff_patch",
            risk_level="high",
            event_log=event_log,
        )
        diff_payload = json.dumps(diff_obs, ensure_ascii=False)
        assert_true(diff_obs["status"] in {"indexed_without_compression", "preserved_due_to_risk"}, "diff should be indexed")
        assert_true(diff_obs["recall_required"] is True, "diff should require recall")
        assert_true(diff_body[:120] not in diff_payload, "raw diff body leaked into high-risk JSON")
        add_item(
            task_root,
            {
                "item_id": "ctx-rehearsal-diff",
                "task_id": "777101",
                "run_id": "run-rehearsal",
                "agent_id": "agent-a",
                "source_type": "diff",
                "content_type": diff_obs["content_type"],
                "risk_level": diff_obs["risk_level"],
                "summary": diff_obs["summary"],
                "evidence_refs": [{"artifact_link": str(diff_raw), "source_reference": "git diff -- context intelligence scope"}],
                "artifact_link": diff_obs["artifact_link"],
                "source_reference": "git diff -- context intelligence scope",
                "hash": "hash-rehearsal-diff",
                "dedupe_key": "rehearsal:context-intelligence-diff",
                "recall_policy": "COLD",
            },
        )
        cases.append("high-risk-diff-indexed")

        review_raw = artifact_root / "raw-output" / "review-evidence.md"
        review_raw.write_text(
            "\n".join(
                [
                    "# Review Evidence",
                    "",
                    "- scripts/context_observation_compressor.py: high-risk content must stay indexed.",
                    "- wuyong-task-context/scripts/shared_memory_tool.py: dedupe must merge evidence_refs and links.",
                    "- wuyong-evidence-guardian/scripts/evidence_compression_gate.py: summary-only high-risk claim must fail.",
                    "- docs/context-intelligence-runtime.md: closeout wording must show partial/blocked/completed reason.",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        review_obs = compress(
            review_raw,
            command="review context intelligence evidence",
            artifact_link=str(review_raw),
            content_type="review_evidence",
            risk_level="high",
            event_log=event_log,
        )
        assert_true(review_obs["status"] in {"indexed_without_compression", "preserved_due_to_risk"}, "review evidence should be indexed")
        assert_true(review_obs["recall_required"] is True, "review evidence should require recall")
        add_item(
            task_root,
            {
                "item_id": "ctx-rehearsal-review",
                "task_id": "777101",
                "run_id": "run-rehearsal",
                "agent_id": "agent-c",
                "source_type": "review",
                "content_type": review_obs["content_type"],
                "risk_level": review_obs["risk_level"],
                "summary": review_obs["summary"],
                "evidence_refs": [{"artifact_link": str(review_raw), "source_reference": "rehearsal review evidence"}],
                "artifact_link": review_obs["artifact_link"],
                "source_reference": "rehearsal review evidence",
                "hash": "hash-rehearsal-review",
                "dedupe_key": "rehearsal:review-evidence",
                "recall_policy": "WARM",
            },
        )
        duplicate = add_item(
            task_root,
            {
                "item_id": "ctx-rehearsal-review-duplicate",
                "task_id": "777101",
                "run_id": "run-rehearsal",
                "agent_id": "agent-b",
                "source_type": "review",
                "content_type": "review_evidence",
                "risk_level": "high",
                "summary": "duplicate review evidence from another agent",
                "evidence_refs": [{"artifact_link": str(review_raw), "source_reference": "agent-b duplicate review check"}],
                "artifact_link": str(review_raw),
                "source_reference": "agent-b duplicate review check",
                "hash": "hash-rehearsal-review-duplicate",
                "dedupe_key": "rehearsal:review-evidence",
                "recall_policy": "WARM",
            },
        )
        assert_true(duplicate["status"] == "deduped", "duplicate review evidence should be deduped")
        cases.append("high-risk-review-evidence-indexed")

        add_finding(
            task_root,
            {
                "finding_id": "finding-agent-a-compressor",
                "task_id": "777101",
                "run_id": "run-rehearsal",
                "agent_id": "agent-a",
                "dedupe_key": "rehearsal:context-intelligence-diff",
                "content_type": "diff_patch",
                "risk_level": "high",
                "summary": "compressor produced index-only high-risk diff observation",
                "evidence_refs": [{"artifact_link": str(diff_raw), "source_reference": "git diff -- context intelligence scope"}],
            },
        )
        add_finding(
            task_root,
            {
                "finding_id": "finding-agent-b-shared-memory",
                "task_id": "777101",
                "run_id": "run-rehearsal",
                "agent_id": "agent-b",
                "dedupe_key": "rehearsal:review-evidence",
                "content_type": "review_evidence",
                "risk_level": "high",
                "summary": "shared-memory should expose merged evidence refs without copying raw review evidence",
                "evidence_refs": [{"artifact_link": str(review_raw), "source_reference": "agent-b shared-memory check"}],
                "conflict": "requires raw recall before final code-review claim",
            },
        )
        add_finding(
            task_root,
            {
                "finding_id": "finding-agent-c-gate-closeout",
                "task_id": "777101",
                "run_id": "run-rehearsal",
                "agent_id": "agent-c",
                "dedupe_key": "rehearsal:py-compile-scope",
                "content_type": "terminal_output",
                "risk_level": "low",
                "summary": "low-risk compile observation can be summarized with artifact link",
                "evidence_refs": [{"artifact_link": str(low_raw), "source_reference": "npm install rehearsal fixture"}],
            },
        )
        cases.append("agent-findings-simulated")

        add_recall_request(
            task_root,
            {
                "request_id": "recall-rehearsal-diff",
                "task_id": "777101",
                "run_id": "run-rehearsal",
                "agent_id": "agent-a",
                "item_id": "ctx-rehearsal-diff",
                "content_type": "diff_patch",
                "risk_level": "high",
                "reason": "diff_patch 是审查证据，最终判断具体代码风险前必须读取 ARTIFACT_ROOT 原文。",
                "artifact_link": str(diff_raw),
                "source_reference": "git diff -- context intelligence scope",
                "status": "open",
            },
        )
        cases.append("recall-request-written")

        run_python([str(SHARED), "build-hot", "--task-context-root", str(task_root)])
        run_python([str(SHARED), "build-cold-manifest", "--task-context-root", str(task_root)])
        hot_text = (shared_root / "hot.md").read_text(encoding="utf-8")
        assert_true(len(hot_text) < 2000, "hot.md is too verbose for startup context")
        assert_true("RAW_LOW_OUTPUT_MUST_NOT_APPEAR_IN_SHARED_MEMORY" not in hot_text, "raw payload leaked into hot.md")
        assert_true(diff_body[:80] not in hot_text, "raw diff leaked into hot.md")
        assert_true("artifact=" in hot_text or "_No HOT context._" not in hot_text, "hot.md lacks artifact link")
        items = read_jsonl(shared_root / "context-items.jsonl")
        review_item = next(item for item in items if item["item_id"] == "ctx-rehearsal-review")
        assert_true(len(review_item["evidence_refs"]) >= 2, "dedupe did not merge context item evidence_refs")
        evidence_links = read_jsonl(shared_root / "evidence-links.jsonl")
        review_links = [link for link in evidence_links if link.get("item_id") == "ctx-rehearsal-review"]
        assert_true(len(review_links) >= 2, "dedupe did not merge evidence-links.jsonl refs")
        cases.append("shared-memory-quality-checked")

        plan = json.loads(
            run_python(
                [
                    str(PLAN),
                    "--task-context-root",
                    str(task_root),
                    "--profile",
                    "codereview",
                    "--format",
                    "json",
                ]
            ).stdout
        )
        forbidden_ids = {item["item_id"] for item in plan["forbidden_summary_items"]}
        recall_ids = {item["item_id"] for item in plan["recall_required_before_final"]}
        assert_true("ctx-rehearsal-diff" in forbidden_ids, "load plan did not forbid diff summary")
        assert_true("ctx-rehearsal-review" in forbidden_ids, "load plan did not forbid review evidence summary")
        assert_true("ctx-rehearsal-diff" in recall_ids, "load plan did not require diff recall")
        assert_true(plan["raw_evidence_loaded"] is False, "load plan must not load raw evidence")
        cases.append("load-plan-useful")

        failing_claims = context_root / "claims-fail.json"
        failing_claims.write_text(
            json.dumps(
                {
                    "claims": [
                        {
                            "claim_id": "claim-summary-only-review",
                            "claim_type": "code_review",
                            "content_type": "review_evidence",
                            "risk_level": "high",
                            "summary_only": True,
                            "evidence_refs": ["shared-memory hot summary"],
                            "compression_status": "compressed",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        failed_gate = run_python([str(GATE), "--claims-file", str(failing_claims), "--format", "json"], check=False)
        assert_true(failed_gate.returncode != 0, "summary-only high-risk claim should fail gate")
        failed_gate_json = json.loads(failed_gate.stdout)
        assert_true(failed_gate_json["summary_only_risk"], "gate did not report summary-only high-risk claim")
        assert_true(failed_gate_json["affected_claims"] == ["claim-summary-only-review"], "gate affected claims unclear")

        passing_claims = context_root / "claims-pass.json"
        passing_claims.write_text(
            json.dumps(
                {
                    "claims": [
                        {
                            "claim_id": "claim-linked-review",
                            "claim_type": "code_review",
                            "content_type": "review_evidence",
                            "risk_level": "high",
                            "artifact_link": str(review_raw),
                            "source_reference": "rehearsal review evidence",
                            "evidence_refs": [{"artifact_link": str(review_raw), "source_reference": "rehearsal review evidence"}],
                            "diff_ref": "context intelligence scope",
                            "line_range": "review-evidence.md:1",
                            "trigger_condition": "high-risk review claim is being made",
                            "compression_status": "indexed_without_compression",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        passed_gate_json = json.loads(run_python([str(GATE), "--claims-file", str(passing_claims), "--format", "json"]).stdout)
        assert_true(passed_gate_json["passed"] is True, "linked high-risk claim should pass gate")
        cases.append("evidence-gate-fail-and-pass")

        agents_before = digest(ROOT / "AGENTS.md")
        skill_before = digest(ROOT / "wuyong-task-wizard" / "SKILL.md")
        correction_json = json.loads(
            run_python(
                [
                    str(CORRECTION),
                    "record",
                    "--task-context-root",
                    str(task_root),
                    "--case",
                    "这个不能压缩",
                    "--message",
                    "真实演练中确认 review_evidence 不能压缩，只能保留索引和原文链接。",
                    "--task-id",
                    "777101",
                    "--run-id",
                    "run-rehearsal",
                    "--agent-id",
                    "agent-c",
                    "--source-reference",
                    "rehearsal review evidence",
                    "--artifact-link",
                    str(review_raw),
                    "--related-skill",
                    "wuyong-evidence-guardian",
                ]
            ).stdout
        )
        assert_true(correction_json["direct_agents_md_write"] is False, "correction must be proposal-only")
        assert_true(digest(ROOT / "AGENTS.md") == agents_before, "AGENTS.md changed during correction proposal")
        assert_true(digest(ROOT / "wuyong-task-wizard" / "SKILL.md") == skill_before, "SKILL.md changed during correction proposal")
        cases.append("correction-proposal-only")

        closeout = json.loads(
            run_python(
                [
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
                ]
            ).stdout
        )
        assert_true(closeout["evidence_compression_gate"]["passed"] is True, "closeout should pass linked high-risk claim")
        assert_true(closeout["shared_memory_summary"]["dedupe_hit_count"] >= 1, "closeout should report dedupe hit")
        assert_true(closeout["shared_memory_summary"]["conflict_count"] >= 1, "closeout should report conflicts")
        assert_true(closeout["completion_decision"]["decision"] == "partial", "open recall should make closeout partial")
        assert_true("recall" in closeout["completion_decision"]["reason"].lower(), "closeout partial reason should mention recall")
        assert_true(closeout["raw_evidence_loaded"] is False, "closeout must not load raw evidence")
        cases.append("closeout-decision-actionable")

        report_data = {
            "status": "PASS",
            "preflight_profile": preflight_json["profile"],
            "context_items": len(items),
            "agent_findings": len(read_jsonl(shared_root / "agent-findings.jsonl")),
            "evidence_gate_failed": failed_gate.returncode != 0,
            "evidence_gate_passed": passed_gate_json["passed"],
            "closeout_decision": closeout["completion_decision"]["decision"],
            "raw_evidence_loaded": closeout["raw_evidence_loaded"],
        }
        report_path = context_root / "rehearsal-report.md"
        write_report(report_path, report_data)
        assert_true(report_path.exists(), "rehearsal report was not written")
        assert_true(str(artifact_root) not in hot_text or "artifact=" in hot_text, "hot.md should expose links, not bodies")
        assert_true(not any((ROOT / name).exists() for name in ("TASK_CONTEXT_ROOT", "CONTEXT_ROOT", "ARTIFACT_ROOT")), "rehearsal polluted repository root")
        cases.append("rehearsal-report-written")

    return {"status": "PASS", "checked_cases": cases, "scope_files": SCOPE_FILES}


def main() -> int:
    print(json.dumps(run_selftest(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
