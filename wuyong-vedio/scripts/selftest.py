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
        for action in ("--help", "init", "render", "analyze", "validate", "plan", "compose", "verify",
                       "search-assets", "fetch-assets", "register-image", "blender-doctor",
                       "render-3d", "polyhaven-search", "polyhaven-fetch",
                       "vhs-doctor", "render-vhs", "manim-doctor", "render-manim",
                       "effectcraft-doctor", "render-effectcraft", "auto-editor-doctor",
                       "rough-cut", "autopilot", "workbench", "reburn-captions",
                       "synthesize-sfx", "loudnorm"):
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

    def test_native_tools_without_node_and_layered_doctor(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(media, "NODE", Path(temp)), \
                patch.dict(media.os.environ), patch.object(media.shutil, "which") as lookup:
            lookup.side_effect = lambda name: "/usr/bin/" + name if name in ("ffmpeg", "ffprobe") else None
            media.configure()
            with self.assertRaisesRegex(SystemExit, "Node"):
                media.configure(require_node=True)
            with patch.object(media, "run", return_value="ffmpeg version 9.0\n"):
                report = media.layered_doctor()
                self.assertEqual(report["native_ffmpeg_pipeline"]["status"], "ok")
                self.assertFalse(report["web_engines"]["ready"])
            lookup.side_effect = lambda name: None
            with self.assertRaisesRegex(SystemExit, "ffmpeg, ffprobe"):
                media.configure()

    def test_timeline_project_rejects_silent_or_missing_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            (project / "timeline.json").write_text(
                '{"schema_version":1,"canvas":{"width":320,"height":180},"fps":{"num":24,"den":1},'
                '"duration_us":1000000,"scenes":[{"id":"s1","start_sample":0,"end_sample":24000}]}',
                encoding="utf-8",
            )
            bad_info = {"streams": [{"codec_type": "video", "width": 320, "height": 180}], "format": {"duration": "1.0"}}
            with self.assertRaisesRegex(ValueError, "without an audio track"):
                media._verify_timeline_project_output(project, project / "out.mp4", bad_info, False)

    def test_nonfinite_audio_and_video_duration(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            (project / "index.html").touch()
            audio = project / "voice.wav"
            audio.touch()
            args = SimpleNamespace(project=project, output=project / "out.mp4", audio=audio)
            for video, voice in (("inf", "1"), ("1", "nan"), ("1", "inf"), ("nan", "1")):
                with patch.object(media, "run", side_effect=[None, voice]), \
                        patch.object(media, "probe", return_value={"format": {"duration": video}}), \
                        self.assertRaises(ValueError):
                    media.render(args, None)


def load_tests(loader, tests, pattern):
    suite = Path(__file__).resolve().parents[1] / "selftests"
    # The probe-dependent integration suite remains a separate, explicit check.
    for name in ("test_timeline.py", "test_compose.py", "test_captions_bgm.py",
                 "test_media_sources.py", "test_registry_projects.py",
                 "test_blender_plugin.py", "test_polyhaven.py", "test_shot_plugins.py", "test_sfx_qc.py",
                 "test_canvas_renderer.py", "test_workbench_cache.py", "test_autopilot.py"):
        if (suite / name).is_file():
            tests.addTests(loader.discover(str(suite), pattern=name))
    return tests


if __name__ == "__main__":
    unittest.main()
