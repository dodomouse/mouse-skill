"""Check the reviewed Archify license transition without weakening provenance."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("archify_snapshot", ROOT / "scripts/update_archify_snapshot.py")
snapshot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(snapshot)


class ArchifyLicenseTests(unittest.TestCase):
    def test_reviewed_license_texts_and_rejected_declaration(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            (root / "archify").mkdir()
            for identity, text in (
                ("MIT", "MIT License\nPermission is hereby granted, free of charge"),
                ("Apache-2.0", "Apache License\nVersion 2.0, January 2004"),
            ):
                with self.subTest(license=identity):
                    for relative in ("LICENSE", "archify/LICENSE"):
                        (root / relative).write_text(text)
                    snapshot._verify_license_files(root, identity)
                    other = "Apache-2.0" if identity == "MIT" else "MIT"
                    with self.assertRaisesRegex(snapshot.SnapshotError, "text differs"):
                        snapshot._verify_license_files(root, other)
            with self.assertRaisesRegex(snapshot.SnapshotError, "requires review"):
                snapshot._verify_license_files(root, "Proprietary")
            (root / "archify/LICENSE").unlink()
            with self.assertRaisesRegex(snapshot.SnapshotError, "missing or indirect"):
                snapshot._verify_license_files(root, "Apache-2.0")

    def test_current_snapshot_binds_apache_license_and_every_git_blob(self):
        result = snapshot.verify_snapshot()
        self.assertEqual(result["status"], "pass")
        manifest = snapshot._load_manifest()
        self.assertEqual(manifest["upstream"]["license"], "Apache-2.0")
        self.assertEqual(result["commit"], "7e45f36c66de1254d5ad6ba1d878f6499ea269fd")


if __name__ == "__main__":
    unittest.main()
