"""Run the installed guide-source and English prose contracts in native discovery."""
from pathlib import Path
import subprocess
import sys
import unittest


class LessAiToneGuideTests(unittest.TestCase):
    def run_suite(self, name):
        script = Path(__file__).resolve().parents[1] / 'wuyong-less-ai-tone/scripts' / name
        result = subprocess.run(
            [sys.executable, '-X', 'utf8', '-B', str(script)],
            capture_output=True, text=True, encoding='utf-8', timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_english_prose_contract(self):
        self.run_suite('english_selftest.py')

    def test_pinned_guide_resources(self):
        self.run_suite('guide_sources_selftest.py')


if __name__ == '__main__':
    unittest.main()
