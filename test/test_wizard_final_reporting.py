#!/usr/bin/env python3
"""Behavioral contracts for the Wizard final system-time line."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import re
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "wuyong-task-wizard" / "scripts" / "system_time.py"
PATTERN = re.compile(
    r"^系统时间：(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} [+-]\d{2}:\d{2})$"
)


def load_helper():
    spec = importlib.util.spec_from_file_location("wizard_system_time", HELPER)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot load {HELPER}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helper = load_helper()


class WizardFinalReportingTests(unittest.TestCase):
    def test_real_host_clock_is_parseable_current_and_timezone_aware(self):
        before = datetime.now().astimezone().astimezone(timezone.utc)
        rendered = helper.append_system_time_line("## Result\nPASS")
        after = datetime.now().astimezone().astimezone(timezone.utc)
        final_line = rendered.splitlines()[-1]
        matched = PATTERN.fullmatch(final_line)
        self.assertIsNotNone(matched)
        parsed = datetime.strptime(matched.group(1), "%Y-%m-%d %H:%M:%S %z")
        tolerance = timedelta(seconds=2)
        self.assertLessEqual(before - tolerance, parsed.astimezone(timezone.utc))
        self.assertLessEqual(parsed.astimezone(timezone.utc), after + tolerance)

    def test_all_final_statuses_end_with_system_time_and_nothing_follows(self):
        for status in ("pass", "partial", "blocked", "unverified", "readonly"):
            with self.subTest(status=status):
                rendered = helper.append_system_time_line(f"status: {status}\n")
                self.assertRegex(rendered.splitlines()[-1], PATTERN)
                self.assertFalse(rendered.endswith("\n"))

    def test_time_is_sampled_after_the_final_action(self):
        events: list[str] = []
        events.append("commit-or-push-finished")

        def clock() -> datetime:
            self.assertEqual(events, ["commit-or-push-finished"])
            events.append("clock-sampled")
            return datetime(2026, 8, 13, 15, 3, 27, tzinfo=timezone.utc)

        rendered = helper.append_system_time_line("publish: pass", clock=clock)
        self.assertEqual(events, ["commit-or-push-finished", "clock-sampled"])
        self.assertEqual(rendered.splitlines()[-1], "系统时间：2026-08-13 15:03:27 +00:00")

    def test_clock_failure_is_truthful_and_still_the_final_line(self):
        def failed_clock() -> datetime:
            raise OSError("clock unavailable")

        rendered = helper.append_system_time_line("status: partial", clock=failed_clock)
        self.assertEqual(rendered.splitlines()[-1], "系统时间：unavailable")

    def test_cli_reads_real_host_clock_and_places_it_last(self):
        completed = subprocess.run(
            [sys.executable, str(HELPER)],
            input="summary\nverification: pass\n",
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertRegex(completed.stdout.rstrip("\n").splitlines()[-1], PATTERN)


if __name__ == "__main__":
    unittest.main(verbosity=2)
