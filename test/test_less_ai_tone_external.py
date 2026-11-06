"""Include the installed external diagnostic adapter in native test discovery."""
from pathlib import Path
import json
import subprocess
import sys
import unittest


class LessAiToneExternalTests(unittest.TestCase):
    def test_packaged_source_and_license_integrity(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(root / "scripts/update_less_ai_tone_snapshot.py"), "verify"],
            cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "pass")

    def test_installed_external_behavior_suite(self):
        script = Path(__file__).resolve().parents[1] / "wuyong-less-ai-tone/scripts/lieflat_selftest.py"
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(script)],
            capture_output=True, text=True, encoding="utf-8", timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
