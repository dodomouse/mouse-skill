#!/usr/bin/env python3
"""Verify installed command discovery without starting engines or fetching models."""

from pathlib import Path
import subprocess
import sys
import unittest


class CommandTest(unittest.TestCase):
    def test_help(self):
        entry = Path(__file__).resolve().with_name("voice.py")
        result = subprocess.run(
            [sys.executable, "-B", str(entry), "--help"],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--help", result.stdout)


def load_tests(loader, tests, pattern):
    suite = Path(__file__).resolve().parents[1] / "selftests"
    tests.addTests(loader.discover(str(suite), pattern="test_voice.py"))
    return tests


if __name__ == "__main__":
    unittest.main()
