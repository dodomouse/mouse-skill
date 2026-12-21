#!/usr/bin/env python3
"""Destructive uninstall checks use only disposable project artifact roots."""

from __future__ import annotations

import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import uninstall


class UninstallTests(unittest.TestCase):
    def setUp(self):
        artifact = ROOT / "codex_artifact"
        artifact.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="uninstall-test-", dir=artifact)
        self.base = Path(self.temp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self.skills = self.home / ".agents/skills"
        self.skills.mkdir(parents=True)
        self.codex = self.home / ".codex"
        self.claude = self.home / ".claude"
        self.gemini = self.home / ".gemini"
        self.env = mock.patch.dict(os.environ, {
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "CODEX_HOME": str(self.codex),
            "CLAUDE_CONFIG_DIR": str(self.claude),
            "GEMINI_CLI_HOME": str(self.gemini),
            "AISKILL_SKILLS_ROOT": str(self.skills), "PATH": "",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.temp.cleanup)

    def skill(self, name="wuyong-old", parent=None):
        path = (parent or self.skills) / name
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text("old installed skill\n", encoding="utf-8")
        (path / "data.txt").write_bytes(b"owned payload")
        return path

    def execute(self, **kwargs):
        return uninstall.execute_plan(uninstall.build_plan("user", str(self.skills)), **kwargs)

    def legacy_snapshot(self):
        managed = self.skills / uninstall.manager.MANAGED_DIRECTORY
        payload = managed / "archify"
        package = payload / "archify"
        (package / "bin").mkdir(parents=True)
        (package / "package.json").write_text(json.dumps({
            "name": "archify", "version": "2.15.0", "bin": {"archify": "./bin/archify.mjs"},
        }), encoding="utf-8")
        (package / "bin/archify.mjs").write_bytes(b"// isolated uninstall fixture\n")
        files = []
        for path in sorted(payload.rglob("*")):
            if path.is_file():
                content = path.read_bytes()
                digest = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
                files.append({"path": path.relative_to(payload).as_posix(), "mode": "100644",
                              "bytes": len(content), "sha1": digest})
        record = {"schema_version": "mouse-skill-third-project-snapshot/v1", "project": "archify",
                  "upstream": {"repository": "tt-a1i/archify", "commit": uninstall.LEGACY_ARCHIFY_COMMIT,
                               "tree": "1" * 40},
                  "package": {"path": "archify/package.json", "name": "archify", "version": "2.15.0",
                              "bin": "./bin/archify.mjs"},
                  "snapshot": {"files": files, "file_count": len(files),
                               "total_bytes": sum(row["bytes"] for row in files)}}
        (managed / "archify.upstream.json").write_text(json.dumps(record), encoding="utf-8")
        return managed

    def completed_transaction(self, managed):
        transaction_id = "2" * 32
        transaction = managed / f".transaction-{transaction_id[:12]}"
        transaction.mkdir()
        journal = {"schema_version": "wuyong-provider-install-transaction/v1",
                   "transaction_id": transaction_id, "target_root": str(self.skills),
                   "transaction_root": str(transaction), "owner_pid": 1234,
                   "owner_process_start_identity": "fixture-start-identity"}
        receipt = {"status": "rolled-back", "rollback_problems": [],
                   "installation_id": transaction_id, "target_root": str(self.skills)}
        marker = transaction / uninstall.manager.TRANSACTION_MARKER
        marker.write_text(json.dumps(journal), encoding="utf-8")
        (managed / f"provider-install-failure-{transaction_id}.json").write_text(json.dumps(receipt), encoding="utf-8")
        return transaction, marker, journal

    def modern_records(self, rows, cleanup):
        managed = self.skills / uninstall.manager.MANAGED_DIRECTORY
        managed.mkdir(exist_ok=True)
        runtime = {"schema_version": "wuyong-provider-runtime/v1", "installation_id": "fixture-install",
                   "providers": rows}
        receipt = {**runtime, "schema_version": "wuyong-provider-install-receipt/v1", "status": "success",
                   "transaction_cleanup": cleanup}
        (managed / uninstall.manager.RUNTIME_MANIFEST).write_text(json.dumps(runtime), encoding="utf-8")
        (managed / uninstall.manager.INSTALL_RECEIPT).write_text(json.dumps(receipt), encoding="utf-8")
        return managed

    def modern_payloads(self, *, old_layout=False, provider_ids=None):
        managed = self.skills / uninstall.manager.MANAGED_DIRECTORY
        rows = []
        for name in provider_ids or uninstall.manager.PROVIDER_IDS:
            if name == "archify":
                path = managed / "archify"
            elif old_layout:
                path = managed / "providers" / name / "fixed-version"
            else:
                path = managed / "providers" / (name + "-" + "a" * 10)
            path.mkdir(parents=True)
            (path / "owned.txt").write_bytes(b"isolated provider identity fixture")
            rows.append({"id": name, "runtime_root": str(path)})
        metadata = managed / "metadata"
        metadata.mkdir()
        for source in (uninstall.manager.CATALOG_PATH, uninstall.manager.LOCK_PATH, uninstall.manager.COMPATIBILITY_PATH):
            (metadata / source.name).write_text("{}", encoding="utf-8")
        cleanup = {"durable_intent": str(managed / "cleanup-intent.json"),
                   "durable_result": str(managed / "cleanup-result.json"), "durable_warning": None}
        self.modern_records(rows, cleanup)
        return managed, rows

    def junction(self, link, target):
        if os.name != "nt":
            link.symlink_to(target, target_is_directory=True)
            return
        command = str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe")
        result = subprocess.run([command, "/d", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_copy_uninstall_preserves_other_skills_and_root(self):
        old = self.skill()
        other = self.skill("another-skill")
        result = self.execute()
        self.assertEqual(result["exit_code"], 0)
        self.assertFalse(old.exists())
        self.assertEqual((other / "data.txt").read_bytes(), b"owned payload")
        self.assertTrue(self.skills.is_dir())
        self.assertEqual(self.execute()["exit_code"], 0)

    def test_dry_run_leaves_complete_payload(self):
        old = self.skill()
        result = self.execute(dry_run=True)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["items"][0]["status"], "planned")
        self.assertEqual((old / "data.txt").read_bytes(), b"owned payload")

    def test_unmarked_old_skill_is_explicitly_selected(self):
        old = self.skill("wuyong-retired-name")
        self.assertFalse((old / ".aiskill-managed.json").exists())
        self.assertEqual(self.execute()["exit_code"], 0)
        self.assertFalse(old.exists())

    def test_unknown_same_prefix_blocks_batch_before_delete(self):
        good = self.skill()
        unknown = self.skills / "wuyong-unrelated-data"
        unknown.mkdir()
        (unknown / "keep.txt").write_bytes(b"keep")
        result = self.execute()
        self.assertEqual(result["exit_code"], 1)
        self.assertTrue(good.exists())
        self.assertEqual((unknown / "keep.txt").read_bytes(), b"keep")

    def test_link_removal_does_not_follow_target(self):
        outside = self.skill("source-skill", self.base)
        link = self.skills / "wuyong-link"
        self.junction(link, outside)
        result = self.execute()
        self.assertEqual(result["exit_code"], 0, result)
        self.assertFalse(os.path.lexists(link))
        self.assertEqual((outside / "data.txt").read_bytes(), b"owned payload")

    def test_indirect_ancestor_is_rejected(self):
        outside = self.base / "outside"
        outside.mkdir()
        self.skill(parent=outside)
        alias = self.base / "alias"
        self.junction(alias, outside)
        with self.assertRaises((ValueError, uninstall.manager.ProviderError)):
            uninstall.selected_roots("user", str(alias))
        self.assertTrue((outside / "wuyong-old/data.txt").exists())

    def test_nested_indirect_payload_is_preserved(self):
        old = self.skill()
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "sentinel").write_bytes(b"keep")
        self.junction(old / "nested", outside)
        result = self.execute()
        self.assertEqual(result["exit_code"], 1)
        self.assertTrue(old.exists())
        self.assertEqual((outside / "sentinel").read_bytes(), b"keep")

    def test_readonly_file_is_removed_by_existing_exact_cleanup(self):
        old = self.skill()
        target = old / "data.txt"
        target.chmod(stat.S_IREAD)
        result = self.execute()
        self.assertEqual(result["exit_code"], 0, result)
        self.assertFalse(old.exists())

    def test_changed_payload_prevents_every_deletion(self):
        first = self.skill("wuyong-first")
        second = self.skill("wuyong-second")
        plan = uninstall.build_plan("user", str(self.skills))
        (second / "data.txt").write_bytes(b"changed after plan")
        result = uninstall.execute_plan(plan)
        self.assertEqual(result["exit_code"], 1)
        self.assertTrue(first.exists())
        self.assertEqual((second / "data.txt").read_bytes(), b"changed after plan")

    def test_source_home_and_disk_roots_are_rejected(self):
        self.codex.mkdir(exist_ok=True)
        self.claude.mkdir(exist_ok=True)
        self.gemini.mkdir(exist_ok=True)
        for path in (ROOT, self.home, self.codex, self.claude, self.gemini, Path(self.skills.anchor)):
            with self.subTest(path=path), self.assertRaises(ValueError):
                uninstall._protect_root(path)

    def test_configured_host_config_roots_are_protected(self):
        custom_claude = self.base / "custom-claude-config"
        custom_gemini = self.base / "custom-gemini-home"
        custom_claude.mkdir()
        custom_gemini.mkdir()
        with mock.patch.dict(
            os.environ,
            {
                "CLAUDE_CONFIG_DIR": str(custom_claude),
                "GEMINI_CLI_HOME": str(custom_gemini),
            },
        ):
            for protected in (custom_claude, custom_gemini):
                with self.subTest(protected=protected), self.assertRaises(ValueError):
                    uninstall._protect_root(protected)
            uninstall._protect_root(custom_claude / "skills")
            uninstall._protect_root(custom_gemini / "skills")

    @unittest.skipUnless(os.name == "nt", "Windows namespace aliases only")
    def test_windows_extended_namespace_cannot_bypass_root_protection(self):
        for path in (ROOT, self.home, Path(self.skills.anchor)):
            alias = Path("\\\\?\\" + str(path))
            self.assertTrue(alias.samefile(path))
            with self.subTest(path=path), self.assertRaises(ValueError):
                uninstall._protect_root(alias)

    def test_other_repository_roots_are_rejected(self):
        for marker in (".git", "wuyong-skill-versions.md"):
            clone = self.base / marker.replace(".", "x")
            clone.mkdir()
            (clone / marker).write_text("source repository", encoding="utf-8")
            with self.assertRaises(ValueError):
                uninstall._protect_root(clone)
        uninstall._protect_root(ROOT / "codex_artifact" / "explicit-skills-root")

    def test_all_includes_configured_and_default_roots(self):
        custom_skills = self.base / "configured-skills"
        custom_codex = self.base / "configured-codex"
        custom_claude = self.base / "configured-claude"
        custom_gemini = self.base / "configured-gemini"
        with mock.patch.dict(
            os.environ,
            {
                "AISKILL_SKILLS_ROOT": str(custom_skills),
                "CODEX_HOME": str(custom_codex),
                "CLAUDE_CONFIG_DIR": str(custom_claude),
                "GEMINI_CLI_HOME": str(custom_gemini),
            },
        ):
            roots = uninstall.selected_roots("all", None)
        self.assertEqual(
            set(roots),
            {
                custom_skills,
                custom_codex / "skills",
                custom_claude / "skills",
                custom_gemini / "skills",
                self.skills,
                self.codex / "skills",
                self.claude / "skills",
                self.gemini / "skills",
            },
        )
        self.assertEqual(len(roots), 8)
        with self.assertRaises(ValueError):
            uninstall.selected_roots("all", str(self.skills))

    def test_claude_and_gemini_home_scopes_select_and_uninstall_owned_skills(self):
        claude_skill = self.skill("wuyong-claude-skill", self.claude / "skills")
        claude_other = self.skill("third-party-claude", self.claude / "skills")
        gemini_skill = self.skill("wuyong-gemini-skill", self.gemini / "skills")
        gemini_other = self.skill("third-party-gemini", self.gemini / "skills")
        user_skill = self.skill("wuyong-user-skill", self.skills)

        self.assertEqual(uninstall.selected_roots("claude-home", None), [self.claude / "skills"])
        self.assertEqual(uninstall.selected_roots("gemini-home", None), [self.gemini / "skills"])

        claude_result = uninstall.execute_plan(uninstall.build_plan("claude-home", None))
        self.assertEqual(claude_result["exit_code"], 0, claude_result)
        self.assertFalse(claude_skill.exists())
        self.assertTrue(claude_other.exists())
        self.assertTrue(gemini_skill.exists())
        self.assertTrue(user_skill.exists())

        gemini_result = uninstall.execute_plan(uninstall.build_plan("gemini-home", None))
        self.assertEqual(gemini_result["exit_code"], 0, gemini_result)
        self.assertFalse(gemini_skill.exists())
        self.assertTrue(gemini_other.exists())
        self.assertTrue(user_skill.exists())

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            os.environ.pop("GEMINI_CLI_HOME", None)
            self.assertEqual(uninstall.selected_roots("claude-home", None), [self.home / ".claude/skills"])
            self.assertEqual(uninstall.selected_roots("gemini-home", None), [self.home / ".gemini/skills"])

    @unittest.skipUnless(os.name == "nt", "Windows namespace aliases only")
    def test_all_deduplicates_existing_namespace_aliases(self):
        alias = Path("\\\\?\\" + str(self.skills))
        with mock.patch.dict(os.environ, {"AISKILL_SKILLS_ROOT": str(alias)}):
            roots = uninstall.selected_roots("all", None)
        self.assertEqual(sum(p.exists() and p.samefile(self.skills) for p in roots), 1)

    def test_repo_scope_is_guidance_without_writes(self):
        result = uninstall.execute_plan(uninstall.build_plan("repo", None))
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["roots"], [])
        self.assertEqual(result["items"], [])
        self.assertTrue(result["guidance"])

    def test_unreceipted_cli_is_retained(self):
        cli = self.skill("cli-anything", self.codex / "skills")
        old = self.skill()
        result = uninstall.execute_plan(uninstall.build_plan("user", None))
        self.assertEqual(result["exit_code"], 0, result)
        self.assertFalse(old.exists())
        self.assertTrue(cli.exists())
        self.assertEqual(next(r for r in result["items"] if r["component"] == "cli-anything")["status"], "retained")

    def test_invalid_cli_receipt_cannot_grant_deletion(self):
        cli = self.skill("cli-anything", self.codex / "skills")
        (cli / ".wuyong-provider.json").write_text("{}", encoding="utf-8")
        result = uninstall.execute_plan(uninstall.build_plan("user", None))
        self.assertEqual(result["exit_code"], 1)
        self.assertTrue(cli.exists())

    def test_other_skill_root_keeps_shared_cli_without_deleting_it(self):
        old = self.skill()
        remaining = self.skill("wuyong-other-root", self.codex / "skills")
        cli = self.skill("cli-anything", self.codex / "skills")
        (cli / ".wuyong-provider.json").write_text("{}", encoding="utf-8")
        with mock.patch.object(uninstall, "_validate_cli", side_effect=AssertionError("shared CLI must not be selected")):
            result = uninstall.execute_plan(uninstall.build_plan("user", None))
        self.assertEqual(result["exit_code"], 0, result)
        self.assertFalse(old.exists())
        self.assertTrue(remaining.exists())
        self.assertTrue(cli.exists())
        self.assertIn("未选中技能根", next(r for r in result["items"] if r["component"] == "cli-anything")["reason"])

    def test_unknown_managed_tree_is_preserved(self):
        managed = self.skills / ".wuyong-third-party"
        managed.mkdir()
        (managed / "unknown").write_bytes(b"keep")
        result = self.execute()
        self.assertEqual(result["exit_code"], 1)
        self.assertEqual((managed / "unknown").read_bytes(), b"keep")

    def test_install_lock_prevents_deleting_skills(self):
        old = self.skill()
        managed = self.skills / ".wuyong-third-party"
        (managed / ".provider-install.lock").mkdir(parents=True)
        result = self.execute()
        self.assertEqual(result["exit_code"], 1)
        self.assertTrue(old.exists())

    def test_forged_legacy_archify_identity_is_rejected(self):
        managed = self.skills / ".wuyong-third-party"
        (managed / "archify").mkdir(parents=True)
        (managed / "archify.upstream.json").write_text(json.dumps({"upstream": {"commit": "0" * 40}}), encoding="utf-8")
        self.assertEqual(self.execute()["exit_code"], 1)
        self.assertTrue((managed / "archify").exists())

    def test_old_verified_archify_fixture_can_still_be_uninstalled(self):
        managed = self.legacy_snapshot()
        uninstall._validate_legacy_archify(managed)
        result = self.execute()
        self.assertEqual(result["exit_code"], 0, result)
        self.assertFalse(managed.exists())

    def test_current_verified_archify_snapshot_can_be_uninstalled(self):
        managed = self.skills / ".wuyong-third-party"
        shutil.copytree(ROOT / "3rd-project/archify", managed / "archify")
        shutil.copy2(ROOT / "3rd-project/archify.upstream.json", managed / "archify.upstream.json")
        record = json.loads((managed / "archify.upstream.json").read_text(encoding="utf-8"))
        self.assertEqual(record["package"]["version"], "3.2.0")
        self.assertEqual(record["upstream"]["commit"], "7e45f36c66de1254d5ad6ba1d878f6499ea269fd")
        uninstall._validate_legacy_archify(managed)
        result = self.execute()
        self.assertEqual(result["exit_code"], 0, result)
        self.assertFalse(managed.exists())
        self.assertTrue(self.skills.is_dir())

    def test_current_archify_with_unknown_commit_preserves_batch(self):
        old = self.skill()
        managed = self.skills / ".wuyong-third-party"
        shutil.copytree(ROOT / "3rd-project/archify", managed / "archify")
        record = json.loads((ROOT / "3rd-project/archify.upstream.json").read_text(encoding="utf-8"))
        record["upstream"]["commit"] = "f" * 40
        (managed / "archify.upstream.json").write_text(json.dumps(record), encoding="utf-8")
        result = self.execute()
        self.assertEqual(result["exit_code"], 1, result)
        self.assertTrue(old.exists())
        self.assertTrue((managed / "archify/archify/bin/archify.mjs").is_file())
        self.assertIn("不属于已知固定源码版本", next(
            row for row in result["items"] if row["component"] == "managed-providers"
        )["reason"])

    def test_legacy_archify_rejects_mixed_release_commit_and_version(self):
        managed = self.legacy_snapshot()
        manifest = managed / "archify.upstream.json"
        record = json.loads(manifest.read_text(encoding="utf-8"))
        record["upstream"]["commit"] = "2ab3cae7ac2c2a55d7386ca789d03c4fcd31816c"
        manifest.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "版本与固定源码提交不符"):
            uninstall._validate_legacy_archify(managed)
        self.assertTrue(managed.exists())

    def test_external_tools_are_not_probed_or_removed(self):
        external = self.base / "external-tool.exe"
        external.write_bytes(b"external")
        with mock.patch.object(uninstall.shutil, "which", return_value=str(external)) as probe:
            result = self.execute()
        probe.assert_not_called()
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(external.read_bytes(), b"external")
        self.assertEqual(result["items"], [])

    def test_damaged_archify_returns_json_nonzero_and_preserves_batch(self):
        old = self.skill()
        managed = self.legacy_snapshot()
        uninstall._validate_legacy_archify(managed)
        damaged = managed / "archify/archify/bin/archify.mjs"
        damaged.write_bytes(b"corrupt payload")
        result = subprocess.run([
            sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts/uninstall.py"),
            "--target-root", str(self.skills), "--format", "json",
        ], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("旧 Archify 载荷核对失败", next(row for row in report["items"] if row["component"] == "managed-providers")["reason"])
        self.assertEqual(result.stderr, "")
        self.assertTrue(old.exists())
        self.assertEqual(damaged.read_bytes(), b"corrupt payload")

    def test_malformed_archify_upstream_preserves_batch(self):
        old = self.skill()
        managed = self.legacy_snapshot()
        manifest = managed / "archify.upstream.json"
        for value in (None, [], "commit", 123):
            with self.subTest(value=value):
                manifest.write_text(json.dumps({"upstream": value}), encoding="utf-8")
                result = self.execute()
                self.assertEqual(result["exit_code"], 1)
                self.assertTrue(old.exists())
                self.assertTrue(managed.exists())

    def test_malformed_provider_rows_preserve_batch(self):
        old = self.skill()
        for rows in (None, {}, [None], ["graphify"], [1], [[]]):
            with self.subTest(rows=rows):
                managed = self.modern_records(rows, {})
                result = self.execute()
                self.assertEqual(result["exit_code"], 1)
                self.assertTrue(old.exists())
                self.assertTrue(managed.exists())

    def test_malformed_cleanup_is_rejected_before_payload_and_delete(self):
        old = self.skill()
        rows = [{"id": name} for name in uninstall.manager.PROVIDER_IDS]
        invalid = [None, [], "cleanup"]
        for key in ("durable_intent", "durable_result", "durable_warning"):
            values = ([], {}, 0, "", " ") if key == "durable_warning" else (None, [], {}, 0, "", " ")
            invalid.extend({key: value} for value in values)
        for cleanup in invalid:
            with self.subTest(cleanup=cleanup):
                managed = self.modern_records(rows, cleanup)
                with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target",
                                       side_effect=AssertionError("invalid metadata must stop before payload validation")):
                    result = self.execute()
                self.assertEqual(result["exit_code"], 1)
                self.assertTrue(old.exists())
                self.assertTrue(managed.exists())

    def test_modern_cleanup_accepts_explicit_no_warning(self):
        managed, rows = self.modern_payloads()
        # Isolate cleanup metadata compatibility; provider identity has its own native validator.
        with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target") as validate_target:
            result = self.execute(dry_run=True)
        self.assertEqual(result["exit_code"], 0, result)
        self.assertEqual(validate_target.call_args_list, [
            mock.call(self.skills, row["id"], Path(row["runtime_root"])) for row in rows])
        self.assertEqual(result["items"][0]["status"], "planned")
        self.assertTrue(managed.exists())

    def test_combined_providers_can_exceed_one_payload_budget(self):
        managed, rows = self.modern_payloads()
        limit = 16 * 1024
        for row in rows:
            nested = Path(row["runtime_root"]) / "lib"
            nested.mkdir()
            (nested / "data").write_bytes(b"x" * (limit // 2))
        with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target"), \
                mock.patch.object(uninstall.manager, "MAX_ARCHIVE_BYTES", limit):
            with self.assertRaises(uninstall.manager.ProviderError):
                uninstall.manager._tree_cleanup_identity(managed)
            preview = self.execute(dry_run=True)
            self.assertEqual(preview["status"], "pass", preview)
            self.assertTrue(managed.exists())
            self.assertNotIn("provider_roots", preview["items"][0])
            result = self.execute()
        self.assertEqual(result["items"][0]["status"], "removed", result)
        self.assertFalse(managed.exists())

    def test_provider_entry_count_remains_global(self):
        managed, _ = self.modern_payloads()
        count = sum(1 for _ in managed.rglob("*"))
        with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target"), \
                mock.patch.object(uninstall.manager, "MAX_ARCHIVE_FILES", count - 1):
            result = self.execute()
        self.assertEqual(result["status"], "blocked", result)
        self.assertTrue(managed.exists())

    def test_provider_budget_still_blocks_oversize_subtrees_before_any_removal(self):
        skill = self.skill()
        managed, rows = self.modern_payloads(old_layout=True)
        limit = 16 * 1024
        payload = Path(rows[0]["runtime_root"])
        (payload / "lib").mkdir()
        for path in (payload / "lib/data", managed / "cleanup-intent.json", skill / "data.txt"):
            with self.subTest(path=path), mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target"), \
                    mock.patch.object(uninstall.manager, "MAX_ARCHIVE_BYTES", limit):
                # Siblings count together even when no individual file exceeds the limit.
                path.write_bytes(b"x" * limit)
                result = self.execute()
                self.assertEqual(result["status"], "blocked", result)
                self.assertTrue(skill.exists())
                self.assertTrue(managed.exists())
                path.unlink()

    def test_modern_unknown_aggregate_children_preserve_entire_batch(self):
        old = self.skill()
        managed, _rows = self.modern_payloads()
        for parent in (managed / "providers", managed / "metadata"):
            with self.subTest(parent=parent):
                unrelated = parent / "unrelated-user-project"
                unrelated.mkdir()
                sentinel = unrelated / "keep.txt"
                sentinel.write_bytes(b"unowned data")
                with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target"):
                    result = self.execute()
                self.assertEqual(result["exit_code"], 1, result)
                self.assertEqual(sentinel.read_bytes(), b"unowned data")
                self.assertTrue(old.exists())
                self.assertTrue((managed / "archify/owned.txt").exists())
                sentinel.unlink()
                unrelated.rmdir()

    def test_previous_four_provider_generation_is_removed_after_identity_checks(self):
        managed, rows = self.modern_payloads(provider_ids=uninstall.manager.LEGACY_PROVIDER_IDS)
        with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target") as validate_target:
            result = self.execute()
        self.assertEqual(result["exit_code"], 0, result)
        self.assertEqual(validate_target.call_args_list, [
            mock.call(self.skills, row["id"], Path(row["runtime_root"])) for row in rows])
        self.assertFalse(managed.exists())

    def test_unrecognized_provider_subset_is_preserved_before_payload_checks(self):
        managed, _rows = self.modern_payloads(provider_ids=uninstall.manager.PROVIDER_IDS[1:])
        with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target") as validate_target:
            result = self.execute()
        self.assertEqual(result["exit_code"], 1, result)
        validate_target.assert_not_called()
        self.assertTrue(managed.exists())

    def test_older_provider_layout_rejects_unregistered_version_siblings(self):
        old = self.skill()
        managed, rows = self.modern_payloads(old_layout=True)
        with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target"):
            self.assertEqual(self.execute(dry_run=True)["exit_code"], 0)
        provider = next(Path(row["runtime_root"]) for row in rows if row["id"] != "archify")
        unknown = provider.parent / "other-version"
        unknown.mkdir()
        (unknown / "keep.txt").write_bytes(b"unowned version")
        with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target"):
            result = self.execute()
        self.assertEqual(result["exit_code"], 1, result)
        self.assertEqual((unknown / "keep.txt").read_bytes(), b"unowned version")
        self.assertTrue(old.exists())
        self.assertTrue(managed.exists())

    def test_modern_confirmed_tree_can_be_removed(self):
        old = self.skill()
        other = self.skill("another-skill")
        managed, rows = self.modern_payloads()
        with mock.patch.object(uninstall.manager, "_assert_replaceable_provider_target") as validate_target:
            result = self.execute()
        self.assertEqual(validate_target.call_args_list, [
            mock.call(self.skills, row["id"], Path(row["runtime_root"])) for row in rows])
        self.assertEqual(result["exit_code"], 0, result)
        self.assertFalse(old.exists())
        self.assertFalse(managed.exists())
        self.assertEqual((other / "data.txt").read_bytes(), b"owned payload")

    def test_missing_or_malformed_transaction_owner_preserves_batch(self):
        old = self.skill()
        managed = self.legacy_snapshot()
        _transaction, marker, journal = self.completed_transaction(managed)
        invalid = [("owner_pid", value) for value in (None, 0, -1, True, 1.5, "1234", [], {})]
        invalid.extend(("owner_process_start_identity", value) for value in (None, "", " ", [], {}, 123))
        invalid.extend((key, "missing") for key in ("owner_pid", "owner_process_start_identity"))
        for key, value in invalid:
            with self.subTest(key=key, value=value):
                current = dict(journal)
                if value == "missing":
                    del current[key]
                else:
                    current[key] = value
                marker.write_text(json.dumps(current), encoding="utf-8")
                with mock.patch.object(uninstall.manager, "_inspect_process_start_identity",
                                       side_effect=AssertionError("invalid owner must not become absent")):
                    result = self.execute()
                self.assertEqual(result["exit_code"], 1)
                self.assertTrue(old.exists())
                self.assertTrue(managed.exists())

    def test_live_or_unavailable_transaction_owner_is_preserved(self):
        old = self.skill()
        managed = self.legacy_snapshot()
        _transaction, marker, journal = self.completed_transaction(managed)
        status, identity = uninstall.manager._inspect_process_start_identity(os.getpid())
        self.assertEqual(status, "present")
        self.assertTrue(identity)
        journal.update(owner_pid=os.getpid(), owner_process_start_identity=identity)
        marker.write_text(json.dumps(journal), encoding="utf-8")
        self.assertEqual(self.execute()["exit_code"], 1)
        for observation in (("unavailable", None), ("present", None), ("present", ""), ("unknown", None)):
            with self.subTest(observation=observation), mock.patch.object(
                    uninstall.manager, "_inspect_process_start_identity", return_value=observation):
                self.assertEqual(self.execute()["exit_code"], 1)
        self.assertTrue(old.exists())
        self.assertTrue(managed.exists())

    def test_completed_transaction_with_exited_owner_can_be_removed(self):
        old = self.skill()
        managed = self.legacy_snapshot()
        transaction, _marker, journal = self.completed_transaction(managed)
        with mock.patch.object(uninstall.manager, "_inspect_process_start_identity", return_value=("present", "later-start")):
            self.assertIn(transaction.name, uninstall._rolled_back_transaction(managed, transaction))
        with mock.patch.object(uninstall.manager, "_inspect_process_start_identity", return_value=("absent", None)) as inspect_owner:
            result = self.execute()
        inspect_owner.assert_called_once_with(journal["owner_pid"])
        self.assertEqual(result["exit_code"], 0, result)
        self.assertFalse(old.exists())
        self.assertFalse(managed.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
