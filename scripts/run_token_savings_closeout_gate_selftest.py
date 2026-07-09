#!/usr/bin/env python3
"""Selftest for token savings closeout gate."""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "token_savings_closeout_gate.py"
SECRET = "fixture-token-secret-must-not-leak"


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=True, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )


def parse_json_output(stdout: str) -> dict[str, Any]:
    text = stdout.strip()
    assert_true(bool(text), "gate CLI returned empty output")
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        assert_true(start != -1 and end != -1 and end > start, "gate CLI output did not contain JSON")
        value = json.loads(text[start : end + 1])
    assert_true(isinstance(value, dict), "gate output must be a JSON object")
    return value


def stable_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def normalized_status(result: dict[str, Any]) -> str:
    for key in (
        "token_metric_status",
        "status",
        "gate_status",
        "token_savings_status",
        "token_savings_closeout_status",
        "closeout_gate_status",
        "compression_status",
    ):
        value = result.get(key)
        if value not in (None, ""):
            return str(value).strip().lower().replace("-", "_")
    return ""


def observed_count(result: dict[str, Any]) -> int:
    for key in ("commands_observed", "events_observed", "event_count", "ledger_event_count", "source_event_count"):
        if key in result:
            return int(result[key])
    if isinstance(result.get("summary"), dict):
        return observed_count(result["summary"])
    return 0


def int_field(result: dict[str, Any], *keys: str) -> int:
    for key in keys:
        if key in result:
            return int(result[key])
    if isinstance(result.get("summary"), dict):
        return int_field(result["summary"], *keys)
    return 0


class GateHarness:
    def __init__(self) -> None:
        self.module = self._load_module()
        self.evaluate_fn = self._find_function(
            (
                "evaluate_token_savings_closeout_gate",
                "evaluate_closeout_gate",
                "evaluate_gate",
                "summarize_token_savings_closeout",
                "summarize_closeout_gate",
                "evaluate",
            ),
            required=False,
        )
        self.render_fn = self._find_function(
            (
                "render_token_savings_closeout_markdown",
                "render_closeout_markdown",
                "render_markdown",
            ),
            required=False,
        )

    def _load_module(self) -> Any:
        assert_true(SCRIPT.exists(), "source_unavailable: scripts/token_savings_closeout_gate.py is missing")
        script_dir = SCRIPT.parent.as_posix()
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        spec = importlib.util.spec_from_file_location("token_savings_closeout_gate", SCRIPT)
        assert_true(spec is not None and spec.loader is not None, "source_unavailable: cannot load gate module")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module

    def _find_function(self, names: tuple[str, ...], *, required: bool = True) -> Callable[..., Any] | None:
        for name in names:
            candidate = getattr(self.module, name, None)
            if callable(candidate):
                return candidate
        if required:
            raise AssertionError(
                "source_unavailable: token_savings_closeout_gate.py must expose an evaluate function"
            )
        return None

    def _call_function(self, fn: Callable[..., Any], payload: dict[str, Any]) -> Any:
        signature = inspect.signature(fn)
        params = signature.parameters
        if len(params) == 1:
            only = next(iter(params.values()))
            if only.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
                return fn(payload)
        kwargs: dict[str, Any] = {}
        for name in params:
            if name in payload:
                kwargs[name] = payload[name]
            elif name == "event_log" and payload.get("event_logs"):
                kwargs[name] = payload["event_logs"][0]
            elif name == "runtime_ledger" and payload.get("runtime_ledgers"):
                kwargs[name] = payload["runtime_ledgers"][0]
            elif name == "source_paths":
                kwargs[name] = [*payload.get("event_logs", []), *payload.get("runtime_ledgers", [])]
            elif name == "sources":
                kwargs[name] = [*payload.get("event_logs", []), *payload.get("runtime_ledgers", [])]
        return fn(**kwargs)

    def evaluate(
        self,
        *,
        event_logs: list[Path] | None = None,
        runtime_ledgers: list[Path] | None = None,
        observed_commands: list[str] | None = None,
        fallback_source: str = "current-turn-metadata",
        context_root: Path | None = None,
        task: str = "",
        project: str = "",
    ) -> dict[str, Any]:
        payload = {
            "event_logs": [path.as_posix() for path in event_logs or []],
            "runtime_ledgers": [path.as_posix() for path in runtime_ledgers or []],
            "observed_commands": observed_commands or [],
            "fallback_source": fallback_source,
            "context_root": context_root.as_posix() if context_root else "",
            "task": task,
            "project": project,
            "format": "json",
        }
        if self.evaluate_fn is not None:
            value = self._call_function(self.evaluate_fn, payload)
            assert_true(isinstance(value, dict), "evaluate function must return a dict")
            return value
        return self._evaluate_cli(payload)

    def _evaluate_cli(self, payload: dict[str, Any]) -> dict[str, Any]:
        command = [sys.executable, str(SCRIPT), "--format", "json"]
        for event_log in payload["event_logs"]:
            command.extend(["--event-log", event_log])
        for runtime_ledger in payload["runtime_ledgers"]:
            command.extend(["--runtime-ledger", runtime_ledger])
        for observed_command in payload.get("observed_commands", []):
            command.extend(["--observed-command", observed_command])
        if payload.get("fallback_source"):
            command.extend(["--fallback-source", payload["fallback_source"]])
        if payload["context_root"]:
            command.extend(["--context-root", payload["context_root"]])
        if payload["task"]:
            command.extend(["--task", payload["task"]])
        if payload["project"]:
            command.extend(["--project", payload["project"]])
        env = os.environ.copy()
        env.pop("CONTEXT_ROOT", None)
        completed = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        return parse_json_output(completed.stdout)

    def render_markdown(
        self,
        result: dict[str, Any],
        *,
        event_logs: list[Path] | None = None,
        runtime_ledgers: list[Path] | None = None,
        context_root: Path | None = None,
        task: str = "",
        project: str = "",
    ) -> str:
        if self.render_fn is not None:
            rendered = self.render_fn(result)
            assert_true(isinstance(rendered, str), "render_markdown function must return text")
            return rendered
        command = [sys.executable, str(SCRIPT), "--format", "markdown"]
        for event_log in event_logs or []:
            command.extend(["--event-log", event_log.as_posix()])
        for runtime_ledger in runtime_ledgers or []:
            command.extend(["--runtime-ledger", runtime_ledger.as_posix()])
        if context_root:
            command.extend(["--context-root", context_root.as_posix()])
        if task:
            command.extend(["--task", task])
        if project:
            command.extend(["--project", project])
        env = os.environ.copy()
        env.pop("CONTEXT_ROOT", None)
        completed = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        return completed.stdout


def sample_events(raw_artifact: Path, now: float) -> list[dict[str, Any]]:
    return [
        {
            "timestamp": now,
            "status": "compressed",
            "command": "git status --short",
            "compression_strategy": "stats_extraction",
            "original_length": 4000,
            "compressed_length": 400,
            "applied_rules": ["taxonomy:git-status"],
            "artifact_link": raw_artifact.as_posix(),
            "context_write_allowed": True,
            "task": "123456",
            "project": "alpha",
        },
        {
            "timestamp": now,
            "status": "preserved_due_to_error",
            "command": f"pytest -q --token {SECRET}",
            "compression_strategy": "failure_focus",
            "original_length": 1200,
            "compressed_length": 1100,
            "applied_rules": ["taxonomy:pytest"],
            "artifact_link": "ARTIFACT_ROOT/run-1/raw-output/pytest.txt",
            "context_write_allowed": True,
            "task_no": "123456",
            "project_slug": "alpha",
        },
        {
            "timestamp": now,
            "status": "blocked",
            "command": "custom-tool --dump",
            "compression_strategy": "unknown",
            "original_length": 8000,
            "compressed_length": 120,
            "applied_rules": [],
            "artifact_link": "ARTIFACT_ROOT/run-1/raw-output/custom.txt",
            "uncovered_big_output": True,
            "blocked_reason": "uncovered_big_output requires conservative rule proposal",
            "context_write_allowed": False,
            "task": "123456",
            "project": "alpha",
        },
        {
            "timestamp": now,
            "status": "blocked",
            "command": "docker logs app",
            "compression_strategy": "deduplication",
            "original_length": 3000,
            "compressed_length": 300,
            "applied_rules": ["taxonomy:docker-logs"],
            "artifact_link": "",
            "blocked_reason": "artifact_link required before writing compressed observation to CONTEXT_ROOT",
            "context_write_allowed": False,
            "global_task_no": "999999",
            "project": "beta",
        },
    ]


def run_selftest() -> dict[str, Any]:
    cases: list[str] = []
    harness = GateHarness()

    with tempfile.TemporaryDirectory(prefix="token-savings-closeout-gate-") as raw:
        root = Path(raw)

        no_source = harness.evaluate()
        assert_true(
            normalized_status(no_source) in {"source_unavailable", "unavailable"},
            "missing source should be source_unavailable/unavailable",
        )
        assert_true(
            "source" in stable_text(no_source).lower() or "context root" in stable_text(no_source).lower(),
            "missing source result should explain unavailable source",
        )
        cases.append("source-unavailable")

        no_ledger_observed = harness.evaluate(
            observed_commands=[
                "git status --short",
                "python3 scripts/run_all_checks.py --mode quick --format json --summary-only",
                "git push",
            ]
        )
        assert_true(
            normalized_status(no_ledger_observed) == "not_needed",
            "observed command fallback should be not_needed without a ledger",
        )
        assert_true(
            observed_count(no_ledger_observed) == 3,
            "observed command fallback should count current-turn command metadata",
        )
        assert_true(
            "unavailable_reason" not in stable_text(no_ledger_observed)
            or not str(no_ledger_observed.get("unavailable_reason", "")).strip(),
            "observed command fallback should not claim token metrics are unavailable",
        )
        assert_true(
            "current-turn-metadata" in stable_text(no_ledger_observed),
            "observed command fallback should expose current-turn metadata as metric source",
        )
        cases.append("no-ledger-observed-commands-not-needed")

        cli_fallback = parse_json_output(
            subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--observed-command",
                    "git status --short",
                    "--observed-command",
                    "git commit",
                    "--format",
                    "json",
                ],
                cwd=ROOT,
                check=True,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ).stdout
        )
        assert_true(normalized_status(cli_fallback) == "not_needed", "CLI fallback should be not_needed")
        assert_true(observed_count(cli_fallback) == 2, "CLI fallback should count observed commands")
        cases.append("cli-observed-command-fallback")

        empty_ledger = root / "empty-ledger.jsonl"
        empty_ledger.write_text("", encoding="utf-8")
        empty_result = harness.evaluate(runtime_ledgers=[empty_ledger])
        assert_true(normalized_status(empty_result) == "not_needed", "empty ledger should be not_needed")
        assert_true(int_field(empty_result, "estimated_saved_tokens") == 0, "empty ledger should save zero tokens")
        cases.append("empty-ledger-not-needed")

        raw_artifact = root / "raw-output.txt"
        raw_artifact.write_text(f"token={SECRET}\n" + "raw body line\n" * 200, encoding="utf-8")
        raw_artifact.chmod(0)
        try:
            event_log = root / "events.jsonl"
            write_jsonl(event_log, sample_events(raw_artifact, time.time()))
            result = harness.evaluate(event_logs=[event_log])
            serialized = stable_text(result)

            assert_true(observed_count(result) == 4, "event log should count all metadata events")
            assert_true(int_field(result, "estimated_saved_tokens") > 0, "compressed metadata event should save tokens")
            assert_true(
                int_field(result, "preserved_due_to_error_count", "preserved_due_to_error") == 1,
                "preserved_due_to_error count missing",
            )
            assert_true(
                int_field(result, "uncovered_big_output_count", "uncovered_big_output") == 1,
                "uncovered_big_output count missing",
            )
            assert_true(
                int_field(result, "artifact_missing_count", "artifact_missing") == 1,
                "artifact_missing count missing",
            )
            assert_true(SECRET not in serialized, "secret leaked into token savings closeout JSON")
            assert_true(
                "raw body line" not in serialized,
                "raw artifact body leaked into token savings closeout JSON",
            )
            cases.extend(
                [
                    "compressed-metadata-only-saved",
                    "preserved-uncovered-artifact-counts",
                    "raw-artifact-body-not-read",
                    "secret-redaction",
                ]
            )

            markdown = harness.render_markdown(result, event_logs=[event_log])
            first_line = markdown.splitlines()[0] if markdown.splitlines() else ""
            assert_true(
                first_line.startswith("#") and "Token" in first_line and "Savings" in first_line,
                "markdown title missing",
            )
            assert_true("estimated_saved_tokens" in markdown, "markdown should include estimated_saved_tokens")
            assert_true(SECRET not in markdown, "secret leaked into token savings closeout markdown")
            cases.append("markdown-title-and-saved-tokens")

            filtered = harness.evaluate(event_logs=[event_log], task="123456", project="alpha")
            assert_true(observed_count(filtered) == 3, "task/project filter should include only matching events")
            assert_true("docker logs app" not in stable_text(filtered), "task/project filter leaked non-matching event")
            assert_true(int_field(filtered, "artifact_missing_count", "artifact_missing") == 0, "filtered beta artifact should be excluded")
            cases.append("task-project-filter")
        finally:
            raw_artifact.chmod(0o600)

    return {"status": "PASS", "checked_cases": cases, "problems": []}


def main() -> int:
    problems: list[str] = []
    result: dict[str, Any]
    try:
        result = run_selftest()
    except Exception as exc:  # noqa: BLE001 - deterministic selftest should report failure details.
        problems.append(f"{type(exc).__name__}: {exc}")
        result = {"status": "FAIL", "checked_cases": [], "problems": problems}
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
