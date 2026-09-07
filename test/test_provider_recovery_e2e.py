#!/usr/bin/env python3
"""Local, no-network tests of recovery acceptance plumbing (not real install evidence)."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import provider_recovery_e2e as recovery


class RecoveryDriverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="provider-recovery-driver-")
        self.root = Path(self.temporary.name).resolve()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_actual_exit_and_diagnostics_are_retained(self) -> None:
        result = recovery._command(self.root, "nonzero", [sys.executable, "-B", "-c",
                                   "import json,sys; print(json.dumps({'status':'blocked'})); print('detail',file=sys.stderr); sys.exit(7)"],
                                   environment=recovery._clean_environment(), timeout=10)
        self.assertEqual(result["exit_code"], 7)
        self.assertTrue(result["process_tree_closed"])
        self.assertEqual(recovery._json_output(result, self.root), {"status": "blocked"})
        self.assertEqual((self.root / result["outputs"]["stderr"]["path"]).read_text().strip(), "detail")
        self.assertEqual(recovery._reference(self.root / result["record"]["path"], self.root), result["record"])

    def test_timeout_is_nonpassing_and_has_durable_evidence(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            recovery._command(self.root, "timeout", [sys.executable, "-B", "-c", "import time; time.sleep(60)"],
                              environment=recovery._clean_environment(), timeout=1)
        record = json.loads((self.root / "recovery/timeout/command.json").read_text())
        self.assertNotEqual(record["exit_code"], 0)
        self.assertTrue(record["process_tree_closed"])
        self.assertIn("timed out", record["error"])

    def test_absent_pause_cannot_count_as_interruption(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "without reaching pause"):
            recovery._command(self.root, "missing-pause", [sys.executable, "-B", "-c", "print('no pause')"],
                              environment=recovery._clean_environment(), pause="previous-snapshot-promoted", timeout=10)
        record = json.loads((self.root / "recovery/missing-pause/command.json").read_text())
        self.assertFalse(record["interrupted"])
        self.assertEqual(record["exit_code"], 0)

    def test_failure_oracle_rejects_noop_wrong_stage_and_incomplete_rollback(self) -> None:
        # This is deliberately a report fixture; it is not installation evidence.
        expected = "injected cross verification failure"
        good = {"schema_version": "wuyong-provider-install-failure/v1", "status": "rolled-back",
                "installation_id": "test-report-fixture", "error": expected, "rollback_problems": []}
        for index, (exit_code, outer_status, changes, should_pass) in enumerate((
            (1, "blocked", {}, True), (0, "success", {}, False),
            (1, "blocked", {"error": "network unavailable"}, False),
            (1, "blocked", {"status": "rollback-incomplete", "rollback_problems": ["changed file"]}, False),
            (0, "SKIP", {}, False),
        )):
            reference = recovery._write(self.root, f"fixture-{index}.json",
                                        {"status": outer_status, "error": json.dumps({**good, **changes})})
            command = {"exit_code": exit_code, "outputs": {"stdout": reference}}
            if should_pass:
                self.assertEqual(recovery._failure(command, self.root, expected), good)
            else:
                with self.assertRaises(RuntimeError):
                    recovery._failure(command, self.root, expected)

    def test_reference_and_writer_reject_indirect_and_escaping_paths(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        artifacts = self.root / "artifacts"
        artifacts.mkdir()
        (outside / "payload.json").write_text("{}")
        with self.assertRaises(RuntimeError):
            recovery._reference(outside / "payload.json", artifacts)
        try:
            (artifacts / "link").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            if os.name == "nt":
                self.skipTest(f"directory symlink unavailable: {exc}")
            raise
        with self.assertRaises(RuntimeError):
            recovery._reference(artifacts / "link/payload.json", artifacts)
        with self.assertRaises(RuntimeError):
            recovery._write(artifacts, "link/new.json", {"status": "PASS"})
        self.assertFalse((outside / "new.json").exists())
        with self.assertRaises(RuntimeError):
            recovery._write(artifacts, "../outside/escape.json", {"status": "PASS"})
        self.assertFalse((outside / "escape.json").exists())

    def test_disabled_driver_preserves_daily_skip_contract(self) -> None:
        import subprocess
        environment = recovery._clean_environment()
        environment.pop("WUYONG_EXTERNAL_PROVIDER_E2E", None)
        result = subprocess.run([sys.executable, "-B", str(Path(recovery.__file__)), "unavailable-install",
                                 "--artifact-root", str(self.root)], env=environment, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["status"], "SKIP")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_identity_reads_lock_digest_from_the_runtime_contract(self) -> None:
        # Metadata-only fixture for the actual Manager.finish schema: the final
        # install receipt has no lock_digest; provider-runtime owns that field.
        # The separate native invocation validates _identity against real Skills.
        managed = self.root / recovery.manager.MANAGED_DIRECTORY
        managed.mkdir()
        receipt = {"schema_version": "wuyong-provider-install-receipt/v1", "installation_id": "metadata-fixture", "status": "success"}
        runtime = {"schema_version": "wuyong-provider-runtime/v1", "installation_id": "metadata-fixture",
                   "lock_digest": "sha256:" + "a" * 64, "providers": []}
        (managed / recovery.manager.INSTALL_RECEIPT).write_text(json.dumps(receipt), encoding="utf-8")
        runtime_path = managed / recovery.manager.RUNTIME_MANIFEST
        runtime_path.write_text(json.dumps(runtime), encoding="utf-8")
        with mock.patch.object(recovery.e2e, "_installation_receipt", return_value=receipt), \
                mock.patch.object(recovery.e2e, "_public_skill_rows", return_value=[]):
            identity = recovery._identity(self.root)
            self.assertEqual(identity["lock_digest"], runtime["lock_digest"])
            self.assertEqual(identity["installation_id"], receipt["installation_id"])
            self.assertEqual(identity["metadata"][recovery.manager.RUNTIME_MANIFEST]["mode"], stat.S_IMODE(runtime_path.stat().st_mode))
            runtime["installation_id"] = "another-generation"
            runtime_path.write_text(json.dumps(runtime), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "runtime and receipt installations disagree"):
                recovery._identity(self.root)

    def test_doctor_uses_a_new_persistent_artifact_directory(self) -> None:
        # Argument plumbing only; execution deliberately stops before any Provider.
        with mock.patch.object(recovery.e2e, "_installation_receipt", return_value={"installation_id": "metadata-fixture"}), \
                mock.patch.object(recovery, "_command", side_effect=RuntimeError("test stop before provider execution")) as command:
            with self.assertRaisesRegex(RuntimeError, "test stop before provider execution"):
                recovery._usable(self.root, self.root, "R2", recovery._clean_environment())
            argv = command.call_args.args[2]
            self.assertEqual(argv[-3:], ["doctor", "--artifact-root", str(self.root / "recovery/R2-doctor-artifacts")])
            self.assertTrue(Path(argv[-1]).is_dir())
            self.assertEqual(list(Path(argv[-1]).iterdir()), [])
            with self.assertRaisesRegex(RuntimeError, "doctor artifact directory already exists"):
                recovery._usable(self.root, self.root, "R2", recovery._clean_environment())
            self.assertEqual(command.call_count, 1)

    def _snapshot_copy_identities(self) -> tuple[dict, dict]:
        # Real local copy2/copytree inode behavior, with explicitly tiny fixture
        # payloads. This exercises the acceptance oracle, not Provider recovery.
        live, snapshot = self.root / "live", self.root / "snapshot"
        live.mkdir()
        snapshot.mkdir()
        before = {"installation_id": "fixture-original", "lock_digest": "sha256:" + "a" * 64,
                  "providers": [{"id": "fixture", "executable_sha256": "b" * 64}], "metadata": {}, "skills": {}}
        after = copy.deepcopy(before)
        for name in (recovery.manager.RUNTIME_MANIFEST, recovery.manager.INSTALL_RECEIPT):
            source, target = live / name, snapshot / name
            source.write_bytes(b'{"fixture":"original"}\n')
            shutil.copy2(source, target)
            for identity, path in ((before, source), (after, target)):
                identity["metadata"][name] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                               "mode": stat.S_IMODE(path.stat().st_mode),
                                               "identity": [path.stat().st_dev, path.stat().st_ino]}
        for row in recovery.e2e._public_skill_rows():
            name = row["name"]
            source, target = live / name, snapshot / name
            source.mkdir()
            (source / "SKILL.md").write_bytes(b"tiny acceptance fixture\n")
            shutil.copytree(source, target)
            for identity, path in ((before, source), (after, target)):
                identity["skills"][name] = {"payload": hashlib.sha256((path / "SKILL.md").read_bytes()).hexdigest(),
                                             "root_mode": stat.S_IMODE(path.stat().st_mode),
                                             "root_identity": [path.stat().st_dev, path.stat().st_ino],
                                             "marker_sha256": "c" * 64}
        return before, after

    def test_real_copy_inodes_are_recorded_only_for_snapshot_restoration(self) -> None:
        before, after = self._snapshot_copy_identities()
        saved = copy.deepcopy((before, after))
        changes = recovery._restoration_inode_changes(before, after, snapshot=True)
        self.assertEqual(len(changes), 2 + len(before["skills"]))
        self.assertEqual(changes, sorted(changes, key=lambda row: row["path"]))
        self.assertTrue(all(row["before"] != row["after"] for row in changes))
        self.assertEqual((before, after), saved)
        self.assertEqual(recovery._restoration_inode_changes(before, before, snapshot=False), [])
        with self.assertRaisesRegex(RuntimeError, "were not restored"):
            recovery._restoration_inode_changes(before, after, snapshot=False)

    def test_snapshot_inode_exception_keeps_all_other_identity_checks(self) -> None:
        before, after = self._snapshot_copy_identities()
        skill = next(iter(before["skills"]))
        mutations = [
            ("metadata", recovery.manager.RUNTIME_MANIFEST, "sha256", "d" * 64),
            ("metadata", recovery.manager.INSTALL_RECEIPT, "mode", 0),
            ("skills", skill, "root_mode", 0),
            ("skills", skill, "payload", "different payload"),
            ("skills", skill, "marker_sha256", "e" * 64),
        ]
        for group, name, field, value in mutations:
            with self.subTest(field=field):
                damaged = copy.deepcopy(after)
                damaged[group][name][field] = value
                with self.assertRaisesRegex(RuntimeError, "snapshot restoration changed"):
                    recovery._restoration_inode_changes(before, damaged, snapshot=True)
        for group, name, field in [("metadata", recovery.manager.RUNTIME_MANIFEST, "identity"), ("skills", skill, "root_identity")]:
            damaged = copy.deepcopy(after)
            damaged[group][name][field][0] += 1
            with self.assertRaisesRegex(RuntimeError, "snapshot restoration changed"):
                recovery._restoration_inode_changes(before, damaged, snapshot=True)
        damaged = copy.deepcopy(after)
        damaged["providers"][0]["executable_sha256"] = "f" * 64
        with self.assertRaisesRegex(RuntimeError, "snapshot restoration changed"):
            recovery._restoration_inode_changes(before, damaged, snapshot=True)

    def test_snapshot_rejects_missing_or_invalid_file_identity(self) -> None:
        before, after = self._snapshot_copy_identities()
        for value in ([1, 0], [1, -1], [1, True], [1]):
            damaged = copy.deepcopy(after)
            damaged["metadata"][recovery.manager.RUNTIME_MANIFEST]["identity"] = value
            with self.subTest(value=value), self.assertRaisesRegex(RuntimeError, "invalid recorded file identity"):
                recovery._restoration_inode_changes(before, damaged, snapshot=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
