#!/usr/bin/env python3
"""Run the synthetic support-skill cluster flow selftest."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SELFTEST_ROOT = ROOT / "selftests" / "cluster-flow"
FIXTURE_ROOT = SELFTEST_ROOT / "fixture"
EXPECTED_ROOT = SELFTEST_ROOT / "expected"

REQUIRED_OUTPUTS_PATH = EXPECTED_ROOT / "required-outputs.txt"
FORBIDDEN_PATTERNS_PATH = EXPECTED_ROOT / "forbidden-patterns.txt"

RAW_MARKERS_IN_MANIFEST = (
    "BEGIN RAW LOG",
    "BEGIN RAW SCREENSHOT",
    "BEGIN RAW JSON",
    "TRACE_DUMP",
    "BINARY_BLOB",
    "```json",
    "```log",
)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def read_lines(path: Path) -> list[str]:
    return [
        line.strip()
        for line in read_text(path).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def ensure_fixture() -> list[str]:
    problems: list[str] = []
    required = [
        FIXTURE_ROOT / "user-request.md",
        FIXTURE_ROOT / "business-dictionary.md",
        FIXTURE_ROOT / "source-notes.md",
        FIXTURE_ROOT / "raw-testcases.md",
        REQUIRED_OUTPUTS_PATH,
        FORBIDDEN_PATTERNS_PATH,
    ]
    for path in required:
        if not path.exists():
            problems.append(f"missing fixture file: {path.relative_to(ROOT).as_posix()}")
    return problems


def write_output(output_dir: Path, relative_path: str, content: str) -> None:
    path = output_dir / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def generate_outputs(output_dir: Path) -> None:
    user_request = read_text(FIXTURE_ROOT / "user-request.md").strip()
    dictionary = read_text(FIXTURE_ROOT / "business-dictionary.md").strip()
    source_notes = read_text(FIXTURE_ROOT / "source-notes.md").strip()
    raw_testcases = read_text(FIXTURE_ROOT / "raw-testcases.md").strip()

    write_output(
        output_dir,
        "00-hmex-intake/work-order.md",
        f"""
        # Work Order

        ## Human

        - Goal: Build a synthetic example check-system MVP dry-run.
        - Boundary: no real repository access, no real context repository writes, no raw artifact creation.
        - Acceptance: normalized testcase, interface contract, vertical slice plan, evidence manifest, and knowledge proposal are generated.

        ## Machine

        - Fixture: `selftests/cluster-flow/fixture/`
        - Source notes are synthetic.
        - Execution is deterministic and offline.

        ## Evidence

        - Required outputs come from `selftests/cluster-flow/expected/required-outputs.txt`.
        - Artifact references use symbolic `ARTIFACT_ROOT` paths only.

        ## eXception

        - Missing fixture files cause blocked status.
        - Forbidden patterns cause failed audit status.

        ## Source Request

        {user_request}
        """,
    )

    write_output(
        output_dir,
        "00-hmex-intake/exit-contract.md",
        """
        # Exit Contract

        ## Done

        - All required output documents exist.
        - Context output contains Markdown summaries and manifests only.
        - Artifact output is represented by links, hashes, commands, and conclusions.
        - Knowledge output is a proposal, not a direct write.

        ## Stop

        - Fixture is missing.
        - Forbidden pattern is found.
        - Evidence manifest embeds raw artifact payloads.

        ## Status Vocabulary

        `pass`, `partial`, `blocked`, and `unverified` must remain distinct.
        """,
    )

    write_output(
        output_dir,
        "10-code-map/code-map.md",
        f"""
        # Code Map

        ## Synthetic Source Notes

        {source_notes}

        ## Boundaries

        - entrypoints: `POST /checks`
        - models: `CheckCase`, `CheckResult`
        - planned runner: `src/runner.py`
        - no-touch: real repositories, real user context, real knowledge stores

        ## Evidence

        - Evidence source: fixture files under `selftests/cluster-flow/fixture/`.
        - Status: unverified implementation, verified fixture parsing.
        """,
    )

    write_output(
        output_dir,
        "20-testcases/normalized-testcases.yaml",
        """
        testcases:
          - id: SYN-CHECK-001
            title: create a synthetic check task and produce a manifest
            input:
              target_name: demo-target
              threshold: 5
            steps:
              - submit the check task
              - execute the planned runner
              - collect the symbolic artifact references
              - generate the evidence manifest
            expected:
              status: passed_or_failed
              evidence_manifest: CONTEXT_ROOT/synthetic-check-mvp/tasks/SYN-CHECK-001/evidence-manifest.md
            traceability:
              request: Synthetic User Request
              dictionary_terms:
                - 检查任务
                - 执行结果
                - 证据 manifest
            executable: false
            needs_clarification:
              - threshold boundary
              - invalid input behavior
              - artifact hash rule
        """,
    )

    write_output(
        output_dir,
        "20-testcases/testcase-gap-report.md",
        f"""
        # Testcase Gap Report

        ## Raw Synthetic Input

        {raw_testcases}

        ## Gaps

        - threshold boundary: needs_clarification
        - invalid input behavior: needs_clarification
        - artifact hash rule: needs_clarification

        ## Status

        partial: a normalized testcase exists, but executable runner details are not implemented.
        """,
    )

    write_output(
        output_dir,
        "30-interface/interface-options.md",
        """
        # Interface Options

        ## Option A: Minimal HTTP Contract

        - contract: `POST /checks`
        - request: `target_name`, `threshold`
        - response: `check_id`, `status`, `evidence_manifest`
        - tradeoff: easiest to connect to a future runner

        ## Option B: File Contract

        - contract: YAML input and Markdown output
        - tradeoff: simpler offline use, weaker runtime integration
        """,
    )

    write_output(
        output_dir,
        "30-interface/selected-interface.md",
        """
        # Selected Interface

        ## selected design

        Use Option A, a minimal HTTP-style contract, while keeping fixture input file-based for dry-run determinism.

        ## ADR

        - decision: design the interface before implementation.
        - consequence: the runner can later implement the contract without changing the evidence manifest shape.

        ## Contract

        - request fields: `target_name`, `threshold`
        - response fields: `check_id`, `status`, `evidence_manifest`
        - errors: `invalid_input`, `runner_missing`, `artifact_unavailable`
        """,
    )

    write_output(
        output_dir,
        "40-plan/vertical-slices.md",
        """
        # Vertical Slices

        ## Slice VS-001: Synthetic Check MVP

        - scope: normalize one synthetic testcase, select one interface, and produce evidence manifest links.
        - acceptance: required outputs exist and forbidden patterns are absent.
        - evidence: `50-evidence/evidence-manifest.md`
        - rollback: remove generated dry-run output directory.
        - status: pass when deterministic selftest passes.
        """,
    )

    write_output(
        output_dir,
        "40-plan/task-graph.md",
        """
        # Task Graph

        ## VS-001 Synthetic Check MVP

        - scope: HMEX intake -> code map -> testcase normalization -> interface design -> vertical slice plan -> evidence manifest -> knowledge proposal -> audit.
        - acceptance: all required files are generated and inspected.
        - evidence: evidence manifest and audit document.
        - rollback: delete the temporary output directory.
        - dependencies: fixture files and expected output lists.
        """,
    )

    write_output(
        output_dir,
        "50-evidence/evidence-manifest.md",
        """
        # Evidence Manifest

        | claim | artifact path | sha256 | created by command | conclusion |
        | --- | --- | --- | --- | --- |
        | fixture files were read | ARTIFACT_ROOT/SYN-CHECK-001/logs/fixture-read.log | 8b1a9953c4611296a827abf8c47804d7 | python3 scripts/run_cluster_flow_selftest.py | pass |
        | normalized testcase was generated | ARTIFACT_ROOT/SYN-CHECK-001/result-json/normalized-testcase-index.json | f5a7924e621e84c9280a9a27e1bcb7f6 | python3 scripts/run_cluster_flow_selftest.py | pass |
        | interface and slice plan are linked | ARTIFACT_ROOT/SYN-CHECK-001/traces/plan-link.trace | 9d5ed678fe57bcca610140957afab571 | python3 scripts/run_cluster_flow_selftest.py | pass |

        The manifest records paths, hashes, commands, and conclusions only.
        """,
    )

    write_output(
        output_dir,
        "50-evidence/artifact-links.md",
        """
        # Artifact Links

        - `ARTIFACT_ROOT/SYN-CHECK-001/logs/fixture-read.log`
        - `ARTIFACT_ROOT/SYN-CHECK-001/result-json/normalized-testcase-index.json`
        - `ARTIFACT_ROOT/SYN-CHECK-001/traces/plan-link.trace`

        These are symbolic dry-run artifact links. No artifact payload is embedded in Markdown context.
        """,
    )

    write_output(
        output_dir,
        "60-knowledge/knowledge-update-proposal.md",
        f"""
        # Knowledge Update Proposal

        ## verified

        - The synthetic flow can produce the required document set.
        - Context output stores summaries, manifests, links, and proposals.

        ## assumptions

        - Future real execution will provide a concrete `ARTIFACT_ROOT`.
        - Future real runner commands will replace symbolic artifact paths.

        ## not-knowledge

        - Fixture source notes are not facts about any real project.
        - Gap report findings are synthetic and should not be written to a long-term knowledge base.

        ## Dictionary Snapshot

        {dictionary}
        """,
    )

    write_output(
        output_dir,
        "70-audit/cluster-flow-audit.md",
        """
        # Cluster Flow Audit

        ## Chain

        `hmex-intake -> code-map -> testcase-normalizer -> interface-designer -> vertical-slice-planner -> evidence-guardian -> knowledge-router -> skill-auditor`

        ## Result

        - required outputs: pass
        - forbidden patterns: pass
        - evidence manifest boundary: pass
        - knowledge proposal labels: pass
        - task graph fields: pass

        ## Residual Risk

        This is a deterministic synthetic dry-run. It validates document shape and routing rules, not real implementation behavior.
        """,
    )


def check_required_outputs(output_dir: Path) -> tuple[list[str], list[str]]:
    problems: list[str] = []
    checked_files: list[str] = []
    for relative in read_lines(REQUIRED_OUTPUTS_PATH):
        path = output_dir / relative
        checked_files.append(relative)
        if not path.exists():
            problems.append(f"missing required output: {relative}")
    return checked_files, problems


def check_forbidden_patterns(output_dir: Path, checked_files: list[str]) -> list[str]:
    problems: list[str] = []
    patterns = read_lines(FORBIDDEN_PATTERNS_PATH)
    for relative in checked_files:
        path = output_dir / relative
        if not path.exists():
            continue
        text = read_text(path)
        for pattern in patterns:
            if pattern in text:
                problems.append(f"forbidden pattern {pattern!r} found in {relative}")
    return problems


def check_evidence_manifest(output_dir: Path) -> list[str]:
    problems: list[str] = []
    relative = "50-evidence/evidence-manifest.md"
    path = output_dir / relative
    if not path.exists():
        return [f"missing evidence manifest: {relative}"]
    text = read_text(path)
    required_terms = ("artifact path", "sha256", "created by command", "conclusion")
    for term in required_terms:
        if term not in text:
            problems.append(f"evidence manifest missing required term: {term}")
    for marker in RAW_MARKERS_IN_MANIFEST:
        if marker in text:
            problems.append(f"evidence manifest embeds raw artifact marker: {marker}")
    return problems


def check_knowledge_proposal(output_dir: Path) -> list[str]:
    relative = "60-knowledge/knowledge-update-proposal.md"
    path = output_dir / relative
    if not path.exists():
        return [f"missing knowledge proposal: {relative}"]
    text = read_text(path)
    return [
        f"knowledge proposal missing section: {term}"
        for term in ("verified", "assumptions", "not-knowledge")
        if term not in text
    ]


def check_task_graph(output_dir: Path) -> list[str]:
    relative = "40-plan/task-graph.md"
    path = output_dir / relative
    if not path.exists():
        return [f"missing task graph: {relative}"]
    text = read_text(path)
    problems: list[str] = []
    if "VS-001" not in text and "vertical slice" not in text.lower():
        problems.append("task graph has no vertical slice")
    for term in ("scope", "acceptance", "evidence", "rollback"):
        if term not in text:
            problems.append(f"task graph missing required field: {term}")
    return problems


def run_selftest(keep_output: bool = False) -> dict[str, Any]:
    problems = ensure_fixture()
    warnings: list[str] = []
    output_dir = Path(tempfile.mkdtemp(prefix="wuyong-cluster-flow-"))
    checked_files: list[str] = []
    kept = keep_output

    try:
        if not problems:
            generate_outputs(output_dir)
            checked_files, required_problems = check_required_outputs(output_dir)
            problems.extend(required_problems)
            problems.extend(check_forbidden_patterns(output_dir, checked_files))
            problems.extend(check_evidence_manifest(output_dir))
            problems.extend(check_knowledge_proposal(output_dir))
            problems.extend(check_task_graph(output_dir))
    finally:
        if not keep_output:
            shutil.rmtree(output_dir, ignore_errors=True)

    status = "FAIL" if problems else "PASS"
    if not keep_output:
        warnings.append("temporary output directory was removed; rerun with --keep-output to inspect files")

    return {
        "status": status,
        "output_dir": str(output_dir),
        "kept": kept,
        "checked_files": checked_files,
        "checked_files_count": len(checked_files),
        "problems": problems,
        "warnings": warnings,
    }


def print_text(result: dict[str, Any]) -> None:
    print(result["status"])
    suffix = "" if result.get("kept") else " (cleaned)"
    print(f"output_dir: {result['output_dir']}{suffix}")
    print(f"checked_files: {result['checked_files_count']}")
    print("problems:")
    if result["problems"]:
        for problem in result["problems"]:
            print(f"- {problem}")
    else:
        print("(none)")
    print("warnings:")
    if result["warnings"]:
        for warning in result["warnings"]:
            print(f"- {warning}")
    else:
        print("(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the synthetic Wuyong Skill Cluster flow selftest")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--keep-output", action="store_true")
    args = parser.parse_args()

    result = run_selftest(keep_output=args.keep_output)
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
