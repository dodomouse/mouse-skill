#!/usr/bin/env python3
"""Include the installed natural-prose behavior suite in native test discovery."""
from pathlib import Path
import subprocess
import sys
import unittest


class NaturalProseRuntimeTests(unittest.TestCase):
    def test_installed_behavior_suite(self):
        path = Path(__file__).resolve().parents[1] / "wuyong-task-wizard/internal-runtime/natural-prose/selftest.py"
        result = subprocess.run([sys.executable, "-B", str(path)], text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
