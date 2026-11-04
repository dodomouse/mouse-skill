#!/usr/bin/env python3
"""Default resource orchestration and uninstall ownership boundaries."""
import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import provider_manager as manager
import uninstall

RESOURCE_ENTRY = ROOT / "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/diagram_design_resources.py"
RESOURCE_SPEC = importlib.util.spec_from_file_location("_integration_design_resources", RESOURCE_ENTRY)
resources = importlib.util.module_from_spec(RESOURCE_SPEC)
RESOURCE_SPEC.loader.exec_module(resources)


class DesignInstallIntegrationTests(unittest.TestCase):
    def resource_fixture(self, base):
        commit = "a" * 40
        prefix = f"diagram-design-{commit}/"
        files = {
            "LICENSE": b"MIT fixture\n",
            "skills/diagram-design/SKILL.md": b"Design fixture\n",
            "skills/diagram-design/references/style-guide.md": b"Style fixture\n",
        }
        archive = base / "diagram-design.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name, data in files.items():
                bundle.writestr(prefix + name, data)
        lock = {
            "version": "fixture", "git_commit": commit,
            "archive_prefix": prefix,
            "archive_url": f"https://codeload.github.com/cathrynlavery/diagram-design/zip/{commit}",
            "archive_size_bytes": archive.stat().st_size,
            "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
        }
        lock_path = base / "lock.json"
        lock_path.write_text(json.dumps(lock), encoding="utf-8")
        root = base / "skills"
        result = resources.install_resources(root, archive=archive, lock_path=lock_path)
        return root, lock_path, result

    def test_root_install_requires_resources_before_provider_transaction(self):
        with mock.patch.object(manager, "_diagram_design_resources", side_effect=manager.ProviderError("bad resource hash")), \
                mock.patch.object(manager, "install") as install, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(manager.main(["--mode", "ensure", "--install-skills"]), 1)
            install.assert_not_called()

    def test_root_install_reports_resource_result(self):
        resource = {"status": "present", "version": "fixture"}
        out = io.StringIO()
        with mock.patch.object(manager, "_diagram_design_resources", return_value=resource) as resources, \
                mock.patch.object(manager, "install", return_value={"status": "installed"}), contextlib.redirect_stdout(out):
            self.assertEqual(manager.main(["--mode", "ensure", "--install-skills"]), 0)
        self.assertTrue(resources.call_args.args[0].install_skills)
        self.assertEqual(resources.call_args.args[1], "install")
        self.assertEqual(json.loads(out.getvalue())["diagram_design_resources"], resource)

    def test_provider_only_and_repo_scope_do_not_install_resources(self):
        for argv in ([], ["--install-skills", "--scope", "repo"]):
            args = manager.build_parser().parse_args(argv)
            self.assertIsNone(manager._diagram_design_resources(args, "install"))

    def test_default_plan_does_not_create_target(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "codex_artifact") as raw:
            target = Path(raw) / "skills"
            args = manager.build_parser().parse_args(["--install-skills", "--target-root", str(target)])
            report = manager._diagram_design_resources(args, "dry-run")
            self.assertIsInstance(report, dict)
            self.assertFalse(target.exists())

    def test_offline_missing_archive_cannot_attempt_network(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "codex_artifact") as raw:
            args = manager.build_parser().parse_args([
                "--install-skills", "--target-root", str(Path(raw) / "skills"),
                "--offline", "--offline-cache", str(Path(raw) / "cache")])
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden")):
                with self.assertRaises(manager.ProviderError):
                    manager._diagram_design_resources(args, "install")

    def test_default_check_missing_is_read_only(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "codex_artifact") as raw:
            target = Path(raw) / "skills"
            args = manager.build_parser().parse_args(["--install-skills", "--target-root", str(target)])
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden")):
                with self.assertRaises(manager.ProviderError):
                    manager._diagram_design_resources(args, "check")
            self.assertFalse(target.exists())

    def test_verified_resources_uninstall_preserves_unrelated_content(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "codex_artifact") as raw:
            root, lock_path, result = self.resource_fixture(Path(raw))
            unrelated = root / "other-tool"
            unrelated.mkdir()
            (unrelated / "keep.txt").write_text("keep", encoding="utf-8")
            with mock.patch.object(resources, "DEFAULT_LOCK", lock_path), \
                    mock.patch.object(uninstall, "_load_module", return_value=resources):
                report = uninstall.execute_plan(uninstall.build_plan("user", str(root)))
            self.assertEqual(report["exit_code"], 0)
            self.assertFalse(Path(result["managed_root"]).exists())
            self.assertEqual((unrelated / "keep.txt").read_text(), "keep")

    def test_modified_resources_prevent_entire_uninstall_batch(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "codex_artifact") as raw:
            root, lock_path, result = self.resource_fixture(Path(raw))
            entry = Path(result["skill_file"])
            entry.write_text("user-edited", encoding="utf-8")
            skill = root / "wuyong-fixture"
            skill.mkdir()
            (skill / "SKILL.md").write_text("fixture", encoding="utf-8")
            with mock.patch.object(resources, "DEFAULT_LOCK", lock_path), \
                    mock.patch.object(uninstall, "_load_module", return_value=resources):
                report = uninstall.execute_plan(uninstall.build_plan("user", str(root)))
            self.assertNotEqual(report["exit_code"], 0)
            self.assertEqual(entry.read_text(), "user-edited")
            self.assertTrue(skill.exists())

    def test_unknown_sibling_preserves_verified_resources(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "codex_artifact") as raw:
            root, lock_path, result = self.resource_fixture(Path(raw))
            unknown = Path(result["managed_root"]) / "historic-content"
            unknown.mkdir()
            with mock.patch.object(resources, "DEFAULT_LOCK", lock_path), \
                    mock.patch.object(uninstall, "_load_module", return_value=resources):
                report = uninstall.execute_plan(uninstall.build_plan("user", str(root)))
            self.assertNotEqual(report["exit_code"], 0)
            self.assertTrue(Path(result["skill_file"]).exists())
            self.assertTrue(unknown.exists())

    def test_uninstall_preserves_unknown_resource_content(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "codex_artifact") as raw:
            root = Path(raw) / "skills"
            unknown = root / ".wuyong-diagram-design" / "unknown.txt"
            unknown.parent.mkdir(parents=True)
            unknown.write_text("user content", encoding="utf-8")
            plan = uninstall.build_plan("user", str(root))
            report = uninstall.execute_plan(plan)
            self.assertTrue(unknown.is_file())
            self.assertNotEqual(report["exit_code"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
