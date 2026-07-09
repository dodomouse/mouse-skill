#!/usr/bin/env python3
"""Explicit command observation wrapper.

This wrapper runs only when invoked directly by the user or a policy-approved
caller. It captures stdout/stderr, stores redacted raw streams under
ARTIFACT_ROOT, prints a compressed observation to stdout, writes a metadata-only
event log, and returns the wrapped command's exit code.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import context_observation_compressor as compressor

DEFAULT_TIMEOUT_SECONDS = 0.0
DEFAULT_MAX_CAPTURE_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_COMPRESSED_INPUT_BYTES = 1024 * 1024


def sanitize_observation_id(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip()).strip("-._")
    return (slug or f"observation-{int(time.time())}")[:96]


def command_display(command_argv: list[str]) -> str:
    return compressor.redact_sensitive(" ".join(shlex.quote(part) for part in command_argv))


def decode_stream(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a command and emit a compressed observation.")
    parser.add_argument("--task", default="", help="Optional 6-digit task number")
    parser.add_argument("--run-id", default="", help="Optional run id")
    parser.add_argument("--artifact-root", default="")
    parser.add_argument("--context-root", default="")
    parser.add_argument("--event-log", default="", help="Metadata-only JSONL event log path")
    parser.add_argument("--observation-id", default="")
    parser.add_argument("--rules-file", default="")
    parser.add_argument("--threshold", type=int, default=compressor.DEFAULT_THRESHOLD)
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Kill the wrapped command after this many seconds; 0 disables timeout",
    )
    parser.add_argument(
        "--max-capture-bytes",
        type=int,
        default=DEFAULT_MAX_CAPTURE_BYTES,
        help="Maximum redacted bytes to write per raw-output artifact stream",
    )
    parser.add_argument(
        "--max-compressed-input-bytes",
        type=int,
        default=DEFAULT_MAX_COMPRESSED_INPUT_BYTES,
        help="Maximum redacted bytes retained in memory for compression input",
    )
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Command argv after --")
    return parser


def run_disabled_passthrough(command_argv: list[str]) -> int:
    if not command_argv:
        print("wuyong_observe: missing command after --", file=sys.stderr)
        return 2
    return subprocess.call(command_argv)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@dataclass
class StreamStats:
    bytes_seen: int = 0
    bytes_written: int = 0
    truncated: bool = False


@dataclass
class TeeState:
    combined: StreamStats = field(default_factory=StreamStats)
    compressed_parts: list[str] = field(default_factory=list)
    compressed_bytes: int = 0
    compressed_input_truncated: bool = False
    secret_redaction_applied: bool = False
    combined_labels_written: set[str] = field(default_factory=set)
    compressed_labels_written: set[str] = field(default_factory=set)
    lock: threading.Lock = field(default_factory=threading.Lock)


def _utf8_prefix(text: str, max_bytes: int) -> tuple[str, int, bool]:
    if max_bytes <= 0:
        return "", 0, bool(text)
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text, len(encoded), False
    clipped = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return clipped, len(clipped.encode("utf-8", errors="replace")), True


def _write_capped(handle: Any, text: str, stats: StreamStats, max_bytes: int) -> None:
    if not text:
        return
    remaining = max(0, max_bytes - stats.bytes_written)
    clipped, written, truncated = _utf8_prefix(text, remaining)
    if clipped:
        handle.write(clipped)
        handle.flush()
        stats.bytes_written += written
    if truncated:
        stats.truncated = True


def _append_compressed_input(state: TeeState, stream_name: str, text: str, max_bytes: int) -> None:
    if not text:
        return
    if stream_name not in state.compressed_labels_written:
        text = f"{stream_name}:\n{text}"
        state.compressed_labels_written.add(stream_name)
    remaining = max(0, max_bytes - state.compressed_bytes)
    clipped, written, truncated = _utf8_prefix(text, remaining)
    if clipped:
        state.compressed_parts.append(clipped)
        state.compressed_bytes += written
    if truncated:
        state.compressed_input_truncated = True


def _stream_to_artifacts(
    pipe: Any,
    *,
    stream_name: str,
    stream_handle: Any,
    combined_handle: Any,
    stream_stats: StreamStats,
    tee_state: TeeState,
    max_capture_bytes: int,
    max_compressed_input_bytes: int,
) -> None:
    while True:
        chunk = pipe.read(8192)
        if not chunk:
            break
        stream_stats.bytes_seen += len(chunk)
        text = decode_stream(chunk)
        redacted = compressor.redact_sensitive(text)
        if redacted != text:
            tee_state.secret_redaction_applied = True
        _write_capped(stream_handle, redacted, stream_stats, max_capture_bytes)
        with tee_state.lock:
            tee_state.combined.bytes_seen += len(chunk)
            if stream_name not in tee_state.combined_labels_written and redacted:
                _write_capped(combined_handle, f"{stream_name}:\n", tee_state.combined, max_capture_bytes)
                tee_state.combined_labels_written.add(stream_name)
            _write_capped(combined_handle, redacted, tee_state.combined, max_capture_bytes)
            _append_compressed_input(tee_state, stream_name, redacted, max_compressed_input_bytes)


def default_event_log(context_root: str, artifact_root: Path) -> Path:
    if context_root:
        return Path(context_root) / "runtime-output-ledger.jsonl"
    return artifact_root / "observation-events.jsonl"


def append_artifact_manifest(
    artifact_root: Path,
    *,
    command: str,
    stdout_path: Path,
    stderr_path: Path,
    combined_path: Path,
    exit_code: int,
    secret_redaction_applied: bool,
    metadata: dict[str, Any] | None = None,
) -> None:
    manifest_path = artifact_root / "artifact-manifest.jsonl"
    record = {
        "type": "wuyong_observe_raw_output",
        "timestamp": time.time(),
        "command": command,
        "stdout_path": stdout_path.as_posix(),
        "stderr_path": stderr_path.as_posix(),
        "combined_path": combined_path.as_posix(),
        "exit_code": exit_code,
        "raw_evidence_policy": "artifact-root-only",
        "secret_redaction_applied": secret_redaction_applied,
        "tee_mode": "stream-to-artifact",
    }
    if metadata:
        record.update(metadata)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def build_integrity_metadata(
    *,
    capture_truncated: bool,
    compressed_input_truncated: bool,
    secret_redaction_applied: bool,
) -> dict[str, Any]:
    truncated = capture_truncated or compressed_input_truncated
    if truncated and secret_redaction_applied:
        integrity = "truncated_and_redacted"
    elif truncated:
        integrity = "truncated"
    elif secret_redaction_applied:
        integrity = "redacted"
    else:
        integrity = "complete"
    return {
        "raw_artifact_complete": integrity == "complete",
        "raw_artifact_integrity": integrity,
        "full_output_recovery_status": compressor.recovery_status_for_integrity(integrity),
        "full_output_hint_label": compressor.hint_label_for_integrity(integrity),
    }


def observe_command(args: argparse.Namespace, command_argv: list[str]) -> int:
    if not args.artifact_root:
        print("wuyong_observe: --artifact-root is required", file=sys.stderr)
        return 2
    if not command_argv:
        print("wuyong_observe: missing command after --", file=sys.stderr)
        return 2

    artifact_root = Path(args.artifact_root)
    artifact_dir = artifact_root / "raw-output"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    safe_id = sanitize_observation_id(args.observation_id or f"{int(time.time())}-{'-'.join(command_argv[:3])}")
    stdout_path = artifact_dir / f"{safe_id}.stdout.txt"
    stderr_path = artifact_dir / f"{safe_id}.stderr.txt"
    combined_path = artifact_dir / f"{safe_id}.txt"
    max_capture_bytes = max(0, int(args.max_capture_bytes))
    max_compressed_input_bytes = min(max(0, int(args.max_compressed_input_bytes)), max_capture_bytes)
    timeout_seconds = max(0.0, float(args.timeout_seconds))

    env = os.environ.copy()
    env["WUYONG_OBSERVE_ACTIVE"] = "1"
    stdout_stats = StreamStats()
    stderr_stats = StreamStats()
    tee_state = TeeState()
    timed_out = False
    process_returncode: int | None = None
    termination_signal_sent = ""
    termination_wait_status = "not_needed"
    process_group_kill_attempted = False
    residual_process_risk = "none"
    try:
        with stdout_path.open("w", encoding="utf-8") as stdout_handle, stderr_path.open(
            "w", encoding="utf-8"
        ) as stderr_handle, combined_path.open("w", encoding="utf-8") as combined_handle:
            process = subprocess.Popen(
                command_argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                start_new_session=os.name != "nt",
            )
            threads = [
                threading.Thread(
                    target=_stream_to_artifacts,
                    kwargs={
                        "pipe": process.stdout,
                        "stream_name": "stdout",
                        "stream_handle": stdout_handle,
                        "combined_handle": combined_handle,
                        "stream_stats": stdout_stats,
                        "tee_state": tee_state,
                        "max_capture_bytes": max_capture_bytes,
                        "max_compressed_input_bytes": max_compressed_input_bytes,
                    },
                    daemon=True,
                ),
                threading.Thread(
                    target=_stream_to_artifacts,
                    kwargs={
                        "pipe": process.stderr,
                        "stream_name": "stderr",
                        "stream_handle": stderr_handle,
                        "combined_handle": combined_handle,
                        "stream_stats": stderr_stats,
                        "tee_state": tee_state,
                        "max_capture_bytes": max_capture_bytes,
                        "max_compressed_input_bytes": max_compressed_input_bytes,
                    },
                    daemon=True,
                ),
            ]
            for thread in threads:
                thread.start()
            try:
                process_returncode = process.wait(timeout=timeout_seconds or None)
                exit_code = process_returncode
            except subprocess.TimeoutExpired:
                timed_out = True
                termination_wait_status = "timeout_expired"
                try:
                    if os.name != "nt":
                        os.killpg(process.pid, 15)
                        termination_signal_sent = "SIGTERM"
                        process_group_kill_attempted = True
                    else:
                        process.terminate()
                        termination_signal_sent = "terminate"
                    try:
                        process.wait(timeout=2)
                        termination_wait_status = "terminated_after_terminate"
                        residual_process_risk = "low"
                    except subprocess.TimeoutExpired:
                        termination_wait_status = "terminate_wait_timeout"
                except Exception as exc:
                    termination_wait_status = f"terminate_failed:{type(exc).__name__}"
                if process.poll() is None:
                    try:
                        if os.name != "nt":
                            os.killpg(process.pid, 9)
                            termination_signal_sent = "SIGKILL"
                            process_group_kill_attempted = True
                        else:
                            process.kill()
                            termination_signal_sent = "kill"
                        try:
                            process.wait(timeout=2)
                            termination_wait_status = "terminated_after_sigkill"
                            residual_process_risk = "low"
                        except subprocess.TimeoutExpired:
                            termination_wait_status = "wait_after_sigkill_timeout"
                            residual_process_risk = "possible_residual_process"
                    except Exception as exc:
                        termination_wait_status = f"sigkill_failed:{type(exc).__name__}"
                        residual_process_risk = "unknown"
                process_returncode = process.returncode
                exit_code = 124
            for thread in threads:
                thread.join(timeout=2)
    except FileNotFoundError as exc:
        exit_code = 127
        process_returncode = 127
        error_text = compressor.redact_sensitive(f"{exc}\n")
        stdout_path.touch()
        write_text(stderr_path, error_text)
        write_text(combined_path, f"stderr:\n{error_text}")
        stderr_stats.bytes_seen = len(error_text.encode("utf-8"))
        stderr_stats.bytes_written = len(error_text.encode("utf-8"))
        tee_state.compressed_parts.append(f"stderr:\n{error_text}")

    capture_overflow = stdout_stats.truncated or stderr_stats.truncated or tee_state.combined.truncated
    compressed_input_text = "\n".join(part.rstrip("\n") for part in tee_state.compressed_parts if part)
    secret_redaction_applied = tee_state.secret_redaction_applied
    display_command = command_display(command_argv)
    integrity_metadata = build_integrity_metadata(
        capture_truncated=capture_overflow,
        compressed_input_truncated=tee_state.compressed_input_truncated,
        secret_redaction_applied=secret_redaction_applied,
    )
    stream_metadata = {
        "timeout_seconds": timeout_seconds,
        "timed_out": timed_out,
        "process_returncode": process_returncode,
        "termination_signal_sent": termination_signal_sent,
        "termination_wait_status": termination_wait_status,
        "process_group_kill_attempted": process_group_kill_attempted,
        "residual_process_risk": residual_process_risk,
        "max_capture_bytes": max_capture_bytes,
        "max_compressed_input_bytes": max_compressed_input_bytes,
        "stdout_bytes_seen": stdout_stats.bytes_seen,
        "stderr_bytes_seen": stderr_stats.bytes_seen,
        "combined_bytes_seen": tee_state.combined.bytes_seen,
        "stdout_bytes_written": stdout_stats.bytes_written,
        "stderr_bytes_written": stderr_stats.bytes_written,
        "combined_bytes_written": tee_state.combined.bytes_written,
        "stdout_truncated": stdout_stats.truncated,
        "stderr_truncated": stderr_stats.truncated,
        "combined_truncated": tee_state.combined.truncated,
        "capture_overflow": capture_overflow,
        "compressed_input_bytes": tee_state.compressed_bytes,
        "compressed_input_truncated": tee_state.compressed_input_truncated,
        **integrity_metadata,
    }
    append_artifact_manifest(
        artifact_root,
        command=display_command,
        stdout_path=stdout_path,
        stderr_path=stderr_path,
        combined_path=combined_path,
        exit_code=exit_code,
        secret_redaction_applied=secret_redaction_applied,
        metadata=stream_metadata,
    )

    rules = compressor.load_rules(args.rules_file or None)
    result = compressor.compress_observation(
        text=compressed_input_text,
        command=display_command,
        rules=rules,
        preserve_errors=True,
        threshold=args.threshold,
        source_reference=combined_path.as_posix(),
        artifact_link=combined_path.as_posix(),
        artifact_integrity=integrity_metadata["raw_artifact_integrity"],
        recovery_status=integrity_metadata["full_output_recovery_status"],
        event_metadata=stream_metadata,
    )
    event = result.to_event()
    event.update(
        {
            "type": "wuyong_observe",
            "task": args.task,
            "run_id": args.run_id,
            "exit_code": exit_code,
            "stdout_artifact": stdout_path.as_posix(),
            "stderr_artifact": stderr_path.as_posix(),
            "combined_artifact": combined_path.as_posix(),
            "secret_redaction_applied": secret_redaction_applied,
            "raw_evidence_policy": "artifact-root-only",
            "auto_rewrite_enabled": False,
            "hook_install_allowed": False,
            "patch_settings_allowed": False,
            "tee_mode": "stream-to-artifact",
            **stream_metadata,
        }
    )
    if args.context_root:
        observations_dir = Path(args.context_root) / "observations"
        context_observation_path = observations_dir / f"{safe_id}.md"
        context_metadata_path = observations_dir / f"{safe_id}.metadata.json"
        event["context_observation_path"] = context_observation_path.as_posix()
        event["context_observation_metadata_path"] = context_metadata_path.as_posix()
        write_text(context_observation_path, compressor.result_to_markdown(result))
        write_text(context_metadata_path, json.dumps(event, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    event_log = Path(args.event_log) if args.event_log else default_event_log(args.context_root, artifact_root)
    compressor.record_compression_event(event_log, event)

    print(compressor.result_to_markdown(result))
    if exit_code != 0:
        hint = result.full_output_recovery.get("full_output_hint") or f"[captured output: {combined_path.as_posix()}]"
        print(hint, file=sys.stderr)
    return exit_code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    command_argv = list(args.command)
    if command_argv and command_argv[0] == "--":
        command_argv = command_argv[1:]
    if os.environ.get("WUYONG_OBSERVE_DISABLED") == "1":
        return run_disabled_passthrough(command_argv)
    return observe_command(args, command_argv)


if __name__ == "__main__":
    raise SystemExit(main())
