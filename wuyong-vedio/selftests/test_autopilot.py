"""Exercise the local movie pipeline without a TTS install or a browser."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import autopilot
import canvas_renderer
import timeline


# Run the voice boundary as a separate process. Each take lasts exactly 620 ms.
VOICE = """
import argparse, hashlib, json, math, struct, wave
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["batch"])
parser.add_argument("jobs", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--port", type=int, default=3900)
parser.add_argument("--auto-serve", action="store_true")
args = parser.parse_args()
folder = args.output.resolve().relative_to(Path.cwd())
folder.mkdir(parents=True)
raw = args.jobs.read_bytes()
takes = []
for i, job in enumerate(json.loads(raw)["jobs"], 1):
    wav = folder / f"take-{i:04d}.wav"
    text = job.pop("text")
    with wave.open(str(wav), "wb") as f:
        f.setparams((1, 2, 24000, 0, "NONE", ""))
        f.writeframes(b"".join(struct.pack("<h", round(6000 * math.sin(math.tau * (300+i*50) * n / 24000)))
                               for n in range(14880)))
    takes.append(dict(job, status="ok", text_hash=hashlib.sha256(text.encode()).hexdigest(),
                      wav=wav.as_posix(), sha256=hashlib.sha256(wav.read_bytes()).hexdigest(),
                      sample_count=14880, rate=24000))
receipt = dict(schema_version=1, jobs_sha256=hashlib.sha256(raw).hexdigest(), takes=takes)
path = folder / "takes.json"
path.write_text(json.dumps(receipt), encoding="utf-8")
(folder / "flags.json").write_text(json.dumps([args.port, args.auto_serve]), encoding="utf-8")
print(json.dumps(dict(status="ok", output=path.as_posix(), count=len(takes),
                      needs_rewrite=[], auto_served=args.auto_serve)))
"""


def encode_shot(page, index, count, fps, path):
    # Only replace Chrome's pixel generation. Probe, mix, encode and QC remain real.
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
                    f"testsrc2=s=320x180:r={fps.numerator}/{fps.denominator}", "-frames:v", str(count),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-video_track_timescale",
                    str(fps.numerator), path], timeout=30, check=True)


def read(path):
    return json.loads(Path(path).read_bytes())


class Autopilot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.voice = Path("voice.py").resolve()
        self.voice.write_text(VOICE, encoding="utf-8")
        self.spec = dict(
            schema_version=1, title="演示", canvas=dict(width=320, height=180), fps=dict(num=24, den=1),
            tts=dict(model="qwen3-tts", language="zh", voice="default", speed=1, instruct="平静"),
            lexicon={"AB": "短名", "AB12": "长名"}, auto_sfx=True,
            facts=[dict(claim="设备编号为 AB12", source_url="https://example.org/device", quote="AB12")],
            scenes=[dict(id=f"s{i}", text=text, pause_ms=150, visual=dict(kind="kinetic_hero", headline=title))
                    for i, (text, title) in enumerate([("查看 AB12", "AB12"), ("启动 AB", "启动"),
                                                       ("完成", "结束")], 1)])
        self.spec["scenes"][0].update(caption_text="设备 AB12", instruct="轻快")

    def render(self, out="out"):
        Path("spec.json").write_text(json.dumps(self.spec), encoding="utf-8")
        return autopilot.run_autopilot("spec.json", out, voice_script=self.voice, port=3917)

    def test_invalid_input_never_launches_voice(self):
        first = self.spec["scenes"][0]
        with patch.object(subprocess, "Popen") as launch:
            for row, change in [(first, dict(id="s2")), (first, dict(caption_text=" ")),
                                (first, dict(instruct="")), (first, dict(pause_ms=-1)),
                                (self.spec, dict(lexicon={"": "bad"})),
                                (self.spec, dict(lexicon={"AB12": "读" * 4097})),
                                (self.spec["facts"][0], dict(claim="")),
                                (self.spec["facts"][0], dict(source_url=" ")),
                                (self.spec["facts"][0], dict(quote=" "))]:
                with self.subTest(change=change), patch.dict(row, change), self.assertRaises(ValueError):
                    self.render()
            with self.assertRaises(ValueError):
                self.render("../elsewhere")
            for port in (0, 65536, True):
                with self.assertRaises(ValueError):
                    autopilot.run_autopilot("spec.json", "out", voice_script=self.voice, port=port)
            Path("existing").mkdir()
            with self.assertRaises(FileExistsError):
                self.render("existing")
            launch.assert_not_called()

    def test_pronunciations_are_not_recursively_rewritten(self):
        self.spec.update(lexicon={"AB": "短名", "AB12": "AB"}, caption_style="ass_karaoke")
        del self.spec["scenes"][0]["pause_ms"]
        board, jobs = autopilot._script(self.spec)
        self.assertEqual(jobs["jobs"][0]["text"], "查看 AB")
        self.assertEqual(board["scenes"][0]["pause_ms"], 250)
        self.assertEqual(board["caption_style"], "srt")

    def test_explicit_sfx_before_peak_and_short_tail(self):
        self.spec["auto_sfx"] = False
        self.spec["scenes"][1]["sfx_preset"] = "whoosh_soft"
        self.spec["scenes"][2]["sfx_preset"] = "glass_chime"
        assets = dict(schema_version=1, items=[])
        events, warnings = autopilot._effects(self.spec, [0, 80000, 490000], 24000, Path("stages"), assets)
        self.assertEqual([(e["scene_id"], e["sync_offset_us"]) for e in events], [("s2", 0)])
        self.assertEqual(warnings[0]["scene_id"], "s3")
        self.assertEqual(len(assets["items"]), 1)

    def test_stale_takes_abort_before_render_without_auto_serve(self):
        self.voice.write_text(VOICE.replace("hashlib.sha256(raw).hexdigest()", "'0' * 64"), encoding="utf-8")
        timeline._write("spec.json", self.spec)
        with patch.object(canvas_renderer, "render_animated_scenes") as render:
            with self.assertRaisesRegex(ValueError, "digest"):
                autopilot.run_autopilot("spec.json", "out", voice_script=self.voice, auto_serve=False)
            render.assert_not_called()
        self.assertEqual(read("out/stages/speech/flags.json"), [3900, False])
        self.assertFalse(Path("out/autopilot_receipt.json").exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg and FFprobe")
    def test_spoken_text_clean_captions_and_real_delivery(self):
        warnings = [dict(scene_index=1, element="headline", text="启动")]
        with patch.object(canvas_renderer, "find_browser", return_value=Path("fixture-browser")), \
                patch.object(canvas_renderer, "_browser") as browser, \
                patch.object(canvas_renderer, "_encode_shot", side_effect=encode_shot):
            browser.return_value.__enter__.return_value.evaluate.return_value = json.dumps(warnings)
            result = self.render()
        receipt = read("out/autopilot_receipt.json")
        self.assertIn(receipt["status"], ("ok", "partial"))
        self.assertEqual(receipt["facts_count"], 1)
        self.assertEqual(receipt["overflow_warnings"], warnings)
        for key in ("video", "srt", "verification", "preview_html", "contact_sheet"):
            self.assertEqual(result[key], receipt[key])
            self.assertTrue(Path(receipt[key]).is_file(), key)
        stages = Path("out/stages")
        self.assertEqual(read(stages / "facts_verified.json")["facts"], self.spec["facts"])
        jobs = read(stages / "jobs.json")["jobs"]
        self.assertEqual([j["text"] for j in jobs], ["查看 长名", "启动 短名", "完成"])
        self.assertEqual([j["instruct"] for j in jobs], ["轻快", "平静", "平静"])
        takes = read(stages / "speech/takes.json")
        self.assertEqual(takes["jobs_sha256"], timeline.sha256(stages / "jobs.json"))
        self.assertEqual(read(stages / "speech/flags.json"), [3917, True])
        board = read(stages / "storyboard.json")
        self.assertEqual(board["scenes"][0]["caption_text"], "设备 AB12")
        plan = timeline.revalidate(stages / "timeline.json")
        self.assertEqual([cue["text"] for cue in plan["cues"]], ["设备 AB12", "启动 AB", "完成"])
        self.assertEqual([cue["start_us"] for cue in plan["cues"]], [0, 770000, 1540000])
        # 18.48 frames per scene. Round cumulative boundaries and ceil only the last.
        self.assertEqual([s["end_frame"] for s in plan["scenes"]], [18, 37, 56])
        self.assertEqual([fx["asset_id"] for fx in plan["sfx"]],
                         ["sfx_glass_chime", "sfx_whoosh_soft", "sfx_whoosh_soft"])
        self.assertEqual([fx["start_sample"] for fx in plan["sfx"]], [0, 29520, 66480])
        for fx in plan["sfx"]:
            self.assertGreaterEqual(fx["start_sample"], 0)
            self.assertLessEqual(fx["end_sample"], plan["total_samples"])
        srt = Path(result["srt"]).read_text(encoding="utf-8")
        for text in ("设备 AB12", "启动 AB", "00:00:00,770 --> 00:00:01,390"):
            self.assertIn(text, srt)
        self.assertNotIn("长名", srt)
        self.assertNotIn("短名", srt)
        verification = read(result["verification"])
        self.assertEqual(verification["frames"], 56)
        self.assertEqual(verification["sha256"], timeline.sha256(result["video"]))
        self.assertEqual(len(verification["audio"]["speech_tails"]), 3)
        self.assertEqual(len(verification["qc"]["midpoint_frames"]), 3)
        self.assertTrue(Path(result["contact_sheet"]).read_bytes().startswith(b"\xff\xd8"))


if __name__ == "__main__":
    unittest.main()
