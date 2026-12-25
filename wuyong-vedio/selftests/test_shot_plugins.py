"""Offline unit tests for deterministic external shot plugins and rough-cut isolation."""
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
import shot_plugins as plugins
import timeline

TOOLS = all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe"))


def _make_sample_mp4(target: Path, *, width=320, height=180, fps=24, seconds=1, black=False):
    src = f"color=c=black:s={width}x{height}:r={fps}:d={seconds}" if black else f"testsrc2=s={width}x{height}:r={fps}:d={seconds}"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-n",
            "-f", "lavfi", "-i", src,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(target),
        ],
        check=True,
        timeout=30,
    )


class ShotPluginTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        self.real_run = subprocess.run

    def test_missing_binaries_return_unavailable_and_reject_symlinks(self):
        fake = Path.cwd() / "fake-bin"
        for kind, (env_key, _) in plugins.BIN_ENV.items():
            with patch.dict(os.environ, {env_key: str(fake)}):
                res = plugins.doctor(kind)
                self.assertEqual(res["status"], "unavailable")
                if os.name != "nt":
                    fake_target = Path(sys.executable)
                    link = Path.cwd() / f"link-{kind}"
                    link.symlink_to(fake_target)
                    with patch.dict(os.environ, {env_key: str(link)}):
                        self.assertIsNone(plugins._binary(kind))

    def test_vhs_spec_blocks_quotes_backticks_and_control_chars(self):
        bad_specs = [
            {"schema_version": 1, "plugin": "vhs", "steps": [{"command": 'echo "bad"'}]},
            {"schema_version": 1, "plugin": "vhs", "steps": [{"command": "echo `id`"}]},
            {"schema_version": 1, "plugin": "vhs", "steps": [{"command": "echo ok\nrm -rf /"}]},
            {"schema_version": 1, "plugin": "vhs", "width": 321, "height": 180, "steps": [{"command": "ls"}]},
        ]
        for bad in bad_specs:
            with self.assertRaises(ValueError):
                plugins._validate_spec(bad, "vhs")

    @unittest.skipUnless(TOOLS, "Requires FFmpeg")
    def test_vhs_simulated_repl_and_render_publish(self):
        binary = Path.cwd() / "mock-vhs"
        binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        binary.chmod(0o755)
        spec = {
            "schema_version": 1,
            "plugin": "vhs",
            "width": 320,
            "height": 180,
            "fps": 24,
            "steps": [{"command": "pocket-tts generate --text hello", "output_lines": ["Saved hello.wav"], "pause_ms": 400}],
        }
        timeline._write("vhs_spec.json", spec)

        def fake_run(argv, **kwargs):
            if argv[0] != str(binary):
                return self.real_run(argv, **kwargs)
            work = Path(kwargs["cwd"])
            tape = (work / "demo.tape").read_text(encoding="utf-8")
            self.assertIn("repl_sim.py repl_steps.json", tape)
            self.assertNotIn("PYTHONPATH", kwargs["env"])
            self.assertEqual(kwargs["env"]["HOME"], str(work))
            _make_sample_mp4(work / "shot.mp4", width=320, height=180, fps=24)
            return subprocess.CompletedProcess(argv, 0)

        with patch.dict(os.environ, WUYONG_VHS_BIN=str(binary)), patch.object(subprocess, "run", side_effect=fake_run):
            receipt = plugins.render_shot("vhs", "vhs_spec.json", "vhs_out", asset_id="cli_demo")
        self.assertEqual(receipt["status"], "ok")
        self.assertTrue(Path("vhs_out/shot.mp4").is_file())
        self.assertEqual(len(receipt["stills"]), 3)
        assets, _ = timeline._load("vhs_out/assets.json")
        self.assertEqual(assets["items"][0]["source"], "local-vhs")

    @unittest.skipUnless(TOOLS, "Requires FFmpeg")
    def test_manim_requires_template_marker_and_rejects_black_frames(self):
        binary = Path.cwd() / "mock-manim"
        binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        binary.chmod(0o755)
        spec = {
            "schema_version": 1,
            "plugin": "manim",
            "template": "pipeline_flow",
            "width": 320,
            "height": 180,
            "fps": 24,
            "title": "Audio-First Pipeline",
            "stages": [{"id": "s1", "label": "Validate"}, {"id": "s2", "label": "Compose"}],
        }
        timeline._write("manim_spec.json", spec)
        mode = {"black": False, "marker": True}

        def fake_run(argv, **kwargs):
            if argv[0] != str(binary):
                return self.real_run(argv, **kwargs)
            work = Path(kwargs["cwd"])
            if mode["marker"]:
                kwargs["stdout"].write(b"WUYONG_MANIM_TEMPLATE=pipeline_flow\n")
            _make_sample_mp4(work / "shot.mp4", width=320, height=180, fps=24, black=mode["black"])
            return subprocess.CompletedProcess(argv, 0)

        with patch.dict(os.environ, WUYONG_MANIM_BIN=str(binary)), patch.object(subprocess, "run", side_effect=fake_run):
            mode["marker"] = False
            blocked = plugins.render_shot("manim", "manim_spec.json", "m_bad1")
            self.assertEqual(blocked["status"], "blocked")
            self.assertEqual(blocked["reason"], "manim_template_marker_missing")
            self.assertFalse(Path("m_bad1").exists())

            mode["marker"] = True
            mode["black"] = True
            blocked2 = plugins.render_shot("manim", "manim_spec.json", "m_bad2")
            self.assertEqual(blocked2["reason"], "black_or_uniform_frame")

            mode["black"] = False
            ok = plugins.render_shot("manim", "manim_spec.json", "m_ok", asset_id="flow")
            self.assertEqual(ok["status"], "ok")
            self.assertEqual(ok["frame_count"], 24)

    @unittest.skipUnless(TOOLS, "Requires FFmpeg")
    def test_effectcraft_and_rough_cut_bounded_execution(self):
        ec_bin = Path.cwd() / "mock-ec"
        ae_bin = Path.cwd() / "mock-ae"
        for b in (ec_bin, ae_bin):
            b.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            b.chmod(0o755)
        timeline._write("ec.json", {
            "schema_version": 1, "plugin": "effectcraft", "preset": "neon_title",
            "title": "Launch", "subtitle": "v0.3", "width": 320, "height": 180, "fps": 24, "duration_ms": 1000,
        })
        _make_sample_mp4(Path("raw.mp4"), width=320, height=180, fps=24, seconds=2)

        def fake_run(argv, **kwargs):
            if argv[0] == str(ec_bin):
                out_idx = argv.index("--out") + 1
                _make_sample_mp4(Path(argv[out_idx]), width=320, height=180, fps=24, seconds=1)
                return subprocess.CompletedProcess(argv, 0)
            if argv[0] == str(ae_bin):
                self.assertIn("--no-open", argv)
                out_idx = argv.index("--output-file") + 1
                _make_sample_mp4(Path(argv[out_idx]), width=320, height=180, fps=24, seconds=1)
                return subprocess.CompletedProcess(argv, 0)
            return self.real_run(argv, **kwargs)

        with patch.dict(os.environ, WUYONG_EFFECTCRAFT_BIN=str(ec_bin), WUYONG_AUTO_EDITOR_BIN=str(ae_bin)), \
                patch.object(subprocess, "run", side_effect=fake_run):
            ec_res = plugins.render_shot("effectcraft", "ec.json", "ec_out", asset_id="intro")
            self.assertEqual(ec_res["status"], "ok")
            rc_res = plugins.rough_cut("raw.mp4", "rc_out", asset_id="trimmed", audio_threshold=0.04, margin_ms=150)
            self.assertEqual(rc_res["status"], "ok")
            self.assertLess(rc_res["output_frames"], rc_res["source_frames"])

        with self.assertRaises(ValueError):
            plugins.rough_cut("raw.mp4", "rc_bad", audio_threshold=0.9)


if __name__ == "__main__":
    unittest.main()
