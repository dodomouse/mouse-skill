#!/usr/bin/env python3
"""Pinned resource installation tests; all targets are disposable artifacts."""

from __future__ import annotations

import contextlib
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import ssl
import sys
import tempfile
import threading
import unittest
import urllib.error
from unittest import mock
import zipfile


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/diagram_design_resources.py"
SPEC = importlib.util.spec_from_file_location("diagram_design_resources", ENTRY)
resources = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = resources
SPEC.loader.exec_module(resources)


class DiagramDesignResourcesTests(unittest.TestCase):
    def setUp(self):
        artifacts = ROOT / "codex_artifact"
        artifacts.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="diagram-design-test-", dir=artifacts)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.skills = self.base / "skills-root"
        self.archive = self.base / "diagram-design.zip"
        self.lock_path = self.base / "lock.json"
        self.commit = "a" * 40
        self.prefix = f"diagram-design-{self.commit}/"
        self.files = {
            "LICENSE": b"MIT fixture\n",
            "skills/diagram-design/SKILL.md": b"---\nname: diagram-design\n---\nDesign fixture\n",
            "skills/diagram-design/references/layout.md": b"Layout fixture\n",
            "skills/diagram-design/scripts/never-execute.py": b"raise RuntimeError('must never execute')\n",
            "skills/diagram-design/assets/example.html": b"<html>fixture</html>\n",
        }
        self.make_archive()

    def make_archive(self, *, extra=None, omitted=None, altered=None):
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(self.prefix, b"")
            for name, data in self.files.items():
                if name != omitted:
                    archive.writestr(self.prefix + name, (altered or {}).get(name, data))
            # Unselected upstream content must never be installed or executed.
            archive.writestr(self.prefix + "scripts/install.sh", b"exit 99\n")
            if extra:
                archive.writestr(*extra)
        raw = self.archive.read_bytes()
        self.lock = {
            "schema_version": "wuyong-diagram-design-lock/v1",
            "version": "1.2.3",
            "git_commit": self.commit,
            "archive_prefix": self.prefix,
            "archive_url": f"https://codeload.github.com/cathrynlavery/diagram-design/zip/{self.commit}",
            "archive_sha256": hashlib.sha256(raw).hexdigest(),
            "archive_size_bytes": len(raw),
            "files": {name: hashlib.sha256(data).hexdigest() for name, data in self.files.items()},
        }
        self.write_lock()

    def write_lock(self):
        self.lock_path.write_text(json.dumps(self.lock), encoding="utf-8")

    def install(self, mode="ensure"):
        return resources.install_resources(self.skills, mode=mode, archive=self.archive, lock_path=self.lock_path)

    @property
    def target(self):
        return self.skills / resources.MANAGED_DIRECTORY / self.commit

    def assert_unpublished(self):
        self.assertFalse(os.path.lexists(self.target))
        managed = self.skills / resources.MANAGED_DIRECTORY
        if managed.exists():
            self.assertEqual(list(managed.iterdir()), [])

    def test_exact_offline_install_check_and_repeated_ensure(self):
        with mock.patch.object(resources, "_download", side_effect=AssertionError("offline must not download")):
            result = self.install()
            self.assertEqual(result["status"], "installed")
            self.assertEqual(result["file_count"], len(self.files))
            self.assertEqual(result["skill_file"], str(self.target / "skills/diagram-design/SKILL.md"))
            self.assertTrue(Path(result["references_directory"]).is_dir())
            for name, data in self.files.items():
                self.assertEqual((self.target / name).read_bytes(), data)
            self.assertFalse((self.target / "scripts/install.sh").exists())
            original = (self.target / resources.RECEIPT_NAME).read_bytes()
            self.archive.unlink()
            self.assertEqual(self.install()["status"], "present")
            self.assertEqual(self.install("check")["status"], "present")
            self.assertEqual(self.install("plan")["action"], "none")
            self.assertEqual((self.target / resources.RECEIPT_NAME).read_bytes(), original)

    def test_check_and_plan_are_read_only_when_missing(self):
        with mock.patch.object(resources, "_download", side_effect=AssertionError("read-only must not download")):
            result = self.install("plan")
            self.assertEqual(result["action"], "install")
            self.assertFalse(self.skills.exists())
            with self.assertRaisesRegex(resources.ResourceError, "missing"):
                self.install("check")
            self.assertFalse(self.skills.exists())

    def test_corrupt_archive_is_rejected_before_publication(self):
        self.archive.write_bytes(self.archive.read_bytes() + b"tamper")
        with self.assertRaisesRegex(resources.ResourceError, "archive size or SHA-256"):
            self.install()
        self.assert_unpublished()

    def test_changed_installed_content_is_preserved(self):
        self.install()
        entry = self.target / "skills/diagram-design/SKILL.md"
        entry.write_bytes(b"user-edited")
        with self.assertRaisesRegex(resources.ResourceError, "digest mismatch"):
            self.install()
        self.assertEqual(entry.read_bytes(), b"user-edited")

    def test_unknown_file_or_empty_directory_is_preserved(self):
        self.install()
        unknown = self.target / "unmanaged"
        unknown.mkdir()
        with self.assertRaisesRegex(resources.ResourceError, "file/directory set"):
            self.install()
        self.assertTrue(unknown.is_dir())

    def test_receipt_tampering_is_rejected(self):
        self.install()
        receipt = self.target / resources.RECEIPT_NAME
        receipt.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(resources.ResourceError, "receipt differs"):
            self.install("check")
        self.assertEqual(receipt.read_text(), "{}")

    def test_existing_unknown_target_is_never_replaced(self):
        self.target.mkdir(parents=True)
        sentinel = self.target / "user-data"
        sentinel.write_bytes(b"keep")
        with self.assertRaises(resources.ResourceError):
            self.install()
        self.assertEqual(sentinel.read_bytes(), b"keep")

    def test_atomic_claim_does_not_replace_existing_empty_directory(self):
        parent = self.base / "claims"
        parent.mkdir()
        source, target = parent / "source", parent / "target"
        source.mkdir()
        target.mkdir()
        original = target.stat().st_ino
        with self.assertRaises(OSError):
            resources._claim_directory(source, target)
        self.assertTrue(source.is_dir())
        self.assertEqual(target.stat().st_ino, original)

    def test_target_created_at_publication_is_preserved(self):
        original = resources._claim_directory
        def concurrent_target(source, target):
            target.mkdir()
            (target / "user-data").write_bytes(b"keep")
            original(source, target)
        with mock.patch.object(resources, "_claim_directory", side_effect=concurrent_target):
            with self.assertRaises(resources.ResourceError):
                self.install()
        self.assertEqual((self.target / "user-data").read_bytes(), b"keep")

    def test_two_concurrent_installs_publish_one_complete_generation(self):
        barrier = threading.Barrier(2)
        original = resources._claim_directory
        def synchronized_claim(source, target):
            barrier.wait(timeout=5)
            original(source, target)
        with mock.patch.object(resources, "_claim_directory", side_effect=synchronized_claim):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = pool.submit(self.install), pool.submit(self.install)
                statuses = {first.result(timeout=10)["status"], second.result(timeout=10)["status"]}
        self.assertEqual(statuses, {"installed", "present"})
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])
        self.assertEqual(self.install("check")["status"], "present")

    def test_download_failure_does_not_publish_or_leave_private_payload(self):
        def fail_download(lock, destination):
            destination.write_bytes(b"partial")
            raise OSError("network unavailable")
        with mock.patch.object(resources, "_download", side_effect=fail_download):
            with self.assertRaisesRegex(OSError, "network unavailable"):
                resources.install_resources(self.skills, lock_path=self.lock_path)
        self.assert_unpublished()

    def test_download_fallback_uses_verified_system_ca_only_for_certificate_failure(self):
        failure = urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate verify failed"))
        response = object()
        verified = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with mock.patch.object(resources.urllib.request, "urlopen", side_effect=[failure, response]) as opened, \
                mock.patch.object(resources, "_trusted_system_ca_files", return_value=[Path("/fixed/system-ca.pem")]), \
                mock.patch.object(resources.ssl, "create_default_context", return_value=verified) as context:
            request = resources.urllib.request.Request(self.lock["archive_url"])
            self.assertIs(resources._open_download(request), response)
        context.assert_called_once_with(cafile="/fixed/system-ca.pem")
        self.assertEqual(opened.call_count, 2)
        self.assertIs(opened.call_args.kwargs["context"], verified)
        self.assertEqual(verified.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(verified.check_hostname)
        failure = urllib.error.URLError("connection refused")
        with mock.patch.object(resources.urllib.request, "urlopen", side_effect=failure), \
                mock.patch.object(resources, "_trusted_system_ca_files", side_effect=AssertionError("must not change trust for network errors")):
            with self.assertRaises(urllib.error.URLError):
                resources._open_download(request)

    def test_download_never_accepts_redirect_or_excess_bytes(self):
        class Response(io.BytesIO):
            def geturl(inner):
                return response_url
        for response_url, payload in (("https://example.com/other", b""),
                                      (self.lock["archive_url"], b"x" * (self.lock["archive_size_bytes"] + 1))):
            with self.subTest(url=response_url), mock.patch.object(resources, "_open_download", return_value=Response(payload)):
                destination = self.base / "download.zip"
                with self.assertRaises(resources.ResourceError):
                    resources._download(self.lock, destination)
                if destination.exists():
                    destination.unlink()

    def test_archive_traversal_and_duplicate_members_rejected(self):
        for name in (self.prefix + "../escape", "/absolute", self.prefix + "skills\\escape", self.prefix + "LICENSE",
                     self.prefix + "skills/diagram-design/NUL.txt"):
            with self.subTest(name=name):
                self.make_archive(extra=(name, b"unsafe"))
                with self.assertRaises(resources.ResourceError):
                    self.install()
                self.assert_unpublished()

    def test_archive_symlink_is_rejected(self):
        info = zipfile.ZipInfo(self.prefix + "skills/diagram-design/linked")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.make_archive(extra=(info, b"../../outside"))
        with self.assertRaisesRegex(resources.ResourceError, "links, special"):
            self.install()
        self.assert_unpublished()

    def test_payload_file_set_and_hash_must_match(self):
        entry = "skills/diagram-design/SKILL.md"
        for options in ({"omitted": entry}, {"altered": {entry: b"different"}},
                        {"extra": (self.prefix + "skills/diagram-design/unlocked.md", b"extra")}):
            with self.subTest(options=options):
                self.make_archive(**options)
                with self.assertRaises(resources.ResourceError):
                    self.install()
                self.assert_unpublished()

    def test_fixed_source_and_payload_scope_are_enforced(self):
        for field, value in (("archive_url", "https://example.com/payload.zip"),
                             ("git_commit", "main"), ("archive_prefix", "other/"),
                             ("archive_size_bytes", resources.MAX_ARCHIVE_BYTES + 1)):
            with self.subTest(field=field):
                self.make_archive()
                self.lock[field] = value
                self.write_lock()
                with self.assertRaises(resources.ResourceError):
                    self.install()
                self.assertFalse(self.skills.exists())
        self.make_archive()
        self.lock["files"]["scripts/install.sh"] = "b" * 64
        self.write_lock()
        with self.assertRaisesRegex(resources.ResourceError, "outside the selected payload"):
            self.install()

    def test_indirect_install_root_is_rejected(self):
        real = self.base / "real"
        real.mkdir()
        try:
            self.skills.symlink_to(real, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        with self.assertRaisesRegex(resources.ResourceError, "indirect"):
            self.install()
        self.assertEqual(list(real.iterdir()), [])

    def test_installed_symlink_is_rejected(self):
        self.install()
        entry = self.target / "skills/diagram-design/SKILL.md"
        entry.unlink()
        try:
            entry.symlink_to(self.lock_path)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        with self.assertRaisesRegex(resources.ResourceError, "indirect"):
            self.install("check")

    def test_cli_error_is_json_and_nonzero(self):
        output = io.StringIO()
        with mock.patch.object(resources, "install_resources", side_effect=resources.ResourceError("fixture failure")), contextlib.redirect_stdout(output):
            code = resources.main(["--skills-root", str(self.skills), "--mode", "check"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue()), {"status": "error", "error": "fixture failure"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
