"""Behavioral provenance tests for the local upstream snapshot synchronizer."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import hashlib

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("answer_snapshot", ROOT / "scripts/update_answer_html_snapshot.py")
snapshot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(snapshot)


class SnapshotTests(unittest.TestCase):
    def test_repository_snapshot_and_distribution_match(self):
        result = snapshot.verify()
        self.assertEqual(result["status"], "pass")
        self.assertGreater(result["files"], 100)
        manifest = json.loads(snapshot.MANIFEST.read_text())
        self.assertFalse(any(path.startswith(("codex_context/", "codex_artifact/", ".git/")) for path in manifest["files"]))

    def test_tampering_additions_and_runtime_drift_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            tree, runtime = root / "tree", root / "runtime"
            shutil.copytree(snapshot.SNAPSHOT, tree)
            shutil.copytree(snapshot.RUNTIME, runtime)
            args = (tree, snapshot.MANIFEST, runtime)
            license_file = tree / "LICENSE"
            original = license_file.read_bytes()
            license_file.write_bytes(original + b"changed")
            with self.assertRaises(snapshot.SnapshotError):
                snapshot.verify(*args)
            license_file.write_bytes(original)
            (tree / "unexpected.txt").write_text("unexpected")
            with self.assertRaises(snapshot.SnapshotError):
                snapshot.verify(*args)
            (tree / "unexpected.txt").unlink()
            (runtime / "am.mjs").write_text("changed")
            with self.assertRaises(snapshot.SnapshotError):
                snapshot.verify(*args)

    def test_paths_cannot_escape_snapshot(self):
        for path in ("../escape", "/absolute", "a/../b", "a\\b", ".git/config", "C:/x", "a//b"):
            with self.subTest(path=path), self.assertRaises(snapshot.SnapshotError):
                snapshot.safe_path(path)

    def test_sync_upgrade_and_rollback_preserve_prior_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            paths = {"ROOT": root, "SNAPSHOT": root / "3rd-project/source", "MANIFEST": root / "3rd-project/manifest.json",
                     "RUNTIME": root / "skill/scripts/vendor"}
            version = [b"original"]
            def fake_git(source, *args):
                files = {"LICENSE": b"MIT license", snapshot.BUNDLE: version[0]}
                blobs = {p: hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() for p, data in files.items()}
                if args[0] == "ls-tree":
                    return b"".join(f"100644 blob {blobs[p]}\t{p}\0".encode() for p in files)
                if args[0] == "cat-file":
                    return next(data for p, data in files.items() if blobs[p] == args[-1])
                if args[0] == "rev-parse":
                    return b"b" * 40
                raise AssertionError(args)
            with patch.multiple(snapshot, **paths), patch.object(snapshot, "source_identity", return_value=("a" * 40, "0.4.14")), patch.object(snapshot, "git", side_effect=fake_git):
                snapshot.sync(root, "HEAD")
                version[0] = b"new release"
                snapshot.sync(root, "HEAD")
                bundle = paths["RUNTIME"] / "am.mjs"
                self.assertEqual(bundle.read_bytes(), b"new release")
                bundle.write_bytes(b"local changes")
                with self.assertRaises(snapshot.SnapshotError):
                    snapshot.sync(root, "HEAD")
                self.assertEqual(bundle.read_bytes(), b"local changes")
                bundle.write_bytes(b"new release")
                version[0] = b"candidate"
                rename = Path.rename
                def failing_publish(path, target):
                    if path.name == "manifest.json" and path.parent.name.startswith(".answer-html-sync-"):
                        raise OSError("injected publish failure")
                    return rename(path, target)
                with patch.object(Path, "rename", failing_publish):
                    with self.assertRaises(OSError):
                        snapshot.sync(root, "HEAD")
                self.assertEqual(bundle.read_bytes(), b"new release")
                self.assertEqual(snapshot.verify()["status"], "pass")
                rmtree = shutil.rmtree
                def failing_rollback(path, *args, **kwargs):
                    if path == paths["RUNTIME"]:
                        raise OSError("injected rollback failure")
                    return rmtree(path, *args, **kwargs)
                with patch.object(Path, "rename", failing_publish), patch.object(snapshot.shutil, "rmtree", failing_rollback):
                    with self.assertRaisesRegex(snapshot.SnapshotError, "backups retained"):
                        snapshot.sync(root, "HEAD")
                stages = list(paths["SNAPSHOT"].parent.glob(".answer-html-sync-*"))
                self.assertEqual(len(stages), 1)
                self.assertEqual((stages[0] / "backup-1/am.mjs").read_bytes(), b"new release")
                self.assertTrue((stages[0] / "backup-2").is_file())


if __name__ == "__main__":
    unittest.main()
