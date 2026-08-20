#!/usr/bin/env python3
"""Regression tests for the effective protected healthcheck plan."""

from __future__ import annotations

import builtins
from dataclasses import asdict, dataclass, replace
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import protected_healthcheck_plan as plan  # noqa: E402
import run_all_checks as protected_run_all  # noqa: E402
import run_all_checks_protected as protected_wrapper  # noqa: E402


PYTHON = "C:/synthetic/python.exe"
DECISION_GRAPH = "decision-graph-selftest"
QUICK_ANCHOR = "runtime-foundation-selftest"
FULL_ANCHOR = "workflow-runtime-selftest"


@dataclass(frozen=True)
class SyntheticCheckSpec:
    name: str
    command: list[str] | str
    timeout_seconds: float | None = None
    parallel_safe: bool = True
    writes_repo: bool = False
    uses_global_codex_home: bool = False
    resource_class: tuple[str, ...] = ("cpu",)


CheckLike = SyntheticCheckSpec | tuple[str, list[str] | str]


def normalize_synthetic(check: CheckLike) -> SyntheticCheckSpec:
    if isinstance(check, SyntheticCheckSpec):
        return check
    name, command = check
    return SyntheticCheckSpec(name=name, command=command)


def check(name: str, **overrides: object) -> SyntheticCheckSpec:
    values: dict[str, object] = {
        "name": name,
        "command": [PYTHON, "-c", f"print({name!r})"],
        "timeout_seconds": None,
        "parallel_safe": True,
        "writes_repo": False,
        "uses_global_codex_home": False,
        "resource_class": ("cpu",),
    }
    values.update(overrides)
    return SyntheticCheckSpec(**values)  # type: ignore[arg-type]


def base_plan(mode: str) -> list[CheckLike]:
    execution_anchor = QUICK_ANCHOR if mode == "quick" else FULL_ANCHOR
    return [
        check("before"),
        check("healthcheck-checklist-selftest"),
        check("middle"),
        check(execution_anchor),
        check("after"),
    ]


def normalized(checks: list[CheckLike]) -> tuple[plan.NormalizedCheckSpec, ...]:
    return plan.normalize_plan(
        checks,
        normalize_check_spec=normalize_synthetic,
        python_executable=PYTHON,
    )


def normalized_names(checks: list[CheckLike]) -> list[str]:
    return [item.name for item in normalized(checks)]


def load_source_healthcheck_for_test() -> object:
    """Execute the authored source only as an explicit development-test oracle."""

    module_name = "_wuyong_source_projection_test"
    path = ROOT / plan.CANONICAL_SOURCE_RELATIVE_PATH
    loader = importlib.machinery.SourceFileLoader(module_name, str(path))
    spec = importlib.util.spec_from_loader(module_name, loader)
    if spec is None:
        raise RuntimeError("cannot create source healthcheck test spec")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


class RequiredPlanSpecTests(unittest.TestCase):
    def test_required_specs_are_static_and_complete(self) -> None:
        decision = normalized([plan.required_checklike(DECISION_GRAPH, PYTHON)])[0]

        self.assertEqual(
            asdict(decision),
            {
                "name": DECISION_GRAPH,
                "command_kind": "argv",
                "command": (plan.PYTHON_TOKEN, "scripts/run_decision_graph_selftest.py"),
                "timeout_seconds": None,
                "parallel_safe": True,
                "writes_repo": False,
                "uses_global_codex_home": False,
                "resource_class": ("cpu",),
            },
        )
        self.assertEqual(
            tuple(item.name for item in plan.REQUIRED_PROTECTED_CHECKS),
            (DECISION_GRAPH,),
        )
        with self.assertRaises(plan.PlanContractError):
            plan.required_checklike("protected-healthcheck-plan-parity-selftest", PYTHON)

    def test_normalization_compares_every_execution_field(self) -> None:
        original = check(
            "complete-signature",
            command="synthetic shell command",
            timeout_seconds=17.5,
            parallel_safe=False,
            writes_repo=True,
            uses_global_codex_home=True,
            resource_class=("git_repo", "process_registry"),
        )
        spec = normalized([original])[0]

        self.assertEqual(
            asdict(spec),
            {
                "name": "complete-signature",
                "command_kind": "shell",
                "command": "synthetic shell command",
                "timeout_seconds": 17.5,
                "parallel_safe": False,
                "writes_repo": True,
                "uses_global_codex_home": True,
                "resource_class": ("git_repo", "process_registry"),
            },
        )


class EffectiveProtectedPlanTests(unittest.TestCase):
    def test_case_a_missing_required_checks_are_inserted_at_mode_anchors(self) -> None:
        for mode, execution_anchor in (("quick", QUICK_ANCHOR), ("full", FULL_ANCHOR)):
            with self.subTest(mode=mode):
                base = base_plan(mode)
                augmented = plan.augment_plan(
                    mode,
                    base,
                    normalize_check_spec=normalize_synthetic,
                    python_executable=PYTHON,
                )
                names = normalized_names(augmented)

                self.assertEqual(names.count(DECISION_GRAPH), 1)
                self.assertEqual(names.index(DECISION_GRAPH), names.index(execution_anchor) + 1)

    def test_case_b_source_and_effective_protected_plan_match(self) -> None:
        for mode in ("quick", "full"):
            with self.subTest(mode=mode):
                protected_base = base_plan(mode)
                source = plan.augment_plan(
                    mode,
                    protected_base,
                    normalize_check_spec=normalize_synthetic,
                    python_executable=PYTHON,
                )
                report = plan.compare_plans(
                    mode,
                    source,
                    protected_base,
                    source_normalizer=normalize_synthetic,
                    protected_normalizer=normalize_synthetic,
                    python_executable=PYTHON,
                )

                self.assertEqual(report.status, "pass")
                self.assertEqual(report.problems, ())
                self.assertEqual(
                    report.source_count,
                    report.protected_effective_count,
                )
                self.assertFalse(report.order_mismatch)
                self.assertEqual(report.source_only, ())
                self.assertEqual(report.protected_only, ())
                self.assertEqual(report.changed_specs, ())

    def test_case_c_unauthorized_extra_command_is_rejected(self) -> None:
        clean_base = base_plan("quick")
        source = plan.augment_plan(
            "quick",
            clean_base,
            normalize_check_spec=normalize_synthetic,
            python_executable=PYTHON,
        )
        protected_base = [*clean_base, check("unauthorized-extra")]

        report = plan.compare_plans(
            "quick",
            source,
            protected_base,
            source_normalizer=normalize_synthetic,
            protected_normalizer=normalize_synthetic,
            python_executable=PYTHON,
        )

        self.assertEqual(report.status, "fail")
        self.assertTrue(report.problems)
        self.assertEqual(report.protected_only, ("unauthorized-extra",))
        self.assertIn("unauthorized-extra", "\n".join(report.problems))

    def test_same_count_replacement_is_rejected(self) -> None:
        protected_base = base_plan("quick")
        source = plan.augment_plan(
            "quick",
            protected_base,
            normalize_check_spec=normalize_synthetic,
            python_executable=PYTHON,
        )
        replaced = [
            check("unauthorized-replacement") if normalize_synthetic(item).name == "middle" else item
            for item in source
        ]

        report = plan.compare_plans(
            "quick",
            replaced,
            protected_base,
            source_normalizer=normalize_synthetic,
            protected_normalizer=normalize_synthetic,
            python_executable=PYTHON,
        )

        self.assertEqual(report.status, "fail")
        details = "\n".join(report.problems)
        self.assertIn("unauthorized-replacement", details)
        self.assertIn("middle", details)

    def test_required_check_spec_change_is_rejected(self) -> None:
        protected_base = base_plan("full")
        source = plan.augment_plan(
            "full",
            protected_base,
            normalize_check_spec=normalize_synthetic,
            python_executable=PYTHON,
        )
        changed = []
        for item in source:
            spec = normalize_synthetic(item)
            if spec.name == DECISION_GRAPH:
                changed.append(
                    check(
                        DECISION_GRAPH,
                        command=[PYTHON, "scripts/not_the_decision_graph_selftest.py"],
                        timeout_seconds=1,
                        parallel_safe=False,
                        writes_repo=True,
                        uses_global_codex_home=True,
                        resource_class=("git_repo",),
                    )
                )
            else:
                changed.append(item)

        report = plan.compare_plans(
            "full",
            changed,
            protected_base,
            source_normalizer=normalize_synthetic,
            protected_normalizer=normalize_synthetic,
            python_executable=PYTHON,
        )

        self.assertEqual(report.status, "fail")
        self.assertIn(DECISION_GRAPH, "\n".join(report.problems))
        expected = normalized([plan.required_checklike(DECISION_GRAPH, PYTHON)])[0]
        actual = next(item for item in normalized(changed) if item.name == DECISION_GRAPH)
        self.assertNotEqual(actual, expected)

    def test_duplicate_names_fail_closed(self) -> None:
        for duplicated in (DECISION_GRAPH, "ordinary"):
            with self.subTest(name=duplicated):
                base = base_plan("quick")
                if duplicated == DECISION_GRAPH:
                    base.extend(
                        [
                            plan.required_checklike(duplicated, PYTHON),
                            plan.required_checklike(duplicated, PYTHON),
                        ]
                    )
                else:
                    base.extend([check(duplicated), check(duplicated)])
                with self.assertRaises(plan.PlanContractError):
                    plan.augment_plan(
                        "quick",
                        base,
                        normalize_check_spec=normalize_synthetic,
                        python_executable=PYTHON,
                    )

    def test_existing_exact_decision_graph_check_is_idempotent(self) -> None:
        base = [*base_plan("quick"), plan.required_checklike(DECISION_GRAPH, PYTHON)]

        augmented = plan.augment_plan(
            "quick",
            base,
            normalize_check_spec=normalize_synthetic,
            python_executable=PYTHON,
        )

        self.assertEqual(normalized_names(augmented).count(DECISION_GRAPH), 1)

    def test_missing_or_duplicate_anchor_fails_closed(self) -> None:
        for mode, missing_anchor in (
            ("quick", QUICK_ANCHOR),
            ("full", FULL_ANCHOR),
        ):
            with self.subTest(mode=mode, missing=missing_anchor):
                base = [
                    item
                    for item in base_plan(mode)
                    if normalize_synthetic(item).name != missing_anchor
                ]
                with self.assertRaises(plan.PlanContractError):
                    plan.augment_plan(
                        mode,
                        base,
                        normalize_check_spec=normalize_synthetic,
                        python_executable=PYTHON,
                    )

        for mode, duplicated_anchor in (
            ("quick", QUICK_ANCHOR),
            ("full", FULL_ANCHOR),
        ):
            with self.subTest(mode=mode, duplicate=duplicated_anchor):
                base = base_plan(mode)
                base.append(check(duplicated_anchor))
                with self.assertRaises(plan.PlanContractError):
                    plan.augment_plan(
                        mode,
                        base,
                        normalize_check_spec=normalize_synthetic,
                        python_executable=PYTHON,
                    )

    def test_unknown_mode_fails_closed(self) -> None:
        with self.assertRaises(plan.PlanContractError):
            plan.augment_plan(
                "nightly",
                base_plan("quick"),
                normalize_check_spec=normalize_synthetic,
                python_executable=PYTHON,
            )


class EvidenceProjectionTests(unittest.TestCase):
    def test_evidence_projects_exactly_one_named_pass_with_exit_zero(self) -> None:
        selftest_payload = {
            "status": "pass",
            "tests": 3,
            "failures": 0,
            "errors": 0,
            "skipped": 1,
        }
        results = [
            {"name": "ordinary", "status": "PASS", "returncode": 0, "stdout_tail": "ignored"},
            {
                "name": DECISION_GRAPH,
                "status": "PASS",
                "returncode": 0,
                "stdout_tail": json.dumps(selftest_payload, sort_keys=True),
                "stderr_tail": "large error must not enter summary",
            },
            {"name": "unrelated-selftest", "status": "PASS", "returncode": 0},
        ]

        evidence = plan.project_evidence_checks(results)

        self.assertEqual(
            evidence,
            [
                {
                    "name": DECISION_GRAPH,
                    "status": "PASS",
                    "returncode": 0,
                    "selftest_status": "pass",
                    "tests": 3,
                    "failures": 0,
                    "errors": 0,
                    "skipped": 1,
                }
            ],
        )
        self.assertEqual(plan.validate_decision_graph_evidence(evidence), [])

    def test_evidence_preserves_non_pass_status_and_returncode(self) -> None:
        evidence = plan.project_evidence_checks(
            [
                {
                    "name": DECISION_GRAPH,
                    "status": "FAIL",
                    "returncode": 7,
                    "stdout_tail": json.dumps(
                        {
                            "status": "fail",
                            "tests": 3,
                            "failures": 1,
                            "errors": 0,
                            "skipped": 0,
                        }
                    ),
                }
            ]
        )

        self.assertEqual(
            evidence,
            [
                {
                    "name": DECISION_GRAPH,
                    "status": "FAIL",
                    "returncode": 7,
                    "selftest_status": "fail",
                    "tests": 3,
                    "failures": 1,
                    "errors": 0,
                    "skipped": 0,
                }
            ],
        )
        self.assertTrue(plan.validate_decision_graph_evidence(evidence))

    def test_evidence_does_not_infer_pass_from_exit_zero(self) -> None:
        evidence = plan.project_evidence_checks(
            [
                {
                    "name": DECISION_GRAPH,
                    "status": "SKIP",
                    "returncode": 0,
                    "stdout_tail": json.dumps(
                        {
                            "status": "pass",
                            "tests": 3,
                            "failures": 0,
                            "errors": 0,
                            "skipped": 3,
                        }
                    ),
                }
            ]
        )

        self.assertEqual(
            evidence,
            [
                {
                    "name": DECISION_GRAPH,
                    "status": "SKIP",
                    "returncode": 0,
                    "selftest_status": "pass",
                    "tests": 3,
                    "failures": 0,
                    "errors": 0,
                    "skipped": 3,
                }
            ],
        )
        self.assertTrue(plan.validate_decision_graph_evidence(evidence))

    def test_missing_selftest_payload_does_not_validate(self) -> None:
        evidence = plan.project_evidence_checks(
            [
                {
                    "name": DECISION_GRAPH,
                    "status": "PASS",
                    "returncode": 0,
                    "stdout_tail": "not a selftest JSON payload",
                }
            ]
        )

        self.assertEqual(
            evidence,
            [{"name": DECISION_GRAPH, "status": "PASS", "returncode": 0}],
        )
        self.assertTrue(plan.validate_decision_graph_evidence(evidence))

    def test_evidence_requires_exactly_one_decision_graph_result(self) -> None:
        self.assertTrue(plan.validate_decision_graph_evidence([]))
        duplicate = [
            {"name": DECISION_GRAPH, "status": "PASS", "returncode": 0},
            {"name": DECISION_GRAPH, "status": "PASS", "returncode": 0},
        ]
        self.assertTrue(plan.validate_decision_graph_evidence(duplicate))


class ProtectedWrapperDelegationTests(unittest.TestCase):
    def test_fixed_bridge_delegation_preserves_argv_and_child_result(self) -> None:
        bridge = ROOT / "scripts" / "run_all_checks_effective_protected.py"
        self.assertTrue(bridge.is_file())
        self.assertFalse(bridge.is_symlink())
        observed: dict[str, object] = {}
        dangerous = "; & PowerShell -NoProfile -Command Write-Output should-not-run"

        def fake_runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            observed["command"] = command
            observed.update(kwargs)
            prefix = Path(str(kwargs["env"]["PYTHONPYCACHEPREFIX"]))  # type: ignore[index]
            self.assertTrue(prefix.is_dir())
            (prefix / "wrapper-test.pyc").write_bytes(b"synthetic")
            return subprocess.CompletedProcess(
                command,
                23,
                stdout="child stdout remains owned by child",
                stderr="child stderr remains owned by child",
            )

        with tempfile.TemporaryDirectory() as temp_dir:
            returncode = protected_wrapper.run_effective(
                ["--mode", "quick", "--synthetic-value", dangerous],
                base_env={"KEEP_ME": "yes"},
                temp_root=Path(temp_dir),
                nonce="fixed-bridge",
                runner=fake_runner,
            )

        self.assertEqual(returncode, 23)
        self.assertEqual(
            observed["command"],
            [
                sys.executable,
                str(bridge),
                "--mode",
                "quick",
                "--synthetic-value",
                dangerous,
                "--check-timeout-seconds",
                "600",
            ],
        )
        self.assertEqual(observed["command"].count(dangerous), 1)  # type: ignore[union-attr]
        self.assertEqual(observed["cwd"], ROOT)
        self.assertIs(observed["shell"], False)
        self.assertIs(observed["check"], False)
        self.assertNotIn("stdout", observed)
        self.assertNotIn("stderr", observed)
        self.assertNotIn("capture_output", observed)
        self.assertEqual(observed["env"]["KEEP_ME"], "yes")  # type: ignore[index]
        self.assertEqual(observed["env"]["PYTHONDONTWRITEBYTECODE"], "1")  # type: ignore[index]
        self.assertFalse(Path(str(observed["env"]["PYTHONPYCACHEPREFIX"])).exists())  # type: ignore[index]


class ProtectedPlanInstallationTests(unittest.TestCase):
    def test_current_install_is_not_extended(self) -> None:
        current_install = [check("current-install-only")]

        class SyntheticProtectedModule:
            normalize_check_spec = staticmethod(normalize_synthetic)

            @staticmethod
            def quick_checks_raw() -> list[CheckLike]:
                return base_plan("quick")

            @staticmethod
            def default_checks_raw(*_args: object, **_kwargs: object) -> list[CheckLike]:
                return base_plan("full")

            @staticmethod
            def current_install_checks() -> list[CheckLike]:
                return list(current_install)

            @staticmethod
            def summarize_result(result: dict[str, object]) -> dict[str, object]:
                return dict(result)

        protected_module = SyntheticProtectedModule()
        original_current_install_checks = protected_module.current_install_checks
        before = normalized(protected_module.current_install_checks())

        plan.install_effective_protected_plan(
            protected_module,
            plan.load_source_plan_projections(ROOT),
            source_root=ROOT,
        )

        self.assertIs(protected_module.current_install_checks, original_current_install_checks)
        after = normalized(protected_module.current_install_checks())
        self.assertEqual(after, before)
        self.assertNotIn(DECISION_GRAPH, [item.name for item in after])


class StaticPlanProjectionTests(unittest.TestCase):
    def test_static_validation_never_imports_or_executes_source(self) -> None:
        self.assertFalse(hasattr(plan, "load_source_healthcheck"))
        self.assertFalse(hasattr(plan, "_load_module"))
        self.assertFalse(hasattr(plan, "SourceFileLoader"))
        with mock.patch.object(
            importlib.machinery.SourceFileLoader,
            "exec_module",
            side_effect=AssertionError("run_all_checks.py.source must not be executed"),
        ), mock.patch.object(
            builtins,
            "exec",
            side_effect=AssertionError("run_all_checks.py.source must not reach exec"),
        ):
            reports = plan.assert_current_plan_parity(ROOT, protected_run_all)

        self.assertTrue(reports)
        self.assertTrue(all(report.status == "pass" for report in reports))

    def test_canonical_source_sha_mismatch_fails_before_execution(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / plan.CANONICAL_SOURCE_RELATIVE_PATH
            source.parent.mkdir(parents=True)
            source.write_text(
                "raise AssertionError('mismatched source must never execute')\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(plan.PlanContractError, "source.*sha256|sha256.*source"):
                plan.assert_current_plan_parity(root, protected_run_all)

    def test_protected_base_digest_mismatch_fails_closed(self) -> None:
        class ProtectedRunnerProxy:
            normalize_check_spec = staticmethod(protected_run_all.normalize_check_spec)

            @staticmethod
            def quick_checks_raw() -> list[object]:
                return [*protected_run_all.quick_checks_raw(), ("unauthorized-extra", [PYTHON, "-c", "pass"])]

            @staticmethod
            def default_checks_raw(*args: object, **kwargs: object) -> list[object]:
                return list(protected_run_all.default_checks_raw(*args, **kwargs))

            @staticmethod
            def current_install_checks() -> list[object]:
                return list(protected_run_all.current_install_checks())

        with self.assertRaisesRegex(plan.PlanContractError, "quick.*protected.*digest|protected.*digest.*quick"):
            plan.assert_current_plan_parity(ROOT, ProtectedRunnerProxy())

    def test_effective_digest_mismatch_fails_closed(self) -> None:
        projections = plan.load_source_plan_projections(ROOT)
        bad_projections = tuple(
            replace(projection, source_plan_digest="sha256:" + "0" * 64)
            if projection.key == "quick"
            else projection
            for projection in projections
        )

        with mock.patch.object(
            plan,
            "load_source_plan_projections",
            return_value=bad_projections,
        ):
            with self.assertRaisesRegex(
                plan.PlanContractError,
                "source-owned plan projection and protected compatibility manifest differ|"
                "effective protected quick plan digest drift",
            ):
                plan.assert_current_plan_parity(ROOT, protected_run_all)

    def test_projection_covers_quick_and_every_full_builder_variant(self) -> None:
        projections = plan.load_source_plan_projections(ROOT)
        quick = [projection for projection in projections if projection.mode == "quick"]
        full = [projection for projection in projections if projection.mode == "full"]
        current_install = [
            projection for projection in projections if projection.mode == "current-install"
        ]

        self.assertEqual([projection.key for projection in quick], ["quick"])
        self.assertEqual(len(full), 12)
        self.assertEqual(
            {
                (
                    projection.include_composite_audit,
                    projection.include_current_install,
                    projection.include_frontend_build,
                    projection.require_frontend_build,
                )
                for projection in full
            },
            {
                (composite, current, frontend == "run", frontend == "require")
                for composite in (False, True)
                for current in (False, True)
                for frontend in ("none", "run", "require")
            },
        )
        self.assertEqual([projection.key for projection in current_install], ["current-install"])
        self.assertEqual(
            current_install[0].protected_base_digest,
            current_install[0].source_plan_digest,
        )

    def test_ast_loader_rejects_duplicate_projection_declarations(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / plan.CANONICAL_SOURCE_RELATIVE_PATH
            source.parent.mkdir(parents=True)
            source.write_text(
                "PROTECTED_PLAN_PROJECTION = {}\n"
                "PROTECTED_PLAN_PROJECTION: dict = {}\n",
                encoding="utf-8",
            )

            fixture_digest = plan.canonical_source_digest(root)
            with mock.patch.object(plan, "CANONICAL_SOURCE_SHA256", fixture_digest):
                with self.assertRaisesRegex(plan.PlanContractError, "exactly one literal"):
                    plan.load_source_plan_projections(root)

    def test_ast_loader_rejects_dynamic_projection_expression(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / plan.CANONICAL_SOURCE_RELATIVE_PATH
            source.parent.mkdir(parents=True)
            source.write_text(
                "def build_projection():\n"
                "    return {}\n"
                "PROTECTED_PLAN_PROJECTION = build_projection()\n",
                encoding="utf-8",
            )

            fixture_digest = plan.canonical_source_digest(root)
            with mock.patch.object(plan, "CANONICAL_SOURCE_SHA256", fixture_digest):
                with self.assertRaisesRegex(plan.PlanContractError, "static literal"):
                    plan.load_source_plan_projections(root)

    def test_source_file_symlink_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            root = base / "repo"
            source = root / plan.CANONICAL_SOURCE_RELATIVE_PATH
            source.parent.mkdir(parents=True)
            outside = base / "outside.py.source"
            outside.write_text("PROTECTED_PLAN_PROJECTION = {}\n", encoding="utf-8")
            try:
                source.symlink_to(outside)
            except OSError as exc:
                self.skipTest(f"host cannot create a file symlink: {exc}")

            with self.assertRaisesRegex(plan.PlanContractError, "direct regular file"):
                plan.load_source_plan_projections(root)

    def test_source_parent_escape_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            root = base / "repo"
            root.mkdir()
            outside_scripts = base / "outside-scripts"
            outside_scripts.mkdir()
            (outside_scripts / "run_all_checks.py.source").write_text(
                "PROTECTED_PLAN_PROJECTION = {}\n",
                encoding="utf-8",
            )
            try:
                (root / "scripts").symlink_to(outside_scripts, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"host cannot create a directory symlink: {exc}")

            with self.assertRaisesRegex(plan.PlanContractError, "escapes repository root"):
                plan.load_source_plan_projections(root)

    def test_source_digest_change_during_parity_validation_is_rejected(self) -> None:
        valid_digest = plan.canonical_source_digest(ROOT)
        changed_digest = "sha256:" + "0" * 64

        with mock.patch.object(
            plan,
            "canonical_source_digest",
            side_effect=(valid_digest, changed_digest),
        ):
            with self.assertRaisesRegex(
                plan.PlanContractError,
                "source changed during validation|source changed during parity validation",
            ):
                plan.load_and_assert_current_plan(ROOT, protected_run_all)

    def test_each_builder_and_summary_revalidate_source_projection(self) -> None:
        projections = plan.load_source_plan_projections(ROOT)
        changed = tuple(
            replace(projection, source_plan_digest="sha256:" + "0" * 64)
            if projection.key == "quick"
            else projection
            for projection in projections
        )
        current_install = [check("current-install-only")]

        class SyntheticProtectedModule:
            normalize_check_spec = staticmethod(normalize_synthetic)

            @staticmethod
            def quick_checks_raw() -> list[CheckLike]:
                return base_plan("quick")

            @staticmethod
            def default_checks_raw(*_args: object, **_kwargs: object) -> list[CheckLike]:
                return base_plan("full")

            @staticmethod
            def current_install_checks() -> list[CheckLike]:
                return list(current_install)

            @staticmethod
            def summarize_result(result: dict[str, object]) -> dict[str, object]:
                return dict(result)

        protected_module = SyntheticProtectedModule()
        plan.install_effective_protected_plan(
            protected_module,
            projections,
            source_root=ROOT,
        )

        with mock.patch.object(plan, "load_source_plan_projections", return_value=changed):
            calls = (
                lambda: protected_module.quick_checks_raw(),
                lambda: protected_module.default_checks_raw(),
                lambda: protected_module.summarize_result({"checks": []}),
            )
            for call in calls:
                with self.subTest(call=call):
                    with self.assertRaisesRegex(
                        plan.PlanContractError,
                        "source contract changed during execution",
                    ):
                        call()


class SourceOwnedProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = load_source_healthcheck_for_test()

    @classmethod
    def tearDownClass(cls) -> None:
        sys.modules.pop("_wuyong_source_projection_test", None)

    def test_source_native_projection_recomputation_matches_actual_plans(self) -> None:
        self.assertEqual(self.source.validate_protected_plan_projection(), [])

    def test_source_native_projection_detects_changed_source_digest_row(self) -> None:
        original = self.source.PROTECTED_PLAN_PROJECTION
        rows = [dict(row) for row in original["plans"]]
        quick = next(row for row in rows if row["key"] == "quick")
        quick["source_plan_digest"] = "sha256:" + "0" * 64
        self.source.PROTECTED_PLAN_PROJECTION = {
            "schema_version": original["schema_version"],
            "plans": tuple(rows),
        }
        try:
            problems = self.source.validate_protected_plan_projection()
        finally:
            self.source.PROTECTED_PLAN_PROJECTION = original

        self.assertIn("authored healthcheck plan does not match projection: quick", problems)

    def test_source_and_helper_evidence_projections_are_equivalent(self) -> None:
        fixtures = (
            {
                "name": DECISION_GRAPH,
                "status": "PASS",
                "returncode": 0,
                "stdout_tail": json.dumps(
                    {"status": "pass", "tests": 3, "failures": 0, "errors": 0, "skipped": 1}
                ),
            },
            {
                "name": DECISION_GRAPH,
                "status": "FAIL",
                "returncode": 1,
                "stdout_tail": json.dumps(
                    {"status": "fail", "tests": 3, "failures": 1, "errors": 0, "skipped": 0}
                ),
            },
            {
                "name": DECISION_GRAPH,
                "status": "SKIP",
                "returncode": 0,
                "stdout_tail": json.dumps(
                    {"status": "pass", "tests": 3, "failures": 0, "errors": 0, "skipped": 3}
                ),
            },
            {
                "name": DECISION_GRAPH,
                "status": "PASS",
                "returncode": 0,
                "stdout_tail": "payload missing",
            },
        )

        for fixture in fixtures:
            with self.subTest(status=fixture["status"], payload=fixture["stdout_tail"]):
                self.assertEqual(
                    self.source.decision_graph_evidence([fixture]),
                    plan.project_evidence_checks([fixture]),
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
