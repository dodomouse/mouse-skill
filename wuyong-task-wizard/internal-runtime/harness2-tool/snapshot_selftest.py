#!/usr/bin/env python3
"""Exercise snapshot identity, unsafe paths, and non-destructive export behavior."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[2]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


snapshot = load_module("snapshot_test_subject", HERE / "snapshot.py")
updater = load_module("snapshot_updater_test_subject", REPOSITORY / "scripts/update_harness2_snapshot.py")


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="harness2-snapshot-test-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "harness2"
        self.manifest_path = self.base / "harness2.upstream.json"
        self.data = {"LICENSE": b"fixture license\n", "bin/tool.py": b"#!/usr/bin/env python3\r\n", "data/raw.bin": b"\x00\xfe\r\n"}
        records = [{
            "path": name, "mode": "100755" if name == "bin/tool.py" else "100644",
            "bytes": len(data), "git_blob": snapshot.git_object_hash("blob", data),
            "sha256": hashlib.sha256(data).hexdigest(),
        } for name, data in sorted(self.data.items())]
        tree = snapshot.tree_hash(records)
        self.commit = f"tree {tree}\nauthor Test <test@example.invalid> 1 +0000\ncommitter Test <test@example.invalid> 1 +0000\n\nfixture\n".encode()
        self.revision = snapshot.git_object_hash("commit", self.commit)
        self.manifest = {
            "schema_version": snapshot.SCHEMA_VERSION, "project": "harness2",
            "upstream": {
                "repository": "google-research/harness2", "url": snapshot.UPSTREAM_URL,
                "commit": self.revision, "tree": tree,
                "commit_object_base64": base64.b64encode(self.commit).decode(),
            },
            "snapshot": {"file_count": 3, "directory_count": 2, "total_bytes": sum(map(len, self.data.values())), "files": records},
        }

    def write_fixture(self):
        self.root.mkdir()
        for row in self.manifest["snapshot"]["files"]:
            path = self.root / row["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(self.data[row["path"]])
            if os.name != "nt":
                path.chmod(0o755 if row["mode"] == "100755" else 0o644)
        self.write_manifest()

    def write_manifest(self):
        self.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")

    def fake_git(self, source, *arguments):
        if arguments == ("cat-file", "commit", self.revision):
            return self.commit
        if arguments == ("ls-tree", "-r", "-z", "--full-tree", self.revision):
            return b"".join(
                f"{row['mode']} blob {row['git_blob']}\t{row['path']}\0".encode()
                for row in self.manifest["snapshot"]["files"]
            )
        if arguments[:2] == ("cat-file", "blob"):
            return next(data for data in self.data.values() if snapshot.git_object_hash("blob", data) == arguments[2])
        raise AssertionError(f"unexpected Git invocation: {arguments}")

    def test_verifies_binary_bytes_and_complete_git_tree(self):
        self.write_fixture()
        coverage = {}
        self.assertEqual(snapshot.verify(self.root, self.manifest_path, coverage=coverage), self.manifest)
        self.assertEqual(coverage["content"], "verified")
        self.assertEqual(coverage["git_tree_and_mode_metadata"], "verified")
        modes = coverage["filesystem_executable_bits"]
        self.assertEqual(modes["verified_file_count"] + modes["unverified_file_count"], 3)

    def test_detects_same_size_content_change(self):
        self.write_fixture()
        (self.root / "data/raw.bin").write_bytes(b"\x00\xff\r\n")
        with self.assertRaisesRegex(snapshot.SnapshotError, "content identity"):
            snapshot.verify(self.root, self.manifest_path)

    def test_rejects_missing_file_and_extra_empty_directory(self):
        self.write_fixture()
        path = self.root / "LICENSE"
        path.unlink()
        with self.assertRaisesRegex(snapshot.SnapshotError, "missing expected"):
            snapshot.verify(self.root, self.manifest_path)
        path.write_bytes(self.data["LICENSE"])
        (self.root / "unexpected").mkdir()
        with self.assertRaisesRegex(snapshot.SnapshotError, "unexpected snapshot directory"):
            snapshot.verify(self.root, self.manifest_path)

    def test_rejects_extra_file(self):
        self.write_fixture()
        (self.root / "extra.txt").write_text("unregistered", encoding="utf-8")
        with self.assertRaisesRegex(snapshot.SnapshotError, "unexpected snapshot file"):
            snapshot.verify(self.root, self.manifest_path)

    def test_rejects_path_traversal_and_windows_ambiguities(self):
        for name in ("../outside", "a/../../outside", "C:/secret", "x\\y", "a//b", "NUL.txt", "x.", "a/.git/config"):
            with self.subTest(name=name), self.assertRaises(snapshot.SnapshotError):
                snapshot.safe_relative(name)

    def test_rejects_case_collision_in_directory_names(self):
        self.manifest["snapshot"]["files"][2]["path"] = "BIN/raw.bin"
        with self.assertRaisesRegex(snapshot.SnapshotError, "case-colliding"):
            snapshot.validate_manifest(self.manifest)

    def test_manifest_cannot_drop_files_or_rewrite_commit(self):
        self.manifest["snapshot"]["files"].pop()
        self.manifest["snapshot"].update(file_count=2, directory_count=1, total_bytes=sum(row["bytes"] for row in self.manifest["snapshot"]["files"]))
        with self.assertRaisesRegex(snapshot.SnapshotError, "upstream Git tree"):
            snapshot.validate_manifest(self.manifest)
        self.manifest["upstream"]["commit"] = "0" * 40
        with self.assertRaisesRegex(snapshot.SnapshotError, "commit object identity"):
            snapshot.validate_manifest(self.manifest)

    def test_rejects_symlinks(self):
        self.write_fixture()
        link = self.root / "linked"
        try:
            link.symlink_to(self.root / "LICENSE")
        except OSError as exc:
            self.skipTest(f"host does not permit symlinks: {exc}")
        with self.assertRaisesRegex(snapshot.SnapshotError, "indirect path"):
            snapshot.verify(self.root, self.manifest_path)

    def test_fresh_export_and_same_revision_noop(self):
        with patch.object(updater, "_git", side_effect=self.fake_git):
            result = updater.sync(self.base, self.revision, self.root, self.manifest_path)
        self.assertEqual(result["status"], "created")
        self.assertEqual(snapshot.verify(self.root, self.manifest_path), self.manifest)
        with patch.object(updater, "_git", side_effect=AssertionError("must not invoke Git")):
            result = updater.sync(self.base, self.revision, self.root, self.manifest_path)
        self.assertEqual(result["status"], "unchanged")

    def test_existing_snapshot_is_never_overwritten(self):
        self.write_fixture()
        before = (self.root / "LICENSE").read_bytes()
        with self.assertRaisesRegex(updater.SnapshotError, "another revision"):
            updater.sync(self.base, "0" * 40, self.root, self.manifest_path)
        (self.root / "LICENSE").write_bytes(b"local modification")
        with self.assertRaises(updater.SnapshotError):
            updater.sync(self.base, self.revision, self.root, self.manifest_path)
        self.assertEqual((self.root / "LICENSE").read_bytes(), b"local modification")
        self.assertNotEqual(before, b"local modification")

    def test_incomplete_existing_destination_is_preserved(self):
        self.root.mkdir()
        (self.root / "owned.txt").write_text("keep", encoding="utf-8")
        with self.assertRaises(updater.SnapshotError):
            updater.sync(self.base, self.revision, self.root, self.manifest_path)
        self.assertEqual((self.root / "owned.txt").read_text(encoding="utf-8"), "keep")

    def test_windows_mount_detection_requires_specific_host_evidence(self):
        mounts = snapshot._parse_mountinfo(
            "80 65 8:48 / / rw - ext4 /dev/sdd rw\n"
            "131 80 0:69 / /mnt/d rw - 9p D:\\134 rw,aname=drvfs;path=D:\\;uid=1000\n"
            "132 80 0:70 / /mnt/e rw - 9p E:\\134 rw,aname=drvfs;metadata;uid=1000\n"
            "133 80 0:71 / /mnt/network rw - 9p server rw,aname=share\n"
            "134 80 0:72 / /mnt/legacy rw - drvfs C:\\134 rw\n"
            "135 131 8:49 / /mnt/d/native rw - ext4 /dev/sde rw\n"
        )
        for path in ("/home/user/file", "/mnt/e/file", "/mnt/network/file", "/mnt/d/native/file", "/mnt/different/file"):
            with self.subTest(path=path):
                self.assertIsNone(snapshot._mode_exemption(Path(path), mounts, windows_host=False))
        for path, filesystem in (("/mnt/d/file", "9p"), ("/mnt/legacy/file", "drvfs")):
            exemption = snapshot._mode_exemption(Path(path), mounts, windows_host=False)
            self.assertEqual(exemption["filesystem"], filesystem)
            self.assertEqual(exemption["reason"], "windows-mount-without-posix-metadata")
        self.assertIsNone(snapshot._mode_exemption(Path("/mnt/d/file"), [], windows_host=False))

    def test_mountinfo_decodes_spaces_and_rejects_malformed_rows(self):
        mounts = snapshot._parse_mountinfo(
            "not a mount\n"
            "131 80 0:69 / /mnt/drive\\040d rw - 9p D:\\134 rw,aname=drvfs\n"
        )
        self.assertEqual(len(mounts), 1)
        self.assertEqual(mounts[0]["mount_point"], "/mnt/drive d")

    def test_unverified_mount_modes_are_observable_and_content_is_still_checked(self):
        self.write_fixture()
        exemption = {
            "reason": "windows-mount-without-posix-metadata",
            "mount_point": "/mnt/d", "filesystem": "9p",
        }
        coverage = {}
        with patch.object(snapshot, "_mode_exemption", return_value=exemption):
            snapshot.verify(self.root, self.manifest_path, coverage=coverage)
            modes = coverage["filesystem_executable_bits"]
            self.assertEqual(modes["status"], "unverified")
            self.assertEqual(modes["verified_file_count"], 0)
            self.assertEqual(modes["unverified_file_count"], 3)
            self.assertEqual(modes["exceptions"], [{**exemption, "file_count": 3}])
            (self.root / "LICENSE").write_bytes(b"altered bytes")
            with self.assertRaises(snapshot.SnapshotError):
                snapshot.verify(self.root, self.manifest_path)

    @unittest.skipIf(os.name == "nt", "requires native POSIX executable-bit semantics")
    def test_native_posix_execute_mode_remains_strict(self):
        self.write_fixture()
        coverage = {}
        with patch.object(snapshot, "_mode_mounts", return_value=[]):
            snapshot.verify(self.root, self.manifest_path, coverage=coverage)
            self.assertEqual(coverage["filesystem_executable_bits"]["status"], "verified")
            (self.root / "LICENSE").chmod(0o755)
            with self.assertRaisesRegex(snapshot.SnapshotError, "executable mode mismatch"):
                snapshot.verify(self.root, self.manifest_path)

    def test_failed_verification_does_not_publish_success_coverage(self):
        self.write_fixture()
        (self.root / "extra").write_bytes(b"extra")
        coverage = {"previous": "untouched"}
        with self.assertRaises(snapshot.SnapshotError):
            snapshot.verify(self.root, self.manifest_path, coverage=coverage)
        self.assertEqual(coverage, {"previous": "untouched"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
