"""Offline checks for pinned media sources and opt-in runtime selection."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import call, patch

spec = importlib.util.spec_from_file_location("media_setup", Path(__file__).with_name("media.py"))
media = importlib.util.module_from_spec(spec)
spec.loader.exec_module(media)


def cli(*args):
    output = io.StringIO()
    with patch.object(sys, "argv", ["media.py", *args]), contextlib.redirect_stdout(output):
        media.main()
    return output.getvalue()


class SelectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "media"
        home = patch.object(media, "HOME", self.home)
        home.start()
        self.addCleanup(home.stop)

    def test_legacy_groups_do_not_install_optional_repos(self):
        video = ["hyperframes", "remotion", "GPT-code-video-skills"]
        for args, names, node in [
            ([], video + ["VoiceStudio"], True),
            (["--only", "video"], video, True),
            (["--only", "voice"], ["VoiceStudio"], False),
        ]:
            with self.subTest(args=args), patch.object(media, "checkout") as checkout, \
                    patch.object(media, "node_runtime") as runtime:
                cli("setup", *args)
                self.assertCountEqual(checkout.call_args_list,
                                      [call(name, media.LOCK[name], True) for name in names])
                self.assertEqual(runtime.call_args_list, [call(True)] if node else [])

    def test_explicit_sources_are_deduplicated_and_do_not_use_node(self):
        args = ["--repo", "MMAudio", "--repo", "camera_shakify", "--repo", "MMAudio"]
        with patch.object(media, "checkout") as checkout, patch.object(media, "node_runtime") as runtime:
            for action in ("setup", "verify"):
                cli(action, *args)
                self.assertCountEqual(checkout.call_args_list, [
                    call(name, media.LOCK[name], action == "setup") for name in ("MMAudio", "camera_shakify")
                ])
                checkout.reset_mock()
            rows = json.loads(cli("status", *args))
            self.assertEqual(set(rows), {"MMAudio", "camera_shakify"})
            self.assertEqual(rows["MMAudio"]["weights_license"], "CC-BY-NC-4.0")
            self.assertEqual(json.loads(cli("status", "--repo", "hyperframes"))["hyperframes"]["kind"], "source")
            runtime.assert_not_called()

    def test_optional_status_read_only_and_source_pins(self):
        with patch.object(media, "node_runtime") as runtime:
            rows = json.loads(cli("status", "--only", "optional"))
            runtime.assert_not_called()
        self.assertFalse(self.home.exists())
        self.assertEqual(set(rows), {"mcp-for-blender", "OpenUSD", "infinigen", "BlenderGIS", "MoGe",
                                     "camera_shakify", "Gaffer", "sam-3d-objects", "mpfb2", "freemocap", "MMAudio"})
        for name, row in rows.items():
            self.assertTrue(row["optional"])
            self.assertTrue(row["url"].endswith(f"/{name}.git"))
            self.assertRegex(row["commit"], "^[0-9a-f]{40}$")
            self.assertEqual(row["status"], "missing_or_modified")

    def test_valid_runtime_status_is_pure_json_and_detects_corrupt_package(self):
        node = self.home / "node"
        node.mkdir(parents=True)
        for name in ("package.json", "package-lock.json"):
            (node / name).write_bytes((media.ROOT / "locks/media" / name).read_bytes())
        for name, version in json.loads((node / "package.json").read_text())["dependencies"].items():
            package = node / "node_modules" / name / "package.json"
            package.parent.mkdir(parents=True)
            package.write_text(json.dumps({"version": version}))
        runtime = json.loads(cli("status", "--only", "video"))["node_runtime"]
        self.assertEqual((runtime["status"], runtime["kind"]), ("ok", "runtime"))
        package.write_text("{")
        self.assertEqual(json.loads(cli("status"))["node_runtime"]["status"], "missing_or_modified")

    def test_invalid_selection_fails_before_install(self):
        for args in (["--repo", "../unlisted"], ["--only", "video", "--repo", "MoGe"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cli("setup", *args)
            self.assertFalse(self.home.exists())


if __name__ == "__main__":
    unittest.main()
