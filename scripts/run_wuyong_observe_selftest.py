#!/usr/bin/env python3
"""Selftest for explicit wuyong_observe wrapper."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent / "wuyong_observe.py"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_wrapper(
    args: list[str],
    *,
    artifact_root: Path,
    context_root: Path,
    observation_id: str,
    wrapper_args: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    wrapper_args = wrapper_args or []
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--task",
            "123456",
            "--run-id",
            "run-selftest",
            "--artifact-root",
            str(artifact_root),
            "--context-root",
            str(context_root),
            "--observation-id",
            observation_id,
            *wrapper_args,
            "--",
            *args,
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run_selftest() -> dict:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="wuyong-observe-") as tmp:
        root = Path(tmp)
        artifact_root = root / "artifact"
        context_root = root / "context"
        artifact_root.mkdir()
        context_root.mkdir()

        success = run_wrapper(
            [sys.executable, "-c", "print('ok')"],
            artifact_root=artifact_root,
            context_root=context_root,
            observation_id="success",
        )
        assert_true(success.returncode == 0, "success command exit code not preserved")
        assert_true("# Context Observation" in success.stdout, "compressed observation missing")
        assert_true("artifact_link:" in success.stdout, "artifact link missing from stdout")
        assert_true((artifact_root / "raw-output" / "success.txt").exists(), "combined raw artifact missing")
        assert_true((context_root / "observations" / "success.md").exists(), "context observation markdown missing")
        assert_true((context_root / "observations" / "success.metadata.json").exists(), "context observation metadata missing")
        assert_true(
            "raw output omitted from context" in (context_root / "observations" / "success.md").read_text(encoding="utf-8"),
            "not_needed context observation should omit raw body",
        )
        cases.append("success-command")

        failure = run_wrapper(
            [
                sys.executable,
                "-c",
                "import sys; print('bad stdout'); print('Traceback (most recent call last):', file=sys.stderr); print('RuntimeError: bad stderr', file=sys.stderr); sys.exit(7)",
            ],
            artifact_root=artifact_root,
            context_root=context_root,
            observation_id="failure",
        )
        assert_true(failure.returncode == 7, "failure exit code not preserved")
        assert_true("[full output:" in failure.stderr, "failure full output hint missing")
        assert_true("RuntimeError: bad stderr" in failure.stdout, "compressed failure output lost error")
        assert_true("full_output_hint:" in failure.stdout, "compressed output missing full output hint")
        assert_true("RuntimeError: bad stderr" in (artifact_root / "raw-output" / "failure.stderr.txt").read_text(encoding="utf-8"), "stderr artifact missing")
        cases.append("failure-command-exit-code-preserved")

        secret = run_wrapper(
            [sys.executable, "-c", "print('password=fake_fixture_password token=fake_fixture_token')"],
            artifact_root=artifact_root,
            context_root=context_root,
            observation_id="secret",
        )
        assert_true(secret.returncode == 0, "secret command should succeed")
        assert_true("fake_fixture_password" not in secret.stdout, "password leaked in compressed output")
        assert_true("fake_fixture_token" not in secret.stdout, "token leaked in compressed output")
        assert_true("fake_fixture_password" not in (artifact_root / "raw-output" / "secret.txt").read_text(encoding="utf-8"), "password leaked in artifact")
        secret_metadata = json.loads((context_root / "observations" / "secret.metadata.json").read_text(encoding="utf-8"))
        assert_true(secret_metadata["secret_redaction_applied"] is True, "secret redaction metadata missing")
        assert_true(
            secret_metadata["raw_artifact_integrity"] in {"redacted", "truncated_and_redacted"},
            "redacted artifact integrity missing",
        )
        assert_true(
            secret_metadata["full_output_recovery_status"] in {"linked_redacted", "linked_truncated_redacted"},
            "redacted recovery status missing",
        )
        cases.append("secret-redaction")

        big = run_wrapper(
            [
                sys.executable,
                "-c",
                "for i in range(90): print(f'raw-marker-line-{i:04d} ' + 'x'*80)",
            ],
            artifact_root=artifact_root,
            context_root=context_root,
            observation_id="big",
        )
        assert_true(big.returncode == 0, "big output command should preserve zero exit")
        assert_true("compression_status: blocked" in big.stdout, "uncovered big output should block context sync")
        assert_true("raw-marker-line-0040" not in big.stdout, "raw giant body leaked into compressed stdout")
        cases.append("no-raw-body-in-compressed-output")

        capped = run_wrapper(
            [
                sys.executable,
                "-c",
                "for i in range(80): print(f'cap-marker-line-{i:04d} ' + 'y'*80)",
            ],
            artifact_root=artifact_root,
            context_root=context_root,
            observation_id="capped",
            wrapper_args=["--max-capture-bytes", "512", "--max-compressed-input-bytes", "256"],
        )
        assert_true(capped.returncode == 0, "capped output command should succeed")
        capped_artifact = (artifact_root / "raw-output" / "capped.txt").read_text(encoding="utf-8", errors="replace")
        capped_markdown = (context_root / "observations" / "capped.md").read_text(encoding="utf-8")
        capped_metadata = json.loads((context_root / "observations" / "capped.metadata.json").read_text(encoding="utf-8"))
        assert_true(len(capped_artifact.encode("utf-8")) <= 512, "capture cap was not enforced")
        assert_true("cap-marker-line-0040" not in capped.stdout, "capped raw body leaked into stdout")
        assert_true(capped_metadata["combined_truncated"] is True, "combined truncation metadata missing")
        assert_true(capped_metadata["raw_artifact_complete"] is False, "truncated artifact cannot be complete")
        assert_true(capped_metadata["raw_artifact_integrity"] == "truncated", "truncated artifact integrity missing")
        assert_true(
            capped_metadata["full_output_recovery_status"] == "linked_truncated",
            "truncated recovery status missing",
        )
        assert_true("[full output:" not in capped_markdown, "truncated artifact mislabeled as full output")
        assert_true("[captured output:" in capped_markdown, "truncated artifact should use captured output label")
        cases.append("capture-cap-metadata")

        timeout = run_wrapper(
            [sys.executable, "-c", "import time; print('before sleep'); time.sleep(3)"],
            artifact_root=artifact_root,
            context_root=context_root,
            observation_id="timeout",
            wrapper_args=["--timeout-seconds", "0.2"],
        )
        assert_true(timeout.returncode == 124, "timeout should return wrapper timeout code")
        timeout_metadata = json.loads((context_root / "observations" / "timeout.metadata.json").read_text(encoding="utf-8"))
        assert_true(timeout_metadata["exit_code"] == 124, "timeout metadata exit code missing")
        assert_true(timeout_metadata["termination_signal_sent"], "timeout termination signal missing")
        assert_true(timeout_metadata["termination_wait_status"] != "not_needed", "timeout wait status missing")
        assert_true(timeout_metadata["residual_process_risk"] in {"none", "low", "possible_residual_process", "unknown"}, "timeout residual risk missing")
        cases.append("timeout-metadata")

        ledger_path = context_root / "runtime-output-ledger.jsonl"
        assert_true(ledger_path.exists(), "event log was not written")
        events = read_jsonl(ledger_path)
        assert_true(any(event.get("type") == "wuyong_observe" for event in events), "wuyong observe event missing")
        assert_true(any(event.get("exit_code") == 7 for event in events), "failure exit code missing from event")
        assert_true(any(event.get("context_observation_path", "").endswith("success.md") for event in events), "context observation path missing from event")
        assert_true(any(event.get("capture_overflow") is True for event in events), "capture overflow metadata missing")
        assert_true(any(event.get("compressed_input_truncated") is True for event in events), "compressed input truncation metadata missing")
        assert_true(any(event.get("raw_artifact_complete") is False for event in events), "raw artifact completeness metadata missing")
        assert_true(any(event.get("raw_artifact_integrity") == "truncated" for event in events), "truncated integrity missing from event")
        assert_true(any(event.get("full_output_recovery_status") == "linked_truncated" for event in events), "truncated recovery missing from event")
        assert_true(any(event.get("timed_out") is True and event.get("exit_code") == 124 for event in events), "timeout metadata missing from event")
        assert_true(
            any((event.get("full_output_recovery") or {}).get("full_output_hint") for event in events),
            "full output hint missing from event recovery metadata",
        )
        serialized_events = json.dumps(events, ensure_ascii=False)
        assert_true("raw-marker-line-0040" not in serialized_events, "event log leaked raw body")
        assert_true("fake_fixture_token" not in serialized_events, "event log leaked secret")
        cases.append("event-log-written")

        manifest_path = artifact_root / "artifact-manifest.jsonl"
        assert_true(manifest_path.exists(), "artifact manifest missing")
        manifest_records = read_jsonl(manifest_path)
        assert_true(len(manifest_records) >= 6, "artifact manifest should record wrapper runs")
        assert_true(any(record.get("tee_mode") == "stream-to-artifact" for record in manifest_records), "tee mode missing from artifact manifest")
        assert_true(any(record.get("capture_overflow") is True for record in manifest_records), "capture overflow missing from manifest")
        assert_true(any(record.get("raw_artifact_complete") is False for record in manifest_records), "raw artifact complete metadata missing from manifest")
        assert_true(any(record.get("full_output_recovery_status") == "linked_truncated" for record in manifest_records), "recovery status missing from manifest")
        cases.append("artifact-manifest-written")

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
