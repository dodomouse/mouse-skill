"""Exercise the optional asset path without a real network, key or Blender."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import media_sources
import polyhaven


def encoded(value):
    return json.dumps(value, separators=(",", ":")).encode()


def meta(path, data):
    return dict(url=polyhaven.CDN + "/" + path, size=len(data),
                md5=hashlib.md5(data, usedforsecurity=False).hexdigest())


class PolyHavenTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder.name)
        parser = argparse.ArgumentParser()
        polyhaven.add_commands(parser.add_subparsers(dest="action", required=True))
        self.parse = parser.parse_args
        self.info = {"name": "Desk", "type": 2, "authors": {"Artist": "All"}, "tags": ["furniture"]}
        self.buffer = bytes(36)
        self.doc = dict(asset=dict(version="2.0"), scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
                        meshes=[dict(primitives=[dict(attributes=dict(POSITION=0))])],
                        buffers=[dict(uri="desk.bin", byteLength=36)],
                        bufferViews=[dict(buffer=0, byteLength=36)],
                        accessors=[dict(type="VEC3", count=3, componentType=5126, bufferView=0)])
        self.hdr = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 8\n" + bytes([2, 2, 0, 8]) + bytes([136, 128])*4
        self.key = "desk"
        self.main = meta("Models/gltf/1k/desk/desk_1k.gltf", encoded(self.doc))
        self.main["include"] = {"desk.bin": meta("Models/gltf/4k/desk/desk.bin", self.buffer)}
        self.args = self.parse(["polyhaven-fetch", "model", self.key, "out", "--allow-tun-fake-ip"])

    def request(self, provider, url, kind, *, allow_tun_fake_ip):
        self.assertEqual(provider, "polyhaven")
        self.assertEqual(allow_tun_fake_ip, self.args.allow_tun_fake_ip)
        if kind == "json":
            data = {
                "/info/desk": self.info, "/assets?t=models": {"desk": self.info},
                "/files/desk": {"gltf": {"1k": {"gltf": self.main}}, "hdri": {"1k": {"hdr": self.main}}},
            }[url.removeprefix(polyhaven.API)]
            return "application/json", encoded(data)
        self.assertEqual(kind, "polyhaven")
        return "application/octet-stream", {".gltf": encoded(self.doc), ".bin": self.buffer, ".hdr": self.hdr}[Path(url).suffix]

    def run_cli(self):
        with patch.object(media_sources, "_request", side_effect=self.request):
            return polyhaven.execute(self.args)

    def test_api_identity_and_visible_credit(self):
        self.args = self.parse(["polyhaven-search", "model", "furniture"])
        with patch.object(media_sources, "_Connection") as conn, patch.dict(media_sources._LAST, clear=True):
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = encoded({"desk": self.info})
            response.getheader.side_effect = lambda key, default=None: {
                "Content-Type": "application/json"}.get(key, default)
            result = polyhaven.execute(self.args)
            self.assertIn("Poly Haven", result["credit"])
            self.assertEqual(result["results"][0]["license"], "CC0-1.0")
            self.assertIn("ToS.md", result["terms"])
            self.assertEqual(conn.call_args.args[0], "api.polyhaven.com")
            context = conn.call_args.kwargs["context"]
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            call = conn.return_value.request.call_args
            self.assertEqual(call.args, ("GET", "/assets?t=models"))
            self.assertEqual(set(call.kwargs["headers"]), {"User-Agent"})
            self.assertRegex(call.kwargs["headers"]["User-Agent"], r"WuyongMedia|mouse-skill")
            response.status = 302
            response.getheader.return_value = "https://example.invalid/"
            with self.assertRaisesRegex(ValueError, "redirect"):
                polyhaven.execute(self.args)

    def test_seals_model_and_retains_credits(self):
        result = self.run_cli()
        body = Path(result["path"]).read_bytes()
        self.assertTrue(json.loads(body)["buffers"][0]["uri"].startswith("data:application/octet-stream;base64,"))
        self.assertNotIn(b"desk.bin", body)
        row = json.loads(Path(result["assets"]).read_text())["items"][0]
        self.assertEqual(row["sha256"], hashlib.sha256(body).hexdigest())
        self.assertEqual(len(row["downloads"]), 2)
        credits = Path(result["credits"]).read_text()
        for text in ("Powered by Poly Haven", "CC0-1.0", "https://polyhaven.com/a/desk", row["sha256"]):
            self.assertIn(text, credits)
        with self.assertRaises(FileExistsError):
            self.run_cli()
        self.assertEqual(Path(result["path"]).read_bytes(), body)

    def test_hdr_integrity_including_scanline(self):
        self.info["type"] = 0
        self.args = self.parse(["polyhaven-fetch", "hdri", "desk", "out"])
        self.main = meta("HDRIs/hdr/1k/desk_1k.hdr", self.hdr)
        self.hdr = self.hdr[:-1]
        with self.assertRaisesRegex(ValueError, "byte count"):
            self.run_cli()
        self.main = meta("HDRIs/hdr/1k/desk_1k.hdr", self.hdr)
        with self.assertRaisesRegex(ValueError, "HDR"):
            self.run_cli()
        self.assertFalse(Path("out").exists())
        self.hdr += bytes([128])
        self.main = meta("HDRIs/hdr/1k/desk_1k.hdr", self.hdr)
        self.assertEqual(Path(self.run_cli()["path"]).read_bytes(), self.hdr)

    def test_reject_bad_manifest_before_download(self):
        for change in (dict(size=True), dict(size=polyhaven.LIMIT+1), dict(md5="0"*32),
                       dict(url="https://dl.polyhaven.org.evil.test/desk.gltf"),
                       dict(url=polyhaven.CDN + "/Models/gltf/1k/desk/desk.blend"),
                       dict(include={"../escape.bin": next(iter(self.main["include"].values()))})):
            with self.subTest(change=change), patch.dict(self.main, change), self.assertRaises(ValueError):
                self.run_cli()
            self.assertFalse(Path("out").exists())

    def test_reject_truncated_texture_even_with_matching_digest(self):
        uri = "textures/desk_diff_1k.jpg"
        self.doc["images"] = [dict(uri=uri, mimeType="image/jpeg")]
        data = b"\xff\xd8\xfftruncated"
        self.main.update(meta("Models/gltf/1k/desk/desk_1k.gltf", encoded(self.doc)))
        self.main["include"][uri] = meta("Models/jpg/1k/desk/desk_diff_1k.jpg", data)

        def request(provider, url, kind, **options):
            if url.endswith(".jpg"):
                return "image/jpeg", data
            return self.request(provider, url, kind, **options)

        with patch.object(media_sources, "_request", side_effect=request), self.assertRaisesRegex(ValueError, "texture"):
            polyhaven.execute(self.args)
        self.assertFalse(Path("out").exists())

    def test_reject_unlisted_resources_script_and_links(self):
        for value in (dict(script="bad"), dict(extras={"uri": "file:///bad"}),
                      dict(buffers=[dict(uri="https://example.invalid", byteLength=36)])):
            with patch.dict(self.doc, value):
                self.main.update(meta("Models/gltf/1k/desk/desk_1k.gltf", encoded(self.doc)))
                with self.assertRaises(ValueError):
                    self.run_cli()
                self.assertFalse(Path("out").exists())
        self.args.out_dir = Path("../bad")
        with self.assertRaises(ValueError):
            self.run_cli()
        try:
            Path("link").symlink_to(Path.cwd(), target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        self.args.out_dir = Path("link/out")
        with self.assertRaisesRegex(ValueError, "Symlink"):
            self.run_cli()


if __name__ == "__main__":
    unittest.main()
