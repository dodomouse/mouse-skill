"""Run explicitly after external-projects/media.py setup --only video."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import media


class AnalysisTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.folder)
        self.video = self.folder / "中文 source.mp4"
        self.output = self.folder / "breakdown"

    def analyze(self):
        raw = subprocess.check_output([sys.executable, SCRIPTS / "media.py", "analyze",
                                       self.video, self.output], text=True)
        self.assertEqual(json.loads(raw)["status"], "pending_visual_review")
        self.assertIn("pending_visual_review", (self.output / "VIDEO.md").read_text(encoding="utf-8"))
        return json.loads((self.output / "structure.json").read_text(encoding="utf-8"))

    def test_timed_cuts_audio_and_frames(self):
        media.configure()
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=160x90:r=24:d=1",
            "-f", "lavfi", "-i", "color=white:s=160x90:r=24:d=1",
            "-f", "lavfi", "-i", "sine=frequency=330:duration=2",
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a", self.video,
        ], check=True)
        data = self.analyze()
        self.assertEqual(data["candidate_cuts_seconds"], [1.0])
        self.assertIsNotNone(data["audio"]["mean_volume_db"])
        self.assertEqual([shot["samples"] for shot in data["timeline_seconds"]], [3, 3])
        self.assertTrue((self.output / "shots_manifest.json").is_file())

    def test_overview_includes_tail_without_audio(self):
        media.configure()
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=160x90:r=2:d=210",
            "-f", "lavfi", "-i", "color=white:s=160x90:r=2:d=30",
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", self.video,
        ], check=True)
        data = self.analyze()
        self.assertIsNone(data["audio"])
        grid = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", self.output / "storyboard.jpg",
            "-vf", "scale=4:5:flags=neighbor", "-f", "rawvideo", "-pix_fmt", "gray", "-"
        ])
        self.assertLess(grid[0], 20)
        self.assertGreater(grid[-1], 235)

    def test_reject_changed_probe_and_existing_directory(self):
        self.video.write_bytes(b"invalid")
        probe = self.folder / "GPT-code-video-skills/scripts/reverse_video_probe.py"
        probe.parent.mkdir(parents=True)
        probe.write_text("raise RuntimeError('must never execute')", encoding="utf-8")
        for message in ("Missing or changed video probe", "Choose a new output directory"):
            result = subprocess.run(
                [sys.executable, SCRIPTS / "analyze.py", self.video, self.output],
                env={**os.environ, "MOUSE_MEDIA_HOME": str(self.folder)}, capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(message, result.stderr)
            if not self.output.exists():
                self.output.mkdir()


if __name__ == "__main__":
    unittest.main()
