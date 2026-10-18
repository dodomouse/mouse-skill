#!/usr/bin/env python3
"""Deterministic retrieval boundaries; optional real installed-release smoke."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

import xerj_search as search


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="xerj-search-test-")
        self.root = Path(self.temp.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.projection = self.root / "projection"
        self.projection.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def source(self, name="main.py", content="def normalize(value):\n    return value.strip()\n"):
        path = self.workspace / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_selected_source_and_no_touch(self):
        self.source("src/main.py")
        self.source("src/frozen.py")
        self.source("src/frozen-tree/main.py")
        self.source("outside.py")
        admitted, coverage = search._project(self.workspace, ["src"], self.projection, ["././SRC//frozen.py", "src/frozen-tree"])
        self.assertEqual(list(admitted), ["src/main.py"])
        self.assertEqual(coverage["excluded"], 2)
        self.assertFalse(coverage["complete_project_coverage"])

    def test_hidden_sensitive_binary_and_cache_are_excluded(self):
        self.source("main.py")
        self.source(".env.py")
        self.source("secrets.json", '{"value":"hidden"}')
        self.source("key.py", 'password = "123456789012345678901234"')
        self.source("null.py", "\x00")
        self.source("codex_artifact/session/main.py")
        admitted, _ = search._project(self.workspace, ["."], self.projection)
        self.assertEqual(list(admitted), ["main.py"])

    def test_json_yaml_and_token_literals_are_not_copied_or_returned(self):
        self.source("main.py")
        for name, payload in (
            ("config.json", '{"api_key":"synthetic_test_1234567890"}'),
            ("config.yml", "api_key: synthetic_test_1234567890"),
            ("settings.toml", 'openai_api_key = "synthetic_test_1234567890"'),
            ("settings.py", 'password = "admin"'),
            ("notes.md", "Bearer ghp_abcdefghijklmnopqrstuvwxyz"),
        ):
            self.source(name, payload)
        admitted, coverage = search._project(self.workspace, ["."], self.projection)
        self.assertEqual(list(admitted), ["main.py"])
        self.assertEqual(coverage["excluded"], 5)
        self.assertEqual([path.name for path in self.projection.iterdir()], ["main.py"])

    def test_artifact_no_touch_is_checked_before_any_write(self):
        self.source()
        for pattern in ("codex_artifact", "././CODEX_ARTIFACT", "codex_artifact/**", "codex_artifact/xerj-query-*", "**/*.json", "."):
            with self.subTest(pattern=pattern):
                outcome = search.retrieve(self.root, self.workspace, "normalize", ["main.py"],
                                          no_touch=[pattern], _runtime={"executable": "never-start"})
                self.assertEqual(outcome["status"], "blocked")
                self.assertFalse((self.workspace / "codex_artifact").exists())

    @unittest.skipIf(os.name == "nt", "POSIX replacement race; Windows pins parent handles without delete sharing")
    def test_artifact_parent_swap_before_run_creation_never_writes_outside(self):
        self.source()
        outside = self.root / "outside"
        outside.mkdir()
        original = os.mkdir
        swapped = False
        def swap(path, mode=0o777, *, dir_fd=None):
            nonlocal swapped
            if not swapped and str(path).startswith("xerj-query-"):
                swapped = True
                (self.workspace / "codex_artifact").rename(self.workspace / "held-artifacts")
                (self.workspace / "codex_artifact").symlink_to(outside, target_is_directory=True)
            return original(path, mode, dir_fd=dir_fd)
        with mock.patch.object(search.os, "mkdir", side_effect=swap), \
                mock.patch.object(search, "_Process", side_effect=AssertionError("native process must not start")):
            outcome = search.retrieve(self.root, self.workspace, "normalize", ["main.py"],
                                      _runtime={"executable": "never-start"})
        self.assertTrue(swapped)
        self.assertIn(outcome["status"], {"blocked", "degraded"})
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(list((self.workspace / "held-artifacts").iterdir()), [])

    @unittest.skipIf(os.name == "nt", "POSIX replacement race; Windows pins parent handles without delete sharing")
    def test_projection_writes_remain_anchored_after_artifact_parent_swap(self):
        self.source("src/main.py")
        outside = self.root / "outside"
        outside.mkdir()
        original = search._ArtifactRun.write
        swapped = False
        def swap(artifacts, relative, data):
            nonlocal swapped
            if not swapped:
                swapped = True
                (self.workspace / "codex_artifact").rename(self.workspace / "held-artifacts")
                (self.workspace / "codex_artifact").symlink_to(outside, target_is_directory=True)
            return original(artifacts, relative, data)
        with mock.patch.object(search._ArtifactRun, "write", swap), \
                mock.patch.object(search, "_Process", side_effect=AssertionError("native process must not start")):
            outcome = search.retrieve(self.root, self.workspace, "normalize", ["src/main.py"],
                                      _runtime={"executable": "never-start"})
        self.assertIn(outcome["status"], {"blocked", "degraded"})
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(list((self.workspace / "held-artifacts").iterdir()), [])

    @unittest.skipIf(os.name == "nt", "POSIX replacement race; Windows pins parent handles without delete sharing")
    def test_owned_launcher_rejects_parent_swap_before_native_exec(self):
        outside = self.root / "outside"
        outside.mkdir()
        artifacts = search._ArtifactRun(self.workspace)
        try:
            artifacts.create()
            command = artifacts.command(sys.executable, ["-c", "from pathlib import Path; Path('native-started').write_text('bad')"], "probe")
            (self.workspace / "codex_artifact").rename(self.workspace / "held-artifacts")
            (self.workspace / "codex_artifact").symlink_to(outside, target_is_directory=True)
            completed = subprocess.run(command, cwd=self.root, capture_output=True, timeout=10)
            self.assertNotEqual(completed.returncode, 0)
            self.assertEqual(list(outside.iterdir()), [])
            self.assertFalse(list((self.workspace / "held-artifacts").rglob("native-started")))
        finally:
            artifacts.cleanup()
            artifacts.close()

    @unittest.skipIf(os.name == "nt", "POSIX directory replacement regression; Windows uses pinned no-share-delete handles")
    def test_parent_symlink_swap_cannot_read_outside_source(self):
        self.source("src/main.py")
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "main.py").write_text("outside confidential material", encoding="utf-8")
        bridge = search._source_bridge()
        original = bridge._open_document_handle
        def swap(path, workspace, pin):
            (self.workspace / "src").rename(self.workspace / "original-src")
            (self.workspace / "src").symlink_to(outside, target_is_directory=True)
            return original(path, workspace, pin)
        with mock.patch.object(bridge, "_open_document_handle", side_effect=swap):
            admitted, _ = search._project(self.workspace, ["src/main.py"], self.projection)
        self.assertEqual(admitted, {})
        self.assertEqual(list(self.projection.iterdir()), [])

    @unittest.skipIf(os.name == "nt", "POSIX directory replacement regression; Windows uses pinned no-share-delete handles")
    def test_hit_reread_also_rejects_parent_symlink_swap(self):
        self.source("src/main.py")
        admitted, _ = search._project(self.workspace, ["src/main.py"], self.projection)
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "main.py").write_bytes((self.workspace / "src/main.py").read_bytes())
        bridge = search._source_bridge()
        original = bridge._open_document_handle
        def swap(path, workspace, pin):
            (self.workspace / "src").rename(self.workspace / "original-src")
            (self.workspace / "src").symlink_to(outside, target_is_directory=True)
            return original(path, workspace, pin)
        payload = {"hits": {"hits": [{"_source": {"ax_path": "src/main.py", "code": "normalize"}}]}}
        with mock.patch.object(bridge, "_open_document_handle", side_effect=swap):
            self.assertEqual(search._passages(payload, admitted, self.workspace, self.projection), [])

    def test_each_owned_process_cleanup_failure_retains_state_and_blocks(self):
        self.source()
        for failing in ("server", "autoindex", "search"):
            children = []
            class Child:
                def __init__(self, containment, argv, cwd, env, limit=None, *, registry):
                    self.kind = argv[1] if argv[1] in {"autoindex", "search"} else "server"
                    self.closed = False
                    self.overflow = False
                    port = argv[argv.index("--port") + 1] if self.kind == "server" else "0"
                    self.output = [bytearray(f"ES-compat 127.0.0.1:{port}".encode()), bytearray()]
                    self.process = SimpleNamespace(poll=lambda: None)
                    children.append(self)
                    registry.append(self)
                def close(self):
                    if self.kind == failing:
                        raise search.CleanupError("injected owned child cleanup failure")
                    self.closed = True
                def wait(self, deadline):
                    self.close()
                    return b'{"hits":{"hits":[{"_source":{"ax_path":"main.py","code":"normalize"}}]}}'
            with self.subTest(child=failing), mock.patch.object(search, "_Process", Child), \
                    mock.patch.object(search._ArtifactRun, "command", side_effect=lambda executable, arguments, name: [executable, *arguments]):
                outcome = search.retrieve(self.root, self.workspace, "normalize", ["main.py"],
                                          _runtime={"executable": "fixture-native"})
                self.assertEqual(outcome["status"], "blocked")
                self.assertEqual(outcome["cleanup"], "unverified")
                self.assertEqual(outcome["passages"], [])
                retained = Path(outcome["retained_artifact_root"])
                self.assertTrue((retained / "sources/main.py").is_file())
                self.assertTrue(all(child.closed for child in children if child.kind != failing))

    def test_artifact_cleanup_failure_never_claims_complete(self):
        with mock.patch.object(search, "_clear_artifact_directory", side_effect=OSError("injected cleanup failure")):
            outcome = search.retrieve(self.root, self.workspace, "normalize", ["."],
                                      _runtime={"executable": "never-start"})
        self.assertEqual(outcome["status"], "blocked")
        self.assertEqual(outcome["cleanup"], "unverified")
        self.assertTrue(Path(outcome["retained_artifact_root"]).is_dir())

    @unittest.skipIf(os.name == "nt", "POSIX created-but-not-opened descriptor failure")
    def test_unopened_run_is_preserved_without_clearing_any_other_directory(self):
        original = os.open
        def fail_run(path, flags, mode=0o777, *, dir_fd=None):
            if str(path).startswith("xerj-query-"):
                raise OSError("injected open failure after directory creation")
            return original(path, flags, mode, dir_fd=dir_fd)
        with mock.patch.object(search.os, "open", side_effect=fail_run) as opened, \
                mock.patch.object(search.os, "supports_dir_fd", os.supports_dir_fd | {opened}), \
                mock.patch.object(search, "_clear_artifact_directory", side_effect=AssertionError("unopened directory must not be cleared")):
            outcome = search.retrieve(self.root, self.workspace, "normalize", ["."],
                                      _runtime={"executable": "never-start"})
        self.assertEqual(outcome["status"], "blocked")
        self.assertEqual(outcome["cleanup"], "unverified")
        self.assertTrue(Path(outcome["retained_artifact_root"]).is_dir())

    @unittest.skipIf(os.name == "nt", "POSIX root substitution; Windows retains a no-share-delete root handle while clearing")
    def test_cleanup_never_recurses_into_a_replaced_run_directory(self):
        self.source()
        unrelated = self.workspace / "unrelated"
        unrelated.mkdir()
        sentinel = unrelated / "sentinel.txt"
        sentinel.write_text("must remain", encoding="utf-8")
        original = search._clear_artifact_directory
        swapped = False
        def swap(descriptor):
            nonlocal swapped
            if not swapped:
                swapped = True
                run = next((self.workspace / "codex_artifact").iterdir())
                run.rename(self.workspace / "held-run")
                unrelated.rename(run)
            return original(descriptor)
        with mock.patch.object(search, "_clear_artifact_directory", side_effect=swap):
            outcome = search.retrieve(self.root, self.workspace, "normalize", ["missing.py"],
                                      _runtime={"executable": "never-start"})
        self.assertEqual(outcome["status"], "blocked")
        self.assertEqual(outcome["cleanup"], "unverified")
        replacement = Path(outcome["retained_artifact_root"])
        self.assertEqual((replacement / "sentinel.txt").read_text(encoding="utf-8"), "must remain")
        self.assertEqual(list((self.workspace / "held-run").iterdir()), [])

    def test_source_path_escape_is_rejected(self):
        with self.assertRaises(search.SearchError):
            search._project(self.workspace, ["../outside.py"], self.projection)

    @unittest.skipIf(os.name == "nt", "symlink creation requires a Windows host privilege")
    def test_symlink_source_is_not_followed(self):
        self.source("main.py")
        (self.workspace / "linked.py").symlink_to(self.workspace / "main.py")
        admitted, coverage = search._project(self.workspace, ["."], self.projection)
        self.assertEqual(list(admitted), ["main.py"])
        self.assertEqual(coverage["excluded"], 1)

    def test_projection_has_a_file_budget(self):
        for index in range(search.MAX_FILES + 2):
            self.source(f"source{index:03}.py")
        admitted, coverage = search._project(self.workspace, ["."], self.projection)
        self.assertEqual(len(admitted), search.MAX_FILES)
        self.assertTrue(coverage["budget_exhausted"])

    def test_project_file_size_budget(self):
        self.source("huge.py", "a" * (search.MAX_FILE_BYTES + 1))
        admitted, coverage = search._project(self.workspace, ["."], self.projection)
        self.assertFalse(admitted)
        self.assertEqual(coverage["excluded"], 1)

    def test_stale_and_outside_hits_are_not_evidence(self):
        path = self.source()
        admitted, _ = search._project(self.workspace, ["main.py"], self.projection)
        payload = {"hits": {"hits": [{"_source": {"ax_path": "main.py", "line": 1, "code": "normalize"}}, {"_source": {"ax_path": "../outside.py", "code": "outside"}}]}}
        hits = search._passages(payload, admitted, self.workspace, self.projection)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["source_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        path.write_text("changed", encoding="utf-8")
        self.assertEqual(search._passages(payload, admitted, self.workspace, self.projection), [])

    def test_malformed_search_responses_use_the_fallback_error(self):
        for payload in ([], {"hits": []}, {"hits": {"hits": [None]}},
                        {"hits": {"hits": [{"_source": []}]}},
                        {"hits": {"hits": [{"fields": []}]}}):
            with self.subTest(payload=payload), self.assertRaises(search.SearchError):
                search._passages(payload, {}, self.workspace, self.projection)

    def test_missing_installation_falls_back_before_writes(self):
        result = search.retrieve(self.root, self.workspace, "normalize", ["main.py"])
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["fallback"], "rg-and-targeted-source-read")
        self.assertFalse((self.workspace / "codex_artifact").exists())

    def test_query_validation(self):
        for query in ("", "--help", "x" * 513):
            result = search.retrieve(self.root, self.workspace, query, ["main.py"])
            self.assertEqual(result["status"], "degraded")
            self.assertFalse((self.workspace / "codex_artifact").exists())

    def test_native_executable_is_bound_to_locked_host_artifact(self):
        import platform
        resolver = search._load(search.WIZARD / "internal-runtime/provider-hub/provider_resolver.py", "_xerj_resolver_identity_test")
        executable = self.source("xerj.py", "native payload")
        host_platform = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
        host_arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(platform.machine().casefold(), platform.machine().casefold())
        row = {"platform": host_platform, "architecture": host_arch, "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(), "executable_size_bytes": executable.stat().st_size}
        resolver._checked_native_artifact(executable, {"platform_artifacts": [row]})
        executable.write_text("native changed", encoding="utf-8")
        with self.assertRaisesRegex(resolver.ResolutionError, "locked release"):
            resolver._checked_native_artifact(executable, {"platform_artifacts": [row]})
        with self.assertRaisesRegex(resolver.ResolutionError, "unique locked"):
            resolver._checked_native_artifact(executable, {"platform_artifacts": [row, row]})

    def test_contained_process_timeout(self):
        containment = search._load(search.WIZARD / "scripts/wuyong_process_containment.py", "_xerj_test_containment")
        process = search._Process(containment, [sys.executable, "-c", "import time; time.sleep(20)"], self.workspace, dict(os.environ))
        with self.assertRaisesRegex(search.SearchError, "time budget"):
            process.wait(time.monotonic() + 0.1)
        self.assertIsNotNone(process.process.poll())

    def test_contained_output_limit(self):
        containment = search._load(search.WIZARD / "scripts/wuyong_process_containment.py", "_xerj_test_containment")
        process = search._Process(containment, [sys.executable, "-c", "print('x' * 10000)"], self.workspace, dict(os.environ), limit=512)
        with self.assertRaisesRegex(search.SearchError, "output exceeded"):
            process.wait(time.monotonic() + 5)
        self.assertIsNotNone(process.process.poll())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, help="Explicit already verified native XERJ executable for release smoke")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Boundaries)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    smoke = "not-requested"
    if args.binary:
        with tempfile.TemporaryDirectory(prefix="xerj-real-selftest-") as directory:
            workspace = Path(directory).resolve()
            (workspace / "receipt.py").write_text('def reconcile_receipt(source_digest):\n    """Validate receipt identity before execution."""\n    return source_digest\n', encoding="utf-8")
            original = (workspace / "receipt.py").read_bytes()
            outcome = search.retrieve(workspace, workspace, "reconcile_receipt", ["receipt.py"], _runtime={"executable": str(args.binary.resolve()), "active_version": "test-release"})
            assert outcome["status"] == "ok", outcome
            assert any(hit["path"] == "receipt.py" for hit in outcome["passages"]), outcome
            assert outcome["cleanup"] == "complete", outcome
            assert not list((workspace / "codex_artifact").iterdir())
            assert (workspace / "receipt.py").read_bytes() == original
            smoke = "pass"
    print(json.dumps({"status": "PASS", "cases": result.testsRun, "skipped": len(result.skipped), "real_binary_smoke": smoke}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
