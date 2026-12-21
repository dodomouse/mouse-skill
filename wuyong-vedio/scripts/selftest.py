#!/usr/bin/env python3
"""Verify installed command discovery without starting engines or fetching models."""

from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import media


class CommandTest(unittest.TestCase):
    def test_help(self):
        entry = Path(__file__).resolve().with_name("media.py")
        result = subprocess.run(
            [sys.executable, "-B", str(entry), "--help"],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for action in ("--help", "init", "render", "analyze"):
            self.assertIn(action, result.stdout)

    def test_installed_templates_and_protection(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            args = SimpleNamespace(project=project, output=project / "existing.mp4", audio=None)
            args.output.write_bytes(b"original")
            with patch.object(media, "run") as run:
                for filename in media.ENTRIES.values():
                    source = media.ROOT / "templates" / filename
                    self.assertGreater(source.stat().st_size, 0)
                    (project / filename).write_bytes(source.read_bytes())
                    with self.assertRaises(ValueError):
                        media.render(args, None)
                args.output = project / "new.mp4"
                with self.assertRaises(ValueError):  # ambiguous engine
                    media.render(args, None)
                run.assert_not_called()
            self.assertEqual((project / "existing.mp4").read_bytes(), b"original")
            self.assertFalse(args.output.exists())

    def test_reject_unplayable_video(self):
        for data in ('{"streams": [], "format": {"duration": "3"}}',
                     '{"streams": [{"codec_type":"video"}], "format": {"duration": "0"}}'):
            with patch.object(media, "run", return_value=data), self.assertRaises(ValueError):
                media.probe(Path("bad.mp4"))


if __name__ == "__main__":
    unittest.main()
