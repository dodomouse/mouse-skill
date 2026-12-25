"""Local media fixtures for clean masters, subtitle-only edits and bed mixing."""
from array import array
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bgm
import captions
import compose
import test_compose as fixture
import timeline


def read(path):
    return json.loads(Path(path).read_bytes())


def aac_packets(path):
    probe = compose._probe(path, "packet=data_hash", "-select_streams", "a:0",
                           "-show_packets", "-show_data_hash", "sha256")
    return [packet["data_hash"] for packet in probe["packets"]]


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe required")
class CaptionsAndBed(unittest.TestCase):
    # Reuse the real per-take audio fixture without inheriting its test cases.
    setUp = fixture.Media.setUp
    prepare = fixture.Media.prepare

    def delivery(self):
        if not compose._chinese_font():
            self.skipTest("Subtitle burning needs libass and a Chinese font")
        self.prepare(None, [dict(id="line", text="原稿", asset_ids=["pic"])])
        return compose.compose("plan.json", "delivery", caption_preset="clean_sans")

    def test_clean_master_has_no_captions_and_tampering_blocks_both_paths(self):
        result = self.delivery()
        receipt = read("delivery/receipt.json")
        clean, film = Path("delivery/film_clean.mp4"), Path("delivery/film.mp4")
        self.assertEqual(Path(receipt["clean_video"]).resolve(), clean.resolve())
        self.assertEqual(Path(receipt["timeline_path"]).resolve(), Path("plan.json").resolve())
        self.assertEqual(receipt["clean_sha256"], timeline.sha256(clean))
        self.assertEqual(receipt["caption_preset"], "clean_sans")
        self.assertEqual(Path(result["video"]).resolve(), film.resolve())
        self.assertEqual(compose.verify("plan.json", film, "review")["status"], "ok")

        def frame_peak(path):
            return max(fixture.ffmpeg("-ss", "0.5", "-i", path, "-frames:v", "1",
                                      "-pix_fmt", "gray", "-f", "rawvideo", "-"))
        self.assertLess(frame_peak(clean), 10)
        self.assertGreater(frame_peak(film), 100)
        with clean.open("ab") as stream:
            stream.write(b"tampered")
        with self.assertRaises(ValueError):
            compose.verify("plan.json", film, "changed")
        with self.assertRaises(ValueError):
            captions.reburn_captions("delivery", "blocked")

    def test_reburn_languages_presets_and_exact_audio_copy(self):
        delivery = self.delivery()
        packets = aac_packets(delivery["clean_video"])
        self.assertGreater(len(packets), 1)
        self.assertEqual(aac_packets(delivery["video"]), packets)
        timeline._write("patch.json", dict(schema_version=1, cues=[dict(id="line", zh="你好", en="Hello")]))
        self.assertEqual(tuple(captions.PRESETS), ("clean_sans", "cinema", "warm_gold", "tech_cyan"))
        popen = subprocess.Popen

        def media_only(command, *args, **kwargs):
            self.assertIn(Path(command[0]).stem.lower(), ("ffmpeg", "ffprobe", "fc-list"))
            return popen(command, *args, **kwargs)

        for lang, preset, expected in [("zh", "cinema", "你好"), ("en", "warm_gold", "Hello"),
                                       ("both", "tech_cyan", "你好\nHello")]:
            with self.subTest(lang=lang), patch.object(subprocess, "Popen", side_effect=media_only):
                result = captions.reburn_captions("delivery", lang, captions_patch="patch.json",
                                                   lang=lang, caption_preset=preset)
                receipt = read(Path(lang) / "reburn_receipt.json")
                self.assertEqual(receipt["caption_preset"], preset)
                self.assertEqual(receipt["lang"], lang)
                self.assertTrue(receipt["audio_copy_verified"])
                self.assertEqual(receipt["srt_sha256"], timeline.sha256(result["srt"]))
                self.assertEqual(receipt["sha256"], timeline.sha256(result["video"]))
                self.assertEqual(result["status"], "ok")
                self.assertEqual(aac_packets(result["video"]), packets)
                rows = Path(result["srt"]).read_text(encoding="utf-8").strip().splitlines()
                self.assertEqual(rows[1], "00:00:00,000 --> 00:00:01,000")
                self.assertEqual("\n".join(rows[2:]), expected)
        self.assertEqual(timeline.sha256(delivery["video"]), delivery["sha256"])

    def test_reject_unknown_duplicate_mixed_or_missing_translation(self):
        self.delivery()
        for index, cues in enumerate(([dict(id="missing", en="Hello")],
                                      [dict(id="line", zh="你好")],
                                      [dict(id="line", text="Hello", en="Hello")],
                                      [dict(id="line", en="Hello")]*2)):
            path = f"patch-{index}.json"
            timeline._write(path, dict(schema_version=1, cues=cues))
            with self.subTest(cues=cues), self.assertRaises(ValueError):
                captions.reburn_captions("delivery", f"out-{index}", captions_patch=path, lang="en")
        with self.assertRaises(ValueError):
            captions.reburn_captions("delivery", "unknown", caption_preset="invalid")
        with self.assertRaises(ValueError):
            captions.reburn_captions("delivery", "delivery/new")
        with Path("plan.json").open("ab") as stream:
            stream.write(b" ")
        with self.assertRaisesRegex(ValueError, "digest"):
            captions.reburn_captions("delivery", "stale")

    def test_vfr_reburn_preserves_frame_times_and_audio(self):
        if not compose._chinese_font():
            self.skipTest("Subtitle burning needs libass and a Chinese font")
        fixture.ffmpeg("-f", "lavfi", "-i", "color=red:s=160x90:r=24:d=3",
                       "-vf", r"select=lt(n\,24)+not(mod(n\,2))", "-fps_mode", "vfr", "src.mp4")
        self.prepare("src.mp4", [dict(id="line", text="原片", evidence=["shot1"], window_us=[100000, 1600000])])
        delivery = compose.compose("plan.json", "delivery")
        timeline._write("edit.json", dict(schema_version=1, cues=[dict(id="line", text="修订字幕")]))
        result = captions.reburn_captions("delivery", "new", timeline_path="plan.json", captions_patch="edit.json")
        pts = compose._video_pts(result["video"])
        self.assertEqual(len(pts), 48)
        self.assertEqual(pts, compose._video_pts(delivery["clean_video"]))
        self.assertEqual(aac_packets(result["video"]), aac_packets(delivery["clean_video"]))
        self.assertIn("修订字幕", Path(result["srt"]).read_text(encoding="utf-8"))

    def test_soft_dip_keeps_frames_and_does_not_shift_cues(self):
        fixture.ffmpeg("-f", "lavfi", "-i", "color=white:s=320x180", "-frames:v", "1", "white.png")
        self.prepare(None, [dict(id=key, text="字幕", asset_ids=["white"]) for key in ("a", "b")],
                     [("white", "image", "white.png")])
        original = read("plan.json")
        board = read("board.json")
        board["transition"] = dict(kind="soft_dip", frames=6)
        timeline._write("dip.json", board)
        plan = timeline.plan("dip.json", "assets.json", "takes.json", "plan-dip.json")
        result = compose.compose("plan-dip.json", "delivery")
        self.assertEqual(plan["cues"], original["cues"])
        self.assertEqual(len(compose._video_pts(result["video"])), original["total_frames"])
        levels = fixture.ffmpeg("-i", result["clean_video"], "-vf", "scale=1:1",
                                "-pix_fmt", "gray", "-f", "rawvideo", "-")
        self.assertGreater(min(levels[20], levels[100]), min(levels[57:63]) + 20)

    def test_measured_three_layer_mix_and_bilingual_source(self):
        for name, hz in (("bed", 250), ("effect", 500)):
            fixture.ffmpeg("-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration=0.25",
                           name + ".wav")
        self.prepare(None, [dict(id="line", text="你好", caption_text="你好\nHello", asset_ids=["pic"])],
                     [("bed", "audio", "bed.wav"), ("effect", "audio", "effect.wav")])
        board = read("board.json")
        board.update(bgm=dict(asset_id="bed", loop=True, gain_db=-6, duck_db=-6,
                              fade_in_ms=0, fade_out_ms=0), caption_preset="warm_gold",
                     sfx=[dict(id="fx", asset_id="effect", at_us=0, under_voiceover_db=-6)])
        timeline._write("mix.json", board)
        timeline.plan("mix.json", "assets.json", "takes.json", "mixed.json")
        delivery = compose.compose("mixed.json", "out")
        self.assertEqual(delivery["caption_preset"], "warm_gold")
        result = compose.verify("mixed.json", delivery["video"], "review")
        self.assertEqual(len(result["audio"]["speech_tails"]), 1)
        audio = compose._pcm(delivery["clean_video"], "mov", 12000)
        for hz in (250, 500, 1000):
            self.assertGreater(fixture.tone(audio, hz), 200)
        english = captions.reburn_captions("out", "english", lang="en")
        self.assertEqual(Path(english["srt"]).read_text(encoding="utf-8").strip().splitlines()[-1], "Hello")

    def test_background_loop_fades_and_short_pause_without_sfx(self):
        with wave.open("bed.wav", "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", ""))
            wav.writeframes(b"\x10\x27" * 12000)
        bed = dict(asset_id="bed", path="bed.wav", sha256=timeline.sha256("bed.wav"), gain_db=0,
                   duck_db=-20, fade_in_samples=4800, fade_out_samples=4800, loop=False)
        plan = dict(total_samples=48000, bgm=bed, source=None,
                    scenes=[dict(start_sample=16000, end_sample=21000),
                            dict(start_sample=23000, end_sample=29000)])
        with self.assertRaisesRegex(ValueError, "loop"):
            bgm.render_bgm_track(plan)
        bed["loop"] = True
        samples = bgm.render_bgm_track(plan)
        self.assertEqual(len(samples), 48000)
        self.assertEqual((samples[0], samples[-1]), (0, 0))
        self.assertTrue(0 < samples[2400] < samples[6000])
        self.assertTrue(0 < samples[-2400] < samples[-6000])
        self.assertEqual(samples[6000], samples[-6000])
        self.assertAlmostEqual(samples[18000] / samples[6000], .1, places=3)
        self.assertEqual(set(samples[18000:27000]), {samples[18000]})
        mixed = compose._mix(plan, array("h", [0]) * 48000)
        self.assertEqual(mixed, samples)
        Path("bed.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "digest"):
            bgm.render_bgm_track(plan)


if __name__ == "__main__":
    unittest.main()
