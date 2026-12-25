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
        response.read.side_effect = [json.dumps({"status": "ok", "version": voice.VERSION}).encode(),
                                     b"{}", b"{}", data]
        result = voice.synthesize(self.args)
        self.assertEqual(result["voice_verification"], "unverified")
        self.assertEqual(result["seconds"], 0.1)
        self.assertEqual(Path(self.args.output).read_bytes(), data)
        connection.assert_called_with("127.0.0.1", 3900, timeout=600)
        call = connection.return_value.request.call_args.args
        self.assertEqual(call[:2], ("POST", "/v1/audio/speech"))
        self.assertEqual(json.loads(call[2])["input"], "Hi")
        self.assertNotIn("instruct", json.loads(call[2]))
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

    def respond(self, port, payload=None, *, route="/health"):
        if payload is not None:
            self.sent.append(payload)
            return wav_bytes()
        if route == "/health":
            return json.dumps(dict(version=voice.VERSION, status="ok")).encode()
        if route not in self.inventory:
            raise voice.Blocked("voicestudio_http_error", 404)
        return json.dumps(self.inventory[route]).encode()

    def install_inventory(self, active="kittentts"):
        self.sent = []
        self.inventory = {
            "/engines/tts": {"active": active, "backends": [
                {"id": active, "available": True, "preset_voices": ["voice-a"]}]},
            "/v1/audio/voices": {"voices": [{"type": "openai_alias", "id": "alloy"}]},
        }
        mock = patch.object(voice, "request", side_effect=self.respond)
        mock.start()
        self.addCleanup(mock.stop)

    def test_unknown_or_aliased_voice_blocks_before_sending_text(self):
        self.install_inventory()
        for name in ("typo", "alloy"):
            self.args.voice = name
            with self.assertRaisesRegex(voice.Blocked, "voice_not_found_or_fallback_risk"):
                voice.synthesize(self.args)
        self.assertEqual(self.sent, [])
        self.args.voice = "voice-a"
        self.args.strict_voice = True
        result = voice.synthesize(self.args)
        self.assertEqual(result["voice_verification"], "verified")
        self.assertEqual(result["observed_active_engine"], "kittentts")

    def test_plain_voice_list_and_unknown_engine(self):
        self.install_inventory()
        self.inventory = {"/v1/audio/voices": {"voices": [{"id": "valid"}]}}
        self.args.voice = "invalid"
        with self.assertRaisesRegex(voice.Blocked, "voice_not_found"):
            voice.synthesize(self.args)
        self.args.voice = "valid"
        self.args.strict_voice = True
        with self.assertRaisesRegex(voice.Blocked, "voice_unverified"):
            voice.synthesize(self.args)
        self.inventory.clear()
        self.args.strict_voice = False
        result = voice.synthesize(self.args)
        self.assertEqual(result["voice_verification"], "unverified")
        self.assertIsNone(result["observed_active_engine"])

    def test_omnivoice_mismatch_is_not_silently_routed(self):
        self.install_inventory()
        self.args.model = "omnivoice"
        with self.assertRaisesRegex(voice.Blocked, "active_engine_mismatch"):
            voice.synthesize(self.args)
        self.assertEqual(self.sent, [])

    def test_profile_is_not_a_kitten_preset_and_other_engines_do_not_count(self):
        self.install_inventory()
        self.inventory["/v1/audio/voices"]["voices"] = [
            {"voice_id": "saved", "name": "Narrator", "type": "profile"},
            {"id": "another", "engine": "voxcpm2"},
        ]
        for name in ("saved", "Narrator", "another"):
            self.args.voice = name
            with self.assertRaisesRegex(voice.Blocked, "voice_not_found"):
                voice.synthesize(self.args)
        self.assertEqual(self.sent, [])

    def test_explicit_license_or_availability_blocks_before_post(self):
        self.install_inventory()
        row = self.inventory["/engines/tts"]["backends"][0]
        row.update(license_required=True, license_accepted=False)
        with self.assertRaisesRegex(voice.Blocked, "permission_or_license"):
            voice.synthesize(self.args)
        row.update(available=False)
        with self.assertRaisesRegex(voice.Blocked, "unavailable"):
            voice.synthesize(self.args)
        self.assertEqual(self.sent, [])

    def test_new_engines_and_style_payload(self):
        self.install_inventory("mlx-audio")
        self.inventory["/v1/audio/voices"]["voices"].append({"type": "profile", "voice_id": "saved"})
        self.args.voice = "saved"
        self.args.instruct = "语速放慢"
        self.args.model = "qwen3-tts-base"
        with self.assertRaisesRegex(voice.Blocked, "base_not_active"):
            voice.synthesize(self.args)
        self.inventory["/engines/tts"]["active_model"] = "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit"
        for model, engine in (("qwen3-tts-base", "mlx-audio"), ("qwen3-tts", "qwen3-tts"), ("voxcpm2", "voxcpm2")):
            self.args.model, self.args.output = model, model + ".wav"
            result = voice.synthesize(self.args)
            self.assertEqual(result["requested_model"], model)
            self.assertEqual(self.sent[-1]["model"], engine)
            self.assertEqual(self.sent[-1]["instruct"], self.args.instruct)

    def test_doctor_separates_license_hints_from_clearance(self):
        self.install_inventory()
        self.inventory["/v1/models"] = {"data": []}
        with patch.object(voice, "verify_source"), patch.object(voice, "PYTHON", Path("missing")), \
                patch.object(voice, "CACHE", Path("missing")):
            report = voice.doctor(3900)
        self.assertEqual(report["observed_active_engine"], "kittentts")
        matrix = report["license_matrix"]
        self.assertEqual(matrix["xiao_ya"]["commercial_review"], "noncommercial")
        self.assertEqual(matrix["kokoro"]["commercial_review"], "unreviewed")

    def test_reject_truncated_silent_or_wrong_audio(self):
        for data in [b"HTML error", wav_bytes()[:-2], wav_bytes()[:44] + bytes(4800)]:
            with self.assertRaises((ValueError, wave.Error, EOFError)):
                voice.inspect_wav(data)


class AutoServe(unittest.TestCase):
    def setUp(self):
        self.port = 3917
        self.health = self.enterContext(patch.object(voice, "health", return_value=voice.VERSION))
        self.env = self.enterContext(patch.object(voice, "server_env", return_value={
            "OMNIVOICE_BIND_HOST": "127.0.0.1", "OMNIVOICE_PORT": str(self.port), "HF_HUB_OFFLINE": "1",
        }))
        self.popen = self.enterContext(patch.object(voice.subprocess, "Popen"))
        self.child = self.popen.return_value
        self.child.poll.return_value = None
        self.enterContext(patch.object(voice.time, "sleep"))
        self.enterContext(patch.object(voice, "CACHE", Path("missing-test-cache")))

    def test_reuse_without_taking_ownership(self):
        with voice.auto_serve(self.port) as started:
            self.assertIs(started, False)
        self.health.assert_called_once_with(self.port)
        self.env.assert_not_called()
        self.popen.assert_not_called()
        self.child.terminate.assert_not_called()
        self.child.kill.assert_not_called()

    def test_wrong_service_or_uncertain_port_never_starts(self):
        for failure in (ValueError("wrong version"), TimeoutError(), voice.Blocked("denied", 403),
                        voice.Blocked("busy", 503)):
            with self.subTest(failure=failure):
                self.health.side_effect = failure
                with self.assertRaises(type(failure)):
                    with voice.auto_serve(self.port):
                        self.fail("Unverified service was accepted")
        self.env.assert_not_called()
        self.popen.assert_not_called()

    def test_offline_start_wait_and_stop(self):
        self.health.side_effect = [ConnectionRefusedError(), ConnectionRefusedError(),
                                   voice.Blocked("warming", 503), voice.VERSION]
        with voice.auto_serve(self.port, model="mlx-audio") as started:
            self.assertIs(started, True)
            self.env.assert_called_once_with(self.port, False)
            self.popen.assert_called_once()
            env = self.popen.call_args.kwargs["env"]
            self.assertEqual(env["HF_HUB_OFFLINE"], "1")
            self.assertEqual(env["OMNIVOICE_BIND_HOST"], "127.0.0.1")
            self.assertEqual(env["OMNIVOICE_PORT"], str(self.port))
            self.assertEqual(env["OMNIVOICE_TTS_BACKEND"], "mlx-audio")
            self.assertEqual(env["OMNIVOICE_MLX_AUDIO_MODEL"], "kokoro")
            self.assertEqual(self.health.call_count, 4)
            self.child.terminate.assert_not_called()
        self.child.terminate.assert_called_once()
        self.child.wait.assert_called_once()
        self.child.kill.assert_not_called()

    def test_batch_uses_cached_kokoro_without_overriding_explicit_model(self):
        key = "OMNIVOICE_MLX_AUDIO_MODEL"
        with tempfile.TemporaryDirectory() as tmp, patch.object(voice, "CACHE", Path(tmp)):
            (Path(tmp) / "models--mlx-community--Kokoro-82M-bf16").mkdir()
            for configured in (None, "qwen3-tts-base"):
                with self.subTest(configured=configured):
                    self.env.return_value = {key: configured} if configured else {}
                    self.health.side_effect = [ConnectionRefusedError(), voice.VERSION]
                    with voice.auto_serve(self.port):
                        env = self.popen.call_args.kwargs["env"]
                        self.assertEqual(env[key], configured or "kokoro")

    def test_cleanup_on_synthesis_error(self):
        self.health.side_effect = [ConnectionRefusedError(), voice.VERSION]
        with self.assertRaisesRegex(voice.Blocked, "synthesis_failed"):
            with voice.auto_serve(self.port):
                raise voice.Blocked("synthesis_failed", 400)
        self.child.terminate.assert_called_once()
        self.child.wait.assert_called_once()
        self.child.kill.assert_not_called()

    def test_kill_then_reap_only_if_termination_times_out(self):
        self.health.side_effect = [ConnectionRefusedError(), voice.VERSION]
        self.child.wait.side_effect = [voice.subprocess.TimeoutExpired("temporary", 5), -9]
        with voice.auto_serve(self.port):
            pass
        actions = [call[0] for call in self.child.method_calls if call[0] != "poll"]
        self.assertEqual(actions, ["terminate", "wait", "kill", "wait"])

    def test_startup_exit_never_yields(self):
        self.health.side_effect = [ConnectionRefusedError(), voice.VERSION]
        self.child.poll.return_value = 1
        with self.assertRaisesRegex(voice.Blocked, "temporary_voicestudio_exited"):
            with voice.auto_serve(self.port):
                self.fail("Exited child was reported as ready")
        self.child.terminate.assert_not_called()
        self.child.kill.assert_not_called()

    def test_deadline_bounds_health_probe_and_cleans_up(self):
        self.health.side_effect = [ConnectionRefusedError(), TimeoutError()]
        with patch.object(voice.time, "monotonic", side_effect=[0, 59, 60, 60]):
            with self.assertRaisesRegex(voice.Blocked, "temporary_voicestudio_timeout"):
                with voice.auto_serve(self.port):
                    self.fail("Startup deadline ignored")
        self.health.assert_called_with(self.port, timeout=1)
        self.child.terminate.assert_called_once()
        self.child.wait.assert_called_once()

    def test_permission_failure_during_startup_is_not_retried(self):
        self.health.side_effect = [ConnectionRefusedError(), voice.Blocked("denied", 403)]
        with self.assertRaisesRegex(voice.Blocked, "denied"):
            with voice.auto_serve(self.port):
                self.fail("Permission error ignored")
        self.child.terminate.assert_called_once()
        self.child.wait.assert_called_once()

    def test_synthesize_cli_reports_server_ownership(self):
        argv = ["voice.py", "synthesize", "--model", "kittentts", "--language", "en",
                "--text", "Hi", "--output", "demo.wav", "--auto-serve", "--port", str(self.port)]
        for started in (False, True):
            self.health.side_effect = [ConnectionRefusedError(), voice.VERSION] if started else [voice.VERSION]
            with self.subTest(started=started), patch.object(sys, "argv", argv), \
                    patch.object(voice, "synthesize", return_value={"status": "ok"}) as synthesize, \
                    patch.object(sys, "stdout", new_callable=io.StringIO) as output:
                voice.main()
                synthesize.assert_called_once()
                self.assertIs(json.loads(output.getvalue())["auto_served"], started)


if __name__ == "__main__":
    unittest.main()
