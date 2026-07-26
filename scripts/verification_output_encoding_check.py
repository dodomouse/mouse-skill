#!/usr/bin/env python3
"""Regression checks for strict UTF-8/host-codepage verification output decoding."""

from __future__ import annotations

import importlib.util
import locale
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RUNTIME = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-runtime-foundation"
    / "assets"
    / "runtime"
)


def load_runner():
    sys.path.insert(0, str(RUNTIME))
    spec = importlib.util.spec_from_file_location(
        "trusted_command_runner_encoding_check",
        RUNTIME / "trusted_command_runner.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load trusted_command_runner")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def run_case(runner, raw: bytes, expected_text: str) -> dict:
    context = runner.verification_context_sha256(
        {
            "acceptance_criteria": [
                {"id": "encoding", "command_ids": ["encoding"], "evidence_ids": ["encoding-output"]}
            ],
            "changed_files": [],
            "allowed_paths": ["."],
            "repository_root": str(ROOT),
        }
    )
    code = f"import sys;sys.stdout.buffer.write({raw!r})"
    with tempfile.TemporaryDirectory(prefix="verification-encoding-") as temporary:
        result = runner.run_trusted_command(
            verification_context_sha256_value=context,
            command_id="encoding",
            command=[sys.executable, "-c", code],
            cwd=ROOT,
            evidence_root=Path(temporary),
            evidence_id="encoding-output",
            oracle={"type": "output_contains", "all": [expected_text]},
        )
        return dict(result.command_result)


def main() -> int:
    runner = load_runner()
    host_encoding = locale.getpreferredencoding(False)
    gbk_compatible = host_encoding.lower().replace("-", "") in {"gbk", "cp936", "ms936"}
    if gbk_compatible:
        positive = run_case(runner, "通过".encode("gbk"), "通过")
        if positive.get("oracle_status") != "pass":
            raise AssertionError(f"host-codepage output must pass: {positive}")
        if positive.get("output_encoding") not in {"gbk", "cp936"}:
            raise AssertionError(f"host-codepage encoding must be recorded: {positive}")

    undecodable = run_case(runner, b"\x81", "never")
    if undecodable.get("oracle_status") != "unverified":
        raise AssertionError(f"undecodable output must remain unverified: {undecodable}")
    if undecodable.get("output_encoding") != "undetermined":
        raise AssertionError(f"undecodable output encoding must be explicit: {undecodable}")

    print("PASS verification output encoding check")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
