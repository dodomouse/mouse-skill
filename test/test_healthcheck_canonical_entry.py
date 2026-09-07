#!/usr/bin/env python3
"""Regression tests for official healthcheck entry ownership."""

from __future__ import annotations

from contextlib import contextmanager, redirect_stderr, redirect_stdout
import importlib.machinery
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import healthcheck_canonical_entry as contract  # noqa: E402


def valid_documents() -> dict[str, str]:
    return {
        "README.md": """## 验证
```bash
python3 scripts/run_all_checks.py.source --mode quick
```
```powershell
py -3 scripts/run_all_checks_protected.py --mode quick
```
""",
        "AGENTS.md": """## Git、验证与输出
```bash
python3 scripts/run_all_checks.py.source --mode full
```
Windows: `py -3 scripts/run_all_checks_protected.py --mode full`
""",
        "CLAUDE.md": """## 验证
```bash
python3 scripts/run_all_checks.py.source --mode quick
```
```powershell
py -3 scripts/run_all_checks_protected.py --mode quick
```
""",
        "scripts/README.md": """## 主验证入口
`scripts/run_all_checks.py.source` 是 POSIX/Linux/macOS 正式入口。
`scripts/run_all_checks.py` 是内部 SafeNet 受保护执行镜像。
`scripts/run_all_checks_protected.py` 是 Windows SafeNet 正式入口。
""",
        "tools.md": """POSIX: python3 scripts/run_all_checks.py.source
Windows: py -3 scripts/run_all_checks_protected.py
""",
        "wuyong-task-wizard/README.md": """POSIX: python3 scripts/run_all_checks.py.source
Windows: py -3 scripts/run_all_checks_protected.py
""",
        ".github/workflows/ci.yml": """steps:
      - name: Run authored full-install checks (POSIX)
        if: runner.os != 'Windows'
        run: python scripts/run_all_checks.py.source --mode full-install
      - name: Run effective protected full-install checks (Windows)
        if: runner.os == 'Windows'
        run: python scripts/run_all_checks_protected.py --mode full-install
""",
        "test/test-manifest.json.source": """{
  "mappings": [
    {
      "source_file": "scripts/run_all_checks.py.source",
                      "test_files": ["scripts/run_healthcheck_checkspec_selftest.py", "scripts/run_protected_healthcheck_plan_selftest.py", "scripts/run_healthcheck_canonical_entry_selftest.py"],
                      "verification_command": "python3 scripts/run_protected_healthcheck_plan_selftest.py && python3 scripts/run_healthcheck_canonical_entry_selftest.py"
    },
    {
      "source_file": "scripts/run_all_checks.py",
                      "test_files": ["scripts/run_healthcheck_checkspec_selftest.py", "scripts/run_protected_healthcheck_plan_selftest.py", "scripts/run_healthcheck_canonical_entry_selftest.py"],
                      "verification_command": "python3 scripts/run_protected_healthcheck_plan_selftest.py && python3 scripts/run_healthcheck_canonical_entry_selftest.py"
    }
  ]
}
""",
        "test/test_behavior_suites.py.source": """ROOT_HEALTHCHECK_ENTRY = (
    "scripts/run_all_checks_protected.py" if os.name == "nt" else "scripts/run_all_checks.py.source"
)
argv=(sys.executable, ROOT_HEALTHCHECK_ENTRY, "--mode", "quick")
""",
        "scripts/audit_skill_cluster.py.source": """def run_all_checks_compat():
    from run_all_checks_effective_protected import effective_runner_session
    with effective_runner_session() as runner:
        return runner.run_checks(mode="quick")
""",
        "docs/project-map/CODE_LOGIC_MAP.md": """## Verification Gate
scripts/run_all_checks.py.source scripts/run_all_checks.py scripts/run_all_checks_protected.py
""",
        "docs/project-map/CODE_STRUCTURE_MAP.md": """## Unregistered Deterministic Packages
scripts/run_all_checks.py.source scripts/run_all_checks.py scripts/run_all_checks_protected.py
""",
    }


class CanonicalEntryContractTests(unittest.TestCase):
    def test_case_a_protected_mirror_cannot_be_the_posix_entry(self) -> None:
        documents = valid_documents()
        documents["README.md"] = documents["README.md"].replace(
            contract.POSIX_ENTRY,
            contract.PROTECTED_MIRROR,
        )

        problems = contract.validate_contract_texts(documents)

        self.assertTrue(problems)
        self.assertIn("protected mirror", "\n".join(problems))

    def test_case_b_authored_posix_and_protected_windows_entries_pass(self) -> None:
        self.assertEqual(contract.validate_contract_texts(valid_documents()), [])

    def test_case_c_windows_entry_must_use_the_protected_wrapper(self) -> None:
        documents = valid_documents()
        documents["README.md"] = documents["README.md"].replace(
            contract.WINDOWS_ENTRY,
            contract.POSIX_ENTRY,
        )

        problems = contract.validate_contract_texts(documents)

        self.assertTrue(problems)
        self.assertIn("Windows SafeNet entry", "\n".join(problems))

    def test_current_repository_contract(self) -> None:
        self.assertEqual(contract.validate_repository_contract(ROOT), [])

    def test_active_document_and_internal_entry_drift_is_detected(self) -> None:
        documents = valid_documents()
        documents["CLAUDE.md"] = documents["CLAUDE.md"].replace(
            contract.WINDOWS_ENTRY,
            contract.PROTECTED_MIRROR,
        )
        documents["test/test_behavior_suites.py.source"] = (
            'argv=(sys.executable, "scripts/run_all_checks.py", "--mode", "quick")'
        )
        documents["scripts/audit_skill_cluster.py.source"] = (
            "from run_all_checks import run_checks\n"
        )

        problems = "\n".join(contract.validate_contract_texts(documents))

        self.assertIn("CLAUDE verification section", problems)
        self.assertIn("behavior suite", problems)
        self.assertIn("cluster audit", problems)


def _load_module(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    if spec is None:
        raise RuntimeError(f"cannot build module spec for {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


class OfficialEntryExecutionContractTests(unittest.TestCase):
    def test_cluster_audit_include_all_uses_effective_runner(self) -> None:
        name = "_wuyong_healthcheck_cluster_audit_test"
        module = _load_module(name, ROOT / "scripts" / "audit_skill_cluster.py.source")
        observed: dict[str, object] = {}
        session_events: list[str] = []

        def fake_run_checks(**kwargs):
            self.assertEqual(session_events, ["enter"])
            observed.update(kwargs)
            return {"status": "PASS", "checks": []}

        @contextmanager
        def fake_effective_runner_session():
            session_events.append("enter")
            try:
                yield SimpleNamespace(run_checks=fake_run_checks)
            finally:
                session_events.append("exit")

        bridge = SimpleNamespace(effective_runner_session=fake_effective_runner_session)
        audit = {"problems": []}
        try:
            with mock.patch.dict(
                sys.modules,
                {"run_all_checks_effective_protected": bridge},
            ):
                module.run_all_checks_compat(audit)

            self.assertEqual(audit["all_checks"]["status"], "PASS")
            self.assertEqual(session_events, ["enter", "exit"])
            self.assertEqual(observed["mode"], "quick")
            self.assertIs(observed["include_install"], False)
            self.assertIs(observed["include_composite_audit"], False)
            self.assertNotIn("check_timeout_seconds", observed)
        finally:
            sys.modules.pop(name, None)

    def test_effective_loader_installs_one_source_owned_contract(self) -> None:
        name = "_wuyong_healthcheck_effective_loader_test"
        module = _load_module(
            name,
            ROOT / "scripts" / "run_all_checks_effective_protected.py",
        )
        required = (object(),)
        projections = (object(),)
        reports = (object(),)
        load_contract = mock.Mock(return_value=(required, projections, reports))
        install_contract = mock.Mock()
        plan = SimpleNamespace(
            load_and_assert_current_plan=load_contract,
            install_effective_protected_plan=install_contract,
        )
        expected_runner = SimpleNamespace()
        try:
            with mock.patch.dict(
                sys.modules,
                {"protected_healthcheck_plan": plan, "run_all_checks": expected_runner},
            ):
                runner = module.load_effective_runner()

            self.assertIs(runner, expected_runner)
            load_contract.assert_called_once_with(module.ROOT, expected_runner)
            install_contract.assert_called_once_with(
                expected_runner,
                required,
                projections,
                source_root=module.ROOT,
            )
        finally:
            sys.modules.pop(name, None)

    def test_posix_source_preserves_zero_one_two_exit_contract_and_global_default(self) -> None:
        name = "_wuyong_healthcheck_canonical_source_test"
        module = _load_module(name, ROOT / contract.POSIX_ENTRY)
        try:
            self.assertEqual(module.validate_protected_plan_projection(), [])
            clean_env = dict(os.environ)
            clean_env.pop("WUYONG_HEALTHCHECK_CHECK_TIMEOUT_SECONDS", None)
            for status, expected in (("PASS", 0), ("FAIL", 1)):
                with self.subTest(status=status):
                    observed: dict[str, object] = {}

                    def fake_run_checks(**kwargs):
                        observed.update(kwargs)
                        return {"status": status, "checks": []}

                    with mock.patch.dict(os.environ, clean_env, clear=True), mock.patch.object(
                        module,
                        "run_checks",
                        side_effect=fake_run_checks,
                    ), mock.patch.object(
                        sys,
                        "argv",
                        [str(ROOT / contract.POSIX_ENTRY), "--mode", "quick", "--format", "json", "--summary-only", "--progress", "never"],
                    ), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                        returncode = module.main()

                    self.assertEqual(returncode, expected)
                    self.assertEqual(observed["check_timeout_seconds"], 300.0)

            with mock.patch.object(
                sys,
                "argv",
                [str(ROOT / contract.POSIX_ENTRY), "--not-a-real-option"],
            ), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), self.assertRaises(
                SystemExit
            ) as raised:
                module.main()
            self.assertEqual(raised.exception.code, 2)
        finally:
            sys.modules.pop(name, None)

    def test_windows_wrapper_preserves_child_exit_codes_without_global_timeout_override(self) -> None:
        name = "_wuyong_healthcheck_canonical_windows_test"
        module = _load_module(name, ROOT / contract.WINDOWS_ENTRY)
        try:
            for child_returncode in (0, 1, 2):
                with self.subTest(returncode=child_returncode), tempfile.TemporaryDirectory() as temp_dir:
                    observed: dict[str, object] = {}

                    def fake_runner(command, **kwargs):
                        observed["command"] = command
                        observed.update(kwargs)
                        return subprocess.CompletedProcess(command, child_returncode)

                    returncode = module.run_effective(
                        ["--mode", "quick"],
                        base_env={},
                        temp_root=Path(temp_dir),
                        nonce=f"entry-{child_returncode}",
                        runner=fake_runner,
                    )

                    self.assertEqual(returncode, child_returncode)
                    self.assertEqual(observed["command"][-2:], ["--mode", "quick"])
                    self.assertNotIn("--check-timeout-seconds", observed["command"])
                    self.assertIs(observed["shell"], False)
                    self.assertIs(observed["check"], False)
        finally:
            sys.modules.pop(name, None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
