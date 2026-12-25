"""Offline edit contracts using actual WAV files and deterministic probe replies."""
from fractions import Fraction
import hashlib
import json
from math import ceil
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import timeline


def write(name, value):
    Path(name).write_text(json.dumps(value), encoding="utf-8")


class TimelineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder.name)
        self.tts = dict(model="mlx-audio", voice="zf_xiaobei", language="zh", speed=1.0)
        self.scenes = [dict(id="s1", text="测试", asset_ids=["a"], pause_ms=12)]
        self.board = dict(schema_version=1, scenes=self.scenes, tts=self.tts, mode="audio_first",
                          canvas=dict(width=1280, height=720), fps=dict(num=30000, den=1001))
        Path("media").write_bytes(b"mock probe input")
        self.asset = dict(id="a", path="media", kind="image", rights_status="verified",
                          sha256=timeline.sha256("media"))
        self.items = [self.asset]
        self.rate, self.n = 44100, 5003
        with wave.open("take.wav", "wb") as wav:
            wav.setparams((1, 2, self.rate, 0, "NONE", ""))
            wav.writeframes(b"\x01\x01" * self.n)
        probe = patch.object(timeline, "_probe", return_value={"streams": [{"width": 32, "height": 16}]})
        self.mock = probe.start()
        self.addCleanup(probe.stop)

    def video(self, windows):
        self.asset.update(kind="video")
        self.scenes[:] = [dict(id=f"cue{i}", text="解说", window_us=w) for i, w in enumerate(windows)]
        self.board = dict(schema_version=1, mode="video_first", source_id="a", tts=self.tts, scenes=self.scenes)
        # DTS-based duration would lose the final frame. The source starts at 1s.
        streams = [dict(codec_type="video", width=640, height=480, avg_frame_rate="4/1",
                        time_base="1/1000", duration_ts=800),
                   dict(codec_type="audio", start_time="1.125")]
        frames = [dict(best_effort_timestamp=pts, pkt_duration=200) for pts in (1000, 1100, 1300, 1800)]
        self.mock.side_effect = lambda *args: {"streams": streams, "frames": frames}

    def validate(self):
        write("board.json", self.board)
        write("assets.json", dict(schema_version=1, items=self.items))
        return timeline.validate("board.json", "assets.json", "jobs.json")

    def prepare(self):
        jobs = self.validate()["jobs"]
        rows = [dict(id=j["id"], text_hash=hashlib.sha256(j["text"].encode()).hexdigest(),
                     wav="take.wav", sha256=timeline.sha256("take.wav"), sample_count=self.n,
                     rate=self.rate, **self.tts, status="ok") for j in jobs]
        takes = dict(schema_version=1, jobs_sha256=timeline.sha256("jobs.json"), takes=rows)
        write("takes.json", takes)
        return takes

    def plan(self, transcript=None, words=None):
        return timeline.plan("board.json", "assets.json", "takes.json", "timeline.json", transcript, words)

    def test_mixed_shots_and_legacy_shape(self):
        for name, kind in (("b", "image"), ("stock.webm", "video")):
            Path(name).write_bytes(name.encode())
            self.items.append(dict(self.asset, id=name.split(".")[0], path=name, kind=kind,
                                   sha256=timeline.sha256(name)))
        card = dict(title="概要", points=["一", "二"])
        self.scenes.extend([
            dict(id="zoom", text="二", shot_type="ken_burns", asset_ids=["b"]),
            dict(id="shot", text="三", shot_type="stock_video", asset_ids=["stock"]),
            dict(id="split", text="四", shot_type="split_screen", asset_ids=["a", "b"]),
            dict(id="card", text="五", shot_type="data_card", card=card),
        ])
        # WebM with millisecond PTS and an apparent 999 ms duration.
        pts = [Fraction(round(i * 1000 / 24), 1000) for i in range(24)]
        source = (None, None, Fraction(24), pts, Fraction(999, 1000))
        with patch.object(timeline, "_video", return_value=source):
            self.assertEqual(timeline._stock_span(Path("stock.webm"), "unused"), 1)
            self.prepare()
            plan = self.plan()
            self.assertEqual(timeline.revalidate("timeline.json"), plan)
        old, zoom, shot, split, last = plan["scenes"]
        self.assertNotIn("shot_type", old)
        self.assertEqual(zoom["zoom"], 1.12)
        self.assertEqual((shot["image"], shot["clip_in_us"]), ("stock.webm", 0))
        self.assertEqual((split["image"], split["second_image"]), ("media", "b"))
        self.assertEqual((last["image"], last["card"]), (None, card))

    def test_stock_video_must_cover_quantized_frame_span_including_pause(self):
        self.scenes[0].update(shot_type="stock_video", clip_in_us=100000)
        self.asset["kind"] = "video"
        # The take itself fits in 130 ms but ceil(125.4ms * fps) needs 4 frames.
        with patch.object(timeline, "_stock_span", return_value=Fraction(230, 1000)):
            self.prepare()
            with self.assertRaisesRegex(ValueError, "too short"):
                self.plan()
        self.assertFalse(Path("timeline.json").exists())

    def test_card_only_without_media(self):
        self.items.clear()
        self.scenes[:] = [dict(id="intro", text="示例", shot_type="data_card", asset_ids=[],
                              card=dict(title="概览", points=["数据"]))]
        self.prepare()
        self.assertIsNone(self.plan()["scenes"][0]["image"])
        self.mock.assert_not_called()

    def test_reject_mixed_shot_fields(self):
        for change in (dict(shot_type="filter"), dict(zoom=1.1), dict(shot_type="ken_burns", zoom=1.6),
                       dict(shot_type="stock_video", clip_in_us=-1), dict(shot_type="stock_video"),
                       dict(shot_type="split_screen"), dict(shot_type="split_screen", asset_ids=["a","a"]),
                       dict(shot_type="data_card", card=dict(title="x", points=["text"])),
                       dict(shot_type="data_card", asset_ids=[], card=dict(title="a\nb", points=["text"])),
                       dict(shot_type="data_card", asset_ids=[], card=dict(title="x", points=[], code="x"))):
            with self.subTest(change=change), patch.dict(self.scenes[0], change), self.assertRaises(ValueError):
                self.validate()
        self.mock.assert_not_called()
        self.video([[0, 100000]])
        with patch.dict(self.scenes[0], shot_type="still"), self.assertRaises(ValueError):
            self.validate()

    def test_ledger_rejects_missing_or_invalid_evidence(self):
        for provider in timeline.SOURCES:
            with patch.dict(self.asset, source=provider), self.assertRaises(ValueError):
                self.validate()
        forged = dict(source="host-imagegen", source_url="fake.json", author="test", license="CC0",
                      attribution="someone", modifications="none", license_url="fake.json",
                      fetched_at="2026-01-01T00:00:00Z",
                      probe=dict(width=32, height=16, codec="png", duration_us=0))
        with patch.dict(self.asset, forged), self.assertRaisesRegex(ValueError, "receipt"):
            self.validate()
        Path(".media-cache").mkdir()
        Path("media").rename(".media-cache/demo")
        with patch.dict(self.asset, path=".media-cache/demo"), self.assertRaisesRegex(ValueError, "provider"):
            self.validate()

    def words(self, tokens):
        write("asr.json", dict(schema_version=1, engine="mlx-whisper", language="zh", duration=0.2,
                               text="测试", segments=[], words=[dict(word=w, start=s, end=e)
                                                            for w, s, e in tokens]))
        row = dict(id="cue0", wav_sha256=timeline.sha256("take.wav"), transcript="asr.json",
                   transcript_sha256=timeline.sha256("asr.json"))
        write("words.json", dict(schema_version=1, takes_sha256=timeline.sha256("takes.json"), items=[row]))

    def test_narrator_word_times_are_shifted_and_rechecked(self):
        self.video([[200000, 500000]])
        self.scenes[0]["text"] = "测试"
        self.prepare()
        self.words([("测", 0, 0.05), ("试", 0.06, 0.1)])
        plan = self.plan(words="words.json")
        self.assertEqual(plan["cues"][0]["words"][-1], dict(word="试", start_us=260000, end_us=300000))
        self.assertEqual(timeline.revalidate("timeline.json"), plan)
        write("asr.json", dict(schema_version=1))
        with self.assertRaisesRegex(ValueError, "mismatched"):
            timeline.revalidate("timeline.json")

    def test_narrator_rejects_reused_source_or_out_of_bounds_and_falls_back_for_missing_word(self):
        self.video([[200000, 500000]])
        self.scenes[0]["text"] = "测试"
        self.prepare()
        self.words([("测", 0, 0.05), ("试", 0.06, 0.13)])
        with self.assertRaisesRegex(ValueError, "bounds"):
            self.plan(words="words.json")
        self.words([("测", 0, 0.05)])
        with self.assertRaisesRegex(ValueError, "mismatched"):
            self.plan("asr.json", "words.json")
        self.assertNotIn("words", self.plan(words="words.json")["cues"][0])

    def test_instruct_overrides_and_take_contract(self):
        self.tts.update(model="qwen3-tts", instruct="平静")
        self.scenes.append(dict(self.scenes[0], id="s2", instruct="强调重点"))
        takes = self.prepare()
        jobs = json.loads(Path("jobs.json").read_text())["jobs"]
        self.assertEqual([j["instruct"] for j in jobs], ["平静", "强调重点"])
        with self.assertRaisesRegex(ValueError, "match"):
            self.plan()
        del takes["takes"][1]["instruct"]
        write("takes.json", takes)
        with self.assertRaisesRegex(ValueError, "Malformed"):
            self.plan()
        takes["takes"][1]["instruct"] = "强调重点"
        write("takes.json", takes)
        self.assertEqual(len(self.plan()["scenes"]), 2)

    def test_instruct_absence_and_validation(self):
        for bad in (" ", "foo\nbar", "", "a"*513):
            with patch.dict(self.tts, instruct=bad), self.assertRaises(ValueError):
                self.validate()
        takes = self.prepare()
        self.assertNotIn("instruct", json.loads(Path("jobs.json").read_text())["jobs"][0])
        takes["takes"][0]["instruct"] = "unexpected"
        write("takes.json", takes)
        with self.assertRaisesRegex(ValueError, "Malformed"):
            self.plan()

    def test_original_word_punctuation_and_ambiguous_split(self):
        self.video([[200000, 500000]])
        self.scenes[0]["text"] = "“测，  试！”"
        self.prepare()
        self.words([("测", 0, .04), ("试", .06, .1)])
        words = self.plan(words="words.json")["cues"][0]["words"]
        self.assertEqual([w["word"] for w in words], ["“测，  ", "试！”"])
        tokens = [dict(word="a"), dict(word="b")]
        slices = timeline._original_words(" A, B!", tokens)
        self.assertEqual("".join(w["word"] for w in slices), " A, B!")
        self.assertIsNone(timeline._original_words("ß", [dict(word="s")]*2))

    def test_no_cumulative_rounding(self):
        self.scenes[:] = [dict(self.scenes[0], id=f"s{i}") for i in range(100)]
        self.prepare()
        plan = self.plan()
        step = Fraction(self.n, self.rate) + Fraction(12, 1000)
        fps = Fraction(30000, 1001)
        for i, clip in enumerate(plan["scenes"]):
            self.assertEqual(clip["start_sample"], round(i * step * 48000))
            self.assertEqual(clip["start_frame"], round(i * step * fps))
        self.assertEqual(plan["total_frames"], ceil(100 * step * fps))
        self.assertGreaterEqual(plan["total_samples"], plan["scenes"][-1]["end_sample"])
        self.assertEqual(plan, timeline.revalidate("timeline.json"))
        with self.assertRaises(FileExistsError):
            self.plan()

    def test_video_pts_and_window_padding(self):
        self.video([[0, 200000], [310000, 970000]])
        self.prepare()
        plan = self.plan()
        self.assertEqual(plan["source"]["start_us"], 1000000)
        self.assertEqual(plan["source"]["audio_offset_us"], 125000)
        self.assertEqual(plan["total_samples"], 48000)
        self.assertEqual(plan["duration_us"], 1000000)
        self.assertEqual(plan["scenes"][1]["start_frame"], 2)
        self.assertEqual(plan["scenes"][1]["start_sample"], 14880)
        self.assertLess(plan["scenes"][1]["end_sample"], plan["total_samples"])

    def test_reject_overlap_out_of_bounds_and_overflow(self):
        for windows in ([[0, 250000], [240000, 300000]], [[900000, 1000001]]):
            self.video(windows)
            with self.assertRaisesRegex(ValueError, "window"):
                self.validate()
        self.video([[0, 100000]])
        self.prepare()
        with self.assertRaisesRegex(ValueError, "needs_rewrite"):
            self.plan()
        self.assertFalse(Path("timeline.json").exists())

    def test_revalidate_tamper_and_media_drift(self):
        self.prepare()
        plan = self.plan()
        for key in ("end_sample", "end_frame"):
            plan["scenes"][0][key] += 1
            write("timeline.json", plan)
            with self.assertRaisesRegex(ValueError, "changed"):
                timeline.revalidate("timeline.json")
            plan["scenes"][0][key] -= 1
        write("timeline.json", plan)
        for path in ("take.wav", "media"):
            original = Path(path).read_bytes()
            Path(path).write_bytes(original + b"!")
            with self.assertRaisesRegex(ValueError, "digest"):
                timeline.revalidate("timeline.json")
            Path(path).write_bytes(original)

    def test_provenance(self):
        takes = self.prepare()
        for key, bad in [("text_hash", "0"*64), ("model", "other"), ("status", "needs_rewrite"),
                         ("sample_count", 1), ("rate", 22050), ("script", "x")]:
            write("takes.json", dict(takes, takes=[{**takes["takes"][0], key: bad}]))
            with self.assertRaises(ValueError):
                self.plan()
        write("takes.json", dict(takes, jobs_sha256="0"*64))
        with self.assertRaisesRegex(ValueError, "jobs digest"):
            self.plan()

    def test_transcript_references_without_guessing(self):
        self.prepare()
        data = dict(schema_version=1, engine="mlx-whisper", language="zh", duration=1.0, words=[],
                    text="甲乙", segments=[dict(start=0, end=0.1, text="甲"), dict(start=0.3, end=1, text="乙")])
        write("asr.json", data)
        plan = self.plan("asr.json")
        self.assertEqual(plan["scenes"][0]["transcript_segments"], [0])
        self.assertEqual(plan["cues"][0]["text"], self.scenes[0]["text"])
        write("asr.json", dict(data, words=[dict(start=0, end=2, word="甲")]))
        with self.assertRaises(ValueError):
            timeline.revalidate("timeline.json")

    def test_reject_unapproved_media_and_unknown_code_fields(self):
        for changes in [dict(rights_status="unknown"), dict(filter="arbitrary"), dict(path="../media"),
                        dict(path=str(Path("media").resolve())), dict(path="https://example.invalid")]:
            with patch.dict(self.asset, changes), self.assertRaises(ValueError):
                self.validate()
        with patch.dict(self.tts, dict(speed=float("nan"))), self.assertRaises(ValueError):
            self.validate()
        self.mock.assert_not_called()

    def test_reject_symlink_ancestors_and_output(self):
        Path("safe").mkdir()
        try:
            Path("link").symlink_to("safe", target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        with self.assertRaises(ValueError):
            timeline.safe_path("link/output.json")
        Path("jobs.json").symlink_to("safe/new.json")
        with self.assertRaises(ValueError):
            self.validate()
        self.assertFalse(Path("safe/new.json").exists())


if __name__ == "__main__":
    unittest.main()
