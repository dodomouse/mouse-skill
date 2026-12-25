"""End-to-end offline ledger, receipt, and generated project contracts."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import asset_registry
import media_sources
import project
import timeline


class Projects(unittest.TestCase):
    def test_timeline_templates_and_escaped_text(self):
        label = "</script><script>alert(1)</script>"
        scenes = [
            dict(shot_type="ken_burns", start_frame=0, end_frame=24),
            dict(shot_type="stock_video", clip_in_us=150000, start_frame=24, end_frame=48),
            dict(shot_type="split_screen", start_frame=48, end_frame=72),
            dict(shot_type="data_card", card=dict(title=label, points=[label]), start_frame=72, end_frame=96),
        ]
        cues = [dict(start_us=0, end_us=1000000, text=label),
                dict(start_us=1000000, end_us=2000000, text="分词",
                     words=[dict(word="分词", start_us=1100000, end_us=1800000)])]
        plan = dict(canvas=dict(width=640, height=360), fps=dict(num=24, den=1),
                    total_frames=96, scenes=scenes, cues=cues)
        html = project._hyperframes(plan, [["a.png"], ["b.mp4"], ["a.png", "c.jpg"], []])
        self.assertNotIn(label, html)
        for fragment in ('data-media-start="0.15"', 'id="w1-0"', 'src="c.jpg"', "ken_burns", "media/speech.wav"):
            self.assertIn(fragment, html)
        self.assertNotIn('id="w0-', html)
        jsx = (project.TEMPLATES / "timeline.jsx").read_text("utf-8")
        for fragment in ("timeline.json", "ken_burns", "trimBefore", "split_screen", "data_card",
                         "cue.words?.length", "cue.text", "media/speech.wav", "plan.total_frames"):
            self.assertIn(fragment, jsx)
        self.assertNotIn("dangerouslySetInnerHTML", jsx)

    def test_motion_presets_are_local_and_text_is_preserved(self):
        cue = dict(start_us=0, end_us=1000000, text="A,  B!", words=[
            dict(word="A,  ", start_us=0, end_us=400000),
            dict(word="B!", start_us=500000, end_us=900000)])
        plan = dict(canvas=dict(width=640, height=360), fps=dict(num=24, den=1),
                    total_frames=24, scenes=[], cues=[cue])
        jsx = (project.TEMPLATES / "timeline.jsx").read_text("utf-8")
        for preset in ("editorial_clean", "product_launch", "explainer_geometric", "kinetic_type"):
            html = project._hyperframes(dict(plan, motion_preset=preset), [])
            self.assertIn(preset, jsx)
            self.assertIn('id="w0-0">A,  </span>', html)
            self.assertIn("white-space:pre-wrap", html)
            self.assertNotIn("https://", html + jsx)
        cue["words"][0]["word"] = "a"
        self.assertIn("<strong>A,  B!</strong>", project._hyperframes(plan, []))

    def test_revalidate_before_project_creation(self):
        with patch.object(timeline, "revalidate", side_effect=ValueError), \
                patch.object(project, "_hyperframes") as renderer, self.assertRaises(ValueError):
            project.build("forged", "output", "hyperframes", None)
        renderer.assert_not_called()


@unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "Requires FFmpeg")
class Ledgers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
                        "color=red:s=64x48", "-frames:v", "1", "photo.png"], check=True, timeout=30)
        path = Path("photo.png")
        self.receipt = dict(schema_version="wuyong-image-receipt/v1", backend="host-imagegen",
                            status="artifact_verified", operation="generate", request_sha256="a"*64,
                            output=str(path.absolute()), sha256=timeline.sha256(path), bytes=path.stat().st_size,
                            format="PNG", width=64, height=48)
        self.args = SimpleNamespace(action="register-image", receipt="receipt.json", id="host",
                                    out_dir="import", base_assets=None, rights_confirmed=True)

    def test_reject_untrusted_receipt_or_missing_permission(self):
        for overrides in (dict(backend="standard-image-api"), dict(output="../outside.png"),
                          dict(sha256="e"*64), dict(height=80), dict(bytes=123), dict(format="JPEG")):
            Path("receipt.json").write_text(json.dumps(dict(self.receipt, **overrides)))
            with self.assertRaises(ValueError):
                asset_registry.execute(self.args)
        self.args.rights_confirmed = False
        with self.assertRaises(ValueError):
            asset_registry.execute(self.args)
        self.assertFalse(Path("import").exists())

    def test_register_credits_and_refresh_guard(self):
        Path("receipt.json").write_text(json.dumps(self.receipt))
        asset_registry.execute(self.args)
        doc, _ = timeline._load("import/assets.json")
        self.assertEqual(doc, timeline._load("import/credits.json")[0])
        self.assertIn("host-imagegen", Path("import/credits.md").read_text("utf-8"))
        self.assertEqual(doc["items"][0]["path"], "photo.png")
        self.assertEqual(doc["items"][0]["probe"]["width"], 64)
        with self.assertRaises(ValueError):
            asset_registry.execute(self.args)
        Path("photo.png").write_bytes(b"bad")
        with self.assertRaises(ValueError):
            asset_registry.validate_record(doc["items"][0])

    def test_fetch_via_mock_transport(self):
        data = dict(results=[dict(license="by", license_url="https://creativecommons.org/licenses/by/4.0/",
                                  title="Photo", creator="Author", url="https://live.staticflickr.com/x.jpg",
                                  foreign_landing_url="https://www.flickr.com/photos/1")])
        args = SimpleNamespace(action="fetch-assets", query="photo", kind="image", sources=["openverse"],
                               limit=1, out_dir="fetched", base_assets=None)
        with patch.object(media_sources, "_CACHE", {}), patch.object(
                media_sources, "_request", side_effect=[("application/json", json.dumps(data).encode()),
                                                        ("image/png", Path("photo.png").read_bytes())]):
            args.id = [media_sources.search("photo", "image", ["openverse"], 1)["results"][0]["id"]]
            asset_registry.execute(args)
        row = timeline._load("fetched/assets.json")[0]["items"][0]
        self.assertEqual(row["rights_status"], "verified")
        self.assertEqual(row["license"], "CC-BY-4.0")
        self.assertEqual(timeline.sha256(row["path"]), row["sha256"])
        self.assertIn("Author", Path("fetched/credits.md").read_text("utf-8"))
        with self.assertRaises(ValueError):
            asset_registry.validate_record(dict(row, license="missing"))

    def test_video_container_must_match_mime(self):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
                        "color=blue:s=64x48:r=25:d=1", "test.mp4"], check=True, timeout=30)
        real = Path("test.mp4").absolute()
        self.assertEqual(asset_registry._decode(real, "video")["duration_us"], 1000000)
        wrong = real.rename("wrong.webm").absolute()
        with self.assertRaises(ValueError):
            asset_registry._decode(wrong, "video")


if __name__ == "__main__":
    unittest.main()
