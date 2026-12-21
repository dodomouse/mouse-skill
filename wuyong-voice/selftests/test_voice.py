"""Offline protocol, validation and output boundary checks."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import voice


def wav_bytes():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x01\x02" * 2400)
    return buf.getvalue()


class LocalVoice(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.temp.name)
        self.args = SimpleNamespace(text="Hi", backend="voicestudio", model="kittentts",
                                    language="en", voice=None, output="out/demo.wav", port=3900)

    def test_pin(self):
        lock = ROOT.parent / "external-projects/media.lock.json"
        marker = ROOT / ".aiskill-managed.json"
        if not lock.is_file() and marker.is_file():
            source = json.loads(marker.read_text(encoding="utf-8")).get("source_path")
            if source and Path(source).is_absolute():
                lock = Path(source).parent / "external-projects/media.lock.json"
        if not lock.is_file():
            self.skipTest("source checkout unavailable")
        entry = json.loads(lock.read_text(encoding="utf-8"))["VoiceStudio"]
        self.assertEqual((entry["commit"], entry["version"]), (voice.COMMIT, voice.VERSION))

    @patch.object(voice.subprocess, "run")
    def test_unverified_download_never_installed(self, run):
        def corrupt(command, **unused):
            Path(command[command.index("--output") + 1]).write_bytes(b"corrupt")
        run.side_effect = corrupt
        cache = Path(self.temp.name) / "cache"
        with patch.object(voice, "CACHE", cache):
            with self.assertRaisesRegex(ValueError, "checksum"):
                voice.install_model("kittentts")
            self.assertFalse((cache / voice.EN_MODEL).exists())
            (cache / voice.EN_MODEL).mkdir()
            with self.assertRaisesRegex(ValueError, "already exists"):
                voice.install_model("kittentts")
            run.assert_called_once()

    @patch.object(voice.http.client, "HTTPConnection")
    def test_loopback_and_exclusive_output(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = voice.VERSION
        data = wav_bytes()
        response.read.side_effect = [json.dumps({"status": "ok", "version": voice.VERSION}).encode(), data]
        result = voice.synthesize(self.args)
        self.assertEqual(result["seconds"], 0.1)
        self.assertEqual(Path(self.args.output).read_bytes(), data)
        connection.assert_called_with("127.0.0.1", 3900, timeout=600)
        call = connection.return_value.request.call_args.args
        self.assertEqual(call[:2], ("POST", "/v1/audio/speech"))
        self.assertEqual(json.loads(call[2])["input"], "Hi")
        with self.assertRaises(ValueError):
            voice.synthesize(self.args)

    @patch.object(voice.http.client, "HTTPConnection")
    def test_reject_unknown_service_before_post(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = None
        with self.assertRaises(ValueError):
            voice.synthesize(self.args)
        connection.return_value.request.assert_called_once_with("GET", "/health")
        self.assertFalse(Path(self.args.output).exists())

    @patch.object(voice, "request")
    def test_reject_invalid_input_before_request(self, request):
        for key, value in [("output", "../other.wav"), ("text", " "), ("text", "x" * 4097),
                           ("language", "zh"), ("output", "clip.mp3")]:
            with patch.object(self.args, key, value), self.assertRaises(ValueError):
                voice.synthesize(self.args)
        request.assert_not_called()

    def test_reject_truncated_silent_or_wrong_audio(self):
        for data in [b"HTML error", wav_bytes()[:-2], wav_bytes()[:44] + bytes(4800)]:
            with self.assertRaises((ValueError, wave.Error, EOFError)):
                voice.inspect_wav(data)


if __name__ == "__main__":
    unittest.main()
