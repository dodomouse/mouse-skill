"""Offline sound design and delivery tests, including real encoded media."""
from array import array
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compose
import project
import qc
import sfx_synth
import timeline


def write(path, data):
    Path(path).write_text(json.dumps(data), encoding="utf-8")


class Effects(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)

    def test_presets_repeatable_and_no_overwrite(self):
        for preset in sfx_synth.PRESETS:
            a = sfx_synth.synthesize_sfx(preset, preset)
            b = sfx_synth.synthesize_sfx(preset, preset+"-copy")
            self.assertEqual(a["sha256"], b["sha256"])
            with wave.open(a["wav"]) as wav:
                self.assertEqual(wav.getparams()[:3], (1, 2, 48000))
                pcm = array("h", wav.readframes(wav.getnframes()))
                if sys.byteorder != "little":
                    pcm.byteswap()
                self.assertGreater(max(pcm), 1000)
                if preset == "whoosh_fast":
                    self.assertEqual(pcm.index(max(pcm)), 4416)
            with self.assertRaises(FileExistsError):
                sfx_synth.synthesize_sfx(preset, preset)
        with self.assertRaises(ValueError):
            sfx_synth.synthesize_sfx("../escape", "bad")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            sfx_synth.synthesize_sfx("ui_pop", "bad", base_assets="ui_pop/assets.json")

    def fixture(self):
        a = sfx_synth.synthesize_sfx("whoosh_fast", "fx")
        b = sfx_synth.synthesize_sfx("ui_pop", "pop", base_assets=a["assets"])
        self.asset_path = b["assets"]
        self.fx = dict(id="sweep", asset_id="whoosh_fast", at_us=2000000,
                       sync_offset_us=a["sync_offset_us"], allow_speech_overlap=False)
        tts = dict(voice="demo", model="voxcpm2", speed=1, language="zh")
        text = "“你好，世界！”"
        scene = dict(id="n", text=text, shot_type="data_card", pause_ms=2200,
                     card=dict(title="示例", points=["时间轴", "声音"]))
        self.board = dict(schema_version=1, mode="audio_first", scenes=[scene], tts=tts,
                          fps=dict(num=25, den=1), canvas=dict(width=320, height=180),
                          motion_preset="product_launch", sfx=[self.fx])
        write("board.json", self.board)
        timeline.validate("board.json", self.asset_path, "jobs.json")
        take = dict(id="n", text_hash=hashlib.sha256(text.encode()).hexdigest(), wav=b["wav"],
                    sha256=b["sha256"], sample_count=6816, rate=48000, status="ok", **tts)
        write("takes.json", dict(schema_version=1, jobs_sha256=timeline.sha256("jobs.json"), takes=[take]))

    def plan(self, words=None):
        write("board.json", self.board)
        return timeline.plan("board.json", self.asset_path, "takes.json", "plan.json", narration_words=words)

    def test_sync_and_conflicts(self):
        self.fixture()
        for change, reason in [
            (dict(at_us=50000), "outside"), (dict(at_us=100000), "overlap"),
            (dict(at_us=2300000), "outside"), (dict(scene_id="n"), "storyboard"),
            (dict(asset_id="unknown"), "Missing"), (dict(gain_db=1), "storyboard"),
        ]:
            self.board["sfx"] = [dict(self.fx, **change)]
            with self.assertRaisesRegex(ValueError, reason):
                self.plan()
        self.board["sfx"] = [self.fx, dict(id="tail", asset_id="ui_pop", scene_id="n", anchor="end",
                                           allow_speech_overlap=False)]
        plan = self.plan()
        self.assertEqual(plan["sfx"][0]["start_sample"], 91584)
        self.assertEqual(plan["sfx"][1]["start_sample"], plan["scenes"][0]["end_sample"])
        Path("fx/whoosh_fast.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "digest"):
            timeline.revalidate("plan.json")

    @unittest.skipUnless(shutil.which("ffmpeg"), "Requires FFmpeg")
    def test_stereo_24_bit_and_duck(self):
        self.fixture()
        with wave.open("wide.wav", "wb") as wav:
            wav.setparams((2, 3, 24000, 0, "NONE", ""))
            wav.writeframes(bytes([0, 0, 32])*2*6000)
        ledger = timeline._load(self.asset_path)[0]
        ledger["items"][0].update(path="wide.wav", sha256=timeline.sha256("wide.wav"))
        write(self.asset_path, ledger)
        self.fx.update(allow_speech_overlap=True, at_us=92000)
        plan = self.plan()
        self.assertEqual(plan["sfx"][0]["end_sample"], 12000)
        pcm = compose._mix(plan, array("h", [0])*plan["total_samples"])
        self.assertGreater(pcm[4000], 0)
        self.assertGreater(pcm[11900], 3*pcm[4000])
        self.assertFalse(any(pcm[12000:]))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_normalize_steady_signal_and_black_detection(self):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=black:s=160x90:d=2", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=2", "-c:a", "aac", "quiet.mp4"],
                       timeout=30, check=True)
        result = qc.loudnorm_delivery("quiet.mp4", "louder.mp4")
        self.assertLessEqual(abs(result["after_lufs"] + 16), .5)
        self.assertEqual(result["status"], "ok")
        plan = dict(duration_us=2000000, scenes=[dict(start_frame=i, end_frame=i+10)
                                                for i in (0, 10, 20)])
        report = qc.inspect_delivery("louder.mp4", plan, "inspection")
        self.assertEqual(report["midpoint_frames"], [5, 15, 25])
        self.assertEqual(report["black_intervals"][0]["start"], 0)
        self.assertGreater(report["freeze_intervals"][0]["end"], 1.5)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_render_verify_and_loudnorm(self):
        if not compose._chinese_font():
            self.skipTest("ASS rendering needs libass and a Chinese font")
        self.fixture()
        self.board["caption_style"] = "ass_karaoke"
        write("asr.json", dict(schema_version=1, language="zh", engine="mlx-whisper",
              text="你好世界", duration=.142, segments=[], words=[
                  dict(start=0, end=.07, word="你好"), dict(start=.07, end=.14, word="世界")]))
        write("words.json", dict(schema_version=1, takes_sha256=timeline.sha256("takes.json"),
              items=[dict(id="n", wav_sha256=timeline.sha256("pop/ui_pop.wav"),
                          transcript="asr.json", transcript_sha256=timeline.sha256("asr.json"))]))
        plan = self.plan("words.json")
        result = compose.compose("plan.json", "out")
        self.assertIn("世界！”", Path(result["ass"]).read_text("utf-8"))
        video = result["video"]
        report = compose.verify("plan.json", video, "review")["qc"]
        self.assertTrue(Path(report["contact_sheet"]).read_bytes().startswith(b"\xff\xd8"))
        self.assertEqual(len(report["midpoint_frames"]), 1)
        self.assertTrue(report["freeze_intervals"])
        expected = compose._mix(plan, compose._narration(plan))
        self.assertGreater(max(expected[91584:101000]), 1000)
        self.assertTrue(any(compose._pcm(video, "mov", 101000)[91584:]))
        for engine in ("hyperframes", "remotion"):
            project.build("plan.json", engine, engine, lambda folder, *a, **kw: folder.mkdir())
            path = next(Path(engine).rglob("speech.wav"))
            self.assertEqual(compose._pcm(path, "wav", len(expected)), expected)
        normalized = qc.loudnorm_delivery(video, "normalized.mp4")
        self.assertEqual(timeline.sha256(video), result["sha256"])
        self.assertGreater(normalized["after_lufs"], normalized["before_lufs"])
        if abs(normalized["after_lufs"] + 16) > .5:
            self.assertEqual(normalized["status"], "partial")
            self.assertIn("integrated_lufs", normalized["deviations"])
        self.assertEqual(report["integrated_lufs"], round(normalized["before_lufs"], 1))
        with self.assertRaises(FileExistsError):
            qc.loudnorm_delivery(video, video)
        with self.assertRaises(ValueError):
            qc.loudnorm_delivery(video, "new.mp4", target_i="arbitrary")
        Path(result["ass"]).write_text("tampered")
        with self.assertRaisesRegex(ValueError, "ASS subtitle"):
            compose.verify("plan.json", video, "other")


if __name__ == "__main__":
    unittest.main()
