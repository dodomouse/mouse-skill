"""Offline checks for narration word manifests and their source bindings."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import align
import voice
from test_voice import wav_bytes


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class AlignTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        self.engine = "mlx-whisper"
        self.words = [dict(start=0, end=0.05, word="你"), dict(start=0.05, end=0.1, word="好")]
        self.takes = []
        for key in ("opening", "end"):
            wav = f"{key}.wav"
            Path(wav).write_bytes(wav_bytes())
            self.takes.append(dict(id=key, model="mlx-audio", voice="zf_xiaobei", language="zh",
                                   speed=1.0, text_hash=hashlib.sha256("你好".encode()).hexdigest(),
                                   wav=wav, sha256=digest(wav), sample_count=2400, rate=24000, status="ok"))
        self.save()
        mock = patch.object(voice, "request")
        self.request = mock.start()
        self.addCleanup(mock.stop)

    def save(self):
        record = dict(schema_version=1, jobs_sha256="a" * 64, takes=self.takes)
        Path("takes.json").write_text(json.dumps(record), encoding="utf-8")

    def respond(self, *timings):
        replies = []
        for words in timings:
            meta = dict(kind="stt", alias_for_active_engine=False)
            replies.extend([dict(status="ok", version=voice.VERSION),
                            dict(data=[dict(id=self.engine, voicestudio=meta)]),
                            dict(language="zh", duration=0.1, text="你好", segments=[], words=words)])
        self.request.side_effect = [json.dumps(row).encode() for row in replies]

    def test_manifest_and_sentence_fallback(self):
        self.respond(self.words, [])
        result = align.align_takes("takes.json", "new/out", self.engine, port=3902)
        self.assertEqual((result["word_timed_count"], result["sentence_fallback_count"]), (1, 1))
        self.assertEqual(result["fallback_sentence_ids"], ["end"])
        self.assertEqual(self.request.call_count, 6)
        self.assertTrue(all(call.args[0] == 3902 for call in self.request.call_args_list))
        path = "new/out/take-0001.transcript.json"
        item = dict(id="opening", wav_sha256=digest("opening.wav"),
                    transcript=path, transcript_sha256=digest(path))
        self.assertEqual(json.loads(Path(result["output"]).read_bytes()),
                         dict(schema_version=1, takes_sha256=digest("takes.json"), items=[item]))
        self.assertEqual(json.loads(Path(path).read_bytes())["words"], self.words)
        self.assertEqual(json.loads(Path("new/out/take-0002.transcript.json").read_bytes())["words"], [])
        with self.assertRaises(ValueError):
            align.align_takes("takes.json", "new/out", self.engine)

    def test_no_words_omit_plan_option(self):
        self.respond([], [])
        result = align.align_takes("takes.json", "out", self.engine)
        self.assertIn("Omit --narration-words", result["note"])
        self.assertEqual(result["fallback_sentence_ids"], ["opening", "end"])
        self.assertEqual(result["word_timed_count"], 0)
        self.assertEqual(json.loads(Path(result["output"]).read_bytes())["items"], [])

    def test_new_models_and_instructions(self):
        self.takes[0].update(model="qwen3-tts", instruct="平静、清晰")
        self.takes[1].update(model="qwen3-tts-base", voice="saved-voice")
        self.takes.append(dict(self.takes[1], id="third", model="voxcpm2"))
        self.save()
        self.respond(self.words, self.words, self.words)
        result = align.align_takes("takes.json", "out", self.engine)
        self.assertEqual(result["word_timed_count"], 3)
        self.assertEqual(result["fallback_sentence_ids"], [])
        items = json.loads(Path(result["output"]).read_bytes())["items"]
        self.assertEqual([r["id"] for r in items], ["opening", "end", "third"])

    def test_audio_changed_during_asr(self):
        def replace_audio(source, *args):
            Path(source).write_bytes(wav_bytes()[:-1] + b"x")
        with patch.object(align.transcribe, "transcribe", side_effect=replace_audio):
            with self.assertRaisesRegex(ValueError, "digest"):
                align.align_takes("takes.json", "out", self.engine)
        self.assertFalse(Path("out/words.json").exists())

    def test_preflight_entire_manifest(self):
        original = self.takes[-1]
        for change in (dict(id="opening"), dict(status="needs_rewrite"), dict(sample_count=2399),
                       dict(rate=16000), dict(rate=True), dict(speed=False), dict(model="remote"),
                       dict(instruct=None), dict(instruct=" "), dict(instruct="a\nb"),
                       dict(text_hash="!"), dict(sha256="0" * 64),
                       dict(wav="../a.wav"), dict(wav=str(Path("end.wav").absolute())), dict(extra=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.takes[-1] = {**original, **change}
                self.save()
                align.align_takes("takes.json", "out", self.engine)
        self.takes[-1] = original
        self.save()
        Path("end.wav").write_bytes(wav_bytes()[:-1] + b"x")
        with self.assertRaisesRegex(ValueError, "digest"):
            align.align_takes("takes.json", "out", self.engine)
        Path("takes.json").write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            align.align_takes("takes.json", "out", self.engine)
        self.assertFalse(Path("out").exists())
        self.request.assert_not_called()

    def test_reject_paths_and_remote_engine(self):
        with self.assertRaises(voice.Blocked):
            align.align_takes("takes.json", "out", "whisper-1")
        for target in ("../escape", Path("out").absolute()):
            with self.assertRaises(ValueError):
                align.align_takes("takes.json", target, self.engine)
        self.request.assert_not_called()
        try:
            Path("alias.wav").symlink_to("end.wav")
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.takes[-1]["wav"] = "alias.wav"
        self.save()
        with self.assertRaises(ValueError):
            align.align_takes("takes.json", "out", self.engine)
        self.request.assert_not_called()

    def test_overlap_and_wav_boundary(self):
        for index, change in enumerate((dict(start=0.049), dict(end=0.1001))):
            self.respond([self.words[0], {**self.words[1], **change}])
            with self.assertRaisesRegex(ValueError, "overlapping or out-of-bounds"):
                align.align_takes("takes.json", f"out-{index}", self.engine)
            self.assertFalse(Path(f"out-{index}/words.json").exists())


if __name__ == "__main__":
    unittest.main()
