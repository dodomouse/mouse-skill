"""Offline animation contracts and an end-to-end Chrome/FFmpeg smoke test."""
import base64
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import canvas_renderer as renderer
import timeline


def fixture():
    visuals = [
        dict(kind="kinetic_hero", eyebrow="MOTION LAB", headline="一句话，让画面动起来",
             subheadline="从想法到动画短片", badges=["本地渲染", "逐帧同步"]),
        dict(kind="flow_diagram", heading="动画如何生成？",
             nodes=[dict(id="a", label="分镜", detail="场景设计"), dict(id="b", label="配音"),
                    dict(id="c", label="合成")],
             edges=[{"from": "a", "to": "b", "label": "台词"}, {"from": "b", "to": "c"}]),
        dict(kind="concept_cards", heading="两条时间线",
             cards=[dict(tag="01", title="画面", body="按帧推进动画"),
                    dict(tag="02", title="声音", body="按样本对齐音效")]),
        dict(kind="code_terminal", heading="本地运行", window_title="Terminal",
             lines=[dict(kind="comment", text="# 预览"), dict(kind="cmd", text="echo ready"),
                    dict(kind="out", text="ready")]),
        dict(kind="metric_chart", heading="每秒呈现的画面",
             metrics=[dict(label="电影", value=24, unit="fps"),
                      dict(label="视频", value=30, display_value="30 fps")]),
        dict(kind="timeline_steps", heading="交付前检查",
             steps=[dict(step="01", title="逐镜预览", detail="检查画面"), dict(title="导出成片")]),
    ]
    return dict(schema_version=1, title="动画工作流", canvas=dict(width=640, height=360),
                fps=dict(num=30, den=1), tts=dict(model="mlx-audio", language="zh",
                                                voice="zf_xiaobei", speed=1),
                scenes=[dict(id=f"s{i}", text=v.get("heading") or v["headline"], visual=v)
                        for i, v in enumerate(visuals, 1)])


def fixture_product():
    product = dict(kind="product_showcase", image_asset_id="product_image",
                   heading="声学分析仪", subheading="采集与频谱分析", badges=["双通道", "实时分析"],
                   motion="light_sweep", backdrop_ring="spectrum", frame_style="auto",
                   callouts=[dict(x=.5, y=.38, label="频谱显示", side="right"),
                             dict(x=.42, y=.7, label="输入", value="2 CH", side="left")])
    acoustics = dict(kind="acoustic_spec", heading="声学指标", subheading="演示数据",
                     visualizer="morph_wave_to_fft",
                     specs=[dict(value=96, label="采样率", unit="kHz"),
                            dict(value=.25, decimals=2, prefix="±", label="示值误差", unit="dB")])
    return dict(fixture(), title="声音测量", motion_preset="product_launch",
                brand_color="#1259EA", secondary_accent="#FBC657", loudnorm_lufs=-16,
                lexicon={"FFT": "快速傅里叶变换"},
                facts=[dict(id="rate", claim="示例采样率为 96 kHz", source_url="https://example.org/spec",
                            quote="96 kHz")],
                scenes=[dict(id="device", text="这台仪器支持双通道采集。", visual=product),
                        dict(id="specs", text="采样率为九十六千赫兹。", caption_text="采样率为 96 kHz。",
                             visual=acoustics)])


def product_assets(transparent=False):
    """Build a small RGB or RGBA instrument graphic without a network or image library."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))

    def pixel(x, y):
        if not (32 <= x < 128 and 10 <= y < 118):
            return bytes((233, 238, 247, 0))
        if 40 <= x < 120 and 20 <= y < 76:
            if x % 8 < 5 and 72 - (x//8 * 19) % 43 <= y <= 72:
                return bytes((55, 230, 191, 255))
            return bytes((14, 32, 60, 255))
        if min((x-60)**2, (x-100)**2) + (y-96)**2 < 120:
            return bytes((248, 181, 58, 255))
        return bytes((54, 82, 127, 255))

    channels = 4 if transparent else 3
    header = struct.pack(">IIBBBBB", 160, 128, 8, 6 if transparent else 2, 0, 0, 0)
    rows = [b"\0" + b"".join(pixel(x, y)[:channels] for x in range(160)) for y in range(128)]
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows)))
    Path("product.png").write_bytes(png + chunk(b"IEND", b""))
    item = dict(id="product_image", path="product.png", kind="image", rights_status="verified",
                sha256=timeline.sha256("product.png"))
    Path("assets.json").write_text(json.dumps(dict(schema_version=1, items=[item])), encoding="utf-8")
    return "assets.json"


class Tags(HTMLParser):
    def __init__(self, doc):
        super().__init__()
        self.names = []
        self.feed(doc)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.names.append(tag)


class CanvasTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)

    def test_visual_contracts(self):
        spec = fixture()
        timeline._check("autopilot", spec)
        renderer.validate_spec(spec)
        invalid = [
            dict(headline=""), dict(nodes=[dict(id="a", label="单节点")]),
            dict(cards=[dict(title="无正文")]*2), dict(lines=[dict(kind="exec", text="echo")]),
            dict(metrics=[dict(label="无效", value=0)]*2), dict(steps=[dict(title="过多")]*6),
        ]
        for scene, bad in zip(spec["scenes"], invalid):
            for change in (bad, {"html": "<script>bad()</script>"}):
                with self.subTest(scene=scene["id"], change=change), patch.dict(scene["visual"], change):
                    with self.assertRaises(ValueError):
                        timeline._check("autopilot", spec)

    def test_duplicate_ids_dangling_edges_and_canvas_bounds(self):
        spec = fixture()
        flow = spec["scenes"][1]["visual"]
        for item, bad in [(spec["scenes"][1], dict(id="s1")), (flow["nodes"][1], dict(id="a")),
                          (flow["edges"][0], dict(to="missing")), (spec["canvas"], dict(width=639)),
                          (spec["canvas"], dict(height=2162)), (spec["fps"], dict(den=0))]:
            with self.subTest(bad=bad), patch.dict(item, bad), self.assertRaises(ValueError):
                renderer.validate_spec(spec)

    def test_product_and_acoustic_schema(self):
        spec = fixture_product()
        product, acoustic = (s["visual"] for s in spec["scenes"])
        timeline._check("autopilot", spec)
        for motion in ("float", "push_in", "light_sweep"):
            for ring in ("orbit", "none", "waveform", "spectrum"):
                with patch.dict(product, motion=motion, backdrop_ring=ring):
                    timeline._check("autopilot", spec)
        for mode in ("fft_1_3_octave", "dual_waveform", "morph_wave_to_fft"):
            with patch.dict(acoustic, visualizer=mode):
                timeline._check("autopilot", spec)
        for obj, bad in [(product, dict(image_asset_id="")), (product, dict(frame_style="raw")),
                         (product, dict(callouts=product["callouts"]*3)), (product, dict(motion="script")),
                         (product["callouts"][0], dict(y=-.01)), (product["callouts"][0], dict(x=1.01)),
                         (acoustic, dict(specs=[])), (acoustic, dict(specs=acoustic["specs"]*3)),
                         (acoustic["specs"][0], dict(decimals=4)), (acoustic["specs"][0], dict(value="1")),
                         (spec, dict(brand_color="invalid"))]:
            with self.subTest(bad=bad), patch.dict(obj, bad), self.assertRaises(ValueError):
                timeline._check("autopilot", spec)

    def test_caption_dictionary_and_evidence_constraints(self):
        spec = fixture_product()
        for bad in ({"facts": [{"claim": "unsourced"}]}, {"facts": spec["facts"]*51},
                    {"lexicon": {"FFT": ""}}, {"lexicon": {"": "empty key"}},
                    {"lexicon": {str(k): "value" for k in range(65)}},
                    {"secondary_accent": "teal"}, {"loudnorm_lufs": -100}):
            with self.subTest(field=next(iter(bad))), self.assertRaises(ValueError):
                renderer.validate_spec(dict(spec, **bad))
        spec["scenes"][0]["caption_text"] = " "
        with self.assertRaises(ValueError):
            renderer.validate_spec(spec)

    def test_product_image_inlined_in_offline_preview(self):
        spec = fixture_product()
        for transparent in (False, True):
            ledger = product_assets(transparent)
            html = renderer.preview_html(spec, [12, 12], base_assets=ledger)
            encoded = base64.b64encode(Path("product.png").read_bytes()).decode("ascii")
            self.assertIn("data:image/png;base64," + encoded, html)
            self.assertIn("img-src data:", html)
            self.assertNotIn("https://example.org/spec", html)
            self.assertNotIn("file://", html)
            for private in (spec["scenes"][1]["caption_text"], spec["scenes"][0]["text"],
                            spec["lexicon"]["FFT"], spec["facts"][0]["claim"]):
                self.assertNotIn(json.dumps(private), html)

    def test_untrusted_product_image(self):
        spec = fixture_product()
        with self.assertRaises(ValueError):
            renderer.preview_html(spec, [1, 1])
        for reason in ("missing", "wrong_kind", "changed", "wrong_format", "unknown_id"):
            ledger = product_assets()
            item = timeline._load(ledger)[0]["items"][0]
            if reason == "missing":
                Path("product.png").unlink()
            elif reason == "wrong_kind":
                item["kind"] = "video"
            elif reason == "changed":
                product_assets(transparent=True)
            elif reason == "wrong_format":
                Path("product.png").write_bytes(b"<svg onload='alert(1)'></svg>")
                item["sha256"] = timeline.sha256("product.png")
            else:
                item["id"] = "other"
            Path(ledger).write_text(json.dumps(dict(schema_version=1, items=[item])), encoding="utf-8")
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                renderer.preview_html(spec, [1, 1], base_assets=ledger)

    def test_real_product_auto_style_acoustic_and_overflow(self):
        if not (renderer.find_browser() and shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("Chrome, FFmpeg and FFprobe required")
        spec = fixture_product()
        spec["scenes"][0]["visual"]["heading"] = "测"*80
        for transparent, expected in ((False, "glass_card"), (True, "seamless_dark")):
            with self.subTest(transparent=transparent):
                report = renderer.render_animated_scenes(spec, [8, 8], expected,
                                                         base_assets=product_assets(transparent))
                self.assertEqual(report["shots"][0]["frame_style"], expected)
                self.assertEqual([s["frame_count"] for s in report["shots"]], [8, 8])
                warnings = report["overflow_warnings"]
                self.assertEqual(timeline._load(report["receipt"])[0]["overflow_warnings"], warnings)
                self.assertEqual(sum(w["element"] == "heading" for w in warnings), 1)
                self.assertTrue(any(w["scene_index"] == 0 and w["element"] and "测" in w["text"]
                                    for w in warnings))
                ledger = timeline._load(report["assets"])[0]
                timeline._check("assets", ledger)
                self.assertEqual(set(timeline._by_id(ledger["items"])),
                                 {"product_image", "anim_device", "anim_specs"})

    def test_preview_treats_user_content_as_data(self):
        spec = fixture()
        before = renderer.preview_html(spec, [12]*6)
        attack = '</script><script>alert(1)</script><img src=x onerror="alert(2)">'
        spec["scenes"][0]["visual"]["headline"] = attack
        spec["title"] = attack
        html = renderer.preview_html(spec, [12]*6)
        self.assertNotIn(attack, html)
        self.assertEqual(Tags(before).names, Tags(html).names)
        self.assertIn("window.__renderSceneFrame", html)
        self.assertIn("requestAnimationFrame", html)
        self.assertNotRegex(html, r'(?i)(?:src|href)\s*=\s*["\'](?:https?:)?//')

    def test_invalid_frame_counts_fail_before_launch(self):
        with patch.object(subprocess, "Popen") as launch:
            for counts in ([12], [0]*6, [True]*6, [1.5]*6):
                with self.subTest(counts=counts), self.assertRaises(ValueError):
                    renderer.render_animated_scenes(fixture(), counts, "invalid")
            launch.assert_not_called()
        self.assertFalse(Path("invalid").exists())

    def test_browser_override_rejects_symbolic_link(self):
        try:
            Path("chrome").symlink_to(sys.executable)
        except OSError as exc:
            self.skipTest(str(exc))
        with patch.dict(os.environ, WUYONG_BROWSER_BIN=str(Path("chrome").absolute())):
            self.assertIsNone(renderer.find_browser())

    def test_reject_stale_or_conflicting_base_and_existing_folder(self):
        Path("base.wav").write_bytes(b"audio fixture")
        item = dict(id="anim_s1", source="local-sfx", kind="audio", path="base.wav",
                    sha256=timeline.sha256("base.wav"), rights_status="verified")
        timeline._write("base.json", dict(schema_version=1, items=[item]))
        with patch.object(subprocess, "Popen") as launch:
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                renderer.render_animated_scenes(fixture(), [1]*6, "out", base_assets="base.json")
            Path("base.wav").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "digest"):
                renderer.render_animated_scenes(fixture(), [1]*6, "out", base_assets="base.json")
            Path("out").mkdir()
            with self.assertRaises(FileExistsError):
                renderer.render_animated_scenes(fixture(), [1]*6, "out")
            launch.assert_not_called()

    def test_interrupted_render_publishes_nothing(self):
        with patch.object(renderer, "find_browser", return_value=Path("test-browser")), \
                patch.object(shutil, "which", return_value="mock"), \
                patch.object(renderer, "_browser"), \
                patch.object(renderer, "_encode_shot", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                renderer.render_animated_scenes(fixture(), [1]*6, "incomplete")
        self.assertEqual(list(Path.cwd().iterdir()), [])

    def test_real_chrome_shots(self):
        if not (renderer.find_browser() and shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("Chrome, FFmpeg and FFprobe required")
        spec = fixture()
        spec["scenes"] = spec["scenes"][:2]
        result = renderer.render_animated_scenes(spec, [12, 12], "render")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(Path("render/receipt.json").is_file())
        self.assertEqual(Path(result["preview"]).resolve(), Path("render/scenes_preview.html").resolve())
        self.assertTrue(Path(result["preview"]).is_file())
        ledger, _ = timeline._load(result["assets"])
        timeline._check("assets", ledger)
        items = timeline._by_id(ledger["items"])
        self.assertEqual(set(items), {"anim_s1", "anim_s2"})
        self.assertEqual([s["frame_count"] for s in result["shots"]], [12, 12])
        for i in (1, 2):
            item = items[f"anim_s{i}"]
            file = Path(f"render/shot-{i:04d}.mp4")
            self.assertEqual(Path(item["path"]), file)
            self.assertEqual(item["sha256"], timeline.sha256(file))
            self.assertEqual((item["kind"], item["source"], item["rights_status"]),
                             ("video", "local-canvas", "verified"))
            probe = timeline._probe(file.resolve(), "mov", "-select_streams", "v:0", "-show_entries",
                                    "stream=width,height:frame=best_effort_timestamp_time")
            stream = probe["streams"][0]
            self.assertEqual((stream["width"], stream["height"]), (640, 360))
            pts = [float(frame["best_effort_timestamp_time"]) for frame in probe["frames"]]
            self.assertEqual(len(pts), 12)
            for j, timestamp in enumerate(pts):
                self.assertAlmostEqual(timestamp, j/30, delta=.00001)
            gray = subprocess.check_output(
                ["ffmpeg", "-nostdin", "-v", "error", "-i", file, "-map", "0:v:0",
                 "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"], timeout=30)
            stride = 640 * 360
            self.assertEqual(len(gray), stride * 12)
            for start in range(0, len(gray), stride):
                self.assertGreater(max(gray[start:start+stride]), 32)
            # A frozen JPEG repeated 12 times would meet the timing checks.
            self.assertGreater(sum(abs(a-b) > 20 for a, b in zip(gray[:stride], gray[-stride:])), 100)


if __name__ == "__main__":
    unittest.main()
