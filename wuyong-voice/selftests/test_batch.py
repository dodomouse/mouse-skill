"""Local VoiceStudio integration at the HTTP boundary. No real model calls."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import batch
import voice
from test_voice import wav_bytes


class BatchTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        self.job = dict(id="intro", text="你好", model="mlx-audio", language="zh",
                        voice="zf_xiaobei", speed=1.05, window_us=[10000, 110000])

    def write(self, jobs):
        Path("jobs.json").write_text(json.dumps({"schema_version": 1, "jobs": jobs}), encoding="utf-8")

    @patch.object(voice.http.client, "HTTPConnection")
    def test_exact_window_overflow_speed_and_evidence(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = voice.VERSION
        health = json.dumps(dict(status="ok", version=voice.VERSION)).encode()
        response.read.side_effect = [health, b"{}", b"{}", wav_bytes()] * 2
        self.write([self.job, dict(self.job, id="end", speed=1, window_us=[110000, 209999])])
        result = batch.run_batch("jobs.json", "out")
        self.assertEqual(result["needs_rewrite"], ["end"])
        calls = connection.return_value.request.call_args_list
        self.assertEqual([json.loads(c.args[2])["speed"] for c in calls if c.args[0] == "POST"], [1.05, 1])
        receipt = json.loads(Path(result["output"]).read_bytes())
        self.assertEqual(receipt["jobs_sha256"], hashlib.sha256(Path("jobs.json").read_bytes()).hexdigest())
        self.assertEqual([t["status"] for t in receipt["takes"]], ["ok", "needs_rewrite"])
        for take in receipt["takes"]:
            self.assertEqual((take["sample_count"], take["rate"]), (2400, 24000))
            self.assertEqual(take["sha256"], hashlib.sha256(wav_bytes()).hexdigest())
            self.assertEqual(take["text_hash"], hashlib.sha256("你好".encode()).hexdigest())
            self.assertEqual(Path(take["wav"]).read_bytes(), wav_bytes())
        with self.assertRaises(ValueError):
            batch.run_batch("jobs.json", "out")
        self.assertEqual(connection.call_count, 8)
        self.assertNotIn("instruct", receipt["takes"][0])

    @patch.object(voice, "synthesize")
    def test_partial_receipt_on_second_take(self, synth):
        def render(args):
            if args.id == "outro":
                raise voice.Blocked("voice_not_found_or_fallback_risk")
            data = wav_bytes()
            voice.publish(args.output, data)
            return voice.inspect_wav(data)
        synth.side_effect = render
        self.write([self.job, dict(self.job, id="outro"), dict(self.job, id="never")])
        with self.assertRaises(voice.Blocked):
            batch.run_batch("jobs.json", "takes")
        self.assertEqual(synth.call_count, 2)
        self.assertFalse(Path("takes/takes.json").exists())
        report = json.loads(Path("takes/partial_receipt.json").read_bytes())
        self.assertEqual(report["status"], "partial_failed")
        self.assertEqual((report["failed_index"], report["failed_id"]), (2, "outro"))
        self.assertEqual(report["completed_takes"], [dict(id="intro", wav="takes/take-0001.wav",
                                                        sha256=hashlib.sha256(wav_bytes()).hexdigest())])

    @patch.object(voice, "synthesize")
    def test_failure_on_first_take_keeps_private_errors_out_of_receipt(self, synth):
        self.write([self.job])
        synth.side_effect = OSError("private server response")
        with self.assertRaises(OSError):
            batch.run_batch("jobs.json", "out")
        report = json.loads(Path("out/partial_receipt.json").read_bytes())
        self.assertEqual(report["failed_index"], 1)
        self.assertEqual(report["jobs_sha256"], hashlib.sha256(Path("jobs.json").read_bytes()).hexdigest())
        self.assertEqual(report["reason"], "OSError")
        self.assertEqual(report["completed_takes"], [])
        self.assertFalse(Path("out/takes.json").exists())

    @patch.object(voice, "synthesize")
    def test_optional_instruction_preserved_and_validated(self, synth):
        for value in (None, 0, "", "  ", "a\nb", "a\x7f", "x"*513):
            self.write([self.job, dict(self.job, id="end", instruct=value)])
            with self.assertRaises(ValueError):
                batch.run_batch("jobs.json", "out")
        synth.assert_not_called()
        self.write([dict(self.job, instruct="慢"*512)])
        synth.return_value = voice.inspect_wav(wav_bytes())
        receipt = batch.run_batch("jobs.json", "out", strict_voice=True)
        self.assertTrue(synth.call_args.args[0].strict_voice)
        self.assertEqual(json.loads(Path(receipt["output"]).read_bytes())["takes"][0]["instruct"], "慢"*512)

    @patch.object(voice, "request")
    def test_preflight_entire_job_list(self, request):
        for change in ({"id": "intro"}, {"id": "../bad"}, {"language": None}, {"text": " "},
                       {"filter": "x"}, {"model": "say"}, {"command": "bad"},
                       {"window_us": [1, 0]}, {"window_us": [False, 2]},
                       *({"speed": x} for x in (True, 0.249, 4.1, float("inf"), float("nan"), "1"))):
            self.write([self.job, {**self.job, "id": "next", **change}])
            with self.assertRaises(ValueError):
                batch.run_batch("jobs.json", "out")
            self.assertFalse(Path("out").exists())
        request.assert_not_called()
        for speed in (0.25, 4):
            voice.validate_speech("hi", "mlx-audio", "en", "default", speed)

    def test_link_and_escape_rejected(self):
        self.write([self.job])
        with self.assertRaises(ValueError):
            batch.run_batch("jobs.json", "../out")
        Path("real").mkdir()
        try:
            Path("link").symlink_to("real", target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(ValueError):
            batch.run_batch("jobs.json", "link/out")

    def test_env_allowlist_and_isolated_install(self):
        with patch.dict(os.environ, {"OMNIVOICE_MLX_AUDIO_MODEL": "kokoro",
                                    "ASR_MODEL": "mlx-community/whisper-large-v3-mlx",
                                    "OMNIVOICE_ASR_BACKEND": "mlx-whisper",
                                    "PYTHONPATH": "elsewhere"}, clear=True):
            self.assertNotIn("PYTHONPATH", voice.local_options())
            self.assertEqual(voice.local_options()["OMNIVOICE_MLX_AUDIO_MODEL"], "kokoro")
            os.environ["OMNIVOICE_ASR_BACKEND"] = "openai-compat-asr"
            with self.assertRaises(ValueError):
                voice.local_options()
        with patch.object(voice, "HOME", Path.cwd()), patch.object(voice, "FRONTEND", Path("frontend")), \
                patch.object(voice, "verify_source"), patch.object(voice, "PYTHON", Path(sys.executable)), \
                patch.object(voice.subprocess, "run", side_effect=OSError("stop")) as run:
            with self.assertRaises(OSError):
                voice.install_frontend()
            command = run.call_args.args[0]
            for flag in ("--require-hashes", "--target", "--no-deps", "--no-build"):
                self.assertIn(flag, command)
            for line in run.call_args.kwargs["input"].decode().splitlines():
                self.assertRegex(line, r"^[\w-]+==[\d.]+ --hash=sha256:[a-f0-9]{64}$")
            self.assertFalse(Path("frontend").exists())


if __name__ == "__main__":
    unittest.main()
