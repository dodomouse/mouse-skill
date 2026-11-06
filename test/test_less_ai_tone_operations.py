"""Run the shipped source-specific executable operation suites."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class IntegratedEditingOperations(unittest.TestCase):
    def run_suite(self, filename):
        result = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(ROOT / 'wuyong-less-ai-tone/scripts' / filename)],
                                capture_output=True, encoding='utf-8', errors='replace', timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_chinese_operations(self):
        self.run_suite('zh_operations_selftest.py')

    def test_english_operations(self):
        self.run_suite('en_operations_selftest.py')

    def test_lieflat_operations(self):
        self.run_suite('lieflat_operations_selftest.py')


if __name__ == '__main__':
    unittest.main()
