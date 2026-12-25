"""Exercise real multipart encoding against an offline VoiceStudio HTTP double."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import transcribe
import voice
from test_voice import wav_bytes


class TranscribeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        Path("speech.wav").write_bytes(wav_bytes())
        mock = patch.object(voice.http.client, "HTTPConnection")
        self.connection = mock.start().return_value
        self.addCleanup(mock.stop)
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.response.getheader.return_value = voice.VERSION
        self.health = json.dumps(dict(status="ok", version=voice.VERSION)).encode()
        self.result = dict(text="你好", language="zh", duration=0.1,
                           segments=[dict(id=0, text="你好", start=0, end=0.1)])

    def models(self, engine="mlx-whisper", alias=False, kind="stt"):
        meta = dict(kind=kind, alias_for_active_engine=alias)
        return json.dumps(dict(data=[dict(id=engine, voicestudio=meta)])).encode()

    def invoke(self, engine="mlx-whisper"):
        return transcribe.transcribe("speech.wav", "transcript.json", engine)

    def test_multipart_and_missing_words(self):
        self.response.read.side_effect = [self.health, self.models(), json.dumps(self.result).encode()]
        self.invoke()
        calls = self.connection.request.call_args_list
        self.assertEqual([c.args[:2] for c in calls], [
            ("GET", "/health"), ("GET", "/v1/models"), ("POST", "/v1/audio/transcriptions")])
        body, headers = calls[-1].args[2:]
        self.assertIn("multipart/form-data", headers["Content-Type"])
        self.assertEqual(body.count(b"timestamp_granularities[]"), 2)
        for value in (b"verbose_json", b"word", b"segment", b"mlx-whisper", wav_bytes()):
            self.assertIn(value, body)
        result = json.loads(Path("transcript.json").read_bytes())
        self.assertEqual(result["words"], [])
        self.assertEqual(result["segments"], [dict(text="你好", start=0, end=0.1)])
        with self.assertRaises(ValueError):
            self.invoke()

    def test_reject_remote_alias_mismatch_before_upload(self):
        for name in ("whisper-1", "openai-compat-asr", "unknown"):
            with self.assertRaises(voice.Blocked):
                self.invoke(name)
        self.connection.request.assert_not_called()
        for models in (self.models("openai-compat-asr"), self.models("faster-whisper"),
                       self.models(alias=True), self.models(kind="tts"), self.models(alias=0)):
            self.response.read.side_effect = [self.health, models]
            with self.assertRaises(voice.Blocked):
                self.invoke()
        self.assertTrue(all(c.args[0] == "GET" for c in self.connection.request.call_args_list))
        self.assertFalse(Path("transcript.json").exists())

    def test_structured_http_failure(self):
        for code in (409, 403, 400):
            self.response.read.side_effect = [self.health, self.models()]
            with patch.object(voice.http.client, "HTTPConnection") as conn:
                conn.return_value.getresponse.side_effect = [
                    self.response, self.response, type("Reply", (), {"status": code})()]
                with self.assertRaises(voice.Blocked) as raised:
                    self.invoke()
                self.assertEqual(raised.exception.detail["http_status"], code)
                self.assertEqual(raised.exception.detail["status"], "blocked")
        self.assertFalse(Path("transcript.json").exists())

    def test_partial_word_coverage_and_invalid_times(self):
        word = dict(word="你", start=0, end=0.05)
        self.result["words"] = [word, dict(word="好")]
        self.assertEqual(transcribe.normalize(self.result, "mlx-whisper", 0.1)["words"], [word])
        for value in (-0.1, float("nan"), 100, False):
            word["end"] = value
            with self.assertRaises(ValueError):
                transcribe.normalize(self.result, "mlx-whisper", 0.1)


if __name__ == "__main__":
    unittest.main()
