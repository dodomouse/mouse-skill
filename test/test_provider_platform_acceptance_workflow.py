#!/usr/bin/env python3
"""No-install workflow checks; native CI remains the execution authority."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/provider-platform-e2e.yml"
TEXT = WORKFLOW.read_text(encoding="utf-8")


def steps() -> dict[str, str]:
    matches = list(re.finditer(r"^      - name: (.+)$", TEXT, re.MULTILINE))
    return {match[1]: TEXT[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(TEXT)]
            for index, match in enumerate(matches)}


def script(step: str) -> str:
    lines = step.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("        run: "))
    value = lines[index].split("run: ", 1)[1]
    if value not in {"|", ">-"}:
        return value
    body = []
    for line in lines[index + 1:]:
        if line and not line.startswith("          "):
            break
        body.append(line[10:] if line else "")
    return ("\n" if value == "|" else " ").join(body)


class PlatformAcceptanceWorkflowTests(unittest.TestCase):
    def test_all_platforms_keep_strict_required_work(self) -> None:
        for platform in ("linux", "windows", "macos"):
            self.assertIn(f"- platform: {platform}", TEXT)
        self.assertIn("WUYONG_E2E_JOB_NAME: real-managed-install-${{ matrix.platform }}", TEXT)
        self.assertNotIn("continue-on-error", TEXT)
        self.assertIn("  push:\n    branches: [main]", TEXT)
        names = list(steps())
        ordered = ["Capture actual source and platform identity", "Exercise the Windows root installer",
                   "Exercise the POSIX root installer", "Exercise real installed Provider failure and interruption recovery",
                   "Verify all required successful platform evidence", "Upload bounded platform receipts"]
        self.assertEqual(sorted(ordered, key=names.index), ordered)
        for name in ordered[:-1]:
            self.assertNotIn("always()", steps()[name])

    def test_recovery_failure_propagates_and_opt_in_is_explicit(self) -> None:
        step = steps()["Exercise real installed Provider failure and interruption recovery"]
        self.assertIn('WUYONG_EXTERNAL_PROVIDER_E2E: "1"', step)
        code = shlex.split(script(step))[3]
        self.assertIn("scripts/provider_recovery_e2e.py", code)
        self.assertIn("'--test-home',os.environ['HOME']", code)
        self.assertIn("sys.exit(result.returncode)", code)
        self.assertNotIn("--skip", code)

    def test_seal_failure_cannot_be_masked_by_later_validation(self) -> None:
        code = shlex.split(script(steps()["Verify all required successful platform evidence"]))[3]
        environment = {"WUYONG_E2E_ARTIFACT_ROOT": "/test/artifacts", "AISKILL_SKILLS_ROOT": "/test/install",
                       "GITHUB_SHA": "a" * 40}
        with mock.patch.dict(os.environ, environment), mock.patch.object(subprocess, "check_call") as call:
            call.side_effect = subprocess.CalledProcessError(7, ["seal"])
            with self.assertRaises(subprocess.CalledProcessError):
                exec(compile(code, str(WORKFLOW), "exec"), {})
            self.assertEqual(call.call_count, 1)
            self.assertIn("seal", call.call_args.args[0])
        with mock.patch.dict(os.environ, environment), mock.patch.object(subprocess, "check_call") as call:
            exec(compile(code, str(WORKFLOW), "exec"), {})
            self.assertEqual(call.call_count, 2)
            self.assertIn("validate", call.call_args.args[0])
            self.assertIn("--expected-head", call.call_args.args[0])
            self.assertIn("a" * 40, call.call_args.args[0])

    def test_posix_shell_programs_parse(self) -> None:
        for name, step in steps().items():
            if "        shell: bash" not in step:
                continue
            body = re.sub(r"\$\{\{.*?\}\}", "/test/runner", script(step))
            result = subprocess.run(["bash", "-n"], input=body, text=True, capture_output=True, check=False)
            self.assertEqual(result.returncode, 0, f"{name}: {result.stderr}")

    def test_command_records_retain_actual_full_arguments_and_output_digests(self) -> None:
        programs = [re.search(r"\$commandRecordCode = @'\n(.*?)\n'@", script(steps()["Exercise the Windows root installer"]), re.S)[1],
                    re.search(r"<<'PYCODE'\n(.*?)\nPYCODE", script(steps()["Exercise the POSIX root installer"]), re.S)[1]]
        filenames = ["root-dry-run.log", "fresh-root-check.log", "fresh-provider-check.json", "root-install-first.log",
                     "provider-e2e.json", "root-install-second.log", "provider-same-lock-noop.json", "root-check-final.log",
                     "provider-manager-selftest.log"]
        for platform, program in zip(("windows", "posix"), programs, strict=True):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory(prefix="workflow-command-report-") as raw:
                directory = Path(raw)
                for filename in filenames:
                    (directory / filename).write_text(filename, encoding="utf-8")
                with mock.patch.dict(os.environ, {"WUYONG_E2E_ARTIFACT_ROOT": raw, "AISKILL_SKILLS_ROOT": "/exact/installed/root"}), \
                        mock.patch.object(sys, "argv", ["inline", "0", "1", "1", "0", "0", "0", "0", "0", "0"]):
                    exec(compile(program, str(WORKFLOW), "exec"), {})
                report = json.loads((directory / "command-results.json").read_text())
                rows = {row["name"]: row for row in report["commands"]}
                self.assertEqual(rows["provider-e2e"]["argv"], ["python", "-B", "scripts/provider_e2e.py", "/exact/installed/root"])
                self.assertEqual(rows["fresh-provider-check"]["argv"][4:], ["--scope", "user", "--target-root", "/exact/installed/root", "--skip-legacy-providers", "--format", "json"])
                self.assertEqual(rows["same-lock-noop"]["argv"][4:], ["--scope", "user", "--target-root", "/exact/installed/root", "--install-skills", "--install-mode", "copy", "--format", "json"])
                self.assertEqual(rows["fresh-root-check"]["exit_code"], 1)
                for row in rows.values():
                    reference = row["stdout"]
                    self.assertEqual(reference["sha256"], hashlib.sha256((directory / reference["path"]).read_bytes()).hexdigest())
                    self.assertEqual(row["cwd"], str(Path.cwd()))

    def test_independent_comparison_and_failure_diagnostics_remain_separate(self) -> None:
        windows = script(steps()["Verify the Windows installer left no independent global side effects"])
        posix = script(steps()["Verify the POSIX installer left no independent global side effects"])
        self.assertIn("python @compareArgs", windows)
        self.assertIn("$compareExit @compareArgs", windows)
        self.assertIn('python "${compare_args[@]}"', posix)
        self.assertIn('"$compare_exit" "${compare_args[@]}"', posix)
        for name in ("Verify the Windows installer left no independent global side effects", "Verify the POSIX installer left no independent global side effects"):
            self.assertIn("always()", steps()[name])
        upload = steps()["Upload bounded platform receipts"]
        self.assertIn("if: always()", upload)
        self.assertIn("path: ${{ runner.temp }}/wuyong-e2e-artifacts", upload)
        self.assertNotIn("wuyong-real-install", upload)

    def test_doctor_artifacts_are_retained_under_the_job_artifact_root(self) -> None:
        windows = script(steps()["Exercise the Windows root installer"])
        posix = script(steps()["Exercise the POSIX root installer"])
        self.assertIn("$doctorArtifacts = Join-Path $env:WUYONG_E2E_ARTIFACT_ROOT 'provider-doctor-artifacts'", windows)
        self.assertIn("New-Item -ItemType Directory -Path $doctorArtifacts", windows)
        self.assertIn("doctor --artifact-root $doctorArtifacts", windows)
        self.assertIn('provider_doctor_artifacts="$WUYONG_E2E_ARTIFACT_ROOT/provider-doctor-artifacts"', posix)
        self.assertIn('mkdir "$provider_doctor_artifacts"', posix)
        self.assertIn('doctor --artifact-root "$provider_doctor_artifacts"', posix)
        self.assertIn("test/test_provider_cli_artifacts.py", steps()["Verify required-result rejection and recovery driver contracts"])

    def test_linux_namespace_has_same_provenance_and_unprivileged_provider(self) -> None:
        body = script(steps()["Prove the Linux Provider E2E without outbound networking"])
        self.assertIn('cp "$WUYONG_E2E_ARTIFACT_ROOT/source-provenance.json" "$WUYONG_E2E_ARTIFACT_ROOT/network-namespace/source-provenance.json"', body)
        self.assertIn('sudo -u "$(id -un)" env', body)
        self.assertIn('"WUYONG_E2E_ARTIFACT_ROOT=$WUYONG_E2E_ARTIFACT_ROOT/network-namespace"', body)
        self.assertIn("sudo unshare --net --fork --mount-proc", body)

    def test_powershell_scripts_parse_when_native_parser_is_available(self) -> None:
        pwsh = shutil.which("pwsh")
        if not pwsh:
            self.skipTest("PowerShell parser unavailable on this host; Windows CI runs this check")
        with tempfile.TemporaryDirectory(prefix="workflow-pwsh-parse-") as raw:
            directory = Path(raw)
            parser = directory / "parse.ps1"
            parser.write_text("param([string]$InputPath)\n$tokens=$null; $parseErrors=$null\n[System.Management.Automation.Language.Parser]::ParseFile($InputPath,[ref]$tokens,[ref]$parseErrors) | Out-Null\nif ($parseErrors.Count) { $parseErrors | Out-String | Write-Output; exit 1 }\n", encoding="utf-8")
            for index, (name, step) in enumerate(steps().items()):
                if "        shell: pwsh" not in step:
                    continue
                source = directory / f"step-{index}.ps1"
                source.write_text(re.sub(r"\$\{\{.*?\}\}", "C:/test/runner", script(step)), encoding="utf-8")
                result = subprocess.run([pwsh, "-NoProfile", "-File", str(parser), str(source)], text=True, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, f"{name}: {result.stdout} {result.stderr}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
