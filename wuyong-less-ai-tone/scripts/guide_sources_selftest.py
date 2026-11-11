#!/usr/bin/env python3
"""Behavior tests for offline guidance provenance and bundled MIT notices."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
import guide_sources as guides

ROOT = Path(__file__).absolute().parent.parent


class GuidanceSourcesTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="guidance-package-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name).resolve()
        self.skill = self.directory / "copied-skill"
        (self.skill / "scripts").mkdir(parents=True)
        shutil.copyfile(ROOT / "scripts/guide_sources.py", self.skill / "scripts/guide_sources.py")
        shutil.copyfile(ROOT / "guides.lock.json", self.skill / "guides.lock.json")
        shutil.copytree(ROOT / "assets/licenses", self.skill / "assets/licenses")
        self.manifest = json.loads((self.skill / "guides.lock.json").read_text(encoding="utf-8"))

    def write_manifest(self):
        (self.skill / "guides.lock.json").write_text(
            json.dumps(self.manifest, ensure_ascii=False), encoding="utf-8")

    def test_current_package_has_exact_sources_without_claiming_quality_or_freshness(self):
        result = guides.verify(ROOT)
        self.assertEqual(result["status"], "pass")
        self.assertEqual({source["id"] for source in result["sources"]}, set(guides.PINS))
        self.assertFalse(result["network_access"])
        self.assertEqual(result["remote_freshness"], "unverified")
        self.assertEqual(result["semantic_efficacy"], "unverified")

    def test_copied_resources_and_checker_run_without_other_skill_or_repository_files(self):
        before = {str(path.relative_to(self.skill)): path.read_bytes()
                  for path in self.skill.rglob("*") if path.is_file()}
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(self.skill / "scripts/guide_sources.py"), "verify"],
            cwd=self.directory, env=env, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["status"], "pass")
        after = {str(path.relative_to(self.skill)): path.read_bytes()
                 for path in self.skill.rglob("*") if path.is_file()}
        self.assertEqual(before, after)
        self.assertFalse((self.skill / "references").exists())
        self.assertFalse((self.skill / "SKILL.md").exists())

    def test_license_tampering_and_missing_notices_are_rejected_for_each_source(self):
        for source in self.manifest["sources"]:
            path = self.skill / source["license_file"]
            original = path.read_bytes()
            with self.subTest(identity=source["id"], mutation="tamper"):
                path.write_bytes(original + b"\nchanged\n")
                with self.assertRaisesRegex(guides.GuidanceError, "digest mismatch"):
                    guides.verify(self.skill)
            path.unlink()
            with self.subTest(identity=source["id"], mutation="missing"):
                with self.assertRaisesRegex(guides.GuidanceError, "missing regular"):
                    guides.verify(self.skill)
            path.write_bytes(original)

    def test_unknown_duplicate_missing_and_changed_source_identity_are_rejected(self):
        original = json.loads(json.dumps(self.manifest))
        mutations = (
            lambda data: data["sources"][0].__setitem__("id", "unreviewed-source"),
            lambda data: data["sources"].__setitem__(1, data["sources"][0]),
            lambda data: data["sources"].pop(),
            lambda data: data["sources"][0].__setitem__("commit", "0" * 40),
            lambda data: data["sources"][0].__setitem__("role", "executable-provider"),
            lambda data: data["sources"][0].__setitem__("license", "CC0"),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(mutation=index):
                self.manifest = json.loads(json.dumps(original))
                mutate(self.manifest)
                self.write_manifest()
                with self.assertRaises(guides.GuidanceError):
                    guides.verify(self.skill)

    def test_license_and_reviewed_paths_cannot_escape_or_use_absolute_paths(self):
        original = json.loads(json.dumps(self.manifest))
        for path in ("../outside.txt", "/outside.txt", "C:/outside.txt", "assets/../outside.txt", "assets\\outside.txt"):
            for field in ("license_file", "reviewed_path"):
                with self.subTest(path=path, field=field):
                    self.manifest = json.loads(json.dumps(original))
                    if field == "license_file":
                        self.manifest["sources"][0][field] = path
                    else:
                        self.manifest["sources"][0]["reviewed_files"][0]["path"] = path
                    self.write_manifest()
                    with self.assertRaises(guides.GuidanceError):
                        guides.verify(self.skill)

    def test_review_urls_must_bind_the_recorded_commit_and_repository(self):
        source = self.manifest["sources"][0]
        source["reviewed_files"][0]["url"] = "https://raw.githubusercontent.com/untrusted/project/main/LICENSE"
        self.write_manifest()
        with self.assertRaisesRegex(guides.GuidanceError, "URL"):
            guides.verify(self.skill)

    def test_budgets_encoding_and_duplicate_manifest_keys_fail_closed(self):
        lock = self.skill / "guides.lock.json"
        for payload in (b" " * (guides.MAX_BYTES + 1), b"\xff", b'{"schema_version":1,"schema_version":2}'):
            with self.subTest(payload_bytes=len(payload)):
                lock.write_bytes(payload)
                with self.assertRaises((ValueError, UnicodeError)):
                    guides.verify(self.skill)
        self.write_manifest()
        license_path = self.skill / self.manifest["sources"][0]["license_file"]
        license_path.write_bytes(b"x" * (guides.MAX_BYTES + 1))
        with self.assertRaisesRegex(guides.GuidanceError, "64 KiB"):
            guides.verify(self.skill)

    def test_lf_digest_accepts_crlf_license_installations(self):
        for source in self.manifest["sources"]:
            path = self.skill / source["license_file"]
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(guides.verify(self.skill)["status"], "pass")

    def test_license_symlink_is_rejected(self):
        path = self.skill / self.manifest["sources"][0]["license_file"]
        actual = self.directory / "actual-license.txt"
        actual.write_bytes(path.read_bytes())
        path.unlink()
        try:
            path.symlink_to(actual)
        except (OSError, NotImplementedError):
            self.skipTest("host does not permit filesystem symlinks")
        with self.assertRaisesRegex(guides.GuidanceError, "links"):
            guides.verify(self.skill)

    def test_offline_verification_does_not_create_sockets(self):
        with mock.patch("socket.socket", side_effect=AssertionError("network access is forbidden")):
            self.assertEqual(guides.verify(self.skill)["status"], "pass")


if __name__ == "__main__":
    unittest.main(verbosity=2)
