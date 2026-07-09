#!/usr/bin/env python3
"""Selftest for evidence compression gate."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-evidence-guardian" / "scripts" / "evidence_compression_gate.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_gate(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), "--claims-file", str(path), "--format", "markdown"],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def write_claims(path: Path, claims: list[dict]) -> None:
    path.write_text(json.dumps(claims, ensure_ascii=False), encoding="utf-8")


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="evidence-gate-") as tmp:
        root = Path(tmp)

        summary_only = root / "summary-only.json"
        write_claims(
            summary_only,
            [
                {
                    "claim_id": "claim-high-summary",
                    "content_type": "diff_patch",
                    "risk_level": "high",
                    "status": "indexed_without_compression",
                    "summary_only": True,
                    "evidence_refs": ["compressed observation only"],
                }
            ],
        )
        result = run_gate(summary_only)
        assert_true(result.returncode != 0, "summary-only high risk claim should fail")
        assert_true("summary_only_risk" in result.stdout, "summary-only risk missing")
        cases.append("summary-only-high-risk-fails")

        passing = root / "passing.json"
        write_claims(
            passing,
            [
                {
                    "claim_id": "claim-low-link",
                    "content_type": "terminal_output",
                    "risk_level": "low",
                    "status": "compressed",
                    "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/npm.txt"}],
                    "artifact_link": "ARTIFACT_ROOT/run-1/npm.txt",
                },
                {
                    "claim_id": "claim-review-link",
                    "claim_type": "code_review",
                    "content_type": "diff_patch",
                    "risk_level": "high",
                    "status": "indexed_without_compression",
                    "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/diff.patch"}],
                    "artifact_link": "ARTIFACT_ROOT/run-1/diff.patch",
                    "diff_ref": "ARTIFACT_ROOT/run-1/diff.patch",
                    "line_range": "10-20",
                    "trigger_condition": "when save is called",
                },
            ],
        )
        passing_result = run_gate(passing)
        assert_true(passing_result.returncode == 0, f"raw evidence link should pass: {passing_result.stdout}")
        assert_true("* passed: true" in passing_result.stdout, "pass markdown missing")
        cases.append("raw-evidence-link-passes")

        forbidden = root / "forbidden.json"
        write_claims(
            forbidden,
            [
                {
                    "claim_id": "claim-forbidden-compressed",
                    "content_type": "business_rule",
                    "risk_level": "high",
                    "status": "compressed",
                    "evidence_refs": [{"artifact_link": "ARTIFACT_ROOT/run-1/rules.md"}],
                    "artifact_link": "ARTIFACT_ROOT/run-1/rules.md",
                }
            ],
        )
        forbidden_result = run_gate(forbidden)
        assert_true(forbidden_result.returncode != 0, "forbidden compressed claim should fail")
        assert_true("forbidden_compression_violation" in forbidden_result.stdout, "forbidden violation missing")
        cases.append("forbidden-compression-fails")

        missing = root / "missing.json"
        write_claims(
            missing,
            [
                {
                    "claim_id": "claim-missing-evidence",
                    "content_type": "terminal_output",
                    "risk_level": "low",
                    "status": "compressed",
                }
            ],
        )
        missing_result = run_gate(missing)
        assert_true(missing_result.returncode != 0, "missing evidence_refs should fail")
        assert_true("missing evidence_refs" in missing_result.stdout, "missing evidence problem absent")
        cases.append("missing-evidence-refs-fails")

        windows_path_no_line = root / "windows-path-no-line.json"
        write_claims(
            windows_path_no_line,
            [
                {
                    "claim_id": "claim-windows-path-no-line",
                    "claim_type": "code_review",
                    "content_type": "review_evidence",
                    "risk_level": "high",
                    "status": "indexed_without_compression",
                    "evidence_refs": [
                        {
                            "artifact_link": r"C:\tmp\context-review.txt",
                            "source_reference": r"C:\tmp\context-review.txt",
                        }
                    ],
                    "artifact_link": r"C:\tmp\context-review.txt",
                    "source_reference": r"C:\tmp\context-review.txt",
                    "trigger_condition": "when final review claim is made",
                }
            ],
        )
        windows_result = run_gate(windows_path_no_line)
        assert_true(windows_result.returncode != 0, "Windows drive colon should not count as line evidence")
        assert_true("code review claim needs diff/line/trigger condition" in windows_result.stdout, "Windows path false-positive guard missing")
        cases.append("windows-path-colon-not-line-evidence")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
