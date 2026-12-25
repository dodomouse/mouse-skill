"""Check version diagnostics with isolated install roots and no host discovery."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
NAME = "wuyong-voice"


@unittest.skipUnless((SCRIPTS / "wuyong_skill_versions.py").is_file(), "source checkout unavailable")
class InstalledVersions(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            import wuyong_skill_versions as versions

        self.versions = versions
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.roots = [base / name for name in ("shared", "host", "other")]
        repo = base / "repo"
        skill = repo / NAME
        skill.mkdir(parents=True)
        entry = {"name": NAME, "path": NAME, "version": "1.0"}
        (skill / "SKILL.md").write_text("# Example", encoding="utf-8")
        (skill / "VERSION").write_text(entry["version"], encoding="utf-8")
        (skill / "skill.capability.json").write_text(json.dumps({"skill": entry}), encoding="utf-8")
        self.discovery = Mock(return_value=self.roots)
        self.migration = Mock()
        self.migration.run.return_value = {"actions": []}
        for context in (
            patch.multiple(versions, ROOT=repo, SKILL_MAP_PATH=repo / "skill-map.md",
                           visible_skill_roots=self.discovery,
                           load_registry=Mock(return_value={"discoverable_skill_count": 1, "skills": [entry]})),
            patch.dict(sys.modules, {"migrate_visible_skills": self.migration}),
        ):
            context.start()
            self.addCleanup(context.stop)

    def install(self, index, version):
        path = self.roots[index] / NAME
        path.mkdir(parents=True)
        if version is not None:
            (path / "VERSION").write_text(version, encoding="utf-8")
        return path

    def test_duplicate_checks_each_version_including_missing_file(self):
        current = self.install(0, "1.0")
        stale = self.install(1, "0.9")
        missing = self.install(2, None)
        duplicate, first, second = self.versions.verify_registry(check_installed=True)
        self.assertIn("duplicate installed skill roots", duplicate)
        for path, version in ((current, "1.0"), (stale, "0.9"), (missing, "MISSING")):
            self.assertIn(f"{path} (VERSION {version})", duplicate)
        self.assertIn(f"installed VERSION 0.9 != registry 1.0 at {stale}", first)
        self.assertIn(f"installed VERSION MISSING != registry 1.0 at {missing}", second)
        self.migration.run.assert_called_once_with(apply=False)

    def test_matching_duplicates_still_fail(self):
        self.install(0, "1.0")
        self.install(1, "1.0")
        (problem,) = self.versions.verify_registry(check_installed=True)
        self.assertIn("duplicate installed skill roots", problem)

    def test_absent_and_single_install(self):
        self.assertEqual(self.versions.verify_registry(check_installed=True),
                         [f"{NAME}: installed VERSION MISSING != registry 1.0"])
        self.install(1, "1.0")
        self.assertEqual(self.versions.verify_registry(check_installed=True), [])

    def test_default_verify_ignores_installations(self):
        self.assertEqual(self.versions.verify_registry(), [])
        self.discovery.assert_not_called()
        self.migration.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
