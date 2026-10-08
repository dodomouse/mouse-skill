"""Behavioral provenance and failure-recovery tests for the STC snapshot importer."""
import base64
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("stc_snapshot", ROOT / "scripts/update_stc_snapshot.py")
snapshot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(snapshot)


class LocalGitFixture:
    """A read-only Git transport fixture with valid Git objects and commit identity."""
    def __init__(self, version="0.2"):
        self.files = {rel: f"original {rel}\n".encode() for rel in snapshot.RUNTIME_FILES}
        self.files.update({"规范.md": f"# 简明技术中文规范（{version}）\n".encode(),
                           "LICENSE": b"MIT License\n", "LICENSE-CC-BY-4.0": b"Attribution 4.0 International\n",
                           "SKILL.md": b"upstream instructions preserved only in source snapshot\n",
                           "README.md": b"upstream source\n"})

    def __call__(self, source, *args):
        entries = {rel: {"mode": "100644", "git_blob": snapshot.object_id("blob", data)}
                   for rel, data in self.files.items()}
        tree = snapshot.git_tree_id(entries)
        commit_object = f"tree {tree}\nauthor fixture <fixture@example.invalid> 1 +0000\ncommitter fixture <fixture@example.invalid> 1 +0000\n\nfixture\n".encode()
        commit = snapshot.object_id("commit", commit_object)
        if args[0] == "rev-parse":
            return (tree if args[-1].endswith("^{tree}") else commit).encode()
        if args[0] == "show":
            return self.files[args[-1].split(":", 1)[1]]
        if args[0] == "ls-tree":
            return b"".join(f"{entry['mode']} blob {entry['git_blob']}\t{rel}\0".encode() for rel, entry in entries.items())
        if args[:2] == ("cat-file", "commit"):
            return commit_object
        if args[:2] == ("cat-file", "blob"):
            return next(data for rel, data in self.files.items() if entries[rel]["git_blob"] == args[-1])
        raise AssertionError(args)


class SnapshotTests(unittest.TestCase):
    def copied_payload(self, root):
        tree, runtime, manifest = root / "tree", root / "runtime", root / "manifest.json"
        shutil.copytree(snapshot.SNAPSHOT, tree)
        shutil.copytree(snapshot.RUNTIME, runtime)
        shutil.copy2(snapshot.MANIFEST, manifest)
        return tree, manifest, runtime

    def paths(self, root):
        return {"ROOT": root, "SNAPSHOT": root / "3rd-project/source",
                "MANIFEST": root / "3rd-project/manifest.json", "RUNTIME": root / "skill/scripts/vendor"}

    def test_repository_snapshot_and_distribution_match(self):
        result = snapshot.verify()
        self.assertEqual(result["status"], "pass")
        manifest = json.loads(snapshot.MANIFEST.read_text())
        self.assertEqual(result["commit"], manifest["commit"])
        self.assertEqual(result["files"], len(manifest["files"]))
        self.assertFalse(any(rel.startswith(("codex_context/", "codex_artifact/", ".git/")) for rel in manifest["files"]))
        self.assertTrue((snapshot.SNAPSHOT / "SKILL.md").is_file())
        self.assertFalse((snapshot.RUNTIME / "SKILL.md").exists())
        self.assertEqual(manifest["licenses"], {"code": "MIT", "specification_and_vocabulary": "CC-BY-4.0"})

    def test_tampering_additions_and_runtime_drift_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, manifest, runtime = self.copied_payload(Path(tmp))
            args = (tree, manifest, runtime)
            license_file = tree / "LICENSE"
            original = license_file.read_bytes()
            license_file.write_bytes(original + b"changed")
            with self.assertRaisesRegex(snapshot.SnapshotError, "integrity mismatch"):
                snapshot.verify(*args)
            license_file.write_bytes(original)
            (tree / "unexpected.txt").write_text("unexpected")
            with self.assertRaisesRegex(snapshot.SnapshotError, "integrity mismatch"):
                snapshot.verify(*args)
            (tree / "unexpected.txt").unlink()
            (tree / "unexpected-directory").mkdir()
            with self.assertRaisesRegex(snapshot.SnapshotError, "empty directories"):
                snapshot.verify(*args)
            (tree / "unexpected-directory").rmdir()
            (runtime / "tools/check.py").write_text("changed")
            with self.assertRaisesRegex(snapshot.SnapshotError, "distributed payload"):
                snapshot.verify(*args)

    def test_manifest_hash_rewrites_cannot_unbind_files_from_git_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, manifest_path, runtime = self.copied_payload(Path(tmp))
            manifest = json.loads(manifest_path.read_text())
            data = b"forged tracked content"
            (tree / "README.md").write_bytes(data)
            manifest["files"]["README.md"].update(sha256=snapshot.digest(data), size=len(data), git_blob=snapshot.object_id("blob", data))
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(snapshot.SnapshotError, "fixed Git tree"):
                snapshot.verify(tree, manifest_path, runtime)
            manifest["tree"] = snapshot.git_tree_id(manifest["files"])
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(snapshot.SnapshotError, "commit object"):
                snapshot.verify(tree, manifest_path, runtime)
            commit_object = base64.b64decode(manifest["commit_object_base64"])
            altered = f"tree {manifest['tree']}\n".encode() + commit_object.split(b"\n", 1)[1]
            manifest["commit_object_base64"] = base64.b64encode(altered).decode()
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(snapshot.SnapshotError, "commit object"):
                snapshot.verify(tree, manifest_path, runtime)

    def test_paths_and_directory_prefix_collisions_are_rejected(self):
        for path in ("../escape", "/absolute", "a/../b", "a\\b", ".git/config", ".GIT/config", "C:/x", "a//b", "a/./b", "a/", "a\x00", "a\n", "a/..", "a.", "nul", "a/CON.txt", "COM1"):
            with self.subTest(path=path), self.assertRaises(snapshot.SnapshotError):
                snapshot.safe_path(path)
        blob = {"mode": "100644", "git_blob": "a" * 40}
        for files in ({"Foo/a": blob, "foo/b": blob}, {"a": blob, "a/b": blob}, {"a/b": blob, "a": blob}):
            with self.subTest(files=files), self.assertRaises(snapshot.SnapshotError):
                snapshot.git_tree_id(files)

    @unittest.skipIf(os.name == "nt", "requires POSIX symlink and permission semantics")
    def test_symlinks_and_executable_mode_changes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, manifest, runtime = self.copied_payload(Path(tmp))
            checker = runtime / "tools/check.py"
            checker.chmod(0o755)
            with self.assertRaisesRegex(snapshot.SnapshotError, "executable mode"):
                snapshot.verify(tree, manifest, runtime)
            checker.chmod(0o644)
            checker.unlink()
            checker.symlink_to(tree / "tools/check.py")
            with self.assertRaisesRegex(snapshot.SnapshotError, "symlink"):
                snapshot.verify(tree, manifest, runtime)

    def test_sync_upgrade_refuses_local_edits_and_ignores_checkout_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            paths = self.paths(root)
            source = root / "upstream-checkout"
            source.mkdir()
            (source / "untracked.txt").write_text("not in Git")
            fixture = LocalGitFixture()
            with patch.multiple(snapshot, **paths), patch.object(snapshot, "git", side_effect=fixture):
                snapshot.sync(source, "HEAD")
                self.assertFalse((paths["SNAPSHOT"] / "untracked.txt").exists())
                original = snapshot.verify()["commit"]
                fixture.files["tools/check.py"] = b"new release"
                snapshot.sync(source, "HEAD")
                self.assertNotEqual(snapshot.verify()["commit"], original)
                checker = paths["RUNTIME"] / "tools/check.py"
                self.assertEqual(checker.read_bytes(), b"new release")
                checker.write_bytes(b"local changes")
                with self.assertRaises(snapshot.SnapshotError):
                    snapshot.sync(source, "HEAD")
                self.assertEqual(checker.read_bytes(), b"local changes")

    def test_sync_publish_failure_restores_prior_version_and_retains_failed_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            paths = self.paths(root)
            fixture = LocalGitFixture()
            with patch.multiple(snapshot, **paths), patch.object(snapshot, "git", side_effect=fixture):
                snapshot.sync(root, "HEAD")
                original = (paths["RUNTIME"] / "tools/check.py").read_bytes()
                fixture.files["tools/check.py"] = b"candidate"
                rename = Path.rename
                def failing_publish(path, target):
                    if path.name == "manifest.json" and path.parent.name.startswith(".stc-sync-"):
                        raise OSError("injected publish failure")
                    return rename(path, target)
                with patch.object(Path, "rename", failing_publish):
                    with self.assertRaisesRegex(OSError, "injected publish failure"):
                        snapshot.sync(root, "HEAD")
                self.assertEqual((paths["RUNTIME"] / "tools/check.py").read_bytes(), original)
                self.assertEqual(snapshot.verify()["status"], "pass")
                self.assertFalse(list(paths["SNAPSHOT"].parent.glob(".stc-sync-*")))
                rmtree = shutil.rmtree
                def failing_rollback(path, *args, **kwargs):
                    if path == paths["RUNTIME"]:
                        raise OSError("injected rollback failure")
                    return rmtree(path, *args, **kwargs)
                with patch.object(Path, "rename", failing_publish), patch.object(snapshot.shutil, "rmtree", failing_rollback):
                    with self.assertRaisesRegex(snapshot.SnapshotError, "backups retained"):
                        snapshot.sync(root, "HEAD")
                stages = list(paths["SNAPSHOT"].parent.glob(".stc-sync-*"))
                self.assertEqual(len(stages), 1)
                self.assertEqual((stages[0] / "backup-1/tools/check.py").read_bytes(), original)
                self.assertTrue((stages[0] / "backup-2").is_file())
                self.assertTrue((stages[0] / "backup-0/SKILL.md").is_file())

    def test_first_sync_preserves_destinations_created_during_staging(self):
        for target_kind in ("SNAPSHOT", "RUNTIME", "MANIFEST"):
            with self.subTest(target_kind=target_kind), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                paths = self.paths(root)
                fixture = LocalGitFixture()
                destination = paths[target_kind]
                edited_file = destination if target_kind == "MANIFEST" else destination / "user-edit.txt"
                def edit_while_staging(source, *args):
                    if args[0] == "ls-tree":
                        edited_file.parent.mkdir(parents=True, exist_ok=True)
                        edited_file.write_bytes(b"new user content")
                    return fixture(source, *args)
                with patch.multiple(snapshot, **paths), patch.object(snapshot, "git", side_effect=edit_while_staging):
                    with self.assertRaisesRegex(snapshot.SnapshotError, "destination appeared during staging"):
                        snapshot.sync(root, "HEAD")
                self.assertEqual(edited_file.read_bytes(), b"new user content")
                self.assertFalse(list(paths["SNAPSHOT"].parent.glob(".stc-sync-*")))
                self.assertFalse((paths["SNAPSHOT"].parent / ".stc-sync.lock").exists())

    def test_concurrent_sync_is_rejected_without_removing_the_owners_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            paths = self.paths(root)
            fixture = LocalGitFixture()
            concurrent = []
            def second_sync_during_staging(source, *args):
                if args[0] == "ls-tree":
                    with self.assertRaisesRegex(snapshot.SnapshotError, "updater lock"):
                        snapshot.sync(source, "HEAD")
                    concurrent.append(True)
                    self.assertTrue((paths["SNAPSHOT"].parent / ".stc-sync.lock").is_dir())
                return fixture(source, *args)
            with patch.multiple(snapshot, **paths), patch.object(snapshot, "git", side_effect=second_sync_during_staging):
                self.assertEqual(snapshot.sync(root, "HEAD")["status"], "pass")
            self.assertEqual(concurrent, [True])
            self.assertFalse((paths["SNAPSHOT"].parent / ".stc-sync.lock").exists())

    @unittest.skipIf(os.name == "nt", "requires POSIX symlinks")
    def test_sync_rejects_symlink_destination_parent_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            workspace = root / "workspace"
            outside = root / "outside"
            workspace.mkdir()
            outside.mkdir()
            paths = self.paths(workspace)
            (workspace / "skill").symlink_to(outside, target_is_directory=True)
            with patch.multiple(snapshot, **paths):
                with self.assertRaisesRegex(snapshot.SnapshotError, "symlink destination"):
                    snapshot.sync(workspace, "HEAD")
            self.assertEqual(list(outside.iterdir()), [])
            self.assertFalse((workspace / "3rd-project").exists())


if __name__ == "__main__":
    unittest.main()
