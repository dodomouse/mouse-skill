#!/usr/bin/env python3
"""Contract tests for the thin, shell-free Archify CLI adapter."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock


MODULE_ROOT = Path(__file__).resolve().parents[1]
ADAPTER_DIR = MODULE_ROOT / "adapters"
FAKE_CLI = Path(__file__).resolve().parent / "fixtures" / "fake_archify.py"
if str(ADAPTER_DIR) not in sys.path:
    sys.path.insert(0, str(ADAPTER_DIR))

from archify_adapter import ArchifyAdapter, ArchifyConfig, REQUIRED_CHECKS, SUPPORTED_TYPES  # noqa: E402


def _windows_process_is_alive(pid: int) -> bool:
    """Query a child PID without decoding locale-dependent ``tasklist`` output."""

    if os.name != "nt":
        raise RuntimeError("Windows process probing is only available on Windows")

    import ctypes
    from ctypes import wintypes

    process_query_limited_information = 0x1000
    still_active = 259
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    open_process = kernel32.OpenProcess
    open_process.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    open_process.restype = wintypes.HANDLE
    get_exit_code = kernel32.GetExitCodeProcess
    get_exit_code.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    get_exit_code.restype = wintypes.BOOL
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL

    handle = open_process(process_query_limited_information, False, pid)
    if not handle:
        return False
    try:
        exit_code = wintypes.DWORD()
        if not get_exit_code(handle, ctypes.byref(exit_code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return exit_code.value == still_active
    finally:
        close_handle(handle)


class ArchifyAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_parent = os.environ.get("TEMP") or os.environ.get("TMP")
        self._temporary = tempfile.TemporaryDirectory(prefix="archify adapter tests ", dir=temp_parent)
        self.root = Path(self._temporary.name)

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def config(
        self,
        *,
        executable: Path | str | None = FAKE_CLI,
        version: str | None = "2.15.0",
        environment: dict[str, str] | None = None,
        timeout_seconds: float | str = 2.0,
        probe_timeout_seconds: float = 2.0,
        max_capture_bytes: int = 1_048_576,
    ) -> ArchifyConfig:
        return ArchifyConfig(
            executable=None if executable is None else str(executable),
            version=version,
            temp_root=str(self.root / "engine temp"),
            cwd=str(self.root),
            timeout_seconds=timeout_seconds,
            probe_timeout_seconds=probe_timeout_seconds,
            max_capture_bytes=max_capture_bytes,
            environment=environment,
        )

    def source(self, name: str = "diagram source.json") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"schema_version":1}\n', encoding="utf-8")
        return path

    def artifact(self, name: str = "delivered diagram.html") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("<!doctype html><title>Delivered</title>\n", encoding="utf-8")
        return path

    def test_probe_available(self) -> None:
        result = ArchifyAdapter(self.config()).probe()
        self.assertEqual(result["status"], "AVAILABLE")
        self.assertTrue(result["available"])
        self.assertEqual(result["version"], "2.15.0")
        self.assertTrue({"validate", "deliver", "visual-check"} <= set(result["capabilities"]["commands"]))
        self.assertEqual(set(result["capabilities"]["types"]), set(SUPPORTED_TYPES))
        self.assertEqual([item["phase"] for item in result["observations"]], ["help", "doctor"])

    def test_probe_unavailable(self) -> None:
        result = ArchifyAdapter(self.config(executable=self.root / "missing archify.py")).probe()
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertFalse(result["available"])
        self.assertIn("configured Archify launcher", result["reason"])

    def test_probe_doctor_failure_is_unavailable(self) -> None:
        result = ArchifyAdapter(
            self.config(environment={"FAKE_ARCHIFY_DOCTOR_MODE": "failure"})
        ).probe()
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertFalse(result["available"])
        self.assertEqual(result["observations"][1]["returncode"], 1)

    def test_probe_oversized_help_or_doctor_is_unavailable(self) -> None:
        cases = (
            ("FAKE_ARCHIFY_HELP_MODE", 0),
            ("FAKE_ARCHIFY_DOCTOR_MODE", 1),
        )
        for environment_key, observation_index in cases:
            with self.subTest(environment_key=environment_key):
                result = ArchifyAdapter(
                    self.config(
                        environment={environment_key: "oversized-output"},
                        max_capture_bytes=512,
                    )
                ).probe()
                self.assertEqual(result["status"], "UNAVAILABLE")
                self.assertFalse(result["available"])
                self.assertTrue(result["observations"][observation_index]["stdout_truncated"])

    def test_probe_version_unsupported(self) -> None:
        result = ArchifyAdapter(self.config(version="2.14.9")).probe()
        self.assertEqual(result["status"], "VERSION_UNSUPPORTED")
        self.assertFalse(result["available"])
        self.assertEqual(result["version"], "2.14.9")

    def test_version_failure_precedes_untrusted_capability_classification(self) -> None:
        cases = (
            (None, "missing-command"),
            ("2.14.9", "missing-type"),
        )
        for version, help_mode in cases:
            with self.subTest(version=version, help_mode=help_mode):
                result = ArchifyAdapter(
                    self.config(
                        version=version,
                        environment={"FAKE_ARCHIFY_HELP_MODE": help_mode},
                    )
                ).probe()
                self.assertEqual(result["status"], "VERSION_UNSUPPORTED")

    def test_probe_capability_unsupported(self) -> None:
        cases = (
            ("missing-command", "missing_commands", "visual-check"),
            ("missing-type", "missing_types", "lifecycle"),
        )
        for mode, field, missing in cases:
            with self.subTest(mode=mode):
                result = ArchifyAdapter(
                    self.config(environment={"FAKE_ARCHIFY_HELP_MODE": mode})
                ).probe()
                self.assertEqual(result["status"], "CAPABILITY_UNSUPPORTED")
                self.assertFalse(result["available"])
                self.assertIn(missing, result[field])

    def test_invalid_and_mixed_json_fail_closed(self) -> None:
        source = self.source()
        for mode in ("invalid-json", "mixed-json"):
            with self.subTest(mode=mode):
                result = ArchifyAdapter(
                    self.config(environment={"FAKE_ARCHIFY_VALIDATE_MODE": mode})
                ).validate("architecture", source)
                self.assertEqual(result["status"], "INVOCATION_FAILED")
                self.assertFalse(result["phase"]["receipt"]["valid"])
                self.assertIn("not exactly one JSON receipt", result["reason"])

    def test_nonzero_valid_failure_normalizes_diagnostics(self) -> None:
        result = ArchifyAdapter(
            self.config(environment={"FAKE_ARCHIFY_VALIDATE_MODE": "valid-failure"})
        ).validate("workflow", self.source())
        self.assertEqual(result["status"], "VALIDATION_FAILED")
        self.assertEqual(result["phase"]["returncode"], 1)
        self.assertTrue(result["phase"]["receipt"]["valid"])
        diagnostic = result["phase"]["diagnostics"][0]
        self.assertEqual(diagnostic["code"], "fake/validate-failed")
        self.assertEqual(diagnostic["supported_fixes"], ["repair only the diagnosed fake subject"])

    def test_exit_receipt_mismatches_fail_closed(self) -> None:
        source = self.source()
        modes = ("exit-success-failure-receipt", "exit-failure-success-receipt")
        for mode in modes:
            with self.subTest(mode=mode):
                result = ArchifyAdapter(
                    self.config(environment={"FAKE_ARCHIFY_VALIDATE_MODE": mode})
                ).validate("dataflow", source)
                self.assertEqual(result["status"], "INVOCATION_FAILED")
                self.assertIn("exit code and receipt ok disagree", result["reason"])

    def test_validate_success_contract(self) -> None:
        result = ArchifyAdapter(self.config()).validate("lifecycle", self.source())
        self.assertEqual(result["status"], "SUCCESS")
        receipt = result["phase"]["receipt"]["raw"]
        self.assertEqual({item["name"] for item in receipt["checks"]}, set(REQUIRED_CHECKS))
        self.assertEqual(receipt["composition"]["profile"], "showcase")
        self.assertEqual(receipt["composition"]["summary"], {"errors": 0, "warnings": 0})

    def test_deliver_failure(self) -> None:
        output = self.root / "failure output.html"
        result = ArchifyAdapter(
            self.config(environment={"FAKE_ARCHIFY_DELIVER_MODE": "valid-failure"})
        ).deliver("architecture", self.source(), output)
        self.assertEqual(result["status"], "DELIVERY_FAILED")
        self.assertFalse(output.exists())
        self.assertEqual(result["phase"]["diagnostics"][0]["code"], "fake/deliver-failed")

    def test_deliver_identity_and_receipt_identity_mismatches(self) -> None:
        for mode in ("identity-mismatch", "output-mismatch", "command-mismatch", "type-mismatch"):
            with self.subTest(mode=mode):
                output = self.root / f"{mode} output.html"
                result = ArchifyAdapter(
                    self.config(environment={"FAKE_ARCHIFY_DELIVER_MODE": mode})
                ).deliver("architecture", self.source(f"{mode} source.json"), output)
                self.assertEqual(result["status"], "INVOCATION_FAILED")
                self.assertEqual(result["phase"]["status"], "fail")

    def test_deliver_success_contract(self) -> None:
        source = self.source()
        output = self.root / "successful delivery.html"
        result = ArchifyAdapter(self.config()).deliver("workflow", source, output)
        self.assertEqual(result["status"], "SUCCESS")
        self.assertTrue(output.is_file())
        artifact = result["artifacts"][0]
        self.assertEqual(artifact["role"], "diagram_html")
        self.assertEqual(Path(artifact["path"]), output.resolve())
        self.assertEqual(artifact["bytes"], output.stat().st_size)
        self.assertEqual(result["phase"]["receipt"]["raw"]["validation"]["checkCount"], len(REQUIRED_CHECKS))

    def test_visual_failure_and_skip(self) -> None:
        output = self.artifact()
        cases = (
            ("fail", "VISUAL_CHECK_FAILED", 1),
            ("skip", "VISUAL_CHECK_FAILED", 2),
        )
        for mode, status, returncode in cases:
            with self.subTest(mode=mode):
                result = ArchifyAdapter(
                    self.config(environment={"FAKE_ARCHIFY_VISUAL_CHECK_MODE": mode})
                ).visual_check(output)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["phase"]["returncode"], returncode)
                self.assertTrue(result["phase"]["receipt"]["valid"])

    def test_visual_success_collects_real_receipt_sidecars(self) -> None:
        output = self.artifact()
        result = ArchifyAdapter(self.config()).visual_check(output)
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["visual_review_status"], "pending")
        roles = {item["role"] for item in result["artifacts"]}
        self.assertIn("diagram_html", roles)
        self.assertIn("visual_receipt", roles)
        self.assertIn("visual_contactSheet", roles)
        for index in range(4):
            self.assertIn(f"visual_screenshot_{index}", roles)

    def test_visual_sidecar_contract_mismatches_fail_closed(self) -> None:
        modes = ("missing-sidecar", "escaping-sidecar", "receipt-mismatch")
        for mode in modes:
            with self.subTest(mode=mode):
                output = self.artifact(f"{mode} delivered.html")
                result = ArchifyAdapter(
                    self.config(environment={"FAKE_ARCHIFY_VISUAL_CHECK_MODE": mode})
                ).visual_check(output)
                self.assertEqual(result["status"], "INVOCATION_FAILED")
                self.assertEqual(result["phase"]["status"], "fail")
                self.assertTrue(result["phase"]["receipt"]["valid"])

    def test_timeout_is_invocation_failure(self) -> None:
        result = ArchifyAdapter(
            self.config(
                environment={
                    "FAKE_ARCHIFY_VALIDATE_MODE": "timeout",
                    "FAKE_ARCHIFY_DELAY_SECONDS": "0.30",
                },
                timeout_seconds=0.05,
            )
        ).validate("sequence", self.source())
        self.assertEqual(result["status"], "INVOCATION_FAILED")
        self.assertTrue(result["phase"]["timed_out"])
        self.assertIn("timed out", result["reason"])

    def test_invalid_timeouts_fail_before_the_child_starts(self) -> None:
        cases: tuple[float | str, ...] = ("invalid", float("nan"), float("inf"), 0.0, -1.0)
        for index, timeout in enumerate(cases):
            with self.subTest(timeout=timeout):
                argv_log = self.root / "invalid timeout logs" / f"{index}.jsonl"
                result = ArchifyAdapter(
                    self.config(
                        timeout_seconds=timeout,
                        environment={"FAKE_ARCHIFY_ARGV_LOG": str(argv_log)},
                    )
                ).validate("architecture", self.source(f"invalid timeout {index}.json"))
                self.assertEqual(result["status"], "INVOCATION_FAILED")
                self.assertIsNone(result["phase"]["returncode"])
                self.assertFalse(result["phase"]["timed_out"])
                self.assertIn("invalid process configuration", result["phase"]["launch_error"])
                self.assertFalse(argv_log.exists(), "invalid timeout must not start the child")

    def test_oversized_stdout_and_stderr_are_bounded_and_fail_closed(self) -> None:
        source = self.source()
        adapter = ArchifyAdapter(
            self.config(
                environment={"FAKE_ARCHIFY_VALIDATE_MODE": "oversized-output"},
                max_capture_bytes=512,
            )
        )
        launcher, error = adapter.resolve()
        self.assertIsNone(error)
        self.assertIsNotNone(launcher)
        assert launcher is not None
        observation = adapter.run_process(
            [
                *launcher.argv_prefix,
                "validate",
                "architecture",
                str(source),
                "--quality",
                "showcase",
                "--json",
            ]
        )
        self.assertTrue(observation.stdout_truncated)
        self.assertTrue(observation.stderr_truncated)
        self.assertLessEqual(len(observation.stdout.encode("utf-8")), 512)
        self.assertLessEqual(len(observation.stderr.encode("utf-8")), 512)

        result = adapter.validate("architecture", source)
        self.assertEqual(result["status"], "INVOCATION_FAILED")
        self.assertTrue(result["phase"]["stdout_truncated"])
        self.assertLessEqual(len(result["phase"]["stderr_summary"].encode("utf-8")), 512)

    @unittest.skipUnless(os.name == "nt", "Windows process-tree assertion is Windows-specific")
    def test_timeout_cleans_up_spawned_grandchild(self) -> None:
        pid_file = self.root / "process tree" / "grandchild.pid"
        pid_file.parent.mkdir(parents=True)
        result = ArchifyAdapter(
            self.config(
                environment={
                    "FAKE_ARCHIFY_VALIDATE_MODE": "spawn-grandchild",
                    "FAKE_ARCHIFY_GRANDCHILD_PID_FILE": str(pid_file),
                },
                timeout_seconds=0.25,
            )
        ).validate("architecture", self.source())
        self.assertEqual(result["status"], "INVOCATION_FAILED")
        self.assertTrue(result["phase"]["timed_out"])
        self.assertTrue(pid_file.is_file())
        pid = int(pid_file.read_text(encoding="ascii").strip())

        alive = True
        for _ in range(20):
            alive = _windows_process_is_alive(pid)
            if not alive:
                break
            time.sleep(0.05)
        self.assertFalse(alive, f"grandchild process {pid} survived adapter timeout")

    def test_engine_cannot_mutate_inputs(self) -> None:
        cases = (
            (
                "validate",
                "FAKE_ARCHIFY_VALIDATE_MODE",
                lambda adapter, source, _other, _output: adapter.validate("architecture", source),
            ),
            (
                "deliver",
                "FAKE_ARCHIFY_DELIVER_MODE",
                lambda adapter, source, _other, output: adapter.deliver("architecture", source, output),
            ),
            (
                "compare",
                "FAKE_ARCHIFY_COMPARE_MODE",
                lambda adapter, source, other, output: adapter.compare(source, other, output),
            ),
            (
                "visual",
                "FAKE_ARCHIFY_VISUAL_CHECK_MODE",
                lambda adapter, source, _other, _output: adapter.visual_check(source),
            ),
        )
        for phase, environment_key, invoke in cases:
            with self.subTest(phase=phase):
                source = (
                    self.artifact(f"{phase} artifact.html")
                    if phase == "visual"
                    else self.source(f"{phase} source.json")
                )
                other = self.source(f"{phase} head.json")
                output = self.root / f"{phase} output.html"
                mode = "mutate-artifact" if phase == "visual" else "mutate-base" if phase == "compare" else "mutate-source"
                result = ArchifyAdapter(
                    self.config(environment={environment_key: mode})
                )
                outcome = invoke(result, source, other, output)
                self.assertEqual(outcome["status"], "INVOCATION_FAILED")
                self.assertIn("mutated", outcome["reason"])

    def test_output_aliases_are_rejected_before_invocation(self) -> None:
        source = self.source("alias source.json")
        before = source.read_bytes()
        deliver = ArchifyAdapter(self.config()).deliver("architecture", source, source)
        self.assertEqual(deliver["status"], "INVOCATION_FAILED")
        self.assertIn("must not alias", deliver["reason"])
        self.assertEqual(source.read_bytes(), before)

        head = self.source("alias head.json")
        compare = ArchifyAdapter(self.config()).compare(source, head, source)
        self.assertEqual(compare["status"], "INVOCATION_FAILED")
        self.assertIn("must not alias", compare["reason"])
        self.assertEqual(source.read_bytes(), before)

    def test_shell_free_argv_preserves_spaces_and_metacharacters(self) -> None:
        fake_dir = self.root / "fake cli & tools"
        fake_dir.mkdir(parents=True)
        fake = fake_dir / "fake archify command.py"
        shutil.copyfile(FAKE_CLI, fake)
        argv_log = self.root / "argv logs" / "deliver argv.jsonl"
        source = self.source("source with spaces & marker.json")
        output = self.root / "output with spaces & marker" / "diagram result.html"
        adapter = ArchifyAdapter(
            self.config(executable=fake, environment={"FAKE_ARCHIFY_ARGV_LOG": str(argv_log)})
        )
        result = adapter.deliver("architecture", source, output)
        self.assertEqual(result["status"], "SUCCESS")
        self.assertTrue(output.is_file())
        observed = json.loads(argv_log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(observed[0], "deliver")
        self.assertIn(str(source.resolve()), observed)
        self.assertIn(str(output.resolve()), observed)
        self.assertIn(str(fake.resolve()), result["phase"]["argv"])

    def test_compare_success_contract(self) -> None:
        base = self.source("base architecture.json")
        head = self.source("head architecture.json")
        output = self.root / "architecture delta.html"
        result = ArchifyAdapter(self.config()).compare(base, head, output)
        self.assertEqual(result["status"], "SUCCESS")
        self.assertTrue(output.is_file())
        roles = {item["role"] for item in result["artifacts"]}
        self.assertEqual(
            roles,
            {"architecture_delta_html", "architecture_delta_receipt"},
        )
        receipt = result["phase"]["receipt"]["raw"]
        self.assertEqual(receipt["completeness"], "complete")
        self.assertEqual(receipt["base"]["rawSha256"], hashlib.sha256(base.read_bytes()).hexdigest())
        self.assertEqual(receipt["head"]["rawSha256"], hashlib.sha256(head.read_bytes()).hexdigest())

    def test_compare_contract_mismatches_fail_closed(self) -> None:
        modes = ("completeness-mismatch", "source-mismatch", "sidecar-mismatch")
        for mode in modes:
            with self.subTest(mode=mode):
                base = self.source(f"{mode} base.json")
                head = self.source(f"{mode} head.json")
                output = self.root / f"{mode} delta.html"
                result = ArchifyAdapter(
                    self.config(environment={"FAKE_ARCHIFY_COMPARE_MODE": mode})
                ).compare(base, head, output)
                self.assertEqual(result["status"], "INVOCATION_FAILED")
                self.assertEqual(result["phase"]["status"], "fail")
                self.assertIn("comparison receipt completeness", result["reason"])

    @unittest.skipUnless(os.name == "nt", "Windows npm shim resolution is Windows-specific")
    def test_path_cmd_shim_resolves_adjacent_public_package_bin_without_shell(self) -> None:
        shim_dir = self.root / "npm global bin"
        package_root = shim_dir / "node_modules" / "archify"
        bin_dir = package_root / "bin"
        bin_dir.mkdir(parents=True)
        shim = shim_dir / "archify.cmd"
        shim.write_text("@echo off\r\nexit /b 99\r\n", encoding="ascii")
        public_bin = bin_dir / "fake_archify.py"
        shutil.copyfile(FAKE_CLI, public_bin)
        (package_root / "package.json").write_text(
            json.dumps(
                {
                    "name": "archify",
                    "version": "2.15.0",
                    "bin": {"archify": "bin/fake_archify.py"},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        path_value = str(shim_dir)
        if os.environ.get("PATH"):
            path_value += os.pathsep + os.environ["PATH"]
        result = ArchifyAdapter(
            self.config(executable=None, version=None, environment={"PATH": path_value})
        ).probe()
        self.assertEqual(result["status"], "AVAILABLE")
        self.assertEqual(result["version"], "2.15.0")
        self.assertEqual(result["version_source"], "package_metadata")
        self.assertEqual(result["launcher_source"], "PATH")
        for observation in result["observations"]:
            self.assertIn(str(public_bin.resolve()), observation["argv"])
            self.assertNotIn(str(shim.resolve()), observation["argv"])

    def test_public_package_bin_cannot_escape_package_root(self) -> None:
        shim_dir = self.root / "malicious npm bin"
        package_root = shim_dir / "node_modules" / "archify"
        package_root.mkdir(parents=True)
        shim = shim_dir / "archify.cmd"
        shim.write_text("@echo off\r\nexit /b 99\r\n", encoding="ascii")
        escaped = shim_dir / "escape.py"
        shutil.copyfile(FAKE_CLI, escaped)
        (package_root / "package.json").write_text(
            json.dumps(
                {
                    "name": "archify",
                    "version": "2.15.0",
                    "bin": {"archify": "../../escape.py"},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = ArchifyAdapter(
            self.config(executable=shim, version=None)
        ).probe()
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["observations"], [])
        self.assertIn("shell shim", result["reason"])

    def test_unrelated_or_mismatched_package_metadata_cannot_attest_version(self) -> None:
        cases = (
            ("unrelated-name", "not-archify", "bin/fake_archify.py"),
            ("declared-bin-mismatch", "archify", "bin/other.py"),
        )
        for case, package_name, declared_bin in cases:
            with self.subTest(case=case):
                package_root = self.root / case / "package"
                bin_dir = package_root / "bin"
                bin_dir.mkdir(parents=True)
                executable = bin_dir / "fake_archify.py"
                other = bin_dir / "other.py"
                shutil.copyfile(FAKE_CLI, executable)
                shutil.copyfile(FAKE_CLI, other)
                (package_root / "package.json").write_text(
                    json.dumps(
                        {
                            "name": package_name,
                            "version": "2.15.0",
                            "bin": {"archify": declared_bin},
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )
                result = ArchifyAdapter(
                    self.config(executable=executable, version=None)
                ).probe()
                self.assertEqual(result["status"], "VERSION_UNSUPPORTED")
                self.assertIsNone(result["version"])
                self.assertEqual(result["version_source"], "unknown")

    def test_subprocess_environment_does_not_inherit_secrets_or_node_injection(self) -> None:
        environment_log = self.root / "environment logs" / "child.jsonl"
        host_overrides = {
            "FAKE_SECRET_TOKEN": "must-not-reach-child",
            "NODE_OPTIONS": "--require malicious-module.js",
            "NODE_PATH": str(self.root / "malicious node modules"),
            "UNRELATED_HOST_VARIABLE": "must-not-reach-child",
        }
        with mock.patch.dict(os.environ, host_overrides, clear=False):
            result = ArchifyAdapter(
                self.config(environment={"FAKE_ARCHIFY_ENV_LOG": str(environment_log)})
            ).probe()
        self.assertEqual(result["status"], "AVAILABLE")
        observations = [
            json.loads(line)
            for line in environment_log.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(len(observations), 2)
        for observed in observations:
            self.assertTrue(observed["PATH"])
            self.assertEqual(observed["TEMP"], str((self.root / "engine temp").resolve()))
            self.assertEqual(observed["TMP"], str((self.root / "engine temp").resolve()))
            self.assertIsNone(observed["FAKE_SECRET_TOKEN"])
            self.assertIsNone(observed["NODE_OPTIONS"])
            self.assertIsNone(observed["NODE_PATH"])
            self.assertIsNone(observed["UNRELATED_HOST_VARIABLE"])


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ArchifyAdapterTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.wasSuccessful():
        print("PASS test_archify_adapter")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
