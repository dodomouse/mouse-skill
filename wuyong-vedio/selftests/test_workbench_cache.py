"""Local storyboard export, per-shot reuse and native video interop."""
from html.parser import HTMLParser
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
import canvas_renderer as renderer
import timeline
import workbench
if __package__:
    from . import test_canvas_renderer as samples
else:
    import test_canvas_renderer as samples


def fixture():
    scenes = [dict(id=key, text=title, visual=dict(kind="kinetic_hero", headline=title))
              for key, title in (("intro", "听见细节"), ("body", "实时测量"), ("end", "查看结果"))]
    return dict(schema_version=1, title="声学观察", canvas=dict(width=640, height=360),
                fps=dict(num=30, den=1), scenes=scenes,
                tts=dict(model="mlx-audio", language="zh", voice="zf_xiaobei", speed=1))


def external_scene():
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
                    "color=blue:s=320x180:r=30:d=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "source.mp4"], check=True, timeout=30)
    item = dict(id="footage", kind="video", path="source.mp4", rights_status="verified",
                sha256=timeline.sha256("source.mp4"))
    timeline._write("assets.json", dict(schema_version=1, items=[item]))
    return dict(id="insert", text="录制片段", visual=dict(kind="external_clip", asset_id="footage",
                                                     clip_in_us=500000, prompt_notes="蓝色背景"))


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.csp = ""
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        meta = dict(attrs)
        if tag == "meta" and meta.get("http-equiv", "").lower() == "content-security-policy":
            self.csp = meta.get("content", "")
        self.tags.append((tag, tuple(key for key, _ in attrs)))


class WorkbenchCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)

    def tools(self, *, browser=True):
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("FFmpeg and FFprobe required")
        if browser and not renderer.find_browser():
            self.skipTest("Chrome, Chromium or Edge required")

    def test_export_escapes_authored_html_and_writes_structured_prompts(self):
        spec = fixture()
        timeline._write("normal.json", spec)
        workbench.export_workbench("normal.json", "normal")
        baseline = Page(Path("normal/storyboard.html").read_text("utf-8"))
        attack = '</script><script>alert(1)</script><img src=x onerror="alert(2)">'
        spec["title"] = attack
        spec["scenes"][0]["text"] = attack
        spec["scenes"][1]["visual"]["headline"] = attack
        timeline._write("input.json", spec)
        workbench.export_workbench("input.json", "work")
        html = Path("work/storyboard.html").read_text("utf-8")
        page = Page(html)
        self.assertIn("default-src 'none'", page.csp)
        self.assertNotIn(attack, html)
        self.assertEqual(page.tags, baseline.tags)
        self.assertFalse(any(key.startswith("on") for _, keys in page.tags for key in keys))
        shots = json.loads(Path("work/prompts.json").read_text("utf-8"))["shots"]
        self.assertEqual([shot["scene_id"] for shot in shots], ["intro", "body", "end"])
        fields = {"subject", "scene", "action", "camera", "lighting", "audio_direction",
                  "continuity", "constraints"}
        for shot in shots:
            self.assertTrue(fields <= shot["prompt"].keys())
            self.assertTrue(all(shot["prompt"][key] is not None for key in fields))

    def test_direction_and_review_without_media_or_rendering(self):
        spec = fixture()
        attack = '</textarea><img src=x onerror="alert(1)">'
        spec["entity_bible"] = [dict(id="meter", immutable_traits=["双接口"])]
        spec["scenes"][0]["entity_ids"] = ["meter"]
        spec["scenes"].insert(1, dict(
            id="turn", entity_ids=["meter"], text="如果未锁定，不可切换。",
            caption_text="Do not switch at 48 kHz", visual=dict(kind="external_clip", asset_id="clip"),
            direction=dict(goal="展示接口", reference=attack, action="旋转", camera="近景", motion_test=attack)))
        timeline._write("input.json", spec)
        report = workbench.export_workbench("input.json", "board")
        board = timeline._load(report["prompts"])[0]
        review = board["review"]
        self.assertEqual(review["key_shots"], ["intro", "turn", "end"])
        self.assertEqual(review["continuity"]["meter"], ["intro", "turn"])
        self.assertEqual(review["listen_for"]["turn"], {"否定与限制": ["未", "不", "not"],
                         "数字与单位": ["48 kHz"], "因果与条件": ["如果"]})
        shot = board["shots"][1]
        self.assertEqual((shot["prompt"]["camera"], shot["prompt"]["action"]), ("近景", "旋转"))
        self.assertEqual(report["pending_clip_ids"], ["clip"])
        html = Path(report["html"]).read_text("utf-8")
        self.assertNotIn(attack, html)
        self.assertIn("intro → turn", html)
        self.assertIn("动作试拍", html)
        self.assertIn("48 kHz", html)

    def test_review_defaults_and_invalid_directions(self):
        spec = fixture()
        for n in (1, 2, 3):
            timeline._write(f"input{n}.json", dict(spec, scenes=spec["scenes"][:n]))
            result = workbench.export_workbench(f"input{n}.json", f"board{n}")
            review = timeline._load(result["prompts"])[0]["review"]
            self.assertEqual(review["key_shots"], ["intro", "body", "end"][:n])
            self.assertFalse(review["motion_tests"])
        for bad in ({"goal": " "}, {"camera": "近景"}, {"goal": "检查", "action": "x"*321},
                    {"goal": "检查", "unknown": 1}):
            spec["scenes"][0]["direction"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                renderer.validate_spec(spec)

    def test_change_one_shot_then_reuse_all_without_browser(self):
        self.tools()
        spec = fixture()
        render = renderer.render_animated_scenes
        prev = render(spec, [6]*3, "run/stages/animation")
        spec["scenes"][0]["direction"] = dict(goal="明确听众", camera="近景")
        spec["scenes"][1]["visual"]["headline"] = "声压级测量"
        with patch.object(renderer, "_encode_shot", wraps=renderer._encode_shot) as encoder:
            edited = render(spec, [6]*3, "edited", reuse_from="run")
            self.assertEqual(encoder.call_count, 1)
        self.assertEqual([(row["scene_id"], row["kind"], row["reused"]) for row in edited["reuse"]],
                         [("intro", "canvas", True), ("body", "canvas", False), ("end", "canvas", True)])
        for i in range(3):
            old_key, new_key = prev["reuse"][i]["cache_key"], edited["reuse"][i]["cache_key"]
            self.assertTrue(new_key)
            self.assertEqual(old_key == new_key, i != 1)
            self.assertEqual(prev["shots"][i]["sha256"] == edited["shots"][i]["sha256"], i != 1)
        with patch.object(renderer, "_browser", side_effect=AssertionError("unexpected Chrome launch")):
            repeat = render(spec, [6]*3, "repeat", reuse_from="edited")
        self.assertEqual([row["reused"] for row in repeat["reuse"]], [True]*3)
        for old, new in zip(edited["shots"], repeat["shots"]):
            self.assertEqual(timeline.sha256(new["path"]), old["sha256"])
        # Swapping a valid, equally long shot must invalidate that candidate.
        shutil.copyfile("edited/shot-0001.mp4", "edited/shot-0002.mp4")
        recovered = render(spec, [6]*3, "recovered", reuse_from="edited")
        self.assertEqual([row["reused"] for row in recovered["reuse"]], [True, False, True])
        Path("edited/shot-0002.mp4").unlink()
        for root in ("edited", "nonexistent", "../escape"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                render(spec, [6]*3, "invalid", reuse_from=root)
            self.assertFalse(Path("invalid").exists())

    def test_product_cache_metadata_and_image_digest(self):
        self.tools()
        spec = samples.fixture_product()
        spec["scenes"][0]["visual"]["heading"] = "测"*80
        render = renderer.render_animated_scenes
        assets = samples.product_assets()
        before = render(spec, [2, 2], "base", base_assets=assets)
        spec["scenes"][0]["caption_text"] = "字幕调整"
        after = render(spec, [2, 3], "changed", base_assets=assets, reuse_from="base")
        self.assertEqual([row["reused"] for row in after["reuse"]], [True, False])
        self.assertEqual(after["shots"][0]["frame_style"], "glass_card")
        self.assertTrue(before["overflow_warnings"])
        self.assertEqual(before["overflow_warnings"], after["overflow_warnings"])
        replaced = render(spec, [2, 3], "image", base_assets=samples.product_assets(True),
                          reuse_from="changed")
        self.assertEqual([row["reused"] for row in replaced["reuse"]], [False, True])
        self.assertEqual(replaced["shots"][0]["frame_style"], "seamless_dark")

    def test_cover_and_entity_references(self):
        spec = fixture()
        spec["cover"] = {"scene_id": "intro"}
        spec["scenes"][0]["entity_ids"] = ["analyzer"]
        entity = dict(id="analyzer", name="分析仪", immutable_traits=["圆形旋钮"],
                      reference_asset_ids=["product_image"])
        for entities in ([], [entity, entity]):
            with self.assertRaises(ValueError):
                renderer.validate_spec(dict(spec, entity_bible=entities))
        spec["entity_bible"] = [entity]
        with self.assertRaises(ValueError):
            renderer.validate_spec(dict(spec, cover={"scene_id": "missing"}))
        timeline._write("input.json", spec)
        with self.assertRaises(ValueError):
            workbench.export_workbench("input.json", "board")
        self.tools(browser=False)
        report = workbench.export_workbench("input.json", "board", base_assets=samples.product_assets())
        html = Path(report["html"]).read_text("utf-8")
        self.assertIn("data:image/png;base64,", html)
        self.assertNotIn(str(Path.cwd()), html)
        shot = timeline._load(report["prompts"])[0]["shots"][0]
        self.assertIn("圆形旋钮", shot["prompt"]["continuity"])
        self.assertIn("NO background music", shot["prompt"]["audio_direction"])

    def test_external_only_preserves_in_point_and_rejects_short_material_without_browser(self):
        self.tools(browser=False)
        spec = dict(fixture(), scenes=[external_scene()])
        with patch.object(renderer, "find_browser", return_value=None), \
                patch.object(renderer, "_browser", side_effect=AssertionError("unexpected Chrome launch")):
            result = renderer.render_animated_scenes(spec, [12], "trim", base_assets="assets.json")
            self.assertEqual(result["reuse"][0]["kind"], "external_clip")
            shot = result["shots"][0]
            self.assertEqual((shot["asset_id"], shot["clip_in_us"], shot["frame_count"]),
                             ("footage", 500000, 12))
            self.assertEqual(timeline.safe_path(shot["path"]), Path("source.mp4").resolve())
            self.assertEqual(shot["sha256"], timeline.sha256("source.mp4"))
            self.assertFalse(list(Path("trim").glob("*.mp4")))
            # 15 frames remain after the in-point. A 16th frame must not be fabricated.
            with self.assertRaises(ValueError):
                renderer.render_animated_scenes(spec, [16], "too-short", base_assets="assets.json")
            self.assertFalse(Path("too-short").exists())

    def test_external_clip_between_canvas_shots(self):
        self.tools()
        spec = fixture()
        spec["scenes"][1] = external_scene()
        result = renderer.render_animated_scenes(spec, [4, 7, 5], "mixed", base_assets="assets.json")
        self.assertEqual([row["kind"] for row in result["reuse"]], ["canvas", "external_clip", "canvas"])
        self.assertEqual([row["scene_id"] for row in result["reuse"]], ["intro", "insert", "end"])
        self.assertEqual([shot["frame_count"] for shot in result["shots"]], [4, 7, 5])
        ledger = timeline._load(result["assets"])[0]
        timeline._check("assets", ledger)
        self.assertEqual(set(timeline._by_id(ledger["items"])),
                         {"footage", "anim_intro", "anim_end"})

    def test_portrait_canvas_has_visible_frames_and_no_overflow(self):
        self.tools()
        spec = samples.fixture()
        spec["canvas"] = dict(width=360, height=640)
        spec["scenes"].extend(samples.fixture_product()["scenes"])
        result = renderer.render_animated_scenes(spec, [5]*8, "portrait",
                                                base_assets=samples.product_assets(transparent=True))
        self.assertEqual(result["overflow_warnings"], [])
        self.assertEqual(len(result["shots"]), 8)
        for shot in result["shots"]:
            with self.subTest(scene=shot["scene_id"]):
                path = timeline.safe_path(shot["path"])
                stream = timeline._probe(path, "mov", "-select_streams", "v:0", "-show_entries",
                                         "stream=width,height")["streams"][0]
                self.assertEqual((stream["width"], stream["height"]), (360, 640))
                frames = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", path,
                                                  "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"], timeout=30)
                stride = 360*640
                self.assertEqual(len(frames), 5*stride)
                for start in range(0, len(frames), stride):
                    self.assertGreater(max(frames[start:start+stride]), 32)


if __name__ == "__main__":
    unittest.main()
