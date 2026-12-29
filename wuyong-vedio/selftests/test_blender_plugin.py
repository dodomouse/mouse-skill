"""The worker is simulated. PNG production, decoding, muxing and composition are real."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import blender_plugin as plugin
import camera_shake
import compose
import model_guard
import timeline


SCENE = dict(schema_version=1, template="product_turntable", width=160, height=90,
             fps=12, frames=12, engine="cycles_cpu")
TOOLS = all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe"))


def png(width, height, flat=None):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))
    row = b"\0" + b"".join(flat or bytes([25, 100, 255*x//width]) for x in range(width))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row*height)) + chunk(b"IEND", b""))


class Renderer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        self.args = SimpleNamespace(action="render-3d", scene="input.json", out_dir="out",
                                    base_assets=None, id="shot", rights_confirmed=False)
        self.binary = Path.cwd() / "mock-blender"
        self.calls = []
        self.inject_failure = None
        self.engines = ["eevee", "cycles_cpu", "cycles_metal"]
        self.real_run = subprocess.run

    def worker(self, argv, **kwargs):
        if argv[0] != str(self.binary):
            return self.real_run(argv, **kwargs)
        self.assertEqual(argv[1:7], ["-b", "--factory-startup", "--disable-autoexec",
                                      "--python-exit-code", "1", "--python"])
        self.assertEqual(argv[8], "--")
        self.assertEqual(len(argv), 11)
        script, params, folder = map(Path, (argv[7], argv[9], argv[10]))
        self.assertEqual(script.parent, plugin.TEMPLATES)
        self.assertTrue(script.is_file())
        self.assertFalse(script.is_symlink())
        self.assertEqual(params.parent, kwargs["cwd"])
        self.assertEqual(kwargs["env"]["HOME"], str(params.parent))
        self.assertEqual(kwargs["env"]["TMPDIR"], str(params.parent))
        self.assertNotIn("PEXELS_API_KEY", kwargs["env"])
        self.assertNotIn("PYTHONPATH", kwargs["env"])
        self.assertLessEqual(kwargs["timeout"], 1800)
        self.calls.append(script.name)
        if script.name == "capability_probe.py":
            timeline._write(folder/"capabilities.json", dict(schema_version=1, blender_version="4.5-test",
                            engines=self.engines, metal_devices=["simulated"]))
        else:
            scene = json.loads(params.read_bytes())
            self.assertEqual(script.stem, scene["template"])
            if self.inject_failure == scene["engine"]:
                return subprocess.CompletedProcess(argv, 1)
            marker = "wrong" if self.inject_failure == "marker" else scene["engine"]
            kwargs["stdout"].write(f"WUYONG_ENGINE={marker}\n".encode())
            normal = png(scene["width"], scene["height"])
            for i in range(1, scene["frames"]+1):
                output = normal
                if i == 3:
                    if self.inject_failure == "missing":
                        continue
                    if self.inject_failure == "size":
                        output = png(64, 64)
                    if self.inject_failure in ("black", "solid"):
                        output = png(160, 90, b"\0\0\0" if self.inject_failure == "black" else b"\x99\x01\xcc")
                (folder / f"{i:04d}.png").write_bytes(output)
        return subprocess.CompletedProcess(argv, 0)

    def render(self, **options):
        Path("input.json").write_text(json.dumps(dict(SCENE, **options)))
        with patch.object(plugin, "_binary", return_value=self.binary), \
                patch.object(subprocess, "run", side_effect=self.worker):
            return plugin.execute(self.args, lambda: None)

    def test_not_found_and_invalid_bin(self):
        with patch.dict(os.environ, WUYONG_BLENDER_BIN=str(self.binary)):
            self.assertEqual(plugin.execute(self.args, None),
                             {"status": "unavailable", "reason": "blender_not_found"})
            if os.name != "nt":
                self.binary.symlink_to(sys.executable)
                self.assertIsNone(plugin._binary())

    def test_schema_and_graph(self):
        nodes = [dict(id="a", layer=0, label="Source"), dict(id="b", layer=1, label="Target")]
        graph = dict(SCENE, template="architecture_nodes", nodes=nodes,
                     edges=[{"from": "a", "to": "b"}], camera_move="push_in")
        plugin._validate(graph)
        plugin._validate(dict(SCENE, template="data_bars_3d", title="Samples", bars=[dict(label="a", value=1)]))
        for invalid in [dict(SCENE, model="a.blend"), dict(SCENE, model="../a.glb"),
                        dict(SCENE, script="untrusted.py"), dict(SCENE, engine="script"),
                        dict(SCENE, width=3840, height=3840), dict(SCENE, frames=601),
                        dict(graph, edges=[{"from": "a", "to": "x"}]),
                        dict(graph, nodes=nodes[:1]*2), dict(SCENE, filter="file")]:
            with self.assertRaises(ValueError):
                plugin._validate(invalid)

    def test_shake_options_and_trust_boundary(self):
        cfg = dict(preset="THE_CLOSEUP")
        plugin._validate(dict(SCENE, camera_shake=cfg))
        for bad in ({}, dict(preset="unknown"), dict(cfg, path="other.py"),
                    dict(cfg, strength=True), dict(cfg, strength=0), dict(cfg, strength=.26)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plugin._validate(dict(SCENE, camera_shake=bad))
        with patch.dict(os.environ, MOUSE_MEDIA_HOME=str(Path.cwd())):
            self.assertEqual(plugin._stage(SCENE, Path.cwd()), (SCENE, {}))
            with self.assertRaisesRegex(ValueError, "Missing or unsafe"):
                camera_shake.sample(cfg, 2, 24)
            folder = Path("camera_shakify")
            folder.mkdir()
            data = folder/"shake_data.py"
            data.write_text('SHAKE_LIST = {}')
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                camera_shake.sample(cfg, 2, 24)
            if os.name != "nt":
                data.rename("other.py")
                data.symlink_to(Path.cwd()/"other.py")
                with self.assertRaisesRegex(ValueError, "unsafe"):
                    camera_shake.sample(cfg, 2, 24)

    def test_shake_interpolation_and_loop(self):
        track = {"THE_CLOSEUP": ("test", 24., {("rotation_euler", 1): [(-1, 0.), (0, 1.)]})}
        with patch.object(camera_shake, "_tracks", return_value=track):
            cfg = dict(preset="THE_CLOSEUP", strength=.2)
            params, digest = plugin._stage(dict(SCENE, camera_shake=cfg, frames=5, fps=48), Path.cwd())
        self.assertEqual(params["shake_offsets"], [[0, 0, 0, 0, y, 0] for y in (0, .1, .2, .1, 0)])
        self.assertEqual(params["camera_shake"]["source_fps"], 24)
        self.assertEqual(digest["shake_data.py"], camera_shake.SHA256)

    @unittest.skipUnless(TOOLS, "Requires FFmpeg")
    def test_shake_data_only_and_receipt(self):
        folder = Path("camera_shakify")
        folder.mkdir()
        data = folder / "shake_data.py"
        data.write_text("SHAKE_LIST = {'THE_CLOSEUP': ('test', 24., {('location', 0): [(0, .3)]})}"
                        "\nraise RuntimeError('do not execute')", encoding="utf-8")
        digest = timeline.sha256(data)
        with patch.dict(os.environ, MOUSE_MEDIA_HOME=str(Path.cwd())), \
                patch.object(camera_shake, "SHA256", digest):
            receipt = self.render(camera_shake=dict(preset="THE_CLOSEUP"))
        self.assertEqual(receipt["camera_shake"]["strength"], .1)
        self.assertEqual(receipt["input_sha256"]["shake_data.py"], digest)

    def test_model_blocks_external_resources_and_invalid_binary(self):
        data = dict(asset={"version": "2.0"}, nodes=[dict(mesh=0)],
                    meshes=[dict(primitives=[dict(attributes={"POSITION": 0})])],
                    buffers=[dict(byteLength=36)], bufferViews=[dict(buffer=0, byteLength=36)],
                    accessors=[dict(bufferView=0, type="VEC3", count=3, componentType=5126)])
        raw = json.dumps(data).encode()
        raw += b" "*(-len(raw) % 4)
        binary = (struct.pack("<4sIII4s", b"glTF", 2, 20+len(raw)+44, len(raw), b"JSON") +
                  raw + struct.pack("<I4s", 36, b"BIN\0") + bytes(36))
        Path("mesh.glb").write_bytes(binary)
        model_guard.validate_model(Path("mesh.glb"))
        Path("mesh.glb").write_bytes(binary[:-1])
        with self.assertRaises(ValueError):
            model_guard.validate_model(Path("mesh.glb"))
        for uri in ("https://example.invalid/object", "../texture", "file:///tmp/bad", "data:text/html;base64,YQ=="):
            data["buffers"][0]["uri"] = uri
            Path("mesh.gltf").write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                model_guard.validate_model(Path("mesh.gltf"))
        data["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(bytes(36)).decode()
        Path("mesh.gltf").write_text(json.dumps(data))
        model_guard.validate_model(Path("mesh.gltf"))
        data["accessors"][0]["count"] = 4
        Path("mesh.gltf").write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "accessor range"):
            model_guard.validate_model(Path("mesh.gltf"))

    def test_texture_dimensions(self):
        raw = png(64, 64)
        self.assertEqual(model_guard._texture_pixels(raw), 4096)
        with self.assertRaisesRegex(ValueError, "texture size"):
            model_guard._texture_pixels(raw[:16] + struct.pack(">I", 9000) + raw[20:])

    def test_explicit_fallback_only(self):
        self.engines = ["cycles_cpu"]
        self.assertEqual(self.render(engine="cycles_metal")["reason"], "engine_unavailable")
        self.assertEqual(self.calls, ["capability_probe.py"])
        self.assertFalse(Path("out").exists())

    @unittest.skipUnless(TOOLS, "Requires FFmpeg")
    def test_probe_one_frame(self):
        self.args = SimpleNamespace(action="blender-doctor", engine="cycles_metal", probe_render=True)
        result = self.render()
        self.assertEqual(result["actual_engine"], "cycles_metal")
        self.assertEqual(result["render_probe"], "pass")
        self.assertEqual(len(result["frame_sha256"]), 1)

    @unittest.skipUnless(TOOLS, "Requires FFmpeg")
    def test_corrupt_transitions_and_engine_mismatch_are_blocked(self):
        for failure in ("marker", "black", "solid", "missing", "size"):
            self.inject_failure = failure
            self.assertEqual(self.render()["status"], "blocked", failure)
            self.assertFalse(Path("out").exists())

    @unittest.skipUnless(TOOLS, "Requires FFmpeg")
    def test_fallback_and_stock_composition(self):
        self.inject_failure = "cycles_metal"
        result = self.render(engine="cycles_metal", allow_fallback=True)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["fallback_reason"], "blender_process_failed")
        self.assertEqual(result["requested_engine"], "cycles_metal")
        self.assertEqual(result["actual_engine"], "cycles_cpu")
        self.assertTrue(all(Path(path).is_file() for path in result["stills"]))
        self.assertEqual(len(timeline._load("out/receipt.json")[0]["frame_sha256"]), 12)
        with self.assertRaises(ValueError):
            self.render()
        tts = dict(model="mlx-audio", voice="zf_xiaobei", language="zh", speed=1)
        board = dict(schema_version=1, mode="audio_first", canvas=dict(width=160, height=90),
                     fps=dict(num=12, den=1), tts=tts, scenes=[
                         dict(id="s", text="test", shot_type="stock_video", asset_ids=["shot"])])
        timeline._write("board.json", board)
        timeline.validate("board.json", result["assets"], "jobs.json")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
                        "sine=frequency=630:sample_rate=24000:duration=1", "take.wav"], check=True, timeout=30)
        take = dict(id="s", text_hash=hashlib.sha256(b"test").hexdigest(), **tts, status="ok",
                    wav="take.wav", sha256=timeline.sha256("take.wav"), rate=24000, sample_count=24000)
        timeline._write("takes.json", dict(schema_version=1, jobs_sha256=timeline.sha256("jobs.json"), takes=[take]))
        timeline.plan("board.json", result["assets"], "takes.json", "timeline.json")
        receipt = compose.compose("timeline.json", "film")
        report = compose.verify("timeline.json", receipt["video"], "qa")
        self.assertEqual(report["frames"], 12)


if __name__ == "__main__":
    unittest.main()
