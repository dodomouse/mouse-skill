#!/usr/bin/env python3
"""Direct Foundation/host-adapter binding tests without a background daemon."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import auto_agent_driver  # noqa: E402


class FoundationAssignmentProtocolTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runtime_root = self.root / "runtime"
        self.runtime_root.mkdir()
        self.result_reference = str(
            self.runtime_root / "runs" / "run-one" / "worker-results" / "wu-one.json"
        )
        self.binding = {
            "run_id": "run-one",
            "spawn_request_id": "spawn-one",
            "assignment_id": "assignment-one",
            "work_unit_id": "wu-one",
            "result_reference": self.result_reference,
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def result(self, *, spawn_call_id: str = "spawn-call-one") -> dict[str, object]:
        return {
            **self.binding,
            "runtime_agent_id": "",
            "spawn_call_id": spawn_call_id,
            "scope": "src",
            "role": "worker",
            "status": "done",
            "one_line_result": "done",
            "findings": [],
            "evidence_links": ["artifact://evidence/one.json"],
        }

    def test_result_binding_is_exact_and_worker_result_is_not_completion(self) -> None:
        result_path = self.root / "result.json"
        result_path.write_text(json.dumps(self.result()), encoding="utf-8")
        ok, reason = auto_agent_driver.validate_result(
            result_path,
            "worker-result",
            self.runtime_root,
            expected_binding={**self.binding, "runtime_agent_id": "", "spawn_call_id": "spawn-call-one"},
        )
        self.assertTrue(ok, reason)
        changed = self.result()
        changed["assignment_id"] = "other"
        result_path.write_text(json.dumps(changed), encoding="utf-8")
        ok, reason = auto_agent_driver.validate_result(
            result_path,
            "worker-result",
            self.runtime_root,
            expected_binding={**self.binding, "runtime_agent_id": "", "spawn_call_id": "spawn-call-one"},
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "assignment_id_mismatch")

    def test_allowlisted_argv_executes_after_identity_binding(self) -> None:
        dispatch_contract = self.root / "dispatch.json"
        dispatch_contract.write_text(
            json.dumps({
                "schema_version": "wuyong-work-unit-dispatch/v1",
                "assignment_contract": self.binding,
            }),
            encoding="utf-8",
        )
        expected_result = self.root / "result.json"
        writer = self.root / "write_result.py"
        writer.write_text(
            "\n".join([
                "import json, os, sys",
                "from pathlib import Path",
                "payload = {",
                "'run_id': os.environ['WUYONG_RUN_ID'],",
                "'spawn_request_id': os.environ['WUYONG_SPAWN_REQUEST_ID'],",
                "'assignment_id': os.environ['WUYONG_ASSIGNMENT_ID'],",
                "'work_unit_id': os.environ['WUYONG_WORK_UNIT_ID'],",
                "'result_reference': os.environ['WUYONG_RESULT_REFERENCE'],",
                "'runtime_agent_id': '',",
                "'spawn_call_id': os.environ['WUYONG_SPAWN_CALL_ID'],",
                "'scope': 'src', 'role': 'worker', 'status': 'done',",
                "'one_line_result': 'done', 'findings': [],",
                "'evidence_links': ['artifact://evidence/one.json']}",
                "sys.stdout.buffer.write('代理协议输出'.encode('utf-8'))",
                "sys.stderr.buffer.write(b'\\xff')",
                "Path(sys.argv[1]).write_text(json.dumps(payload), encoding='utf-8')",
            ]) + "\n",
            encoding="utf-8",
        )
        policy = {
            "allow_command_template_driver": True,
            "timeout_seconds": 10,
            "agent_command_templates": [{
                "command": [sys.executable, str(writer), "{expected_result}"]
            }],
        }
        prepared = auto_agent_driver.prepare_template(
            policy,
            dispatch_contract,
            expected_result,
            "worker-result",
            self.binding,
        )
        self.assertEqual(prepared["status"], "agent_execution_prepared")
        self.assertTrue(str(prepared["spawn_call_id"]).startswith("auto-command-"))
        executed = auto_agent_driver.run_template(
            policy,
            dispatch_contract,
            expected_result,
            "worker-result",
            self.runtime_root,
            expected_assignment_id="assignment-one",
            expected_binding=self.binding,
            spawn_call_id=str(prepared["spawn_call_id"]),
        )
        self.assertEqual(executed["status"], "agent_result_ready")
        self.assertFalse(executed["verified_completion"])
        log = Path(str(executed["agent_driver_log"]))
        self.assertEqual(log.parent.name, "host-agent-adapter")
        log_payload = json.loads(log.read_text(encoding="utf-8"))
        self.assertIn("代理协议输出", log_payload["stdout_tail"])
        self.assertIn("\ufffd", log_payload["stderr_tail"])

    def test_shell_metacharacters_are_rejected(self) -> None:
        command = auto_agent_driver.safe_command(
            {"command": [sys.executable, "worker.py; publish"]},
            self.root / "dispatch.json",
            self.root / "result.json",
            "worker-result",
            self.binding,
        )
        self.assertIsNone(command)


if __name__ == "__main__":
    unittest.main()
