"""Local deterministic fixtures only. No installed TTS model is required."""
from array import array
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compose
import timeline


class Offline(unittest.TestCase):
    def test_card_text_is_data_not_filter_syntax(self):
        card = {"title": r"{\pos(0,0)}New", "points": ["x':;[0]foo\nDialogue: bad"]}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.object(compose, "_chinese_font", return_value=None):
                with self.assertRaisesRegex(ValueError, "Chinese font"):
                    compose._card_file(folder/"missing.ass", card, 320, 180)
            with patch.object(compose, "_chinese_font", return_value="Songti SC"):
                plan = {"canvas": {"width": 320, "height": 180}, "fps": {"num": 25, "den": 1},
                        "scenes": [dict(shot_type="data_card", start_frame=0, end_frame=25, card=card)]}
                filters = []
                compose._shots(plan, folder, [], filters)
                self.assertNotIn("foo", ";".join(filters))
                data = (folder/"card0.ass").read_text(encoding="utf-8")
                self.assertNotIn(r"\pos(0,0)", data)
                self.assertNotIn("\nDialogue: bad", data)

    def test_resampler_tolerance_preserves_track_and_next_line(self):
        plan = dict(total_samples=41, scenes=[
            dict(id="a", wav="a.wav", start_sample=5, end_sample=15),
            dict(id="b", wav="b.wav", start_sample=25, end_sample=35)])
        for offset in (-4, -2, 2, 4, -5, 5):
            with self.subTest(offset=offset), patch.object(compose, "_pcm", side_effect=[
                    array("h", [90]) * (10 + offset), array("h", [60]) * 10]):
                if abs(offset) > 4:
                    with self.assertRaisesRegex(ValueError, "Inconsistent"):
                        compose._narration(plan)
                    continue
                track = compose._narration(plan)
                self.assertEqual(len(track), 41)
                self.assertEqual(track[25:35].tolist(), [60]*10)
                self.assertFalse(any(track[min(15, 15+offset):25]))

    def test_subtitles_are_plain_text_and_cannot_add_cues(self):
        cue = {"text": "{\\an8}<font> &\n\n1", "start_us": 1500, "end_us": 1000000}
        plan = {"cues": [cue], "duration_us": 1000000}
        data = compose._srt(plan)
        self.assertNotIn(b"{", data)
        self.assertNotIn(b"<", data)
        self.assertNotIn(b"\\", data)
        self.assertEqual(data.count(b"\n\n"), 1)
        plan["cues"].append(cue)
        with self.assertRaises(ValueError):
            compose._srt(plan)

    def test_ass_author_cannot_inject_overrides(self):
        cue = dict(text=r"{\pos(0,0)} Hi", start_us=0, end_us=1000000,
                   words=[dict(word=r"{\pos(0,0)} ", start_us=0, end_us=500000),
                          dict(word="Hi", start_us=600000, end_us=1000000)])
        ass = compose._karaoke(dict(canvas=dict(width=320, height=180), cues=[cue]), "Songti SC")
        self.assertNotIn(rb"\pos", ass)
        self.assertIn(b"0:00:00.50,0:00:00.60", ass)
        self.assertEqual(ass.count(rb"{\1c"), 2)

    def test_duck_ramp_and_limiter(self):
        plan = {"source": {"path": "unused", "has_audio": True, "audio_offset_us": 0},
                "mix": {"duck_db": -14},
                "scenes": [{"start_sample": 5000, "end_sample": 15000}]}
        speech = array("h", [0]) * 20000
        speech[5600] = 32767
        with patch.object(compose, "_pcm", return_value=array("h", [32767]) * len(speech)):
            mixed = compose._mix(plan, speech)
        self.assertTrue(mixed[0] > mixed[2500] > mixed[5000])
        self.assertTrue(mixed[-1] > mixed[-2500] > mixed[-5000])
        self.assertEqual(mixed[5600], 31000)

    def test_revalidate_before_any_output(self):
        with patch.object(timeline, "revalidate", side_effect=ValueError("stale input")), \
                patch.object(compose, "_ffmpeg") as run:
            with self.assertRaisesRegex(ValueError, "stale"):
                compose.compose("bad.json", "unused")
            run.assert_not_called()


def ffmpeg(*args):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-n", *args], timeout=30)


def tone(samples, freq):
    return abs(sum(v * math.sin(2 * math.pi * freq * i / 48000)
                   for i, v in enumerate(samples))) / len(samples)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "FFmpeg and FFprobe required for real media tests")
class Media(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)

    def test_resample_22050_at_fractional_sample_offset(self):
        ffmpeg("-f", "lavfi", "-i", "sine=frequency=330:sample_rate=22050:duration=2",
               "-af", "atrim=end_sample=22051", "fractional.wav")
        origin = Fraction(1000013, 1000000)
        start, end = round(origin*48000), round((origin+Fraction(22051, 22050))*48000)
        take = dict(id="a", wav="fractional.wav", start_sample=start, end_sample=end)
        signal = compose._narration(dict(total_samples=end+10, scenes=[take]))
        self.assertEqual(len(signal), end+10)
        self.assertFalse(any(signal[:start]))
        self.assertFalse(any(signal[end:]))
        self.assertGreater(tone(signal[end-4800:end], 330), 1500)

    def prepare(self, source, scenes, extra=()):
        tts = dict(model="mlx-audio", voice="zf_xiaobei", language="zh", speed=1.0)
        board = dict(schema_version=1, scenes=scenes, tts=tts)
        if source:
            board.update(mode="video_first", source_id="pic")
        else:
            board.update(mode="audio_first", fps={"num": 60000, "den": 1001},
                         canvas={"width": 320, "height": 180})
            ffmpeg("-f", "lavfi", "-i", "color=black:s=160x90", "-frames:v", "1", "cover.png")
        path = source or "cover.png"
        item = dict(id="pic", kind="video" if source else "image", path=path,
                    sha256=timeline.sha256(path), rights_status="verified")
        Path("board.json").write_text(json.dumps(board))
        items = [item] + [dict(id=key, kind=kind, path=filename, sha256=timeline.sha256(filename),
                               rights_status="verified") for key, kind, filename in extra]
        Path("assets.json").write_text(json.dumps(dict(schema_version=1, items=items)))
        timeline.validate("board.json", "assets.json", "jobs.json")
        ffmpeg("-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=24000:duration=1", "test.wav")
        takes = [dict(id=s["id"], text_hash=hashlib.sha256(s["text"].encode()).hexdigest(),
                      wav="test.wav", sha256=timeline.sha256("test.wav"), sample_count=24000,
                      rate=24000, **tts, status="ok") for s in scenes]
        payload = dict(schema_version=1, jobs_sha256=timeline.sha256("jobs.json"), takes=takes)
        Path("takes.json").write_text(json.dumps(payload))
        timeline.plan("board.json", "assets.json", "takes.json", "plan.json")

    def test_mixed_shots_on_one_fractional_timeline(self):
        ffmpeg("-f", "lavfi", "-i", "color=white:s=160x180", "-frames:v", "1", "white.png")
        ffmpeg("-f", "lavfi", "-i", "color=black:s=160x90,drawbox=x=50:y=25:w=60:h=40:c=white:t=fill",
               "-frames:v", "1", "box.png")
        ffmpeg("-f", "lavfi", "-i", "color=red:s=160x90:r=24:d=3",
               "-f", "lavfi", "-i", "sine=frequency=250:duration=3", "-vf",
               "drawbox=c=blue:t=fill:enable='gte(t,1)'", "stock.mp4")
        scenes = [
            dict(id="a", text="开场", shot_type="still", asset_ids=["pic"]),
            dict(id="b", text="推进", shot_type="ken_burns", zoom=1.45, asset_ids=["box"]),
            dict(id="c", text="片段", shot_type="stock_video", clip_in_us=1000000, asset_ids=["stock"]),
            dict(id="d", text="分屏", shot_type="split_screen", asset_ids=["pic", "white"]),
        ]
        if compose._chinese_font():
            scenes.append(dict(id="e", text="卡片", shot_type="data_card",
                               card=dict(title="测试标题", points=["数据一", "数据二"])))
        self.prepare(None, scenes, [("white", "image", "white.png"), ("stock", "video", "stock.mp4"),
                                    ("box", "image", "box.png")])
        film = compose.compose("plan.json", "delivery")["video"]
        report = compose.verify("plan.json", film, "review")
        self.assertEqual(report["frames"], len(scenes)*60)
        self.assertEqual(len(report["qc"]["midpoint_frames"]), len(scenes))
        self.assertTrue(Path(report["qc"]["contact_sheet"]).is_file())

        def frame(second):
            return ffmpeg("-ss", str(second), "-i", film, "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-")

        self.assertLess(max(frame(0.5)[:320*100*3]), 10)
        self.assertGreater(sum(x > 225 for x in frame(1.9)), sum(x > 225 for x in frame(1.1)))
        red, _, blue = frame(2.4)[:3]
        self.assertGreater(blue-red, 180)
        self.assertLess(tone(compose._pcm(film, "mov", 144000)[108000:120000], 250), 30)
        split = frame(3.5)
        self.assertLess(split[(320*90+80)*3], 10)
        self.assertGreater(split[(320*90+240)*3], 240)
        if len(scenes) == 5:
            card = frame(4.5)
            self.assertGreater(max(card[320*22*3:320*45*3]), 155)
            self.assertGreater(max(card[320*55*3:320*105*3]), 155)

    def test_video_first_preserves_background_and_recovers(self):
        ffmpeg("-f", "lavfi", "-i", "color=black:s=320x180:r=24:d=3", "-f", "lavfi", "-i",
               "sine=frequency=250:duration=3", "original.mp4")
        self.prepare("original.mp4", [dict(id="take", text="中文测试", evidence=["shot1"],
                                           window_us=[1000000, 2100000])])
        result = compose.compose("plan.json", "delivery")
        film = result["video"]
        report = compose.verify("plan.json", film, "review")
        self.assertEqual(report["frames"], 72)
        self.assertEqual(len(report["stills"]), 3)
        pcm = compose._pcm(film, "mov", 150000)
        before, during, after = (tone(pcm[n:n+12000], 250) for n in (12000, 60000, 108000))
        self.assertLess(during, 0.35 * min(before, after))
        self.assertGreater(during, 0.1 * before)
        self.assertGreater(tone(pcm[91200:96000], 1000), 1200)
        self.assertIn("00:00:01,000 --> 00:00:02,000", Path(result["srt"]).read_text())
        if result["burned"]:
            frame = ffmpeg("-ss", "1.5", "-i", film, "-frames:v", "1", "-f", "rawvideo",
                           "-pix_fmt", "gray", "-")
            self.assertGreater(max(frame), 100)
        with self.assertRaises(FileExistsError):
            compose.compose("plan.json", "delivery")

    def test_vfr_without_source_audio_and_detect_lost_tail(self):
        ffmpeg("-f", "lavfi", "-i", "color=red:s=160x90:r=24:d=3",
               "-vf", r"select=lt(n\,24)+not(mod(n\,2))", "-fps_mode", "vfr", "src.mp4")
        self.prepare("src.mp4", [dict(id="take", text="测试", evidence=["shot1"],
                                      window_us=[100000, 1600000])])
        result = compose.compose("plan.json", "out")
        report = compose.verify("plan.json", result["video"], "review")
        self.assertEqual(report["frames"], 48)
        self.assertLess(report["audio"]["aac_padding_samples"], 1024)
        # The duration and audio track remain unchanged, but the take's tail is lost.
        decode = compose._pcm
        def drop_tail(path, formats, *args):
            pcm = decode(path, formats, *args)
            if formats == "mov":
                pcm[48000:52800] = array("h", [0]) * 4800
            return pcm
        with patch.object(compose, "_pcm", side_effect=drop_tail):
            with self.assertRaisesRegex(ValueError, "tail mismatch"):
                compose.verify("plan.json", result["video"], "check")

    def test_audio_first_fractional_fps_and_caption_fallback(self):
        self.prepare(None, [dict(id=f"s{i}", text=f"话语{i}", asset_ids=["pic"])
                            for i in range(2)])
        with patch.object(compose, "_subtitle_filter", return_value=None):
            result = compose.compose("plan.json", "out")
        self.assertEqual(result["status"], "partial")
        report = compose.verify("plan.json", result["video"], "review")
        self.assertEqual(report["frames"], 120)
        self.assertEqual(report["audio"]["speech_tails"][-1]["last_active_block_end"], 96000)
        Path(result["srt"]).write_text("bad")
        with self.assertRaisesRegex(ValueError, "subtitle"):
            compose.verify("plan.json", result["video"], "again")


if __name__ == "__main__":
    unittest.main()
