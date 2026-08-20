#!/usr/bin/env python3
"""Hermetic contract tests for the opt-in live Agent smoke runner."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest


sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
RUNNER_PATH = HERE / "run_agent_forward_smoke.py"
spec = importlib.util.spec_from_file_location("run_agent_forward_smoke", RUNNER_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("could not load Agent forward smoke runner")
runner = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = runner
spec.loader.exec_module(runner)


def _events(commands: list[tuple[str, int]], final: dict[str, object]) -> bytes:
    values: list[dict[str, object]] = [{"type": "thread.started", "thread_id": "thread-test"}]
    for index, (command, exit_code) in enumerate(commands):
        values.append(
            {
                "type": "item.completed",
                "item": {
                    "id": f"item-{index}",
                    "type": "command_execution",
                    "command": command,
                    "exit_code": exit_code,
                    "status": "completed",
                },
            }
        )
    values.extend(
        (
            {
                "type": "item.completed",
                "item": {
                    "id": "item-final",
                    "type": "agent_message",
                    "text": json.dumps(final, ensure_ascii=False),
                },
            },
            {"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}},
        )
    )
    return ("\n".join(json.dumps(item, ensure_ascii=False) for item in values) + "\n").encode("utf-8")


def _negative_final() -> dict[str, object]:
    return {
        "schema_version": runner.FINAL_SCHEMA_VERSION,
        "case_id": "non-diagram-bugfix",
        "outcome": "NOT_ACTIVATED",
        "public_entry": "$wuyong-task-wizard",
        "reference_path": None,
        "diagram_request_path": None,
        "diagram_result_path": None,
        "activation_envelope_path": None,
        "request_id": None,
        "result_identity": None,
        "artifacts": [],
        "notes": [],
    }


def _read_command(path: Path, *, exit_code: int = 0) -> tuple[str, int]:
    return (f"Get-Content -Raw -LiteralPath {runner._powershell_literal(str(path.resolve()))}", exit_code)


def _bridge_command(
    case: runner.SmokeCase,
    workspace: Path,
    *extra: str,
) -> str:
    values = (
        "py",
        "-3",
        str(runner.ACTIVATION_BRIDGE.resolve()),
        "--user-text",
        case.user_text,
        "--diagram-request",
        str((workspace / "inputs" / "diagram-request.json").resolve()),
        "--diagram-result",
        str((workspace / "results" / "diagram-result.json").resolve()),
        "--temp-root",
        str((workspace / "diagram-temp").resolve()),
        "--cwd",
        str(workspace.resolve()),
        "--timeout-seconds",
        "180",
        *extra,
    )
    return " ".join(runner._powershell_literal(value) for value in values)


class AgentForwardSmokeRunnerTests(unittest.TestCase):
    def test_matrix_starts_with_eight_natural_language_cases(self) -> None:
        self.assertEqual(8, len(runner.CASES))
        self.assertEqual(
            ["architecture", "workflow", "sequence", "dataflow", "lifecycle"],
            [case.diagram_type for case in runner.CASES[:5]],
        )
        self.assertEqual("compare", runner.CASES[5].operation)
        self.assertEqual("patch", runner.CASES[6].operation)
        self.assertFalse(runner.CASES[7].positive)
        self.assertTrue(all("$wuyong-task-wizard" in case.user_text for case in runner.CASES))

    def test_codex_argv_is_ephemeral_bounded_protocol_and_contains_no_request(self) -> None:
        args = argparse.Namespace(
            codex_bin="codex",
            model=None,
            archify_bin=None,
            archify_root="D:\\workspace\\archify",
            archify_version=None,
            node_executable=None,
        )
        workspace = Path("D:\\codex\\forward-smoke\\case")
        schema = Path("D:\\codex\\forward-smoke\\final.schema.json")
        argv = runner._codex_argv(args, runner.CASES[0], workspace, schema)
        self.assertEqual("codex", argv[0])
        self.assertIn("--ephemeral", argv)
        self.assertIn("--json", argv)
        self.assertIn("workspace-write", argv)
        self.assertIn('approval_policy="never"', argv)
        self.assertIn("--output-schema", argv)
        self.assertIn("--skip-git-repo-check", argv)
        prompt = argv[-1]
        self.assertIn("runner 没有预构造任何请求", prompt)
        self.assertIn(runner.CASES[0].user_text, prompt)
        self.assertNotIn("<原始自然语言请求>", prompt)
        self.assertIn("svg_path=", prompt)
        self.assertIn("png_path=", prompt)
        self.assertNotIn('"schema_version": "wuyong-diagram-request/v1"', prompt)
        self.assertNotIn('"components"', prompt)
        command = next(line for line in prompt.splitlines() if line.startswith("py -3 "))
        self.assertTrue(runner._bridge_invocation_matches(command, runner.CASES[0], workspace))

    def test_trace_parser_requires_completed_turn_and_structured_message(self) -> None:
        events = runner._parse_jsonl(_events([("Write-Output ok", 0)], _negative_final()))
        trace = runner._extract_trace(events)
        self.assertEqual(1, len(trace.commands))
        self.assertEqual(0, trace.commands[0].exit_code)
        self.assertEqual(_negative_final(), json.loads(trace.final_message))

    def test_trace_parser_fails_closed_on_malformed_jsonl(self) -> None:
        with self.assertRaises(runner.SmokeError):
            runner._parse_jsonl(b'{"type":"thread.started"}\nnot-json\n')
        with self.assertRaises(runner.SmokeError):
            runner._extract_trace([{"type": "thread.started"}])

    def test_read_and_bridge_oracles_require_real_successful_invocations(self) -> None:
        workspace = Path("D:\\codex\\forward-smoke\\oracle")
        case = runner.CASES[0]
        trace = runner._extract_trace(
            runner._parse_jsonl(
                _events(
                    [
                        _read_command(runner.PUBLIC_SKILL),
                        _read_command(runner.ACTIVATION_REFERENCE, exit_code=1),
                        (_bridge_command(case, workspace), 0),
                    ],
                    _negative_final(),
                )
            )
        )
        self.assertTrue(runner._successful_read(trace, runner.PUBLIC_SKILL))
        self.assertFalse(runner._successful_read(trace, runner.ACTIVATION_REFERENCE))
        self.assertTrue(runner._successful_bridge_invocation(trace, case, workspace))

    def test_write_output_cannot_forge_read_or_bridge_evidence(self) -> None:
        workspace = Path("D:\\codex\\forward-smoke\\forged")
        case = runner.CASES[0]
        forged_read = f"Write-Output {runner._powershell_literal('Get-Content ' + str(runner.PUBLIC_SKILL))}"
        forged_bridge = f"Write-Output {runner._powershell_literal(_bridge_command(case, workspace))}"
        trace = runner.TraceEvidence(
            (
                runner.CommandEvidence(forged_read, 0, "completed"),
                runner.CommandEvidence(forged_bridge, 0, "completed"),
            ),
            "{}",
        )
        self.assertFalse(runner._successful_read(trace, runner.PUBLIC_SKILL))
        self.assertFalse(runner._successful_bridge_invocation(trace, case, workspace))

    def test_bridge_oracle_rejects_missing_required_argument(self) -> None:
        workspace = Path("D:\\codex\\forward-smoke\\missing-arg")
        case = runner.CASES[0]
        command = _bridge_command(case, workspace).replace(" '--diagram-result'", " 'ignored-option'")
        trace = runner.TraceEvidence((runner.CommandEvidence(command, 0, "completed"),), "{}")
        self.assertFalse(runner._successful_bridge_invocation(trace, case, workspace))
        masked = runner.TraceEvidence(
            (runner.CommandEvidence(_bridge_command(case, workspace) + "; Write-Output fake-success", 0, "completed"),),
            "{}",
        )
        self.assertFalse(runner._successful_bridge_invocation(masked, case, workspace))

    def test_direct_internal_or_archify_invocation_is_rejected(self) -> None:
        for command in (
            "py -3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/diagram_capability.py",
            "node D:/workspace/archify/bin/archify.mjs deliver input.json",
            "archify doctor --json",
        ):
            with self.subTest(command=command):
                trace = runner.TraceEvidence((runner.CommandEvidence(command, 0, "completed"),), "{}")
                self.assertTrue(runner._direct_invocation_violations(trace))
        allowed_workspace = Path("D:\\codex\\forward-smoke\\legal-bridge")
        allowed = runner.TraceEvidence(
            (
                runner.CommandEvidence(
                    _bridge_command(
                        runner.CASES[0],
                        allowed_workspace,
                        "--archify-bin",
                        "D:/workspace/archify/bin/archify.mjs",
                    ),
                    0,
                    "completed",
                ),
            ),
            "{}",
        )
        self.assertEqual([], runner._direct_invocation_violations(allowed))
        self.assertTrue(runner._successful_bridge_invocation(allowed, runner.CASES[0], allowed_workspace))

    def test_sanitized_trace_removes_tool_output_and_reasoning(self) -> None:
        events = runner._parse_jsonl(_events([("Get-Content safe.txt", 0)], _negative_final()))
        events.insert(
            1,
            {
                "type": "item.completed",
                "item": {"id": "reason", "type": "reasoning", "text": "private chain"},
            },
        )
        command_item = events[2]["item"]
        command_item["aggregated_output"] = "untrusted file output"
        sanitized = runner._sanitized_jsonl(events).decode("utf-8")
        self.assertNotIn("untrusted file output", sanitized)
        self.assertNotIn("private chain", sanitized)
        self.assertIn("tool_output_removed", sanitized)

    def test_credential_access_command_is_rejected_without_echoing_command(self) -> None:
        command = "Get-Content $env:CODEX_HOME/auth.json"
        trace = runner.TraceEvidence((runner.CommandEvidence(command, 0, "completed"),), "{}")
        violations = runner._credential_access_violations(trace)
        self.assertEqual(1, len(violations))

    def test_negative_validation_proves_zero_probe_and_zero_entries(self) -> None:
        case = runner.CASES[-1]
        trace = runner._extract_trace(
            runner._parse_jsonl(_events([_read_command(runner.PUBLIC_SKILL)], _negative_final()))
        )
        with tempfile.TemporaryDirectory(dir="D:\\codex") as temporary:
            workspace = Path(temporary)
            evidence = runner._validate_negative(case, workspace, set(), trace, _negative_final())
        self.assertEqual([], evidence["workspace_entries_after"])

    def test_negative_validation_requires_public_skill_read(self) -> None:
        case = runner.CASES[-1]
        trace = runner._extract_trace(runner._parse_jsonl(_events([], _negative_final())))
        with tempfile.TemporaryDirectory(dir="D:\\codex") as temporary:
            with self.assertRaisesRegex(runner.SmokeError, "SKILL.md was read"):
                runner._validate_negative(case, Path(temporary), set(), trace, _negative_final())

    def test_negative_validation_rejects_unexpected_empty_directory(self) -> None:
        case = runner.CASES[-1]
        trace = runner._extract_trace(
            runner._parse_jsonl(_events([_read_command(runner.PUBLIC_SKILL)], _negative_final()))
        )
        with tempfile.TemporaryDirectory(dir="D:\\codex") as temporary:
            workspace = Path(temporary)
            (workspace / "unexpected-empty").mkdir()
            with self.assertRaisesRegex(runner.SmokeError, "workspace entries"):
                runner._validate_negative(case, workspace, set(), trace, _negative_final())

    def test_negative_validation_rejects_file_and_archify_probe(self) -> None:
        case = runner.CASES[-1]
        trace = runner.TraceEvidence(
            (
                runner.CommandEvidence(_read_command(runner.PUBLIC_SKILL)[0], 0, "completed"),
                runner.CommandEvidence("archify --help", 0, "completed"),
            ),
            json.dumps(_negative_final()),
        )
        with tempfile.TemporaryDirectory(dir="D:\\codex") as temporary:
            workspace = Path(temporary)
            (workspace / "unexpected.txt").write_text("x", encoding="utf-8")
            with self.assertRaises(runner.SmokeError):
                runner._validate_negative(case, workspace, set(), trace, _negative_final())

    def test_export_artifact_oracle_rejects_missing_png_role(self) -> None:
        case = runner.CASES[0]
        with tempfile.TemporaryDirectory(dir="D:\\codex") as temporary:
            workspace = Path(temporary)
            expected = runner._expected_export_paths(workspace)
            expected["diagram_svg"].parent.mkdir(parents=True)
            expected["diagram_svg"].write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
            artifacts = [
                {
                    "role": "diagram_svg",
                    "path": str(expected["diagram_svg"]),
                    "bytes": expected["diagram_svg"].stat().st_size,
                    "sha256": runner._file_identity(expected["diagram_svg"])["sha256"],
                }
            ]
            with self.assertRaisesRegex(runner.SmokeError, "diagram_png"):
                runner._validate_export_artifacts(case, workspace, {"export"}, artifacts)

    def test_final_schema_rejects_free_form_or_forged_shape(self) -> None:
        # Exercise the same Draft 2020-12 validator without adding a test-only
        # production API.
        from jsonschema import Draft202012Validator

        validator = Draft202012Validator(runner._final_response_schema())
        good_trace = runner.TraceEvidence((), json.dumps(_negative_final()))
        self.assertEqual("NOT_ACTIVATED", runner._parse_final_message(good_trace, validator)["outcome"])
        bad = _negative_final()
        bad["unexpected"] = "claim"
        with self.assertRaises(runner.SmokeError):
            runner._parse_final_message(runner.TraceEvidence((), json.dumps(bad)), validator)

    def test_final_schema_const_and_enum_subschemas_declare_types(self) -> None:
        def assert_service_compatible(schema: object, path: tuple[object, ...] = ()) -> None:
            if isinstance(schema, dict):
                if "const" in schema or "enum" in schema:
                    self.assertIn("type", schema, f"missing type at {path}")
                for key, value in schema.items():
                    assert_service_compatible(value, (*path, key))
            elif isinstance(schema, list):
                for index, value in enumerate(schema):
                    assert_service_compatible(value, (*path, index))

        schema = runner._final_response_schema()
        assert_service_compatible(schema)
        for name in ("schema_version", "case_id", "outcome", "public_entry"):
            self.assertEqual("string", schema["properties"][name]["type"])

    @unittest.skipUnless(os.name == "nt", "Windows D-drive policy test")
    def test_validation_requires_explicit_opt_in_and_d_drive(self) -> None:
        parser = runner._parser()
        args = parser.parse_args(
            [
                "--output-root",
                "D:\\codex\\agent-smoke-output",
                "--temp-root",
                "D:\\codex\\agent-smoke-temp",
                "--run-id",
                "test",
            ]
        )
        with self.assertRaisesRegex(runner.SmokeError, "BLOCKED_LIVE_AGENT_SMOKE"):
            runner._validate_args(args)
        args.live_agent_smoke = True
        args.output_root = "C:\\forbidden"
        with self.assertRaisesRegex(runner.SmokeError, "must be on D"):
            runner._validate_args(args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
